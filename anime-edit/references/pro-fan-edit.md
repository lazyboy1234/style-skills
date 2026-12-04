# Pro fan edit recipe (optional, max quality)

Use this when the owner wants an edit at the level of a professional fan edit such as FicTic Edits' "The Big Three", or of the Claude recreation of it in Clinjo AE's "Can AI Replace Video Editors?". It is **optional**. Most edits do not need every device here, and the skill works without it. It costs more: plan on matting and eye tracking for 4-8 hero shots, and renders of about 0.5 s per 1080p frame on a Mac CPU.

What makes that level, measured on the FicTic edit (28.5 s, 60 fps): 1.33 cuts per second, median shot 0.60 s, about 68% of cuts within 70 ms of a kick and a median of 2 frames early, 21 blur transitions and no crossfades, 8 short shake bursts and no constant shake, an eased push on every hold, text behind the subject, mixed-size kinetic type, glowing eyes, lightning behind the body, ink and B&W switches, and background-replace plates. The gap between a plain beat edit and this is layering, not cut count.

Needs Level 2 (`bash setup.sh --extras matte,eyes,beats,ocr`, then `python3 scripts/doctor.py`). Level 3 adds slow motion and parallax.

## 1. Measure the bar

- With an owner reference: `uv run scripts/refmeasure.py REF.mp4 -o work/targets.json --song SONG.wav`. Copy cuts per second, the shot-length mix, the blur-transition count, shake bursts, caption sizes and grade numbers into the plan as targets.
- Without one, use the FicTic numbers above and the caption and cut rules in SKILL.md.
- To recreate the reference itself rather than make an original edit, switch to [reference-match.md](reference-match.md).

## 2. Song map

```bash
uv run scripts/accents.py SONG.wav --start S --dur D --fps 60 -o work/accents.json --sheet work/accents.png
```

Read the sheet and listen once. Fix the sections with `--sections "0:intro,8.6:verse,22.77:drop"` if they are coarse. Write down the drop, the 2-4 heaviest kicks, and the phrase boundaries. If the song has vocals, get word times (isolated vocal stem plus speech recognition) into a JSON file on disk.

## 3. Cast the hero shots

Run `scan_clips.py` and `shots.py`, then pick one shot per job. Each one needs a clear subject silhouette.

| Job | What the shot needs | Device it carries |
|---|---|---|
| Title | subject with headroom or side room | text behind the subject (`kinetic` lyric_slam hero or `stacked_title`) |
| Line on a hold | a face with empty space beside it | `negative_space` dialogue block |
| Eye close-up | both eyes visible for 1-2 s | `eye_glow` (thor, gojo, tony, crimson) or `eye_recolor` |
| Power hold | a body or upper body, 1.2-2 s | `lightning` behind + `deep_glow` + `embers` |
| Plate | a clean pose to cut out | `bg_plate` (washed, zoom-blurred plate) + `sparks` |
| Impacts | the hit drawing, logged in source seconds | `impact` key, flash stutter, whip, shake |
| Run | fast motion | `flow_mblur`, optional `fx_rife.py` slow motion |

## 4. Mattes and eyes on hero shots only

```bash
uv run scripts/fx_matte.py SRC.mp4 --in 75.0 --dur 2.0 -o work/mattes        # one shot at a time
uv run scripts/fx_eyes.py track SRC.mp4 --in 96.5 --dur 2.0 -o work/eyes/<stem>.json
uv run scripts/fx_eyes.py preview SRC.mp4 --eyes work/eyes/<stem>.json -o work/eyes-check.jpg
```

Open the matte sheet (`work/mattes/<stem>/sheet.jpg`): hair spikes kept, no flicker. If an arm drops out or a second character gets grabbed, rerun with `--sam2 box` (a CUDA box helps) or pick another shot. If the eye track drifts, add manual `--keys`. Details: [matte-eyes.md](matte-eyes.md).

## 5. Plan the cut

Write a draft with `want` in beats, a `role` (hold, run, stutter, impact, payoff) and `impact` times, then:

```bash
uv run scripts/cutplan.py work/draft.json work/accents.json -o work/shots.json --intro-hold 4.2 --fx-hits --sheet work/plan.png
```

Section pace: an intro of one text-carried hold (FicTic holds 4.2 s), a verse at 1 beat, a stutter burst of 2-4 cuts of 0.13-0.25 s into the drop, the drop at 0.5-1 beat, and a payoff of 4-8 beats with motion inside it. Read `plan.png`. Every stutter burst must end on its target, and no cut may come after its attack.

## 6. Words

Write `work/words.json` (edit seconds): `[{"w": "STRONGEST", "t": 0.8, "t1": 2.0, "role": "hero"}]`. Use 1-3 heroes per edit (song-title words or the biggest line). Group a `negative_space` line with `"block": n`. Sizes come from the preset (main 14%, hero 28%, negative-space filler/main/hero 3.5/6/12% of H).

## 7. Layer the EDL, one signature per section

| Section | Signature | EDL |
|---|---|---|
| Intro | settle-in camera, title behind the subject, optional `title_bar` or `stacked_title` | auto camera; `kinetic` lyric_slam or stacked_title; `kit` |
| Verse | `negative_space` line on a hold, `ink` or `bw_hard` switch on one word, `dir_whip` on snares | `kinetic` negative_space; fx `ink` t..t1; fx `dir_whip` |
| Build | flash stutter burst into the drop, `bloom_flash` just before it | fx `flash_stutter`; fx `bloom_flash` |
| Drop | `zoom_whip` + `flash_stutter` + shake on the drop cut, then eye glow and lightning behind on the power hold, teal_storm grade | see the example below |
| Payoff | 4-8 beat hold with a push, `bg_plate` and `sparks`, or a `fx_depth.py` parallax push | layers `bg_plate`, `sparks`; or a parallax clip as a shot |
| Outro | `spin_blur` to white, `credit_outro` behind the subject | fx `spin_blur`; `kit` credit_outro `z: behind` |

Do not put two blur transitions on one cut. A whip must be sharp again by frame 6. Do not use the same transition twice in a row. The full menu by accent weight is in [effects-v4.md](effects-v4.md).

Example (paths absolute in real use). The two shots below were render-checked with `--still`: the title text sits behind Gojo's head, and lightning sits behind him with both eyes glowing.

```json
{
  "version": 4, "out": "work/pro/edit.mp4", "size": [1920, 1080], "fps": 60,
  "music": {"file": "/abs/song.wav", "start": 14.66},
  "mattes": "work/mattes", "words": "work/words.json", "accents": "work/accents.json",
  "grade_preset": "desat_cool",
  "finish": {"sharpen": 0.6, "grain": 0.03, "vignette": 0.25},
  "shots": [
    {"clip": "/abs/gojo.mp4", "in": 75.0, "dur": 2.0, "push_dir": "in"},
    {"clip": "/abs/gojo.mp4", "in": 96.5, "dur": 1.3, "grade_preset": "teal_storm"}
  ],
  "layers": [
    {"type": "kinetic", "preset": "lyric_slam", "t0": 0.0, "t1": 2.0, "z": "over"},
    {"type": "kit", "el": "title_bar", "text": "GOJO vs TOJI", "t0": 0.3, "t1": 2.0, "z": "over"},
    {"type": "lightning", "t0": 2.0, "t1": 3.3, "z": "behind", "bolts": 4, "to": "subject", "dim": 0.5, "spill": 0.3},
    {"type": "eye_glow", "eyes": "work/eyes/gojo.json", "preset": "thor", "t0": 2.0, "t1": 3.3, "z": "front"},
    {"type": "embers", "t0": 2.0, "t1": 3.3, "z": "front"}
  ],
  "fx": [
    {"t": 2.0, "type": "flash_stutter", "frames": [0, 2]},
    {"t": 2.0, "type": "zoom_whip", "frames": 6, "amount": 0.3, "center": "subject"},
    {"t": 2.0, "type": "shake", "px": 30, "dur": 0.3},
    {"t": 2.0, "type": "deep_glow", "t1": 3.3, "threshold": 0.92}
  ]
}
```

On bright anime frames keep `deep_glow` threshold at 0.9 or higher, or faces blow out to white. One `mattes` folder serves every clip; each clip's cache sits in its own `<stem>/` subfolder.

## 8. Optional Level 3 passes

- Slow motion into a hit: `uv run scripts/fx_rife.py SRC.mp4 --in 39.33 --dur 2.0 --factor 4 -o work/slow.mp4 --sheet work/slow.jpg`. It splits at source cuts, so nothing ghosts across a cut. Cut the clip in as a shot.
- Parallax push on a held frame: `uv run scripts/fx_depth.py SRC.mp4 --at 75.0 --dur 1.5 --move push --amount 0.07 -o work/push.mp4`. Keep the amount at 0.10 or less, because hair tips can split onto the middle layer above that.
- GL transitions or post: `uv run scripts/fx_gl.py list`, then `transition` or `post`, or the `gl_post` effect in the EDL.
- Soft 720p source: `uv run scripts/fx_upscale.py SRC.mp4 --in T --dur D --scale 2 -o work/up.mp4`.
- After Effects owners can export the EDL with `scripts/ae_export.py EDIT.json -o build.jsx` (untested inside AE). See [heavy-paths.md](heavy-paths.md).

## 9. Render small, then check like the reference

```bash
uv run scripts/render_edl.py work/edit.json --still 1.2          # title
uv run scripts/render_edl.py work/edit.json --frames 110-200     # the drop
uv run scripts/render_edl.py work/edit.json --preview
uv run scripts/render_edl.py work/edit.json
uv run scripts/synccheck.py work/pro/edit.mp4 --accents work/accents.json      # 70%+ hits, 0 late
uv run scripts/capcheck.py work/pro/edit.mp4 work/words.json --preset lyric_slam --faces
uv run scripts/testframes.py REF.mp4 work/pro/edit.mp4 1.0 4.2 9.1 12.0 20.2 -o work/compare.jpg
```

Put each hero moment beside its reference frame. Name every gap in plain words (text too small, glow too wide, whip not sharp by frame 6, cut 3 frames late), fix only the piece that failed, and render that window again. Stop when the reference bar is met, not when a score says so.
