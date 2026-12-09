# 剪輯清單格式速查

短影音 v3 寫 **edit.json**（素材時間）→ `tools/make_edit.py` 轉成 `cuts.json`（給 build_aroll）＋ `plan.json`（給字幕引擎）＋ `timeline.json`。
長影音或遠景講台仍可直接寫 **plan.json**（成片時間）交給 `render_plan.mts`。

## edit.json（短影音主力，全部用素材時間寫）

```jsonc
{
  "name": "flipflops_v2", "brief": "使用者原話（保留）", "theme": "pov-clean",
  "src_dir": "/abs/01_素材", "aroll": "/abs/projects/…/out/aroll_v2.mov",
  "output": {"width": 1080, "height": 1920, "fps": 30},
  "header": {"text": "開箱我的新拖鞋\n前調竟然是橡膠味", "emphasis": ["橡膠味"], "start_seg": 2},
  "friend_style": {"size": 0.036, "margin": 0.2},
  "segments": [
    {"src": "IMG_3862", "in": 51.15, "out": 55.30, "zoom": 1.6, "zoom_to": 1.85, "ease": "punch", "zoom_start": 2.25, "zoom_dur": 0.22,
     "max_zoom": 2.0, "frame": {"cx": 0.53, "cy": 0.30}, "section": "開頭 hook", "label": "HOOK 媽媽數到三"},
    {"src": "IMG_3861", "in": 7.40, "out": 10.62, "zoom": 1.1, "frame": "face", "section": "開箱", "label": "今天跟大家分享我新買的鞋子"},
    {"src": "IMG_3861", "in": 14.40, "out": 15.80, "zoom": 1.05, "zoom_to": 1.15, "ease": "linear", "frame": {"cx": 0.5, "cy": 0.58}, "mute": true, "label": "打開鞋盒"},
    {"src": "IMG_3861", "in": 95.60, "out": 98.70, "zoom": 1.2, "zoom_to": 1.38, "ease": "linear", "frame": "face",
     "gain_ranges": [[95.60, 96.55, 15]], "label": "朋友吐槽 → 憋笑"}
  ],
  "subs": [
    {"src": "IMG_3861", "start": 7.51, "end": 8.85, "text": "今天跟大家分享"},
    {"src": "IMG_3861", "start": 24.35, "end": 25.30, "text": "它味道好重", "style": "takeover", "variant": "red"},
    {"src": "IMG_3861", "start": 95.75, "end": 97.35, "text": "朋友：你不是去店面買的嗎？", "who": "friend"},
    {"src": "IMG_3861", "seg": 18, "start": 87.16, "end": 89.19, "text": "中調聞起來就是一個"}
  ],
  "cards": [
    {"style": "roast", "kind": "footnote", "text": "（伏筆）", "src": "IMG_3861", "start": 25.35, "end": 26.10},
    {"style": "roast", "kind": "footnote", "text": "（媽媽數到三）", "src": "IMG_3862", "start": 51.85, "end": 55.30, "size": 0.058}
  ],
  "sfx": [
    {"name": "imovie/Cartoon_Timpani", "src": "IMG_3862", "at": 51.85, "gain_db": -12, "dur": 1.3, "fade": 0.3},
    {"name": "imovie/Record_Player_Scratching", "src": "IMG_3861", "at": 95.03, "gain_db": -15}
  ],
  "cover": {"tl_at": 39.07, "title": "開箱我的新拖鞋 前調竟然是橡膠味"},
  "changelog": ["開頭改成媽媽數到三", "移除配樂改放音效"],
  "notes": ["「媽媽數到三」台詞辨識不出來，用字卡代替"]
}
```

重點：
- 字幕、字卡、音效的 `src` 要跟段落的 `src` 寫法完全一樣；同一段素材在片中出現兩次時，加 `seg`（第幾段，從 1 起算），不然會兩個位置都出現。
- `frame`：`"face"`（臉放 face_y）、`"box"`（身體框置中）、`"feet"`（腳留在畫面）、`{cx, cy}`（手動）。需要 `work/track.json`。
- `who: "friend"` 會變成淡藍 footnote 卡；非畫框字卡出現時，重疊的字幕自動被裁掉。
- 同一段內間隔 <0.3 秒的字幕會接起來；跨段不接。
- `header.start_seg`：標題從第幾段開始出現；`part_card` 預設不要。
- `music` 通常不給（預設無配樂）。

跑法：
```bash
/usr/bin/python3 $T/make_edit.py $V/edit.json $V          # 預設讀 $V/../clips.json、track.json、sfx/
/usr/bin/python3 $T/cut_audit.py edit $V/edit.json         # 切點建議
/usr/bin/python3 $T/build_aroll.py $V/cuts.json --out $P/out/aroll_v2.mov
cd ROOT/app && npx tsx ../tools/gen_ass.mts $V/plan.json $V/render/subs.ass
/usr/bin/python3 $T/finish_video.py --aroll $P/out/aroll_v2.mov --ass $V/render/subs.ass --out $P/out/成片_v2.mp4 --preview
```

## plan.json（字幕引擎／render_plan；app/engine/plan/schema.ts 的人話版）

```jsonc
{
  "version": 2, "brief": "…", "mode": "short" | "long", "theme": "pov-clean",
  "output": {"aspect": "9:16" | "1:1" | "16:9", "width": 1080, "height": 1920, "fps": 30, "fit": "crop" | "blur" | "pad"},
  "music": {"src": "/abs/bgm.mp3", "volume": 0.3, "duckUnderSpeech": true},      // 可省略
  "segments": [{"id": "seg-001", "src": "/abs/clip.mp4", "in": 12.4, "out": 14.9, "speed": 1, "volume": 1, "reason": "…"}],
  "subtitles": [{"id": "u001", "start": 0.0, "end": 2.4, "text": "台灣繁體", "emphasis": ["關鍵詞"], "style": "normal"}],
  "cards": [{"id": "c001", "start": 0, "end": 12, "text": "…", "kind": "hook-header"}],
  "cover": {"sourceTime": 1.2, "title": "封面標題", "aspects": ["9:16"]}
}
```
- 字幕和字卡的時間是**成片時間軸**。segment k 在成片的起點 = Σ(out−in)/speed。
- 素材口白的 `lines.json` 是素材時間，要換算；短影音交給 make_edit 換算。
- 長片遠景講台素材走 `tools/cutlist.py`（自動取景、氣口、裁掉插卡期間字幕）→ `tools/align_subs.py` → `render_plan.mts`。
