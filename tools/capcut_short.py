#!/usr/bin/env python3
"""
tools/capcut_short.py — 短影音 v3 成品 → CapCut 草稿（每一刀一個片段、字幕字卡可改、音效獨立一軌）

    /usr/bin/python3 tools/capcut_short.py --plan work/v2/plan.json --cuts work/v2/cuts.json --aroll out/aroll_v2.mov \
        --name "夾腳拖開箱_v2" [--cover 02_成品/v2_cover_A.jpg] [--theme pov-clean] [--replace] [--open] [--dry-run]

做的事：
1. 讀 <aroll>.timeline.json（build_aroll.py 會記下每刀的 video_part／audio_part／frames）
2. 口白：每刀的 a_*.wav 串起來 → 兩段式 loudnorm（預設 -15 LUFS、TP -1.5）→ 依影格邊界切回每一刀
   （成品是整支做過響度標準化的；草稿不做的話，在 CapCut 裡會比成品小聲 10 dB 以上）
3. 每刀：v_*.mov（已含水平校正、推近拉遠、置中）＋該刀口白 → <aroll>_capcut/clip_NN.mov（影像直接複製，不重新編碼）
4. 音效：cuts.json 的 sfx → 原始音效檔；音量＝gain_db＋口白增益，單一音效峰值不超過 -1 dBFS；dur／fade 照舊
5. 模擬 CapCut 混音：量整體響度與峰值，超過 -1 dBFS 就全部一起調小（CapCut 匯出不會幫你限幅）
6. 寫 capcut_plan.json → export_capcut.py（字幕、放大句、標題、吐槽、朋友各一軌；時間重疊自動分軌）

限制：水平／梯形校正和推近拉遠已經做進每刀的畫面（CapCut 沒有梯形校正）；字級、位置是換算值，開 CapCut 後微調。
CapCut 必須先完全關閉（export_capcut.py 會檢查）。
"""
from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
FF = str(ROOT / "kit" / "bin" / "ffmpeg")
FP = str(ROOT / "kit" / "bin" / "ffprobe")
SR = 48000


def run(cmd: list) -> subprocess.CompletedProcess:
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        raise SystemExit(f"指令失敗：{' '.join(str(c) for c in cmd)[:240]}\n{r.stderr[-800:]}")
    return r


def read_wav(path, max_samples: int | None = None) -> np.ndarray:
    """→ float32 (n, 2) @ 48k"""
    with wave.open(str(path), "rb") as wi:
        ch, sr, sw = wi.getnchannels(), wi.getframerate(), wi.getsampwidth()
        raw = wi.readframes(wi.getnframes() if max_samples is None else max_samples)
    if sw == 3:
        b = np.frombuffer(raw, np.uint8).reshape(-1, 3).astype(np.int32)
        x = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
        x = (np.where(x >= 1 << 23, x - (1 << 24), x) / float(1 << 23)).astype(np.float32)
    elif sw == 1:
        x = (np.frombuffer(raw, np.uint8).astype(np.float32) - 128) / 128
    else:
        x = np.frombuffer(raw, {2: np.int16, 4: np.int32}[sw]).astype(np.float32) / float(2 ** (8 * sw - 1))
    x = x.reshape(-1, ch)
    x = np.repeat(x, 2, 1) if ch == 1 else x[:, :2]
    if sr != SR:
        idx = np.arange(0, len(x), sr / SR)
        x = np.stack([np.interp(idx, np.arange(len(x)), x[:, c]) for c in range(2)], 1).astype(np.float32)
    return np.ascontiguousarray(x)


def write_wav(path, x: np.ndarray) -> None:
    with wave.open(str(path), "wb") as wo:
        wo.setnchannels(2)
        wo.setsampwidth(2)
        wo.setframerate(SR)
        wo.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())


def loudness(path) -> tuple[float, float]:
    """(整體響度 LUFS, 真峰值 dBTP)"""
    e = subprocess.run([FF, "-hide_banner", "-nostats", "-i", str(path), "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace").stderr
    s = e[e.rfind("Summary:"):]
    i = re.search(r"I:\s+(-?[\d.]+) LUFS", s)
    p = re.search(r"Peak:\s+(-?[\d.]+) dBFS", s)
    return (float(i.group(1)) if i else -99.0), (float(p.group(1)) if p else -99.0)


def loudnorm(src: Path, dst: Path, target: float, tp: float) -> None:
    base = f"loudnorm=I={target}:TP={tp}:LRA=11"
    e = run([FF, "-hide_banner", "-nostats", "-i", src, "-af", f"aformat=channel_layouts=stereo,{base}:print_format=json", "-f", "null", "-"]).stderr
    m = json.loads(e[e.rfind("{"):e.rfind("}") + 1])
    if "inf" in str(m["input_i"]):  # 整支都靜音（全部 mute 的純畫面片）→ 沒東西可標準化，原樣轉檔
        run([FF, "-v", "error", "-y", "-i", src, "-af", f"aformat=channel_layouts=stereo,aresample={SR}", "-c:a", "pcm_s16le", "-ar", SR, dst])
        return
    af = (f"aformat=channel_layouts=stereo,{base}:measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}"
          f":measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true,aresample={SR},aformat=channel_layouts=stereo")
    run([FF, "-v", "error", "-y", "-i", src, "-af", af, "-c:a", "pcm_s16le", "-ar", SR, dst])


def lag(a: np.ndarray, b: np.ndarray, n: int = 1 << 20) -> int:
    """b 比 a 晚幾個取樣（互相關峰值；響度處理只改大小，不改位置）"""
    m = min(n, len(a), len(b))
    x = a[:m, 0] - a[:m, 0].mean()
    y = b[:m, 0] - b[:m, 0].mean()
    c = np.fft.irfft(np.conj(np.fft.rfft(x)) * np.fft.rfft(y), m)
    k = int(np.argmax(c))
    return k if k <= m // 2 else k - m


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--plan", required=True, help="make_edit.py 產生的 plan.json（字幕、字卡，成片時間）")
    ap.add_argument("--cuts", required=True, help="cuts.json（fps、sfx）")
    ap.add_argument("--aroll", required=True, help="build_aroll.py 的輸出 mov（旁邊要有 .timeline.json）")
    ap.add_argument("--name", required=True, help="CapCut 專案名")
    ap.add_argument("--cover", help="專案封面圖（建議用交付的封面）")
    ap.add_argument("--theme", help="文字樣式 theme（預設讀 plan.json；舊專案的 plan 是 pov-red＋theme_override.json，要指定 pov-clean）")
    ap.add_argument("--lufs", type=float, default=-15.0, help="口白響度目標（加上音效後整體約 -14）")
    ap.add_argument("--tp", type=float, default=-1.5)
    ap.add_argument("--replace", action="store_true")
    ap.add_argument("--open", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    plan = json.loads(Path(a.plan).read_text(encoding="utf-8"))
    cuts = json.loads(Path(a.cuts).read_text(encoding="utf-8"))
    aroll = Path(a.aroll).resolve()
    tl = json.loads(aroll.with_suffix(".timeline.json").read_text(encoding="utf-8"))
    if not all(e.get("video_part") and e.get("audio_part") and e.get("frames") for e in tl):
        sys.exit("timeline.json 沒有每刀的 video_part／audio_part：用新版 tools/build_aroll.py 重建 A-roll（沒改到的段落會沿用快取）")
    fps = int(cuts.get("fps", 30))
    spf = SR // fps
    work = aroll.parent / f"{aroll.stem}_capcut"
    work.mkdir(exist_ok=True)

    # 1. 口白：每刀串起來 → 響度標準化
    total = sum(int(e["frames"]) for e in tl) * spf
    raw = np.zeros((total, 2), np.float32)
    pos = 0
    for e in tl:
        need = int(e["frames"]) * spf
        x = read_wav(e["audio_part"], need)[:need]
        raw[pos:pos + len(x)] = x
        pos += need
    write_wav(work / "dialogue_raw.wav", raw)
    loudnorm(work / "dialogue_raw.wav", work / "dialogue_norm.wav", a.lufs, a.tp)
    norm = read_wav(work / "dialogue_norm.wav")
    d = lag(raw, norm)
    if d:
        print(f"  ⚠ 響度處理後偏移 {d} 個取樣，已校正")
        norm = norm[d:] if d > 0 else np.concatenate([np.zeros((-d, 2), np.float32), norm])
    norm = np.pad(norm, ((0, max(0, total - len(norm))), (0, 0)))[:total]
    i_raw, _ = loudness(work / "dialogue_raw.wav")
    i_norm, tp_norm = loudness(work / "dialogue_norm.wav")
    gain = i_norm - i_raw
    print(f"口白響度 {i_raw:.1f} → {i_norm:.1f} LUFS（約 {gain:+.1f} dB，真峰值 {tp_norm:.1f} dBTP）")

    # 2. 每刀：畫面（v_ part）＋標準化後的口白 → clip_NN.mov
    segs = []
    pos = 0
    for e in tl:
        n = int(e["frames"])
        nb = run([FP, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=nb_frames", "-of", "csv=p=0", e["video_part"]]).stdout.strip()
        if nb.isdigit() and int(nb) != n:
            sys.exit(f"第 {e['n']} 刀影格數不符：timeline {n}、檔案 {nb}")
        out = work / f"clip_{int(e['n']):02d}.mov"
        chunk = norm[pos:pos + n * spf]
        pos += n * spf
        p = subprocess.Popen([FF, "-v", "error", "-y", "-i", e["video_part"], "-f", "s16le", "-ar", str(SR), "-ac", "2", "-i", "-",
                              "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "pcm_s16le", str(out)],
                             stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        _, err = p.communicate((np.clip(chunk, -1, 1) * 32767).astype("<i2").tobytes())
        if p.returncode:
            sys.exit(f"第 {e['n']} 刀封裝失敗：{err.decode(errors='replace')[-400:]}")
        segs.append({"id": f"cut-{int(e['n']):02d}", "src": str(out), "in": 0, "out": n / fps, "volume": 1.0, "reason": e.get("label", "")})
    dur_s = total / SR

    # 3. 音效：原始檔＋音量（gain_db＋口白增益；單一音效峰值不超過 -1 dBFS）
    sfx = []
    for fx in cuts.get("sfx", []):
        x = read_wav(fx["file"])
        start = float(fx["at"])
        use = min(float(fx["dur"]), len(x) / SR) if fx.get("dur") else len(x) / SR
        use = min(use, dur_s - start)
        if use <= 0.02:
            continue
        pk = float(np.max(np.abs(x[:int(use * SR)]))) or 1e-6
        want = float(fx.get("gain_db", 0)) + gain
        vdb = min(want, -1.0 - 20 * math.log10(pk))
        sfx.append(dict(src=str(Path(fx["file"]).resolve()), start=start, duration=use, volume_db=vdb, capped=vdb < want - 0.05,
                        fade_out=min(float(fx.get("fade", 0.05)), use) if fx.get("dur") else 0.0, name=Path(fx["file"]).stem))

    # 4. 模擬 CapCut 混音：峰值超過 -1 dBFS 就全部一起調小
    mix = norm.copy()
    for s in sfx:
        x = read_wav(s["src"])[:int(s["duration"] * SR)] * np.float32(10 ** (s["volume_db"] / 20))
        fo = int(s["fade_out"] * SR)
        if 0 < fo < len(x):
            x[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
        st = int(round(s["start"] * SR))
        x = x[:max(0, len(mix) - st)]
        mix[st:st + len(x)] += x
    peak_db = 20 * math.log10(max(float(np.max(np.abs(mix))), 1e-6))
    trim = max(0.0, peak_db + 1.0)
    if trim:
        mix *= np.float32(10 ** (-trim / 20))
        for s in sfx:
            s["volume_db"] -= trim
        for sg in segs:
            sg["volume"] = round(10 ** (-trim / 20), 4)
    write_wav(work / "capcut_mix_preview.wav", mix)
    i_mix, tp_mix = loudness(work / "capcut_mix_preview.wav")
    print(f"CapCut 混音模擬：{i_mix:.1f} LUFS、真峰值 {tp_mix:.1f} dBTP" + (f"（整體調小 {trim:.1f} dB 避免破音）" if trim else ""))
    for s in sfx:
        print(f"  {s['start']:6.2f}s {s['name']:<26} {s['duration']:.2f}s 音量 {s['volume_db']:+.1f} dB" + ("（限峰值）" if s["capped"] else ""))

    # 5. CapCut 草稿
    cp = {"version": 2, "brief": plan.get("brief", ""), "mode": "short", "theme": a.theme or plan.get("theme", "pov-clean"),
          "output": dict(plan["output"], fit="crop"), "segments": segs,
          "subtitles": plan.get("subtitles", []), "cards": plan.get("cards", []),
          "sfx": [dict(src=s["src"], start=round(s["start"], 4), duration=round(s["duration"], 4), volume=round(10 ** (s["volume_db"] / 20), 4),
                       fade_out=round(s["fade_out"], 3), name=s["name"]) for s in sfx]}
    cpath = work / "capcut_plan.json"
    cpath.write_text(json.dumps(cp, ensure_ascii=False, indent=1), encoding="utf-8")
    cmd = [sys.executable, str(ROOT / "tools" / "export_capcut.py"), str(cpath), "--name", a.name]
    if a.cover:
        cmd += ["--cover", str(Path(a.cover).resolve())]
    for flag in ("replace", "open", "dry_run"):
        if getattr(a, flag):
            cmd.append("--" + flag.replace("_", "-"))
    sys.exit(subprocess.run(cmd).returncode)


if __name__ == "__main__":
    main()
