import type { EditPlan, Subtitle, Card } from '../plan/schema'
import stylesJson from '../../../tools/styles.json'

/**
 * 由 EditPlan 的 subtitles + cards 產生 ASS 字幕檔內容 —— 風格由 tools/styles.json 的 theme 決定。
 *
 * - 字幕：主字幕 + 可選副字幕（sub：英文 / 來源），關鍵字強調（emphasis: [...] → 變色 / 放大）
 * - 字卡：kind = hook-header | title | emphasis | footnote | chip | name-tag | chapter | banner | series
 *         每張可覆寫 color / box / size / pos / align / italic；pop 類字卡帶落地彈跳
 * - 舊欄位（style: highlight/title、kind: opening-title…、template: variety-yellow…）仍相容
 *
 * 字型：ffmpeg 的 ass filter 要帶 fontsdir=kit/assets/fonts（render/ffmpeg.ts 已處理），
 *       樣式表裡的 Fontname 用 styles.json 的 family 名稱。
 */

type AnyStyle = Record<string, any>
const STYLES: any = stylesJson
export const THEMES: Record<string, any> = STYLES.themes
export const DEFAULT_THEME = 'podcast-clean'

// ── 舊欄位相容 ──
const LEGACY_KIND: Record<string, string> = {
  'opening-title': 'title', 'section-title': 'chapter', chapter: 'chapter', emphasis: 'emphasis'
}
const LEGACY_TEMPLATE: Record<string, AnyStyle> = {
  'variety-yellow': { color: '#FFE600', stroke: '#000000' },
  'variety-shock': { color: '#E82020', stroke: '#FFFFFF', pos: 'center' },
  'variety-rainbow': { color: '#FF8CD4', stroke: '#FFFFFF' },
  'variety-blue-box': { color: '#FFFFFF', box: '#0064C8' },
  'clean-white': { color: '#FFFFFF', stroke: '#000000', size: 0.042 },
  cinema: { color: '#E8E8E8', stroke: '#000000', size: 0.038 },
  typewriter: { color: '#FFFFFF', box: '#000000' },
  neon: { color: '#00FFFF', stroke: '#0060A0' },
  'news-bar': { color: '#FFFFFF', box: '#C81414', pos: 'top' },
  'chapter-title': { kind: 'chapter' },
  'price-tag': { color: '#000000', box: '#FFE600', pos: 'center' },
  'step-list': { color: '#000000', box: '#FFFFFF' },
  'monster-green': { color: '#000000', box: '#7AB479' },
  'monster-cream': { color: '#000000', box: '#F2EBDC' },
  'monster-pink': { color: '#FFFFFF', box: '#F078B4', pos: 'center' },
  'mega-impact': { kind: 'emphasis' }
}

// ── 顏色 ──
function hexToAss(hex: string, alpha = 1): string {
  const h = hex.replace('#', '').padStart(6, '0')
  const r = h.slice(0, 2), g = h.slice(2, 4), b = h.slice(4, 6)
  const a = Math.round((1 - Math.max(0, Math.min(1, alpha))) * 255).toString(16).padStart(2, '0').toUpperCase()
  return `&H${a}${b}${g}${r}`.toUpperCase()
}

function fontFamily(key: string): string {
  return STYLES.fonts[key]?.family ?? STYLES.fonts.rounded.family
}

function alignmentCode(anchor: string, align: string): number {
  const row = anchor === 'top' ? 7 : anchor === 'center' ? 4 : 1
  const col = align === 'left' ? 0 : align === 'right' ? 2 : 1
  return row + col
}

/** 把一個樣式物件轉成 ASS Style 行。 */
function styleLine(name: string, st: AnyStyle, W: number, H: number): string {
  const fs = Math.round((st.size ?? 0.04) * H)
  const font = fontFamily(st.font ?? 'rounded')
  const weight = STYLES.fonts[st.font ?? 'rounded']?.weight ?? 700
  const bold = weight >= 700 ? -1 : 0
  const italic = st.italic ? -1 : 0
  const opacity = st.opacity ?? 1
  const primary = hexToAss(st.color ?? '#FFFFFF', opacity)
  const useBox = !!st.box
  // 底框用 BorderStyle 4（libass）：整個事件只畫「一個矩形」（BackColour），Outline 當內距 —— 變色字、英文字、兩行字都還是一整條框。
  // BorderStyle 3 會替每段不同樣式／字型的字各畫一塊框：半透明框交疊處變深（一格一格的方塊），英文字段上下緣也會高低不齊。
  const borderStyle = useBox ? 4 : 1
  const outlinePx = useBox ? +((st.pad ?? 0.4) * fs).toFixed(2) : +((st.stroke === null ? 0 : st.stroke_w ?? 0.1) * fs).toFixed(2)
  const outlineCol = useBox ? hexToAss(st.box, 0) : hexToAss(st.stroke ?? '#000000', st.stroke === null ? 0 : opacity) // BS4 的字外框要全透明，否則每個字多一圈深色
  const backCol = useBox ? hexToAss(st.box, st.box_alpha ?? 1) : hexToAss('#000000', (st.shadow ? 0.55 : 0) * opacity)
  const shadowPx = useBox ? 0 : +((st.shadow ?? 0) * fs).toFixed(2)
  const anchor = st.anchor ?? 'bottom'
  const align = st.align ?? 'center'
  const an = alignmentCode(anchor, align)
  const marginV = anchor === 'center' ? 0 : Math.round((st.margin ?? 0.08) * H)
  const marginL = align === 'left' ? Math.round(0.045 * W) : Math.round(0.04 * W)
  const marginR = align === 'right' ? Math.round(0.045 * W) : Math.round(0.04 * W)
  const spacing = +((st.spacing ?? 0) * fs).toFixed(2) // 字距（字高比例）：寬字距＝編輯感的小標
  return `Style: ${name},${font},${fs},${primary},${primary},${outlineCol},${backCol},${bold},${italic},0,0,100,100,${spacing},0,${borderStyle},${outlinePx},${shadowPx},${an},${marginL},${marginR},${marginV},1`
}

function toAssTime(sec: number): string {
  const s = Math.max(0, sec)
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  const ss = Math.floor(s % 60)
  const cs = Math.round((s - Math.floor(s)) * 100)
  return `${h}:${String(m).padStart(2, '0')}:${String(ss).padStart(2, '0')}.${String(cs).padStart(2, '0')}`
}

function escapeText(t: string): string {
  return t.replace(/\r?\n/g, '\\N').replace(/\{/g, '（').replace(/\}/g, '）')
}

/** emoji 用 Noto Emoji（單色）畫：libass 沒有 fontconfig 時不會自動 fallback，得明寫 \fn。 */
const EMOJI_RE = /(\p{Extended_Pictographic}(?:\uFE0F|\u200D\p{Extended_Pictographic})*)+/gu
function wrapEmoji(text: string, family: string): string {
  return text.replace(EMOJI_RE, (m) => `{\\fnNoto Emoji}${m}{\\fn${family}}`)
}

/** 關鍵字強調：把 emphasis 陣列裡的詞包成變色 / 放大的 override。 */
function applyEmphasis(text: string, words: string[] | undefined, color: string, scale: number, baseFs: number): string {
  if (!words?.length) return text
  let out = text
  const c = hexToAss(color)
  const fs = Math.round(baseFs * (scale || 1))
  for (const w of words) {
    if (!w) continue
    const tag = `{\\c${c}\\fs${fs}}${w}{\\r}`
    out = out.split(w).join(tag)
  }
  return out
}

function resolveCardStyle(theme: any, card: Card): { kind: string; st: AnyStyle; custom: boolean } {
  let kind = LEGACY_KIND[card.kind] ?? card.kind
  let overrides: AnyStyle = {}
  if (card.template && LEGACY_TEMPLATE[card.template]) {
    const l = LEGACY_TEMPLATE[card.template]
    if (l.kind) kind = l.kind
    overrides = { ...l }
    delete overrides.kind
  }
  const base = theme.cards[kind] ?? theme.cards.emphasis
  const c: any = card
  const o: AnyStyle = { ...overrides }
  if (c.color) o.color = c.color
  if (c.box !== undefined) o.box = c.box
  if (c.stroke !== undefined) o.stroke = c.stroke          // null = 不描邊
  if (c.stroke_w !== undefined) o.stroke_w = c.stroke_w
  if (c.spacing !== undefined) o.spacing = c.spacing        // 字距（字高比例）
  if (c.shadow !== undefined) o.shadow = c.shadow           // 陰影（字高比例）
  if (c.opacity !== undefined) o.opacity = c.opacity
  if (c.font) o.font = c.font
  if (c.italic !== undefined) o.italic = c.italic
  if (c.pos) o.anchor = c.pos
  if (c.align) o.align = c.align
  if (c.margin !== undefined) o.margin = c.margin
  if (c.size !== undefined) o.size = c.size <= 0.5 ? c.size : base.size * c.size // ≤0.5 視為絕對比例，否則視為倍率
  const custom = Object.keys(o).length > 0
  return { kind, st: { ...base, ...o }, custom }
}

function deepMerge(a: any, b: any): any {
  if (!b || typeof b !== 'object' || Array.isArray(b)) return b === undefined ? a : b
  const out: any = { ...(a ?? {}) }
  for (const k of Object.keys(b)) out[k] = deepMerge(a?.[k], b[k])
  return out
}

export function buildAss(plan: EditPlan, themeOverride?: any): string {
  const { width: W, height: H } = plan.output
  const themeName = (plan as any).theme && THEMES[(plan as any).theme] ? (plan as any).theme : DEFAULT_THEME
  const theme = themeOverride ? deepMerge(THEMES[themeName], themeOverride) : THEMES[themeName]

  const styles: string[] = []
  const events: string[] = []

  // ── 字幕樣式 ──
  const subSt = theme.subtitle
  styles.push(styleLine('subtitle', subSt, W, H))
  // 舊 style=title / highlight 相容
  styles.push(styleLine('subtitle-title', { ...theme.cards.title }, W, H))
  styles.push(styleLine('subtitle-highlight', { ...subSt, color: subSt.emphasis_color ?? '#FFE600' }, W, H))
  const mainFs = Math.round(subSt.size * H)
  const secondSt = theme.sub ?? { ...subSt, size: subSt.size * 0.65 }
  const secondFs = Math.round(secondSt.size * H)
  const gapPx = Math.round((secondSt.gap ?? 0.006) * H)
  const mainMarginPx = subSt.anchor === 'center' ? 0 : Math.round((subSt.margin ?? 0.08) * H)
  const secondMargin = subSt.anchor === 'top' ? mainMarginPx + mainFs + gapPx : Math.max(8, mainMarginPx - secondFs - gapPx)
  styles.push(styleLine('subtitle-sub', { ...secondSt, anchor: subSt.anchor === 'top' ? 'top' : 'bottom', margin: secondMargin / H, align: subSt.align ?? 'center' }, W, H))

  // takeover：「取代字幕的放大句」—— 跟字幕同一個位置、同一段時間，但放大 / 變色（百靈果「我們一定要先下手為強」、HOOK「因為只剩15分鐘了」）
  const takeovers: Record<string, AnyStyle> = theme.takeover ?? {}
  for (const [k, tst] of Object.entries(takeovers)) styles.push(styleLine(`takeover-${k}`, { ...subSt, ...tst }, W, H))

  for (const s of plan.subtitles) {
    const sAny: any = s
    let styleName = s.style === 'title' ? 'subtitle-title' : s.style === 'highlight' ? 'subtitle-highlight' : 'subtitle'
    let tSt: AnyStyle | null = null
    if ((s as any).style === 'takeover') {
      const variant = sAny.variant && takeovers[sAny.variant] ? sAny.variant : Object.keys(takeovers)[0]
      if (variant) { styleName = `takeover-${variant}`; tSt = { ...subSt, ...takeovers[variant] } }
    }
    // takeover 太長就縮：超過 8 個字（不含空白）按比例縮小，保證不碰左右邊
    const nChars = String(s.text).replace(/\s/g, '').length
    const shrink = tSt && nChars > 8 ? Math.max(0.55, 8 / nChars) : 1
    const fs = tSt ? Math.round((tSt.size ?? subSt.size) * H * shrink) : styleName === 'subtitle-title' ? Math.round(theme.cards.title.size * H) : mainFs
    const subFamily = fontFamily(tSt ? (tSt.font ?? 'rounded') : styleName === 'subtitle-title' ? (theme.cards.title.font ?? 'rounded') : (subSt.font ?? 'rounded'))
    if (tSt) {
      // takeover 用字卡式彈入
      const pop = tSt.pop === false ? `{\\fad(40,30)}` : `{\\fad(40,30)\\fscx86\\fscy86\\t(0,100,\\fscx103\\fscy103)\\t(100,160,\\fscx100\\fscy100)}`
      let ttext = (shrink < 1 ? `{\\fs${fs}}` : '') + wrapEmoji(applyEmphasis(escapeText(s.text), sAny.emphasis, tSt.emphasis_color ?? subSt.emphasis_color ?? '#FFE600', 1, fs), subFamily)
      if (sAny.sub) ttext += `\\N{\\fs${Math.round(fs * 0.45)}}${wrapEmoji(escapeText(sAny.sub), subFamily)}`
      events.push(`Dialogue: 0,${toAssTime(s.start)},${toAssTime(s.end)},${styleName},,0,0,0,,${pop}${ttext}`)
      continue
    }
    let text = wrapEmoji(applyEmphasis(escapeText(s.text), sAny.emphasis, subSt.emphasis_color ?? '#FFE600', subSt.emphasis_scale ?? 1, fs), subFamily)
    // 副字幕（英文 / 來源）併在同一事件用 \N 接在主字幕下方 —— 分成兩個事件會被 libass 的碰撞避讓推到上面
    if (sAny.sub) text += `\\N{\\fs${secondFs}\\alpha&H${Math.round((1 - (secondSt.opacity ?? 1)) * 255).toString(16).padStart(2, '0')}&}${wrapEmoji(escapeText(sAny.sub), subFamily)}`
    events.push(`Dialogue: 0,${toAssTime(s.start)},${toAssTime(s.end)},${styleName},,0,0,0,,{\\fad(40,30)}${text}`)
  }

  // ── 字卡 ──
  const cardStyleNames = new Set<string>()
  const ensureStyle = (name: string, st: AnyStyle) => {
    if (!cardStyleNames.has(name)) {
      cardStyleNames.add(name)
      styles.push(styleLine(name, st, W, H))
    }
  }
  const subLine = (st: AnyStyle, text: string, family: string) => {
    const fs = Math.round((st.size ?? 0.05) * H * (st.sub_scale ?? 0.6))
    const fn = st.sub_font ? `\\fn${fontFamily(st.sub_font)}` : ''
    const col = st.sub_color ? `\\c${hexToAss(st.sub_color)}` : ''
    return `\\N{\\fs${fs}${fn}${col}}${wrapEmoji(escapeText(text), family)}`
  }

  // 全幅壓暗層（insert 插卡 / bg=dim|black|blur 都會鋪一層）：ASS 向量矩形，layer 0 在文字下
  const dimStyleName = 'card-dim'
  const pushDim = (t0: string, t1: string, alpha: number, color = '#000000') => {
    if (!cardStyleNames.has(dimStyleName)) {
      cardStyleNames.add(dimStyleName)
      styles.push(`Style: ${dimStyleName},Arial,20,${hexToAss(color, 1)},${hexToAss(color, 1)},${hexToAss(color, 1)},${hexToAss(color, 1)},0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1`)
    }
    const a = Math.round((1 - alpha) * 255).toString(16).padStart(2, '0').toUpperCase()
    events.push(`Dialogue: 0,${t0},${t1},${dimStyleName},,0,0,0,,{\\an7\\pos(0,0)\\1a&H${a}&\\fad(120,120)\\p1}m 0 0 l ${W} 0 ${W} ${H} 0 ${H}{\\p0}`)
  }

  for (const c of plan.cards) {
    const cAny: any = c
    const { kind, st, custom } = resolveCardStyle(theme, c)
    const name = custom ? `card-${c.id}` : `card-${kind}`
    const t0 = toAssTime(c.start), t1 = toAssTime(c.end)
    const cardFamily = fontFamily(st.font ?? 'rounded')

    // 插卡（insert）：畫面壓暗 / 模糊（模糊由 render 端 gblur 做），文字獨占畫面；可以是大字、清單、引言、數字
    if (kind === 'insert') {
      const bg = cAny.bg ?? st.bg ?? 'dim'
      if (bg === 'black') pushDim(t0, t1, 0.92)
      else if (bg === 'blur') pushDim(t0, t1, st.dim_alpha ?? 0.35)
      else pushDim(t0, t1, st.dim_alpha ?? 0.62)
      if (Array.isArray(cAny.items) && cAny.items.length) {
        const step = (st.size ?? 0.042) * (st.line_gap ?? 2.0)
        const total = step * (cAny.items.length - 1)
        cAny.items.forEach((item: string, i: number) => {
          const isActive = cAny.active === undefined || i === cAny.active
          const base = isActive ? st : { ...st, ...(st.inactive ?? { color: '#9A9A9A', box: null, stroke: null }) }
          const sname = `${name}-${c.id}-${i}${isActive ? 'on' : 'off'}`
          ensureStyle(sname, { ...base, anchor: 'top', margin: 0.5 - total / 2 - (st.size ?? 0.042) * 0.6 + i * step })
          const delay = Math.round(i * (st.stagger_ms ?? 90))
          events.push(`Dialogue: 1,${t0},${t1},${sname},,0,0,0,,{\\fad(60,50)\\alpha&HFF&\\t(${delay},${delay + 120},\\alpha&H00&)}${wrapEmoji(escapeText(item), cardFamily)}`)
        })
        if (cAny.label) {
          const lname = `${name}-${c.id}-lbl`
          ensureStyle(lname, { font: st.label_font ?? 'rounded', size: st.label_size ?? (st.size ?? 0.042) * 0.7, color: st.label_color ?? '#FFE600', box: null, stroke: null, anchor: 'top', margin: 0.5 - total / 2 - (st.size ?? 0.042) * 0.6 - (st.label_gap ?? 0.11) })
          events.push(`Dialogue: 1,${t0},${t1},${lname},,0,0,0,,{\\fad(60,50)}${wrapEmoji(escapeText(String(cAny.label)), cardFamily)}`)
        }
        continue
      }
      ensureStyle(name, { ...st, anchor: st.anchor ?? 'center' })
      let itext = wrapEmoji(applyEmphasis(escapeText(c.text), cAny.emphasis, cAny.emphasis_color ?? st.emphasis_color ?? '#FFE600', 1, Math.round((st.size ?? 0.07) * H)), cardFamily)
      if (cAny.sub) itext += subLine(st, cAny.sub, cardFamily)
      const rot = cAny.rotate ?? st.rotate
      events.push(`Dialogue: 1,${t0},${t1},${name},,0,0,0,,{\\fad(80,60)\\fscx90\\fscy90\\t(0,140,\\fscx100\\fscy100)${rot ? `\\frz${-rot}` : ''}}${itext}`)
      if (cAny.label) {
        const lname = `${name}-lbl`
        ensureStyle(lname, { font: st.label_font ?? 'rounded', size: st.label_size ?? (st.size ?? 0.07) * 0.38, color: st.label_color ?? '#FFE600', box: st.label_box ?? null, stroke: null, anchor: 'top', margin: 0.5 - (st.size ?? 0.07) * (String(c.text).split(/\\n|\n/).length * 0.62) - (st.label_gap ?? 0.06) })
        events.push(`Dialogue: 1,${t0},${t1},${lname},,0,0,0,,{\\fad(60,50)}${wrapEmoji(escapeText(String(cAny.label)), cardFamily)}`)
      }
      continue
    }

    // 清單卡：items 疊成一欄，active 那一項用主樣式，其餘用 inactive 覆寫
    if (kind === 'list' && Array.isArray(cAny.items)) {
      const inactive = { ...st, ...(st.inactive ?? { box: '#000000', box_alpha: 0.55, color: '#FFFFFF' }) }
      const step = (st.size ?? 0.034) * (st.line_gap ?? 1.9)
      cAny.items.forEach((item: string, i: number) => {
        const isActive = i === (cAny.active ?? -1)
        const base = isActive ? st : inactive
        const margin = (st.margin ?? 0.12) + i * step
        const sname = `${name}-${i}-${isActive ? 'on' : 'off'}`
        ensureStyle(sname, { ...base, margin })
        const pop = isActive && st.pop ? `{\\fad(50,40)\\fscx90\\fscy90\\t(0,110,\\fscx103\\fscy103)\\t(110,180,\\fscx100\\fscy100)}` : `{\\fad(60,50)}`
        events.push(`Dialogue: 1,${t0},${t1},${sname},,0,0,0,,${pop}${wrapEmoji(escapeText(item), cardFamily)}`)
      })
      continue
    }

    ensureStyle(name, st)
    const rot = cAny.rotate ?? st.rotate
    // 進場動畫：卡片自己的 animation 優先，沒給就沿用 theme 的 st.pop（舊行為）
    // schema 的 default 是 'pop'，所以只有「明確指定成非 pop」才算覆寫；其餘沿用 theme 的 st.pop（不動既有專案）
    const anim = (c.animation && c.animation !== 'pop' ? c.animation : st.pop ? 'pop' : 'none') as string
    const land = rot ? `\\frz${-rot}` : ''
    let tags =
      anim === 'zoom'
        ? `\\fad(40,45)\\fscx55\\fscy55\\t(0,160,\\fscx100\\fscy100)`
        : anim === 'stamp'
          ? `\\fad(0,45)\\fscx155\\fscy155\\frz${-(rot ?? 0) - 11}\\t(0,95,\\fscx100\\fscy100\\frz${-(rot ?? 0)})`
          : anim === 'slide'
            ? `\\fad(0,45)\\fscx118\\fscy88\\t(0,120,\\fscx100\\fscy100)`
            : anim === 'pop'
              ? `\\fad(50,40)\\fscx82\\fscy82\\t(0,110,\\fscx104\\fscy104)\\t(110,180,\\fscx100\\fscy100)`
              : `\\fad(60,50)`
    if (anim !== 'stamp' && land) tags += land
    let text = escapeText(c.text)
    if (kind === 'quote' && !/^[「『"]/.test(text)) text = `「${text}」`
    if (cAny.emphasis?.length) text = applyEmphasis(text, cAny.emphasis, cAny.emphasis_color ?? st.emphasis_color ?? subSt.emphasis_color ?? '#FFE600', 1, Math.round((st.size ?? 0.05) * H))
    text = wrapEmoji(text, cardFamily)
    if (cAny.sub) text += subLine(st, cAny.sub, cardFamily)
    events.push(`Dialogue: 1,${t0},${t1},${name},,0,0,0,,{${tags}}${text}`)

    // 小標籤（label）：獨立事件、獨立樣式，貼在主字卡上方（top）或下方（bottom）
    const label = cAny.label ?? st.label
    if (label) {
      const lfs = (st.label_size ?? (st.size ?? 0.05) * 0.42)
      const lines = String(c.text).split(/\\n|\n/).length + (cAny.sub ? 0.6 : 0)
      const titleH = (st.size ?? 0.05) * 1.25 * lines + (st.box ? (st.pad ?? 0.4) * (st.size ?? 0.05) * 0.9 : 0)
      const anchor = st.anchor ?? 'top'
      const gap = st.label_gap ?? 0.012
      const lmargin = anchor === 'top'
        ? Math.max(0.015, (st.margin ?? 0.08) - lfs * 1.35 - gap)
        : anchor === 'bottom' ? (st.margin ?? 0.08) + titleH + gap : 0.5 + titleH / 2 + gap
      const lst: AnyStyle = {
        font: st.label_font ?? 'rounded', size: lfs, color: st.label_color ?? '#FFFFFF',
        box: st.label_box === undefined ? '#111111' : st.label_box, box_alpha: st.label_box_alpha ?? 0.92, pad: 0.5,
        stroke: st.label_stroke ?? null, stroke_w: 0.08, italic: false,
        anchor: anchor === 'center' ? 'top' : anchor, align: st.align ?? 'center', margin: lmargin
      }
      const lname = `${name}-label`
      ensureStyle(lname, lst)
      events.push(`Dialogue: 2,${t0},${t1},${lname},,0,0,0,,{\\fad(60,50)}${wrapEmoji(escapeText(String(label)), fontFamily(lst.font))}`)
    }
  }

  const header = `[Script Info]
ScriptType: v4.00+
PlayResX: ${W}
PlayResY: ${H}
WrapStyle: 0
ScaledBorderAndShadow: yes
; theme: ${themeName}

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
${styles.join('\n')}

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text`

  return `${header}\n${events.join('\n')}\n`
}

/** 舊 API 相容：以前 UI 會列字卡範本；現在回傳 theme 的 card kinds。 */
export const CARD_TEMPLATES = Object.keys(STYLES.card_kinds).map((id) => ({ id, name: id, desc: STYLES.card_kinds[id] }))

/** 需要影像模糊的插卡時段（render 端用 gblur enable）。 */
export function blurRanges(plan: EditPlan): Array<[number, number]> {
  const theme = THEMES[(plan as any).theme] ?? THEMES[DEFAULT_THEME]
  const out: Array<[number, number]> = []
  for (const c of plan.cards as any[]) {
    if (c.kind !== 'insert') continue
    const bg = c.bg ?? theme.cards?.insert?.bg ?? 'dim'
    if (bg === 'blur') out.push([c.start, c.end])
  }
  return out
}
