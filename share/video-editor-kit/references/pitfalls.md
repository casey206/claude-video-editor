# 踩坑清單（每一條都是實際出過包、機械 QA 還全綠的）

看到症狀先來這裡查。`$S`、`$PY`、`$TSX` 見 SKILL.md 第 0 步。

## 嘴型越剪越對不上（多刀跳剪）
- **症狀**：前面幾刀嘴型還好，越後面聲音越超前（或落後）畫面；qa.py 的 A-V 同步卻是 `[OK]`。
- **原因**：每段用同一個 ffmpeg 輸出同時寫影像＋音訊、用 `-t` 或 `-frames:v` 收尾 → 影像進位到整幀、音訊被截幾 ms，串接時誤差一段段累積。qa.py 只比「整條音軌 vs 影軌的總長」，抓不到。
- **實測**：40 刀的口播，舊渲染方式到片尾畫面比聲音慢 0.46 秒（31 刀超過 ±45ms）。
- **現況**：`render_plan.mts` 與 `aroll.py build` 都已改成「影像段剛好 n 幀、音訊段剛好 m 樣本、分開串接、以成片累計時間錨定」，同一支 40 刀實測每刀 ±13ms 內。
- **規則**：多刀的片交付前一定跑 `$PY "$S/scripts/sync_check.py" out.mp4 plan.json`（A-roll 用 `_timeline.json`）。它同時量聲音與畫面位置；只量聲音會誤判全綠（聲音在位、畫面在漂也是對不上）。

## whisper 漏句、幻覺、時間不準
- **重拍很多次的素材**：whisper 常只吐第一句就停，後面整段沒有字 → `aroll.py islands` 找出「沒有字 / 字很少」的語音島，`aroll.py retx` 重轉（重拍很密就 `--all`）。
- **islands 會漏判**：whisper 有時把一個字拉長好幾秒（把停頓或重拍吃進去），中點剛好落進別的島，那島就被當成「有字」→ islands 已把拉超過 1.5 秒的字排除並另外列出；句子數明顯不對就 `retx --all`。
- **短窗幻覺（< 2 秒）**：同一小段一直重複（「在臺灣,在臺灣,…」）、或把提示詞吐回來（「…的口白」「內容提到：開箱、…」）。`win` / `retx` 已自動補到 2 秒、溫度逐步放寬、有幻覺就拿掉提示詞重聽；還是可疑會標 `⚠ 可能是幻覺` → 不要採用，用 `aroll.py view` 數音節（一團 `#` / `@` ≈ 一個字）。
- **`--prompt` 亂帶會被吐回來**：只放真的會出現、而且確定寫法的專有名詞；不知道就不要帶，更不要照抄範例的佔位字。
- **慢**：whisper medium 在 CPU 上每聽一段約 20–40 秒 → 先用 islands / view 縮小範圍，只重聽拿不準的。
- **整段轉錄會漏輕聲字**（「它」「的」）→ 成片驗收用 `win` 逐刀重聽。
- **重拍段落的字級時間**會漂 0.5s 以上 → 下刀點用音量包絡定（`aroll.py cuts` / `view`），不要直接用 whisper 的時間。
- **lines.json 不是成品**：`--max-chars` 會強制拆太長的行，但斷點、誤字（知物→織物、異象→意象）、雜訊符號還是要手動修；只修 whisper 誤字、不改講者原話。
- **專有名詞錯 / 聽不準**：`transcribe.py --prompt "使用者給的專有名詞"`；聽不準、畫面也看不清的品牌名，列出來請使用者確認，確認前不要寫進字幕和標題。
- **簡體字**：transcribe 預設會經 opencc 轉台灣繁體；Node 套件沒裝時會印 `[warn] opencc 不可用` 並保留原文 → 先跑 setup。

## 字幕時間對不上（align_subs.py）
- **只在長檔用**：素材單檔 > 5 分鐘、whisper 時間明顯漂移時才跑。短片用逐檔 lines.json 經 `plan_times.py --src-lines` 換算就夠準。
- **它也會對錯**：whisper 在串接音訊上可能把一句擠成 0.5 秒、或整句往後推 1 秒。已加防呆：擠在一起（> 9 字/秒）的不採用、移動超過 `--max-move`（預設 0.4s）的不採用，都保留原時間並在 `--report` 標出。長檔真的漂很多就 `--max-move 1.5`，跑完 `--report` 裡移動超過 0.3s 的句子一定用 `view` 或 `review_frames.py --subs` 確認。
- **重跑會不會蓋掉修改**：plan.json 在上次對齊後被改過 → 自動以目前的 plan.json 為準（不會還原你的修改）；沒改過 → 從 `plan.prealign.json` 重新對齊。`--fresh` 一律以目前的為準。

## 字幕燒不上去 / 字型 / 樣式不對
- **Homebrew 的 ffmpeg（8.x）沒有 libass 也沒有 drawtext**：字幕、字卡、縮圖時間碼全部做不出來。render_plan 會先檢查並擋下。修法：`bash "$S/scripts/setup.sh"`（裝含 libass 的 ffmpeg-static）或 `brew install ffmpeg-full`。
- **字型沒下載**：libass 找不到 styles.json 指定的字型會默默換成系統字，theme 看起來全走樣 → doctor.py 會列缺幾套；`bash "$S/scripts/fetch_fonts.sh"`。
- **放大句 / 插卡以前只有 pov-red 有**，其他 theme 會悄悄變一般字幕 → 已補齊，6 個 theme 都有 takeover（big / yellow / red / number）與 insert；`plan_times.py` 會檢查用到的 kind / variant 存不存在。
- **直式安全區**：Reels / Shorts 下方約 15% 是留言、分享、說明文字，上方約 7% 是標題列 → 直式輸出時靠下的字幕 / 字卡自動至少離底 16%、靠上的至少離頂 7%（render 與 CapCut 匯出一致）。自己用 `margin` 覆寫時也別低於這個。
- **燒錄的 emoji 會變方框或單色**（libass 沒有彩色 emoji）→ 燒錄版字幕用文字或「!!」；emoji 只放 CapCut 草稿或封面（cover.py 用 Apple Color Emoji，只有 macOS 有）。
- **字幕超出片長 / 跟字卡打架 / 太長** → `plan_times.py plan.json` 會列出。
- **`plan_times.py --lines` 給錯時間軸**：`--lines` 是成片時間（AI 旁白、A-roll 成片重轉錄）；對原始素材轉錄的 lines.json 要用 `--src-lines 素材=lines.json`，它會換算並標出只剪進一部分的句子。

## 節奏檢查（qa.py --pacing）
- 舊版偵測失效，永遠回報「0 cuts」看起來像剪太慢 → 已修（改用 ffmpeg select）。
- **同構圖的跳剪畫面變化很小**（場景分數實測 0.04–0.12，一般畫面 < 0.035），門檻已調到 0.05；字卡出現 / 消失也會算一次畫面變化，所以次數會比刀數多。報 WARN 時先對照 `sync_check.py` 或 contact sheet，不要為了過 gate 亂加刀。

## 畫面
- **iPhone 素材是 full range（yuvj420p）**：直接當 limited 處理會發灰 / 過曝。`aroll.py build` 會依 probe 自動轉；render_plan 交給 ffmpeg 自動判斷。
- **HDR（HLG / Dolby Vision，iPhone 預設會開）**：直接剪顏色發白。`aroll.py build` 自動 tonemap；render_plan 不會 → 先轉 SDR：
  ```bash
  "$S/scripts/node_modules/ffmpeg-static/ffmpeg" -i in.mov -vf "zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p" -c:v libx264 -crf 16 -c:a copy in_sdr.mp4
  ```
  判斷：`ffprobe -v error -select_streams v:0 -show_entries stream=color_transfer -of csv=p=0 in.mov` 出現 `arib-std-b67` / `smpte2084` 就是 HDR。
- **前鏡頭自拍是鏡像**：畫面上的字左右相反 → 問使用者要不要翻正；要就在 segment（或 aroll 的 take）加 `"hflip": true`，人物左右也會跟著反。
- **旋轉 metadata**：手機直拍的檔可能是 1920×1080 + rotation=90。ffmpeg 會自動轉正，但你自己算裁切座標時要用轉正後的寬高（reframe.py / aroll.py 已處理）。
- **黑邊**：`fit` 預設 `blur`（比例不合時模糊底）；`crop` 裁滿版；不要用 `pad`。qa.py 的 M92 會抓。
- **跨檔接句道具會跳**：同一句從 A 檔接到 B 檔（重錄），手上的東西、頭髮常不一樣 → 接點盡量放在換段落的地方，先用 `aroll.py sheet` 比對兩邊。
- **螢幕錄影**：頭尾各裁 ≥1 秒（錄影軟體 UI）、裁掉瀏覽器 / IDE 外框、真名與 email 打馬賽克。
- **照片段**：引擎會把圖片 loop 成指定長度；靜止超過 5 秒就是死畫面，改短或換素材。
- **EXIF 時間是 UTC**，拿來排「幾點幾分」字卡要換算當地時間。
- **自己用 ffmpeg 接 B-roll 時**：60fps 素材沒先轉 30fps 就 concat，時間戳會把時間軸壓短（實測少 4.7 秒）；`-filter_complex` 之外又多 map 一條 `0:v:0` 會多出一條沒處理過的影像軌 → 一律加 `-r 30 -fps_mode cfr`，接完檢查「只有 1 條影像軌、幀數正確」。render_plan / aroll.py 內建幀率轉換與精準幀數，不會有這個問題。

## 聲音
- 成片響度 -14 LUFS ±1、TP ≤ -1dB、**48kHz**，結尾要淡到靜音（qa.py `--audio` 會檢查取樣率）。
- **片長不到 10 秒**的片，loudnorm 的整合響度量不準，可能落在 -15 左右（30 秒以上實測 -14.0）→ 極短片 QA 報 LUFS 差 1 左右可以接受，回報寫一句。
- **成片變成 96kHz**：loudnorm 會把取樣率拉高，後面沒 `aresample=48000` 就原樣輸出 → render_plan 與 aroll.py 都已修；自己用 ffmpeg 做 loudnorm 時一定加。
- **片尾淡出吃掉最後一個字**：render_plan 片尾淡出 0.3 秒、aroll.py build 預設 0.3 秒 → 最後一段的出點要在最後一個字結束後留 ≥ 0.4 秒（`plan_times.py` 會提醒；`aroll.py cuts` 會自動加長最後一刀的 tail）。
- **跳剪爆音**：每個切點要有幾 ms 淡入淡出 → render_plan（8ms，同一素材連續接的段不做）與 aroll.py build（10ms）都已內建。
- **去換氣別剪句尾**：`tight` 用在出點時，句尾弱音節（了、款、感、子、品）會被當成吐氣切掉 → 只在入點用 tight、出點用 snap；成片一定再跑一次 transcribe 逐句比對抓漏字。
- 有配樂 + 口白：`duckUnderSpeech: true`（sidechain 壓低），配樂 volume 0.3–0.5。
- 無口白純配樂短片：從歌的高光段起播，不要從前奏開始。

## 封面
- **render_plan 的 `--covers` 只是快速預覽**（直接在成片上疊字），正式封面用 `cover.py`。
- **`cover.py --video 成片` 會把燒好的字幕字卡一起抽進來**，跟封面標題疊兩層 → 用 `--plan work/plan.json --at 成片秒數`，自動回原始素材抽乾淨的幀。
- **IG 個人頁格狀縮圖會把 9:16 裁成 3:4**（上下各切約 12.5%）→ 直式封面標題已固定從 13% 高開始、註解框放 74% 高（避開嘴）；自己排版也把重點放在 13%～87% 之間。

## CapCut 匯出（export_capcut.py，macOS CapCut 國際版）
- **寫草稿前 CapCut 必須完全關閉**（⌘Q），不然它關閉時會把專案列表蓋回去。
- 草稿骨架是「複製本機最新的草稿再清空」→ 本機至少要有一個 CapCut 草稿（沒有就先在 CapCut 建一個空專案）。
- Mac 版 CapCut 是 App Sandbox，只保證讀得到 ~/Movies → 預設把素材硬連結進草稿資料夾（跨磁碟自動改複製）。
- 字級與位置是換算值，開 CapCut 後微調；punch-in（aroll 的 zoom）不會帶過去，hflip 會。

## 環境
- **Python**：macOS 內建 `/usr/bin/python3` 是 3.9；Homebrew 的可能是 3.13 / 3.14，torch（whisper 需要）不一定有對應版本 → setup.sh 優先建 3.12 的 `.venv`。永遠用 doctor.py 印出的 `$PY`，不要直接打 `python3`。
- **whisper 第一次轉錄會下載模型**（medium 約 1.5GB，快取在 ~/.cache/whisper）→ 先跟使用者講一聲。
- **TS 工具用 `$TSX` 絕對路徑執行**，任何目錄都能跑；不要 `npx tsx`（會去抓別的版本）。
- **不要把 TMPDIR 設成很長的路徑**：tsx 會在 TMPDIR 開 socket，路徑超過系統上限就報 `listen EINVAL … .pipe`。用系統預設的 TMPDIR 就好。

## 內容（不是技術問題但最常被退件）
- **不編造**：字幕、數字、地名、價格、網址、品牌名都要有來源（使用者給的、畫面上的、講者說的）。片尾 CTA 的網址與品牌名一定要問。
- **腳本有、素材沒錄到的句子**：列出來回報，不要用其他句子硬湊成那個意思。
- **生成式封面會美化人臉、中文字可能錯**：用了就要提醒使用者確認是本人、字沒錯；有疑慮改用 cover.py 疊字。
- **聽不到語氣**：take 是依逐字稿、音量、畫面挑的，交付時說清楚，給剪輯清單讓使用者換。
