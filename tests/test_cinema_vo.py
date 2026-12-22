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
from cinema_vo.lipsync import (  # noqa: E402
    compute_lipsync_lock,
    head_matte_crop_check,
    hero_title_placement,
    lipsync_qc_labels,
    lipsync_qc_times,
    lock_from_spec,
    source_time_at_timeline,
    validate_lipsync_reveal,
    validate_preroll,
)
from cinema_vo.matte import (  # noqa: E402
    build_shot_mattes,
    expand_foreground_mask,
    matte_frame,
    rgb_guided_filter,
    temporal_smooth_masks,
)
from cinema_vo.picture import (  # noqa: E402
    EmberField,
    apply_bokeh,
    apply_handheld,
    apply_shot_look,
    composite_behind_head_hero,
    fire_flicker_curve,
    fire_region_luminance,
    locked_hero_shift_y,
    overlay_rgba,
    paste_hero_subject,
)
from cinema_vo.presets import (  # noqa: E402
    BOKEH_SIGMA,
    EMBER_COUNT,
    HALATION_STRENGTH,
    LOOK_DEFAULTS,
    MUSIC_LUFS_MAX,
    MUSIC_LUFS_MIN,
    look_config,
)
from cinema_vo.qc import (  # noqa: E402
    ambient_speech_check,
    audio_continuity_check,
    monotonic_dissolve_check,
    timeline_qc_times,
)
from cinema_vo.score import (  # noqa: E402
    INTERSTELLAR_SCORE_PROMPT,
    assert_continuous_score_spec,
    synth_continuous_cinema_score,
)
from cinema_vo.sfx import heartbeat_thump, sub_boom, synth_fire_bed  # noqa: E402
from cinema_vo.spec import validate_spec  # noqa: E402
from cinema_vo.text import render_card, resolve_font  # noqa: E402
from cinema_vo.vo import VOCAL_EQ, apply_phrase_fades, find_valley, verify_tail, vocal_chain_is_natural  # noqa: E402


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
        self.assertTrue(os.path.exists(os.path.join(out, "head_matte_crop.jpg")))
        self.assertTrue(os.path.exists(os.path.join(out, "qc_timeline.jpg")))
        self.assertTrue(os.path.exists(os.path.join(out, "qc_dissolve_strip.jpg")))
        self.assertTrue(os.path.exists(os.path.join(out, "mix_voice_ambient.wav")))
        import json
        with open(os.path.join(out, "qc_report.json"), encoding="utf-8") as f:
            report = json.load(f)
        self.assertEqual(report["verdict"], "PASS", report.get("checks"))
        self.assertTrue(report["checks"]["lipsync_lock"])
        self.assertTrue(report["checks"]["head_matte_crop"])
        self.assertTrue(report["checks"]["timeline_sheet"])
        self.assertTrue(report["checks"]["dissolve_monotonic"])
        self.assertTrue(report["checks"]["audio_continuity"])
        self.assertTrue(report["checks"]["score_continuous"])
        self.assertEqual(len(report["times"]), 8)
        self.assertGreaterEqual(len(report["timelineTimes"]), 2)
        with open(os.path.join(out, "mix_report.json"), encoding="utf-8") as f:
            mix = json.load(f)
        self.assertEqual(mix.get("silenceSec"), 0.0)
        self.assertTrue(mix.get("scoreContinuous"))


class TestLipSyncReveal(unittest.TestCase):
    def _lock(self, **kwargs):
        defaults = dict(
            climax_vo_start_s=16.80,
            climax_vo_end_s=18.10,
            raw_clip_start_s=0.0,
            raw_clip_end_s=8.0,
            source_speech_start_s=1.20,
            dissolve_dur_s=0.50,
            post_hold_s=0.80,
            fps=30,
        )
        defaults.update(kwargs)
        return compute_lipsync_lock(**defaults)

    def test_lipsync_lock_is_one_to_one_with_zero_drift(self):
        lock = self._lock()
        self.assertAlmostEqual(lock.dissolve_dur_s, 0.50, places=5)
        self.assertAlmostEqual(lock.post_hold_s, 0.80, places=5)
        self.assertAlmostEqual(lock.source_start_s, 0.70, places=5)
        self.assertAlmostEqual(lock.source_end_s, 3.30, places=5)
        self.assertAlmostEqual(lock.dissolve_start_s, 16.30, places=5)
        self.assertTrue(lock.zero_drift)
        self.assertEqual(lock.drift_frames, 0.0)
        self.assertEqual(lock.timeline_speech_frames, lock.source_speech_frames)
        # Mid-sentence timeline frame maps 1:1 onto the source clip.
        mid = 17.40
        src = source_time_at_timeline(lock, mid)
        self.assertAlmostEqual(src, 0.70 + (mid - 16.30), places=5)
        # Speaking window stays locked: same frame count on both clocks.
        self.assertEqual(
            int(round((lock.climax_vo_end_s - lock.climax_vo_start_s) * 30)),
            int(round((lock.source_speech_end_s - lock.source_speech_start_s) * 30)),
        )

    def test_preroll_validation_requires_dissolve_lead_in(self):
        ok = self._lock()
        self.assertEqual(validate_preroll(ok), [])
        short = self._lock(source_speech_start_s=0.20, raw_clip_start_s=0.0)
        errs = validate_preroll(short)
        self.assertTrue(any("pre-roll" in e for e in errs))
        overrun = self._lock(raw_clip_end_s=2.0)
        errs = validate_preroll(overrun)
        self.assertTrue(any("raw clip end" in e for e in errs))

    def test_continuous_climax_rejects_jump_cuts(self):
        spec = {
            "fps": 30,
            "lipsync_reveal": {
                "enabled": True,
                "rawClipStart": 0.0,
                "rawClipEnd": 8.0,
                "sourceSpeechStart": 1.20,
                "climaxVoStart": 16.80,
                "climaxVoEnd": 18.10,
                "dissolveDurS": 0.50,
                "postHoldS": 0.80,
                "cuts": [{"at": 17.2}],
                "continuous": True,
                "heroPlacement": "behind-head",
                "matchLook": True,
                "matchVocalChain": True,
            },
        }
        errs = validate_lipsync_reveal(spec)
        self.assertTrue(any("jump-cuts" in e for e in errs))
        spec["lipsync_reveal"]["cuts"] = []
        self.assertEqual(validate_lipsync_reveal(spec), [])

    def test_qc_strip_includes_dissolve_lipsync_and_behind_head_title(self):
        spec = {
            "fps": 30,
            "timeline": {
                "coldOpenEnd": 5.0,
                "flashStart": 12.13,
                "heroStart": 16.80,
            },
            "lipsync_reveal": {
                "enabled": True,
                "rawClipStart": 0.0,
                "rawClipEnd": 8.0,
                "sourceSpeechStart": 1.20,
                "climaxVoStart": 16.80,
                "climaxVoEnd": 18.10,
                "dissolveDurS": 0.50,
                "postHoldS": 0.80,
            },
        }
        times = lipsync_qc_times(21.0, spec)
        labels = lipsync_qc_labels()
        self.assertEqual(len(times), 8)
        self.assertEqual(len(labels), 8)
        self.assertIn("0.50s dissolve", labels)
        self.assertIn("live lip-sync", labels)
        self.assertIn("behind-head title", labels)
        lock = lock_from_spec(spec)
        self.assertIsNotNone(lock)
        dissolve_mid = lock.dissolve_start_s + 0.25
        self.assertAlmostEqual(times[3], round(dissolve_mid * 30) / 30, places=5)
        self.assertGreaterEqual(times[4], lock.climax_vo_start_s)
        self.assertLess(times[4], lock.climax_vo_end_s)
        self.assertGreaterEqual(times[5], lock.climax_vo_start_s)

    def test_head_matte_crop_check_sharp_hair_no_halo(self):
        h, w = 240, 160
        frame = np.zeros((h, w, 3), dtype=np.uint8)
        frame[:] = (18, 12, 10)
        mask = np.zeros((h, w), dtype=np.uint8)
        yy, xx = np.ogrid[:h, :w]
        head = (yy - 70) ** 2 / 38 ** 2 + (xx - 80) ** 2 / 32 ** 2 <= 1.0
        frame[head] = (210, 170, 140)
        mask[head] = 255
        # Bright title band sitting behind the crown, mostly uncovered at the top.
        title = np.zeros((h, w, 4), dtype=np.uint8)
        title[28:52, 24:136] = (255, 220, 180, 255)
        frame[28:52, 24:136] = np.where(
            mask[28:52, 24:136, None] >= 128,
            frame[28:52, 24:136],
            (255, 220, 180),
        )
        report = head_matte_crop_check(
            frame, mask, title_rgba=title, title_bbox=(24, 28, 136, 52),
        )
        self.assertTrue(report["hair_edge_sharp"], report)
        self.assertFalse(report["halo"], report)
        self.assertGreaterEqual(report["legibility"], 0.999, report)
        self.assertTrue(report["ok"], report)
        # Crop is 1:1 native pixels (not a downscaled thumbnail).
        x0, y0, x1, y1 = report["bbox"]
        self.assertEqual(report["crop_shape"][0], y1 - y0 + 1)
        self.assertEqual(report["crop_shape"][1], x1 - x0 + 1)

        halo_mask = mask.copy()
        halo_mask[head] = 180  # soft fringe
        # Expand a mid-alpha ring to force a halo fail.
        import cv2
        dil = cv2.dilate(mask, np.ones((9, 9), np.uint8), iterations=1)
        halo_mask[(dil > 0) & (mask == 0)] = 90
        halo_report = head_matte_crop_check(frame, halo_mask, title_rgba=title, title_bbox=(24, 28, 136, 52))
        self.assertTrue(halo_report["halo"] or not halo_report["ok"])


class TestContinuousScoreAndPresets(unittest.TestCase):
    def test_locked_look_defaults(self):
        self.assertEqual(BOKEH_SIGMA, 6.5)
        self.assertEqual(HALATION_STRENGTH, 0.26)
        self.assertEqual(EMBER_COUNT, 28)
        self.assertEqual(LOOK_DEFAULTS["keepForeground"], True)
        cfg = look_config({"look": {"emberCount": 40}})
        self.assertEqual(cfg["emberCount"], 28)
        self.assertEqual(MUSIC_LUFS_MIN, -22.0)
        self.assertEqual(MUSIC_LUFS_MAX, -20.5)

    def test_natural_vocal_chain_has_no_gate(self):
        self.assertTrue(vocal_chain_is_natural(VOCAL_EQ))
        self.assertNotIn("agate", VOCAL_EQ)
        self.assertNotIn("silenceremove", VOCAL_EQ)

    def test_continuous_score_never_drops_to_silence_mid_reel(self):
        n = 48000 * 4
        score = synth_continuous_cinema_score(n, 48000, climax_s=3.2)
        self.assertEqual(score.shape, (n, 2))
        mid = score[int(1.2 * 48000):int(2.6 * 48000)]
        rms = float(np.sqrt(np.mean(mid ** 2)))
        self.assertGreater(rms, 0.01)
        # Interior windows stay above digital silence.
        hop = 2400
        for i in range(int(0.4 * 48000), int(3.4 * 48000), hop):
            w = score[i:i + hop]
            self.assertGreater(float(np.sqrt(np.mean(w ** 2))), 1e-4)

    def test_score_spec_rejects_silence_dips_and_splices(self):
        self.assertEqual(assert_continuous_score_spec({"enabled": True, "continuous": True}), [])
        errs = assert_continuous_score_spec({
            "enabled": True,
            "continuous": False,
            "silenceOnFlash": True,
            "score": "dead silence on the flash",
        })
        self.assertTrue(any("continuous" in e for e in errs))
        self.assertTrue(any("silence" in e or "mute" in e for e in errs))
        self.assertIn("piano", INTERSTELLAR_SCORE_PROMPT.lower())
        self.assertIn("1.0 second", INTERSTELLAR_SCORE_PROMPT)

    def test_sample_spec_rejects_legacy_silence_drop_copy(self):
        spec = {
            "name": "legacy-drop",
            "profile": "cinema-voiceover-broll",
            "fps": 30,
            "storyboard": {
                "hook": "if the work stops tomorrow",
                "acts": {"act1": "a", "cut": "b", "act2": "c"},
                "pauses": [{"after": "hook", "seconds": 1.0, "why": "breath"}],
                "music": "dead silence on the flash",
            },
            "music": {"enabled": True, "score": "dead silence on the flash"},
            "voiceover": {"phrases": [
                {"start": 0.0, "end": 1.0, "text": "if the work stops tomorrow"},
                {"start": 1.2, "end": 2.0, "text": "start over"},
            ]},
            "shots": [{"id": "cold", "kind": "texture", "src": "x.mp4"}],
            "lipsync_reveal": {"enabled": False},
        }
        errs = validate_spec(spec, require_media=False, smoke=True)
        self.assertTrue(any("silence" in e for e in errs), errs)


class TestLookAndMatte(unittest.TestCase):
    def test_bokeh_keeps_chair_band_sharper_than_far_background(self):
        h, w = 180, 120
        rng = np.random.default_rng(2)
        fr = rng.integers(0, 255, (h, w, 3), dtype=np.uint8).astype(np.float32)
        # High-frequency chair texture under the subject.
        fr[120:160, 30:90] = 40
        fr[120:160:2, 30:90] = 220
        mask = np.zeros((h, w), dtype=np.uint8)
        mask[40:130, 40:80] = 255
        keep = expand_foreground_mask(mask)
        self.assertGreater(int(keep[145, 60]), 40)
        out = apply_bokeh(fr, mask, sigma=6.5, keep_foreground=True)
        chair_var = float(np.var(out[120:160, 30:90]))
        far_var = float(np.var(out[10:30, 5:25]))
        self.assertGreater(chair_var, far_var)

    def test_guided_filter_returns_unit_matte(self):
        rng = np.random.default_rng(3)
        frame = rng.integers(0, 255, (64, 48, 3), dtype=np.uint8)
        mask = np.zeros((64, 48), dtype=np.uint8)
        mask[16:48, 12:36] = 255
        refined = rgb_guided_filter(frame, mask)
        self.assertEqual(refined.shape, mask.shape)
        self.assertGreaterEqual(float(refined.min()), 0.0)
        self.assertLessEqual(float(refined.max()), 1.0)
        self.assertGreater(float(refined[32, 24]), float(refined[2, 2]))

    def test_hero_title_sign_verified_above_face(self):
        h, w = 240, 160
        mask = np.zeros((h, w), dtype=np.uint8)
        mask[70:200, 50:110] = 255
        # Title bottom at 68, crown at 70: above the face, crown kissing.
        ok = hero_title_placement(mask, (30, 28, 130, 68))
        self.assertTrue(ok["above_face"], ok)
        self.assertTrue(ok["sign_verified"], ok)
        self.assertGreater(ok["face_delta"], 0)
        bad = hero_title_placement(mask, (30, 90, 130, 140))
        self.assertFalse(bad["above_face"], bad)
        self.assertLess(bad["shift_y"], 0)


class TestCinemaQcHelpers(unittest.TestCase):
    def test_timeline_times_cover_zero_to_end(self):
        times = timeline_qc_times(5.4, step=1.0)
        self.assertEqual(times[0], 0.0)
        self.assertGreaterEqual(times[-1], 5.3)
        self.assertIn(1.0, times)
        self.assertIn(5.0, times)

    def test_monotonic_dissolve_detects_jump_back(self):
        last = np.full((40, 24, 3), 200, dtype=np.uint8)
        frames = [
            np.full((40, 24, 3), 10, dtype=np.uint8),
            np.full((40, 24, 3), 80, dtype=np.uint8),
            np.full((40, 24, 3), 150, dtype=np.uint8),
            last,
        ]
        ok = monotonic_dissolve_check(frames)
        self.assertTrue(ok["ok"], ok)
        jumped = frames[:2] + [np.full((40, 24, 3), 12, dtype=np.uint8), last]
        bad = monotonic_dissolve_check(jumped)
        self.assertFalse(bad["ok"], bad)
        self.assertGreaterEqual(bad["jump_backs"], 1)

    def test_audio_continuity_flags_digital_silence_hole(self):
        sr = 48000
        t = np.arange(sr) / sr
        tone = 0.1 * np.sin(2 * np.pi * 180 * t)
        stereo = np.stack([tone, tone], axis=1)
        self.assertTrue(audio_continuity_check(stereo, sr)["ok"])
        holed = stereo.copy()
        holed[int(0.40 * sr):int(0.55 * sr)] = 0.0
        bad = audio_continuity_check(holed, sr)
        self.assertFalse(bad["ok"], bad)
        self.assertTrue(bad["holes"])

    def test_procedural_fire_bed_is_zero_speech(self):
        bed = synth_fire_bed(48000, 48000)
        report = ambient_speech_check(bed, 48000)
        self.assertTrue(report["ok"], report)
        self.assertFalse(report.get("speech"))


class TestHeroMatteStability(unittest.TestCase):
    def test_unified_look_after_hero_composite_keeps_head_in_optical_space(self):
        import cv2

        h, w = 240, 180
        t = 0.37
        plate = np.full((h, w, 3), 18.0, dtype=np.float32)
        # Shared highlight so halation has something to bloom on both head and plate.
        plate[28:48, 24:56] = 230
        subject = plate.copy()
        subject[70:140, 62:118] = (210, 168, 140)
        subject[78:92, 74:106] = 245  # bright forehead highlight
        mask = np.zeros((h, w), dtype=np.uint8)
        mask[70:180, 60:120] = 255
        title = np.zeros((h, w, 4), dtype=np.float32)
        title[32:58, 24:156] = (255, 228, 196, 255)

        composite, mask_u8 = composite_behind_head_hero(
            plate.copy(),
            hero_title=title,
            hero_sub=None,
            subject=subject,
            mask=mask,
            a_sub=0.0,
            a_hero=1.0,
            dy_h=0,
            flicker=1.0,
            tight_matte=True,
        )
        embers = EmberField(w, h, n=8, seed=3)
        unified = apply_shot_look(
            composite, subject, t, "lipsync",
            do_halation=True, do_handheld=True, do_embers=True,
            hal_amt=0.26, embers=embers, flare=0.18,
        )

        # Old split path: look the plate, stamp an unshifted title, paste a raw handheld head.
        split = apply_shot_look(
            plate.copy(), plate, t, "lipsync",
            do_halation=True, do_handheld=True, do_embers=True,
            hal_amt=0.26, embers=EmberField(w, h, n=8, seed=3), flare=0.18,
        )
        split = overlay_rgba(split, title, 1.0, 0)
        raw_head = apply_handheld(subject, t)
        split = paste_hero_subject(split, raw_head, cv2.resize(mask_u8, (w, h)))

        # Title ink that sat on the plate should ride the same handheld warp as the head.
        title_yx = (44, 90)
        head_yx = (110, 90)
        unified_title = unified[title_yx]
        # After unified handheld, sample the warped title location by comparing to an unwarped composite.
        warped_comp = apply_handheld(composite, t)
        self.assertLess(
            float(np.mean(np.abs(unified[28:64, 20:160] - warped_comp[28:64, 20:160]))),
            float(np.mean(np.abs(split[28:64, 20:160] - warped_comp[28:64, 20:160]))),
        )
        # Head highlight on the unified path receives the same look as the rest of the composite.
        head_looked = apply_handheld(composite, t)[head_yx]
        self.assertLess(
            float(np.mean(np.abs(unified[head_yx] - head_looked))),
            float(np.mean(np.abs(split[head_yx] - head_looked))) + 8.0,
        )
        self.assertGreater(float(unified_title.mean()), 20.0)

    def test_locked_hero_shift_y_stays_constant_while_masks_move(self):
        h, w = 240, 160
        title = np.zeros((h, w, 4), dtype=np.float32)
        title[40:92, 24:136] = (255, 220, 180, 255)
        stack = []
        per_frame = []
        bbox = (24, 40, 136, 92)
        for crown in (70, 78, 86, 74, 68):
            mask = np.zeros((h, w), dtype=np.uint8)
            mask[crown:crown + 120, 50:110] = 255
            stack.append(mask)
            per_frame.append(int(hero_title_placement(mask, bbox)["shift_y"]))
        self.assertGreater(len(set(per_frame)), 1, per_frame)
        locked = locked_hero_shift_y(np.stack(stack, axis=0), title, w, h)
        self.assertEqual(locked, int(round(float(np.median(per_frame)))))
        # The locked lift is one world-space value, not a per-frame track.
        held = [locked for _ in stack]
        self.assertEqual(len(set(held)), 1)

    def test_temporal_matte_smoothing_reduces_hair_chatter_without_halo(self):
        h, w = 80, 64
        frames = []
        raw_masks = []
        rng = np.random.default_rng(9)
        for i in range(7):
            frame = np.full((h, w, 3), 16, dtype=np.uint8)
            mask = np.zeros((h, w), dtype=np.uint8)
            mask[18:62, 20:44] = 255
            # One-pixel hair chatter that jumps sideways every frame.
            x = 44 + (i % 2)
            mask[22:30, x] = 255
            frame[mask >= 128] = (200, 160, 130)
            frames.append(frame)
            raw_masks.append(mask)
        raw = np.stack(raw_masks, axis=0)
        smooth = temporal_smooth_masks(raw)
        self.assertEqual(smooth.shape, raw.shape)
        # Isolated chatter pixels should be pulled toward the neighbor consensus.
        chatter = [float(smooth[i, 26, 45]) for i in range(7)]
        raw_chatter = [float(raw[i, 26, 45]) for i in range(7)]
        self.assertLess(float(np.std(chatter)), float(np.std(raw_chatter)) + 1e-6)
        # Background stays background: no bright halo outside the silhouette.
        self.assertEqual(int(smooth[:, 4, 4].max()), 0)
        self.assertEqual(int(smooth[:, 40, 30].min()), 255)
        # build_shot_mattes applies the same full-res smoother.
        built = build_shot_mattes(frames, "synthetic", stride=1, full_res=True)
        self.assertEqual(built.shape[0], 7)
        self.assertEqual(built.shape[1:], (h, w))
        # Far background stays empty so the smoother cannot paint a halo.
        self.assertLessEqual(int(built[:, 2, 2].max()), 8)
        raw_stack = np.stack([matte_frame(fr, "synthetic", refine=True) for fr in frames], axis=0)
        raw_mid = float(((raw_stack > 12) & (raw_stack < 243)).mean())
        built_mid = float(((built > 12) & (built < 243)).mean())
        self.assertLessEqual(built_mid, raw_mid + 0.01)
        _ = rng  # generator reserved for future plate noise; keep the seed documented.

    def test_fire_luminance_flicker_follows_flames_and_falls_back_safely(self):
        h, w = 120, 80
        frames = []
        heats = []
        for i, heat in enumerate((0.35, 0.55, 0.90, 0.50, 0.30, 0.70)):
            fr = np.full((h, w, 3), 12.0, dtype=np.float32)
            y0, x0 = int(0.62 * h), int(0.52 * w)
            fr[y0:, x0:, 0] = 90 + 150 * heat
            fr[y0:, x0:, 1] = 30 + 80 * heat
            fr[y0:, x0:, 2] = 8 + 10 * heat
            frames.append(fr)
            heats.append(heat)
            lum = fire_region_luminance(fr)
            self.assertIsNotNone(lum)
        curve = fire_flicker_curve(frames)
        self.assertEqual(len(curve), len(frames))
        self.assertGreaterEqual(float(curve.min()), 0.96 - 1e-5)
        self.assertLessEqual(float(curve.max()), 1.04 + 1e-5)
        # Brighter fire frames drive a brighter title than the dim frames.
        self.assertGreater(float(curve[2]), float(curve[0]))
        self.assertGreater(float(curve[2]), float(curve[4]))
        # Mechanical 2.4 Hz sine is no longer the driver.
        sine = np.array([
            0.96 + 0.08 * (0.5 + 0.5 * np.sin(2 * np.pi * 2.4 * (i / 30.0)))
            for i in range(len(frames))
        ])
        self.assertGreater(float(np.mean(np.abs(curve - sine))), 0.005)

        dark = [np.full((h, w, 3), 10.0, dtype=np.float32) for _ in range(5)]
        self.assertIsNone(fire_region_luminance(dark[0]))
        fallback = fire_flicker_curve(dark)
        self.assertTrue(np.allclose(fallback, 1.0))


if __name__ == "__main__":
    unittest.main()
