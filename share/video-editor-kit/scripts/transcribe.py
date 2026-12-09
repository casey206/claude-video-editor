#!/usr/bin/env python3
"""
scripts/transcribe.py — 口白逐字稿（字級時間戳）→ words.json + SRT + ASS（M105 斷行規則）

引擎：openai-whisper（本機、免費）。用 doctor.py 印出的 Python（$PY）執行：
    $PY scripts/transcribe.py <media> --out-dir <dir> [--model medium] [--lang zh] [--prompt "專有名詞…"] [--no-tw]

    <media>   mp4 / mov / wav / mp3 都可（內部先轉 16k mono wav）
    --model   tiny|base|small|medium|large（第一次用會下載到 ~/.cache/whisper；medium 約 1.5GB，長片可用 small 換速度）
    --prompt  提示詞：放品牌名、人名、產品名，專有名詞辨識率明顯變好
    --no-tw   不做簡→繁轉換（預設會經 scripts/node_modules 的 opencc-js s2twp 強制轉台灣繁體）

輸出（都在 --out-dir）：
    words.json   [[start,end,word],...]         字級時間（給排片/強調詞用）
    lines.json   [[start,end,text],...]         依 kit word_captions.group_words 斷好的字幕行
    subs.srt     標準 SRT（給 narrator / 其他工具）
    subs.ass     kit M68 白字黑框樣式（可直接 ffmpeg -vf ass= 燒）
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import _vek  # noqa: E402  挑對的 ffmpeg，並排到 PATH 最前面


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
        r = subprocess.run(["node", str(HERE / "to_tw.mjs")], input=joined,
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        if r.returncode == 0:
            out = r.stdout.split("\n")
            if len(out) == len(texts):
                return out
        sys.stderr.write(f"[warn] opencc 轉換失敗，維持原文: {r.stderr[-200:]}\n")
    except Exception as e:  # noqa: BLE001
        sys.stderr.write(f"[warn] opencc 不可用（{e}），維持原文\n")
    return texts


def hard_split(lines, words, max_chars):
    """group_words 會容許超出幾個字；還是太長的行，在字與字最大的間隔強制拆開（時間用字級時間）。"""
    from lib.word_captions import fix_text, _cjklen
    out = []
    for line in lines:
        stack = [line]
        while stack:
            s0, e0, t0 = stack.pop(0)
            ws = [w for w in words if s0 - 0.01 <= (w[0] + w[1]) / 2 <= e0 + 0.01]
            if _cjklen(t0) <= max_chars + 1 or len(ws) < 2:
                out.append((s0, e0, t0))
                continue
            total = sum(_cjklen(w[2]) for w in ws)
            best, best_gap, acc = None, -1.0, 0
            for k in range(len(ws) - 1):
                acc += _cjklen(ws[k][2])
                if 0.3 * total <= acc <= 0.7 * total and ws[k + 1][0] - ws[k][1] > best_gap:
                    best, best_gap = k, ws[k + 1][0] - ws[k][1]
            if best is None:
                best = max(0, len(ws) // 2 - 1)
            left, right = ws[:best + 1], ws[best + 1:]
            lt, rt = fix_text("".join(w[2] for w in left)), fix_text("".join(w[2] for w in right))
            if not lt or not rt:
                out.append((s0, e0, t0))
                continue
            stack[:0] = [(left[0][0], left[-1][1], lt), (right[0][0], right[-1][1], rt)]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("media")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--model", default="medium")
    ap.add_argument("--lang", default="zh")
    ap.add_argument("--no-tw", action="store_true")
    ap.add_argument("--prompt", default="", help="專有名詞提示（品牌 / 人名 / 產品名），提高辨識率")
    ap.add_argument("--max-chars", type=int, default=15, help="每行字幕字數上限（直式短影音用 12、橫式 18）；還是太長的行會在字與字的最大間隔強制拆開")
    a = ap.parse_args()

    out_dir = Path(a.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    try:
        import whisper  # openai-whisper
    except ImportError:
        sys.exit("找不到 whisper：用 doctor.py 印出的 PY 執行，或跑 bash scripts/setup.sh 安裝 openai-whisper")

    # 1) 轉 16k mono wav（whisper 需要，也順便甩掉影片軌）
    wav = Path(tempfile.mkdtemp(prefix="transcribe_")) / "audio.wav"
    r = subprocess.run([_vek.FFMPEG, "-v", "error", "-y", "-i", a.media, "-vn", "-ac", "1", "-ar", "16000",
                        "-c:a", "pcm_s16le", str(wav)], capture_output=True, text=True)
    if r.returncode:
        shutil.rmtree(wav.parent, ignore_errors=True)
        sys.exit("ffmpeg 轉 wav 失敗: " + r.stderr[-400:])

    # 2) whisper 字級時間戳。initial_prompt 用繁體，強烈偏向輸出繁體（opencc 再兜底）
    sys.stderr.write(f"[whisper] model={a.model} lang={a.lang} …\n")
    model = whisper.load_model(a.model)
    res = model.transcribe(str(wav), language=a.lang, word_timestamps=True,
                           initial_prompt="以下是台灣繁體中文的口白內容，請使用繁體字。" + (f"內容提到：{a.prompt}" if a.prompt else ""),
                           condition_on_previous_text=False, fp16=False)
    shutil.rmtree(wav.parent, ignore_errors=True)  # 暫存 wav 用完就刪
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
    from lib.word_captions import group_words, build_ass
    lines = group_words([tuple(w) for w in words], max_chars=a.max_chars, overflow=1)
    lines = hard_split(lines, [tuple(w) for w in words], a.max_chars)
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
