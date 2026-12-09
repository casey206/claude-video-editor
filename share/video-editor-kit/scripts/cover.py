#!/usr/bin/env python3
"""
scripts/cover.py — 吸引人的封面 / 縮圖產生器（PIL；用 doctor.py 印出的 $PY 執行）

拆解 壹加壹 / Kusdream / 阿滴 / HOOK / 百靈果 / 一盞 的縮圖後的共同公式：
  ① 主體大臉或主體物 + 表情/動作     ② 2 行以內的超大標題，粗圓黑/黑體，白字厚黑邊
  ③ 一個關鍵詞換色（黃 / 綠 / 紅）    ④ 1–2 個小註解框（白底黑字圓角：「他直接累癱了🤣」）
  ⑤ 底部暗漸層讓字浮出來             ⑥ 可選 emoji 貼紙（‼️💦😱）與副標小字

    $PY scripts/cover.py --video in.mp4 --at 12.5 --out cover.jpg --layout long \\
        --title "整天只吃|*日式料理*" --chip "顏行書請小心" --chip "他直接累癱了🤣" --emoji "‼️" --sub "ft. 滴爸"
    $PY scripts/cover.py --frame frame.png --out cover.jpg --layout short --theme pov-red \\
        --title "3000台幣|居然買到*這些*?"
    $PY scripts/cover.py --plan work/plan.json --at 12.5 --out cover.jpg --layout short --theme pov-red --title "…"
        （建議用 --plan：--at 填成片時間，自動換算回原始素材抽幀 → 封面不會疊到成片裡已經燒好的字幕 / 字卡）

    --layout long  = 1280x720（YouTube）；short = 1080x1920（Shorts/Reels 封面，標題放上 1/3）；square = 1080x1080
    --title        用 | 換行（最多 3 行）；*詞* 標成強調色（--accent，預設依 theme）
    --title-pos    top | bottom | center（long 預設 bottom、short 預設 top）
    --theme        styles.json 的 theme（決定字型與強調色）：podcast-clean pov-red vlog-pop bilingual-doc soft-box cinema-serif（給了 --plan 就預設用 plan 的 theme）
    --chip         小註解框，可重複（最多 3 個，左右交錯）；標題在上 → 放畫面下方（直式約 74% 高，避開嘴），標題在下 → 放上方
    --emoji        貼在標題旁的 emoji（Apple Color Emoji）
    --sub          副標小字（白字黑邊，標題下方）
    --face-x/--face-y  主體中心（0–1）：裁切時盡量保留（沒給就置中偏上）
    --zoom         放大主體倍率（1.0–1.6，預設 1.15：讓臉更大是縮圖鐵則）
"""
from __future__ import annotations
import argparse
import re
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _vek  # noqa: E402

STYLES = _vek.load_styles()
FONTS_DIR = _vek.FONTS_DIR
EMOJI_FONT = "/System/Library/Fonts/Apple Color Emoji.ttc"  # 非 macOS 沒有 → emoji 貼紙自動略過
FFMPEG = _vek.FFMPEG

LAYOUTS = {"long": (1280, 720), "short": (1080, 1920), "square": (1080, 1080)}

# 每個 theme 的封面設定：標題字型、強調色、描邊色、chip 風格
COVER_THEME = {
    "podcast-clean": dict(font="rounded-heavy", accent="#FFE600", fill="#FFFFFF", stroke="#000000", chip_bg="#FFFFFF", chip_fg="#111111"),
    "pov-red":       dict(font="gothic-black",  accent="#FFFFFF", fill="#FFFFFF", stroke=None, box="#D7262C", chip_bg="#FFFFFF", chip_fg="#D7262C", italic=True),
    "vlog-pop":      dict(font="rounded-heavy", accent="#FFE600", fill="#FFFFFF", stroke="#000000", chip_bg="#FFFFFF", chip_fg="#111111"),
    "bilingual-doc": dict(font="gothic-black",  accent="#FFE600", fill="#FFFFFF", stroke="#000000", chip_bg="#E62E2E", chip_fg="#FFFFFF"),
    "soft-box":      dict(font="rounded-heavy", accent="#39FF14", fill="#FFFFFF", stroke="#000000", chip_bg="#FFFFFF", chip_fg="#111111"),
    "cinema-serif":  dict(font="serif-black",   accent="#FFD23F", fill="#FFFFFF", stroke="#000000", chip_bg="#000000", chip_fg="#FFFFFF"),
}


def font_path(key: str) -> str:
    f = STYLES["fonts"].get(key) or STYLES["fonts"]["rounded-heavy"]
    p = FONTS_DIR / f["file"]
    if not p.exists():
        sys.exit(f"字型不存在：{p} —— 先跑 bash scripts/fetch_fonts.sh")
    return str(p)


def hex_rgb(h: str):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def grab_frame(video: str, at: float) -> Image.Image:
    tmp = Path(tempfile.mkdtemp()) / "frame.png"
    subprocess.run([FFMPEG, "-v", "error", "-y", "-ss", str(at), "-i", video, "-frames:v", "1", str(tmp)], check=True)
    return Image.open(tmp).convert("RGB")


def crop_to(im: Image.Image, W: int, H: int, fx: float, fy: float, zoom: float) -> Image.Image:
    """裁成目標比例，主體點 (fx,fy) 盡量落在畫面上 1/3 交點附近，並放大 zoom。"""
    sw, sh = im.size
    scale = max(W / sw, H / sh) * zoom
    nw, nh = int(sw * scale), int(sh * scale)
    im = im.resize((nw, nh), Image.LANCZOS)
    # 目標：主體落在 x=0.5, y=0.42（縮圖臉稍微偏上留下面給標題）
    cx, cy = fx * nw, fy * nh
    left = int(min(max(cx - W * 0.5, 0), nw - W))
    top = int(min(max(cy - H * 0.42, 0), nh - H))
    return im.crop((left, top, left + W, top + H))


def grade(im: Image.Image) -> Image.Image:
    """縮圖標準調色：飽和 +25%、對比 +12%、微銳利。"""
    im = ImageEnhance.Color(im).enhance(1.25)
    im = ImageEnhance.Contrast(im).enhance(1.12)
    im = im.filter(ImageFilter.UnsharpMask(radius=2, percent=60, threshold=3))
    return im


def gradient(im: Image.Image, where: str, strength: float = 0.75) -> Image.Image:
    W, H = im.size
    ov = Image.new("L", (1, H), 0)
    px = ov.load()
    for y in range(H):
        if where == "bottom":
            t = max(0.0, (y - H * 0.45) / (H * 0.55))
        elif where == "top":
            t = max(0.0, (H * 0.5 - y) / (H * 0.5))
        else:
            t = 0.0
        px[0, y] = int(255 * strength * (t ** 1.6))
    ov = ov.resize((W, H))
    black = Image.new("RGB", (W, H), (0, 0, 0))
    return Image.composite(black, im, ov)


def parse_title(title: str):
    """『整天只吃|*日式料理*』 → [[('整天只吃',False)], [('日式料理',True)]]"""
    lines = []
    for raw in title.split("|")[:3]:
        parts, buf, emph = [], "", False
        for ch in raw:
            if ch == "*":
                if buf:
                    parts.append((buf, emph)); buf = ""
                emph = not emph
            else:
                buf += ch
        if buf:
            parts.append((buf, emph))
        lines.append(parts)
    return lines


def draw_text_stroke(draw: ImageDraw.ImageDraw, xy, text, font, fill, stroke, stroke_w, shadow=True):
    x, y = xy
    if shadow:
        draw.text((x + stroke_w * 0.6, y + stroke_w * 0.9), text, font=font, fill=(0, 0, 0, 160))
    draw.text((x, y), text, font=font, fill=fill, stroke_width=int(stroke_w) if stroke else 0, stroke_fill=stroke)


def render_title(canvas: Image.Image, lines, theme: dict, layout: str, pos: str, accent: str, W: int, H: int, sub: str | None, emoji: str | None):
    draw = ImageDraw.Draw(canvas, "RGBA")
    n = len(lines)
    # 字級：長片封面 2 行約 H*0.19/行；3 行縮小；短片封面 H*0.085
    base = {"long": 0.20, "square": 0.16, "short": 0.105}[layout]
    if n == 3:
        base *= 0.78
    longest = max(sum(len(t) for t, _ in ln) for ln in lines)
    fs = int(H * base)
    fpath = font_path(theme["font"])
    # 讓最長行寬 ≤ 0.92W
    while fs > 20:
        f = ImageFont.truetype(fpath, fs)
        if f.getlength("國" * longest) <= W * 0.92:
            break
        fs -= 4
    font = ImageFont.truetype(fpath, fs)
    box = theme.get("box")
    line_h = int(fs * (1.42 if box else 1.12))  # 底框式每行要留框的間距
    total_h = line_h * n
    stroke_w = max(3, int(fs * 0.11))
    margin = int(H * 0.05)
    if pos == "bottom":
        y0 = H - margin - total_h - (int(fs * 0.55) if sub else 0)
    elif pos == "top":
        y0 = int(H * 0.13) if layout == "short" else margin + int(H * 0.02)  # 直式：IG 個人頁縮圖會裁成 3:4（上下各切約 12.5%）
    else:
        y0 = (H - total_h) // 2
    fill, stroke = hex_rgb(theme["fill"]), (hex_rgb(theme["stroke"]) if theme.get("stroke") else None)
    last_right = 0
    for i, parts in enumerate(lines):
        text_w = sum(font.getlength(t) for t, _ in parts)
        x = (W - text_w) // 2
        y = y0 + i * line_h
        if box:  # 一盞流：實色底框
            pad = int(fs * 0.28)
            draw.rounded_rectangle((x - pad, y - pad * 0.4, x + text_w + pad, y + fs + pad * 0.4), radius=int(fs * 0.08), fill=hex_rgb(box))
        for t, emph in parts:
            col = hex_rgb(accent) if emph else fill
            draw_text_stroke(draw, (x, y), t, font, col, stroke, stroke_w, shadow=not box)
            x += font.getlength(t)
        last_right = max(last_right, x)
    if emoji:
        em = emoji_image(emoji, int(fs * 1.1))
        if em is not None:
            ey = y0 - int(fs * 0.75) if pos == "bottom" else y0 + total_h - int(fs * 0.1)
            ex = min(int(last_right) + int(fs * 0.1), W - em.width - int(W * 0.03))
            canvas.alpha_composite(em, (ex, max(0, ey)))
        else:
            sys.stderr.write("[warn] emoji 畫不出來（Apple Color Emoji 不可用）\n")
    if sub:
        sf = ImageFont.truetype(font_path("rounded"), int(fs * 0.36))
        sw = sf.getlength(sub)
        sy = y0 + total_h + int(fs * 0.08)
        draw_text_stroke(draw, ((W - sw) // 2, sy), sub, sf, (255, 255, 255), (0, 0, 0), max(2, int(fs * 0.04)))


EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u200D\U0001F1E6-\U0001F1FF]+")


def emoji_image(text: str, size: int) -> Image.Image | None:
    """Apple Color Emoji 只有固定點陣尺寸（160 最穩）：先畫 160 再縮到 size。"""
    try:
        ef = ImageFont.truetype(EMOJI_FONT, 160)
    except Exception:
        return None
    n = max(1, len(EMOJI_RE.findall(text)))
    tmp = Image.new("RGBA", (200 * n + 40, 220), (0, 0, 0, 0))
    ImageDraw.Draw(tmp).text((10, 10), text, font=ef, embedded_color=True)
    bbox = tmp.getbbox()
    if not bbox:
        return None
    tmp = tmp.crop(bbox)
    h = size
    w = max(1, int(tmp.width * h / tmp.height))
    return tmp.resize((w, h), Image.LANCZOS)


def draw_mixed(draw: ImageDraw.ImageDraw, xy, text: str, font, fill, fs: int, canvas: Image.Image | None = None):
    """文字用指定字型、emoji 用 Apple Color Emoji（彩色）逐段畫。"""
    x, y = xy
    pos = 0
    for m in EMOJI_RE.finditer(text):
        if m.start() > pos:
            seg = text[pos:m.start()]
            draw.text((x, y), seg, font=font, fill=fill)
            x += font.getlength(seg)
        em = emoji_image(m.group(), int(fs * 1.05))
        if em is not None and canvas is not None:
            canvas.alpha_composite(em, (int(x), int(y) - int(fs * 0.02)))
            x += em.width + int(fs * 0.08)
        pos = m.end()
    if pos < len(text):
        draw.text((x, y), text[pos:], font=font, fill=fill)


def render_chips(canvas: Image.Image, chips, theme: dict, W: int, H: int, title_pos: str):
    if not chips:
        return
    draw = ImageDraw.Draw(canvas, "RGBA")
    fs = int(H * (0.045 if H > W else 0.052))
    font = ImageFont.truetype(font_path("rounded"), fs)
    bg, fg = hex_rgb(theme["chip_bg"]), hex_rgb(theme["chip_fg"])
    pad = int(fs * 0.45)
    # 位置：標題在下 → chip 放上方左右；標題在上 → chip 放下方左右
    y = int(H * 0.06) if title_pos != "top" else int(H * (0.74 if H > W else 0.60))
    for i, text in enumerate(chips[:3]):
        tw = font.getlength(EMOJI_RE.sub("", text)) + len(EMOJI_RE.findall(text)) * fs * 1.15
        bw, bh = int(tw + pad * 2), int(fs + pad * 1.2)
        x = int(W * 0.04) if i % 2 == 0 else int(W - bw - W * 0.04)
        yy = y + (i // 2) * (bh + int(H * 0.02))
        draw.rounded_rectangle((x, yy, x + bw, yy + bh), radius=int(bh * 0.28), fill=bg + (242,))
        draw_mixed(draw, (x + pad, yy + pad * 0.5), text, font, fg, fs, canvas)


IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".gif", ".bmp"}


def source_from_plan(plan_path: str, at: float) -> tuple[str, float]:
    """成片時間 → (原始素材路徑, 素材內秒數)。成片已燒字幕字卡，封面要從乾淨的素材抽。"""
    plan = json.loads(Path(plan_path).read_text(encoding="utf-8"))
    segs = plan["segments"]
    t = 0.0
    for k, s in enumerate(segs):
        spd = float(s.get("speed", 1) or 1)
        d = (float(s["out"]) - float(s["in"])) / spd
        if at < t + d or k == len(segs) - 1:
            p = Path(s["src"])
            p = p if p.is_absolute() else Path(plan_path).resolve().parent / p
            return str(p), float(s["in"]) + max(0.0, min(at - t, d - 0.04)) * spd
        t += d
    sys.exit("plan 裡沒有段落")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--video")
    src.add_argument("--frame")
    src.add_argument("--plan", help="EditPlan；--at 當成片時間，換算回原始素材抽幀（避免疊到燒好的字幕字卡）")
    ap.add_argument("--at", type=float, default=1.0)
    ap.add_argument("--out", required=True)
    ap.add_argument("--layout", choices=list(LAYOUTS), default="long")
    ap.add_argument("--title", required=True)
    ap.add_argument("--title-pos", choices=["top", "bottom", "center"])
    ap.add_argument("--theme", default=None)
    ap.add_argument("--accent")
    ap.add_argument("--chip", action="append", default=[])
    ap.add_argument("--emoji")
    ap.add_argument("--sub")
    ap.add_argument("--face-x", type=float, default=0.5)
    ap.add_argument("--face-y", type=float, default=0.42)
    ap.add_argument("--zoom", type=float, default=1.15)
    ap.add_argument("--no-grade", action="store_true")
    a = ap.parse_args()

    W, H = LAYOUTS[a.layout]
    theme_name = a.theme or (json.loads(Path(a.plan).read_text(encoding="utf-8")).get("theme") if a.plan else None) or "vlog-pop"
    theme = COVER_THEME.get(theme_name, COVER_THEME["vlog-pop"])
    accent = a.accent or theme["accent"]
    pos = a.title_pos or ("top" if a.layout == "short" else "bottom")

    if a.plan:
        path, t = source_from_plan(a.plan, a.at)
        im = Image.open(path).convert("RGB") if Path(path).suffix.lower() in IMAGE_EXT else grab_frame(path, t)
    else:
        im = grab_frame(a.video, a.at) if a.video else Image.open(a.frame).convert("RGB")
    im = crop_to(im, W, H, a.face_x, a.face_y, a.zoom)
    if not a.no_grade:
        im = grade(im)
    im = gradient(im, "bottom" if pos == "bottom" else ("top" if pos == "top" else "none"))
    canvas = im.convert("RGBA")
    render_chips(canvas, a.chip, theme, W, H, pos)
    render_title(canvas, parse_title(a.title), theme, a.layout, pos, accent, W, H, a.sub, a.emoji)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(out, quality=92)
    print(json.dumps({"out": str(out), "size": [W, H], "theme": theme_name, "title": a.title}, ensure_ascii=False))


if __name__ == "__main__":
    main()
