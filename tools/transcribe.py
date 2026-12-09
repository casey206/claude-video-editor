#!/usr/bin/env python3
"""
tools/transcribe.py — 口白逐字稿（字級時間戳）→ words.json + SRT + ASS（M105 斷行規則）

引擎：openai-whisper（本機、免費）。⚠️ 本機只有系統 Python 有裝：
    /usr/bin/python3 tools/transcribe.py <media> --out-dir <dir> [--model medium] [--lang zh] [--no-tw]

    <media>   mp4 / mov / wav / mp3 都可（內部先轉 16k mono wav）
    --model   tiny|base|small|medium|large（medium.pt 已快取在 ~/.cache/whisper，長片可用 small 換速度）
    --no-tw   不做簡→繁轉換（預設會經 app/node_modules 的 opencc-js s2twp 強制轉台灣繁體）

輸出（都在 --out-dir）：
    words.json   [[start,end,word],...]         字級時間（給排片/強調詞用）
    lines.json   [[start,end,text],...]         依 kit word_captions.group_words 斷好的字幕行
    subs.srt     標準 SRT（給 narrator / 其他工具）
    subs.ass     kit M68 白字黑框樣式（可直接 ffmpeg -vf ass= 燒）
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT / "kit"
APP = ROOT / "app"
sys.path.insert(0, str(KIT / "src"))
os.environ["PATH"] = str(KIT / "bin") + os.pathsep + os.environ.get("PATH", "")


def _ts_srt(t: float) -> str:
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def to_tw(texts):
    """用 app 的 opencc-js 轉台灣繁體；node 不在或失敗就原樣回傳。"""
    try:
        joined = "\n".join(texts)
        r = subprocess.run(["node", str(ROOT / "tools" / "to_tw.mjs")], input=joined,
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        if r.returncode == 0:
            out = r.stdout.split("\n")
            if len(out) == len(texts):
                return out
        sys.stderr.write(f"[warn] opencc 轉換失敗，維持原文: {r.stderr[-200:]}\n")
    except Exception as e:  # noqa: BLE001
        sys.stderr.write(f"[warn] opencc 不可用（{e}），維持原文\n")
    return texts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("media")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--model", default="medium")
    ap.add_argument("--lang", default="zh")
    ap.add_argument("--no-tw", action="store_true")
    ap.add_argument("--max-chars", type=int, default=15, help="每行字幕上限字數（直式建議 12-15）")
    a = ap.parse_args()

    out_dir = Path(a.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    try:
        import whisper  # openai-whisper
    except ImportError:
        sys.exit("找不到 whisper：請用 /usr/bin/python3 執行（系統 Python 已裝 openai-whisper + edge-tts）")

    # 1) 轉 16k mono wav（whisper 需要，也順便甩掉影片軌）
    wav = Path(tempfile.mkdtemp(prefix="transcribe_")) / "audio.wav"
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", a.media, "-vn", "-ac", "1", "-ar", "16000",
                        "-c:a", "pcm_s16le", str(wav)], capture_output=True, text=True)
    if r.returncode:
        sys.exit("ffmpeg 轉 wav 失敗: " + r.stderr[-400:])

    # 2) whisper 字級時間戳。initial_prompt 用繁體，強烈偏向輸出繁體（opencc 再兜底）
    sys.stderr.write(f"[whisper] model={a.model} lang={a.lang} …\n")
    model = whisper.load_model(a.model)
    res = model.transcribe(str(wav), language=a.lang, word_timestamps=True,
                           initial_prompt="以下是台灣繁體中文的口白內容，請使用繁體字。",
                           condition_on_previous_text=False, fp16=False)
    words = []
    for seg in res.get("segments", []):
        for w in seg.get("words", []) or []:
            txt = (w.get("word") or "").strip()
            if txt:
                words.append([round(float(w["start"]), 3), round(float(w["end"]), 3), txt])
    if not words:
        sys.exit("whisper 沒有辨識到任何字（素材可能沒口白）")

    # 3) 簡→繁
    if not a.no_tw:
        tw = to_tw([w[2] for w in words])
        for w, t in zip(words, tw):
            w[2] = t

    # 4) 斷行（kit M105 規則：真實停頓斷行、不拆複合詞、行時間=真實首尾字時間）
    from longform_maker.word_captions import group_words, build_ass
    lines = group_words([tuple(w) for w in words], max_chars=a.max_chars)
    lines = [(round(s, 3), round(e, 3), t) for s, e, t in lines]

    (out_dir / "words.json").write_text(json.dumps(words, ensure_ascii=False, indent=0), encoding="utf-8")
    (out_dir / "lines.json").write_text(json.dumps(lines, ensure_ascii=False, indent=0), encoding="utf-8")
    with open(out_dir / "subs.srt", "w", encoding="utf-8") as fh:
        for i, (s, e, t) in enumerate(lines, 1):
            fh.write(f"{i}\n{_ts_srt(s)} --> {_ts_srt(e)}\n{t}\n\n")
    n = build_ass(lines, str(out_dir / "subs.ass"))

    full = "".join(w[2] for w in words)
    sys.stderr.write(f"✓ {len(words)} 字 / {n} 行 → {out_dir}\n")
    print(json.dumps({"words": len(words), "lines": n, "out_dir": str(out_dir),
                      "text": full[:400]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
