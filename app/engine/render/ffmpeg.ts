import { join } from 'path'
import { mkdtemp, writeFile, rm } from 'fs/promises'
import { tmpdir } from 'os'
import { FFMPEG, runFfmpeg, hasVideoToolbox } from '../index/tools'
import { probeFile } from '../index/probe'
import { buildAss, blurRanges } from './subtitle'
import type { EditPlan } from '../plan/schema'

export interface RenderOptions {
  outPath: string
  quality?: 'high' | 'medium'
  /** 自帶字型資料夾（kit/assets/fonts）；libass 只會在這裡找 styles.json 的字型 */
  fontsDir?: string
  onProgress?: (stage: string, pct?: number) => void
}

/**
 * 依 EditPlan 渲染成片（Phase 1）：
 *  1. 逐段把素材切出並正規化到目標比例/幀率（scale+pad，統一 SAR/音訊）
 *  2. concat 合併
 *  3. 疊背景音樂（有口白時 sidechain ducking 壓低音樂）
 *  4. 燒錄 ASS 繁中字幕
 *  5. VideoToolbox 硬編，失敗自動 fallback libx264
 */
export async function renderPlan(plan: EditPlan, opts: RenderOptions): Promise<string> {
  const { width, height, fps } = plan.output
  const work = await mkdtemp(join(tmpdir(), 'acs-render-'))
  const log = (s: string, p?: number) => opts.onProgress?.(s, p)

  try {
    // 1. 逐段正規化（統一解析度/幀率/取樣率/yuv420p；無音軌素材注入靜音，
    //    保證 concat 後一定有音訊串流，後續混音 filter 才不會炸）
    const partFiles: string[] = []
    for (let i = 0; i < plan.segments.length; i++) {
      const seg = plan.segments[i]
      const part = join(work, `part-${String(i).padStart(3, '0')}.mov`) // .mov 才能放 PCM 音訊
      const dur = seg.out - seg.in
      const speed = seg.speed ?? 1
      const segVolume = seg.volume ?? 1
      const fit = plan.output.fit ?? 'pad'
      const fitChain =
        fit === 'crop'
          ? `scale=${width}:${height}:force_original_aspect_ratio=increase,crop=${width}:${height}`
          : fit === 'blur'
            ? `split[bg][fg];[bg]scale=${width}:${height}:force_original_aspect_ratio=increase,crop=${width}:${height},boxblur=24:6,eq=brightness=-0.08[bgb];[fg]scale=${width}:${height}:force_original_aspect_ratio=decrease[fgs];[bgb][fgs]overlay=(W-w)/2:(H-h)/2`
            : `scale=${width}:${height}:force_original_aspect_ratio=decrease,pad=${width}:${height}:(ow-iw)/2:(oh-ih)/2:black`
      const vf =
        `${fitChain},fps=${fps},setsar=1,format=yuv420p` +
        (speed !== 1 ? `,setpts=PTS/${speed}` : '')
      // 音訊補到跟影像一樣長（apad+atrim）；PCM 無編碼延遲 → 13 段接起來 A/V 零漂移（之前每段 AAC 短 20–100ms 累積成 0.5s）
      const outDur = (dur / speed).toFixed(3)
      const af =
        'aresample=48000,aformat=channel_layouts=stereo' +
        (speed !== 1 ? `,atempo=${speed}` : '') +
        (segVolume !== 1 ? `,volume=${segVolume}` : '') +
        `,apad=whole_dur=${outDur},atrim=0:${outDur}`
      const { hasAudio } = await probeFile(seg.src).catch(() => ({ hasAudio: false }))

      const inputArgs = hasAudio
        ? ['-ss', String(seg.in), '-to', String(seg.out), '-i', seg.src]
        : [
            '-ss', String(seg.in), '-to', String(seg.out), '-i', seg.src,
            '-f', 'lavfi', '-t', String(dur), '-i', 'anullsrc=r=48000:cl=stereo',
            '-map', '0:v', '-map', '1:a'
          ]

      await runFfmpeg([
        ...inputArgs,
        '-vf', vf,
        '-af', af,
        '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '18',
        '-c:a', 'pcm_s16le', '-ar', '48000',
        '-fps_mode', 'cfr',
        '-t', outDur,
        part
      ])
      partFiles.push(part)
      log('正在切片素材', Math.round(((i + 1) / plan.segments.length) * 40))
    }

    // 2. concat
    const listFile = join(work, 'list.txt')
    await writeFile(listFile, partFiles.map((p) => `file '${p}'`).join('\n'), 'utf-8')
    const concatMp4 = join(work, 'concat.mov')
    await runFfmpeg(['-f', 'concat', '-safe', '0', '-i', listFile, '-c', 'copy', concatMp4])
    log('合併片段', 50)

    // 3. ASS 字幕檔
    const assFile = join(work, 'subs.ass')
    await writeFile(assFile, buildAss(plan), 'utf-8')

    // 4+5. 混音樂 + 燒字幕 + 編碼
    const useVt = await hasVideoToolbox()
    const vcodec = useVt
      ? ['-c:v', 'h264_videotoolbox', '-b:v', opts.quality === 'medium' ? '6M' : '12M']
      : ['-c:v', 'libx264', '-preset', 'medium', '-crf', opts.quality === 'medium' ? '23' : '18']

    // 字幕 filter（ASS 路徑需跳脫）
    const escF = (p: string) => p.replace(/\\/g, '\\\\').replace(/:/g, '\\:').replace(/'/g, "\\'")
    const assEsc = escF(assFile)
    const fontsDir = opts.fontsDir ?? process.env.VIDEO_FONTS_DIR
    const assFilter = fontsDir ? `ass='${assEsc}':fontsdir='${escF(fontsDir)}'` : `ass='${assEsc}'`
    log(useVt ? 'VideoToolbox 硬體編碼中' : 'CPU 軟體編碼中', 60)

    const args: string[] = ['-i', concatMp4]
    let shortest = false
    const blurs = blurRanges(plan)
    const blurF = blurs.length ? `gblur=sigma=26:steps=2:enable='${blurs.map(([a, b]) => `between(t,${a.toFixed(3)},${b.toFixed(3)})`).join('+')}',` : ''
    let filterComplex = `[0:v]${blurF}${assFilter}[v]`
    let audioMap = ['-map', '0:a?']

    if (plan.music?.src) {
      // 配樂短於片長就無限循環；amix 的 duration=first 看的是「第一個輸入」，
      // 所以主音軌一定要排在前面 —— 排成配樂在前會等一條無限長的輸入結束 = 永遠算不完（實際卡死過）。
      // normalize=0：不然 amix 會把兩軌都減半，口白變小聲。[0:a] 要 asplit 才能同時當混音源和 sidechain 觸發源。
      args.push('-stream_loop', '-1', '-i', plan.music.src)
      if (plan.music.duckUnderSpeech) {
        filterComplex +=
          `;[0:a]asplit=2[main][sc];[1:a]volume=${plan.music.volume}[bg];[bg][sc]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=300[bgduck];[main][bgduck]amix=inputs=2:duration=first:dropout_transition=2:normalize=0[a]`
      } else {
        filterComplex += `;[1:a]volume=${plan.music.volume}[bg];[0:a][bg]amix=inputs=2:duration=first:dropout_transition=2:normalize=0[a]`
      }
      audioMap = ['-map', '[a]']
      // 保險：任何一條輸入是無限的時候，用最短的視訊串流決定結束點
      shortest = true
    }

    try {
      await runFfmpeg([
        ...args,
        '-filter_complex', filterComplex,
        '-map', '[v]',
        ...audioMap,
        ...vcodec,
        '-c:a', 'aac', '-b:a', '192k',
        ...(shortest ? ['-shortest'] : []),
        '-movflags', '+faststart',
        opts.outPath
      ])
    } catch (e) {
      if (!useVt) throw e
      // VideoToolbox 失敗 → 軟編 fallback
      log('硬編失敗，改用 CPU 軟編', 60)
      await runFfmpeg([
        ...args,
        '-filter_complex', filterComplex,
        '-map', '[v]',
        ...audioMap,
        '-c:v', 'libx264', '-preset', 'medium', '-crf', '18',
        '-c:a', 'aac', '-b:a', '192k',
        ...(shortest ? ['-shortest'] : []),
        '-movflags', '+faststart',
        opts.outPath
      ])
    }

    log('完成', 100)
    return opts.outPath
  } finally {
    await rm(work, { recursive: true, force: true }).catch(() => {})
  }
}

export { FFMPEG }
