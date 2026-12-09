#!/usr/bin/env python3
"""
scripts/plan_times.py — 看 plan.json 的時間軸：每段起訖、總長、字幕 / 字卡有沒有超出、字數、鉤子、焦點衝突、theme 支不支援。

    $PY scripts/plan_times.py plan.json [--target 30] [--src-lines raw/clip.mov=work/tx/clip/lines.json ...] [--lines vo_lines.json]

  --src-lines  素材口白：transcribe.py 對「原始素材」產的 lines.json（素材時間）→ 換算成成片時間，
               列出每句落在哪段、沒剪進來的句子。多支素材就給多次。寫字幕時照這份的成片時間抄。
  --lines      已經是成片時間的口白（AI 旁白 vo.mp3、或 A-roll 成片重新轉錄的 lines.json）
  --target     使用者要的片長（秒）
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _vek  # noqa: E402

FRAME_KINDS = {"hook-header", "series", "banner"}
LEGACY_KINDS = {"opening-title": "title", "section-title": "chapter"}


def same_src(a: str, b: str) -> bool:
    pa, pb = Path(a), Path(b)
    try:
        if pa.exists() and pb.exists():
            return pa.resolve() == pb.resolve()
    except OSError:
        pass
    return pa.name == pb.name


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("plan")
    ap.add_argument("--lines", help="成片時間的 lines.json")
    ap.add_argument("--src-lines", action="append", default=[], help="素材=lines.json（素材時間），可重複")
    ap.add_argument("--target", type=float, help="使用者要的片長（秒）")
    a = ap.parse_args()
    p = json.loads(Path(a.plan).read_text(encoding="utf-8"))
    mode = p.get("mode", "short")
    theme_name = p.get("theme", "podcast-clean")
    W, H = p["output"]["width"], p["output"]["height"]
    portrait = H > W
    themes = _vek.load_styles()["themes"]
    theme = themes.get(theme_name)
    bad = 0

    t = 0.0
    rows = []
    for s in p["segments"]:
        d = (float(s["out"]) - float(s["in"])) / float(s.get("speed", 1) or 1)
        rows.append((t, t + d, s))
        t += d
    total = t
    print(f"theme={theme_name} mode={mode} {W}x{H} total={total:.2f}s segments={len(p['segments'])}")
    if theme is None:
        bad += 1
        print(f"  !! theme「{theme_name}」不存在（可用：{', '.join(themes)}）→ 會退回 podcast-clean")
        theme = themes["podcast-clean"]

    lo, hi = (1.0, 6.0) if mode == "short" else (2.0, 9.0)
    for i, (s0, s1, s) in enumerate(rows, 1):
        d = s1 - s0
        flag = ""
        if d < lo:
            flag = f"  <- 太短（< {lo}s，畫面一閃而過）"
        elif d > hi:
            flag = f"  <- 太長（> {hi}s）：口播一句可以長，但要有畫面變化（推近 / 字卡 / 放大句）"
        print(f"  seg{i:02d} {s0:6.2f}-{s1:6.2f} ({d:4.1f}s) {Path(s['src']).name}[{s['in']}-{s['out']}] {str(s.get('reason', ''))[:30]}{flag}")

    if mode == "short" and total > 60.05:
        bad += 1
        print(f"  !! 短影音 {total:.1f}s 超過 60 秒")
    if a.target and abs(total - a.target) > max(2.0, a.target * 0.1):
        print(f"  ~ 片長 {total:.1f}s，使用者要的是 {a.target:.0f}s")

    for k in ("subtitles", "cards"):
        for it in p.get(k, []):
            if it["end"] > total + 0.05 or it["start"] < 0:
                bad += 1
                print(f"  !! {k[:-1]} {it['id']} {it['start']}-{it['end']} 超出片長 {total:.2f}")
            if it["end"] <= it["start"]:
                bad += 1
                print(f"  !! {k[:-1]} {it['id']} end<=start")
    subs = sorted(p.get("subtitles", []), key=lambda x: x["start"])
    maxc = 12 if portrait else 18
    for it in subs:
        n = len(str(it["text"]).replace(" ", ""))
        if n > maxc and it.get("style") != "takeover":
            print(f"  ~ 字幕 {it['id']} {n} 字 > {maxc}：「{it['text']}」→ 拆成兩句（時間用 words.json 的字級時間切）")
    if subs and total - subs[-1]["end"] < 0.35:
        print(f"  ~ 最後一句字幕離片尾只剩 {max(0.0, total - subs[-1]['end']):.2f}s：片尾有 0.3s 淡出，最後一個字可能被壓到 → 最後一段出點往後留 ≥ 0.4s")

    cards = p.get("cards", [])
    if mode == "short" and not any(c["kind"] in ("hook-header", "title") and c["start"] <= 0.5 for c in cards):
        print("  ~ 短片：開頭 0.5s 內沒有 hook-header / title 字卡（鉤子）")
    if mode == "long" and not any(c["kind"] == "banner" for c in cards):
        print("  ~ 長片：沒有 banner（精彩預告角標）")
    for c in cards:
        if c["kind"] in FRAME_KINDS:
            continue
        for it in subs:
            if it.get("style") == "takeover":
                continue
            if it["start"] < c["end"] - 0.05 and it["end"] > c["start"] + 0.05:
                print(f"  !! 字卡 {c['id']}({c['kind']}) 與字幕 {it['id']} 同時出現 {max(it['start'], c['start']):.2f}-{min(it['end'], c['end']):.2f}")

    takeovers = theme.get("takeover") or {}
    for it in subs:
        if it.get("style") == "takeover":
            v = it.get("variant")
            if not takeovers:
                bad += 1
                print(f"  !! 字幕 {it['id']} 用了 takeover，但 theme「{theme_name}」沒有定義 → 會變一般字幕")
            elif v and v not in takeovers:
                print(f"  ~ 字幕 {it['id']} 的 takeover variant「{v}」不存在（可用：{', '.join(takeovers)}）→ 會用 {next(iter(takeovers))}")
    for c in cards:
        kind = LEGACY_KINDS.get(c["kind"], c["kind"])
        if kind not in theme["cards"]:
            print(f"  ~ 字卡 {c['id']} 的 kind「{c['kind']}」theme「{theme_name}」沒有定義 → 會用 emphasis 樣式")

    if a.lines:
        if len({Path(s['src']).name for s in p['segments']}) > 1:
            print("  ~ --lines 當作成片時間；如果 lines.json 是對原始素材轉錄的，請改用 --src-lines 素材=lines.json")
        print("--- 口白（成片時間）→ 落在哪段 ---")
        for s, e, text in json.loads(Path(a.lines).read_text(encoding="utf-8")):
            seg = next((i for i, (s0, s1, _) in enumerate(rows, 1) if s0 <= s < s1), None)
            print(f"  {s:6.2f}-{e:6.2f} seg{seg or '--'} {text}")
    for spec in a.src_lines:
        if "=" not in spec:
            sys.exit(f"--src-lines 格式是 素材檔=lines.json，收到：{spec}")
        src, lp = spec.split("=", 1)
        print(f"--- {Path(src).name} 的口白（素材時間 → 成片時間）---")
        for s, e, text in json.loads(Path(lp).read_text(encoding="utf-8")):
            hits = []
            for i, (t0, t1, seg) in enumerate(rows, 1):  # 用重疊判斷：一句可能跨兩段、或只剪進一部分
                if not same_src(seg["src"], src):
                    continue
                lo, hi = max(s, float(seg["in"])), min(e, float(seg["out"]))
                if hi - lo >= min(0.3, 0.4 * max(e - s, 0.01)):
                    spd = float(seg.get("speed", 1) or 1)
                    hits.append((i, t0 + (lo - float(seg["in"])) / spd, t0 + (hi - float(seg["in"])) / spd, (hi - lo) / max(e - s, 0.01)))
            if not hits:
                print(f"  素材 {s:6.2f}-{e:6.2f} → （沒剪進來）      {text}")
            for i, a0, a1, frac in hits:
                part = "" if frac > 0.9 else f"（只剪進 {frac:.0%}，字幕要照實際剪進來的字改）"
                print(f"  素材 {s:6.2f}-{e:6.2f} → 成片 {a0:6.2f}-{a1:6.2f} seg{i:02d} {text}{part}")
    print("OK" if not bad else f"{bad} 個錯誤")


if __name__ == "__main__":
    main()
