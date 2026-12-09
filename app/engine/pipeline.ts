import { basename } from 'path'
import { probeFile } from './index/probe'
import { detectScenes } from './analyze/scenes'
import { scoreHighlights } from './analyze/highlight'
import { detectBeats } from './analyze/beats'
import { transcribeWhisper, type Transcript } from './asr/whisper'
import { hasBinary } from './index/tools'
import { WHISPER } from './index/tools'
import { planEdit, type MaterialSummary, type PlannerInput } from './plan/planner'
import { renderPlan } from './render/ffmpeg'
import { makeCovers } from './cover/cover'
import type { EditPlan } from './plan/schema'

export interface AutoCutInput {
  brief: string
  mode: 'short' | 'long'
  aspect: '9:16' | '1:1' | '16:9'
  videoPaths: string[]
  imagePaths?: string[]
  musicPaths?: string[]
  whisperModelPath?: string // 有的話走本機字幕
  outVideoPath: string
  outCoverDir: string
  /** true = 只做分析 + AI 排片（口述剪輯進時間軸），不渲染；由使用者之後手動匯出 */
  planOnly?: boolean
  onProgress?: (stage: string, pct?: number) => void
}

export interface AutoCutResult {
  plan: EditPlan
  videoPath?: string
  covers: { aspect: string; path: string }[]
}

/** 一鍵自動剪片：分析 → 字幕 → AI 導演排片 → 渲染 → 封面。 */
export async function autoCut(input: AutoCutInput): Promise<AutoCutResult> {
  const log = input.onProgress ?? (() => {})

  // 1. 分析每支影片 → 候選片段
  log('分析素材（鏡頭切點 / 精華評分）', 5)
  const materials: MaterialSummary[] = []
  for (let i = 0; i < input.videoPaths.length; i++) {
    const path = input.videoPaths[i]
    const info = await probeFile(path)
    const scenes = await detectScenes(path).catch(() => [])
    const highlights = await scoreHighlights(path).catch(() => [])
    materials.push({
      id: `M${i + 1}`,
      path,
      kind: '影片',
      durationSec: info.durationSec ?? 0,
      candidates: buildCandidates(scenes, highlights, info.durationSec ?? 0)
    })
    log(`分析素材 ${i + 1}/${input.videoPaths.length}`, 5 + Math.round((i / input.videoPaths.length) * 20))
  }
  for (let i = 0; i < (input.imagePaths?.length ?? 0); i++) {
    const path = input.imagePaths![i]
    materials.push({ id: `IMG${i + 1}`, path, kind: '圖片', durationSec: 3, candidates: [{ start: 0, end: 3, score: 0.5 }] })
  }

  // 2. 節拍（取第一首配樂）
  let beats: number[] | undefined
  if (input.musicPaths?.[0]) {
    log('偵測配樂節拍', 28)
    beats = (await detectBeats(input.musicPaths[0]).catch(() => undefined))?.beats
  }

  // 3. 字幕（有 whisper 模型且本機有 whisper.cpp 才做；否則交由 AI 依畫面補字幕）
  let transcript: Transcript | undefined
  if (input.whisperModelPath && (await hasBinary(WHISPER))) {
    log('語音辨識產生繁中字幕', 32)
    // 對第一支有聲影片轉錄（Phase 1 簡化；Phase 2 針對所有口白）
    const withAudio = input.videoPaths[0]
    transcript = await transcribeWhisper(withAudio, input.whisperModelPath).catch(() => undefined)
  }

  // 4. AI 導演排片
  log('AI 導演規劃剪輯', 40)
  const plannerInput: PlannerInput = {
    brief: input.brief,
    mode: input.mode,
    aspect: input.aspect,
    materials,
    transcript,
    musicPaths: input.musicPaths,
    beats
  }
  const plan = await planEdit(plannerInput)

  // 口述剪輯模式：AI 排完片直接回時間軸，不渲染（使用者手動匯出）
  if (input.planOnly) {
    log('完成（時間軸已就緒）', 100)
    return { plan, covers: [] }
  }

  // 5. 渲染
  log('渲染成片', 55)
  await renderPlan(plan, {
    outPath: input.outVideoPath,
    onProgress: (s, p) => log(s, 55 + Math.round((p ?? 0) * 0.35))
  })

  // 6. 封面
  log('產生封面', 92)
  const covers = await makeCovers(input.outVideoPath, plan, input.outCoverDir)

  log('完成', 100)
  return { plan, videoPath: input.outVideoPath, covers }
}

/** 由場景切點切出候選片段，附上落在該範圍的平均精華分。 */
function buildCandidates(
  scenes: number[],
  highlights: { t: number; score: number }[],
  duration: number
): { start: number; end: number; score: number }[] {
  const cuts = [0, ...scenes.filter((s) => s > 0 && s < duration), duration].sort((a, b) => a - b)
  const out: { start: number; end: number; score: number }[] = []
  for (let i = 0; i < cuts.length - 1; i++) {
    const start = cuts[i]
    const end = cuts[i + 1]
    if (end - start < 0.5) continue
    const inRange = highlights.filter((h) => h.t >= start && h.t < end)
    const score = inRange.length ? inRange.reduce((a, b) => a + b.score, 0) / inRange.length : 0.4
    out.push({ start: Number(start.toFixed(2)), end: Number(end.toFixed(2)), score: Number(score.toFixed(3)) })
  }
  // 若沒偵測到場景（單鏡頭），退化成每 3 秒一段
  if (out.length === 0 && duration > 0) {
    for (let t = 0; t < duration; t += 3) {
      const end = Math.min(t + 3, duration)
      const inRange = highlights.filter((h) => h.t >= t && h.t < end)
      const score = inRange.length ? inRange.reduce((a, b) => a + b.score, 0) / inRange.length : 0.4
      out.push({ start: t, end: Number(end.toFixed(2)), score: Number(score.toFixed(3)) })
    }
  }
  return out.sort((a, b) => b.score - a.score)
}
