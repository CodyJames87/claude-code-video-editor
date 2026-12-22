"""3-act sound design, chest-feel SFX, narrow-to-wide stereo, phone loudness."""
from __future__ import annotations

import json
import os
from typing import Any

import numpy as np

from .audio_io import (
    SR,
    apply_stereo_width,
    db_to_lin,
    load_audio,
    loop_crossfade,
    measure_file,
    normalize_wav,
    pad_or_trim,
    rms,
    save_wav,
)
from .sfx import add_boom, add_whoosh, lub_dub, synth_fire_bed, synth_three_act_score


def _speech_envelope(marks: list[dict], n: int, sr: int) -> tuple[np.ndarray, np.ndarray]:
    hop = int(sr * 0.01)
    n_hops = max(1, n // hop)
    act = np.zeros(n_hops)
    for m in marks:
        a = int(float(m["outStart"]) / 0.01)
        b = int(np.ceil(float(m["outEnd"]) / 0.01)) + 1
        act[max(0, a):min(n_hops, b)] = 1.0
    hold = int(0.14 / 0.01)
    held = act.copy()
    for i in range(1, hold + 1):
        held[i:] = np.maximum(held[i:], act[:-i])
        held[:-i] = np.maximum(held[:-i], act[i:])
    k = max(1, int(0.28 / 0.01))
    ker = np.hanning(k * 2 + 1)
    ker /= ker.sum()
    sm = np.convolve(np.pad(held, (k, k), mode="edge"), ker, "same")[k:-k]

    def up(g: np.ndarray) -> np.ndarray:
        gg = np.repeat(g, hop)
        return gg[:n] if len(gg) >= n else np.pad(gg, (0, n - len(gg)), mode="edge")

    return up(sm), up((held > 0.5).astype(np.float64))


def _width_curve(n: int, sr: int, reveal: float, act1: float = 0.35, act2: float = 1.10, ramp: float = 0.70) -> np.ndarray:
    tt = np.arange(n) / sr
    w = np.full(n, act1, dtype=np.float64)
    m = (tt >= reveal) & (tt < reveal + ramp)
    w[m] = act1 + (act2 - act1) * (0.5 - 0.5 * np.cos(np.pi * (tt[m] - reveal) / ramp))
    w[tt >= reveal + ramp] = act2
    return w


def mix_soundtrack(spec: dict[str, Any], work_dir: str) -> dict[str, Any]:
    marks_path = os.path.join(work_dir, "vo_marks.json")
    with open(marks_path, encoding="utf-8") as f:
        marks_doc = json.load(f)
    vo = load_audio(os.path.join(work_dir, "vo_warm.wav"), SR, 2)
    n = len(vo)
    dur = n / SR
    tt = np.arange(n) / SR

    timeline = spec.get("timeline") or {}
    drop0 = float(timeline.get("dropStart", max(0.4, dur * 0.52)))
    reveal = float(timeline.get("reveal", drop0 + 0.55))
    silence = float(np.clip(reveal - drop0, 0.45, 0.60))
    reveal = drop0 + silence

    music_cfg = spec.get("music") or {}
    music_on = bool(music_cfg.get("enabled", False))
    amb_cfg = spec.get("ambience") or {}

    if music_on:
        src = music_cfg.get("src")
        if src and os.path.exists(src):
            mu = pad_or_trim(load_audio(src, SR, 2), n)
        else:
            print("music.enabled but no src file; synthesizing an original 3-act pad")
            mu = synth_three_act_score(n, SR, reveal_s=reveal)
    else:
        mu = np.zeros((n, 2), dtype=np.float64)

    amb_src = amb_cfg.get("src")
    if amb_src and os.path.exists(amb_src):
        fi = loop_crossfade(load_audio(amb_src, SR, 2), n)
    elif amb_cfg.get("enabled", True):
        fi = synth_fire_bed(n, SR)
    else:
        fi = np.zeros((n, 2), dtype=np.float64)

    sm, speech = _speech_envelope(marks_doc["marks"], n, SR)
    mus_under = float(music_cfg.get("underDb", -9.2))
    mus_swell = float(music_cfg.get("swellDb", -4.6))
    fire_under = float(amb_cfg.get("underDb", -11.0))
    fire_pause = float(amb_cfg.get("pauseDb", -7.0))
    vo_gain_db = float(spec.get("voiceover", {}).get("mixGainDb", 11.2))

    mg = 10 ** ((mus_swell - (mus_swell - mus_under) * sm) / 20.0)
    fg = 10 ** ((fire_pause - (fire_pause - fire_under) * sm) / 20.0)

    speech_mask = speech > 0.5
    vo_s = rms(vo[speech_mask]) + 1e-9 if speech_mask.any() else rms(vo) + 1e-9
    mu_n = mu * (vo_s / (rms(mu[speech_mask]) + 1e-9)) if music_on and speech_mask.any() else mu
    fi_n = fi * (vo_s / (rms(fi[speech_mask]) + 1e-9)) if speech_mask.any() and rms(fi) > 0 else fi

    vg = db_to_lin(vo_gain_db)
    vo_st = vo * vg
    mu_st = mu_n * mg[:, None] * vg
    fi_st = fi_n * fg[:, None] * vg

    # Music envelope: gentle open, dead-silence drop, Act 2 lift, end taper.
    mu_env = np.ones(n)
    open_m = tt < 0.45
    mu_env[open_m] = 0.50 + 0.50 * (0.5 - 0.5 * np.cos(np.pi * tt[open_m] / 0.45))
    end_m = tt > dur - 0.70
    mu_env[end_m] = 0.5 + 0.5 * np.cos(np.pi * (tt[end_m] - (dur - 0.70)) / 0.70)

    sil = np.ones(n)
    d_in = (tt >= drop0 - 0.06) & (tt < drop0)
    sil[d_in] = 0.01 + 0.99 * (0.5 + 0.5 * np.cos(np.pi * (tt[d_in] - (drop0 - 0.06)) / 0.06))
    sil[(tt >= drop0) & (tt < reveal - 0.02)] = 0.01
    d_out = (tt >= reveal - 0.02) & (tt < reveal + 0.04)
    sil[d_out] = 0.01 + 0.99 * (0.5 - 0.5 * np.cos(np.pi * (tt[d_out] - (reveal - 0.02)) / 0.06))
    act2_boost = np.where(tt >= reveal, db_to_lin(0.6), 1.0)
    if music_on:
        mu_st *= (mu_env * sil * act2_boost)[:, None]

    fi_boost = np.ones(n)
    cold = float(timeline.get("coldOpenEnd", min(4.8, dur * 0.22)))
    flash0 = float(timeline.get("flashStart", drop0))
    fi_boost[tt < cold] = db_to_lin(1.2)
    fi_boost[(tt >= flash0 - 0.05) & (tt <= reveal + 0.05)] = db_to_lin(2.0)
    fi_boost[tt > dur - 1.80] = db_to_lin(1.2)
    ed = int(0.020 * SR)
    fi_boost[:ed] *= 0.5 - 0.5 * np.cos(np.pi * np.arange(ed) / ed)
    fi_boost[-ed:] *= 0.5 + 0.5 * np.cos(np.pi * np.arange(ed) / ed)
    fi_st *= fi_boost[:, None]

    w_curve = _width_curve(
        n, SR, reveal,
        act1=float(spec.get("stereo", {}).get("act1", 0.35)),
        act2=float(spec.get("stereo", {}).get("act2", 1.10)),
    )
    mu_st = apply_stereo_width(mu_st, w_curve)
    fi_st = apply_stereo_width(fi_st, np.minimum(w_curve, 1.0))

    sfx = np.zeros((n, 2), dtype=np.float64)
    sfx_cfg = spec.get("sfx") or {}
    if sfx_cfg.get("heartbeat", True):
        hb_at = sfx_cfg.get("heartbeatAt")
        if hb_at is None and marks_doc["marks"]:
            hb_at = float(marks_doc["marks"][0]["outEnd"]) + 0.40
        if hb_at is not None:
            lub_dub(sfx, float(hb_at), SR)
    if sfx_cfg.get("whoosh", True):
        w0 = float(sfx_cfg.get("whooshStart", flash0 - 0.08))
        w1 = float(sfx_cfg.get("whooshEnd", reveal + 0.05))
        add_whoosh(sfx, w0, w1, SR)
    if sfx_cfg.get("boom", True):
        add_boom(sfx, float(sfx_cfg.get("boomAt", reveal)), SR)

    mix = vo_st + mu_st + fi_st + sfx
    peak = float(np.abs(mix).max())
    if peak > 0.98:
        mix *= 0.98 / peak

    save_wav(os.path.join(work_dir, "stem_vo.wav"), vo_st)
    save_wav(os.path.join(work_dir, "stem_music.wav"), mu_st)
    save_wav(os.path.join(work_dir, "stem_ambience.wav"), fi_st)
    save_wav(os.path.join(work_dir, "stem_sfx.wav"), sfx)
    pre = os.path.join(work_dir, "mix_pre.wav")
    save_wav(pre, mix)

    target = float(spec.get("loudness", {}).get("integratedLufs", -14.2))
    target = float(np.clip(target, -14.5, -14.0))
    final_wav = os.path.join(work_dir, "mix_final.wav")
    normalize_wav(pre, final_wav, lufs=target, tp=-1.0)
    loud = measure_file(final_wav)

    music_lufs = None
    if music_on:
        music_lufs = measure_file(os.path.join(work_dir, "stem_music.wav")).get("integrated_lufs")
        # Nudge music stem report after the same mix gain path; measure the ducked bed in isolation.
        if music_lufs is not None and not (-22.5 <= music_lufs <= -20.5):
            # Scale music toward the phone-audible window, then rebuild the final once.
            mid = -21.5
            scale = db_to_lin(mid - music_lufs)
            mu_st *= scale
            save_wav(os.path.join(work_dir, "stem_music.wav"), mu_st)
            mix = vo_st + mu_st + fi_st + sfx
            peak = float(np.abs(mix).max())
            if peak > 0.98:
                mix *= 0.98 / peak
            save_wav(pre, mix)
            normalize_wav(pre, final_wav, lufs=target, tp=-1.0)
            loud = measure_file(final_wav)
            music_lufs = measure_file(os.path.join(work_dir, "stem_music.wav")).get("integrated_lufs")

    report = {
        "duration": round(dur, 3),
        "dropStart": drop0,
        "reveal": reveal,
        "silenceSec": round(silence, 3),
        "musicEnabled": music_on,
        "integrated_lufs": loud.get("integrated_lufs"),
        "true_peak_dbtp": loud.get("true_peak_dbtp"),
        "music_lufs": music_lufs,
        "mixPath": final_wav,
        "widthAct1": 0.35,
        "widthAct2": 1.10,
    }
    with open(os.path.join(work_dir, "mix_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(
        f"mix {dur:.3f}s  LUFS={report['integrated_lufs']}  TP={report['true_peak_dbtp']}  "
        f"music={music_lufs}  silence={silence:.2f}s @ {drop0:.2f}->{reveal:.2f}"
    )
    return report
