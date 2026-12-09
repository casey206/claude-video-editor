#!/usr/bin/env python3
"""
tools/reframe.py — 遠景素材「重新取景」：把講者 / 投影幕裁近，切成 1080x1920 直式段落檔

演講、活動、課程從觀眾席拍的素材，主體太小、觀眾後腦勺太大。做法：每段各自決定一個裁切視窗
（寬 w、高 = w×16/9，以 cx,cy 為中心），放大成 1080x1920，再交給 render_plan / export_capcut 當一般素材。
講話時裁講者、講到投影幕時裁投影幕，兩種取景交替 = 節奏；聲音維持該段原音，時間連續時不會斷。

    python3 tools/reframe.py spec.json --out-dir work/segs
    spec.json = [
      {"id":"s01","src":"raw/IMG_0760.MOV","in":33.4,"out":37.7,"w":608,"cx":0.20,"cy":0.45},
      {"id":"s02","src":"raw/IMG_0760.MOV","in":37.7,"out":40.8,"w":608,"cx":0.72,"cy":0.44},
      {"id":"s03","src":"raw/IMG_0760.MOV","in":40.8,"out":46.6,"w":810,"cx":0.50,"cy":0.46,"punch":1.08}
    ]
    w：裁切寬（來源像素）；608 = 1.78x 放大（講者特寫）、810 = 1.33x（講者+投影幕）、1080 = 不放大
    cx,cy：裁切中心（0–1，相對來源寬高）；超出邊界自動夾回
    punch（選）：段內緩慢推進倍率（1.0–1.15），避免畫面死板（M106）
    fps 統一 30、音訊 48k 立體聲、libx264 crf 18 → 之後 plan 的 segments 直接用 out-dir 的檔案，in=0

輸出 spec 的 plan 片段清單（stdout JSON），可直接貼進 plan.segments。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ["PATH"] = str(ROOT / "kit" / "bin") + os.pathsep + os.environ.get("PATH", "")
OUT_W, OUT_H = 1080, 1920


def probe_wh(path: str) -> tuple[int, int]:
    """考慮 rotation 後的實際顯示寬高。"""
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_streams", "-of", "json", path],
                       capture_output=True, text=True)
    d = json.loads(r.stdout)["streams"][0]
    w, h = int(d["width"]), int(d["height"])
    rot = 0
    for sd in d.get("side_data_list", []) or []:
        if "rotation" in sd:
            rot = int(sd["rotation"])
    if abs(rot) in (90, 270):
        w, h = h, w
    return w, h


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("spec")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--crf", type=int, default=18)
    ap.add_argument("--force", action="store_true", help="已存在也重做")
    a = ap.parse_args()
    spec = json.loads(Path(a.spec).read_text(encoding="utf-8"))
    out_dir = Path(a.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    plan_segments = []
    wh_cache: dict[str, tuple[int, int]] = {}
    for s in spec:
        src = str(Path(s["src"]).resolve())
        if s.get("raw"):  # 已經是 1080x1920 的成品段（片尾 CTA 卡等）→ 不裁不編，直接引用
            plan_segments.append({"id": s["id"], "src": src, "in": float(s["in"]), "out": round(float(s["out"]), 3), "reason": s.get("reason", "raw")})
            continue
        if src not in wh_cache:
            wh_cache[src] = probe_wh(src)
        SW, SH = wh_cache[src]
        w = int(s.get("w", 810))
        h = int(round(w * 16 / 9))
        if h > SH:
            h = SH
            w = int(round(h * 9 / 16))
        cx, cy = float(s.get("cx", 0.5)), float(s.get("cy", 0.5))
        x = int(round(min(max(cx * SW - w / 2, 0), SW - w)))
        y = int(round(min(max(cy * SH - h / 2, 0), SH - h)))
        dur = float(s["out"]) - float(s["in"])
        out = out_dir / f"{s['id']}.mp4"
        punch = float(s.get("punch", 1.0))
        if punch > 1.0:
            # 段內緩慢推進：先裁大一點再用 zoompan 太抖（M106）→ 用 scale 的浮點漸變近似：crop 逐格縮小
            # crop 支援 per-frame 表達式：w=iw*(1 - k*t/dur)
            k = 1 - 1 / punch
            vf = (f"crop=w='{w}*(1-{k:.5f}*min(t/{dur:.3f},1))':h='{h}*(1-{k:.5f}*min(t/{dur:.3f},1))':"
                  f"x='{x}+({w}-ow)/2':y='{y}+({h}-oh)/2',scale={OUT_W}:{OUT_H}:flags=lanczos,fps=30,setsar=1,format=yuv420p")
        else:
            vf = f"crop={w}:{h}:{x}:{y},scale={OUT_W}:{OUT_H}:flags=lanczos,fps=30,setsar=1,format=yuv420p"
        if out.exists() and not a.force:
            sys.stderr.write(f"skip {out.name}\n")
        else:
            cmd = ["ffmpeg", "-v", "error", "-y", "-ss", str(s["in"]), "-t", f"{dur:.3f}", "-i", src,
                   "-vf", vf, "-af", "aresample=48000,aformat=channel_layouts=stereo",
                   "-map", "0:v:0", "-map", "0:a:0", "-c:v", "libx264", "-preset", "medium", "-crf", str(a.crf),
                   "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out)]
            r = subprocess.run(cmd, capture_output=True, text=True)
            if r.returncode:
                sys.exit(f"{s['id']} 失敗: {r.stderr[-400:]}")
            sys.stderr.write(f"✓ {out.name} {dur:.2f}s crop {w}x{h}@{x},{y}\n")
        plan_segments.append({"id": s["id"], "src": str(out), "in": 0, "out": round(dur, 3),
                              "reason": s.get("reason", f"{Path(src).name} {s['in']}-{s['out']}")})
    print(json.dumps(plan_segments, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
