# 🎙️ narrator — 免外請自動配音

video-autopilot-kit 第 5 步「配音」的**本地方案**，取代 ElevenLabs 這類要付費/申請 API 的外部服務。

## 兩段式引擎

| 層 | 引擎 | 音質 | 網路 | 費用/申請 |
|---|---|---|---|---|
| 主 | **edge-tts**（`zh-TW-HsiaoChenNeural` 等 Neural） | 高（接近市售） | 要（免金鑰） | 免費 |
| 備援 | **macOS `say`**（`Meijia` 美佳等） | 中 | **離線** | 免費、零安裝 |

`--engine auto`（預設）：先跑 edge-tts，**任何失敗（含斷網）自動轉 say**，流程不會卡。

## 安裝

```bash
python3 -m pip install --user edge-tts   # 主引擎（備援 say 是 macOS 內建）
```
ffmpeg 用 kit 內建的 `bin/`（模組載入時自動掛上 PATH，跟 `config.py` 同策略）。

## 用法

```bash
# 純文字
python -m src.narrator.narrate --text "你的腳本…" -o out.mp3
python -m src.narrator.narrate --text-file script.txt -o out.mp3

# 從 SRT 出配音
python -m src.narrator.narrate --srt subs.srt -o vo.mp3                      # 連續朗讀（自然語速）
python -m src.narrator.narrate --srt subs.srt -o vo.mp3 --mode timeline      # 對齊每句字幕起點
python -m src.narrator.narrate --srt subs.srt -o vo.mp3 --mode timeline --fit  # 逐句變速嚴格對齊（幀準）

# 換音色 / 語速 / 強制引擎
python -m src.narrator.narrate --text "…" -o out.mp3 --voice zh-CN-XiaoxiaoNeural --rate +10%
python -m src.narrator.narrate --text "…" -o out.mp3 --engine say --say-voice Meijia --wpm 190
```

### SRT 三種模式怎麼選
- **continuous**：把每句接起來自然朗讀，總長由語音決定 → 適合「先配音再剪畫面」。
- **timeline**：每句放在字幕起點，句子太長會把後面往後推（會警告）→ 適合語音時長本來就接近字幕。
- **timeline --fit**：逐句變速到剛好等於字幕時長 → **幀準對齊**，適合「畫面/字幕已定稿，配音要卡點」。

## 當 library 用

```python
from src.narrator import parse_srt, narrate_srt, narrate_text
narrate_text("旁白文字", Path("out.mp3"),
             engine="auto", voice="zh-TW-HsiaoChenNeural",
             say_voice="Meijia", rate="+0%", wpm=180)
```

## 常用 zh 音色
`zh-TW-HsiaoChenNeural`(台女·預設) · `zh-TW-YunJheNeural`(台男) · `zh-TW-HsiaoYuNeural`(台女) ·
`zh-CN-XiaoxiaoNeural`(陸女) · `zh-CN-YunxiNeural`(陸男)。say 備援：`Meijia` / `Sinji`(港) / `Tingting`(陸)。
