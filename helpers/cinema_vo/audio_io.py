"""WAV / ffmpeg audio I/O and small DSP helpers (numpy only)."""
from __future__ import annotations

import os
import subprocess
import sys
import wave

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
HELPERS = os.path.dirname(HERE)
if HELPERS not in sys.path:
    sys.path.insert(0, HELPERS)

import ffutil as fu  # noqa: E402

SR = 48000


def db_to_lin(db: float) -> float:
    return float(10 ** (db / 20.0))


def lin_to_db(x: float) -> float:
    return float(20.0 * np.log10(max(float(x), 1e-12)))


def rms(x: np.ndarray) -> float:
    x = np.asarray(x, dtype=np.float64)
    if x.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(x * x)))


def rms_db(x: np.ndarray) -> float:
    return lin_to_db(rms(x) + 1e-12)


def cosine_fade_in(n: int) -> np.ndarray:
    if n <= 0:
        return np.zeros(0, dtype=np.float64)
    return 0.5 - 0.5 * np.cos(np.pi * np.arange(n) / float(n))


def cosine_fade_out(n: int) -> np.ndarray:
    if n <= 0:
        return np.zeros(0, dtype=np.float64)
    return 0.5 + 0.5 * np.cos(np.pi * np.arange(n) / float(n))


def curved_tail_fade(n: int, power: float = 1.35, exp_k: float = 3.2) -> np.ndarray:
    """Cosine-exponential phrase-tail fade. Smooth down through <= -85 dB."""
    if n <= 0:
        return np.zeros(0, dtype=np.float64)
    u = np.linspace(0.0, 1.0, n)
    cosine = (0.5 + 0.5 * np.cos(np.pi * u)) ** power
    curve = cosine * np.exp(-exp_k * (u ** 1.5))
    curve[-1] = 0.0
    return curve


def fftconvolve(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    n = len(a) + len(b) - 1
    nfft = 1 << (n - 1).bit_length()
    spec = np.fft.rfft(a, nfft) * np.fft.rfft(b, nfft)
    return np.fft.irfft(spec, nfft)[:n]


def fft_bandpass(x: np.ndarray, sr: int, lo: float, hi: float) -> np.ndarray:
    """Zero-phase FFT band-pass. x is (n,) or (n, ch)."""
    x = np.asarray(x, dtype=np.float64)
    squeeze = x.ndim == 1
    if squeeze:
        x = x[:, None]
    n = x.shape[0]
    freqs = np.fft.rfftfreq(n, 1.0 / sr)
    mask = (freqs >= lo) & (freqs <= hi)
    # Soft edges so the brick wall does not ring.
    trans = max(8.0, 0.08 * (hi - lo))
    w = np.zeros_like(freqs)
    w[mask] = 1.0
    rise = (freqs >= lo - trans) & (freqs < lo)
    fall = (freqs > hi) & (freqs <= hi + trans)
    if rise.any():
        w[rise] = 0.5 - 0.5 * np.cos(np.pi * (freqs[rise] - (lo - trans)) / trans)
    if fall.any():
        w[fall] = 0.5 + 0.5 * np.cos(np.pi * (freqs[fall] - hi) / trans)
    out = np.empty_like(x)
    for c in range(x.shape[1]):
        out[:, c] = np.fft.irfft(np.fft.rfft(x[:, c]) * w, n)
    return out[:, 0] if squeeze else out


def load_audio(path: str, sr: int = SR, channels: int = 2) -> np.ndarray:
    """Decode any ffmpeg-readable file to float64 stereo (or mono) at `sr`."""
    ff = fu.find_ffmpeg()
    cmd = [
        ff, "-v", "error", "-i", path,
        "-f", "f32le", "-ac", str(channels), "-ar", str(sr), "-",
    ]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    audio = np.frombuffer(raw, np.float32).astype(np.float64)
    if channels > 1:
        audio = audio.reshape(-1, channels)
    return audio


def save_wav(path: str, audio: np.ndarray, sr: int = SR, sampwidth: int = 3) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    audio = np.asarray(audio, dtype=np.float64)
    if audio.ndim == 1:
        audio = audio[:, None]
    ch = audio.shape[1]
    clipped = np.clip(audio, -1.0, 1.0)
    with wave.open(path, "wb") as w:
        w.setnchannels(ch)
        w.setsampwidth(sampwidth)
        w.setframerate(sr)
        if sampwidth == 2:
            w.writeframes((clipped * 32767.0).astype("<i2").tobytes())
        elif sampwidth == 3:
            x = (clipped * 8388607.0).astype("<i4")
            packed = np.frombuffer(x.tobytes(), np.uint8).reshape(-1, 4)[:, :3]
            w.writeframes(packed.tobytes())
        else:
            raise ValueError("sampwidth must be 2 or 3")


def pad_or_trim(audio: np.ndarray, n: int) -> np.ndarray:
    if audio.ndim == 1:
        audio = np.stack([audio, audio], axis=1)
    if len(audio) == n:
        return audio
    if len(audio) > n:
        return audio[:n]
    pad = np.zeros((n - len(audio), audio.shape[1]), dtype=np.float64)
    return np.concatenate([audio, pad], axis=0)


def loop_crossfade(src: np.ndarray, n: int, fade_s: float = 0.5, sr: int = SR) -> np.ndarray:
    """Seamlessly loop `src` to `n` samples with a cosine crossfade."""
    src = pad_or_trim(src, len(src))
    if len(src) == 0:
        return np.zeros((n, 2), dtype=np.float64)
    x = max(1, int(fade_s * sr))
    x = min(x, max(1, len(src) // 3))
    out = src.copy()
    while len(out) < n:
        a = out[:-x]
        tail = out[-x:] * np.linspace(1, 0, x)[:, None]
        head = src[:x] * np.linspace(0, 1, x)[:, None]
        out = np.concatenate([a, tail + head, src[x:]], axis=0)
    return out[:n]


def apply_stereo_width(stereo: np.ndarray, width_curve: np.ndarray) -> np.ndarray:
    """Mid/Side width: 0.35 intimate, 1.0 natural, 1.10 lush bloom."""
    stereo = np.asarray(stereo, dtype=np.float64)
    width_curve = np.asarray(width_curve, dtype=np.float64)
    if width_curve.ndim == 0:
        width_curve = np.full(len(stereo), float(width_curve))
    mid = 0.5 * (stereo[:, 0] + stereo[:, 1])
    side = 0.5 * (stereo[:, 0] - stereo[:, 1]) * width_curve
    return np.stack([mid + side, mid - side], axis=1)


def measure_file(path: str) -> dict:
    sys.path.insert(0, HELPERS)
    import render as rd  # noqa: WPS433

    return rd.measure_loudness(fu.find_ffmpeg(), path)


def normalize_wav(src: str, dst: str, lufs: float = -14.2, tp: float = -1.0) -> dict:
    sys.path.insert(0, HELPERS)
    import render as rd  # noqa: WPS433

    return rd.normalize_audio(fu.find_ffmpeg(), src, dst, lufs, tp)
