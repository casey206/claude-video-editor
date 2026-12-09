// scripts/preview_cards.mts — 字幕 / 字卡設計預覽：把 subtitles + cards 燒到一張靜態畫面上（所見即所得）
//
//   "$S/scripts/node_modules/.bin/tsx" "$S/scripts/preview_cards.mts" spec.json
//   spec.json = { "output": {"width":1080,"height":1920}, "theme": "pov-red",
//                 "variants": [ { "name": "S1 白字黑邊", "frame": "frames/speaker.png", "out": "S1.png",
//                                 "themeOverride": { "subtitle": {...} },
//                                 "subtitles": [...], "cards": [...] }, ... ] }
//   每個 variant 產一張 PNG（時間都會被設成 0–2s，抓 0.6s 那一幀）。
import { readFile, writeFile, mkdtemp, rm } from 'fs/promises'
import { join, dirname, resolve, isAbsolute } from 'path'
import { tmpdir } from 'os'
import { fileURLToPath } from 'url'
import { buildAss } from './engine/render/subtitle'
import { runFfmpeg } from './engine/index/tools'

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const FONTS_DIR = process.env.VEK_FONTS_DIR ?? resolve(ROOT, 'assets', 'fonts')
const escF = (p: string) => p.replace(/\\/g, '\\\\').replace(/:/g, '\\:').replace(/'/g, "\\'")

async function main() {
  const specPath = process.argv[2]
  if (!specPath) { console.error('用法: tsx preview_cards.mts spec.json'); process.exit(2) }
  const base = dirname(resolve(specPath))
  const spec = JSON.parse(await readFile(specPath, 'utf-8'))
  const abs = (p: string) => (isAbsolute(p) ? p : resolve(base, p))
  const work = await mkdtemp(join(tmpdir(), 'cardprev-'))
  try {
    for (const v of spec.variants) {
      const plan: any = {
        version: 2, brief: v.name, mode: 'short', theme: spec.theme ?? 'pov-red',
        output: { aspect: '9:16', fps: 30, fit: 'crop', ...spec.output },
        segments: [],
        subtitles: (v.subtitles ?? []).map((s: any, i: number) => ({ id: `u${i}`, start: 0, end: 2, style: 'normal', ...s })),
        cards: (v.cards ?? []).map((c: any, i: number) => ({ id: `c${i}`, start: 0, end: 2, animation: 'pop', ...c }))
      }
      const ass = buildAss(plan, v.themeOverride ?? spec.themeOverride)
      const assFile = join(work, `${v.out.replace(/[^\w.-]/g, '_')}.ass`)
      await writeFile(assFile, ass, 'utf-8')
      const out = abs(v.out)
      await runFfmpeg([
        '-loop', '1', '-t', '1', '-i', abs(v.frame),
        '-vf', `scale=${plan.output.width}:${plan.output.height},${v.blur ? 'gblur=sigma=26:steps=2,' : ''}ass='${escF(assFile)}':fontsdir='${escF(FONTS_DIR)}'`,
        '-ss', '0.6', '-frames:v', '1', out
      ])
      process.stderr.write(`✓ ${v.name} → ${out}\n`)
    }
  } finally {
    await rm(work, { recursive: true, force: true }).catch(() => {})
  }
}

main().catch((e) => { console.error('preview 失敗:', e?.message ?? e); process.exit(1) })
