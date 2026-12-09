#!/usr/bin/env python3
"""
tools/peek.py — 用眼睛看素材（寫字幕、挑笑點、決定 hook 前一定要看；不看畫面寫字幕＝編造）

    /usr/bin/python3 tools/peek.py dense <media>... --out-dir work/dense [--every 2]      # 每 N 秒一格、20 格一張＋每 0.5s 音量條
    /usr/bin/python3 tools/peek.py strip <media>@<a>-<b>:<格數> ... --out-dir work/detail  # 指定區間細抽（精準入出點、動作時機、笑點畫面）

音量條：0＝最大聲 … 9＝很安靜（每格 0.5s，dBFS/-6 取整）。一整排 5–6 通常是講話，突然 3–4 常是大笑／尖叫，
逐字稿沒有字但音量條有聲音的地方＝whisper 漏掉的台詞或笑聲 → 回頭用 crossdecode 查。
"""
from __future__ import annotations

import argparse
import json
import math
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
FF = str(ROOT / "kit" / "bin" / "ffmpeg")
FP = str(ROOT / "kit" / "bin" / "ffprobe")
FONT = ROOT / "kit" / "assets" / "fonts" / "GenSenRounded2TW-B.otf"


def tile_size(media: str) -> tuple[int, int]:
    st = json.loads(subprocess.run([FP, "-v", "error", "-select_streams", "v:0", "-show_streams", "-of", "json", media], capture_output=True, text=True).stdout)["streams"][0]
    w, h = int(st["width"]), int(st["height"])
    rot = next((int(sd["rotation"]) for sd in st.get("side_data_list", []) or [] if "rotation" in sd), 0)
    if abs(rot) % 180 == 90:
        w, h = h, w
    return (216, 384) if h > w else ((384, 216) if w > h else (300, 300))


def grab(media: str, t: float, tw: int, th: int) -> Image.Image:
    r = subprocess.run([FF, "-v", "error", "-ss", f"{t:.3f}", "-i", media, "-frames:v", "1", "-vf", f"scale={tw}:{th}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                       capture_output=True, check=True)
    return Image.fromarray(np.frombuffer(r.stdout, np.uint8).reshape(th, tw, 3))


def label(im: Image.Image, text: str, font) -> Image.Image:
    d = ImageDraw.Draw(im)
    w = int(font.getlength(text)) + 8
    d.rectangle([0, 0, w, 28], fill=(0, 0, 0))
    d.text((4, 1), text, font=font, fill=(255, 230, 0))
    return im


def cmd_dense(a):
    font = ImageFont.truetype(str(FONT), 24)
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for media in a.media:
        tw, th = tile_size(media)
        r = subprocess.run([FF, "-v", "error", "-i", media, "-vf", f"fps=1/{a.every},scale={tw}:{th}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True)
        fr = np.frombuffer(r.stdout, np.uint8).reshape(-1, th, tw, 3)
        for si in range(math.ceil(len(fr) / 20)):
            sheet = Image.new("RGB", (tw * 5, th * 4), (20, 20, 20))
            for j in range(20):
                k = si * 20 + j
                if k >= len(fr):
                    break
                sheet.paste(label(Image.fromarray(fr[k]), f"{k * a.every:g}s", font), ((j % 5) * tw, (j // 5) * th))
            fn = out / f"{Path(media).stem}_{si}.jpg"
            sheet.save(fn, quality=82)
            print(fn)
        raw = subprocess.run([FF, "-v", "error", "-i", media, "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"], capture_output=True).stdout
        x = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
        if not len(x):
            print(f"=== {Path(media).name}：沒有音軌")
            continue
        db = [20 * math.log10(max(1e-5, float(np.sqrt(np.mean(x[i:i + 8000] ** 2))))) for i in range(0, len(x), 8000)]
        print(f"=== {Path(media).name} 音量條（每格 0.5s；0＝最大聲 … 9＝很安靜）")
        for row in range(0, len(db), 40):
            print(f"{row / 2:6.1f}s | " + "".join(str(min(9, max(0, int(-v // 6)))) for v in db[row:row + 40]))


def cmd_strip(a):
    font = ImageFont.truetype(str(FONT), 24)
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for spec in a.specs:
        media, rest = spec.rsplit("@", 1)
        rng, n = rest.rsplit(":", 1)
        t0, t1 = (float(v) for v in rng.split("-"))
        n = int(n)
        tw, th = tile_size(media)
        ts = [t0 + (t1 - t0) * i / max(1, n - 1) for i in range(n)]
        rows = (n + 4) // 5
        sheet = Image.new("RGB", (tw * 5, th * rows), (20, 20, 20))
        for i, t in enumerate(ts):
            sheet.paste(label(grab(media, t, tw, th), f"{t:.2f}", font), ((i % 5) * tw, (i // 5) * th))
        fn = out / f"{Path(media).stem}_{t0:.1f}-{t1:.1f}.jpg"
        sheet.save(fn, quality=82)
        print(fn)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("dense")
    p.add_argument("media", nargs="+")
    p.add_argument("--out-dir", required=True)
    p.add_argument("--every", type=float, default=2.0)
    p = sub.add_parser("strip")
    p.add_argument("specs", nargs="+", help="media@start-end:count")
    p.add_argument("--out-dir", required=True)
    a = ap.parse_args()
    {"dense": cmd_dense, "strip": cmd_strip}[a.cmd](a)


if __name__ == "__main__":
    main()
