# Effects v4: the pixel FX library (fx_light, fx_blur, fx_look)

Three plug-ins that `render_edl.py` auto-discovers (references/edl-schema.md). Effects go in the EDL `"fx"` list, layers in
`"layers"`. All sizes are given at 1080p and scale with `k`. Every random choice is seeded from the frame index, so
re-renders match pixel for pixel. Every effect here reproduces something measured in the FicTic "Big Three" edit or
in Clinjo's Python recreation (reference rows in brackets).

Preview any one on a still before putting it in an EDL:

```bash
python3 scripts/fx_light.py frame.png out.jpg lightning --json '{"bolts":4,"dim":0.5}' --matte matte.png
python3 scripts/fx_blur.py  frame.png out.jpg zoom_whip --n 2        # frame 2 of the whip
python3 scripts/fx_look.py  frame.png out.jpg bg_plate --matte matte.png --json '{"src":"/abs/clip.mp4","src_t":96.6}'
```

## 1. The menu by accent weight (accents.json `w`)

| Accent | What to put on it | Notes |
|---|---|---|
| **5, the drop** | `flash_stutter` (frames [0,2]) + `zoom_whip` *or* `dir_whip` (in) + shake + optional `bloom_flash` just before | The biggest moment gets three things at once, never more |
| **4, kick on a hit** | `flash_stutter` 1-2 frames *or* `zoom_whip` (frames 4-6) | Alternate the two; never the same transition twice in a row |
| **3, strong / snare** | `dir_whip` across the cut (out on the old shot, in on the new), or a 1-frame `flash_stutter` with a tint | Match the whip angle to the motion in the shots |
| **2, word / offbeat** | `ink` or `bw_hard` hard switch on the word, `blur_in` on a soft entrance | Story beats: switch on the exact word frame |
| **Hero hold (1.2-2 s)** | eye_glow (fx_eyes) + `lightning` behind + `deep_glow` + teal_storm grade, `embers`/`sparks` in front | The FicTic Thor shot [10, 11] |
| **Section change** | `bloom_flash` into a jump, `theater` or `white_box` for one shot, `spin_blur` for the white outro | Once each per edit |
| **Every shot** | `finish` on the EDL finish key (unsharp 0.6, grain 0.03, optional LUT) | Keeps footage of mixed quality looking like one edit |

Rules: cuts carry the effect on the cut frame (t = cut time, side "in"). Pixel flashes last 1-3 frames. Never stack
two blur transitions on one cut. A whip into a shot must be sharp again by frame 6 (FicTic Iron Man: sharp by
about 0.1 s).

## 2. fx_light.py

| Name | Kind | Key params (defaults) | Reference |
|---|---|---|---|
| `deep_glow` | effect | `threshold` 0.80, `gain` 0.55, `radii` [4,12,32,80], `tint` | AE Deep Glow; only bright pixels glow (TOOLKIT gotcha 6: low thresholds wash the frame) |
| `flash_stutter` | effect | `frames` [0,2], `peak` 0.9, `tint` white, `tail` 0.35 | [9] FicTic 1-3 frame exposure jumps |
| `bloom_flash` | effect | `dur` 0.30, `peak` 0.92, `rise` 0.25, `blur` 0.03 | [15] white bloom into the Cap jump |
| `lightning` | layer, z behind | `bolts` 3, `from` "edge", `to` "subject", `branches` 0.45, `reseed_every` 2, `flicker` 0.35, `dim` 0.35, `spill` 0.25, `color` [120,175,255] | [11] Thor lightning; behind the matte so the subject stays in front |
| `sparks` | layer, z front | `origin` [x,y]/"bottom"/"subject", `rate` 260, `speed` 0.85 H/s, `dir` -90, `spread` 70, `gravity` 0.9, `life` [0.3,0.9] | [8, 9] orange sparks over the AMERICA plate |
| `embers` | layer | slow rise, `rate` 45, `life` [1.5,3] | warm air on hero holds |
| `dust` | layer | slow sideways motes, `alpha` 0.45 | quiet holds, B&W shots |
| `overlay` | layer | `clip` (read in place), `blend` screen/add, `key` 0.06, `speed`, `loop` | [9, 11] stock lightning or fire packs shot on black |

`lightning` `from`/`to` accept `[x,y]` frame fractions, lists of points (one per bolt), `"edge"`, `"top"`,
`"center"` or `"subject"` (a random point inside the matte box, so the bolt vanishes behind the body).
`dim` darkens the plate so the bolts read on bright skies; `spill` lights the plate blue around them.

## 3. fx_blur.py

| Name | Key params | Reference |
|---|---|---|
| `zoom_whip` | `side` in/out, `frames` 6, `amount` 0.28, `center` [0.5,0.45] or "subject", `overshoot` 1.08, `steps` 14, `power` 3 | [16] Iron Man radial whip-in; Clinjo's `zoom_blur(steps=12)` |
| `dir_whip` | `side` in/out, `frames` 6, `angle` 0, `px` 0.06 of W, `slide` 0.5 | [5] whip-pan smear into the Cap shot |
| `flow_mblur` | `t`..`t1`, `shutter` 0.5, `samples` 8, `max_px` 0.08 W | [5] RSMB look on fast moves (Farneback flow; skips cut frames) |
| `blur_in` | `dur` 0.35, `max` 0.02 H, `bokeh` true | [18] defocus-to-sharp entrance |
| `spin_blur` | `dur` 1.0, `deg` 14, `zoom` 0.06, `white` 0.55 | [19] white radial outro under "MADE BY" |

A full whip across a cut is two items with the same `t`: `{"type":"dir_whip","t":C,"side":"out"}` and
`{"type":"dir_whip","t":C,"side":"in"}`. The strength curve is (1-u)^power, so the first frame is the most smeared
and frame `frames` is sharp.

## 4. fx_look.py

| Name | Key params | Reference |
|---|---|---|
| `ink` | `t`..`t1`, `thresh` 0.27, `slope` 24 (16 = Clinjo soft), `soften` 0.6, `keep_glow` 0.6 | [12] Thor ink: grey, blur 0.6*W/360, sigmoid threshold; brightest points keep a glow |
| `bw_hard` | `sat` 0.08, `contrast` 1.35, `crush` 0.05 | [B 5.25-6.2] Bucky B&W at 8-12% saturation |
| `white_box` | `mode` bars/inset, `scale` 0.78, `bg` 245, `shadow` 0.012 H, `desat` 0.45 | [14] Thanos box, Clinjo's `boxed` |
| `theater` | `slide` 0.35 s, `drop` 0.16 H, `screen` 0.82, `rows` 2, `blur` 0.12 | [17] cinema screen with audience silhouettes |
| `bg_plate` | layer z behind: `src`+`src_t` or `image` or `freeze`, `wash` 0.6, `lift` 62, `desat` 0.85, `zoom` 0.04/s, `blur` 0.16, `blur_center`, `strip` 0.05 | [8] the AMERICA plate, Clinjo's `america_plate` |
| `finish` | `sharpen` 0.6, `radius` 1.2, `paint` 0, `grain` 0.03, `lut` (.cube), `lut_mix`, `vignette` | last pass on every frame |

`bg_plate` and `lightning` need the subject matte (fx_matte cache, references/edl-schema.md). Without one the layer still draws,
but nothing is re-pasted on top, so the subject is covered: always build the matte first.

## 5. Recipes (copy into an EDL)

Hero lightning hold (FicTic Thor):
```json
"layers": [{"type":"lightning","t0":12.0,"t1":14.0,"z":"behind","bolts":4,"to":"subject","dim":0.5,"spill":0.3},
           {"type":"embers","t0":12.0,"t1":14.0,"z":"front"}],
"fx": [{"t":12.0,"type":"flash_stutter","frames":[0,2]}, {"t":12.0,"type":"deep_glow","t1":14.0,"threshold":0.78}]
```

AMERICA plate (character cut out over a washed, zoom-blurred plate with sparks):
```json
"layers": [{"type":"bg_plate","t0":9.07,"t1":10.12,"z":"behind","src":"/abs/clip.mp4","src_t":96.6},
           {"type":"sparks","t0":9.07,"t1":10.12,"z":"front","origin":[0.2,1.02],"dir":-60,"spread":50}]
```

Drop whip-in:
```json
"fx": [{"t":20.17,"type":"zoom_whip","frames":6,"amount":0.3,"center":"subject"},
       {"t":20.17,"type":"flash_stutter","frames":[0]}]
```

Ink switch into a white bloom:
```json
"fx": [{"t":12.0,"type":"ink","t1":12.68}, {"t":12.68,"type":"bloom_flash","dur":0.35}]
```

## 6. Speed (Mac mini M-series, 1920x1080, one core path)

Measured in the M5 done test (the v4 build tests). Big blurs run at quarter size, zoom
averages at half size while the blur hides detail, so most effects cost 20-120 ms a frame at 1080p. `flow_mblur`
is the slowest (Farneback at quarter size plus 8 remaps). Render previews at half size (`k` 0.5) while iterating.
