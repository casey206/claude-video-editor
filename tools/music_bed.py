#!/usr/bin/env python3
"""
tools/music_bed.py — 配樂（使用者要配樂時才用；預設是「無配樂＋音效」，見 skill references/audio-sfx.md）

    /usr/bin/python3 tools/music_bed.py beats bgm.mp3 --out work/music_beats.json     # 估 BPM、拍點、每秒能量（找前奏／主段／收掉的 breakdown／尾奏）
    /usr/bin/python3 tools/music_bed.py bed work/v1/bed.json work/v1/bed.wav           # 依時間軸把原曲片段貼成配樂床（笑點停一拍用）

bed.json：{"src": "/abs/bgm.mp3", "total": 55.2, "tail_fade": 0.4,
           "pieces": [{"tl": 0.0, "from": 8.14, "dur": 30.4, "fade_in": 0.03, "fade_out": 0.08, "gain_db": 0},
                      {"tl": 33.58, "from": 41.751, "dur": 21.65, "fade_in": 0.005}]}
剪法（2026-09-13 驗證過）：原曲 breakdown 後重新進拍的重拍對齊笑點出聲；朋友吐槽前音樂停；動作笑點（抬腿）從小節開頭接回；
最後一段的 from 算成「片尾剛好落在原曲最後的長音」。配樂床長度＝成片長度，交給 tools/finish_video.py --music（不要用 -stream_loop）。
"""
from __future__ import annotations

import argparse
import json
import math
import subprocess
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
FF = str(ROOT / "kit" / "bin" / "ffmpeg")


def cmd_beats(a):
    sr = 22050
    x = np.frombuffer(subprocess.run([FF, "-v", "error", "-i", a.music, "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"], capture_output=True, check=True).stdout, np.int16)
    x = x.astype(np.float32) / 32768
    hop, win = 256, 1024
    frames = np.lib.stride_tricks.sliding_window_view(x, win)[::hop] * np.hanning(win)
    logm = np.log1p(100 * np.abs(np.fft.rfft(frames, axis=1)))
    flux = np.maximum(0, np.diff(logm, axis=0)).sum(1)
    flux = (flux - flux.mean()) / (flux.std() + 1e-9)
    fr = sr / hop
    ac = np.correlate(flux, flux, "full")[len(flux) - 1:]
    cand = [(60 / (i / fr), ac[i]) for i in range(1, len(ac)) if 0.375 <= i / fr <= 0.75]
    bpm = max(cand, key=lambda c: c[1])[0]
    period = 60 / bpm * fr
    best = max(range(int(period)), key=lambda ph: flux[np.round(np.arange(ph, len(flux), period)).astype(int)].mean())
    beats = [round((best + k * period) / fr, 3) for k in range(int((len(flux) - best) / period) + 1)]
    rms = [round(20 * math.log10(max(1e-5, float(np.sqrt(np.mean(x[i:i + sr] ** 2))))), 1) for i in range(0, len(x), sr)]
    Path(a.out).write_text(json.dumps({"bpm": round(bpm, 2), "beats": beats, "rms_db_per_s": rms, "duration": round(len(x) / sr, 3)}), encoding="utf-8")
    print("BPM", round(bpm, 2), "前 8 拍", beats[:8], "共", len(beats), "拍（小節開頭假設為第 0、4、8… 拍）")
    print("每秒 dB:", " ".join(f"{i}:{v}" for i, v in enumerate(rms)))


def cmd_bed(a):
    spec = json.loads(Path(a.spec).read_text(encoding="utf-8"))
    sr = 48000
    x = np.frombuffer(subprocess.run([FF, "-v", "error", "-i", spec["src"], "-ac", "2", "-ar", str(sr), "-f", "s16le", "-"], capture_output=True, check=True).stdout, np.int16)
    x = x.reshape(-1, 2).astype(np.float32) / 32768
    total = int(round(float(spec["total"]) * sr))
    bed = np.zeros((total, 2), np.float32)
    for p in spec["pieces"]:
        a0, n, t = (int(round(float(p[k]) * sr)) for k in ("from", "dur", "tl"))
        seg = x[a0:a0 + n].copy()
        fi, fo = int(float(p.get("fade_in", 0.02)) * sr), int(float(p.get("fade_out", 0.05)) * sr)
        if 0 < fi < len(seg):
            seg[:fi] *= np.linspace(0, 1, fi)[:, None]
        if 0 < fo < len(seg):
            seg[-fo:] *= np.linspace(1, 0, fo)[:, None]
        seg *= 10 ** (float(p.get("gain_db", 0)) / 20)
        end = min(total, t + len(seg))
        bed[t:end] += seg[:end - t]
    tf = int(float(spec.get("tail_fade", 1.0)) * sr)
    if 0 < tf < total:
        bed[-tf:] *= np.linspace(1, 0, tf)[:, None]
    pk = float(np.abs(bed).max()) or 1.0
    if pk > 0.99:
        bed *= 0.99 / pk
    with wave.open(a.out, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((bed * 32767).astype(np.int16).tobytes())
    print(a.out, round(total / sr, 3), "s")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("beats")
    p.add_argument("music")
    p.add_argument("--out", required=True)
    p = sub.add_parser("bed")
    p.add_argument("spec")
    p.add_argument("out")
    a = ap.parse_args()
    {"beats": cmd_beats, "bed": cmd_bed}[a.cmd](a)


if __name__ == "__main__":
    main()
