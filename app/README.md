# 自動剪片工作室（Auto-Cut Studio）

地端、免付費、繁體中文的 AI 自動剪片桌面 APP。丟入一大包素材，用一句自然語言描述你要的影片，App 會自動剪接、上繁體中文字幕、配樂、加字卡；之後你可以在剪映式的時間軸上多選、拖拉、裁切、改字。

## 設計原則

1. **零費用**：AI 走你的 Google Gemini 免費 API 額度；語音辨識、影片處理、字卡渲染全在本機執行。
2. **隱私**：素材不上傳雲端（只有轉好的逐字稿文字會送 Gemini 做校對/剪輯決策）。
3. **一律繁體中文**：Whisper 輸出經 OpenCC 強制轉繁；所有 AI 產出的字幕、字卡、標題都要求繁體中文。
4. **可編輯**：AI 產出的不是最終影片，而是一份可持續編輯的時間軸專案檔（EditPlan）。

## 免付費技術對照

| 功能 | 技術 | 費用 |
|---|---|---|
| AI 導演（自然語言 → 剪輯決策） | Google Gemini `gemini-2.5-flash` | 免費額度 |
| 字幕校對 / 重點判斷 | Google Gemini | 免費額度 |
| 語音辨識（逐字時間戳） | whisper.cpp（本機） | 免費 |
| 簡→繁轉換 | opencc-js | 免費 |
| 影片切片 / 合成 / 編碼 | FFmpeg（含 VideoToolbox 硬體加速） | 免費 |
| 節拍偵測（卡點剪輯） | 純 Node（FFmpeg 解 PCM + onset 偵測） | 免費 |
| 字卡 / 字幕動畫 | Remotion（個人使用免費）+ FFmpeg | 免費 |
| 配樂 | 使用者自備 或 內建 CC0 免版稅音樂 | 免費 |

## 資料流（Pipeline）

```
素材（一大包影片/圖/音）
   ├─ ffprobe 讀 metadata
   ├─ 分析：鏡頭切點 + 節拍格 + 精華評分
   ├─ whisper.cpp 逐字稿 → OpenCC 轉繁
   └─ 自然語言指令 ─┐
                    ▼
        Gemini「AI 導演」 → EditPlan（時間軸專案檔 JSON）
                    ▼
   ┌────────────────┴────────────────┐
   ▼                                 ▼
FFmpeg/Remotion 渲染成片          時間軸編輯器 UI（拖拉/多選/裁切/改字）
                                     └─ 改動後只重渲染受影響片段
```

## 開發階段

- **Phase 1（MVP）**：骨架 + 素材匯入 + 分析 + Whisper 繁中字幕 + Gemini 依指令排片 → EditPlan → FFmpeg 出片 + 陽春封面。跑通整條 pipeline。
- **Phase 2**：字卡特效（逐字彈跳字幕、重點強調卡、開場大標題）+ Gemini 字幕校對與重點判斷 + 配樂自動選曲/卡點。
- **Phase 3**：剪映式時間軸編輯器（多軌道、拖拉、多選、裁切、改字）+ 局部重渲染 + 專案存讀。
- **Phase 4**：效能（GPU 批次）、風格模板、字型/品牌自訂、YT 長影音章節切分。

## 開發前置

- Node 20+（已用 24 驗證）
- FFmpeg / ffprobe：**由 `ffmpeg-static` / `ffprobe-static` 自帶**，不依賴系統 ffmpeg。
  （系統的 Homebrew ffmpeg 8.1 是極簡建置、缺 libass 無法燒字幕，故一律用自帶版本。）
- 語音辨識（字幕）：`brew install whisper-cpp`，並下載模型放到 `resources/models/`
  （建議 `ggml-large-v3.bin` 或體積小的 `ggml-medium.bin`）。未安裝時自動 fallback 用 Gemini 音訊轉錄。
- `.env`：從 `.env.example` 複製，填入 `GEMINI_API_KEY`（Google AI Studio 免費金鑰）。

```bash
npm install
npm run dev            # 開發啟動 Electron
npm run typecheck      # 型別檢查

# 免 API Key 的渲染 pipeline 端到端驗證（生成測試影音 → 渲染 → 封面）
npx tsx tests/verify-render.mts
```

## 目前進度（Phase 1）

已完成並通過端到端驗證（`tests/verify-render.mts`）：
- ✅ Electron + React + TS 骨架、拖放匯入 + ffprobe 讀 metadata
- ✅ 分析引擎：場景切點、精華評分、節拍偵測（純 Node）
- ✅ 字幕：whisper.cpp 包裝 + OpenCC 強制轉繁（已驗證簡→繁正確）
- ✅ AI 導演：Gemini 結構化輸出 → EditPlan（zod 驗證）
- ✅ 渲染：FFmpeg 切片→concat→混音樂(ducking)→燒繁中 ASS 字幕→VideoToolbox 硬編
- ✅ 封面：自動選幀 + drawtext 疊繁中標題，輸出 9:16 / 1:1

- ✅ UI「一鍵自動剪片」已接線 `engine/pipeline.ts` 的 `autoCut()`（IPC + 進度條 + 結果顯示）
- ✅ 真實 Gemini 端到端驗證通過（`npx tsx tests/verify-autocut.mts`）：
  自然語言指令 → AI 排 9 段卡點快剪 + 繁中字幕/字卡/封面標題 → VideoToolbox 硬編成片，全程約 28 秒

## 資安（API Key 保護）

- `GEMINI_API_KEY` 只存在本機 `.env`（權限 600，已被 `.gitignore` 排除，永不進版控）。
- Key 只在 Electron **主程序**載入；preload 未暴露任何讀取管道，渲染端（UI）拿不到。
- 所有 Gemini 錯誤訊息經過遮蔽（`engine/ai/gemini.ts` 的 sanitizeError），Key 不會出現在 log。
- Key 只會送往 Google 官方 API（HTTPS）。建議可在 Google AI Studio 對此 Key 設定 API 限制（僅允許 Generative Language API）。
