#!/usr/bin/env bash
# scripts/fetch_fonts.sh — 下載字幕 / 字卡 / 封面用的開源繁中字型到 <skill>/assets/fonts/（約 200MB）
# 全部 OFL / 免費商用授權。來源：GitHub releases（版本鎖定，重跑會略過已存在的檔）。
# 換位置：VEK_FONTS_DIR=/path bash scripts/fetch_fonts.sh（之後所有腳本也要帶同一個環境變數）
set -u
SKILL="$(cd "$(dirname "$0")/.." && pwd)"
F="${VEK_FONTS_DIR:-$SKILL/assets/fonts}"
mkdir -p "$F" && cd "$F" || exit 1
FAIL=0
get() {
  local url="$1" out="$2"
  [ -s "$out" ] && { echo "skip $out"; return 0; }
  echo "↓ $out"
  curl -sfL --retry 3 -o "$out.part" "$url" && mv -f "$out.part" "$out" || { echo "FAIL $out ($url)"; rm -f "$out.part"; FAIL=1; return 1; }
}
unz() {  # 解壓 zip 裡的字型檔到目前資料夾
  local zip="$1"
  rm -rf _tmp && unzip -o -q "$zip" -d _tmp && find _tmp -type f \( -name "*.ttf" -o -name "*.otf" -o -name "*.ttc" \) -exec mv -f {} . \;
  rm -rf _tmp "$zip"
}

# 1. 芫荽（Iansui）— 手寫楷感：日記感 / 旅拍
[ -s Iansui-Regular.ttf ] || { get https://github.com/ButTaiwan/iansui/releases/download/v1.020/iansui.zip iansui.zip && unz iansui.zip; }
# 2. 霞鶩文楷 TC — 文青楷體：引言、旁白、片尾
get https://github.com/lxgw/LxgwWenkaiTC/releases/download/v1.522/LXGWWenKaiTC-Medium.ttf LXGWWenKaiTC-Medium.ttf
# 3. jf open 粉圓 — 圓體、可愛生活感
get https://github.com/justfont/open-huninn-font/releases/download/v2.1/jf-openhuninn-2.1.ttf jf-openhuninn-2.1.ttf
# 4. 源泉圓體 TW B / H — 最萬用的字幕 / 字卡字型（zip 內其他字重用不到，刪掉省空間）
if [ ! -s GenSenRounded2TW-B.otf ] || [ ! -s GenSenRounded2TW-H.otf ]; then
  get https://github.com/ButTaiwan/gensen-font/releases/download/v2.100/GenSenRounded2TW-otf.zip GenSenRounded2TW-otf.zip && unz GenSenRounded2TW-otf.zip
  rm -f GenSenRounded2TW-EL.otf GenSenRounded2TW-L.otf GenSenRounded2TW-R.otf GenSenRounded2TW-M.otf
fi
# 5. 霞鶩漫黑（LXGW Marker Gothic）— 麥克筆感：綜藝爆點、吐槽
[ -s LXGWMarkerGothic-Regular.ttf ] || { get https://github.com/lxgw/LxgwMarkerGothic/releases/download/v1.003/LxgwMarkerGothic-v1.003.zip LxgwMarkerGothic.zip && unz LxgwMarkerGothic.zip; }
# 6. 辰宇落雁體 — 手寫細體：情緒句 / 感謝
get https://github.com/Chenyu-otf/chenyuluoyan_thin/releases/download/v2.0/ChenYuluoyan-2.0-Thin.ttf ChenYuluoyan-2.0-Thin.ttf
# 7. 悠哉字體 — 圓潤手寫
get https://github.com/lxgw/yozai-font/releases/download/v0.868/Yozai-Medium.ttf Yozai-Medium.ttf
# 8. 思源黑體 TC Bold / Black — 一盞流紅底白字、封面大標
get https://github.com/notofonts/noto-cjk/raw/main/Sans/OTF/TraditionalChinese/NotoSansCJKtc-Black.otf NotoSansCJKtc-Black.otf
get https://github.com/notofonts/noto-cjk/raw/main/Sans/OTF/TraditionalChinese/NotoSansCJKtc-Bold.otf NotoSansCJKtc-Bold.otf
# 9. 思源宋體 TC Black — 紀錄片 / 知識型大標
get https://github.com/notofonts/noto-cjk/raw/main/Serif/OTF/TraditionalChinese/NotoSerifCJKtc-Black.otf NotoSerifCJKtc-Black.otf
# 10. 數字 / 英文展示體：Anton、Bebas Neue（Google Fonts, OFL）
get https://github.com/google/fonts/raw/main/ofl/anton/Anton-Regular.ttf Anton-Regular.ttf
get https://github.com/google/fonts/raw/main/ofl/bebasneue/BebasNeue-Regular.ttf BebasNeue-Regular.ttf
# 11. Noto Emoji（單色）— 燒字幕時 emoji 的後備字（彩色 emoji 只有 CapCut 草稿 / 封面能出）
get "https://github.com/google/fonts/raw/main/ofl/notoemoji/NotoEmoji%5Bwght%5D.ttf" NotoEmoji-Variable.ttf

echo "=== 字型（$F）==="
ls -la "$F" | awk '{print $5, $NF}' | grep -E "ttf|otf|ttc"
du -sh "$F" 2>/dev/null
[ "$FAIL" = 0 ] && echo "OK" || { echo "有字型下載失敗（見上方 FAIL），網路恢復後重跑即可"; exit 1; }
