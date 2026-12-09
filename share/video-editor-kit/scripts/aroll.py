#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
aroll.py — 口播 A-roll 跳剪產線：對鏡頭講話、同一句重拍很多次的素材 → 去 NG、去重複、嘴型零漂移的初稿

子指令（照流程順序）：
  energy  <素材...>                                  算 10ms 音量包絡並快取（cuts / view 共用），印底噪
  islands <素材> [--words tx/words.json]             列出「語音島」（兩段靜音之間的一口氣）＋ 每島聽到的字 → 找重拍、找漏聽
  retx    <素材> --out retx.json [--all] [--prompt 專有名詞]    重轉可疑的島（--all = 每個島），whisper 對重拍素材常只吐第一句
  win     <素材:起:訖>... --out win.json               指定時間窗重聽（確認某個 take 講了什麼）
  view    <素材> <起> <訖>                           ASCII 音量圖（20ms 一格、1 秒一行）→ 數音節、找字與字之間的縫
  sheet   <素材:起:訖>... --out sheet.png            每個 take 抽頭 / 中 / 尾三幀拼表 → 用眼睛挑表情、查道具連續性
  cuts    takes.json --out cuts.json                 用音量包絡精修入出點（snap / tight / min / fixed），對齊幀格線
  build   cuts.json --out aroll.mp4 [--jobs 4]       組裝：（選）punch-in / hflip、影音分開算、-14 LUFS → mp4 + timeline + plan
  cutlist timeline.json --video 名稱.mp4 --out 剪輯清單.md [--title 標題]
  sync    aroll.mp4 aroll_timeline.json              逐刀嘴型檢查（直接轉給 sync_check.py，參數相同）

「素材」參數：絕對路徑，或檔名／不含副檔名的檔名 + --src-dir（takes.json 裡用 src_dir）。
音量包絡快取在 ~/.cache/video-editor-kit/energy（依素材路徑區分；VEK_CACHE 可改），在哪個目錄執行都一樣。
whisper medium 在 CPU 上每聽一段約 20–40 秒：先用 islands / view 縮小範圍，只重聽真的拿不準的。

takes.json（Claude 寫；格式細節見 references/aroll-jumpcut.md）：
{
  "brief": "使用者原話", "src_dir": "/abs/素材資料夾", "fps": 30, "width": 1080, "height": 1920,
  "fade_ms": 10, "tail_fade": 0.3,
  "defaults": {"lead": 0.06, "tail": 0.08, "in_mode": "snap", "out_mode": "snap"},
  "takes": [
    {"label": "HOOK｜第一句", "src": "IMG_0001", "in": 20.12, "out": 21.84},
    {"label": "P1｜第二句", "src": "IMG_0003", "in": 50.56, "out": 51.82, "in_mode": "tight"}
  ]
}
  模式：snap  入點往回找到真正起音（含軟起音）再留 lead；出點找到尾音結束再留 tail；不吃進鄰句
        tight 去氣口：只從「持續有聲」開始（連貫口播、使用者說「通順」時用）；別用在出點，句尾弱音節會被切掉
        min   句中硬切（兩字之間沒停頓）→ ±0.12s 內找能量最低、而且落在幀格線上的點
        fixed 照給的時間
  選用：zoom / cx / cy（punch-in 放大與中心，1.0 = 原始構圖）、speed（0.5–2）、hflip（true = 左右翻轉，前鏡頭鏡像素材用）
  片尾：最後一刀的 tail 會自動加到 ≥ tail_fade + 0.12s，片尾淡出才不會壓到最後一個字
  門檻：預設以底噪約 -65dB 的手機收音調好；energy 印出的 p10 明顯更高（環境吵）時，defaults 加 "auto_db": true
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import _vek  # noqa: E402

import numpy as np  # noqa: E402

FF, FP = _vek.FFMPEG, _vek.FFPROBE
SR_ENV, HOP_S, WIN_S = 16000, 160, 400
HOP, OFF = HOP_S / SR_ENV, (WIN_S / 2) / SR_ENV     # 包絡第 i 格中心 = i*HOP + OFF（0.01, 0.0125）
REF_FLOOR = -65.0                                    # 門檻調校時素材的底噪（p10）
MEDIA_EXT = [".mov", ".MOV", ".mp4", ".MP4", ".m4v", ".mkv", ".webm", ".wav", ".mp3", ".m4a", ".aac"]
CACHE = Path(os.environ.get("VEK_CACHE") or (Path.home() / ".cache" / "video-editor-kit")).expanduser() / "energy"
LONG_WORD = 1.5  # 一個字拉超過這麼久 = whisper 把停頓或重拍吃進去，時間不可信


def run(cmd: list[str]) -> subprocess.CompletedProcess:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(" ".join(map(str, cmd[:6])) + " …\n" + r.stderr[-1500:])
    return r


def resolve_src(src: str, src_dir: str | None) -> Path:
    p = Path(src).expanduser()
    cands = [p] if p.is_absolute() else []
    base = Path(src_dir).expanduser() if src_dir else Path.cwd()
    if not p.is_absolute():
        cands.append(base / p)
    for c in list(cands):
        if not c.suffix:
            cands += [c.with_suffix(e) for e in MEDIA_EXT]
    for c in cands:
        if c.is_file():
            return c.resolve()
    sys.exit(f"找不到素材：{src}（src_dir={src_dir}）")


def probe(path: Path) -> dict:
    r = run([FP, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)])
    d = json.loads(r.stdout)
    v = next((s for s in d.get("streams", []) if s.get("codec_type") == "video"), {})
    a = next((s for s in d.get("streams", []) if s.get("codec_type") == "audio"), None)
    w, h = int(v.get("width", 0)), int(v.get("height", 0))
    rot = next((int(sd["rotation"]) for sd in v.get("side_data_list", []) or [] if "rotation" in sd), 0)
    if abs(rot) in (90, 270):
        w, h = h, w
    rng = v.get("color_range") or ("pc" if str(v.get("pix_fmt", "")).startswith("yuvj") else "tv")
    return {"w": w, "h": h, "range": rng, "transfer": v.get("color_transfer", ""), "has_audio": a is not None,
            "dur": float(d.get("format", {}).get("duration") or 0)}


# ───────────────────────── 音量包絡 ─────────────────────────
def compute_env(path: Path) -> np.ndarray:
    raw = subprocess.run([FF, "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(SR_ENV), "-f", "s16le", "-"],
                         capture_output=True).stdout
    x = np.frombuffer(raw, dtype=np.int16).astype(np.float64) / 32768
    n = max(0, (len(x) - WIN_S) // HOP_S + 1)
    c = np.concatenate([[0.0], np.cumsum(x * x)])
    idx = np.arange(n) * HOP_S
    return (10 * np.log10((c[idx + WIN_S] - c[idx]) / WIN_S + 1e-12)).astype(np.float32)


def env_for(path: Path, cache: Path = CACHE) -> np.ndarray:
    cache.mkdir(parents=True, exist_ok=True)
    f = cache / f"{path.stem}-{hashlib.md5(str(path).encode()).hexdigest()[:6]}.npy"
    if not f.exists() or f.stat().st_mtime < path.stat().st_mtime:
        np.save(f, compute_env(path))
    return np.load(f).astype(np.float64)


def t2i(t: float) -> int:
    return int(round((t - OFF) / HOP))


def i2t(i: int) -> float:
    return i * HOP + OFF


def grid_floor(t: float, fps: int) -> float:
    return round(math.floor(t * fps + 1e-6) / fps, 4)


def grid_ceil(t: float, fps: int) -> float:
    return round(math.ceil(t * fps - 1e-6) / fps, 4)


# ───────────────────────── 切點精修（門檻已依 REF_FLOOR 調好；auto_db 會整組平移）─────────────────────────
class Refiner:
    def __init__(self, e: np.ndarray, shift: float = 0.0):
        self.e, s = e, shift
        self.SOFT, self.SPEECH = -54.0 + s, -46.0 + s         # 軟起音 / 尾音門檻、確定是聲音的門檻
        self.T_ON, self.T_SUS, self.T_BACK, self.T_DECAY = -36.0 + s, -40.0 + s, -50.0 + s, -52.0 + s

    def snap_in(self, t: float, lead: float) -> float:
        e = self.e
        i = max(0, min(t2i(t), len(e) - 1))
        if e[i] < self.SOFT:  # t 落在靜音 → 往後找第一個聲音
            j = i
            while j < len(e) - 1 and e[j] < self.SPEECH and i2t(j) - t < 0.4:
                j += 1
            i = j
        k, back = i, 0
        while k > 0 and e[k - 1] >= self.SOFT and back < 40:  # 最多往回 0.4s 找軟起音
            k -= 1
            back += 1
        onset = i2t(k) - HOP / 2
        p = k - 1  # 前一段聲音的結尾 → 不吃進去
        while p > 0 and e[p] < self.SPEECH and onset - i2t(p) < lead + 0.03:
            p -= 1
        limit = i2t(p) + 0.03 if e[p] >= self.SPEECH else -1.0
        return round(max(onset - lead, limit, 0.0), 3)

    def snap_out(self, t: float, tail: float) -> float:
        e = self.e
        i = max(0, min(t2i(t), len(e) - 1))
        if e[i] < self.SOFT:  # t 落在靜音 → 往回找最後一個聲音
            j = i
            while j > 0 and e[j] < self.SPEECH and t - i2t(j) < 0.4:
                j -= 1
            i = j
        k, fwd = i, 0
        while k < len(e) - 1 and e[k + 1] >= self.SOFT and fwd < 30:  # 尾音最多延 0.3s
            k += 1
            fwd += 1
        offset = i2t(k) + HOP / 2
        q = k + 1
        while q < len(e) - 1 and e[q] < self.SPEECH and i2t(q) - offset < tail + 0.03:
            q += 1
        limit = i2t(q) - 0.03 if e[q] >= self.SPEECH else 1e9
        return round(min(offset + tail, limit), 3)

    def tight_in(self, t: float, lead: float) -> float:
        """去氣口：第一個「持續有聲」的位置（排除換氣、嘴巴聲），只往回留 ≤0.1s 子音起音。"""
        e = self.e
        a, b = max(t2i(t - 0.15), 0), min(t2i(t + 0.6), len(e) - 8)
        k = next((i for i in range(a, b) if e[i] >= self.T_ON and np.mean(e[i:i + 6] >= self.T_SUS) >= 0.83), None)
        if k is None:
            return self.snap_in(t, 0.06)
        j = k
        while j > 0 and e[j - 1] >= self.T_BACK and k - j < 10:
            j -= 1
        return round(max(i2t(j) - HOP / 2 - lead, 0.0), 3)

    def tight_out(self, t: float, tail: float) -> float:
        """去氣口：最後一個持續有聲的位置，往後只留 ≤0.2s 尾音衰減。句尾弱音節可能被當成吐氣 → 出點建議用 snap。"""
        e = self.e
        a, b = min(t2i(t + 0.15), len(e) - 1), max(t2i(t - 0.6), 6)
        k = next((i for i in range(a, b, -1) if e[i] >= self.T_ON and np.mean(e[i - 5:i + 1] >= self.T_SUS) >= 0.83), None)
        if k is None:
            return self.snap_out(t, 0.08)
        j = k
        while j < len(e) - 1 and e[j + 1] >= self.T_DECAY and j - k < 20:
            j += 1
        return round(i2t(j) + HOP / 2 + tail, 3)

    def minimum(self, t: float, win: float = 0.12, fps: int | None = None) -> float:
        e = self.e
        a, b = max(0, t2i(t - win)), min(len(e) - 1, t2i(t + win))
        sm = np.convolve(e[a:b + 1], np.ones(3) / 3, mode="same")
        tm = i2t(a + int(np.argmin(sm)))
        if not fps:
            return round(tm, 3)

        # build 會把切點對齊到幀格線；直接挑谷底兩側能量較低的那條格線，免得被四捨五入推出谷底
        def energy_at(x: float) -> float:
            i = t2i(x)
            return float(np.mean(e[max(i - 1, 0): i + 2]))

        return round(min({math.floor(tm * fps) / fps, math.ceil(tm * fps) / fps}, key=energy_at), 4)


def cmd_cuts(a) -> None:
    tk = json.loads(Path(a.takes).read_text(encoding="utf-8"))
    dflt = tk.get("defaults", {})
    fps = int(tk.get("fps", 30))
    tail_fade = float(tk.get("tail_fade", 0.3))
    cache = Path(a.cache).expanduser() if a.cache else CACHE
    takes, segs = tk["takes"], []
    for idx, s in enumerate(takes):
        s = dict(s)
        src = resolve_src(s["src"], tk.get("src_dir"))
        e = env_for(src, cache)
        shift = 0.0
        if s.pop("auto_db", dflt.get("auto_db", False)):
            shift = float(np.clip(np.percentile(e, 10) - REF_FLOOR, -15, 15))
        R = Refiner(e, shift)
        lead = float(s.pop("lead", dflt.get("lead", 0.06)))
        tail = float(s.pop("tail", dflt.get("tail", 0.08)))
        im = s.pop("in_mode", dflt.get("in_mode", "snap"))
        om = s.pop("out_mode", dflt.get("out_mode", "snap"))
        if im not in ("snap", "tight", "min", "fixed") or om not in ("snap", "tight", "min", "fixed"):
            sys.exit(f"不認得的模式：in_mode={im} out_mode={om}（可用 snap / tight / min / fixed）")
        note = ""
        is_last = idx == len(takes) - 1
        if is_last and om in ("snap", "tight") and tail < tail_fade + 0.12:
            tail = round(tail_fade + 0.12, 3)
            note = f"  ← 最後一刀 tail 自動加到 {tail:.2f}s（片尾淡出 {tail_fade}s 才不會壓到最後一個字）"
        elif is_last and om in ("min", "fixed"):
            note = f"  ← 最後一刀是 {om}：出點後面要留 ≥ {tail_fade + 0.12:.2f}s，不然片尾淡出會壓到最後一個字"
        if om == "tight":
            note += "  ⚠ out_mode=tight 可能切掉句尾弱音節，出點建議用 snap"
        i0, o0 = float(s["in"]), float(s["out"])
        if im == "snap":
            s["in"] = grid_floor(R.snap_in(i0, lead), fps)
        elif im == "tight":
            s["in"] = grid_floor(R.tight_in(i0, lead), fps)
        elif im == "min":
            s["in"] = R.minimum(i0, fps=fps)
        if om == "snap":
            s["out"] = grid_ceil(R.snap_out(o0, tail), fps)
        elif om == "tight":
            s["out"] = grid_ceil(R.tight_out(o0, tail), fps)
        elif om == "min":
            s["out"] = R.minimum(o0, fps=fps)
        print(f"{src.stem} {i0:7.2f}->{s['in']:8.3f} ({im})  {o0:7.2f}->{s['out']:8.3f} ({om})  {s['out'] - s['in']:.2f}s  {s.get('label', '')}{note}")
        segs.append(s)
    out = {k: v for k, v in tk.items() if k not in ("takes", "defaults")}
    out["segments"] = segs
    Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"→ {a.out}  {len(segs)} 段  約 {sum(x['out'] - x['in'] for x in segs):.1f}s")


# ───────────────────────── 組裝 ─────────────────────────
def stream_dur(path: Path, kind: str) -> float:
    r = run([FP, "-v", "error", "-select_streams", f"{kind}:0", "-show_entries", "stream=duration", "-of", "csv=p=0", str(path)])
    return float(r.stdout.strip() or 0)


def cmd_build(a) -> None:
    cl = json.loads(Path(a.cuts).read_text(encoding="utf-8"))
    fps = int(cl.get("fps", 30))
    W, H = int(cl.get("width", 1080)), int(cl.get("height", 1920))
    SR = 48000
    fade = float(cl.get("fade_ms", 10)) / 1000.0
    tail = float(cl.get("tail_fade", 0.3))
    out = Path(a.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    parts = Path(a.parts).resolve() if a.parts else out.parent / (out.stem + "_parts")
    parts.mkdir(parents=True, exist_ok=True)
    spf = SR // fps  # 每幀樣本數（30fps → 1600）

    def q(t: float) -> float:  # 入出點對齊到幀格線 → 每段剛好整數幀，影音各自精準
        return round(float(t) * fps) / fps

    info: dict[str, dict] = {}
    jobs = []
    for i, s in enumerate(cl["segments"], 1):
        src = resolve_src(s["src"], cl.get("src_dir"))
        if str(src) not in info:
            info[str(src)] = probe(src)
            if info[str(src)]["transfer"] in ("arib-std-b67", "smpte2084"):
                print(f"  [HDR] {src.name} 是 HDR（{info[str(src)]['transfer']}）→ 自動 tonemap 成 SDR bt709")
        pi = info[str(src)]
        tin, tout = q(s["in"]), q(s["out"])
        spd = float(s.get("speed", 1.0))
        n = int(round((tout - tin) * fps / spd))
        od = n / fps
        z, cx, cy = float(s.get("zoom", 1.0)), float(s.get("cx", 0.5)), float(s.get("cy", 0.5))
        hflip = bool(s.get("hflip", False))
        vf = []
        if pi["transfer"] in ("arib-std-b67", "smpte2084"):
            vf.append("zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p")
        if z > 1.0001:  # punch-in：裁切放大（保持輸出比例）
            cw = int(round(pi["w"] / z / 2) * 2)
            ch = min(int(round(cw * H / W / 2) * 2), pi["h"])
            x = int(round(min(max(cx * pi["w"] - cw / 2, 0), pi["w"] - cw)))
            y = int(round(min(max(cy * pi["h"] - ch / 2, 0), pi["h"] - ch)))
            vf.append(f"crop={cw}:{ch}:{x}:{y}")
        rng = ":in_range=pc" if pi["range"] == "pc" else ""
        vf.append(f"scale={W}:{H}:flags=lanczos{rng}:out_range=tv")
        if hflip:
            vf.append("hflip")
        if spd != 1.0:
            vf.append(f"setpts=(PTS-STARTPTS)/{spd}")
        vf += [f"fps={fps}", "setsar=1", "format=yuv420p"]
        af = f"aresample={SR},aformat=channel_layouts=stereo" + (f",atempo={spd}" if spd != 1.0 else "")
        af += (f",apad=whole_dur={od:.6f},atrim=0:{od:.6f}"
               f",afade=t=in:st=0:d={fade:.3f},afade=t=out:st={max(od - fade, 0):.6f}:d={fade:.3f}")  # 10ms 微淡入淡出：跳剪不爆音
        key = hashlib.md5(json.dumps([str(src), tin, tout, z, cx, cy, spd, hflip, fade, a.crf, W, H, "vek2"]).encode()).hexdigest()[:8]
        pv, pa = parts / f"p{i:03d}_{key}.mov", parts / f"p{i:03d}_{key}.wav"
        seek = ["-ss", f"{tin:.4f}", "-t", f"{(tout - tin) + 0.4:.4f}", "-i", str(src)]
        vcmd = [FF, "-v", "error", "-y", *seek, "-map", "0:v:0", "-an", "-vf", ",".join(vf),
                "-c:v", "libx264", "-preset", "medium", "-crf", str(a.crf), "-profile:v", "high", "-pix_fmt", "yuv420p",
                "-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                "-frames:v", str(n), str(pv)]
        if pi["has_audio"]:
            acmd = [FF, "-v", "error", "-y", *seek, "-map", "0:a:0", "-vn", "-af", af, "-c:a", "pcm_s16le", "-ar", str(SR), str(pa)]
        else:
            acmd = [FF, "-v", "error", "-y", "-f", "lavfi", "-t", f"{od:.6f}", "-i", f"anullsrc=r={SR}:cl=stereo", "-c:a", "pcm_s16le", str(pa)]
        jobs.append(dict(i=i, seg=s, src=src, tin=tin, tout=tout, od=od, n=n, pv=pv, pa=pa, vcmd=vcmd, acmd=acmd, spd=spd))

    def render(j):
        if a.force or not j["pv"].exists():
            run(j["vcmd"])
        if a.force or not j["pa"].exists():
            run(j["acmd"])
        return j

    with ThreadPoolExecutor(max_workers=a.jobs) as ex:
        for j in ex.map(render, jobs):
            print(f"  ✓ p{j['i']:03d} {j['src'].stem} {j['tin']:.3f}-{j['tout']:.3f} ({j['od']:.2f}s) {j['seg'].get('label', '')}", flush=True)

    # ⚠️ 影像與音訊分開算：同一個輸出用 -frames:v 收尾時，音訊最後幾 ms 會被截掉（每段短 1–21ms），
    #    串接後累積成 0.4s 的嘴型漂移。分開輸出後每段影像 n 幀、音訊 n×spf 樣本，零漂移。
    lst = parts / "list_v.txt"
    lst.write_text("".join(f"file '{j['pv']}'\n" for j in jobs), encoding="utf-8")
    vcat = parts / "video.mov"
    run([FF, "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(vcat)])
    acat = parts / "audio.wav"
    with wave.open(str(acat), "wb") as wo:
        wo.setnchannels(2)
        wo.setsampwidth(2)
        wo.setframerate(SR)
        for j in jobs:
            with wave.open(str(j["pa"]), "rb") as wi:
                assert wi.getframerate() == SR and wi.getnchannels() == 2 and wi.getsampwidth() == 2, j["pa"]
                need = j["n"] * spf
                data = wi.readframes(need)
                have = len(data) // 4
                if have != need:
                    print(f"  ! p{j['i']:03d} 音訊 {have} ≠ {need} 樣本 → 補齊")
                    data = data[: need * 4] + b"\x00" * (4 * max(0, need - have))
                wo.writeframes(data)
    total = sum(j["n"] for j in jobs) / fps

    # 音訊後製：高通 + 輕壓縮 + 兩段式 loudnorm（先量測、再線性正規化到 -14 LUFS）+ 片尾淡出
    pre = "highpass=f=70,acompressor=threshold=-30dB:ratio=2.5:attack=8:release=150:makeup=1"
    r = subprocess.run([FF, "-hide_banner", "-nostats", "-i", str(acat), "-af", f"{pre},loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json",
                        "-f", "null", "-"], capture_output=True, text=True)
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr)
    if m:
        lj = json.loads(m.group(0))
        ln = (f"loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={lj['input_i']}:measured_TP={lj['input_tp']}:"
              f"measured_LRA={lj['input_lra']}:measured_thresh={lj['input_thresh']}:offset={lj['target_offset']}:linear=true")
    else:
        ln = "loudnorm=I=-14:TP=-1.5:LRA=11"
    run([FF, "-v", "error", "-y", "-i", str(vcat), "-i", str(acat), "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
         "-af", f"{pre},{ln},aresample={SR},afade=t=out:st={max(total - tail, 0):.3f}:d={tail:.3f}",
         "-c:a", "aac", "-b:a", "192k", "-ar", str(SR), "-movflags", "+faststart", str(out)])

    # 時間軸（剪輯清單 / sync 用）+ EditPlan（指回原始素材；可接 render_plan 上字幕或 export_capcut，但不含 punch-in）
    t, timeline, segs = 0.0, [], []
    for j in jobs:
        s = j["seg"]
        timeline.append({"n": j["i"], "tl_start": round(t, 3), "tl_end": round(t + j["od"], 3), "src": j["src"].name,
                         "src_path": str(j["src"]), "in": j["tin"], "out": j["tout"], "zoom": s.get("zoom", 1.0),
                         "speed": j["spd"], "fps": fps, "label": s.get("label", "")})
        seg = {"id": f"seg-{j['i']:03d}", "src": str(j["src"]), "in": j["tin"], "out": j["tout"], "transition": "cut",
               "speed": j["spd"], "volume": 1, "reason": f"{s.get('label', '')}｜zoom {s.get('zoom', 1.0)}"}
        if s.get("hflip"):
            seg["hflip"] = True
        segs.append(seg)
        t += j["od"]
    (out.parent / (out.stem + "_timeline.json")).write_text(json.dumps(timeline, ensure_ascii=False, indent=1), encoding="utf-8")
    g = np.gcd(W, H)
    plan = {"version": 2, "brief": cl.get("brief", ""), "mode": "short" if total <= 60 else "long", "theme": cl.get("theme", "podcast-clean"),
            "output": {"aspect": f"{W // g}:{H // g}" if f"{W // g}:{H // g}" in ("9:16", "16:9", "1:1") else "9:16",
                       "width": W, "height": H, "fps": fps, "fit": "crop"},
            "segments": segs, "subtitles": [], "cards": []}
    (out.parent / (out.stem + "_plan.json")).write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    for e in timeline:
        print(f"{e['tl_start']:7.2f}-{e['tl_end']:7.2f}  {e['src']:<14} {e['in']:7.2f}-{e['out']:7.2f}  z{e['zoom']:<5} {e['label']}")
    vd, ad = stream_dur(out, "v"), stream_dur(out, "a")
    print(json.dumps({"out": str(out), "segments": len(jobs), "duration_s": round(total, 3), "video_s": vd, "audio_s": ad,
                      "next": f"sync_check.py {out.name} {out.stem}_timeline.json"}, ensure_ascii=False))


# ───────────────────────── 剪輯清單 ─────────────────────────
def tc(t: float) -> str:
    m, s = divmod(max(t, 0.0), 60)
    return f"{int(m):02d}:{s:05.2f}"


def cmd_cutlist(a) -> None:
    tl = json.loads(Path(a.timeline).read_text(encoding="utf-8"))
    total = tl[-1]["tl_end"]
    title = a.title or f"{Path(a.video).stem} 剪輯清單"
    lines = [f"# {title}", "",
             f"- 成片：`{a.video}`｜{tl[0].get('fps', 30)}fps｜{tc(total)}（{total:.1f} 秒）｜{len(tl)} 刀",
             "- 「取景」= 該刀的 punch-in 放大倍率（原始 = 未放大）；每一刀都對得回素材檔與入出點", ""]
    section = None
    for e in tl:
        sec, _, text = e["label"].partition("｜")
        if not text:
            sec, text = "段落", e["label"]
        if sec != section:
            section = sec
            lines += ["", f"## {sec}", "", "| # | 成片時間 | 素材 | 素材入點 → 出點 | 取景 | 內容 |", "|---|---|---|---|---|---|"]
        z = float(e.get("zoom", 1.0))
        lines.append(f"| {e['n']:02d} | {tc(e['tl_start'])} – {tc(e['tl_end'])} | {e['src']} | {tc(e['in'])} → {tc(e['out'])} | "
                     f"{'原始' if z <= 1.0001 else f'放大 {z:.2f}×'} | {text} |")
    Path(a.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(a.out)


# ───────────────────────── 素材盤點 / 聽寫 ─────────────────────────
def silences(path: Path, noise: str, d: float) -> list[tuple[float, float]]:
    r = subprocess.run([FF, "-hide_banner", "-nostats", "-i", str(path), "-vn", "-af", f"silencedetect=noise={noise}:d={d}", "-f", "null", "-"],
                       capture_output=True, text=True, errors="replace")
    st = [float(x) for x in re.findall(r"silence_start: ([-0-9.]+)", r.stderr)]
    en = [float(x) for x in re.findall(r"silence_end: ([-0-9.]+)", r.stderr)]
    return list(zip(st, en + [float("inf")] * (len(st) - len(en))))


def islands_of(path: Path, noise: str, d: float) -> list[tuple[float, float]]:
    dur = probe(path)["dur"]
    out, t = [], 0.0
    for s0, s1 in silences(path, noise, d):
        if s0 > t + 0.05:
            out.append((max(t, 0.0), s0))
        t = min(s1, dur)
    if t < dur - 0.05:
        out.append((t, dur))
    return out


def load_words(p: str | None) -> list:
    return json.loads(Path(p).read_text(encoding="utf-8")) if p and Path(p).exists() else []


def island_status(s0: float, s1: float, words: list) -> tuple[list, float, str]:
    """這個島聽到哪些字、每秒幾字、可不可疑（空字串 = 正常）。拉太長的字不算。"""
    ws = [w for w in words if w[1] - w[0] <= LONG_WORD and s0 - 0.25 <= (w[0] + w[1]) / 2 <= s1 + 0.25]
    dur = s1 - s0
    cps = len(re.sub(r"\s", "", "".join(w[2] for w in ws))) / max(dur, 0.3)
    if not ws:
        return ws, cps, "沒有字 → 漏聽"
    if dur >= 0.8 and cps < 2.0:
        return ws, cps, f"每秒只有 {cps:.1f} 字（正常口播 4–6 字）→ 可能是重拍被漏聽"
    return ws, cps, ""


def cmd_islands(a) -> None:
    src = resolve_src(a.src, a.src_dir)
    words = load_words(a.words)
    isl = islands_of(src, a.noise, a.min_sil)
    print(f"## {src.name}（{len(isl)} 個語音島；noise={a.noise} min_sil={a.min_sil}s）")
    rows, suspicious = [], 0
    for s0, s1 in isl:
        ws, cps, flag = island_status(s0, s1, words)
        suspicious += bool(flag)
        rows.append({"a": round(s0, 2), "b": round(s1, 2), "text": "".join(w[2] for w in ws), "chars_per_s": round(cps, 1), "suspicious": flag or None})
        print(f"[{s0:7.2f}-{s1:7.2f}] {' '.join(f'{w[2]}{w[0]:.2f}' for w in ws)}" + (f"（{flag}）" if flag else ""))
    long_words = [w for w in words if w[1] - w[0] > LONG_WORD]
    if long_words:
        print(f"時間不可靠的字（一個字拉超過 {LONG_WORD} 秒，沒算進任何島）：" + " ".join(f"{w[2]}[{w[0]:.2f}-{w[1]:.2f}]" for w in long_words[:20]))
    print(f"可疑島 {suspicious}/{len(isl)}" + ("；用 retx 重轉（預設只轉可疑的島）" if suspicious else ""))
    if a.json:
        Path(a.json).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")


def whisper_model(name: str):
    try:
        import whisper
    except ImportError:
        sys.exit("找不到 whisper：用 doctor.py 印出的 PY 執行，或跑 bash scripts/setup.sh")
    return whisper, whisper.load_model(name)


PROMPT_BASE = "以下是台灣繁體中文的口白。"
LOOP = re.compile(r"(.{2,8}?)\1{3,}|(.)\2{5,}")


def hallucination(text: str, prompt_used: str | None) -> str:
    """回傳幻覺原因（空字串 = 看起來正常）。短窗常見：同一小段一直重複、把提示詞吐回來。"""
    t = re.sub(r"[\s,，。、!！?？:：;；]", "", text)
    if not t:
        return ""
    if LOOP.search(t):
        return "同一段重複"
    if prompt_used:
        if "口白" in t or "繁體中文" in t or "內容提到" in t:
            return "吐回提示詞"
        parts = [p for p in re.split(r"[、，,。：:；;\s]+", prompt_used.replace(PROMPT_BASE, "").replace("內容提到", "")) if len(p) >= 2]
        if parts and sum(p in t for p in parts) >= max(2, (len(parts) + 1) // 2):
            return "吐回提示詞"
    return ""


def transcribe_slice(whisper, model, audio, t0: float, t1: float, prompt: str, min_len: float = 2.0) -> dict:
    """聽一小段：太短就前後補到 min_len；溫度逐步放寬；有幻覺就拿掉提示詞重聽，還是可疑就標 unreliable。"""
    dur = len(audio) / 16000
    w0, w1 = t0, t1
    if t1 - t0 < min_len:
        c = (t0 + t1) / 2
        w0, w1 = max(0.0, c - min_len / 2), min(dur, c + min_len / 2)
    seg = audio[int(w0 * 16000):int(w1 * 16000)]
    reason, text, ws = "", "", []
    for ip in (PROMPT_BASE + (f"內容提到：{prompt}" if prompt else ""), None):
        r = model.transcribe(seg, language="zh", word_timestamps=True, condition_on_previous_text=False, fp16=False,
                             temperature=(0.0, 0.2, 0.4, 0.6), compression_ratio_threshold=2.2, logprob_threshold=-1.0,
                             no_speech_threshold=0.6, initial_prompt=ip)
        ws = [[round(x["start"] + w0, 2), round(x["end"] + w0, 2), x["word"].strip()] for s in r["segments"] for x in (s.get("words") or [])]
        text = "".join(s["text"] for s in r["segments"]).strip()
        reason = hallucination(text, ip)
        if not reason:
            break
    try:
        from transcribe import to_tw  # 簡→台灣繁體（node + opencc-js；不在就原樣）
        conv = to_tw([text] + [w[2] for w in ws])
        text, ws = conv[0], [[w[0], w[1], c] for w, c in zip(ws, conv[1:])]
    except Exception:
        pass
    if not text.strip() and not reason:
        reason = "沒聽出任何字（可能是靜音，或幻覺被擋掉）"
    in_win = "".join(w[2] for w in ws if t0 - 0.05 <= (w[0] + w[1]) / 2 <= t1 + 0.05)
    return {"text": text, "in_window": in_win, "words": ws,
            "padded": [round(w0, 2), round(w1, 2)] if (w0, w1) != (t0, t1) else None, "unreliable": reason or None}


def cmd_retx(a) -> None:
    src = resolve_src(a.src, a.src_dir)
    words = load_words(a.words)
    todo = []
    for s0, s1 in islands_of(src, a.noise, a.min_sil):
        if s1 - s0 < 0.35:
            continue
        _, _, flag = island_status(s0, s1, words)
        if a.all or flag or not words:
            todo.append((s0, s1))
    if not todo:
        print("沒有可疑的島（要全部重轉加 --all）")
        Path(a.out).write_text("[]", encoding="utf-8")
        return
    print(f"重轉 {len(todo)} 個島（每個約 20–40 秒）…", flush=True)
    whisper, model = whisper_model(a.model)
    audio = whisper.load_audio(str(src))
    dur = len(audio) / 16000
    out = []
    for s0, s1 in todo:
        r = transcribe_slice(whisper, model, audio, max(0.0, s0 - 0.25), min(dur, s1 + 0.25), a.prompt)
        out.append({"file": src.name, "a": round(s0, 2), "b": round(s1, 2), **r})
        warn = f"  ⚠ 可能是幻覺（{r['unreliable']}）→ 不要採用，用 view 數音節確認" if r["unreliable"] else ""
        print(f"[{s0:7.2f}-{s1:7.2f}] {r['text']}{warn}", flush=True)
    Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    bad = sum(1 for x in out if x["unreliable"])
    print(f"→ {a.out}（{len(out)} 島" + (f"，{bad} 島可疑" if bad else "") + "）")


def parse_win(spec: str, src_dir: str | None) -> tuple[Path, float, float]:
    name, t0, t1 = spec.rsplit(":", 2)
    return resolve_src(name, src_dir), float(t0), float(t1)


def cmd_win(a) -> None:
    whisper, model = whisper_model(a.model)
    cache, res = {}, []
    for spec in a.windows:
        src, t0, t1 = parse_win(spec, a.src_dir)
        if str(src) not in cache:
            cache[str(src)] = whisper.load_audio(str(src))
        r = transcribe_slice(whisper, model, cache[str(src)], t0, t1, a.prompt)
        res.append({"win": spec, **r})
        extra = []
        if r["padded"]:
            extra.append(f"窗太短，前後補到 {r['padded'][0]}–{r['padded'][1]} 再聽；窗內的字：{r['in_window'] or '（無）'}")
        if r["unreliable"]:
            extra.append(f"⚠ 可能是幻覺（{r['unreliable']}）→ 不要採用，改用 view 數音節")
        print(f"\n{spec} => {r['text']}" + "".join(f"\n   {x}" for x in extra) + "\n   " +
              " ".join(f"{x[2]}[{x[0]:.2f}-{x[1]:.2f}]" for x in r["words"]), flush=True)
    Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")


VIEW_LEVELS = ((-58, " "), (-54, "."), (-46, ":"), (-40, "-"), (-36, "="), (-26, "#"))
VIEW_LEGEND = ("每格 20ms（dB，跟 cuts 的門檻對齊）：' ' '.' 靜音（< -54，snap 視為沒聲音）｜':' 軟起音/尾音（-54～-46）｜"
               "'-' 有聲（-46～-40）｜'=' 持續有聲（-40～-36）｜'#' tight 起音門檻以上（-36～-26）｜'@' 大聲；一團 # @ 約等於一個字")


def cmd_view(a) -> None:
    src = resolve_src(a.src, a.src_dir)
    e = env_for(src, Path(a.cache).expanduser() if a.cache else CACHE)

    def lvl(v: float) -> str:
        for th, ch in VIEW_LEVELS:
            if v < th:
                return ch
        return "@"

    print(f"# {src.name} {a.t0}-{a.t1}\n# {VIEW_LEGEND}")
    t = float(a.t0)
    while t < float(a.t1) - 1e-6:
        row = ""
        for k in range(50):
            i0 = t2i(t + k * 0.02)
            seg = e[max(i0, 0):max(i0 + 2, 1)]
            row += lvl(float(seg.max())) if len(seg) else " "
        print(f"{t:7.2f} |{row}|")
        t += 1.0


def cmd_sheet(a) -> None:
    from PIL import Image, ImageDraw
    tw = a.thumb_w
    rows, th = [], None
    with tempfile.TemporaryDirectory(prefix="vek_sheet_") as tmp:
        for spec in a.takes:
            src, t0, t1 = parse_win(spec, a.src_dir)
            ims = []
            for k, t in enumerate((t0 + 0.25, (t0 + t1) / 2, max(t0, t1 - 0.2))):
                p = Path(tmp) / f"{len(rows)}_{k}.png"
                run([FF, "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", str(src), "-frames:v", "1", "-vf", f"scale={tw}:-2", str(p)])
                im = Image.open(p).convert("RGB")
                th = th or im.height
                ims.append(im.resize((tw, th)))
            rows.append((f"{src.stem} {t0:.2f}-{t1:.2f}", ims))
    per, block = 3, tw * 3
    sheet = Image.new("RGB", (block * min(per, len(rows)), th * ((len(rows) + per - 1) // per)), "black")
    d = ImageDraw.Draw(sheet)
    font = _vek.ui_font(18)
    for i, (lab, ims) in enumerate(rows):
        x0, y0 = (i % per) * block, (i // per) * th
        for k, im in enumerate(ims):
            sheet.paste(im, (x0 + k * tw, y0))
        d.rectangle([x0, y0, x0 + block - 1, y0 + 24], fill=(0, 0, 0))
        d.text((x0 + 6, y0 + 2), lab, fill=(255, 230, 0), font=font)
        d.rectangle([x0, y0, x0 + block - 1, y0 + th - 1], outline=(255, 255, 255))
    sheet.save(a.out)
    print(a.out, sheet.size)


def cmd_energy(a) -> None:
    cache = Path(a.cache).expanduser() if a.cache else CACHE
    for s in a.srcs:
        src = resolve_src(s, a.src_dir)
        e = env_for(src, cache)
        p5, p10, p50, p90, p99 = np.percentile(e, [5, 10, 50, 90, 99])
        hint = "" if p10 < REF_FLOOR + 7 else "  ← 底噪偏高：takes.json defaults 加 \"auto_db\": true"
        print(f"{src.name} frames={len(e)} p5={p5:.1f} p10(底噪)={p10:.1f} p50={p50:.1f} p90={p90:.1f} p99={p99:.1f}{hint}")


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == "sync":  # 整段轉給 sync_check.py（含 --help）
        sys.exit(subprocess.call([sys.executable, str(HERE / "sync_check.py"), *sys.argv[2:]]))
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add(name, fn):
        p = sub.add_parser(name)
        p.set_defaults(fn=fn)
        return p

    p = add("energy", cmd_energy)
    p.add_argument("srcs", nargs="+"); p.add_argument("--src-dir"); p.add_argument("--cache")
    p = add("islands", cmd_islands)
    p.add_argument("src"); p.add_argument("--src-dir"); p.add_argument("--words")
    p.add_argument("--noise", default="-38dB"); p.add_argument("--min-sil", type=float, default=0.3); p.add_argument("--json")
    p = add("retx", cmd_retx)
    p.add_argument("src"); p.add_argument("--src-dir"); p.add_argument("--out", required=True)
    p.add_argument("--words", help="整段轉錄的 words.json；沒給就每個島都轉")
    p.add_argument("--all", action="store_true", help="每個島都重轉（預設只轉可疑的島）")
    p.add_argument("--prompt", default="", help="只放真的會出現的專有名詞；不知道就不要帶")
    p.add_argument("--model", default="medium"); p.add_argument("--noise", default="-38dB"); p.add_argument("--min-sil", type=float, default=0.3)
    p = add("win", cmd_win)
    p.add_argument("windows", nargs="+"); p.add_argument("--src-dir"); p.add_argument("--out", required=True)
    p.add_argument("--prompt", default=""); p.add_argument("--model", default="medium")
    p = add("view", cmd_view)
    p.add_argument("src"); p.add_argument("t0"); p.add_argument("t1"); p.add_argument("--src-dir"); p.add_argument("--cache")
    p = add("sheet", cmd_sheet)
    p.add_argument("takes", nargs="+"); p.add_argument("--src-dir"); p.add_argument("--out", required=True)
    p.add_argument("--thumb-w", type=int, default=216)
    p = add("cuts", cmd_cuts)
    p.add_argument("takes"); p.add_argument("--out", required=True); p.add_argument("--cache")
    p = add("build", cmd_build)
    p.add_argument("cuts"); p.add_argument("--out", required=True); p.add_argument("--parts")
    p.add_argument("--jobs", type=int, default=4); p.add_argument("--force", action="store_true")
    p.add_argument("--crf", type=int, default=16, help="16 = 中間檔畫質（還要上字幕 / 進 CapCut）；要直接發佈用 20")
    p = add("cutlist", cmd_cutlist)
    p.add_argument("timeline"); p.add_argument("--video", required=True); p.add_argument("--out", required=True); p.add_argument("--title")
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
