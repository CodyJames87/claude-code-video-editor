# Cinema Voiceover B-Roll Reel

A 15–25 s, 9:16, 1080×1920, 30 fps motivational / reflective short: a voiceover over cinema B-roll,
not a talking-head caption edit. Picture, type, and sound are driven by `cinema/<name>.json` and
`python helpers/cinema_vo.py`.

This format is its own pipeline (like Text Thread). It does not use Remotion props, Karaoke Captions,
or the talking-head zoom set. Shared rules still apply: verbatim words, one accent color, text off the
face, loudness gate, look at the frames, deliver for review, never post.

**Standing default payoff:** v6 Lip-Sync Reveal. Opt out only with `"lipsync_reveal": { "enabled": false }`.

## Storyboard first (mandatory)

Do not splice, mix, or render until the creator approves a storyboard. Write it into the spec and run:

```bash
python helpers/cinema_vo.py storyboard --spec cinema/<name>.json
```

The gate prints and then **stops** until `storyboard.approved` is `true`.

Every storyboard names:

1. **Hook** — the spoken opening line, verbatim.
2. **Attribution** — required when the hook quotes someone (`quotesSomeone: true`). On-screen credit
   is a short editorial line (`A FOUNDER SAID...`), never a private person without the creator's OK.
3. **Subtle truth** — the one idea the reel is about.
4. **3 acts**
   - Act 1: vulnerable setup. Pure texture on frame 1, then the subject. Editorial serif / italic.
   - Cut: macro texture flash + 0.45–0.60 s dead-silence music drop.
   - Act 2: conviction. Silent atmospheric B-roll, then the v6 Lip-Sync Reveal. Heavy condensed
     display type. Letterbox opens to full 9:16.
5. **Breathing pauses** — intentional gaps (especially 0.8–1.3 s after the hook). Not leftover dead air.
6. **Music ON/OFF** — `"music": { "enabled": true|false }`. If ON, describe the 3-act score
   (sparse Act 1 → silence on the flash → lush Act 2 swell). User-supplied file, ElevenLabs Music, or
   the built-in original pad.
7. **v6 payoff** — climax sentence, raw lip-sync clip range, and the locked `lipsync_reveal` window.

## Picture grammar

| Beat | What it looks like |
|---|---|
| Frame 1 | Pure slow-motion texture / flame / atmosphere. Never an awkward cropped torso. |
| Cold open | Texture holds, then dissolves into the subject seated in the scene. |
| Act 1 type | Wide-tracked editorial serif / italic, warm white, one ember/accent phrase. |
| Turn | Type shifts to heavy condensed bold display sans. |
| Flash | Macro texture cut, anamorphic warm flare, music drops to silence. |
| Reveal | Cinema bars glide off, full 9:16, stereo opens, sub-bass lands. Silent atmospheric B-roll builds. |
| v6 dissolve | **0.50 s cross-dissolve** into continuous 1:1 frame-locked lip-sync of the climax sentence. |
| Lip-sync | Speaker delivers the closing line with zero mid-sentence jump-cuts and zero lip-sync drift. |
| Hero | Wide display punchline **behind the crown of the head**, depth-masked, warm firelight under-glow. |
| Gaze | After the last spoken word, **~0.80 s** gentle slow-mo post-line gaze. Trim filler (`you know`). |
| Loop | Opening texture swells back and the bars return so the last frame meets frame 1. |

Look (library names): **Cinema Bokeh**, **35mm Halation**, **Ember Drift**, **Letterbox Reveal**,
**Behind-Head Hero**, **Lip-Sync Reveal**, **Texture Loop**.

## v6 Lip-Sync Reveal Payoff (standing default)

During Act 2, after building on silent atmospheric B-roll:

1. Execute a **0.50 s cross-dissolve** directly into **continuous 1:1 frame-locked lip-synced
   footage** of the speaker delivering the closing climax sentence. Zero mid-sentence jump-cuts.
   Zero lip-sync drift.
2. Match the speaking climax footage to the exact same 35mm warm color grade, f/1.4 bokeh,
   Kodak crimson-amber halation, handheld breath, and drifting embers.
3. Run the climax audio through the exact same drier warm-bottom vocal EQ/compression chain as
   the earlier B-roll VO (`helpers/cinema_vo/vo.py` `VOCAL_EQ`, helper
   `apply_lipsync_vocal_chain`) so there is zero timbral shift across the dissolve.
4. Run per-frame `rembg` head/shoulder matting on the speaking climax frames and composite the
   wide hero punchline cleanly **behind the crown of the speaker's head**, with subtle warm
   firelight under-glow on the lower edge of the letters.
5. After the final spoken word, hold a clean **~0.80 s** gentle slow-mo post-line gaze, trimming
   cleanly before any trailing filler such as `you know`. Then swell the opening slow-mo
   atmospheric texture back across the frame with returning cinema bars to loop into Frame 1.

Helpers (`helpers/cinema_vo/lipsync.py`, re-exported from `helpers/cinema_vo.py`):

- `compute_lipsync_lock(...)` → `source_start_s`, `source_end_s`, `dissolve_dur_s`, `post_hold_s`
- `validate_lipsync_reveal(spec)` → continuous range, dissolve pre-roll, zero drift
- `lipsync_qc_times(duration, spec)` → 8-frame strip including dissolve midpoint, live lip-sync,
  and behind-the-head title
- `head_matte_crop_check(frame, mask)` → 1:1 crop: razor-sharp hair, zero halo, 100% legibility

Spec block (see `cinema/sample-cinema-vo.json`):

```json
"lipsync_reveal": {
  "enabled": true,
  "standard": "v6",
  "src": "public/media/cinema/climax-lipsync.mp4",
  "rawClipStart": 0.00,
  "rawClipEnd": 8.00,
  "sourceSpeechStart": 1.20,
  "climaxVoStart": 16.80,
  "climaxVoEnd": 18.10,
  "dissolveDurS": 0.50,
  "postHoldS": 0.80,
  "sourceStart": 0.70,
  "sourceEnd": 3.30,
  "continuous": true,
  "cuts": [],
  "matchLook": true,
  "matchVocalChain": true,
  "heroPlacement": "behind-head",
  "matte": { "backend": "rembg", "stride": 1 }
}
```

Lock math: `sourceStart = sourceSpeechStart - 0.50`, `sourceEnd = sourceSpeechStart + speechDur + 0.80`.
The raw clip must contain the 0.50 s dissolve pre-roll before `sourceSpeechStart`.

## Sound grammar

1. **VO splice** (`helpers/cinema_vo/vo.py`): RMS valley out-points (`<= -40 dB`), 90–130 ms
   cosine-exponential tails verified to `<= -85 dB`, tail-only room send from the last ~160 ms at
   `-15.5 dB`, continuous room-tone bed, warm dry EQ (68 Hz HPF, 140 Hz body, 310 Hz mud trim, de-ess,
   light compress, barely-there room). The v6 climax plate uses this same chain.
2. **3-act mix** (`helpers/cinema_vo/mix.py`): speech-ducked bed, silence on the flash, heartbeat
   lub-dub in the post-hook pause (44–62 Hz), dual-band whoosh on the flash, 44–66 Hz boom on the
   letterbox-open frame, stereo width ~35% → 100–110% with the reveal.
3. **Loudness:** final `-14.0 to -14.5 LUFS`, true peak `<= -1.0 dBTP`. Music bed clearly audible
   around `-20.5 to -22.5 LUFS`. Repo finish gate remains `-14 ±1 LUFS`.

## Run it

```bash
# 1. Copy the sample spec and point it at your files
cp cinema/sample-cinema-vo.json cinema/my-reel.json

# 2. Storyboard gate (stops until approved)
python helpers/cinema_vo.py storyboard --spec cinema/my-reel.json

# 3. After approval
python helpers/cinema_vo.py all --spec cinema/my-reel.json

# Optional stages
python helpers/cinema_vo.py vo|mix|text|render|qc --spec cinema/my-reel.json
```

Optional matte backend: `pip install rembg` (or set `"matte": { "backend": "rembg" }`). v6 climax
frames want per-frame `rembg` (`lipsync_reveal.matte.stride: 1`). Without rembg the pipeline uses
GrabCut, or `"synthetic"` for tests.

Finish / deliver like any other reel:

```bash
node helpers/finish.mjs out/<name>/<name>-shorts.mp4
python helpers/deliver.py out/<name>/<name>-shorts_final.mp4 --name <name>
```

## Grading / QC checklist

Grade a test render together. Automatic checks live in `python helpers/cinema_vo.py qc`; they never
replace looking. v6 requires **both** of the first two items.

- [ ] **8-frame contact strip** (`qc_strip.jpg`): frame 1 is pure texture; cold open readable; flash
      is texture, not a face crop; **0.50 s cross-dissolve** frame; **live lip-sync** frame; 
      **behind-the-head hero title**; post-line gaze; last frame matches frame 1 (loop).
- [ ] **1:1 head-matte crop** (`head_matte_crop.jpg`): razor-sharp hair edges, zero halo, hero title
      100% legible behind the crown.
- [ ] **Lip-sync lock:** `source_start_s` / `source_end_s` match the climax VO window; zero drift;
      continuous take; dissolve pre-roll present in the raw clip.
- [ ] **Look / timbre match:** climax plate uses the same 35mm grade, bokeh, halation, handheld,
      embers, and warm-bottom vocal chain as the B-roll VO. No jump in picture or voice across the
      dissolve.
- [ ] **LUFS / true peak:** integrated near `-14.0 to -14.5`, true peak `<= -1.0 dBTP`, no clipping.
- [ ] **Phrase endings:** every splice out-point found a valley; tails verify `<= -85 dB`; no chopped
      consonants, sibilants, or clicks. Listen to every join.
- [ ] **Speech-to-text intelligibility:** re-transcribe the final (`--transcribe` or `npm run transcribe`)
      and confirm the hook, attribution, and landing line are audible and match the cards.
- [ ] **Safe zones:** type inside the 9:16 safe band, never on the mouth / beard / chin, whole head in
      frame, hero line readable behind the crown.
- [ ] **Music toggle:** OFF means no score. ON means the 3-act envelope and the silence drop are audible.
- [ ] **SFX:** heartbeat is felt, not cute; whoosh hits the flash; boom hits the open frame; nothing
      louder than a spoken word.

## Placeholder copy

Sample lines in this repo are generic (`if the work stops tomorrow`, `START OVER.`, `DO IT AGAIN.`).
On a real job, on-screen words match the voiceover. Never invent a quote.
