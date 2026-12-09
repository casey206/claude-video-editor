#!/usr/bin/env python3
"""
tools/build_aroll.py — A-roll 建構器（短影音產線的畫面主力）

逐段：水平校正（roll）＋梯形校正（垂直線變平行）＋放大／推近／拉遠＋主體置中 → 幀精準影像段＋樣本精準音訊段 → 串接 → 混音效
  · 每一幀只做一次 cv2.warpPerspective（Lanczos）：原圖 →(中心化)→ 逆時針轉 roll → 梯形 → 以主體為中心縮放 → 輸出畫布
    （先 crop 再 scale 再 rotate 會重複取樣、變糊；ffmpeg crop 的 w/h 表達式只在初始化算一次，做不出推近）
  · 自動檢查輸出四角／四邊中點都落在原圖內（不露黑邊）；不夠就把中心往中間拉、再不夠加大倍率；
    置中優先：中心被拉走 >0.025 時自動加大倍率直到主體能放正中（上限 max_zoom）
  · 快取：檔名 = 內容雜湊（v_<hash>.mov / a_<hash>.wav，不含段落編號）→ 刪段、插段、改字幕後其他段直接沿用
  · 影像與音訊分開輸出：每段幀數 = 樣本數/1600 → 串接零漂移（同一條 ffmpeg 用 -frames:v 會截掉音訊尾巴、累積成嘴型漂移）

cuts.json（通常由 tools/make_edit.py 產生）:
{
  "src_dir": "/abs/01_素材", "fps": 30, "fade_ms": 12, "crf": 14, "output": {"width": 1080, "height": 1920},
  "clips": {"IMG_3861": {"roll": 0.4, "k": 0.0066, "ks": 0.6}},          # tools/level_measure.py 量出來的；沒有＝不校正
  "segments": [{"src": "IMG_3861", "in": 84.1, "out": 86.7, "zoom": 1.15, "zoom_to": 1.28, "ease": "inout|out|punch|linear",
                "zoom_start": 0.0, "zoom_dur": null, "max_zoom": 1.45, "cx": 0.5, "cy": 0.42,
                "gain_db": 0, "gain_ranges": [[素材t0, 素材t1, dB]], "mute": false, "label": "…",
                "audio": {"src": "IMG_3870", "in": 12.4}}],                              # 聲音改從別支／別的時間取（長度照這一段）：口白不斷、畫面切 B-roll
  "sfx": [{"file": "/abs/pop.wav", "at": 12.3, "gain_db": -14, "dur": 1.2, "fade": 0.3}]     # at＝成片時間；dur 只取前幾秒
}
  zoom：1.0＝剛好填滿輸出畫布；cx, cy：想放在畫面正中央的點（原圖 0–1，例如臉）；zoom_to：段內動態縮放（zoom → zoom_to）
    /usr/bin/python3 tools/build_aroll.py work/v1/cuts.json --out out/aroll_v1.mov [--jobs 4] [--force]
輸出：aroll_v1.mov（H.264 crf14＋PCM）、aroll_v1.timeline.json、aroll_v1_parts/（快取，可刪）
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import subprocess
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
FF = str(ROOT / "kit" / "bin" / "ffmpeg")
FP = str(ROOT / "kit" / "bin" / "ffprobe")
SR = 48000
EXTS = (".mov", ".MOV", ".mp4", ".MP4", ".m4v", ".M4V")


def ease(name: str, u: float) -> float:
    u = min(1.0, max(0.0, u))
    if name == "linear":
        return u
    if name == "out":
        return 1 - (1 - u) ** 3
    if name == "punch":
        return 1 - (1 - u) ** 5
    return -(math.cos(math.pi * u) - 1) / 2  # inout


def base_matrix(roll: float, k: float, ks: float, Ws: int, Hs: int) -> np.ndarray:
    """原圖像素 → 水平校正後的中心化座標。roll：度（正＝內容看起來順時針歪 → 逆時針轉回）；k：度/px；ks：梯形校正比例（0.6 自然）"""
    th = math.radians(roll)
    c, s = math.cos(th), math.sin(th)
    Tc = np.array([[1, 0, -Ws / 2], [0, 1, -Hs / 2], [0, 0, 1]], float)
    R = np.array([[c, s, 0], [-s, c, 0], [0, 0, 1]], float)  # 影像座標（y 向下）逆時針轉
    G = np.array([[1, 0, 0], [0, 1, 0], [0, -ks * k * math.pi / 180, 1]], float)  # y' 分母 1+g·y：讓往下（或往上）收的垂直線變平行
    return G @ R @ Tc


def full_matrix(B: np.ndarray, Z: float, cx: float, cy: float, Ws: int, Hs: int, W: int, H: int) -> np.ndarray:
    """以原圖 (cx, cy) 為中心、放大 Z（1.0＝剛好填滿輸出畫布）→ 輸出畫布座標"""
    p = B @ np.array([cx * Ws, cy * Hs, 1.0])
    p = p[:2] / p[2]
    S = max(W / Ws, H / Hs) * Z
    T = np.array([[S, 0, W / 2 - S * p[0]], [0, S, H / 2 - S * p[1]], [0, 0, 1]], float)
    return T @ B


def valid(M: np.ndarray, Ws: int, Hs: int, W: int, H: int) -> bool:
    inv = np.linalg.inv(M)
    for px, py in ((0, 0), (W - 1, 0), (0, H - 1), (W - 1, H - 1), (W / 2, 0), (W / 2, H - 1), (0, H / 2), (W - 1, H / 2)):
        q = inv @ np.array([px, py, 1.0])
        q = q[:2] / q[2]
        if not (-0.25 <= q[0] <= Ws - 0.75 and -0.25 <= q[1] <= Hs - 0.75):
            return False
    return True


def safe_framing(B, Z, cx, cy, Ws, Hs, W, H):
    """回傳不露黑邊的 (Z, cx, cy)：先把中心往畫面中心拉，還不行就加大 Z"""
    z = Z
    while z < 3.0:
        best = None
        for tx in np.linspace(1, 0, 21):
            for ty in np.linspace(1, 0, 21):
                x = 0.5 + tx * (cx - 0.5)
                y = 0.5 + ty * (cy - 0.5)
                if valid(full_matrix(B, z, x, y, Ws, Hs, W, H), Ws, Hs, W, H):
                    d = (1 - tx) ** 2 + (1 - ty) ** 2
                    if best is None or d < best[0]:
                        best = (d, x, y)
            if best is not None and best[0] == 0:
                break
        if best:
            return round(z, 3), best[1], best[2]
        z += 0.005
    raise RuntimeError("找不到不露黑邊的取景")


def probe_display(media: str) -> dict:
    """顯示方向的寬高（套用 rotation）、是否全彩域（iPhone yuvj420p）、transfer（HDR 判斷）、時長"""
    r = subprocess.run([FP, "-v", "error", "-select_streams", "v:0", "-show_streams", "-show_format", "-of", "json", media], capture_output=True, text=True, check=True)
    info = json.loads(r.stdout)
    st = info["streams"][0]
    w, h = int(st["width"]), int(st["height"])
    rot = next((int(sd["rotation"]) for sd in st.get("side_data_list", []) or [] if "rotation" in sd), 0)
    if "rotate" in (st.get("tags") or {}):
        rot = int(st["tags"]["rotate"])
    if abs(rot) % 180 == 90:
        w, h = h, w
    full = str(st.get("pix_fmt", "")).startswith("yuvj") or st.get("color_range") == "pc"
    return {"w": w, "h": h, "full_range": full, "transfer": st.get("color_transfer", ""), "duration": float(info["format"].get("duration", 0) or 0)}


def resolve(src: str, src_dir) -> str:
    p = Path(src)
    if p.is_absolute():
        return str(p)
    base = Path(src_dir or ".")
    if p.suffix:
        return str(base / p)
    for ext in EXTS:
        if (base / (src + ext)).exists():
            return str(base / (src + ext))
    raise FileNotFoundError(f"找不到素材 {src}（src_dir={base}）")


def run(cmd):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(" ".join(map(str, cmd[:8])) + " …\n" + r.stderr[-1500:])
    return r


def build(a):
    cl = json.loads(Path(a.cuts).read_text(encoding="utf-8"))
    fps = int(cl.get("fps", 30))
    spf = SR // fps
    W = int(cl.get("output", {}).get("width", 1080))
    H = int(cl.get("output", {}).get("height", 1920))
    fade = float(cl.get("fade_ms", 12)) / 1000
    crf = int(cl.get("crf", 14))
    out = Path(a.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    parts = out.parent / (out.stem + "_parts")
    parts.mkdir(exist_ok=True)
    q = lambda t: round(float(t) * fps) / fps  # noqa: E731
    clips = cl.get("clips", {})
    probes, jobs, warned = {}, [], set()
    for i, s in enumerate(cl["segments"], 1):
        src = resolve(s["src"], cl.get("src_dir"))
        name = Path(src).stem
        if src not in probes:
            probes[src] = probe_display(src)
        pr = probes[src]
        Ws, Hs = pr["w"], pr["h"]
        if pr["transfer"] in ("arib-std-b67", "smpte2084") and src not in warned:
            print(f"  ⚠ {name} 是 HDR（{pr['transfer']}）：直接剪會偏灰，先轉 SDR BT.709", flush=True)
            warned.add(src)
        c = clips.get(name, {})
        roll, k, ks = float(c.get("roll", 0.0)), float(c.get("k", 0.0)), float(c.get("ks", 0.0))
        tin, tout = q(s["in"]), q(s["out"])
        n = int(round((tout - tin) * fps))
        od = n / fps
        B = base_matrix(roll, k, ks, Ws, Hs)
        z0 = float(s.get("zoom", 1.0))
        z1 = float(s.get("zoom_to", z0))
        want_cx, want_cy = float(s.get("cx", 0.5)), float(s.get("cy", 0.5))
        zbase = min(z0, z1)
        zmin, cx, cy = safe_framing(B, zbase, want_cx, want_cy, Ws, Hs, W, H)
        max_zoom = float(s.get("max_zoom", 1.45))
        while abs(cx - want_cx) > 0.025 and zmin + 0.02 <= max_zoom:  # 置中優先
            zmin, cx, cy = safe_framing(B, zmin + 0.02, want_cx, want_cy, Ws, Hs, W, H)
        if zmin > zbase:
            bump = zmin - zbase
            z0 += bump
            z1 += bump
        spec = dict(src=src, tin=tin, tout=tout, n=n, roll=roll, k=k, ks=ks, z0=round(z0, 4), z1=round(z1, 4), cx=round(cx, 4), cy=round(cy, 4),
                    ease=s.get("ease", "inout"), zs=float(s.get("zoom_start", 0.0)), zd=s.get("zoom_dur"), crf=crf, W=W, H=H, fps=fps, v=6)
        key = hashlib.md5(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:10]
        au = s.get("audio") or {}                      # 畫面與聲音拆開：B-roll 蓋在不斷的口白上
        asrc = resolve(au["src"], cl.get("src_dir")) if au.get("src") else src
        atin = q(au["in"]) if au.get("in") is not None else tin
        aout = round(atin + od, 6) if au else tout
        akey = hashlib.md5(json.dumps([asrc, atin, aout, fade, s.get("gain_db", 0), bool(s.get("mute")), s.get("gain_ranges", [])]).encode()).hexdigest()[:10]
        jobs.append(dict(i=i, seg=s, spec=spec, od=od, Ws=Ws, Hs=Hs, full=pr["full_range"], asrc=asrc, atin=atin, pv=parts / f"v_{key}.mov", pa=parts / f"a_{akey}.wav"))

    def render_video(j):
        sp = j["spec"]
        n = sp["n"]
        if j["pv"].exists() and not a.force:
            return
        Ws, Hs = j["Ws"], j["Hs"]
        B = base_matrix(sp["roll"], sp["k"], sp["ks"], Ws, Hs)
        dec = subprocess.Popen([FF, "-v", "error", "-ss", f"{sp['tin']:.4f}", "-i", sp["src"], "-t", f"{n / fps + 0.6:.4f}", "-map", "0:v:0",
                                "-vf", f"fps={fps},scale=in_color_matrix=bt709:in_range={'full' if j['full'] else 'tv'},format=bgr24",
                                "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE)
        tmp = j["pv"].with_suffix(".tmp.mov")
        enc = subprocess.Popen([FF, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
                                "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-c:v", "libx264", "-preset", "medium", "-crf", str(sp["crf"]),
                                "-profile:v", "high", "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv",
                                "-frames:v", str(n), str(tmp)], stdin=subprocess.PIPE)
        fsz = Ws * Hs * 3
        last = None
        dur = n / fps
        zd = float(sp["zd"]) if sp["zd"] else max(1e-3, dur - sp["zs"])
        for f in range(n):
            buf = dec.stdout.read(fsz)
            if len(buf) == fsz:
                last = np.frombuffer(buf, np.uint8).reshape(Hs, Ws, 3)
            if last is None:
                raise RuntimeError(f"p{j['i']:03d} 解不出影格")
            Z = sp["z0"] + (sp["z1"] - sp["z0"]) * ease(sp["ease"], ((f / fps) - sp["zs"]) / zd)
            M = full_matrix(B, Z, sp["cx"], sp["cy"], Ws, Hs, W, H)
            enc.stdin.write(cv2.warpPerspective(last, M, (W, H), flags=cv2.INTER_LANCZOS4, borderMode=cv2.BORDER_REPLICATE).tobytes())
        enc.stdin.close()
        enc.wait()
        dec.kill()
        if enc.returncode:
            raise RuntimeError(f"p{j['i']:03d} 編碼失敗")
        tmp.rename(j["pv"])

    def render_audio(j):
        if j["pa"].exists() and not a.force:
            return
        sp, s, od = j["spec"], j["seg"], j["od"]
        asrc, atin = j["asrc"], j["atin"]
        af = f"aresample={SR},aformat=channel_layouts=stereo"
        if s.get("mute"):
            af += ",volume=0"
        else:
            if s.get("gain_db"):
                af += f",volume={float(s['gain_db'])}dB"
            for g0, g1, gdb in s.get("gain_ranges", []):  # 局部加大（素材時間）：離麥克風遠的朋友台詞
                af += f",volume={float(gdb)}dB:enable='between(t,{max(0.0, float(g0) - atin):.3f},{max(0.0, float(g1) - atin):.3f})'"
        af += f",apad=whole_dur={od:.6f},atrim=0:{od:.6f},afade=t=in:st=0:d={fade:.3f},afade=t=out:st={max(od - fade, 0):.6f}:d={fade:.3f}"
        run([FF, "-v", "error", "-y", "-ss", f"{atin:.4f}", "-t", f"{od + 0.4:.4f}", "-i", asrc, "-map", "0:a:0", "-vn", "-af", af, "-c:a", "pcm_s16le", "-ar", str(SR), j["pa"]])

    def render(j):
        render_video(j)
        render_audio(j)
        return j

    with ThreadPoolExecutor(max_workers=a.jobs) as ex:
        for j in ex.map(render, jobs):
            sp = j["spec"]
            print(f"  ✓ p{j['i']:03d} {Path(sp['src']).stem} {sp['tin']:.2f}-{sp['tout']:.2f} ({j['od']:.2f}s) z{sp['z0']}→{sp['z1']} "
                  f"c({sp['cx']:.2f},{sp['cy']:.2f}) {j['seg'].get('label', '')}", flush=True)

    lst = parts / "list_v.txt"
    lst.write_text("".join(f"file '{j['pv']}'\n" for j in jobs), encoding="utf-8")
    vcat = out.with_suffix(".video.mov")
    run([FF, "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", vcat])
    total_n = sum(j["spec"]["n"] for j in jobs)
    audio = np.zeros((total_n * spf, 2), np.float32)
    pos = 0
    for j in jobs:
        with wave.open(str(j["pa"]), "rb") as wi:
            need = j["spec"]["n"] * spf
            data = np.frombuffer(wi.readframes(need), np.int16).reshape(-1, 2).astype(np.float32) / 32768
            audio[pos:pos + len(data)] = data[:need]
            pos += need
    for fx in cl.get("sfx", []):
        with wave.open(str(fx["file"]), "rb") as wi:
            ch, sr, sw = wi.getnchannels(), wi.getframerate(), wi.getsampwidth()
            raw = np.frombuffer(wi.readframes(wi.getnframes()), {1: np.int8, 2: np.int16, 4: np.int32}[sw]).astype(np.float32) / (2 ** (8 * sw - 1))
        raw = raw.reshape(-1, ch)
        if ch == 1:
            raw = np.repeat(raw, 2, 1)
        if sr != SR:
            idx = np.arange(0, len(raw), sr / SR)
            raw = np.stack([np.interp(idx, np.arange(len(raw)), raw[:, c]) for c in range(2)], 1)
        if fx.get("dur"):  # 只取音效前 dur 秒，尾端淡出（長音效不要壓到下一句口白）
            raw = raw[: int(float(fx["dur"]) * SR)].copy()
            fo = int(float(fx.get("fade", 0.05)) * SR)
            if 0 < fo < len(raw):
                raw[-fo:] *= np.linspace(1, 0, fo)[:, None]
        st = int(round(float(fx["at"]) * SR))
        seg = raw[: max(0, len(audio) - st)] * 10 ** (float(fx.get("gain_db", 0)) / 20)
        audio[st:st + len(seg)] += seg
    peak = float(np.max(np.abs(audio))) if len(audio) else 0.0
    if peak > 0.99:
        audio *= 0.99 / peak
    acat = out.with_suffix(".audio.wav")
    with wave.open(str(acat), "wb") as wo:
        wo.setnchannels(2)
        wo.setsampwidth(2)
        wo.setframerate(SR)
        wo.writeframes((audio * 32767).astype(np.int16).tobytes())
    run([FF, "-v", "error", "-y", "-i", vcat, "-i", acat, "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "pcm_s16le", out])
    t, tl = 0.0, []
    for j in jobs:
        sp = j["spec"]
        tl.append({"n": j["i"], "tl_start": round(t, 3), "tl_end": round(t + j["od"], 3), "src": Path(sp["src"]).name, "in": sp["tin"], "out": sp["tout"],
                   "zoom": [sp["z0"], sp["z1"]], "center": [sp["cx"], sp["cy"]], "roll": sp["roll"], "label": j["seg"].get("label", ""),
                   "frames": sp["n"], "video_part": str(j["pv"]), "audio_part": str(j["pa"])})  # capcut_short.py 用：每刀一個可剪的片段
        if j["seg"].get("mute"):                                    # 靜音段沒辦法量嘴型（輸出是數位靜音、素材是底噪）
            tl[-1]["mute"] = True
        if j["seg"].get("audio"):                                   # 聲音另有來源 → sync_check 要拿這支比對，不然會誤報嘴型漂移
            # 存絕對路徑：聲音來源可能不在 src_dir 裡（例如 clean_vo.py 洗出來的檔），只存檔名 sync_check 會找不到
            tl[-1]["audio_src"], tl[-1]["audio_in"] = str(j["asrc"]), j["atin"]
        t += j["od"]
    out.with_suffix(".timeline.json").write_text(json.dumps(tl, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"out": str(out), "segments": len(jobs), "duration_s": round(total_n / fps, 3)}, ensure_ascii=False))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cuts")
    ap.add_argument("--out", required=True)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--force", action="store_true")
    build(ap.parse_args())


if __name__ == "__main__":
    main()
