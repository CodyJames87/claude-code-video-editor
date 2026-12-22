"""Synthetic media + spec for smoke tests and a first-run demo. No personal footage."""
from __future__ import annotations

import json
import os
import subprocess
import wave

import numpy as np

from .audio_io import SR, save_wav

import sys

HELPERS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(HELPERS)
if HELPERS not in sys.path:
    sys.path.insert(0, HELPERS)
import ffutil as fu  # noqa: E402


def _write_video(path: str, frames: list[np.ndarray], fps: int = 30) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    h, w = frames[0].shape[:2]
    ff = fu.find_ffmpeg()
    proc = subprocess.Popen(
        [
            ff, "-v", "error", "-y",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", path,
        ],
        stdin=subprocess.PIPE,
    )
    assert proc.stdin is not None
    for fr in frames:
        proc.stdin.write(np.clip(fr, 0, 255).astype(np.uint8).tobytes())
    proc.stdin.close()
    proc.wait()
    if proc.returncode != 0:
        raise RuntimeError(f"failed to write {path}")


def _flame_frame(t: float, w: int, h: int, rng: np.random.Generator) -> np.ndarray:
    yy, xx = np.mgrid[0:h, 0:w]
    nx = xx / w
    ny = yy / h
    # Keep the smoke plate bright enough that the texture loop does not dip
    # backward toward the darker hero plate.
    flicker = 0.82 + 0.18 * np.sin(2 * np.pi * (1.7 * t + 0.15 * np.sin(8 * t)))
    heat = np.clip(1.15 - ny * 0.85 + 0.18 * np.sin(6 * nx + t * 3.0), 0, 1)
    r = np.clip(40 + 215 * heat * flicker, 0, 255)
    g = np.clip(10 + 110 * heat * flicker * (0.4 + 0.6 * (1 - ny)), 0, 255)
    b = np.clip(4 + 28 * heat, 0, 255)
    noise = rng.normal(0, 6, (h, w))
    return np.stack([r + noise, g + noise * 0.4, b], axis=-1)


def _subject_frame(t: float, w: int, h: int) -> np.ndarray:
    img = np.zeros((h, w, 3), dtype=np.float32)
    img[..., 0] = 18 + 10 * np.sin(t)
    img[..., 1] = 12
    img[..., 2] = 10
    # Warm fire pool at the bottom.
    yy = np.linspace(0, 1, h)[:, None]
    img[..., 0] += 90 * np.clip(yy - 0.55, 0, 1) * 2
    img[..., 1] += 40 * np.clip(yy - 0.55, 0, 1) * 2
    # Soft "person" shapes, center-right, whole head in frame.
    try:
        import cv2
        canvas = img.astype(np.uint8)
        cx, cy = int(0.54 * w), int(0.46 * h)
        cv2.ellipse(canvas, (cx, cy + 80), (150, 260), 0, 0, 360, (46, 42, 48), -1)
        cv2.ellipse(canvas, (cx, cy - 150), (78, 92), 0, 0, 360, (92, 74, 64), -1)
        return canvas.astype(np.float32)
    except Exception:
        return img


def _tone_phrase(dur: float, f0: float, sr: int = SR) -> np.ndarray:
    n = int(dur * sr)
    t = np.arange(n) / sr
    env = np.minimum(1.0, t / 0.03) * np.minimum(1.0, (dur - t) / 0.05)
    sig = 0.18 * np.sin(2 * np.pi * f0 * t) * env
    sig += 0.04 * np.sin(2 * np.pi * f0 * 2 * t) * env
    return np.stack([sig, sig], axis=1)


def make_voiceover(path: str, phrases: list[tuple[float, float, float]]) -> None:
    """phrases: list of (start, end, freq) on a source timeline with silence valleys."""
    total = max(p[1] for p in phrases) + 0.45
    n = int(total * SR)
    audio = np.zeros((n, 2), dtype=np.float64)
    rng = np.random.default_rng(4)
    audio += rng.normal(0, 0.0015, audio.shape)  # room tone
    for start, end, freq in phrases:
        clip = _tone_phrase(end - start, freq)
        i0 = int(start * SR)
        audio[i0:i0 + len(clip)] += clip[: max(0, n - i0)]
    save_wav(path, audio, SR, sampwidth=2)


def build_sample(out_dir: str, *, smoke: bool = True) -> str:
    os.makedirs(out_dir, exist_ok=True)
    media = os.path.join(out_dir, "media")
    os.makedirs(media, exist_ok=True)
    w, h, fps = (540, 960, 30) if smoke else (1080, 1920, 30)
    rng = np.random.default_rng(11)

    tex_n = 90 if smoke else 150
    sub_n = 120 if smoke else 180
    flash_n = 12
    texture = [_flame_frame(i / fps, w, h, rng) for i in range(tex_n)]
    subject = [_subject_frame(i / fps, w, h) for i in range(sub_n)]
    flash = [_flame_frame(2.0 + i / fps, w, h, rng) for i in range(flash_n)]
    _write_video(os.path.join(media, "texture.mp4"), texture, fps)
    _write_video(os.path.join(media, "subject.mp4"), subject, fps)
    _write_video(os.path.join(media, "flash.mp4"), flash, fps)

    # Source VO with clear valleys between phrases.
    src_phrases = [
        (0.20, 1.05, 196.0),
        (1.40, 2.35, 220.0),
        (2.80, 3.55, 174.0),
        (4.10, 5.05, 246.0),
    ]
    vo_path = os.path.join(media, "vo.wav")
    make_voiceover(vo_path, src_phrases)

    if smoke:
        shots = [
            {"id": "cold", "kind": "texture", "src": os.path.join(media, "texture.mp4"),
             "start": 0.0, "end": 1.80, "dissolve": {"toShot": "seated", "start": 1.40}},
            {"id": "seated", "kind": "subject", "src": os.path.join(media, "subject.mp4"),
             "start": 1.80, "end": 3.20, "srcStart": 0.0, "matte": True, "motion": "walk-in-sit"},
            {"id": "flash", "kind": "flash", "src": os.path.join(media, "flash.mp4"),
             "start": 3.20, "end": 3.55, "srcStart": 0.0, "crop": "tight"},
            {"id": "hero", "kind": "hero", "src": os.path.join(media, "subject.mp4"),
             "start": 3.55, "end": 6.40, "srcStart": 0.4, "matte": True},
            {"id": "lipsync", "kind": "lipsync", "src": os.path.join(media, "subject.mp4"),
             "start": 3.66, "end": 5.84, "srcStart": 0.50, "matte": True},
        ]
        timeline = {
            "letterboxPx": 92,
            "coldOpenEnd": 1.80,
            "dropStart": 3.10,
            "flashStart": 3.20,
            "reveal": 3.55,
            "letterboxOpenEnd": 3.95,
            "heroStart": 4.16,
            "gazeHoldStart": 5.04,
            "loopStart": 5.84,
            "letterboxReturnSec": 0.45,
        }
        cards = [
            {"id": "attr", "role": "attribution", "style": "serif-sc",
             "lines": [{"text": "A FOUNDER SAID...", "color": "warm"}],
             "start": 0.20, "end": 1.10, "cx": w / 2, "cy": 220, "size": 28, "tracking": 4, "maxw": 420},
            {"id": "hook", "style": "serif-italic",
             "lines": [{"text": "if the work stops", "color": "warm"}, {"text": "tomorrow...", "color": "ember"}],
             "start": 1.15, "end": 2.20, "cx": w / 2, "cy": 310, "size": 40, "tracking": 1, "maxw": 440, "lhMult": 1.12},
            {"id": "setup", "style": "serif-bold-italic",
             "lines": [{"text": "take a day.", "color": "warm"}],
             "start": 2.30, "end": 3.05, "cx": w * 0.72, "cy": 230, "size": 36, "tracking": 1, "maxw": 240},
            {"id": "spine", "style": "display",
             "lines": [{"text": "START", "color": "white"}, {"text": "OVER.", "color": "accent"}],
             "start": 3.60, "end": 4.55, "cx": w * 0.72, "cy": 230, "size": 58, "tracking": 2, "maxw": 240},
        ]
        hero = {
            "sub": {"text": "WE COULD", "cx": w * 0.50, "cy": 118, "size": 26, "maxw": 280, "tracking": 3},
            "title": {
                "lines": ["DO IT", "AGAIN."], "cx": w * 0.50, "cy": 168, "size": 52, "maxw": 320,
                "fireGlow": True, "placement": "behind-head",
            },
        }
        gaps = [0.55, 0.40, 0.50]
        lead, tail = 0.35, 1.10
        width, height = w, h
    else:
        raise ValueError("full-size sample uses the same generator with smoke=False later if needed")

    spec = {
        "name": "sample-cinema-vo",
        "profile": "cinema-voiceover-broll",
        "smoke": True,
        "width": width,
        "height": height,
        "fps": 30,
        "storyboard": {
            "approved": True,
            "hook": "if the work stops tomorrow",
            "quotesSomeone": True,
            "attribution": "A FOUNDER SAID...",
            "truth": "Starting over is a skill you can repeat.",
            "acts": {
                "act1": "Vulnerable setup over slow texture, then kinetic B-roll. Editorial serif.",
                "cut": "Tight macro texture flash. Score continues unbroken through the Turn.",
                "act2": "Conviction. Kinetic B-roll, then a 0.50 s dissolve into 1:1 lip-sync of the climax line. Behind-head hero title.",
            },
            "pauses": [
                {"after": "hook", "seconds": 0.55, "why": "heartbeat breath"},
                {"after": "setup", "seconds": 0.40, "why": "land the turn"},
            ],
            "music": "One continuous cinema score through the climax; 1.0 s fade at the loop.",
            "broll": "Kinetic subject motion; tight macros; zero bystander limbs.",
        },
        "voiceover": {
            "src": vo_path,
            "leadSec": lead,
            "tailSec": tail,
            "phrases": [
                {"id": "attr", "text": "a founder said this", "start": 0.20, "end": 1.00, "endMax": 1.12, "fadeMs": 110},
                {"id": "hook", "text": "if the work stops tomorrow", "start": 1.40, "end": 2.28, "endMax": 2.40, "fadeMs": 120},
                {"id": "setup", "text": "take a day and start over", "start": 2.80, "end": 3.48, "endMax": 3.62, "fadeMs": 110},
                {"id": "land", "text": "we could do it again", "start": 4.10, "end": 4.98, "endMax": 5.12, "fadeMs": 110},
            ],
            "gaps": gaps,
            "roomTone": {"start": 1.12, "end": 1.32},
        },
        "music": {
            "enabled": True, "src": None, "continuous": True,
            "preset": "interstellar-cinema", "fadeOutS": 1.0,
            "score": "continuous piano-drone swell to climax",
        },
        "ambience": {"enabled": True, "src": None, "kind": "fire"},
        "sfx": {"heartbeat": True, "whoosh": True, "boom": True, "heartbeatAt": 1.85},
        "timeline": timeline,
        "shots": shots,
        "cards": cards,
        "hero": hero,
        "lipsync_reveal": {
            "enabled": True,
            "standard": "v6",
            "src": os.path.join(media, "subject.mp4"),
            "rawClipStart": 0.0,
            "rawClipEnd": 4.0,
            "sourceSpeechStart": 1.00,
            "climaxVoStart": 4.16,
            "climaxVoEnd": 5.04,
            "dissolveDurS": 0.50,
            "postHoldS": 0.80,
            "sourceStart": 0.50,
            "sourceEnd": 2.68,
            "continuous": True,
            "cuts": [],
            "matchLook": True,
            "matchVocalChain": True,
            "heroPlacement": "behind-head",
            "fireGlow": True,
            "trimFiller": ["you know"],
            "slowMoHold": 0.75,
            "matte": {"backend": "synthetic", "stride": 1},
        },
        "matte": {"backend": "synthetic", "stride": 3},
        "look": {
            "bokeh": True, "bokehSigma": 6.5, "keepForeground": True,
            "halation": True, "halationStrength": 0.26,
            "embers": True, "handheld": True, "emberCount": 16, "hookVignette": True,
        },
        "loudness": {"integratedLufs": -14.2},
        "output": {"dir": out_dir},
    }
    spec_path = os.path.join(out_dir, "sample.spec.json")
    with open(spec_path, "w", encoding="utf-8") as f:
        json.dump(spec, f, indent=2)
    return spec_path
