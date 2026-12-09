#!/usr/bin/env python3
"""
tools/review_events.py — 成片逐事件抽幀自檢（交付前一定要用眼睛看；機械 QA 全綠也可能字卡蓋臉）

依 plan.json 挑：開頭／標題出現／分段小標／放大句／朋友台詞／吐槽字卡／長字幕／結尾，再加 --times 指定秒數（例如 hook 每秒一張）
    /usr/bin/python3 tools/review_events.py work/v1/plan.json out/成片_v1.mp4 work/v1/review [--times 0.3,1.2,2.4,3.6] [--per-sheet 20]

逐張看：字卡有沒有蓋到臉 ▸ 底框有沒有兩行疊成一塊 ▸ 字有沒有超出畫面 ▸ 朋友台詞是不是淡藍 ▸ hook 的臉有沒有被標題擋住
       ▸ 取景有沒有切到頭 ▸ 簡體字／whisper 錯字（同音詞：香蕉/橡膠）
"""
from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
FF = str(ROOT / "kit" / "bin" / "ffmpeg")
FP = str(ROOT / "kit" / "bin" / "ffprobe")
FONT = ROOT / "kit" / "assets" / "fonts" / "GenSenRounded2TW-B.otf"


def picks_from_plan(plan: dict, total: float) -> list[tuple[float, str]]:
    picks = [(1.0, "開頭")]
    for c in plan.get("cards", []):
        mid = (c["start"] + c["end"]) / 2
        text = str(c.get("text", "")).replace("\n", "")
        kind = c["kind"]
        if kind == "hook-header":
            picks.append((c["start"] + 0.5, "標題" + (f" {c['label']}" if c.get("label") else "")))
        elif kind == "banner":
            picks.append((c["start"] + 0.5, f"小標 {text}"))
        elif kind == "footnote" and (str(c.get("color", "")).upper() == "#9ED8FF" or text.startswith("朋友")):
            picks.append((mid, f"朋友 {text[3:11] if text.startswith('朋友') else text[:8]}"))
        elif kind == "footnote":
            picks.append((mid, f"{'吐槽' if c.get('font') == 'marker' else '註腳'} {text[:8]}"))
        elif kind != "series":
            picks.append((mid, f"{kind} {text[:8]}"))
    for s in plan.get("subtitles", []):
        mid = (s["start"] + s["end"]) / 2
        if s.get("style") == "takeover":
            picks.append((mid, f"放大 {s['text']}"))
        elif s.get("sub") or len(s["text"]) >= 8:
            picks.append((mid, s["text"][:9]))
    picks.append((max(0.0, total - 0.4), "結尾"))
    return picks


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("plan")
    ap.add_argument("video")
    ap.add_argument("out_prefix")
    ap.add_argument("--times", default="")
    ap.add_argument("--per-sheet", type=int, default=20)
    a = ap.parse_args()
    plan = json.loads(Path(a.plan).read_text(encoding="utf-8"))
    total = float(subprocess.run([FP, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", a.video], capture_output=True, text=True).stdout.strip() or 0)
    picks = picks_from_plan(plan, total) + [(float(t), "指定") for t in a.times.split(",") if t.strip()]
    picks.sort()
    dedup = []
    for t, lab in picks:
        if 0 <= t < total and not (dedup and abs(dedup[-1][0] - t) < 0.15):
            dedup.append((t, lab))
    w, h = int(plan["output"]["width"]), int(plan["output"]["height"])
    tw, th = (270, 480) if h > w else (480, 270)
    font = ImageFont.truetype(str(FONT), 22)
    for n in range(0, len(dedup), a.per_sheet):
        chunk = dedup[n:n + a.per_sheet]
        rows = (len(chunk) + 4) // 5
        sheet = Image.new("RGB", (tw * 5, th * rows), (25, 25, 25))
        for i, (t, lab) in enumerate(chunk):
            r = subprocess.run([FF, "-v", "error", "-ss", f"{t:.3f}", "-i", a.video, "-frames:v", "1", "-vf", f"scale={tw}:{th}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                               capture_output=True, check=True)
            im = Image.fromarray(np.frombuffer(r.stdout, np.uint8).reshape(th, tw, 3))
            d = ImageDraw.Draw(im)
            d.rectangle([0, th - 30, tw, th], fill=(0, 0, 0))
            d.text((4, th - 28), f"{t:5.2f} {lab}", font=font, fill=(255, 230, 0))
            sheet.paste(im, ((i % 5) * tw, (i // 5) * th))
        out = f"{a.out_prefix}_{n // a.per_sheet}.jpg"
        sheet.save(out, quality=85)
        print(out, len(chunk))


if __name__ == "__main__":
    main()
