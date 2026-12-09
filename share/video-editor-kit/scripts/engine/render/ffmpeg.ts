import { join, extname } from 'path'
import { mkdtemp, writeFile, rm } from 'fs/promises'
import { tmpdir } from 'os'
import { FFMPEG, runFfmpeg, hasVideoToolbox } from '../index/tools'
import { probeFile } from '../index/probe'
import { buildAss, blurRanges } from './subtitle'
import type { EditPlan } from '../plan/schema'

export interface RenderOptions {
  outPath: string
  quality?: 'high' | 'medium'
  /** 自帶字型資料夾（<skill>/assets/fonts）；libass 只會在這裡找 styles.json 的字型 */
  fontsDir?: string
  /** 切片並行數（預設 3） */
  jobs?: number
  onProgress?: (stage: string, pct?: number) => void
}

const SR = 48000
const IMAGE_EXTS = new Set(['.jpg', '.jpeg', '.png', '.webp', '.heic', '.gif', '.bmp'])

/** 有上限的並行：一次最多跑 n 個。 */
async function pool<T>(items: T[], n: number, fn: (item: T) => Promise<void>): Promise<void> {
  let next = 0
  const worker = async () => {
    while (next < items.length) await fn(items[next++])
  }
  await Promise.all(Array.from({ length: Math.max(1, Math.min(n, items.length)) }, worker))
}

/**
 * 依 EditPlan 渲染成片：
 *  1. 逐段切出影像段（剛好 n 幀）與音訊段（剛好 m 個樣本，48k 立體聲 PCM）
 *  2. 影像段 concat（copy）、音訊段 concat（PCM 逐樣本接）
 *  3. 疊背景音樂（有口白時 sidechain ducking 壓低音樂）
 *  4. 燒錄 ASS 字幕 / 字卡
 *  5. VideoToolbox 硬編，失敗自動 fallback libx264
 *
 * 嘴型零漂移的關鍵（實測過）：每段在成片的起訖用「累計精確秒數」算，再各自四捨五入到幀格 / 樣本格，
 * 影像、音訊分開輸出。舊做法是每段同一個輸出用 -t 收尾：影像進位到整幀、音訊被截幾 ms，
 * 串接時畫面一段段往後推、聲音卻被接成連續 → 40 刀的片到結尾畫面比聲音慢 0.46 秒，而總長檢查照樣過。
 */
export async function renderPlan(plan: EditPlan, opts: RenderOptions): Promise<string> {
  const { width, height, fps } = plan.output
  const work = await mkdtemp(join(tmpdir(), 'vek-render-'))
  const log = (s: string, p?: number) => opts.onProgress?.(s, p)

  try {
    // 1. 時間軸錨定：第 k 段結束 = Σ(out-in)/speed；影像幀數 / 音訊樣本數都取「累計值四捨五入 − 前面已用掉的」
    type Job = { seg: EditPlan['segments'][number]; nFrames: number; nSamples: number; vOut: string; aOut: string; fadeIn: boolean; fadeOut: boolean }
    type Seg = EditPlan['segments'][number]
    // 同一支素材、時間接續、同速度 = 不是切點（連續的聲音不做淡入淡出，免得出現凹陷）
    const contiguous = (a?: Seg, b?: Seg) => !!a && !!b && a.src === b.src && Math.abs(a.out - b.in) < 0.02 && (a.speed ?? 1) === (b.speed ?? 1)
    const jobs: Job[] = []
    let T = 0
    let framesSoFar = 0
    let samplesSoFar = 0
    plan.segments.forEach((seg, i) => {
      T += (seg.out - seg.in) / (seg.speed ?? 1)
      const nFrames = Math.max(1, Math.round(T * fps) - framesSoFar)
      const nSamples = Math.max(1, Math.round(T * SR) - samplesSoFar)
      framesSoFar += nFrames
      samplesSoFar += nSamples
      const tag = String(i).padStart(3, '0')
      jobs.push({ seg, nFrames, nSamples, vOut: join(work, `v-${tag}.mov`), aOut: join(work, `a-${tag}.wav`),
        fadeIn: !contiguous(plan.segments[i - 1], seg), fadeOut: !contiguous(seg, plan.segments[i + 1]) })
    })

    const fit = plan.output.fit ?? 'blur'
    const fitChain =
      fit === 'crop'
        ? `scale=${width}:${height}:force_original_aspect_ratio=increase,crop=${width}:${height}`
        : fit === 'blur'
          ? `split[bg][fg];[bg]scale=${width}:${height}:force_original_aspect_ratio=increase,crop=${width}:${height},boxblur=24:6,eq=brightness=-0.08[bgb];[fg]scale=${width}:${height}:force_original_aspect_ratio=decrease[fgs];[bgb][fgs]overlay=(W-w)/2:(H-h)/2`
          : `scale=${width}:${height}:force_original_aspect_ratio=decrease,pad=${width}:${height}:(ow-iw)/2:(oh-ih)/2:black`

    let done = 0
    await pool(jobs, opts.jobs ?? 3, async (j) => {
      const { seg, nFrames, nSamples } = j
      const speed = seg.speed ?? 1
      const srcDur = seg.out - seg.in
      const isImage = IMAGE_EXTS.has(extname(seg.src).toLowerCase())
      const { hasAudio } = isImage ? { hasAudio: false } : await probeFile(seg.src).catch(() => ({ hasAudio: false }))

      // 影像：多讀 0.5s、tpad 複製最後一幀墊底（素材剛好到檔尾時不缺幀），再用 -frames:v 精準收在 n 幀
      const vIn = isImage
        ? ['-loop', '1', '-framerate', String(fps), '-t', (srcDur / speed + 1).toFixed(3), '-i', seg.src]
        : ['-ss', seg.in.toFixed(3), '-t', (srcDur + 0.5).toFixed(3), '-i', seg.src]
      const vf =
        (speed !== 1 && !isImage ? `setpts=(PTS-STARTPTS)/${speed},` : '') +
        (seg.hflip ? 'hflip,' : '') + `${fitChain},fps=${fps},setsar=1,format=yuv420p,tpad=stop_mode=clone:stop_duration=1`
      await runFfmpeg([
        ...vIn, '-map', '0:v:0', '-an', '-vf', vf,
        '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '18', '-pix_fmt', 'yuv420p',
        '-frames:v', String(nFrames), j.vOut
      ])

      // 音訊：48k 立體聲 PCM，補 / 裁到剛好 m 個樣本；沒音軌的素材（圖片、無聲影片）墊靜音
      const segVolume = seg.volume ?? 1
      // 每個真正的切點做 8ms 微淡入淡出（跳剪不爆音）
      const FADE = Math.max(1, Math.min(384, Math.floor(nSamples / 4)))
      const fades = (j.fadeIn ? `,afade=t=in:ss=0:ns=${FADE}` : '') + (j.fadeOut ? `,afade=t=out:ss=${nSamples - FADE}:ns=${FADE}` : '')
      const exact = `apad=whole_len=${nSamples},atrim=end_sample=${nSamples}${fades}`
      const aArgs = hasAudio
        ? [
            '-ss', seg.in.toFixed(3), '-t', (srcDur + 0.5).toFixed(3), '-i', seg.src, '-map', '0:a:0', '-vn',
            '-af', `aresample=${SR},aformat=sample_fmts=s16:channel_layouts=stereo` +
              (speed !== 1 ? `,atempo=${speed}` : '') + (segVolume !== 1 ? `,volume=${segVolume}` : '') + `,${exact}`
          ]
        : ['-f', 'lavfi', '-i', `anullsrc=r=${SR}:cl=stereo`, '-af', exact]
      await runFfmpeg([...aArgs, '-c:a', 'pcm_s16le', '-ar', String(SR), '-ac', '2', j.aOut])

      done++
      log('正在切片素材', Math.round((done / jobs.length) * 40))
    })

    // 2. concat：影像 copy、音訊 PCM 直接接（每段樣本數已精準，接起來就是連續的）
    const listV = join(work, 'list_v.txt')
    const listA = join(work, 'list_a.txt')
    await writeFile(listV, jobs.map((j) => `file '${j.vOut}'`).join('\n'), 'utf-8')
    await writeFile(listA, jobs.map((j) => `file '${j.aOut}'`).join('\n'), 'utf-8')
    const concatV = join(work, 'concat_v.mov')
    const concatA = join(work, 'concat_a.wav')
    await runFfmpeg(['-f', 'concat', '-safe', '0', '-i', listV, '-c', 'copy', concatV])
    await runFfmpeg(['-f', 'concat', '-safe', '0', '-i', listA, '-c', 'copy', concatA])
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

    const args: string[] = ['-i', concatV, '-i', concatA]
    const blurs = blurRanges(plan)
    const blurF = blurs.length ? `gblur=sigma=26:steps=2:enable='${blurs.map(([a, b]) => `between(t,${a.toFixed(3)},${b.toFixed(3)})`).join('+')}',` : ''
    let filterComplex = `[0:v]${blurF}${assFilter}[v]`
    let audioMap = ['-map', '1:a']

    if (plan.music?.src) {
      // 配樂短於片長就無限循環；amix 用 shortest → 收在內容音軌的長度
      args.push('-stream_loop', '-1', '-i', plan.music.src)
      if (plan.music.duckUnderSpeech) {
        // 音樂在有口白時被壓低（sidechaincompress），再與口白混合
        filterComplex +=
          `;[2:a]volume=${plan.music.volume}[bg];[bg][1:a]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=300[bgduck];[bgduck][1:a]amix=inputs=2:duration=shortest:dropout_transition=2[a]`
      } else {
        filterComplex += `;[2:a]volume=${plan.music.volume}[bg];[bg][1:a]amix=inputs=2:duration=shortest[a]`
      }
      audioMap = ['-map', '[a]']
    }

    const encode = (codec: string[]) =>
      runFfmpeg([
        ...args,
        '-filter_complex', filterComplex,
        '-map', '[v]',
        ...audioMap,
        ...codec,
        '-c:a', 'aac', '-b:a', '192k',
        '-movflags', '+faststart',
        opts.outPath
      ])
    try {
      await encode(vcodec)
    } catch (e) {
      if (!useVt) throw e
      // VideoToolbox 失敗 → 軟編 fallback
      log('硬編失敗，改用 CPU 軟編', 60)
      await encode(['-c:v', 'libx264', '-preset', 'medium', '-crf', '18'])
    }

    log('完成', 100)
    return opts.outPath
  } finally {
    await rm(work, { recursive: true, force: true }).catch(() => {})
  }
}

export { FFMPEG }
