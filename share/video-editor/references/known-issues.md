# 已知問題與繞法（每一條都實際卡過）

| 症狀 | 原因 | 繞法 |
|---|---|---|
| 逐字稿開頭出現「請使用繁體字」，後面整段對話不見 | `transcribe.py` 一次丟整支，開頭靜音讓 whisper 幻聽 prompt 並吞掉後文 | 用 `tools/transcribe_vad.py` |
| 字幕時間比嘴型早或晚、切點切在字中間 | whisper 字尾時間含停頓 | `tools/cut_audit.py` 用音量谷定入出點 |
| 交叉辨識的 prompt 版剛好聽到想要的句子 | prompt 偏誤（會照抄 prompt） | prompt 版只當參考，要非 prompt 設定有共識 |
| ~~`qa.py --pacing` 永遠報「0 cuts」~~（2026-09-18 已修） | ffprobe 4.4 對 lavfi 來源不吐 `frame=pts_time` | `delivery_qa.py` 改成同時要 `best_effort_timestamp_time`，取第一個讀得出來的值 |
| ~~`render_plan.mts` 最後一步卡住（0% CPU、mp4 沒 moov）~~（2026-09-18 已修） | 配樂用 `-stream_loop -1` 變成無限長，`amix=duration=first` 的 first 又剛好指到它 → 永遠等不到結束；而且 `[0:a]` 被重複接兩次 | 引擎改成主音軌排第一、`asplit` 餵 sidechain、`normalize=0`、加 `-shortest`。有配樂的長片現在可以直接用 `render_plan.mts` |
| loudnorm 參數被砍成 `offset=-0.12inear=true` | zsh 把 `"$MI:linear"` 的 `:l` 當小寫修飾子 | 變數用 `${MI}`，或整段寫成 Python 參數陣列 |
| 指令整行沒跑、報 no matches found | zsh 沒匹配到的萬用字元會中止整行 | 別用可能沒匹配的 glob，或先 `setopt nullglob` |
| `set -e` 的串接指令中間失敗卻繼續跑 | zsh eval 環境下 `set -e` 不可靠（v1 就因此用舊配樂床渲染） | 每一步檢查輸出；關鍵步驟寫成 Python，失敗就 `sys.exit` |
| `aresample` 和 `afade` 之間「Cannot select channel layout」 | loudnorm 之後聲道格式沒有指定 | 在 loudnorm 前後加 `aformat=channel_layouts=stereo`（finish_video 已處理） |
| 字卡或朋友台詞出現「兩層疊在一起的底色方框」 | ASS BorderStyle 3 每一行各畫一個框，多行會疊，半透明框疊處變深 | 一個事件一行（`gen_ass.mts` 預設 WrapStyle 2）；朋友長句縮字級，不要用 `\n` |
| 分段小標（01 開箱）小到手機看不到，還壓在標題框上 | hook-header 的 label 字級只有 0.019H | 預設不做分段小標；真的要，用 `part_card`（banner，放標題下方） |
| 標題擋到 hook 的臉 | 低機位拍全身，臉在畫面上方 | `header.start_seg: 2` 或調 hook 的 `cy` |
| 抽幀看到頭被切掉 | `frame` 的 cy 用錯（身體框底部被地毯遮罩切掉） | 看 track.json 的臉 y，手動給 `frame: {cx, cy}` 後重建那一刀（快取只重算那段） |
| `level_measure lines` 初估差好幾度 | 遮罩太大，直線集中在單側、或含椅背 | 看「可信度低」警告，一定跑 `scan`＋`verify` |
| `verify` 的角度參數報錯 | argparse 把 `-0.6,...` 當選項 | 第一個角度寫 0：`0,-0.6,0.6` |
| 背景 build 被 pkill 後快取接不起來 | 舊版快取檔名含段落編號 | 新版快取檔名只看內容雜湊，刪段、插段都沿用 |
| SendUserFile 傳不到手機 | 單檔上限 30MB | `finish_video.py --preview` 產手機預覽版（約 10MB/分鐘） |
| IG 參考影片打不開、跳登入 | IG 未登入不能播 | 開 `/reel/<id>/embed/` 看封面畫面；不要登入；請使用者傳螢幕錄影 |
| iPhone 素材顏色發灰／偏亮 | HDR（HLG）或全彩域 yuvj420p | build_aroll 自動處理全彩域、HDR 會警告；HDR 先轉 SDR BT.709 |
| 生成配樂／圖像 | 花使用者點數＋要下載檔案 | 先問，說清楚點數與要下載什麼 |
| 成品真峰值 -0.7 dBTP（標準是 ≤ -1） | loudnorm 目標抓 -1.5，但 AAC 編碼後會再衝高約 0.8 dB | `finish_video.py --tp` 預設已改 -2.0 |
| pacing 判不合格，但畫面其實一直在動 | 連續推鏡／縮放沒有硬切，場景偵測看不到（Droste 直式被誤判過） | `delivery_check.py` 會再量畫面變化量，只有真的靜止才擋 |
| 音效檢查說「配樂床太大聲」 | 配樂床被當成音效用同一套標準 | 8 秒以上的音檔視為配樂床，改成跟口白中位數比 |
| 使用者問「你是用 CapCut 剪的嗎」 | 成品是本機工具鏈算出來的（whisper、OpenCV、libass、ffmpeg） | 照實說明；交付時另外匯出 CapCut 草稿（`capcut_short.py`）讓使用者接手 |
| 匯出草稿時報「CapCut 正在執行」 | CapCut 關閉時會用記憶體裡的專案列表蓋掉 root_meta_info.json | 先完全關閉 CapCut（⌘Q）再匯出；不要用 `--force` |
| CapCut 草稿比成品小聲 10 dB 以上 | 成品整支做過 loudnorm，片段是原始音量（v2 的 A-roll 只有 -27.9 LUFS） | `capcut_short.py` 會先把口白標準化、依增益算音效音量、模擬混音防破音 |
| CapCut 字卡跑位、互相蓋掉或消失 | CapCut 同一軌的片段不能重疊（常駐標題 vs 吐槽字卡） | `export_capcut.py` 會自動分軌（標題／吐槽／朋友／音效 2…） |
| 一行字幕在 CapCut 被折成兩行 | 文字預設最大寬度是畫面 82% | 直式已改成 96% |
| CapCut 草稿字卡變成大紅底框，跟成品不一樣 | 舊專案 plan.json 的 theme 是 `pov-red`，成品靠 `theme_override.json` 才變成 pov-clean 外觀 | `capcut_short.py --theme pov-clean`（新專案 make_edit 預設就是 pov-clean） |
| 要求控制 CapCut 被使用者拒絕 | 使用者沒要求就跳出權限視窗（09-13 被拒；09-14 使用者自己要求打開編輯檔時就同意） | 只在使用者要你打開或操作編輯檔時才要權限；被拒就 `open -a CapCut`，請使用者自己點，草稿內容讀 draft_info.json 自檢 |
| CapCut 首頁點專案沒反應或點錯 | 專案縮圖不是無障礙元素，截圖又有縮放 | 用 app_screenshot 回報的座標系（視窗點數）點縮圖中央偏下；點完會開新視窗，要重新 `app_list_windows` |
| 舊專案（v2 以前）的 timeline.json 沒有每刀的片段路徑 | 舊版建構器沒記錄 | 新版 `build_aroll.py` 會寫 `video_part`／`audio_part`／`frames`；舊專案用同一套雜湊規則補回（v2 已補） |
