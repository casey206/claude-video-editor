#!/usr/bin/env python3
"""
tools/make_edit.py — 剪輯清單 edit.json（全部用「素材時間」寫）→ build_aroll 的 cuts.json ＋ 字幕引擎的 plan.json（成片時間）＋ timeline.json

    /usr/bin/python3 tools/make_edit.py work/v1/edit.json work/v1 [--clips work/clips.json] [--track work/track.json] [--sfx-dir work/sfx]
    （預設 clips.json / track.json / sfx/ 都在 edit.json 的上一層資料夾，也就是專案 work/）

edit.json：
{
  "name": "…", "brief": "使用者原話", "theme": "pov-clean",
  "src_dir": "/abs/01_素材", "aroll": "/abs/out/aroll_v1.mov", "output": {"width": 1080, "height": 1920, "fps": 30},
  "header": {"text": "第一行\\n第二行", "emphasis": ["關鍵詞"], "start_seg": 2},   # 常駐標題；start_seg＝從第幾段才出現（hook 臉會被擋時）
  "part_card": {"kind": "banner", …},                                              # 使用者明確要「分段小標」才給；預設不要
  "friend_style": {"size": 0.036, "margin": 0.2},                                  # 朋友（鏡頭外）台詞樣式覆寫
  "segments": [{"src": "IMG_3861", "in": 1.0, "out": 2.0,
                "zoom": 1.2, "zoom_to": 1.35, "ease": "punch", "zoom_start": 0.2, "zoom_dur": 0.25, "max_zoom": 1.45,
                "frame": "face"|"box"|"feet"|{"cx": 0.5, "cy": 0.5}, "face_y": 0.40,
                "gain_db": 0, "gain_ranges": [[t0, t1, dB]], "mute": false,
                "section": "開箱", "part": null, "label": "這刀在幹嘛（剪輯清單用）"}],
  "subs":  [{"src": "IMG_3861", "start": 1.0, "end": 2.0, "text": "…", "emphasis": [], "style": "takeover", "variant": "red|yellow|big",
             "who": "friend", "seg": 3}                                            # seg＝只對應第 N 段（同一段素材用兩次時必填）
            | {"tl_start": 3.0, "tl_end": 4.2, "text": "…"}],                      # 直接寫成片時間：口白用 segments 的 "audio" 從別支取時用這個
  "cards": [{"style": "roast", "kind": "footnote", "text": "（伏筆）", "src": "IMG_3861", "start": 1, "end": 2}
            | {"kind": "…", "text": "…", "tl_start": 3.0, "tl_end": 4.0}],       # style: roast＝手寫感黃字吐槽卡（放畫面下方、避開臉）
  "sfx":   [{"name": "imovie/Cartoon_Boing", "src": "IMG_3861", "at": 12.0, "seg": 3, "gain_db": -14, "dur": 1.2, "fade": 0.3}
            | {"name": "/abs/whoosh.wav", "tl_at": 3.2}],
  "music": {"src": "/abs/bed.wav", "volume": 0.3},                                 # 通常不給（預設無配樂）
  "cover": {"tl_at": 12.0, "title": "…"},
  "changelog": ["和上一版的差別"], "notes": ["需要使用者確認的地方"]              # tools/make_notes.py 用
}
規則：朋友台詞 → 淡藍色 footnote 卡（放在字幕位置）；非畫框字卡出現時自動裁掉重疊字幕（一次一個文字焦點）；
      同一段內間隔 <0.3s 的字幕接起來（跨段不接，避免字幕拖到下一個畫面）。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

FRIEND = {"kind": "footnote", "font": "rounded", "size": 0.036, "color": "#9ED8FF", "margin": 0.2}
ROAST = {"font": "marker", "size": 0.046, "color": "#FFE600", "stroke": "#000000", "box": None, "pos": "bottom", "margin": 0.34, "align": "center", "rotate": -4}
SEG_KEYS = ("src", "zoom", "zoom_to", "ease", "zoom_start", "zoom_dur", "max_zoom", "cx", "cy", "gain_db", "gain_ranges", "mute", "label", "audio")
FRAME_KINDS = {"hook-header", "series", "banner"}


def med(vals):
    v = [x for x in vals if x is not None]
    return float(np.median(v)) if v else None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("edit")
    ap.add_argument("out_dir")
    ap.add_argument("--clips")
    ap.add_argument("--track")
    ap.add_argument("--sfx-dir")
    a = ap.parse_args()
    edit_path = Path(a.edit).resolve()
    ed = json.loads(edit_path.read_text(encoding="utf-8"))
    work = edit_path.parent.parent
    out_dir = Path(a.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    clips_p = Path(a.clips) if a.clips else work / "clips.json"
    track_p = Path(a.track) if a.track else work / "track.json"
    sfx_dir = Path(a.sfx_dir) if a.sfx_dir else work / "sfx"
    clips = json.loads(clips_p.read_text(encoding="utf-8")).get("clips", {}) if clips_p.exists() else {}
    track = json.loads(track_p.read_text(encoding="utf-8")) if track_p.exists() else {}
    if not clips:
        print(f"  ~ 找不到 {clips_p}（水平校正參數）→ 全部當作不歪；口播素材請先跑 tools/level_measure.py")
    oc = ed.get("output", {})
    FPS, W, H = int(oc.get("fps", 30)), int(oc.get("width", 1080)), int(oc.get("height", 1920))
    q = lambda t: round(float(t) * FPS) / FPS  # noqa: E731

    segs, tl, t = [], [], 0.0
    for i, s in enumerate(ed["segments"]):
        s = dict(s)
        tin, tout = q(s["in"]), q(s["out"])
        fr = s.get("frame", {"cx": 0.5, "cy": 0.5})
        z = float(s.get("zoom", 1.0))
        stem = Path(s["src"]).stem
        if isinstance(fr, str):
            rows = [r for r in track.get(stem, []) if tin - 0.1 <= r[0] <= tout + 0.1]
            if not rows:
                print(f"  ~ #{i + 1} {stem} 沒有追蹤資料（tools/track_subject.py）→ 置中")
            if fr == "face":
                fx, fy = med([r[1] for r in rows]), med([r[2] for r in rows])
                if fx is None:
                    fx, fy = 0.5, 0.45
                s["cx"], s["cy"] = fx, fy + (0.5 - float(s.get("face_y", 0.40))) / z
            else:
                bx = med([(r[4] + r[6]) / 2 if r[4] is not None else None for r in rows])
                bot = med([r[7] for r in rows])
                s["cx"] = bx if bx is not None else 0.5
                s["cy"] = 0.5 if fr == "box" else min(0.62, (bot or 0.8) - 0.45 / z)
        else:
            s["cx"], s["cy"] = fr.get("cx", 0.5), fr.get("cy", 0.5)
        n = int(round((tout - tin) * FPS))
        d = n / FPS
        seg = {k: v for k, v in s.items() if k in SEG_KEYS}
        seg.update({"in": tin, "out": tout})
        segs.append(seg)
        tl.append(dict(i=i + 1, src=s["src"], tin=tin, tout=tout, ts=round(t, 4), d=d, part=s.get("part"), section=s.get("section"), label=s.get("label", "")))
        t += d
    total = round(t, 3)

    def entries(src, seg):
        return [e for e in tl if e["src"] == src and (seg is None or e["i"] == seg)]

    def map_range(src, s0, s1, seg=None):
        res = []
        for e in entries(src, seg):
            lo, hi = max(s0, e["tin"]), min(s1, e["tout"])
            if hi - lo >= 0.2 and (hi - lo) >= 0.5 * min(s1 - s0, e["tout"] - e["tin"]):
                res.append((round(e["ts"] + lo - e["tin"], 3), round(e["ts"] + hi - e["tin"], 3), e["i"]))
        return res

    def map_point(src, at, seg=None):
        exact = [e for e in entries(src, seg) if e["tin"] <= at < e["tout"]]
        near = [e for e in entries(src, seg) if e["tin"] - 0.05 <= at <= e["tout"] + 0.05]
        for e in exact or near:
            return round(e["ts"] + min(max(at, e["tin"]), e["tout"]) - e["tin"], 3)
        return None

    subs, cards = [], []
    for sb in ed.get("subs", []):
        rngs = ([(float(sb["tl_start"]), float(sb["tl_end"]), None)] if "tl_start" in sb      # 成片時間（口白與畫面不同來源時用）
                else map_range(sb["src"], float(sb["start"]), float(sb["end"]), sb.get("seg")))
        if not rngs:
            print(f"  !! 字幕沒落在任何段：{sb['text']}")
        for a0, a1, si in rngs:
            if sb.get("who") == "friend":
                c = dict(FRIEND)
                c.update(ed.get("friend_style", {}))
                c.update({"text": sb["text"], "start": a0, "end": a1})
                if sb.get("label"):
                    c["label"] = sb["label"]
                for k in ("emphasis", "sub"):
                    if k in sb:
                        c[k] = sb[k]
                cards.append(c)
            else:
                d = {"start": a0, "end": a1, "text": sb["text"], "_seg": si}
                for k in ("emphasis", "sub", "style", "variant"):
                    if k in sb:
                        d[k] = sb[k]
                subs.append(d)
    subs.sort(key=lambda x: x["start"])
    for i in range(len(subs) - 1):
        if subs[i]["_seg"] == subs[i + 1]["_seg"] and 0 < subs[i + 1]["start"] - subs[i]["end"] < 0.3:
            subs[i]["end"] = subs[i + 1]["start"]
    for i, s in enumerate(subs, 1):
        s.pop("_seg", None)
        s["id"] = f"u{i:03d}"

    hd = ed.get("header")
    if hd:
        t0 = tl[int(hd.get("start_seg", 1)) - 1]["ts"] if tl else 0.0
        parts, cur = [], "__none__"
        for e in tl:
            if e["ts"] < t0 - 1e-6:
                continue
            if e["part"] != cur:
                parts.append([e["ts"], e["part"]])
                cur = e["part"]
        pc = ed.get("part_card")
        for j, (ts, part) in enumerate(parts):
            te = parts[j + 1][0] if j + 1 < len(parts) else total
            c = {"kind": "hook-header", "text": hd["text"], "start": round(ts, 3), "end": round(te, 3), "animation": "none"}
            if hd.get("emphasis"):
                c["emphasis"] = hd["emphasis"]
            if part and not pc:
                c["label"] = part
            for k in ("size", "color", "box", "font", "margin"):
                if k in hd:
                    c[k] = hd[k]
            cards.append(c)
            if part and pc:
                d = {"kind": "banner", "animation": "none"}
                d.update(pc)
                d.update({"text": part, "start": round(ts, 3), "end": round(te, 3)})
                cards.append(d)
    for cd in ed.get("cards", []):
        base = dict(ROAST) if cd.get("style") == "roast" else {}
        rngs = [(float(cd["tl_start"]), float(cd["tl_end"]), None)] if "tl_start" in cd else map_range(cd["src"], float(cd["start"]), float(cd["end"]), cd.get("seg"))
        if not rngs:
            print(f"  !! 字卡沒落在任何段：{cd['text']}")
        for a0, a1, _ in rngs:
            c = dict(base)
            c.update({k: v for k, v in cd.items() if k not in ("src", "start", "end", "tl_start", "tl_end", "seg", "style")})
            c.setdefault("kind", "footnote")
            c.update({"start": a0, "end": a1})
            cards.append(c)

    excl = [(c["start"], c["end"]) for c in cards if c["kind"] not in FRAME_KINDS]
    kept = []
    for sb in subs:  # 一次一個文字焦點
        if sb.get("style") == "takeover":
            kept.append(sb)
            continue
        pieces = [(sb["start"], sb["end"])]
        for e0, e1 in excl:
            nxt = []
            for p0, p1 in pieces:
                if e1 <= p0 or e0 >= p1:
                    nxt.append((p0, p1))
                else:
                    if p0 < e0 - 0.05:
                        nxt.append((p0, e0))
                    if e1 + 0.05 < p1:
                        nxt.append((e1, p1))
            pieces = nxt
        for k, (p0, p1) in enumerate(pieces):
            if p1 - p0 >= 0.25:
                d = dict(sb)
                d["start"], d["end"] = round(p0, 3), round(p1, 3)
                if k:
                    d["id"] += f"-{k}"
                kept.append(d)
            else:
                print(f"  ~ 字幕被字卡蓋掉：{sb['text']} {p0:.2f}-{p1:.2f}")
    subs = kept
    for i, c in enumerate(cards, 1):
        c["id"] = f"c{i:03d}"

    sfx = []
    for fx in ed.get("sfx", []):
        at = float(fx["tl_at"]) if "tl_at" in fx else map_point(fx["src"], float(fx["at"]), fx.get("seg"))
        if at is None:
            print(f"  !! 音效沒落在任何段：{fx}")
            continue
        p = Path(fx["name"])
        f = p if p.is_absolute() else sfx_dir / (fx["name"] if p.suffix else fx["name"] + ".wav")
        if not f.exists():
            print(f"  !! 找不到音效檔 {f}（tools/sfx_library.py preset comedy --out-dir {sfx_dir / 'imovie'}）")
        sfx.append({"file": str(f), "at": at, "gain_db": fx.get("gain_db", -12), **{k: fx[k] for k in ("dur", "fade") if k in fx}})

    cuts = {"src_dir": ed.get("src_dir"), "fps": FPS, "fade_ms": 12, "crf": 14, "output": {"width": W, "height": H}, "clips": clips, "segments": segs, "sfx": sfx}
    (out_dir / "cuts.json").write_text(json.dumps(cuts, ensure_ascii=False, indent=1), encoding="utf-8")
    plan = {"version": 2, "brief": ed.get("brief", ""), "mode": "short", "theme": ed.get("theme", "pov-clean"),
            "output": {"aspect": "9:16" if H > W else ("16:9" if W > H else "1:1"), "width": W, "height": H, "fps": FPS, "fit": "crop"},
            "segments": [{"id": "aroll", "src": ed.get("aroll", ""), "in": 0, "out": total, "reason": "A-roll：水平校正＋取景＋剪接＋音效已在 build_aroll 完成"}],
            "subtitles": subs, "cards": cards}
    if ed.get("music"):
        plan["music"] = dict(ed["music"], duckUnderSpeech=ed["music"].get("duckUnderSpeech", True))
    if ed.get("cover"):
        plan["cover"] = {"sourceTime": ed["cover"]["tl_at"], "title": ed["cover"]["title"], "aspects": ["9:16"]}
    (out_dir / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
    (out_dir / "timeline.json").write_text(json.dumps(tl, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"total {total}s  segments {len(segs)}  subs {len(subs)}  cards {len(cards)}  sfx {len(sfx)}")
    for e in tl:
        print(f"  #{e['i']:02d} {e['ts']:6.2f}-{e['ts'] + e['d']:6.2f} ({e['d']:.2f}s) {e['src']} {e['tin']:7.2f}-{e['tout']:7.2f}  {e['section'] or e['part'] or '':<8} {e['label']}")


if __name__ == "__main__":
    main()
