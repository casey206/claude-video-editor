# tools/ — 「Claude 當導演」剪片工具鏈

這些工具把 `app/`（Electron 引擎）和 `kit/`（Python + ffmpeg 方法論）串成一條可重現的剪片管線。
完整流程與規則見 `~/.claude/skills/video-editor/SKILL.md`（v3）。

## 短影音 v3 工具鏈（2026-09-13 夾腳拖短片 v1→v2 實戰整理；Python 一律 `/usr/bin/python3`）

依使用順序：

| 工具 | 做什麼 |
|---|---|
| `peek.py dense / strip` | 每 2 秒一格總覽＋音量條；指定區間細抽（看素材、找笑點、決定入出點） |
| `transcribe_vad.py` | 分段式逐字稿：能量找語音區、每區單獨 whisper → words / lines / readable.txt（修 transcribe.py 開頭靜音幻聽吞字） |
| `crossdecode.py` | 含糊句交叉投票：medium / 放大 / small / 取樣（＋可選 prompt 參考）→ 共識片段 |
| `speaker_levels.py` | 每個字的音量 → 分辨拿麥克風的人和鏡頭外朋友 |
| `level_measure.py lines / scan / verify` | 量畫面水平（roll）與梯形（k）：中位數影像直線迴歸 → 左右區域掃描 → 1:1 對照圖 |
| `track_subject.py` | 臉＋身體框追蹤 → track.json（取景置中用） |
| `make_edit.py` | edit.json（素材時間）→ cuts.json＋plan.json＋timeline.json（朋友台詞、吐槽字卡、一次一焦點、標題晚出現） |
| `cut_audit.py edit / window / words` | 切點稽核：音量谷建議入出點 |
| `sfx_library.py list / preset / fetch / check` | iMovie 內建免版稅音效：列表、轉檔、成品音效音量檢查 |
| `build_aroll.py` | 逐幀 warp（水平＋梯形＋推近拉遠＋置中、不露黑邊）＋樣本精準音訊＋混音效；內容雜湊快取 |
| `gen_ass.mts` | plan.json → .ass（可選 theme 覆寫；預設不自動換行，避免兩行底框疊加） |
| `finish_video.py` | A-roll＋ASS（＋可選配樂床）→ 兩段式 loudnorm → 燒字幕編碼 →（可選）手機預覽版 |
| `review_events.py` | 成片逐事件抽幀（標題、放大句、朋友台詞、吐槽字卡、長字幕、指定秒數） |
| `music_bed.py beats / bed` | 使用者要配樂時：節拍分析、依時間軸拼配樂床 |
| `make_notes.py` | 交付用剪輯清單.md（差異、水平表、每刀時間、音效表、需要確認） |
| `sync_check.py` | 逐刀量嘴型：每段的聲音偏移 − 畫面偏移（qa 只比總長，多刀跳剪漂到片尾看不出來） |
| `delivery_check.py` | **交付總關卡**：規格／響度／機械 QA／字幕爆框／簡體字／音效音量／嘴型同步／抽幀自檢／封面／手機預覽／剪輯清單／CapCut 編輯檔，一個指令全查，NG 會印補救指令 |
| `capcut_short.py` | 成品 → CapCut 草稿：每刀一個片段（口白已做響度標準化）、字幕／放大句／標題／吐槽／朋友分軌、音效一軌（音量照成品、模擬防破音）；`--open` 直接開 CapCut |

新 theme：`styles.json` 的 `pov-clean`（無底框白色粗斜體標題、一行小底框字幕；cover.py 也支援）。

## 原本的工具（長影音、遠景講台、CapCut、QA 仍在用）

| 工具 | 執行方式 | 做什麼 |
|---|---|---|
| `analyze.mts` | `cd app && npx tsx ../tools/analyze.mts --out a.json --sheets dir [--music bgm] <media…>` | ffprobe + 場景切點 + 精華評分 + 節拍 + **縮圖總覽 PNG**（用眼睛看素材） |
| `transcribe.py` | `/usr/bin/python3 tools/transcribe.py <media> --out-dir dir [--model medium]` | whisper 字級時間戳 → words/lines JSON + SRT + ASS（M105 斷行、強制台灣繁體） |
| `render_plan.mts` | `cd app && npx tsx ../tools/render_plan.mts plan.json --out o.mp4 --covers dir [--voice vo.mp3]` | EditPlan JSON → 切片/合併/配樂 duck/燒字幕/字卡 → VideoToolbox 硬編 → 封面；`--voice` 疊旁白；預設 loudnorm -14 LUFS |
| `cover.py` | `/usr/bin/python3 tools/cover.py --video o.mp4 --at 12 --out cover.jpg --layout long|short --theme <theme> --title "第一行|*關鍵詞*" [--chip …] [--emoji ‼️] [--sub …]` | **吸睛封面**：大臉裁切 + 調色 + 底部漸層 + 2 行粗體標題（一詞換色）+ 註解框 + emoji 貼紙 |
| `plan_times.py` | `python3 tools/plan_times.py plan.json [--lines tx/lines.json]` | 檢查 plan：段落起訖 / 時長合規 / 字幕字卡溢出 / 鉤子與角標有沒有 / 口白落在哪段 |
| `fetch_fonts.sh` | `./tools/fetch_fonts.sh` | 下載 16 套 OFL 繁中字型到 `kit/assets/fonts/`（不入庫） |
| `styles.json` | — | **風格系統**：6 個 theme（podcast-clean / pov-red / vlog-pop / bilingual-doc / soft-box / cinema-serif）× 字幕 + 9 種字卡；render / CapCut / cover 共用 |
| `export_capcut.py` | `python3 tools/export_capcut.py plan.json --name 專案名 [--voice vo.mp3] [--replace] [--open]` | **EditPlan → CapCut 草稿**（影片段/配樂/旁白/字幕/字卡/封面全部可編輯），素材硬連結進草稿資料夾（Mac App Sandbox 只讀得到 ~/Movies），並登錄到 CapCut 專案列表。CapCut 必須先關閉 |
| `qa.py` | `python3 tools/qa.py o.mp4 --audio --contact c.png [--ass subs.ass] [--pacing] [--dead-air] [--sheets dir]` | 交付前機械 QA（頻閃/黑邊/響度/尾靜音/A-V 同步/字幕溢出/cut 密度/死空檔） |
| `to_tw.mjs` | `echo 文字 \| node tools/to_tw.mjs` | 簡→台灣繁體（opencc-js s2twp） |
| `plan.example.json` | — | EditPlan 範本（欄位說明在 `app/engine/plan/schema.ts`；字卡範本 id 在 `app/engine/templates/cardTemplates.ts`） |

旁白：`cd kit && /usr/bin/python3 -m src.narrator.narrate --text "…" -o vo.mp3`（edge-tts 主、macOS say 備援）。

> Python 注意：**只有 `/usr/bin/python3`（3.9）裝了 openai-whisper 與 edge-tts**；Homebrew 的 python3（3.14）沒有。
> ffmpeg 一律用 `kit/bin/`（含 libass；Homebrew 的 ffmpeg 8 缺 libass 燒不了字幕）。app 用自己的 `ffmpeg-static`。
