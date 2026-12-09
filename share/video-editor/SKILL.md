---
name: video-editor
description: Claude 親自當導演的本機自動剪片 skill（免費、繁中、可重現、可交 CapCut 續剪）。主力是短影音（9:16、60 秒內、開頭 Hook；幽默開箱、口播、生活、試穿），也做長影音（16:9、精彩預告＋章節）。流程：用眼睛看素材＋音量條 → 分段轉錄＋多模型交叉辨識（不把幻聽、同音錯字燒進字幕）→ 量畫面水平／梯形並追蹤主體 → 寫剪輯清單 edit.json（hook、笑點、字幕字卡、音效）→ 音量谷切點 → 逐幀校正＋推近拉遠建 A-roll → 一行小底框字幕＋無底框標題 → 無配樂＋iMovie 音效（或配樂床）→ -14 LUFS 合成 → 逐事件抽幀自檢 → 真實畫面封面 → 交付成品、手機預覽、剪輯清單，並匯出 CapCut 草稿（每刀一段、字幕字卡音效分軌）用 CapCut 打開 → 依回饋出 v2、v3。工具鏈在「剪輯」repo（ROOT，見 skill 的環境事實）。只要使用者說剪片、剪輯、剪一支、短影音、Shorts、Reels、精華、上字幕、字卡、小標題、hook、配樂、音效、畫面歪／水平／置中、隨機放大縮小、封面、縮圖、再剪一版／迭代／照這個修、參考某支影片的呈現、影片 QA、匯到 CapCut／用 CapCut 打開／CapCut 編輯檔，或丟一個素材資料夾要變成品，都用這個 skill。
---

# Claude 當導演：本機自動剪片（v3）

你親自看素材、聽口白、決定 hook 與笑點、寫剪輯清單、下渲染、逐格驗收、做封面、交付，並能依回饋出下一版。
每一步存在都有原因：沒看畫面寫的字幕會對不上；沒交叉辨識會把 whisper 的幻聽和同音錯字燒進影片（使用者在現場，一眼就看出來）；沒逐事件抽幀會交出字卡蓋臉、標題擋臉的片。
細節與踩坑都在 `references/`，需要時再讀（表格在最後）。

## 環境事實（已驗證，不要猜）

| 項目 | 事實 |
|---|---|
| 根目錄 `ROOT` | 「剪輯」repo 的絕對路徑：**先讀這個 skill 資料夾裡的 `ROOT` 檔**（`setup.sh` 安裝時寫入，一行路徑）；沒有這個檔就是 `~/Documents/00. Other/剪輯/`。裡面：`tools/` 導演工具鏈、`app/` 字幕與渲染引擎、`kit/` ffmpeg／字型／方法論、`projects/` 每支片。新機器或缺東西時先跑 `bash ROOT/setup.sh --check`，紅字照它印的指令補 |
| 指令前綴 | `T="$ROOT/tools"`（ROOT 展開成絕對路徑，路徑有空格一定加引號）；Python 一律 `/usr/bin/python3`（3.9：whisper medium/small/base 已快取、cv2、PIL）；TS 工具 `cd ROOT/app && npx tsx ../tools/<x>.mts` |
| ffmpeg | `ROOT/kit/bin/ffmpeg`、`ffprobe`（ffmpeg-static 6.0、含 libass；`setup.sh` 從 `app/node_modules` 複製過來）。Homebrew 版沒有 libass，字幕燒不上去 |
| 音效 | iMovie 內建 iMovie／iLife Sound Effects（免版稅、可用在自己的作品）→ `tools/sfx_library.py` |
| CapCut | 國際版（App Sandbox），草稿在 `~/Movies/CapCut/User Data/Projects/com.lveditor.draft/`；寫草稿前 CapCut 必須完全關閉。**剪輯本身不是在 CapCut 裡做的**（本機工具鏈算出成品），CapCut 草稿是交給使用者接手微調的編輯檔 |
| 專案夾 | `ROOT/projects/YYYY-MM-DD_<名稱>/{raw,work,out}`；每一版 `work/v1`、`work/v2`；`work/clips.json`（水平）、`work/track.json`（主體位置）、`work/sfx/` |
| 交付 | 使用者素材資料夾旁的 `02_成品/`，檔名帶版號（`_v1`、`_v2`），舊版保留不覆蓋 |
| Shell | zsh：`"$VAR:l…"` 的 `:l` 會被當修飾子吃掉 → 用 `${VAR}`；沒匹配到的萬用字元會讓整行中止。長參數一律寫進 Python |

## 使用者預設（作者的預設口味，2026-09-13 回饋；使用者當次明講的要求優先）

- **聲音**：不放配樂，放音效。使用者明確要配樂才做配樂床（用生成的要花點數＋下載檔案，先問）
- **字幕**：一行一句、小底框（theme `pov-clean`）；兩行底框疊成一塊＝不合格
- **標題**：白色粗斜體、無底框、關鍵字黃（一盞 2026 風格）；**不加** 01／詞窮 這種分段小標
- **不要 AI 感**：字幕保留口語和語助詞、不燒 emoji、吐槽字卡少而準、真實音效、封面用影片裡的真實畫面
- **水平要正**：口播素材一定量水平，使用者看得出 1–2°
- **一致性**：使用者會拿不同支片互相比較（2026-09-18 回饋「品質參差不齊」）。每支片交付前都要跑 `delivery_check.py` 到全綠，不要靠當次記不記得跑完流程
- **交付**：成品 mp4＋手機預覽版（<30MB 才傳得到手機）＋封面 2 款＋剪輯清單.md＋**CapCut 草稿，並用 CapCut 打開到該專案**（使用者 2026-09-13 要求「完成後用 CapCut 打開編輯檔」）

## 第 0 步：產線與需求清單

- 9:16、≤60 秒、開頭 hook → **短影音產線（下面整套）**；16:9、>60 秒、精彩預告＋章節 → 最後一節「長影音」。
- 把使用者的話拆成可勾選的清單（聲音／字卡／小標題／畫面／hook／長度／參考連結／特別指定的畫面），交付時逐條回報做到了什麼。
- 給了參考影片連結：IG／Threads 常要登入才能播 → 改開 `…/reel/<id>/embed/` 看封面畫面；**不要登入**。看不到片中細節就老實說，請使用者傳螢幕錄影。

## 短影音產線（每支都跑）

路徑慣例：`P=ROOT/projects/<專案>`、`S=<素材資料夾>`、`V=$P/work/v1`。

### 1. 看素材（機械＋眼睛）
```bash
/usr/bin/python3 $T/peek.py dense "$S"/*.mov --out-dir $P/work/dense          # 每 2 秒一格＋音量條
/usr/bin/python3 $T/peek.py strip "$S/IMG_1.mov@95.5-102.5:20" --out-dir $P/work/detail   # 笑點／動作細抽
```
每張 sheet 都用 Read 看。音量條有聲音但逐字稿沒字＝漏掉的台詞或笑聲；突然 3–4 常是大笑。短片至少要有 8 個可用畫面，不夠就直說。

### 2. 口白：分段轉錄＋交叉辨識（→ `references/transcription.md`）
```bash
/usr/bin/python3 $T/transcribe_vad.py "$S"/*.mov --out-dir $P/work/tx          # 讀每支的 readable.txt
/usr/bin/python3 $T/crossdecode.py "$S/IMG_1.mov@38.5-40.4" "$S/IMG_1.mov@95.3-98.4"   # 含糊句投票
/usr/bin/python3 $T/speaker_levels.py "$S/IMG_1.mov" --words $P/work/tx/IMG_1/words.json   # 誰在講
```
- 不用舊的 `transcribe.py` 當主力：素材開頭有靜音時，它會把 prompt 幻聽成一句，再吞掉後面的對話。
- 只有「多數非 prompt 設定都聽到」的字才上字幕。對不起來就不上逐字字幕：用使用者給的說法做字卡，或整句剪掉，並列進交付的「請你確認」。
- 同音詞要特別小心（香蕉味→橡膠味、死了三→數到三）。故事的主角名詞拿不準，就問使用者。
- 鏡頭外朋友的台詞通常 -45～-55 dB。字幕改用淡藍色，並用 `gain_ranges` 補音量。

### 3. 找 hook 與笑點（→ `references/comedy-editing.md`）
- hook 二選一：懸念型（講到一半就切、答案留到後面）或整批素材最強的視覺笑點。使用者指定的畫面（例：「媽媽數到三」）要翻遍逐字稿、同音詞和抽幀去找。
- 笑點工具箱：重複字加遞增推近、伏筆字卡、憋笑字卡、吐槽前急停、動作笑點拉遠、後段呼應。開箱段照動作動線「順剪」。

### 4. 水平與主體（→ `references/leveling-framing.md`）
```bash
/usr/bin/python3 $T/level_measure.py lines "$S/IMG_1.mov" --mask "<人物>;<地毯>" --out-dir $P/work/tilt
/usr/bin/python3 $T/level_measure.py scan "$S/IMG_1.mov" --k <lines 的 k> --regions "左:…;右:…" --out-dir $P/work/tilt
/usr/bin/python3 $T/level_measure.py verify "$S/IMG_1.mov" 14 0,0.6,1.2,1.8 --k <k> --regions "…" --out-dir $P/work/tilt
/usr/bin/python3 $T/track_subject.py "$S"/*.mov --out $P/work/track.json
```
- `lines` 的初估只是參考，出現「可信度低」一定要跑 `scan`。
- 最後用 `verify` 的 1:1 對照圖定案，寫進 `work/clips.json`。

### 5. 寫剪輯清單 `$V/edit.json` → `make_edit`
格式見 `tools/make_edit.py` 開頭說明與 `references/editplan.md`。重點：
- 總長先問使用者要幾秒（使用者要過 15 秒版）；每刀 0.8–1.2 秒（2026-10-18：1.65 秒被嫌太慢），蒙太奇段可以 0.33–0.5 秒連打；hook ≤4 秒。
- **使用者指定歌曲時**：先用 WebSearch／firecrawl 查那首歌的 BPM（歌手可能記錯，一併更正）。
  一拍不是整數幀時（例如 141 BPM = 12.766 幀），每個切點用「絕對拍數 × 60/BPM × fps → 四捨五入」算，**不要累加**，誤差才不會漂。
- **對到拍**：用 0.5 秒（15 幀）的拍點格排，段落邊界一定要踩在拍上。旁白段受口白長度綁住 → 把旁白片段湊成 15 幀的倍數
  （不夠就把剪掉的換氣接回去），段內再等距細分；非旁白的刀一律用 15 或 10 幀的倍數。
- **動作的刀切在動作最開的那一幀**（用 `peek.py strip` 抽到逐幀再挑，不要用每 0.5 秒的圖決定）；使用者說「跳剪」就是不要套轉場，
  靠素材本身的動態模糊＋一個 whoosh 帶過去。小字卡的進場動畫壓在同一幀落下＝「小動畫輔助」。
- **轉場要由動作帶出來**：壓在動作最大的那一幀（例：丟完鞋子、腳踢過去的瞬間），接到同一個動作的另一個畫面最好；不是每一刀都加。
- `frame: "face"` 把臉放在 `face_y≈0.40`，避開頂部標題；遠景全身時臉很高，用 `header.start_seg` 讓標題晚點出現。
- **高級感小標**（使用者說「有質感」「低調點綴」時）：`{kind:"footnote", font:"rounded-medium", size:0.023, box:null, stroke:null,
  shadow:0.115, spacing:0.34, pos:"bottom", align:"left", margin:0.085, animation:"none"}` —— 細圓體、無底框無描邊、寬字距、左下角、淡陰影。
  一支片點綴 1–2 張就好；去人像字卡也只做一張。
- 字幕一行 ≤12 字，放大句（takeover）一支 3–5 句。吐槽字卡用 `"style": "roast"`，放在畫面下方、避開臉。
- 要「口白不斷、畫面切 B-roll」：段落加 `"audio": {"src": "IMG_xxxx", "in": 12.4}`（畫面一支、聲音另一支），
  字幕改用 `tl_start`/`tl_end`。旁白片段的接點必須落在刀的邊界、入點先吸到幀格，否則剪掉的停頓會被播回來。
```bash
/usr/bin/python3 $T/make_edit.py $V/edit.json $V        # → cuts.json / plan.json / timeline.json（印時間軸）
```

### 6. 切點稽核
```bash
/usr/bin/python3 $T/cut_audit.py edit $V/edit.json --src-dir "$S"
/usr/bin/python3 $T/cut_audit.py window "IMG_1@86.4-87.25" --src-dir "$S"
```
whisper 的字尾時間常把停頓算進去，入出點以音量谷為準。出現「語音持續!」就用 `window` 找谷，改 `edit.json` 後重跑 `make_edit`。

### 6.5 洗口白（使用者嫌「雜音太多」「只要聲音」時必做）
```bash
/usr/bin/python3 $T/clean_vo.py "$S/IMG_xxxx.mov" --words $P/work/tx/IMG_xxxx/words.json --out $V/vo_clean.wav --spectral 2.0
# 有現場音的 B-roll（沒有逐字稿）：不給 --words，改用能量閘門
/usr/bin/python3 $T/clean_vo.py "$S/IMG_yyyy.mov" --out $V/broll_clean.wav --spectral 2.0
```
兩層一起做：照逐字時間表把**字與字之間**的空檔壓 18dB，再用 `--spectral 2.0` 做頻譜減法處理**人聲底下**的噪音
（噪音剖面從空檔量，不是盲估；句內 SNR 22 → 36dB，人聲只掉 1.3dB）。只做前者使用者還是會嫌吵。輸出同長度同時間軸 → `audio.src` 指這個檔（絕對路徑）、`audio.in` 沿用。
**洗完一定要重跑一次 `transcribe_vad` 確認沒有字被吃掉。** 這版 ffmpeg 的 afftdn 只會讓 SNR 變差，不要用。
沒有人聲的刀直接 `"mute": true`（先量 RMS 與動態：純底噪的 RMS −52～−54、動態 11–15dB；真有現場音的 RMS −37、動態 20dB 以上要留）。
全靜音後片尾會整段沒聲音 —— 2026-10-18 問過使用者，回答「安靜沒關係」，**不要自作主張補音效**。

### 7. 聲音設計（→ `references/audio-sfx.md`）
```bash
/usr/bin/python3 $T/sfx_library.py preset comedy --out-dir $P/work/sfx/imovie
```
把音效寫進 edit.json 的 `sfx`，名稱格式是 `imovie/Cartoon_Boing`；放在字與字的空隙，長音效加 `dur`／`fade`。

### 7.5 轉場（使用者要「有轉場」才做）
```bash
/usr/bin/python3 $T/transitions.py $P/out/aroll_v1.mov --spec $V/transitions.json --out $P/out/aroll_v1_tr.mov
```
build_aroll 只會硬切。`transitions.py` 只借切點前後各 2–4 幀就地改寫（甩鏡／推進／白閃／雜訊／旋轉），
**總幀數與聲音不動** → 字幕、音效時間全部不受影響；接著 finish 用 `aroll_v1_tr.mov`。
每個轉場配一個 whoosh（`imovie/Sweep_Motion`、`Basketball_Net_Swish`、`Title_Flange_Sweep_Hit`）。
QA 時 `sync_check` / `delivery_check` 要加 `--transitions $V/transitions.json`，否則轉場會害畫面切點偵測誤報。

### 7.6 去人像字卡（字在人後面；使用者說「去人像字卡」「字跟著人」「IG 那種大字」時做）
```bash
/usr/bin/python3 $T/subject_cards.py $P/out/aroll_v1_tr.mov --spec $V/subject_cards.json --out $P/out/aroll_v1_sc.mov
```
逐幀用 u2net 取人像遮罩（模型已在 ~/.u2net），字畫在人後面；總幀數與聲音不動。約 0.4s/幀。
**字放頭的高度**：主體站著不動時，放肩胸高度會被軀幹吃掉兩三個字、永遠看不到；放頭的高度只會被窄窄的頭擋住中間一個字。
字寬要先算（超過畫布寬就會被切）。接著 finish 用 `aroll_v1_sc.mov`。

### 8. 建 A-roll → 字幕檔 → 合成
```bash
/usr/bin/python3 $T/build_aroll.py $V/cuts.json --out $P/out/aroll_v1.mov --jobs 4
cd ROOT/app && npx tsx ../tools/gen_ass.mts $V/plan.json $V/render/subs.ass
/usr/bin/python3 $T/finish_video.py --aroll $P/out/aroll_v1.mov --ass $V/render/subs.ass --out $P/out/<名稱>_v1.mp4 --preview [--boost a-b:dB]
```
- 短影音不用 `render_plan.mts`：配樂床和影片等長時它會卡死，而且多一次重編碼。
- 要配樂時才加 `--music bed.wav`。使用者要「TikTok 熱門音樂」時：有版權的抓不到，做法是把每一刀排在 120 BPM 的 0.5 秒格上、
  附一條拉成 120 BPM 的免版稅占位床（iMovie Jingles，`sfx_library.py fetch "Catwalk Long"`，原 123 BPM → `atempo=0.97561` 再切掉開頭 0.074s），
  讓使用者在 CapCut 換成想要的那首。有配樂床時 `delivery_check` 要加 `--sync-on <aroll>`，不然嘴型檢查會被配樂蓋掉而誤報。
- 素材很小聲（整體 < -30 LUFS）又有音效尖峰時，loudnorm 會打不到目標（限幅器把整體拉低）→ 先用兩三個 `--lufs` / `--tp`
  試跑、用 `qa.py --audio` 量 LUFS 與 TP，再決定最後那次的參數。實測 15 秒版要 `--lufs -12.2`、36.5 秒版要 `--lufs -13.0 --tp -2.2`。

### 9. QA（沒過就不是「剪完了」）
```bash
/usr/bin/python3 $T/review_events.py $V/plan.json $P/out/<名稱>_v1.mp4 $V/review --times 0.3,1.2,2.4,3.6
/usr/bin/python3 $T/delivery_check.py $P/out/<名稱>_v1.mp4 --ass $V/render/subs.ass --cuts $V/cuts.json --plan $V/plan.json \
    --timeline $P/out/aroll_v1.timeline.json --src-dir "$S" --transitions $V/transitions.json --deliver <02_成品> --capcut "<名稱>_v1"
```
- 音效寧少勿多：40 秒的片 5 個、15 秒的片 3 個就夠（2026-10-18：15 個被嫌太多）；每個音效都要綁在看得到的動作或段落換場上。
- `delivery_check.py` 是**總關卡**，一個指令查完：規格、響度與真峰值、機械 QA（頻閃／黑邊／尾靜音／A-V／cut 密度／死空檔）、字幕會不會爆框、簡體字、音效音量、逐刀嘴型同步、有沒有抽幀自檢、封面／手機預覽／剪輯清單／CapCut 編輯檔。
  **全部 `[OK]` 才算剪完**；每個 `[NG]` 都會印補救指令，`[--]` 是你沒給參數所以沒查到（別當成通過）。
- 它不會替你看畫面：每張抽幀還是要用 Read 看（字卡蓋臉、兩行底框疊加、hook 臉被標題擋、取景切到頭、朋友台詞顏色、錯字）。
- 有問題就回第 5 步改 edit.json，快取會讓只改到的段落重算。

### 10. 封面（每支必做，2 款）
```bash
/usr/bin/python3 ROOT/tools/cover.py --video $P/out/aroll_v1.mov --at <秒> --out $P/out/cover_A.jpg --layout short --theme pov-clean --title "第一行|*關鍵詞*" --accent "#FFE600" --face-y 0.40
```
- 用 A-roll（沒燒字幕）的真實畫面，挑大笑、張嘴、動作最誇張的一格。
- 臉在畫面上方時加 `--title-pos bottom`。
- 做完用 Read 看。預設不用生成式封面；使用者要，才走 `ig-ad-creator` 的 Nano Banana。

### 11. 交付
```bash
/usr/bin/python3 $T/make_notes.py $V/edit.json --out $P/out/剪輯清單_v1.md --video <名稱>_v1.mp4
/usr/bin/python3 $T/capcut_short.py --plan $V/plan.json --cuts $V/cuts.json --aroll $P/out/aroll_v1.mov --name "<名稱>_v1" --cover $P/out/cover_A.jpg --replace --open
```
- **CapCut 草稿**（`capcut_short.py`）的內容：
  - 每刀一個片段：畫面已經含水平校正和推近拉遠，口白先做過響度標準化
  - 字幕、放大句、標題、吐槽、朋友各一條文字軌
  - 音效一軌：音量照成品算好、峰值不破音
- 匯出前 CapCut 必須完全關閉。`--open` 只會開到 CapCut 首頁：
  1. computer-use `request_access` CapCut → 點專案縮圖打開
  2. 截圖確認時間軸：影片 N 刀、音效軌、各文字軌都在
  3. 播放頭停在有標題、吐槽字卡的時間點，看字有沒有跑位

  操作細節（2026-09-14 實測）：
  - 首頁的專案縮圖不是無障礙元素，要用座標點。座標系是視窗點數，截圖可能有縮放。
  - 點一下就會開新的編輯視窗（window id 會變），並跳出 CapCut 新功能導覽框，留給使用者自己關。
  - 確認後 `open -a CapCut` 切到最前面，再 `app_release` 放開控制，讓使用者直接編輯。不要替使用者移動播放頭或改內容。
  - 時間軸不顯示軌道名稱。文字軌由上到下是：朋友、吐槽、標題、放大句、字幕；最下面是影片軌和音效軌。

  沒被要求就不要自己要權限（09-13 主動要求時被拒；09-14 使用者自己說「幫我打開 CapCut 編輯檔」時同意）：
  - 被拒就只 `open -a CapCut`，請使用者點專案列表最上面的專案
  - 草稿內容改用讀 `draft_info.json` 自檢：軌道數、重疊、缺檔、字型與顏色
- 限制要跟使用者說：字級和位置是換算值；在 CapCut 裡改的東西不會回寫到成品 mp4。
- 把成品、手機預覽、2 款封面、剪輯清單複製到 `02_成品/`，用 SendUserFile 傳手機預覽版和封面。正式檔超過 30MB 只能在桌面 app 看，要說明。
- 回報格式：
  - 成品位置
  - 規格與 QA
  - 照需求清單逐條說做了什麼
  - 封面
  - 請你確認（辨識不確定的台詞、同音詞、改用字卡的地方）
  - 已知限制
- 品牌或公司內容才加片尾 CTA（`make_cta.py`）；個人生活短片不加。

## 迭代（v2、v3…）

1. 把回饋逐條拆成清單，例如：移除配樂加音效、底框縮小、拿掉小標、換 hook、重剪某段、錯字。
2. 開 `work/v2/`，複製 v1 的 edit.json 來改。`build_aroll` 的快取以內容雜湊命名，沒改到的段落不會重算。
3. 常見回饋對應：
   - **拿掉配樂** → finish 不帶 `--music`，改補 `sfx`
   - **字卡太大或底框疊** → `pov-clean`，一行一句
   - **拿掉小標** → 刪掉 `part` 和 `part_card`
   - **換 hook** → 從 dense sheet 和逐字稿找畫面，重排 `segments`
   - **某段不順** → 補回完整動作動線、在音量谷剪
   - **錯字** → 字幕、標題、封面、剪輯清單全部一起改
4. 交付 `_v2` 檔名，舊版保留；CapCut 草稿也用 `--name <名稱>_v2` 另存，不要蓋掉上一版的草稿。剪輯清單寫 `changelog`（和上一版差在哪）與 `notes`（請你確認）。
5. 使用者的新偏好更新到記憶（或寫進 `references/default-preferences.md`）。

## 長影音產線（16:9、>60 秒）

- 結構：精彩預告 30–60 秒（`banner`「精彩預告」）→ 片頭卡（`title`＋`sub`）→ 開場對鏡頭 → 章節（`chapter`、首次出場 `name-tag`、`footnote` 註明來源）→ 結尾。
- theme：vlog 用 `vlog-pop`、跨文化用 `bilingual-doc`、質感片用 `cinema-serif`。
- 工具：
  - 口白轉錄一樣先跑 `transcribe_vad`
  - 寫 `plan.json`（`references/editplan.md`）
  - 遠景講台素材用 `cutlist.py`（自動取景＋氣口）
  - 用 `align_subs.py` 把字幕對回真實口白
  - 用 `render_plan.mts` 渲染
  - 長片配樂不要做成跟片長一樣長，或乾脆改走 `finish_video.py --music`
- 封面 `cover.py --layout long`：大臉＋2 行標題＋1 個關鍵詞換色。
- **驗收跟短影音同一套**：`review_events.py` 抽幀 →「`delivery_check.py --long`（規格改成 16:9、不限 60 秒；沒有 cuts.json 就不帶 `--cuts`）」→ 交付附剪輯清單與 CapCut 編輯檔。長片最容易漏的是抽幀自檢和字幕爆框。
- 純口播去 NG 的跳剪初稿，參考 `ROOT/share/video-editor-kit/references/aroll-jumpcut.md`。

## 絕對不做

- 不看畫面就寫字幕
- 把沒有共識的台詞、或 prompt 版才聽到的字寫進字幕
- 編造數字或地名
- 簡體字、燒錄 emoji
- 黑邊、錄影 UI、個資
- 兩行底框疊加、標題或字卡蓋臉
- `delivery_check.py` 沒全綠（或整排 `[--]` 沒查到）、沒用眼睛看逐事件抽幀，就說剪完
- 覆蓋使用者的舊版成品
- 登入使用者帳號去看參考影片
- 沒問過就花點數生成素材或下載檔案

## references（需要時再讀）

| 什麼時候讀 | 檔案 |
|---|---|
| 轉錄、交叉辨識、同音詞、朋友台詞、講者判斷、切點 | `references/transcription.md` |
| 水平／梯形量測、取景倍率、置中、hook 臉被擋 | `references/leveling-framing.md` |
| 音效庫、音效對應表、音量、配樂床 | `references/audio-sfx.md` |
| hook 型態、笑點手法、開箱順剪、節奏、去 AI 感 | `references/comedy-editing.md` |
| theme、字型、字幕／字卡規則（pov-clean） | `references/styles.md` |
| edit.json／plan.json 欄位與時間換算 | `references/editplan.md` |
| 工藝鐵則與反模式（QA 時對照） | `references/craft-rules.md` |
| 六個參考頻道怎麼剪、縮圖公式 | `references/reference-decks.md` |
| 工具怪怪的：卡住、誤報、zsh、whisper 幻聽 | `references/known-issues.md` |
| 預設風格的回饋原文、偏好的由來 | `references/default-preferences.md` |
| 換機器／換帳號安裝、交接 | `ROOT/HANDOVER.md`、`ROOT/setup.sh` |
