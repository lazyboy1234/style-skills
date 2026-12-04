# EDL schema for render_edl.py

One JSON file. Times are seconds on the edit timeline (0 = first frame) unless noted.
Shots play end to end; a cut is where one shot ends. Build it with a small Python
script (see assets/example_make_edl.py) so beat times come from beats.json and SFX
names resolve from the library index, never typed by hand.

```json
{
  "out": "/abs/path/edit.mp4",
  "size": [1080, 1920],          // 9:16 TikTok; [1920,1080] for YouTube
  "fps": 60,
  "lufs": -14,
  "crf": 17,
  "sfx_root": "./sfx-library",
  "sfx_over_db": 6,              // default hit level over the song (loudest 150 ms vs song RMS)
  "sfx_ref": "local",            // "local": level each hit against the song in the same 150 ms (use this); default: song RMS
  "camera": "work/motion.json",  // per-frame camera curves from motion.py (references/motion.md); omit for none
  "camera_gain": 1.0,            // scales the whole camera (1.0..1.4)
  "motion_blur": true,           // shutter blur from camera + fx speed (default true when camera is set)
  "shutter": 0.5,                // open fraction of a frame (0.5 = 180 degrees)
  "mb_samples": 6,               // max blur samples (6 full size, 4 preview)
  "cover_cap": 1.18,             // max extra zoom used to keep the frame edge from showing under camera moves
  "music": {
    "file": "/abs/song.wav", "start": 29.52,   // song time at edit 0 (put the drop here)
    "gain_db": 0, "duck_db": 7, "fade_in": 0, "fade_out": 0.8,
    "dropouts": [[11.37, 11.89]]               // music silent (20 ms fades), e.g. 1 beat before the payoff
  },
  "voice": [ {"t": 3.66, "file": "voice/voice_20_...wav", "over_db": 7, "duck_db": 7} ],
  "shots": [
    {"clip": "/abs/clip.mp4", "in": 0.15, "dur": 0.464,
     "speed": 0.65,                      // constant speed, or
     "ramp": [[0, 1.4], [0.4, 1.0], [1, 0.7]],   // [fraction of shot, speed] keyframes
     "focus": 0.45, "focus_y": 0.5,      // crop centre for 16:9 -> 9:16 (0 left, 1 right)
     "scale": 1.0,                       // >1 crops tighter
     "fit": false,                       // BANNED for edits (owner 2026-12-02: window look not approved); full-bleed only
     "fit_w": 0.6,                       // fit: keep this share of the source width (0.55..0.7 keeps a medium a medium)
     "fit_fill": "blur",                 // fit: "blur" (default, the shot itself blurred and dimmed) or "black" (cinema band)
     "subject": [0.45, 0.62],            // subject eye point, source fractions (after letterbox crop), from the scan track
     "place": [0.618, 0.62],             // frame point it lands on (thirds 0.333/0.667, phi 0.382/0.618); in fit, x inside the window
     "subject_to": [0.5, 0.62], "place_to": [0.667, 0.62],   // optional: eased pan to a second framing over the shot
     "push_c": [0.5, 0.5],               // centre of push / zoom / shake warp (default: place, else the frame centre)
     "push": 0.06,                       // slow zoom across the shot
     "grade": "gojo",                    // none | punch | sukuna | gojo | purple | mono
     "hflip": false, "autocrop": true}   // autocrop removes letterbox bars (default on)
  ],
  "fx": [
    {"t": 0.0, "type": "zoom", "amount": 0.08, "dur": 0.3},
    {"t": 1.82, "type": "shake", "px": 36, "dur": 0.4},
    {"t": 1.82, "type": "flash", "frames": 2, "color": [255, 70, 50]},
    {"t": 12.82, "type": "invert", "frames": 3},
    {"t": 0.46, "type": "chroma", "px": 16, "dur": 0.25},
    {"t": 8.70, "type": "blur", "px": 60, "dur": 0.12},
    {"t": 4.57, "type": "glow", "t1": 6.41, "amount": 0.7},
    {"t": 9.15, "type": "mono", "t1": 9.6},
    {"t": 18.12, "type": "impact_frame", "frames": 2},          // fxlib effects: see references/effects.md
    {"t": 14.52, "type": "spin", "dur": 0.12},                  // transitions sit ON the cut
    {"t": 17.203, "type": "grade", "grade": "mono", "t1": 17.663},  // colour filters: both edges on the beat grid (rule 49)
    {"t": 9.103, "type": "grade", "grade": [1, 1, 1, 1.05, 0.12, 0.04], "t1": 10.457, "ease_in": 0.9}  // eased only on a swell
  ],
  "hits": [
    {"t": 12.82, "over_db": 11, "duck_db": 9, "duck_hold": 0.4,
     "layers": [
       {"file": "impact/impact_04_...wav"},
       {"file": "sub-drop/sub-drop_01_...wav", "db": -1},
       {"file": "explosion-rumble/explosion-rumble_07_...wav", "db": -4, "max_len": 2.0, "offset": 0.0}
     ]}
  ],
  "text": [
    {"t": 3.66, "t1": 5.28, "words": [["DOMAIN", 3.71], ["EXPANSION", 4.38]],
     "color": [110, 170, 255], "y": 0.40, "size": 175, "font": "anton", "stroke": 10, "glow": 18},
    {"t": 21.4, "t1": 99, "caps": false, "x": 0.6, "y": 0.28, "size": 76,   // x: card centre, in the negative space
     "words": [["the", 21.4], ["king", 21.65], ["of", 21.9], ["curses", 22.15]]},
    {"t": 16.49, "t1": 99, "dim": 0.3,
     "words": [["GOJO", 16.49, [110,170,255]], ["VS", 16.72, [255,255,255]], ["SUKUNA", 16.95, [255,70,50]]]}
  ],
  "global": {"vignette": 0.3, "glow": 0.0, "grade": "punch"}
}
```

Notes
- Text defaults to a line that fills in as each word arrives. For a clean one-word replacement, set
  `"mode": "single"`. Each word appears at its own absolute edit time and stays until the next start
  or the exclusive `t1` boundary. This mode defaults to the frame center and uses no pop or exit fade.
  These v3 text cards still render, but for song captions use the v4 `kinetic` layer (captions.md):
  the old 205 px Coolvetica, no-caps, thin-stroke card is too small (owner, round 4).
- A constant watermark can use a separate single-mode card with one entry (the full handle),
  `"opacity": 0.26`, a smaller size and a position clear of platform UI. The card runs from its
  start through the chosen end. Screen placement and opacity are editable choices.
- Every SFX layer is trimmed to its first loud sample (10% of peak, minus 4 ms) so the
  transient lands on the frame. Layers are balanced by their loudest 150 ms (`db` is relative),
  then the whole hit is set `over_db` above the song's RMS.
- The music ducks `duck_db` under each hit: 12 ms attack, `duck_hold` (0.12 s) hold, 0.35 s release.
- Voice gets its own stem and ducks the music for its length.
- The master: gain to `lufs`, then a brickwall limiter (ceiling -2.5 dBFS, lowered until true peak <= -1.2).
  The manifest records the limiter's biggest squash; over 8 dB means the hits are too hot.
- Shot fx names: flash frames count from `t`; invert lasts `frames`; zoom/shake/chroma/blur decay over `dur`.
  The full list (30+ built-in and fxlib effects, params, when to use) is `references/effects.md`; an unknown type
  stops the render. Aliases: `flash_white`, `flash_red`, `flash_black`.
- A layer's `max_len` cuts long tails (impacts 0.4 to 0.8, sub-drops 0.7 to 1.2): a long tail from one hit makes
  the next hit measure too loud and pushes the limiter.
- A per-hit `duck_db` overrides the music `duck_db` (the global value must be non-zero for ducking to run).
- Fonts: anton (default), impact, poppins (Black), montserrat (Black), or a .ttf path.
- Output: OUT.mp4, OUT.manifest.json, stems in OUT_work/ (or --work): music.wav, sfx.wav, voice.wav, mix_raw.wav, mix.wav, video.mp4.

## v4 keys (render_edl.py v4)

Any of these keys (or `"version": 4`, or a shot key `grade_preset`/`crop_keys`/`push_dir`/`t`, or an fx type
from a plug-in) switches the v4 pipeline on. An EDL with none of them renders byte-identically to v3
(tested: 116 of 116 frames identical, the v4 build tests).

| key | value | what it does |
|---|---|---|
| `version` | `4` | v4 pipeline even with no other v4 key |
| `layers` | list (below) | plug-in or built-in layers composited by z |
| `mattes` | folder | matte cache `<folder>/<clip-stem>/<src_frame:06d>.png` + `index.json` (fx_matte.py writes it). Nearest cached frame within 2 frames, else none |
| `matte_edge` | `{"choke": 1, "feather": 1}` | px at 1080p applied to the warped matte before re-paste |
| `grade_preset` | `desat_cool`, `teal_storm`, `bw_hard`, `white_blowout`, `warm_fire`, `ink` | grades the picture (the plate) before layers. Per shot too. `"grade_stage": "post"` moves it after front layers and fx; `"grade_amount"` 0..1 |
| `finish` | `{"preset", "amount", "lut": "x.cube", "lut_amount", "sharpen", "bloom", "grain", "vignette"}` or a `.cube` path | last look pass over everything except flash, invert, v3 text and fxlib "over" effects. Per shot `"finish"` overrides |
| `auto_camera` | `true` (default in v4 when `camera` is absent), `false`, or `{"rate": 0.03, "settle": 0.06, "settle_dur": 0.5, "min_hold": 0.6, "ease": "in_out_cubic", "max": 0.10}` | eased push on every hold (references/camera-v4.md) |
| `frames` | `"int"` (default in v4) or `"float"` | `"float"` keeps v3 rounding of cut times |
| `words`, `accents` | json paths | loaded into `ctx["words"]`, `ctx["accents"]` (references/edl-schema.md) |
| `eyes` | folder | `ctx["eyes_dir"]`; eye layers read `<folder>/<clip-stem>.json` |

Shot keys: `t` (absolute cut time; otherwise the running sum of `dur`), `grade_preset`, `finish`,
`push_dir` (`in` | `out` | `none` | `auto`), `push_rate` (zoom per second), `crop_keys`
(`[[shot_frame, cx, cy, scale], ...]` in shot-frame fractions, linear between keys; refmatch writes them).

fx items: plug-in effect names work like fxlib names; `"stage": "plate"` runs them on the plate before layers,
default runs after front layers and the v3 pixel effects. Timed grade: `{"t", "t1", "type": "grade_preset",
"name": "bw_hard", "amount": 1, "stage": "plate"|"post"}`.

### layers

```json
{"type": "box", "t0": 0.0, "t1": 2.0, "z": "behind", "box": [0.2, 0.1, 0.66, 0.62], "color": [225, 25, 35],
 "pop": 8, "blend": "over", "opacity": 1.0, "follow_camera": true}
```

- `z`: `behind` (under the subject: after the layer, the subject is re-pasted from the plate through the matte),
  `front` (over the picture), `over` (text and kit elements, after the main fx).
- `blend`: `over` | `screen` | `add` | `multiply`; `opacity` 0..1.
- `follow_camera`: default true for behind/front (the layer is drawn in the unpushed frame and moves with the
  picture), false for over. Layers that already work in output space from `ctx["matte"]()` or
  `ctx["src_to_out"]` (eye glow, rim light) set it false.
- Built-in types: `box` (solid box, `pop` frames of out_back scale-in, `radius`, `feather`), `glow_matte`
  (deep glow of the matte edge in `color`, `gain`). Everything else comes from `scripts/fx_*.py`.

### per-frame composite order (v4)

decode -> v3 shot grade (`grade`, default `none` when a grade_preset or finish is set, else `punch`) -> fxlib
grade stage -> one warp (crop_keys, push, auto camera, zoom, shake, geometry fx, camera json; motion blur)
-> plug-in fx `stage: plate` -> grade_preset -> **plate** saved -> `behind` layers -> subject re-paste
`img*(1-a) + plate*a` (only while a behind layer is on) -> `front` layers -> v3 blur/mono/glow/chroma ->
fxlib pixel effects -> plug-in fx -> post grade_preset -> `over` layers -> finish -> invert -> flash ->
vignette -> fxlib over effects -> v3 text cards.

### plug-in contract (scripts/layers.py)

```python
EFFECTS = {"name": fn}   # fn(img uint8 HxWx3 BGR, T, e, ctx) -> uint8 BGR
LAYERS  = {"name": fn}   # fn(T, e, ctx) -> None | float32 HxWx4 premultiplied BGRA 0..1
```

ctx: `W, H, fps, k, gf, T, frame_of(t)`, `shot, si, shot_t0, src_path, src_t, src_frame`,
`src_to_out(x, y)` (source fractions after autocrop -> output px, with crop, flip and the frame's warp),
`out_to_src(x, y)`, `matte()` (float32 HxW in output space, warped with the picture, or None), `plate`
(read-only BGR), `cam_M` (2x3 warp of this frame), `prev`, `cache`, `rng(salt)`, `words`, `accents`,
`eyes_dir`, `mattes_dir`. Shared helpers: `layers.frame_of, ease, window, composite_over, blend, deep_glow,
streak, rect_layer`. A name clash between plug-ins, fxlib or built-ins stops the render naming both files;
a plug-in that fails to import (missing optional extra) is skipped with a warning.

### file formats the v4 scripts share

- **Matte cache** (`fx_matte.py` writes, `render_edl.py` and `kinetic.py` read): `<work>/mattes/<clip-stem>/<src_frame:06d>.png`
  (8-bit grey, source resolution after autocrop, frame index at the source's own fps) plus `index.json`
  `{"clip": abs path, "fps", "size": [w, h], "frames": [...], "model": "isnet-anime" | "sam2.1-small" | ...}`.
  A missing frame falls back to the nearest cached frame within 2 frames, else no matte. EDL key `"mattes": "<work>/mattes"`.
- **Eye track** (`fx_eyes.py track` writes): `<work>/eyes/<clip-stem>.json`
  `{"clip", "fps", "frames": {"<src_frame>": [[x, y, r, score], ...]}, "keys": {"<src_frame>": [[x, y, r]]}}`,
  x, y, r as source fractions (r = eye radius / source height). Manual `keys` win and are interpolated linearly.
- **Words** (`kinetic.py` reads): `[{"w": "BIG", "t": 3.40, "t1": 3.64, "role": "filler"|"main"|"hero"|"slam", "block": 2, "line": 1}]`,
  edit-timeline seconds. Roles default from the size rules in captions.md.
- **Accents** (`accents.py` writes, `cutplan.py`/`synccheck.py` read): `{"fps", "bpm", "t0", "beats", "downbeats",
  "sections": [{"t", "label"}], "accents": [{"t", "kind": "kick"|"strong"|"word"|"offbeat"|"section"|"beat"|"half", "w", "attack"}]}`.
