import { join, dirname, basename } from 'path'
import { readFile, unlink } from 'fs/promises'
import { tmpdir } from 'os'
import { WHISPER, FFMPEG, execFileAsync, hasBinary } from '../index/tools'
import { toTraditional } from './opencc'

export interface TranscriptWord {
  w: string
  t: number // 起始秒
  d: number // 持續秒
}
export interface TranscriptLine {
  start: number
  end: number
  text: string
  words?: TranscriptWord[]
}
export interface Transcript {
  engine: 'whisper.cpp' | 'gemini'
  lines: TranscriptLine[]
}

/**
 * 逐字稿產生。主引擎 whisper.cpp（本機、逐字時間戳最準），
 * 未安裝時由呼叫端 fallback 到 Gemini 音訊轉錄。
 * 輸出一律經 OpenCC 轉台灣繁體。
 * 需先安裝：brew install whisper-cpp，並下載模型到 resources/models/ggml-*.bin
 */
export async function transcribeWhisper(
  mediaPath: string,
  modelPath: string,
  language = 'zh'
): Promise<Transcript> {
  if (!(await hasBinary(WHISPER))) {
    throw new Error('whisper.cpp 未安裝（brew install whisper-cpp）')
  }

  // whisper.cpp 需要 16kHz 單聲道 wav
  const wav = join(tmpdir(), `acs-${Date.now()}-${basename(mediaPath)}.wav`)
  await execFileAsync(FFMPEG, [
    '-hide_banner', '-v', 'error', '-y',
    '-i', mediaPath, '-ar', '16000', '-ac', '1', '-c:a', 'pcm_s16le', wav
  ])

  const outPrefix = join(tmpdir(), `acs-${Date.now()}`)
  try {
    // -oj 輸出 JSON（含 word timestamps 需 -ml 1 或 --output-json-full）
    await execFileAsync(WHISPER, [
      '-m', modelPath,
      '-f', wav,
      '-l', language,
      '-oj',
      '-of', outPrefix,
      '--max-len', '0'
    ], { timeout: 1000 * 60 * 30, maxBuffer: 1024 * 1024 * 64 })

    const raw = JSON.parse(await readFile(`${outPrefix}.json`, 'utf-8'))
    const lines: TranscriptLine[] = (raw.transcription ?? []).map((seg: any) => ({
      start: seg.offsets ? seg.offsets.from / 1000 : parseTs(seg.timestamps?.from),
      end: seg.offsets ? seg.offsets.to / 1000 : parseTs(seg.timestamps?.to),
      text: toTraditional((seg.text ?? '').trim())
    }))
    return { engine: 'whisper.cpp', lines }
  } finally {
    await unlink(wav).catch(() => {})
    await unlink(`${outPrefix}.json`).catch(() => {})
  }
}

function parseTs(ts?: string): number {
  if (!ts) return 0
  // 格式 HH:MM:SS,mmm
  const m = ts.match(/(\d+):(\d+):(\d+)[,.](\d+)/)
  if (!m) return 0
  return +m[1] * 3600 + +m[2] * 60 + +m[3] + +m[4] / 1000
}

export { dirname }
