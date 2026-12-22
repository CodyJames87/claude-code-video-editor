"""Locked Cinema Voiceover B-Roll production defaults.

These values come from the verified v6 / v7 cinema reels: continuous score,
natural vocal chain, far-background bokeh that keeps the chair sharp, and the
full-res behind-head hero matte. Smoke tests may override a few picture sizes.
"""
from __future__ import annotations

from typing import Any

# Picture look (Bled Enough sweet spot).
BOKEH_SIGMA = 6.5
HALATION_STRENGTH = 0.26
EMBER_COUNT = 28
EMBER_COUNT_MIN = 25
EMBER_COUNT_MAX = 28
HOOK_VIGNETTE_LUMA = 92.0
HOOK_VIGNETTE_STRENGTH = 0.52

# Score / mix.
MUSIC_LUFS_MIN = -22.0
MUSIC_LUFS_MAX = -20.5
MUSIC_LUFS_TARGET = -21.25
FINAL_LUFS_MIN = -14.5
FINAL_LUFS_MAX = -14.0
FINAL_LUFS_TARGET = -14.2
TRUE_PEAK_MAX = -1.0
SCORE_FADE_OUT_S = 1.0
SCORE_CONTINUOUS = True
DIGITAL_SILENCE_DB = -80.0
ROOM_TONE_FLOOR_DB = -62.0

# Behind-head hero matte.
MATTE_BACKEND = "birefnet-portrait"
MATTE_FALLBACKS = ("birefnet-portrait", "rembg", "grabcut")
GUIDED_RADIUS = 8
GUIDED_EPS = 1e-4
HERO_KISS_PX = 18
HERO_FACE_CLEAR_PX = 8

# QC.
TIMELINE_QC_STEP_S = 1.0
DISSOLVE_STRIP_FRAMES = 8

LOOK_DEFAULTS: dict[str, Any] = {
    "bokeh": True,
    "bokehSigma": BOKEH_SIGMA,
    "keepForeground": True,
    "halation": True,
    "halationStrength": HALATION_STRENGTH,
    "embers": True,
    "emberCount": EMBER_COUNT,
    "handheld": True,
    "hookVignette": True,
}

MUSIC_DEFAULTS: dict[str, Any] = {
    "continuous": True,
    "preset": "interstellar-cinema",
    "fadeOutS": SCORE_FADE_OUT_S,
    "targetLufs": MUSIC_LUFS_TARGET,
}

VOCAL_DEFAULTS: dict[str, Any] = {
    "preset": "natural",
    "noiseGate": False,
}


def look_config(spec: dict[str, Any] | None) -> dict[str, Any]:
    cfg = dict(LOOK_DEFAULTS)
    raw = (spec or {}).get("look") or {}
    cfg.update(raw)
    if spec and spec.get("smoke"):
        cfg.setdefault("emberCount", int(raw.get("emberCount", 16)))
    else:
        n = int(cfg.get("emberCount", EMBER_COUNT))
        cfg["emberCount"] = max(EMBER_COUNT_MIN, min(EMBER_COUNT_MAX, n))
    cfg["bokehSigma"] = float(cfg.get("bokehSigma", BOKEH_SIGMA))
    cfg["halationStrength"] = float(cfg.get("halationStrength", HALATION_STRENGTH))
    return cfg


def music_config(spec: dict[str, Any] | None) -> dict[str, Any]:
    cfg = dict(MUSIC_DEFAULTS)
    raw = (spec or {}).get("music") or {}
    cfg.update(raw)
    cfg["continuous"] = bool(cfg.get("continuous", True))
    cfg["fadeOutS"] = float(cfg.get("fadeOutS", SCORE_FADE_OUT_S))
    return cfg
