#!/usr/bin/env python3
"""
tools/finish_video.py — 短影音最後合成：A-roll（影像＋口白＋音效）→［可選配樂床 duck］→ 兩段式 loudnorm → 燒 ASS → 編碼 →［可選手機預覽版］

取代 render_plan.mts 當短影音出口的原因（2026-09-13 踩過）：
  · 字幕直接燒在 A-roll 上，少一次重編碼（render_plan 會先把段落再壓一次 veryfast）
  · render_plan 的配樂用 -stream_loop -1；配樂床跟影片一樣長時最後一步會卡死（0% CPU、mp4 沒有 moov 不能播）
  · 全程 subprocess 參數陣列（不經 shell）→ 避開 zsh 把 "$VAR:linear" 的 ":l" 當成小寫修飾子吃掉的坑

    /usr/bin/python3 tools/finish_video.py --aroll out/aroll_v1.mov --ass work/v1/render/subs.ass --out out/成片_v1.mp4 \\
        [--music work/v1/bed.wav --music-vol 0.32] [--boost 30.49-31.35:10 ...] [--lufs -14] [--tp -1.5] [--crf 17] [--preview]
  --boost：成片時間區間再加大音量（離麥克風遠、在 A-roll 還是太小聲的朋友台詞）
  --preview：另存 <out>_手機預覽.mp4（直式 720 寬、約 10MB；正式檔常 >30MB 傳不到手機）
中間檔（mix.wav、final.wav、_burn.ass、fonts 連結）放在 ASS 同一個資料夾；輸出先寫 .tmp.mp4 再改名，不會留下半成品
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FF = str(ROOT / "kit" / "bin" / "ffmpeg")
FP = str(ROOT / "kit" / "bin" / "ffprobe")


def run(cmd, cwd=None):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, cwd=cwd)
    if r.returncode:
        sys.exit(f"失敗：{' '.join(map(str, cmd[:8]))}\n{r.stderr[-1500:]}")
    return r


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--aroll", required=True)
    ap.add_argument("--ass", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--music")
    ap.add_argument("--music-vol", type=float, default=0.32)
    ap.add_argument("--boost", action="append", default=[], help="成片時間 a-b:dB，可重複")
    ap.add_argument("--lufs", type=float, default=-14.0)
    ap.add_argument("--tp", type=float, default=-2.0, help="loudnorm 真峰值目標；AAC 編碼後會再衝高約 0.8 dB，所以抓 -2.0 才能讓成品守住 -1 dBTP")
    ap.add_argument("--crf", type=int, default=17)
    ap.add_argument("--preview", action="store_true")
    a = ap.parse_args()
    aroll, ass, out = Path(a.aroll).resolve(), Path(a.ass).resolve(), Path(a.out).resolve()
    R = ass.parent
    fonts = R / "fonts"
    if not fonts.exists():
        os.symlink(ROOT / "kit" / "assets" / "fonts", fonts)
    shutil.copyfile(ass, R / "_burn.ass")  # 檔名不含特殊字元，filtergraph 不必跳脫
    D = float(run([FP, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=duration", "-of", "csv=p=0", aroll]).stdout.strip())

    boosts = ""
    for b in a.boost:
        rng, db = b.rsplit(":", 1)
        t0, t1 = (float(v) for v in rng.split("-"))
        boosts += f",volume={float(db)}dB:enable='between(t,{t0:.3f},{t1:.3f})'"
    content = f"[0:a]aresample=48000,aformat=channel_layouts=stereo{boosts}"
    cmd = [FF, "-v", "error", "-y", "-i", aroll]
    if a.music:
        cmd += ["-i", a.music]
        graph = (f"{content},asplit=2[sc][vo];"
                 f"[1:a]aresample=48000,aformat=channel_layouts=stereo,volume={a.music_vol},apad=whole_dur={D:.3f},atrim=0:{D:.3f}[bg];"
                 "[bg][sc]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=300[duck];"
                 "[vo][duck]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[mix]")
    else:
        graph = f"{content}[mix]"
    run(cmd + ["-filter_complex", graph, "-map", "[mix]", "-t", f"{D:.3f}", "-c:a", "pcm_s16le", R / "mix.wav"])

    m = subprocess.run([FF, "-hide_banner", "-nostats", "-i", R / "mix.wav", "-af", f"loudnorm=I={a.lufs}:TP={a.tp}:LRA=11:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True)
    j = json.loads(re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", m.stderr).group(0))
    ln = (f"loudnorm=I={a.lufs}:TP={a.tp}:LRA=11:measured_I={j['input_i']}:measured_TP={j['input_tp']}:measured_LRA={j['input_lra']}"
          f":measured_thresh={j['input_thresh']}:offset={j['target_offset']}:linear=true")
    run([FF, "-v", "error", "-y", "-i", R / "mix.wav", "-af",
         f"aformat=channel_layouts=stereo,{ln},aresample=48000,aformat=sample_fmts=s16:channel_layouts=stereo,afade=t=out:st={max(0.0, D - 0.3):.3f}:d=0.3",
         "-c:a", "pcm_s16le", R / "final.wav"])
    print(f"1) 混音＋loudnorm OK（量測 I={j['input_i']} LUFS / TP {j['input_tp']} → {a.lufs}）", flush=True)

    tmp = out.with_suffix(".tmp.mp4")
    run([FF, "-v", "error", "-y", "-i", aroll, "-i", R / "final.wav", "-filter_complex", "[0:v]ass=_burn.ass:fontsdir=fonts[v]", "-map", "[v]", "-map", "1:a",
         "-c:v", "libx264", "-preset", "medium", "-crf", str(a.crf), "-profile:v", "high", "-pix_fmt", "yuv420p",
         "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv",
         "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", tmp], cwd=str(R))
    tmp.replace(out)
    print(f"2) 燒字幕＋編碼 OK → {out}", flush=True)
    if a.preview:
        pv = out.with_name(out.stem + "_手機預覽.mp4")
        run([FF, "-v", "error", "-y", "-i", out, "-vf", "scale='if(gt(iw,ih),1280,720)':-2:flags=lanczos", "-c:v", "libx264", "-preset", "slow", "-crf", "26",
             "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", pv])
        print(f"3) 手機預覽版 → {pv}（{pv.stat().st_size / 1e6:.1f} MB）")
    print(run([FP, "-v", "error", "-show_entries", "format=duration,size:stream=codec_type,duration", "-of", "compact", out]).stdout)


if __name__ == "__main__":
    main()
