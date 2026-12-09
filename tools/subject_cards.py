#!/usr/bin/env python3
"""
tools/subject_cards.py — 去人像字卡：字寫在人「後面」（人像去背後再疊回最上層）

IG／TikTok 穿搭片常見的那種大字卡：字看起來夾在背景和人中間，人走過去會把字遮住。
做法是逐幀用 u2net 取人像遮罩 → 把字畫在原幀上 → 再用遮罩把人貼回最上層。
和 tools/transitions.py 一樣只改指定區間的那幾幀，**總幀數與聲音完全不動**，字幕／音效時間軸不受影響。

    /usr/bin/python3 tools/subject_cards.py out/aroll_v6.mov --spec work/v6/subject_cards.json --out out/aroll_v6_sc.mov

spec：
{
  "cards": [
    {"tl_start": 3.0, "tl_end": 4.0, "text": "ASICS",
     "font": "gothic-black", "size": 0.17, "y": 0.40, "x": 0.5,
     "color": "#FFFFFF", "stroke": "#111111", "stroke_w": 0.055, "opacity": 1.0,
     "tracking": 0.06, "animation": "rise|pop|fade|none", "rotate": 0}
  ]
}
  size／stroke_w：畫布高的比例；y／x：字的中心（0–1）；tracking：字距（字高的比例）
  animation：rise＝從下方 0.035H 升上來＋淡入（預設）

遮罩：u2net（~/.u2net/u2net.onnx，rembg）。為了穩定與速度，先縮到 512 寬算遮罩再放大、邊緣羽化 9px；
人像比例 <1% 的幀視為沒抓到人，那一幀就只畫字（不去背），避免整張字被莫名其妙的遮罩吃掉。
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
FF = str(ROOT / "kit" / "bin" / "ffmpeg")
FP = str(ROOT / "kit" / "bin" / "ffprobe")
FONTS = ROOT / "kit" / "assets" / "fonts"
FONT_FILES = {"gothic-black": "NotoSansCJKtc-Black.otf", "gothic-bold": "NotoSansCJKtc-Bold.otf",
              "rounded": "GenSenRounded2TW-B.otf", "rounded-heavy": "GenSenRounded2TW-H.otf",
              "number": "Anton-Regular.ttf", "number-alt": "BebasNeue-Regular.ttf",
              "marker": "LXGWMarkerGothic-Regular.ttf", "kai": "LXGWWenKaiTC-Medium.ttf"}


def probe(path: str) -> dict:
    st = json.loads(subprocess.run([FP, "-v", "error", "-select_streams", "v:0", "-show_streams", "-count_frames",
                                    "-of", "json", path], capture_output=True, text=True).stdout)["streams"][0]
    num, den = (st.get("avg_frame_rate") or "30/1").split("/")
    return {"w": int(st["width"]), "h": int(st["height"]), "fps": float(num) / float(den or 1),
            "frames": int(st.get("nb_read_frames") or st.get("nb_frames") or 0)}


def hex2bgr(s: str) -> tuple[int, int, int]:
    s = s.lstrip("#")
    return (int(s[4:6], 16), int(s[2:4], 16), int(s[0:2], 16))


def render_text(card: dict, W: int, H: int) -> tuple[np.ndarray, np.ndarray]:
    """→ (BGR 字圖, 0–1 alpha)；字距自己排，PIL 沒有 tracking"""
    fp = FONTS / FONT_FILES.get(card.get("font", "gothic-black"), "NotoSansCJKtc-Black.otf")
    px = max(8, int(float(card.get("size", 0.16)) * H))
    font = ImageFont.truetype(str(fp), px)
    text = str(card["text"])
    track = int(float(card.get("tracking", 0.0)) * px)
    widths = [font.getbbox(ch)[2] - font.getbbox(ch)[0] if ch.strip() else px // 3 for ch in text]
    advs = [font.getlength(ch) for ch in text]
    total = int(sum(advs) + track * (len(text) - 1))
    asc, desc = font.getmetrics()
    pad = int(px * 0.6)
    layer = Image.new("L", (total + pad * 2, asc + desc + pad * 2), 0)
    d = ImageDraw.Draw(layer)
    x = pad
    for ch, adv in zip(text, advs):
        d.text((x, pad), ch, font=font, fill=255)
        x += adv + track
    a = np.array(layer, np.float32) / 255.0
    sw = int(float(card.get("stroke_w", 0.05)) * px)
    if sw > 0:                                             # 外框：把字形膨脹當描邊
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (sw * 2 + 1, sw * 2 + 1))
        outline = cv2.dilate(a, k)
    else:
        outline = a
    rot = float(card.get("rotate", 0) or 0)
    if rot:
        h0, w0 = a.shape
        M = cv2.getRotationMatrix2D((w0 / 2, h0 / 2), rot, 1.0)
        a = cv2.warpAffine(a, M, (w0, h0))
        outline = cv2.warpAffine(outline, M, (w0, h0))
    # 貼到畫布
    canvas_a = np.zeros((H, W), np.float32)
    canvas_o = np.zeros((H, W), np.float32)
    h0, w0 = a.shape
    cx, cy = int(float(card.get("x", 0.5)) * W), int(float(card.get("y", 0.42)) * H)
    x0, y0 = cx - w0 // 2, cy - h0 // 2
    sx0, sy0 = max(0, -x0), max(0, -y0)
    x0, y0 = max(0, x0), max(0, y0)
    w1, h1 = min(w0 - sx0, W - x0), min(h0 - sy0, H - y0)
    if w1 <= 0 or h1 <= 0:
        return np.zeros((H, W, 3), np.uint8), canvas_a
    canvas_a[y0:y0 + h1, x0:x0 + w1] = a[sy0:sy0 + h1, sx0:sx0 + w1]
    canvas_o[y0:y0 + h1, x0:x0 + w1] = outline[sy0:sy0 + h1, sx0:sx0 + w1]
    img = np.zeros((H, W, 3), np.float32)
    img[:] = hex2bgr(card.get("stroke", "#111111"))
    fill = np.zeros((H, W, 3), np.float32)
    fill[:] = hex2bgr(card.get("color", "#FFFFFF"))
    img = img * (1 - canvas_a[..., None]) + fill * canvas_a[..., None]
    return img.astype(np.uint8), canvas_o


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video")
    ap.add_argument("--spec", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--crf", type=int, default=14)
    ap.add_argument("--seg-width", type=int, default=512, help="算人像遮罩時先縮到這個寬度")
    a = ap.parse_args()

    spec = json.loads(Path(a.spec).read_text(encoding="utf-8"))
    cards = spec.get("cards", [])
    if not cards:
        sys.exit("spec 裡沒有 cards")
    info = probe(a.video)
    W, H, FPS = info["w"], info["h"], info["fps"]
    total = info["frames"]

    plan: dict[int, list[tuple[dict, float]]] = {}
    for c in cards:
        f0, f1 = int(round(float(c["tl_start"]) * FPS)), int(round(float(c["tl_end"]) * FPS))
        for i in range(max(0, f0), min(total, f1)):
            plan.setdefault(i, []).append((c, (i - f0) / max(1, f1 - f0 - 1)))
    pre = {id(c): render_text(c, W, H) for c in cards}
    for c in cards:
        print(f"  {c['tl_start']:6.2f}-{c['tl_end']:6.2f}s  「{c['text']}」 {c.get('font','gothic-black')} "
              f"size {c.get('size',0.16)} y {c.get('y',0.42)}")
    print(f"  共 {len(plan)} 幀要去背合成", flush=True)

    from rembg import new_session, remove                                  # 模型在 ~/.u2net
    sess = new_session("u2net")

    out = Path(a.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp.mov")
    rd = subprocess.Popen([FF, "-v", "error", "-i", a.video, "-f", "rawvideo",
                           "-vf", "scale=in_color_matrix=bt709:in_range=tv,format=bgr24", "-pix_fmt", "bgr24", "-"],
                          stdout=subprocess.PIPE)
    wr = subprocess.Popen([FF, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", f"{FPS}",
                           "-i", "-", "-i", a.video, "-map", "0:v:0", "-map", "1:a:0",
                           "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
                           "-c:v", "libx264", "-preset", "medium", "-crf", str(a.crf), "-profile:v", "high",
                           "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv",
                           "-c:a", "copy", str(tmp)], stdin=subprocess.PIPE)
    nb = W * H * 3
    i = 0
    sw = a.seg_width
    sh = int(round(H * sw / W))
    try:
        while True:
            buf = rd.stdout.read(nb)
            if len(buf) < nb:
                break
            if i in plan:
                img = np.frombuffer(buf, np.uint8).reshape(H, W, 3).copy()
                small = cv2.cvtColor(cv2.resize(img, (sw, sh), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
                m = np.array(remove(Image.fromarray(small), session=sess, only_mask=True), np.float32) / 255.0
                if m.mean() < 0.01:                       # 沒抓到人 → 這一幀就不去背，字直接畫上去
                    m = np.zeros((H, W), np.float32)
                else:
                    m = cv2.GaussianBlur(cv2.resize(m, (W, H), interpolation=cv2.INTER_LINEAR), (9, 9), 0)
                base = img.astype(np.float32)
                for c, p in plan[i]:
                    timg, talpha = pre[id(c)]
                    anim = c.get("animation", "rise")
                    fade = min(1.0, p / 0.18) * min(1.0, (1 - p) / 0.12 + 0.35)
                    al = talpha * min(1.0, fade) * float(c.get("opacity", 1.0))
                    layer = timg.astype(np.float32)
                    if anim == "rise":
                        dy = int((1 - min(1.0, p / 0.25)) * 0.035 * H)
                        if dy:
                            M = np.float32([[1, 0, 0], [0, 1, dy]])
                            layer = cv2.warpAffine(layer, M, (W, H))
                            al = cv2.warpAffine(al, M, (W, H))
                    elif anim == "pop":                     # 從 72% 彈到 100%，前 22% 的時間內完成
                        k = 0.72 + 0.28 * min(1.0, p / 0.22) ** 0.6
                        if k < 0.999:
                            cx, cy = float(c.get("x", 0.5)) * W, float(c.get("y", 0.42)) * H
                            M = np.float32([[k, 0, cx * (1 - k)], [0, k, cy * (1 - k)]])
                            layer = cv2.warpAffine(layer, M, (W, H))
                            al = cv2.warpAffine(al, M, (W, H))
                    base = base * (1 - al[..., None]) + layer * al[..., None]
                comp = base * (1 - m[..., None]) + img.astype(np.float32) * m[..., None]   # 人貼回最上層
                wr.stdin.write(np.clip(comp, 0, 255).astype(np.uint8).tobytes())
            else:
                wr.stdin.write(buf)
            i += 1
    finally:
        wr.stdin.close()
        rd.stdout.close()
        rd.wait()
        wr.wait()
    if wr.returncode or not tmp.exists():
        sys.exit("編碼失敗")
    tmp.replace(out)
    chk = probe(str(out))
    print(json.dumps({"out": str(out), "frames_in": total, "frames_out": chk["frames"], "composited": len(plan)},
                     ensure_ascii=False))
    if chk["frames"] != total:
        sys.exit(f"幀數變了（{total} → {chk['frames']}）")


if __name__ == "__main__":
    main()
