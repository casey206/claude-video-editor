#!/usr/bin/env python3
"""
scripts/review_frames.py — 成片自檢抽幀表

    $PY scripts/review_frames.py work/plan.json out/video.mp4 --out out/review.png [--max 8]   # 鉤子 / 放大句 / 插卡 / 各段 / 結尾
    $PY scripts/review_frames.py work/plan.json out/video.mp4 --subs --out out/subs.png        # 每句字幕的中點一格，格子上印 plan 裡的字

--subs 用來逐句確認：畫面上燒出來的字跟 plan 一樣、沒有錯字簡體、沒蓋到臉、沒落在平台 UI 會擋住的區域。
沒有放大句 / 插卡的片（例如 A-roll 初稿）預設模式會用各段中點補滿，逐刀看得到。
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _vek  # noqa: E402  挑對的 ffmpeg ＋ 標註字型


def grab(video: str, t: float, width: int, tmp: str, k: int) -> Image.Image:
    f = Path(tmp) / f"f{k}.png"
    subprocess.run([_vek.FFMPEG, "-v", "error", "-y", "-ss", f"{max(t, 0):.2f}", "-i", video, "-frames:v", "1",
                    "-vf", f"scale={width}:-2", str(f)], check=True)
    return Image.open(f).convert("RGB")


def tile(items: list, cols: int, out: str) -> None:
    font = _vek.ui_font(20)
    w = max(im.width for im, _ in items)
    h = max(im.height for im, _ in items)
    lab_h = 56
    cols = max(1, min(cols, len(items)))
    rows = (len(items) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * w, rows * (h + lab_h)), (20, 20, 20))
    d = ImageDraw.Draw(sheet)
    for k, (im, (line1, line2)) in enumerate(items):
        x, y = (k % cols) * w, (k // cols) * (h + lab_h)
        d.rectangle((x, y, x + w - 1, y + lab_h - 1), fill=(0, 0, 0))
        d.text((x + 6, y + 4), line1, font=font, fill=(255, 230, 0))
        d.text((x + 6, y + 30), line2, font=font, fill=(255, 255, 255))
        sheet.paste(im, (x, y + lab_h))
        d.rectangle((x, y, x + w - 1, y + lab_h + h - 1), outline=(60, 60, 60))
    sheet.save(out)
    print(out, sheet.size, f"{len(items)} 格")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("plan")
    ap.add_argument("video")
    ap.add_argument("--out", required=True)
    ap.add_argument("--max", type=int, default=8, help="預設模式最多幾格")
    ap.add_argument("--subs", action="store_true", help="逐句字幕模式")
    ap.add_argument("--max-subs", type=int, default=36)
    a = ap.parse_args()
    plan = json.loads(Path(a.plan).read_text(encoding="utf-8"))
    portrait = plan["output"]["height"] > plan["output"]["width"]
    width = 240 if portrait else 400
    total = sum((s["out"] - s["in"]) / float(s.get("speed", 1) or 1) for s in plan["segments"])

    if a.subs:
        subs = sorted(plan.get("subtitles", []), key=lambda s: s["start"])
        if not subs:
            sys.exit("plan 裡沒有字幕")
        if len(subs) > a.max_subs:
            step = len(subs) / a.max_subs
            subs = [subs[int(i * step)] for i in range(a.max_subs)]
        with tempfile.TemporaryDirectory() as tmp:
            items = []
            for k, s in enumerate(subs):
                t = (s["start"] + s["end"]) / 2
                text = str(s["text"]).replace("\n", " ")
                items.append((grab(a.video, t, width, tmp, k), (f"{t:5.1f}s {s.get('id', '')}", text[:11] + ("…" if len(text) > 11 else ""))))
            tile(items, 6 if portrait else 4, a.out)
        return

    picks = [(0.8, "hook")]
    for s in plan.get("subtitles", []):
        if s.get("style") == "takeover":
            picks.append(((s["start"] + s["end"]) / 2, "放大句"))
    for c in plan.get("cards", []):
        if c["kind"] == "insert":
            picks.append(((c["start"] + c["end"]) / 2, "插卡"))
    picks.append((max(total - 1.5, 0.0), "結尾"))
    if len(picks) < a.max:  # 沒有放大句 / 插卡 → 用各段中點補滿
        mids, t = [], 0.0
        for k, s in enumerate(plan["segments"], 1):
            d = (s["out"] - s["in"]) / float(s.get("speed", 1) or 1)
            mids.append((t + d / 2, f"第{k}段"))
            t += d
        need = a.max - len(picks)
        step = max(1, len(mids) // need)
        picks = sorted(picks + mids[::step][:need])
    if len(picks) > a.max:  # 均勻抽樣到 max 張（保留頭尾）
        mid = picks[1:-1]
        step = len(mid) / (a.max - 2)
        picks = [picks[0]] + [mid[int(i * step)] for i in range(a.max - 2)] + [picks[-1]]
    with tempfile.TemporaryDirectory() as tmp:
        items = [(grab(a.video, t, width, tmp, k), (f"{t:5.1f}s", label)) for k, (t, label) in enumerate(picks)]
        tile(items, 8 if portrait else 4, a.out)


if __name__ == "__main__":
    main()
