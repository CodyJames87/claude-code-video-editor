"""Foreground mattes for f/1.4 cinema bokeh. rembg is optional."""
from __future__ import annotations

import os
from typing import Any

import numpy as np

try:
    import cv2
except ImportError:  # pragma: no cover
    cv2 = None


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


def rembg_mask(frame_rgb: np.ndarray) -> np.ndarray:
    from rembg import remove  # type: ignore
    from PIL import Image

    img = Image.fromarray(frame_rgb)
    cut = remove(img)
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
        return "rembg"
    except Exception:
        return "grabcut"


def matte_frame(frame_rgb: np.ndarray, backend: str) -> np.ndarray:
    backend = resolve_backend(backend)
    if backend == "synthetic":
        h, w = frame_rgb.shape[:2]
        return synthetic_person_mask(h, w)
    if backend == "rembg":
        try:
            return rembg_mask(frame_rgb)
        except Exception as exc:
            print(f"rembg unavailable ({exc}); falling back to grabcut")
            return grabcut_mask(frame_rgb)
    if backend == "none":
        h, w = frame_rgb.shape[:2]
        return np.full((h, w), 255, np.uint8)
    return grabcut_mask(frame_rgb)


def build_shot_mattes(
    frames: list[np.ndarray],
    backend: str,
    out_path: str | None = None,
    stride: int = 1,
) -> np.ndarray:
    """Return uint8 masks (n, h', w') at half-res to keep files small."""
    _ensure_cv2()
    masks = []
    last = None
    for i, fr in enumerate(frames):
        if last is None or i % max(1, stride) == 0:
            m = matte_frame(fr, backend)
            last = cv2.resize(m, (fr.shape[1] // 3, fr.shape[0] // 3), interpolation=cv2.INTER_AREA)
        masks.append(last)
    arr = np.stack(masks, axis=0)
    if out_path:
        os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
        np.save(out_path, arr)
    return arr


def load_masks(path: str) -> np.ndarray:
    return np.load(path)
