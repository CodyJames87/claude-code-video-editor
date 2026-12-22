# Profile: cinema-voiceover-broll

Cinema Voiceover B-Roll reels: 15–25 s, 9:16, one voiceover, kinetic atmosphere B-roll, emotional-arc type,
continuous score. Not a talking-head caption edit and not Text Thread.

Base: `CLAUDE.md` + `style/cinema-voiceover-broll.md` + the cinema entries in `style/effects-library.md`.

## Effects (library names)
| Effect | When |
|---|---|
| **Texture Cold Open** | Always. Frame 1 is slow-mo atmosphere, never a cropped torso. Dark vignette behind hook type if the plate is bright. |
| **Cinema Bokeh** | Subject shots. Far-background blur only (`sigma ~6.5`); subject and chair stay sharp. |
| **35mm Halation** | Always, light Kodak crimson-amber (`~0.26`), stronger on the flash and fire peaks. |
| **Ember Drift** | Restrained warm particles, `25–28`, soft-focus. |
| **Letterbox Reveal** | Bars through Act 1; open with the Act 2 reveal; return for the loop. |
| **Editorial Serif** | Act 1 setup and hook. Italic / small-caps, wide tracking. |
| **Condensed Display** | Act 2 conviction lines. |
| **Behind-Head Hero** | One climax line behind the crown, full-res portrait matte, title above the face. |
| **Lip-Sync Reveal** | v6 default. 0.50 s dissolve into 1:1 climax lip-sync, 0.80 s gaze hold. |
| **Texture Loop** | Gaze hold, then texture + bars return to frame 1. Monotonic dissolve. |
| **Cinema VO Chain** | Always, on the voiceover, before the mix. Natural chain, room tone in every pause. |
| **Continuous Score** | Only when `music.enabled` is true. One uncut slice through the climax. |

## Template fills
- **Music / audio:** honor `music.enabled`. Cinema VO Chain first. Continuous score if ON. Music `-20.5..-22.0` LUFS. Mix to `-14.0..-14.5` LUFS, TP `<= -1`.
- **Hook:** verbatim, readable on the cold open, off the face. Attribution card if quoting someone. Dark backing vignette on bright texture.
- **Captions:** cinema cards, not Karaoke Captions. Words match the VO.
- **Camera:** no talking-head punches. Handheld breath only. Kinetic B-roll, tight macros, zero bystander limbs.
- **SFX:** heartbeat, flash whoosh, reveal boom. No whoosh/pop kit unless asked.
- **Payoff:** v6 Lip-Sync Reveal is the standing default (`lipsync_reveal`).
- **QC:** storyboard gate, cinema QC checklist, 1 s timeline sheet, 8-frame strip, 1:1 head-matte crop, dissolve strip, audio continuity, then deliver for review.

## Run
`python helpers/cinema_vo.py all --spec cinema/<name>.json` after the storyboard is approved.
