# 🎬 剪輯 — Claude 本機自動剪片工作室

> 🏆 2026 AI 應用競賽作品 02：給評審的作品說明見 [AI競賽_作品說明.md](AI競賽_作品說明.md)

## ⚡ 一行安裝（macOS）

打開「終端機」，貼上這一行按 Enter：

```bash
bash <(curl -fsSL https://raw.githubusercontent.com/casey206/claude-video-editor/main/install.sh)
```

它會自動：檢查／安裝 Xcode 工具與 Node → 下載本專案到 `~/claude-video-editor` → 裝好 ffmpeg（含字幕）、Python 套件、繁中字型、whisper 模型與 Claude Code skill → 最後印出綠色 `READY`。第一次約 10–20 分鐘（下載約 3–4GB；加 `--no-models` 可先略過 2GB 模型）。

裝完後打開 Claude Code，說「**幫我剪片，素材在 ＿＿＿**」就會開始。另外建議從 App Store 免費安裝 **iMovie**（音效庫）與 **CapCut**（接手微調用的編輯檔）。

| 情況 | 指令 |
|---|---|
| 更新到最新版 | 再跑一次上面那一行 |
| 檢查環境是否正常 | `cd ~/claude-video-editor && bash setup.sh --check` |
| 裝到別的資料夾 | `VE_DIR=~/想放的位置 bash <(curl -fsSL …同上…)` |
| 不想用 curl | `git clone https://github.com/casey206/claude-video-editor.git && cd claude-video-editor && bash install.sh` |

---

一個資料夾裝完整剪片能力：**kit**（ffmpeg 方法論與工具）＋ **app**（Electron 引擎與剪映式 UI）＋ **tools**（讓 Claude 親自當導演的工具鏈）。免費、本機、繁體中文、可重現。

```
剪輯/
├── kit/        video-autopilot-kit — Python + ffmpeg：Shorts 產線、premium 動態、字級字幕、配音、QA gates、知識庫 M1–M106
├── app/        怪獸剪輯所 MonsterCut — Electron + TS：素材分析 / EditPlan / 渲染引擎 / 剪映式時間軸 UI
├── tools/      導演工具鏈：analyze → transcribe → plan.json（Claude 寫）→ render_plan → qa
├── projects/   （不入庫）每支片：YYYY-MM-DD_名稱/{raw,work,out}
├── CLAUDE.md   給 Claude 的環境事實
└── README.md   本檔
```
剪片 skill：`~/.claude/skills/video-editor/`（流程、EditPlan 速查、工藝規則）。

## 現在能做到什麼

| 能力 | 做法 | 狀態 |
|---|---|---|
| 素材盤點：時長/旋轉/音軌、場景切點、精華評分、節拍、**縮圖總覽** | `tools/analyze.mts` | ✅ 已驗證 |
| 口白轉錄：字級時間戳 → SRT/ASS，M105 斷行、強制台灣繁體 | `tools/transcribe.py`（openai-whisper 本機） | ✅ 已驗證 |
| AI 旁白：edge-tts 台灣女/男聲，斷網自動退到 macOS say；可依 SRT 對時 | `kit/src/narrator` | ✅ 已驗證 |
| 導演排片：選段、卡點、字幕、字卡（15 種範本）、封面 | Claude 寫 `plan.json` | ✅ 已驗證 |
| 渲染：切片/合併/配樂 duck/燒字幕字卡/VideoToolbox 硬編/封面 9:16+1:1；`--voice` 疊旁白；-14 LUFS + 淡出；`fit: blur/crop/pad` | `tools/render_plan.mts` | ✅ 已驗證 |
| 交付 QA：頻閃、黑邊、響度、尾靜音、A/V 同步、字幕溢出、cut 密度、死空檔、接觸表 | `tools/qa.py` | ✅ 已驗證 |
| **風格系統**：6 套拆解自百靈果 / 一盞 / HOOK / 阿滴 / Kusdream / 壹加壹的字幕字卡 theme，16 套繁中字型，字幕關鍵字強調 + 副字幕，9 種字卡（hook-header / emphasis / chip / footnote / name-tag / chapter / banner / series / title） | `tools/styles.json` + `app/engine/render/subtitle.ts` | ✅ 已驗證 |
| **封面產生器**：大臉 + 兩行粗標 + 關鍵詞換色 + 註解框 + emoji | `tools/cover.py` | ✅ 已驗證 |
| **兩條產線**：短影音（9:16 ≤60s Hook 開頭）/ 長影音（16:9 精彩預告開場 + 章節） | `video-editor` skill | ✅ |
| **CapCut 串接**：同一份 EditPlan 產成 CapCut 草稿（影片段/變速/音量/模糊底、配樂、旁白、字幕、字卡、封面、媒體庫），在 CapCut 裡繼續拖拉改字套花字再匯出 | `tools/export_capcut.py` | ✅ 本機 CapCut 9.3 實開驗證 |
| 無口白直式 Short 專線：多色字幕、自動挑最動感的歌並從高光段起播 | `kit/src/silent_vlog_maker` | ✅（kit 自帶 example） |
| 螢幕錄影清理：頭尾裁、裁 chrome、定點模糊 | `kit/src/longform_maker/screen_clean.py` | ✅ |
| Premium 動態：亞像素 Ken Burns、雙層 bloom、light sweep、合成 SFX | `kit/src/longform_maker/fx_lib.py` | ✅（逐幀 PIL 渲染，需自行組進 pipeline） |
| 剪映式 UI：專案牆、時間軸拖拉/裁切/改字、復原、匯出 | `app/`（`npm run dev`） | ⚠️ Phase 1；貼圖/特效/轉場/濾鏡分頁是 TODO |
| Gemini AI 導演（舊路徑） | `app/engine/plan/planner.ts` | ⚠️ 可用但已被 Claude 導演取代 |
| CapCut 既有草稿直改（改字/字體/位置/靜音） | `kit/src/capcut_helpers` | ⚠️ Mac 主檔是 draft_info.json，kit 的 load/save 仍以 draft_content.json 為主，改前先 `detect_draft_format()` |
| CapCut GUI 自動化（套雲端模板/匯出） | — | ❌ Mac 版無 AppleScript；匯出由使用者在 CapCut 按 |
| 逐字彈跳字幕、Remotion 動畫字卡、局部重渲染 | — | ❌ 未做（app Phase 2/3 規劃） |

## 60 秒跑一次
```bash
P=projects/$(date +%F)_demo; mkdir -p $P/{raw,work,out}
cd app && npx tsx ../tools/analyze.mts --out ../$P/work/analysis.json --sheets ../$P/work/sheets --music /path/bgm.mp3 /path/*.mov; cd ..
/usr/bin/python3 tools/transcribe.py /path/talking.mov --out-dir $P/work/tx      # 有口白才需要
#  → 看 sheets/*.png 與 tx/lines.json，寫 $P/work/plan.json（範本 tools/plan.example.json）
cd app && npx tsx ../tools/render_plan.mts ../$P/work/plan.json --out ../$P/out/demo.mp4 --covers ../$P/out; cd ..
python3 tools/qa.py $P/out/demo.mp4 --audio --contact $P/out/contact.png --dead-air
python3 tools/export_capcut.py $P/work/plan.json --name demo --open   # 想在 CapCut 裡繼續剪就多這一步（先關 CapCut）
```

## 環境
- macOS Apple Silicon；Node 24；`/usr/bin/python3`（3.9，裝有 openai-whisper、edge-tts）。
- ffmpeg 6.0 靜態版在 `kit/bin/`（含 libass）；app 用自帶 `ffmpeg-static`。
- 字型：Noto Sans TC、PingFang TC。
- 各子專案細節：`kit/README.md`、`kit/SETUP.md`、`kit/TROUBLESHOOTING.md`、`app/README.md`、`tools/README.md`。

## 歷史
- kit：v0.1 → v0.8.0（2026-07-10）— 見 `kit/CHANGELOG.md`。
- app：2026-07-05 Phase 1 完成（含真實 Gemini 端到端）；2026-07-30 用 GoPro 素材真跑一版 20 秒旅拍快剪。
- 2026-09-11（下午）：風格系統 v2 —— 拆解 6 個頻道 14 支影片 + whatsub 英雄牆，建 `styles.json`（6 theme）、16 套字型、字幕強調 / 副字幕 / 9 種字卡、`cover.py` 封面產生器、`plan_times.py`；skill 改成短 / 長兩條產線。
- 2026-09-11：`tools/export_capcut.py` — EditPlan → CapCut 草稿（App Sandbox 解法：素材硬連結進草稿資料夾）；CapCut 9.3 實機開啟驗證。
- 2026-09-10：兩個 repo 併成本 monorepo，新增 `tools/` 導演工具鏈與 `video-editor` skill；渲染引擎加 `fit`（blur/crop）、旁白混音、loudnorm。
