# grade-motion card

Camera moves and grades on real footage, built as a native EffectCraft project: eased rotation around any pivot, slides, punch-ins that never show a black corner, contrast, midtones, curves, palette, and separate sky and ground grades. Tested 2026-12-02 on the Gojo vs Toji ready clips (1280x720, 30 fps).

Roles: EffectCraft (`effectcraft-cli` 0.25.1, reads MP4 directly) builds, grades and renders the project. FFmpeg decodes exact frames for the proof and muxes the song. Python with OpenCV measures rotation, zoom and color on the encoded file against the same source frame.

## Commands

```sh
uv run gm.py all SPEC.json -o OUT       # build + render + corner check + proof (example: 59 s for 4.4 s of video)
uv run gm.py build SPEC.json -o OUT     # OUT/project.ecproj only; prints how much zoom the cover adds per shot
uv run gm.py render OUT                 # OUT/video.mp4, song muxed when the spec names one
uv run gm.py check OUT [--fast]         # alpha render; fails on any uncovered pixel
uv run gm.py proof OUT                  # OUT/proof.jpg + OUT/measure.json: same source frame vs export
uv run gm.py ab SPEC.json -o OUT --name NAME --set 'shots.*.sky=null'   # B render: OUT/ab/NAME/ab.jpg + ab.json
```

`--set` takes `path=value` with a JSON value, `*` for every item and `null` to drop a block: `shots.0.grade.contrast=40`, `'shots.*.move.*.rot=0'`, `shots.2.grade_keys=[]`.

## Spec

```json
{"size": [1280, 720], "fps": 30, "audio": {"file": "../../shared/windburn-21s.wav", "start": 0},
 "shots": [
  {"name": "stand", "clip": "../../shared/ready-clips/07_dust_clears.mp4", "in_frame": 148, "frames": 49,
   "pivot": [0.525, 0.40],
   "move": [{"t": 0, "rot": 0, "zoom": 100}, {"t": 0.8667, "rot": -1, "zoom": 105, "ease_out": 0},
            {"t": 1.0, "rot": -5, "zoom": 122, "slide": [-32, 0], "ease_in": 85}],
   "grade": {"contrast": 15, "saturation": 110, "temperature": 5},
   "sky": {"hue": "auto", "temperature": -5, "saturation": 105, "color": [0.42, 0.44, 0.66]},
   "grade_keys": [{"t": 0.8667, "ramp": 0.0667, "grade": {"contrast": 35, "saturation": 70, "midtones": -6}}]}]}
```

| Field | Meaning |
|---|---|
| `clip` | path, relative to the spec |
| `in_frame` or `in` | source in point: frame number, or seconds |
| `frames` or `dur` | shot length: output frames, or seconds. Shots play back to back. |
| `pivot` | `[x, y]` from 0 to 1, the rotation and zoom centre (default the frame centre). Put it on the subject. |
| `move` | keys `{t, rot, slide, zoom, ease, ease_in, ease_out}`. `t` in seconds from the shot start, `rot` in degrees (+ is clockwise), `slide` `[x, y]` pixels from the pivot (+ is right and down), `zoom` in percent. A missing value carries over from the key before. `ease` is the influence from 0 to 100 (default 70); 0 or `"linear"` gives a hard edge on that side. |
| `cover` | `true` (default): never show a black corner |
| `steady` | `true` (default): one constant extra zoom across the shot, so your zoom keys keep their shape. `false`: the extra zoom follows the rotation frame by frame. |
| `grade` | whole-frame grade, controls below |
| `sky`, `ground` | a colour key plus a correction; `ground` is the same key inverted |
| `grade_keys` | `[{t, ramp, grade or sky or ground: {...}}]`: the new values land at `t` after a `ramp` in seconds (default 2 frames) |

Grade controls: `contrast`, `exposure`, `temperature`, `tint`, `highlights`, `shadows`, `whites`, `blacks`, `saturation` (100 neutral), `vibrance`, `palette_sat` (100 neutral), `midtones`, `curve_shadows`, `curve_highlights`, `curve`, `curve_red`, `curve_green`, `curve_blue` (points as `"0,0 0.25,0.2 1,1"`), `hue_vs_sat`, `look` (`"teal & orange"`, `"bleach bypass"`, `"cool night"`, `"warm film"`, `"faded matte"`, `"monochrome"`), `look_mix`, `faded`, `shadow_tint`, `highlight_tint`, `shadow_color`, `mid_color`, `highlight_color` (`[r, g, b]` from 0 to 1, 0.5 neutral), `vignette`. Any raw EffectCraft path with a slash also works; list them with `effectcraft-cli --project OUT/project.ecproj props "S1 stand" footage --flat`.

Sky and ground key: `hue` (`"auto"` picks the blue in the top of the frame, or degrees), `hue_range` 28, `hue_soft` 15, `sat_min` 30, `sat_max`, `sat_soft` 10, `light_min` 35, `light_max`, `light_soft` 10, `denoise`, `blur`. Correction: `temperature`, `tint`, `contrast`, `sharpen`, `saturation` (100 neutral), `color` (`[r, g, b]` wheel).

## Edit the project by hand

`OUT/project.ecproj` is the native project. Comp `Main` holds one layer per shot (`S1 flank`, `S2 reveal` ...), each with the cover expression on its scale and two switches, `No black corners` (effects #1) and `Steady zoom` (effects #2). Each shot comp has a `footage` layer with the effects `Ground`, `Sky` and `Grade`, in that order, missing ones skipped.

```sh
P=OUT/project.ecproj
effectcraft-cli --project $P props "S1 flank" footage --flat | grep contrast
effectcraft-cli --project $P --save set Main "S1 flank" effects/#2/checkbox false      # Steady zoom off
effectcraft-cli --project $P --save run comp.open '{"comp":"S1 flank"}' prop.set '{"layer":"footage","path":"effects/#2/basicCorrection/tone/contrast","value":80}'
uv run gm.py render OUT && uv run gm.py proof OUT
```

Tested: both edits saved and read back, and the contrast edit changed frame 17 by 16 levels on average. A rebuild from the spec overwrites hand edits, so keep the spec as the source when you can.

## Zoom needed to hide the corners

Rotation around the centre of a 16:9 frame needs zoom 100 x (cos θ + 1.78 sin θ): 1° 103%, 2° 106%, 3° 109%, 4° 112%, 5° 115%, 7° 121%, 10° 129%. Off-centre pivots and slides need more. The build prints what the cover added; in steady mode a big need anywhere in the shot zooms the whole shot.

## Recipes that held up (measured on the export)

- Deeper blue sky: sky `color [0.42, 0.44, 0.66]`, `saturation` 105 to 110, `temperature` no lower than -5. Lab hue 249 to 254 and 260 to 269, darks unchanged. Negative temperature alone turns a blue sky cyan (hue 242 to 235). A hue-vs-luma dip goes darker but posterises cloud edges.
- Warm dust under a cool sky (reveal shot): `ground` temperature 20, saturation 115 with the sky above; sky and ground each move about 11 ΔE.
- Drain after the hit (stand shot, grade key on the snap): contrast 35, saturation 70, midtones -6, blacks 10, `shadow_tint [0.44, 0.47, 0.58]` keeps the folds in the uniform. Contrast 60 with midtones -12 crushed 26 to 32 percent of the frame to flat black.
- Snap turn: a slow drift (ease 70), then a 4-frame turn with `ease_out: 0` on the key before and `ease_in: 85` on the landing key. Measured -1° to -4.9° in 3 frames, landing on the beat.

## Proof from the example (`toolkit/grade-motion/example`)

Same source frame against the export. Rotation set vs measured: -0.75/-0.75, +1.25/+1.24, 0/0.01, -4.89/-4.88. Alignment error 0.04 to 0.33 px. Coverage: 0 uncovered pixels in 133 frames. A/B renders on encoded pixels (`example/ab/*/ab.jpg`):

| Variant | Change in the export |
|---|---|
| sky off (ground off too on the reveal) | sky 10 to 19 ΔE; rest of the frame 1.3 to 1.8 on the swarm and stand shots |
| contrast 0 | 5 to 13 ΔE across the frame |
| rotation 0 | measured difference equals the removed angle: 0.75, 2.99, 1.23, 0.99, 4.89, 5.50 |
| grade key off | 0.0 before the key, about 6 after it (ground 7 to 8) |

## Other tested routes (same shot: 07_dust_clears frames 148 to 196)

`example/routes.jpg` shows the source, EffectCraft, FilmCraft and FFmpeg at the same moment.

- FilmCraft (`filmcraft-cli` 0.20.1): Motion rotation and scale keys with bezier interpolation, plus its Color Grading effect. 49 frames exported in 1.7 s. Measured rotation -0.69° at frame 7 (linear would be -1.17°), -2.50° at 15, -5.00° at 30; contrast 68 to 74. No automatic cover, so take the zoom from the table. Use it when the cut also needs dissolves, burned captions or a loudness target.
  ```
  {"id":"timeline.place","params":{"item":1,"track":"V1","seconds":0,"sourceIn":{"frame":148},"duration":{"frame":49},"audio":false}}
  {"id":"effects.setParam","params":{"clip":7,"effect":"motion","param":"rotation","value":-5,"time":254016000000,"keyframe":true}}
  {"id":"effects.apply","params":{"clips":[7],"effect":"lumetri"}}
  {"id":"effects.setParam","params":{"clip":7,"effect":3,"param":"contrast","value":35}}
  {"id":"effects.setInterpolation","params":{"keyframes":[{"clip":7,"effect":0,"param":"rotation","time":1253145600000},{"clip":7,"effect":0,"param":"rotation","time":1507161600000}],"interpolation":"bezier"}}
  ```
  The clip id comes back from `timeline.place` (7 in a fresh project) and `effects.apply` returns the effect index (3). Times are 254016000000 ticks per second; interpolation takes media time, the source in point plus the time in the clip. Export: `filmcraft-cli --project p.fcproj exec file.exportMedia '{"path":"/abs/out.mp4","format":"h264"}'`.
- FFmpeg only: fixed zoom, an exact eased rotation, a global grade and a blue/cyan saturation boost.
  ```sh
  ffmpeg -nostdin -i CLIP.mp4 -filter_complex "[0:v]trim=start_frame=148:end_frame=197,setpts=PTS-STARTPTS,scale=1536:864:flags=lanczos,rotate=a='-5*PI/180*(1-cos(PI*min(t/1.0\,1)))/2':ow=1280:oh=720:bilinear=1,eq=contrast=1.12:saturation=1.1,curves=master='0/0 0.5/0.46 1/1',colorbalance=bs=0.05:bm=0.02,huesaturation=saturation=0.25:intensity=-0.04:colors=b+c[v]" -map "[v]" -c:v libx264 -crf 16 -pix_fmt yuv420p OUT.mp4
  ```
  Measured -0.64°, -2.50°, -4.17°, -5.00° at frames 7, 15, 22, 30 (the exact cosine ease), no black pixels, sky chroma 39 to 47. 1536x864 is 120%, enough for 5°. No soft sky key: the blue boost also touches blue clothing.
- Drawn motifs and mattes over the result: `svgfx.mjs` (see TOOLS.md).

## Limits

- The sky key is colour only. It also catches blue bits of the subject: bluish insects in the flank shot, Gojo's hair highlights in the stand shot. The proof outlines the keyed area in pink on the source tile; narrow `hue_range` or raise `sat_min` when it spills.
- Measuring rotation and zoom needs texture; a frame of plain sky can fail to match, and the proof says so.
- OpenCV 5 has no AKAZE; the tool uses SIFT, then ORB.
- `effectcraft-cli set --expression` does not save the expression; the tool writes expressions with `prop.setExpression` in a saved run.
- Each shot starts a quarter frame early inside its source frame, so a hard cut in the source never leaks one frame of the previous shot.
