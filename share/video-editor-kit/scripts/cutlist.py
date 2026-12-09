#!/usr/bin/env python3
"""
scripts/cutlist.py — 「剪輯清單」→ 重新取景 + plan.json（一次搞定遠景演講類素材）

cutlist.json：
{
  "name": "aios", "theme": "pov-red", "mode": "short",
  "output": {"aspect":"9:16","width":1080,"height":1920,"fps":30,"fit":"crop"},
  "music": {"src":"raw/bgm.mp3","volume":0.35},
  "crops": { "speaker": {"w":608,"cx":0.16,"cy":0.50}, "screen": {"w":608,"cx":0.72,"cy":0.47}, "stage": {"w":810,"cx":0.45,"cy":0.50,"punch":1.06} },
  "segments": [ {"src":"raw/IMG_0760.MOV","in":49.18,"out":52.9,"crop":"speaker"}, ... ],
  "subs":  [ {"src":"raw/IMG_0760.MOV","start":49.18,"end":51.3,"text":"AI 現在滿街都是","emphasis":["AI"]}, ... ],
  "cards": [ {"kind":"hook-header","text":"…","full":true},
             {"kind":"emphasis","text":"AIOS","src":"raw/IMG_0760.MOV","start":43.88,"end":46.64} ],
  "cover": {"src":"raw/IMG_0760.MOV","at":45.0,"title":"…"}
}
- 段落用「來源檔 + 來源時間」描述；字幕/字卡也用來源時間，工具會自動換算成成片時間軸（跨段會裁掉）。
- crop 可以是 crops 裡的名字，或直接給 {"w":..,"cx":..,"cy":..}；每段可再加 "punch"。
- 輸出：<out-dir>/segs/*.mp4、<out-dir>/plan.json；印出時間軸摘要。

    $PY scripts/cutlist.py cutlist.json --out-dir work/aios
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import _vek  # noqa: E402,F401  挑對的 ffmpeg，並排到 PATH 最前面


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cutlist")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    cl = json.loads(Path(a.cutlist).read_text(encoding="utf-8"))
    base = Path(a.cutlist).resolve().parent
    out_dir = Path(a.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    def P(p: str) -> str:
        q = Path(p)
        return str(q if q.is_absolute() else (base / q).resolve())

    # 1) reframe spec —— 每段頭留 pad_in、尾留 pad_out（預設 0.12 / 0.35s），且出點會往後吸附到最近的靜音口
    #    （whisper 的字尾時間常比實際收音早 0.1–0.3s，直接在字尾下刀就會「話沒講完就切」）
    pad_in = float(cl.get("pad_in", 0.12)); pad_out = float(cl.get("pad_out", 0.35))
    snap = float(cl.get("snap_silence", 0.6))  # 往後最多找 0.6s 的靜音口；0 = 關閉
    sil_cache: dict[str, list] = {}

    def silences(src: str) -> list:
        if src not in sil_cache:
            r = subprocess.run(["ffmpeg", "-v", "info", "-i", src, "-af", "silencedetect=noise=-32dB:d=0.12", "-f", "null", "-"],
                               capture_output=True, text=True, encoding="utf-8", errors="replace")
            starts = [float(x) for x in re.findall(r"silence_start: ([0-9.]+)", r.stderr)]
            ends = [float(x) for x in re.findall(r"silence_end: ([0-9.]+)", r.stderr)]
            sil_cache[src] = sorted(zip(starts, ends))
        return sil_cache[src]

    def snap_out(src: str, t: float, nxt_contiguous: bool) -> float:
        if nxt_contiguous or snap <= 0:
            return t
        for s0, s1 in silences(src):
            if t - 0.05 <= s0 <= t + snap:      # 出點後 0.6s 內有靜音開始 → 切在靜音裡（進去 0.08s）
                return round(min(s0 + 0.08, s1), 3)
        return round(t + pad_out, 3)

    crops = cl.get("crops", {})
    spec = []
    segs_in = list(cl["segments"])
    end_card = cl.get("end_card")
    if end_card:  # 片尾 CTA 卡：{"src": "cta/cta.mp4", "dur": 4}
        segs_in.append({"src": end_card["src"], "in": 0.0, "out": float(end_card.get("dur", 4.0)), "raw": True, "reason": "片尾 CTA"})
    for i, s in enumerate(segs_in, 1):
        if s.get("raw"):
            spec.append({"id": f"s{i:02d}", "src": P(s["src"]), "in": float(s["in"]), "out": float(s["out"]), "raw": True, "reason": s.get("reason", "raw")})
            continue
        nxt = segs_in[i] if i < len(segs_in) else None
        contiguous = bool(nxt and nxt["src"] == s["src"] and abs(float(nxt["in"]) - float(s["out"])) < 0.05)
        prev = segs_in[i - 2] if i >= 2 else None
        prev_contig = bool(prev and prev["src"] == s["src"] and abs(float(s["in"]) - float(prev["out"])) < 0.05)
        s = dict(s)
        s["in"] = float(s["in"]) if prev_contig else max(0.0, float(s["in"]) - pad_in)
        # hard_out：這一段的出點就是出點（講者接著講別的話題、沒有靜音口可吸附時用）
        s["out"] = float(s["out"]) if s.get("hard_out") else snap_out(P(s["src"]), float(s["out"]), contiguous)
        c = s.get("crop", "stage")
        if isinstance(c, str):
            if c not in crops and c != "stage":
                sys.exit(f"cutlist 的 crops 裡沒有「{c}」（段落 {i}：{s.get('src')} {s.get('in')}–{s.get('out')}）")
            c = dict(crops.get(c, {"w": 1080, "cx": 0.5, "cy": 0.5}))  # 沒定義 stage → 置中直式取景（直式素材 = 原畫面）
        else:
            c = dict(c)
        if "punch" in s:
            c["punch"] = s["punch"]
        for k in ("w", "cx", "cy"):
            if k in s:
                c[k] = s[k]
        spec.append({"id": f"s{i:02d}", "src": P(s["src"]), "in": float(s["in"]), "out": float(s["out"]), **c,
                     "reason": s.get("reason", "")})
    spec_path = out_dir / "reframe.json"
    spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=1), encoding="utf-8")
    r = subprocess.run([sys.executable, str(HERE / "reframe.py"), str(spec_path), "--out-dir", str(out_dir / "segs")] + (["--force"] if a.force else []),
                       capture_output=True, text=True)
    if r.returncode:
        sys.exit("reframe 失敗：" + r.stderr[-800:])
    sys.stderr.write(r.stderr)
    segments = json.loads(r.stdout)

    # 2) 時間軸對照
    tl = []  # (src, in, out, tl_start)
    t = 0.0
    content_total = None
    for s, seg in zip(spec, segments):
        if s.get("raw") and content_total is None:
            content_total = t  # 第一個 raw 段（片尾卡）之前 = 內容結束
        tl.append((s["src"], s["in"], s["out"], t))
        t += seg["out"] - seg["in"]
    total = t
    if content_total is None:
        content_total = total

    def map_range(src: str, s0: float, s1: float):
        """來源區間 → 成片區間（取與各段的交集，可能落在多段；回傳 list）。"""
        out = []
        for src2, i0, i1, ts in tl:
            if src2 != src:
                continue
            lo, hi = max(s0, i0), min(s1, i1)
            # 只留「真的落在這段」的部分：重疊 ≥0.5s 且 ≥ 該句長度的 40%（避免段落邊界的 0.1s 碎片變成幽靈字幕）
            if hi - lo >= 0.5 and (hi - lo) >= 0.4 * max(0.01, s1 - s0):
                out.append((round(ts + (lo - i0), 3), round(ts + (hi - i0), 3)))
        return out

    subs = []
    n = 0
    for sb in cl.get("subs", []):
        for (a0, a1) in map_range(P(sb["src"]), float(sb["start"]), float(sb["end"])):
            n += 1
            d = {"id": f"u{n:03d}", "start": a0, "end": a1, "text": sb["text"]}
            for k in ("emphasis", "sub", "style", "variant"):
                if k in sb:
                    d[k] = sb[k]
            subs.append(d)
    # 相鄰字幕若間隔 < 0.25s 就把前一句延到下一句開始（避免閃爍）
    subs.sort(key=lambda x: x["start"])
    for i in range(len(subs) - 1):
        gap = subs[i + 1]["start"] - subs[i]["end"]
        if 0 < gap < 0.25:
            subs[i]["end"] = subs[i + 1]["start"]

    cards = []
    m = 0
    for cd in cl.get("cards", []):
        ranges = [(0.0, round(content_total, 3))] if cd.get("full") else (
            [(float(cd["tl_start"]), float(cd["tl_end"]))] if "tl_start" in cd else map_range(P(cd["src"]), float(cd["start"]), float(cd["end"])))
        for (a0, a1) in ranges:
            m += 1
            d = {k: v for k, v in cd.items() if k not in ("src", "start", "end", "full", "tl_start", "tl_end")}
            d.update({"id": f"c{m:03d}", "start": a0, "end": a1})
            cards.append(d)

    # 3) 一次只有一個文字焦點：非常駐字卡（insert / emphasis / list / quote / counter / chip / footnote…）出現時，
    #    把重疊的字幕裁掉；takeover 字幕本身就是那一句的替身，不受影響。hook-header / series / banner 是畫框元素，允許共存。
    FRAME_KINDS = {"hook-header", "series", "banner"}
    excl = [(c["start"], c["end"]) for c in cards if c.get("kind") not in FRAME_KINDS]
    if excl:
        kept = []
        for sb in subs:
            if sb.get("style") == "takeover":
                kept.append(sb); continue
            a0, a1 = sb["start"], sb["end"]
            pieces = [(a0, a1)]
            for e0, e1 in excl:
                nxt = []
                for p0, p1 in pieces:
                    if e1 <= p0 or e0 >= p1:
                        nxt.append((p0, p1))
                    else:
                        if p0 < e0 - 0.05: nxt.append((p0, e0))
                        if e1 + 0.05 < p1: nxt.append((e1, p1))
                pieces = nxt
            for k, (p0, p1) in enumerate(pieces):
                if p1 - p0 >= 0.3:
                    d = dict(sb); d["start"], d["end"] = round(p0, 3), round(p1, 3)
                    if k: d["id"] = d["id"] + f"-{k}"
                    kept.append(d)
        dropped = len(subs) - len(kept)
        if dropped:
            sys.stderr.write(f"[one-focus] 字卡出現期間裁掉 / 切開了 {dropped} 句字幕\n")
        subs = kept

    cover = None
    if cl.get("cover"):
        cv = cl["cover"]
        rr = map_range(P(cv["src"]), float(cv["at"]), float(cv["at"]) + 0.2) if "src" in cv else [(float(cv.get("tl_at", 1.0)), 0)]
        cover = {"sourceTime": rr[0][0] if rr else 1.0, "title": cv.get("title", ""), "aspects": ["9:16", "1:1"]}

    music = None
    if cl.get("music"):
        music = dict(cl["music"]); music["src"] = P(music["src"]); music.setdefault("duckUnderSpeech", True)

    plan = {"version": 2, "brief": cl.get("brief", cl.get("name", "")), "mode": cl.get("mode", "short"), "theme": cl.get("theme", "pov-red"),
            "output": cl.get("output", {"aspect": "9:16", "width": 1080, "height": 1920, "fps": 30, "fit": "crop"}),
            "segments": segments, "subtitles": subs, "cards": cards}
    if music:
        plan["music"] = music
    if cover:
        plan["cover"] = cover
    (out_dir / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"plan": str(out_dir / "plan.json"), "total_s": round(total, 2), "segments": len(segments), "subs": len(subs), "cards": len(cards)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
