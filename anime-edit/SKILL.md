---
name: anime-edit
description: Direct and render anime fight edits, AMVs, fan edits, contest entries and Shorts from anime footage, a song and SFX, up to pro fan-edit level. Use for anime edits, beat and accent sync, same-song remakes, big kinetic captions and lyric slams, text behind the character, subject cutouts and background plates, glowing tracked eyes, lightning behind a character, flash stutters, radial whip-ins, ink and B&W switches, eased push on holds, RIFE slow motion, depth parallax, recreating a reference edit frame by frame, motion-design callouts (pills, arrows, rings, stamps) over anime clips, Gojo, Toji or Sukuna edits. Pick an idea, cut on music accents, layer it, then verify the exported video.
---

# Anime edit (v5)

Start with the image the viewer should remember, set it up early, change its meaning in the fight, and let the last shot show what changed. v4 adds the layer tools of a pro fan edit (text behind the subject, tracked eye glow, lightning behind the body, whip-ins, kinetic type). An edit does not have to use them all; use them when the idea or the owner's reference asks for that level.

## Rules (always)

- Never Blender, at any step. 3D comes from three.js in one headless Chrome, pygfx, or 2.5D depth parallax (`fx_depth.py`).
- Never AI image or video generators. ML that analyses or transforms real footage is fine: segmentation, matting, depth, optical-flow interpolation, landmarks, upscalers.
- Read footage and songs in place by path; never copy them into folders. Scratch goes in `work/`.
- One heavy job at a time (matting, RIFE, depth, upscaling, full renders). Python deps come from `uv run` (every script declares its own); `ffmpeg -nostdin`; never depend on ffmpeg `drawtext`.
- Sung lyrics are copyrighted: keep transcripts in JSON on disk and print only the single caption words you use.
- The owner's reference is the bar, never our own score. Untested is pending.

## 0. Check the machine and pick a route

Run `bash setup.sh` once (add `--extras matte,eyes,beats,ocr` for Level 2, `--extras all` for Level 3), then `python3 scripts/doctor.py`. Use the highest level it reports OK; each missing extra has a fallback ([heavy paths](references/heavy-paths.md)).

| Level | Adds | Unlocks |
|---|---|---|
| 1 core | accents (librosa fallback), cutplan, kinetic type, grades, blur transitions, light FX, kit | accent-cut edits with big captions and whips |
| 2 + matte, eyes, beats, ocr | `fx_matte.py`, `fx_eyes.py`, beat_this, OCR capcheck | text and lightning behind the subject, bg plates, eye glow |
| 3 + rife, depth, gl, upscale, sam2 | `fx_rife.py`, `fx_depth.py`, `fx_gl.py`, `fx_upscale.py` | Twixtor-style slow motion, parallax pushes, GL transitions, clean-up |

Routes:
- **Original edit** (default): sections 1-5 below.
- **Max quality / "like a pro fan edit"**: follow [Pro fan edit recipe](references/pro-fan-edit.md) step by step. Optional; costs more time and compute.
- **Recreate a reference edit** ("remake this", "match his editing"): [Reference match](references/reference-match.md): `refmeasure.py` → `refmatch.py` → `render_edl.py` → `testframes.py`, fix the worst gap, repeat.
- **Commentary or explainer graphics over anime clips** (pills, arrows, rings, badges, stamps, title bars): [Kit](references/kit.md). Keep anime clips in the background, not a black card.

## 1. Find an idea nobody else would make

Watch the footage and listen to the song yourself; make your own contact sheets and timings. Write five concepts that differ in kind (time, space or camera, sound, the frame itself, a broken rule), each one sentence: the remembered image, who has control, the one technique. Strike the first idea and every stock move for this fight (glass cracks, flash on every hit, generic slow-mo payoff, anything copied from an example). Pick the one only this footage and song can make, then choose tools for it. Write the five and the reasons at the top of the plan. [Creative direction](references/creative-direction.md) covers story, framing, holds and sound.

## 2. Captions: every word, mixed fonts, a new spot every shot (owner, v5: "if you do captions you gotta do every word and you gotta change up the font to be creative", "we need to create a better tool with a stronger font")

Use `scripts/captions_v5.py` for every captioned edit. The bar is Clinjo's AE edit: word groups built on one word at a time beside the face, a gold heavy serif italic for small words, heavy white caps for the rest, a big condensed or gothic hero word with chrome or a red extrude. Three commands:

```bash
UVC='uv run -q --with numpy --with opencv-python-headless<5 --with pillow --with onnxruntime'
# 1. word timings (skip when the round gives you a words file); --lyrics force-aligns your lyric text
uv run -q --with faster-whisper scripts/captions_v5.py words SONG.wav -o work/words.json [--lyrics lyrics.txt]
# 2. caption layer: ProRes 4444 with alpha + placements.json (+ comp.mp4 for review)
$UVC scripts/captions_v5.py render --words work/words.json --video PICTURE.mp4 -o work/cap \
    [--style clinjo|cursed] [--cuts shots.json] [--offset SONG_SECONDS_AT_PICTURE_START] [--audio SONG.wav] --comp
# 3. the gate: must print RESULT: PASS
$UVC scripts/captions_v5.py check work/cap
```

Run `check` on the same machine that rendered the layer. A ProRes 4444 layer encoded by one machine's ffmpeg can decode as empty on another, and then every word reads as a MISS.

- **Every sung word.** Coverage is the default and cannot be turned off: each word builds on at its own onset (2 frames early) and stays until its group exits; a word still sung across a cut is shown again in the next shot. `check` reads the rendered alpha and FAILs any sung word without ink at its onset and mid-point, and any frame inside a sung word with no caption at all.
- **Fonts mixed by role** (all OFL, `assets/fonts/`): filler = Merriweather Black Italic, gold glow; main = Montserrat Black caps, white with glow; hero = Anton chrome, Bebas Neue grunge, Dela Gothic One red extrude, Archivo Black chrome, cycling group by group; slam (the two longest held words) = Dela Gothic One or Anton at 19-23% of the height. A `role` in words.json overrides. `check` FAILs under 3 fonts.
- **Placement per shot.** isnet-anime subject matte plus the anime face cascade make a cost map; the block goes in the empty space beside the subject, aligned toward it, away from the last three spots and out of the centre band. Every group keeps its drift, pop, shake and exit travel plus a 4% margin from each edge, so no letter leaves the frame. Hero groups on a clear subject go behind it every other time: the letters are cut by a per-frame matte only on frames where the subject hides at most 18% of them; past that the word is drawn in front (hard limit 20%, measured on the rendered layer). `check` FAILs fewer than 4 of 9 grid cells, one cell over 45% of groups, front words on a face, OCCLUDED (a behind word showing under 80% of its letters), or OFFFRAME (letters past an edge while visible).
- **Motion** (Clinjo): words fade in with blur and a small rise, small gold words slide in from the side, hero words pop 1.45 to 1.0 with a back ease and a 2-frame shake, the group drifts away from the subject while it holds, and it exits with blur, fade and a lift, side whip or scale-out in at most 4 frames, only after its last word is sung (no room = hard cut). One group on screen at a time. `check` FAILs OVERLAP (two groups on one frame) and GHOST (a word half-transparent for over 6 frames at entry or exit), read from `trace.json`, which render writes next to the layer.
- Overlay the layer last: `ffmpeg -i PICTURE.mp4 -i work/cap/captions.mov -filter_complex overlay ...` (`--comp` does this). Never print the lyrics; print single words and timings only.
- The older `kinetic` layer (`kinetic.py`, presets `kinetic_side`, `lyric_slam`) and `capcheck.py` (OCR) still work for one-word slams and titles: [captions](references/captions.md).

## 3. Cuts: on accents, never late (owner: "the cuts feel a bit off")

Details and the rule numbers: [cuts](references/cuts.md).

- `accents.py SONG --start S --dur D --fps 60 -o accents.json --sheet accents.png`: beat_this grid with a tempo sanity check (rejects 4/3, 2x and 1/2 errors), kicks, strong onsets, off-beats, words, sections, weights. Override sections with `--sections` after listening once.
- Cut on accents, not the plain grid: **70%+** of cuts within the hit window of a weight-2+ accent, **0** cuts after their attack.
- Cut frame = `floor(attack × fps) − lead`, lead **0-2 frames at 60 fps** (0-1 at 30). The picture may lead the sound, never trail it.
- Shot lengths from the palette 0.5 / 1 / 2 / 4 / 8 beats. Stutters of 0.13-0.25 s, 2-4 per burst, **only into an impact or the drop**. Runs fill whole bars; mark every 8-beat phrase with a cut or a hit.
- Pace by section: intro one held shot or 2-beat cuts carried by text; verse 1 beat; drop 0.5-1 beat (1.2-2.0 cuts/s); payoff 4-8 beats with motion inside.
- A shot with `"impact": source_s` lands its hit drawing on the heaviest accent inside it. In-points move to the first new drawing and away from source cuts within 3 frames of a shot edge.
- Whole frames everywhere. Flashes are not cuts. The old "no two cuts within 1.0 s" rule is gone.
- `cutplan.py draft.json accents.json -o shots.json --sheet plan.png` applies all of this; `synccheck.py OUT.mp4 --accents accents.json` must PASS (70%+ hits, 0 late).

## 4. Build

1. **Song and accents** (section 3). Mark the drop, the breaks and the biggest bass entry.
2. **Footage.** `scan_clips.py` and `shots.py` log action, size and facing; `winsheet.py` for frame windows. Note each impact frame in source seconds. Run `cutscan.py` on a rough export and move any pick that hides a source cut.
3. **Hero shots only, matte and eyes.** `fx_matte.py SRC --in T --dur D -o work/mattes` on shots that get text or light behind the subject or a plate; `fx_eyes.py track SRC --in T --dur D -o work/eyes/<stem>.json` on eye close-ups, then `fx_eyes.py preview` to check the track. [Matte and eyes](references/matte-eyes.md).
4. **Plan.** Draft shots with `want` (beats), `role` and `impact`, run `cutplan.py`, read `plan.png`. Write `words.json` with roles. Choose one signature per section (title behind the subject, eye glow and lightning at the drop, ink switch on a line).
5. **Layer the EDL** ([schema](references/edl-schema.md)): `"version": 4`, `mattes`, `eyes`, `words`, `accents`, `grade_preset`, `finish`, `layers` with `z` behind / front / over; captions as `{"type": "kinetic", "preset": "kinetic_side", "t0": ..., "t1": ..., "z": "over"}`. Effects by accent weight: [effects v4](references/effects-v4.md) (5 drop: flash_stutter + zoom_whip + shake; 4 kick: flash or whip; 3 snare: dir_whip; 2 word: ink or bw_hard; hero hold: eye_glow + lightning behind + deep_glow). Every hold gets an eased push by default ([camera](references/camera-v4.md)); shake only on impacts. Older effects, grade-motion, ramps, vector and tracked-camera tools: [effects](references/effects.md), [motion](references/motion.md), `scripts/grade-motion/CARD.md`, `scripts/ramps/CARD.md`.
6. **Optional heavy passes** (Level 3): `fx_rife.py` slow motion split at source cuts, `fx_depth.py` parallax push on a held frame, `fx_gl.py` transitions and post, `fx_upscale.py` for soft sources. Render each to its own clip and cut it in as a shot.
7. **Small first.** `render_edl.py EDIT.json --still T` on 3 hero moments and `--frames A-B` on the drop; look, then `--preview`, then the full render.

## 5. Verify the exported file

- `synccheck.py OUT.mp4 --accents accents.json` PASS; `cutscan.py OUT.mp4` shows only planned cuts (flashes and punches listed apart); `audiocorr.py OUT.mp4 SONG.wav` best lag 0.
- `capcheck.py` PASS on every captioned section (no STATIC); look at each hero word at phone size and watch that the text moves.
- Compare frames before and after every colour change inside one shot, and the payoff, at full size. With a reference, `testframes.py REF.mp4 OUT.mp4 T1 T2 ... -o compare.jpg` and name each gap in plain words; fix only the failed piece.
- Play the key action muted: who acts, what connects, what changes must read with no sound and no text.
- Decode: `ffmpeg -nostdin -v error -xerror -i OUT.mp4 -f null -`; check duration, size, fps; record the hash.
- Receipt: the idea, song window, level used, the check results, known gaps, and what is still pending (listening, owner review).

[Measured reference numbers](references/recipe.md) · [sources](references/sources.md) · [contest mode](references/contest-mode.md) · [creative plan compiler](references/creative-plan.md) · [SFX library](references/sfx-library.md) · [kit](references/kit.md) · [pro fan edit recipe](references/pro-fan-edit.md) (worked v4 EDL).
