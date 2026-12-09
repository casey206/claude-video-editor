#!/usr/bin/env python3
"""
scripts/make_cta.py — 片尾 CTA 卡（9:16）：大標 + 副標 +（選）網址 + QR code，輸出 PNG 與可直接當段落的 MP4

    $PY scripts/make_cta.py --out-dir work/cta \\
        --title "想知道更多？" --sub "完整資訊・合作洽談，歡迎聯絡我們" \\
        [--url "https://品牌網址/"] [--brand "品牌名"] [--bg 抽幀.png] [--dur 4]

網址、品牌名一定要問使用者，不要自己編。沒給 --url 就不畫 QR 與網址（標題副標置中）。
風格跟片頭同一套：深色背景（建議用成片抽幀，會壓暗模糊）、紅色色塊白字大標、黃色網址、白色 QR。
MP4：1080x1920 / 30fps / 靜音軌（配樂由 plan.music 蓋上去）。
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _vek  # noqa: E402

STYLES = _vek.load_styles()
W, H = 1080, 1920
RED, YELLOW, INK, WHITE = (215, 38, 44), (255, 230, 0), (17, 17, 17), (255, 255, 255)


def font(key: str, size: int) -> ImageFont.FreeTypeFont:
    p = _vek.font_file(key, STYLES)
    if not p.exists():
        fallback = _vek.ui_font_path()
        if not fallback:
            sys.exit(f"字型不存在：{p} —— 先跑 bash scripts/fetch_fonts.sh")
        sys.stderr.write(f"[warn] 字型 {p.name} 不存在，暫用 {Path(fallback).name}（跑 scripts/fetch_fonts.sh 補齊）\n")
        p = Path(fallback)
    return ImageFont.truetype(str(p), size)


def rounded_text_box(draw, xy_center, text, f, fill, box, pad_x, pad_y, radius=18):
    tw = draw.textlength(text, font=f)
    th = f.size
    cx, cy = xy_center
    x0, y0 = cx - tw / 2 - pad_x, cy - th / 2 - pad_y
    x1, y1 = cx + tw / 2 + pad_x, cy + th / 2 + pad_y
    draw.rounded_rectangle((x0, y0, x1, y1), radius=radius, fill=box)
    draw.text((cx - tw / 2, cy - th / 2 - f.size * 0.08), text, font=f, fill=fill)
    return (x0, y0, x1, y1)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--title", default="想知道更多？")
    ap.add_argument("--sub", default="完整資訊・合作洽談，歡迎聯絡我們")
    ap.add_argument("--url", default="", help="品牌網址（給了才畫 QR 與網址）")
    ap.add_argument("--brand", default="")
    ap.add_argument("--bg", help="背景抽幀（會壓暗 + 模糊）")
    ap.add_argument("--dur", type=float, default=4.0)
    a = ap.parse_args()
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)

    # 背景
    if a.bg and Path(a.bg).exists():
        bg = Image.open(a.bg).convert("RGB")
        s = max(W / bg.width, H / bg.height)
        bg = bg.resize((int(bg.width * s) + 1, int(bg.height * s) + 1), Image.LANCZOS)
        bg = bg.crop(((bg.width - W) // 2, (bg.height - H) // 2, (bg.width - W) // 2 + W, (bg.height - H) // 2 + H))
        bg = bg.filter(ImageFilter.GaussianBlur(22))
        bg = Image.blend(bg, Image.new("RGB", (W, H), (8, 10, 16)), 0.72)
    else:
        bg = Image.new("RGB", (W, H), (10, 12, 20))
        g = Image.new("L", (1, H))
        px = g.load()
        for y in range(H):
            px[0, y] = int(40 * (1 - abs(y - H * 0.45) / (H * 0.55)))
        bg = Image.composite(Image.new("RGB", (W, H), (30, 36, 60)), bg, g.resize((W, H)))
    canvas = bg.convert("RGBA")
    d = ImageDraw.Draw(canvas)

    has_url = bool(a.url.strip())
    # 版面：有網址 → 標題 26%、副標 33.5%、QR 43–71%、網址 74.5%、品牌 87.5%；沒網址 → 標題 42%、副標 49.5%、品牌 60%
    y_title, y_sub, y_brand = (0.26, 0.335, 0.875) if has_url else (0.42, 0.495, 0.60)
    rounded_text_box(d, (W / 2, H * y_title), a.title, font("gothic-black", 92), WHITE, RED, 44, 26, radius=14)
    f_sub = font("rounded", 44)
    tw = d.textlength(a.sub, font=f_sub)
    d.text(((W - tw) / 2, H * y_sub), a.sub, font=f_sub, fill=(235, 235, 235))

    if has_url:
        try:
            import qrcode
        except ImportError:
            sys.exit("缺 qrcode 套件：$PY -m pip install qrcode（或跑 bash scripts/setup.sh）")
        qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=10, border=2)
        qr.add_data(a.url)
        qr.make(fit=True)
        qim = qr.make_image(fill_color="black", back_color="white").convert("RGB").resize((520, 520), Image.NEAREST)
        qx, qy = (W - 520) // 2, int(H * 0.43)
        d.rounded_rectangle((qx - 24, qy - 24, qx + 544, qy + 544), radius=28, fill=WHITE)
        canvas.paste(qim, (qx, qy))
        f_url = font("rounded-heavy", 64)
        url_txt = a.url.replace("https://", "").replace("http://", "").rstrip("/")
        tw = d.textlength(url_txt, font=f_url)
        d.text(((W - tw) / 2 + 3, H * 0.745 + 4), url_txt, font=f_url, fill=(0, 0, 0, 160))
        d.text(((W - tw) / 2, H * 0.745), url_txt, font=f_url, fill=YELLOW)
        f_hint = font("rounded", 34)
        hint = "掃 QR code 或直接搜尋網址"
        tw = d.textlength(hint, font=f_hint)
        d.text(((W - tw) / 2, H * 0.795), hint, font=f_hint, fill=(200, 200, 200))
    if a.brand:
        rounded_text_box(d, (W / 2, H * y_brand), a.brand, font("rounded", 36), WHITE, INK, 30, 16, radius=12)

    png = out / "cta.png"
    canvas.convert("RGB").save(png, quality=95)
    mp4 = out / "cta.mp4"
    subprocess.run([_vek.FFMPEG, "-v", "error", "-y", "-loop", "1", "-t", f"{a.dur:.2f}", "-i", str(png),
                    "-f", "lavfi", "-t", f"{a.dur:.2f}", "-i", "anullsrc=r=48000:cl=stereo",
                    "-vf", f"scale={W}:{H},fps=30,format=yuv420p",
                    "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-crf", "18", "-preset", "medium",
                    "-c:a", "aac", "-shortest", "-movflags", "+faststart", str(mp4)], check=True)
    print(json.dumps({"png": str(png), "mp4": str(mp4), "dur": a.dur, "url": a.url or None}, ensure_ascii=False))


if __name__ == "__main__":
    main()
