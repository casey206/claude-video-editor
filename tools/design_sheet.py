#!/usr/bin/env python3
"""
tools/design_sheet.py — 把 preview_cards 產的多張 PNG 排成一張帶標題的設計總表（給使用者確認用）

    /usr/bin/python3 tools/design_sheet.py spec.json --out sheet.png [--cols 3] [--thumb-h 900]
spec 同 preview_cards.mts；每格上方寫 variant 的 name。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
FONT = ROOT / "kit" / "assets" / "fonts" / "GenSenRounded2TW-B.otf"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("spec")
    ap.add_argument("--out", required=True)
    ap.add_argument("--cols", type=int, default=3)
    ap.add_argument("--thumb-h", type=int, default=900)
    a = ap.parse_args()
    spec = json.loads(Path(a.spec).read_text(encoding="utf-8"))
    base = Path(a.spec).resolve().parent
    items = []
    for v in spec["variants"]:
        p = Path(v["out"])
        p = p if p.is_absolute() else base / p
        if p.exists():
            items.append((v["name"], p))
    th = a.thumb_h
    tw = int(th * 9 / 16)
    cap_h = 64
    pad = 18
    cols = a.cols
    rows = (len(items) + cols - 1) // cols
    W = cols * (tw + pad) + pad
    H = rows * (th + cap_h + pad) + pad
    sheet = Image.new("RGB", (W, H), (24, 24, 24))
    d = ImageDraw.Draw(sheet)
    font = ImageFont.truetype(str(FONT), 30)
    for i, (name, p) in enumerate(items):
        im = Image.open(p).convert("RGB")
        im.thumbnail((tw, th))
        x = pad + (i % cols) * (tw + pad)
        y = pad + (i // cols) * (th + cap_h + pad)
        d.rectangle((x, y, x + tw, y + cap_h - 8), fill=(40, 40, 40))
        d.text((x + 12, y + 14), name, font=font, fill=(255, 230, 0))
        sheet.paste(im, (x, y + cap_h))
    sheet.save(a.out, quality=90)
    print(a.out, sheet.size, len(items))


if __name__ == "__main__":
    main()
