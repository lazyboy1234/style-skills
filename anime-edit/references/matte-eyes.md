# Subject mattes and eye effects (M4)

Level 2 of the skill. One cutout per hero shot unlocks: text behind the subject, lightning
behind the body, background plate replacement, a rim light, and glowing eyes that stay
under the hair. Matte and track only the shots that carry one of these effects; cache
once, reuse across every render.

## 1. Cut the subject out: `scripts/fx_matte.py`

```bash
uv run --with rembg --with onnxruntime --with opencv-python-headless --with pillow \
    scripts/fx_matte.py SRC.mp4 --in 75.0 --dur 2.0 -o work/mattes
```

Pipeline per frame: isnet-anime (rembg library, the CLI is broken on some installs) at
1024 px max side -> upsample -> **guided filter on the full-res frame** (snaps the edge to
the line art; this is what keeps thin hair spikes) -> cut-aware temporal median of 3
(never blends across a source cut) -> tighten `clip((a - 0.15) / 0.7)` -> 1.5 px feather.

| option | default | when to change |
|---|---|---|
| `--model` | `isnet-anime` | `birefnet-general-lite` for live action or soft hair (7 GB at 1080p: a CUDA box, or keep `--max-side 1024`) |
| `--every N` | 1 | 2 to 3 halves or thirds the inference time; the gaps are DIS-flow warped from the nearest inferred frame in the same shot. Use 1 on fast action. |
| `--refine` | `guided` | `off` only to debug |
| `--temporal` | 3 | 1 on very fast motion if limbs lag; 5 on long holds that flicker |
| `--tighten` | `0.15,0.7` | raise lo (0.25) when the background bleeds in; lower it when spikes break |
| `--sam2 box` | off | long or crowded shots where isnet flickers or grabs a second character. SAM 2.1 hiera-small is prompted with a **box** from the first isnet mask (a face click tracks only the face). SAM gives the stable silhouette, isnet the soft edge inside a band around it. Needs Python 3.11 + `sam-2` from git; best on a CUDA box (references/heavy-paths.md) or MPS. |
| `--crop` | `auto` | letterboxed sources: cropdetect over the window; `none` or `W:H:X:Y` to force |

Output (references/edl-schema.md): `work/mattes/<clip-stem>/<src_frame:06d>.png` + `index.json`
(`clip, fps, size, crop, frames, model, params, stats`) + `sheet.jpg` (8 frames over a
checkerboard). `stats` records neighbour 1-IoU (flicker; under 0.05 mean is steady) and
the source cuts found in the window. Running another window of the same clip merges into
the same folder.

**Look at `sheet.jpg` before using a matte.** Things to check: hair spikes intact, no
holes in the face, no background chunks, no second character. Smear frames (motion-blur
arms, speed lines) come out half transparent; that is usually right for a fan edit.

Cost (measured): 120 frames 1080p, isnet-anime, Linux CPU: 190 s (1.6 s/frame), peak
5.2 GB with the uv env; `--every 3`: 33 s.

### Layers and effects that read the matte

- `subject_rim` (layer, `z: front`): glowing outline from the matte edge. `color`
  `[190,230,255]`, `width` 6 px at 1080, `inner` 1.0, `outer` 0.7, `bloom` 0.8, `flicker`.
  Additive. Use on the drop with lightning behind (Thor look) or as a power-up accent.
- `bg_dim` (effect): darkens, blurs and desaturates everything outside the subject:
  `amount` 0.45, `blur` 6, `desat` 0.5. The cheap version of a background plate.
- Everything in M1/M5 that says "behind" (text behind subject, `lightning`, `bg_plate`)
  reads the same cache through `ctx["matte"]()`.

## 2. Track the eyes: `scripts/fx_eyes.py track`

```bash
uv run --with dghs-imgutils --with onnxruntime --with opencv-python-headless --with pillow \
    scripts/fx_eyes.py track SRC.mp4 --in 96.5 --dur 2.0 -o work/eyes/<stem>.json
scripts/fx_eyes.py preview SRC.mp4 --eyes work/eyes/<stem>.json -o work/eyes/<stem>.jpg   # look at it
```

- Detector: deepghs imgutils `detect_eyes`, gated by `detect_faces` (eyes must sit
  inside a face box +20%). Every 6th frame, plus the last frame of each source shot.
  `--detector mediapipe` for live action (FaceMesh iris landmarks).
- Between detections: Lucas-Kanade flow on corner features in a 3r box around each eye,
  forward-backward checked. Each detection corrects drift, spread linearly over the gap,
  so there is no snap every 6 frames.
- A detection more than 4% of H from the track is rejected (`--jump`).
- An eye first found later in a shot is back-filled to the shot start.
- Tracks never cross a source cut; each shot is detected again.
- Frames more than 0.5 s from any detection are dropped (no glowing empty space).
- Manual keys win: `--keys "5790:0.61,0.27,0.012|0.70,0.26,0.012;5850:..."`
  (`frame:x,y,r|x,y,r;...`, fractions; r = eye radius / H), linearly interpolated.
  Use them for side profiles, closed eyes, whiteouts, or a missed eye.

Output (references/edl-schema.md): `{"clip","fps","frames":{"<src_frame>":[[x,y,r,score],...]},"keys":{}}`.
Cost: 120 frames, 31 detections: 9 to 29 s on the Mac, peak 1.4 GB.

## 3. The looks

EDL `layers` entries (render_edl.py auto-discovers them):

```json
{"type": "eye_glow", "eyes": "work/eyes/qlMdC9k3180.json", "preset": "thor", "t0": 3.2, "t1": 5.0, "z": "front"}
{"type": "eye_recolor", "eyes": "work/eyes/x.json", "color": [60, 255, 170], "t0": 8.0, "t1": 9.5}
```

| preset | colour | reads like | core | bloom | streak (share of W) |
|---|---|---|---|---|---|
| `thor` | white, a touch of blue | FicTic Thor, Clinjo 124.3 s | 1.0 | 1.1 | 0.10 |
| `gojo` | cyan | Six Eyes awakening | 0.95 | 1.2 | 0.14 |
| `tony` | green | FicTic Tony (use `eye_recolor` instead for the iris look) | 0.7 | 0.7 | 0.05 |
| `crimson` | red | villain / Sukuna | 0.9 | 1.2 | 0.12 |

How `eye_glow` is built: an iris-sized soft ellipse plus a white-hot pupil, a four-radius
deep bloom tinted by `color`, a thin anamorphic streak from the hot core only, and the
plate pulled down about 20% around the eyes (`dark`) so the glow reads without washing
the blacks (TOOLKIT gotcha 7). `ignite` (default on) ramps in over 2 frames with a 1.9x
overshoot that decays in about 90 ms: put `t0` on the accent frame. `flicker` 0.1 to 0.15
gives a living light. Over-sized cores turn eyes into blobs: keep `core` at or under 1.0.

`eye_recolor`: hue set inside the iris ellipse (`iris` 0.85 x r), saturation x1.6, value
x1.35, a small bloom and a faint cheek streak (`cheek` 0.25). Needs `ctx["plate"]`.

Pair with: a cool desaturated grade (`teal_storm` or `desat_cool`) on the same shot,
`lightning` behind the subject (M5), and `subject_rim` on the drop.

## 4. Test harness without render_edl

`fx_eyes.py render SRC --in T --dur D --eyes E.json [--mattes work/mattes --rim]
--preset thor --look cool -o out.mp4 --sheet sheet.jpg` runs the same composite order
(plate -> behind -> subject re-paste -> front -> over) on raw source frames with an
identity camera. `--layers '<json list>'` renders any mix of M4 layers.

## 5. Known limits

- imgutils misses eyes in washed-out, whiteout or very stylised frames; add `--keys`.
- isnet-anime treats big motion smears as half subject.
- Remote runs: a runner that ships only the files a command names needs
  `--matte-lib scripts/fx_matte.py` to `fx_eyes.py` there.
- Licences: rembg MIT, isnet-anime (SkyTNT) Apache-2.0, SAM 2.1 Apache-2.0, imgutils
  MIT (code; check model cards), MediaPipe Apache-2.0. Do not vendor MatAnyone,
  CoTracker or RobustVideoMatting (non-commercial or GPL).
