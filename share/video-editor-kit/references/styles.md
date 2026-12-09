# 風格系統速查（scripts/styles.json）

渲染（`render_plan.mts`）與 CapCut 匯出（`export_capcut.py`）共用同一份定義；封面（`cover.py`）另有依 theme 對應的標題版型；plan.json 只要寫 `"theme": "<id>"`。

## 六個 theme：看內容型態選

| theme | 長相 | 拿來剪什麼 | 來源 |
|---|---|---|---|
| `podcast-clean` | 白字黑邊圓黑、置中偏下（離底 20%）、關鍵字黃、開頭白底問題卡 2 秒 | 談話 / podcast / 訪談剪 shorts | 百靈果 |
| `pov-red` | 白字紅底、粗斜體、全部置中、標題常駐整支、右上白色資訊 chip | 開箱 / 導演 POV / reaction / 觀點型；一人對鏡頭 | 一盞 |
| `vlog-pop` | 白字黑邊、情緒句放大變色 + emoji、紅字白底註腳、左上黃色「精彩預告」角標、Anton 數字時間卡 | 旅遊 / 生活 vlog 長片與精華 | HOOK、阿滴 |
| `bilingual-doc` | 中文主 + 英文副字幕、黑底人名職稱標籤、右上來源標註 | 跨文化 / 紀錄 / 外語對話 | Kusdream |
| `soft-box` | 粉圓體白字 + 半透明黑底框（或綠 / 藍實心框）、無描邊 | 美食 / 生活 / 品牌；畫面本身好看 | whatsub 英雄牆 |
| `cinema-serif` | 細白字幕極簡、宋體黑大標、楷體引言 | 旅拍 / 器材 / 品牌故事 | 壹加壹 |

不確定就：**短片對話 → podcast-clean；短片一人講、要張力 → pov-red；使用者要乾淨簡單 → podcast-clean（不放問題卡）或 soft-box；長片 → vlog-pop**。podcast-clean 一個人講也能用，「兩人以上對話」只是它的來源。

## 字型（assets/fonts，`scripts/fetch_fonts.sh` 下載，全部 OFL 免費商用）

| key | 字型 | 用途 |
|---|---|---|
| `rounded` / `rounded-heavy` | 源泉圓體 TW B / H | 萬用字幕 / 字卡 |
| `gothic-bold` / `gothic-black` | 思源黑體 TC Bold / Black | 一盞流、封面大標 |
| `serif-black` | 思源宋體 TC Black | 紀錄片 / 知識型大標 |
| `kai` | 霞鶩文楷 TC | 引言、旁白、片尾 |
| `huninn` | jf open 粉圓 | 可愛 / 生活感 |
| `iansui` | 芫荽 | 日記感、旅拍手寫 |
| `marker` | 霞鶩漫黑 | 綜藝爆點、吐槽 |
| `handwrite` | 辰宇落雁體 | 情緒句、感謝 |
| `yozai` | 悠哉字體 | 圓潤手寫 |
| `number` / `number-alt` | Anton / Bebas Neue | 數字、時間、英文展示 |

## 字幕欄位

```jsonc
{ "id": "u1", "start": 0.9, "end": 3.8, "text": "今天要教你三個剪片技巧",
  "emphasis": ["三個"],            // 這些詞換成 theme 的 emphasis_color（黃）
  "sub": "Three editing tricks",   // 副字幕：英文 / 來源「(計畫生育辦公室)」，小一號接在主字幕下方
  "style": "normal" }              // 舊：highlight / title 仍可用
```
規則：直式 ≤ 12 字、橫式 ≤ 18 字；一個氣口一句；數字必放 emphasis；笑聲「哈哈哈」、動作「*忍不住笑出來*」也算字幕。

## 字卡 kind（每種都能逐卡覆寫 color / box / stroke / font / italic / size / pos / align / margin）

| kind | 用途 | 常見寫法 |
|---|---|---|
| `hook-header` | 開頭鉤子 | pov-red 常駐整支：`"start":0,"end":<片長>`；podcast-clean 只 0–2s |
| `title` | 開場 / 節目片頭 | 配 `sub`：「EP.12 ｜ 2026 春」 |
| `emphasis` | 情緒句 / 爆點 | 「炸掉了!」「因為只剩 15 分鐘了😡」，可 `"color":"#FF6B6B"`、`"size":1.3`（倍率）|
| `footnote` | 註腳 / 來源 | 「(*這只是我的臆測)」「影片來源：…」 |
| `chip` | 小標籤 | 「¥19.9 起」+ `sub`「約 TWD 91」、「09:25」（vlog-pop 用 Anton） |
| `name-tag` | 人名 + 身份 | 「艾力克斯 Alexy｜米其林二星主廚」，第一次出現 3 秒 |
| `chapter` | 長片章節卡 | 「第一章：交付前 QA」2–3 秒，配 SFX |
| `banner` | 常駐角標 | 「精彩預告」放 0 → 預告結束；「導演POV」 |
| `series` | 節目名 / 集數 | 「竹林姊妹 EP01」整支常駐、很小 |

`size`：≤ 0.5 視為畫布高比例（0.12 = 12%），> 0.5 視為倍率（1.3 = 預設的 1.3 倍）。

## 位置語言
- `pos`: top / center / bottom；`margin`: 離該邊的畫布高比例；`align`: left / center / right。
- 字幕位置固定，不要每張卡都換位置；同一 kind 全片同一位置。

## 已知限制
- **燒進影片的 emoji 會變方框**（libass 無彩色 emoji）。要 emoji：走 CapCut 草稿（`export_capcut.py`，CapCut 自己會畫）或放封面（`cover.py` 支援）。字幕燒錄版請用文字或「!!」。
- CapCut 匯出時字級是換算值（font_size ≈ 比例 × 244），位置是近似（左右對齊為 ±0.52），開 CapCut 後微調即可。


## 一次只有一個文字焦點（2026-09-11 起的鐵則）

拆解百靈果 / 一盞 / HOOK / 阿滴的結論：畫面上同時只能有「畫框元素」+「一個文字焦點」。
- **畫框元素**（允許常駐、可與任何東西共存）：`hook-header`（含 `label` 小標籤）、`series`（EP 角標）、長片的 `banner`。
- **文字焦點**（三選一，互斥）：一般字幕 ／ takeover 放大句 ／ insert 插卡。
- `scripts/cutlist.py` 會自動把 insert 期間重疊的字幕裁掉；`scripts/plan_times.py` 會列出違規。
- 舊的 emphasis / chip / footnote / name-tag 仍可用，但它們也算文字焦點，出現時字幕會被裁掉，**短片盡量不用**。

### takeover 放大句（取代那一句字幕；同位置、同時間）
```jsonc
{ "start": 63.4, "end": 66.5, "text": "讓企業裝 OS，讓 AI 能跑", "style": "takeover", "variant": "yellow" }
```
variant（theme.takeover）：`big` 白字放大關鍵詞黃 ／ `yellow` 黃字放大（情緒、結論）／ `red` 紅底白字（斷言）／ `number` Anton 大數字 + `sub` 小字。每個 theme 都有這四種與 insert，外觀跟著 theme 走（soft-box 是色塊底框、cinema-serif 是宋體 / 楷體且不彈跳）；上面描述以 pov-red 為例。
用法：結論句、情緒句、關鍵名詞句、數字句；一支 45–60s 短片 3–5 句。

### insert 插卡（畫面模糊或壓黑、字幕消失、文字獨占；1.2–3s）
```jsonc
{ "kind": "insert", "text": "02", "bg": "blur", "font": "number", "size": 0.22, "color": "#FFE600", "sub": "四支 AI 角色" }   // 章節 / 時間卡
{ "kind": "insert", "text": "", "bg": "blur", "label": "理解 AI 的四個核心", "items": ["① …", "② …", "③ …", "④ …"], "active": 1 }  // 清單卡（active 省略 = 全亮）
{ "kind": "insert", "text": "「我們都是革命的人」", "bg": "dim", "font": "serif-black", "size": 0.07, "label": "講者原話" }        // 引言卡
{ "kind": "insert", "text": "AIOS", "bg": "blur", "size": 0.14, "label": "講者提出的新概念", "sub": "讓 AI 用企業數據的作業系統" }  // 大字 + 註解
```
`bg`: blur（影像高斯模糊 + 35% 壓暗）／ dim（62% 壓暗）／ black（92%）。放在**過場語**上（「那接下來」「我們往下看」「對」）或段落第一秒，口白繼續、字幕停。
清單卡的節奏：每講到一項就閃 1.5s（該項亮、其他灰），總結時全亮 2–3s。

## 直式安全區（自動）
輸出是直式（高 > 寬）時，靠下的字幕 / 字卡自動至少離底 16%、靠上的至少離頂 7%（Reels / Shorts / TikTok 的留言、分享、說明文字與標題列會蓋住）。render_plan 與 export_capcut 一致；橫式不動。逐卡用 `margin` 覆寫時也別低於這個。
