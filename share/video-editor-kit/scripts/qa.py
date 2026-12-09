#!/usr/bin/env python3
"""
scripts/qa.py — 交付前機械化 QA（lib/delivery_qa 的一鍵入口）

    $PY scripts/qa.py <video.mp4> [--ass subs.ass] [--voice narration.wav] [--audio]
                        [--contact sheet.png] [--sheets dir] [--pacing] [--dead-air] [--json out.json]

⚠️ 這裡的 A-V 同步只比「總長」，抓不到多刀跳剪的逐刀嘴型漂移 → 多刀的片一定再跑 scripts/sync_check.py。

閘門（M 編號是原始知識庫的條目代號）：
    M93 頻閃  M92 死黑邊  M95 死空檔(voice)  M103 響度/-14 LUFS、尾靜音、A-V 同步(--audio)
    字幕不得超出片長(--ass)  留存 gate：cut 密度(--pacing)、畫面凍結∩靜音(--dead-air)
    --sheets：全幀 dense 掃描圖（每 1.5s 一格），交付前必須用眼睛逐張看（M104）
    --contact：稀疏總覽圖（每 6s 一格），快速看整體
"""
import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import _vek  # noqa: E402,F401  挑對的 ffmpeg / ffprobe，並排到 PATH 最前面


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--ass")
    ap.add_argument("--voice")
    ap.add_argument("--audio", action="store_true")
    ap.add_argument("--contact")
    ap.add_argument("--sheets")
    ap.add_argument("--pacing", action="store_true")
    ap.add_argument("--dead-air", action="store_true")
    ap.add_argument("--json")
    a = ap.parse_args()

    from lib.delivery_qa import final_delivery_qa
    rep = final_delivery_qa(a.video, voice=a.voice, contact_out=a.contact, audio=a.audio, ass=a.ass,
                            sheets_dir=a.sheets, scene_pacing=a.pacing, dead_air=a.dead_air)
    flags = {k: v for k, v in rep.items() if k.endswith("_flag") and v}
    if a.audio:  # 取樣率：loudnorm 之後沒重取樣會變 96/192kHz，平台轉檔前就先出問題
        import subprocess
        sr = subprocess.run([_vek.FFPROBE, "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=sample_rate", "-of", "csv=p=0", a.video],
                            capture_output=True, text=True).stdout.strip()
        rep["sample_rate"] = sr
        print("  audio rate:", ("[OK] " if sr in ("44100", "48000") else "[WARN] ") + f"{sr or '?'} Hz（交付要 48000 或 44100）")
        if sr not in ("44100", "48000"):
            flags["sample_rate"] = sr
    if a.audio and not rep.get("audio_ok", True):
        flags["audio"] = rep.get("loudness"), rep.get("tail_silence"), rep.get("av_sync")
    for k in ("scene_pacing", "dead_air", "captions"):
        v = rep.get(k)
        if isinstance(v, dict) and v.get("ok") is False:
            flags[k] = v
    verdict = "PASS" if not flags else "WARN"
    print(f"\n[QA] verdict: {verdict}" + (f" — {list(flags)}" if flags else ""))
    if a.json:
        Path(a.json).write_text(json.dumps(rep, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    sys.exit(0 if verdict == "PASS" else 3)


if __name__ == "__main__":
    main()
