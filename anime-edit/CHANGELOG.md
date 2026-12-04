# Changelog

## 2026-12-04: v4, pro fan-edit level is possible

Round 4 feedback: "the word size is not big enough", "the cuts feel a bit off", and make it possible to reach the level of Clinjo AE's "Can AI Replace Video Editors?" (Claude recreating FicTic Edits' "The Big Three") with free tools. Not every edit has to reach that level. v4 adds the layer tools that a pro fan edit uses and fixes caption size and cut timing with measured rules.

Added
- **Layer compositor** in `render_edl.py`: `layers` with `z` behind / front / over, subject re-paste through a matte warped with the picture (text and lightning behind the character), `grade_preset`, `finish`, `crop_keys`, whole-frame timing, `--still` and `--frames`. Plug-ins load on their own from `scripts/fx_*.py` and `scripts/kinetic.py`. v3 EDLs render byte-identically.
- **Eased push on every hold** by default with a 6% opening settle; shake only on impacts (`references/camera-v4.md`).
- `scripts/grades.py`: desat_cool, teal_storm, bw_hard, white_blowout, warm_fire, ink.
- **Accent cut engine**: `scripts/accents.py` (beat_this grid with a tempo sanity check, kicks, strong onsets, off-beats, words, sections, weights) and `scripts/cutplan.py` (rules 1-9: cut on accents, 0-2 frames early, beat palette, stutter bursts into impacts, impact alignment, drawing-aware in-points). `cutscan.py` v4 lists cuts, flashes and punches separately; `synccheck.py --accents` fails late cuts.
- **Moving side captions, the new default** (`kinetic_side` in `scripts/kinetic.py`; owner feedback: "I still don't like how static the placement of the text is"). Words sit in the empty space beside the subject, take a new spot on every shot and every word group, enter with a slide, directional blur, scale pop and small tilt (staggered word by word), drift while they hold, and blur out. Mixed sizes by role: filler 2.7%, main 5.5%, hero 8%, slam 14% of the height. Text colour is sampled per word so it reads on light and dark backgrounds. `"behind": true` lets words tuck behind the character.
- **STATIC check** in `capcheck.py`: it fails a `kinetic_side` or `lyric_slam` caption track when 60%+ of the sampled caption frames sit in one spot. `--allow-static` skips it for a deliberate locked title.
- **Kinetic type** `scripts/kinetic.py`: kinetic_side, lyric_slam, negative_space, stacked_title, bw_line and subtitle_glow presets, plus a motion-design kit (title_bar, pill, arrow, ring, badge, stamp, title_pair, watermark_flicker, credit_outro). 11 OFL fonts in `assets/fonts/`. `capcheck.py` v4 measures size, timing and coverage on the rendered file with OCR.
- **Mattes and eyes**: `scripts/fx_matte.py` (isnet-anime plus a guided filter that keeps hair spikes, cut-aware temporal smoothing, optional SAM 2.1 box prompt) and `scripts/fx_eyes.py` (imgutils detection plus optical-flow tracking, `eye_glow` thor/gojo/tony/crimson, `eye_recolor`).
- **Pixel FX**: `scripts/fx_light.py` (deep_glow, flash_stutter, bloom_flash, lightning, sparks, embers, dust, overlay), `scripts/fx_blur.py` (zoom_whip, dir_whip, flow_mblur, blur_in, spin_blur), `scripts/fx_look.py` (ink, bw_hard, white_box, theater, finish, bg_plate).
- **Reference match**: `scripts/refmeasure.py`, `scripts/refmatch.py` (per-frame source match with crop boxes into an EDL) and `scripts/testframes.py` (single-frame compare with SSIM and grade stats).
- **Level 3 extras**: `scripts/fx_rife.py` (slow motion split at source cuts), `scripts/fx_depth.py` (2.5D parallax, Depth Anything V2 Small), `scripts/fx_gl.py` (gl-transitions and post), `scripts/fx_upscale.py` (Real-ESRGAN anime video), `scripts/ae_export.py` (optional After Effects build script).
- `setup.sh` (core plus `--extras`) and `scripts/doctor.py` (smoke tests, fallbacks, capability level).
- References: `pro-fan-edit.md` (step-by-step, optional max-quality route), `captions.md`, `cuts.md`, `effects-v4.md`, `matte-eyes.md`, `kit.md`, `camera-v4.md`, `reference-match.md`, `heavy-paths.md`. `edl-schema.md` gained the v4 keys and shared file formats.
- Unit tests in `tests/`.

Changed
- SKILL.md rewritten around a capability ladder (Level 1 core, Level 2 matte/eyes/beats/OCR, Level 3 RIFE/depth/GL/upscale) and three routes: original edit, pro fan edit, reference match, plus commentary graphics.
- **Captions**: default `kinetic_side` (moving, beside the subject, mixed sizes, above). `lyric_slam` is for a drop, a title or a slam: sung word cap height 14% of H on 16:9 (8% on 9:16), hero 28% (14%), slam up to 60% (25%), negative-space dialogue 3.5/6/12%; ALL CAPS, stroke 10% of cap height; on the onset frame or 1 frame before, never later; text on 60%+ of captioned frames; never on the face.
- **Cuts**: 70%+ of cuts on weight-2+ accents, 0 late; cut frame = floor(attack x fps) - lead, lead 0-2 frames at 60 fps; shots of 0.5/1/2/4/8 beats; stutters of 0.13-0.25 s only into impacts; pace by section.
- Every script declares its own dependencies, so `uv run scripts/<name>.py` works, and every script answers `--help` (including `tracked-camera/track.py`, which had a machine-specific Python path).
- `setup.sh` with no extras no longer stops with "unbound variable" on the bash 3.2 that ships with macOS.

Removed
- The 205 px Coolvetica, no-caps, thin-stroke caption look (creative-direction section 9, the SKILL.md caption line).
- The "no two cuts within 1.0 s" rule.

Known gaps
- The quick isnet matte can drop a dark raised arm on some frames; use `--sam2 box` or pick another shot.
- Kick detection is weaker on orchestral low end; section labels are coarse (override with `--sections`).
- `kinetic_side` on a centred front-on close-up: a long hero word (9+ letters at 8%) does not fit beside the face, so part of it passes behind the character. Pick a wider shot or a shorter hero word there.
- OCR in `capcheck.py` can read a lowercase hero word in a mixed-size block as smaller than it renders (the proof's "win" read 5.9% for an 8% word) and can read a capital I as l. Look at the frames before resizing. Filler words only warn.
- Big `lyric_slam` words placed behind the character lose letters where the body covers them. Keep any word that must be read in front of the character.
- `ae_export.py` has not been run inside After Effects. `fx_depth.py` orbit and dolly moves are untested.

## 2026-12-03: v3, divergence

Round 3 gave three different models the same brief and skill, and all three made the same glass-shatter edit in nearly the same shot order. The skill pointed every editor at one motif and one worked example, so it is changed to push editors apart.

Added
- SKILL.md, "Find an idea nobody else would make": write five concepts that differ in kind, strike the first idea and the stock moves for the fight, pick the one only this footage and song can make, and choose tools after the idea. 3D and every other tool are options, not requirements.

Removed
- The screen-space motif reference and the full worked edit that came with it, and the worked plan example in creative-plan.md. Editors copied them instead of inventing.

Changed
- SKILL.md step 4 builds the edit around the chosen concept instead of recommending a drawn motif.

## 2026-12-03: v2 checks round (Gojo vs Toji)

Added
- `scripts/cutscan.py`: lists every visible cut in an export (histogram plus pixel difference, local peaks). Finds hidden cuts inside source picks; it caught nine in one rough cut.
- `scripts/winsheet.py`: labelled frame sheets of any time windows across one or more videos (join sheets, frame-by-frame payoff checks, source scouting).
- `scripts/audiocorr.py`: correlates an export's audio with the locked song from sample zero, reporting the best lag and per-4 s windows.
- `scripts/capcheck.py`: checks every caption's start against word timings from a speech JSON and prints only the caption words, never lyric lines.

Changed
- SKILL.md, Build the cut: scan the rough export for hidden cuts and fix the in and out points before any effects. Make a join sheet of every cut.
- SKILL.md, Lock the creative brief: keep lyric transcripts on disk and print only the caption words used.
- SKILL.md, Verify: dark voids and tinted negatives on blown-out impact frames, outlines for drawn lines, and the sync and caption checks with the new scripts.
