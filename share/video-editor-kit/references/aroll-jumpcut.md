# 口播 A-roll 跳剪產線（去 NG、去重複、嘴型零漂移）

適用：一個人對鏡頭講話（開箱、選品、知識分享、業配口播），同一句重拍很多次、講一半停、整理頭髮、伸手關錄影……要剪成**乾淨通順的初稿**；要成品（上字幕、配樂）就接第 9 節。
工具：`scripts/aroll.py`（子指令）＋ `scripts/transcribe.py` ＋ `scripts/sync_check.py`。`$S`、`$PY`、`$TSX` 見 SKILL.md 第 0 步。

實戰數據（一支 IG 選品口播）：9 支 iPhone 直式素材約 11 分半 → 1 分 40 秒、40 刀；開場那句重拍 22 次；逐刀嘴型 ±10ms。

---

## 1. 先確認需求範圍（使用者的話 → 要做到哪）

| 使用者說 | 要做 | 不要做 |
|---|---|---|
| 「剪掉 NG」「去掉重複」「連貫」「通順」 | 刪講錯重講、講一半、整理儀容、關錄影；同一句只留一條；句中猶豫停頓與句前換氣收緊（`in_mode: "tight"`） | 不搬動句子順序、不自己加 hook、**保留講者的口頭禪**（「我自己覺得」是講法，不是 NG） |
| 「冗詞贅字拿掉」「更精簡」「口頭禪去掉」 | 上面全部 ＋ 第 7 節去贅字 | — |
| 「剪成短影音 / Reels」「要有 hook」「上字幕」 | 上面 ＋ 第 4 節結構（hook 放第一刀、可加預告句）＋ 第 9 節上字幕；超過使用者要的長度就主動提出刪句建議 | — |
| 「不要放大縮小」 | 全部原始構圖 | 不用 punch-in |
| 沒提取景 | 原始構圖；交付時問要不要加推近 | 不預設 punch-in |

拿不準就照最保守的那一列做，在回報裡寫「還可以再做什麼」。

## 2. 盤點（先聽、再看、再量）

```bash
cd <專案>/work
RAW="/abs/素材資料夾"
CLIPS=(IMG_0001.mov IMG_0003.mov)          # 只列這次要剪的素材，不要整個資料夾
$PY "$S/scripts/aroll.py" energy --src-dir "$RAW" "${CLIPS[@]}"      # 印底噪 p10；> -58dB 代表環境吵
for c in "${CLIPS[@]}"; do
  $PY "$S/scripts/transcribe.py" "$RAW/$c" --out-dir "tx/${c%.*}"    # 有確定的品牌 / 產品名才加 --prompt
  $PY "$S/scripts/aroll.py" islands "$c" --src-dir "$RAW" --words "tx/${c%.*}/words.json"
  $PY "$S/scripts/aroll.py" retx "$c" --src-dir "$RAW" --words "tx/${c%.*}/words.json" --out "tx/${c%.*}/retx.json"
done
"$TSX" "$S/scripts/analyze.mts" --out analysis.json --sheets sheets "$RAW/IMG_0001.mov" "$RAW/IMG_0003.mov"
```
- `islands` 每一行 = 兩段靜音之間的一口氣。標「沒有字」或「每秒只有 x 字」的島 = whisper 漏聽（同一句重拍很多次時，whisper 常只吐第一句就停）。
- `retx` 預設只重轉可疑的島；整段轉錄的句子數明顯比實際講的少、或重拍很密（同一句拍十幾次）就加 `--all`。whisper medium 在 CPU 上每個島約 20–40 秒，`--all` 對 2 分鐘素材可能要十幾分鐘。
- `--prompt` 只放**真的會出現、而且確定寫法的專有名詞**（使用者給的腳本或 brief 裡的品牌、產品、人名），用頓號分開；不知道就不要帶。
- 同機位口播的 `analyze` 不會有場景切點，候選段沒參考價值；只拿它的縮圖總覽看畫面（誰在畫面、道具在哪、哪段在伸手關錄影）。
- 音量包絡快取在 `~/.cache/video-editor-kit/energy`，在哪個目錄執行都一樣。

### whisper 聽寫的可信度（看到這些就不要照單全收）
- **短窗（< 2 秒）不可靠**：`win` / `retx` 會自動前後補到 2 秒再聽，另外列出「窗內的字」。
- **幻覺**：同一小段一直重複（「在臺灣,在臺灣,…」）、把提示詞吐回來（「…的口白」「內容提到：…」）。工具會自動拿掉提示詞重聽；還是可疑就標 `⚠ 可能是幻覺`，**不要採用**。
- **重拍段落的字級時間**常漂 0.5 秒以上；一個字拉超過 1.5 秒的，`islands` 列在「時間不可靠的字」。
- 幾次聽寫互相矛盾（例如「的／了」各兩票）→ 用 `view` 數音節：一團 `#` / `@` 大約是一個字；還是分不出來就照畫面字幕常見寫法選一個，回報裡寫出來。
- 整段轉錄常漏「它」「的」這種輕聲字 → 驗收時用 `win` 逐刀重聽，不要只看整段轉錄。

## 3. 對腳本、挑 take

- 使用者有腳本 → 每一句找出所有 take；**沒錄到的句子列出來**（交付時要講），不要用別的話硬補、更不要自己生成。
- 同一句有多個 take，**依序比**：
  1. 講完整、沒口誤（講錯字、吃螺絲的淘汰）
  2. 符合使用者要的講法（要去贅字就挑沒贅字的；沒要求就不管）
  3. 畫面連續：跟前後刀的道具、手勢、頭髮一致（用 `sheet` 對照前後刀的頭尾幀）
  4. 以上都一樣 → 用**最後一條**（通常最順、表情最放鬆）
- **跨檔接句**（前後刀來自不同素材檔）：盡量接在句號或段落交界，不要接在句子中間；先用 `sheet` 比對兩邊的道具與構圖，會跳就把跨檔點移到換段落的地方；真的避不開就寫進回報。
- 拿不準講了什麼 → `win` 重聽：`$PY "$S/scripts/aroll.py" win IMG_0003:50.2:52.0 IMG_0004:12.0:14.5 --src-dir "$RAW" --out win.json`
- 拿不準表情 / 構圖 → `sheet` 拼三幀對照表再 Read：`$PY "$S/scripts/aroll.py" sheet IMG_0001:20.1:21.9 IMG_0001:14.0:15.8 --src-dir "$RAW" --out takes.png`
- Claude **聽不到語氣**：take 是依逐字稿、音量、畫面挑的 → 交付時明講，給剪輯清單讓使用者換。
- **品牌名、產品名聽不準也看不清**（whisper 跟畫面上的字對不起來、或畫面是鏡像）→ 不要自己決定寫法，列出來請使用者確認；確認前字幕和標題先不要出現這個名字。

## 4. 結構（使用者要短影音 / hook 時才動順序）

- **Hook 放第一刀**：最強、最短的一句（10–14 字內）。腳本的 hook 沒錄到 → 用錄到的最強一句，後面可接 1–2 句「後面會出現的亮點」當預告。
- 預告句會在正片再出現一次 → 使用者要求「去重複」時第一個拿掉。
- 正片照腳本順序；每個段落（每款產品 / 每個重點）開頭多留約 0.3 秒當換段呼吸。
- 結尾：收尾句 + CTA。腳本的 CTA 沒錄到 → 用實際講的那句，交付時提醒可補錄。
- 長度超過使用者要的（沒指定就 60 秒）→ 主動提出可刪的次要句（例：「另外它也有出其他顏色」這類補充句）。

## 5. 寫 takes.json → cuts

```jsonc
{
  "brief": "使用者原話（保留）",
  "src_dir": "/abs/素材資料夾", "fps": 30, "width": 1080, "height": 1920, "fade_ms": 10, "tail_fade": 0.3,
  "defaults": {"lead": 0.06, "tail": 0.08, "in_mode": "snap", "out_mode": "snap"},
  "takes": [
    {"label": "HOOK｜這三樣東西我每天都在用", "src": "IMG_0001", "in": 20.12, "out": 21.84, "lead": 0.04, "tail": 0.06},
    {"label": "P1｜第一個是我用了三年的保溫杯", "src": "IMG_0003", "in": 0.22, "out": 3.13, "lead": 0.10},
    {"label": "P1｜它還有出限定配色", "src": "IMG_0003", "in": 37.92, "out": 40.34, "in_mode": "fixed"},
    {"label": "P2｜喝起來有一種……", "src": "IMG_0005", "in": 14.0, "out": 15.0, "out_mode": "min"}
  ]
}
```
```bash
$PY "$S/scripts/aroll.py" cuts takes.json --out cuts.json
$PY "$S/scripts/aroll.py" view IMG_0005 13.5 16.0 --src-dir "$RAW"     # 難切的點看音量圖
```
- `label` 用「段落｜句子」：剪輯清單會照段落分組。
- `in` / `out` 先照 words.json / retx.json 抓大概（前後放寬 0.1–0.2 秒沒關係），交給 `cuts` 精修；重拍段落的 whisper 時間不要直接拿來下刀。
- 模式：
  | 模式 | 用在 |
  |---|---|
  | `snap`（預設） | 一般句子：入點找到真正起音（含軟起音）再留 lead；出點等尾音結束再留 tail；不會吃進鄰句 |
  | `tight` | 要「連貫、通順」：去掉句前換氣與猶豫，只從持續有聲開始。**只用在 `in_mode`**：用在出點會把句尾弱音節（了、款、感、子、品）當吐氣切掉 |
  | `min` | 句中硬切（兩個字之間沒停頓，例如拿掉句首贅字）：±0.12 秒內找能量最低、而且剛好在幀格線上的點 |
  | `fixed` | 你已經用 `view` 看過、確定的時間 |
- 句間空檔：lead 0.04–0.10、tail 0.06–0.20 → 接起來約 0.15 秒，聽起來是一口氣講完。
- **最後一刀**：`cuts` 會自動把 tail 加到 ≥ `tail_fade` + 0.12 秒，片尾淡出才不會壓到最後一個字；最後一刀用 `min` / `fixed` 就要自己留。
- `cuts` 會把 snap / tight 的入點往前、出點往後對齊到幀格線（build 用整數幀組裝），不會因為四捨五入切進字裡。
- 底噪高（energy 的 p10 > -58dB）→ `defaults` 加 `"auto_db": true`，門檻整組跟著底噪平移。
- `view` 圖例跟 `cuts` 的門檻對齊（dB）：` ` `.` 靜音（< -54，snap 視為沒聲音）｜`:` 軟起音 / 尾音（-54～-46）｜`-` 有聲（-46～-40）｜`=` 持續有聲（-40～-36）｜`#` tight 的起音門檻以上（-36～-26）｜`@` 大聲。

## 6. 取景：punch-in 是選項，不是預設

- 做法：`zoom` 1.12（輕推）/ 1.25（強調），`cx` / `cy` 設裁切中心（臉的位置，0–1）。
  - 每刀在原始與 1.12× 交替 → 遮掉跳剪時頭部位置的跳動
  - 感官高潮 / 關鍵句推到 1.25×；一句拆三刀時一刀比一刀近
- **有客戶明確不要**：實際回饋「不要放大縮小，一般尺寸就好」。使用者沒提 → 先出原始構圖，交付時問要不要加。
- 不用 punch-in 時，靠 `tight` 讓句子接得緊，跳剪痕跡反而不明顯。
- 1080×1920 素材放大 1.25× 等於用 864×1536 放大，畫質會軟；4K 素材才放心推。
- **前鏡頭自拍常是鏡像**（畫面上的字左右相反）→ 問使用者要不要翻正；要就在每個 take 加 `"hflip": true`（人物左右也會跟著反過來）。

## 7. 去贅字（只有使用者要求「冗詞贅字 / 精簡」時才做）

實際改稿清單：
- 句首口頭禪：「我自己覺得」「就是」「然後」「其實」→ 能找到沒講贅字的另一個 take 就換 take；沒有才用 `min` 在贅字後切
- 相鄰兩句重複的詞：「以上就是今天的**分享**」＋「也歡迎留言**分享**你的清單」→ 拿掉前一句
- 會在正片重複出現的預告句 → 拿掉
- 句中的猶豫停頓、每句前的換氣 → `in_mode: "tight"`

## 8. 組裝、驗收、交付

```bash
$PY "$S/scripts/aroll.py" build cuts.json --out ../out/aroll.mp4 --jobs 4
$PY "$S/scripts/sync_check.py" ../out/aroll.mp4 ../out/aroll_timeline.json          # 逐刀嘴型，PASS 才交
$PY "$S/scripts/qa.py" ../out/aroll.mp4 --audio --pacing --dead-air --contact ../out/contact.png
$PY "$S/scripts/review_frames.py" ../out/aroll_plan.json ../out/aroll.mp4 --out ../out/review.png --max 12
$PY "$S/scripts/transcribe.py" ../out/aroll.mp4 --out-dir ../out/tx_check                 # 重新聽寫：每句只出現一次、沒有半句
$PY "$S/scripts/aroll.py" cutlist ../out/aroll_timeline.json --video aroll.mp4 --out ../out/剪輯清單.md --title "○○｜A-roll 初稿"
```
- 重新聽寫對不上的地方，用 `win` 逐刀重聽確認（整段轉錄常漏輕聲字，見第 2 節）。
- 用 Read 看 `contact.png`、`review.png`（沒有字卡的片會自動抽各段中點）；接點的道具跳動用 `aroll.py sheet` 看每刀頭尾。
- `build` 做了什麼（都是踩過坑才這樣做）：
  - 入出點對齊到幀格線 → 每段剛好整數幀
  - **影像段、音訊段分開輸出**：同一個 ffmpeg 輸出同時寫影像（`-frames:v` 收尾）＋ PCM 時，每段音訊會被截 1–21ms，40 段串起來聲音比畫面快 0.43 秒，總長檢查照樣通過
  - 音訊逐樣本接合（每段剛好 幀數 × 1600 樣本 @30fps）；每刀 10ms 微淡入淡出 → 跳剪不爆音
  - 高通 70Hz ＋ 輕壓縮 ＋ 兩段式 loudnorm（-14 LUFS、TP -1.5）＋ 片尾淡出，輸出 48kHz
  - iPhone full-range（yuvj420p）與 HDR（HLG / PQ）自動處理，輸出 bt709 limited range
  - 分段檔用內容 hash 快取：改 takes.json 後重跑，只重做改到的段
  - 預設 `--crf 16`（約 9Mbps）：初稿是**中間檔**，還要上字幕、進 CapCut，畫質優先；要直接發佈就加 `--crf 20`
- **初稿不做封面**（上完字幕的成品再做）。
- 交付物：`aroll.mp4`、`剪輯清單.md`（每刀對回素材與入出點）、`aroll_timeline.json`、`aroll_plan.json`。
- 回報要寫：規格 / 長度 / 刀數；NG 怎麼處理（重拍幾次、用哪條）；節奏手法；**跟腳本不一樣的地方**（沒錄到的句子、實際講法不同）；要使用者確認的專有名詞；沒把握的切點與 take；QA 與嘴型結果。

## 9. 成品：上字幕 / 字卡 / 配樂（保留每一刀與 punch-in）

口播素材要剪成有字幕的 Reels，**一律先用本產線剪好 A-roll，再把 A-roll 成片當成單一段落丟給 render_plan**。不要回頭用 render_plan 多段剪原始素材：重拍判斷、切點精修、每刀微淡入淡出都在 aroll.py 這邊。
```bash
$PY "$S/scripts/transcribe.py" ../out/aroll.mp4 --out-dir tx_final --max-chars 12     # 時間就是成片時間；有確認過的專有名詞再加 --prompt
```
```jsonc
{ "version": 2, "brief": "…", "mode": "short", "theme": "soft-box",
  "output": {"aspect": "9:16", "width": 1080, "height": 1920, "fps": 30, "fit": "crop"},
  "music": {"src": "/abs/bgm.mp3", "volume": 0.35, "duckUnderSpeech": true},
  "segments": [{"id": "aroll", "src": "/abs/out/aroll.mp4", "in": 0, "out": 99.53}],
  "subtitles": [ /* 從 tx_final/lines.json 抄，修誤字；太長的句子拆開 */ ],
  "cards": [ /* hook-header、insert 插卡…；每個 theme 都支援 takeover 放大句與 insert */ ] }
```
```bash
$PY "$S/scripts/plan_times.py" work/final_plan.json --lines tx_final/lines.json       # lines 已經是成片時間，用 --lines
"$TSX" "$S/scripts/render_plan.mts" work/final_plan.json --out ../out/final.mp4
$PY "$S/scripts/review_frames.py" work/final_plan.json ../out/final.mp4 --subs --out ../out/subs.png   # 逐句看字幕
```
只有一段 → 不會有多刀漂移；out 用 aroll.mp4 的實際長度（ffprobe 看）。想在 CapCut 裡手動上字 → `export_capcut.py` 用 `aroll_plan.json`（指回原素材，但不含 punch-in）。
