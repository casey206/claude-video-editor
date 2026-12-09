#!/usr/bin/env bash
# scripts/setup.sh — 一鍵把剪片環境裝好（可以重跑；已經有的會略過）
#
#   bash scripts/setup.sh [--no-whisper] [--no-fonts] [--python /path/to/python3]
#
# 會做的事（除了 whisper 模型快取在 ~/.cache/whisper，其他全部裝在這個 skill 資料夾裡，刪資料夾就移除乾淨）：
#   1. Node 套件 → scripts/node_modules：tsx、zod、opencc-js、ffmpeg-static（含 libass 的 ffmpeg），約 70MB
#   2. 找不到 ffprobe 時補裝 ffprobe-static（約 330MB，含各平台；有 Homebrew 的話 brew install ffmpeg 比較小）
#   3. Python 套件：先找一支已經裝齊的 python；沒有就建 <skill>/.venv 裝 numpy pillow qrcode edge-tts openai-whisper
#      （openai-whisper 會帶 torch，約 1–2GB；只想先試渲染可加 --no-whisper）
#   4. 字型 → assets/fonts（約 200MB）
#   5. 跑 doctor.py 驗收
set -uo pipefail
S="$(cd "$(dirname "$0")" && pwd)"
SKILL="$(dirname "$S")"
WHISPER=1; FONTS=1; PYBIN=""
while [ $# -gt 0 ]; do
  case "$1" in
    --no-whisper) WHISPER=0 ;;
    --no-fonts) FONTS=0 ;;
    --python) PYBIN="${2:-}"; shift ;;
    -h|--help) sed -n '2,15p' "$0"; exit 0 ;;
    *) echo "未知參數：$1"; exit 2 ;;
  esac
  shift
done
step() { printf '\n== %s ==\n' "$1"; }

step "1/5 Node 套件（scripts/node_modules）"
if ! command -v node >/dev/null 2>&1; then
  echo "找不到 node：先安裝 Node 18+（macOS: brew install node；或到 https://nodejs.org 下載），再重跑這支。"
  exit 1
fi
NODE_MAJOR="$(node -p 'process.versions.node.split(".")[0]')"
if [ "$NODE_MAJOR" -lt 18 ]; then echo "Node 版本太舊（$(node -v)），需要 18 以上"; exit 1; fi
(cd "$S" && npm install --no-audit --no-fund) || { echo "npm install 失敗（網路？）"; exit 1; }
if "$S/node_modules/ffmpeg-static/ffmpeg" -hide_banner -filters 2>/dev/null | grep -qE " ass "; then
  echo "ffmpeg-static：libass ✓"
else
  echo "⚠️ ffmpeg-static 沒有 libass 或下載失敗 → 可改 brew install ffmpeg-full，並 export VEK_FFMPEG=/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg"
fi

step "2/5 ffprobe"
if command -v ffprobe >/dev/null 2>&1 || [ -x /opt/homebrew/opt/ffmpeg-full/bin/ffprobe ] || [ -x /usr/local/opt/ffmpeg-full/bin/ffprobe ]; then
  echo "ffprobe ✓"
else
  echo "沒有 ffprobe → 補裝 ffprobe-static（有 Homebrew 的話，Ctrl-C 後改跑 brew install ffmpeg 比較省空間）"
  (cd "$S" && npm install --no-audit --no-fund --no-save ffprobe-static@3.1.0) || echo "⚠️ ffprobe-static 安裝失敗"
fi

step "3/5 Python 套件"
MODS="numpy PIL qrcode edge_tts"
[ "$WHISPER" = 1 ] && MODS="$MODS whisper"
missing_mods() {  # 印出這支 python 缺的模組；python 不能跑就印 BROKEN
  "$1" -c 'import importlib.util as u, sys; print(" ".join(m for m in sys.argv[1:] if u.find_spec(m) is None))' $MODS 2>/dev/null || echo BROKEN
}
PYSEL=""
for c in "$PYBIN" "${VEK_PYTHON:-}" "$SKILL/.venv/bin/python" /usr/bin/python3 "$(command -v python3 || true)"; do
  [ -n "$c" ] && [ -x "$c" ] || continue
  if [ -z "$(missing_mods "$c")" ]; then PYSEL="$c"; echo "已有裝齊的 python：$c"; break; fi
done
if [ -z "$PYSEL" ]; then
  VENV="$SKILL/.venv"
  PIP_PKGS="numpy pillow qrcode edge-tts"
  [ "$WHISPER" = 1 ] && PIP_PKGS="$PIP_PKGS openai-whisper"
  if [ ! -x "$VENV/bin/python" ]; then
    if command -v uv >/dev/null 2>&1; then
      echo "用 uv 建 $VENV（Python 3.12）"
      uv venv "$VENV" --python 3.12 || { echo "uv venv 失敗"; exit 1; }
    else
      BASE=""
      for v in python3.12 python3.11 python3.10 python3.13 python3; do  # torch 對 3.14 以上可能還沒有 wheel
        p="$(command -v "$v" || true)"; [ -n "$p" ] || continue
        ok="$("$p" -c 'import sys; print(int((3,9) <= sys.version_info[:2] <= (3,13)))' 2>/dev/null || echo 0)"
        [ "$ok" = 1 ] && { BASE="$p"; break; }
      done
      [ -n "$BASE" ] || { echo "找不到 Python 3.9–3.13（macOS: brew install python@3.12，或裝 uv：brew install uv）"; exit 1; }
      echo "用 $BASE 建 $VENV"
      "$BASE" -m venv "$VENV" || { echo "建 venv 失敗"; exit 1; }
    fi
  fi
  echo "安裝：$PIP_PKGS（whisper 第一次會比較久）"
  if command -v uv >/dev/null 2>&1; then
    uv pip install --python "$VENV/bin/python" $PIP_PKGS || { echo "pip 安裝失敗"; exit 1; }
  else
    "$VENV/bin/python" -m pip install -q -U pip && "$VENV/bin/python" -m pip install $PIP_PKGS || { echo "pip 安裝失敗"; exit 1; }
  fi
  PYSEL="$VENV/bin/python"
fi

step "4/5 字型（assets/fonts）"
if [ "$FONTS" = 1 ]; then
  bash "$S/fetch_fonts.sh" | tail -3 || echo "⚠️ 有字型沒下載成功，網路恢復後重跑 bash scripts/fetch_fonts.sh"
else
  echo "略過（--no-fonts）"
fi

step "5/5 驗收"
"$PYSEL" "$S/doctor.py"
