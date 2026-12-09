# 剪輯 — 給 Claude 的專案說明

這個 repo 是「Claude 當導演」的本機剪片工作室。**剪片任務一律先載入 `video-editor` skill**（`~/.claude/skills/video-editor/SKILL.md`），照裡面的流程走。skill 的正本在 repo 的 `share/video-editor/`；沒安裝（找不到 skill）就跑 `bash setup.sh --skill-only`，或直接讀 `share/video-editor/SKILL.md`。

## 版圖
- `kit/` — video-autopilot-kit（Python + ffmpeg）：`silent_vlog_maker`（直式 Short）、`longform_maker`（premium 動態 fx_lib / 字級字幕 / 螢幕錄影清理）、`capcut_helpers`（交付 QA gates、CapCut 草稿）、`narrator`（edge-tts / say 配音）、`knowledge/`（M1–M106 避坑大全與 SOP）。
- `app/` — 怪獸剪輯所 MonsterCut（Electron + TS）：`engine/` 是可獨立呼叫的分析/排片/渲染引擎，`src/` 是剪映式 UI（Phase 1 可用；貼圖/特效/轉場分頁仍 TODO）。
- `tools/styles.json` — 字幕 / 字卡風格系統（6 theme），render / CapCut / cover 三邊共用；字型在 `kit/assets/fonts/`（gitignored，`tools/fetch_fonts.sh` 下載）。
- `tools/` — 串接兩邊的導演工具鏈。
  - 短影音 v3：`peek.py` → `transcribe_vad.py` → `crossdecode.py` → `level_measure.py`／`track_subject.py` → （Claude 寫 `edit.json`）→ `make_edit.py` → `cut_audit.py` → `build_aroll.py` → `gen_ass.mts` → `finish_video.py` → `qa.py`＋`review_events.py`＋`sfx_library.py check` → `cover.py` → `make_notes.py` → `capcut_short.py`（CapCut 草稿）→ `sync_check.py`／`delivery_check.py`（交付總關卡，全綠才算剪完）
  - 長影音：`analyze.mts` → `transcribe_vad.py` → `plan.json` → `cutlist.py`／`align_subs.py` → `render_plan.mts` → `qa.py`
  - `export_capcut.py` 把 plan 變成 CapCut 草稿讓使用者接手編輯。
- `projects/`（gitignored）— 每支片一個資料夾 `YYYY-MM-DD_名稱/{raw,work,out}`。

## 硬性環境事實
- ffmpeg/ffprobe 用 `kit/bin/`（含 libass）；Homebrew 的 ffmpeg 缺 libass，不要用。
- Python：`/usr/bin/python3`（3.9）才有 openai-whisper + edge-tts；Homebrew python3（3.14）沒有。
- TS 工具必須 `cd app && npx tsx ../tools/xxx.mts`（tsx 與 ffmpeg-static 在 app/node_modules）。
- `app/.env` 有 `GEMINI_API_KEY`（舊的 AI 導演路徑用；Claude 導演流程不需要）。
- 燒錄字幕的 emoji 會變方框（libass 無彩色 emoji）；emoji 只在 CapCut 草稿或 cover.py 用。
- 2026-09-18 修掉：`qa.py --pacing` 誤報 0 刀（ffprobe 欄位）、`render_plan.mts` 配樂卡死（amix duration 指到無限輸入）、成品真峰值超標（finish_video `--tp` 改 -2.0）。
- 已知坑（細節見 skill 的 references/known-issues.md）：
  - `transcribe.py` 遇開頭靜音會幻聽 prompt 並吞掉後文 → 改用 `transcribe_vad.py`
  - zsh 的 `"$VAR:l…"` 會被吃字
  - 有底框的字卡不要多行（底框會疊）
- 成品/素材不入庫（.gitignore 已擋 mp4/mov/mp3/png 等）。
- CapCut 9.3（國際版，App Sandbox）：草稿在 `~/Movies/CapCut/User Data/Projects/com.lveditor.draft/`，主檔 `draft_info.json`（明文）。它只保證讀得到 ~/Movies，所以 `export_capcut.py` 預設把素材硬連結進草稿的 `materials/`。寫草稿前 CapCut 必須關閉（它關閉時會覆寫 root_meta_info.json）。

## 驗證指令
```bash
cd app && npm run typecheck                  # TS
cd app && npx tsx tests/verify-render.mts    # 免 API key 的渲染端到端
python3 kit/examples/01_vertical_short.py    # kit 直式 Short 端到端（需 kit/bin 在 PATH 或 import config）
```

## 換機器／換帳號／交接
- `HANDOVER.md`：三種情況（同機換帳號、另一台 Mac、給別人）各怎麼做，以及哪些東西刻意不入包。
- `bash setup.sh --check`：3 秒檢查 skill、Node、ffmpeg(libass)、Python 套件、字型、模型、iMovie、CapCut；`bash setup.sh` 補齊缺的。
- 使用者偏好不靠記憶：`share/video-editor/references/default-preferences.md`。
- 公開 repo：https://github.com/casey206/claude-video-editor（`kit/` 源自 MIT 授權的 `Hao0321/video-autopilot-kit`，授權見 `kit/LICENSE`）。
