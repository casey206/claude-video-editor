// 免 API Key 的端到端驗證：生成測試影音 → 手工 EditPlan → 跑分析/渲染/字幕/封面
// 執行：node tests/verify-render.mjs
import { execFile } from 'child_process'
import { promisify } from 'util'
import { mkdtemp, writeFile, stat, rm } from 'fs/promises'
import { tmpdir } from 'os'
import { join } from 'path'
// tsx 直接執行，免 register


// 用 tsx 載入 TS engine 模組
const execFileAsync = promisify(execFile)

async function main() {
  const work = await mkdtemp(join(tmpdir(), 'acs-verify-'))
  console.log('工作目錄:', work)

  // 1. 生成兩支不同顏色、帶不同節奏動態的測試影片 + 一段有節拍的音樂
  const v1 = join(work, 'clip1.mp4')
  const v2 = join(work, 'clip2.mp4')
  const music = join(work, 'music.mp3')

  await execFileAsync('ffmpeg', ['-y', '-hide_banner', '-f', 'lavfi', '-i',
    'testsrc2=size=1280x720:rate=30:duration=6', '-f', 'lavfi', '-i',
    'sine=frequency=440:duration=6', '-c:v', 'libx264', '-c:a', 'aac', '-shortest', v1])
  await execFileAsync('ffmpeg', ['-y', '-hide_banner', '-f', 'lavfi', '-i',
    'mandelbrot=size=1280x720:rate=30', '-t', '6', '-c:v', 'libx264', v2])
  // 節拍音樂：每 0.5 秒一個重拍（120 BPM）
  await execFileAsync('ffmpeg', ['-y', '-hide_banner', '-f', 'lavfi', '-i',
    'aevalsrc=0.6*sin(2*PI*180*t)*exp(-8*mod(t\\,0.5)):d=8:s=44100', '-c:a', 'libmp3lame', music])

  console.log('✓ 測試素材生成完成')

  // 2. 動態載入 engine（用 tsx register）
  // via tsx runtime
  const { detectScenes } = await import('../engine/analyze/scenes.ts')
  const { scoreHighlights } = await import('../engine/analyze/highlight.ts')
  const { detectBeats } = await import('../engine/analyze/beats.ts')
  const { renderPlan } = await import('../engine/render/ffmpeg.ts')
  const { makeCovers } = await import('../engine/cover/cover.ts')
  const { EditPlanSchema } = await import('../engine/plan/schema.ts')
  const { toTraditional } = await import('../engine/asr/opencc.ts')

  // 3. 分析
  const scenes = await detectScenes(v2)
  const highlights = await scoreHighlights(v1)
  const beat = await detectBeats(music)
  console.log(`✓ 場景切點: ${scenes.length} 個 | 精華取樣: ${highlights.length} 幀 | BPM≈${beat.bpm} | 節拍點: ${beat.beats.length}`)

  // 4. OpenCC 轉繁驗證
  const trad = toTraditional('这个视频的质量真不错，我们来剪辑吧')
  console.log('✓ 簡→繁:', trad)
  if (/[这视频质们]/.test(trad)) throw new Error('OpenCC 轉繁失敗，仍有簡體字')

  // 5. 手工 EditPlan（模擬 AI 導演輸出），卡點對齊節拍
  const b = beat.beats
  const plan = EditPlanSchema.parse({
    version: 2,
    brief: '測試：把兩支素材依節拍快剪成 9:16 短影音',
    mode: 'short',
    output: { aspect: '9:16', width: 1080, height: 1920, fps: 30 },
    music: { src: music, beats: b, volume: 0.8, duckUnderSpeech: true },
    segments: [
      { id: 'seg-001', src: v1, in: 0, out: b[3] ?? 1.5, transition: 'cut', speed: 1, score: 0.8 },
      { id: 'seg-002', src: v2, in: 1.0, out: 1.0 + (b[3] ?? 1.5), transition: 'cut', speed: 1, score: 0.7 },
      { id: 'seg-003', src: v1, in: 3.0, out: 3.0 + (b[3] ?? 1.5), transition: 'cut', speed: 1, score: 0.6 }
    ],
    subtitles: [
      { id: 'sub-001', start: 0.2, end: 1.4, text: toTraditional('这是自动剪辑测试'), style: 'title' },
      { id: 'sub-002', start: 1.6, end: 3.0, text: '節拍對齊的快剪', style: 'normal' },
      { id: 'sub-003', start: 3.2, end: 4.4, text: '重點來了', style: 'highlight' }
    ],
    cards: [],
    cover: { sourceTime: 0.5, title: '一鍵自動剪片', aspects: ['9:16', '1:1'] }
  })
  console.log('✓ EditPlan 通過 zod 驗證')

  // 6. 渲染
  const outVideo = join(work, 'output.mp4')
  await renderPlan(plan, { outPath: outVideo, onProgress: (s, p) => process.stdout.write(`\r  渲染: ${s} ${p ?? ''}%   `) })
  process.stdout.write('\n')
  const vs = await stat(outVideo)
  console.log(`✓ 成片輸出: ${outVideo} (${(vs.size / 1024).toFixed(0)} KB)`)
  if (vs.size < 5000) throw new Error('成片檔案過小，可能渲染失敗')

  // 驗證成片可被 ffprobe 讀出且比例正確
  const { stdout } = await execFileAsync('ffprobe', ['-v', 'error', '-select_streams', 'v:0',
    '-show_entries', 'stream=width,height', '-of', 'json', outVideo])
  const dim = JSON.parse(stdout).streams[0]
  console.log(`✓ 成片解析度: ${dim.width}x${dim.height}`)
  if (dim.width !== 1080 || dim.height !== 1920) throw new Error('輸出比例不符 9:16')

  // 7. 封面
  const covers = await makeCovers(outVideo, plan, work)
  for (const c of covers) {
    const cs = await stat(c.path)
    console.log(`✓ 封面 ${c.aspect}: ${c.path} (${(cs.size / 1024).toFixed(0)} KB)`)
  }

  console.log('\n🎉 全部通過！Phase 1 渲染 pipeline 驗證成功。')
  console.log('保留輸出可自行檢視:', outVideo)
  // 保留 work 供人工檢視；如要清理取消下一行註解
  // await rm(work, { recursive: true, force: true })
}

main().catch((e) => {
  console.error('\n❌ 驗證失敗:', e)
  process.exit(1)
})
