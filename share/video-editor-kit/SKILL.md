---
name: video-editor-kit
description: 可攜版「Claude 當導演」剪片工具包，任何一台 Claude Code 裝上就能剪。三條產線：短影音（9:16、60 秒內、開頭 Hook）、長影音（16:9、精彩預告加章節）、口播 A-roll 跳剪（去 NG、重拍、贅字，逐刀嘴型對齊）。流程：素材盤點並用眼睛看縮圖、whisper 轉錄、選字幕字卡 theme（6 套，拆解自百靈果、一盞、HOOK、阿滴、Kusdream、壹加壹）、Claude 寫 EditPlan、渲染（燒字幕字卡、配樂 duck、-14 LUFS）、機械 QA 加逐刀嘴型檢查加抽幀自檢、做封面、交付 mp4 或 CapCut 草稿。內含可執行腳本與一鍵安裝（含 libass 的 ffmpeg、whisper、繁中字型）。使用者只要提到剪片、剪輯、剪一支、短影音、Shorts、Reels、抖音、精華、口播、跳剪、剪掉 NG、重拍、A-roll、上字幕、字卡、配音、旁白、卡點、封面、縮圖、影片 QA、嘴型對不上、匯到 CapCut，或丟一批影片、螢幕錄影要變成品，都要用這個 skill。
compatibility: macOS 為主（Linux 大部分可用，Windows 未測）。需要 Node 18+ 與 Python 3.9+；含 libass 的 ffmpeg、whisper、字型由 scripts/setup.sh 安裝。
---

# Claude 當導演：剪片工具包（可攜版）

你親自看素材、寫 EditPlan、下渲染、驗成片、做封面。每一支都跑同一條線，不要跳步：
跳過「看畫面」就會編出對不上畫面的字幕；跳過 QA 就會交出嘴型漂移、字幕燒不上去的片。

**路徑約定**：`$S` = 這個 skill 的資料夾（載入時顯示的 Base directory，通常是 `~/.claude/skills/video-editor-kit`）。腳本在 `$S/scripts/`，細節在 `$S/references/`：

| 什麼時候讀 | 檔案 |
|---|---|
| 選 theme、字型、字卡怎麼寫 | `references/styles.md` |
| 寫 plan.json（欄位、時間換算、遠景素材 cutlist） | `references/editplan.md` |
| 想知道六個頻道實際怎麼剪、縮圖公式 | `references/reference-decks.md` |
| 工藝鐵則、17 條反模式（QA 時對照） | `references/craft-rules.md` |
| 口播 A-roll 跳剪（去 NG / 重拍 / 贅字） | `references/aroll-jumpcut.md` |
| 做封面（本機合成 / 生成式 prompt 範本） | `references/cover.md` |
| 任何「怪怪的」：嘴型漂、whisper 漏句、字幕不見、顏色發白 | `references/pitfalls.md` |
| 安裝失敗、手動安裝、換 ffmpeg / Python | `references/setup.md` |

## 第 0 步：環境（每個 session 第一次剪片先跑，約 5 秒）

```bash
S="<skill 資料夾>"
python3 "$S/scripts/doctor.py"
```
- `READY`：照報告最後三行設定 `S` / `PY` / `TSX`，之後所有指令都用它們（每個 Bash 呼叫都要重新帶上）。
- `PARTIAL` / `NOT_READY`：先跟使用者說缺什麼、要下載多少（Node 套件約 70MB、whisper＋torch 1–2GB、字型約 150MB；第一次轉錄還會下載 1.5GB 模型），同意後跑 `bash "$S/scripts/setup.sh"`（可重跑；只想先試渲染加 `--no-whisper`）。
- 為什麼一定要這步：Homebrew 的 ffmpeg 沒有 libass，字幕會燒不上去；系統 Python 常常沒有 whisper。doctor 會挑出對的 ffmpeg 與 Python。

專案夾建議 `<專案>/{raw,work,out}`；素材不搬也行，plan 裡一律寫絕對路徑。

## 第 1 步：判定產線與 theme

| | 短影音 | 長影音 | 口播 A-roll |
|---|---|---|---|
| 什麼時候 | Shorts / Reels / 抖音、精華 | YouTube 正片、vlog | 對鏡頭講話、重拍很多次、要先出乾淨初稿 |
| 規格 | 9:16 1080×1920；沒指定長度就抓 30–60s（上限 60） | 16:9 1920×1080、> 60s | 素材原比例（通常 9:16） |
| 結構 | Hook(0–2s) → 鋪陳 → 3 個節拍 → 爆點 → 收尾 / CTA | 精彩預告 30–60s → 片頭卡 → 開場 → 章節 ×N → 結尾 | Hook 句 → 正片（照腳本）→ 結尾 CTA |
| 節奏 | 快剪 / b-roll 每段 1.5–3s；口播一句可到 5–6s，但超過 3s 要有畫面變化（推近、字卡、放大句）；對話換人就切 | 預告每段 2–3s；正片 3–8s；靜止不超過 5s | 句間約 0.15s；換段落多留 0.3s |
| 字幕 | 一句 ≤ 12 字、置中偏下、大 | 一句 ≤ 18 字、置底、小 | 初稿先不上；要成品就把 A-roll 成片當一段丟 render_plan（aroll-jumpcut.md 第 9 節） |
| 工具 | render_plan | render_plan | `aroll.py` → 讀 `references/aroll-jumpcut.md` |

**口播素材（對鏡頭講、有重拍）要剪成有字幕的 Reels**：一律兩段式——先走 A-roll 產線剪乾淨（重拍判斷、切點精修、逐刀嘴型都在那邊），再把 A-roll 成片當成**單一段落**丟 render_plan 上字幕、字卡、配樂。不要用 render_plan 多段直接剪重拍素材。

theme（完整表在 `styles.md`，一支片只用一個）：短片對話 → `podcast-clean`；短片一人對鏡頭 / 開箱 / reaction → `pov-red`（常駐紅底標題，風格強烈）；使用者要「乾淨、簡單」→ `podcast-clean`（不放問題卡）或 `soft-box`；長片 vlog → `vlog-pop`；跨文化外語 → `bilingual-doc`；美食 / 質感生活 → `soft-box`；旅拍 / 器材 / 品牌故事 → `cinema-serif`。每個 theme 都支援放大句（takeover）與插卡（insert）；直式輸出自動套平台 UI 安全區。

## 第 2 步：素材盤點（機械＋眼睛）

```bash
"$TSX" "$S/scripts/analyze.mts" --out work/analysis.json --sheets work/sheets [--music bgm.mp3] raw/*.mov
```
- 讀 `analysis.json`（時長 / 解析度 / 音軌 / 場景切點 / 候選段 / 節拍），**一定用 Read 看 `work/sheets/*.png`**。不看畫面寫字幕 = 編造。
- 素材夠不夠撐結構現在就判斷：短片至少 8 段可用畫面，長片預告至少 8 個爆點鏡頭。不夠就直說，不要硬湊。
- 同機位口播的場景切點 / 候選段沒有參考價值（整支一個鏡頭），挑段改看逐字稿與 `aroll.py islands`。
- iPhone 素材先確認是不是 HDR、有沒有旋轉、前鏡頭是不是鏡像（畫面上的字左右相反 → 問要不要 `hflip`）；螢幕錄影要裁 UI、遮個資（`pitfalls.md`「畫面」節）。

## 第 3 步：口白

- **素材有口白**：
  ```bash
  "$PY" "$S/scripts/transcribe.py" raw/clip.mov --out-dir work/tx/clip --model medium --max-chars 12   # 橫式用 18；有確定寫法的專有名詞才加 --prompt "名詞1、名詞2"
  ```
  產出 `words.json`（字級時間）、`lines.json`（斷好的字幕行，時間是**素材時間**）、`subs.srt/.ass`。lines.json 是起點不是成品：誤字、斷點要手動修；只修 whisper 誤字，不改講者原話。`--prompt` 亂帶（或照抄佔位字）會被 whisper 當成聽到的內容吐回來。品牌名聽不準、畫面也看不清 → 問使用者，確認前不寫進字幕。同一句重拍很多次的素材 whisper 會漏句 → 走 A-roll 產線的 `islands` / `retx`。
- **要 AI 旁白**：先寫稿（介紹式：定位 / 數字 / 賣點 / CTA ≥ 3 項；數字要有來源），再
  `"$PY" "$S/scripts/narrate.py" --text-file work/script.txt -o work/vo.mp3`（edge-tts 台灣女聲，斷網退 macOS say），然後 transcribe `vo.mp3` 拿時間。
- **對話型（podcast）**：每個氣口一句；笑聲、動作也打（「哈哈哈哈」「*忍不住笑出來*」）。

## 第 4 步：寫 EditPlan（`work/plan.json`，欄位見 `editplan.md`）

### 短影音骨架
1. `theme`、`output` 9:16、`fit: "blur"`（橫素材）或 `"crop"`。
2. **Hook**：第 0 段放全素材最強畫面；`hook-header` 字卡從 0 秒起（pov-red 常駐到片尾；podcast-clean 只 0–2s，寫成問句）。
3. 段落 1.5–3s、出點對 `music.beats`；對話換人就切；同一人連續講可跳接（拿掉贅詞空檔）。
4. 字幕從 `lines.json` 抄，數字 / 關鍵詞放 `emphasis`；引用用「」；來源放 `sub`。
5. 爆點 3–5 句用 `"style": "takeover"` 取代那句字幕；結尾 2s 收尾句 + CTA；**最後一段出點在最後一個字之後留 ≥ 0.4s**（片尾有 0.3s 淡出）。

### 長影音骨架
1. `output` 16:9、`fit: "crop"`。
2. **精彩預告（0 → 30–60s）**：整支挑 8–15 個爆點（情緒、衝突、數字、結果）每段 2–3s；`banner`「精彩預告」蓋到預告結束。
3. 片頭卡 2–3s（`title` + `sub`：節目名 / EP / 日期）→ 開場對鏡頭 10–20s。
4. 章節 ×N：每章開頭 `chapter` 或 `insert` 章節卡；新人物第一次出現 `name-tag` 3s；外部畫面 `footnote` 標來源；外語每句 `sub` 英文。
5. 結尾：總結 + 下集預告 / CTA；片尾留 5s 靜態畫面給 end screen。

### 一次只有一個文字焦點（必守）
畫面上只允許「畫框元素」（`hook-header`＋`label`、`series`、長片 `banner`）＋**一個**文字焦點：一般字幕 / takeover 放大句 / insert 插卡，三選一。重點句用 takeover 取代字幕，不要疊字卡；章節、清單、引言用 insert 插卡（畫面模糊、字幕暫停）。寫完跑：
```bash
"$PY" "$S/scripts/plan_times.py" work/plan.json --target 30 --src-lines raw/clip.mov=work/tx/clip/lines.json   # 每支素材各給一次
```
它會把素材口白換算成成片時間（寫字幕照這份抄；跨段、只剪進一部分的句子會標出來），並列出段落時長、總長、字幕太長 / 溢出、片尾太趕、鉤子 / 角標缺漏、焦點衝突、theme 不支援的樣式。遠景演講素材（講者很小）改寫 cutlist.json 交給 `cutlist.py`，自動重新取景、留氣口、裁掉插卡期間的字幕（`editplan.md` 最後一節）。

### 共同鐵則
- 一個 theme、字幕位置固定、同 kind 字卡同位置；每行最多一個強調色。
- 不編造字幕、數字、地名、價格；沒畫面的賣點不寫。台灣繁體；不留黑邊、錄影 UI、個資。
- **燒錄的字幕不放 emoji**（會變方框）；emoji 只放 CapCut 草稿或封面。

### 4.5 字幕對回真實口白（只在素材單檔 > 5 分鐘、whisper 時間明顯漂移時跑）
```bash
"$PY" "$S/scripts/align_subs.py" work/plan.json --model medium --report
```
把成片音訊串起來重辨識、字幕單調對回真實字時間、靜音修邊。它也會對錯：whisper 把字擠在一起、或想移動超過 `--max-move`（預設 0.4s，長檔漂很多可放寬到 1.5）的句子會保留原時間並標出。跑完 `--report` 裡移動超過 0.3s 的句子，一定用 `review_frames.py --subs` 或 `aroll.py view` 確認。改過 plan 再重跑不會蓋掉你的修改。短片用 `--src-lines` 換算的時間通常就夠準，不必跑。

### 片尾 CTA（使用者要導流時）
網址、品牌名**一定要問使用者**，不要自己填：
```bash
"$PY" "$S/scripts/make_cta.py" --out-dir work/cta --title "想知道更多？" --sub "完整資訊・合作洽談，歡迎聯絡我們" --url "<使用者給的網址>" --bg <成片抽幀.png> --dur 4
```
把 `work/cta/cta.mp4` 當最後一段加進 segments（cutlist 用 `"end_card": {"src": "cta/cta.mp4", "dur": 4}`）。結尾段要切在講者句尾，不要讓下一句的前兩個字漏進來。

## 第 5 步：渲染

```bash
"$TSX" "$S/scripts/render_plan.mts" work/plan.json --out out/<名稱>.mp4 [--voice work/vo.mp3] [--quality medium]
```
自帶字型、loudnorm -14 LUFS / 48kHz＋結尾 0.3s 淡出；`--voice` 疊旁白並自動壓低配樂。每段影像 / 音訊分開精準切、切點自動微淡入淡出，多刀也不會嘴型漂移或爆音。預設 `--quality high`（12Mbps，適合再加工）；直接發佈用 `--quality medium`（6Mbps）。`--covers` 只是快速預覽，正式封面走第 7 步。

## 第 6 步：QA（沒過就不是「剪完了」）

```bash
"$PY" "$S/scripts/qa.py" out/<名稱>.mp4 --audio --pacing --dead-air --contact out/contact.png
"$PY" "$S/scripts/sync_check.py" out/<名稱>.mp4 work/plan.json          # 有口白、超過 5 刀一定跑
"$PY" "$S/scripts/review_frames.py" work/plan.json out/<名稱>.mp4 --out out/review.png
"$PY" "$S/scripts/review_frames.py" work/plan.json out/<名稱>.mp4 --subs --out out/subs.png   # 有字幕就跑：每句一格
```
A-roll 產線：sync_check 用 `out/aroll_timeline.json`、review_frames 用 `out/aroll_plan.json`；逐刀頭尾再用 `aroll.py sheet` 看道具連續性。
- qa.py：頻閃、黑邊、響度、取樣率、尾靜音、總長 A-V、節奏、死空檔。**它的 A-V 只比總長**，逐刀嘴型要看 sync_check（PASS = 每刀 ±45ms 內）。
- 機械項全過後，**用 Read 看** `contact.png`、`review.png`（hook / 放大句 / 插卡 / 各段 / 結尾）與 `subs.png`（逐句：燒出來的字 = plan 的字），逐項確認：字幕對畫面、無簡體、無 whisper 誤字、字卡沒蓋到臉、沒黑邊、開頭 2 秒有鉤子、沒有 > 5s 靜止。對照 `craft-rules.md` 的 17 條反模式。
- 有 `[WARN]` 就修到過，或在回報裡明講為什麼可以接受（例如節奏 gate 誤判，附證據）。

## 第 7 步：封面（短影音、長影音成品每支都做；A-roll 初稿不做）

本機合成（任何環境都能跑）。用 `--plan` 從**原始素材**抽幀：`--at` 填成片時間，工具自動換算回素材（成片已經燒了字幕字卡，直接拿成片抽會疊兩層字）：
```bash
"$PY" "$S/scripts/cover.py" --plan work/plan.json --at <成片裡最有表情的秒數> --out out/cover.jpg \
  --layout short|long --theme <theme> --title "第一行|*關鍵詞*第二行" [--chip "小註解"] [--emoji "‼️"] [--sub "ft. 誰"]
```
公式：大臉佔 40–60%、標題 2 行每行 ≤ 7 字、一個關鍵詞換色、1–2 個註解框、一個貼紙、底部暗漸層。抽幀挑**張嘴 / 手指 / 驚訝**的表情；做 2–3 版用 Read 看過再交。`--theme` 不給就跟著 plan；直式版型已避開 IG 個人頁的 3:4 裁切（標題在 13% 高以下、註解框在 74% 高）。
有圖像生成工具可用時可以做生成式封面（prompt 範本與檢查清單在 `references/cover.md`）：交付時提醒使用者確認臉是本人、中文字沒錯。

## 第 8 步：交付

- 一定產出：mp4、`plan.json`、封面（A-roll 初稿除外）；口播 A-roll 另附 `剪輯清單.md`。
- 要在 CapCut 繼續編輯（macOS CapCut 國際版；**先完全關閉 CapCut**）：
  ```bash
  "$PY" "$S/scripts/export_capcut.py" work/plan.json --name "<專案名>" [--voice work/vo.mp3] --replace --open
  ```
- 回報：規格 / 時長 / 段數 / theme；鉤子與結尾的邏輯；封面用了哪個表情與關鍵詞；QA 與嘴型結果；**跟腳本或需求不一樣的地方**（沒錄到的句子、素材不夠的段）；需要使用者確認的事（語氣、片長、生成式封面的臉與字）。

## 進階工具

| 工具 | 用途 |
|---|---|
| `scripts/aroll.py` | 口播跳剪產線：energy / islands / retx / win / view / sheet / cuts / build / cutlist / sync |
| `scripts/cutlist.py` + `reframe.py` | 遠景演講 / 活動素材：每段各自裁講者或投影幕、自動留氣口、吸附靜音 |
| `scripts/preview_cards.mts` + `design_sheet.py` | 字幕字卡樣式先燒在靜態畫面上給使用者挑，再正式渲染 |
| `scripts/narrate.py` | AI 旁白（edge-tts / macOS say），可依 SRT 對時 |
| `scripts/make_cta.py` | 片尾 CTA 卡（標題 + 網址 + QR） |

## 絕對不做
- 不看畫面就寫字幕；編造數字、地名、網址、品牌名。
- 簡體字；黑邊；錄影 UI 或個資留在畫面上。
- QA 有 `[WARN]` 或 sync_check 沒 PASS 就說剪完。
- 一支片混兩個 theme；燒錄字幕放 emoji。
- 用 Homebrew 的 ffmpeg 或隨便一支 python3 跑腳本（一律用 doctor.py 挑出來的 `$PY` / `$TSX`）。
