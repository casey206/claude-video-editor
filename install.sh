#!/usr/bin/env bash
# install.sh — 一行安裝「Claude 當導演」AI 剪輯工作室（macOS）
#
#   bash <(curl -fsSL https://raw.githubusercontent.com/casey206/claude-video-editor/main/install.sh)
#
# 或已經 clone 下來：bash install.sh
#
# 會做的事（可重跑，已經有的會略過）：
#   1. 檢查 macOS、Xcode Command Line Tools（提供 git 與 /usr/bin/python3）
#   2. 沒有 Node 18+ 時，有 Homebrew 就自動 brew install node
#   3. 把 repo clone 到 $VE_DIR（預設 ~/claude-video-editor），已存在就 git pull 更新到最新版
#   4. 執行 setup.sh：skill、Node 套件、ffmpeg(libass)、Python 套件、繁中字型、whisper 模型、驗收
#
# 參數會原樣傳給 setup.sh，例如 --no-models（先不下載 2GB 模型）。
# 環境變數：VE_DIR=安裝位置、VE_REPO=repo 網址、VE_BRANCH=分支
set -euo pipefail
REPO="${VE_REPO:-https://github.com/casey206/claude-video-editor.git}"
BRANCH="${VE_BRANCH:-main}"
R="\033[31m"; G="\033[32m"; Y="\033[33m"; N="\033[0m"
say()  { printf "${G}==>${N} %s\n" "$1"; }
warn() { printf "${Y}[!]${N} %s\n" "$1"; }
die()  { printf "${R}[x]${N} %s\n" "$1"; exit 1; }

[ "$(uname -s)" = "Darwin" ] || die "目前只支援 macOS（Apple Silicon 實測）。"

# 1. Xcode Command Line Tools
if ! xcode-select -p >/dev/null 2>&1; then
  warn "需要 Xcode Command Line Tools（提供 git 與 python3），已跳出安裝視窗。"
  xcode-select --install >/dev/null 2>&1 || true
  die "請在跳出的視窗按「安裝」，完成後再執行一次同一行指令。"
fi
command -v git >/dev/null 2>&1 || die "找不到 git（Xcode Command Line Tools 沒裝好？）"

# 2. Node 18+
node_ok() { command -v node >/dev/null 2>&1 && [ "$(node -p 'process.versions.node.split(".")[0]')" -ge 18 ]; }
if ! node_ok; then
  if command -v brew >/dev/null 2>&1; then
    say "安裝 Node（brew install node）"; brew install node
  else
    die "需要 Node 18 以上：到 https://nodejs.org 下載 LTS 安裝檔（或先裝 Homebrew：https://brew.sh），裝好後再執行一次。"
  fi
fi
node_ok || die "Node 仍未就緒，請開新的終端機視窗再試一次。"

# 3. 取得 / 更新程式碼
SELF_DIR=""
if [ -n "${BASH_SOURCE[0]:-}" ] && [ -f "${BASH_SOURCE[0]}" ]; then
  SELF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
fi
if [ -n "$SELF_DIR" ] && [ -f "$SELF_DIR/setup.sh" ] && [ -z "${VE_DIR:-}" ]; then
  DIR="$SELF_DIR"                                # 從已 clone 的資料夾裡執行
else
  DIR="${VE_DIR:-$HOME/claude-video-editor}"
fi
if [ -d "$DIR/.git" ]; then
  say "更新到最新版：$DIR"
  git -C "$DIR" pull --ff-only || warn "git pull 失敗（本機有改動？），沿用現有版本繼續。"
elif [ -e "$DIR" ] && [ ! -f "$DIR/setup.sh" ]; then
  die "$DIR 已存在但不是這個專案。換個位置：VE_DIR=~/別的資料夾 再執行一次。"
elif [ ! -e "$DIR" ]; then
  say "下載到 $DIR"
  git clone --depth 1 --branch "$BRANCH" "$REPO" "$DIR" \
    || die "clone 失敗，請確認網路連線後再試一次。"
fi

# 4. 安裝環境
say "執行 setup.sh（第一次約 10–20 分鐘，看網速）"
cd "$DIR"
bash setup.sh "$@"

printf "\n${G}完成！${N}打開 Claude Code（桌面 app 的 Code 分頁或終端機輸入 claude），說「幫我剪片」並給素材資料夾即可。\n"
printf "程式位置：%s\n日後更新：再執行一次同一行安裝指令，或 cd \"%s\" && git pull && bash setup.sh --check\n" "$DIR" "$DIR"
