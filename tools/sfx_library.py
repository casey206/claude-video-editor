#!/usr/bin/env python3
"""
tools/sfx_library.py — 本機免版稅音效（macOS 內建 iMovie 的 iMovie Sound Effects / iLife Sound Effects）

授權：Apple 隨 iMovie / GarageBand 附的音效素材可免版稅用在「自己的影片作品」裡（含公開發布）；
      不要把原始音效檔單獨轉發或打包分享。比程式合成的 beep/pop 自然很多（使用者要「不要太有 AI 感」）。

    /usr/bin/python3 tools/sfx_library.py list [--grep boing]                          # 列出全部音效
    /usr/bin/python3 tools/sfx_library.py preset comedy --out-dir work/sfx/imovie        # 常用喜劇音效組 → 48k stereo wav＋時長／音量
    /usr/bin/python3 tools/sfx_library.py fetch "Cartoon Boing" "Cash Register" --out-dir work/sfx/imovie

edit.json 的 sfx name 寫 "imovie/Cartoon_Boing"（檔名空白轉底線、不含副檔名）。
音量抓法：成品裡音效峰值 ≈ 口白 90 百分位（約 -12～-17 dBFS）；喜劇 stinger 峰值接近 0dBFS 的檔，gain_db 先從 -15 試。
"""
from __future__ import annotations

import argparse
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FF = str(ROOT / "kit" / "bin" / "ffmpeg")
FP = str(ROOT / "kit" / "bin" / "ffprobe")
LIBS = {
    "iLife": Path("/Applications/iMovie.app/Contents/Resources/iLife Sound Effects"),
    "iMovie": Path("/Applications/iMovie.app/Contents/Resources/iMovie Sound Effects"),
}
AUDIO = (".caf", ".mp3", ".m4a", ".aif", ".aiff", ".wav")
# 喜劇／生活開箱常用（2026-09-13 夾腳拖短片實際用過的標 ★）
PRESETS = {
    "comedy": [
        ("iLife", "Stingers/Cartoon Timpani.caf", "★威脅／懸念（拿拖鞋指鏡頭、媽媽數到三）"),
        ("iLife", "Stingers/Cartoon Boing.caf", "★轉場、彈回來（hook 結束切進正片）"),
        ("iLife", "Stingers/Comedy Boing.caf", "★片尾／傻眼"),
        ("iLife", "Foley/Packing Boxes.caf", "★拆箱、打開盒子（原音靜音時墊底）"),
        ("iMovie", "Bottle Cork.mp3", "★重複字連發的「啵」，每次音量加大（深棕色×3）"),
        ("iLife", "Stingers/Comedy Low Honk.caf", "★臭、尷尬（它味道好重）"),
        ("iLife", "Stingers/Comedy High Honk.caf", "★終於、意外（終於換顏色了）"),
        ("iLife", "Stingers/Cartoon Cymbal Hit.caf", "★笑點落地"),
        ("iLife", "Machines/Record Player Scratching.caf", "★急停、吐槽前停一拍（取代音樂停頓）"),
        ("iMovie", "Cartoon Tumble Down.mp3", "★跌倒、笑倒"),
        ("iLife", "Foley/Cash Register.caf", "★價格、店員話術（說是最後一雙）"),
        ("iLife", "Foley/Camera Shutter.caf", "★自拍、照片、鏡子照"),
        ("iLife", "Stingers/Comedy Drum Fill.caf", "ba-dum-tss（慎用，容易廉價）"),
        ("iLife", "Stingers/Comedy Whistle.caf", "驚訝口哨"),
        ("iLife", "Stingers/Comedy Wap.caf", "失落、洩氣"),
        ("iLife", "Stingers/Cartoon String Break.caf", "斷掉、翻車"),
        ("iLife", "Foley/Squeeze Toy.caf", "可愛、捏"),
        ("iMovie", "Clock Tick.mp3", "倒數、等待"),
        ("iMovie", "Cartoon Ascending.mp3", "期待上升"),
        ("iLife", "People/Sitcom Laughter 01.caf", "罐頭笑聲（慎用，真人笑聲更好笑）"),
    ],
}


def all_files():
    for lib, root in LIBS.items():
        if root.exists():
            for p in sorted(root.rglob("*")):
                if p.suffix.lower() in AUDIO:
                    yield lib, p


def convert(src: Path, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    dst = out_dir / (re.sub(r"\s+", "_", src.stem.strip()) + ".wav")
    subprocess.run([FF, "-v", "error", "-y", "-i", str(src), "-ac", "2", "-ar", "48000", "-c:a", "pcm_s16le", str(dst)], check=True)
    dur = float(subprocess.run([FP, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(dst)], capture_output=True, text=True).stdout.strip() or 0)
    vd = subprocess.run([FF, "-hide_banner", "-nostats", "-i", str(dst), "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True).stderr
    mean = re.search(r"mean_volume: (-?[\d.]+)", vd)
    mx = re.search(r"max_volume: (-?[\d.]+)", vd)
    print(f"  {dst.stem:<28} {dur:5.2f}s  平均 {mean.group(1) if mean else '?'} dB  峰值 {mx.group(1) if mx else '?'} dB")
    return dst


def check(a):
    """成片音軌每 100ms 音量 → 口白中位數／90 百分位；每個音效出現後 0.6s 的最大音量 → 太大聲／太小聲提示"""
    import json
    import math

    import numpy as np

    raw = subprocess.run([FF, "-v", "error", "-i", a.video, "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"], capture_output=True, check=True).stdout
    x = np.frombuffer(raw, np.int16).astype(np.float32) / 32768

    def db(t0, t1):
        s = x[max(0, int(t0 * 16000)):max(0, int(t1 * 16000))]
        return 20 * math.log10(max(1e-5, float(np.sqrt(np.mean(s ** 2))))) if len(s) else -99.0

    win = sorted(v for v in (db(t, t + 0.1) for t in np.arange(0, len(x) / 16000 - 0.1, 0.1)) if v > -40)
    if not win:
        raise SystemExit("成片聽不到口白")
    p50, p90 = win[len(win) // 2], win[int(len(win) * 0.9)]
    print(f"口白 100ms 音量：中位數 {p50:.1f} dB｜90 百分位 {p90:.1f} dB（音效峰值抓在 {p90 - 4:.0f}～{p90 + 2:.0f} dB 之間）")
    for fx in json.loads(Path(a.cuts).read_text(encoding="utf-8")).get("sfx", []):
        t = float(fx["at"])
        peak = max(db(u, u + 0.1) for u in np.arange(t, t + 0.6, 0.05))
        dur = float(fx.get("dur") or 0) or float(subprocess.run([FP, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", fx["file"]], capture_output=True, text=True).stdout or 0)
        if dur >= 8:  # 8 秒以上是配樂床，本來就要待在口白下面，不能用音效的標準看
            hint = "配樂床蓋過口白 → 調小" if peak > p50 - 2 else ("配樂床幾乎聽不到" if peak < p50 - 22 else "OK（配樂床）")
        else:
            hint = "太大聲 → gain_db 調小" if peak > p90 + 3 else ("太小聲 → gain_db 調大" if peak < p90 - 10 else "OK")
        print(f"  {t:6.2f}s {Path(fx['file']).stem:<26} 峰值 {peak:6.1f} dB｜前 0.6s {db(t - 0.6, t):6.1f} dB｜{hint}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("list")
    p.add_argument("--grep")
    p = sub.add_parser("preset")
    p.add_argument("name", choices=sorted(PRESETS))
    p.add_argument("--out-dir", required=True)
    p = sub.add_parser("fetch")
    p.add_argument("names", nargs="+")
    p.add_argument("--out-dir", required=True)
    p = sub.add_parser("check", help="成片裡每個音效夠不夠大聲、會不會比講話還吵")
    p.add_argument("video")
    p.add_argument("--cuts", required=True)
    a = ap.parse_args()
    if a.cmd == "check":
        return check(a)
    if not any(r.exists() for r in LIBS.values()):
        raise SystemExit("找不到 iMovie 音效庫（/Applications/iMovie.app）。沒裝 iMovie 時改用 kit/src/longform_maker/fx_lib.py 的合成音效，或請使用者提供音效檔。")
    if a.cmd == "list":
        for lib, f in all_files():
            rel = f.relative_to(LIBS[lib])
            if not a.grep or a.grep.lower() in str(rel).lower():
                print(f"{lib}/{rel}")
    elif a.cmd == "preset":
        for lib, rel, use in PRESETS[a.name]:
            src = LIBS[lib] / rel
            if src.exists():
                convert(src, Path(a.out_dir))
                print(f"      用途：{use}")
            else:
                print(f"  （找不到 {lib}/{rel}）")
    else:
        files = list(all_files())
        for name in a.names:
            hits = [f for _, f in files if name.lower() in f.stem.lower()]
            if not hits:
                print(f"  找不到「{name}」")
            for f in hits[:3]:
                convert(f, Path(a.out_dir))


if __name__ == "__main__":
    main()
