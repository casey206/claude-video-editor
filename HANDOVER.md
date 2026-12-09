# 交接：把這套剪片技巧給另一個 Claude Code 帳號用

這份是給「另一個帳號的 Claude」和「要幫它裝環境的人」看的。整套技巧由四個部分組成，缺一不可：

| 部分 | 在哪 | 內容 |
|---|---|---|
| skill（流程與判斷） | `share/video-editor/`（repo 內的正本）→ 安裝到 `~/.claude/skills/video-editor/` | SKILL.md 流程、hook／笑點手法、字幕字卡規則、水平量測、音效、QA 鐵則、踩坑紀錄 |
| 工具鏈（會跑的程式） | `tools/`、`app/engine/`、`kit/src/`、`tools/styles.json` | peek → transcribe_vad → crossdecode → level_measure → make_edit → build_aroll → gen_ass → finish_video → delivery_check → cover → capcut_short |
| 使用者偏好（原本在記憶裡） | `share/video-editor/references/default-preferences.md` | 作者歷次回饋原文：無配樂放音效、一行小底框、無底框標題、不要 AI 感、每刀 0.8–1.2 秒 |
| 環境（不入 repo，裝了才有） | `setup.sh` 一鍵裝 | 含 libass 的 ffmpeg、Node 套件、Python 套件（whisper／torch／rembg）、繁中字型、whisper 與 u2net 模型、iMovie 音效、CapCut |

## 先判斷是哪一種情況

1. **同一台 Mac、同一個 macOS 使用者，只是 Claude 換帳號登入**
   什麼都不用搬。skill 在 `~/.claude/skills/`、模型快取在 `~/.cache/`、repo 在原地，這些都跟著 macOS 使用者走，不跟 Claude 帳號走。
   登入新帳號後開這個資料夾，跑 `bash setup.sh --check` 看到 READY 就能剪。
   唯一會空的是 Claude 的記憶（新帳號對你一無所知），所以偏好已經收進 skill 的 `default-preferences.md`，不靠記憶。

2. **另一台 Mac，或同一台的另一個 macOS 使用者（還是你自己）**
   用下面的「安裝步驟」。建議裝在同樣的路徑 `~/Documents/00. Other/剪輯/`，所有舊紀錄、剪輯清單裡的路徑都不用改；裝在別處也行，`setup.sh` 會把實際路徑寫進 skill 的 `ROOT` 檔。

3. **給另一個人用（同事、剪輯師）**
   同第 2 種，另外要跟對方說清楚：`default-preferences.md` 和 SKILL.md 的「使用者預設」是 **作者的** 口味，對方自己的要求優先；交付路徑慣例（素材夾旁的 `02_成品/`）也可以改。

## 怎麼交給對方最合適（建議）

| 方式 | 適合 | 做法 |
|---|---|---|
| **公開 GitHub repo（建議）** | 任何人、或會持續更新的團隊 | **https://github.com/casey206/claude-video-editor**（公開）。一行安裝：`bash <(curl -fsSL https://raw.githubusercontent.com/casey206/claude-video-editor/main/install.sh)`。之後有更新，再跑一次同一行，或 `git pull && bash setup.sh --check` |
| **zip 包** | 一次性交接、對方不用 git | `share/剪輯工具鏈_<日期>.zip`（本資料夾打包，不含素材、成品、node_modules、ffmpeg、字型、金鑰，約 2MB）。對方解壓到想放的位置 → `bash setup.sh` |
| **只給 skill 資料夾** | 不建議 | SKILL.md 的每一步都呼叫 `tools/` 和 `app/` 的程式，單獨給 skill 沒有東西可以跑 |

不管哪種方式，**素材、成品、`projects/` 都不要跟著走**（體積與版權），需要時另外傳。

## 安裝步驟（另一台 Mac）

前提：macOS（Apple Silicon 實測過；Intel 沒測）、已裝 Xcode Command Line Tools（`xcode-select --install`，提供 `/usr/bin/python3` 3.9）、Node 18 以上（`brew install node`）。

```bash
# 1. 取得 repo（二選一）
git clone https://github.com/casey206/claude-video-editor.git ~/Documents/"00. Other"/剪輯   # 或直接用 README 的一行安裝
#   或：解壓 zip 到 ~/Documents/00. Other/剪輯

# 2. 一鍵安裝（可重跑；第一次約 10–20 分鐘，視網速）
cd ~/Documents/"00. Other"/剪輯 && bash setup.sh
```
`setup.sh` 會做的事與下載量：

| 步驟 | 下載 | 說明 |
|---|---|---|
| skill → `~/.claude/skills/video-editor/` | 0 | 從 `share/video-editor/` 複製，並寫 `ROOT` 檔 |
| `cd app && npm install` | ~400MB | tsx、zod、opencc-js、ffmpeg-static、ffprobe-static；已設定略過 Electron 二進位檔 |
| `kit/bin/ffmpeg`、`ffprobe` | 0 | 從 `app/node_modules` 複製（ffmpeg-static 6.0 含 libass）。**不要用 Homebrew 的 ffmpeg**，沒有 libass 字幕燒不上去 |
| `/usr/bin/python3 -m pip install --user …` | 1–2GB | numpy、pillow、opencv、openai-whisper（含 torch）、edge-tts、rembg、onnxruntime、scipy、requests、qrcode |
| `tools/fetch_fonts.sh` | ~100MB | 16 套 OFL 繁中字型到 `kit/assets/fonts/` |
| whisper medium／small／base、u2net | ~2.3GB | 可加 `--no-models` 先略過，第一次用到時會自動下載 |

然後自己做（App Store）：
- **iMovie**（免費）：音效全部來自它內建的免版稅音效庫，沒裝就沒音效。
- **CapCut 國際版**：開一次、建一個空專案，草稿目錄才會出現。沒裝也能出成品 mp4，只是沒有 CapCut 編輯檔。

驗收：`bash setup.sh --check` 全綠印 `READY`。再開 Claude Code（Code 分頁或終端機）在這個資料夾或任何地方說「幫我剪片」，skill 會自動載入。

## 之後怎麼維護

- **改 skill 的正本在 repo 的 `share/video-editor/`**，改完 `bash setup.sh --skill-only` 同步到 `~/.claude/skills/`。兩個帳號之間靠 git 同步。
- 改 `tools/` 的程式直接改、直接 commit。
- 新的使用者回饋寫進 `share/video-editor/references/default-preferences.md`（或 SKILL.md 的「使用者預設」），不要只寫進記憶，記憶不跟著帳號走。
- 更新後在另一邊：`git pull && bash setup.sh --check`。

## 刻意不放進包裡的東西

| 東西 | 為什麼 | 另一邊怎麼辦 |
|---|---|---|
| `projects/`、`02_成品/`、所有 mp4／mov／mp3／png | 體積、版權 | 需要時另外傳 |
| `kit/bin/`、`kit/assets/fonts/`、`app/node_modules/` | 幾百 MB，可重新下載 | `setup.sh` |
| `app/.env`（GEMINI_API_KEY） | 金鑰；Claude 導演流程用不到 | 不需要 |
| `kit/config.py`、`.claude/settings.local.json` | 個人路徑與權限白名單 | 新環境自己長出來 |
| `*.bak`、`__pycache__` | 暫存 | — |
| `share/video-editor-kit/`（舊的 v0.10 可攜版 skill） | 已被 `share/video-editor/` 取代，但長影音章節還引用它的 `aroll-jumpcut.md` | 保留在包裡，不用安裝 |

## 已知限制

- 只在 macOS 上成立：音效靠 iMovie、CapCut 草稿靠 Mac 的 App Sandbox 路徑、硬體編碼用 VideoToolbox。
- 工具鏈寫死 `/usr/bin/python3`（3.9）；Homebrew 的 python 3.14 目前裝不了 torch。
- skill 用「用眼睛看抽幀」的流程，所以另一邊的 Claude 也要能 Read 圖片（Claude Code 都可以）。
- 另一個帳號第一次剪，請先讀 `share/video-editor/references/default-preferences.md`，再照 SKILL.md 走；最後 `delivery_check.py` 全綠才算剪完。
