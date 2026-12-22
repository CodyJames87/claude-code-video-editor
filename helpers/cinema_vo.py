#!/usr/bin/env python3
"""Cinema Voiceover B-Roll Reel pipeline. See style/cinema-voiceover-broll.md.

Usage:
  python helpers/cinema_vo.py storyboard --spec cinema/<name>.json
  python helpers/cinema_vo.py all --spec cinema/<name>.json
  python helpers/cinema_vo.py smoke
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cinema_vo.__main__ import main
from cinema_vo.lipsync import (  # noqa: E402  re-export v6 helpers for `helpers/cinema_vo.py`
    LipSyncLock,
    apply_lipsync_vocal_chain,
    compute_lipsync_lock,
    head_matte_crop,
    head_matte_crop_check,
    lipsync_config,
    lipsync_qc_labels,
    lipsync_qc_times,
    lock_from_spec,
    source_time_at_timeline,
    validate_lipsync_reveal,
    validate_preroll,
    verify_zero_drift,
    hero_title_placement,
)
from cinema_vo.presets import LOOK_DEFAULTS, MUSIC_DEFAULTS  # noqa: E402
from cinema_vo.score import INTERSTELLAR_SCORE_PROMPT, synth_continuous_cinema_score  # noqa: E402

__all__ = [
    "LipSyncLock",
    "apply_lipsync_vocal_chain",
    "compute_lipsync_lock",
    "head_matte_crop",
    "head_matte_crop_check",
    "lipsync_config",
    "lipsync_qc_labels",
    "lipsync_qc_times",
    "lock_from_spec",
    "main",
    "source_time_at_timeline",
    "validate_lipsync_reveal",
    "validate_preroll",
    "verify_zero_drift",
    "hero_title_placement",
    "LOOK_DEFAULTS",
    "MUSIC_DEFAULTS",
    "INTERSTELLAR_SCORE_PROMPT",
    "synth_continuous_cinema_score",
]

if __name__ == "__main__":
    main()
