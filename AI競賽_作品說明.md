# AI 導演剪輯台｜素材丟進來，短影音自動剪好

> 2026 AI 應用競賽 · 作品 02

## 要解決的問題

社群、廣告與客戶專案每週都要產出大量短影音。一支 30–60 秒的片，要看素材、聽打字幕、挑精華、找切點、上字卡音效、調響度、做封面，熟手也要 2–4 小時；客戶改稿出 v2、v3 時又得重來一輪。字幕同音錯字、畫面歪、音量忽大忽小這類錯誤，常常交片後才被發現。

## 解法

讓 Claude Code 擔任「導演」，串起本機剪輯工具鏈，從素材到成片一條龍，最後匯出 CapCut 草稿讓人接手微調。免費、本機執行、素材不上傳雲端、每一刀都可重現。

## AI 如何介入流程

| 步驟 | 誰做 | 工具 |
|---|---|---|
| 1. 看素材：縮圖總覽、音量曲線、場景切點 | 工具鏈 → Claude 判讀 | `tools/peek.py`、`tools/analyze.mts` |
| 2. 聽內容：分段轉錄＋多模型交叉辨識，強制台灣繁體 | AI | `tools/transcribe_vad.py`、`tools/crossdecode.py` |
| 3. 寫剪輯清單：Hook、笑點、字幕字卡、音效位置 | **Claude** | 輸出 `edit.json` |
| 4. 自動成片：音量谷切點、水平校正與主體追蹤、推近拉遠、字幕、-14 LUFS、封面 | 工具鏈 | `make_edit.py` → `build_aroll.py` → `gen_ass.mts` → `finish_video.py` → `cover.py` |
| 5. QA 自檢：逐事件抽幀、黑邊、響度、字幕溢出、A/V 同步 | 工具鏈 → Claude 判讀 | `qa.py`、`review_events.py`、`sync_check.py`、`delivery_check.py` |
| 6. 人接手：每刀一段、字幕字卡音效分軌的 CapCut 草稿 | 人 | `capcut_short.py` |

完整流程與判斷規則寫在 skill：[`share/video-editor/SKILL.md`](share/video-editor/SKILL.md)。

## 怎麼安裝與使用

見 [`HANDOVER.md`](HANDOVER.md)。摘要：

```bash
bash <(curl -fsSL https://raw.githubusercontent.com/casey206/claude-video-editor/main/install.sh)   # 一行安裝
# 或：git clone 後 bash setup.sh         # 安裝 skill、Node／Python 套件、含 libass 的 ffmpeg、繁中字型、模型
bash setup.sh --check  # 每次剪片前檢查環境，看到 READY 即可
```

之後在 Claude Code 裡說「幫我剪這個資料夾的素材成 30 秒 Reels」，Claude 會載入 `video-editor` skill 照流程執行。

需求：macOS（Apple Silicon 實測）、Xcode Command Line Tools、Node 18+、Claude Code。

## 已實際產出

企業講座 Shorts、長片切短影音、輿情服務廣告、AI 補助廣告 A／B 多版本、3D 教學直式等（成品與素材不放進 repo）。

## 注意

- `kit/` 源自 [Hao0321/video-autopilot-kit](https://github.com/Hao0321/video-autopilot-kit)（MIT 授權，見 `kit/LICENSE`）。
- 素材、成品、`projects/`、金鑰（`app/.env`）都已排除在版本控制之外。
