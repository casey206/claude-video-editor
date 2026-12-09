#!/usr/bin/env python3
"""
tools/speaker_levels.py — 用「每個字的音量」分辨誰在講（決定字幕要不要換朋友色、要不要補音量）

拿著麥克風／別著麥的人通常 -25～-35 dBFS；鏡頭後面的朋友 -45～-55 dBFS。低於 --quiet 的字標 °。
兩人離手機一樣遠（例：站著全身入鏡講話）時音量分不開 → 看畫面嘴型，或問使用者。

    /usr/bin/python3 tools/speaker_levels.py <media> --words work/tx/IMG_3861/words.json [--quiet -36] [--range 30-100]
"""
from __future__ import annotations

import argparse
import json
import math
import subprocess
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
FF = str(ROOT / "kit" / "bin" / "ffmpeg")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("media")
    ap.add_argument("--words", required=True)
    ap.add_argument("--quiet", type=float, default=-36.0)
    ap.add_argument("--range")
    a = ap.parse_args()
    raw = subprocess.run([FF, "-v", "error", "-i", a.media, "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"], capture_output=True, check=True).stdout
    x = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    words = json.loads(Path(a.words).read_text(encoding="utf-8"))
    lo, hi = (float(v) for v in a.range.split("-")) if a.range else (0.0, 1e9)
    print(f"（每個字後面的數字＝該字 dBFS；° ＝低於 {a.quiet:.0f}dB，可能是離麥克風較遠的人）")
    line, last = [], None
    for s, e, t in words:
        if not lo <= s <= hi:
            continue
        seg = x[int(s * 16000):max(int(e * 16000), int(s * 16000) + 800)]
        db = 20 * math.log10(max(1e-5, float(np.sqrt(np.mean(seg ** 2))))) if len(seg) else -99.0
        if last is not None and s - last > 0.35:
            print("  " + " ".join(line))
            line = []
        line.append(f"{s:.2f}{t}{int(round(db))}{'°' if db < a.quiet else ''}")
        last = e
    if line:
        print("  " + " ".join(line))


if __name__ == "__main__":
    main()
