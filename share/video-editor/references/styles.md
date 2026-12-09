# 風格系統速查（tools/styles.json）

渲染（`gen_ass.mts`／`render_plan.mts`）、CapCut 匯出（`export_capcut.py`）、封面（`cover.py`）三邊共用同一份定義；plan.json 只要寫 `"theme": "<id>"`。

## 七個 theme：看內容型態選

| theme | 長相 | 拿來剪什麼 | 來源 |
|---|---|---|---|
| **`pov-clean`**（預設） | 標題白色粗斜體無底框（黑邊＋陰影、關鍵字黃）；字幕一行一句小深色底框（pad 0.24）；放大句小紅框／黃字；朋友台詞淡藍 | 一人對鏡頭、開箱、試穿、生活短影音 | 一盞 2026 reel＋2026-09-13 使用者回饋 |
| `podcast-clean` | 白字黑邊圓黑、置中偏下（離底 20%）、關鍵字黃、開頭白底問題卡 2 秒 | 談話 / podcast / 訪談剪 shorts | 百靈果 |
| `pov-red` | 紅底白字粗斜體標題常駐、字幕深色大底框、右上白色資訊 chip | 開箱 / 導演 POV / reaction（大色塊風格） | 一盞舊版 |
| `vlog-pop` | 白字黑邊、情緒句放大變色、紅字白底註腳、左上黃色「精彩預告」角標、Anton 數字時間卡 | 旅遊 / 生活 vlog 長片與精華 | HOOK、阿滴 |
| `bilingual-doc` | 中文主 + 英文副字幕、黑底人名職稱標籤、右上來源標註 | 跨文化 / 紀錄 / 外語對話 | Kusdream |
| `soft-box` | 粉圓體白字 + 半透明黑底框（或綠 / 藍實心框）、無描邊 | 美食 / 生活 / 品牌；畫面本身好看 | whatsub 英雄牆 |
| `cinema-serif` | 細白字幕極簡、宋體黑大標、楷體引言 | 旅拍 / 器材 / 品牌故事 | 壹加壹 |

不確定就：**短片一人講／開箱 → pov-clean；短片對話 → podcast-clean；長片 → vlog-pop**。

## 短影音字幕字卡鐵則（2026-09-13 使用者回饋後）

- **一個事件一行**：`gen_ass.mts` 預設 WrapStyle 2（不自動換行）。直式 0.04H 字級一行 ≤12 個中文字（英數字約算半字），超過就拆成兩個前後接的事件。
  - 不要在有底框的字卡裡用 `\n`：ASS 每行各畫一個框，會疊成「多出來的底色方框」。
- **底框要小**：字幕、放大句、註腳 pad 0.24；框只是讓字讀得清楚，不是色塊裝飾。
- **標題**：`hook-header` 無底框、白色粗斜體、關鍵字黃，2 行 ≤8 字，全片常駐。
  - hook 臉會被擋時，用 `header.start_seg` 晚一段出現。
- **不要分段小標**（01 開箱／02 詞窮）；使用者明確要才用 `part_card`（banner 放標題下方），不要用 label pill（太小）。
- **朋友（鏡頭外）台詞**：`"who": "friend"` → 淡藍 #9ED8FF、字級 0.036、前面加「朋友：」、一行。
- **吐槽字卡**：`"style": "roast"` → 霞鶩漫黑、黃字黑邊、傾斜 -4°、放畫面下方 margin 0.34（字幕上方），不蓋臉。
- **放大句（takeover）**：取代那一句字幕。一支 3–5 句：red＝斷言／負面（它味道好重）、yellow＝笑點（蝦皮的味道）。
- **一次只有一個文字焦點**：畫框元素（標題）之外，同時只能有「字幕／放大句／字卡」其中一個。make_edit 會自動裁掉被字卡蓋住的字幕。
- 燒錄版不放 emoji（libass 會變方框）。

## 字型（kit/assets/fonts，`tools/fetch_fonts.sh` 下載，全部 OFL 免費商用）

| key | 字型 | 用途 |
|---|---|---|
| `rounded` / `rounded-heavy` | 源泉圓體 TW B / H | 萬用字幕 / 字卡 |
| `gothic-bold` / `gothic-black` | 思源黑體 TC Bold / Black | 一盞流標題、封面大標 |
| `serif-black` | 思源宋體 TC Black | 紀錄片 / 知識型大標 |
| `kai` | 霞鶩文楷 TC | 引言、旁白、片尾 |
| `huninn` | jf open 粉圓 | 可愛 / 生活感 |
| `iansui` | 芫荽 | 日記感、旅拍手寫 |
| `marker` | 霞鶩漫黑 | 綜藝爆點、吐槽字卡 |
| `handwrite` | 辰宇落雁體 | 情緒句、感謝 |
| `yozai` | 悠哉字體 | 圓潤手寫 |
| `number` / `number-alt` | Anton / Bebas Neue | 數字、時間、英文展示（沒有中文字形） |

## 字幕欄位

```jsonc
{ "start": 0.9, "end": 3.8, "text": "今天跟大家分享",
  "emphasis": ["分享"],            // 換 theme 的強調色（黃）；每行最多一個
  "sub": "副字幕",                 // 小一號接在下方（短片少用，太小看不到）
  "style": "normal" | "takeover", "variant": "red" | "yellow" | "big" | "number" }
```

## 字卡 kind（每種都能逐卡覆寫 color / box / stroke / font / italic / size / pos / align / margin / rotate / label）

| kind | 用途 |
|---|---|
| `hook-header` | 常駐標題（pov-clean：無底框白字） |
| `footnote` | 註腳、朋友台詞（who: friend）、吐槽字卡（style: roast） |
| `emphasis` / `title` / `chip` / `name-tag` / `chapter` / `banner` / `series` / `insert` / `quote` | 見 app/engine/render/subtitle.ts；長片常用 banner（精彩預告）、chapter、name-tag |

`size`：≤0.5 視為畫布高比例，>0.5 視為倍率。`pos`: top / center / bottom；`margin`: 離該邊的畫布高比例。

## 已知限制
- 燒進影片的 emoji 會變方框。要 emoji 走 CapCut 草稿或封面。
- CapCut 匯出時字級是換算值、位置近似，開 CapCut 後微調。
- theme 覆寫：`gen_ass.mts plan.json out.ass override.json` 可以臨時調字級或底框，不用改 styles.json。
