// @ts-ignore - opencc-js 無型別宣告
import * as OpenCC from 'opencc-js'

// 簡體 → 繁體（台灣正體，含慣用詞轉換，例如「视频」→「影片」語感）
const converter = OpenCC.Converter({ from: 'cn', to: 'tw' })

/** 將任意中文字串強制轉為台灣繁體。所有進入 EditPlan 的字幕/字卡都應經過此函式。 */
export function toTraditional(text: string): string {
  return converter(text)
}
