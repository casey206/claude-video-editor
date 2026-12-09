#!/usr/bin/env python3
"""
scripts/align_subs.py — 把 plan.json 的字幕時間「對回真實口白」（修正長檔字幕忽快忽慢）v3

什麼時候用：素材單檔很長（> 5 分鐘）、whisper 字級時間明顯漂移時。短片用逐檔轉錄的 lines.json 換算，通常不需要。
做法：
  1. 把成片的內容音軌（各段串接、不含配樂）轉成一條 wav，用 whisper 一次辨識 → 成片時間軸上的字序列
  2. 字幕依序「單調」對到字序列（游標只會往前，不會跨段錯配），逐字元重疊打分
  3. 能量 VAD 修邊：字幕開頭落在靜音裡就推到下一個語音起點、結尾落在靜音裡就收到語音結束
  4. 防呆（v3）：whisper 把字擠在一起（> 9 字/秒）的對應不採用；想移動超過 --max-move 的也不採用，保留原時間並在報告標出
  5. 前後句不重疊、插卡期間的字幕再裁一次（一次只有一個文字焦點）

    $PY scripts/align_subs.py work/plan.json [--model medium] [--report] [--max-move 0.4] [--fresh]

只動 start/end，不動文字。第一次跑會備份 plan.prealign.json。
重跑時：plan.json 從上次對齊後沒被改過 → 從備份重新對齊（可重複執行）；plan.json 被改過（改字幕、改段落）→ 以目前的 plan.json 為準重新對齊，不會蓋掉你的修改。--fresh 一律以目前的 plan.json 為準。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _vek  # noqa: E402,F401  挑對的 ffmpeg / ffprobe，並排到 PATH 最前面

PUNCT = set("，,。？?！!：:；;、「」『』（）()《》〈〉…— 　")
MAX_CPS = 9.0  # 中文口播正常 4–7 字/秒；whisper 對到的片段超過這個速度 = 字被擠在一起，時間不可信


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
        if Path(src).suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".heic"):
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
                    hit += 1
                    pos = p + 1
            score = hit / L - 0.12 * abs(len(segstr) - L) / L - 0.002 * (i - cursor)  # 越遠一點點扣分 → 單調偏好
            if best is None or score > best[2]:
                best = (i, j, score)
    return best


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("plan")
    ap.add_argument("--model", default="medium")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--min-score", type=float, default=0.55)
    ap.add_argument("--lead", type=float, default=0.08)
    ap.add_argument("--tail", type=float, default=0.20)
    ap.add_argument("--max-move", type=float, default=0.4, help="單句最多移動幾秒（長檔漂很多時放寬到 1.5）")
    ap.add_argument("--fresh", action="store_true", help="以目前的 plan.json 為準，不讀備份")
    a = ap.parse_args()
    plan_path = Path(a.plan)
    bak = plan_path.with_name("plan.prealign.json")
    stamp = plan_path.with_name("plan.aligned.sha256")
    cur_text = plan_path.read_text(encoding="utf-8")
    if a.fresh or not bak.exists():
        plan = json.loads(cur_text)
        bak.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    elif stamp.exists() and stamp.read_text().strip() == sha(cur_text):
        plan = json.loads(bak.read_text(encoding="utf-8"))  # plan 沒被改過：從對齊前重新出發（可重複執行）
    else:
        print("[align] plan.json 在上次對齊之後被改過 → 以目前的 plan.json 為準重新對齊（備份也更新）", file=sys.stderr)
        plan = json.loads(cur_text)
        bak.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")

    tmp = Path(tempfile.mkdtemp(prefix="align_"))
    wav = tmp / "content.wav"
    total = concat_audio(plan, wav)
    sil = vad(wav)

    try:
        import whisper
    except ImportError:
        sys.exit("找不到 whisper：用 doctor.py 印出的 PY 執行，或跑 bash scripts/setup.sh 安裝 openai-whisper")
    model = whisper.load_model(a.model)
    res = model.transcribe(str(wav), language="zh", word_timestamps=True, fp16=False, condition_on_previous_text=False,
                           initial_prompt="以下是台灣繁體中文的口白。")
    words = [(float(w["start"]), float(w["end"]), (w.get("word") or "").strip())
             for seg in res.get("segments", []) for w in seg.get("words", []) or [] if (w.get("word") or "").strip()]
    (plan_path.parent / "aligned_words.json").write_text(json.dumps(words, ensure_ascii=False), encoding="utf-8")
    chars = char_stream(words)

    subs = sorted(plan["subtitles"], key=lambda x: x["start"])
    cursor, moved, missed, kept = 0, 0, 0, 0
    for sb in subs:
        key = norm(sb["text"])
        # 搜尋範圍：預期時間 ±2.5s，且不得早於上一句對到的位置
        r = match_from(chars, cursor, key, sb["start"] - 2.5, sb["start"] + 2.5) if key else None
        if not r or r[2] < a.min_score:
            missed += 1
            sb["_note"] = "未對到，保留原時間"
            continue
        i, j, sc = r
        s, e = chars[i][1], chars[j - 1][2]
        if len(key) >= 3 and (e - s) < len(key) / MAX_CPS:
            kept += 1
            sb["_note"] = f"whisper 把 {len(key)} 個字擠在 {e - s:.2f}s（{len(key) / max(e - s, 1e-3):.0f} 字/秒），不可信，保留原時間 → 用 view 確認"
            continue
        new_s, new_e = max(0.0, s - a.lead), min(total, e + a.tail)
        z = in_silence(new_s + a.lead, sil)  # VAD 修邊
        if z and z[1] - new_s < 0.7:
            new_s = max(0.0, z[1] - a.lead * 0.5)
        z = in_silence(new_e - a.tail, sil)
        if z and new_e - z[0] < 0.7 and z[0] > new_s + 0.4:
            new_e = z[0] + a.tail * 0.5
        if abs(new_s - sb["start"]) > a.max_move:
            kept += 1
            sb["_note"] = f"想移 {new_s - sb['start']:+.2f}s，超過 --max-move {a.max_move}，保留原時間 → 用 view 或抽幀確認哪個對"
            continue
        cursor = max(cursor, i + max(1, len(key) // 2))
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
            d = sb["start"] - old[0] if old else 0.0
            tag = f"Δ{d:+.2f}" if old else "   --  "
            hint = "  ← 移動超過 0.3s，用 view 或抽幀確認" if old and abs(d) > 0.3 else ""
            print(f"  {sb['id']:>8} {sb['start']:7.2f}-{sb['end']:7.2f}  {tag}  {sb['text']}{hint}{'  (' + sb['_note'] + ')' if sb.get('_note') else ''}")
    for sb in subs:
        sb.pop("_old", None)
        sb.pop("_note", None)
    # 一次只有一個文字焦點：插卡期間的字幕裁掉
    FRAME_KINDS = {"hook-header", "series", "banner"}
    excl = [(c["start"], c["end"]) for c in plan.get("cards", []) if c.get("kind") not in FRAME_KINDS]
    kept_subs = []
    for sb in subs:
        if sb.get("style") == "takeover":
            kept_subs.append(sb)
            continue
        pieces = [(sb["start"], sb["end"])]
        for e0, e1 in excl:
            nxt = []
            for p0, p1 in pieces:
                if e1 <= p0 or e0 >= p1:
                    nxt.append((p0, p1))
                else:
                    if p0 < e0 - 0.05:
                        nxt.append((p0, e0))
                    if e1 + 0.05 < p1:
                        nxt.append((e1, p1))
            pieces = nxt
        for k, (p0, p1) in enumerate(pieces):
            if p1 - p0 >= 0.3:
                d = dict(sb)
                d["start"], d["end"] = round(p0, 3), round(p1, 3)
                if k:
                    d["id"] = d["id"] + f"-{k}"
                kept_subs.append(d)
    plan["subtitles"] = kept_subs
    out_text = json.dumps(plan, ensure_ascii=False, indent=2)
    plan_path.write_text(out_text, encoding="utf-8")
    stamp.write_text(sha(out_text))
    print(json.dumps({"plan": str(plan_path), "moved": moved, "kept_original": kept, "missed": missed, "words": len(words),
                      "total": round(total, 2)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
