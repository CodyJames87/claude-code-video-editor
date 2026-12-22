# Cinema Voiceover B-Roll specs

One JSON spec per reel. Copy `sample-cinema-vo.json` to `cinema/<name>.json`, point `src` paths at
files in `public/media/` (including the climax lip-sync plate), write the storyboard, the continuous
score, kinetic B-roll notes, and the v6 `lipsync_reveal` block, and wait for the creator to approve
it (`storyboard.approved: true`) before `python helpers/cinema_vo.py all --spec cinema/<name>.json`.
Voice+ambient-only export: `python helpers/cinema_vo.py stems --spec cinema/<name>.json`.

Format guide: `style/cinema-voiceover-broll.md`.
Skill: `.claude/skills/cinema-voiceover-broll/SKILL.md`.
