#!/usr/bin/env python3
"""
tools/crossdecode.py — 含糊台詞交叉投票（字幕寫錯比沒上字幕更傷；使用者自己在現場，一眼就看出來）

同一段音訊用多種設定各辨識一次，看哪些字「多數設定都聽到」：
  medium   medium・beam5・無 prompt（主證據）
  boost    medium・beam5・無 prompt・先 highpass+dynaudnorm 放大（離麥克風遠的朋友台詞）
  small    small・beam5・無 prompt（不同模型、錯法不同 → 投票用）
  sample   medium・temperature 0.4 取樣
  prompt   medium・beam5・帶 --prompt（⚠ 只當參考：prompt 裡的字常被「聽」進去，甚至整句照抄）
短窗口（1.5–5s，前後各多留 0.2s）比長窗口準。

    /usr/bin/python3 tools/crossdecode.py <media>@<start>-<end> [...] [--variants medium,boost,small,sample] [--prompt "情境詞彙"] [--json out.json]

判讀規則：
  · 共識片段（≥ n-1 個非 prompt 設定都有）才寫進字幕；只有 prompt 版聽到的不算
  · 對不起來 → 不上逐字字幕；可用使用者給的說法做字卡（例：「（媽媽數到三）」），交付時列入「需要你確認」
  · 同音詞要特別小心（2026-09-13：香蕉味→其實是橡膠味、死了三→數到三），主角名詞拿不準就問使用者
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
FF = str(ROOT / "kit" / "bin" / "ffmpeg")
SR = 16000
STRIP = re.compile(r"[\s\W_]+")
VARIANTS = {
    "medium": dict(model="medium", boost=False, prompt=False, kw=dict(beam_size=5, best_of=5, temperature=0.0)),
    "boost": dict(model="medium", boost=True, prompt=False, kw=dict(beam_size=5, best_of=5, temperature=0.0)),
    "small": dict(model="small", boost=False, prompt=False, kw=dict(beam_size=5, best_of=5, temperature=0.0)),
    "sample": dict(model="medium", boost=False, prompt=False, kw=dict(best_of=5, temperature=0.4)),
    "prompt": dict(model="medium", boost=False, prompt=True, kw=dict(beam_size=5, best_of=5, temperature=0.0)),
}


def to_tw(texts: list[str]) -> list[str]:
    if not texts:
        return texts
    r = subprocess.run(["node", str(ROOT / "tools" / "to_tw.mjs")], input="\n".join(texts), capture_output=True, text=True, encoding="utf-8")
    out = r.stdout.split("\n")
    return out if r.returncode == 0 and len(out) == len(texts) else texts


def audio(media: str, a: float, b: float, boost: bool) -> np.ndarray:
    af = ["-af", "highpass=f=90,dynaudnorm=f=150:g=15:p=0.9"] if boost else []
    r = subprocess.run([FF, "-v", "error", "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", media, "-vn", "-ac", "1", "-ar", str(SR), *af, "-f", "s16le", "-"],
                       capture_output=True, check=True)
    return np.frombuffer(r.stdout, np.int16).astype(np.float32) / 32768


def consensus(texts: list[str]) -> list[str]:
    """出現在 ≥ n-1 個設定裡的最長共同片段（長度 ≥ 2）。"""
    norm = [STRIP.sub("", t) for t in texts]
    norm = [t for t in norm if t]
    if len(norm) < 2:
        return []
    need = max(2, len(norm) - 1)
    counts: dict[str, int] = {}
    for t in norm:
        seen = {t[i:i + L] for L in range(2, min(10, len(t)) + 1) for i in range(len(t) - L + 1)}
        for sub in seen:
            counts[sub] = counts.get(sub, 0) + 1
    good = [s for s, c in counts.items() if c >= need]
    maximal = [s for s in good if not any(s != o and s in o for o in good)]
    return sorted(maximal, key=len, reverse=True)[:8]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("specs", nargs="+", help="media@start-end")
    ap.add_argument("--variants", default="medium,boost,small,sample")
    ap.add_argument("--prompt")
    ap.add_argument("--json")
    a = ap.parse_args()
    names = [v.strip() for v in a.variants.split(",") if v.strip()]
    if a.prompt and "prompt" not in names:
        names.append("prompt")

    import whisper

    models: dict = {}
    report = []
    for spec in a.specs:
        media, rng = spec.rsplit("@", 1)
        s0, s1 = (float(v) for v in rng.split("-"))
        rows = {}
        for name in names:
            v = VARIANTS[name]
            if v["model"] not in models:
                models[v["model"]] = whisper.load_model(v["model"])
            res = models[v["model"]].transcribe(audio(media, s0, s1, v["boost"]), language="zh", word_timestamps=True, condition_on_previous_text=False,
                                                fp16=False, initial_prompt=(a.prompt if v["prompt"] else None), **v["kw"])
            rows[name] = [(round(s0 + float(w["start"]), 2), (w.get("word") or "").strip())
                          for seg in res.get("segments", []) for w in (seg.get("words") or []) if (w.get("word") or "").strip()]
        texts = [("".join(w for _, w in rows[k])) for k in names]
        tw = dict(zip(names, to_tw(texts)))
        cons = consensus([tw[k] for k in names if k != "prompt"])
        print(f"===== {Path(media).name} {s0:.2f}-{s1:.2f}")
        for k in names:
            ws = rows[k]
            shown = " ".join(f"{t:.2f}{w}" for t, w in ws[:60]) + (" …（後面重複，多半是幻聽）" if len(ws) > 60 else "")
            print(f"  [{k:<6}] {shown if ws else '（沒聽到）'}")
        print("  共識片段：" + ("、".join(cons) if cons else "（沒有 → 不要上逐字字幕）"))
        report.append({"media": media, "start": s0, "end": s1, "variants": {k: rows[k] for k in names}, "text_tw": tw, "consensus": cons})
    if a.json:
        Path(a.json).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
