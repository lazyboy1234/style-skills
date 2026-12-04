---
name: short-2d-in-3d
description: Make a 30 to 45 s vertical "2D in 3D" true-story Short - flat 2D puppet characters acting inside real 3D sets - rendered with three.js in headless Chrome from one story.json.
---

# 2D in 3D Short

Flat, image-drawn 2D characters (deformed like puppets, never swapped stills) stand in real-size 3D rooms built from free PBR models and textures. The camera never stops: pushes, pulls, orbits and cranes through the set, shallow depth of field, warm practical lights. One narrator tells a true "nobody listened" story with burned-in captions.

**No Blender anywhere.** Scenes, rigs and rendering are three.js in a headless Chromium (playwright-core). Nothing opens a window; a 100-frame 1080x1920 beat renders in under a minute on an Apple M4 Pro.

## Format rules
- Hook by 5 s: a strange object plus a warning, no question.
- Body: a true thing told as a "nobody listened" story. Check every fact and keep the sources.
- The turn (how it works) at about 73% of the runtime.
- End on the last fact and cut. No call to action.
- 210 to 225 words a minute; about 130 words for 38 s.
- 4 to 10 sets, reuse at least 2. The camera never stops; aim for 30 to 40 view changes a minute (orbits, whips, inserts count, not only hard cuts).
- Framing: auto-fit so every character and the look point stay in frame; one blurred foreground object per shot about 0.75 m from the lens, low in frame; diagonal depth lines and over-the-shoulder shots instead of frontal rows; nobody and no sign touches a frame edge.

## What you need (inputs)
- `story.json`: cast, sets (wall/floor colours and texture ids, props), lines (spoken text, caption text, shots). Schema below.
- `run/timeline.json`: `fps`, `frames`, `shots` (one per story shot, in order: `line`, `start`, `end` in frames), `env` (voice loudness per frame, 0 to 1, opens the mouth), and `wt` (`[word, start_s, end_s]` list, picks the mouth shape; without it the caption chunks `caps` are used). Make it from your voice-over with any word aligner (faster-whisper works).
- `run/cards/<id>.png`: transparent PNG cards (signs, crowd, small props).
- `run/rig/<castid>/{head,body,arm,hat}.png` + `rig.json`: puppet parts per character (blank-face head, armless body, one straight arm, optional hat) drawn by any image model on a flat key colour and cut out. rig.json holds sizes, the face box and the mouth row.
- Models and textures: Poly Haven glTF models (`assets/models/<id>/*.gltf`) and texture maps (`assets/tex/<id>/{diff,rough,nor}.jpg`), read in place.

## Run
```
cd kit-three && npm install && npx playwright-core install chromium     # once
python3 kit-three/bake.py story.json run F0 F1 bake.json [--patch patch.json] [--assets DIR]
node kit-three/render.mjs bake.json frames/ [--res 1080] [--samples 16] [--frames A-B|A,B] [--k name=value] [--prefix f_]
```
- `bake.py` (Python 3, standard library only) does all the scene logic: sets and props (`sets.py`), auto-framing, camera moves, key and rim lights per shot, foreground pieces, contact shadows, visibility per frame, and the 2D rig poses and skin matrices per frame (`rig.py`; `mat.py` has the matrix maths). It writes one JSON.
- `render.mjs` serves the bake plus the run and asset folders read-only to headless Chromium and writes `<prefix><frame:05d>.png`. The page (`site/player.js`) builds the meshes, loads models and textures, skins the rigs and draws. On macOS it uses the Metal GPU through ANGLE; set `KIT_ANGLE` to pick another backend.
- Bake and render in chunks of about 300 frames for a full Short, then add captions, sound and grade with ffmpeg (an ASS caption file burned with the `ass` filter).
- `sbs.py out.jpg reference.mp4 frames/ F1 F2 F3`: reference frames over yours, labelled. Use it before every full render.
- `swap.py cut.mp4 out.mp4 --seg A:B:frames/ ... --ass caps.ass --fonts DIR`: replace frame ranges of a finished cut with new renders, burn the same captions onto them at their real time and copy the audio untouched (`--frames-only DIR` writes captioned PNGs instead).

## Renderer
- World is Z-up, metres. Camera vertical field of view = 2*atan(12/lens) (24 mm sensor). The auto-fit uses tan half-angle 18/lens*fill, so keep `fill` at 0.6 to 0.65 when nothing may touch an edge (higher values let fitted points run past the frame).
- Lights: point W/(4*pi)*0.32 candela, spot W/(4*pi), area W/(pi*size^2) (RectAreaLight), sun 1:1, sky ambient pi*sky*strength*0.3, emission 1:1. Exposure 2^`art.exposure`, then a plain sRGB curve with no tone mapping (tone mapping greys flat characters).
- Each frame: N accumulated samples with sub-pixel jitter and jittered light positions (soft shadows), a depth-of-field gather pass (f/1.4 from lens, focus distance and sensor), planar floor reflections blurred by roughness, alpha-hashed cards with cut-out shadows.
- Knobs: `--k KP=0.32 --k KSP=1 --k KAMB=0.3 --k refl=1 --k reflBlur=2 --k fstop=1.4 --k dof=1 --k shadows=1`.
- Not built: global illumination bounce, bevels and normal maps, volume haze.

## Reframing without touching the story
`--patch patch.json` merges `{"<shot index>": {key: value}}` over a shot; a null value removes a key.
- `frame`: `[[x, y, z, half_width], ...]` extra points the auto-framer must keep in shot (a sign's corners).
- `frame_low`: lowest framed point as a share of each character's height (0.3 knees up; on big-headed cards 0.5 is the chin, not the waist); a number or `{"castid": share, "*": share}`.
- `"az": null` with `from`, `to` and `look` for a hand-placed camera path.

## story.json
- `art`: `exposure`, `sky` rgb, `sky_strength`, `char_emit`, `blob` (contact shadow strength).
- `cast`: id -> look notes (used when drawing the rig parts).
- `asset_dir` (relative to story.json) and `assets: {models: [ids], textures: [ids]}`. Models are real metres; measure before placing on shelves.
- `sets`: id -> `wall floor trim light fill` rgb, `wall_tex floor_tex` texture ids, optional tints, `sun: [r,g,b, strength, az, el]`, `sky_grad` for outdoor sets, and `props`: `[kind, x, y, z, ...]` (door, window, lamp, bed, table and more in `sets.py`), `["asset", id, x, y, z, rotZ, scale]` for any model, `["card", id, x, y, z, height]` for a billboard card. Rooms are 9 x 10 m, back wall at y -3.5, camera side +y. Add a hero object as a new `k_<kind>` function in `sets.py`.
- `lines`: `id`, `say`, `show`, optional `turn`, `shots`: `{set, chars: [[castid, x, y, state]], look: [x,y,z] or object name, az (deg, 0 = from +y), el, move (push, pull, orbit, orbit50, pushorbit, pullorbit, rise, dolly, slide, crane, top; add "-" to reverse), lens (18 to 45), fill, min_dist, key (W), fg, props, show}`.
- States: idle talk laugh sad angry happy scrub kneel bed bedhappy point shrug startle. Each is an animated puppet action (`rig.py` ACTIONS); the pose is a pure function of the frame and a per-character seed, so chunks and partial re-renders agree.

## Checks before you call it done
- Put your frames beside the reference with `sbs.py` and go element by element: set, props, lighting warmth, character size and position, camera move, captions. Mark each PASS or DIFF and name every DIFF in plain words.
- Big-headed cards (head = top half of the card) cannot be shot truly waist-up in 9:16 with captions in the lower third: the chin sits at half height, so a waist-up crop puts the caption across the face, and a crop with the chin above the caption shows the legs. Fix it the way v2b beat 5 did: hand-placed camera about 2.5 m up looking down, lead's chin just above the caption line, head about 60% of the frame width, a solid prop just in front of him (a closed crate or counter as tall as his waist from the camera's view) to hide the legs, and the rest of the cast farther back so their heads sit in a row above his hair. Sparse plants do not hide legs; open tables do not either; an open planter shows its empty inside from above. Turn a crate so its latch faces away.
- Check the first and last frame of every moving shot for edge contact (the start of an orbit is usually the tightest).
