#!/usr/bin/env python3
"""
tools/track_subject.py — 主體位置追蹤（每 0.2s 一筆）：make_edit 的 frame: "face" / "box" / "feet" 靠它把人放到畫面正中

  臉：OpenCV Haar 正臉＋左右側臉，取最大的那張（坐著口播、近景）
  身體框：跟 25 幀中位數背景相減 → 最大前景塊（固定機位、走動／全身入鏡）

    /usr/bin/python3 tools/track_subject.py 01_素材/IMG_3861.mov 01_素材/IMG_3862.mov --out work/track.json [--fps 5]

輸出（已存在就合併更新）：{檔名主幹: [[t, 臉cx, 臉cy, 臉寬, 框x0, 框y0, 框x1, 框y1], ...]}（0–1 正規化；沒偵測到＝null）
注意：低機位拍全身時，臉常在畫面很上面（y≈0.17）→ 放大取景時臉會被頂部常駐標題擋住：
      用 make_edit 的 header.start_seg 讓標題晚點出現，或把該段 cy 往上調（build_aroll 會自動擋掉會露黑邊的值）。
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_aroll import FF, probe_display  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("media", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--fps", type=float, default=5.0)
    a = ap.parse_args()
    front = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    prof = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_profileface.xml")
    out_p = Path(a.out)
    result = json.loads(out_p.read_text(encoding="utf-8")) if out_p.exists() else {}
    for media in a.media:
        pr = probe_display(media)
        sc = 960 / max(pr["w"], pr["h"])
        fw, fh = int(pr["w"] * sc) // 2 * 2, int(pr["h"] * sc) // 2 * 2
        mins = max(16, int(22 * fw / 540))
        bgs = []
        for i in range(25):
            t = pr["duration"] * (i + 0.5) / 25
            r = subprocess.run([FF, "-v", "error", "-ss", f"{t:.2f}", "-i", media, "-frames:v", "1", "-vf", f"scale={fw}:{fh}", "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True)
            if len(r.stdout) == fw * fh:
                bgs.append(np.frombuffer(r.stdout, np.uint8).reshape(fh, fw))
        bg = cv2.GaussianBlur(np.median(np.stack(bgs), 0).astype(np.uint8), (7, 7), 0) if bgs else None
        p = subprocess.Popen([FF, "-v", "error", "-i", media, "-vf", f"fps={a.fps},scale={fw}:{fh}", "-f", "rawvideo", "-pix_fmt", "gray", "-"], stdout=subprocess.PIPE)
        rows, i = [], 0
        while True:
            buf = p.stdout.read(fw * fh)
            if len(buf) < fw * fh:
                break
            g = np.frombuffer(buf, np.uint8).reshape(fh, fw)
            t = round(i / a.fps, 2)
            i += 1
            faces = list(front.detectMultiScale(g, 1.1, 5, minSize=(mins, mins)))
            if not faces:
                faces = list(prof.detectMultiScale(g, 1.1, 5, minSize=(mins, mins)))
                faces += [(fw - x - w, y, w, h) for x, y, w, h in prof.detectMultiScale(cv2.flip(g, 1), 1.1, 5, minSize=(mins, mins))]
            row = [t, None, None, None, None, None, None, None]
            if faces:
                x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
                row[1:4] = [round((x + w / 2) / fw, 4), round((y + h / 2) / fh, 4), round(w / fw, 4)]
            if bg is not None:
                m = (cv2.absdiff(cv2.GaussianBlur(g, (7, 7), 0), bg) > 28).astype(np.uint8) * 255
                m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
                m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((21, 21), np.uint8))
                cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                if cs:
                    c = max(cs, key=cv2.contourArea)
                    if cv2.contourArea(c) > 0.01 * fw * fh:
                        x, y, w, h = cv2.boundingRect(c)
                        row[4:8] = [round(x / fw, 4), round(y / fh, 4), round((x + w) / fw, 4), round((y + h) / fh, 4)]
            rows.append(row)
        p.wait()
        result[Path(media).stem] = rows
        print(f"{Path(media).name}: {len(rows)} 筆，臉 {sum(1 for r in rows if r[1] is not None)}，身體框 {sum(1 for r in rows if r[4] is not None)}", flush=True)
    out_p.write_text(json.dumps(result), encoding="utf-8")
    print("→", out_p)


if __name__ == "__main__":
    main()
