"""Emotional-arc cinema typography: editorial serif Act 1, condensed display Act 2."""
from __future__ import annotations

import os
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FONTS = os.path.join(ROOT, "public", "fonts")

FONT_SERIF_SC = os.path.join(FONTS, "CormorantSC-SemiBold.ttf")
FONT_SERIF_IT = os.path.join(FONTS, "CrimsonText-Italic.ttf")
FONT_SERIF_BI = os.path.join(FONTS, "CrimsonText-BoldItalic.ttf")
FONT_SANS_BOLD = os.path.join(FONTS, "BarlowCondensed-ExtraBold.ttf")

STYLE_FONTS = {
    "serif-sc": FONT_SERIF_SC,
    "serif-italic": FONT_SERIF_IT,
    "serif-bold-italic": FONT_SERIF_BI,
    "display": FONT_SANS_BOLD,
}

WHITE = (255, 255, 255, 255)
WARM_W = (246, 240, 232, 255)
# Accent defaults; overridden from brand.config.json when present.
ORANGE = (255, 87, 34, 255)
EMBER_O = (255, 118, 48, 255)

W, H = 1080, 1920
SAFE = {"x0": 80, "y0": 140, "x1": 1000, "y1": 1680}


def _hex_rgba(value: str, alpha: int = 255) -> tuple[int, int, int, int]:
    h = value.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha)


def brand_colors() -> dict[str, tuple[int, int, int, int]]:
    path = os.path.join(ROOT, "brand.config.json")
    accent = "#FF5722"
    try:
        import json
        with open(path, encoding="utf-8") as fh:
            accent = json.load(fh).get("accent", accent)
    except Exception:
        pass
    acc = _hex_rgba(accent)
    ember = (
        min(255, acc[0] + 0),
        min(255, acc[1] + 31),
        min(255, acc[2] + 14),
        255,
    )
    return {"white": WHITE, "warm": WARM_W, "accent": acc, "ember": ember}


def resolve_font(style: str) -> str:
    path = STYLE_FONTS.get(style, FONT_SANS_BOLD)
    if os.path.exists(path):
        return path
    fallbacks = {
        "serif-sc": "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
        "serif-italic": "/usr/share/fonts/truetype/liberation/LiberationSerif-Italic.ttf",
        "serif-bold-italic": "/usr/share/fonts/truetype/liberation/LiberationSerif-BoldItalic.ttf",
        "display": "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    }
    fb = fallbacks.get(style, fallbacks["display"])
    if os.path.exists(fb):
        return fb
    raise FileNotFoundError(f"cinema font missing for style {style}: {path}")


def _line_width(font: ImageFont.FreeTypeFont, line: list[tuple[str, tuple]], tracking: float) -> float:
    w = 0.0
    for text, _ in line:
        for i, ch in enumerate(text):
            w += font.getlength(ch)
            if i < len(text) - 1:
                w += tracking
        w += tracking
    return max(0.0, w - tracking)


def render_card(
    lines: list[list[tuple[str, tuple]]],
    size: int,
    cx: float,
    cy: float,
    maxw: float,
    letter_spacing: float = 0.0,
    lh_mult: float = 1.0,
    font_path: str | None = None,
    soft_dof: float = 0.0,
    bottom_fire_glow: bool = False,
    canvas: tuple[int, int] = (W, H),
) -> tuple[int, tuple | None, Image.Image]:
    font_path = font_path or FONT_SANS_BOLD
    font = ImageFont.truetype(font_path, size)
    widths = [_line_width(font, ln, letter_spacing) for ln in lines]
    if widths and max(widths) > maxw:
        size = max(12, int(size * maxw / max(widths)))
        font = ImageFont.truetype(font_path, size)
        widths = [_line_width(font, ln, letter_spacing) for ln in lines]
    lh = int(size * lh_mult)
    txt = Image.new("RGBA", canvas, (0, 0, 0, 0))
    draw = ImageDraw.Draw(txt)
    asc, desc = font.getmetrics()
    y0 = cy - lh * len(lines) / 2.0
    for i, ln in enumerate(lines):
        x = cx - widths[i] / 2.0
        for text, color in ln:
            for ch in text:
                draw.text((x, y0 + i * lh + (lh - (asc + desc)) / 2.0), ch, font=font, fill=color, anchor="la")
                x += font.getlength(ch) + letter_spacing

    if bottom_fire_glow:
        arr = np.asarray(txt, dtype=np.float32)
        bbox = txt.getbbox()
        if bbox:
            _, by0, _, by1 = bbox
            grad = np.zeros((canvas[1], 1), dtype=np.float32)
            h_b = max(1, by1 - by0)
            ys = np.arange(by0, by1)
            rel = np.clip((ys - (by0 + 0.45 * h_b)) / (0.55 * h_b), 0.0, 1.0) ** 1.5
            grad[by0:by1, 0] = rel
            arr[..., 0] = np.clip(arr[..., 0] + 22.0 * grad, 0, 255)
            arr[..., 1] = np.clip(arr[..., 1] + 75.0 * grad, 0, 255)
            arr[..., 2] = np.clip(arr[..., 2] + 18.0 * grad, 0, 255)
            txt = Image.fromarray(arr.astype(np.uint8), "RGBA")

    if soft_dof > 0:
        txt = txt.filter(ImageFilter.GaussianBlur(soft_dof))

    alpha = txt.split()[3]
    sh = Image.new("RGBA", canvas, (0, 0, 0, 0))
    sh.putalpha(alpha.filter(ImageFilter.GaussianBlur(14)).point(lambda v: int(v * 0.85)))
    sh2 = Image.new("RGBA", canvas, (0, 0, 0, 0))
    sh2.putalpha(alpha.filter(ImageFilter.GaussianBlur(4)).point(lambda v: int(v * 0.65)))
    out = Image.alpha_composite(Image.alpha_composite(sh, sh2), txt)
    return size, out.getbbox(), out


def card_lines(card: dict[str, Any], colors: dict) -> list[list[tuple[str, tuple]]]:
    raw = card.get("lines") or [{"text": card.get("text", ""), "color": "warm"}]
    lines = []
    for ln in raw:
        if isinstance(ln, str):
            ln = {"text": ln, "color": "warm"}
        key = ln.get("color", "warm")
        lines.append([(ln.get("text", ""), colors.get(key, colors["warm"]))])
    return lines


def render_spec_cards(spec: dict[str, Any], out_dir: str) -> dict[str, Any]:
    os.makedirs(out_dir, exist_ok=True)
    colors = brand_colors()
    w = int(spec.get("width", W))
    h = int(spec.get("height", H))
    written = {}
    cards = list(spec.get("cards") or [])
    hero = spec.get("hero") or {}
    if hero.get("sub"):
        cards.append({
            "id": "hero_sub",
            "style": hero["sub"].get("style", "display"),
            "lines": hero["sub"].get("lines") or [{"text": hero["sub"].get("text", ""), "color": "white"}],
            "size": hero["sub"].get("size", 74),
            "cx": hero["sub"].get("cx", 775),
            "cy": hero["sub"].get("cy", 190),
            "maxw": hero["sub"].get("maxw", 520),
            "tracking": hero["sub"].get("tracking", 7),
            "softDof": hero["sub"].get("softDof", 0.4),
        })
    if hero.get("title"):
        title = hero["title"]
        lines = title.get("lines") or ["DO IT", "AGAIN."]
        cards.append({
            "id": "hero_title",
            "style": title.get("style", "display"),
            "lines": [{"text": t, "color": title.get("color", "accent")} if isinstance(t, str) else t for t in lines],
            "size": title.get("size", 172),
            "cx": title.get("cx", 795),
            "cy": title.get("cy", 420),
            "maxw": title.get("maxw", 490),
            "tracking": title.get("tracking", 2),
            "lhMult": title.get("lhMult", 0.90),
            "softDof": title.get("softDof", 0.8),
            "fireGlow": title.get("fireGlow", True),
        })

    for card in cards:
        style = card.get("style", "display")
        size, bbox, img = render_card(
            card_lines(card, colors),
            size=int(card.get("size", 96)),
            cx=float(card.get("cx", w / 2)),
            cy=float(card.get("cy", 430)),
            maxw=float(card.get("maxw", 880)),
            letter_spacing=float(card.get("tracking", 2)),
            lh_mult=float(card.get("lhMult", 1.0)),
            font_path=resolve_font(style),
            soft_dof=float(card.get("softDof", 0.0)),
            bottom_fire_glow=bool(card.get("fireGlow", False)),
            canvas=(w, h),
        )
        path = os.path.join(out_dir, f"text_{card['id']}.png")
        img.save(path)
        safe = True
        if bbox:
            x0, y0, x1, y1 = bbox
            sx, sy = w / 1080.0, h / 1920.0
            safe = (
                x0 >= (SAFE["x0"] - 20) * sx
                and y0 >= (SAFE["y0"] - 40) * sy
                and x1 <= (SAFE["x1"] + 20) * sx
                and y1 <= SAFE["y1"] * sy
            )
        written[card["id"]] = {"path": path, "size": size, "bbox": bbox, "safe": safe, "style": style}
        print(f"  card {card['id']:16s} size={size} bbox={bbox} safe={safe}")
    return written
