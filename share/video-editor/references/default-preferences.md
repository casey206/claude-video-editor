# 預設短影音風格（作者實際剪片累積的回饋）

> 2026-09-13 起累積、2026-10-18 收進 skill。
> SKILL.md 的「使用者預設」是這份的濃縮；這裡保留回饋原文與脈絡，換帳號後若記憶是空的，以這份為準。
> 若使用這套工具的是另一個人，這一段只是「預設風格」，以該使用者當次的要求為優先。


The default user wants short videos (9:16, ≤60s) cut humorous and fun, with a strong hook, subtitles + 字卡, punch-in/out zooms, and overall "不要太有 AI 感". They notice tilted talking-head footage and want it leveled.

Feedback from the v1 → v2 iteration of the 2026-09-13 flip-flop unboxing short:
- They removed the generated BGM and asked for sound effects instead. Apple's royalty-free iMovie/iLife SFX were used (Cartoon Boing, Record Player Scratching, Packing Boxes, Cash Register, Tumble Down…).
- Caption and card background boxes were too big. Multi-line boxed text stacked into overlapping boxes, so keep one line per event, tight padding (~0.24×font), and a boxless title.
- No section labels like "01 開箱 / 02 詞窮"; keep a single persistent title.
- Style reference: 一盞 (@ethanyijan) reels — white bold italic title with a shadow, no box.
- They caught a whisper mishearing (香蕉味 was actually 橡膠味). They also named a scene ("媽媽數到三") whose lines whisper couldn't transcribe.
- After v2 they asked whether the edit was made in CapCut and asked for the edit file to be opened in CapCut when finished.
- On 2026-09-18 they said edit quality across their recent videos felt uneven, and asked for the rest of the system to be raised to the level of the flip-flop v2 edit.
- On 2026-09-13 they declined an unprompted request for computer-use control of CapCut. On 2026-09-14 they asked me to open the CapCut edit file for them and granted access.

**Why:** Stated in the v1 brief and the v2 iteration request (footage in the user's `01_素材` folder, deliveries in the sibling `02_成品` folder).

**How to apply:**
- Default to no BGM plus tasteful SFX, compact single-line captions, a boxless persistent title, and no section labels.
- Use real video frames for covers.
- Check look-alike key nouns with the user.
- Cross-check quiet off-camera lines with several whisper decodes; caption with the user's own words or leave them unsubtitled when audio is unclear, and flag it in the report.
- Export a CapCut draft for every delivered version with `tools/capcut_short.py`, naming it with the version suffix.
- When they ask to open the edit file, request CapCut access, click the project, and bring CapCut to the front. Then release control so they can edit.
- Don't request UI control when they haven't asked for it.
- Run `tools/delivery_check.py` to green on every delivery; they compare videos against each other, so a half-followed flow shows up as uneven quality.
- Be clear that the cut itself is rendered by the local toolchain, not by CapCut.

## 2026-10-18 新增回饋

- 每刀 1.65 秒被嫌太慢 → 預設 0.8–1.2 秒，蒙太奇段 0.33–0.5 秒連打。

- 15 秒的片放 15 個音效被嫌太多 → 15 秒 3 個、40 秒 5 個，每個音效綁在看得到的動作上。

- 指定歌曲要對拍：先查 BPM，切點用絕對拍數換算、不累加。
