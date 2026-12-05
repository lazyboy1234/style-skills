---
name: cartoon-history-2d
description: Make a 60 to 75 s vertical 2D cartoon history Short in a polished vector look (white round heads, shiny eyes with white highlight dots, jewelled and patterned costumes, a richly detailed set for every place, crisp dark outlines, word-pop captions, something moving every second) drawn in code with Canvas 2D and rendered frame by frame in headless Chromium from one story.json. Use for cartoon history, funny history explainer, "how kings survived X", 2D history Short.
---

# 2D Cartoon History Short (v2, polished vector look)

A fast, dry, second-person history story ("you are the king") told over clean, polished vector cartoons that look like finished SVG art. Every frame should feel rich: shiny eyes, gems that catch the light, gold trim on everything royal, patterned cloth, a different detailed set for every place, and something new moving every second. The narrator never stops; the jokes land on picture, not on silence.

**Drawn in code only.** No Blender, no image generation, no stock art or stock clips, no video generation. Every character, prop and set is a Canvas 2D function in `kit/draw-helpers.js` (or your own `extend` module built from its primitives), rendered by headless Chromium (`playwright-core`). Nothing opens a window.

**Original characters only.** Copy the style (anatomy, line weight, palette, camera, captions, pacing), never a creator's cast, jokes or parodies. Never redraw a reference creator's characters.

## The look in one list (check every frame against it)
1. **Eyes shine.** Every open eye is a dark oval with **one white highlight dot** in its upper corner (two on big close-ups). Tiny dot eyes are only for the "scared" face, never the default.
2. **Props are rich.** Anything royal or valuable has **gems with a white glint, gold trim, and a pattern** (fleur-de-lis, diamonds, stripes, dots). A crown has jewels and a shine; a goblet has a gem and a highlight streak; a throne has a patterned cushion and gold edging; rooms have candles with live flames.
3. **Costumes have detail.** Robes carry a pattern and a trim band at hem and cuffs; kings get an **ermine collar** (white fur with black tail flecks); doctors get ruffs, aprons, feathered caps; hair has clumps and a lighter top band; beards come in several shapes.
4. **One detailed set per place, never reused as a blank wall.** Throne room, hall, kitchen, dungeon, library, apothecary, market, field, night, chapel and tent are all built in (`SETS`). When the story moves place, the set changes. Inside one place, change the angle or the foreground instead of showing the same frame again.
5. **Crisp vector outlines.** One dark plum-brown ink (`#2B1D22`), **about 7 px outer, 4.5 px inner at 1080 wide**, round joins, never pure black, never fuzzy. Shading is **hard cel shading**: a darker crescent on the lower right of every shape, one bright highlight on the upper left, no airbrushed mush on characters.
6. **Something changes inside every shot.** People walk in, things fall, scrolls unroll, a stone grows, a stamp slams, the camera punches. Never a still frame longer than about 1.5 s.
7. **It reads with the sound off.** Each beat is a clear picture: who acts, on what, with which result. Pointing hands, big held props, an exclaim mark, an x-ray, a skull label. If a viewer muted it, they still follow the story.

## Format rules
- 60 to 75 s, 1080 x 1920, 30 fps. Narration from the first frame to the last; no silent intro, no outro, no recap.
- **Voice:** young, casual, dry, second person all the way through. **195 to 210 words a minute.** Longest pause **0.4 s or less**.
- **Script shape (the ladder of fixes):** a weird claim as the hook (0 to 5 s), the stakes (to about 18 s), a question ("So what can you do?"), first fix, the fix breaks ("but what if..."), size of the problem, second fix, third and strangest fix as the close, one word sign-off. Every fix breaks except the last.
- **New shot about every 3 s** (20 to 24 shots in 70 s). **Inside every shot something changes every 1 to 1.5 s** (a move, fall, grow, pose or face swap, a prop popping in, a camera punch, a colour flood).
- **Hard cuts are the default.** At most **3 special transitions** in the whole Short (a whip spin, doors closing, something dropping in from the top).
- **Colour floods:** a character struck by poison or dread is flooded with one hue (purple for poison, cold blue-grey for dread) while the outlines stay dark.
- **Small recurring cast** (3 to 5 characters) reused all the way through. Never introduce a new face you do not need.
- **The subject of the sentence is always on screen.** If the line is about the cook, the cook is in the shot.
- **Running gag:** one visual joke that comes back three times.
- Every historical claim is checked and its source kept in the brief.

## Characters
- **Head:** big white circle, slightly taller than wide, about a third of the figure height, near-white `#FBF8F5` with a hard lavender-grey shade crescent and a soft blush. No nose, no ears, no neck.
- **Eyes:** dark ovals set wide and low with a white shine dot. Expressions come from lids (smug, deadpan, angry), and from swaps: `wide` (shock), `closed` arcs (happy), `spiral` (dizzy), `x` (dead), `star` (dazzled), `coin` (greedy), `tears` (crying), `dot` (scared only). Eyes blink on their own.
- **Brows, mouths, beards:** short thick brows (bushy option), mouths from a thin smirk to a big open scream with tongue, beards `thin full goatee stache`.
- **Hands are not just mittens:** `mit`, `open` (spread fingers), `point`, `fist`, `grip`. Use pointing and open hands to make the staging read.
- **Poses** (`POSES`): idle hips point pointUp wave shrug cheer present offer clutch gut hold think panic facepalm. **Change pose on the beat** (keys snap like cut-out animation) and add a lean or a hop when someone moves. No character stands in idle for a whole shot.
- **Cast colour coding:** every recurring character gets one strong colour, one hat (crown, tall hat, cap with feather, toque, turban, helmet, bonnet, wreath) and one pattern, so a viewer knows them at a glance.

## Sets and staging
- Pick a set per place with `bg: {type: "<set>"}`. Every set is painted once into a cached layer (patterned walls, gold or wood trim, pillars, windows, shelves, floors) with a light 1.6 px blur so the characters stay the sharpest thing on screen.
- **Camera angle per shot** (`cam.angle`): `eye` (horizon mid-frame), `high` (looking down, floor fills the frame, figures squash a little) and `low` (looking up, ceiling and pillars loom, figures stretch a little). Mix all three; never run a whole Short at eye level.
- **Foreground layer** (`fg`): a table edge, bushes, a counter or a candle in front of the action, drawn bigger and blurred at depth 1.3, so pushes get parallax and the frame has depth.
- **Front props** (`front: true`): a prop drawn in front of the characters (a hand reaching in, a stamp, a vial held to camera). Use it so hand-offs never hide behind a body.
- **Motion keys on props and characters:** `move` (walk or slide between keyframes, with an eased walk hop for characters), `fall: {t, y, spin, bounce}` (drops from its spot to `y` with gravity, a spin and a bounce), `grow: [t0, t1]` (grows from nothing to full size between those times; a scroll unrolls, a vial fills, a banner drops), `spin`, `float`, `shake`. Use them so the shot moves even while the voice explains.
- **Framing:** keep heads fully in frame and characters at least half in frame unless they are walking in or out. Keep props off the top half of a face. Leave the caption band (around y 1340 to 1500) free of faces and small key props.

## Captions
- One line, sometimes two, centred, **centre near y 1340 to 1420 of 1920**, width cap about 760 px.
- **Heavy rounded geometric sans, ALL CAPS** (pass the font file with `--font`). **White fill, dark outline, soft drop shadow.**
- Words build **one at a time in sync with the voice**: each word **pops in at about 1.4x, dips just under size and settles in about 0.15 s**. A popping word never grows over its neighbours. The screen clears at the end of a phrase (3 to 6 words a screen).
- **Red (`#E0242A`) key words used sparingly**, about three moments in a Short; one or two words can be set bigger.

## Audio rule
- **Never make a sound in code.** No tones, no noise, no oscillators, no generated or synthesized effects, in the browser or in ffmpeg.
- The mix is only: the **narration WAV** (timing and content unchanged), an optional **real music bed** and **real recorded WAV sound effects**, each listed in a manifest with where it came from. `kit/mix-audio.py` refuses any cue that is missing, not a real WAV, or not in the manifest.
- **Spike guard:** the mixer levels each short effect from `max(momentary max, true peak - 10)`, clamps any boost, and the loudest 0.5 s window must stay **under +8 dB over the speech median**.
- One SFX per visual hit (chomp, whoosh, pop, thud, door slam), placed on the frame of the hit.
- Final loudness **-16 to -14 LUFS integrated** (the mixer measures the finished file and fails outside that range).

## What you need (inputs)
- `story.json`: cast, shots, captions (schema below), optional `extend` module for story props. Or your own ES module scene exporting `draw(ctx, t, D, info)` and `duration`.
- `words.json`: word times, `[[word, start_s, end_s], ...]` or `[{word, start, end}]`. Use the script, not the transcript, for spelling.
- `narration.wav`, optional `music.wav`, and real recorded SFX WAVs with `sfx-manifest.json` and `cues.json`.
- A caption font file (OFL fonts such as Montserrat Black work).

## Run
```
cd kit && npm install && npx playwright-core install chromium        # once
node kit/render.mjs story.json --lint --words words.json             # pacing and staging lint, no browser
node kit/render.mjs story.json frames/ --words words.json --font Caption.ttf --check [--all] [--tabs 4] [--res 540]
python3 kit/sbs.py sheet.jpg reference.mp4 frames/ --times 1 4.5 10 20.5 33.5 40
python3 kit/mix-audio.py --frames frames/ --voice narration.wav --cues cues.json --manifest sfx-manifest.json \
        [--music bed.wav --music-db -20] --lufs -15 --out final.mp4
```
- `render.mjs` serves the kit, the scene, the words and the font read-only to headless Chromium and writes `f_<frame:05d>.png`. Every frame is a pure function of its time, so chunks (`--frames 0-299`) and tabs (`--tabs N`) run in parallel and re-renders match exactly.
- **Render box:** `--cdp http://127.0.0.1:<port> --port <p>` attaches to a headless Chrome that is already running (for example on another machine through `ssh -L <cdp>:127.0.0.1:<cdp> -R <p>:127.0.0.1:<p>`) instead of launching one. It only disconnects at the end; stop that Chrome and the tunnel yourself.
- **`--lint`** checks pace, longest pause, mean shot length, a change every 1.5 s inside every shot (moves, falls, grows, keys, pops, camera hits all count), the longest still stretch, at most 3 special transitions, a small cast, sparing red words, picture over the whole narration, set variety (no single set in more than 60 % of shots) and, from 8 shots up, use of high and low angles and foreground layers. It exits 1 on any DIFF.
- **`--check` (kit self-check)** renders every 0.5 s (or every frame with `--all`), logs where each head, body, prop, foreground item and caption word landed, and fails on: a head under 80 % in frame or a body under half in frame (unless it is walking in or out, or marked `offOk`), a prop drifting over the top of a head, a foreground item covering a face, an empty frame while the voice plays, a caption over a face or over a small key prop, and caption words overlapping. Fix every DIFF before you mix.
- `mix-audio.py` encodes H.264 High, yuv420p, 30 fps, AAC 192k, two-pass loudness normalisation with the spike guard, then measures the result. `--dry-run` validates every input and prints the commands.
- `sbs.py` puts reference frames over yours at the same timestamps, labelled.
- Example: `kit/example/story.json` + `kit/example/words.json` is an 11 s original-cast sample.

## draw-helpers.js
All drawing is in 1080 x 1920 units; the renderer scales for previews.
- **Ink and shading:** `cel(ctx, path, base, {shade, off, hi, lw, inside})` is the core: fill with the shade colour, clip, refill the base shifted by `off`, which leaves a hard shade crescent, then an optional highlight and the outline. Also `ink`, `inkUnion`, `stroke`, `fillLine`, `specular`, `glow`, `lineFor(r)`.
- **Detail:** `gem(x, y, r, color)` (faceted stone with glint), `sparkle`, `fleur`, `pattern(kind: fleur|diamond|dots|stripes|stars|check)`, trims and ermine on `body` and `cape`.
- **Characters:** `character(ctx, spec, t)` composes `body` (pattern, trim, hem, belt, collar ermine|ruff|plain, apron), `cape`, `arm` + `hand`, head, `hairBack`/`hairFront` (bob tufts messy curls bun long), `beard`, `face` (`eyes` with shine dots and blinks, `brows`, `mouth`) and `hat`. Presets: `FACES` and `POSES`.
- **Props:** goblet bowl bottle drumstick dish cup vial skull coin coinBag chest gem crown throne chair cushion candle banner torch scroll book quill sword barrel reach sparkle rays stamp check dust bolt question exclaim glowSpot motion cloud bars table sign bush vase podium. Add your own with `registerProp(name, fn, box)` (the box feeds the self-check).
- **Sets:** `SETS` (throne hall kitchen dungeon library apothecary market field night chapel tent) via `set(ctx, name, {angle, ...})`, plus `raysBg`, `darkBg`, `blackStage`, `creamSwirl`, `navyLightning`, `speedBeams`, `vignette`.
- **Floods:** `character({flood: 'poison'})`, `floodScreen(ctx, 'dread', 0.4)`, `FLOODS`.
- **Camera and transitions:** `camera` (push, drift, depth, punch, shake, tilt, angle), `spinBlur`, `doorsWipe`.
- **Captions:** `parseWords`, `captionPages`, `drawCaptions` (pop-in that never overlaps neighbours, red and big words).
- **Self-check log:** `mark(ctx, kind, box)` records screen boxes; `prop` and `character` call it for you.
- **Determinism:** `rng(seed)`, easing, `seg`. Never use `Math.random` or the clock in a scene.

## story.json
- `fps` (30), `duration` (s), `extend` (optional module path, relative to the story, exporting `register(D)`), `captions`: `{red: [words], big: [words], y, size, maxW}`.
- `cast`: id -> `{ s, seed, body: {fill, shade, pattern, patternColor, trim, hem, belt, collar, apron, w}, cape, hair: {style, color}, beard, beardColor, bushy, hat: kind or {kind, color, band, feather, shine}, face }`.
- `shots`: `{ start, end, bg, cam, chars, props, fg, flood, transition }`. Times inside a shot are seconds from the shot start.
  - `bg`: `{type: <set>|rays|black|swirl|lightning|beams|color, ...options}` or a list of `{t, type, ...}` steps.
  - `cam`: `{angle: eye|high|low, push: 0.05, focus: [x, y], drift: [dx, dy], punch: [t...], shake: [t...], tilt}`.
  - `chars`: `{id, x, y (feet), s, flip, face, pose, look, flood, offOk, enter, exit, from, move: [{t, x, y, dur}], keys: [{t, face, pose, look, flood, ...}]}`. The first `move` key with `dur: 0` sets the start spot; later keys walk there with a hop.
  - `props` (behind the characters unless `front: true`) and `fg` (in front, blurred): `{type, x, y, s, t0, t1, pop, front, move, fall, grow: [t0, t1], spin, float, shake, hold: {type, ...}, ...}`. `t0` pops the prop in.
  - `flood`: `{t, color: poison|dread|sick|fire|ice|#hex, amt}` or a list of steps.
  - `transition`: `{type: spin|doors, dur}` at the end of the shot. Leave it out for a hard cut.

## Checks before you call it done
- `--lint` passes with no DIFF (a supplied voice that is off pace is reported, not hidden).
- `--check` passes with no DIFF.
- Render key frames and put them beside the reference with `sbs.py`; go row by row: eyes (shine dots), props (gems, trim, pattern), outlines (crisp, dark, even), set detail (a real place, not a blank wall), staging (reads with the sound off). Mark each PASS or DIFF and name every DIFF in plain words.
- Watch the full render at speed with the sound off, then with sound: something new every 1 to 1.5 s, the subject of each sentence in shot, 3 or fewer special transitions, every SFX on its hit, no spike over +8 dB, loudness between -16 and -14 LUFS.
- Untested is pending: do not call a Short finished until it has been watched and heard end to end.
