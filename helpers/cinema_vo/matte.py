"""Foreground mattes for cinema bokeh and the behind-head hero title.

Standing hero path: full-resolution `birefnet-portrait` plus RGB guided-filter
hair refinement, cached as `.npy` for fast re-renders. Fallbacks: rembg, GrabCut,
or a synthetic ellipse for smoke tests.
"""
from __future__ import annotations

import os
from typing import Any

import numpy as np

from .presets import GUIDED_EPS, GUIDED_RADIUS, MATTE_BACKEND

try:
    import cv2
except ImportError:  # pragma: no cover
    cv2 = None

_REMBG_SESSIONS: dict[str, Any] = {}


def _ensure_cv2():
    if cv2 is None:
        raise SystemExit("OpenCV is required for cinema mattes: pip install -r requirements.txt")


def synthetic_person_mask(h: int, w: int, cx: float = 0.52, cy: float = 0.48) -> np.ndarray:
    _ensure_cv2()
    mask = np.zeros((h, w), np.uint8)
    cv2.ellipse(mask, (int(cx * w), int(cy * h)), (int(0.18 * w), int(0.28 * h)), 0, 0, 360, 255, -1)
    cv2.ellipse(mask, (int(cx * w), int(0.28 * h)), (int(0.10 * w), int(0.09 * h)), 0, 0, 360, 255, -1)
    # Keep a short feather only; v6 head-matte QC wants sharp hair edges, not a halo.
    mask = cv2.GaussianBlur(mask, (5, 5), 0)
    return mask


def grabcut_mask(frame_rgb: np.ndarray) -> np.ndarray:
    """Cheap fallback matte: center-weighted GrabCut. Not as clean as rembg."""
    _ensure_cv2()
    h, w = frame_rgb.shape[:2]
    bgr = cv2.cvtColor(frame_rgb, cv2.COLOR_RGB2BGR)
    mask = np.zeros((h, w), np.uint8)
    rect = (int(0.18 * w), int(0.08 * h), int(0.64 * w), int(0.84 * h))
    bgd = np.zeros((1, 65), np.float64)
    fgd = np.zeros((1, 65), np.float64)
    try:
        cv2.grabCut(bgr, mask, rect, bgd, fgd, 3, cv2.GC_INIT_WITH_RECT)
        out = np.where((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
    except Exception:
        out = synthetic_person_mask(h, w)
    out = cv2.GaussianBlur(out, (15, 15), 0)
    return out


def _box(img: np.ndarray, r: int) -> np.ndarray:
    k = max(1, 2 * int(r) + 1)
    return cv2.boxFilter(img, ddepth=-1, ksize=(k, k), normalize=True, borderType=cv2.BORDER_REFLECT)


def rgb_guided_filter(
    guide_rgb: np.ndarray,
    src: np.ndarray,
    radius: int = GUIDED_RADIUS,
    eps: float = GUIDED_EPS,
) -> np.ndarray:
    """RGB guided filter for hair-edge refinement. Returns float32 in 0..1."""
    _ensure_cv2()
    I = np.asarray(guide_rgb, dtype=np.float32) / 255.0
    p = np.asarray(src, dtype=np.float32)
    if p.max() > 1.5:
        p = p / 255.0
    if I.ndim == 2:
        I = np.repeat(I[..., None], 3, axis=2)
    r = max(1, int(radius))
    eps = float(eps)
    mean_p = _box(p, r)
    ones = np.ones(p.shape, dtype=np.float32)
    # Per-channel guided filter, then average. Avoids a full 3x3 covariance solve
    # while still pulling the matte onto RGB hair edges.
    acc = np.zeros_like(p)
    for c in range(3):
        g = I[..., c]
        mean_i = _box(g, r)
        mean_ip = _box(g * p, r)
        mean_ii = _box(g * g, r)
        var_i = mean_ii - mean_i * mean_i
        cov_ip = mean_ip - mean_i * mean_p
        a = cov_ip / (var_i + eps)
        b = mean_p - a * mean_i
        acc += _box(a, r) * g + _box(b, r)
    out = acc / 3.0
    return np.clip(out, 0.0, 1.0)


def refine_hair_mask(frame_rgb: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """Snap a coarse portrait matte to RGB hair edges. Full resolution."""
    _ensure_cv2()
    h, w = frame_rgb.shape[:2]
    if mask.shape[:2] != (h, w):
        mask = cv2.resize(mask.astype(np.uint8), (w, h), interpolation=cv2.INTER_LINEAR)
    refined = rgb_guided_filter(frame_rgb, mask)
    # Keep the core solid; let the filter decide only the hair fringe.
    core = cv2.erode((mask >= 200).astype(np.uint8) * 255, np.ones((3, 3), np.uint8), iterations=1)
    out = refined.copy()
    out[core >= 128] = np.maximum(out[core >= 128], 0.92)
    return np.clip(out * 255.0, 0, 255).astype(np.uint8)


def _rembg_session(model: str):
    if model in _REMBG_SESSIONS:
        return _REMBG_SESSIONS[model]
    from rembg import new_session  # type: ignore

    session = new_session(model)
    _REMBG_SESSIONS[model] = session
    return session


def rembg_mask(frame_rgb: np.ndarray, model: str | None = None) -> np.ndarray:
    from rembg import remove  # type: ignore
    from PIL import Image

    img = Image.fromarray(frame_rgb)
    kwargs: dict[str, Any] = {}
    if model:
        try:
            kwargs["session"] = _rembg_session(model)
        except Exception as exc:
            print(f"rembg model {model} unavailable ({exc}); using default rembg")
    cut = remove(img, **kwargs)
    arr = np.asarray(cut)
    if arr.ndim == 3 and arr.shape[2] == 4:
        return arr[..., 3]
    return grabcut_mask(frame_rgb)


def resolve_backend(name: str | None) -> str:
    name = (name or "auto").lower()
    if name != "auto":
        return name
    try:
        import rembg  # noqa: F401
        return MATTE_BACKEND
    except Exception:
        return "grabcut"


def matte_frame(frame_rgb: np.ndarray, backend: str, *, refine: bool = True) -> np.ndarray:
    backend = resolve_backend(backend)
    if backend == "synthetic":
        h, w = frame_rgb.shape[:2]
        mask = synthetic_person_mask(h, w)
        return refine_hair_mask(frame_rgb, mask) if refine else mask
    if backend in ("birefnet-portrait", "birefnet_portrait", "rembg"):
        model = "birefnet-portrait" if backend != "rembg" else None
        try:
            mask = rembg_mask(frame_rgb, model=model)
        except Exception as exc:
            print(f"{backend} unavailable ({exc}); falling back to grabcut")
            mask = grabcut_mask(frame_rgb)
        return refine_hair_mask(frame_rgb, mask) if refine else mask
    if backend == "none":
        h, w = frame_rgb.shape[:2]
        return np.full((h, w), 255, np.uint8)
    mask = grabcut_mask(frame_rgb)
    return refine_hair_mask(frame_rgb, mask) if refine else mask


# 5-frame temporal kernel for full-res hero / lip-sync stacks. Hair edges
# chatter when each frame is matted independently; this weighted blend kills
# the shimmer without growing a bright fringe.
TEMPORAL_SMOOTH_KERNEL = (0.1, 0.2, 0.4, 0.2, 0.1)


def temporal_smooth_masks(
    masks: np.ndarray,
    kernel: tuple[float, ...] | list[float] = TEMPORAL_SMOOTH_KERNEL,
) -> np.ndarray:
    """Blend adjacent full-res mattes and keep hair edges tight.

    Edge frames replicate the nearest sample. Confident background stays
    background so the temporal blend cannot paint a halo outside the current
    silhouette. The current-frame core stays solid.
    """
    _ensure_cv2()
    arr = np.asarray(masks)
    if arr.ndim != 3 or arr.shape[0] == 0:
        return arr
    if arr.shape[0] == 1:
        return arr.astype(np.uint8, copy=False)
    weights = np.asarray(kernel, dtype=np.float32)
    if weights.size < 1:
        return np.clip(arr, 0, 255).astype(np.uint8)
    weights = weights / float(weights.sum())
    radius = int(weights.size // 2)
    n, h, w = arr.shape
    src = arr.astype(np.float32)
    out = np.empty_like(src)
    for i in range(n):
        acc = np.zeros((h, w), dtype=np.float32)
        for j, wgt in enumerate(weights):
            idx = min(n - 1, max(0, i + (j - radius)))
            acc += float(wgt) * src[idx]
        cur = src[i]
        # Snap near-binary values so a mid-alpha halo cannot bloom.
        acc[acc < 12.0] = 0.0
        acc[acc > 243.0] = 255.0
        # Never raise pixels that are background on the current frame.
        bg = cur <= 8.0
        acc[bg] = np.minimum(acc[bg], cur[bg])
        # Keep the current core solid.
        core = cur >= 250.0
        acc[core] = np.maximum(acc[core], cur[core])
        out[i] = acc
    return np.clip(out, 0, 255).astype(np.uint8)


def build_shot_mattes(
    frames: list[np.ndarray],
    backend: str,
    out_path: str | None = None,
    stride: int = 1,
    *,
    full_res: bool = True,
) -> np.ndarray:
    """Return uint8 masks. Hero / lip-sync caches stay full-res for hair QC."""
    _ensure_cv2()
    masks = []
    last = None
    h, w = frames[0].shape[:2]
    for i, fr in enumerate(frames):
        if last is None or i % max(1, stride) == 0:
            m = matte_frame(fr, backend, refine=True)
            if full_res:
                last = m
            else:
                last = cv2.resize(m, (max(1, w // 3), max(1, h // 3)), interpolation=cv2.INTER_AREA)
        masks.append(last)
    arr = np.stack(masks, axis=0)
    if full_res:
        arr = temporal_smooth_masks(arr)
    if out_path:
        os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
        np.save(out_path, arr)
    return arr


def load_masks(path: str, expect_hw: tuple[int, int] | None = None) -> np.ndarray | None:
    """Load a cached mask stack. Returns None when the cache is stale / wrong size."""
    if not os.path.exists(path):
        return None
    arr = np.load(path)
    if expect_hw is not None and (arr.shape[-2] != expect_hw[0] or arr.shape[-1] != expect_hw[1]):
        return None
    return arr


def load_or_build_mattes(
    frames: list[np.ndarray],
    backend: str,
    mask_path: str,
    stride: int = 1,
    *,
    full_res: bool = True,
    expect_hw: tuple[int, int] | None = None,
) -> np.ndarray:
    """Load a cached stack, or build one. Full-res caches get temporal smoothing.

    Older `mask_<shot>.npy` caches are reused and smoothed once into
    `mask_<shot>_t5.npy` so a re-render does not have to rematte every frame.
    """
    _ensure_cv2()
    hw = expect_hw or (frames[0].shape[0], frames[0].shape[1])
    smooth_path = mask_path
    if full_res:
        root, ext = os.path.splitext(mask_path)
        smooth_path = f"{root}_t5{ext or '.npy'}"
    cached = load_masks(smooth_path, expect_hw=hw)
    if cached is not None:
        return cached
    if full_res:
        legacy = load_masks(mask_path, expect_hw=hw)
        if legacy is not None:
            smoothed = temporal_smooth_masks(legacy)
            os.makedirs(os.path.dirname(os.path.abspath(smooth_path)) or ".", exist_ok=True)
            np.save(smooth_path, smoothed)
            return smoothed
    return build_shot_mattes(frames, backend, smooth_path, stride=stride, full_res=full_res)


def expand_foreground_mask(person_mask: np.ndarray) -> np.ndarray:
    """Keep the subject AND the chair / immediate foreground sharp.

    Far-background-only bokeh: dilate the person matte and union a soft seat
    band under the lowest occupied pixels so person-only AI bokeh cannot blur
    the chair around the body.
    """
    _ensure_cv2()
    mask = np.asarray(person_mask)
    if mask.dtype != np.uint8:
        mask = np.clip(mask, 0, 255).astype(np.uint8)
    h, w = mask.shape[:2]
    k = max(9, int(round(min(h, w) * 0.035)))
    if k % 2 == 0:
        k += 1
    dil = cv2.dilate(mask, np.ones((k, k), np.uint8), iterations=2)
    ys, xs = np.where(mask >= 128)
    keep = dil.astype(np.float32)
    if ys.size:
        y_seat = int(ys.max())
        x0 = max(0, int(xs.min()) - int(0.08 * w))
        x1 = min(w, int(xs.max()) + int(0.08 * w))
        y0 = max(0, y_seat - int(0.04 * h))
        y1 = min(h, y_seat + int(0.22 * h))
        band = np.zeros((h, w), dtype=np.float32)
        band[y0:y1, x0:x1] = 255.0
        band = cv2.GaussianBlur(band, (0, 0), max(3.0, 0.012 * h))
        keep = np.maximum(keep, band)
    keep = cv2.GaussianBlur(keep, (0, 0), 2.0)
    return np.clip(keep, 0, 255).astype(np.uint8)
