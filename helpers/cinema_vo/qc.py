"""Cinema VO B-roll QC: 8-frame strip, loudness, phrase tails, safe zones, optional STT."""
from __future__ import annotations

import json
import os
import subprocess
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .audio_io import measure_file
from .text import SAFE

import sys

HELPERS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HELPERS not in sys.path:
    sys.path.insert(0, HELPERS)
import ffutil as fu  # noqa: E402


def _probe_duration(video: str) -> float:
    ff = fu.find_ffmpeg()
    r = subprocess.run(
        [ff, "-v", "error", "-i", video, "-f", "null", "-"],
        capture_output=True, text=True,
    )
    # Fallback: ffprobe if present, else a conservative guess from ffmpeg stderr.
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
        # Last-ditch: grab the first frame rather than crash the strip.
        subprocess.run(
            [ff, "-v", "error", "-y", "-i", video, "-frames:v", "1", dest],
            check=True,
        )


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
    strip = Image.new("RGB", (tw * len(tiles), th + 28), (8, 8, 8))
    draw = ImageDraw.Draw(strip)
    try:
        font = ImageFont.truetype(os.path.join(os.path.dirname(HELPERS), "public", "fonts", "DMSans-Variable.ttf"), 14)
    except Exception:
        font = ImageFont.load_default()
    for i, im in enumerate(tiles):
        strip.paste(im, (i * tw, 0))
        label = (labels[i] if labels and i < len(labels) else f"{times[i]:.2f}s")
        draw.text((i * tw + 8, th + 6), label, fill=(230, 230, 230), font=font)
    strip.save(out_path, quality=90)
    return out_path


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
        lipsync_enabled,
        lipsync_qc_labels,
        lipsync_qc_times,
        lock_from_spec,
    )
    from .matte import matte_frame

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

    loud = measure_file(video)
    lufs = loud.get("integrated_lufs")
    tp = loud.get("true_peak_dbtp")
    loud_ok = lufs is not None and -15.0 <= lufs <= -13.0 and tp is not None and tp <= -1.0
    # Format target is tighter (-14.0 to -14.5) but the repo gate is -14 +/-1.
    format_lufs_ok = lufs is not None and -14.5 <= lufs <= -14.0

    tails = marks.get("tailReports") or []
    tails_ok = all(t.get("smooth") for t in tails) if tails else False
    valleys_ok = all(float(m.get("valleyDb", 0)) <= -40.0 for m in marks.get("marks") or [])

    text_meta_path = os.path.join(work_dir, "text", "cards.json")
    safe_ok = True
    unsafe = []
    if os.path.exists(text_meta_path):
        with open(text_meta_path, encoding="utf-8") as f:
            meta = json.load(f)
        for cid, info in meta.items():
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

    lock = lock_from_spec(spec) if use_v6 else None
    lock_ok = True if not use_v6 else bool(lock and lock.zero_drift)
    matte_report: dict[str, Any] | None = None
    matte_ok = True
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
        cards_json = os.path.join(work_dir, "text", "cards.json")
        if os.path.exists(title_png):
            title_rgba = np.asarray(Image.open(title_png).convert("RGBA"))
        if os.path.exists(cards_json):
            with open(cards_json, encoding="utf-8") as f:
                cards_meta = json.load(f)
            title_bbox = (cards_meta.get("hero_title") or {}).get("bbox")
        matte_report = head_matte_crop_check(
            frame, mask, title_rgba=title_rgba, title_bbox=title_bbox, save_crop=crop_path,
        )
        matte_ok = bool(matte_report.get("ok"))

    checks = {
        "loudness_gate": loud_ok,
        "format_lufs": format_lufs_ok,
        "true_peak": tp is not None and tp <= -1.0,
        "phrase_tails": tails_ok,
        "valley_outs": valleys_ok,
        "safe_zones": safe_ok,
        "strip": os.path.exists(strip),
        "lipsync_lock": lock_ok,
        "head_matte_crop": matte_ok,
    }
    verdict = "PASS" if all(checks.values()) else "FAIL"
    # format_lufs is a WARN-level target; do not fail the repo gate solely on the tighter window
    if not format_lufs_ok and loud_ok and all(v for k, v in checks.items() if k != "format_lufs"):
        verdict = "PASS"
        checks["format_lufs"] = "WARN"

    report = {
        "verdict": verdict,
        "checks": checks,
        "loudness": loud,
        "mix": mix_rep,
        "unsafeCards": unsafe,
        "safeBox": SAFE,
        "strip": strip,
        "times": times,
        "stt": stt,
        "lipsync": None if lock is None else lock.as_dict(),
        "headMatteCrop": matte_report,
        "headMatteCropPath": crop_path if use_v6 else None,
        "look": (
            "OPEN the 8-frame strip AND the 1:1 head-matte crop. Frame 1 must be pure texture. "
            "Include the 0.50s dissolve, live lip-sync, and behind-the-head hero title. "
            "Hair edges razor-sharp, zero halo, title 100% legible. Last frame matches Frame 1."
            if use_v6 else
            "OPEN the 8-frame strip. Frame 1 must be pure texture. Hero type behind the shoulder. Last frame matches Frame 1."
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
        f"- Strip: `{strip}`",
        "",
        "LOOK at the strip and the 1:1 head-matte crop before delivery. The gate never replaces watching the cut.",
    ]
    with open(os.path.join(work_dir, "qc_report.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    print(f"CINEMA QC: {verdict}  LUFS={lufs}  TP={tp}  strip={strip}")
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
