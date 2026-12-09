#!/usr/bin/env bash
# setup.sh — 把「Claude 當導演」剪片工作室裝到這台 Mac（可重跑；已經有的會略過）
#
#   bash setup.sh                 # 全部：skill、Node 套件、ffmpeg、Python 套件、字型、模型預熱、驗收
#   bash setup.sh --check         # 只檢查不安裝（每個 session 第一次剪片前跑這個，約 3 秒）
#   bash setup.sh --skill-only    # 只把 share/video-editor 裝到 ~/.claude/skills/video-editor（改完 skill 後同步用）
#   bash setup.sh --no-models     # 不預先下載 whisper 模型（約 2GB）與 u2net（176MB）；第一次用到時才會自動下載
#   bash setup.sh --no-fonts      # 不下載字型
#
# 裝在哪：
#   ~/.claude/skills/video-editor/   skill（從 share/video-editor 複製；另外寫一個 ROOT 檔記住這個 repo 的路徑）
#   app/node_modules/                tsx、zod、opencc-js、ffmpeg-static、ffprobe-static（略過 Electron 的大檔）
#   kit/bin/ffmpeg, ffprobe          從 app/node_modules 複製（含 libass；Homebrew 的 ffmpeg 沒有 libass）
#   /usr/bin/python3 --user          numpy pillow opencv whisper(torch) edge-tts rembg onnxruntime scipy requests qrcode
#   kit/assets/fonts/                tools/fetch_fonts.sh 下載的 OFL 繁中字型
#   ~/.cache/whisper, ~/.u2net       模型快取
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MODE=all; MODELS=1; FONTS=1
for a in "$@"; do
  case "$a" in
    --check) MODE=check ;;
    --skill-only) MODE=skill ;;
    --no-models) MODELS=0 ;;
    --no-fonts) FONTS=0 ;;
    -h|--help) sed -n '2,18p' "$0"; exit 0 ;;
    *) echo "未知參數：$a"; exit 2 ;;
  esac
done
R="\033[31m"; G="\033[32m"; Y="\033[33m"; N="\033[0m"
ok()   { printf "${G}[OK]${N} %s\n" "$1"; }
ng()   { printf "${R}[NG]${N} %s\n" "$1"; FAILS=$((FAILS+1)); }
warn() { printf "${Y}[..]${N} %s\n" "$1"; WARNS=$((WARNS+1)); }
step() { printf '\n== %s ==\n' "$1"; }
FAILS=0; WARNS=0
PY=/usr/bin/python3
[ -x "$PY" ] || PY="$(command -v python3 || true)"
ARCH="$(uname -m)"; [ "$ARCH" = "x86_64" ] && ARCH=x64

# ───────────────────────── 1. skill ─────────────────────────
step "1/7 skill → ~/.claude/skills/video-editor"
SRC="$ROOT/share/video-editor"; DST="$HOME/.claude/skills/video-editor"
if [ ! -f "$SRC/SKILL.md" ]; then ng "找不到 $SRC/SKILL.md（repo 不完整）"; fi
if [ "$MODE" != check ]; then
  mkdir -p "$HOME/.claude/skills"
  rsync -a --delete --exclude .DS_Store "$SRC/" "$DST/" && printf '%s\n' "$ROOT" > "$DST/ROOT"
fi
if [ -f "$DST/SKILL.md" ] && diff -rq --exclude ROOT --exclude .DS_Store "$SRC" "$DST" >/dev/null 2>&1; then
  ok "skill 已安裝且與 repo 一致（$DST）"
elif [ -f "$DST/SKILL.md" ]; then
  warn "skill 已安裝但與 share/video-editor 不同 → bash setup.sh --skill-only"
else
  ng "skill 未安裝 → bash setup.sh --skill-only"
fi
if [ -f "$DST/ROOT" ] && [ "$(cat "$DST/ROOT")" = "$ROOT" ]; then ok "ROOT 檔指向 $ROOT"; else warn "ROOT 檔沒有或指向別處 → bash setup.sh --skill-only"; fi
[ "$MODE" = skill ] && exit 0

# ───────────────────────── 2. Node ─────────────────────────
step "2/7 Node 套件（app/node_modules）"
if ! command -v node >/dev/null 2>&1; then
  ng "找不到 node：brew install node（或 https://nodejs.org），需要 18 以上"
else
  NODE_MAJOR="$(node -p 'process.versions.node.split(".")[0]')"
  if [ "$NODE_MAJOR" -lt 18 ]; then ng "Node $(node -v) 太舊，需要 18 以上"; else ok "node $(node -v)"; fi
  NEED_NPM=0
  for m in tsx zod opencc-js ffmpeg-static ffprobe-static; do [ -d "$ROOT/app/node_modules/$m" ] || NEED_NPM=1; done
  if [ "$NEED_NPM" = 1 ]; then
    if [ "$MODE" = check ]; then ng "app/node_modules 不完整 → cd app && ELECTRON_SKIP_BINARY_DOWNLOAD=1 npm install"
    else
      echo "npm install（略過 Electron 二進位檔，約 1–3 分鐘）"
      (cd "$ROOT/app" && ELECTRON_SKIP_BINARY_DOWNLOAD=1 npm install --no-audit --no-fund) \
        && ok "app/node_modules 裝好" || ng "npm install 失敗（網路？）"
    fi
  else ok "app/node_modules 齊全"; fi
fi

# ───────────────────────── 3. ffmpeg ─────────────────────────
step "3/7 ffmpeg / ffprobe（kit/bin，含 libass）"
FFS="$ROOT/app/node_modules/ffmpeg-static/ffmpeg"
FPS="$ROOT/app/node_modules/ffprobe-static/bin/darwin/$ARCH/ffprobe"
if [ "$MODE" != check ]; then
  mkdir -p "$ROOT/kit/bin"
  [ -x "$ROOT/kit/bin/ffmpeg" ]  || { [ -f "$FFS" ] && cp "$FFS" "$ROOT/kit/bin/ffmpeg" && chmod +x "$ROOT/kit/bin/ffmpeg"; }
  [ -x "$ROOT/kit/bin/ffprobe" ] || { [ -f "$FPS" ] && cp "$FPS" "$ROOT/kit/bin/ffprobe" && chmod +x "$ROOT/kit/bin/ffprobe"; }
fi
if [ -x "$ROOT/kit/bin/ffmpeg" ] && "$ROOT/kit/bin/ffmpeg" -hide_banner -filters 2>/dev/null | grep -E "^ ... ass " >/dev/null; then
  ok "kit/bin/ffmpeg（$("$ROOT/kit/bin/ffmpeg" -version | head -1 | cut -d' ' -f3)，libass ✓）"
elif [ -x "$ROOT/kit/bin/ffmpeg" ]; then ng "kit/bin/ffmpeg 沒有 libass → rm kit/bin/ffmpeg 後重跑 setup.sh"
else ng "沒有 kit/bin/ffmpeg → 先完成第 2 步再重跑 setup.sh（會從 app/node_modules/ffmpeg-static 複製）"; fi
if [ -x "$ROOT/kit/bin/ffprobe" ] && "$ROOT/kit/bin/ffprobe" -version >/dev/null 2>&1; then ok "kit/bin/ffprobe"
else ng "沒有 kit/bin/ffprobe → 先完成第 2 步再重跑 setup.sh（會從 ffprobe-static 複製 darwin/$ARCH）"; fi

# ───────────────────────── 4. Python ─────────────────────────
step "4/7 Python 套件（$PY）"
if [ ! -x "$PY" ]; then ng "找不到 python3：xcode-select --install 會帶來 /usr/bin/python3（3.9）"
else
  PYV="$("$PY" -c 'import sys;print("%d.%d"%sys.version_info[:2])')"
  case "$PYV" in 3.9|3.10|3.11|3.12|3.13) ok "python $PYV（$PY）";; *) warn "python $PYV：torch/whisper 對 3.14 以上可能沒有 wheel；建議用 /usr/bin/python3";; esac
  MISSING="$("$PY" - <<'PYEOF'
import importlib.util as u
mods = {"numpy":"numpy","PIL":"pillow","cv2":"opencv-python-headless","whisper":"openai-whisper","edge_tts":"edge-tts",
        "rembg":"rembg","onnxruntime":"onnxruntime","scipy":"scipy","requests":"requests","qrcode":"qrcode"}
print(" ".join(pkg for m,pkg in mods.items() if u.find_spec(m) is None))
PYEOF
)"
  if [ -z "$MISSING" ]; then ok "numpy pillow opencv whisper edge-tts rembg onnxruntime scipy requests qrcode 都在"
  elif [ "$MODE" = check ]; then ng "缺 Python 套件：$MISSING → $PY -m pip install --user $MISSING"
  else
    echo "pip install --user $MISSING（含 torch 時約 1–2GB，要幾分鐘）"
    "$PY" -m pip install --user -q $MISSING && ok "Python 套件裝好" || ng "pip 安裝失敗：$MISSING"
  fi
fi

# ───────────────────────── 5. 字型 ─────────────────────────
step "5/7 字型（kit/assets/fonts）"
FONT_MISSING="$("$PY" - "$ROOT" <<'PYEOF'
import json,sys,pathlib
root=pathlib.Path(sys.argv[1]); d=json.load(open(root/"tools/styles.json",encoding="utf-8"))
print(" ".join(sorted({v["file"] for v in d.get("fonts",{}).values() if "file" in v and not (root/"kit/assets/fonts"/v["file"]).exists()})))
PYEOF
)"
if [ -z "$FONT_MISSING" ]; then ok "styles.json 用到的字型都在"
elif [ "$FONTS" = 0 ] || [ "$MODE" = check ]; then ng "缺字型：$FONT_MISSING → zsh tools/fetch_fonts.sh"
else
  echo "下載字型（約 100MB）"; zsh "$ROOT/tools/fetch_fonts.sh" | tail -3
  FONT_MISSING2="$("$PY" - "$ROOT" <<'PYEOF'
import json,sys,pathlib
root=pathlib.Path(sys.argv[1]); d=json.load(open(root/"tools/styles.json",encoding="utf-8"))
print(" ".join(sorted({v["file"] for v in d.get("fonts",{}).values() if "file" in v and not (root/"kit/assets/fonts"/v["file"]).exists()})))
PYEOF
)"
  [ -z "$FONT_MISSING2" ] && ok "字型下載完成" || ng "還缺字型：$FONT_MISSING2（網路恢復後重跑 zsh tools/fetch_fonts.sh）"
fi

# ───────────────────────── 6. 模型 ─────────────────────────
step "6/7 模型快取（~/.cache/whisper、~/.u2net）"
for m in medium small base; do
  if [ -f "$HOME/.cache/whisper/$m.pt" ]; then ok "whisper $m.pt"
  elif [ "$MODE" = check ] || [ "$MODELS" = 0 ]; then warn "whisper $m 還沒下載（第一次轉錄時自動下載；medium 1.5GB）"
  else echo "下載 whisper $m…"; "$PY" -c "import whisper; whisper.load_model('$m')" >/dev/null 2>&1 && ok "whisper $m.pt" || warn "whisper $m 下載失敗（之後會自動重試）"; fi
done
if [ -f "$HOME/.u2net/u2net.onnx" ]; then ok "u2net.onnx（去人像字卡用）"
elif [ "$MODE" = check ] || [ "$MODELS" = 0 ]; then warn "u2net 還沒下載（第一次做去人像字卡時自動下載，176MB）"
else "$PY" -c "from rembg import new_session; new_session('u2net')" >/dev/null 2>&1 && ok "u2net.onnx" || warn "u2net 下載失敗（之後會自動重試）"; fi

# ───────────────────────── 7. 外部 app ─────────────────────────
step "7/7 外部 app（要自己從 App Store 裝）"
[ -d "/Applications/iMovie.app/Contents/Resources/iMovie Sound Effects" ] && ok "iMovie（免版稅音效庫）" || warn "沒有 iMovie → App Store 免費安裝；沒有它 sfx_library.py 找不到音效"
if [ -d "/Applications/CapCut.app" ]; then
  ok "CapCut"
  [ -d "$HOME/Movies/CapCut/User Data/Projects/com.lveditor.draft" ] && ok "CapCut 草稿目錄存在" || warn "CapCut 還沒建過專案 → 開一次 CapCut 建個空專案，草稿目錄才會出現"
else warn "沒有 CapCut（國際版）→ 不裝也能出成品 mp4，只是沒有 CapCut 編輯檔"; fi

printf '\n'
if [ "$FAILS" = 0 ]; then
  printf "${G}READY${N}：剪片環境可用（%s 個提醒）。在 Claude Code 說「幫我剪片」即可；每個 session 第一次剪片前可先跑 bash setup.sh --check\n" "$WARNS"
else
  printf "${R}NOT READY${N}：%s 個 [NG]，照上面每行的「→」補完再跑一次 bash setup.sh\n" "$FAILS"; exit 1
fi
