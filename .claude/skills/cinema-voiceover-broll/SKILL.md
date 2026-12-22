---
name: cinema-voiceover-broll
description: >
  Build a 15-25s 9:16 Cinema Voiceover B-Roll reel (texture cold open, editorial-to-display type,
  continuous cinema score, v6 Lip-Sync Reveal Payoff, seamless loop). Use when the brief names this
  format or profile, or asks for a cinema / fire-lit / voiceover B-roll motivational short.
---

# Cinema Voiceover B-Roll Reel

Read `style/cinema-voiceover-broll.md` and `style/profiles/cinema-voiceover-broll.md` before planning.
This is a dedicated Python pipeline, not a Remotion talking-head edit.

**Standing payoff:** v6 Lip-Sync Reveal. Act 2 builds on kinetic atmospheric B-roll, then a 0.50 s
cross-dissolve lands on continuous 1:1 frame-locked lip-sync of the closing climax sentence.

These rules bake in the locked v6 / v7 production reels: continuous score, kinetic B-roll, the
far-background look sweet spot, and the full-res behind-head hero matte.

## Hard rules
- Storyboard first. Print the gate. **Wait** until the creator approves (`storyboard.approved: true`).
- 15–25 s, 1080×1920, 30 fps.
- Frame 1 is pure texture. Never open on a cropped torso.
- On-screen words match the voiceover. Attribution if quoting someone. No invented quotes.
- Text never covers a face. Whole head stays in frame.
- `accent` from `brand.config.json` is the only highlight.
- Music is an explicit ON/OFF. If ON, use **one continuous, uncut score slice** straight through
  the Turn into the live 1:1 lip-sync climax. No `-30 dB` or dead-silence dips mid-reel. No hidden
  score splices (they feel like a disc skip and cut the video in two).
- Phrase tails must not clip. Bridge every cut pause with **natural room tone** from the same
  recording, never digital silence. Listen to every splice.
- Keep a constant, voice-free ambient bed (procedural fire crackle, or a Whisper-verified 0-speech
  plate). Mix music at `-20.5 to -22.0 LUFS`. Final loudness `-14.0 to -14.5 LUFS`, true peak
  `<= -1.0 dBTP`.
- Vocal chain is the natural preset: no aggressive noise-gating, no over-processed phrase endings.
- B-roll must move: empty chair → subject walks in and sits, plus intentional atmospheric cutaways.
  No long static seated-listening stretches. Tight-crop every macro. Zero other people's hands,
  arms, legs, or silhouettes in any frame.
- Soft dark backing vignette behind hook text whenever the opening texture (flames, lamps) is bright.
- Look sweet spot: far-background blur only (`sigma ~6.5`) so the subject **and** the chair /
  immediate foreground stay sharp. Subtle warm embers (`25–28`). Light 35mm Kodak halation (`~0.26`).
- Behind-head hero matte: full-resolution `birefnet-portrait` + RGB guided-filter hair refinement,
  cached masks. Title sits **above the speaker's face**; only the crown of the hair kisses the
  bottom line.
- v6 payoff is the default. Opt out only with `"lipsync_reveal": { "enabled": false }`.
- Climax lip-sync is continuous: zero mid-sentence jump-cuts, zero lip-sync drift.
- Deliver for review. Never post.

## Continuous score
Default preset / prompt (`helpers/cinema_vo/score.py`, `INTERSTELLAR_SCORE_PROMPT`):

1. Ticking solo piano arpeggio over a low drone.
2. Swelling strings and analog pipe organ.
3. Massive cathedral pipe-organ and soaring strings crescendo peaking under the closing climax line.
4. Smooth **1.0 s** fade-out at the loop.

If the creator wants a licensed track in Instagram / TikTok, export the voice+ambient-only variant
(`python helpers/cinema_vo.py stems --spec cinema/<name>.json`) with `-c:v copy`.

## v6 Lip-Sync Reveal Payoff
1. Act 2 opens on kinetic atmospheric B-roll (same cinema look). After that build, execute a
   **0.50 s cross-dissolve** directly into **continuous 1:1 frame-locked** lip-synced footage of
   the speaker delivering the closing climax sentence.
2. Match the speaking plate to the same 35mm warm grade, far-background bokeh, Kodak crimson-amber
   halation, handheld breath, and drifting embers. Run its audio through the same natural vocal
   chain as the earlier B-roll VO (`VOCAL_EQ` / `apply_lipsync_vocal_chain`) so the dissolve has
   zero timbral shift.
3. Full-res `birefnet-portrait` matting + guided-filter hair refinement on the speaking climax
   frames. Composite the wide hero punchline **behind the crown of the speaker's head**, with a
   subtle warm firelight under-glow on the lower edge of the letters. Sign-verify vertical
   placement: title above the face, crown kissing the bottom line.
4. After the final spoken word, hold a clean **~0.80 s** gentle slow-mo post-line gaze. Trim
   cleanly before any trailing filler (`you know`). Then swell the opening slow-mo texture back
   across the frame with returning cinema bars so the last frame loops into Frame 1.
5. Lock timestamps with `compute_lipsync_lock` / `lipsync_reveal` in the spec:
   `source_start_s`, `source_end_s`, `dissolve_dur_s` (0.50), `post_hold_s` (0.80). Verify
   zero drift, one unbroken source range, and enough dissolve pre-roll in the raw clip.

## Workflow
1. Probe / collect: voiceover WAV, texture plate, kinetic subject plates, climax lip-sync plate,
   optional ambience + score. Copy media into `public/media/`.
2. Write `cinema/<name>.json` from `cinema/sample-cinema-vo.json`. Fill the storyboard:
   hook, attribution, truth, 3 acts, kinetic B-roll, breathing pauses, music ON/OFF + continuous
   score, `lipsync_reveal`.
3. `python helpers/cinema_vo.py storyboard --spec cinema/<name>.json` and **stop** for approval.
4. After approval: `python helpers/cinema_vo.py all --spec cinema/<name>.json`.
5. Grade with the checklist in `style/cinema-voiceover-broll.md`. Open `qc_timeline.jpg`,
   `qc_strip.jpg`, `head_matte_crop.jpg`, **and** `qc_dissolve_strip.jpg`.
6. `node helpers/finish.mjs` if you need the phone encode, then `python helpers/deliver.py`.
7. Report: paths, LUFS/TP, QC verdict, sheet paths, any words you corrected, one caption draft.

## CLI
| Command | Does |
|---|---|
| `storyboard` | Validate + print the gate (including the v6 lock and continuous score). Exit 2 if not approved. |
| `vo` | Valley splice, tail fades, same-recording room bed, natural vocal chain. |
| `mix` | Continuous score, ambient bed, SFX, stereo reveal, loudness, voice+ambient stem. |
| `text` | Emotional-arc cards + behind-head hero title. |
| `render` | Far-background bokeh, halation, embers, 0.50 s lip-sync dissolve, letterbox, loop. |
| `qc` | 1 s timeline sheet, 8-frame strip, 1:1 head-matte crop, dissolve strip, audio continuity. |
| `stems` | `-c:v copy` voice+ambient-only variant for an in-app licensed track. |
| `all` | Gate, then every stage. |
| `smoke` | Synthetic dry-run. No personal footage. |

## Mandatory QC
- **Full-timeline 1-second contact sheet** (`qc_timeline.jpg`) from `0s` to end. Scan every tile
  for bystander hands, arms, legs, or silhouettes.
- **8-frame contact strip** (`qc_strip.jpg`) must include the 0.50 s cross-dissolve frame, the
  live lip-sync frame, and the behind-the-head hero title. Frame 1 is texture; last frame loops.
- **1:1 head-matte crop** (`head_matte_crop.jpg`): razor-sharp hair edges, zero halo, title
  100% legible and above the face.
- **Ending-frame dissolve strip** (`qc_dissolve_strip.jpg`): monotonic walk into the loop, zero
  jump-back frames.
- **Audio continuity:** no digital-silence drop-outs across transitions, LUFS/TP targets, room
  tone in every cut pause, Whisper / heuristic 0-speech check on the ambient bed. Then LOOK.

## Do not
- Skip the storyboard gate on a real job.
- Drop the score to silence, splice the score, or leave digital silence in a cut pause.
- Use talking-head Karaoke Captions or Quick Punch on this format.
- Jump-cut inside the climax sentence, or let lip-sync drift off the 1:1 lock.
- Blur the chair with heavy person-only AI bokeh.
- Hardcode personal names, private quotes, or machine-specific media paths.
- Invent a new look. Propose it first.
