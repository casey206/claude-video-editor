#!/usr/bin/env python3
"""
tools/make_cta.py — 片尾 CTA 卡（9:16）：大標 + 副標 + 網址 + QR code，輸出 PNG 與可直接當段落的 MP4

    /usr/bin/python3 tools/make_cta.py --out-dir projects/x/work/cta \\
        --title "想知道更多？" --sub "完整資訊・合作洽談，歡迎聯絡我們" --url "https://example.com/" \\
        [--brand "你的品牌名稱"] [--bg frame.png] [--dur 4]

風格跟片頭 H1 同一套：深色背景（可用成片抽幀壓暗模糊）、紅色色塊白字大標、黃色網址、白色 QR。
MP4：1080x1920 / 30fps / 靜音軌（配樂由 plan.music 蓋上去），開頭 0.4s 淡入。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
os.environ["PATH"] = str(ROOT / "kit" / "bin") + os.pathsep + os.environ.get("PATH", "")
STYLES = json.loads((ROOT / "tools" / "styles.json").read_text(encoding="utf-8"))
FONTS = ROOT / STYLES["fonts_dir"]
W, H = 1080, 1920
RED, YELLOW, INK, WHITE = (215, 38, 44), (255, 230, 0), (17, 17, 17), (255, 255, 255)


def font(key: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / STYLES["fonts"][key]["file"]), size)


def rounded_text_box(draw, canvas, xy_center, text, f, fill, box, pad_x, pad_y, radius=18):
    tw = draw.textlength(text, font=f)
    th = f.size
    cx, cy = xy_center
    x0, y0 = cx - tw / 2 - pad_x, cy - th / 2 - pad_y
    x1, y1 = cx + tw / 2 + pad_x, cy + th / 2 + pad_y
    draw.rounded_rectangle((x0, y0, x1, y1), radius=radius, fill=box)
    draw.text((cx - tw / 2, cy - th / 2 - f.size * 0.08), text, font=f, fill=fill)
    return (x0, y0, x1, y1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--title", default="想知道更多？")
    ap.add_argument("--sub", default="完整資訊・合作洽談，歡迎聯絡我們")
    ap.add_argument("--url", required=True, help="CTA 網址（會印在卡上並做成 QR code）")
    ap.add_argument("--brand", default="")
    ap.add_argument("--bg", help="背景抽幀（會壓暗 + 模糊）")
    ap.add_argument("--dur", type=float, default=4.0)
    a = ap.parse_args()
    out = Path(a.out_dir); out.mkdir(parents=True, exist_ok=True)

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
        # 上下漸層
        g = Image.new("L", (1, H)); px = g.load()
        for y in range(H):
            px[0, y] = int(40 * (1 - abs(y - H * 0.45) / (H * 0.55)))
        bg = Image.composite(Image.new("RGB", (W, H), (30, 36, 60)), bg, g.resize((W, H)))
    canvas = bg.convert("RGBA")
    d = ImageDraw.Draw(canvas)

    # QR
    import qrcode
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=10, border=2)
    qr.add_data(a.url); qr.make(fit=True)
    qim = qr.make_image(fill_color="black", back_color="white").convert("RGB").resize((520, 520), Image.NEAREST)

    # 版面：標題（紅塊）約 26%、副標 36%、QR 44–71%、網址 76%、品牌 86%
    f_title = font("gothic-black", 92)
    rounded_text_box(d, canvas, (W / 2, H * 0.26), a.title, f_title, WHITE, RED, 44, 26, radius=14)
    f_sub = font("rounded", 44)
    tw = d.textlength(a.sub, font=f_sub)
    d.text(((W - tw) / 2, H * 0.335), a.sub, font=f_sub, fill=(235, 235, 235))
    # QR 白框
    qx, qy = (W - 520) // 2, int(H * 0.43)
    d.rounded_rectangle((qx - 24, qy - 24, qx + 544, qy + 544), radius=28, fill=WHITE)
    canvas.paste(qim, (qx, qy))
    # 網址（黃、Anton 太窄用圓黑重）
    f_url = font("rounded-heavy", 64)
    url_txt = a.url.replace("https://", "").replace("http://", "").rstrip("/")
    tw = d.textlength(url_txt, font=f_url)
    d.text(((W - tw) / 2 + 3, H * 0.745 + 4), url_txt, font=f_url, fill=(0, 0, 0, 160))
    d.text(((W - tw) / 2, H * 0.745), url_txt, font=f_url, fill=YELLOW)
    # 小提示
    f_hint = font("rounded", 34)
    hint = "掃 QR code 或直接搜尋網址"
    tw = d.textlength(hint, font=f_hint)
    d.text(((W - tw) / 2, H * 0.795), hint, font=f_hint, fill=(200, 200, 200))
    if a.brand:
        f_brand = font("rounded", 36)
        rounded_text_box(d, canvas, (W / 2, H * 0.875), a.brand, f_brand, WHITE, INK, 30, 16, radius=12)

    png = out / "cta.png"
    canvas.convert("RGB").save(png, quality=95)
    mp4 = out / "cta.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-t", f"{a.dur:.2f}", "-i", str(png),
                    "-f", "lavfi", "-t", f"{a.dur:.2f}", "-i", "anullsrc=r=48000:cl=stereo",
                    "-vf", f"scale={W}:{H},fps=30,format=yuv420p",
                    "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-crf", "18", "-preset", "medium",
                    "-c:a", "aac", "-shortest", "-movflags", "+faststart", str(mp4)], check=True)
    print(json.dumps({"png": str(png), "mp4": str(mp4), "dur": a.dur}, ensure_ascii=False))


if __name__ == "__main__":
    main()
