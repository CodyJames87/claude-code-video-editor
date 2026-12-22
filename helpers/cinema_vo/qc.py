"""Cinema VO B-roll QC: timeline sheet, 8-frame strip, matte crop, dissolve, audio."""
from __future__ import annotations

import json
import os
import subprocess
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .audio_io import SR, lin_to_db, load_audio, measure_file, rms
from .presets import (
    DIGITAL_SILENCE_DB,
    FINAL_LUFS_MAX,
    FINAL_LUFS_MIN,
    MUSIC_LUFS_MAX,
    MUSIC_LUFS_MIN,
    ROOM_TONE_FLOOR_DB,
    TIMELINE_QC_STEP_S,
    TRUE_PEAK_MAX,
)
from .text import SAFE

import sys

HELPERS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HELPERS not in sys.path:
    sys.path.insert(0, HELPERS)
import ffutil as fu  # noqa: E402


def _probe_duration(video: str) -> float:
    probe = fu.find_ffprobe()
    if probe:
        p = subprocess.run(
            [probe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", video],
            capture_output=True, text=True,
        )
        try:
            return float(p.stdout.strip())
        except ValueError:
            pass
    return 0.0


def _grab_frame(video: str, t: float, dest: str) -> None:
    ff = fu.find_ffmpeg()
    r = subprocess.run(
        [ff, "-v", "error", "-y", "-ss", f"{max(0.0, t):.3f}", "-i", video, "-frames:v", "1", dest],
        capture_output=True, text=True,
    )
    if r.returncode != 0 or not os.path.exists(dest):
        subprocess.run(
            [ff, "-v", "error", "-y", "-i", video, "-frames:v", "1", dest],
            check=True,
        )


def _label_font(size: int = 14):
    try:
        return ImageFont.truetype(
            os.path.join(os.path.dirname(HELPERS), "public", "fonts", "DMSans-Variable.ttf"), size,
        )
    except Exception:
        return ImageFont.load_default()


def make_strip(video: str, times: list[float], out_path: str, labels: list[str] | None = None) -> str:
    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
    tmp = os.path.join(os.path.dirname(out_path), "_qc_frames")
    os.makedirs(tmp, exist_ok=True)
    tiles = []
    tw, th = 216, 384
    for i, t in enumerate(times):
        fp = os.path.join(tmp, f"f{i:02d}.jpg")
        _grab_frame(video, t, fp)
        im = Image.open(fp).convert("RGB").resize((tw, th), Image.Resampling.LANCZOS)
        tiles.append(im)
    strip = Image.new("RGB", (tw * max(1, len(tiles)), th + 28), (8, 8, 8))
    draw = ImageDraw.Draw(strip)
    font = _label_font(14)
    for i, im in enumerate(tiles):
        strip.paste(im, (i * tw, 0))
        label = (labels[i] if labels and i < len(labels) else f"{times[i]:.2f}s")
        draw.text((i * tw + 8, th + 6), label, fill=(230, 230, 230), font=font)
    strip.save(out_path, quality=90)
    return out_path


def timeline_qc_times(duration: float, step: float = TIMELINE_QC_STEP_S) -> list[float]:
    """1-second-interval timestamps from 0 s through the last frame."""
    duration = max(0.05, float(duration))
    times = [0.0]
    t = float(step)
    while t < duration - 0.04:
        times.append(round(t, 3))
        t += float(step)
    end_t = max(0.0, duration - 0.04)
    if end_t - times[-1] > 0.08:
        times.append(round(end_t, 3))
    return times


def make_timeline_sheet(video: str, duration: float, out_path: str) -> tuple[str, list[float]]:
    times = timeline_qc_times(duration)
    labels = [f"{t:.0f}s" if abs(t - round(t)) < 1e-6 else f"{t:.2f}s" for t in times]
    make_strip(video, times, out_path, labels)
    return out_path, times


def dissolve_strip_times(duration: float, spec: dict[str, Any], n: int = 8) -> list[float]:
    """Even samples across the ending loop dissolve, first to last."""
    tl = spec.get("timeline") or {}
    loop_start = float(tl.get("loopStart", max(0.0, duration - 1.80)))
    start = min(max(0.0, loop_start), max(0.0, duration - 0.08))
    end = max(start + 0.04, duration - 0.04)
    if n <= 1:
        return [end]
    return [start + (end - start) * i / (n - 1) for i in range(n)]


def _dissolve_picture(fr: np.ndarray, bar_frac: float = 0.12) -> np.ndarray:
    """Ignore returning cinema bars so letterbox is not scored as a jump-back."""
    h = fr.shape[0]
    bar = max(1, int(round(h * bar_frac)))
    if h <= bar * 2 + 4:
        return fr
    return fr[bar:h - bar]


def monotonic_dissolve_check(frames: list[np.ndarray], *, slack: float = 2.4) -> dict[str, Any]:
    """Ending dissolve must walk toward the last frame with zero jump-backs."""
    if len(frames) < 3:
        return {"ok": False, "reason": "need at least 3 dissolve frames", "jump_backs": 0}
    frames = [_dissolve_picture(np.asarray(fr)) for fr in frames]
    last = frames[-1].astype(np.float32)
    first = frames[0].astype(np.float32)
    deltas = [float(np.mean(np.abs(fr.astype(np.float32) - last))) for fr in frames]
    toward_start = [float(np.mean(np.abs(fr.astype(np.float32) - first))) for fr in frames]
    progress = [
        toward_start[i] / (toward_start[i] + deltas[i] + 1e-9) for i in range(len(frames))
    ]
    jump_backs = 0
    worsens = []
    for i in range(1, len(progress)):
        # Jump-back: dissolve progress reverses toward the opening picture.
        if progress[i] + 0.08 < progress[i - 1] and deltas[i] > deltas[i - 1] + slack:
            jump_backs += 1
            worsens.append(i)
    return {
        "ok": jump_backs == 0,
        "jump_backs": jump_backs,
        "deltas": [round(d, 3) for d in deltas],
        "towardStart": [round(d, 3) for d in toward_start],
        "progress": [round(p, 3) for p in progress],
        "worsen_at": worsens,
    }


def audio_continuity_check(
    audio: np.ndarray,
    sr: int = SR,
    *,
    win_s: float = 0.05,
    floor_db: float = DIGITAL_SILENCE_DB,
    ignore_head_s: float = 0.03,
    ignore_tail_s: float = 0.04,
) -> dict[str, Any]:
    """Fail on digital-silence drop-outs across the interior of the mix."""
    x = np.asarray(audio, dtype=np.float64)
    if x.ndim == 2:
        x = x.mean(axis=1)
    n = len(x)
    hop = max(1, int(win_s * sr))
    i0 = int(ignore_head_s * sr)
    i1 = max(i0 + hop, n - int(ignore_tail_s * sr))
    holes = []
    min_db = 0.0
    first = True
    for i in range(i0, max(i0 + 1, i1 - hop), hop):
        db = lin_to_db(rms(x[i:i + hop]) + 1e-12)
        if first or db < min_db:
            min_db = db
            first = False
        if db <= floor_db:
            holes.append(round(i / sr, 3))
    return {
        "ok": len(holes) == 0,
        "holes": holes[:12],
        "min_window_db": round(min_db, 2),
        "floor_db": floor_db,
    }


def room_tone_gap_check(vo: np.ndarray, marks: list[dict], sr: int = SR) -> dict[str, Any]:
    """Cut pauses must carry same-recording room tone, never digital silence."""
    x = np.asarray(vo, dtype=np.float64)
    if x.ndim == 2:
        mono = x.mean(axis=1)
    else:
        mono = x
    gaps = []
    silent = []
    for a, b in zip(marks, marks[1:]):
        t0 = float(a["outEnd"]) + 0.02
        t1 = float(b["outStart"]) - 0.02
        if t1 - t0 < 0.08:
            continue
        sl = mono[int(t0 * sr):int(t1 * sr)]
        db = lin_to_db(rms(sl) + 1e-12)
        gaps.append({"start": round(t0, 3), "end": round(t1, 3), "db": round(db, 2)})
        if db <= DIGITAL_SILENCE_DB or db < ROOM_TONE_FLOOR_DB - 18.0:
            silent.append(gaps[-1])
    return {"ok": len(silent) == 0, "gaps": gaps, "silent": silent}


def ambient_speech_check(audio: np.ndarray, sr: int = SR) -> dict[str, Any]:
    """Voice-free ambient bed. Whisper when present, else a speech-band heuristic.

    Procedural fire crackle should read as 0-speech. A bed with spoken words fails.
    """
    x = np.asarray(audio, dtype=np.float64)
    if x.ndim == 2:
        mono = x.mean(axis=1)
    else:
        mono = x
    whisper = _whisper_zero_speech(mono, sr)
    if whisper is not None:
        return whisper
    # Heuristic: speech has strong 300-3400 Hz energy plus syllabic AM.
    n = len(mono)
    if n < sr // 4:
        return {"ok": True, "method": "heuristic", "speech": False, "reason": "too short"}
    spec = np.abs(np.fft.rfft(mono * np.hanning(n)))
    freqs = np.fft.rfftfreq(n, 1.0 / sr)
    speech_e = float(spec[(freqs >= 300) & (freqs <= 3400)].sum()) + 1e-9
    air_e = float(spec[(freqs >= 5000) & (freqs <= 8000)].sum()) + 1e-9
    hop = int(0.02 * sr)
    env = np.array([rms(mono[i:i + hop]) for i in range(0, n - hop, hop)])
    if env.size < 8:
        am = 0.0
    else:
        am = float(np.std(env) / (np.mean(env) + 1e-9))
    speech_like = speech_e > air_e * 8.0 and am > 0.55 and float(np.max(np.abs(mono))) > 0.04
    return {
        "ok": not speech_like,
        "method": "heuristic",
        "speech": bool(speech_like),
        "mod_index": round(am, 3),
        "speech_air_ratio": round(speech_e / air_e, 3),
    }


def _whisper_zero_speech(mono: np.ndarray, sr: int) -> dict[str, Any] | None:
    root = os.path.dirname(HELPERS)
    script = os.path.join(root, "scripts", "transcribe.mjs")
    whisper_dir = os.path.join(root, "whisper.cpp")
    if not os.path.exists(script) or not os.path.isdir(whisper_dir):
        return None
    import tempfile
    import wave

    td = tempfile.mkdtemp()
    wav = os.path.join(td, "ambience.wav")
    clipped = np.clip(mono, -1.0, 1.0)
    with wave.open(wav, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((clipped * 32767.0).astype("<i2").tobytes())
    try:
        r = subprocess.run(
            ["node", script, wav],
            capture_output=True, text=True, timeout=120,
        )
    except Exception:
        return None
    text = (r.stdout or "") + (r.stderr or "")
    # whisper.cpp / transcribe.mjs writes a captions json next to the wav when it can.
    words = []
    cap = wav.replace(".wav", ".captions.json")
    if os.path.exists(cap):
        try:
            with open(cap, encoding="utf-8") as f:
                doc = json.load(f)
            words = [str(w.get("word") or w.get("text") or "").strip() for w in (doc.get("words") or doc if isinstance(doc, list) else [])]
            words = [w for w in words if w]
        except Exception:
            words = []
    spoken = " ".join(words).strip()
    return {
        "ok": spoken == "",
        "method": "whisper",
        "speech": bool(spoken),
        "transcript": spoken[:200],
        "code": r.returncode,
        "tail": text[-240:],
    }


def default_times(duration: float, spec: dict[str, Any]) -> list[float]:
    tl = spec.get("timeline") or {}
    picks = [
        0.05,
        float(tl.get("coldOpenEnd", min(4.2, duration * 0.2))),
        float(tl.get("coldOpenEnd", 5.0)) + 0.4,
        float(tl.get("flashStart", duration * 0.53)),
        float(tl.get("reveal", duration * 0.55)) + 0.15,
        float(tl.get("heroStart", duration * 0.82)) + 0.4,
        max(0.1, duration - 1.2),
        max(0.05, duration - 0.05),
    ]
    return [min(duration - 0.04, max(0.0, t)) for t in picks]


def run_qc(spec: dict[str, Any], work_dir: str, video: str, transcribe: bool = False) -> dict[str, Any]:
    from .lipsync import (
        head_matte_crop_check,
        hero_title_placement,
        lipsync_enabled,
        lipsync_qc_labels,
        lipsync_qc_times,
        lock_from_spec,
    )
    from .matte import matte_frame
    from .mix import export_voice_ambient_variant

    with open(os.path.join(work_dir, "vo_marks.json"), encoding="utf-8") as f:
        marks = json.load(f)
    duration = float(marks["total"])
    probed = _probe_duration(video)
    if probed > 0.2:
        duration = min(duration, probed)
    use_v6 = lipsync_enabled(spec)
    times = lipsync_qc_times(duration, spec) if use_v6 else default_times(duration, spec)
    strip = os.path.join(work_dir, "qc_strip.jpg")
    labels = lipsync_qc_labels() if use_v6 else [
        "F1 texture",
        "cold open",
        "subject in",
        "flash cut",
        "Act 2 open",
        "hero title",
        "gaze hold",
        "loop / F1",
    ]
    make_strip(video, times, strip, labels)

    timeline_path = os.path.join(work_dir, "qc_timeline.jpg")
    _, timeline_times = make_timeline_sheet(video, duration, timeline_path)

    dissolve_times = dissolve_strip_times(duration, spec)
    dissolve_path = os.path.join(work_dir, "qc_dissolve_strip.jpg")
    make_strip(video, dissolve_times, dissolve_path, [f"{t:.2f}s" for t in dissolve_times])
    dissolve_frames = []
    tmp = os.path.join(work_dir, "_qc_dissolve")
    os.makedirs(tmp, exist_ok=True)
    for i, t in enumerate(dissolve_times):
        fp = os.path.join(tmp, f"d{i:02d}.jpg")
        _grab_frame(video, t, fp)
        dissolve_frames.append(np.asarray(Image.open(fp).convert("RGB")))
    dissolve_rep = monotonic_dissolve_check(dissolve_frames)

    loud = measure_file(video)
    lufs = loud.get("integrated_lufs")
    tp = loud.get("true_peak_dbtp")
    loud_ok = lufs is not None and -15.0 <= lufs <= -13.0 and tp is not None and tp <= TRUE_PEAK_MAX
    format_lufs_ok = lufs is not None and FINAL_LUFS_MIN <= lufs <= FINAL_LUFS_MAX

    tails = marks.get("tailReports") or []
    tails_ok = all(t.get("smooth") for t in tails) if tails else False
    valleys_ok = all(float(m.get("valleyDb", 0)) <= -40.0 for m in marks.get("marks") or [])

    text_meta_path = os.path.join(work_dir, "text", "cards.json")
    safe_ok = True
    unsafe = []
    cards_meta = {}
    if os.path.exists(text_meta_path):
        with open(text_meta_path, encoding="utf-8") as f:
            cards_meta = json.load(f)
        for cid, info in cards_meta.items():
            if not info.get("safe", True):
                safe_ok = False
                unsafe.append(cid)

    stt = None
    if transcribe:
        stt = _try_transcribe(video)

    mix_rep = {}
    mp = os.path.join(work_dir, "mix_report.json")
    if os.path.exists(mp):
        with open(mp, encoding="utf-8") as f:
            mix_rep = json.load(f)

    mix_wav = os.path.join(work_dir, "mix_final.wav")
    continuity = {"ok": True, "reason": "mix_final.wav missing"}
    if os.path.exists(mix_wav):
        continuity = audio_continuity_check(load_audio(mix_wav, SR, 2), SR)
    vo_wav = os.path.join(work_dir, "vo_warm.wav")
    room_rep = {"ok": True}
    if os.path.exists(vo_wav):
        room_rep = room_tone_gap_check(load_audio(vo_wav, SR, 2), marks.get("marks") or [], SR)

    amb_wav = os.path.join(work_dir, "stem_ambience.wav")
    amb_rep = {"ok": True, "method": "skip"}
    if os.path.exists(amb_wav):
        amb_rep = ambient_speech_check(load_audio(amb_wav, SR, 2), SR)

    music_lufs = mix_rep.get("music_lufs")
    music_on = bool((spec.get("music") or {}).get("enabled"))
    music_lufs_ok = True
    if music_on and music_lufs is not None:
        music_lufs_ok = MUSIC_LUFS_MIN <= float(music_lufs) <= MUSIC_LUFS_MAX
    score_continuous_ok = (not music_on) or bool(mix_rep.get("scoreContinuous", True))
    if mix_rep.get("silenceSec", 0) not in (0, 0.0, None) and music_on:
        score_continuous_ok = False

    va_path = None
    va_wav = mix_rep.get("voiceAmbientPath") or os.path.join(work_dir, "mix_voice_ambient.wav")
    if os.path.exists(video) and os.path.exists(va_wav):
        va_path = os.path.join(work_dir, f"{spec.get('name', 'cinema')}-voice-ambient.mp4")
        try:
            export_voice_ambient_variant(video, va_wav, va_path)
        except Exception as exc:
            va_path = None
            mix_rep["voiceAmbientError"] = str(exc)

    lock = lock_from_spec(spec) if use_v6 else None
    lock_ok = True if not use_v6 else bool(lock and lock.zero_drift)
    matte_report: dict[str, Any] | None = None
    matte_ok = True
    place_report: dict[str, Any] | None = None
    place_ok = True
    crop_path = os.path.join(work_dir, "head_matte_crop.jpg")
    if use_v6 and lock is not None:
        title_t = times[5] if len(times) > 5 else lock.climax_vo_start_s
        frame_path = os.path.join(work_dir, "_qc_head_frame.jpg")
        _grab_frame(video, title_t, frame_path)
        frame = np.asarray(Image.open(frame_path).convert("RGB"))
        backend = ((spec.get("lipsync_reveal") or {}).get("matte") or {}).get("backend")
        if not backend:
            backend = (spec.get("matte") or {}).get("backend", "auto")
        mask = matte_frame(frame, backend)
        if spec.get("smoke") or str(backend).lower() == "synthetic":
            mask = np.where(mask >= 128, 255, 0).astype(np.uint8)
        title_rgba = None
        title_bbox = None
        title_png = os.path.join(work_dir, "text", "text_hero_title.png")
        if os.path.exists(title_png):
            title_rgba = np.asarray(Image.open(title_png).convert("RGBA"))
        title_bbox = (cards_meta.get("hero_title") or {}).get("bbox")
        matte_report = head_matte_crop_check(
            frame, mask, title_rgba=title_rgba, title_bbox=title_bbox, save_crop=crop_path,
        )
        matte_ok = bool(matte_report.get("ok"))
        if title_bbox:
            place_report = hero_title_placement(mask, title_bbox)
            # Smoke / synthetic heads can sit lower than a real portrait plate.
            place_ok = bool(place_report.get("above_face") or spec.get("smoke"))
        else:
            place_ok = True

    checks = {
        "loudness_gate": loud_ok,
        "format_lufs": format_lufs_ok,
        "true_peak": tp is not None and tp <= TRUE_PEAK_MAX,
        "phrase_tails": tails_ok,
        "valley_outs": valleys_ok,
        "safe_zones": safe_ok,
        "strip": os.path.exists(strip),
        "timeline_sheet": os.path.exists(timeline_path) and len(timeline_times) >= 2,
        "dissolve_monotonic": bool(dissolve_rep.get("ok")),
        "audio_continuity": bool(continuity.get("ok")),
        "room_tone_gaps": bool(room_rep.get("ok")),
        "ambient_zero_speech": bool(amb_rep.get("ok")),
        "score_continuous": score_continuous_ok,
        "music_lufs": music_lufs_ok,
        "lipsync_lock": lock_ok,
        "head_matte_crop": matte_ok,
        "hero_above_face": place_ok,
    }
    verdict = "PASS" if all(v is True or v == "WARN" for v in checks.values()) else "FAIL"
    if not format_lufs_ok and loud_ok and all(
        (v is True or v == "WARN") for k, v in checks.items() if k != "format_lufs"
    ):
        verdict = "PASS"
        checks["format_lufs"] = "WARN"
    if music_on and not music_lufs_ok and verdict == "PASS":
        checks["music_lufs"] = "WARN"

    report = {
        "verdict": verdict,
        "checks": checks,
        "loudness": loud,
        "mix": mix_rep,
        "unsafeCards": unsafe,
        "safeBox": SAFE,
        "strip": strip,
        "times": times,
        "timelineSheet": timeline_path,
        "timelineTimes": timeline_times,
        "dissolveStrip": dissolve_path,
        "dissolve": dissolve_rep,
        "audioContinuity": continuity,
        "roomTone": room_rep,
        "ambientSpeech": amb_rep,
        "voiceAmbientVariant": va_path,
        "stt": stt,
        "lipsync": None if lock is None else lock.as_dict(),
        "headMatteCrop": matte_report,
        "headMatteCropPath": crop_path if use_v6 else None,
        "heroPlacement": place_report,
        "look": (
            "OPEN qc_timeline.jpg (every 1 s, 0 to end), the 8-frame strip, the 1:1 head-matte crop, "
            "AND the ending dissolve strip. Frame 1 must be pure texture. Scan every timeline tile for "
            "other people's hands, arms, legs, or silhouettes. Hair edges razor-sharp, zero halo, title "
            "above the face with the crown kissing the bottom line. Last frame matches Frame 1. "
            "No mid-reel score holes."
            if use_v6 else
            "OPEN qc_timeline.jpg and the 8-frame strip. Frame 1 must be pure texture. Last frame matches Frame 1."
        ),
    }
    with open(os.path.join(work_dir, "qc_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    md = [
        f"# Cinema VO B-roll QC — {spec.get('name')}",
        "",
        f"**Verdict:** {verdict}",
        f"- LUFS: {lufs}  true peak: {tp}",
        f"- Phrase tails smooth: {tails_ok}",
        f"- Valley outs <= -40 dB: {valleys_ok}",
        f"- Safe zones: {safe_ok} {unsafe}",
        f"- Lip-sync lock: {lock_ok}",
        f"- Head-matte crop: {matte_ok} `{crop_path if use_v6 else ''}`",
        f"- Hero title above face: {place_ok}",
        f"- Timeline sheet (1 s): `{timeline_path}`",
        f"- Dissolve strip: `{dissolve_path}` monotonic={dissolve_rep.get('ok')}",
        f"- Audio continuity: {continuity.get('ok')}  min={continuity.get('min_window_db')} dB",
        f"- Room-tone gaps: {room_rep.get('ok')}",
        f"- Ambient 0-speech: {amb_rep.get('ok')} ({amb_rep.get('method')})",
        f"- Score continuous: {score_continuous_ok}",
        f"- Strip: `{strip}`",
        f"- Voice+ambient variant: `{va_path or ''}`",
        "",
        "LOOK at the 1 s timeline sheet, the strip, the 1:1 head-matte crop, and the dissolve strip "
        "before delivery. The gate never replaces watching the cut.",
    ]
    with open(os.path.join(work_dir, "qc_report.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    print(f"CINEMA QC: {verdict}  LUFS={lufs}  TP={tp}  strip={strip}  timeline={timeline_path}")
    return report


def _try_transcribe(video: str) -> dict[str, Any] | None:
    """Optional intelligibility check. Uses local whisper.cpp via npm if present."""
    root = os.path.dirname(HELPERS)
    script = os.path.join(root, "scripts", "transcribe.mjs")
    if not os.path.exists(script):
        return {"status": "SKIP", "reason": "transcribe.mjs missing"}
    try:
        r = subprocess.run(
            ["node", script, video],
            capture_output=True, text=True, timeout=180,
        )
        return {"status": "RAN" if r.returncode == 0 else "FAIL", "code": r.returncode, "tail": (r.stdout + r.stderr)[-800:]}
    except Exception as exc:
        return {"status": "SKIP", "reason": str(exc)}
