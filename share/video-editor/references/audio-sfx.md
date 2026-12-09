# 聲音：音效（預設）與配樂床（使用者要才做）

## 預設：無配樂＋音效

使用者在 v2 明確要求「移除配樂，然後加一些音效」。理由很實際：
- 口白才是笑點，配樂會蓋掉朋友的小聲吐槽。
- 音效能精準打在每個笑點上，比整條配樂更有綜藝感。

## 音效庫：`tools/sfx_library.py`

```bash
/usr/bin/python3 $T/sfx_library.py preset comedy --out-dir $P/work/sfx/imovie   # 常用喜劇組 → 48k wav＋時長／音量
/usr/bin/python3 $T/sfx_library.py list --grep scratch                          # 找其他音效
/usr/bin/python3 $T/sfx_library.py check $P/out/成片_v1.mp4 --cuts $V/cuts.json   # 成品裡每個音效大小對不對
```
- 來源：macOS iMovie 內建 `iMovie Sound Effects`、`iLife Sound Effects`，免版稅、可用在自己的作品，不要把原檔轉發。
- 為什麼不用程式合成的 beep／pop：聽起來廉價，使用者要「不要太有 AI 感」。沒有 iMovie 時才退回 `kit/src/longform_maker/fx_lib.py`。

## 時機 → 音效（2026-09-13 夾腳拖短片實際用過）

| 時機 | 音效 | 用法 |
|---|---|---|
| 威脅／懸念（拖鞋指鏡頭、媽媽數到三） | Cartoon Timpani | 動作那一刻，dur 1.3 |
| hook 結束切進正片 | Cartoon Boing | 切點前 0.25 秒 |
| 打開盒子（原音含糊已靜音） | Packing Boxes | 墊整個開盒動作，dur＝段長 |
| 「味道好重」這類負面 | Comedy Low Honk | 講完之後 |
| 同一個字連講好幾次 | Bottle Cork | 每次一個「啵」，音量逐次 +2dB |
| 終於換話題／換顏色 | Comedy High Honk | 新詞出聲時 |
| 笑點落地（蝦皮的味道） | Cartoon Cymbal Hit | 關鍵字出聲 |
| 吐槽前急停（取代「音樂停一拍」） | Record Player Scratching | 上一句講完、吐槽前 |
| 跌倒／笑倒 | Cartoon Tumble Down | 動作開始 |
| 價格／店員話術（最後一雙） | Cash Register | dur 0.9、fade 0.3 |
| 自拍、鏡子照、拍照 | Camera Shutter | 畫面切進來 |
| 片尾自然收尾 | Comedy Boing | 最後一句之後 |

慎用：
- **罐頭笑聲**：真人笑聲更好笑，罐頭聽起來很假。
- **ba-dum-tss**：容易廉價。
- **跟台詞疊在一起的音效**：會蓋字，要放在字與字的空隙。

一分鐘約 10–14 個音效就夠密。

## 音量

- 目標：音效在成品裡的峰值落在「口白 100ms 音量 90 百分位」附近（約 -12～-17 dBFS）。用 `check` 量。
- 起始 gain_db：
  - iLife stinger 峰值接近 0 dB → -15
  - Bottle Cork → -15、-13、-11 遞增
  - Packing Boxes 平均很小聲 → -3
- 長音效一定要 `dur` ＋ `fade`，否則尾巴會壓到下一句口白。
- 成品整支 loudnorm -14 LUFS、TP -1.5，由 `finish_video.py` 做。沒有配樂時，底噪會跟著被拉高，屬於正常現象。

## 使用者要配樂時

1. **來源先問**：
   - 生成（Banaverse Lyria 3 Pro 約 4 點＋要下載 mp3）要先取得同意
   - 本機既有配樂不用花點數，但未必貼風格
   - 不要拿其他客戶專案的配樂
2. **分析**：`music_bed.py beats bgm.mp3 --out beats.json`，找 BPM、拍點、前奏、breakdown、尾奏的長音。
3. **排配樂床**（`music_bed.py bed bed.json bed.wav`）：
   - 從主段起播
   - 原曲 breakdown 後重新進拍的「重拍」對齊最大笑點出聲
   - 朋友吐槽前讓音樂停（piece 結束）
   - 動作笑點從小節開頭接回
   - 最後一段的 `from` 算成「片尾剛好落在原曲最後的長音」
4. **合成**：`finish_video.py --music bed.wav --music-vol 0.32`。有講話時配樂自動壓低；配樂床長度＝片長，不用 `-stream_loop`。
