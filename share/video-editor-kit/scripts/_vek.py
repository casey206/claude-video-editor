# -*- coding: utf-8 -*-
"""
_vek.py — video-editor-kit 的共用環境解析。每支 Python 腳本開頭 `import _vek` 就好。

為什麼要有它：這個 skill 會被裝到別人的電腦，ffmpeg / 字型的位置每台都不一樣。
尤其 Homebrew 的 ffmpeg（8.x）沒有 libass、也沒有 drawtext → 字幕字卡燒不上去，所以要主動挑對的那支。

解析順序（第一個存在的就用）：
  ffmpeg  : $VEK_FFMPEG → scripts/node_modules/ffmpeg-static/ffmpeg（含 libass）
            → Homebrew ffmpeg-full（keg-only）→ PATH 上的 ffmpeg
  ffprobe : $VEK_FFPROBE → 跟 ffmpeg 同資料夾的 ffprobe → scripts/node_modules/ffprobe-static → PATH 上的 ffprobe
  字型    : $VEK_FONTS_DIR → <skill>/assets/fonts（scripts/fetch_fonts.sh 下載）

import 時會把選到的 ffmpeg / ffprobe 所在資料夾排到 PATH 最前面，
所以腳本裡直接呼叫 "ffmpeg" / "ffprobe" 也會拿到同一支。
"""
from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
SKILL = SCRIPTS.parent
STYLES_PATH = SCRIPTS / "styles.json"
FONTS_DIR = Path(os.environ.get("VEK_FONTS_DIR") or (SKILL / "assets" / "fonts")).expanduser()
IS_WIN = sys.platform == "win32"
_ORIG_PATH = os.environ.get("PATH", "")  # 還沒被本檔改過的 PATH（列候選時用，不然 Homebrew 那支會被遮住）

for _s in (sys.stdout, sys.stderr):  # 非 UTF-8 終端機（Windows cp950）印中文不炸
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass


def _exe(p) -> str | None:
    if not p:
        return None
    p = Path(p).expanduser()
    return str(p) if p.is_file() and os.access(p, os.X_OK) else None


def _static_ffprobe() -> str | None:
    plat = {"darwin": "darwin", "linux": "linux", "win32": "win32"}.get(sys.platform, sys.platform)
    m = platform.machine().lower()
    arch = {"arm64": "arm64", "aarch64": "arm64", "x86_64": "x64", "amd64": "x64", "i386": "ia32", "i686": "ia32"}.get(m, m)
    return _exe(SCRIPTS / "node_modules" / "ffprobe-static" / "bin" / plat / arch / ("ffprobe.exe" if IS_WIN else "ffprobe"))


def ffmpeg_candidates() -> list[str]:
    """所有找得到的 ffmpeg，依優先序（doctor.py 會逐一檢查哪支有 libass）。"""
    c = [os.environ.get("VEK_FFMPEG"),
         SCRIPTS / "node_modules" / "ffmpeg-static" / ("ffmpeg.exe" if IS_WIN else "ffmpeg"),
         "/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg",
         "/usr/local/opt/ffmpeg-full/bin/ffmpeg"]
    out: list[str] = []
    for e in map(_exe, c):
        if e and e not in out:
            out.append(e)
    w = shutil.which("ffmpeg", path=_ORIG_PATH)
    if w and w not in out:
        out.append(w)
    return out


def _find_ffprobe(ffmpeg: str) -> str:
    sib = Path(ffmpeg).with_name("ffprobe.exe" if IS_WIN else "ffprobe") if os.path.dirname(ffmpeg) else None
    for e in (_exe(os.environ.get("VEK_FFPROBE")), _exe(sib), _static_ffprobe(), shutil.which("ffprobe", path=_ORIG_PATH)):
        if e:
            return e
    return "ffprobe"


FFMPEG = (ffmpeg_candidates() or ["ffmpeg"])[0]
FFPROBE = _find_ffprobe(FFMPEG)


def _prepend_path() -> None:
    dirs: list[str] = []
    for exe in (FFMPEG, FFPROBE):
        d = os.path.dirname(exe)
        if d and d not in dirs:
            dirs.append(d)
    if dirs:
        os.environ["PATH"] = os.pathsep.join(dirs + [os.environ.get("PATH", "")])


_prepend_path()


def has_filter(name: str, ffmpeg: str | None = None) -> bool:
    """這支 ffmpeg 有沒有某個 filter（ass / subtitles / drawtext …）。"""
    try:
        r = subprocess.run([ffmpeg or FFMPEG, "-hide_banner", "-filters"], capture_output=True, text=True, timeout=30)
    except Exception:
        return False
    return any(len(ln.split()) > 1 and ln.split()[1] == name for ln in r.stdout.splitlines())


def load_styles() -> dict:
    return json.loads(STYLES_PATH.read_text(encoding="utf-8"))


def font_file(key: str, styles: dict | None = None) -> Path:
    """styles.json 的字型 key（rounded / gothic-black …）→ 字型檔路徑。"""
    st = styles or load_styles()
    f = st["fonts"].get(key) or st["fonts"]["rounded"]
    return FONTS_DIR / f["file"]


_SYSTEM_CJK = [
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/Library/Fonts/Arial Unicode.ttf",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "C:/Windows/Fonts/msjhbd.ttc",
]


def ui_font_path() -> str | None:
    """標註用中文字型（抽幀條、take 對照表上的小字）：自帶圓體 → 系統中文字型。"""
    for p in [FONTS_DIR / "GenSenRounded2TW-B.otf", FONTS_DIR / "NotoSansCJKtc-Bold.otf", *_SYSTEM_CJK]:
        if Path(p).is_file():
            return str(p)
    return None


def ui_font(size: int):
    from PIL import ImageFont
    p = ui_font_path()
    if p:
        try:
            return ImageFont.truetype(p, size)
        except Exception:
            pass
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # Pillow < 10.1
        return ImageFont.load_default()


if __name__ == "__main__":
    print(json.dumps({"ffmpeg": FFMPEG, "ffprobe": FFPROBE, "fonts_dir": str(FONTS_DIR),
                      "ffmpeg_candidates": ffmpeg_candidates()}, ensure_ascii=False, indent=2))
