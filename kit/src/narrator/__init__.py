"""narrator — 免外請自動配音（edge-tts 主 + macOS say 備援）。

延遲載入，避免 `python -m src.narrator.narrate` 觸發 runpy 的 double-import 警告。
"""
__all__ = [
    "Cue", "parse_srt", "synthesize", "synth_edge", "synth_say",
    "narrate_text", "narrate_srt",
]


def __getattr__(name):
    if name in __all__:
        from . import narrate
        return getattr(narrate, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
