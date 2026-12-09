// tools/analyze.mts — 素材分析：ffprobe + 場景切點 + 精華評分 + 節拍 + 縮圖總覽（contact sheet）
// 讓 Claude（或任何導演）在排片前「看得到、量得到」素材。
//
// 用法（一定要在 app/ 目錄下跑，才找得到 tsx 與 ffmpeg-static）：
//   cd app && npx tsx ../tools/analyze.mts --out /path/analysis.json [--sheets /path/sheets] [--music bgm.mp3] clip1.mp4 clip2.mov ...
//
// 輸出 analysis.json：
//   materials[]: { id, path, kind, durationSec, width, height, fps, hasAudio,
//                  scenes[], candidates[{start,end,score}], sheet }
//   music?: { path, bpm, beats[] }
import { basename, join } from 'path'
import { mkdir, writeFile } from 'fs/promises'
import { probeFile } from '../app/engine/index/probe'
import { detectScenes } from '../app/engine/analyze/scenes'
import { scoreHighlights } from '../app/engine/analyze/highlight'
import { detectBeats } from '../app/engine/analyze/beats'
import { runFfmpeg } from '../app/engine/index/tools'

interface Candidate { start: number; end: number; score: number }

function buildCandidates(scenes: number[], highlights: { t: number; score: number }[], duration: number): Candidate[] {
  const cuts = [0, ...scenes.filter((s) => s > 0 && s < duration), duration].sort((a, b) => a - b)
  const out: Candidate[] = []
  const avg = (s: number, e: number) => {
    const inRange = highlights.filter((h) => h.t >= s && h.t < e)
    return inRange.length ? inRange.reduce((a, b) => a + b.score, 0) / inRange.length : 0.4
  }
  for (let i = 0; i < cuts.length - 1; i++) {
    const s = cuts[i], e = cuts[i + 1]
    if (e - s < 0.5) continue
    out.push({ start: +s.toFixed(2), end: +e.toFixed(2), score: +avg(s, e).toFixed(3) })
  }
  if (out.length === 0 && duration > 0) {
    for (let t = 0; t < duration; t += 3) {
      const e = Math.min(t + 3, duration)
      out.push({ start: t, end: +e.toFixed(2), score: +avg(t, e).toFixed(3) })
    }
  }
  return out.sort((a, b) => b.score - a.score)
}

/** 縮圖總覽：每 step 秒抽一幀，6 欄拼成一張 PNG（給人/Claude 用眼睛看素材內容） */
async function contactSheet(path: string, out: string, durationSec: number): Promise<string> {
  // 目標 ≤ 30 格：step 自動取 max(1, dur/30)
  const step = Math.max(1, Math.ceil(durationSec / 30))
  const cols = 6
  const rows = Math.max(1, Math.ceil(Math.ceil(durationSec / step) / cols))
  await runFfmpeg([
    '-v', 'error', '-i', path,
    '-vf', `fps=1/${step},scale=320:-2,drawtext=text='%{pts\\:hms}':x=6:y=6:fontsize=18:fontcolor=white:box=1:boxcolor=black@0.5,tile=${cols}x${rows}`,
    '-frames:v', '1', out
  ])
  return out
}

async function main() {
  const args = process.argv.slice(2)
  let outPath = ''
  let sheetsDir = ''
  let music = ''
  const files: string[] = []
  for (let i = 0; i < args.length; i++) {
    const a = args[i]
    if (a === '--out') outPath = args[++i]
    else if (a === '--sheets') sheetsDir = args[++i]
    else if (a === '--music') music = args[++i]
    else files.push(a)
  }
  if (!outPath || files.length === 0) {
    console.error('用法: npx tsx ../tools/analyze.mts --out analysis.json [--sheets dir] [--music bgm.mp3] <media...>')
    process.exit(2)
  }
  if (sheetsDir) await mkdir(sheetsDir, { recursive: true })

  const materials: any[] = []
  for (let i = 0; i < files.length; i++) {
    const path = files[i]
    const info = await probeFile(path)
    const id = info.kind === '圖片' ? `IMG${i + 1}` : `M${i + 1}`
    process.stderr.write(`[${i + 1}/${files.length}] ${basename(path)} (${info.kind}, ${info.durationSec?.toFixed(1) ?? '-'}s)\n`)
    const entry: any = { id, path, name: basename(path), ...info, scenes: [], candidates: [] as Candidate[] }
    if (info.kind === '影片') {
      const dur = info.durationSec ?? 0
      const scenes = await detectScenes(path).catch(() => [])
      const highlights = await scoreHighlights(path).catch(() => [])
      entry.scenes = scenes.map((s) => +s.toFixed(2))
      entry.candidates = buildCandidates(scenes, highlights, dur)
      entry.highlightCurve = highlights.map((h) => ({ t: h.t, score: +h.score.toFixed(2) }))
      if (sheetsDir) entry.sheet = await contactSheet(path, join(sheetsDir, `${id}-${basename(path)}.png`), dur).catch(() => undefined)
    } else if (info.kind === '圖片') {
      entry.durationSec = 3
      entry.candidates = [{ start: 0, end: 3, score: 0.5 }]
    }
    materials.push(entry)
  }

  let musicInfo: any
  if (music) {
    process.stderr.write(`[music] ${basename(music)} 節拍偵測…\n`)
    const b = await detectBeats(music).catch(() => undefined)
    const info = await probeFile(music).catch(() => undefined)
    musicInfo = { path: music, durationSec: info?.durationSec, bpm: b?.bpm, beats: b?.beats?.map((x) => +x.toFixed(3)) }
  }

  const result = { generatedAt: new Date().toISOString(), materials, music: musicInfo }
  await writeFile(outPath, JSON.stringify(result, null, 2), 'utf-8')
  process.stderr.write(`✓ 寫出 ${outPath}\n`)
}

main().catch((e) => { console.error('analyze 失敗:', e?.message ?? e); process.exit(1) })
