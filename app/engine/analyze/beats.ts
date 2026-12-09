import { spawn } from 'child_process'
import { FFMPEG } from '../index/tools'

export interface BeatResult {
  bpm: number
  beats: number[] // 節拍時間點（秒）
  sampleRate: number
}

/**
 * 節拍偵測（純 Node，免 Python）：
 *  1. FFmpeg 把音樂解碼成單聲道 PCM（f32le, 22050Hz）
 *  2. 計算短時能量包絡，做 onset（能量突增）偵測
 *  3. 由 onset 間距估 BPM，並產生等間距節拍格
 * 對「卡點剪輯」的精度足夠；日後不滿意可換更精密的演算法。
 */
export async function detectBeats(audioPath: string): Promise<BeatResult> {
  const sampleRate = 22050
  const pcm = await decodePcm(audioPath, sampleRate)

  const hop = 512
  const frames = Math.floor(pcm.length / hop)
  const energy = new Float32Array(frames)
  for (let i = 0; i < frames; i++) {
    let sum = 0
    for (let j = 0; j < hop; j++) {
      const s = pcm[i * hop + j]
      sum += s * s
    }
    energy[i] = Math.sqrt(sum / hop)
  }

  // onset：能量超過區域移動平均一定倍數
  const win = 43 // ~1 秒的框數
  const onsets: number[] = []
  for (let i = 1; i < frames; i++) {
    const from = Math.max(0, i - win)
    let avg = 0
    for (let k = from; k < i; k++) avg += energy[k]
    avg /= i - from || 1
    const flux = energy[i] - energy[i - 1]
    if (flux > 0 && energy[i] > avg * 1.3) {
      const t = (i * hop) / sampleRate
      if (onsets.length === 0 || t - onsets[onsets.length - 1] > 0.2) onsets.push(t)
    }
  }

  // 由 onset 間距的中位數估 BPM
  const intervals: number[] = []
  for (let i = 1; i < onsets.length; i++) intervals.push(onsets[i] - onsets[i - 1])
  intervals.sort((a, b) => a - b)
  const medianInterval = intervals.length ? intervals[Math.floor(intervals.length / 2)] : 0.5
  let bpm = medianInterval > 0 ? 60 / medianInterval : 120
  // 收斂到常見範圍 70~160
  while (bpm < 70) bpm *= 2
  while (bpm > 160) bpm /= 2

  // 以估得的 BPM 從第一個 onset 起算，產生等間距節拍格（比原始 onset 更整齊，卡點更穩）
  const beatInterval = 60 / bpm
  const totalSec = pcm.length / sampleRate
  const start = onsets[0] ?? 0
  const beats: number[] = []
  for (let t = start; t < totalSec; t += beatInterval) beats.push(Number(t.toFixed(3)))

  return { bpm: Math.round(bpm), beats, sampleRate }
}

function decodePcm(audioPath: string, sampleRate: number): Promise<Float32Array> {
  return new Promise((resolve, reject) => {
    const ff = spawn(FFMPEG, [
      '-hide_banner', '-v', 'error',
      '-i', audioPath,
      '-ac', '1',
      '-ar', String(sampleRate),
      '-f', 'f32le',
      '-'
    ])
    const chunks: Buffer[] = []
    ff.stdout.on('data', (c) => chunks.push(c))
    ff.stderr.on('data', () => {})
    ff.on('error', reject)
    ff.on('close', (code) => {
      if (code !== 0) return reject(new Error(`ffmpeg PCM 解碼失敗 (code ${code})`))
      const buf = Buffer.concat(chunks)
      resolve(new Float32Array(buf.buffer, buf.byteOffset, Math.floor(buf.length / 4)))
    })
  })
}
