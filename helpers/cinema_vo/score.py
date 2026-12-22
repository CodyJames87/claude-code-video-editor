"""Continuous cinema score: one uncut slice, no mid-reel silence or splices.

Default pattern is Interstellar-style (original synthesis, not a copyrighted
melody): ticking solo piano arpeggio over a low drone, swelling strings and
analog pipe organ, then a cathedral organ + soaring strings crescendo that
peaks under the closing climax line, with a smooth 1.0 s fade-out at the loop.
"""
from __future__ import annotations

from typing import Any

import numpy as np

from .audio_io import SR, fft_bandpass
from .presets import SCORE_FADE_OUT_S

INTERSTELLAR_SCORE_PROMPT = (
    "Original cinematic underscore, one continuous uncut take, no silence, no edits, "
    "no sudden drops. Open with a ticking solo piano arpeggio over a low analog drone. "
    "Slowly swell warm strings and a distant analog pipe organ through the middle. "
    "Build without a break into a massive cathedral pipe-organ and soaring strings "
    "crescendo that peaks under the closing spoken climax, then a smooth 1.0 second "
    "fade-out at the loop. Keep the bed voice-free, wide, and unbroken from first "
    "frame to last. No trailer hits that mute the music, no mid-reel holes."
)

# Original pitch set (not a quoted film theme).
_PIANO_ARP = (220.00, 261.63, 329.63, 392.00, 329.63, 261.63)  # A3 C4 E4 G4 ...
_DRONE = (55.00, 82.41, 110.00)
_STRINGS = (196.00, 246.94, 293.66, 392.00)
_ORGAN = (65.41, 98.00, 130.81, 196.00, 261.63)


def _adsr(n: int, sr: int, attack: float, release: float) -> np.ndarray:
    env = np.ones(n, dtype=np.float64)
    na = min(n, max(1, int(attack * sr)))
    nr = min(n, max(1, int(release * sr)))
    env[:na] *= 0.5 - 0.5 * np.cos(np.pi * np.arange(na) / na)
    env[-nr:] *= 0.5 + 0.5 * np.cos(np.pi * np.arange(nr) / nr)
    return env


def _piano_tick(sr: int, freq: float, dur: float = 0.28) -> np.ndarray:
    n = int(dur * sr)
    t = np.arange(n) / sr
    # Soft hammer + decaying partials. Original synthesis, not a sampled piano.
    sig = (
        0.62 * np.sin(2 * np.pi * freq * t)
        + 0.22 * np.sin(2 * np.pi * freq * 2.0 * t)
        + 0.08 * np.sin(2 * np.pi * freq * 3.01 * t)
    )
    env = np.minimum(1.0, t / 0.006) * np.exp(-t / 0.16)
    return sig * env


def _place(canvas: np.ndarray, sig: np.ndarray, t0: float, sr: int, gain: float = 1.0) -> None:
    i0 = int(round(t0 * sr))
    if i0 >= len(canvas) or i0 < 0:
        return
    n = min(len(sig), len(canvas) - i0)
    canvas[i0:i0 + n] += sig[:n] * gain


def synth_continuous_cinema_score(
    n: int,
    sr: int = SR,
    *,
    climax_s: float | None = None,
    fade_out_s: float = SCORE_FADE_OUT_S,
    seed: int = 11,
) -> np.ndarray:
    """One continuous stereo score. Never inserts a mid-reel silence dip."""
    rng = np.random.default_rng(seed)
    dur = n / sr
    t = np.arange(n) / sr
    climax_s = float(climax_s if climax_s is not None else max(0.8, dur * 0.82))
    climax_s = min(max(0.4, climax_s), max(0.4, dur - 0.2))

    drone = np.zeros(n, dtype=np.float64)
    for i, f in enumerate(_DRONE):
        drone += (0.045 - 0.008 * i) * np.sin(2 * np.pi * f * t + 0.15 * i)

    piano = np.zeros(n, dtype=np.float64)
    step = 0.25  # ticking eighths at 120 bpm feel, continuous
    k = 0
    tt = 0.0
    while tt < dur:
        freq = _PIANO_ARP[k % len(_PIANO_ARP)]
        _place(piano, _piano_tick(sr, freq), tt, sr, gain=0.11)
        tt += step
        k += 1

    # Strings and organ swell in without a cut; crescendo peaks at the climax.
    swell = 0.18 + 0.82 * (0.5 - 0.5 * np.cos(np.pi * np.clip(t / max(climax_s, 1e-6), 0.0, 1.0)))
    after = np.clip((t - climax_s) / max(0.35, dur - climax_s), 0.0, 1.0)
    swell = swell * (1.0 - 0.12 * after)

    strings = np.zeros(n, dtype=np.float64)
    for i, f in enumerate(_STRINGS):
        det = 1.0 + 0.0018 * np.sin(2 * np.pi * (0.07 + 0.01 * i) * t)
        strings += (0.028 + 0.006 * i) * np.sin(2 * np.pi * f * det * t)
        strings += 0.010 * np.sin(2 * np.pi * f * 2.0 * t)
    strings *= swell

    organ = np.zeros(n, dtype=np.float64)
    organ_gate = np.clip((t - dur * 0.28) / max(0.8, dur * 0.35), 0.0, 1.0)
    organ_gate = 0.5 - 0.5 * np.cos(np.pi * organ_gate)
    cathedral = np.clip((t - climax_s + 1.6) / 1.6, 0.0, 1.0)
    for i, f in enumerate(_ORGAN):
        organ += (0.030 + 0.008 * (i < 2)) * np.sin(2 * np.pi * f * t)
        organ += 0.012 * np.sin(2 * np.pi * f * 2.0 * t)
        organ += 0.006 * np.sin(2 * np.pi * f * 3.0 * t)
    organ *= organ_gate * (0.55 + 0.45 * cathedral) * swell

    mono = drone + piano * (1.05 - 0.25 * swell) + strings + organ
    # Keep the bed alive: never ride the envelope down to silence mid-reel.
    floor = 0.012
    peak = float(np.max(np.abs(mono))) + 1e-9
    mono = mono / peak * 0.22
    mono = np.where(np.abs(mono) < floor * 0.15, mono + np.sign(mono + 1e-12) * 0.0, mono)
    bed_floor = 0.010 * np.sin(2 * np.pi * 55.0 * t)
    mono = mono + bed_floor

    fade_n = min(n, max(1, int(fade_out_s * sr)))
    fade = np.ones(n, dtype=np.float64)
    fade[-fade_n:] *= 0.5 + 0.5 * np.cos(np.pi * np.arange(fade_n) / fade_n)
    # Leave a hair of drone so the loop is a fade, not a digital-silence hole.
    fade[-fade_n:] = np.maximum(fade[-fade_n:], 0.04 * (1.0 - np.arange(fade_n) / fade_n))
    mono *= fade * _adsr(n, sr, attack=0.35, release=0.05)

    left = mono + 0.010 * np.sin(2 * np.pi * 0.07 * t)
    right = mono + 0.010 * np.sin(2 * np.pi * 0.07 * t + 1.2)
    noise = fft_bandpass(rng.standard_normal((n, 2)), sr, 180.0, 1400.0) * 0.006
    stereo = np.stack([left, right], axis=1) + noise
    peak = float(np.max(np.abs(stereo))) + 1e-9
    return stereo / peak * 0.28


def score_prompt(spec: dict[str, Any] | None = None) -> str:
    music = (spec or {}).get("music") or {}
    custom = music.get("prompt") or music.get("score")
    if custom and "silence" not in str(custom).lower() and "drop" not in str(custom).lower():
        return str(custom)
    return INTERSTELLAR_SCORE_PROMPT


def assert_continuous_score_spec(music: dict[str, Any] | None) -> list[str]:
    """Reject mid-reel silence dips, score splices, and -30 dB drop envelopes."""
    errs: list[str] = []
    music = music or {}
    if music.get("enabled") is False:
        return errs
    if music.get("continuous") is False:
        errs.append("music.continuous must be true: one uncut score slice through the climax")
    if music.get("splices") or music.get("cuts"):
        errs.append("music splices are forbidden: hidden score edits cause a disc-skip cut")
    drop = music.get("silenceDropDb", music.get("dropDb"))
    if drop is not None and float(drop) <= -20.0:
        errs.append("music silence / -30 dB drops are forbidden mid-reel")
    if music.get("silenceOnFlash") or music.get("dropSilence"):
        errs.append("do not mute the score on the flash or Turn; keep one continuous slice")
    blob = " ".join(
        str(music.get(k, "")) for k in ("score", "prompt", "envelope")
    ).lower()
    if "dead silence" in blob or "silence on the flash" in blob or "-30 db" in blob or "-30db" in blob:
        errs.append("score description must not call for a mid-reel silence dip")
    return errs
