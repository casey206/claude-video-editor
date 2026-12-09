#!/usr/bin/env python3
"""
tools/align_subs.py — 把 plan.json 的字幕時間「對回真實口白」（修正字幕忽快忽慢）v2

為什麼：長檔 whisper 的字級時間會漂（±0.3–1.1s），plan 用來源時間換算過來就跟著錯。
做法（v2，全域單調對齊）：
  1. 把成片的內容音軌（各段串接、不含配樂）轉成一條 wav，用 whisper 一次辨識 → 成片時間軸上的字序列
  2. 字幕依序「單調」對到字序列（游標只會往前，不會跨段錯配），逐字元重疊打分
  3. 再用能量 VAD 修邊：字幕開頭落在靜音裡就推到下一個語音起點、結尾落在靜音裡就收到語音結束
  4. 前後句不重疊、插卡期間的字幕再裁一次（一次只有一個文字焦點）

    /usr/bin/python3 tools/align_subs.py work/A_aios/plan.json [--model medium] [--report]

只動 start/end，不動文字。第一次跑會備份 plan.prealign.json；之後重跑都從備份出發（可重複執行）。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ["PATH"] = str(ROOT / "kit" / "bin") + os.pathsep + os.environ.get("PATH", "")
PUNCT = set("，,。？?！!：:；;、「」『』（）()《》〈〉…— 　")


def norm(t: str) -> str:
    return "".join(ch for ch in t if ch not in PUNCT).lower()


def concat_audio(plan: dict, wav: Path) -> float:
    """各段音訊串成一條 16k mono wav（依 plan 的 in/out/speed 裁），回總長。"""
    parts = []
    tmp = wav.parent
    for i, seg in enumerate(plan["segments"]):
        dur = (float(seg["out"]) - float(seg["in"])) / float(seg.get("speed", 1) or 1)
        p = tmp / f"p{i:03d}.wav"
        src = seg["src"]
        if Path(src).suffix.lower() in (".png", ".jpg", ".jpeg"):
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-t", f"{dur:.3f}", "-i", "anullsrc=r=16000:cl=mono", str(p)], check=True)
        else:
            af = "aresample=16000,aformat=channel_layouts=mono" + (f",atempo={seg['speed']}" if float(seg.get('speed', 1) or 1) != 1 else "") + f",apad=whole_dur={dur:.3f},atrim=0:{dur:.3f}"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(seg["in"]), "-i", src, "-vn", "-af", af, "-c:a", "pcm_s16le", str(p)], check=True)
        parts.append(p)
    lst = tmp / "list.txt"
    lst.write_text("".join(f"file '{p}'\n" for p in parts))
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(wav)], check=True)
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(wav)], capture_output=True, text=True)
    return float(r.stdout.strip() or 0)


def vad(wav: Path, noise="-32dB", d=0.12) -> list[tuple[float, float]]:
    r = subprocess.run(["ffmpeg", "-v", "info", "-i", str(wav), "-af", f"silencedetect=noise={noise}:d={d}", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    s = [float(x) for x in re.findall(r"silence_start: ([0-9.]+)", r.stderr)]
    e = [float(x) for x in re.findall(r"silence_end: ([0-9.]+)", r.stderr)]
    return sorted(zip(s, e))


def in_silence(t: float, sil: list) -> tuple[float, float] | None:
    for s, e in sil:
        if s <= t <= e:
            return (s, e)
    return None


def L_of(key: str) -> int:
    return len(key)


def char_stream(words):
    chars = []  # (char, start, end)
    for s, e, w in words:
        nw = norm(w)
        if not nw:
            continue
        step = (e - s) / max(1, len(nw))
        for k, ch in enumerate(nw):
            chars.append((ch, s + k * step, s + (k + 1) * step))
    return chars


def match_from(chars, cursor: int, key: str, t_lo: float, t_hi: float):
    """在 cursor 之後、且字元時間落在 [t_lo, t_hi] 的範圍裡，找與 key 重疊最多的連續片段。回 (i, j, score)。"""
    L = len(key)
    best = None
    for i in range(cursor, len(chars)):
        if chars[i][1] > t_hi:
            break
        if chars[i][1] < t_lo:
            continue
        if chars[i][0] not in key:  # 起點至少要是 key 裡的字
            continue
        for j in range(i + max(1, L // 2), min(len(chars), i + L + 3) + 1):
            segstr = "".join(c for c, _, _ in chars[i:j])
            hit, pos = 0, 0
            for ch in key:
                p = segstr.find(ch, pos)
                if p >= 0:
                    hit += 1; pos = p + 1
            score = hit / L - 0.12 * abs(len(segstr) - L) / L - 0.002 * (i - cursor)  # 越遠一點點扣分 → 單調偏好
            if best is None or score > best[2]:
                best = (i, j, score)
    return best


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("plan")
    ap.add_argument("--model", default="medium")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--min-score", type=float, default=0.55)
    ap.add_argument("--lead", type=float, default=0.08)
    ap.add_argument("--tail", type=float, default=0.20)
    a = ap.parse_args()
    plan_path = Path(a.plan)
    bak = plan_path.with_name("plan.prealign.json")
    if bak.exists():
        plan = json.loads(bak.read_text(encoding="utf-8"))  # 可重複執行：永遠從對齊前出發
    else:
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        bak.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")

    tmp = Path(tempfile.mkdtemp(prefix="align_"))
    wav = tmp / "content.wav"
    total = concat_audio(plan, wav)
    sil = vad(wav)

    import whisper
    model = whisper.load_model(a.model)
    res = model.transcribe(str(wav), language="zh", word_timestamps=True, fp16=False, condition_on_previous_text=False,
                           initial_prompt="以下是台灣繁體中文的演講口白。")
    words = [(float(w["start"]), float(w["end"]), (w.get("word") or "").strip())
             for seg in res.get("segments", []) for w in seg.get("words", []) or [] if (w.get("word") or "").strip()]
    (plan_path.parent / "aligned_words.json").write_text(json.dumps(words, ensure_ascii=False), encoding="utf-8")
    chars = char_stream(words)

    subs = sorted(plan["subtitles"], key=lambda x: x["start"])
    cursor, moved, missed = 0, 0, 0
    for sb in subs:
        key = norm(sb["text"])
        # 搜尋範圍：預期時間 ±2.5s（prealign 的時間頂多錯 1–1.5s），且不得早於上一句對到的位置
        r = match_from(chars, cursor, key, sb["start"] - 2.5, sb["start"] + 2.5) if key else None
        if not r or r[2] < a.min_score:
            missed += 1
            sb["_note"] = "未對到，保留"
            continue
        i, j, sc = r
        s, e = chars[i][1], chars[j - 1][2]
        cursor = max(cursor, i + max(1, L_of(key) // 2))
        new_s, new_e = max(0.0, s - a.lead), min(total, e + a.tail)
        # VAD 修邊
        z = in_silence(new_s + a.lead, sil)
        if z and z[1] - new_s < 0.7:
            new_s = max(0.0, z[1] - a.lead * 0.5)
        z = in_silence(new_e - a.tail, sil)
        if z and new_e - z[0] < 0.7 and z[0] > new_s + 0.4:
            new_e = z[0] + a.tail * 0.5
        if abs(new_s - sb["start"]) > 0.03 or abs(new_e - sb["end"]) > 0.03:
            moved += 1
        sb["_old"] = (sb["start"], sb["end"])
        sb["start"], sb["end"] = round(new_s, 3), round(max(new_e, new_s + 0.45), 3)
    # 單調 + 不重疊
    for k in range(1, len(subs)):
        if subs[k]["start"] < subs[k - 1]["start"] + 0.2:
            subs[k]["start"] = round(subs[k - 1]["start"] + 0.2, 3)
            subs[k]["end"] = max(subs[k]["end"], subs[k]["start"] + 0.45)
    for k in range(len(subs) - 1):
        if subs[k]["end"] > subs[k + 1]["start"]:
            subs[k]["end"] = round(subs[k + 1]["start"], 3)
        elif 0 < subs[k + 1]["start"] - subs[k]["end"] < 0.25:
            subs[k]["end"] = subs[k + 1]["start"]
    if a.report:
        for sb in subs:
            old = sb.get("_old")
            d = f"Δ{sb['start'] - old[0]:+.2f}" if old else "   --  "
            print(f"  {sb['id']:>6} {sb['start']:7.2f}-{sb['end']:7.2f}  {d}  {sb['text']}{'  (' + sb['_note'] + ')' if sb.get('_note') else ''}")
    for sb in subs:
        sb.pop("_old", None); sb.pop("_note", None)
    # 一次只有一個文字焦點：插卡期間的字幕裁掉
    FRAME_KINDS = {"hook-header", "series", "banner"}
    excl = [(c["start"], c["end"]) for c in plan.get("cards", []) if c.get("kind") not in FRAME_KINDS]
    kept = []
    for sb in subs:
        if sb.get("style") == "takeover":
            kept.append(sb); continue
        pieces = [(sb["start"], sb["end"])]
        for e0, e1 in excl:
            nxt = []
            for p0, p1 in pieces:
                if e1 <= p0 or e0 >= p1:
                    nxt.append((p0, p1))
                else:
                    if p0 < e0 - 0.05: nxt.append((p0, e0))
                    if e1 + 0.05 < p1: nxt.append((e1, p1))
            pieces = nxt
        for k, (p0, p1) in enumerate(pieces):
            if p1 - p0 >= 0.3:
                d = dict(sb); d["start"], d["end"] = round(p0, 3), round(p1, 3)
                if k: d["id"] = d["id"] + f"-{k}"
                kept.append(d)
    plan["subtitles"] = kept
    plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"plan": str(plan_path), "moved": moved, "missed": missed, "words": len(words), "total": round(total, 2)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
