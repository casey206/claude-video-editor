# 安裝、手動安裝、疑難排解

## 安裝這個 skill

- **Claude Code（建議）**：把 `video-editor-kit.skill`（其實是 zip）解壓到 skills 資料夾，重開 Claude Code：
  ```bash
  mkdir -p ~/.claude/skills && unzip -o video-editor-kit.skill -d ~/.claude/skills/
  ```
  只想給某個專案用 → 解壓到該專案的 `.claude/skills/`。
- **Claude 桌面 app / claude.ai**：可以直接上傳 .skill，但這個 skill 要在本機跑 ffmpeg / whisper / Node，請在 Claude Code（終端機或桌面 app 的 Code 分頁）裡用。
- 裝好後說「幫我剪片」「把這幾支剪成 Reels」就會觸發；第一次會先跑 doctor.py。

## 一鍵裝環境

```bash
bash "$S/scripts/setup.sh"                 # 全部
bash "$S/scripts/setup.sh" --no-whisper    # 先不裝 whisper（只能渲染、不能轉錄）
bash "$S/scripts/setup.sh" --python /opt/homebrew/bin/python3.12
```
| 項目 | 裝在哪 | 大小 |
|---|---|---|
| Node 套件：tsx、zod、opencc-js、ffmpeg-static（含 libass 的 ffmpeg 6.0） | `$S/scripts/node_modules` | ~70MB |
| ffprobe-static（只有找不到 ffprobe 時才裝） | `$S/scripts/node_modules` | ~330MB |
| Python：numpy、pillow、qrcode、edge-tts、openai-whisper（含 torch） | 已有裝齊的 python 就沿用；否則 `$S/.venv` | 1–2GB |
| 字型 14 套（OFL 免費商用） | `$S/assets/fonts` | ~150MB |
| whisper 模型（第一次轉錄時才下載） | `~/.cache/whisper` | medium 1.5GB |

移除：刪掉 skill 資料夾；whisper 模型另外刪 `~/.cache/whisper`。
更新 skill：新版解壓覆蓋即可，`node_modules` / `.venv` / `assets/fonts` 會保留；doctor.py 報缺再重跑 setup.sh。

## 手動安裝（setup.sh 失敗或想自己控制）

1. **Node 18+**：`brew install node`（或 https://nodejs.org），然後 `cd "$S/scripts" && npm install`。
2. **含 libass 的 ffmpeg**（三選一）
   - 預設：上一步的 `ffmpeg-static`，不用設定。
   - Homebrew：`brew install ffmpeg-full`（keg-only，會自動被找到；或 `export VEK_FFMPEG=/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg`）。
   - Linux：`sudo apt install ffmpeg`（Debian / Ubuntu 的套件有 libass）→ `export VEK_FFMPEG=/usr/bin/ffmpeg`。
   - ⚠️ 一般的 `brew install ffmpeg`（8.x）**沒有** libass / drawtext，只能拿來當 ffprobe。
3. **ffprobe**：`brew install ffmpeg` / `apt install ffmpeg`；都沒有就 `cd "$S/scripts" && npm install --no-save ffprobe-static@3.1.0`。
4. **Python 3.9–3.13**（torch 對 3.14 以上可能還沒有 wheel）：
   ```bash
   python3.12 -m venv "$S/.venv"
   "$S/.venv/bin/python" -m pip install numpy pillow qrcode edge-tts openai-whisper
   ```
   有 uv 的話：`uv venv "$S/.venv" --python 3.12 && uv pip install --python "$S/.venv/bin/python" numpy pillow qrcode edge-tts openai-whisper`
5. **字型**：`bash "$S/scripts/fetch_fonts.sh"`（公司網路擋 GitHub → 在別處下載後把檔案放進 `$S/assets/fonts/`，檔名見 `scripts/styles.json` 的 `fonts`）。
6. 驗收：`python3 "$S/scripts/doctor.py"` 要 `READY`。

## 環境變數（全部選用）

| 變數 | 用途 |
|---|---|
| `VEK_FFMPEG` / `VEK_FFPROBE` | 指定 ffmpeg / ffprobe（Python 與 TS 工具都吃） |
| `VEK_PYTHON` | doctor.py 優先檢查這支 Python |
| `VEK_FONTS_DIR` | 字型放別處（fetch_fonts.sh 與所有工具都要帶同一個值） |
| `CAPCUT_USER_DATA` | CapCut 的 User Data 資料夾不在預設位置時 |

## 常見錯誤

| 看到 | 原因 → 修法 |
|---|---|
| `目前的 ffmpeg（…）沒有 libass` | 用到 Homebrew 的 ffmpeg → `bash scripts/setup.sh`，或 `brew install ffmpeg-full` |
| 渲染成功但字幕字型不對 / 變方框 | 字型沒下載 → `fetch_fonts.sh`；emoji 燒錄本來就不行（見 pitfalls） |
| `找不到 whisper` | 用了錯的 python → 用 doctor.py 印的 `$PY`；還是沒有就 setup.sh |
| `externally-managed-environment` | Homebrew / 系統 Python 不給 pip 裝（PEP 668）→ 用 venv（setup.sh 預設就是） |
| torch / openai-whisper 裝不起來 | Python 版本太新 → `setup.sh --python python3.12`，或裝 uv 後重跑 |
| npm 裝 ffmpeg-static 卡住或失敗 | 下載來源在 GitHub，被網路擋 → 改 `brew install ffmpeg-full` |
| `[warn] opencc 不可用` | Node 套件沒裝 → setup.sh；不影響轉錄，只是不會自動轉繁體 |
| `找不到 CapCut 草稿目錄` / `找不到任何可讀的草稿當骨架` | 沒裝 CapCut，或還沒建過任何草稿 → 先在 CapCut 建一個空專案 |
| `CapCut 正在執行` | ⌘Q 完全關閉 CapCut 再跑 |
| 第一次轉錄很久沒反應 | 正在下載 whisper 模型（medium 1.5GB）；急的話先用 `--model small` |
