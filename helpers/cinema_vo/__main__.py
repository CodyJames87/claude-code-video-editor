"""CLI for the Cinema Voiceover B-Roll Reel pipeline.

  python helpers/cinema_vo.py storyboard --spec cinema/<name>.json
  python helpers/cinema_vo.py vo|mix|text|render|qc|all --spec cinema/<name>.json
  python helpers/cinema_vo.py smoke
"""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
HELPERS = os.path.dirname(HERE)
ROOT = os.path.dirname(HELPERS)
if HELPERS not in sys.path:
    sys.path.insert(0, HELPERS)

from cinema_vo.mix import export_voice_ambient_variant, mix_soundtrack  # noqa: E402
from cinema_vo.picture import render_picture  # noqa: E402
from cinema_vo.qc import run_qc  # noqa: E402
from cinema_vo.sample import build_sample  # noqa: E402
from cinema_vo.spec import bind_paths, load_spec, storyboard_gate, validate_spec, work_dir  # noqa: E402
from cinema_vo.text import render_spec_cards  # noqa: E402
from cinema_vo.vo import splice_voiceover  # noqa: E402


def _load(path: str, *, require_media: bool, smoke: bool) -> dict:
    spec = load_spec(path)
    errs = validate_spec(spec, require_media=require_media, smoke=smoke or bool(spec.get("smoke")))
    if errs:
        print("SPEC FAIL:")
        for e in errs:
            print("  " + e)
        raise SystemExit(4)
    return bind_paths(spec)


def cmd_storyboard(args: argparse.Namespace) -> None:
    spec = _load(args.spec, require_media=False, smoke=False)
    storyboard_gate(spec, allow_unapproved=True)
    if not (spec.get("storyboard") or {}).get("approved"):
        print("Waiting for the creator to approve the storyboard.")
        raise SystemExit(2)


def cmd_vo(args: argparse.Namespace) -> None:
    spec = _load(args.spec, require_media=True, smoke=False)
    splice_voiceover(spec, work_dir(spec))


def cmd_mix(args: argparse.Namespace) -> None:
    spec = _load(args.spec, require_media=False, smoke=False)
    mix_soundtrack(spec, work_dir(spec))


def cmd_text(args: argparse.Namespace) -> None:
    spec = _load(args.spec, require_media=False, smoke=False)
    wd = work_dir(spec)
    written = render_spec_cards(spec, os.path.join(wd, "text"))
    os.makedirs(os.path.join(wd, "text"), exist_ok=True)
    with open(os.path.join(wd, "text", "cards.json"), "w", encoding="utf-8") as f:
        json.dump(written, f, indent=2)


def cmd_render(args: argparse.Namespace) -> None:
    spec = _load(args.spec, require_media=True, smoke=False)
    wd = work_dir(spec)
    out = os.path.join(wd, f"{spec['name']}-shorts.mp4")
    render_picture(spec, wd, out, max_frames=args.max_frames)


def cmd_stems(args: argparse.Namespace) -> None:
    spec = _load(args.spec, require_media=False, smoke=False)
    wd = work_dir(spec)
    video = args.video or os.path.join(wd, f"{spec['name']}-shorts.mp4")
    va_wav = os.path.join(wd, "mix_voice_ambient.wav")
    dest = args.out or os.path.join(wd, f"{spec['name']}-voice-ambient.mp4")
    if not os.path.exists(va_wav):
        raise SystemExit("mix_voice_ambient.wav missing; run mix or all first")
    export_voice_ambient_variant(video, va_wav, dest)
    print(f"VOICE+AMBIENT  {dest}  (-c:v copy; pair a licensed track in-app)")


def cmd_qc(args: argparse.Namespace) -> None:
    spec = _load(args.spec, require_media=False, smoke=False)
    wd = work_dir(spec)
    video = args.video or os.path.join(wd, f"{spec['name']}-shorts.mp4")
    report = run_qc(spec, wd, video, transcribe=args.transcribe)
    if report["verdict"] != "PASS":
        raise SystemExit(1)


def cmd_all(args: argparse.Namespace) -> None:
    spec = _load(args.spec, require_media=True, smoke=False)
    storyboard_gate(spec, allow_unapproved=args.allow_unapproved or bool(spec.get("smoke")))
    wd = work_dir(spec)
    os.makedirs(wd, exist_ok=True)
    splice_voiceover(spec, wd)
    mix_soundtrack(spec, wd)
    written = render_spec_cards(spec, os.path.join(wd, "text"))
    with open(os.path.join(wd, "text", "cards.json"), "w", encoding="utf-8") as f:
        json.dump(written, f, indent=2)
    out = os.path.join(wd, f"{spec['name']}-shorts.mp4")
    render_picture(spec, wd, out, max_frames=args.max_frames)
    report = run_qc(spec, wd, out, transcribe=args.transcribe)
    print(f"ALL DONE  {out}  QC={report['verdict']}")
    if report["verdict"] != "PASS":
        raise SystemExit(1)


def cmd_smoke(args: argparse.Namespace) -> None:
    out = args.out or os.path.join(ROOT, "out", "cinema-smoke")
    spec_path = build_sample(out, smoke=True)
    ns = argparse.Namespace(
        spec=spec_path, allow_unapproved=True, max_frames=args.max_frames,
        transcribe=False, video=None,
    )
    cmd_all(ns)
    print("CINEMA SMOKE OK")


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Cinema Voiceover B-Roll Reel pipeline")
    sub = p.add_subparsers(dest="cmd", required=True)

    def add_spec(sp):
        sp.add_argument("--spec", required=True)

    sp = sub.add_parser("storyboard"); add_spec(sp); sp.set_defaults(func=cmd_storyboard)
    sp = sub.add_parser("vo"); add_spec(sp); sp.set_defaults(func=cmd_vo)
    sp = sub.add_parser("mix"); add_spec(sp); sp.set_defaults(func=cmd_mix)
    sp = sub.add_parser("text"); add_spec(sp); sp.set_defaults(func=cmd_text)
    sp = sub.add_parser("render"); add_spec(sp)
    sp.add_argument("--max-frames", type=int, default=None)
    sp.set_defaults(func=cmd_render)
    sp = sub.add_parser("qc"); add_spec(sp)
    sp.add_argument("--video"); sp.add_argument("--transcribe", action="store_true")
    sp.set_defaults(func=cmd_qc)
    sp = sub.add_parser("stems"); add_spec(sp)
    sp.add_argument("--video"); sp.add_argument("--out")
    sp.set_defaults(func=cmd_stems)
    sp = sub.add_parser("all"); add_spec(sp)
    sp.add_argument("--allow-unapproved", action="store_true")
    sp.add_argument("--max-frames", type=int, default=None)
    sp.add_argument("--transcribe", action="store_true")
    sp.set_defaults(func=cmd_all)
    sp = sub.add_parser("smoke")
    sp.add_argument("--out")
    sp.add_argument("--max-frames", type=int, default=None)
    sp.set_defaults(func=cmd_smoke)

    args = p.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
