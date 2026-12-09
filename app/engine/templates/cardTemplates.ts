/**
 * 字卡範本庫。每個範本對應一組 ASS 樣式參數（Phase 1 靜態），
 * Phase 2 接 Remotion 後，同一個 template id 會再對應動畫效果。
 * 顏色格式為 ASS 的 &HAABBGGRR（BGR 順序）。
 */

export interface CardTemplate {
  id: string
  name: string // 顯示名稱（繁中）
  category: '綜藝' | '質感' | '資訊' | '怪獸' | '強調'
  desc: string
  // ASS 樣式參數
  fontScale: number // 相對於影片高度的字級比例
  primary: string // 文字色
  outline: string // 描邊色
  back: string // 底色（borderStyle=3 時為色塊）
  outlineWidth: number
  borderStyle: 1 | 3 // 1=描邊, 3=色塊底
  bold: boolean
  alignment: 2 | 5 | 8 // 2=下中, 5=正中, 8=上中
  marginVScale: number // 垂直邊距比例
  // UI 預覽用（CSS 色）
  previewBg: string
  previewColor: string
  previewBorder: string
}

export const CARD_TEMPLATES: CardTemplate[] = [
  // ── 綜藝系（台綜/日綜常見）──
  { id: 'variety-yellow', name: '綜藝黃', category: '綜藝', desc: '黃字黑邊，最經典的綜藝哏字卡', fontScale: 0.055, primary: '&H0000FFFF', outline: '&H00000000', back: '&H80000000', outlineWidth: 5, borderStyle: 1, bold: true, alignment: 2, marginVScale: 0.1, previewBg: '#222', previewColor: '#FFE600', previewBorder: '#000' },
  { id: 'variety-shock', name: '驚嚇紅', category: '綜藝', desc: '紅字白邊，驚訝/爆點時刻', fontScale: 0.06, primary: '&H002020E8', outline: '&H00FFFFFF', back: '&H80000000', outlineWidth: 5, borderStyle: 1, bold: true, alignment: 5, marginVScale: 0, previewBg: '#fff', previewColor: '#E82020', previewBorder: '#fff' },
  { id: 'variety-rainbow', name: '彩虹漸層', category: '綜藝', desc: '粉彩感高亮，可愛路線', fontScale: 0.052, primary: '&H00D48CFF', outline: '&H00FFFFFF', back: '&H80000000', outlineWidth: 4, borderStyle: 1, bold: true, alignment: 2, marginVScale: 0.1, previewBg: '#2a2a2a', previewColor: '#FF8CD4', previewBorder: '#fff' },
  { id: 'variety-blue-box', name: '藍底快訊', category: '綜藝', desc: '藍色色塊白字，資訊快報感', fontScale: 0.045, primary: '&H00FFFFFF', outline: '&H00C86400', back: '&H00C86400', outlineWidth: 8, borderStyle: 3, bold: true, alignment: 2, marginVScale: 0.12, previewBg: '#0064C8', previewColor: '#fff', previewBorder: '#0064C8' },
  // ── 質感系 ──
  { id: 'clean-white', name: '極簡白', category: '質感', desc: '純白細邊，乾淨不搶戲', fontScale: 0.042, primary: '&H00FFFFFF', outline: '&H00000000', back: '&H80000000', outlineWidth: 2, borderStyle: 1, bold: false, alignment: 2, marginVScale: 0.09, previewBg: '#444', previewColor: '#fff', previewBorder: '#000' },
  { id: 'cinema', name: '電影感', category: '質感', desc: '細白字置底，紀錄片/電影風', fontScale: 0.038, primary: '&H00E8E8E8', outline: '&H00000000', back: '&H00000000', outlineWidth: 1, borderStyle: 1, bold: false, alignment: 2, marginVScale: 0.06, previewBg: '#111', previewColor: '#E8E8E8', previewBorder: '#111' },
  { id: 'typewriter', name: '打字機', category: '質感', desc: '黑色色塊白字，訪談/旁白', fontScale: 0.042, primary: '&H00FFFFFF', outline: '&H00000000', back: '&H00000000', outlineWidth: 7, borderStyle: 3, bold: false, alignment: 2, marginVScale: 0.1, previewBg: '#000', previewColor: '#fff', previewBorder: '#000' },
  { id: 'neon', name: '霓虹夜', category: '質感', desc: '青色霓虹光暈，夜生活/電音', fontScale: 0.05, primary: '&H00FFFF00', outline: '&H00A06000', back: '&H80000000', outlineWidth: 3, borderStyle: 1, bold: true, alignment: 2, marginVScale: 0.1, previewBg: '#0a0a2a', previewColor: '#00FFFF', previewBorder: '#0060A0' },
  // ── 資訊系 ──
  { id: 'news-bar', name: '新聞跑馬', category: '資訊', desc: '上方紅色新聞條', fontScale: 0.04, primary: '&H00FFFFFF', outline: '&H001414C8', back: '&H001414C8', outlineWidth: 8, borderStyle: 3, bold: true, alignment: 8, marginVScale: 0.05, previewBg: '#C81414', previewColor: '#fff', previewBorder: '#C81414' },
  { id: 'chapter-title', name: '章節標題', category: '資訊', desc: '大字置中，段落開場', fontScale: 0.07, primary: '&H00FFFFFF', outline: '&H00000000', back: '&H80000000', outlineWidth: 6, borderStyle: 1, bold: true, alignment: 5, marginVScale: 0, previewBg: '#333', previewColor: '#fff', previewBorder: '#000' },
  { id: 'price-tag', name: '重點數字', category: '資訊', desc: '黃色色塊黑字，價格/數據', fontScale: 0.055, primary: '&H00000000', outline: '&H0000E6FF', back: '&H0000E6FF', outlineWidth: 8, borderStyle: 3, bold: true, alignment: 5, marginVScale: 0, previewBg: '#FFE600', previewColor: '#000', previewBorder: '#FFE600' },
  { id: 'step-list', name: '步驟教學', category: '資訊', desc: '白底黑字圓角感，教學/食譜', fontScale: 0.045, primary: '&H00000000', outline: '&H00FFFFFF', back: '&H00FFFFFF', outlineWidth: 8, borderStyle: 3, bold: true, alignment: 2, marginVScale: 0.12, previewBg: '#fff', previewColor: '#000', previewBorder: '#fff' },
  // ── 怪獸系（品牌風）──
  { id: 'monster-green', name: '怪獸綠', category: '怪獸', desc: '摩蘇綠色塊＋黑粗字，品牌感', fontScale: 0.05, primary: '&H00000000', outline: '&H0079B47A', back: '&H0079B47A', outlineWidth: 8, borderStyle: 3, bold: true, alignment: 2, marginVScale: 0.11, previewBg: '#7AB479', previewColor: '#000', previewBorder: '#7AB479' },
  { id: 'monster-cream', name: '奶油怪', category: '怪獸', desc: '奶油底黑字，貼紙感', fontScale: 0.05, primary: '&H00000000', outline: '&H00DCEBF2', back: '&H00DCEBF2', outlineWidth: 8, borderStyle: 3, bold: true, alignment: 2, marginVScale: 0.11, previewBg: '#F2EBDC', previewColor: '#000', previewBorder: '#F2EBDC' },
  { id: 'monster-pink', name: '粉怪注目', category: '怪獸', desc: '粉紅色塊白字，可愛強調', fontScale: 0.052, primary: '&H00FFFFFF', outline: '&H00B478F0', back: '&H00B478F0', outlineWidth: 8, borderStyle: 3, bold: true, alignment: 5, marginVScale: 0, previewBg: '#F078B4', previewColor: '#fff', previewBorder: '#F078B4' },
  // ── 強調系 ──
  { id: 'mega-impact', name: '超大衝擊', category: '強調', desc: '滿版特大字，關鍵一句話', fontScale: 0.09, primary: '&H00FFFFFF', outline: '&H00000000', back: '&H80000000', outlineWidth: 8, borderStyle: 1, bold: true, alignment: 5, marginVScale: 0, previewBg: '#000', previewColor: '#fff', previewBorder: '#000' }
]

export function getTemplate(id: string): CardTemplate | undefined {
  return CARD_TEMPLATES.find((t) => t.id === id)
}
