# EditPlan JSON 速查（scripts/engine/plan/schema.ts 的人話版）

`scripts/render_plan.mts` 用 zod 驗證後渲染；未給的欄位自動補預設。所有路徑用**絕對路徑**。

```jsonc
{
  "version": 2,
  "brief": "使用者原話（保留）",
  "mode": "short" | "long",
  "theme": "podcast-clean" | "pov-red" | "vlog-pop" | "bilingual-doc" | "soft-box" | "cinema-serif",   // 見 styles.md
  "output": {
    "aspect": "9:16" | "1:1" | "16:9",
    "width": 1080, "height": 1920,        // 9:16=1080x1920, 1:1=1080x1080, 16:9=1920x1080
    "fps": 30,
    "fit": "blur" | "crop" | "pad"        // 預設 blur。素材比例不合時：blur=模糊底（Shorts 標準）, crop=裁滿版, pad=黑邊（避免）
  },
  "music": {                              // 可省略
    "src": "/abs/bgm.mp3",
    "volume": 0.6,                        // 0–1；有旁白時 0.4–0.6，無口白純配樂 0.8
    "duckUnderSpeech": true,              // 有口白（segment 原音）自動壓低
    "beats": [0.49, 1.0, ...]             // 可省略；analysis.json 的 music.beats 拿來對出點
  },
  "segments": [                           // 依時間軸順序；成片長度 = Σ (out-in)/speed
    { "id": "seg-001", "src": "/abs/clip.mp4", "in": 12.4, "out": 14.9,
      "transition": "cut" | "fade",       // 預設 cut
      "speed": 1,                         // 0.5–2
      "volume": 1,                        // 0 = 靜音素材原音
      "hflip": false,                     // true = 左右翻轉（前鏡頭自拍的鏡像素材）
      "reason": "為什麼選這段（繁中，回報用）" }
  ],
  "subtitles": [                          // 時間 = 成片時間軸（不是素材時間）
    { "id": "sub-001", "start": 0.0, "end": 2.4, "text": "台灣繁體",
      "emphasis": ["關鍵詞"],             // 這些詞換強調色（數字必放）
      "sub": "English / (來源)",          // 副字幕：小一號接在下方
      "style": "normal" }                 // 舊：highlight / title 仍可用
  ],
  "cards": [                              // 字卡：圖層在字幕之上；kind 與覆寫欄位見 styles.md
    { "id": "card-001", "start": 0, "end": 12, "text": "導演POV：\n3000 台幣居然…", "kind": "hook-header" },
    { "id": "card-002", "start": 4.2, "end": 6.0, "text": "炸掉了!", "kind": "emphasis", "color": "#FF6B6B", "size": 1.3 },
    { "id": "card-003", "start": 7.2, "end": 8.7, "text": "¥19.9 起", "kind": "chip", "sub": "約 TWD 91" },
    { "id": "card-004", "start": 0, "end": 30, "text": "精彩預告", "kind": "banner" },
    { "id": "card-005", "start": 30, "end": 33, "text": "阿滴的一日體驗", "kind": "title", "sub": "EP.12" },
    { "id": "card-006", "start": 40, "end": 43, "text": "艾力克斯 Alexy｜米其林二星主廚", "kind": "name-tag" },
    { "id": "card-007", "start": 50, "end": 52, "text": "第一章：早餐", "kind": "chapter" },
    { "id": "card-008", "start": 55, "end": 58, "text": "(*這只是我的臆測)", "kind": "footnote" },
    { "id": "card-009", "start": 0, "end": 60, "text": "竹林姊妹 EP01", "kind": "series" }
  ],
  "cover": { "sourceTime": 1.2, "title": "封面標題 ≤10 字", "aspects": ["9:16", "1:1"] }
}
```

## 字卡風格

由 `theme` 決定，九種 kind 與逐卡覆寫欄位見 `styles.md`。舊的 `template` id（variety-yellow、mega-impact…）仍相容，但新片不要用。

## 時間換算
- 字幕/字卡時間是**成片時間軸**。segment k 在成片的起點 = Σ_{j<k} (out_j − in_j)/speed_j。
- 有旁白時：`lines.json` 的 `[start,end,text]` 直接就是成片時間（旁白從 0 開始疊）→ 字幕照抄，畫面段落切在句子邊界附近。
- 有素材口白時：`lines.json` 是**素材時間** → `plan_times.py plan.json --src-lines 素材=lines.json` 會自動換算成成片時間（跨段、只剪進一部分的句子會標出來）。
- 最後一段的出點要在最後一個字之後留 ≥ 0.4s（render 片尾有 0.3s 淡出）。

## 圖片段
`src` 可以是 jpg / png：引擎會把圖片 loop 成 (out − in) 秒、套用同一個 `fit`。靜止超過 5 秒就是死畫面，改短或換素材。

## 遠景演講 / 活動素材：cutlist.json → cutlist.py
講者在畫面裡很小（觀眾席拍的演講、課程、活動）時不要直接寫 plan。寫 cutlist.json，段落、字幕、字卡都用「來源檔 + 來源時間」描述，`cutlist.py` 會：
1. 每段各自裁切取景（講者特寫 / 投影幕 / 全景交替 = 節奏），輸出 1080×1920 段落檔（呼叫 reframe.py）
2. 段頭留 0.12s、段尾吸附到下一個靜音口（whisper 的字尾時間常比真實收音早 0.1–0.3s，直接切會「話沒講完」）
3. 字幕 / 字卡的來源時間換算成成片時間，並套用「一次一個文字焦點」

```jsonc
{ "name": "talk", "theme": "pov-red", "mode": "short",
  "output": {"aspect": "9:16", "width": 1080, "height": 1920, "fps": 30, "fit": "crop"},
  "music": {"src": "raw/bgm.mp3", "volume": 0.35},
  "crops": { "speaker": {"w": 608, "cx": 0.16, "cy": 0.50}, "screen": {"w": 608, "cx": 0.72, "cy": 0.47},
             "stage": {"w": 810, "cx": 0.45, "cy": 0.50, "punch": 1.06} },
  "segments": [ {"src": "raw/talk.MOV", "in": 49.18, "out": 52.9, "crop": "speaker"},
                {"src": "raw/talk.MOV", "in": 52.9, "out": 56.1, "crop": "screen", "hard_out": true} ],
  "subs":  [ {"src": "raw/talk.MOV", "start": 49.18, "end": 51.3, "text": "AI 現在滿街都是", "emphasis": ["AI"]} ],
  "cards": [ {"kind": "hook-header", "text": "…", "full": true},
             {"kind": "insert", "text": "AIOS", "bg": "blur", "src": "raw/talk.MOV", "start": 53.0, "end": 55.0} ],
  "end_card": {"src": "cta/cta.mp4", "dur": 4},
  "cover": {"src": "raw/talk.MOV", "at": 45.0, "title": "…"} }
```
```bash
"$PY" "$S/scripts/cutlist.py" work/cutlist.json --out-dir work/talk      # → work/talk/plan.json + work/talk/segs/*.mp4
"$PY" "$S/scripts/plan_times.py" work/talk/plan.json
```
- `w`：裁切寬（來源像素）；608 ≈ 1.78× 特寫、810 ≈ 1.33×（講者＋投影幕）、1080 = 不放大。`cx` / `cy`：裁切中心（0–1）
- `punch`：段內緩慢推進 1.0–1.15（避免畫面死板）；`hard_out: true`：出點不吸附靜音（講者緊接著講下一句時）
- `full: true` 的字卡蓋滿內容長度（片尾卡之前）；也可以直接給成片時間 `tl_start` / `tl_end`
