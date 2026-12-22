"""Load and validate a Cinema Voiceover B-Roll spec. Storyboard gate lives here."""
from __future__ import annotations

import json
import os
import re
from typing import Any

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
NAME_RE = re.compile(r"^[a-z0-9-]+$")


def load_spec(path: str) -> dict[str, Any]:
    with open(path, encoding="utf-8") as f:
        spec = json.load(f)
    spec["_path"] = os.path.abspath(path)
    spec["_dir"] = os.path.dirname(os.path.abspath(path))
    return spec


def resolve_path(spec: dict[str, Any], value: str | None) -> str | None:
    if not value:
        return None
    if os.path.isabs(value):
        return value
    cand = os.path.join(ROOT, value)
    if os.path.exists(cand):
        return cand
    return os.path.join(spec.get("_dir", ROOT), value)


def work_dir(spec: dict[str, Any]) -> str:
    out = (spec.get("output") or {}).get("dir") or f"out/{spec['name']}"
    if not os.path.isabs(out):
        out = os.path.join(ROOT, out)
    return out


def validate_spec(spec: dict[str, Any], *, require_media: bool = True, smoke: bool = False) -> list[str]:
    errs: list[str] = []
    name = spec.get("name")
    if not name or not NAME_RE.match(str(name)):
        errs.append("name must be kebab-case")
    if spec.get("profile") not in (None, "cinema-voiceover-broll"):
        errs.append("profile must be cinema-voiceover-broll")
    if int(spec.get("width", 1080)) != 1080 or int(spec.get("height", 1920)) != 1920:
        if not smoke:
            errs.append("format is 1080x1920")
    if int(spec.get("fps", 30)) != 30:
        errs.append("fps must be 30")

    sb = spec.get("storyboard") or {}
    if not sb.get("hook"):
        errs.append("storyboard.hook is required (verbatim spoken hook)")
    if sb.get("quotesSomeone") and not sb.get("attribution"):
        errs.append("storyboard.attribution is required when quoting someone")
    if not sb.get("acts"):
        errs.append("storyboard.acts (3-act description) is required")
    music = spec.get("music")
    if not isinstance(music, dict) or "enabled" not in music:
        errs.append("music.enabled must be set true or false")
    elif music.get("enabled") and not (sb.get("music") or music.get("score")):
        errs.append("storyboard.music / music.score must describe the continuous score when music is ON")
    from .score import assert_continuous_score_spec
    if isinstance(music, dict):
        errs.extend(assert_continuous_score_spec(music if "enabled" in music else {**music, "enabled": False}))
    pauses = sb.get("pauses")
    if not pauses:
        errs.append("storyboard.pauses must list the intentional breathing pauses")

    vo = spec.get("voiceover") or {}
    if require_media:
        src = resolve_path(spec, vo.get("src"))
        if not src or not os.path.exists(src):
            errs.append(f"voiceover.src missing: {vo.get('src')}")
    phrases = vo.get("phrases") or []
    if len(phrases) < 2:
        errs.append("voiceover.phrases needs at least a hook and a landing line")
    for i, ph in enumerate(phrases):
        if "start" not in ph or "end" not in ph:
            errs.append(f"phrase {i} needs start and end (source seconds)")
        fade = float(ph.get("fadeMs", 110))
        if fade < 25:
            errs.append(f"phrase {i} fadeMs is too short to land a consonant")

    shots = spec.get("shots") or []
    if not shots:
        errs.append("shots[] is required")
    kinds = [s.get("kind") for s in shots]
    if shots and shots[0].get("kind") != "texture":
        errs.append("Frame 1 must be a pure texture / atmosphere cold open (shots[0].kind = texture)")
    if "flash" not in kinds and not smoke:
        errs.append("include a macro texture flash cut (kind=flash) into Act 2")
    if not smoke:
        for s in shots:
            if s.get("kind") in ("flash", "texture") and s.get("crop") not in (None, "tight", "macro"):
                errs.append(f"shot {s.get('id')} macro / texture must use a tight crop")
            if s.get("kind") == "subject" and s.get("staticHold") and float(s.get("end", 0)) - float(s.get("start", 0)) > 3.5:
                errs.append(f"shot {s.get('id')} is a long static seated hold; use kinetic B-roll (walk-in, sit, cutaway)")
        look = spec.get("look") or {}
        if look.get("bokehSigma") is not None and abs(float(look["bokehSigma"]) - 6.5) > 0.6:
            errs.append("look.bokehSigma should stay near 6.5 (far-background blur only)")
        if look.get("emberCount") is not None:
            n = int(look["emberCount"])
            if n < 25 or n > 28:
                errs.append("look.emberCount must stay in the 25-28 sweet spot")
    if require_media:
        for s in shots:
            p = resolve_path(spec, s.get("src"))
            if not p or not os.path.exists(p):
                errs.append(f"shot {s.get('id')} src missing: {s.get('src')}")

    cards = spec.get("cards") or []
    for c in cards:
        text = " ".join(
            (ln.get("text") if isinstance(ln, dict) else str(ln))
            for ln in (c.get("lines") or [{"text": c.get("text", "")}])
        )
        spoken = " ".join(ph.get("text", "") for ph in phrases).lower()
        # Attribution cards may paraphrase the credit line; spoken cards must match VO.
        if c.get("role") != "attribution" and text:
            token = re.sub(r"[^a-z0-9 ]", "", text.lower()).split()
            if token and not any(tok in spoken for tok in token if len(tok) > 3):
                errs.append(f"card {c.get('id')} words must match the voiceover (got {text!r})")

    from .lipsync import validate_lipsync_reveal
    errs.extend(validate_lipsync_reveal(spec, require_media=require_media))
    return errs


def storyboard_gate(spec: dict[str, Any], *, allow_unapproved: bool = False) -> None:
    sb = spec.get("storyboard") or {}
    print("=== STORYBOARD GATE ===")
    print(f"  hook:         {sb.get('hook')}")
    print(f"  attribution:  {sb.get('attribution') or '(none)'}")
    print(f"  truth:        {sb.get('truth') or '(unset)'}")
    acts = sb.get("acts") or {}
    for k in ("act1", "cut", "act2"):
        print(f"  {k:12s}  {acts.get(k, '')}")
    print(f"  music:        {'ON' if (spec.get('music') or {}).get('enabled') else 'OFF'}")
    print(f"  score:        {(sb.get('music') or (spec.get('music') or {}).get('score') or '')}")
    print("  score arch:   one continuous uncut slice through the Turn and lip-sync (no silence dip)")
    print(f"  b-roll:       {sb.get('broll') or 'kinetic: walk-in / sit / atmospheric cutaways; no bystander limbs'}")
    print("  pauses:")
    for p in sb.get("pauses") or []:
        print(f"    after {p.get('after')}: {p.get('seconds')}s — {p.get('why')}")
    from .lipsync import lipsync_enabled, lock_from_spec
    if lipsync_enabled(spec):
        lock = lock_from_spec(spec)
        print("  payoff:       v6 Lip-Sync Reveal")
        if lock is not None:
            print(
                f"    dissolve {lock.dissolve_dur_s:.2f}s @ {lock.dissolve_start_s:.2f}s  "
                f"lip-sync {lock.climax_vo_start_s:.2f}-{lock.climax_vo_end_s:.2f}s  "
                f"hold {lock.post_hold_s:.2f}s  source {lock.source_start_s:.2f}-{lock.source_end_s:.2f}s  "
                f"drift {lock.drift_frames:.0f}f"
            )
    else:
        print("  payoff:       lipsync_reveal OFF")
    approved = bool(sb.get("approved"))
    print(f"  approved:     {approved}")
    if not approved and not allow_unapproved:
        raise SystemExit(
            "STORYBOARD GATE: not approved. Show the creator the storyboard and wait. "
            "Set storyboard.approved = true only after they OK it."
        )


def bind_paths(spec: dict[str, Any]) -> dict[str, Any]:
    spec = json.loads(json.dumps(spec))  # shallow-safe copy of JSON types
    vo = spec.setdefault("voiceover", {})
    if vo.get("src"):
        vo["src"] = resolve_path(spec, vo["src"])
    music = spec.setdefault("music", {})
    if music.get("src"):
        music["src"] = resolve_path(spec, music["src"])
    amb = spec.setdefault("ambience", {})
    if amb.get("src"):
        amb["src"] = resolve_path(spec, amb["src"])
    for shot in spec.get("shots") or []:
        if shot.get("src"):
            shot["src"] = resolve_path(spec, shot["src"])
    reveal = spec.get("lipsync_reveal")
    if isinstance(reveal, dict) and reveal.get("src"):
        reveal["src"] = resolve_path(spec, reveal["src"])
    return spec
