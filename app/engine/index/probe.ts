import { extname } from 'path'
import { FFPROBE, execFileAsync } from './tools'

export interface ProbeResult {
  kind: '影片' | '圖片' | '音訊' | '未知'
  durationSec?: number
  width?: number
  height?: number
  fps?: number
  hasAudio: boolean
}

const IMAGE_EXTS = new Set(['.jpg', '.jpeg', '.png', '.webp', '.heic', '.gif', '.bmp'])
const AUDIO_EXTS = new Set(['.mp3', '.wav', '.m4a', '.aac', '.flac', '.ogg'])

export async function probeFile(filePath: string): Promise<ProbeResult> {
  const { stdout } = await execFileAsync(FFPROBE, [
    '-v', 'error',
    '-print_format', 'json',
    '-show_format',
    '-show_streams',
    filePath
  ])
  const data = JSON.parse(stdout)
  const streams: any[] = data.streams ?? []
  const video = streams.find((s) => s.codec_type === 'video')
  const audio = streams.find((s) => s.codec_type === 'audio')

  const ext = extname(filePath).toLowerCase()
  let kind: ProbeResult['kind'] = '未知'
  if (IMAGE_EXTS.has(ext)) kind = '圖片'
  else if (video) kind = '影片'
  else if (audio || AUDIO_EXTS.has(ext)) kind = '音訊'

  let fps: number | undefined
  if (video?.r_frame_rate) {
    const [num, den] = String(video.r_frame_rate).split('/').map(Number)
    if (num && den) fps = num / den
  }

  return {
    kind,
    durationSec: data.format?.duration ? Number(data.format.duration) : undefined,
    width: video?.width,
    height: video?.height,
    fps,
    hasAudio: Boolean(audio)
  }
}
