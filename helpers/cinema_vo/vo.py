"""Organic voiceover splicing and the warm, dry cathartic vocal chain."""
from __future__ import annotations

import json
import os
import subprocess
from typing import Any

import numpy as np

from .audio_io import (
    SR,
    cosine_fade_in,
    curved_tail_fade,
    db_to_lin,
    fftconvolve,
    lin_to_db,
    load_audio,
    pad_or_trim,
    rms,
    rms_db,
    save_wav,
)
from .sfx import synth_room_ir

import sys

HELPERS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HELPERS not in sys.path:
    sys.path.insert(0, HELPERS)
import ffutil as fu  # noqa: E402

# Natural, un-robotic cinema vocal chain. No noise gate, no silenceremove,
# no aggressive denoise: phrase endings stay human, gaps keep room tone.
VOCAL_EQ = (
    "highpass=f=68:poles=2,"
    "equalizer=f=140:t=o:w=1.1:g=3.2,"
    "equalizer=f=310:t=o:w=1.0:g=-1.2,"
    "equalizer=f=3200:t=o:w=1.4:g=-1.4,"
    "equalizer=f=6500:t=o:w=2.0:g=-0.6,"
    "deesser=i=0.18:m=0.4:f=0.5,"
    "acompressor=threshold=-24dB:ratio=2.0:attack=18:release=220:makeup=2dB"
)
FORBIDDEN_VOCAL_FILTERS = ("agate", "gate", "silenceremove", "afftdn", "anlmdn")


def vocal_chain_is_natural(chain: str = VOCAL_EQ) -> bool:
    blob = chain.lower()
    return not any(tok in blob for tok in FORBIDDEN_VOCAL_FILTERS)


def rms_win(mono: np.ndarray, t_sec: float, sr: int, win_ms: float = 15.0) -> float:
    c = int(round(t_sec * sr))
    hw = int(win_ms * sr / 2000.0)
    seg = mono[max(0, c - hw):min(len(mono), c + hw)]
    if seg.size == 0:
        return -120.0
    return lin_to_db(np.sqrt(np.mean(seg ** 2)) + 1e-9)


def find_valley(
    mono: np.ndarray,
    t_approx: float,
    sr: int,
    search_ms: float = 120.0,
    step_ms: float = 5.0,
    lookbehind_ms: float = 20.0,
) -> tuple[float, float]:
    """Find the quietest RMS window near a nominal out-point.

    Search starts slightly before `t_approx` and walks forward so trailing
    consonants, sibilants and exhales are kept. Prefers valleys <= -40 dB.
    """
    best_t, best_db = t_approx, 999.0
    quiet_t, quiet_db = None, 999.0
    start = -int(lookbehind_ms)
    end = int(search_ms)
    step = max(1, int(step_ms))
    for off in range(start, end + 1, step):
        t = t_approx + off / 1000.0
        if t < 0:
            continue
        db = rms_win(mono, t, sr, win_ms=12.0)
        if db < best_db:
            best_db, best_t = db, t
        if db <= -40.0 and db < quiet_db:
            quiet_db, quiet_t = db, t
    if quiet_t is not None:
        return round(quiet_t, 3), round(quiet_db, 1)
    return round(best_t, 3), round(best_db, 1)


def extract_room_tone(audio: np.ndarray, sr: int, window: dict | None = None) -> np.ndarray:
    if window and "start" in window and "end" in window:
        a = int(round(float(window["start"]) * sr))
        b = int(round(float(window["end"]) * sr))
        clip = audio[max(0, a):max(a + 1, b)]
        if len(clip) > 8:
            return clip.copy()
    # Quietest 360 ms hop.
    hop = int(0.36 * sr)
    if len(audio) <= hop:
        return audio.copy()
    best_i, best = 0, 1e9
    step = max(1, hop // 3)
    mono = audio.mean(axis=1)
    for i in range(0, len(audio) - hop, step):
        e = float(np.mean(mono[i:i + hop] ** 2))
        if e < best:
            best, best_i = e, i
    return audio[best_i:best_i + hop].copy()


def loop_room(room: np.ndarray, n: int) -> np.ndarray:
    if len(room) == 0:
        return np.zeros((n, 2), dtype=np.float64)
    out = np.zeros((0, room.shape[1]), dtype=np.float64)
    flip = False
    while len(out) < n:
        chunk = room[::-1] if flip else room
        out = np.concatenate([out, chunk], axis=0)
        flip = not flip
    return out[:n]


def apply_phrase_fades(phrase: np.ndarray, fade_ms: float, sr: int) -> np.ndarray:
    p = phrase.copy()
    n = len(p)
    ni = min(int(0.012 * sr), max(1, n // 4))
    p[:ni] *= cosine_fade_in(ni)[:, None]
    fade_ms = float(np.clip(fade_ms, 90.0, 130.0)) if fade_ms >= 80 else float(fade_ms)
    no = min(int((fade_ms / 1000.0) * sr), max(1, n // 2))
    p[-no:] *= curved_tail_fade(no)[:, None]
    return p


def verify_tail(phrase: np.ndarray, sr: int) -> dict[str, float]:
    last_10 = phrase[-max(1, int(0.010 * sr)):]
    last_5 = phrase[-max(2, int(0.005 * sr)):, 0]
    step = float(np.abs(np.diff(last_5)).max()) if len(last_5) > 1 else 0.0
    end_db = rms_db(last_10)
    return {
        "end_10ms_db": round(end_db, 2),
        "max_step": round(step, 6),
        "smooth": bool(end_db <= -85.0 and step < 0.02),
    }


def splice_voiceover(spec: dict[str, Any], out_dir: str) -> dict[str, Any]:
    vo_spec = spec["voiceover"]
    src = vo_spec["src"]
    audio = load_audio(src, SR, 2)
    mono = audio.mean(axis=1)
    sr = SR

    phrases_in = vo_spec["phrases"]
    pieces = []
    print("=== WAVEFORM-VERIFIED SPLICE POINTS ===")
    for ph in phrases_in:
        start = float(ph["start"])
        end_nom = float(ph["end"])
        end_max = float(ph.get("endMax", end_nom + 0.12))
        fade_ms = float(ph.get("fadeMs", 110))
        span = max(10.0, (end_max - end_nom) * 1000.0)
        best_t, best_db = find_valley(mono, end_nom, sr, search_ms=span)
        best_t = min(best_t, end_max)
        label = ph.get("id") or ph.get("text") or "phrase"
        pieces.append({
            "id": label,
            "text": ph.get("text", ""),
            "start": start,
            "end": best_t,
            "fadeMs": fade_ms,
            "valleyDb": best_db,
            "tailSend": bool(ph.get("tailSend", True)),
        })
        flag = "OK" if best_db <= -40.0 else "WARN"
        print(f"  {label:28s} {start:.3f} -> {best_t:.3f}  valley {best_db:6.1f} dB  fade {fade_ms:.0f}ms  {flag}")

    lead = float(vo_spec.get("leadSec", 0.55))
    tail = float(vo_spec.get("tailSec", 2.60))
    gaps = [float(g) for g in vo_spec.get("gaps", [])]
    if len(gaps) < max(0, len(pieces) - 1):
        gaps = gaps + [0.45] * (len(pieces) - 1 - len(gaps))

    total_s = lead + sum(p["end"] - p["start"] for p in pieces) + sum(gaps[: max(0, len(pieces) - 1)]) + tail
    n_tot = int(round(total_s * sr))

    room = extract_room_tone(audio, sr, vo_spec.get("roomTone"))
    # Same-recording room tone, never digital silence, under every cut pause.
    room_gain = float(vo_spec.get("roomGain", 0.85))
    bg_room = loop_room(room, n_tot) * room_gain
    if rms(bg_room) < 1e-5:
        rng = np.random.default_rng(21)
        bg_room = rng.normal(0.0, 0.0018, (n_tot, 2))

    ir_full = synth_room_ir(sr, dur=float(vo_spec.get("roomIrSec", 0.55)))
    ir_tail_s = float(np.clip(vo_spec.get("tailIrSec", 0.34), 0.30, 0.40))
    ir_tail = ir_full[: int(ir_tail_s * sr)].copy()
    ir_tail *= np.exp(-np.arange(len(ir_tail)) / (0.14 * sr))[:, None]

    dry = np.zeros((n_tot, 2), dtype=np.float64)
    tail_send = np.zeros((n_tot, 2), dtype=np.float64)
    marks = []
    t = lead
    print("\n=== TAIL DECAY VERIFICATION ===")
    reports = []
    for i, p in enumerate(pieces):
        clip = audio[int(round(p["start"] * sr)):int(round(p["end"] * sr))].copy()
        if len(clip) < 8:
            raise SystemExit(f"phrase {p['id']} is too short after valley trim")
        clip = apply_phrase_fades(clip, p["fadeMs"], sr)
        idx = int(round(t * sr))
        end_idx = min(n_tot, idx + len(clip))
        dry[idx:end_idx] += clip[: end_idx - idx]

        if p["tailSend"]:
            tw = min(int(0.16 * sr), len(clip))
            tail_slice = clip[-tw:].copy()
            tail_slice *= cosine_fade_in(tw)[:, None]
            for c in range(2):
                conv = fftconvolve(tail_slice[:, c], ir_tail[:, c])
                c_idx = idx + len(clip) - tw
                c_end = min(n_tot, c_idx + len(conv))
                if c_idx < n_tot:
                    tail_send[c_idx:c_end, c] += conv[: c_end - c_idx]

        stats = verify_tail(clip, sr)
        reports.append({"id": p["id"], **stats})
        print(
            f"  {p['id']:28s} @ {t:5.2f}-{t + len(clip) / sr:5.2f}s | "
            f"fade={p['fadeMs']:5.1f}ms | end_10ms={stats['end_10ms_db']:6.1f} dB | "
            f"max_step={stats['max_step']:.5f} | {'PASS' if stats['smooth'] else 'CHECK'}"
        )
        marks.append({
            "id": p["id"],
            "text": p["text"],
            "outStart": round(t, 3),
            "outEnd": round(t + len(clip) / sr, 3),
            "srcStart": p["start"],
            "srcEnd": p["end"],
            "fadeMs": p["fadeMs"],
            "valleyDb": p["valleyDb"],
            **stats,
        })
        t += len(clip) / sr
        if i < len(pieces) - 1:
            t += gaps[i]

    speech_end = t
    s_sl = slice(int(lead * sr), int(min(speech_end, n_tot / sr) * sr))
    r_dry = rms(dry[s_sl]) + 1e-12
    r_ts = rms(tail_send[s_sl]) + 1e-12
    tail_db = float(vo_spec.get("tailSendDb", -15.5))
    tail_scaled = tail_send * ((r_dry / r_ts) * db_to_lin(tail_db))

    dry_full = dry + tail_scaled + bg_room
    ed = int(0.40 * sr)
    dry_full[-ed:] *= (0.5 + 0.5 * np.cos(np.pi * np.arange(ed) / ed))[:, None]

    os.makedirs(out_dir, exist_ok=True)
    dry_path = os.path.join(out_dir, "vo_dry.wav")
    save_wav(dry_path, dry_full, sr, sampwidth=2)

    eq_path = os.path.join(out_dir, "vo_eq.wav")
    ff = fu.find_ffmpeg()
    subprocess.run(
        [ff, "-v", "error", "-y", "-i", dry_path, "-af", VOCAL_EQ, "-c:a", "pcm_s24le", eq_path],
        check=True,
    )

    eq_a = load_audio(eq_path, sr, 2)
    eq_a = pad_or_trim(eq_a, n_tot)
    wet = np.zeros_like(eq_a)
    for c in range(2):
        wet[:, c] = fftconvolve(eq_a[:, c], ir_full[:, c])[:n_tot]
    r_e = rms(eq_a[s_sl]) + 1e-12
    r_w = rms(wet[s_sl]) + 1e-12
    room_db = float(vo_spec.get("intimateRoomDb", -21.0))
    warm = eq_a + wet * ((r_e / r_w) * db_to_lin(room_db))
    warm_path = os.path.join(out_dir, "vo_warm.wav")
    save_wav(warm_path, warm, sr, sampwidth=3)

    marks_path = os.path.join(out_dir, "vo_marks.json")
    payload = {
        "marks": marks,
        "speech_end": round(speech_end, 3),
        "total": round(n_tot / sr, 3),
        "leadSec": lead,
        "tailSec": tail,
        "gaps": gaps[: max(0, len(pieces) - 1)],
        "tailReports": reports,
        "warmPath": warm_path,
        "roomTone": True,
        "vocalPreset": "natural",
        "noiseGate": False,
    }
    with open(marks_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    print(f"\nspeech_end={speech_end:.3f}s, total={n_tot / sr:.3f}s ({int(round(n_tot / sr * spec.get('fps', 30)))} frames)")
    print(f"wrote {warm_path}")
    return payload
