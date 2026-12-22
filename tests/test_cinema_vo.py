#!/usr/bin/env python3
"""Lightweight cinema VO pipeline checks: tails, stereo width, type, compositor smoke."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "helpers"))

from cinema_vo.audio_io import apply_stereo_width, curved_tail_fade, rms_db  # noqa: E402
from cinema_vo.sfx import heartbeat_thump, sub_boom  # noqa: E402
from cinema_vo.text import render_card, resolve_font  # noqa: E402
from cinema_vo.vo import apply_phrase_fades, find_valley, verify_tail  # noqa: E402


class TestCinemaAudio(unittest.TestCase):
    def test_valley_finder_prefers_quiet_out_point(self):
        sr = 48000
        n = sr  # 1 s
        t = np.arange(n) / sr
        mono = 0.2 * np.sin(2 * np.pi * 180 * t)
        # Quiet valley around 0.62 s
        mono[int(0.58 * sr):int(0.66 * sr)] *= 0.002
        best_t, best_db = find_valley(mono, 0.55, sr, search_ms=120)
        self.assertGreaterEqual(best_t, 0.57)
        self.assertLessEqual(best_t, 0.67)
        self.assertLessEqual(best_db, -40.0)

    def test_curved_tail_lands_below_minus_85(self):
        sr = 48000
        n = int(0.40 * sr)
        t = np.arange(n) / sr
        phrase = np.stack([0.25 * np.sin(2 * np.pi * 200 * t)] * 2, axis=1)
        faded = apply_phrase_fades(phrase, fade_ms=110, sr=sr)
        stats = verify_tail(faded, sr)
        self.assertLessEqual(stats["end_10ms_db"], -85.0)
        self.assertLess(stats["max_step"], 0.02)
        curve = curved_tail_fade(int(0.11 * sr))
        self.assertLess(curve[-1], 1e-6)

    def test_stereo_width_narrow_then_wide(self):
        rng = np.random.default_rng(0)
        stereo = rng.normal(0, 0.1, (4800, 2))
        stereo[:, 1] = stereo[:, 0] * 0.2 + stereo[:, 1] * 0.8
        narrow = apply_stereo_width(stereo, np.full(len(stereo), 0.35))
        wide = apply_stereo_width(stereo, np.full(len(stereo), 1.10))

        def side_ratio(x):
            mid = 0.5 * (x[:, 0] + x[:, 1])
            side = 0.5 * (x[:, 0] - x[:, 1])
            return float(np.sqrt(np.mean(side ** 2)) / (np.sqrt(np.mean(mid ** 2)) + 1e-12))

        self.assertLess(side_ratio(narrow), side_ratio(stereo))
        self.assertGreater(side_ratio(wide), side_ratio(stereo))

    def test_sfx_bands(self):
        hb = heartbeat_thump()
        boom = sub_boom()
        self.assertGreater(len(hb), 100)
        self.assertGreater(np.abs(boom).max(), 0.05)
        # Heartbeat energy sits in the chest band, not as a bright click.
        spec = np.abs(np.fft.rfft(hb))
        freqs = np.fft.rfftfreq(len(hb), 1 / 48000)
        chest = spec[(freqs >= 40) & (freqs <= 70)].sum()
        air = spec[freqs >= 400].sum()
        self.assertGreater(chest, air)


class TestCinemaType(unittest.TestCase):
    def test_serif_and_display_cards_render(self):
        font_i = resolve_font("serif-italic")
        font_d = resolve_font("display")
        size_i, bbox_i, img_i = render_card(
            [[("if the work stops", (246, 240, 232, 255))], [("tomorrow...", (255, 118, 48, 255))]],
            size=72, cx=540, cy=620, maxw=880, letter_spacing=3, font_path=font_i,
        )
        size_d, bbox_d, img_d = render_card(
            [[("START", (255, 255, 255, 255))], [("OVER.", (255, 87, 34, 255))]],
            size=116, cx=795, cy=430, maxw=440, letter_spacing=3, font_path=font_d,
        )
        self.assertIsNotNone(bbox_i)
        self.assertIsNotNone(bbox_d)
        self.assertEqual(img_i.size, (1080, 1920))
        self.assertGreater(size_i, 20)
        self.assertGreater(size_d, 20)
        # Type stays inside a generous 9:16 safe band.
        self.assertGreaterEqual(bbox_i[0], 40)
        self.assertLessEqual(bbox_i[2], 1040)


class TestCinemaSmoke(unittest.TestCase):
    def test_smoke_pipeline(self):
        from cinema_vo.sample import build_sample
        from cinema_vo.__main__ import cmd_all
        import argparse

        out = os.path.join(ROOT, "out", "cinema-smoke-test")
        spec = build_sample(out, smoke=True)
        ns = argparse.Namespace(
            spec=spec, allow_unapproved=True, max_frames=None, transcribe=False, video=None,
        )
        cmd_all(ns)
        self.assertTrue(os.path.exists(os.path.join(out, "vo_warm.wav")))
        self.assertTrue(os.path.exists(os.path.join(out, "mix_final.wav")))
        self.assertTrue(os.path.exists(os.path.join(out, "text", "text_hook.png")))
        self.assertTrue(os.path.exists(os.path.join(out, "sample-cinema-vo-shorts.mp4")))
        self.assertTrue(os.path.exists(os.path.join(out, "qc_strip.jpg")))
        import json
        with open(os.path.join(out, "qc_report.json"), encoding="utf-8") as f:
            report = json.load(f)
        self.assertEqual(report["verdict"], "PASS")


if __name__ == "__main__":
    unittest.main()
