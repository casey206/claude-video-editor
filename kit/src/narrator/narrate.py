#!/usr/bin/env python3
"""
narrate.py — 免外請的自動配音模組（two-tier: edge-tts 主 → macOS say 備援）

情境：video-autopilot-kit 的第 5 步「配音」，取代 ElevenLabs 這類要付費/申請 API 的外部服務。
- 主引擎 edge-tts：中文 Neural 音質接近市售，免金鑰、免費、只要有網路。
- 備援 macOS say：完全離線、零安裝，網路不通或 edge-tts 失敗時自動接手。

用法（都用 kit 內建 ffmpeg，見 config.py）：
  # 純文字 → 一段旁白
  python -m src.narrator.narrate --text "你的腳本..." -o out.mp3
  python -m src.narrator.narrate --text-file script.txt -o out.mp3

  # 用 SRT 出配音
  python -m src.narrator.narrate --srt subs.srt -o vo.mp3               # 連續朗讀（自然語速）
  python -m src.narrator.narrate --srt subs.srt -o vo.mp3 --mode timeline           # 對齊字幕起點
  python -m src.narrator.narrate --srt subs.srt -o vo.mp3 --mode timeline --fit     # 逐句變速嚴格對齊（幀準）

  # 指定音色 / 語速 / 強制引擎
  python -m src.narrator.narrate --text "..." -o out.mp3 --voice zh-CN-XiaoxiaoNeural
  python -m src.narrator.narrate --text "..." -o out.mp3 --engine say --say-voice Meijia
"""
from __future__ import annotations

import argparse
import asyncio
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

# ── 掛上 kit 內建 ffmpeg（含 libass 的靜態版），與 config.py 同策略 ──
_KIT_ROOT = Path(__file__).resolve().parents[2]
_BIN = _KIT_ROOT / "bin"
if _BIN.is_dir():
    os.environ["PATH"] = str(_BIN) + os.pathsep + os.environ.get("PATH", "")

# 預設音色：台灣女聲（正式旁白）。備援用 macOS 的美佳。
DEFAULT_EDGE_VOICE = "zh-TW-HsiaoChenNeural"
DEFAULT_SAY_VOICE = "Meijia"

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"


# ──────────────────────────────────────────────────────────────────────────
# SRT 解析
# ──────────────────────────────────────────────────────────────────────────
@dataclass
class Cue:
    index: int
    start: float  # 秒
    end: float
    text: str

    @property
    def dur(self) -> float:
        return max(0.0, self.end - self.start)


_TS = re.compile(r"(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})")


def _ts_to_sec(ts: str) -> float:
    m = _TS.search(ts)
    if not m:
        raise ValueError(f"壞掉的時間碼: {ts!r}")
    h, mm, ss, ms = m.groups()
    return int(h) * 3600 + int(mm) * 60 + int(ss) + int(ms.ljust(3, "0")) / 1000.0


def parse_srt(path: Path) -> list[Cue]:
    raw = path.read_text(encoding="utf-8-sig")
    blocks = re.split(r"\n\s*\n", raw.strip())
    cues: list[Cue] = []
    for b in blocks:
        lines = [ln for ln in b.splitlines() if ln.strip()]
        if not lines:
            continue
        # 找出含 --> 的那行
        ti = next((i for i, ln in enumerate(lines) if "-->" in ln), None)
        if ti is None:
            continue
        try:
            idx = int(lines[ti - 1]) if ti >= 1 and lines[ti - 1].strip().isdigit() else len(cues) + 1
        except ValueError:
            idx = len(cues) + 1
        start_s, end_s = lines[ti].split("-->")
        text = " ".join(lines[ti + 1:]).strip()
        if not text:
            continue
        cues.append(Cue(idx, _ts_to_sec(start_s), _ts_to_sec(end_s), text))
    if not cues:
        raise ValueError(f"{path} 裡沒解析到任何字幕")
    return cues


# ──────────────────────────────────────────────────────────────────────────
# 兩段式合成引擎
# ──────────────────────────────────────────────────────────────────────────
class SynthError(RuntimeError):
    pass


async def _edge_once(text: str, voice: str, rate: str, out: Path) -> None:
    import edge_tts  # 延遲載入，讓 say-only 情況不需要這個套件

    comm = edge_tts.Communicate(text, voice=voice, rate=rate)
    await comm.save(str(out))
    if not out.exists() or out.stat().st_size == 0:
        raise SynthError("edge-tts 產生了空檔")


def synth_edge(text: str, out: Path, voice: str, rate: str = "+0%") -> None:
    asyncio.run(_edge_once(text, voice, rate, out))


def synth_say(text: str, out: Path, say_voice: str, wpm: int = 180) -> None:
    """macOS say → aiff → mp3（完全離線）。"""
    if sys.platform != "darwin" or shutil.which("say") is None:
        raise SynthError("這台不是 macOS 或找不到 say，備援不可用")
    with tempfile.NamedTemporaryFile(suffix=".aiff", delete=False) as tf:
        aiff = Path(tf.name)
    try:
        subprocess.run(
            ["say", "-v", say_voice, "-r", str(wpm), "-o", str(aiff), text],
            check=True, capture_output=True,
        )
        subprocess.run(
            [FFMPEG, "-y", "-loglevel", "error", "-i", str(aiff),
             "-ar", "44100", "-ac", "1", "-b:a", "192k", str(out)],
            check=True, capture_output=True,
        )
    finally:
        aiff.unlink(missing_ok=True)


def synthesize(text: str, out: Path, *, engine: str, voice: str, say_voice: str,
               rate: str, wpm: int, quiet: bool = False) -> str:
    """回傳實際用到的引擎名。engine: auto|edge|say。"""
    text = text.strip()
    if not text:
        raise SynthError("空文字")
    if engine in ("auto", "edge"):
        try:
            synth_edge(text, out, voice=voice, rate=rate)
            return "edge"
        except Exception as e:  # noqa: BLE001 — 任何失敗（含斷網）都轉備援
            if engine == "edge":
                raise SynthError(f"edge-tts 失敗且未允許備援: {e}") from e
            if not quiet:
                print(f"  ⚠️  edge-tts 失敗（{type(e).__name__}），改用 macOS say 備援", file=sys.stderr)
    synth_say(text, out, say_voice=say_voice, wpm=wpm)
    return "say"


# ──────────────────────────────────────────────────────────────────────────
# ffmpeg 小工具
# ──────────────────────────────────────────────────────────────────────────
def probe_dur(p: Path) -> float:
    r = subprocess.run(
        [FFPROBE, "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(p)],
        check=True, capture_output=True, text=True,
    )
    return float(r.stdout.strip())


def _atempo_chain(factor: float) -> list[str]:
    """把任意加速比拆成多個 0.5–2.0 的 atempo。"""
    factor = max(0.25, min(4.0, factor))
    parts, f = [], factor
    while f > 2.0:
        parts.append("atempo=2.0"); f /= 2.0
    while f < 0.5:
        parts.append("atempo=0.5"); f *= 2.0
    parts.append(f"atempo={f:.6f}")
    return parts


def fit_to_duration(src: Path, target: float, out: Path) -> None:
    """把 src 變速到剛好 target 秒（給 --fit 用）。"""
    cur = probe_dur(src)
    if cur <= 0 or target <= 0:
        shutil.copyfile(src, out); return
    chain = ",".join(_atempo_chain(cur / target))
    subprocess.run(
        [FFMPEG, "-y", "-loglevel", "error", "-i", str(src),
         "-filter:a", chain, "-ar", "44100", "-ac", "1", "-b:a", "192k", str(out)],
        check=True, capture_output=True,
    )


def make_silence(dur: float, out: Path) -> None:
    subprocess.run(
        [FFMPEG, "-y", "-loglevel", "error", "-f", "lavfi",
         "-i", "anullsrc=r=44100:cl=mono", "-t", f"{max(0.0, dur):.3f}",
         "-b:a", "192k", str(out)],
        check=True, capture_output=True,
    )


def concat_mp3(parts: list[Path], out: Path) -> None:
    listf = out.with_suffix(".concat.txt")
    listf.write_text("".join(f"file '{p.resolve()}'\n" for p in parts), encoding="utf-8")
    subprocess.run(
        [FFMPEG, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
         "-i", str(listf), "-c:a", "libmp3lame", "-b:a", "192k", str(out)],
        check=True, capture_output=True,
    )
    listf.unlink(missing_ok=True)


# ──────────────────────────────────────────────────────────────────────────
# 三種產出模式
# ──────────────────────────────────────────────────────────────────────────
def narrate_text(text: str, out: Path, **kw) -> None:
    used = synthesize(text, out, **kw)
    print(f"✅ 配音完成 → {out}（引擎: {used}，{probe_dur(out):.2f}s）")


def narrate_srt(cues: list[Cue], out: Path, *, mode: str, fit: bool, work: Path, **kw) -> None:
    seg_paths: list[Path] = []
    engines_used = set()
    for c in cues:
        seg = work / f"seg_{c.index:04d}.mp3"
        engines_used.add(synthesize(c.text, seg, quiet=True, **kw))
        seg_paths.append(seg)

    if mode == "continuous":
        concat_mp3(seg_paths, out)
    elif mode == "timeline":
        timeline: list[Path] = []
        cursor = 0.0
        overrun = 0
        for c, seg in zip(cues, seg_paths):
            gap = c.start - cursor
            if gap > 0.02:
                sil = work / f"sil_{c.index:04d}.mp3"
                make_silence(gap, sil)
                timeline.append(sil)
                cursor += gap
            piece = seg
            if fit and c.dur > 0.1:
                fitted = work / f"fit_{c.index:04d}.mp3"
                fit_to_duration(seg, c.dur, fitted)
                piece = fitted
            d = probe_dur(piece)
            if not fit and d > c.dur + 0.05 and c is not cues[-1]:
                overrun += 1
            timeline.append(piece)
            cursor += d
        concat_mp3(timeline, out)
        if overrun and not fit:
            print(f"  ⚠️  有 {overrun} 句配音比字幕時長長，時間軸已被往後推（想嚴格對齊請加 --fit）",
                  file=sys.stderr)
    else:
        raise ValueError(f"未知 mode: {mode}")

    eng = "+".join(sorted(engines_used)) or "?"
    print(f"✅ 配音完成 → {out}（{len(cues)} 句，模式: {mode}{' +fit' if fit else ''}，"
          f"引擎: {eng}，總長 {probe_dur(out):.2f}s）")


# ──────────────────────────────────────────────────────────────────────────
# CLI
# ──────────────────────────────────────────────────────────────────────────
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="免外請自動配音（edge-tts 主 + macOS say 備援）")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--text", help="直接給文字")
    src.add_argument("--text-file", help="從 .txt 讀腳本")
    src.add_argument("--srt", help="從 .srt 出配音")
    ap.add_argument("-o", "--out", required=True, help="輸出 mp3")
    ap.add_argument("--engine", choices=["auto", "edge", "say"], default="auto",
                    help="auto=先 edge 失敗轉 say（預設）")
    ap.add_argument("--voice", default=DEFAULT_EDGE_VOICE, help=f"edge 音色（預設 {DEFAULT_EDGE_VOICE}）")
    ap.add_argument("--say-voice", default=DEFAULT_SAY_VOICE, help=f"say 音色（預設 {DEFAULT_SAY_VOICE}）")
    ap.add_argument("--rate", default="+0%", help="edge 語速，如 +10%% / -10%%")
    ap.add_argument("--wpm", type=int, default=180, help="say 語速 words-per-minute")
    ap.add_argument("--mode", choices=["continuous", "timeline"], default="continuous",
                    help="SRT 模式：continuous=連續朗讀；timeline=對齊字幕起點")
    ap.add_argument("--fit", action="store_true", help="timeline 下逐句變速，嚴格對齊字幕時長")
    args = ap.parse_args(argv)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    synth_kw = dict(engine=args.engine, voice=args.voice, say_voice=args.say_voice,
                    rate=args.rate, wpm=args.wpm)

    try:
        if args.srt:
            cues = parse_srt(Path(args.srt))
            with tempfile.TemporaryDirectory(prefix="narrate_") as td:
                narrate_srt(cues, out, mode=args.mode, fit=args.fit, work=Path(td), **synth_kw)
        else:
            text = Path(args.text_file).read_text(encoding="utf-8") if args.text_file else args.text
            narrate_text(text, out, **synth_kw)
    except (SynthError, ValueError) as e:
        print(f"❌ {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
