import { join } from 'path'
import { mkdtemp, rm } from 'fs/promises'
import { tmpdir } from 'os'
import { runFfmpeg } from '../index/tools'
import { scoreHighlights } from '../analyze/highlight'
import type { EditPlan } from '../plan/schema'

export interface CoverResult {
  aspect: string
  path: string
}

/**
 * 自動封面（Phase 1）：從成片挑一幀（優先 AI 指定時間點，否則挑精華分最高者），
 * 用 FFmpeg drawtext 疊粗體大字標題，輸出 9:16 與 1:1 兩張 PNG。
 */
export async function makeCovers(
  renderedVideo: string,
  plan: EditPlan,
  outDir: string,
  fontFile?: string
): Promise<CoverResult[]> {
  const work = await mkdtemp(join(tmpdir(), 'acs-cover-'))
  try {
    // 決定取幀時間
    let t = plan.cover?.sourceTime ?? 0
    if (t <= 0) {
      const samples = await scoreHighlights(renderedVideo, 1)
      const best = samples.reduce((a, b) => (b.score > a.score ? b : a), samples[0] ?? { t: 0, score: 0 } as any)
      t = best?.t ?? 0
    }

    const title = plan.cover?.title ?? ''
    const results: CoverResult[] = []
    const aspects: { name: string; w: number; h: number }[] = [
      { name: '9x16', w: 1080, h: 1920 },
      { name: '1x1', w: 1080, h: 1080 }
    ]

    for (const a of aspects) {
      const out = join(outDir, `cover-${a.name}.png`)
      const fontSize = Math.round(a.w * 0.09)
      const drawtext = buildDrawText(title, fontSize, a.h, fontFile)
      const vf =
        `scale=${a.w}:${a.h}:force_original_aspect_ratio=increase,crop=${a.w}:${a.h}` +
        (drawtext ? `,${drawtext}` : '')
      await runFfmpeg(['-ss', String(t), '-i', renderedVideo, '-vf', vf, '-frames:v', '1', out])
      results.push({ aspect: a.name, path: out })
    }
    return results
  } finally {
    await rm(work, { recursive: true, force: true }).catch(() => {})
  }
}

function buildDrawText(title: string, fontSize: number, h: number, fontFile?: string): string {
  if (!title.trim()) return ''
  const text = title.replace(/:/g, '\\:').replace(/'/g, '')
  const fontOpt = fontFile ? `fontfile='${fontFile}':` : ''
  // 粗體白字黑邊，置於下方三分之一
  return (
    `drawtext=${fontOpt}text='${text}':fontcolor=white:fontsize=${fontSize}:` +
    `borderw=${Math.round(fontSize * 0.12)}:bordercolor=black:` +
    `x=(w-text_w)/2:y=${Math.round(h * 0.62)}:box=0`
  )
}
