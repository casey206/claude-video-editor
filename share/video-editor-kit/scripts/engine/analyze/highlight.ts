import { spawn } from 'child_process'
import { FFMPEG } from '../index/tools'

export interface HighlightSample {
  t: number // 時間（秒）
  motion: number // 畫面動態量（0~1，越大越動）
  brightness: number // 平均亮度（0~1）
  score: number // 綜合精華評分（0~1）
}

/**
 * 精華評分（Phase 1 啟發式，先不做 ML）：
 *  以 1fps 抽樣灰階縮圖，計算相鄰幀差（動態量）與平均亮度。
 *  綜合分數偏好「有動態、亮度適中（不過曝也不死黑）」的片段。
 *  Phase 2 可再加人臉偵測加權。
 */
export async function scoreHighlights(videoPath: string, fps = 1): Promise<HighlightSample[]> {
  const w = 32
  const h = 18 // 16:9 縮圖，成本極低
  const frameSize = w * h
  const frames = await decodeGray(videoPath, fps, w, h)

  const samples: HighlightSample[] = []
  let prev: Uint8Array | null = null
  for (let i = 0; i < frames.length; i++) {
    const frame = frames[i]
    let bright = 0
    for (let p = 0; p < frameSize; p++) bright += frame[p]
    const brightness = bright / frameSize / 255

    let motion = 0
    if (prev) {
      let diff = 0
      for (let p = 0; p < frameSize; p++) diff += Math.abs(frame[p] - prev[p])
      motion = diff / frameSize / 255
    }
    prev = frame

    // 亮度偏好高斯：中間亮度最佳，過曝/死黑扣分
    const brightPref = Math.exp(-Math.pow((brightness - 0.55) / 0.3, 2))
    const motionPref = Math.min(1, motion * 4) // 動態量放大後夾到 1
    const score = 0.6 * motionPref + 0.4 * brightPref

    samples.push({
      t: i / fps,
      motion: Number(motion.toFixed(4)),
      brightness: Number(brightness.toFixed(4)),
      score: Number(score.toFixed(4))
    })
  }
  return samples
}

function decodeGray(videoPath: string, fps: number, w: number, h: number): Promise<Uint8Array[]> {
  return new Promise((resolve, reject) => {
    const ff = spawn(FFMPEG, [
      '-hide_banner', '-v', 'error',
      '-i', videoPath,
      '-vf', `fps=${fps},scale=${w}:${h},format=gray`,
      '-f', 'rawvideo',
      '-pix_fmt', 'gray',
      '-'
    ])
    const chunks: Buffer[] = []
    ff.stdout.on('data', (c) => chunks.push(c))
    ff.on('error', reject)
    ff.on('close', (code) => {
      if (code !== 0) return reject(new Error(`ffmpeg 灰階抽幀失敗 (code ${code})`))
      const buf = Buffer.concat(chunks)
      const frameSize = w * h
      const out: Uint8Array[] = []
      for (let off = 0; off + frameSize <= buf.length; off += frameSize) {
        out.push(new Uint8Array(buf.subarray(off, off + frameSize)))
      }
      resolve(out)
    })
  })
}
