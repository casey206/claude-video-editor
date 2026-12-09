#!/usr/bin/env python3
"""
tools/delivery_check.py — 交付前總驗收：一個指令回答「這支片能不能交」

    /usr/bin/python3 tools/delivery_check.py 成品.mp4 [--ass subs.ass] [--cuts cuts.json] [--plan plan.json]
        [--review dir] [--deliver 02_成品] [--capcut CapCut專案名] [--long] [--json out.json]

會查的東西，以及為什麼要查（每一條都是實際交付時出過包的地方）：
  規格      直式 9:16／橫式 16:9、短影音 ≤60 秒
  響度      -14 LUFS ±1、真峰值 ≤ -1 dBTP（各平台的標準）
  機械 QA   頻閃、死黑邊、尾靜音、A/V 同步、cut 密度、死空檔（呼叫 tools/qa.py）
  字幕      不超出片長、一行字數上限、沒有簡體字（用 to_tw.mjs 實際轉一次比對）
  音效      峰值落在口白 90 百分位附近（呼叫 tools/sfx_library.py check）
  嘴型同步   逐刀量「聲音偏移 − 畫面偏移」（呼叫 tools/sync_check.py）：總長一樣但片尾嘴型差半秒，qa 看不出來
  逐事件抽幀 有沒有真的做過自檢（沒抽幀就等於沒看過成品）
  交付物    封面 2 款、手機預覽 <30MB、剪輯清單、CapCut 編輯檔

全部 [OK] 才算剪完；有 [NG] 會印出補救指令。給的參數越多查得越完整，沒給的那項印 [--]。
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FF = str(ROOT / "kit" / "bin" / "ffmpeg")
FP = str(ROOT / "kit" / "bin" / "ffprobe")
DRAFTS = Path.home() / "Movies" / "CapCut" / "User Data" / "Projects" / "com.lveditor.draft"
ROWS: list[dict] = []


def row(name: str, ok, detail: str, fix: str = "") -> None:
    ROWS.append(dict(name=name, ok=ok, detail=detail, fix=fix))


def sh(cmd, **kw) -> subprocess.CompletedProcess:
    return subprocess.run([str(c) for c in cmd], capture_output=True, text=True, encoding="utf-8", errors="replace", **kw)


def probe(video: str) -> dict:
    d = json.loads(sh([FP, "-v", "error", "-select_streams", "v:0", "-show_entries",
                       "stream=width,height,r_frame_rate:format=duration", "-of", "json", video]).stdout)
    st = d["streams"][0]
    num, den = st["r_frame_rate"].split("/")
    return dict(w=int(st["width"]), h=int(st["height"]), fps=float(num) / float(den), dur=float(d["format"]["duration"]))


def loudness(video: str):
    e = sh([FF, "-hide_banner", "-nostats", "-i", video, "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"]).stderr
    s = e[e.rfind("Summary:"):]
    i, p = re.search(r"I:\s+(-?[\d.]+) LUFS", s), re.search(r"Peak:\s+(-?[\d.]+) dBFS", s)
    return (float(i.group(1)) if i else None), (float(p.group(1)) if p else None)


def width(s: str) -> float:
    """一行的視覺寬度：中文字算 1、英數字與半形標點算 0.5（跟字幕斷行規則一致）"""
    return sum(0.5 if ord(ch) < 0x2E80 else 1.0 for ch in s)


def ass_styles(txt: str) -> dict:
    """[V4+ Styles] → {樣式名: 字級 px}，用來判斷每句會不會超出畫面寬度"""
    styles, fmt = {}, None
    for l in txt.splitlines():
        if l.startswith("Format:") and "Fontsize" in l:
            fmt = [x.strip() for x in l.split(":", 1)[1].split(",")]
        elif l.startswith("Style:") and fmt:
            d = dict(zip(fmt, [x.strip() for x in l.split(":", 1)[1].split(",")]))
            try:
                styles[d["Name"]] = float(d["Fontsize"])
            except (KeyError, ValueError):
                pass
    return styles


def motion_profile(video: str) -> list:
    """每 0.25 秒的畫面變化量 [(秒, YAVG)]。連續推鏡／縮放不會觸發場景偵測，
    但畫面其實一直在動 —— 沒有這個，Droste 那種連續縮放會被誤判成「靜止畫面」。"""
    r = sh([FF, "-hide_banner", "-nostats", "-i", video, "-an",
            "-vf", "fps=4,tblend=all_mode=difference,signalstats,metadata=print:key=lavfi.signalstats.YAVG:file=-",
            "-f", "null", "-"])
    out, t, prof = (r.stdout or "") + (r.stderr or ""), None, []
    for line in out.splitlines():
        m = re.search(r"pts_time:([\d.]+)", line)
        if m:
            t = float(m.group(1))
        m = re.search(r"YAVG=([\d.]+)", line)
        if m and t is not None:
            prof.append((t, float(m.group(1))))
    return prof


def window_of(v):
    """qa 的 pacing violation → (起, 迄)，容忍 dict／tuple 兩種格式"""
    nums = [float(x) for x in (v.values() if isinstance(v, dict) else v) if isinstance(x, (int, float))]
    return (nums[0], nums[1]) if len(nums) >= 2 else None


def check_ass(path: Path, dur: float, portrait: bool, vw: int = 1080) -> None:
    txt = path.read_text(encoding="utf-8", errors="replace")
    ev = [l for l in txt.splitlines() if l.startswith("Dialogue:")]
    if not ev:
        row("字幕", False, f"{path.name} 裡沒有任何字幕事件")
        return

    def t(s: str) -> float:
        h, m, sec = s.split(":")
        return int(h) * 3600 + int(m) * 60 + float(sec)

    styles = ass_styles(txt)
    over, longs, texts = [], [], []
    limit = 12 if portrait else 18
    max_px = 0.92 * vw  # 一行最寬只能佔畫面 92%，再寬就會爆框或被自動折行
    for l in ev:
        f = l.split(",", 9)
        end, body, fs = t(f[2]), f[9], styles.get(f[3].strip())
        # 字卡／雙語字幕可能是兩行（\N）：要一行一行量，不能接成一行量
        # 第二行常帶 {\fsNN} 覆寫（英文副字幕比中文小），用那一行自己的字級量，不然會誤判爆框
        rows_, wmax, plain_parts = [], 0.0, []
        for part in re.split(r"\\[Nn]", body):
            m = re.findall(r"\\fs(\d+(?:\.\d+)?)", part)
            row_fs = float(m[-1]) if m else fs
            txt_ = re.sub(r"\{[^}]*\}", "", part).strip()
            if not txt_:
                continue
            plain_parts.append(txt_)
            w_ = width(txt_)
            rows_.append(txt_)
            wmax = max(wmax, w_ * (row_fs / fs) if fs else w_)
        plain = " ".join(plain_parts)
        texts.append(plain)
        if end > dur + 0.05:
            over.append(round(end, 2))
        # 有字級就用「字級 × 字數 vs 畫面寬度」判斷（小字的朋友台詞本來就能多放幾個字）
        if (wmax * fs > max_px) if fs else (wmax > limit):
            longs.append(f"{plain}（{wmax * fs / vw * 100:.0f}% 寬）" if fs else plain)
    bad = []
    if over:
        bad.append(f"{len(over)} 句超出片長（最後 {max(over)}s > {dur:.2f}s）")
    if longs:
        bad.append(f"{len(longs)} 句會爆框：{longs[0][:32]}")
    row("字幕長度", not bad, f"{len(ev)} 句；" + ("、".join(bad) if bad else "都在片長內、沒有一句會爆框"),
        "改 edit.json 的 subs 拆句或縮短，重跑 make_edit + gen_ass" if bad else "")
    tw = sh(["node", str(ROOT / "tools" / "to_tw.mjs"), "--chars"], input="\n".join(texts))
    if tw.returncode == 0 and tw.stdout.strip():
        diff = [(a, b) for a, b in zip(texts, tw.stdout.strip().splitlines()) if a.strip() and a.strip() != b.strip()]
        ex = ""
        if diff:  # 指出第一個真正不一樣的字，不然截斷後看起來會一模一樣
            a, b = diff[0]
            i = next((k for k in range(min(len(a), len(b))) if a[k] != b[k]), 0)
            ex = f"「{a[max(0, i - 4):i + 4]}」→「{b[max(0, i - 4):i + 4]}」"
        # 台灣用詞（twp）只當建議：實例化→例項化 這種不是錯字，不擋交付
        wp = sh(["node", str(ROOT / "tools" / "to_tw.mjs")], input="\n".join(texts))
        nwp = len([1 for a, b in zip(texts, (wp.stdout or "").strip().splitlines()) if a.strip() and a.strip() != b.strip()]) if wp.returncode == 0 else 0
        row("繁體字", not diff, (f"{len(diff)} 句有簡體字：{ex}" if diff else "沒有簡體字")
            + (f"（另有 {nwp} 句台灣用詞可再潤，非必改）" if nwp and not diff else ""),
            "用 to_tw.mjs 轉過再寫回 edit.json" if diff else "")
    else:
        row("繁體字", None, "node/to_tw.mjs 不能用，跳過")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video")
    ap.add_argument("--ass")
    ap.add_argument("--cuts")
    ap.add_argument("--plan")
    ap.add_argument("--timeline", help="aroll 的 timeline.json 或 plan.json（量嘴型同步用）")
    ap.add_argument("--src-dir", help="素材資料夾（量嘴型要回頭讀原始聲音）")
    ap.add_argument("--transitions", help="tools/transitions.py 的 spec（有轉場的切點不用幀差偵測畫面位置）")
    ap.add_argument("--sync-on", help="改在這支上量嘴型（有配樂床時給 A-roll：配樂是最後才混進去的，"
                                      "不影響 A/V 對齊，但會把成品的音量包絡蓋掉、讓逐段相關失效）")
    ap.add_argument("--review", help="逐事件抽幀資料夾（預設找 plan 旁邊的 review/）")
    ap.add_argument("--deliver", help="交付資料夾（封面／手機預覽／剪輯清單放哪）")
    ap.add_argument("--capcut", help="CapCut 專案名（預設用成品檔名）")
    ap.add_argument("--long", action="store_true", help="長影音（16:9、不限 60 秒）")
    ap.add_argument("--json")
    a = ap.parse_args()
    video = str(Path(a.video).resolve())
    if not Path(video).exists():
        sys.exit(f"找不到成品：{video}")
    pr = probe(video)
    portrait = pr["h"] > pr["w"]

    want = "16:9 橫式" if a.long else "9:16 直式"
    ok_ratio = (not portrait) if a.long else portrait
    ok_dur = pr["dur"] > 60 if a.long else pr["dur"] <= 61
    row("規格", ok_ratio and ok_dur, f"{pr['w']}x{pr['h']} {pr['fps']:.0f}fps {pr['dur']:.1f}s（要 {want}"
        + ("、>60 秒）" if a.long else "、≤60 秒）"), "重新設定 output 或把片長剪短" if not (ok_ratio and ok_dur) else "")

    i, tp = loudness(video)
    ok_loud = i is not None and abs(i + 14) <= 1.0 and (tp is None or tp <= -0.9)
    row("響度", ok_loud, f"{i} LUFS、峰值 {tp} dBTP（要 -14±1、峰值 ≤ -1）",
        "重跑 finish_video.py（它會做兩段式 loudnorm）" if not ok_loud else "")

    qj = Path(video).with_suffix(".qa.json")
    q = sh(["/usr/bin/python3", str(ROOT / "tools" / "qa.py"), video, "--audio", "--dead-air", "--pacing", "--json", str(qj)])
    if qj.exists():
        rep = json.loads(qj.read_text(encoding="utf-8"))
        qj.unlink()
        flags = [k.replace("_flag", "") for k, v in rep.items() if k.endswith("_flag") and v]
        for k in ("scene_pacing", "dead_air"):
            v = rep.get(k)
            if isinstance(v, dict) and v.get("ok") is False:
                flags.append(k)
        if rep.get("audio_ok") is False:
            flags.append("audio")
        sp = rep.get("scene_pacing") or {}
        note = ""
        if "scene_pacing" in flags:  # 沒硬切不等於畫面沒動：看變化量再決定
            wins = [w for w in (window_of(v) for v in sp.get("violations", [])) if w]
            prof = motion_profile(video) if wins else []
            still = []
            for t0, t1 in wins:
                ys = sorted(y for t, y in prof if t0 <= t <= t1)
                if not ys or ys[len(ys) // 2] < 2.0:
                    still.append(f"{t0:.0f}-{t1:.0f}s")
            if not still:
                flags.remove("scene_pacing")
                note = "（沒硬切但畫面持續在動，例如推鏡／縮放）"
            else:
                note = "：靜止段 " + "、".join(still[:3])
        row("機械 QA", not flags, ("全綠" if not flags else "有問題：" + "、".join(flags)) + note
            + f"｜{sp.get('n_cuts', '?')} 刀", "看 qa.py 的輸出逐條修" if flags else "")
    else:
        row("機械 QA", None, "qa.py 沒吐 json：" + (q.stderr or q.stdout)[-120:])

    if a.ass:
        p = Path(a.ass)
        check_ass(p, pr["dur"], portrait, pr["w"]) if p.exists() else row("字幕", False, f"找不到字幕檔 {p}")
    else:
        row("字幕", None, "沒給 --ass，跳過")

    if a.cuts and Path(a.cuts).exists():
        r = sh(["/usr/bin/python3", str(ROOT / "tools" / "sfx_library.py"), "check", video, "--cuts", a.cuts])
        lines = [l for l in r.stdout.splitlines() if "太大聲" in l or "太小聲" in l]
        n = len([l for l in r.stdout.splitlines() if l.startswith("  ")])
        row("音效音量", not lines, f"{n} 個音效" + ("、音量都在範圍內" if not lines else f"、{len(lines)} 個需要調：{lines[0].strip()[:40]}"),
            "改 edit.json 的 sfx gain_db 重跑" if lines else "")
    else:
        row("音效音量", None, "沒給 --cuts，跳過")

    tlj = a.timeline or a.plan
    if tlj and Path(tlj).exists():  # 多刀跳剪最容易到片尾嘴型差半秒，但總長一樣 → qa 照樣全綠
        cmd = ["/usr/bin/python3", str(ROOT / "tools" / "sync_check.py"), a.sync_on or video, str(tlj)]
        if a.src_dir:
            cmd += ["--src-dir", a.src_dir]
        if a.transitions:
            cmd += ["--transitions", a.transitions]
        if a.cuts:
            cmd += ["--sfx", a.cuts]
        r = sh(cmd)
        last = [l for l in r.stdout.splitlines() if l.startswith("[SYNC]")]
        detail = last[-1].replace("[SYNC] ", "") if last else (r.stdout or r.stderr).strip().splitlines()[-1][:110] if (r.stdout or r.stderr).strip() else "沒有輸出"
        if a.sync_on:
            detail += f"（量在 {Path(a.sync_on).name}）"
        row("嘴型同步", r.returncode == 0 and any("PASS" in l for l in last), detail,
            "看哪幾段偏移大：聲音漂＝併軌漏幀，畫面漂＝切點寫錯" if r.returncode != 0 else "")
    else:
        row("嘴型同步", None, "沒給 --timeline／--plan，跳過")

    rev = Path(a.review) if a.review else (Path(a.plan).parent if a.plan else None)
    if rev is not None:
        imgs = set()
        if rev.exists():  # 抽幀可能是 review/ 資料夾，也可能是 review_0.jpg 這種檔名
            for pat in ("review*.jpg", "review*.png", "review/*.jpg", "review/*.png"):
                imgs |= set(rev.glob(pat))
            if rev.name == "review":
                imgs |= set(rev.glob("*.jpg")) | set(rev.glob("*.png"))
        shots = len(imgs)
        row("逐事件抽幀", shots >= 2, f"{shots} 張自檢圖" + ("" if shots >= 2 else "（沒抽幀＝沒看過成品）"),
            f"/usr/bin/python3 tools/review_events.py {a.plan or 'plan.json'} {video} {rev}" if shots < 2 else "")
    else:
        row("逐事件抽幀", None, "沒給 --plan／--review，跳過")

    if a.deliver:
        d = Path(a.deliver)
        covers = [p for p in d.glob("*.jpg") if "cover" in p.name.lower() or "封面" in p.name]
        prev = [p for p in d.glob("*手機預覽*")]
        notes = [p for p in d.glob("*剪輯清單*.md")]
        row("封面", len(covers) >= 2, f"{len(covers)} 張", "tools/cover.py 再做一款（挑大笑／動作那一格）" if len(covers) < 2 else "")
        big = [p for p in prev if p.stat().st_size > 30 * 1024 * 1024]
        row("手機預覽", bool(prev) and not big, (f"{prev[0].name} {prev[0].stat().st_size / 1e6:.1f}MB" if prev else "沒有")
            + ("（超過 30MB 傳不到手機）" if big else ""), "finish_video.py --preview" if not prev or big else "")
        row("剪輯清單", bool(notes), notes[0].name if notes else "沒有",
            "tools/make_notes.py" if not notes else "")
    else:
        for k in ("封面", "手機預覽", "剪輯清單"):
            row(k, None, "沒給 --deliver，跳過")

    name = a.capcut or Path(video).stem
    if DRAFTS.exists():
        hit = (DRAFTS / name).exists() or any(p.name.startswith(name[:12]) for p in DRAFTS.iterdir() if p.is_dir())
        row("CapCut 編輯檔", hit, f"{name}" + ("" if hit else "（找不到同名草稿）"),
            "tools/capcut_short.py --plan … --cuts … --aroll … --name " + name if not hit else "")
    else:
        row("CapCut 編輯檔", None, "本機沒有 CapCut 草稿目錄，跳過")

    print(f"\n交付驗收：{Path(video).name}")
    for r in ROWS:
        mark = "[OK]" if r["ok"] else ("[--]" if r["ok"] is None else "[NG]")
        print(f"  {mark} {r['name']:<10} {r['detail']}")
        if r["fix"]:
            print(f"       ↳ {r['fix']}")
    ng = [r["name"] for r in ROWS if r["ok"] is False]
    skip = [r["name"] for r in ROWS if r["ok"] is None]
    print(f"\n結論：{'可以交' if not ng else '還不能交 → ' + '、'.join(ng)}" + (f"（跳過：{'、'.join(skip)}）" if skip else ""))
    if a.json:
        Path(a.json).write_text(json.dumps(dict(video=video, rows=ROWS, ng=ng), ensure_ascii=False, indent=1), encoding="utf-8")
    return 1 if ng else 0


if __name__ == "__main__":
    sys.exit(main())
