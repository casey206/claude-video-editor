#!/usr/bin/env python3
"""
tools/make_notes.py — 交付用「剪輯清單.md」：規格、和上一版差別、水平校正、每刀時間表（依 section 分段）、音效表、需要使用者確認

    /usr/bin/python3 tools/make_notes.py work/v2/edit.json --out out/剪輯清單_v2.md --video 成片_v2.mp4

讀：<edit.json 同資料夾>/timeline.json、cuts.json（make_edit 產生）；<edit.json 上一層>/clips.json
edit.json 可以放：title_note（標題樣式說明）、style_notes（字幕/聲音做法，list）、changelog（和上一版差別，list）、notes（需要確認，list）、
每段 section（分段標題；沒給就用 part，都沒有就「正片」；label 以 HOOK 開頭的段落歸到「開頭 hook」）
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def fmt(t: float) -> str:
    return f"{int(t // 60):02d}:{t % 60:05.2f}"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("edit")
    ap.add_argument("--out", required=True)
    ap.add_argument("--video", default="成片.mp4")
    a = ap.parse_args()
    ep = Path(a.edit).resolve()
    ed = json.loads(ep.read_text(encoding="utf-8"))
    tl = json.loads((ep.parent / "timeline.json").read_text(encoding="utf-8"))
    cuts = json.loads((ep.parent / "cuts.json").read_text(encoding="utf-8"))
    cp = ep.parent.parent / "clips.json"
    clips = json.loads(cp.read_text(encoding="utf-8")).get("clips", {}) if cp.exists() else {}
    total = sum(e["d"] for e in tl)
    oc = ed.get("output", {})
    L = [f"# {ed.get('name', '短影音')}｜剪輯清單", "",
         f"- 成片：`{a.video}`｜{oc.get('width', 1080)}×{oc.get('height', 1920)}｜{oc.get('fps', 30)}fps｜{fmt(total)}（{total:.1f} 秒）｜{len(tl)} 刀"]
    if ed.get("header"):
        L.append(f"- 常駐標題：{ed['header']['text'].replace(chr(10), ' ／ ')}" + (f"（{ed['title_note']}）" if ed.get("title_note") else ""))
    L += [f"- {s}" for s in ed.get("style_notes", [])]
    if ed.get("changelog"):
        L += ["", "## 和上一版的差別", ""] + [f"{i}. {c}" for i, c in enumerate(ed["changelog"], 1)]
    used = sorted({Path(e["src"]).stem for e in tl})
    if any(c in clips for c in used):
        L += ["", "## 水平校正", "", "| 素材 | 傾斜（順時針為正） | 垂直線校正 |", "|---|---|---|"]
        for c in used:
            if c in clips:
                L.append(f"| {c} | {clips[c].get('roll', 0):+.1f}° | {int(clips[c].get('ks', 0) * 100)}% |")
    cur = None
    for e in tl:
        s = ed["segments"][e["i"] - 1]
        sec = "開頭 hook" if str(s.get("label", "")).upper().startswith("HOOK") else (s.get("section") or s.get("part") or "正片")
        if sec != cur:
            L += ["", f"## {sec}", "", "| # | 成片時間 | 素材 | 素材入點 → 出點 | 取景 | 內容 |", "|---|---|---|---|---|---|"]
            cur = sec
        z = f"{s.get('zoom', 1.0):.2f}×" + (f" → {s['zoom_to']:.2f}×" if s.get("zoom_to") else "")
        L.append(f"| {e['i']:02d} | {fmt(e['ts'])} – {fmt(e['ts'] + e['d'])} | {Path(e['src']).name} | {fmt(e['tin'])} → {fmt(e['tout'])} | {z} | {e['label']} |")
    if cuts.get("sfx"):
        L += ["", "## 音效", "", "| 成片時間 | 音效 | 用在哪 |", "|---|---|---|"]
        for fx in cuts["sfx"]:
            seg = next((e for e in tl if e["ts"] <= fx["at"] < e["ts"] + e["d"]), None)
            L.append(f"| {fmt(fx['at'])} | {Path(fx['file']).stem.replace('_', ' ')} | {seg['label'] if seg else ''} |")
    if ed.get("notes"):
        L += ["", "## 需要你確認", ""] + [f"- {n}" for n in ed["notes"]]
    Path(a.out).write_text("\n".join(L) + "\n", encoding="utf-8")
    print(a.out)


if __name__ == "__main__":
    main()
