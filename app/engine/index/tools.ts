import { execFile } from 'child_process'
import { promisify } from 'util'
import { createRequire } from 'module'

export const execFileAsync = promisify(execFile)

// 自帶完整功能的 ffmpeg/ffprobe（含 libass、drawtext），不依賴使用者系統的 ffmpeg。
// 系統 ffmpeg 可能是極簡建置（無 libass），會導致字幕/字卡無法燒錄。
const require = createRequire(import.meta.url)
function resolveBundled(): { ffmpeg?: string; ffprobe?: string } {
  try {
    const ffmpeg = require('ffmpeg-static') as string
    const ffprobe = (require('ffprobe-static') as { path: string }).path
    return { ffmpeg, ffprobe }
  } catch {
    return {}
  }
}
const bundled = resolveBundled()

/** 執行檔路徑：環境變數 > 自帶靜態檔 > 系統 PATH。 */
export const FFMPEG = process.env.FFMPEG_PATH ?? bundled.ffmpeg ?? 'ffmpeg'
export const FFPROBE = process.env.FFPROBE_PATH ?? bundled.ffprobe ?? 'ffprobe'
export const WHISPER = process.env.WHISPER_PATH ?? 'whisper-cli'

/** 執行 ffmpeg，回傳 stderr（ffmpeg 進度/資訊都走 stderr）。 */
export async function runFfmpeg(args: string[], timeoutMs = 1000 * 60 * 30): Promise<string> {
  const { stderr } = await execFileAsync(FFMPEG, ['-hide_banner', '-y', ...args], {
    timeout: timeoutMs,
    maxBuffer: 1024 * 1024 * 64
  })
  return stderr
}

/** 偵測本機是否具備某執行檔。 */
export async function hasBinary(bin: string): Promise<boolean> {
  try {
    await execFileAsync(bin, ['-version'], { timeout: 5000 })
    return true
  } catch {
    return false
  }
}

/** 是否支援 VideoToolbox 硬體編碼（macOS）。 */
let _vtCache: boolean | undefined
export async function hasVideoToolbox(): Promise<boolean> {
  if (_vtCache !== undefined) return _vtCache
  try {
    const { stdout } = await execFileAsync(FFMPEG, ['-hide_banner', '-encoders'], { maxBuffer: 1024 * 1024 * 8 })
    _vtCache = stdout.includes('h264_videotoolbox')
  } catch {
    _vtCache = false
  }
  return _vtCache
}
