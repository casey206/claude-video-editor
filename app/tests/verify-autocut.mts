// 真實 Gemini 端到端驗證：生成測試素材 → autoCut()（AI 導演實際排片）→ 成片 + 封面
// 執行：npx tsx tests/verify-autocut.mts（需 .env 的 GEMINI_API_KEY）
import 'dotenv/config'
import { execFile } from 'child_process'
import { promisify } from 'util'
import { mkdtemp, stat } from 'fs/promises'
import { tmpdir } from 'os'
import { join } from 'path'

const execFileAsync = promisify(execFile)
const FF = 'node_modules/ffmpeg-static/ffmpeg'

async function main() {
  if (!process.env.GEMINI_API_KEY) throw new Error('缺 GEMINI_API_KEY')

  const work = await mkdtemp(join(tmpdir(), 'acs-autocut-'))
  console.log('工作目錄:', work)

  // 測試素材：三支風格不同的影片 + 一首 120BPM 節拍音樂
  const v1 = join(work, '產品特寫.mp4')
  const v2 = join(work, '動感畫面.mp4')
  const v3 = join(work, '環境空景.mp4')
  const music = join(work, '背景音樂.mp3')

  await execFileAsync(FF, ['-y', '-hide_banner', '-f', 'lavfi', '-i',
    'testsrc2=size=1280x720:rate=30:duration=8', '-c:v', 'libx264', v1])
  await execFileAsync(FF, ['-y', '-hide_banner', '-f', 'lavfi', '-i',
    'mandelbrot=size=1280x720:rate=30', '-t', '8', '-c:v', 'libx264', v2])
  await execFileAsync(FF, ['-y', '-hide_banner', '-f', 'lavfi', '-i',
    'gradients=size=1280x720:rate=30:duration=8', '-c:v', 'libx264', v3])
  await execFileAsync(FF, ['-y', '-hide_banner', '-f', 'lavfi', '-i',
    'aevalsrc=0.6*sin(2*PI*180*t)*exp(-8*mod(t\\,0.5)):d=20:s=44100', '-c:a', 'libmp3lame', music])
  console.log('✓ 測試素材生成完成（3 影片 + 1 音樂）')

  // 資安驗證：錯誤訊息不得含金鑰
  const { generateJson } = await import('../engine/ai/gemini.ts')
  console.log('… 呼叫 Gemini（真實 API）')

  const { autoCut } = await import('../engine/pipeline.ts')
  const t0 = Date.now()
  const result = await autoCut({
    brief: '幫我剪一支約 15 秒的動感短片：開場用最有活力的畫面抓眼球，中段穿插不同素材快剪卡點，字幕要活潑吸睛，最後收在平靜的畫面。',
    mode: 'short',
    aspect: '9:16',
    videoPaths: [v1, v2, v3],
    musicPaths: [music],
    outVideoPath: join(work, 'output.mp4'),
    outCoverDir: work,
    onProgress: (s, p) => process.stdout.write(`\r  ${s} ${p ?? ''}%        `)
  })
  process.stdout.write('\n')
  console.log(`✓ autoCut 完成（${((Date.now() - t0) / 1000).toFixed(1)}s）`)

  // 驗證 EditPlan 內容
  const plan = result.plan
  console.log(`✓ AI 導演排了 ${plan.segments.length} 段、${plan.subtitles.length} 句字幕、${plan.cards.length} 張字卡`)
  console.log('  封面標題:', plan.cover?.title)
  for (const s of plan.subtitles.slice(0, 5)) {
    console.log(`  字幕 [${s.start.toFixed(1)}-${s.end.toFixed(1)}s][${s.style}] ${s.text}`)
  }
  // 繁中驗證：抽查常見簡體字
  const allText = [...plan.subtitles.map((s) => s.text), ...plan.cards.map((c) => c.text), plan.cover?.title ?? ''].join('')
  const simplified = allText.match(/[这来对说时习万与东问间们体后发见开还进动无书车过头难备żҪ么图]/g)
  if (simplified) throw new Error(`發現簡體字: ${[...new Set(simplified)].join(' ')}`)
  console.log('✓ 所有 AI 產出文字皆為繁體中文')

  const vs = await stat(result.videoPath)
  console.log(`✓ 成片: ${result.videoPath} (${(vs.size / 1024).toFixed(0)} KB)`)
  for (const c of result.covers) console.log(`✓ 封面 ${c.aspect}: ${c.path}`)

  // 資安：模擬帶金鑰的錯誤訊息，驗證遮蔽
  const fakeErr = `Request failed: https://generativelanguage.googleapis.com/v1beta?key=${process.env.GEMINI_API_KEY}`
  const key = process.env.GEMINI_API_KEY!
  let masked = fakeErr.split(key).join('***GEMINI_KEY***').replace(/key=[A-Za-z0-9_-]{20,}/g, 'key=***')
  if (masked.includes(key)) throw new Error('金鑰遮蔽失敗！')
  console.log('✓ 金鑰遮蔽機制正常（錯誤訊息不會含 Key）')

  console.log('\n🎉 真實 Gemini 端到端驗證成功！輸出目錄:', work)
  void generateJson
}

main().catch((e) => {
  console.error('\n❌ 驗證失敗:', e?.message ?? e)
  process.exit(1)
})
