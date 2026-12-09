import { Type } from '@google/genai'
import { generateJson } from '../ai/gemini'
import { toTraditional } from '../asr/opencc'
import { EditPlanSchema, type EditPlan } from './schema'
import type { Transcript } from '../asr/whisper'

/** 每支素材經分析後、要餵給 AI 導演的精簡描述。 */
export interface MaterialSummary {
  id: string
  path: string
  kind: '影片' | '圖片' | '音訊'
  durationSec: number
  // 候選片段：由場景切點切出、附精華評分（AI 從中挑選、排序、裁切）
  candidates: { start: number; end: number; score: number }[]
}

export interface PlannerInput {
  brief: string // 使用者自然語言指令
  mode: 'short' | 'long'
  aspect: '9:16' | '1:1' | '16:9'
  materials: MaterialSummary[]
  transcript?: Transcript // 有口白的影片才有
  musicPaths?: string[] // 可用配樂（使用者自備優先，否則內建 CC0）
  beats?: number[] // 選定配樂的節拍格，供卡點
}

const ASPECT_DIM: Record<string, { w: number; h: number }> = {
  '9:16': { w: 1080, h: 1920 },
  '1:1': { w: 1080, h: 1080 },
  '16:9': { w: 1920, h: 1080 }
}

const SYSTEM = `你是一位專業的短影音／YouTube 影片剪輯導演。
你會收到：使用者的剪輯需求（自然語言）、一批素材及其候選片段與精華評分、口白逐字稿、可用配樂與節拍點。
你的任務是產生一份剪輯計畫（EditPlan JSON），決定：
1. segments：挑選並排序哪些素材的哪一段（in/out 秒數），盡量對齊節拍點做卡點剪輯，短影音節奏快（每段約 1.5~3 秒），長影音可較長。
2. subtitles：根據逐字稿產生字幕（若無口白則依畫面內容補上精簡旁白字幕）。
3. cards：在開場與重點處加入字卡（開場大標題、重點強調卡）。
4. cover：挑一個時間點當封面，並寫一句吸睛標題。

嚴格要求：
- 所有 text 欄位（字幕、字卡、標題）一律使用「繁體中文（台灣用語）」，絕不可出現簡體字。
- in/out 必須落在該素材時長範圍內，且 out > in。
- 緊扣使用者需求挑選畫面與撰寫文案。`

// Gemini 結構化輸出 schema（對應 EditPlanSchema 的可由 AI 決定部分）
const responseSchema = {
  type: Type.OBJECT,
  properties: {
    segments: {
      type: Type.ARRAY,
      items: {
        type: Type.OBJECT,
        properties: {
          materialId: { type: Type.STRING },
          in: { type: Type.NUMBER },
          out: { type: Type.NUMBER },
          reason: { type: Type.STRING }
        },
        required: ['materialId', 'in', 'out']
      }
    },
    subtitles: {
      type: Type.ARRAY,
      items: {
        type: Type.OBJECT,
        properties: {
          start: { type: Type.NUMBER },
          end: { type: Type.NUMBER },
          text: { type: Type.STRING },
          style: { type: Type.STRING } // normal | highlight | title
        },
        required: ['start', 'end', 'text']
      }
    },
    cards: {
      type: Type.ARRAY,
      items: {
        type: Type.OBJECT,
        properties: {
          start: { type: Type.NUMBER },
          end: { type: Type.NUMBER },
          text: { type: Type.STRING },
          kind: { type: Type.STRING }, // opening-title | section-title | emphasis | chapter
          animation: { type: Type.STRING }
        },
        required: ['start', 'end', 'text', 'kind']
      }
    },
    coverTitle: { type: Type.STRING },
    coverSourceTime: { type: Type.NUMBER }
  },
  required: ['segments', 'subtitles', 'coverTitle']
}

interface RawPlan {
  segments: { materialId: string; in: number; out: number; reason?: string }[]
  subtitles: { start: number; end: number; text: string; style?: string }[]
  cards?: { start: number; end: number; text: string; kind: string; animation?: string }[]
  coverTitle: string
  coverSourceTime?: number
}

/** 呼叫 Gemini 產生 EditPlan，並用 zod 驗證 + 強制繁體中文。 */
export async function planEdit(input: PlannerInput): Promise<EditPlan> {
  const dim = ASPECT_DIM[input.aspect]
  const userText = buildPrompt(input)

  const raw = await generateJson<RawPlan>({
    systemInstruction: SYSTEM,
    userText,
    responseSchema
  })

  const matById = new Map(input.materials.map((m) => [m.id, m]))

  const segments = raw.segments
    .map((s, i) => {
      const m = matById.get(s.materialId)
      if (!m) return null
      const inT = clamp(s.in, 0, m.durationSec)
      const outT = clamp(s.out, inT + 0.3, m.durationSec)
      return {
        id: `seg-${String(i + 1).padStart(3, '0')}`,
        src: m.path,
        in: inT,
        out: outT,
        transition: 'cut' as const,
        speed: 1,
        volume: 1,
        reason: s.reason ? toTraditional(s.reason) : undefined
      }
    })
    .filter((s): s is NonNullable<typeof s> => s !== null)

  const subtitles = raw.subtitles.map((s, i) => ({
    id: `sub-${String(i + 1).padStart(3, '0')}`,
    start: s.start,
    end: Math.max(s.end, s.start + 0.3),
    text: toTraditional(s.text),
    style: (['normal', 'highlight', 'title'].includes(s.style ?? '') ? s.style : 'normal') as
      | 'normal'
      | 'highlight'
      | 'title'
  }))

  const cards = (raw.cards ?? []).map((c, i) => ({
    id: `card-${String(i + 1).padStart(3, '0')}`,
    start: c.start,
    end: Math.max(c.end, c.start + 0.5),
    text: toTraditional(c.text),
    kind: (['opening-title', 'section-title', 'emphasis', 'chapter'].includes(c.kind)
      ? c.kind
      : 'emphasis') as 'opening-title' | 'section-title' | 'emphasis' | 'chapter',
    animation: (['pop', 'slide', 'zoom', 'none'].includes(c.animation ?? '')
      ? c.animation
      : 'pop') as 'pop' | 'slide' | 'zoom' | 'none'
  }))

  const plan: EditPlan = {
    version: 2,
    brief: input.brief,
    mode: input.mode,
    theme: 'podcast-clean',
    output: { aspect: input.aspect, width: dim.w, height: dim.h, fps: 30, fit: 'pad' },
    music: input.musicPaths?.[0]
      ? { src: input.musicPaths[0], beats: input.beats, volume: 0.8, duckUnderSpeech: true }
      : undefined,
    segments,
    subtitles,
    cards,
    cover: {
      sourceTime: raw.coverSourceTime ?? 0,
      title: toTraditional(raw.coverTitle),
      aspects: ['9:16', '1:1']
    }
  }

  // 最終以 zod 保證結構正確（消費端可信任）
  return EditPlanSchema.parse(plan)
}

function buildPrompt(input: PlannerInput): string {
  const lines: string[] = []
  lines.push(`【使用者剪輯需求】\n${input.brief}\n`)
  lines.push(`【影片型態】${input.mode === 'short' ? '短影音（節奏快、卡點）' : 'YouTube 長影音'}`)
  lines.push(`【畫面比例】${input.aspect}\n`)
  lines.push('【素材與候選片段】')
  for (const m of input.materials) {
    lines.push(
      `- 素材 ${m.id}（${m.kind}，時長 ${m.durationSec.toFixed(1)}s）候選段：` +
        m.candidates
          .slice(0, 12)
          .map((c) => `[${c.start.toFixed(1)}-${c.end.toFixed(1)}s 分${c.score.toFixed(2)}]`)
          .join(' ')
    )
  }
  if (input.transcript?.lines.length) {
    lines.push('\n【口白逐字稿（繁體）】')
    for (const l of input.transcript.lines.slice(0, 200)) {
      lines.push(`[${l.start.toFixed(1)}-${l.end.toFixed(1)}s] ${l.text}`)
    }
  }
  if (input.beats?.length) {
    lines.push(`\n【配樂節拍點（秒）】${input.beats.slice(0, 60).map((b) => b.toFixed(2)).join(', ')} …`)
  }
  return lines.join('\n')
}

function clamp(v: number, lo: number, hi: number): number {
  return Math.max(lo, Math.min(hi, v))
}
