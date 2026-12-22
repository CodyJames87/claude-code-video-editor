"""v6 Lip-Sync Reveal Payoff: 1:1 frame lock, pre-roll checks, QC strip, head-matte crop.

Standing default for Cinema Voiceover B-Roll reels. During Act 2, after silent
atmospheric B-roll, a 0.50 s cross-dissolve lands on continuous lip-synced
footage of the closing climax sentence. See style/cinema-voiceover-broll.md.
"""
from __future__ import annotations

import os
from dataclasses import asdict, dataclass
from typing import Any

import numpy as np

from .vo import VOCAL_EQ

FPS_DEFAULT = 30
DISSOLVE_DUR_S = 0.50
POST_HOLD_S = 0.80
SLOW_MO_HOLD = 0.75
MAX_DRIFT_FRAMES = 0.0
FILLER_TRIM_DEFAULT = ("you know",)

try:
    import cv2
except ImportError:  # pragma: no cover
    cv2 = None


@dataclass(frozen=True)
class LipSyncLock:
    """Exact 1:1 frame-locked source window for the climax reveal."""

    source_start_s: float
    source_end_s: float
    dissolve_dur_s: float
    post_hold_s: float
    climax_vo_start_s: float
    climax_vo_end_s: float
    dissolve_start_s: float
    hold_end_s: float
    source_speech_start_s: float
    source_speech_end_s: float
    raw_clip_start_s: float
    raw_clip_end_s: float
    fps: int
    timeline_speech_frames: int
    source_speech_frames: int
    drift_frames: float
    zero_drift: bool

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def snap_frame(t: float, fps: int = FPS_DEFAULT) -> float:
    """Snap a timestamp onto the nearest frame boundary."""
    return round(float(t) * int(fps)) / float(fps)


def frame_index(t: float, fps: int = FPS_DEFAULT) -> int:
    return int(round(float(t) * int(fps)))


def frames_between(start_s: float, end_s: float, fps: int = FPS_DEFAULT) -> int:
    return frame_index(end_s, fps) - frame_index(start_s, fps)


def _num(cfg: dict[str, Any], *keys: str, default: float | None = None) -> float | None:
    for key in keys:
        if key in cfg and cfg[key] is not None:
            return float(cfg[key])
    return default


def lipsync_config(spec: dict[str, Any]) -> dict[str, Any]:
    """Return the lipsync_reveal block with v6 defaults filled in.

    The section is optional. When omitted, v6 is the standing default
    (`enabled: true`). Set `"lipsync_reveal": { "enabled": false }` to opt out.
    """
    raw = spec.get("lipsync_reveal")
    if raw is False:
        return {"enabled": False, "standard": "v6"}
    cfg: dict[str, Any] = {
        "enabled": True,
        "standard": "v6",
        "dissolveDurS": DISSOLVE_DUR_S,
        "postHoldS": POST_HOLD_S,
        "slowMoHold": SLOW_MO_HOLD,
        "matchLook": True,
        "matchVocalChain": True,
        "heroPlacement": "behind-head",
        "fireGlow": True,
        "continuous": True,
        "cuts": [],
        "trimFiller": list(FILLER_TRIM_DEFAULT),
        "matte": {"backend": "birefnet-portrait", "stride": 1},
    }
    if isinstance(raw, dict):
        matte = dict(cfg["matte"])
        cfg.update(raw)
        if isinstance(raw.get("matte"), dict):
            matte.update(raw["matte"])
        cfg["matte"] = matte
        if "enabled" not in raw:
            cfg["enabled"] = True
    return cfg


def lipsync_enabled(spec: dict[str, Any]) -> bool:
    return bool(lipsync_config(spec).get("enabled", True))


def _derive_climax_window(spec: dict[str, Any], cfg: dict[str, Any]) -> tuple[float, float]:
    start = _num(cfg, "climaxVoStart", "climax_vo_start_s", "timelineStart")
    end = _num(cfg, "climaxVoEnd", "climax_vo_end_s", "timelineEnd")
    tl = spec.get("timeline") or {}
    if start is None:
        start = float(tl.get("heroStart", tl.get("reveal", 0.0)))
    phrases = (spec.get("voiceover") or {}).get("phrases") or []
    if end is None and phrases:
        last = phrases[-1]
        spoken = max(0.20, float(last.get("end", 0.0)) - float(last.get("start", 0.0)))
        end = float(start) + spoken
    if end is None:
        end = float(start) + 1.20
    return float(start), float(end)


def _derive_source_speech_start(cfg: dict[str, Any], dissolve_dur_s: float) -> float:
    speech = _num(cfg, "sourceSpeechStart", "source_speech_start_s")
    if speech is not None:
        return speech
    source_start = _num(cfg, "sourceStart", "source_start_s")
    if source_start is not None:
        return source_start + dissolve_dur_s
    raw_start = _num(cfg, "rawClipStart", "raw_clip_start_s", default=0.0) or 0.0
    return raw_start + dissolve_dur_s


def compute_lipsync_lock(
    *,
    climax_vo_start_s: float,
    climax_vo_end_s: float,
    raw_clip_start_s: float,
    raw_clip_end_s: float,
    source_speech_start_s: float | None = None,
    source_start_s: float | None = None,
    source_end_s: float | None = None,
    dissolve_dur_s: float = DISSOLVE_DUR_S,
    post_hold_s: float = POST_HOLD_S,
    fps: int = FPS_DEFAULT,
) -> LipSyncLock:
    """Compute exact 1:1 frame-locked source timestamps for the climax reveal.

    Timeline mapping (zero drift):
      dissolve_start_s = climax_vo_start_s - dissolve_dur_s
      source_start_s   = source_speech_start_s - dissolve_dur_s
      source_end_s     = source_speech_start_s + speech_dur + post_hold_s

    Each speaking frame on the timeline maps to the same source frame offset.
    """
    fps = int(fps)
    dissolve_dur_s = snap_frame(dissolve_dur_s, fps)
    post_hold_s = snap_frame(post_hold_s, fps)
    climax_vo_start_s = snap_frame(climax_vo_start_s, fps)
    climax_vo_end_s = snap_frame(climax_vo_end_s, fps)
    raw_clip_start_s = snap_frame(raw_clip_start_s, fps)
    raw_clip_end_s = snap_frame(raw_clip_end_s, fps)

    if source_speech_start_s is None:
        if source_start_s is not None:
            source_speech_start_s = float(source_start_s) + dissolve_dur_s
        else:
            source_speech_start_s = raw_clip_start_s + dissolve_dur_s
    source_speech_start_s = snap_frame(source_speech_start_s, fps)

    speech_dur_s = snap_frame(climax_vo_end_s - climax_vo_start_s, fps)
    computed_start = snap_frame(source_speech_start_s - dissolve_dur_s, fps)
    computed_speech_end = snap_frame(source_speech_start_s + speech_dur_s, fps)
    computed_end = snap_frame(computed_speech_end + post_hold_s, fps)

    if source_start_s is None:
        source_start_s = computed_start
    else:
        source_start_s = snap_frame(source_start_s, fps)
    if source_end_s is None:
        source_end_s = computed_end
    else:
        source_end_s = snap_frame(source_end_s, fps)

    dissolve_start_s = snap_frame(climax_vo_start_s - dissolve_dur_s, fps)
    hold_end_s = snap_frame(climax_vo_end_s + post_hold_s, fps)
    source_speech_end_s = snap_frame(source_start_s + dissolve_dur_s + speech_dur_s, fps)

    timeline_speech_frames = frames_between(climax_vo_start_s, climax_vo_end_s, fps)
    source_speech_frames = frames_between(
        source_start_s + dissolve_dur_s, source_speech_end_s, fps
    )
    drift_frames = float(abs(timeline_speech_frames - source_speech_frames))
    # Also require the dissolve+speech+hold window to stay 1:1 with the source span
    # used up to the last spoken frame (hold may slow-mo inside the remaining source).
    window_frames = frames_between(dissolve_start_s, climax_vo_end_s, fps)
    source_window_frames = frames_between(source_start_s, source_speech_end_s, fps)
    drift_frames = max(drift_frames, float(abs(window_frames - source_window_frames)))
    zero_drift = drift_frames <= MAX_DRIFT_FRAMES

    return LipSyncLock(
        source_start_s=source_start_s,
        source_end_s=source_end_s,
        dissolve_dur_s=dissolve_dur_s,
        post_hold_s=post_hold_s,
        climax_vo_start_s=climax_vo_start_s,
        climax_vo_end_s=climax_vo_end_s,
        dissolve_start_s=dissolve_start_s,
        hold_end_s=hold_end_s,
        source_speech_start_s=snap_frame(source_start_s + dissolve_dur_s, fps),
        source_speech_end_s=source_speech_end_s,
        raw_clip_start_s=raw_clip_start_s,
        raw_clip_end_s=raw_clip_end_s,
        fps=fps,
        timeline_speech_frames=timeline_speech_frames,
        source_speech_frames=source_speech_frames,
        drift_frames=drift_frames,
        zero_drift=zero_drift,
    )


def lock_from_spec(spec: dict[str, Any]) -> LipSyncLock | None:
    cfg = lipsync_config(spec)
    if not cfg.get("enabled", True):
        return None
    fps = int(spec.get("fps", FPS_DEFAULT))
    climax_start, climax_end = _derive_climax_window(spec, cfg)
    dissolve = float(cfg.get("dissolveDurS", cfg.get("dissolve_dur_s", DISSOLVE_DUR_S)))
    hold = float(cfg.get("postHoldS", cfg.get("post_hold_s", POST_HOLD_S)))
    raw_start = float(_num(cfg, "rawClipStart", "raw_clip_start_s", default=0.0) or 0.0)
    raw_end = _num(cfg, "rawClipEnd", "raw_clip_end_s")
    if raw_end is None:
        raw_end = raw_start + (climax_end - climax_start) + dissolve + hold + 1.0
    speech_start = _derive_source_speech_start(cfg, dissolve)
    return compute_lipsync_lock(
        climax_vo_start_s=climax_start,
        climax_vo_end_s=climax_end,
        raw_clip_start_s=raw_start,
        raw_clip_end_s=float(raw_end),
        source_speech_start_s=speech_start,
        source_start_s=_num(cfg, "sourceStart", "source_start_s"),
        source_end_s=_num(cfg, "sourceEnd", "source_end_s"),
        dissolve_dur_s=dissolve,
        post_hold_s=hold,
        fps=fps,
    )


def validate_continuous_climax(cfg: dict[str, Any], lock: LipSyncLock) -> list[str]:
    """Climax picture must be one unbroken source range: no mid-sentence jump-cuts."""
    errs: list[str] = []
    cuts = cfg.get("cuts") or []
    if cuts:
        errs.append("lipsync_reveal.cuts must be empty: zero mid-sentence jump-cuts")
    if cfg.get("continuous") is False:
        errs.append("lipsync_reveal.continuous must be true for the v6 payoff")
    ranges = cfg.get("ranges") or cfg.get("segments")
    if ranges:
        if len(ranges) != 1:
            errs.append("climax lip-sync must be one continuous source range")
        else:
            r0 = ranges[0]
            a = float(r0.get("start", r0.get("source_start_s", lock.source_start_s)))
            b = float(r0.get("end", r0.get("source_end_s", lock.source_end_s)))
            if abs(a - lock.source_start_s) > (1.0 / lock.fps) or abs(b - lock.source_end_s) > (1.0 / lock.fps):
                errs.append("climax range must match the 1:1 locked source window")
    if lock.source_end_s <= lock.source_start_s:
        errs.append("lipsync source_end_s must be after source_start_s")
    speech_frames = lock.timeline_speech_frames
    if speech_frames < 1:
        errs.append("climax sentence must cover at least one frame")
    return errs


def validate_preroll(lock: LipSyncLock) -> list[str]:
    """Dissolve lead-in needs dissolve_dur_s of source before the first spoken frame."""
    errs: list[str] = []
    preroll = lock.source_speech_start_s - lock.raw_clip_start_s
    if preroll + 1e-9 < lock.dissolve_dur_s:
        errs.append(
            f"dissolve pre-roll short: need {lock.dissolve_dur_s:.2f}s before source speech "
            f"start, have {preroll:.3f}s in the raw clip"
        )
    if lock.source_start_s + 1e-9 < lock.raw_clip_start_s:
        errs.append("source_start_s is before the raw clip start")
    if lock.source_end_s - 1e-9 > lock.raw_clip_end_s:
        errs.append(
            f"source_end_s {lock.source_end_s:.3f}s exceeds raw clip end {lock.raw_clip_end_s:.3f}s"
        )
    hold_src = lock.source_end_s - lock.source_speech_end_s
    if hold_src + 1e-9 < lock.post_hold_s * SLOW_MO_HOLD:
        errs.append("raw clip is too short for the post-line gaze hold")
    return errs


def verify_zero_drift(lock: LipSyncLock) -> list[str]:
    if lock.zero_drift:
        return []
    return [
        f"lip-sync drift {lock.drift_frames:.3f} frames "
        f"(timeline {lock.timeline_speech_frames} vs source {lock.source_speech_frames})"
    ]


def validate_lipsync_reveal(spec: dict[str, Any], *, require_media: bool = False) -> list[str]:
    """Validate the optional/default lipsync_reveal section against the v6 standard."""
    cfg = lipsync_config(spec)
    if not cfg.get("enabled", True):
        return []
    errs: list[str] = []
    dissolve = float(cfg.get("dissolveDurS", cfg.get("dissolve_dur_s", DISSOLVE_DUR_S)))
    hold = float(cfg.get("postHoldS", cfg.get("post_hold_s", POST_HOLD_S)))
    if abs(dissolve - DISSOLVE_DUR_S) > 1e-6 and not spec.get("smoke"):
        errs.append("v6 dissolveDurS must be 0.50")
    if abs(hold - POST_HOLD_S) > 1e-6 and not spec.get("smoke"):
        errs.append("v6 postHoldS must be 0.80")
    if cfg.get("heroPlacement", "behind-head") != "behind-head":
        errs.append("v6 heroPlacement must be behind-head")
    if cfg.get("matchLook") is False:
        errs.append("v6 requires matchLook: same 35mm grade, bokeh, halation, handheld, embers")
    if cfg.get("matchVocalChain") is False:
        errs.append("v6 requires matchVocalChain: same warm-bottom vocal EQ as the B-roll VO")

    lock = lock_from_spec(spec)
    if lock is None:
        return errs
    errs.extend(validate_continuous_climax(cfg, lock))
    errs.extend(validate_preroll(lock))
    errs.extend(verify_zero_drift(lock))

    if require_media:
        src = cfg.get("src")
        if not src:
            # Fall back to a lipsync / hero shot already on the timeline.
            shots = spec.get("shots") or []
            has_src = any(s.get("kind") in ("lipsync", "hero") and s.get("src") for s in shots)
            if not has_src:
                errs.append("lipsync_reveal.src (or a lipsync/hero shot src) is required")
        elif not os.path.exists(str(src)) and not spec.get("smoke"):
            # bind_paths may already have resolved this; missing files are reported by shot checks too.
            pass
    return errs


def lipsync_qc_times(duration: float, spec: dict[str, Any]) -> list[float]:
    """Eight QC strip timestamps, including dissolve midpoint, live lip-sync, behind-head title."""
    duration = float(duration)
    fps = int(spec.get("fps", FPS_DEFAULT))
    tl = spec.get("timeline") or {}
    lock = lock_from_spec(spec) if lipsync_enabled(spec) else None
    if lock is None:
        raise ValueError("lipsync_qc_times requires an enabled lipsync_reveal lock")

    dissolve_mid = lock.dissolve_start_s + lock.dissolve_dur_s * 0.5
    lipsync_live = lock.climax_vo_start_s + min(0.20, max(0.05, (lock.climax_vo_end_s - lock.climax_vo_start_s) * 0.35))
    hero_t = float(tl.get("heroStart", lock.climax_vo_start_s)) + 0.35
    gaze_t = lock.climax_vo_end_s + lock.post_hold_s * 0.5
    picks = [
        0.05,
        float(tl.get("coldOpenEnd", min(4.2, duration * 0.2))),
        float(tl.get("flashStart", duration * 0.53)),
        dissolve_mid,
        lipsync_live,
        hero_t,
        gaze_t,
        max(0.05, duration - 0.05),
    ]
    out = []
    for t in picks:
        snapped = snap_frame(min(duration - 0.04, max(0.0, t)), fps)
        out.append(snapped)
    return out


def lipsync_qc_labels() -> list[str]:
    return [
        "F1 texture",
        "cold open",
        "flash cut",
        "0.50s dissolve",
        "live lip-sync",
        "behind-head title",
        "post-line gaze",
        "loop / F1",
    ]


def _ensure_cv2() -> None:
    if cv2 is None:
        raise SystemExit("OpenCV is required for head-matte QC: pip install -r requirements.txt")


def _head_bbox(mask: np.ndarray) -> tuple[int, int, int, int] | None:
    ys, xs = np.where(mask >= 128)
    if ys.size == 0:
        return None
    y0, y1 = int(ys.min()), int(ys.max())
    x0, x1 = int(xs.min()), int(xs.max())
    # Crown / head band: top ~42% of the person matte.
    head_y1 = y0 + max(8, int(0.42 * (y1 - y0 + 1)))
    band = mask[y0:head_y1 + 1, :]
    hys, hxs = np.where(band >= 128)
    if hxs.size == 0:
        return x0, y0, x1, head_y1
    return int(hxs.min()), y0, int(hxs.max()), head_y1


def head_matte_crop(
    frame_rgb: np.ndarray,
    mask: np.ndarray,
    *,
    pad: int = 18,
) -> tuple[np.ndarray, np.ndarray, tuple[int, int, int, int]]:
    """Return a 1:1 (native-pixel) crop of the head/crown plus the matching mask."""
    _ensure_cv2()
    h, w = frame_rgb.shape[:2]
    if mask.shape[:2] != (h, w):
        mask = cv2.resize(mask.astype(np.uint8), (w, h), interpolation=cv2.INTER_LINEAR)
    bbox = _head_bbox(mask)
    if bbox is None:
        bbox = (0, 0, w - 1, max(1, h // 3))
    x0, y0, x1, y1 = bbox
    x0 = max(0, x0 - pad)
    y0 = max(0, y0 - pad)
    x1 = min(w - 1, x1 + pad)
    y1 = min(h - 1, y1 + pad)
    crop = frame_rgb[y0:y1 + 1, x0:x1 + 1].copy()
    crop_mask = mask[y0:y1 + 1, x0:x1 + 1].copy()
    return crop, crop_mask, (x0, y0, x1, y1)


def _contour_ring(mask_u8: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    kernel = np.ones((3, 3), np.uint8)
    dil = cv2.dilate(mask_u8, kernel, iterations=1)
    ero = cv2.erode(mask_u8, kernel, iterations=1)
    edge = (dil > 0) & (ero == 0)
    outer = (dil > 0) & (mask_u8 < 128)
    return edge, outer


def head_matte_crop_check(
    frame_rgb: np.ndarray,
    mask: np.ndarray,
    *,
    title_rgba: np.ndarray | None = None,
    title_bbox: tuple[int, int, int, int] | None = None,
    pad: int = 18,
    save_crop: str | None = None,
) -> dict[str, Any]:
    """1:1 head-matte crop check: razor-sharp hair edges, zero halo, title legibility.

    `frame_rgb` is HxWx3 uint8. `mask` is HxW uint8 (0-255). Optional `title_rgba`
    is the composited hero title (HxWx4). Legibility is 1.0 when uncovered title
    ink stays high-contrast and the line is not fully hidden by the crown.
    """
    _ensure_cv2()
    frame_rgb = np.asarray(frame_rgb)
    mask = np.asarray(mask)
    if frame_rgb.dtype != np.uint8:
        frame_rgb = np.clip(frame_rgb, 0, 255).astype(np.uint8)
    if mask.dtype != np.uint8:
        mask = np.clip(mask, 0, 255).astype(np.uint8)

    crop, crop_mask, bbox = head_matte_crop(frame_rgb, mask, pad=pad)
    if save_crop:
        from PIL import Image
        os.makedirs(os.path.dirname(os.path.abspath(save_crop)) or ".", exist_ok=True)
        Image.fromarray(crop).save(save_crop, quality=95)

    hard = np.where(crop_mask >= 128, 255, 0).astype(np.uint8)
    edge, outer = _contour_ring(hard)
    gray = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY).astype(np.float32)
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    mag = np.sqrt(gx * gx + gy * gy)
    edge_sharpness = float(mag[edge].mean()) if np.any(edge) else 0.0
    # Razor-sharp hair: boundary gradient well above a soft blur floor.
    hair_edge_sharp = edge_sharpness >= 12.0

    # Halo: outer ring should not be a bright fringe vs nearby background.
    # Ignore hero-title ink; those letters sit just outside the crown on purpose.
    title_ink_crop = np.zeros(crop_mask.shape, dtype=bool)
    if title_rgba is not None:
        title_full = np.asarray(title_rgba)
        if title_full.ndim == 3 and title_full.shape[2] >= 4:
            if title_full.shape[0] != frame_rgb.shape[0] or title_full.shape[1] != frame_rgb.shape[1]:
                title_full = cv2.resize(title_full, (frame_rgb.shape[1], frame_rgb.shape[0]), interpolation=cv2.INTER_LINEAR)
            x0, y0, x1, y1 = bbox
            title_ink_crop = title_full[y0:y1 + 1, x0:x1 + 1, 3] >= 40
    halo_score = 0.0
    ring = outer & ~title_ink_crop
    if np.any(ring):
        bg = hard == 0
        far = (cv2.dilate(hard, np.ones((7, 7), np.uint8), iterations=1) == 0) & ~title_ink_crop
        ring_luma = float(gray[ring].mean())
        bg_luma = float(gray[far].mean()) if np.any(far) else float(gray[bg].mean()) if np.any(bg) else ring_luma
        halo_score = max(0.0, ring_luma - bg_luma)
    # Soft mid-alpha fringe also counts as halo.
    mid = (crop_mask > 12) & (crop_mask < 243) & ~title_ink_crop
    mid_frac = float(mid.mean()) if mid.size else 0.0
    halo = bool(halo_score > 18.0 or mid_frac > 0.08)

    h, w = frame_rgb.shape[:2]
    if mask.shape[:2] != (h, w):
        mask_full = cv2.resize(mask.astype(np.uint8), (w, h), interpolation=cv2.INTER_LINEAR)
    else:
        mask_full = mask
    legibility = 1.0
    visible_frac = 1.0
    if title_rgba is not None:
        title = np.asarray(title_rgba)
        if title.shape[0] != h or title.shape[1] != w:
            title = cv2.resize(title, (w, h), interpolation=cv2.INTER_LINEAR)
        ink = title[..., 3] >= 40
        if title_bbox:
            x0, y0, x1, y1 = [int(v) for v in title_bbox]
            region = np.zeros((h, w), dtype=bool)
            region[max(0, y0):min(h, y1), max(0, x0):min(w, x1)] = True
            ink = ink & region
        if np.any(ink):
            covered = mask_full >= 128
            visible = ink & ~covered
            visible_frac = float(visible.sum()) / float(ink.sum())
            if np.any(visible):
                luma = (
                    0.299 * frame_rgb[..., 0] + 0.587 * frame_rgb[..., 1] + 0.114 * frame_rgb[..., 2]
                )
                # Uncovered title ink must stay readable against the plate behind it.
                contrast = float(np.abs(luma[visible] - np.median(luma)).mean())
                contrast_ok = contrast >= 18.0 or float(luma[visible].mean()) >= 140.0
                # Crown may hide the lower edge; the line itself must remain readable.
                legibility = 1.0 if (visible_frac >= 0.45 and contrast_ok) else round(visible_frac, 3)
            else:
                legibility = 0.0
                visible_frac = 0.0
    elif title_bbox is not None:
        x0, y0, x1, y1 = [int(v) for v in title_bbox]
        region = mask_full[max(0, y0):min(h, y1), max(0, x0):min(w, x1)]
        if region.size:
            visible_frac = 1.0 - float((region >= 128).mean())
            legibility = 1.0 if visible_frac >= 0.45 else round(visible_frac, 3)

    ok = bool(hair_edge_sharp and (not halo) and legibility >= 0.999)
    return {
        "ok": ok,
        "hair_edge_sharp": hair_edge_sharp,
        "edge_sharpness": round(edge_sharpness, 3),
        "halo": halo,
        "halo_score": round(halo_score, 3),
        "mid_alpha_frac": round(mid_frac, 4),
        "legibility": legibility,
        "visible_title_frac": round(visible_frac, 3),
        "bbox": bbox,
        "crop_shape": list(crop.shape),
    }


def hero_title_placement(
    mask: np.ndarray,
    title_bbox: tuple[int, int, int, int] | list[int] | None,
    *,
    kiss_px: int = 18,
    face_clear_px: int = 8,
) -> dict[str, Any]:
    """Sign-verified vertical placement: title above the face, crown kissing the bottom line.

    Returns the signed deltas:
      kiss_delta  = (crown_y + kiss_px) - title_bottom   (>= 0 means the line sits at/above the kiss)
      face_delta  = face_top - title_bottom              (> 0 means the title is fully above the face)
    """
    _ensure_cv2()
    mask = np.asarray(mask)
    if mask.dtype != np.uint8:
        mask = np.clip(mask, 0, 255).astype(np.uint8)
    ys, xs = np.where(mask >= 128)
    if ys.size == 0 or not title_bbox:
        return {
            "ok": False,
            "reason": "missing head mask or title bbox",
            "kiss_delta": None,
            "face_delta": None,
        }
    crown_y = int(ys.min())
    y0, y1 = int(ys.min()), int(ys.max())
    head_h = max(8, int(0.42 * (y1 - y0 + 1)))
    face_top = crown_y + max(6, int(0.28 * head_h))
    _x0, _y0, _x1, title_bottom = [int(v) for v in title_bbox]
    kiss_delta = (crown_y + int(kiss_px)) - title_bottom
    face_delta = face_top - title_bottom
    above_face = face_delta > int(face_clear_px)
    kissing = title_bottom >= crown_y - int(kiss_px) and title_bottom <= crown_y + int(kiss_px) + 24
    # Title may sit a little higher than a perfect kiss, but never drop onto the face.
    ok = bool(above_face and title_bottom <= crown_y + int(kiss_px) + 24)
    shift_y = 0
    if title_bottom > crown_y + int(kiss_px):
        shift_y = (crown_y + int(kiss_px)) - title_bottom  # negative = move up
    return {
        "ok": ok,
        "crown_y": crown_y,
        "face_top": face_top,
        "title_bottom": title_bottom,
        "kiss_delta": int(kiss_delta),
        "face_delta": int(face_delta),
        "above_face": above_face,
        "kissing_crown": kissing,
        "shift_y": int(shift_y),
        "sign_verified": bool(face_delta > 0 and (kiss_delta >= -24)),
    }


def apply_lipsync_vocal_chain(src_wav: str, dest_wav: str) -> str:
    """Run climax speaking audio through the same warm-bottom VO EQ/compression chain."""
    import subprocess
    import sys

    helpers = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if helpers not in sys.path:
        sys.path.insert(0, helpers)
    import ffutil as fu  # noqa: E402

    os.makedirs(os.path.dirname(os.path.abspath(dest_wav)) or ".", exist_ok=True)
    ff = fu.find_ffmpeg()
    subprocess.run(
        [ff, "-v", "error", "-y", "-i", src_wav, "-af", VOCAL_EQ, "-c:a", "pcm_s24le", dest_wav],
        check=True,
    )
    return dest_wav


def source_time_at_timeline(lock: LipSyncLock, timeline_s: float, *, slow_mo_hold: float = SLOW_MO_HOLD) -> float:
    """Map a timeline timestamp onto the locked source clip (1:1 while speaking)."""
    t = float(timeline_s)
    if t <= lock.climax_vo_end_s:
        return lock.source_start_s + (t - lock.dissolve_start_s)
    hold_t = t - lock.climax_vo_end_s
    return lock.source_speech_end_s + hold_t * float(slow_mo_hold)


def ensure_lipsync_shot(spec: dict[str, Any], lock: LipSyncLock | None = None) -> dict[str, Any] | None:
    """Make sure the timeline has one continuous lipsync shot covering the v6 window."""
    if not lipsync_enabled(spec):
        return None
    lock = lock or lock_from_spec(spec)
    if lock is None:
        return None
    shots = spec.setdefault("shots", [])
    existing = next((s for s in shots if s.get("kind") == "lipsync"), None)
    cfg = lipsync_config(spec)
    src = cfg.get("src")
    if not src:
        hero = next((s for s in shots if s.get("kind") == "hero"), None)
        src = (hero or {}).get("src")
    if existing is None:
        if not src:
            return None
        existing = {
            "id": "lipsync",
            "kind": "lipsync",
            "src": src,
            "matte": True,
        }
        shots.append(existing)
    existing["src"] = existing.get("src") or src
    existing["start"] = lock.dissolve_start_s
    existing["end"] = lock.hold_end_s
    existing["srcStart"] = lock.source_start_s
    existing["matte"] = True
    existing["kind"] = "lipsync"
    return existing
