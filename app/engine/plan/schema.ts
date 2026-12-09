import { z } from 'zod'

/**
 * EditPlan：整個 pipeline 的中樞資料結構。
 * AI 導演（Gemini）產生它、渲染引擎（FFmpeg/Remotion）消費它、
 * 編輯器 UI 修改它後只重渲染受影響的片段。
 */

export const AspectSchema = z.enum(['9:16', '1:1', '16:9'])

export const SegmentSchema = z.object({
  id: z.string(),
  src: z.string(), // 素材檔絕對路徑
  in: z.number().min(0), // 入點（秒，對齊節拍/場景切點）
  out: z.number().min(0), // 出點（秒）
  transition: z.enum(['cut', 'fade']).default('cut'),
  speed: z.number().min(0.5).max(2).default(1), // 變速（匯出用 setpts+atempo，預覽用 playbackRate）
  volume: z.number().min(0).max(2).default(1), // 片段自身音量
  score: z.number().min(0).max(1).optional(), // 精華評分（除錯用）
  reason: z.string().optional() // AI 選這段的理由（繁中，除錯/編輯器顯示用）
})

export const WordSchema = z.object({
  w: z.string(), // 詞（繁體中文）
  t: z.number(), // 出現時間（秒）
  d: z.number().optional() // 持續時間（秒）
})

export const SubtitleSchema = z.object({
  id: z.string(),
  start: z.number(),
  end: z.number(),
  text: z.string(), // 必為繁體中文（Whisper 輸出經 OpenCC 轉換）
  words: z.array(WordSchema).optional(), // 逐字時間戳（Phase 2 彈跳字幕用）
  style: z.enum(['normal', 'highlight', 'title', 'takeover']).default('normal'), // takeover = 取代字幕的放大句（同位置、同時間）
  variant: z.string().optional(), // takeover 的樣式名（theme.takeover 的 key：big / yellow / red / number）
  template: z.string().optional(), // 舊：字卡範本 id
  emphasis: z.array(z.string()).optional(), // 關鍵字強調：這些詞變色（theme.subtitle.emphasis_color）
  sub: z.string().optional() // 副字幕：英文翻譯 / 來源 / 補充（小一號放主字幕下方）
})

export const CardKindSchema = z.enum([
  // 新（tools/styles.json 的 card_kinds）
  'hook-header', 'title', 'emphasis', 'footnote', 'chip', 'name-tag', 'chapter', 'banner', 'series',
  'list', 'quote', 'counter', 'lower-third', 'insert',
  // 舊
  'opening-title', 'section-title'
])

export const CardSchema = z.object({
  id: z.string(),
  start: z.number(),
  end: z.number(),
  text: z.string(), // 字卡文字（繁體中文）
  kind: CardKindSchema,
  animation: z.enum(['pop', 'slide', 'zoom', 'stamp', 'none']).default('pop'),
  template: z.string().optional(), // 舊：字卡範本 id（variety-yellow…），仍相容
  sub: z.string().optional(), // 副行（ft. 誰 / 英文）
  emphasis: z.array(z.string()).optional(),
  // 逐卡覆寫 theme 預設（都可省略）
  color: z.string().optional(), // 文字色 #RRGGBB
  box: z.string().nullable().optional(), // 底框色；null = 取消底框
  stroke: z.string().nullable().optional(), // 描邊色；null = 不描邊（高級感小標靠陰影浮出來就好）
  stroke_w: z.number().optional(), // 描邊粗細（字高的比例）
  font: z.string().optional(), // styles.json fonts 的 key（rounded / gothic-black / marker…）
  italic: z.boolean().optional(),
  size: z.number().optional(), // ≤0.5 = 畫布高比例；>0.5 = 相對 theme 預設的倍率
  pos: z.enum(['top', 'center', 'bottom']).optional(),
  align: z.enum(['left', 'center', 'right']).optional(),
  margin: z.number().optional(), // 離 pos 那一邊的比例
  spacing: z.number().optional(), // 字距（字高的比例）；寬字距 = 編輯感的小標
  shadow: z.number().optional(), // 陰影大小（字高的比例）；無底框的小字靠這個浮出來
  opacity: z.number().optional(), // 整張卡的不透明度
  label: z.string().optional(), // 小標籤（貼在字卡上方 / 下方的小 pill）
  rotate: z.number().optional(), // 旋轉角度（度，正 = 順時針）
  items: z.array(z.string()).optional(), // kind=list 用：清單項目
  active: z.number().int().optional(), // kind=list / insert 用：目前亮起的項目索引
  bg: z.enum(['dim', 'blur', 'black']).optional() // kind=insert 用：背景處理
})

export const MusicSchema = z.object({
  src: z.string(),
  bpm: z.number().optional(),
  beats: z.array(z.number()).optional(), // 節拍時間點（秒）
  volume: z.number().min(0).max(1).default(0.8),
  duckUnderSpeech: z.boolean().default(true) // 有口白時自動壓低音樂
})

export const CoverSchema = z.object({
  sourceTime: z.number(), // 從成片的哪個時間點取幀
  title: z.string(), // 封面標題（繁體中文）
  aspects: z.array(AspectSchema).default(['9:16', '1:1'])
})

export const EditPlanSchema = z.object({
  version: z.literal(2),
  brief: z.string(), // 使用者的自然語言剪輯指令（原文保留）
  mode: z.enum(['short', 'long']), // 短影音 / YT 長影音
  theme: z.string().default('podcast-clean'), // tools/styles.json 的 theme：podcast-clean | pov-red | vlog-pop | bilingual-doc | soft-box | cinema-serif
  output: z.object({
    aspect: AspectSchema,
    width: z.number().int(),
    height: z.number().int(),
    fps: z.number().default(30),
    /** 素材比例與輸出不同時的處理：pad=黑邊（舊行為）、crop=放大裁切滿版、blur=模糊放大當背景（Shorts 標準做法） */
    fit: z.enum(['pad', 'crop', 'blur']).default('pad')
  }),
  music: MusicSchema.optional(),
  segments: z.array(SegmentSchema),
  subtitles: z.array(SubtitleSchema),
  cards: z.array(CardSchema).default([]),
  cover: CoverSchema.optional()
})

export type EditPlan = z.infer<typeof EditPlanSchema>
export type Segment = z.infer<typeof SegmentSchema>
export type Subtitle = z.infer<typeof SubtitleSchema>
export type Card = z.infer<typeof CardSchema>
