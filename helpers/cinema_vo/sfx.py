"""Synthesized cinema micro-SFX: heartbeat, dual-band whoosh, sub-bass boom.

All sounds are generated here (original, royalty-free). Times come from the spec.
"""
from __future__ import annotations

import numpy as np

from .audio_io import SR, fft_bandpass


def heartbeat_thump(
    sr: int = SR,
    f_hi: float = 62.0,
    f_lo: float = 44.0,
    dur: float = 0.22,
    amp: float = 0.14,
) -> np.ndarray:
    n = int(dur * sr)
    t = np.arange(n) / sr
    freq = f_lo + (f_hi - f_lo) * np.exp(-t / 0.045)
    phase = 2 * np.pi * np.cumsum(freq) / sr
    env = np.minimum(1.0, t / 0.015) * np.exp(-t / 0.065)
    return np.sin(phase) * env * amp


def add_heartbeat(canvas: np.ndarray, t0: float, amp: float, f_hi: float, f_lo: float, dur: float, sr: int = SR) -> None:
    sig = heartbeat_thump(sr, f_hi, f_lo, dur, amp)
    i0 = int(round(t0 * sr))
    n = min(len(sig), len(canvas) - i0)
    if n <= 0 or i0 < 0:
        return
    canvas[i0:i0 + n, 0] += sig[:n]
    canvas[i0:i0 + n, 1] += sig[:n]


def lub_dub(canvas: np.ndarray, t_lub: float, sr: int = SR) -> None:
    """Faint chest-feel lub-dub inside a post-hook pause. Never cartoon-loud."""
    add_heartbeat(canvas, t_lub, amp=0.14, f_hi=62.0, f_lo=44.0, dur=0.24, sr=sr)
    add_heartbeat(canvas, t_lub + 0.26, amp=0.10, f_hi=56.0, f_lo=42.0, dur=0.20, sr=sr)


def flame_whoosh(n: int, sr: int = SR, seed: int = 101) -> np.ndarray:
    """Dual-band physical whoosh: 110-420 Hz body + 550-2200 Hz rush."""
    rng = np.random.default_rng(seed)
    noise = rng.standard_normal((n, 2))
    roar = fft_bandpass(noise, sr, 110.0, 420.0)
    rush = fft_bandpass(noise, sr, 550.0, 2200.0)
    roar /= np.abs(roar).max() + 1e-9
    rush /= np.abs(rush).max() + 1e-9
    t = np.arange(n) / sr
    dur = n / sr
    env = (np.sin(np.pi * (t / max(dur, 1e-6))) ** 1.4)[:, None]
    return (roar * 0.11 + rush * 0.07) * env


def sub_boom(dur: float = 1.65, sr: int = SR, amp: float = 0.19) -> np.ndarray:
    n = int(dur * sr)
    t = np.arange(n) / sr
    freq = 44.0 + 22.0 * np.exp(-t / 0.18)
    # Keep the landing in the 44-66 Hz chest band.
    freq = np.clip(freq, 44.0, 66.0)
    phase = 2 * np.pi * np.cumsum(freq) / sr
    env = np.minimum(1.0, t / 0.012) * np.exp(-t / 0.45)
    return (0.85 * np.sin(phase) + 0.15 * np.sin(2 * phase)) * env * amp


def add_whoosh(canvas: np.ndarray, t0: float, t1: float, sr: int = SR) -> None:
    i0 = int(round(t0 * sr))
    i1 = int(round(t1 * sr))
    i0 = max(0, i0)
    i1 = min(len(canvas), max(i0 + 1, i1))
    canvas[i0:i1] += flame_whoosh(i1 - i0, sr)


def add_boom(canvas: np.ndarray, t0: float, sr: int = SR) -> None:
    sig = sub_boom(sr=sr)
    i0 = int(round(t0 * sr))
    n = min(len(sig), len(canvas) - i0)
    if n <= 0 or i0 < 0:
        return
    canvas[i0:i0 + n, 0] += sig[:n]
    canvas[i0:i0 + n, 1] += sig[:n]


def synth_room_ir(sr: int = SR, dur: float = 0.34, seed: int = 19) -> np.ndarray:
    """Warm outdoor/room decay IR, stereo, peak-normalized."""
    n = int(dur * sr)
    t = np.arange(n) / sr
    rng = np.random.default_rng(seed)
    noise = rng.standard_normal((n, 2))
    # Gentle high cut via cumulative smoothing.
    for c in range(2):
        acc = 0.0
        for i in range(n):
            acc = 0.72 * acc + 0.28 * noise[i, c]
            noise[i, c] = acc
    env = np.exp(-t / 0.11)
    ir = noise * env[:, None]
    ir[0] = (1.0, 1.0)
    fade = np.exp(-t / 0.14)
    ir *= fade[:, None]
    peak = np.abs(ir).max() + 1e-9
    return ir / peak


def synth_fire_bed(n: int, sr: int = SR, seed: int = 7) -> np.ndarray:
    """Loopable warm crackle / air bed for texture-led reels."""
    rng = np.random.default_rng(seed)
    noise = rng.standard_normal((n, 2))
    body = fft_bandpass(noise, sr, 80.0, 900.0)
    air = fft_bandpass(noise, sr, 1800.0, 6500.0)
    crackle = np.zeros_like(body)
    hits = rng.integers(0, n, size=max(8, n // (sr // 6)))
    for h in hits:
        w = min(int(0.012 * sr), n - h)
        if w <= 2:
            continue
        env = np.exp(-np.arange(w) / (0.003 * sr))
        crackle[h:h + w] += (rng.standard_normal((w, 2)) * env[:, None]) * 0.35
    bed = body * 0.55 + air * 0.08 + crackle
    bed /= np.abs(bed).max() + 1e-9
    return bed * 0.35


def synth_three_act_score(n: int, sr: int = SR, reveal_s: float = 12.5, seed: int = 3) -> np.ndarray:
    """Original sparse-to-lush pad used when no music file is supplied."""
    rng = np.random.default_rng(seed)
    t = np.arange(n) / sr
    # Act 1: quiet fifths. Act 2: add octave + slow pulse.
    a1 = 0.045 * np.sin(2 * np.pi * 110.0 * t) + 0.030 * np.sin(2 * np.pi * 164.8 * t)
    a2 = (
        0.070 * np.sin(2 * np.pi * 110.0 * t)
        + 0.050 * np.sin(2 * np.pi * 164.8 * t)
        + 0.040 * np.sin(2 * np.pi * 220.0 * t)
        + 0.018 * np.sin(2 * np.pi * 329.6 * t)
    )
    swell = 0.5 - 0.5 * np.cos(np.pi * np.clip((t - reveal_s) / 0.70, 0.0, 1.0))
    mono = a1 * (1.0 - swell) + a2 * swell
    # Tiny stereo offset so width processing has something to open.
    left = mono + 0.008 * np.sin(2 * np.pi * 0.07 * t)
    right = mono + 0.008 * np.sin(2 * np.pi * 0.07 * t + 1.2)
    noise = fft_bandpass(rng.standard_normal((n, 2)), sr, 200.0, 1200.0) * 0.01
    return np.stack([left, right], axis=1) + noise
