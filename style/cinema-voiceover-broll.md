# Cinema Voiceover B-Roll Reel

A 15–25 s, 9:16, 1080×1920, 30 fps motivational / reflective short: a voiceover over cinema B-roll,
not a talking-head caption edit. Picture, type, and sound are driven by `cinema/<name>.json` and
`python helpers/cinema_vo.py`.

This format is its own pipeline (like Text Thread). It does not use Remotion props, Karaoke Captions,
or the talking-head zoom set. Shared rules still apply: verbatim words, one accent color, text off the
face, loudness gate, look at the frames, deliver for review, never post.

**Standing default payoff:** v6 Lip-Sync Reveal. Opt out only with `"lipsync_reveal": { "enabled": false }`.

The locked production reels (v6 and v7) set the picture, score, and QC defaults below. Do not drift
from them without a creator-approved proposal.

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
   - Act 1: vulnerable setup. Pure texture on frame 1, then kinetic B-roll. Editorial serif / italic.
   - Cut: tight macro texture flash. The score continues unbroken through the Turn.
   - Act 2: conviction. Kinetic atmospheric B-roll, then the v6 Lip-Sync Reveal. Heavy condensed
     display type. Letterbox opens to full 9:16.
5. **Kinetic B-roll** — physical movement (empty chair → subject walks into frame and sits) and
   intentional atmospheric cutaways. No long static seated-listening stretches. Tight crop on every
   macro. Zero other people's hands, arms, legs, or silhouettes.
6. **Breathing pauses** — intentional gaps (especially 0.8–1.3 s after the hook). Bridge them with
   natural room tone from the same recording, never digital silence.
7. **Music ON/OFF** — `"music": { "enabled": true|false, "continuous": true }`. If ON, describe the
   **one continuous score slice** (piano ticks + drone → swelling strings / organ → cathedral
   crescendo under the climax → 1.0 s fade at the loop). User-supplied file, ElevenLabs Music, or
   the built-in original bed. No mid-reel silence dip and no hidden score splices.
8. **v6 payoff** — climax sentence, raw lip-sync clip range, and the locked `lipsync_reveal` window.

## Picture grammar

| Beat | What it looks like |
|---|---|
| Frame 1 | Pure slow-motion texture / flame / atmosphere. Never an awkward cropped torso. Soft dark vignette behind hook type if the plate is bright. |
| Cold open | Texture holds, then dissolves into kinetic subject motion (walk-in / sit). |
| Act 1 type | Wide-tracked editorial serif / italic, warm white, one ember/accent phrase. |
| Turn | Type shifts to heavy condensed bold display sans. Score stays continuous. |
| Flash | Tight macro texture cut, anamorphic warm flare. Music does **not** drop out. |
| Reveal | Cinema bars glide off, full 9:16, stereo opens, sub-bass lands. Kinetic B-roll builds. |
| v6 dissolve | **0.50 s cross-dissolve** into continuous 1:1 frame-locked lip-sync of the climax sentence. |
| Lip-sync | Speaker delivers the closing line with zero mid-sentence jump-cuts and zero lip-sync drift. |
| Hero | Wide display punchline **behind the crown of the head**, depth-masked, warm firelight under-glow. Title above the face; crown kisses the bottom line. |
| Gaze | After the last spoken word, **~0.80 s** gentle slow-mo post-line gaze. Trim filler (`you know`). |
| Loop | Opening texture swells back and the bars return so the last frame meets frame 1. Dissolve is monotonic: zero jump-back frames. |

Look (library names): **Cinema Bokeh**, **35mm Halation**, **Ember Drift**, **Letterbox Reveal**,
**Behind-Head Hero**, **Lip-Sync Reveal**, **Texture Loop**.

Locked look sweet spot:

- Far-background blur only, `sigma ~6.5`. Subject **and** chair / immediate foreground stay sharp.
  Do not use heavy person-only AI bokeh that blurs the seat around the body.
- Subtle warm embers, `25–28` particles.
- Light 35mm Kodak halation, `~0.26`.

## v6 Lip-Sync Reveal Payoff (standing default)

During Act 2, after building on kinetic atmospheric B-roll:

1. Execute a **0.50 s cross-dissolve** directly into **continuous 1:1 frame-locked lip-synced
   footage** of the speaker delivering the closing climax sentence. Zero mid-sentence jump-cuts.
   Zero lip-sync drift.
2. Match the speaking climax footage to the exact same 35mm warm color grade, far-background bokeh,
   Kodak crimson-amber halation, handheld breath, and drifting embers.
3. Run the climax audio through the exact same natural vocal chain as the earlier B-roll VO
   (`helpers/cinema_vo/vo.py` `VOCAL_EQ`, helper `apply_lipsync_vocal_chain`) so there is zero
   timbral shift across the dissolve.
4. Run full-resolution `birefnet-portrait` matting plus RGB guided-filter hair refinement on the
   speaking climax frames (cached masks for fast re-renders) and composite the wide hero punchline
   cleanly **behind the crown of the speaker's head**, with subtle warm firelight under-glow on the
   lower edge of the letters. Sign-verify vertical placement so the title sits above the face.
   Composite the title and head matte on the bokeh plate first, then apply halation, handheld, and
   embers to that unified frame. Lock the title's vertical lift once for the hero window so it stays
   in world space while the speaker nods. Drive the firelight glow from the clip's real lower-right
   flame luminance, and temporally smooth the full-res mattes so hair edges stay stable.
5. After the final spoken word, hold a clean **~0.80 s** gentle slow-mo post-line gaze, trimming
   cleanly before any trailing filler such as `you know`. Then swell the opening slow-mo
   atmospheric texture back across the frame with returning cinema bars to loop into Frame 1.

Helpers (`helpers/cinema_vo/lipsync.py`, re-exported from `helpers/cinema_vo.py`):

- `compute_lipsync_lock(...)` → `source_start_s`, `source_end_s`, `dissolve_dur_s`, `post_hold_s`
- `validate_lipsync_reveal(spec)` → continuous range, dissolve pre-roll, zero drift
- `lipsync_qc_times(duration, spec)` → 8-frame strip including dissolve midpoint, live lip-sync,
  and behind-the-head title
- `head_matte_crop_check(frame, mask)` → 1:1 crop: razor-sharp hair, zero halo, 100% legibility
- `hero_title_placement(mask, title_bbox)` → sign-verified title-above-face / crown-kiss check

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
  "matte": { "backend": "birefnet-portrait", "stride": 1 }
}
```

Lock math: `sourceStart = sourceSpeechStart - 0.50`, `sourceEnd = sourceSpeechStart + speechDur + 0.80`.
The raw clip must contain the 0.50 s dissolve pre-roll before `sourceSpeechStart`.

## Sound grammar

1. **VO splice** (`helpers/cinema_vo/vo.py`): RMS valley out-points (`<= -40 dB`), 90–130 ms
   cosine-exponential tails verified to `<= -85 dB`, tail-only room send from the last ~160 ms at
   `-15.5 dB`, continuous same-recording room-tone bed (never digital silence in a cut pause),
   natural vocal chain (68 Hz HPF, warm body, light mud trim, gentle de-ess, light compress).
   No aggressive noise gate. The v6 climax plate uses this same chain.
2. **Continuous mix** (`helpers/cinema_vo/mix.py`): one uncut score slice through the Turn and the
   live lip-sync climax. Speech-ducked bed, heartbeat lub-dub in the post-hook pause (44–62 Hz),
   dual-band whoosh on the flash, 44–66 Hz boom on the letterbox-open frame, stereo width ~35% →
   100–110% with the reveal. Smooth 1.0 s score fade-out at the loop. Constant voice-free ambient
   bed (procedural or Whisper-verified 0-speech fire crackle).
3. **Score preset:** Interstellar-style original bed / prompt — ticking solo piano arpeggio over a
   low drone, swelling strings and analog pipe organ, cathedral pipe-organ and soaring strings
   crescendo peaking under the closing climax line. See `helpers/cinema_vo/score.py`.
4. **Loudness:** music bed `-20.5 to -22.0 LUFS`. Final `-14.0 to -14.5 LUFS`, true peak
   `<= -1.0 dBTP`. Repo finish gate remains `-14 ±1 LUFS`.
5. **In-app licensed track:** `python helpers/cinema_vo.py stems --spec cinema/<name>.json` writes
   a `-c:v copy` voice+ambient-only variant so the creator can pair a licensed song in Instagram
   or TikTok.

## Run it

```bash
# 1. Copy the sample spec and point it at your files
cp cinema/sample-cinema-vo.json cinema/my-reel.json

# 2. Storyboard gate (stops until approved)
python helpers/cinema_vo.py storyboard --spec cinema/my-reel.json

# 3. After approval
python helpers/cinema_vo.py all --spec cinema/my-reel.json

# Optional stages
python helpers/cinema_vo.py vo|mix|text|render|qc|stems --spec cinema/my-reel.json
```

Optional matte backend: `pip install rembg`. Hero frames want full-res `birefnet-portrait`
(`lipsync_reveal.matte.stride: 1`) plus guided-filter hair refinement. Without rembg the pipeline
uses GrabCut, or `"synthetic"` for tests. Masks cache as `mask_<shot>.npy`.

Finish / deliver like any other reel:

```bash
node helpers/finish.mjs out/<name>/<name>-shorts.mp4
python helpers/deliver.py out/<name>/<name>-shorts_final.mp4 --name <name>
```

## Grading / QC checklist

Grade a test render together. Automatic checks live in `python helpers/cinema_vo.py qc`; they never
replace looking. v6 requires **all four** of the first items.

- [ ] **Full-timeline 1-second contact sheet** (`qc_timeline.jpg`) from `0s` to end. Scan every tile:
      kinetic motion, tight macros, **zero** other people's hands, arms, legs, or silhouettes.
- [ ] **8-frame contact strip** (`qc_strip.jpg`): frame 1 is pure texture; cold open readable; flash
      is texture, not a face crop; **0.50 s cross-dissolve** frame; **live lip-sync** frame;
      **behind-the-head hero title**; post-line gaze; last frame matches frame 1 (loop).
- [ ] **1:1 head-matte crop** (`head_matte_crop.jpg`): razor-sharp hair edges, zero halo, hero title
      100% legible behind the crown and **above the face**.
- [ ] **Ending-frame dissolve strip** (`qc_dissolve_strip.jpg`): monotonic walk into the loop, zero
      jump-back frames.
- [ ] **Lip-sync lock:** `source_start_s` / `source_end_s` match the climax VO window; zero drift;
      continuous take; dissolve pre-roll present in the raw clip.
- [ ] **Look / timbre match:** climax plate uses the same 35mm grade, far-background bokeh, halation,
      handheld, embers, and natural vocal chain as the B-roll VO. Chair stays sharp. No jump in
      picture or voice across the dissolve.
- [ ] **Audio continuity:** no digital-silence drop-outs across transitions; cut pauses carry room
      tone; ambient bed is 0-speech; score is one continuous slice (no `-30 dB` hole, no splice).
- [ ] **LUFS / true peak:** music `-20.5 to -22.0`, integrated near `-14.0 to -14.5`, true peak
      `<= -1.0 dBTP`, no clipping.
- [ ] **Phrase endings:** every splice out-point found a valley; tails verify `<= -85 dB`; no chopped
      consonants, sibilants, or clicks. Listen to every join. Voice stays natural, not gated.
- [ ] **Speech-to-text intelligibility:** re-transcribe the final (`--transcribe` or `npm run transcribe`)
      and confirm the hook, attribution, and landing line are audible and match the cards.
- [ ] **Safe zones:** type inside the 9:16 safe band, never on the mouth / beard / chin, whole head in
      frame, hero line readable behind the crown. Hook type has a dark backing vignette on bright texture.
- [ ] **Music toggle:** OFF means no score. ON means one continuous bed through the climax.
- [ ] **SFX:** heartbeat is felt, not cute; whoosh hits the flash; boom hits the open frame; nothing
      louder than a spoken word.
- [ ] **Voice+ambient variant:** if the creator will add a licensed track in-app, export
      `<name>-voice-ambient.mp4` (`-c:v copy`).

## Placeholder copy

Sample lines in this repo are generic (`if the work stops tomorrow`, `START OVER.`, `DO IT AGAIN.`).
On a real job, on-screen words match the voiceover. Never invent a quote.
