#!/usr/bin/env python3
"""
tools/review_frames.py — 成片自檢用抽幀條：依 plan 自動挑「鉤子 / 每句放大句 / 每張插卡 / 結尾 CTA」的時刻抽幀橫排

    /usr/bin/python3 tools/review_frames.py work/A_aios/plan.json out/A_aios.mp4 --out out/review_A.png [--max 8]
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
os.environ["PATH"] = str(ROOT / "kit" / "bin") + os.pathsep + os.environ.get("PATH", "")
FONT = ROOT / "kit" / "assets" / "fonts" / "GenSenRounded2TW-B.otf"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("plan"); ap.add_argument("video"); ap.add_argument("--out", required=True); ap.add_argument("--max", type=int, default=8)
    a = ap.parse_args()
    plan = json.loads(Path(a.plan).read_text(encoding="utf-8"))
    total = sum((s["out"] - s["in"]) / float(s.get("speed", 1) or 1) for s in plan["segments"])
    picks = [(0.8, "hook")]
    for s in plan["subtitles"]:
        if s.get("style") == "takeover":
            picks.append(((s["start"] + s["end"]) / 2, "放大句"))
    for c in plan.get("cards", []):
        if c["kind"] in ("insert",):
            picks.append(((c["start"] + c["end"]) / 2, "插卡"))
    picks.append((total - 1.5, "結尾"))
    # 均勻抽樣到 max 張（保留頭尾）
    if len(picks) > a.max:
        mid = picks[1:-1]
        step = len(mid) / (a.max - 2)
        picks = [picks[0]] + [mid[int(i * step)] for i in range(a.max - 2)] + [picks[-1]]
    tmp = Path(tempfile.mkdtemp())
    tiles = []
    font = ImageFont.truetype(str(FONT), 26)
    for i, (t, label) in enumerate(picks):
        f = tmp / f"f{i}.png"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", a.video, "-frames:v", "1", "-vf", "scale=360:-1", str(f)], check=True)
        im = Image.open(f).convert("RGB")
        d = ImageDraw.Draw(im)
        d.rectangle((0, 0, 360, 40), fill=(0, 0, 0))
        d.text((8, 6), f"{t:5.1f}s {label}", font=font, fill=(255, 230, 0))
        tiles.append(im)
    W = sum(t.width for t in tiles); H = max(t.height for t in tiles)
    S = Image.new("RGB", (W, H)); x = 0
    for t in tiles:
        S.paste(t, (x, 0)); x += t.width
    S.save(a.out); print(a.out, S.size)


if __name__ == "__main__":
    main()
