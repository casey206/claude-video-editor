#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
doctor.py — 剪片環境健檢：這台電腦能不能跑這個 skill、缺什麼、怎麼補。每個 session 第一次剪片先跑。
只用 Python 標準函式庫，任何 python3 都能執行。

    python3 scripts/doctor.py          # 報告 + 最後印出 S= / PY= / TSX= 指令前綴
    python3 scripts/doctor.py --json   # 給程式讀

檢查：
  ffmpeg   有沒有 libass（ass filter）與 drawtext → 沒有的話字幕字卡燒不上去（Homebrew 的 ffmpeg 就是沒有）
  ffprobe  找得到就好
  node     ≥ 18，scripts/node_modules 裝好 tsx / zod / ffmpeg-static / opencc-js
  python   哪一支 python 有 numpy / PIL / whisper（必需），qrcode / edge_tts（選用）
  字型     assets/fonts 裡 styles.json 用到的字型齊不齊
  其他     whisper 模型快取、CapCut（只影響「匯出 CapCut 草稿」）
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _vek  # noqa: E402

REQUIRED_PY = ["numpy", "PIL", "whisper"]
OPTIONAL_PY = ["qrcode", "edge_tts"]
NODE_PKGS = ["tsx", "zod", "ffmpeg-static", "opencc-js"]
PY_PROBE = ("import importlib.util as u, json, sys\n"
            "mods = sys.argv[1].split(',')\n"
            "print(json.dumps({'version': '.'.join(map(str, sys.version_info[:3])), "
            "'mods': {m: u.find_spec(m) is not None for m in mods}}))")


def run(cmd: list[str], timeout: int = 30) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except Exception:
        return None


def check_ffmpeg() -> dict:
    cands = []
    for exe in _vek.ffmpeg_candidates():
        r = run([exe, "-hide_banner", "-filters"])
        names = {ln.split()[1] for ln in (r.stdout if r else "").splitlines() if len(ln.split()) > 1}
        v = run([exe, "-version"])
        ver = (v.stdout.splitlines()[0].split()[2] if v and v.stdout else "?")
        cands.append({"path": exe, "version": ver, "libass": "ass" in names, "drawtext": "drawtext" in names})
    good = next((c for c in cands if c["libass"] and c["drawtext"]), None)
    return {"selected": _vek.FFMPEG, "candidates": cands, "ok": bool(good) and good["path"] == _vek.FFMPEG, "good": good}


def check_node() -> dict:
    node = shutil.which("node")
    info = {"node": node, "version": None, "pkgs": {}, "ok": False}
    if not node:
        return info
    r = run([node, "-p", "process.versions.node"])
    info["version"] = r.stdout.strip() if r else None
    nm = _vek.SCRIPTS / "node_modules"
    info["pkgs"] = {p: (nm / p / "package.json").exists() for p in NODE_PKGS}
    major = int((info["version"] or "0").split(".")[0] or 0)
    info["tsx"] = str(nm / ".bin" / ("tsx.cmd" if _vek.IS_WIN else "tsx"))
    info["ok"] = major >= 18 and all(info["pkgs"].values()) and Path(info["tsx"]).exists()
    return info


def check_python() -> dict:
    cands: list[str] = []
    for c in [os.environ.get("VEK_PYTHON"), _vek.SKILL / ".venv" / "bin" / "python", sys.executable, "/usr/bin/python3",
              shutil.which("python3.12"), shutil.which("python3.11"), shutil.which("python3.10"), shutil.which("python3"),
              "/opt/homebrew/bin/python3", "/usr/local/bin/python3"]:
        if c and Path(c).exists():
            rp = os.path.realpath(c)
            if all(os.path.realpath(x) != rp for x in cands):
                cands.append(str(c))
    results = []
    for py in cands:
        r = run([py, "-c", PY_PROBE, ",".join(REQUIRED_PY + OPTIONAL_PY)], timeout=60)
        try:
            d = json.loads(r.stdout) if r and r.returncode == 0 else None
        except Exception:
            d = None
        if d:
            d["path"] = py
            d["score"] = sum(d["mods"][m] for m in REQUIRED_PY) * 10 + sum(d["mods"][m] for m in OPTIONAL_PY)
            results.append(d)
    best = max(results, key=lambda d: d["score"], default=None)  # 同分取前面的（優先序）
    return {"selected": best, "candidates": results,
            "ok": bool(best) and all(best["mods"][m] for m in REQUIRED_PY),
            "core_ok": bool(best) and best["mods"]["numpy"] and best["mods"]["PIL"]}


def check_fonts() -> dict:
    st = _vek.load_styles()
    files = sorted({f["file"] for f in st["fonts"].values()} | {"NotoEmoji-Variable.ttf"})
    missing = [f for f in files if not (_vek.FONTS_DIR / f).exists()]
    return {"dir": str(_vek.FONTS_DIR), "total": len(files), "missing": missing, "ok": not missing}


def check_misc() -> dict:
    wc = Path.home() / ".cache" / "whisper"
    models = sorted(p.stem for p in wc.glob("*.pt")) if wc.exists() else []
    capcut_app = Path("/Applications/CapCut.app").exists()
    drafts = Path(os.environ.get("CAPCUT_USER_DATA") or (Path.home() / "Movies" / "CapCut" / "User Data")) / "Projects" / "com.lveditor.draft"
    return {"whisper_models": models, "capcut_app": capcut_app, "capcut_drafts": drafts.exists()}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    ff, node, py, fonts, misc = check_ffmpeg(), check_node(), check_python(), check_fonts(), check_misc()
    ffprobe_ok = bool(shutil.which(_vek.FFPROBE) or Path(_vek.FFPROBE).exists())
    fixes: list[str] = []
    if not ff["ok"]:
        if ff["good"]:
            fixes.append(f"有含 libass 的 ffmpeg 但沒被選到 → export VEK_FFMPEG=\"{ff['good']['path']}\"")
        else:
            fixes.append("ffmpeg 沒有 libass / drawtext → bash scripts/setup.sh（會裝含 libass 的 ffmpeg-static）；或 brew install ffmpeg-full")
    if not ffprobe_ok:
        fixes.append("找不到 ffprobe → brew install ffmpeg（或 bash scripts/setup.sh 會補裝 ffprobe-static）")
    if not node["node"]:
        fixes.append("找不到 node → 安裝 Node 18+（macOS: brew install node；或 https://nodejs.org）後跑 bash scripts/setup.sh")
    elif not node["ok"]:
        fixes.append("Node 套件沒裝齊 → bash scripts/setup.sh（或 cd scripts && npm install）")
    if not py["ok"]:
        miss = [m for m in REQUIRED_PY if not (py["selected"] or {}).get("mods", {}).get(m)]
        fixes.append(f"Python 缺 {' '.join(miss) or '套件'} → bash scripts/setup.sh（建 <skill>/.venv 裝 numpy pillow openai-whisper qrcode edge-tts）")
    if not fonts["ok"]:
        fixes.append(f"字型缺 {len(fonts['missing'])}/{fonts['total']} → bash scripts/fetch_fonts.sh（約 200MB）")

    core = ff["ok"] and ffprobe_ok and node["ok"] and py["core_ok"]
    verdict = "READY" if core and py["ok"] and fonts["ok"] else ("PARTIAL" if core else "NOT_READY")
    py_path = (py["selected"] or {}).get("path") or "python3"
    report = {"verdict": verdict, "skill_dir": str(_vek.SKILL), "ffmpeg": ff, "ffprobe": _vek.FFPROBE, "ffprobe_ok": ffprobe_ok,
              "node": node, "python": py, "fonts": fonts, "misc": misc, "fixes": fixes,
              "prefix": {"S": str(_vek.SKILL), "PY": py_path, "TSX": node.get("tsx")}}
    if a.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
        sys.exit(0 if core else 1)

    mk = lambda ok: "[OK]  " if ok else "[缺]  "  # noqa: E731
    print("== video-editor-kit 環境健檢 ==")
    sel = next((c for c in ff["candidates"] if c["path"] == ff["selected"]), None)
    print(mk(ff["ok"]) + f"ffmpeg   {ff['selected']}" + (f"（{sel['version']}，libass {'✓' if sel['libass'] else '✗'}、drawtext {'✓' if sel['drawtext'] else '✗'}）" if sel else "（找不到）"))
    print(mk(ffprobe_ok) + f"ffprobe  {_vek.FFPROBE}")
    print(mk(node["ok"]) + f"node     {node['version'] or '找不到'}；node_modules：" + " ".join(f"{p}{'✓' if ok else '✗'}" for p, ok in node["pkgs"].items()))
    s = py["selected"]
    print(mk(py["ok"]) + (f"python   {s['path']}（{s['version']}）：" + " ".join(f"{m}{'✓' if s['mods'][m] else '✗'}" for m in REQUIRED_PY + OPTIONAL_PY) if s else "python   找不到可用的 python3"))
    print(mk(fonts["ok"]) + f"字型     {fonts['total'] - len(fonts['missing'])}/{fonts['total']} 在 {fonts['dir']}")
    print("[--]  whisper 模型快取：" + (", ".join(misc["whisper_models"]) if misc["whisper_models"] else "還沒有（第一次轉錄會下載，medium 約 1.5GB）"))
    print("[--]  CapCut：" + ("已安裝" if misc["capcut_app"] else "未安裝") + ("、有草稿資料夾" if misc["capcut_drafts"] else "") + "（只影響匯出 CapCut 草稿）")
    print("\n指令前綴（之後的指令都用這三個變數）：")
    print(f'  S="{_vek.SKILL}"')
    print(f'  PY="{py_path}"')
    print(f'  TSX="{node.get("tsx")}"')
    if fixes:
        print("\n要補的東西：")
        for i, f in enumerate(fixes, 1):
            print(f"  {i}. {f}")
    print("\n結論：" + {"READY": "READY — 全部功能可用",
                       "PARTIAL": "PARTIAL — 可以渲染與 QA，但缺轉錄（whisper）或字型；補齊前不要做需要它們的步驟",
                       "NOT_READY": "NOT_READY — 先補上面的東西（通常一句 bash scripts/setup.sh）"}[verdict])
    sys.exit(0 if core else 1)


if __name__ == "__main__":
    main()
