#!/usr/bin/env python3
"""
tools/level_measure.py — 量「畫面歪幾度」＋驗證（口播／開箱素材必跑；使用者看得出 1–2° 的歪）

原理：固定機位的素材，人會動、房間不會動 → 25 幀時間中位數影像上找門框／櫃子／桌腳的直線。
  垂直線的傾斜 = roll + k·(x − 畫面中心)（低機位俯/仰拍會讓垂直線往下/往上收，這個「梯形」是 x 的線性函數）
  → 加權 Huber 迴歸：截距 = roll、斜率 k（度/px）＝梯形量。橫線容易被偏航(yaw)帶歪，只當參考。
  注意：遮掉人物與地毯（地毯常本來就沒擺正）；椅背有後傾角、不是可靠垂直線；條紋衣服會干擾。

    # 1) 找線＋初估（遮罩用 0–1 比例 x0,y0,x1,y1；多個用 ;）→ 會印建議值與候選角度對照圖
    /usr/bin/python3 tools/level_measure.py lines 01_素材/IMG_3863.mov --mask "0.16,0.2,0.65,0.84;0,0.81,1,1" --out-dir work/tilt
    # 2) 掃描確認：只看靜態區域（左邊櫃子門框、右邊桌腳），掃 roll 與梯形倍率，看左右兩區「平均傾斜＝0」的 roll 是否一致
    /usr/bin/python3 tools/level_measure.py scan 01_素材/IMG_3863.mov --k 0.0055 --regions "左:0,0.2,0.28,0.47;右:0.52,0.45,0.48,0.22" --out-dir work/tilt
    # 3) 1:1 局部對照圖（梯形全校正後剩下的共同傾斜＝roll 誤差），用眼睛最後確認
    /usr/bin/python3 tools/level_measure.py verify 01_素材/IMG_3863.mov 14 0,0.6,1.2,1.8,2.4 --k 0.0055 --regions "0,0.22,0.22,0.4;0.52,0.46,0.48,0.19" --out-dir work/tilt

結果寫進 work/clips.json：{"clips": {"IMG_3863": {"roll": 1.9, "k": 0.00715, "ks": 0.6}}}（ks＝梯形校正比例；0.6 自然、1.0 會變形）
roll 正＝畫面內容看起來順時針歪。2026-09-13 實測：站著口播 +1.9°（k×1.3 時左右兩區一致），坐著開箱 +0.4°，走路試穿 -0.2°。
"""
from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_aroll import FF, base_matrix, full_matrix, probe_display, safe_framing  # noqa: E402


def grab(media: str, t: float, pr: dict) -> np.ndarray:
    rng = "full" if pr["full_range"] else "tv"
    r = subprocess.run([FF, "-v", "error", "-ss", f"{t:.3f}", "-i", media, "-frames:v", "1", "-vf", f"scale=in_color_matrix=bt709:in_range={rng},format=bgr24",
                        "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True, check=True)
    return np.frombuffer(r.stdout, np.uint8).reshape(pr["h"], pr["w"], 3).copy()


def median_image(media: str, pr: dict, n: int, out_dir: Path) -> np.ndarray:
    cache = out_dir / f"median_{Path(media).stem}.jpg"
    if cache.exists():
        img = cv2.imread(str(cache))
        if img is not None and img.shape[:2] == (pr["h"], pr["w"]):
            return img
    frames = [grab(media, pr["duration"] * (i + 0.5) / n, pr) for i in range(n)]
    med = np.median(np.stack(frames), 0).astype(np.uint8)
    cv2.imwrite(str(cache), med, [cv2.IMWRITE_JPEG_QUALITY, 92])
    return med


def boxes(spec: str | None, W: int, H: int) -> list[tuple[int, int, int, int]]:
    out = []
    for part in (spec or "").split(";"):
        if not part.strip():
            continue
        v = [float(x) for x in part.split(",")]
        if max(v) <= 1.0:
            v = [v[0] * W, v[1] * H, v[2] * W, v[3] * H]
        out.append(tuple(int(round(x)) for x in v))
    return out


def huber(xs, ys, ws, delta=0.5):
    xs, ys, ws = (np.asarray(v, float) for v in (xs, ys, ws))
    A = np.stack([np.ones_like(xs), xs], 1)
    w = ws.copy()
    b = np.zeros(2)
    for _ in range(40):
        sw = np.sqrt(w)
        b = np.linalg.lstsq(A * sw[:, None], ys * sw, rcond=None)[0]
        w = ws * np.minimum(1, delta / np.maximum(np.abs(ys - A @ b), 1e-6))
    return float(b[0]), float(b[1])


def segments(gray: np.ndarray, min_len: float):
    s = cv2.createLineSegmentDetector(cv2.LSD_REFINE_STD).detect(gray)[0]
    return [] if s is None else [tuple(map(float, v)) for v in s[:, 0] if math.hypot(v[2] - v[0], v[3] - v[1]) >= min_len]


def cmd_lines(a):
    pr = probe_display(a.media)
    W, H = pr["w"], pr["h"]
    out_dir = Path(a.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    med = median_image(a.media, pr, a.n, out_dir)
    mask = np.zeros((H, W), np.uint8)
    for x0, y0, x1, y1 in boxes(a.mask, W, H):
        mask[y0:y1, x0:x1] = 1
    V, Hz = [], []
    for x1, y1, x2, y2 in segments(cv2.cvtColor(med, cv2.COLOR_BGR2GRAY), 0.1 * min(W, H)):
        mx, my = (x1 + x2) / 2, (y1 + y2) / 2
        if mask[int(min(H - 1, my)), int(min(W - 1, mx))]:
            continue
        L = math.hypot(x2 - x1, y2 - y1)
        if abs(y2 - y1) > abs(x2 - x1):
            if y2 < y1:
                x1, y1, x2, y2 = x2, y2, x1, y1
            lean = math.degrees(math.atan2(x2 - x1, y2 - y1))
            if abs(lean) <= 10:
                V.append(dict(x=mx, y=my, L=L, roll=-lean, seg=(x1, y1, x2, y2)))
        else:
            if x2 < x1:
                x1, y1, x2, y2 = x2, y2, x1, y1
            sl = math.degrees(math.atan2(y2 - y1, x2 - x1))
            if abs(sl) <= 10:
                Hz.append(dict(x=mx, y=my, L=L, roll=sl, seg=(x1, y1, x2, y2)))
    rv = huber([d["x"] - W / 2 for d in V], [d["roll"] for d in V], [d["L"] for d in V]) if len(V) >= 3 else None
    rh = huber([d["y"] - H / 2 for d in Hz], [d["roll"] for d in Hz], [d["L"] for d in Hz]) if len(Hz) >= 3 else None
    print(f"垂直線 {len(V)} 條：" + " ".join(f"(x{d['x'] / W:.2f},L{int(d['L'])},{d['roll']:+.2f})" for d in sorted(V, key=lambda d: d['x'])[:30]))
    print(f"水平線 {len(Hz)} 條：" + " ".join(f"(y{d['y'] / H:.2f},L{int(d['L'])},{d['roll']:+.2f})" for d in sorted(Hz, key=lambda d: d['y'])[:20]))
    if rv:
        print(f"垂直線迴歸：roll {rv[0]:+.2f}°、梯形 k {rv[1]:.5f} 度/px（{rv[1] * 100:+.3f} 度/100px）")
    if rh:
        print(f"水平線迴歸：roll {rh[0]:+.2f}°（易受偏航影響，只當參考）")
    roll = rv[0] if rv and len(V) >= 4 else (rh[0] if rh else 0.0)
    k = rv[1] if rv else 0.0
    sugg = {"roll": round(roll, 2), "k": round(k, 5), "ks": 0.6}
    # 可信度：直線太少、只集中在單側（roll 和梯形分不開）、線條彼此不一致（椅背／條紋衣服）時，初估常常差好幾度
    warns = []
    if len(V) < 8:
        warns.append(f"直線只有 {len(V)} 條（遮罩可能蓋太多）")
    left, right = sum(1 for d in V if d["x"] < 0.4 * W), sum(1 for d in V if d["x"] > 0.6 * W)
    if left < 2 or right < 2:
        warns.append(f"直線集中在單側（左 {left}／右 {right}）→ roll 跟梯形分不開")
    if rv and V:
        resid = float(np.median([abs(d["roll"] - (rv[0] + rv[1] * (d["x"] - W / 2))) for d in V]))
        if resid > 0.8:
            warns.append(f"線條彼此不一致（中位殘差 {resid:.2f}°，可能含椅背、衣服條紋、地毯）")
    sugg["confidence"] = "low" if warns else "ok"
    for w in warns:
        print(f"⚠ {w}")
    dbg = med.copy()
    dbg[mask > 0] = (dbg[mask > 0] * 0.35).astype(np.uint8)
    for d in V:
        cv2.line(dbg, tuple(map(int, d["seg"][:2])), tuple(map(int, d["seg"][2:])), (0, 0, 255), 3)
    for d in Hz:
        cv2.line(dbg, tuple(map(int, d["seg"][:2])), tuple(map(int, d["seg"][2:])), (255, 128, 0), 3)
    cv2.imwrite(str(out_dir / f"lines_{Path(a.media).stem}.jpg"), cv2.resize(dbg, (W // 2, H // 2)), [cv2.IMWRITE_JPEG_QUALITY, 85])
    tiles = []
    for r in sorted({-1.0, 0.0, 1.0, 2.0, 3.0, round(roll, 1)}):
        B = base_matrix(r, 0.0, 0.0, W, H)
        z, cx, cy = safe_framing(B, 1.0, 0.5, 0.5, W, H, W, H)
        im = cv2.warpPerspective(med, full_matrix(B, z, cx, cy, W, H, W, H), (W, H), flags=cv2.INTER_CUBIC)
        im = im[int(H * 0.16):int(H * 0.78), int(W * 0.13):int(W * 0.87)].copy()
        step = max(20, im.shape[1] // 16)
        for gx in range(0, im.shape[1], step):
            cv2.line(im, (gx, 0), (gx, im.shape[0]), (0, 255, 0), 1)
        for gy in range(0, im.shape[0], step):
            cv2.line(im, (0, gy), (im.shape[1], gy), (0, 255, 0), 1)
        im = cv2.resize(im, (400, int(400 * im.shape[0] / im.shape[1])))
        cv2.rectangle(im, (0, 0), (140, 34), (0, 0, 0), -1)
        cv2.putText(im, f"{r:+.1f} deg", (6, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 255), 2)
        tiles.append(im)
    cv2.imwrite(str(out_dir / f"cands_{Path(a.media).stem}.jpg"), np.concatenate(tiles, 1), [cv2.IMWRITE_JPEG_QUALITY, 88])
    (out_dir / f"level_{Path(a.media).stem}.json").write_text(json.dumps({"suggest": sugg, "vertical_fit": rv, "horizontal_fit": rh, "n_vertical": len(V), "n_horizontal": len(Hz)}, ensure_ascii=False, indent=1))
    if warns:
        print(f"→ 初估可信度低：{json.dumps(sugg)}｜不要直接用。左右各選一個門框／櫃子／桌腳區域跑 scan，再用 verify 看 1:1 對照圖決定")
    else:
        print(f"→ 初估（再用 scan / verify 確認）：{json.dumps(sugg)}")


def region_leans(img: np.ndarray, reg, min_len: float):
    x, y, w, h = reg
    s = segments(cv2.cvtColor(img[y:y + h, x:x + w], cv2.COLOR_BGR2GRAY), min_len)
    out = []
    for x1, y1, x2, y2 in s:
        if abs(y2 - y1) < abs(x2 - x1):
            continue
        if y2 < y1:
            x1, y1, x2, y2 = x2, y2, x1, y1
        lean = math.degrees(math.atan2(x2 - x1, y2 - y1))
        if abs(lean) <= 6:
            out.append((lean, math.hypot(x2 - x1, y2 - y1)))
    return float(np.average([v for v, _ in out], weights=[L for _, L in out])) if out else None


def parse_regions(spec: str, W: int, H: int):
    regs = []
    for i, part in enumerate(spec.split(";")):
        name, _, vals = part.rpartition(":") if ":" in part else (f"區{i + 1}", "", part)
        v = [float(x) for x in vals.split(",")]
        if max(v) <= 1.0:
            v = [v[0] * W, v[1] * H, v[2] * W, v[3] * H]
        regs.append((name or f"區{i + 1}", tuple(int(round(x)) for x in v)))
    return regs


def cmd_scan(a):
    pr = probe_display(a.media)
    W, H = pr["w"], pr["h"]
    out_dir = Path(a.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    med = median_image(a.media, pr, a.n, out_dir)
    regs = parse_regions(a.regions, W, H)
    r0, r1, rs = (float(v) for v in a.rolls.split(":"))
    grid = np.arange(r0, r1 + 1e-6, rs)
    best = None
    for km in (float(v) for v in a.kmul.split(",")):
        rows = []
        for r in grid:
            B = base_matrix(float(r), a.k * km, 1.0, W, H)
            z, cx, cy = safe_framing(B, 1.0, 0.5, 0.5, W, H, W, H)
            img = cv2.warpPerspective(med, full_matrix(B, z, cx, cy, W, H, W, H), (W, H), flags=cv2.INTER_CUBIC)
            rows.append((float(r), [region_leans(img, reg, 0.11 * min(W, H)) for _, reg in regs]))
        zeros = []
        for ri in range(len(regs)):
            pts = [(r, m[ri]) for r, m in rows if m[ri] is not None]
            zc = None
            for (ra, va), (rb, vb) in zip(pts, pts[1:]):
                if va == 0 or va * vb < 0:
                    zc = ra if va == vb else ra + (rb - ra) * (va / (va - vb))
                    break
            zeros.append(zc)
        found = [z for z in zeros if z is not None]
        spread = (max(found) - min(found)) if len(found) >= 2 else 99.0
        print(f"k×{km}: " + "  ".join(f"{regs[i][0]} 零傾斜 roll {z:+.2f}" if z is not None else f"{regs[i][0]} --" for i, z in enumerate(zeros)) + f"   （左右差 {spread:.2f}°）")
        if found and (best is None or spread < best[0]):
            best = (spread, km, float(np.mean(found)))
        if abs(km - 1.0) < 1e-6:
            for r, m in rows[::2]:
                print(f"    roll {r:+.1f}: " + "  ".join(f"{regs[i][0]} {v:+.2f}°" if v is not None else f"{regs[i][0]} --" for i, v in enumerate(m)))
    if best:
        print(f"→ 建議：{json.dumps({'roll': round(best[2], 2), 'k': round(a.k * best[1], 5), 'ks': 0.6})}（k×{best[1]} 時各區最一致，差 {best[0]:.2f}°）")


def cmd_verify(a):
    pr = probe_display(a.media)
    W, H = pr["w"], pr["h"]
    out_dir = Path(a.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    fr = grab(a.media, a.t, pr)
    regs = [reg for _, reg in parse_regions(a.regions, W, H)]
    cols = []
    for r in (float(v) for v in a.rolls.split(",")):
        B = base_matrix(r, a.k, 1.0, W, H)
        z, cx, cy = safe_framing(B, 1.0, 0.5, 0.5, W, H, W, H)
        img = cv2.warpPerspective(fr, full_matrix(B, z, cx, cy, W, H, W, H), (W, H), flags=cv2.INTER_LANCZOS4)
        tiles = []
        for x, y, w, h in regs:
            crop = img[y:y + h, x:x + w].copy()
            for gx in range(0, w, 40):
                cv2.line(crop, (gx, 0), (gx, h), (0, 255, 0), 1)
            cv2.rectangle(crop, (0, 0), (150, 30), (0, 0, 0), -1)
            cv2.putText(crop, f"roll {r:+.1f}", (4, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 255, 255), 2)
            tiles.append(crop)
        mw = max(t.shape[1] for t in tiles)
        tiles = [np.pad(t, ((0, 8), (0, mw - t.shape[1]), (0, 0)), constant_values=255) for t in tiles]
        cols.append(np.pad(np.concatenate(tiles, 0), ((0, 0), (0, 6), (0, 0)), constant_values=255))
    mh = max(c.shape[0] for c in cols)
    cols = [np.pad(c, ((0, mh - c.shape[0]), (0, 0), (0, 0)), constant_values=255) for c in cols]
    out = out_dir / f"verify_{Path(a.media).stem}_{a.t:.0f}.jpg"
    cv2.imwrite(str(out), np.concatenate(cols, 1), [cv2.IMWRITE_JPEG_QUALITY, 90])
    print(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("lines")
    p.add_argument("media")
    p.add_argument("--mask")
    p.add_argument("--n", type=int, default=25)
    p.add_argument("--out-dir", required=True)
    p = sub.add_parser("scan")
    p.add_argument("media")
    p.add_argument("--k", type=float, required=True)
    p.add_argument("--regions", required=True)
    p.add_argument("--rolls", default="-2:3:0.2")
    p.add_argument("--kmul", default="0.7,1.0,1.3")
    p.add_argument("--n", type=int, default=25)
    p.add_argument("--out-dir", required=True)
    p = sub.add_parser("verify")
    p.add_argument("media")
    p.add_argument("t", type=float)
    p.add_argument("rolls", help="用逗號分隔；第一個不要是負數（argparse 會當成選項），例：0,-0.6,0.6")
    p.add_argument("--k", type=float, required=True)
    p.add_argument("--regions", required=True)
    p.add_argument("--out-dir", required=True)
    a = ap.parse_args()
    {"lines": cmd_lines, "scan": cmd_scan, "verify": cmd_verify}[a.cmd](a)


if __name__ == "__main__":
    main()
