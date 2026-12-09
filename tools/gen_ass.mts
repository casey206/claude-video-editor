// tools/gen_ass.mts — 用 app 的字幕引擎把 plan.json 產成 .ass（不渲染影片；交給 tools/finish_video.py 燒錄）
//   cd app && npx tsx ../tools/gen_ass.mts plan.json out.ass [theme_override.json] [--wrap]
//   theme_override.json：深度合併進 plan.theme（字級、底框 pad…），不動共用的 tools/styles.json
//   預設把 WrapStyle 改成 2（不自動換行）：一個事件永遠一行 → 不會出現兩行底框互相疊住的色塊；
//   代價是字數要自己控制（直式 0.04H 字級一行約 12 字）。--wrap 保留引擎原本的智慧換行。
import { readFile, writeFile } from 'fs/promises'
import { EditPlanSchema } from '../app/engine/plan/schema'
import { buildAss } from '../app/engine/render/subtitle'

const args = process.argv.slice(2)
const keepWrap = args.includes('--wrap')
const [planPath, outPath, overridePath] = args.filter((a) => a !== '--wrap')
if (!planPath || !outPath) {
  console.error('用法: cd app && npx tsx ../tools/gen_ass.mts plan.json out.ass [theme_override.json] [--wrap]')
  process.exit(2)
}
const plan = EditPlanSchema.parse(JSON.parse(await readFile(planPath, 'utf-8')))
const override = overridePath ? JSON.parse(await readFile(overridePath, 'utf-8')) : undefined
let ass = buildAss(plan, override)
if (!keepWrap) ass = ass.replace('WrapStyle: 0', 'WrapStyle: 2')
await writeFile(outPath, ass, 'utf-8')
console.log(`ass → ${outPath}（theme ${plan.theme}｜${plan.subtitles.length} 字幕 / ${plan.cards.length} 字卡${override ? '｜套用覆寫' : ''}${keepWrap ? '' : '｜不自動換行'}）`)
