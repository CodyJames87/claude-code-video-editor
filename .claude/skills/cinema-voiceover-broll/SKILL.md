---
name: cinema-voiceover-broll
description: >
  Build a 15-25s 9:16 Cinema Voiceover B-Roll reel (texture cold open, editorial-to-display type,
  3-act score, v6 Lip-Sync Reveal Payoff, seamless loop). Use when the brief names this format or
  profile, or asks for a cinema / fire-lit / voiceover B-roll motivational short.
---

# Cinema Voiceover B-Roll Reel

Read `style/cinema-voiceover-broll.md` and `style/profiles/cinema-voiceover-broll.md` before planning.
This is a dedicated Python pipeline, not a Remotion talking-head edit.

**Standing payoff:** v6 Lip-Sync Reveal. Act 2 builds on silent atmospheric B-roll, then a 0.50 s
cross-dissolve lands on continuous 1:1 frame-locked lip-sync of the closing climax sentence.

## Hard rules
- Storyboard first. Print the gate. **Wait** until the creator approves (`storyboard.approved: true`).
- 15–25 s, 1080×1920, 30 fps.
- Frame 1 is pure texture. Never open on a cropped torso.
- On-screen words match the voiceover. Attribution if quoting someone. No invented quotes.
- Text never covers a face. Whole head stays in frame.
- `accent` from `brand.config.json` is the only highlight.
- Music is an explicit ON/OFF. If ON, describe the 3-act score.
- Phrase tails must not clip. Listen to every splice.
- v6 payoff is the default. Opt out only with `"lipsync_reveal": { "enabled": false }`.
- Climax lip-sync is continuous: zero mid-sentence jump-cuts, zero lip-sync drift.
- Deliver for review. Never post.

## v6 Lip-Sync Reveal Payoff
1. Act 2 opens on silent atmospheric B-roll (same cinema look). After that build, execute a
   **0.50 s cross-dissolve** directly into **continuous 1:1 frame-locked** lip-synced footage of
   the speaker delivering the closing climax sentence.
2. Match the speaking plate to the same 35mm warm grade, f/1.4 bokeh, Kodak crimson-amber
   halation, handheld breath, and drifting embers. Run its audio through the same drier
   warm-bottom vocal EQ/compression chain as the earlier B-roll VO (`VOCAL_EQ` /
   `apply_lipsync_vocal_chain`) so the dissolve has zero timbral shift.
3. Per-frame `rembg` head/shoulder matting on the speaking climax frames. Composite the wide
   hero punchline **behind the crown of the speaker's head**, with a subtle warm firelight
   under-glow on the lower edge of the letters.
4. After the final spoken word, hold a clean **~0.80 s** gentle slow-mo post-line gaze. Trim
   cleanly before any trailing filler (`you know`). Then swell the opening slow-mo texture back
   across the frame with returning cinema bars so the last frame loops into Frame 1.
5. Lock timestamps with `compute_lipsync_lock` / `lipsync_reveal` in the spec:
   `source_start_s`, `source_end_s`, `dissolve_dur_s` (0.50), `post_hold_s` (0.80). Verify
   zero drift, one unbroken source range, and enough dissolve pre-roll in the raw clip.

## Workflow
1. Probe / collect: voiceover WAV, texture plate, subject plates, climax lip-sync plate,
   optional ambience + score. Copy media into `public/media/`.
2. Write `cinema/<name>.json` from `cinema/sample-cinema-vo.json`. Fill the storyboard:
   hook, attribution, truth, 3 acts, breathing pauses, music ON/OFF + score, `lipsync_reveal`.
3. `python helpers/cinema_vo.py storyboard --spec cinema/<name>.json` and **stop** for approval.
4. After approval: `python helpers/cinema_vo.py all --spec cinema/<name>.json`.
5. Grade with the checklist in `style/cinema-voiceover-broll.md`. Open `qc_strip.jpg` **and**
   `head_matte_crop.jpg`.
6. `node helpers/finish.mjs` if you need the phone encode, then `python helpers/deliver.py`.
7. Report: paths, LUFS/TP, QC verdict, strip path, head-matte crop path, any words you
   corrected, one caption draft.

## CLI
| Command | Does |
|---|---|
| `storyboard` | Validate + print the gate (including the v6 lock). Exit 2 if not approved. |
| `vo` | Valley splice, tail fades, room bed, warm dry EQ. |
| `mix` | 3-act bed, SFX, stereo reveal, loudness. |
| `text` | Emotional-arc cards + behind-head hero title. |
| `render` | Bokeh, halation, embers, 0.50 s lip-sync dissolve, letterbox, loop. |
| `qc` | 8-frame strip, 1:1 head-matte crop, loudness, tails, safe zones. |
| `all` | Gate, then every stage. |
| `smoke` | Synthetic dry-run. No personal footage. |

## Mandatory QC
- **8-frame contact strip** (`qc_strip.jpg`) must include the 0.50 s cross-dissolve frame, the
  live lip-sync frame, and the behind-the-head hero title. Frame 1 is texture; last frame loops.
- **1:1 head-matte crop** (`head_matte_crop.jpg`): razor-sharp hair edges, zero halo, title
  100% legible.
- LUFS / true peak, phrase tails, safe zones, music toggle, SFX. Then LOOK.

## Do not
- Skip the storyboard gate on a real job.
- Use talking-head Karaoke Captions or Quick Punch on this format.
- Jump-cut inside the climax sentence, or let lip-sync drift off the 1:1 lock.
- Hardcode personal names, private quotes, or machine-specific media paths.
- Invent a new look. Propose it first.
