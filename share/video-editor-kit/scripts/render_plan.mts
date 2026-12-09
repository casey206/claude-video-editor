// scripts/render_plan.mts — 把 EditPlan JSON 渲染成片（＋自動封面）
// 這是「Claude 當導演」的出口：Claude 自己寫 plan.json，交給渲染引擎（scripts/engine）。
//
// 用法（任何目錄都能跑，路徑參數照目前目錄解析）：
//   "$S/scripts/node_modules/.bin/tsx" "$S/scripts/render_plan.mts" plan.json --out /path/output.mp4 [--covers /path/dir]
//        [--quality high|medium] [--voice vo.mp3] [--voice-vol 1.0] [--no-loudnorm] [--jobs 3]
//   --voice     旁白/配音軌（scripts/narrate.py 產的 mp3）：疊在成片上，既有音（配樂+素材原音）自動 sidechain 壓低
//   loudnorm    預設對最終音訊做 -14 LUFS / TP -1 正規化，--no-loudnorm 關閉
//
// plan.json 只要給必要欄位；transition/speed/volume/fps/aspects 等由 schema 預設補齊。
// 見 scripts/plan.example.json 與 references/editplan.md
import { readFile, mkdir, rename, rm, access } from 'fs/promises'
import { dirname } from 'path'
import { EditPlanSchema } from './engine/plan/schema'
import { renderPlan } from './engine/render/ffmpeg'
import { makeCovers } from './engine/cover/cover'
import { runFfmpeg, hasFilter, FFMPEG } from './engine/index/tools'
import { probeFile } from './engine/index/probe'
import { fileURLToPath } from 'url'
import { resolve } from 'path'
const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const FONTS_DIR = process.env.VEK_FONTS_DIR ?? resolve(ROOT, 'assets', 'fonts')

/** 後製音訊：疊旁白（sidechain duck 既有音）＋ loudnorm。只重編音訊，影像 copy。 */
async function postAudio(video: string, voice: string | undefined, voiceVol: number, loudnorm: boolean): Promise<void> {
  if (!voice && !loudnorm) return
  const tmp = video.replace(/\.mp4$/, '') + '.post.mp4'
  // 以「影像軌」長度為準（容器長度會被較長的音軌撐大 → A/V 差 0.4s 觸發 QA）
  const { execFileAsync, FFPROBE } = await import('./engine/index/tools')
  const { stdout } = await execFileAsync(FFPROBE, ['-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=duration', '-of', 'csv=p=0', video])
  const dur = parseFloat(String(stdout).trim()) || ((await probeFile(video)).durationSec ?? 0)
  const D = dur.toFixed(3)
  const args: string[] = ['-i', video]
  let chain: string
  if (voice) {
    args.push('-i', voice)
    // 旁白先 apad 到片長（sidechaincompress 會在較短輸入結束時停 → 音軌變短、A/V 不同步）
    // [0:a] 既有音（配樂＋素材原音）被旁白壓低，再與旁白混合（旁白為主）
    chain = `[1:a]aresample=48000,aformat=channel_layouts=stereo,volume=${voiceVol},apad=whole_dur=${D},atrim=0:${D},asplit=2[vo1][vo2];` +
      `[0:a]apad=whole_dur=${D},atrim=0:${D}[bed0];` +
      `[bed0][vo1]sidechaincompress=threshold=0.02:ratio=10:attack=15:release=350[bed];` +
      `[bed][vo2]amix=inputs=2:duration=first:dropout_transition=2:normalize=0[mix]`
  } else {
    chain = `[0:a]apad=whole_dur=${D},atrim=0:${D}[mix]`
  }
  // 結尾 0.3s 淡出（尾靜音 gate）→ 最後一段出點要在最後一個字之後留 ≥ 0.4s；loudnorm 會把取樣率拉到 192k，後面一定要 aresample 回 48k
  const fade = dur > 1 ? `afade=t=out:st=${(dur - 0.3).toFixed(3)}:d=0.3` : 'anull'
  let ln = ''
  if (loudnorm) {
    // 兩段式 loudnorm（linear）：先量測整支的 I/TP/LRA/thresh，再用量測值做線性正規化 → 積分響度準確落在 -14
    // （單段式是動態模式，遇到片尾只有配樂的 4s 會把整支拉低到 -15 以下）
    const { execFileAsync, FFMPEG } = await import('./engine/index/tools')
    const { stderr } = await execFileAsync(FFMPEG, ['-hide_banner', '-nostats', ...args, '-filter_complex', `${chain};[mix]loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json[a]`, '-map', '[a]', '-f', 'null', '-'], { maxBuffer: 1024 * 1024 * 32 })
    const m = String(stderr).match(/\{[\s\S]*?"target_offset"[\s\S]*?\}/)
    if (m) {
      const j = JSON.parse(m[0])
      ln = `loudnorm=I=-14:TP=-1.5:LRA=11:measured_I=${j.input_i}:measured_TP=${j.input_tp}:measured_LRA=${j.input_lra}:measured_thresh=${j.input_thresh}:offset=${j.target_offset}:linear=true,`
    } else {
      ln = 'loudnorm=I=-14:TP=-1.5:LRA=11,'
    }
  }
  chain += `;[mix]${ln}aresample=48000,aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,${fade}[a]`
  await runFfmpeg([...args, '-filter_complex', chain, '-map', '0:v', '-map', '[a]', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k', '-ar', '48000', '-movflags', '+faststart', tmp])
  await rm(video, { force: true })
  await rename(tmp, video)
}

async function main() {
  const args = process.argv.slice(2)
  let planPath = ''
  let out = ''
  let covers = ''
  let quality: 'high' | 'medium' = 'high'
  let voice = ''
  let voiceVol = 1.0
  let loudnorm = true
  let jobs = 3
  for (let i = 0; i < args.length; i++) {
    const a = args[i]
    if (a === '--out') out = args[++i]
    else if (a === '--covers') covers = args[++i]
    else if (a === '--quality') quality = args[++i] as any
    else if (a === '--voice') voice = args[++i]
    else if (a === '--voice-vol') voiceVol = parseFloat(args[++i])
    else if (a === '--no-loudnorm') loudnorm = false
    else if (a === '--jobs') jobs = Math.max(1, parseInt(args[++i], 10) || 3)
    else planPath = a
  }
  if (!planPath || !out) {
    console.error('用法: tsx render_plan.mts plan.json --out output.mp4 [--covers dir] [--quality high|medium] [--voice vo.mp3] [--jobs 3]')
    process.exit(2)
  }
  // 環境預檢：沒有 libass 的 ffmpeg 會「渲染成功但字幕全部不見」，一定要先擋下來
  if (!(await hasFilter('ass'))) {
    console.error(`目前的 ffmpeg（${FFMPEG}）沒有 libass，字幕 / 字卡燒不上去。先跑 python3 scripts/doctor.py 看怎麼修（通常是 bash scripts/setup.sh）。`)
    process.exit(1)
  }
  if (!(await access(FONTS_DIR).then(() => true, () => false))) {
    process.stderr.write(`[warn] 字型資料夾不存在：${FONTS_DIR} —— 字幕會退回系統字型。先跑 bash scripts/fetch_fonts.sh\n`)
  }
  const raw = JSON.parse(await readFile(planPath, 'utf-8'))
  const parsed = EditPlanSchema.safeParse(raw)
  if (!parsed.success) {
    console.error('plan.json 不符合 EditPlan schema：')
    for (const issue of parsed.error.issues) console.error(`  - ${issue.path.join('.')}: ${issue.message}`)
    process.exit(1)
  }
  const plan = parsed.data
  const total = plan.segments.reduce((a, s) => a + (s.out - s.in) / (s.speed || 1), 0)
  process.stderr.write(`plan: theme=${plan.theme} / ${plan.segments.length} 段 / ${plan.subtitles.length} 字幕 / ${plan.cards.length} 字卡 / 約 ${total.toFixed(1)}s / ${plan.output.width}x${plan.output.height}\n`)
  await mkdir(dirname(out), { recursive: true })
  let last = ''
  await renderPlan(plan, {
    outPath: out, quality, fontsDir: FONTS_DIR, jobs,
    onProgress: (s, p) => { const line = `  ${s} ${p ?? ''}%`; if (line !== last) { process.stderr.write(line + '\n'); last = line } }
  })
  if (voice || loudnorm) {
    process.stderr.write(`  後製音訊：${voice ? '疊旁白 + duck' : ''}${voice && loudnorm ? ' + ' : ''}${loudnorm ? 'loudnorm -14 LUFS' : ''}\n`)
    await postAudio(out, voice || undefined, voiceVol, loudnorm)
  }
  process.stderr.write(`✓ 成片 ${out}\n`)
  if (covers) {
    await mkdir(covers, { recursive: true })
    const coverFont = resolve(FONTS_DIR, 'NotoSansCJKtc-Black.otf')  // --covers 只是快速預覽；正式封面用 cover.py
    const cs = await makeCovers(out, plan, covers, (await access(coverFont).then(() => true, () => false)) ? coverFont : undefined)
    for (const c of cs) process.stderr.write(`✓ 封面 ${c.aspect}: ${c.path}\n`)
  }
  console.log(JSON.stringify({ video: out, durationSec: +total.toFixed(2) }))
}

main().catch((e) => { console.error('render 失敗:', e?.message ?? e); process.exit(1) })
