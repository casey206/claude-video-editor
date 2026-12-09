import { FFMPEG, execFileAsync } from '../index/tools'

/**
 * 鏡頭切點偵測：用 FFmpeg select scene filter，回傳偵測到轉場的時間點（秒）。
 * threshold 越低越敏感（0.3~0.4 適合一般素材）。
 */
export async function detectScenes(filePath: string, threshold = 0.35): Promise<number[]> {
  // 用 metadata print 把 scene 分數與時間輸出到 stderr
  const { stderr } = await execFileAsync(
    FFMPEG,
    [
      '-hide_banner',
      '-i', filePath,
      '-filter:v', `select='gt(scene,${threshold})',metadata=print`,
      '-an',
      '-f', 'null',
      '-'
    ],
    { maxBuffer: 1024 * 1024 * 32 }
  ).catch((e) => ({ stderr: String(e.stderr ?? '') }))

  const times: number[] = []
  // stderr 內含 "pts_time:12.345" 型式
  const re = /pts_time:([0-9.]+)/g
  let m: RegExpExecArray | null
  while ((m = re.exec(stderr)) !== null) {
    times.push(parseFloat(m[1]))
  }
  return times
}
