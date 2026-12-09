import { execFile } from 'child_process'
import { promisify } from 'util'
import { createRequire } from 'module'
import { existsSync } from 'fs'
import { dirname, join } from 'path'

export const execFileAsync = promisify(execFile)

// ffmpeg 一定要有 libass（燒字幕 / 字卡）與 drawtext。Homebrew 的 ffmpeg 8.x 兩個都沒有，
// 所以優先用 npm 的 ffmpeg-static（setup.sh 會裝在 scripts/node_modules）。解析順序跟 _vek.py 一致。
const require = createRequire(import.meta.url)
function tryRequire<T>(id: string): T | undefined {
  try {
    return require(id) as T
  } catch {
    return undefined
  }
}
const existing = (p?: string) => (p && existsSync(p) ? p : undefined)
const isWin = process.platform === 'win32'

const staticFfmpeg = existing(tryRequire<string>('ffmpeg-static'))
const staticFfprobe = existing(tryRequire<{ path: string }>('ffprobe-static')?.path)

/** ffmpeg：環境變數 > ffmpeg-static（含 libass）> Homebrew ffmpeg-full > 系統 PATH。 */
export const FFMPEG =
  process.env.VEK_FFMPEG ??
  process.env.FFMPEG_PATH ??
  staticFfmpeg ??
  existing('/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg') ??
  existing('/usr/local/opt/ffmpeg-full/bin/ffmpeg') ??
  'ffmpeg'

/** ffprobe：環境變數 > 跟 ffmpeg 同資料夾 > ffprobe-static > 系統 PATH（ffprobe 不需要 libass，Homebrew 的就行）。 */
export const FFPROBE =
  process.env.VEK_FFPROBE ??
  process.env.FFPROBE_PATH ??
  (FFMPEG.includes('/') || FFMPEG.includes('\\') ? existing(join(dirname(FFMPEG), isWin ? 'ffprobe.exe' : 'ffprobe')) : undefined) ??
  staticFfprobe ??
  'ffprobe'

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

/** 這支 ffmpeg 有沒有某個 filter（ass / drawtext …）。 */
export async function hasFilter(name: string): Promise<boolean> {
  try {
    const { stdout } = await execFileAsync(FFMPEG, ['-hide_banner', '-filters'], { maxBuffer: 1024 * 1024 * 8 })
    return String(stdout).split('\n').some((ln) => ln.trim().split(/\s+/)[1] === name)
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
