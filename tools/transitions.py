#!/usr/bin/env python3
"""
tools/transitions.py — 在 A-roll 的每個切點上做轉場（不改變片長、不動聲音，所以字幕／音效時間軸完全不受影響）

build_aroll 只會硬切（段與段之間 12ms 淡接）。使用者要「有轉場」時，在 build_aroll 之後、finish_video 之前插這一步：
轉場效果只借用切點前後幾幀、就地改寫那幾幀的畫面，總幀數與聲音原封不動 → plan.json 算出來的字幕、音效位置都還是對的。

    /usr/bin/python3 tools/transitions.py out/aroll_v1.mov --spec work/v1/transitions.json --out out/aroll_v1_tr.mov

transitions.json:
{
  "frames": 7,                                  # 預設一個轉場佔幾幀（前後各一半；切點前後各 ≥1 幀）
  "transitions": [
    {"cut": 1, "type": "whip-left", "frames": 7},    # cut N＝第 N 段與第 N+1 段之間
    {"cut": 3, "type": "zoom-punch"},
    {"cut": 5, "type": "flash", "strength": 0.7},
    {"cut": 7, "type": "glitch"},
    {"cut": 9, "type": "spin-left"},
    {"cut": 11, "type": "blur-dissolve"}
  ]
}
type：whip-left / whip-right / whip-up / whip-down（甩鏡，配 whoosh 音效最自然）、zoom-punch（推進＋模糊）、
      flash（白閃，短 4 幀就好；>0.85 會像頻閃）、glitch（RGB 分離＋橫條錯位）、spin-left / spin-right（旋轉甩）、
      blur-dissolve（模糊過場，場景大跳時用）
strength：0–1 倍率，預設 1.0。想收斂一點就給 0.6–0.8。

規則：效果只會吃到切點所屬的兩段自己的幀（不會跨到第三段）；段落太短時自動縮短視窗。
輸出與輸入同幀數、同色彩標記（bt709 tv range），聲音直接 copy。
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
FF = str(ROOT / "kit" / "bin" / "ffmpeg")
FP = str(ROOT / "kit" / "bin" / "ffprobe")

WHIP = {"whip-left": (-1, 0), "whip-right": (1, 0), "whip-up": (0, -1), "whip-down": (0, 1)}


def probe(path: str) -> dict:
    st = json.loads(subprocess.run([FP, "-v", "error", "-select_streams", "v:0", "-show_streams", "-count_frames",
                                    "-of", "json", path], capture_output=True, text=True).stdout)["streams"][0]
    num, den = (st.get("avg_frame_rate") or "30/1").split("/")
    return {"w": int(st["width"]), "h": int(st["height"]), "fps": float(num) / float(den or 1),
            "frames": int(st.get("nb_read_frames") or st.get("nb_frames") or 0)}


def shift_blur(img, dx, dy, blur):
    """先做方向性模糊再位移（邊緣用複製填滿；模糊之後看不出來）"""
    if blur >= 2:
        k = int(blur) | 1
        img = cv2.blur(img, (k, 1)) if abs(dx) >= abs(dy) else cv2.blur(img, (1, k))
    if dx or dy:
        M = np.float32([[1, 0, dx], [0, 1, dy]])
        img = cv2.warpAffine(img, M, (img.shape[1], img.shape[0]), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return img


def zoom(img, z):
    if z <= 1.0001:
        return img
    h, w = img.shape[:2]
    cw, ch = int(round(w / z)), int(round(h / z))
    x0, y0 = (w - cw) // 2, (h - ch) // 2
    return cv2.resize(img[y0:y0 + ch, x0:x0 + cw], (w, h), interpolation=cv2.INTER_LANCZOS4)


def apply_fx(img, kind, s, strength):
    """s：0→1，切點那兩幀 s=1；回傳改寫後的幀"""
    s = max(0.0, min(1.0, s)) * strength
    if s <= 0.001:
        return img
    h, w = img.shape[:2]
    if kind in WHIP:
        ux, uy = WHIP[kind]
        amp = 0.30 * (w if ux else h) * s
        return zoom(shift_blur(img, ux * amp, uy * amp, 0.10 * w * s), 1 + 0.05 * s)
    if kind == "zoom-punch":
        out = zoom(img, 1 + 0.36 * s)
        k = int(2 + 13 * s) | 1
        return cv2.GaussianBlur(out, (k, k), 0) if k > 2 else out
    if kind == "flash":
        a = (s ** 1.6) * 0.8
        return cv2.addWeighted(img, 1 - a, np.full_like(img, 255), a, 0)
    if kind == "glitch":
        out = img.copy()
        d = int(20 * s)
        if d:
            out[:, :, 2] = np.roll(img[:, :, 2], d, axis=1)       # R
            out[:, :, 0] = np.roll(img[:, :, 0], -d, axis=1)      # B
        rng = np.random.default_rng(int(s * 1000))
        for y0 in rng.integers(0, h - 60, size=4):
            bh = int(rng.integers(18, 56))
            out[y0:y0 + bh] = np.roll(out[y0:y0 + bh], int(rng.integers(-1, 2)) * int(36 * s), axis=1)
        return out
    if kind in ("spin-left", "spin-right"):
        ang = (15.0 * s) * (1 if kind == "spin-right" else -1)
        M = cv2.getRotationMatrix2D((w / 2, h / 2), ang, 1 + 0.14 * s)
        out = cv2.warpAffine(img, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        k = int(2 + 8 * s) | 1
        return cv2.GaussianBlur(out, (k, k), 0) if k > 2 else out
    if kind == "blur-dissolve":
        k = int(2 + 26 * s) | 1
        out = cv2.GaussianBlur(img, (k, k), 0)
        return cv2.convertScaleAbs(out, alpha=1 + 0.10 * s, beta=10 * s)
    raise SystemExit(f"不認得的轉場 type: {kind}")


def plan_windows(spec, tl, total):
    """→ {幀號: (type, s, strength)}；視窗夾在切點兩側各自的段落內，不會吃到第三段"""
    bounds = []
    acc = 0
    for e in tl:
        acc += int(e["frames"])
        bounds.append(acc)                       # bounds[i] = 第 i+1 段結束（也就是第 i+1 個切點的幀號）
    fx = {}
    used = []
    for tr in spec.get("transitions", []):
        n = int(tr["cut"])
        if not 1 <= n <= len(tl) - 1:
            raise SystemExit(f"cut {n} 超出範圍（共 {len(tl)} 段，切點 1–{len(tl) - 1}）")
        cut = bounds[n - 1]
        want = int(tr.get("frames", spec.get("frames", 7)))
        nb = na = max(1, want // 2)
        nb = min(nb, int(tl[n - 1]["frames"]) - 1)       # 不吃掉前一段的全部
        na = min(na, int(tl[n]["frames"]) - 1)
        nb, na = max(1, nb), max(1, na)
        kind, strength = tr["type"], float(tr.get("strength", 1.0))
        for d in range(1, nb + 1):                        # 出場側：越靠近切點越強
            i = cut - d
            if 0 <= i < total:
                fx[i] = (kind, 1 - (d - 1) / nb, strength)
        for d in range(1, na + 1):                        # 進場側
            i = cut + d - 1
            if 0 <= i < total:
                fx[i] = (kind, 1 - (d - 1) / na, strength)
        used.append((n, kind, cut, nb, na))
    return fx, used


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("aroll")
    ap.add_argument("--spec", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--timeline", help="預設 <aroll>.timeline.json")
    ap.add_argument("--crf", type=int, default=14)
    a = ap.parse_args()

    src = Path(a.aroll).resolve()
    tl_path = Path(a.timeline) if a.timeline else src.with_suffix(".timeline.json")
    tl = json.loads(tl_path.read_text(encoding="utf-8"))
    spec = json.loads(Path(a.spec).read_text(encoding="utf-8"))
    info = probe(str(src))
    W, H, FPS = info["w"], info["h"], info["fps"]
    total = info["frames"] or sum(int(e["frames"]) for e in tl)
    if total != sum(int(e["frames"]) for e in tl):
        print(f"  ~ 幀數對不上：影片 {total}、timeline {sum(int(e['frames']) for e in tl)}（以影片為準）")

    fx, used = plan_windows(spec, tl, total)
    for n, kind, cut, nb, na in used:
        print(f"  切點 {n:>2}（{cut / FPS:6.2f}s）{kind:<13} 前 {nb} 幀 / 後 {na} 幀")
    if not fx:
        raise SystemExit("spec 裡沒有任何 transitions")

    out = Path(a.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp.mov")
    rd = subprocess.Popen([FF, "-v", "error", "-i", str(src), "-f", "rawvideo",
                           "-vf", "scale=in_color_matrix=bt709:in_range=tv,format=bgr24", "-pix_fmt", "bgr24", "-"],
                          stdout=subprocess.PIPE)
    wr = subprocess.Popen([FF, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", f"{FPS}",
                           "-i", "-", "-i", str(src), "-map", "0:v:0", "-map", "1:a:0",
                           "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
                           "-c:v", "libx264", "-preset", "medium", "-crf", str(a.crf), "-profile:v", "high",
                           "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv",
                           "-c:a", "copy", str(tmp)], stdin=subprocess.PIPE)
    nbytes = W * H * 3
    i = 0
    try:
        while True:
            buf = rd.stdout.read(nbytes)
            if len(buf) < nbytes:
                break
            if i in fx:
                kind, s, strength = fx[i]
                img = np.frombuffer(buf, np.uint8).reshape(H, W, 3)
                wr.stdin.write(apply_fx(img, kind, s, strength).tobytes())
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
    print(json.dumps({"out": str(out), "frames_in": total, "frames_out": chk["frames"], "processed": len(fx),
                      "transitions": len(used)}, ensure_ascii=False))
    if chk["frames"] != total:
        sys.exit(f"幀數變了（{total} → {chk['frames']}），字幕會對不上")


if __name__ == "__main__":
    main()
