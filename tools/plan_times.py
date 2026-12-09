#!/usr/bin/env python3
"""
tools/plan_times.py — 看 plan.json 的時間軸：每段在成片的起訖、字幕 / 字卡是否落在片長內、每段時長是否合規。

    python3 tools/plan_times.py plan.json [--lines lines.json]

--lines 給 transcribe 產的 lines.json 時，會列出每句口白落在哪一段（幫你對畫面）。
"""
import argparse
import json
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("plan")
    ap.add_argument("--lines")
    a = ap.parse_args()
    p = json.loads(Path(a.plan).read_text(encoding="utf-8"))
    mode = p.get("mode", "short")
    theme = p.get("theme", "podcast-clean")
    t = 0.0
    rows = []
    for s in p["segments"]:
        d = (float(s["out"]) - float(s["in"])) / float(s.get("speed", 1) or 1)
        rows.append((t, t + d, s))
        t += d
    total = t
    print(f"theme={theme} mode={mode} total={total:.2f}s segments={len(p['segments'])}")
    lim_lo, lim_hi = (1.2, 4.0) if mode == "short" else (2.0, 9.0)
    for i, (s0, s1, s) in enumerate(rows, 1):
        d = s1 - s0
        flag = "" if lim_lo <= d <= lim_hi else f"  <- {'太短' if d < lim_lo else '太長'}({lim_lo}-{lim_hi}s)"
        print(f"  seg{i:02d} {s0:6.2f}-{s1:6.2f} ({d:4.1f}s) {Path(s['src']).name}[{s['in']}-{s['out']}] {s.get('reason','')[:30]}{flag}")
    bad = 0
    for k in ("subtitles", "cards"):
        for it in p.get(k, []):
            if it["end"] > total + 0.05 or it["start"] < 0:
                bad += 1
                print(f"  !! {k[:-1]} {it['id']} {it['start']}-{it['end']} 超出片長 {total:.2f}")
            if it["end"] <= it["start"]:
                bad += 1
                print(f"  !! {k[:-1]} {it['id']} end<=start")
    subs = sorted(p.get("subtitles", []), key=lambda x: x["start"])
    maxc = 12 if p["output"]["height"] > p["output"]["width"] else 18
    for it in subs:
        if len(it["text"]) > maxc:
            print(f"  ~ 字幕 {it['id']} {len(it['text'])} 字 > {maxc}：「{it['text']}」")
    cards = p.get("cards", [])
    if mode == "short" and not any(c["kind"] in ("hook-header", "title") and c["start"] <= 0.5 for c in cards):
        print("  ~ 短片：開頭 0.5s 內沒有 hook-header / title 字卡（鉤子）")
    if mode == "long" and not any(c["kind"] == "banner" for c in cards):
        print("  ~ 長片：沒有 banner（精彩預告角標）")
    frame_kinds = {"hook-header", "series", "banner"}
    overl = 0
    for c in cards:
        if c["kind"] in frame_kinds: continue
        for it in subs:
            if it.get("style") == "takeover": continue
            if it["start"] < c["end"] - 0.05 and it["end"] > c["start"] + 0.05:
                overl += 1
                print(f"  !! 字卡 {c['id']}({c['kind']}) 與字幕 {it['id']} 同時出現 {max(it['start'],c['start']):.2f}-{min(it['end'],c['end']):.2f}")
    if a.lines:
        lines = json.loads(Path(a.lines).read_text(encoding="utf-8"))
        print("--- 口白 → 落在哪段 ---")
        for s, e, text in lines:
            seg = next((i for i, (s0, s1, _) in enumerate(rows, 1) if s0 <= s < s1), None)
            print(f"  {s:6.2f}-{e:6.2f} seg{seg or '--'} {text}")
    print("OK" if not bad else f"{bad} 個時間錯誤")


if __name__ == "__main__":
    main()
