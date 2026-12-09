#!/usr/bin/env python3
"""
tools/clean_vo.py — 把口白洗乾淨：去低頻隆隆聲 ＋ 照逐字時間表把「字與字之間的空檔」壓下去

為什麼不用 afftdn／agate：這版 ffmpeg 的 afftdn 實測讓 SNR 變差（18.2 → 16.6 dB），
compand 的包絡追蹤在 0.3 秒的短空檔裡來不及降下來。改成照 words.json 排程開關最可靠：
有字的地方原樣不動，沒字的地方才壓 —— 不會把句尾的弱音節（了／款／感／子）吃掉。

    /usr/bin/python3 tools/clean_vo.py 01_素材/IMG_4259.MOV --words work/tx/IMG_4259/words.json \\
        --out work/v12/vo_clean.wav [--pad 0.12]
    # B-roll 的現場音沒有逐字稿 → 不給 --words，改用能量閘門
    /usr/bin/python3 tools/clean_vo.py 01_素材/IMG_4258.mov --out work/v14/broll_clean.wav --spectral 2.0 [--auto-open 10] [--duck -18] [--hp 85] [--ramp 0.03]

  --pad   每個字前後各留幾秒不壓（預設 0.12；太小會切到氣音）
  --duck  空檔壓幾 dB（預設 -18；-30 以上會聽得出「背景突然消失」的抽真空感）
  --hp    高通截止（預設 85Hz，去冷氣／腳步的低頻）
  --ramp  開關的淡入淡出長度（預設 0.03 秒，避免喀噠聲）
  --spectral  頻譜減法強度（0＝不做）：處理「人聲底下」的噪音。噪音剖面從空檔量，不是盲估
  --sfloor    頻譜減法的殘量地板 dB（預設 -16；壓太深會有金屬聲）

輸出的 wav 和來源**同長度、同時間軸**，所以 edit.json 的 `audio.in` 偏移可以直接沿用，
只要把 `audio.src` 指到這個檔（絕對路徑）就好。
"""
from __future__ import annotations

import argparse
import json
import subprocess
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
FF = str(ROOT / "kit" / "bin" / "ffmpeg")
SR = 48000


def spectral_sub(x: np.ndarray, keep: np.ndarray, beta: float, floor_db: float,
                 n_fft: int = 1024, hop: int = 256) -> np.ndarray:
    """用「沒字的那些幀」估每個頻段的噪音大小，再把每一幀照比例壓下去（維納式增益）。

    盲估噪音最容易把氣音當噪音吃掉；這裡有逐字時間表，噪音剖面是從真正的空檔量的，所以可以壓得比較放心。
    增益在時間與頻率上都做平滑，避免一格一格的金屬聲（musical noise）。
    """
    win = np.hanning(n_fft).astype(np.float32)
    pad = n_fft
    out = np.zeros_like(x)
    for ch in range(x.shape[1]):
        sig = np.concatenate([np.zeros(pad, np.float32), x[:, ch], np.zeros(pad + n_fft, np.float32)])
        n_frames = 1 + (len(sig) - n_fft) // hop
        idx = np.arange(n_fft)[None, :] + hop * np.arange(n_frames)[:, None]
        frames = sig[idx] * win
        spec = np.fft.rfft(frames, axis=1)
        mag = np.abs(spec)
        # 這一幀算不算「空檔」：取幀中心對應到原訊號的位置
        centers = np.clip(hop * np.arange(n_frames) + n_fft // 2 - pad, 0, len(keep) - 1)
        gap = ~keep[centers]
        if gap.sum() < 8:                                  # 空檔太少就不要亂估
            out[:, ch] = x[:, ch]
            continue
        noise = np.median(mag[gap], axis=0)                # 每個頻段的噪音中位數
        g = 1.0 - beta * noise[None, :] / np.maximum(mag, 1e-9)
        g = np.clip(g, 10 ** (floor_db / 20.0), 1.0).astype(np.float32)
        # 平滑：頻率方向 3 點、時間方向 3 幀，壓掉一格一格的金屬聲
        g = (g + np.roll(g, 1, axis=1) + np.roll(g, -1, axis=1)) / 3.0
        g = (g + np.roll(g, 1, axis=0) + np.roll(g, -1, axis=0)) / 3.0
        rec = np.fft.irfft(spec * g, n=n_fft, axis=1) * win
        acc = np.zeros(len(sig), np.float32)
        wsum = np.zeros(len(sig), np.float32)
        for i in range(n_frames):
            j = hop * i
            acc[j:j + n_fft] += rec[i]
            wsum[j:j + n_fft] += win ** 2
        acc /= np.maximum(wsum, 1e-8)
        out[:, ch] = acc[pad:pad + len(x)]
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("media")
    ap.add_argument("--words", help="transcribe_vad 產的 words.json（[start, end, text]）；不給就改用能量閘門（B-roll 的現場音用）")
    ap.add_argument("--auto-open", type=float, default=10.0, help="能量閘門模式：高於底噪幾 dB 才算有聲音（預設 10）")
    ap.add_argument("--out", required=True)
    ap.add_argument("--pad", type=float, default=0.12)
    ap.add_argument("--duck", type=float, default=-18.0)
    ap.add_argument("--hp", type=float, default=85.0)
    ap.add_argument("--ramp", type=float, default=0.03)
    ap.add_argument("--spectral", type=float, default=0.0,
                    help="頻譜減法強度（0＝不做；1.5–2.5 常用）。噪音剖面直接從 words.json 標出的空檔估，比盲猜準")
    ap.add_argument("--sfloor", type=float, default=-16.0, help="頻譜減法的殘量地板 dB（太深會有金屬聲／musical noise）")
    a = ap.parse_args()

    raw = subprocess.run([FF, "-v", "error", "-i", a.media, "-map", "0:a:0", "-vn",
                          "-af", f"highpass=f={a.hp},aresample={SR},aformat=channel_layouts=stereo",
                          "-f", "s16le", "-c:a", "pcm_s16le", "-"], capture_output=True, check=True).stdout
    x = np.frombuffer(raw, np.int16).reshape(-1, 2).astype(np.float32) / 32768.0
    n = len(x)

    keep = np.zeros(n, bool)
    if a.words:                                            # 有逐字稿：照字的時間開關（最準）
        words = json.loads(Path(a.words).read_text(encoding="utf-8"))
        for w in words:
            s, e = float(w[0]) - a.pad, float(w[1]) + a.pad
            i0, i1 = max(0, int(s * SR)), min(n, int(e * SR))
            if i1 > i0:
                keep[i0:i1] = True
        n_words = len(words)
    else:                                                  # 沒逐字稿（B-roll 現場音）：用能量閘門
        step = int(SR * 0.01)
        mono = x.mean(axis=1)
        env = np.array([np.sqrt((mono[i:i + step] ** 2).mean()) for i in range(0, n - step, step)])
        edb = 20 * np.log10(np.maximum(env, 1e-7))
        thr = np.percentile(edb, 20) + a.auto_open         # 底噪取第 20 百分位
        on = edb > thr
        w = max(1, int(a.pad / 0.01))                      # 前後各 pad 秒都算有聲音
        on = np.convolve(on.astype(np.float32), np.ones(2 * w + 1), mode="same") > 0
        for i, v in enumerate(on):
            if v:
                keep[i * step:(i + 1) * step] = True
        n_words = int(on.sum())

    if a.spectral > 0:
        x = spectral_sub(x, keep, a.spectral, a.sfloor)

    floor = 10 ** (a.duck / 20.0)
    g = np.where(keep, 1.0, floor).astype(np.float32)
    k = max(3, int(a.ramp * SR) | 1)                     # 升餘弦平滑：開關不會有喀噠聲
    win = np.hanning(k)
    win /= win.sum()
    g = np.convolve(g, win, mode="same").astype(np.float32)
    y = x * g[:, None]

    out = Path(a.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out), "wb") as wo:
        wo.setnchannels(2)
        wo.setsampwidth(2)
        wo.setframerate(SR)
        wo.writeframes(np.clip(y * 32767, -32768, 32767).astype(np.int16).tobytes())

    kept = float(keep.mean())
    def db(sel):
        v = y[sel] if sel.any() else np.zeros(1)
        return 20 * np.log10(max(float(np.sqrt((v ** 2).mean())), 1e-7))
    print(json.dumps({"out": str(out), "duration_s": round(n / SR, 3), "有聲區塊": n_words,
                      "有字比例": round(kept, 3), "有字 dBFS": round(db(keep), 1),
                      "空檔 dBFS（處理後）": round(db(~keep), 1),
                      "空檔 dBFS（處理前）": round(20 * np.log10(max(float(np.sqrt((x[~keep] ** 2).mean())), 1e-7)), 1)},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
