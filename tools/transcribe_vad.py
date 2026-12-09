#!/usr/bin/env python3
"""
tools/transcribe_vad.py — 分段式逐字稿（短影音口白轉錄的預設工具）

為什麼不直接用 transcribe.py 一次丟整支：
  · 素材開頭常有 5–30s 靜音 → whisper 會把 initial_prompt 本身幻聽成一句（「請使用繁體字」），
    接著把後面真的對話整段吞掉（2026-09-13 實例：3862 前 27 秒、3863 前 30 秒的台詞完全消失）
  · 遠方朋友的小聲台詞、笑聲常變成「﹗﹗﹗」「請不吝點贊訂閱」這類幻聽
做法：
  1) 16k mono → 每 20ms 能量 → 語音區（底噪 +11dB、合併 <0.7s 空隙、前後 pad 0.25s、>22s 從最安靜處切開）
  2) 每個語音區單獨丟 whisper（beam 5、不接前文、字級時間），時間加回偏移；丟掉純標點字、no_speech 高的段
  3) opencc 台灣繁體 → words.json / lines.json（與 transcribe.py 同格式）＋ readable.txt（每個語音區一行，給人讀）

    /usr/bin/python3 tools/transcribe_vad.py <media>... --out-dir work/tx [--model medium] [--prompt "嗯，好。"] [--range 6.5-40] [--max-chars 12]

輸出：<out-dir>/<檔名>/{words.json, lines.json, readable.txt, regions.json}
readable.txt 標「⚠疑似幻聽」的語音區（同一字重複一大串）不要直接信。
下一步：含糊的句子 → tools/crossdecode.py 交叉投票；分講者 → tools/speaker_levels.py；切點 → tools/cut_audit.py
"""
from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "kit" / "src"))
FF = str(ROOT / "kit" / "bin" / "ffmpeg")
SR = 16000
JUNK = re.compile(r"^[\s\W_⋯…]+$")


def to_tw(texts: list[str]) -> list[str]:
    if not texts:
        return texts
    r = subprocess.run(["node", str(ROOT / "tools" / "to_tw.mjs")], input="\n".join(texts),
                       capture_output=True, text=True, encoding="utf-8")
    out = r.stdout.split("\n")
    if r.returncode == 0 and len(out) == len(texts):
        return out
    sys.stderr.write("[warn] opencc 轉換失敗，維持原文\n")
    return texts


def load_audio(media: str, rng) -> tuple[np.ndarray, float]:
    cmd = [FF, "-v", "error"]
    offset = 0.0
    if rng:
        offset = rng[0]
        cmd += ["-ss", f"{rng[0]:.3f}", "-t", f"{rng[1] - rng[0]:.3f}"]
    cmd += ["-i", media, "-vn", "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.int16).astype(np.float32) / 32768, offset


def speech_regions(x: np.ndarray):
    hop = 320  # 20ms
    n = max(0, (len(x) - hop) // hop)
    if n == 0:
        return [], -99.0, -99.0
    fr = np.lib.stride_tricks.sliding_window_view(x, hop)[::hop][:n]
    db = 20 * np.log10(np.maximum(1e-5, np.sqrt((fr ** 2).mean(axis=1))))
    floor = float(np.percentile(db, 10))
    th = max(floor + 11, -50.0)
    sp = db > th
    reg, i = [], 0
    while i < len(sp):
        if sp[i]:
            j = i
            while j < len(sp) and sp[j]:
                j += 1
            reg.append([i * hop / SR, j * hop / SR])
            i = j
        else:
            i += 1
    merged: list[list[float]] = []
    for a, b in reg:
        if merged and a - merged[-1][1] < 0.7:
            merged[-1][1] = b
        else:
            merged.append([a, b])
    total = len(x) / SR
    merged = [[max(0.0, a - 0.25), min(total, b + 0.25)] for a, b in merged if b - a >= 0.25]
    out = []
    for a, b in merged:
        while b - a > 22:
            s0, s1 = int((a + 12) * SR / hop), min(len(db), int((a + 22) * SR / hop))
            cut = (s0 + int(np.argmin(db[s0:s1]))) * hop / SR
            out.append([a, cut])
            a = cut
        out.append([a, b])
    return out, floor, th


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("media", nargs="+")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--model", default="medium")
    ap.add_argument("--prompt", default="嗯，好。", help="短而中性的 prompt；空字串＝不用 prompt")
    ap.add_argument("--range", help="只轉某一段（秒）：6.5-40")
    ap.add_argument("--max-chars", type=int, default=12)
    a = ap.parse_args()

    import whisper
    from longform_maker.word_captions import group_words

    model = whisper.load_model(a.model)
    rng = tuple(float(v) for v in a.range.split("-")) if a.range else None
    for media in a.media:
        x, offset = load_audio(media, rng)
        regs, floor, th = speech_regions(x)
        d = Path(a.out_dir) / Path(media).stem
        d.mkdir(parents=True, exist_ok=True)
        words, reginfo = [], []
        readable = [f"# {Path(media).name}  底噪 {floor:.1f}dB  門檻 {th:.1f}dB  語音區 {len(regs)}"]
        for r0, r1 in regs:
            seg = x[int(r0 * SR):int(r1 * SR)]
            res = model.transcribe(seg, language="zh", word_timestamps=True, condition_on_previous_text=False, fp16=False,
                                   beam_size=5, best_of=5, temperature=(0.0, 0.2, 0.4), initial_prompt=a.prompt or None)
            toks = []
            for s in res.get("segments", []):
                if s.get("no_speech_prob", 0) > 0.8 and s.get("avg_logprob", 0) < -1.0:
                    continue
                for w in s.get("words", []) or []:
                    t = (w.get("word") or "").strip()
                    if t and not JUNK.match(t):
                        toks.append([round(offset + r0 + float(w["start"]), 3), round(offset + r0 + float(w["end"]), 3), t])
            text = "".join(t for _, _, t in toks)
            suspect = bool(text) and max(text.count(ch) for ch in set(text)) >= max(8, len(text) * 0.5)
            words += toks
            readable.append(f"[{offset + r0:7.2f}-{offset + r1:7.2f}] {text}{' ⚠疑似幻聽' if suspect else ''}")
            reginfo.append({"start": round(offset + r0, 3), "end": round(offset + r1, 3), "text": text, "suspect": suspect})
        for w, t in zip(words, to_tw([w[2] for w in words])):
            w[2] = t
        lines = [(round(s, 3), round(e, 3), t) for s, e, t in group_words([tuple(w) for w in words], max_chars=a.max_chars)] if words else []
        (d / "words.json").write_text(json.dumps(words, ensure_ascii=False, indent=0), encoding="utf-8")
        (d / "lines.json").write_text(json.dumps(lines, ensure_ascii=False, indent=0), encoding="utf-8")
        rd = to_tw(readable)
        (d / "readable.txt").write_text("\n".join(rd), encoding="utf-8")
        (d / "regions.json").write_text(json.dumps(reginfo, ensure_ascii=False, indent=1), encoding="utf-8")
        print("\n".join(rd), flush=True)


if __name__ == "__main__":
    main()
