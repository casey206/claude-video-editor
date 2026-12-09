#!/usr/bin/env python3
"""
tools/export_capcut.py — EditPlan JSON → CapCut Desktop 草稿（可在 CapCut 裡繼續剪）

Claude 排好片（plan.json）之後不只出 mp4，還能把同一份時間軸「原封不動」放進 CapCut：
影片段（含入出點/變速/音量/滿版裁切或模糊底）、配樂軌、旁白軌、音效軌、字幕軌、放大句軌、字卡軌（標題／吐槽／朋友／字卡各一軌）、專案封面。
之後你在 CapCut 裡拖拉、改字、套花字、加轉場，最後由 CapCut 匯出。
短影音 v3（build_aroll 做出來的片）請改跑 tools/capcut_short.py：它先把每一刀切成獨立片段、口白做響度標準化，再呼叫本工具。

plan.sfx（選填）：[{"src": "/abs/boing.wav", "start": 3.9, "duration": 1.0, "volume": 0.8, "fade_in": 0, "fade_out": 0.3, "name": "Cartoon_Boing"}]
字幕／字卡另外支援：emphasis（關鍵字換色 → CapCut 多段文字樣式）、rotate（度，方向同 ASS 引擎）、style: takeover + variant（放大句）。
CapCut 同一軌不能重疊：時間重疊的字卡、音效會自動分成「標題」「吐槽 2」「音效 2」這種多條軌。

    python3 tools/export_capcut.py plan.json --name "0911_旅拍" [--voice vo.mp3] [--cover cover.png]
                                   [--open] [--dry-run] [--force]

    --name      CapCut 專案名（草稿資料夾名）；已存在會自動加 (1)
    --voice     旁白 mp3/wav（單獨一條音軌，音量 1.0）
    --cover     專案封面圖（沒給就從第一段素材抽一幀）
    --materials link|copy|reference   素材怎麼進草稿（預設 link）：
                link      硬連結到 <草稿>/materials/（零複製、同一顆磁碟）；跨磁碟自動退到 copy
                copy      複製進草稿（草稿自給自足，可搬到別台機器）
                reference 只寫原路徑 —— ⚠️ Mac 版 CapCut 是 App Sandbox（entitlement 只開 ~/Movies），
                          Documents/Desktop 的檔案除非使用者親自在 CapCut 裡選過，否則會跳「連結媒體」找不到
    --replace   同名草稿已存在就先刪掉重建（含專案列表登錄）
    --open      寫完直接開 CapCut
    --dry-run   只印出會產生什麼，不寫檔
    --force     CapCut 正在執行時仍然寫（不建議：CapCut 關閉時會用記憶體狀態蓋掉 root_meta_info）

實作依據：本機 CapCut 9.3.0（draft version 360000 / new_version 175.0.0）的草稿逆向；
草稿骨架直接複製本機最新草稿再清空，所以 CapCut 升版也會跟著新欄位走。
路徑：~/Movies/CapCut/User Data/Projects/com.lveditor.draft/（可用 CAPCUT_USER_DATA 覆寫）。
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT / "kit"
os.environ["PATH"] = str(KIT / "bin") + os.pathsep + os.environ.get("PATH", "")

US = 1_000_000  # CapCut 時間單位：微秒
PHOTO_DURATION = 10_800_000_000  # CapCut 對圖片素材固定給 3 小時
CAPCUT_FONT_DIR = Path("/Applications/CapCut.app/Contents/Resources/Font/SystemFont")
FONT_ZH = CAPCUT_FONT_DIR / "zh-hant.ttf"
FONT_EN = CAPCUT_FONT_DIR / "en.ttf"
STYLES = json.loads((ROOT / "tools" / "styles.json").read_text(encoding="utf-8"))
FONTS_DIR = ROOT / STYLES["fonts_dir"]
THEMES = STYLES["themes"]
LEGACY_KIND = {"opening-title": "title", "section-title": "chapter"}
LEGACY_TEMPLATE = {  # 舊 template id → 覆寫
    "variety-yellow": dict(color="#FFE600", stroke="#000000"), "variety-shock": dict(color="#E82020", stroke="#FFFFFF", anchor="center"),
    "variety-rainbow": dict(color="#FF8CD4", stroke="#FFFFFF"), "variety-blue-box": dict(color="#FFFFFF", box="#0064C8"),
    "clean-white": dict(color="#FFFFFF", stroke="#000000"), "cinema": dict(color="#E8E8E8", stroke="#000000"),
    "typewriter": dict(color="#FFFFFF", box="#000000"), "neon": dict(color="#00FFFF", stroke="#0060A0"),
    "news-bar": dict(color="#FFFFFF", box="#C81414", anchor="top"), "chapter-title": dict(kind="chapter"),
    "price-tag": dict(color="#000000", box="#FFE600", anchor="center"), "step-list": dict(color="#000000", box="#FFFFFF"),
    "monster-green": dict(color="#000000", box="#7AB479"), "monster-cream": dict(color="#000000", box="#F2EBDC"),
    "monster-pink": dict(color="#FFFFFF", box="#F078B4", anchor="center"), "mega-impact": dict(kind="emphasis"),
}

# ───────────────────────────── 小工具 ─────────────────────────────
def uid() -> str:
    return str(uuid.uuid4()).upper()


def us(sec: float) -> int:
    return int(round(float(sec) * US))


def ass_to_rgb(ass: str):
    """&HAABBGGRR → ([r,g,b] 0..1, '#rrggbb')"""
    h = ass.strip().lstrip("&").lstrip("H")
    h = h[-6:].rjust(6, "0")
    b, g, r = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return [r / 255, g / 255, b / 255], f"#{r:02x}{g:02x}{b:02x}"


def drafts_root() -> Path:
    env = os.environ.get("CAPCUT_USER_DATA")
    base = Path(env) if env else Path.home() / "Movies" / "CapCut" / "User Data"
    return base / "Projects" / "com.lveditor.draft"


def capcut_running() -> bool:
    r = subprocess.run(["pgrep", "-f", "CapCut.app/Contents/MacOS/CapCut"], capture_output=True, text=True)
    return r.returncode == 0 and r.stdout.strip() != ""


def probe(path: str) -> dict:
    r = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        raise RuntimeError(f"ffprobe 失敗 {path}: {r.stderr[-300:]}")
    d = json.loads(r.stdout)
    v = next((s for s in d.get("streams", []) if s.get("codec_type") == "video"), None)
    a = next((s for s in d.get("streams", []) if s.get("codec_type") == "audio"), None)
    w, h = (v or {}).get("width", 0), (v or {}).get("height", 0)
    rot = 0
    for sd in (v or {}).get("side_data_list", []) or []:
        if "rotation" in sd:
            rot = int(sd["rotation"])
    if abs(rot) in (90, 270):
        w, h = h, w
    dur = float(d.get("format", {}).get("duration") or 0)
    ext = Path(path).suffix.lower()
    is_image = ext in {".jpg", ".jpeg", ".png", ".webp", ".heic", ".gif", ".bmp"} or (v and v.get("codec_name") in {"png", "mjpeg", "webp"} and dur < 0.2)
    return dict(width=w, height=h, duration=dur, has_audio=a is not None, is_image=bool(is_image))


# ───────────────────────────── 骨架 ─────────────────────────────
def newest_skeleton(root: Path) -> dict:
    """複製本機最新的明文草稿並清空 → 版本/平台欄位跟本機 CapCut 一致。"""
    cands = []
    for d in root.iterdir():
        if not d.is_dir() or d.name.startswith("_"):
            continue
        f = d / "draft_info.json"
        if not f.exists():
            f = d / "draft_content.json"
        if f.exists():
            cands.append((f.stat().st_mtime, f))
    for _, f in sorted(cands, reverse=True):
        raw = f.read_bytes()
        if not raw.lstrip(b"\xef\xbb\xbf \n\r\t").startswith(b"{"):
            continue  # 加密草稿（剪映 CN 6.0+）跳過
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:
            continue
    raise SystemExit(f"在 {root} 找不到任何可讀的草稿當骨架 —— 請先在 CapCut 新建一個空專案再跑一次")


def blank_from(skel: dict, width: int, height: int, fps: float, duration_us: int) -> dict:
    d = copy.deepcopy(skel)
    d["id"] = uid()
    d["name"] = ""
    d["duration"] = duration_us
    d["fps"] = float(fps)
    d["canvas_config"] = {"ratio": "original", "width": int(width), "height": int(height), "background": None}
    for k, v in list(d.get("materials", {}).items()):
        if isinstance(v, list):
            d["materials"][k] = []
    d["tracks"] = []
    for k in list(d.get("keyframes", {}).keys()):
        d["keyframes"][k] = []
    d["keyframe_graph_list"] = []
    d["relationships"] = []
    d["cover"] = None
    d["static_cover_image_path"] = ""
    d["extra_info"] = None
    d["time_marks"] = None
    if isinstance(d.get("config"), dict):
        c = d["config"]
        for k in ("subtitle_taskinfo", "lyrics_taskinfo", "attachment_info", "system_font_list", "multi_language_list"):
            if k in c:
                c[k] = []
        for k in ("subtitle_recognition_id", "lyrics_recognition_id"):
            if k in c:
                c[k] = ""
        c["export_range"] = None
    return d


def ensure_list(materials: dict, key: str) -> list:
    if not isinstance(materials.get(key), list):
        materials[key] = []
    return materials[key]


# ───────────────────────────── 素材建構 ─────────────────────────────
def video_material(path: str, info: dict) -> dict:
    is_img = info["is_image"]
    return {
        "id": uid(), "unique_id": "", "type": "photo" if is_img else "video",
        "duration": PHOTO_DURATION if is_img else us(info["duration"]),
        "path": path, "media_path": "", "local_id": "",
        "has_audio": bool(info["has_audio"]) and not is_img,
        "reverse_path": "", "intensifies_path": "", "reverse_intensifies_path": "", "intensifies_audio_path": "", "cartoon_path": "",
        "width": int(info["width"]), "height": int(info["height"]),
        "category_id": "", "category_name": "local", "material_id": "", "material_name": Path(path).name, "material_url": "",
        "crop": {"upper_left_x": 0.0, "upper_left_y": 0.0, "upper_right_x": 1.0, "upper_right_y": 0.0,
                 "lower_left_x": 0.0, "lower_left_y": 1.0, "lower_right_x": 1.0, "lower_right_y": 1.0},
        "crop_ratio": "free", "audio_fade": None, "crop_scale": 1.0, "extra_type_option": 0,
        "stable": {"stable_level": 0, "matrix_path": "", "time_range": {"start": 0, "duration": 0}},
        "matting": {"flag": 0, "path": "", "interactiveTime": [], "has_use_quick_brush": False, "strokes": [], "has_use_quick_eraser": False,
                    "expansion": 0, "feather": 0, "reverse": False, "custom_matting_id": "", "enable_matting_stroke": False, "is_clould": False,
                    "mask_video_path": "", "cloud_product_fps": 0.0},
        "source": 0, "source_platform": 0, "formula_id": "", "check_flag": 62978047,
        "video_algorithm": {"algorithms": [], "time_range": None, "path": "", "gameplay_configs": [], "ai_in_painting_config": [],
                            "complement_frame_config": None, "motion_blur_config": None, "deflicker": None, "noise_reduction": None,
                            "quality_enhance": None, "super_resolution": None, "ai_background_configs": [], "smart_complement_frame": None,
                            "aigc_generate": None, "aigc_generate_list": [], "mouth_shape_driver": None, "ai_expression_driven": None,
                            "ai_motion_driven": None, "image_interpretation": None,
                            "story_video_modify_video_config": {"task_id": "", "is_overwrite_last_video": False, "tracker_task_id": "", "generate_id": "", "generate_card_id": ""},
                            "skip_algorithm_index": []},
        "is_unified_beauty_mode": False, "is_set_beauty_mode": False, "object_locked": None, "smart_motion": None, "multi_camera_info": None,
        "freeze": None, "picture_from": "none", "picture_set_category_id": "", "picture_set_category_name": "", "team_id": "",
        "local_material_id": "", "origin_material_id": "", "request_id": "", "has_sound_separated": False, "is_text_edit_overdub": False,
        "is_ai_generate_content": False, "aigc_type": "none", "is_copyright": False, "aigc_history_id": "", "aigc_item_id": "",
        "local_material_from": "", "smart_match_info": None, "beauty_face_preset_infos": [], "beauty_body_preset_id": "",
        "beauty_face_auto_preset": {"preset_id": "", "name": "", "rate_map": "", "scene": ""}, "beauty_face_auto_preset_infos": [],
        "beauty_body_auto_preset": None, "live_photo_timestamp": -1, "live_photo_cover_path": "", "content_feature_info": None,
        "corner_pin": None, "surface_trackings": [],
        "video_mask_stroke": {"resource_id": "", "path": "", "type": "", "color": "", "size": 0.0, "alpha": 0.0, "distance": 0.0, "texture": 0.0, "horizontal_shift": 0.0, "vertical_shift": 0.0},
        "video_mask_shadow": {"resource_id": "", "path": "", "color": "", "alpha": 0.0, "blur": 0.0, "distance": 0.0, "angle": 0.0},
    }


def audio_material(path: str, info: dict, kind: str = "music") -> dict:
    return {
        "id": uid(), "unique_id": "", "type": kind, "name": Path(path).name, "duration": us(info["duration"]), "path": path,
        "category_name": "local", "wave_points": [], "music_id": "", "app_id": 0, "text_id": "", "tone_type": "", "source_platform": 0,
        "video_id": "", "effect_id": "", "resource_id": "", "third_resource_id": "", "category_id": "", "intensifies_path": "",
        "formula_id": "", "check_flag": 1, "team_id": "", "local_material_id": "", "tone_speaker": "", "mock_tone_speaker": "",
        "tone_effect_id": "", "tone_effect_name": "", "tone_platform": "", "cloned_model_type": "", "tone_category_id": "",
        "tone_category_name": "", "tone_second_category_id": "", "tone_second_category_name": "", "tone_emotion_name_key": "",
        "tone_emotion_style": "", "tone_emotion_role": "", "tone_emotion_selection": "", "tone_emotion_scale": 0.0, "moyin_emotion": "",
        "request_id": "", "query": "", "search_id": "", "sound_separate_type": "", "is_text_edit_overdub": False, "is_ugc": False,
        "is_ai_clone_tone": False, "is_ai_clone_tone_post": False, "source_from": "", "copyright_limit_type": "none",
        "aigc_history_id": "", "aigc_item_id": "", "music_source": "", "pgc_id": "", "pgc_name": "",
        "similiar_music_info": {"original_song_id": "", "original_song_name": ""}, "ai_music_type": 0, "ai_music_enter_from": "",
        "lyric_type": 0, "tts_task_id": "", "tts_generate_scene": "", "ai_music_generate_scene": 0,
        "tts_benefit_info": {"benefit_type": "none", "benefit_log_id": "", "benefit_log_extra": "", "benefit_amount": -1},
    }


def hex_rgb01(h: str):
    h = h.lstrip("#")
    return [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]


def theme_font_file(key: str, font_dst_dir: Path | None) -> str:
    """styles.json 的 font key → 字型檔路徑。CapCut 是 sandbox，字型要複製進草稿的 materials/fonts/。"""
    f = STYLES["fonts"].get(key) or STYLES["fonts"]["rounded"]
    src = FONTS_DIR / f["file"]
    if not src.exists():
        return str(FONT_ZH if FONT_ZH.exists() else FONT_EN)
    if font_dst_dir is None:
        return str(src)
    font_dst_dir.mkdir(parents=True, exist_ok=True)
    dst = font_dst_dir / src.name
    if not dst.exists():
        try:
            os.link(src, dst)
        except OSError:
            shutil.copy2(src, dst)
    return str(dst)


def u16(s: str) -> int:
    """CapCut 文字樣式的 range 以 UTF-16 長度計（emoji 佔 2）"""
    return len(s.encode("utf-16-le")) // 2


def emphasis_ranges(text: str, words) -> list:
    """emphasis 詞在 text 裡出現的所有位置（Python 字元索引），重疊的合併。"""
    spans = []
    for w in words or []:
        w = str(w)
        i = text.find(w) if w else -1
        while i >= 0:
            spans.append((i, i + len(w)))
            i = text.find(w, i + len(w))
    merged = []
    for a, b in sorted(spans):
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged


def text_material(text: str, st: dict, canvas_h: int, kind: str = "subtitle", font_dst_dir: Path | None = None,
                  emphasis=None, emphasis_color: str | None = None, line_max_width: float = 0.82) -> dict:
    """依 styles.json 樣式建 CapCut 文字素材。st 欄位：font,size,color,box,box_alpha,pad,stroke,stroke_w,italic,opacity。
    emphasis＋emphasis_color：關鍵字那幾個字換色（content.styles 切成多段 range）。"""
    fill_rgb = hex_rgb01(st.get("color", "#FFFFFF"))
    fill_hex = "#" + st.get("color", "#FFFFFF").lstrip("#").lower()
    box = st.get("box")
    stroke = st.get("stroke") if not box else None
    # CapCut 字級：實測 font_size 11 ≈ 畫布高 4.5%（係數 2.44），實機看偏小 → 用 2.7
    font_size = round(max(3.0, min(60.0, float(st.get("size", 0.04)) * 100 * 2.7)), 1)
    font_path = theme_font_file(st.get("font", "rounded"), font_dst_dir)
    stroke_w = round(float(st.get("stroke_w", 0.1)) * 0.6, 4) if stroke else 0.0  # ASS 描邊比例 → CapCut border_width（0–1 相對字級）
    alpha = float(st.get("opacity", 1.0))
    style = {
        "fill": {"alpha": alpha, "content": {"render_type": "solid", "solid": {"alpha": alpha, "color": fill_rgb}}},
        "font": {"id": "", "path": font_path},
        "range": [0, u16(text)],
        "size": font_size,
        "bold": bool((STYLES["fonts"].get(st.get("font", "rounded")) or {}).get("weight", 700) >= 700),
        "italic": bool(st.get("italic")),
        "strokes": ([] if not stroke else [{"alpha": 1.0, "content": {"render_type": "solid", "solid": {"alpha": 1.0, "color": hex_rgb01(stroke)}}, "width": stroke_w}]),
        "useLetterColor": True,
    }
    styles = [style]
    spans = emphasis_ranges(text, emphasis) if emphasis_color else []
    if spans:
        emph_fill = {"alpha": alpha, "content": {"render_type": "solid", "solid": {"alpha": alpha, "color": hex_rgb01(emphasis_color)}}}
        styles, cur = [], 0
        for a, b in spans:
            if a > cur:
                styles.append(dict(style, range=[u16(text[:cur]), u16(text[:a])]))
            styles.append(dict(style, range=[u16(text[:a]), u16(text[:b])], fill=emph_fill))
            cur = b
        if cur < len(text):
            styles.append(dict(style, range=[u16(text[:cur]), u16(text)]))
    content = {"styles": styles, "text": text}
    return {
        "recognize_task_id": "", "id": uid(), "name": "", "recognize_text": "", "recognize_model": "", "punc_model": "",
        "type": kind, "content": json.dumps(content, ensure_ascii=False, separators=(",", ":")), "base_content": "",
        "words": {"start_time": [], "end_time": [], "text": []}, "current_words": {"start_time": [], "end_time": [], "text": []},
        "global_alpha": alpha, "combo_info": {"text_templates": []},
        "caption_template_info": {"resource_id": "", "third_resource_id": "", "resource_name": "", "category_id": "", "category_name": "",
                                  "effect_id": "", "request_id": "", "path": "", "is_new": False, "source_platform": 0},
        "layer_weight": 1, "letter_spacing": 0.0, "text_curve": None, "text_loop_on_path": False, "offset_on_path": 0.0,
        "enable_path_typesetting": False, "text_exceeds_path_process_type": 0, "text_typesetting_paths": None,
        "text_typesetting_paths_file": "", "text_typesetting_path_index": 0, "line_spacing": 0.02,
        "has_shadow": bool(st.get("shadow")) and not box, "shadow_color": "#000000", "shadow_alpha": 0.6, "shadow_smoothing": 0.45,
        "shadow_distance": 5.0, "shadow_point": {"x": 0.6363961030678928, "y": -0.6363961030678927}, "shadow_angle": -45.0,
        "shadow_thickness_projection_enable": False, "shadow_thickness_projection_angle": 0.0, "shadow_thickness_projection_distance": 0.0,
        "border_alpha": 1.0 if stroke else 0.0, "border_color": ("#" + stroke.lstrip("#").lower()) if stroke else "#000000",
        "border_width": stroke_w, "border_mode": 0,
        "style_name": "", "text_color": fill_hex, "text_alpha": alpha, "font_name": "", "font_title": "none", "font_size": font_size,
        "font_path": font_path, "font_id": "", "font_resource_id": "", "initial_scale": 1.0, "font_url": "",
        "typesetting": 0, "alignment": 1, "line_feed": 1, "use_effect_default_color": True, "is_rich_text": False,
        "shape_clip_x": False, "shape_clip_y": False, "ktv_color": "", "text_to_audio_ids": [],
        "bold_width": 0.0, "italic_degree": 10 if st.get("italic") else 0, "underline": False, "underline_width": 0.05, "underline_offset": 0.22,
        # check_flag 位元：7 基本 | 8 描邊 | 16 背景框 | 32 陰影（pyCapCut 逆向）—— 沒設 16 的話 CapCut 不畫底框
        "sub_type": 0, "check_flag": 7 | (8 if stroke else 0) | (16 if box else 0) | (32 if (st.get("shadow") and not box) else 0),
        "text_size": 30, "font_category_name": "", "font_source_platform": 0,
        "font_third_resource_id": "", "font_category_id": "", "add_type": 2 if kind == "subtitle" else 0, "operation_type": 0,
        "recognize_type": 0, "fonts": [],
        "background_color": ("#" + box.lstrip("#").lower()) if box else "#000000",
        "background_alpha": float(st.get("box_alpha", 1.0)) if box else 0.0, "background_style": 1 if box else 0,
        "background_round_radius": 0.08 if box else 0.0, "background_width": 0.14, "background_height": 0.14,
        "background_vertical_offset": 0.0, "background_horizontal_offset": 0.0, "background_fill": "",
        "single_char_bg_enable": False, "single_char_bg_color": "", "single_char_bg_alpha": 1.0, "single_char_bg_round_radius": 0.3,
        "single_char_bg_width": 0.0, "single_char_bg_height": 0.0, "single_char_bg_vertical_offset": 0.0, "single_char_bg_horizontal_offset": 0.0,
        "font_team_id": "", "tts_auto_update": False, "text_preset_resource_id": "", "group_id": "", "preset_id": "", "preset_name": "",
        "preset_category": "", "preset_category_id": "", "preset_index": 0, "preset_has_set_alignment": False,
        "force_apply_line_max_width": False, "language": "", "relevance_segment": [], "original_size": [],
        "fixed_width": -1.0, "fixed_height": -1.0, "line_max_width": float(line_max_width), "oneline_cutoff": False, "cutoff_postfix": "",
        "subtitle_template_original_fontsize": 0.0, "subtitle_keywords": None, "inner_padding": -1.0, "multi_language_current": "none",
        "source_from": "", "is_lyric_effect": False, "lyric_group_id": "",
        "lyrics_template": {"resource_id": "", "resource_name": "", "panel": "", "effect_id": "", "path": "", "category_id": "", "category_name": "", "request_id": ""},
        "is_batch_replace": False, "is_words_linear": False, "ssml_content": "", "subtitle_keywords_config": None,
        "sub_template_id": -1, "translate_original_text": "",
    }


def style_xy(st: dict, n_lines: int = 1) -> tuple[float, float]:
    """anchor/margin/align → CapCut transform（x,y ∈ [-1,1]，+y 往上）。文字中心 = 邊距 + 半個字塊高（多行時每行加 0.6 字高）。"""
    size = float(st.get("size", 0.04))
    m = float(st.get("margin", 0.08))
    half = size * (0.7 + 0.6 * (max(1, n_lines) - 1))
    anchor = st.get("anchor", "bottom")
    y = 0.0 if anchor == "center" else (-1 + 2 * (m + half)) if anchor == "bottom" else (1 - 2 * (m + half))
    align = st.get("align", "center")
    x = -0.52 if align == "left" else 0.52 if align == "right" else 0.0
    return x, max(-0.98, min(0.98, y))


def segment(material_id: str, src_start_us, src_dur_us: int, tgt_start_us: int, tgt_dur_us: int, extra_refs: list,
            speed: float = 1.0, volume: float = 1.0, clip: dict | None = None, render_index: int = 0, track_render_index: int = 0,
            hdr: bool = False) -> dict:
    return {
        "id": uid(),
        "source_timerange": None if src_start_us is None else {"start": int(src_start_us), "duration": int(src_dur_us)},
        "target_timerange": {"start": int(tgt_start_us), "duration": int(tgt_dur_us)},
        "render_timerange": {"start": 0, "duration": 0}, "desc": "", "state": 0, "speed": float(speed), "is_loop": False,
        "is_tone_modify": False, "reverse": False, "intensifies_audio": False, "cartoon": False,
        "volume": float(volume), "last_nonzero_volume": float(volume) if volume > 0 else 1.0,
        "clip": clip, "uniform_scale": {"on": True, "value": 1.0} if clip else None,
        "material_id": material_id, "extra_material_refs": extra_refs, "render_index": render_index, "keyframe_refs": [],
        "enable_lut": bool(clip), "enable_adjust": bool(clip), "enable_hsl": False, "visible": True, "group_id": "",
        "enable_color_curves": True, "enable_hsl_curves": True, "track_render_index": track_render_index,
        "hdr_settings": {"mode": 1, "intensity": 1.0, "nits": 1000} if hdr else None, "enable_color_wheels": True,
        "track_attribute": 0, "is_placeholder": False, "template_id": "", "enable_smart_color_adjust": False,
        "template_scene": "default", "common_keyframes": [], "caption_info": None,
        "responsive_layout": {"enable": False, "target_follow": "", "size_layout": 0, "horizontal_pos_layout": 0, "vertical_pos_layout": 0},
        "enable_color_match_adjust": False, "enable_color_correct_adjust": False, "enable_adjust_mask": False, "raw_segment_id": "",
        "lyric_keyframes": None, "enable_video_mask": True, "digital_human_template_group_id": "", "color_correct_alg_result": "",
        "source": "segmentsourcenormal", "enable_mask_stroke": False, "enable_mask_shadow": False, "enable_color_adjust_pro": False,
    }


def clip_transform(scale: float = 1.0, x: float = 0.0, y: float = 0.0, rotation: float = 0.0) -> dict:
    """rotation：CapCut 以順時針為正。ASS 引擎把 rotate 寫成 \\frz(-rotate)（逆時針為正），兩邊畫面方向一致，所以直接用同一個數字。"""
    return {"scale": {"x": float(scale), "y": float(scale)}, "rotation": float(rotation), "transform": {"x": float(x), "y": float(y)},
            "flip": {"vertical": False, "horizontal": False}, "alpha": 1.0}


def track(kind: str, segments: list, flag: int = 0, name: str = "") -> dict:
    return {"id": uid(), "type": kind, "flag": flag, "attribute": 0, "name": name, "is_default_name": not name, "segments": segments}


def fill_scale(src_w: int, src_h: int, W: int, H: int) -> float:
    """CapCut scale=1 是「fit 進畫布」；回傳把畫面塞滿畫布需要的 scale。"""
    if not src_w or not src_h:
        return 1.0
    s_fit = min(W / src_w, H / src_h)
    fw, fh = src_w * s_fit, src_h * s_fit
    return max(W / fw, H / fh)


def text_y(align: int) -> float:
    """CapCut transform.y：+1 上緣、-1 下緣。字幕固定中央偏下（安全區），字卡置中 / 置上。"""
    return {2: -0.72, 5: 0.0, 8: 0.70}.get(align, -0.72)


# ───────────────────────────── 主流程 ─────────────────────────────
font_dst_dir_holder: dict = {}


def build_draft(plan: dict, skel: dict, voice: str | None) -> tuple[dict, list, int]:
    W, H = int(plan["output"]["width"]), int(plan["output"]["height"])
    fps = float(plan["output"].get("fps", 30))
    fit = plan["output"].get("fit", "pad")
    theme = THEMES.get(plan.get("theme", "podcast-clean")) or THEMES["podcast-clean"]
    total_us = 0
    materials_import = []  # draft_meta_info 的媒體庫清單

    d = blank_from(skel, W, H, fps, 0)
    m = d["materials"]
    L = lambda k: ensure_list(m, k)  # noqa: E731

    # 共用 helper：每個 video/audio segment 都要一組 speed/placeholder/...（跟 CapCut 自己建的一樣）
    def video_extras(spd: float, canvas_kind: str):
        sp = {"id": uid(), "type": "speed", "mode": 0, "speed": float(spd), "curve_speed": None}
        ph = {"id": uid(), "type": "placeholder_info", "meta_type": "none", "res_path": "", "res_text": "", "error_path": "", "error_text": ""}
        if canvas_kind == "blur":
            cv = {"id": uid(), "type": "canvas_blur", "color": "", "blur": 0.375, "image": "", "album_image": "", "image_id": "", "image_name": "", "source_platform": 0, "team_id": ""}
        else:
            cv = {"id": uid(), "type": "canvas_color", "color": "", "blur": 0.0, "image": "", "album_image": "", "image_id": "", "image_name": "", "source_platform": 0, "team_id": ""}
        sc = {"id": uid(), "type": "", "audio_channel_mapping": 0, "is_config_open": False}
        mc = {"id": uid(), "is_color_clip": False, "is_gradient": False, "solid_color": "", "gradient_colors": [], "gradient_percents": [], "gradient_angle": 90.0, "width": 0.0, "height": 0.0}
        vs = {"id": uid(), "type": "vocal_separation", "choice": 0, "removed_sounds": [], "time_range": None, "production_path": "", "final_algorithm": "", "enter_from": ""}
        L("speeds").append(sp); L("placeholder_infos").append(ph); L("canvases").append(cv)
        L("sound_channel_mappings").append(sc); L("material_colors").append(mc); L("vocal_separations").append(vs)
        return [sp["id"], ph["id"], cv["id"], sc["id"], mc["id"], vs["id"]]

    def audio_extras():
        sp = {"id": uid(), "type": "speed", "mode": 0, "speed": 1.0, "curve_speed": None}
        ph = {"id": uid(), "type": "placeholder_info", "meta_type": "none", "res_path": "", "res_text": "", "error_path": "", "error_text": ""}
        bt = {"id": uid(), "type": "beats", "enable_ai_beats": False, "gear": 404, "gear_count": 0, "mode": 404, "user_beats": [], "user_delete_ai_beats": None,
              "ai_beats": {"melody_url": "", "melody_path": "", "beats_url": "", "beats_path": "", "melody_percents": [0.0], "beat_speed_infos": []}}
        sc = {"id": uid(), "type": "", "audio_channel_mapping": 0, "is_config_open": False}
        vs = {"id": uid(), "type": "vocal_separation", "choice": 0, "removed_sounds": [], "time_range": None, "production_path": "", "final_algorithm": "", "enter_from": ""}
        L("speeds").append(sp); L("placeholder_infos").append(ph); L("beats").append(bt); L("sound_channel_mappings").append(sc); L("vocal_separations").append(vs)
        return [sp["id"], ph["id"], bt["id"], sc["id"], vs["id"]]

    def text_extras():
        an = {"id": uid(), "type": "sticker_animation", "animations": [], "multi_language_current": "none"}
        L("material_animations").append(an)
        return [an["id"]]

    # ── 1. 主影片軌 ──
    vsegs = []
    probe_cache: dict[str, dict] = {}
    mat_by_path: dict[str, str] = {}
    cursor = 0
    for s in plan["segments"]:
        path = str(Path(s["src"]).resolve())
        if not Path(path).exists():
            raise SystemExit(f"素材不存在：{path}")
        info = probe_cache.setdefault(path, probe(path))
        if path not in mat_by_path:
            vm = video_material(path, info)
            L("videos").append(vm)
            mat_by_path[path] = vm["id"]
            materials_import.append(dict(path=path, info=info))
        spd = float(s.get("speed", 1) or 1)
        src_dur = us(float(s["out"]) - float(s["in"]))
        tgt_dur = int(round(src_dur / spd))
        vol = float(s.get("volume", 1))
        scale = fill_scale(info["width"], info["height"], W, H) if fit == "crop" else 1.0
        seg = segment(mat_by_path[path], us(s["in"]), src_dur, cursor, tgt_dur,
                      video_extras(spd, "blur" if fit == "blur" else "color"),
                      speed=spd, volume=vol, clip=clip_transform(scale), render_index=0, track_render_index=0, hdr=True)
        vsegs.append(seg)
        cursor += tgt_dur
    total_us = cursor
    d["tracks"].append(track("video", vsegs))
    tri = 1  # track_render_index 遞增

    # ── 2. 配樂軌 ──
    music = plan.get("music")
    if music and music.get("src"):
        mp = str(Path(music["src"]).resolve())
        if not Path(mp).exists():
            raise SystemExit(f"配樂不存在：{mp}")
        info = probe(mp)
        am = audio_material(mp, info, "music")
        L("audios").append(am)
        materials_import.append(dict(path=mp, info=info, audio=True))
        mdur = min(total_us, us(info["duration"]))
        seg = segment(am["id"], 0, mdur, 0, mdur, audio_extras(), volume=float(music.get("volume", 0.8)), render_index=0, track_render_index=tri)
        d["tracks"].append(track("audio", [seg]))
        tri += 1

    # ── 3. 旁白軌 ──
    if voice:
        vp = str(Path(voice).resolve())
        if not Path(vp).exists():
            raise SystemExit(f"旁白不存在：{vp}")
        info = probe(vp)
        am = audio_material(vp, info, "extract_music")
        L("audios").append(am)
        materials_import.append(dict(path=vp, info=info, audio=True))
        vdur = us(info["duration"])
        seg = segment(am["id"], 0, vdur, 0, vdur, audio_extras(), volume=1.0, render_index=0, track_render_index=tri)
        d["tracks"].append(track("audio", [seg]))
        tri += 1
        total_us = max(total_us, vdur)

    def lanes(items: list) -> list:
        """CapCut 同一軌的片段不能重疊 → 依開始時間貪婪分軌（每個 item 要有 _t0/_t1 微秒）"""
        out, ends = [], []
        for it in sorted(items, key=lambda x: x["_t0"]):
            for k, e in enumerate(ends):
                if it["_t0"] >= e:
                    out[k].append(it)
                    ends[k] = it["_t1"]
                    break
            else:
                out.append([it])
                ends.append(it["_t1"])
        return out

    # ── 4. 音效軌（plan.sfx；同一個音效檔共用一個素材；超出片長的尾巴裁掉）──
    sfx_items = []
    for fx in plan.get("sfx") or []:
        fp = str(Path(fx["src"]).resolve())
        if not Path(fp).exists():
            raise SystemExit(f"音效不存在：{fp}")
        info = probe_cache.setdefault(fp, probe(fp))
        t0 = us(fx["start"])
        dur = min(us(fx.get("duration") or info["duration"]), us(info["duration"]), total_us - t0)
        if dur > us(0.02):
            sfx_items.append(dict(fx, _path=fp, _info=info, _t0=t0, _t1=t0 + dur))
    audio_mat: dict[str, str] = {}
    for li, lane in enumerate(lanes(sfx_items)):
        segs = []
        for fx in lane:
            if fx["_path"] not in audio_mat:
                am = audio_material(fx["_path"], fx["_info"], "music")
                L("audios").append(am)
                audio_mat[fx["_path"]] = am["id"]
                materials_import.append(dict(path=fx["_path"], info=fx["_info"], audio=True))
            refs = audio_extras()
            fi, fo = float(fx.get("fade_in") or 0), float(fx.get("fade_out") or 0)
            if fi > 0 or fo > 0:
                fd = {"id": uid(), "type": "audio_fade", "fade_type": 0, "fade_in_duration": us(fi), "fade_out_duration": us(fo)}
                L("audio_fades").append(fd)
                refs.append(fd["id"])
            dur = fx["_t1"] - fx["_t0"]
            segs.append(segment(audio_mat[fx["_path"]], 0, dur, fx["_t0"], dur, refs, volume=float(fx.get("volume", 1.0)),
                                render_index=0, track_render_index=tri))
        d["tracks"].append(track("audio", segs, name="音效" if li == 0 else f"音效 {li + 1}"))
        tri += 1

    # ── 5. 字幕 / 放大句 / 字卡（風格來自 styles.json theme；字型檔會被連結進草稿 materials/fonts/）──
    font_dst = font_dst_dir_holder.get("dir")
    sub_st = theme["subtitle"]
    yellow = sub_st.get("emphasis_color", "#FFE600")

    def sub_style(it):
        if it.get("style") == "takeover":  # 放大句：取代那句字幕的大字
            tk = theme.get("takeover") or {}
            st = dict(tk.get(it.get("variant") or "yellow") or tk.get("big") or sub_st)
            return st, st.get("emphasis_color") or yellow
        st = dict(sub_st)
        if it.get("style") == "highlight":
            st["color"] = st.get("emphasis_color", "#FFE600")
        elif it.get("style") == "title":
            st = dict(theme["cards"]["title"])
        if it.get("template") in LEGACY_TEMPLATE:
            st.update({k: v for k, v in LEGACY_TEMPLATE[it["template"]].items() if k != "kind"})
        return st, yellow

    def card_style(it):
        ck = LEGACY_KIND.get(it.get("kind"), it.get("kind", "emphasis"))
        ov = {}
        if it.get("template") in LEGACY_TEMPLATE:
            ov = dict(LEGACY_TEMPLATE[it["template"]])
            ck = ov.pop("kind", ck)
        st = dict(theme["cards"].get(ck) or theme["cards"]["emphasis"])
        st.update(ov)
        for k_plan, k_st in (("color", "color"), ("box", "box"), ("stroke", "stroke"), ("font", "font"), ("italic", "italic"), ("pos", "anchor"), ("align", "align"), ("margin", "margin")):
            if it.get(k_plan) is not None or (k_plan == "box" and "box" in it):
                st[k_st] = it.get(k_plan)
        if it.get("size") is not None:
            st["size"] = it["size"] if it["size"] <= 0.5 else st.get("size", 0.05) * it["size"]
        return st, it.get("emphasis_color") or st.get("emphasis_color") or yellow

    def card_group(it) -> str:
        if it.get("kind") == "hook-header":
            return "標題"
        if it.get("who") == "friend" or str(it.get("text", "")).startswith("朋友："):
            return "朋友"
        if it.get("font") == "marker" or it.get("rotate"):
            return "吐槽"
        return "字卡"

    def text_seg(it, kind: str, render_index: int, track_index: int) -> dict:
        text = str(it["text"]).replace("\\N", "\n")
        if it.get("sub"):
            text += "\n" + str(it["sub"])
        st = it["_st"]
        tm = text_material(text, st, H, kind, font_dst, emphasis=it.get("emphasis"), emphasis_color=it["_ec"],
                           line_max_width=0.96 if H > W else 0.82)  # 直式一行 12 字會超過預設 82% 寬而被自動折行
        L("texts").append(tm)
        x, y = style_xy(st, text.count("\n") + 1)
        rot = it.get("rotate") if it.get("rotate") is not None else st.get("rotate", 0)
        seg = segment(tm["id"], None, 0, it["_t0"], it["_t1"] - it["_t0"], text_extras(), clip=clip_transform(1.0, x, y, float(rot or 0)),
                      render_index=render_index, track_render_index=track_index)
        seg["enable_lut"] = False
        seg["enable_adjust"] = False
        return seg

    def timed(it, st, ec):
        t0 = us(it["start"])
        return dict(it, _t0=t0, _t1=max(us(it["end"]), t0 + us(0.3)), _st=st, _ec=ec)

    groups = []  # (軌名, 文字類型, track flag, items)
    subs = plan.get("subtitles", [])
    normal = [timed(it, *sub_style(it)) for it in subs if it.get("style") != "takeover"]
    take = [timed(it, *sub_style(it)) for it in subs if it.get("style") == "takeover"]
    if normal:
        groups.append(("字幕", "subtitle", 1, normal))
    if take:
        groups.append(("放大句", "text", 0, take))
    cards = plan.get("cards", [])
    for gname in ("標題", "吐槽", "朋友", "字卡"):
        g = [timed(it, *card_style(it)) for it in cards if card_group(it) == gname]
        if g:
            groups.append((gname, "text", 0, g))
    render_base = 14000
    for gname, kind, flag, items in groups:
        for li, lane in enumerate(lanes(items)):
            segs = [text_seg(it, kind, render_base + i, tri) for i, it in enumerate(lane)]
            d["tracks"].append(track("text", segs, flag=flag, name=gname if li == 0 else f"{gname} {li + 1}"))
            tri += 1
            render_base += 1000

    d["duration"] = total_us
    return d, materials_import, total_us


def remove_draft(root: Path, name: str) -> None:
    """刪掉同名草稿資料夾 + 專案列表登錄（--replace 用）。"""
    folder = root / name
    if folder.exists():
        shutil.rmtree(folder)
    reg = root / "root_meta_info.json"
    if reg.exists():
        try:
            rm = json.loads(reg.read_text(encoding="utf-8"))
            before = len(rm.get("all_draft_store", []))
            rm["all_draft_store"] = [e for e in rm.get("all_draft_store", []) if e.get("draft_fold_path") != str(folder)]
            if len(rm["all_draft_store"]) != before:
                rm["draft_ids"] = len(rm["all_draft_store"])
                reg.write_text(json.dumps(rm, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        except Exception as e:  # noqa: BLE001
            sys.stderr.write(f"[warn] 清除 root_meta_info 登錄失敗：{e}\n")


def localize_materials(folder: Path, draft: dict, imports: list, mode: str) -> None:
    """把素材放進 <草稿>/materials/ 並改寫 draft 內所有 path（Mac App Sandbox 只保證讀得到 ~/Movies）。"""
    if mode == "reference":
        return
    mdir = folder / "materials"
    mdir.mkdir(parents=True, exist_ok=True)
    remap: dict[str, str] = {}
    used: set[str] = set()
    for it in imports:
        src = Path(it["path"])
        dst = mdir / src.name
        n = 1
        while dst.name in used or dst.exists():  # 同名不同檔 → 加流水號
            dst = mdir / f"{src.stem}_{n}{src.suffix}"
            n += 1
        used.add(dst.name)
        if not dst.exists():
            if mode == "link":
                try:
                    os.link(src, dst)
                except OSError:
                    shutil.copy2(src, dst)  # 跨磁碟 / 不支援硬連結 → 複製
            else:
                shutil.copy2(src, dst)
        remap[str(src)] = str(dst)
        it["path"] = str(dst)
    for key in ("videos", "audios"):
        for m in draft.get("materials", {}).get(key, []):
            if m.get("path") in remap:
                m["path"] = remap[m["path"]]
                if key == "audios":
                    m["name"] = Path(m["path"]).name
                else:
                    m["material_name"] = Path(m["path"]).name


def write_draft(root: Path, name: str, draft: dict, imports: list, total_us: int, cover_src: str | None, plan: dict,
                materials_mode: str = "link", folder: Path | None = None) -> Path:
    if folder is None:  # 資料夾名衝突 → 加 (1)
        folder = root / name
        n = 1
        while folder.exists():
            folder = root / f"{name} ({n})"
            n += 1
    name = folder.name
    folder.mkdir(parents=True, exist_ok=True)
    localize_materials(folder, draft, imports, materials_mode)
    blob_paths_ok = all(Path(m["path"]).exists() for m in draft["materials"]["videos"] + draft["materials"]["audios"])
    if not blob_paths_ok:
        raise SystemExit("素材路徑改寫後有檔案不存在，中止")
    for sub in ("Resources/audioAlg", "Resources/videoAlg", "Resources/digitalHuman", "adjust_mask", "common_attachment", "matting",
                "qr_upload", "smart_crop", "subdraft", "Timelines"):
        (folder / sub).mkdir(parents=True, exist_ok=True)

    now_s = int(time.time())
    now_us = int(time.time() * US)
    tl_id = draft["id"]
    draft_id = uid()
    blob = json.dumps(draft, ensure_ascii=False, separators=(",", ":"))

    # M18：root + Timelines/<id>/ 全部鏡像，CapCut 才不會讀到舊版
    for p in (folder / "draft_info.json", folder / "draft_info.json.bak", folder / "template-2.tmp"):
        p.write_text(blob, encoding="utf-8")
    tl = folder / "Timelines" / tl_id
    (tl / "common_attachment").mkdir(parents=True, exist_ok=True)
    (tl / "attachment").mkdir(parents=True, exist_ok=True)
    for p in (tl / "draft_info.json", tl / "draft_info.json.bak", tl / "template-2.tmp"):
        p.write_text(blob, encoding="utf-8")
    (folder / "Timelines" / "project.json").write_text(json.dumps({
        "config": {"color_space": -1, "render_index_track_mode_on": False, "use_float_render": False},
        "create_time": now_us, "id": uid(), "main_timeline_id": tl_id,
        "timelines": [{"create_time": now_us, "id": tl_id, "is_marked_delete": False, "name": "時間軸 01", "update_time": now_us}],
        "update_time": now_us, "version": 0}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (folder / "timeline_layout.json").write_text(json.dumps({"dockItems": [{"dockIndex": 0, "ratio": 1, "timelineIds": [tl_id], "timelineNames": ["時間軸 01"]}], "layoutOrientation": 1}, ensure_ascii=False), encoding="utf-8")

    # 媒體庫（CapCut 左側「媒體」面板會列出這些）
    vals = [{"ai_group_type": "", "create_time": now_s, "duration": 33333, "enter_from": 0, "extra_info": "", "file_Path": "", "height": 0,
             "id": str(uuid.uuid4()), "import_time": now_s, "import_time_ms": now_us, "item_source": 1, "md5": "", "metetype": "none",
             "roughcut_time_range": {"duration": 33333, "start": 0}, "sub_time_range": {"duration": -1, "start": -1}, "type": 0, "width": 0}]
    child_ids = [vals[0]["id"]]
    size_total = 0
    for it in imports:
        info = it["info"]
        p = it["path"]
        try:
            size_total += Path(p).stat().st_size
        except OSError:
            pass
        mt = "music" if it.get("audio") else ("photo" if info["is_image"] else "video")
        dur = PHOTO_DURATION if info["is_image"] else us(info["duration"])
        v = {"ai_group_type": "", "create_time": now_s, "duration": dur, "enter_from": 0, "extra_info": Path(p).name, "file_Path": p,
             "height": int(info["height"]), "id": str(uuid.uuid4()), "import_time": now_s, "import_time_ms": now_us, "item_source": 1,
             "md5": "", "metetype": mt, "roughcut_time_range": {"duration": dur, "start": 0}, "sub_time_range": {"duration": -1, "start": -1},
             "type": 0, "width": int(info["width"])}
        vals.append(v); child_ids.append(v["id"])
    (folder / "draft_virtual_store.json").write_text(json.dumps({"draft_materials": [], "draft_virtual_store": [
        {"type": 0, "value": [{"creation_time": 0, "display_name": "", "filter_type": 0, "id": "", "import_time": 0, "import_time_us": 0, "sort_sub_type": 0, "sort_type": 0, "subdraft_filter_type": 0}]},
        {"type": 1, "value": [{"child_id": c, "parent_id": ""} for c in child_ids]}, {"type": 2, "value": []}]}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    # 封面
    cover_path = folder / "draft_cover.jpg"
    try:
        src = cover_src
        if not src:
            first = plan["segments"][0]
            src = first["src"]; at = float(first["in"]) + 0.2
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(at), "-i", src, "-frames:v", "1", "-vf", "scale=720:-2", "-q:v", "3", str(cover_path)], check=True)
        else:
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-frames:v", "1", "-vf", "scale=720:-2", "-q:v", "3", str(cover_path)], check=True)
    except Exception as e:  # noqa: BLE001
        sys.stderr.write(f"[warn] 封面產生失敗（不影響草稿）：{e}\n")

    meta = {
        "cloud_draft_cover": False, "cloud_draft_sync": False, "cloud_package_completed_time": "", "draft_cloud_capcut_purchase_info": "",
        "draft_cloud_last_action_download": False, "draft_cloud_package_type": "", "draft_cloud_purchase_info": "", "draft_cloud_template_id": "",
        "draft_cloud_tutorial_info": "", "draft_cloud_videocut_purchase_info": "", "draft_cover": "draft_cover.jpg", "draft_deeplink_url": "",
        "draft_enterprise_info": {"draft_enterprise_extra": "", "draft_enterprise_id": "", "draft_enterprise_name": "", "enterprise_material": []},
        "draft_fold_path": str(folder), "draft_id": draft_id, "draft_is_ae_produce": False, "draft_is_ai_packaging_used": False,
        "draft_is_ai_shorts": False, "draft_is_ai_translate": False, "draft_is_article_video_draft": False, "draft_is_cloud_temp_draft": False,
        "draft_is_from_deeplink": "false", "draft_is_invisible": False, "draft_is_pippit_draft": False, "draft_is_web_article_video": False,
        "draft_materials": [{"type": 0, "value": vals}], "draft_materials_copied_info": [], "draft_name": name, "draft_need_rename_folder": False,
        "draft_new_version": "", "draft_removable_storage_device": "", "draft_root_path": str(root), "draft_segment_extra_info": [],
        "draft_timeline_materials_size_": size_total, "draft_type": "", "draft_web_article_video_enter_from": "",
        "pippit_avatar_url": "", "pippit_extra_info": "", "pippit_id": "", "pippit_user_name": "",
        "tm_draft_cloud_completed": "", "tm_draft_cloud_entry_id": -1, "tm_draft_cloud_modified": 0, "tm_draft_cloud_parent_entry_id": -1,
        "tm_draft_cloud_space_id": -1, "tm_draft_cloud_user_id": -1, "tm_draft_create": now_us, "tm_draft_modified": now_us,
        "tm_draft_removed": 0, "tm_duration": total_us,
    }
    (folder / "draft_meta_info.json").write_text(json.dumps(meta, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (folder / "draft_settings").write_text(f"[General]\ndraft_create_time={now_s}\ndraft_last_edit_time={now_s}\nreal_edit_keys=0\nreal_edit_seconds=0\n", encoding="utf-8")
    (folder / "draft_agency_config.json").write_text('{"is_auto_agency_enabled":false,"is_auto_agency_popup":false,"is_single_agency_mode":false,"marterials":null,"use_converter":false,"video_resolution":720}', encoding="utf-8")
    (folder / "draft_biz_config.json").write_text("", encoding="utf-8")
    (folder / "performance_opt_info.json").write_text('{"manual_cancle_precombine_segs":null,"need_auto_precombine_segs":null}', encoding="utf-8")
    pc = {"ai_packaging_infos": [], "ai_packaging_report_info": {"caption_id_list": [], "commercial_material": "", "material_source": "", "method": "", "page_from": "", "style": "", "task_id": "", "text_style": "", "tos_id": "", "video_category": ""},
          "broll": {"ai_packaging_infos": [], "ai_packaging_report_info": {"caption_id_list": [], "commercial_material": "", "material_source": "", "method": "", "page_from": "", "style": "", "task_id": "", "text_style": "", "tos_id": "", "video_category": ""}},
          "commercial_music_category_ids": [], "pc_feature_flag": 0, "recognize_tasks": [],
          "reference_lines_config": {"horizontal_lines": [], "is_lock": False, "is_visible": False, "vertical_lines": []}, "safe_area_type": 0, "template_item_infos": [], "unlock_template_ids": []}
    (folder / "attachment_pc_common.json").write_text(json.dumps(pc, separators=(",", ":")), encoding="utf-8")
    (tl / "attachment_pc_common.json").write_text(json.dumps(pc, separators=(",", ":")), encoding="utf-8")
    (folder / "common_attachment" / "attachment_pc_timeline.json").write_text('{"reference_lines_config":{"horizontal_lines":[],"is_lock":false,"is_visible":false,"vertical_lines":[]},"safe_area_type":0}', encoding="utf-8")

    # 註冊到專案列表（root_meta_info.json）
    reg = root / "root_meta_info.json"
    try:
        rm = json.loads(reg.read_text(encoding="utf-8")) if reg.exists() else {"all_draft_store": [], "draft_ids": 0, "root_path": str(root)}
        entry = {"cloud_draft_cover": False, "cloud_draft_sync": False, "draft_cloud_last_action_download": False, "draft_cloud_purchase_info": "",
                 "draft_cloud_template_id": "", "draft_cloud_tutorial_info": "", "draft_cloud_videocut_purchase_info": "",
                 "draft_cover": str(cover_path), "draft_fold_path": str(folder), "draft_id": draft_id, "draft_is_ai_shorts": False,
                 "draft_is_cloud_temp_draft": False, "draft_is_invisible": False, "draft_is_pippit_draft": False, "draft_is_web_article_video": False,
                 "draft_json_file": str(folder / "draft_info.json"), "draft_name": name, "draft_new_version": "", "draft_root_path": str(root),
                 "draft_timeline_materials_size": size_total, "draft_type": "", "draft_web_article_video_enter_from": "",
                 "pippit_avatar_url": "", "pippit_extra_info": "", "pippit_id": "", "pippit_user_name": "", "streaming_edit_draft_ready": True,
                 "tm_draft_cloud_completed": "", "tm_draft_cloud_entry_id": -1, "tm_draft_cloud_modified": 0, "tm_draft_cloud_parent_entry_id": -1,
                 "tm_draft_cloud_space_id": -1, "tm_draft_cloud_user_id": -1, "tm_draft_create": now_us, "tm_draft_modified": now_us,
                 "tm_draft_removed": 0, "tm_duration": total_us}
        rm.setdefault("all_draft_store", []).insert(0, entry)
        rm["draft_ids"] = len(rm["all_draft_store"])
        shutil.copy(reg, reg.with_suffix(".json.bak")) if reg.exists() else None
        reg.write_text(json.dumps(rm, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    except Exception as e:  # noqa: BLE001
        sys.stderr.write(f"[warn] root_meta_info.json 註冊失敗（CapCut 通常會自己掃到資料夾）：{e}\n")
    return folder


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("plan")
    ap.add_argument("--name", required=True)
    ap.add_argument("--voice")
    ap.add_argument("--cover")
    ap.add_argument("--materials", choices=["link", "copy", "reference"], default="link")
    ap.add_argument("--replace", action="store_true")
    ap.add_argument("--open", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()

    if not re.fullmatch(r"[^/\\:]{1,60}", a.name):
        sys.exit("--name 不可含 / \\ : 且 ≤ 60 字")
    plan = json.loads(Path(a.plan).read_text(encoding="utf-8"))
    root = drafts_root()
    if not root.exists():
        sys.exit(f"找不到 CapCut 草稿目錄 {root}（CapCut 裝了嗎？或設 CAPCUT_USER_DATA）")
    if capcut_running() and not a.force:
        sys.exit("CapCut 正在執行：請先完全關閉 CapCut（⌘Q）再跑，不然它關閉時會把專案列表蓋回去。硬要寫請加 --force")

    skel = newest_skeleton(root)
    # 先決定草稿資料夾（字型要連結進 <草稿>/materials/fonts/，而 build_draft 產生素材時就要知道路徑）
    if a.replace and not a.dry_run:
        remove_draft(root, a.name)
    folder_planned = root / a.name
    n_ = 1
    while folder_planned.exists():
        folder_planned = root / f"{a.name} ({n_})"; n_ += 1
    font_dst_dir_holder["dir"] = None if a.dry_run else folder_planned / "materials" / "fonts"
    draft, imports, total_us = build_draft(plan, skel, a.voice)
    n_tracks = {t["type"]: 0 for t in draft["tracks"]}
    for t in draft["tracks"]:
        n_tracks[t["type"]] += 1
    summary = dict(name=a.name, theme=plan.get("theme", "podcast-clean"), version=f"{draft.get('version')}/{draft.get('new_version')}", canvas=f"{plan['output']['width']}x{plan['output']['height']}",
                   duration_s=round(total_us / US, 2), tracks=n_tracks, segments=len(plan["segments"]), subtitles=len(plan.get("subtitles", [])),
                   cards=len(plan.get("cards", [])), sfx=len(plan.get("sfx") or []), materials=len(imports), fit=plan["output"].get("fit", "pad"),
                   track_names=[t.get("name") or t["type"] for t in draft["tracks"]])
    summary["materials_mode"] = a.materials
    if a.dry_run:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return
    folder = write_draft(root, a.name, draft, imports, total_us, a.cover, plan, a.materials, folder=folder_planned)
    summary["folder"] = str(folder)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    sys.stderr.write(f"✓ CapCut 草稿已建立：{folder}\n  開 CapCut → 專案列表就會看到「{folder.name}」\n")
    if a.open:
        subprocess.run(["open", "-a", "CapCut"])


if __name__ == "__main__":
    main()
