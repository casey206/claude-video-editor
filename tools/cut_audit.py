#!/usr/bin/env python3
"""
tools/cut_audit.py — 切點稽核：whisper 的字尾時間常把後面的停頓也算進去，入出點要靠「真實音量谷」決定

    /usr/bin/python3 tools/cut_audit.py edit work/v1/edit.json                          # 每段入點前/後、出點前/後的音量 → 建議入出點（最近的靜音谷）
    /usr/bin/python3 tools/cut_audit.py window IMG_3861@86.4-87.25 --src-dir 01_素材      # 20ms 音量序列＋最低點（同一口氣連續講時找字與字之間的谷）
    /usr/bin/python3 tools/cut_audit.py words work/v1/edit.json --words-dir work/tx      # 段頭段尾切到哪些字（字尾時間常含停頓，僅供參考）

判讀：
  · 「語音持續!」＝切在講話中間 → 用 window 找谷（-38dB 左右的小谷就是字與字的交界）
  · 同素材前後相接的兩段（接續段）：出點＝下一段入點，放在谷上；兩段取景倍率不同＝跳 zoom，藏住剪接
  · 憋笑、吸氣、笑聲這些「不是字」的聲音常常就是笑點本身，別當雜音剪掉
"""
from __future__ import annotations

import argparse
import json
import math
import subprocess
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
FF = str(ROOT / "kit" / "bin" / "ffmpeg")
SR = 16000
EXTS = (".mov", ".MOV", ".mp4", ".MP4", ".m4v", ".M4V")
_cache: dict = {}


def resolve(src: str, src_dir) -> str:
    p = Path(src)
    if p.is_absolute():
        return str(p)
    base = Path(src_dir or ".")
    if p.suffix:
        return str(base / p)
    for ext in EXTS:
        if (base / (src + ext)).exists():
            return str(base / (src + ext))
    return str(base / (src + ".mov"))


def load(media: str):
    if media not in _cache:
        raw = subprocess.run([FF, "-v", "error", "-i", media, "-vn", "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"], capture_output=True, check=True).stdout
        x = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
        win, hop = 320, 160
        xx = np.pad(x, (0, max(0, win - len(x))))
        fr = np.lib.stride_tricks.sliding_window_view(xx, win)[::hop]
        e = 20 * np.log10(np.maximum(1e-5, np.sqrt((fr ** 2).mean(axis=1))))  # 每 10ms 一格
        _cache[media] = (x, e, float(np.percentile(e, 10)))
    return _cache[media]


def cmd_edit(a):
    ed = json.loads(Path(a.edit).read_text(encoding="utf-8"))
    src_dir = a.src_dir or ed.get("src_dir")
    segs = ed["segments"]
    rows = []
    print("段 | 素材 in-out | 門檻 | 出點前50ms/後100ms 最大dB → 建議出點 | 入點前100ms/後50ms → 建議入點")
    for i, s in enumerate(segs, 1):
        media = resolve(s["src"], src_dir)
        _, e, floor = load(media)
        th = max(floor + 11, -52)

        def lvl(t0, t1):
            i0 = max(0, int(t0 * 100))
            i1 = max(i0 + 1, int(t1 * 100))
            return float(np.max(e[i0:i1])) if i0 < len(e) else -99.0

        nxt = segs[i] if i < len(segs) else None
        prv = segs[i - 2] if i > 1 else None
        c_out = bool(nxt and nxt["src"] == s["src"] and abs(float(nxt["in"]) - float(s["out"])) < 0.05)
        c_in = bool(prv and prv["src"] == s["src"] and abs(float(s["in"]) - float(prv["out"])) < 0.05)
        o, n_ = float(s["out"]), float(s["in"])
        sug_o = "接續段" if c_out else None
        if not c_out:
            for k in range(int((o - 0.08) * 100), int((o + 0.30) * 100)):
                if 0 <= k and k + 3 < len(e) and all(e[k + j] < th for j in range(3)):
                    sug_o = round(k / 100 + 0.04, 2)
                    break
            sug_o = "語音持續!" if sug_o is None else sug_o
        sug_i = "接續段" if c_in else None
        if not c_in:
            for k in range(int((n_ + 0.08) * 100), int((n_ - 0.30) * 100), -1):
                if k - 3 >= 0 and k < len(e) and all(e[k - j] < th for j in range(3)):
                    sug_i = round(k / 100 - 0.02, 2)
                    break
            sug_i = "語音持續!" if sug_i is None else sug_i
        print(f"#{i:02d} {Path(media).stem} {n_:7.2f}-{o:7.2f} | {th:5.1f} | {lvl(o - 0.05, o):5.1f}/{lvl(o, o + 0.10):5.1f} → {sug_o} | "
              f"{lvl(n_ - 0.10, n_):5.1f}/{lvl(n_, n_ + 0.05):5.1f} → {sug_i}  {s.get('label', '')}")
        rows.append({"i": i, "suggest_in": sug_i, "suggest_out": sug_o})
    if a.json:
        Path(a.json).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")


def cmd_window(a):
    for spec in a.specs:
        media, rng = spec.rsplit("@", 1)
        t0, t1 = (float(v) for v in rng.split("-"))
        x, _, _ = load(resolve(media, a.src_dir))
        vals = []
        for t in np.arange(t0, t1, a.step):
            seg = x[int(t * SR):int((t + a.step) * SR)]
            vals.append(20 * math.log10(max(1e-5, float(np.sqrt(np.mean(seg ** 2))))) if len(seg) else -99.0)
        mins = sorted(range(len(vals)), key=lambda i: vals[i])[:3]
        print(f"{Path(media).name} {t0:.2f}-{t1:.2f} 每 {int(a.step * 1000)}ms dB: " + " ".join(str(int(round(v))) for v in vals))
        print("   最低點：" + ", ".join(f"{t0 + i * a.step:.2f}s({vals[i]:.0f})" for i in sorted(mins)))


def cmd_words(a):
    ed = json.loads(Path(a.edit).read_text(encoding="utf-8"))
    cache = {}
    for i, s in enumerate(ed["segments"], 1):
        stem = Path(s["src"]).stem
        if stem not in cache:
            p = Path(a.words_dir) / stem / "words.json"
            cache[stem] = json.loads(p.read_text(encoding="utf-8")) if p.exists() else []
        ws = cache[stem]
        a_in, a_out = float(s["in"]), float(s["out"])
        inside = [w for w in ws if w[1] > a_in and w[0] < a_out]
        cut_in = [w for w in inside if w[0] < a_in - 0.06]
        cut_out = [w for w in inside if w[1] > a_out + 0.06]
        txt = "".join(w[2] for w in inside if w[0] >= a_in - 0.06 and w[1] <= a_out + 0.06)
        flag = ""
        if cut_in:
            flag += f" 頭切到[{cut_in[0][2]} {cut_in[0][0]:.2f}-{cut_in[0][1]:.2f}]"
        if cut_out:
            flag += f" 尾切到[{cut_out[-1][2]} {cut_out[-1][0]:.2f}-{cut_out[-1][1]:.2f}]"
        print(f"#{i:02d} {stem} {a_in:.2f}-{a_out:.2f}「{txt}」{flag}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("edit")
    p.add_argument("edit")
    p.add_argument("--src-dir")
    p.add_argument("--json")
    p = sub.add_parser("window")
    p.add_argument("specs", nargs="+", help="media@start-end（media 可以是檔名主幹，配 --src-dir）")
    p.add_argument("--src-dir")
    p.add_argument("--step", type=float, default=0.02)
    p = sub.add_parser("words")
    p.add_argument("edit")
    p.add_argument("--words-dir", required=True)
    a = ap.parse_args()
    {"edit": cmd_edit, "window": cmd_window, "words": cmd_words}[a.cmd](a)


if __name__ == "__main__":
    main()
