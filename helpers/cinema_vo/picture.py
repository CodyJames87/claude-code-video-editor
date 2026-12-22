"""Cinema finishing and the 9:16 compositor: bokeh, halation, embers, type, loop."""
from __future__ import annotations

import json
import os
import subprocess
from typing import Any

import numpy as np
from PIL import Image

from .lipsync import (
    lipsync_config,
    lipsync_enabled,
    lock_from_spec,
    source_time_at_timeline,
)
from .matte import expand_foreground_mask, load_or_build_mattes
from .presets import look_config

try:
    import cv2
except ImportError:  # pragma: no cover
    cv2 = None

import sys

HELPERS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HELPERS not in sys.path:
    sys.path.insert(0, HELPERS)
import ffutil as fu  # noqa: E402

BG = np.array([5.0, 5.0, 6.0], dtype=np.float32)


def ease(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    return x * x * (3.0 - 2.0 * x)


def decode_frames(path: str, w: int, h: int, fps: int, start: float, count: int) -> list[np.ndarray]:
    ff = fu.find_ffmpeg()
    vf = (
        f"scale={w}:{h}:force_original_aspect_ratio=increase,"
        f"crop={w}:{h},fps={fps},format=rgb24"
    )
    cmd = [
        ff, "-v", "error", "-ss", f"{max(0.0, start):.3f}", "-i", path,
        "-vf", vf, "-frames:v", str(max(1, count)),
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    frames: list[np.ndarray] = []
    nbytes = w * h * 3
    assert proc.stdout is not None
    for _ in range(count):
        buf = proc.stdout.read(nbytes)
        if len(buf) < nbytes:
            break
        frames.append(np.frombuffer(buf, np.uint8).reshape(h, w, 3).copy())
    proc.stdout.close()
    proc.wait()
    if not frames:
        raise RuntimeError(f"no frames decoded from {path}")
    while len(frames) < count:
        frames.append(frames[-1].copy())
    return frames


def apply_halation(fr: np.ndarray, flare_strength: float = 0.0, amount: float = 0.26) -> np.ndarray:
    h, w = fr.shape[:2]
    small = cv2.resize(fr, (w // 4, h // 4), interpolation=cv2.INTER_AREA)
    lum = 0.299 * small[..., 0] + 0.587 * small[..., 1] + 0.114 * small[..., 2]
    hi = np.clip((lum - 172.0) / 83.0, 0.0, 1.0) ** 1.4
    hi_rgb = small * hi[..., None]
    glow = cv2.GaussianBlur(hi_rgb, (0, 0), 7.5)
    hal = np.zeros_like(glow)
    hal[..., 0] = glow[..., 0] * 1.00
    hal[..., 1] = glow[..., 1] * 0.36
    hal[..., 2] = glow[..., 2] * 0.08
    if flare_strength > 0.01:
        streak = cv2.GaussianBlur(hi_rgb, (0, 0), sigmaX=28.0, sigmaY=1.2)
        hal[..., 0] += streak[..., 0] * 0.85 * flare_strength
        hal[..., 1] += streak[..., 1] * 0.42 * flare_strength
        hal[..., 2] += streak[..., 2] * 0.12 * flare_strength
    hal_full = cv2.resize(hal, (w, h), interpolation=cv2.INTER_LINEAR)
    return np.clip(fr + hal_full * float(amount), 0, 255)


class EmberField:
    def __init__(self, w: int, h: int, n: int = 28, seed: int = 2026):
        rng = np.random.default_rng(seed)
        self.w, self.h, self.n = w, h, n
        self.x0 = rng.uniform(80, w - 80, n)
        self.y0 = rng.uniform(0, h, n)
        self.vy = rng.uniform(55, 135, n)
        self.wx = rng.uniform(0.6, 1.4, n)
        self.ax = rng.uniform(14, 38, n)
        self.ph = rng.uniform(0, 2 * np.pi, n)
        self.rad = rng.uniform(2.0, 5.2, n)
        palette = np.array([[255, 138, 61], [255, 87, 34], [255, 176, 92]], dtype=np.float32)
        self.col = palette[rng.integers(0, 3, n)]
        self.alp = rng.uniform(0.28, 0.68, n)

    def apply(self, fr: np.ndarray, t: float, intensity: float = 1.0) -> np.ndarray:
        if intensity <= 0.01:
            return fr
        layer = np.zeros((self.h, self.w, 3), dtype=np.float32)
        for k in range(self.n):
            y = (self.y0[k] - self.vy[k] * t) % (self.h + 80) - 40
            x = (self.x0[k] + self.ax[k] * np.sin(self.wx[k] * t + self.ph[k]) + 1.5 * t) % self.w
            twinkle = 0.65 + 0.35 * np.sin(3.1 * t + self.ph[k] * 2.0)
            yf = min(1.0, max(0.0, (y - 120) / 300.0))
            a = self.alp[k] * twinkle * yf * intensity
            if a < 0.03:
                continue
            r = int(round(self.rad[k]))
            ix, iy = int(round(x)), int(round(y))
            col = (self.col[k] * a).tolist()
            if r <= 2:
                cv2.circle(layer, (ix, iy), r, col, -1, cv2.LINE_AA)
            else:
                cv2.circle(layer, (ix, iy), r + 3, (self.col[k] * (a * 0.25)).tolist(), -1, cv2.LINE_AA)
                cv2.circle(layer, (ix, iy), r, col, -1, cv2.LINE_AA)
        layer = cv2.GaussianBlur(layer, (7, 7), 1.6)
        return np.clip(fr + layer, 0, 255)


def apply_bokeh(
    fr: np.ndarray,
    mask: np.ndarray,
    sigma: float = 6.5,
    keep_foreground: bool = True,
) -> np.ndarray:
    """Far-background blur only. Subject AND chair / immediate foreground stay sharp."""
    h, w = fr.shape[:2]
    bg = cv2.GaussianBlur(fr, (0, 0), float(sigma))
    keep = expand_foreground_mask(mask) if keep_foreground else mask
    m = np.clip(cv2.resize(keep.astype(np.float32) / 255.0, (w, h), interpolation=cv2.INTER_LINEAR), 0.0, 1.0)[..., None]
    return bg * (1.0 - m) + fr * m


def apply_hook_vignette(fr: np.ndarray, overlay_rgba: np.ndarray, strength: float = 0.52) -> np.ndarray:
    """Soft dark backing behind hook type when the opening texture is bright."""
    luma = 0.299 * fr[..., 0] + 0.587 * fr[..., 1] + 0.114 * fr[..., 2]
    if float(luma.mean()) < 92.0:
        return fr
    alpha = overlay_rgba[..., 3]
    if float(alpha.max()) < 8:
        return fr
    plate = cv2.GaussianBlur(alpha.astype(np.float32), (0, 0), 28.0)
    plate = np.clip(plate / 255.0 * float(strength), 0.0, 0.72)[..., None]
    dark = fr * (1.0 - plate)
    return dark


def handheld_matrix(t: float, w: int, h: int) -> np.ndarray:
    dx = 4.8 * np.sin(2 * np.pi * 0.27 * t) + 1.8 * np.sin(2 * np.pi * 0.59 * t)
    dy = 4.2 * np.cos(2 * np.pi * 0.22 * t) + 1.5 * np.sin(2 * np.pi * 0.51 * t)
    s = 1.022
    return np.array([[s, 0, (1 - s) * w / 2 + dx], [0, s, (1 - s) * h / 2 + dy]], dtype=np.float32)


def apply_handheld(fr: np.ndarray, t: float) -> np.ndarray:
    h, w = fr.shape[:2]
    m = handheld_matrix(t, w, h)
    return cv2.warpAffine(fr, m, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101)


def apply_handheld_mask(mask: np.ndarray, t: float) -> np.ndarray:
    h, w = mask.shape[:2]
    m = handheld_matrix(t, w, h)
    warped = cv2.warpAffine(
        mask.astype(np.float32), m, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0,
    )
    return warped


def overlay_rgba(fr: np.ndarray, ov: np.ndarray, alpha_mul: float = 1.0, dy: int = 0) -> np.ndarray:
    if dy > 0:
        ov = np.concatenate([ov[dy:], np.zeros((dy, ov.shape[1], 4), np.float32)], axis=0)
    elif dy < 0:
        up = -int(dy)
        ov = np.concatenate([np.zeros((up, ov.shape[1], 4), np.float32), ov[:-up]], axis=0)
    al = (ov[..., 3:4] / 255.0) * alpha_mul
    return fr * (1.0 - al) + ov[..., :3] * al


def apply_letterbox(fr: np.ndarray, bar: int) -> np.ndarray:
    if bar <= 0:
        return fr
    fr = fr.copy()
    fr[:bar, :] = BG
    fr[-bar:, :] = BG
    return fr


def letterbox_at(t: float, spec: dict[str, Any]) -> int:
    tl = spec.get("timeline") or {}
    px = int(tl.get("letterboxPx", 185))
    flash = float(tl.get("flashStart", 12.13))
    open_end = float(tl.get("letterboxOpenEnd", flash + 0.77))
    loop_start = float(tl.get("loopStart", 20.87))
    duration = float(spec.get("_duration", loop_start + 1.80))
    bars_back = float(tl.get("letterboxReturnSec", 0.93))
    if t <= flash:
        return px
    if t < open_end:
        return int(round(px * (1.0 - ease((t - flash) / max(1e-6, open_end - flash)))))
    if t >= duration - bars_back:
        prog = ease((t - (duration - bars_back)) / max(1e-6, bars_back))
        return int(round(px * prog))
    return 0


def _shot_at(shots: list[dict], t: float) -> dict | None:
    for s in shots:
        if float(s["start"]) <= t < float(s["end"]) - 1e-6:
            return s
    return shots[-1] if shots else None


def hero_title_bbox(hero_title: np.ndarray) -> tuple[int, int, int, int] | None:
    title_alpha = hero_title[..., 3]
    rows = np.where(title_alpha.max(axis=1) >= 40)[0]
    cols = np.where(title_alpha.max(axis=0) >= 40)[0]
    if rows.size == 0 or cols.size == 0:
        return None
    return int(cols.min()), int(rows.min()), int(cols.max()), int(rows.max())


def locked_hero_shift_y(
    mask_stack: np.ndarray,
    hero_title: np.ndarray,
    w: int,
    h: int,
) -> int:
    """Lock behind-head title lift to one world-space shift for the whole hero window.

    Per-frame `shift_y` made the title bob with every nod. The median across the
    hero / lip-sync matte stack keeps the line anchored while the head moves in
    front of it. Entry ease (`dy_h` 16px -> 0) is applied separately.
    """
    from .lipsync import hero_title_placement

    bbox = hero_title_bbox(hero_title)
    if bbox is None or mask_stack is None or len(mask_stack) == 0:
        return 0
    shifts: list[int] = []
    for hm in mask_stack:
        mask = hm
        if mask.shape[:2] != (h, w):
            mask = cv2.resize(mask.astype(np.uint8), (w, h), interpolation=cv2.INTER_LINEAR)
        place = hero_title_placement(mask, bbox)
        shifts.append(int(place.get("shift_y") or 0))
    if not shifts:
        return 0
    return int(round(float(np.median(np.asarray(shifts, dtype=np.float32)))))


def fire_region_luminance(frame: np.ndarray) -> float | None:
    """Mean warm luminance of the lower-right fire pool, or None when no fire is visible."""
    fr = np.asarray(frame, dtype=np.float32)
    if fr.ndim != 3 or fr.shape[2] < 3:
        return None
    h, w = fr.shape[:2]
    y0, x0 = int(0.62 * h), int(0.52 * w)
    patch = fr[y0:, x0:]
    if patch.size == 0:
        return None
    r, g, b = patch[..., 0], patch[..., 1], patch[..., 2]
    luma = 0.299 * r + 0.587 * g + 0.114 * b
    warm = (r > g) & (g + 1.0 >= b) & (luma >= 70.0) & (r >= 90.0)
    min_count = max(12, int(0.01 * luma.size))
    if int(warm.sum()) >= min_count:
        return float(luma[warm].mean())
    bright = luma >= 140.0
    if int(bright.sum()) >= max(12, int(0.008 * luma.size)):
        return float(luma[bright].mean())
    return None


def fire_flicker_curve(frames: list[np.ndarray], *, fallback: float = 1.0) -> np.ndarray:
    """Per-frame hero-title brightness driven by real fire luminance.

    Values are smoothed and normalized around the clip mean so the glow follows
    the flames. When the lower-right region has no bright fire, every frame
    falls back to a constant (no mechanical sine).
    """
    n = len(frames)
    if n == 0:
        return np.zeros((0,), dtype=np.float32)
    measured: list[float] = []
    last: float | None = None
    any_fire = False
    for fr in frames:
        lum = fire_region_luminance(fr)
        if lum is None:
            measured.append(float("nan") if last is None else last)
        else:
            any_fire = True
            last = lum
            measured.append(lum)
    if not any_fire:
        return np.full(n, float(fallback), dtype=np.float32)
    arr = np.asarray(measured, dtype=np.float32)
    if np.isnan(arr).any():
        valid = arr[~np.isnan(arr)]
        fill = float(valid.mean()) if valid.size else 1.0
        arr = np.where(np.isnan(arr), fill, arr)
    # Same 5-tap kernel as the matte smoother: fire noise should not strobe type.
    kernel = np.array([0.1, 0.2, 0.4, 0.2, 0.1], dtype=np.float32)
    radius = 2
    smooth = np.empty_like(arr)
    for i in range(n):
        acc = 0.0
        for j, wgt in enumerate(kernel):
            idx = min(n - 1, max(0, i + (j - radius)))
            acc += float(wgt) * float(arr[idx])
        smooth[i] = acc
    mean = float(smooth.mean())
    if mean < 1e-3:
        return np.full(n, float(fallback), dtype=np.float32)
    rel = smooth / mean
    flicker = 1.0 + 0.04 * np.clip((rel - 1.0) / 0.25, -1.0, 1.0)
    return np.clip(flicker, 0.96, 1.04).astype(np.float32)


def dilate_hero_mask(mask: np.ndarray, w: int, h: int, *, tight: bool) -> np.ndarray:
    m_u8 = cv2.resize(mask.astype(np.uint8), (w, h), interpolation=cv2.INTER_CUBIC)
    k = 3 if tight else 9
    return cv2.dilate(m_u8, np.ones((k, k), np.uint8), iterations=1)


def paste_hero_subject(fr: np.ndarray, subject: np.ndarray, mask_u8: np.ndarray) -> np.ndarray:
    m_hi = np.clip(mask_u8.astype(np.float32) / 255.0, 0.0, 1.0)
    if m_hi.ndim == 2:
        m_hi = m_hi[..., None]
    return fr * (1.0 - m_hi) + subject * m_hi


def apply_shot_look(
    fr: np.ndarray,
    raw: np.ndarray,
    t: float,
    kind: str,
    *,
    do_halation: bool,
    do_handheld: bool,
    do_embers: bool,
    hal_amt: float,
    embers: EmberField,
    flare: float | None = None,
) -> np.ndarray:
    """Halation, handheld breath, and embers as one optical pass."""
    if flare is None:
        flare = 0.12
        if kind == "texture":
            flare = 0.25
        elif kind == "flash":
            flare = 0.85
        elif kind in ("hero", "lipsync"):
            lum = float(np.asarray(raw).mean())
            flare = 0.18 + 0.18 * min(1.0, max(0.0, (lum - 40.0) / 80.0))
    if do_halation:
        fr = apply_halation(fr, flare_strength=flare, amount=hal_amt)
    if do_handheld and kind in ("subject", "hero", "lipsync"):
        fr = apply_handheld(fr, t)
    if do_embers and kind != "flash":
        intensity = 0.90 if kind == "texture" else (1.10 if kind in ("hero", "lipsync") else 0.85)
        fr = embers.apply(fr, t, intensity=intensity)
    return fr


def composite_behind_head_hero(
    fr: np.ndarray,
    *,
    hero_title: np.ndarray,
    hero_sub: np.ndarray | None,
    subject: np.ndarray,
    mask: np.ndarray,
    a_sub: float,
    a_hero: float,
    dy_h: int,
    flicker: float,
    tight_matte: bool,
) -> tuple[np.ndarray, np.ndarray]:
    """Stamp the hero title, then paste the sharp subject on top. Returns (frame, dilated mask)."""
    h, w = fr.shape[:2]
    if hero_sub is not None:
        fr = overlay_rgba(fr, hero_sub, a_sub, 0)
    ov = hero_title.copy()
    ov[..., :3] = np.clip(ov[..., :3] * float(flicker), 0, 255)
    fr = overlay_rgba(fr, ov, a_hero, dy_h)
    mask_u8 = dilate_hero_mask(mask, w, h, tight=tight_matte)
    fr = paste_hero_subject(fr, subject, mask_u8)
    return fr, mask_u8


def render_picture(spec: dict[str, Any], work_dir: str, out_mp4: str, max_frames: int | None = None) -> dict[str, Any]:
    if cv2 is None:
        raise SystemExit("OpenCV is required: pip install -r requirements.txt")
    w = int(spec.get("width", 1080))
    h = int(spec.get("height", 1920))
    fps = int(spec.get("fps", 30))
    mix_wav = os.path.join(work_dir, "mix_final.wav")
    with open(os.path.join(work_dir, "vo_marks.json"), encoding="utf-8") as f:
        marks = json.load(f)
    duration = float(marks["total"])
    spec = dict(spec)
    spec["_duration"] = duration
    n_frames = int(round(duration * fps))
    if max_frames:
        n_frames = min(n_frames, int(max_frames))

    shots = spec.get("shots") or []
    if not shots:
        raise SystemExit("spec.shots is empty")

    lock_preview = lock_from_spec(spec) if lipsync_enabled(spec) else None
    if lock_preview is not None:
        from .lipsync import ensure_lipsync_shot
        ensure_lipsync_shot(spec, lock_preview)
        shots = spec.get("shots") or []

    # Decode each shot once.
    decoded: dict[str, list[np.ndarray]] = {}
    masks: dict[str, np.ndarray] = {}
    backend = (spec.get("matte") or {}).get("backend", "auto")
    for shot in shots:
        sid = shot["id"]
        src = shot["src"]
        count = max(1, int(round((float(shot["end"]) - float(shot["start"])) * fps)))
        src_start = float(shot.get("srcStart", 0.0))
        decoded[sid] = decode_frames(src, w, h, fps, src_start, count)
        if shot.get("matte") or shot.get("kind") in ("subject", "hero", "lipsync"):
            mask_path = os.path.join(work_dir, f"mask_{sid}.npy")
            stride = int((spec.get("matte") or {}).get("stride", 2))
            if shot.get("kind") == "lipsync":
                stride = int(((spec.get("lipsync_reveal") or {}).get("matte") or {}).get("stride", 1))
            shot_backend = backend
            if shot.get("kind") == "lipsync":
                shot_backend = ((spec.get("lipsync_reveal") or {}).get("matte") or {}).get("backend", backend)
            masks[sid] = load_or_build_mattes(
                decoded[sid], shot_backend, mask_path, stride=stride, full_res=True, expect_hw=(h, w),
            )

    texture_id = next((s["id"] for s in shots if s.get("kind") == "texture"), shots[0]["id"])
    texture_frames = decoded[texture_id]
    cards = {}
    text_dir = os.path.join(work_dir, "text")
    for card in spec.get("cards") or []:
        p = os.path.join(text_dir, f"text_{card['id']}.png")
        if os.path.exists(p):
            cards[card["id"]] = np.asarray(Image.open(p).convert("RGBA"), dtype=np.float32)
    hero_sub = None
    hero_title = None
    p_sub = os.path.join(text_dir, "text_hero_sub.png")
    p_hero = os.path.join(text_dir, "text_hero_title.png")
    if os.path.exists(p_sub):
        hero_sub = np.asarray(Image.open(p_sub).convert("RGBA"), dtype=np.float32)
    if os.path.exists(p_hero):
        hero_title = np.asarray(Image.open(p_hero).convert("RGBA"), dtype=np.float32)

    look = look_config(spec)
    embers = EmberField(w, h, n=int(look.get("emberCount", 28)))
    do_embers = bool(look.get("embers", True))
    do_bokeh = bool(look.get("bokeh", True))
    do_handheld = bool(look.get("handheld", True))
    do_halation = bool(look.get("halation", True))
    bokeh_sigma = float(look.get("bokehSigma", 6.5))
    keep_fg = bool(look.get("keepForeground", True))
    hal_amt = float(look.get("halationStrength", 0.26))
    hook_vignette = bool(look.get("hookVignette", True))

    os.makedirs(os.path.dirname(os.path.abspath(out_mp4)) or ".", exist_ok=True)
    ff = fu.find_ffmpeg()
    enc = subprocess.Popen(
        [
            ff, "-v", "error", "-y",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
            "-i", mix_wav,
            "-map", "0:v", "-map", "1:a",
            "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p", "-r", str(fps),
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            "-movflags", "+faststart", "-shortest", out_mp4,
        ],
        stdin=subprocess.PIPE,
    )
    assert enc.stdin is not None

    tl = spec.get("timeline") or {}
    hero_start = float(tl.get("heroStart", duration * 0.82))
    loop_start = float(tl.get("loopStart", max(0.0, duration - 1.80)))
    gaze_hold = float(tl.get("gazeHoldStart", max(0.0, loop_start - 0.80)))
    lock = lock_from_spec(spec) if lipsync_enabled(spec) else None
    reveal_cfg = lipsync_config(spec) if lock is not None else {}
    slow_mo = float(reveal_cfg.get("slowMoHold", 0.75))
    lipsync_shot = next((s for s in shots if s.get("kind") == "lipsync"), None)
    if lock is not None:
        hero_start = min(hero_start, lock.climax_vo_start_s)
        gaze_hold = lock.climax_vo_end_s
        loop_start = max(loop_start, lock.hold_end_s)
        spec["_duration"] = duration

    locked_shift_y = 0
    fire_flicker = None
    hero_shot_lock = lipsync_shot if (lock is not None and lipsync_shot is not None) else next(
        (s for s in shots if s.get("kind") == "hero"), None
    )
    if hero_title is not None and hero_shot_lock is not None:
        if hero_shot_lock["id"] in masks:
            locked_shift_y = locked_hero_shift_y(masks[hero_shot_lock["id"]], hero_title, w, h)
        fire_flicker = fire_flicker_curve(decoded[hero_shot_lock["id"]])

    first_frame = None
    last_frame = None
    for n in range(n_frames):
        t = n / fps
        shot = _shot_at(shots, t)
        assert shot is not None
        local = t - float(shot["start"])
        idx = min(len(decoded[shot["id"]]) - 1, max(0, int(round(local * fps))))
        raw = decoded[shot["id"]][idx].astype(np.float32)
        kind = shot.get("kind", "subject")
        in_hero = bool(t >= hero_start and hero_title is not None)

        fr = raw
        if do_bokeh and shot["id"] in masks and kind in ("subject", "hero", "lipsync"):
            mk = masks[shot["id"]][min(idx, len(masks[shot["id"]]) - 1)]
            fr = apply_bokeh(fr, mk, sigma=bokeh_sigma, keep_foreground=keep_fg)
        # Hero frames delay look until the title + head share one composite.
        if not in_hero:
            fr = apply_shot_look(
                fr, raw, t, kind,
                do_halation=do_halation, do_handheld=do_handheld, do_embers=do_embers,
                hal_amt=hal_amt, embers=embers,
            )

        # v6: 0.50 s cross-dissolve from silent Act 2 B-roll into 1:1 lip-sync.
        if lock is not None and lipsync_shot is not None and lock.dissolve_start_s <= t < lock.hold_end_s:
            src_t = source_time_at_timeline(lock, t, slow_mo_hold=slow_mo)
            ls_local = src_t - float(lipsync_shot.get("srcStart", lock.source_start_s))
            ls_idx = min(len(decoded[lipsync_shot["id"]]) - 1, max(0, int(round(ls_local * fps))))
            ls_raw = decoded[lipsync_shot["id"]][ls_idx].astype(np.float32)
            ls_fr = ls_raw
            if do_bokeh and lipsync_shot["id"] in masks:
                ls_fr = apply_bokeh(
                    ls_fr,
                    masks[lipsync_shot["id"]][min(ls_idx, len(masks[lipsync_shot["id"]]) - 1)],
                    sigma=bokeh_sigma,
                    keep_foreground=keep_fg,
                )
            if not in_hero:
                if do_halation:
                    ls_fr = apply_halation(ls_fr, 0.18, amount=hal_amt)
                if do_handheld:
                    ls_fr = apply_handheld(ls_fr, t)
                if do_embers:
                    ls_fr = embers.apply(ls_fr, t, intensity=1.10)
            if t < lock.climax_vo_start_s:
                a = ease((t - lock.dissolve_start_s) / max(1e-6, lock.dissolve_dur_s))
                fr = fr * (1.0 - a) + ls_fr * a
            else:
                fr = ls_fr
            shot = lipsync_shot
            idx = ls_idx
            kind = "lipsync"
            raw = ls_raw

        # Cold-open dissolve from texture into the next subject shot.
        dissolve = shot.get("dissolve") or {}
        if dissolve and t >= float(dissolve.get("start", shot["end"])):
            dest_id = dissolve.get("toShot")
            dest = next((s for s in shots if s["id"] == dest_id), None)
            if dest is not None:
                d0 = float(dissolve["start"])
                d1 = float(shot["end"])
                a = ease((t - d0) / max(1e-6, d1 - d0))
                dest_local = max(0.0, t - d0)
                dest_idx = min(len(decoded[dest["id"]]) - 1, int(round(dest_local * fps)))
                dest_fr = decoded[dest["id"]][dest_idx].astype(np.float32)
                if do_bokeh and dest["id"] in masks:
                    dest_fr = apply_bokeh(
                        dest_fr,
                        masks[dest["id"]][min(dest_idx, len(masks[dest["id"]]) - 1)],
                        sigma=bokeh_sigma,
                        keep_foreground=keep_fg,
                    )
                if do_halation:
                    dest_fr = apply_halation(dest_fr, 0.10, amount=hal_amt)
                if do_handheld:
                    dest_fr = apply_handheld(dest_fr, t)
                fr = fr * (1.0 - a) + dest_fr * a

        def _overlay_cards(frame: np.ndarray) -> np.ndarray:
            for card in spec.get("cards") or []:
                if card["id"] not in cards:
                    continue
                s0, s1 = float(card["start"]), float(card["end"])
                if t < s0 or t > s1:
                    continue
                a = ease((t - s0) / 0.24) * ease((s1 - t) / 0.16)
                dy = int(round(12 * (1.0 - ease((t - s0) / 0.38))))
                ov = cards[card["id"]]
                if hook_vignette and (card.get("id") in ("hook", "attr") or card.get("vignette")):
                    frame = apply_hook_vignette(frame, ov, strength=float(look.get("hookVignetteStrength", 0.52)))
                frame = overlay_rgba(frame, ov, a, dy)
            return frame

        # Standard cards stay after look so type remains crisp.
        if not in_hero:
            fr = _overlay_cards(fr)

        # Depth-masked hero title, composited on the bokeh plate, then looked as one.
        hero_plate = None
        hero_mask = None
        if in_hero:
            a_sub = ease((t - hero_start) / 0.28) if hero_sub is not None else 0.0
            a_hero = ease((t - (hero_start + 0.15)) / 0.34)
            # Ease up once on entry, then hold the locked world-space lift.
            dy_h = int(round(16 * (1.0 - ease((t - (hero_start + 0.15)) / 0.45)))) + int(locked_shift_y)
            hero_shot = lipsync_shot if (lock is not None and lipsync_shot is not None) else next(
                (s for s in shots if s.get("kind") == "hero"), shot
            )
            h_idx = idx
            subject = raw
            hm = None
            if hero_shot["id"] in masks:
                if lock is not None and lipsync_shot is not None:
                    src_t = source_time_at_timeline(lock, t, slow_mo_hold=slow_mo)
                    h_local = src_t - float(hero_shot.get("srcStart", lock.source_start_s))
                    h_idx = min(len(decoded[hero_shot["id"]]) - 1, max(0, int(round(h_local * fps))))
                else:
                    h_local = t - float(hero_shot["start"])
                    h_idx = min(len(decoded[hero_shot["id"]]) - 1, max(0, int(round(h_local * fps))))
                hm = masks[hero_shot["id"]][min(h_idx, len(masks[hero_shot["id"]]) - 1)]
                subject = decoded[hero_shot["id"]][h_idx].astype(np.float32)
            flicker = 1.0
            if fire_flicker is not None and len(fire_flicker):
                flicker = float(fire_flicker[min(h_idx, len(fire_flicker) - 1)])
            if hm is not None:
                fr, mask_u8 = composite_behind_head_hero(
                    fr,
                    hero_title=hero_title,
                    hero_sub=hero_sub,
                    subject=subject,
                    mask=hm,
                    a_sub=a_sub,
                    a_hero=a_hero,
                    dy_h=dy_h,
                    flicker=flicker,
                    tight_matte=lock is not None,
                )
            else:
                if hero_sub is not None:
                    fr = overlay_rgba(fr, hero_sub, a_sub, 0)
                ov = hero_title.copy()
                ov[..., :3] = np.clip(ov[..., :3] * flicker, 0, 255)
                fr = overlay_rgba(fr, ov, a_hero, dy_h)
                mask_u8 = None
            # Lipsync plate previously used a fixed 0.18 flare; keep that match.
            fr = apply_shot_look(
                fr, raw, t, kind,
                do_halation=do_halation, do_handheld=do_handheld, do_embers=do_embers,
                hal_amt=hal_amt, embers=embers,
                flare=0.18 if kind in ("hero", "lipsync") else None,
            )
            hero_plate = fr.copy()
            if mask_u8 is not None:
                hero_mask = apply_handheld_mask(mask_u8, t) if do_handheld else mask_u8.astype(np.float32)
            # Cards after look, then put the looked head back on top so type never covers the face.
            fr = _overlay_cards(fr)
            if hero_plate is not None and hero_mask is not None:
                fr = paste_hero_subject(fr, hero_plate, hero_mask)

        # Seamless loop: after a calm gaze hold, swell the opening texture back.
        if t >= loop_start:
            prog = ease((t - loop_start) / max(1e-6, duration - loop_start))
            rem = n_frames - 1 - n
            f_idx = (len(texture_frames) - rem) % len(texture_frames)
            fl_end = texture_frames[f_idx].astype(np.float32)
            if do_halation:
                fl_end = apply_halation(fl_end, 0.25, amount=hal_amt)
            if do_embers:
                fl_end = embers.apply(fl_end, t, 0.90)
            fr = fr * (1.0 - prog) + fl_end * prog
        elif t >= gaze_hold:
            # Hold the hero frame's calm; no extra treatment required.
            pass

        fr = apply_letterbox(fr, letterbox_at(t, spec))
        out = np.clip(fr, 0, 255).astype(np.uint8)
        if first_frame is None:
            first_frame = out.copy()
        last_frame = out
        enc.stdin.write(out.tobytes())

    enc.stdin.close()
    enc.wait()
    loop_delta = None
    if first_frame is not None and last_frame is not None:
        loop_delta = float(np.mean(np.abs(first_frame.astype(np.float32) - last_frame.astype(np.float32))))
    report = {
        "frames": n_frames,
        "duration": round(n_frames / fps, 3),
        "output": out_mp4,
        "loopMeanAbsDiff": None if loop_delta is None else round(loop_delta, 3),
    }
    with open(os.path.join(work_dir, "picture_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(f"rendered {n_frames} frames -> {out_mp4}  loop_delta={report['loopMeanAbsDiff']}")
    return report
