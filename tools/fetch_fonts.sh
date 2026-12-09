#!/bin/zsh
# tools/fetch_fonts.sh — 下載字幕/字卡用的開源繁中字型到 kit/assets/fonts/（不入 git）
# 全部 OFL / 免費商用授權。來源：GitHub releases（版本鎖定，重跑可略過已存在檔）。
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
F="$ROOT/kit/assets/fonts"; mkdir -p "$F"; cd "$F"
get() { local url="$1" out="$2"; [ -s "$out" ] && { echo "skip $out"; return; }; echo "↓ $out"; curl -sL --retry 3 -o "$out" "$url" || echo "FAIL $out"; }
unz() { local zip="$1"; shift; unzip -o -q "$zip" "$@" -d _tmp && find _tmp -type f \( -name "*.ttf" -o -name "*.otf" -o -name "*.ttc" \) -exec mv -f {} . \; ; rm -rf _tmp; }

# 1. 芫荽（Iansui）— 手寫楷感，親切旁白 / 生活 vlog
get https://github.com/ButTaiwan/iansui/releases/download/v1.020/iansui.zip iansui.zip && unz iansui.zip && rm -f iansui.zip
# 2. 霞鶩文楷 TC — 文青楷體，質感字卡
get https://github.com/lxgw/LxgwWenkaiTC/releases/download/v1.522/LXGWWenKaiTC-Medium.ttf LXGWWenKaiTC-Medium.ttf
# 3. jf open 粉圓 — 圓體、可愛綜藝
get https://github.com/justfont/open-huninn-font/releases/download/v2.1/jf-openhuninn-2.1.ttf jf-openhuninn-2.1.ttf
# 4. 源泉圓體 TW（含 Heavy/Bold）— 圓黑，最萬用的字幕 / 字卡字型
get https://github.com/ButTaiwan/gensen-font/releases/download/v2.100/GenSenRounded2TW-otf.zip GenSenRounded2TW-otf.zip && unz GenSenRounded2TW-otf.zip && rm -f GenSenRounded2TW-otf.zip
# 5. 霞鶩漫黑（LXGW Marker Gothic）— 麥克筆感，綜藝爆點
get https://github.com/lxgw/LxgwMarkerGothic/releases/download/v1.003/LxgwMarkerGothic-v1.003.zip LxgwMarkerGothic.zip && unz LxgwMarkerGothic.zip && rm -f LxgwMarkerGothic.zip
# 6. 辰宇落雁體 — 手寫細體，情緒句 / 引言
get https://github.com/Chenyu-otf/chenyuluoyan_thin/releases/download/v2.0/ChenYuluoyan-2.0-Thin.ttf ChenYuluoyan-2.0-Thin.ttf
# 7. 悠哉字體 — 圓潤手寫
get https://github.com/lxgw/yozai-font/releases/download/v0.868/Yozai-Medium.ttf Yozai-Medium.ttf
# 8. 思源黑體 TC Black — 最粗的無襯線，封面大標
get https://github.com/notofonts/noto-cjk/raw/main/Sans/OTF/TraditionalChinese/NotoSansCJKtc-Black.otf NotoSansCJKtc-Black.otf
get https://github.com/notofonts/noto-cjk/raw/main/Sans/OTF/TraditionalChinese/NotoSansCJKtc-Bold.otf NotoSansCJKtc-Bold.otf
# 9. 思源宋體 TC Black — 襯線大標（紀錄片 / 知識型）
get https://github.com/notofonts/noto-cjk/raw/main/Serif/OTF/TraditionalChinese/NotoSerifCJKtc-Black.otf NotoSerifCJKtc-Black.otf
# 10. 數字/英文展示體（封面數字用）：Anton、Bebas Neue（Google Fonts, OFL）
get https://github.com/google/fonts/raw/main/ofl/anton/Anton-Regular.ttf Anton-Regular.ttf
get https://github.com/google/fonts/raw/main/ofl/bebasneue/BebasNeue-Regular.ttf BebasNeue-Regular.ttf

# 11. Noto Emoji（單色）— libass 燒字幕時的 emoji 後備字（彩色 emoji 只有 CapCut / 封面能出）
get "https://github.com/google/fonts/raw/main/ofl/notoemoji/NotoEmoji%5Bwght%5D.ttf" NotoEmoji-Variable.ttf

echo "=== 字型清單 ==="; ls -la "$F" | awk '{print $5, $NF}' | grep -E "ttf|otf|ttc"
