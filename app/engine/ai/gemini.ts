import { GoogleGenAI } from '@google/genai'

let _client: GoogleGenAI | null = null

export function getGemini(): GoogleGenAI {
  const apiKey = process.env.GEMINI_API_KEY
  if (!apiKey) throw new Error('未設定 GEMINI_API_KEY（請複製 .env.example 為 .env 並填入金鑰）')
  if (!_client) _client = new GoogleGenAI({ apiKey })
  return _client
}

// 免費額度足夠個人使用；flash 速度快、成本低
export const DIRECTOR_MODEL = 'gemini-2.5-flash'

/**
 * 資安：把錯誤訊息中可能出現的 API Key 遮蔽掉，
 * 避免金鑰隨錯誤 log 外洩（SDK 錯誤有時會帶完整請求 URL）。
 */
function sanitizeError(e: unknown): Error {
  const key = process.env.GEMINI_API_KEY
  let msg = e instanceof Error ? e.message : String(e)
  if (key) msg = msg.split(key).join('***GEMINI_KEY***')
  msg = msg.replace(/key=[A-Za-z0-9_-]{20,}/g, 'key=***')
  return new Error(msg)
}

/** 呼叫 Gemini 並要求回傳符合 schema 的 JSON。 */
export async function generateJson<T>(params: {
  systemInstruction: string
  userText: string
  responseSchema: unknown
}): Promise<T> {
  try {
    const ai = getGemini()
    const res = await ai.models.generateContent({
      model: DIRECTOR_MODEL,
      contents: [{ role: 'user', parts: [{ text: params.userText }] }],
      config: {
        systemInstruction: params.systemInstruction,
        responseMimeType: 'application/json',
        responseSchema: params.responseSchema as any,
        temperature: 0.7
      }
    })
    const text = res.text
    if (!text) throw new Error('Gemini 未回傳內容')
    return JSON.parse(text) as T
  } catch (e) {
    throw sanitizeError(e)
  }
}
