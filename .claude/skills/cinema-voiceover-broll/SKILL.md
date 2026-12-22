---
name: cinema-voiceover-broll
description: >
  Build a 15-25s 9:16 Cinema Voiceover B-Roll reel (texture cold open, editorial-to-display type,
  3-act score, seamless loop). Use when the brief names this format or profile, or asks for a
  cinema / fire-lit / voiceover B-roll motivational short.
---

# Cinema Voiceover B-Roll Reel

Read `style/cinema-voiceover-broll.md` and `style/profiles/cinema-voiceover-broll.md` before planning.
This is a dedicated Python pipeline, not a Remotion talking-head edit.

## Hard rules
- Storyboard first. Print the gate. **Wait** until the creator approves (`storyboard.approved: true`).
- 15–25 s, 1080×1920, 30 fps.
- Frame 1 is pure texture. Never open on a cropped torso.
- On-screen words match the voiceover. Attribution if quoting someone. No invented quotes.
- Text never covers a face. Whole head stays in frame.
- `accent` from `brand.config.json` is the only highlight.
- Music is an explicit ON/OFF. If ON, describe the 3-act score.
- Phrase tails must not clip. Listen to every splice.
- Deliver for review. Never post.

## Workflow
1. Probe / collect: voiceover WAV, texture plate, subject plates, optional ambience + score.
   Copy media into `public/media/`.
2. Write `cinema/<name>.json` from `cinema/sample-cinema-vo.json`. Fill the storyboard:
   hook, attribution, truth, 3 acts, breathing pauses, music ON/OFF + score.
3. `python helpers/cinema_vo.py storyboard --spec cinema/<name>.json` and **stop** for approval.
4. After approval: `python helpers/cinema_vo.py all --spec cinema/<name>.json`.
5. Grade with the checklist in `style/cinema-voiceover-broll.md`. Open `qc_strip.jpg`.
6. `node helpers/finish.mjs` if you need the phone encode, then `python helpers/deliver.py`.
7. Report: paths, LUFS/TP, QC verdict, strip path, any words you corrected, one caption draft.

## CLI
| Command | Does |
|---|---|
| `storyboard` | Validate + print the gate. Exit 2 if not approved. |
| `vo` | Valley splice, tail fades, room bed, warm dry EQ. |
| `mix` | 3-act bed, SFX, stereo reveal, loudness. |
| `text` | Emotional-arc cards + hero title. |
| `render` | Bokeh, halation, embers, letterbox, loop. |
| `qc` | 8-frame strip, loudness, tails, safe zones. |
| `all` | Gate, then every stage. |
| `smoke` | Synthetic dry-run. No personal footage. |

## Do not
- Skip the storyboard gate on a real job.
- Use talking-head Karaoke Captions or Quick Punch on this format.
- Hardcode personal names, private quotes, or machine-specific media paths.
- Invent a new look. Propose it first.
