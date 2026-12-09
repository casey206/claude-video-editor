#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
sync_check.py — 逐刀量「嘴型對不對」：每一段的聲音、畫面各自偏離計畫位置幾毫秒，兩者相減 = 嘴型偏移

    /usr/bin/python3 tools/sync_check.py out.mp4 plan.json              # render_plan.mts 用的 EditPlan
    $PY sync_check.py out.mp4 out_timeline.json      # aroll.py build 產的時間軸
        [--src-dir 素材資料夾] [--tol-ms 45] [--min-corr 0.5] [--json report.json]

為什麼要有它：qa.py 的 A/V 檢查只比「整條音軌 vs 影軌的總長」。多刀跳剪時畫面一段段往後推、
聲音卻被接成連續的，到片尾嘴型差 0.4 秒，總長卻一樣 → QA 全綠照樣出包。
而且只量聲音也不夠：聲音剛好在計畫位置、畫面在漂，一樣是嘴型對不上。所以兩條都量。

  聲音：每段拿素材 [in, out] 的 10ms 音量包絡，在成片「應在位置 ±0.5s」滑動找最相關的位置（解析度 ~10ms）
  畫面：在成片每個段落交界附近找畫面突變（跳剪的那一幀），跟計畫交界比（解析度 1 幀）；
        沒有明顯突變的交界（前後同一個連續鏡頭）用相鄰交界內插
  嘴型偏移 = 聲音偏移 − 畫面偏移；正 = 聲音落後畫面、負 = 聲音超前畫面

變速段（speed≠1）、圖片、靜音段略過聲音量測；聲音相關係數 < --min-corr（例如被配樂蓋掉）只列出、不判定。
判定：可判定的段 |嘴型偏移| 全部 ≤ --tol-ms（預設 45ms，大約是人眼開始察覺不同步的程度）→ PASS，否則 exit 3。
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]


class _vek:  # kit 版靠 _vek 找 ffmpeg；主工具鏈固定用 kit/bin（含 libass）
    FFMPEG = str(ROOT / "kit" / "bin" / "ffmpeg")
    FFPROBE = str(ROOT / "kit" / "bin" / "ffprobe")

SR, HOP, WIN = 16000, 160, 400      # 10ms hop、25ms 窗
H, OFF = HOP / SR, (WIN / 2) / SR   # 包絡第 i 格的中心時間 = i*H + OFF
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".gif", ".bmp"}


def envelope(path: str) -> np.ndarray | None:
    raw = subprocess.run([_vek.FFMPEG, "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"],
                         capture_output=True).stdout
    x = np.frombuffer(raw, dtype=np.int16).astype(np.float64) / 32768
    if len(x) < WIN * 4:
        return None
    n = (len(x) - WIN) // HOP + 1
    c = np.concatenate([[0.0], np.cumsum(x * x)])
    idx = np.arange(n) * HOP
    return 10 * np.log10((c[idx + WIN] - c[idx]) / WIN + 1e-12)


def frame_diffs(path: str, fps: float) -> np.ndarray:
    """成片每一幀跟前一幀的平均灰階差；d[i] = 第 i+1 幀 vs 第 i 幀（跳剪 = 尖峰）。"""
    w, h = 48, 48
    raw = subprocess.run([_vek.FFMPEG, "-v", "error", "-i", path, "-vf", f"fps={fps},scale={w}:{h},format=gray",
                          "-f", "rawvideo", "-"], capture_output=True).stdout
    fr = np.frombuffer(raw, np.uint8)
    fr = fr[: len(fr) // (w * h) * (w * h)].reshape(-1, h, w).astype(np.float32)
    return np.abs(np.diff(fr, axis=0)).mean(axis=(1, 2)) if len(fr) > 1 else np.zeros(0)


def norm(v: np.ndarray) -> np.ndarray:
    v = np.maximum(v, np.percentile(v, 20))
    return (v - v.mean()) / (v.std() + 1e-9)


def load_plan(p: Path) -> tuple[list[dict], float]:
    d = json.loads(p.read_text(encoding="utf-8"))
    if isinstance(d, list):  # aroll.py build 的 *_timeline.json
        segs = [{"n": e.get("n", i + 1), "src": e.get("src_path") or e["src"], "in": float(e["in"]), "out": float(e["out"]),
                 "tl": float(e["tl_start"]), "tl_end": float(e["tl_end"]), "speed": float(e.get("speed", 1) or 1),
                 "vol": 0.0 if e.get("mute") else 1.0, "label": e.get("label", ""),
                 # 聲音可能來自別支（build_aroll 的 segments[].audio）→ 要拿那支比對，否則整段誤報嘴型漂移
                 "asrc": e.get("audio_src") or e.get("src_path") or e["src"],
                 "ain": float(e.get("audio_in", e["in"])),
                 "aout": float(e.get("audio_in", e["in"])) + float(e["out"]) - float(e["in"]),
                 } for i, e in enumerate(d)]
        return segs, float(d[0].get("fps", 30)) if d else 30.0
    segs, t = [], 0.0
    for i, s in enumerate(d["segments"], 1):
        spd = float(s.get("speed", 1) or 1)
        dur = (float(s["out"]) - float(s["in"])) / spd
        au = s.get("audio") or {}
        segs.append({"n": i, "src": s["src"], "in": float(s["in"]), "out": float(s["out"]), "tl": t, "tl_end": t + dur,
                     "speed": spd, "vol": float(s.get("volume", 1)), "label": s.get("reason") or s.get("id", ""),
                     "asrc": au.get("src", s["src"]), "ain": float(au.get("in", s["in"])),
                     "aout": float(au.get("in", s["in"])) + float(s["out"]) - float(s["in"])})
        t += dur
    return segs, float(d.get("output", {}).get("fps", 30))


def audio_offsets(segs, eo, a, plan_dir: Path) -> None:
    lag_n = int(round(a.max_lag / H))
    cache: dict[str, np.ndarray | None] = {}
    for s in segs:
        src = Path(s.get("asrc") or s["src"])
        if not src.is_absolute():
            src = ((Path(a.src_dir) if a.src_dir else plan_dir) / src).resolve()
        if not src.exists():                                        # timeline 只記檔名時，副檔名大小寫可能不同
            src = next((c for c in src.parent.glob(src.stem + ".*") if c.suffix.lower() in (".mov", ".mp4", ".m4v")), src)
        s["src_name"] = src.name
        if s["speed"] != 1.0 or src.suffix.lower() in IMAGE_EXT or s["vol"] == 0:
            s["a_skip"] = "變速 / 圖片 / 靜音段"
            continue
        if str(src) not in cache:
            cache[str(src)] = envelope(str(src)) if src.exists() else None
        es = cache[str(src)]
        if es is None:
            s["a_skip"] = "素材不存在或沒有音軌"
            continue
        i0 = max(0, int(round((s["ain"] - OFF) / H)))
        i1 = min(len(es), int(round((s["aout"] - OFF) / H)))
        seg = es[i0:i1]
        if len(seg) < 20:
            s["a_skip"] = "太短"
            continue
        expect = s["tl"] + ((i0 * H + OFF) - s["ain"])
        e_idx = int(round((expect - OFF) / H))
        lo = max(e_idx - lag_n, 0)
        o = eo[lo: e_idx + lag_n + len(seg)]
        if len(o) < len(seg) + 1:
            s["a_skip"] = "超出成片長度"
            continue
        sn = norm(seg)
        best, blag = -9.0, 0
        for lag in range(0, len(o) - len(seg) + 1):
            c = float(np.dot(sn, norm(o[lag: lag + len(seg)])) / len(seg))
            if c > best:
                best, blag = c, lag
        s["a_ms"] = round(((lo + blag) * H + OFF - expect) * 1000, 1)
        s["corr"] = round(best, 2)


def video_offsets(segs, d: np.ndarray, fps: float, soft: set[int] | None = None) -> None:
    segs[0]["v_ms"], segs[0]["v_how"] = 0.0, "片頭"
    measured = [(0.0, 0.0)]
    for k in range(1, len(segs)):
        if soft and k in soft:        # 這個切點有轉場：前後幾幀被模糊／白閃改寫，最大幀差不在真正的切點上 → 交給內插
            continue
        t0 = segs[k]["tl"]
        half = min(0.5, 0.45 * (t0 - segs[k - 1]["tl"]), 0.45 * (segs[k]["tl_end"] - t0))
        c = int(round(t0 * fps))
        lo, hi = max(int(round((t0 - half) * fps)), 1), min(int(round((t0 + half) * fps)), len(d))
        if hi - lo < 3:
            continue
        win = d[lo - 1: hi - 1]                      # d[i-1] ↔ 切在第 i 幀
        i = lo + int(np.argmax(win))
        if win.max() >= 3 * (np.median(win) + 1e-6) and win.max() > 2.0:
            segs[k]["v_ms"] = round((i / fps - t0) * 1000, 1)
            segs[k]["v_how"] = "切點"
            measured.append((t0, segs[k]["v_ms"]))
    ts = np.array([m[0] for m in measured])
    vs = np.array([m[1] for m in measured])
    for s in segs:
        if "v_ms" not in s:
            s["v_ms"] = round(float(np.interp(s["tl"], ts, vs)), 1)
            s["v_how"] = "內插"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video")
    ap.add_argument("plan", help="plan.json（EditPlan）或 aroll.py build 的 *_timeline.json")
    ap.add_argument("--src-dir", help="timeline 裡的素材只有檔名時，去哪裡找")
    ap.add_argument("--transitions", help="tools/transitions.py 的 spec：這些切點的畫面位置改用內插，不用幀差偵測")
    ap.add_argument("--sfx", help="cuts.json：被音效蓋到的刀不判定嘴型（成片多了素材沒有的聲音，包絡對不起來）")
    ap.add_argument("--tol-ms", type=float, default=45.0)
    ap.add_argument("--min-corr", type=float, default=0.5)
    ap.add_argument("--max-lag", type=float, default=0.5, help="聲音搜尋範圍 ±秒")
    ap.add_argument("--json")
    a = ap.parse_args()

    plan_path = Path(a.plan).resolve()
    segs, fps = load_plan(plan_path)
    if not segs:
        sys.exit("計畫裡沒有段落")
    eo = envelope(a.video)
    if eo is None:
        sys.exit("成片沒有音軌（或太短），無法量嘴型")
    audio_offsets(segs, eo, a, plan_path.parent)
    if a.sfx and Path(a.sfx).exists():                      # 音效蓋到的區間：成片有、素材沒有 → 包絡相關會被帶歪
        fx = json.loads(Path(a.sfx).read_text(encoding="utf-8")).get("sfx", [])
        wins = [(float(f["at"]), float(f["at"]) + float(f.get("dur") or 3.0)) for f in fx]
        for sg in segs:
            if any(w0 < sg["tl_end"] and sg["tl"] < w1 for w0, w1 in wins):
                sg["a_skip"] = "音效蓋住，不判定"
                sg.pop("a_ms", None)
                sg.pop("corr", None)
    soft = set()
    if a.transitions and Path(a.transitions).exists():
        soft = {int(t["cut"]) for t in json.loads(Path(a.transitions).read_text(encoding="utf-8")).get("transitions", [])}
    video_offsets(segs, frame_diffs(a.video, fps), fps, soft)

    judged, bad = [], []
    for s in segs:
        head = f"{s['n']:03d} tl {s['tl']:7.2f}"
        if "a_ms" not in s:
            print(f"{head}  聲音 --（{s.get('a_skip', '?')}）  畫面 {s['v_ms']:+5.0f}ms({s['v_how']})  {s['label'][:30]}")
            continue
        s["av_ms"] = round(s["a_ms"] - s["v_ms"], 1)
        flag = ""
        if s["corr"] < a.min_corr:
            flag = "  (聲音相關低，不判定)"
        else:
            judged.append(s)
            if abs(s["av_ms"]) > a.tol_ms:
                bad.append(s)
                flag = "  <- 嘴型偏移" + ("（聲音超前）" if s["av_ms"] < 0 else "（聲音落後）")
        print(f"{head}  聲音 {s['a_ms']:+5.0f}ms  畫面 {s['v_ms']:+5.0f}ms({s['v_how']})  嘴型 {s['av_ms']:+5.0f}ms  corr {s['corr']:.2f}  {s['label'][:30]}{flag}")

    summary: dict = {"segments": len(segs), "judged": len(judged), "tol_ms": a.tol_ms, "bad": [s["n"] for s in bad]}
    if judged:
        av = [s["av_ms"] for s in judged]
        vv = [s["v_ms"] for s in judged]
        k = max(1, len(av) // 4)
        summary.update(av_mean_ms=round(float(np.mean(av)), 1), av_min_ms=min(av), av_max_ms=max(av),
                       av_first_quarter_ms=round(float(np.mean(av[:k])), 1), av_last_quarter_ms=round(float(np.mean(av[-k:])), 1),
                       video_last_quarter_ms=round(float(np.mean(vv[-k:])), 1))
        print(f"\n可判定 {len(judged)}/{len(segs)} 段｜嘴型偏移 平均 {summary['av_mean_ms']:+.0f}ms、最小 {summary['av_min_ms']:+.0f}、最大 {summary['av_max_ms']:+.0f}"
              f"｜前 1/4 平均 {summary['av_first_quarter_ms']:+.0f}ms → 後 1/4 平均 {summary['av_last_quarter_ms']:+.0f}ms")
    verdict = "PASS" if judged and not bad else ("WARN" if bad else "UNKNOWN")
    summary["verdict"] = verdict
    tail = {"PASS": f"每段嘴型偏移都在 ±{a.tol_ms:.0f}ms 內",
            "WARN": f"{len(bad)} 段嘴型偏移超過 ±{a.tol_ms:.0f}ms（前後 1/4 平均差很多 = 越剪越漂，是渲染方式的問題不是素材）",
            "UNKNOWN": "沒有可判定的段（全是變速 / 圖片 / 配樂蓋掉）→ 用眼睛看"}[verdict]
    print(f"[SYNC] {verdict} — {tail}")
    if a.json:
        Path(a.json).write_text(json.dumps({"summary": summary, "segments": segs}, ensure_ascii=False, indent=1), encoding="utf-8")
    sys.exit(0 if verdict == "PASS" else 3)


if __name__ == "__main__":
    main()
