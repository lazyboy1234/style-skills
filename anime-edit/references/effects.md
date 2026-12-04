# Effects catalogue (render_edl.py built-ins + scripts/fxlib.py)

Every effect is one entry in the EDL `fx` list: `{"t": 12.3, "type": "NAME", ...params}`. An unknown type stops the
render. Self-test of every effect: `assets/fx_demo.py` (one 0.3 s slot each, then a labelled sheet).

Timing keys (all effects): `t` start (edit seconds). Length from `frames`, or `t1` (absolute end), or `dur`.
`power` shapes the decay of time-limited effects (`(1-u)^power`, default 1.5; `power: 0` = full strength throughout).
Pixel amounts marked "px" scale with the render size (preview renders at half).

Stages (order inside one frame): **grade** (before the warp) -> **geom** (adds to the camera warp) -> warp and motion
blur -> **pixel** -> invert, flash, vignette -> **over** (drawn last, on top of flashes).

You are free to invent effects. A new one is a function `fx_NAME(img, T, e, ctx)` (or `geo_NAME(T, e, ctx)` returning
`(dz, dx, dy, droll)`) plus one line in `EFFECTS` in fxlib.py with its stage and a when-to-use note. Add it to
fx_demo.py and look at the sheet before you use it in an edit.

## Timed colour filters (video rule 49, owner 2026-12-02)
"Colour filter changes are timed like cuts: on a beat, drop or section change. Effects serve the shot, not a count:
speed lines and text slams only where the reference uses them. Mix in strong wide shots."
- Every colour filter is an event placed like a cut: `grade` (red, tint, desaturate), `mono` or `grade="mono"`
  (black and white), `invert`, `impact_frame` (ink), `bloom` (wash), `leak` (tint wash), `glow`, `film_burn`.
  Its start AND its end sit on a beat, half beat, drop, kick or section change (planned cuts are on the grid),
  within 1 frame. Never `T + 0.2`, never `END - 0.15`.
- Hard snaps on kicks and drops. A short eased blend only where the song swells: `grade` with `ease_in` (or
  `ease_out`) in seconds, the ease ending on a beat (example: desaturate eased in from the cut at 9.103 to the beat
  at 10.003, snapping off on the drop at 10.457).
- A held shot can carry a filter change on its inner beat: red on the beat, black and white for one beat, back on
  the next. The stealthy.vfx template does this across cuts (shots 2 to 4: the same panel natural, red tint,
  desaturated grey).
- Frame hits that follow each other (strobe runs, the payoff's invert > ink > flash chain) count as one event:
  its first frame is the edge on the grid.
- In the generator, put every colour filter through a `CF(t0, t1, type, ...)` helper that asserts both edges are on
  the grid; synccheck's filter-change track (`filter_grid` in the grid JSON, `--filters-tsv`) measures it on the
  final file.

## Light and colour
| type | params (defaults) | when to use |
|---|---|---|
| `flash` (`flash_white`, `flash_red`, `flash_black`) | frames=3 (fades over them), color=[255,255,255] | Use a short flash on a motivated hit or payoff. Choose a colour that supports the scene and check the nearby frames for clipping. |
| `strobe` | colors=[[255,255,255],[0,0,0]] (null = clean frame), rate=1 (frames per colour), alpha=1 | a run of alternating frames on a burst of hits or before a drop; 0.1 to 0.3 s |
| `invert` | frames=3 | the single loudest hit only (1 to 3 frames). Once per edit. |
| `glow` | t1, amount=0.6 | soft highlight glow over a whole shot: eyes, cursed energy, techniques |
| `bloom` | amount=0.8, threshold=0.62, tint=[255,235,220], decay=true | stronger wide bloom on fire, beams, eyes; decay=false holds it |
| `leak` | dur, amount=0.55, from=[-0.1,0.2], to=[0.6,0], color=[255,120,40], color2=[255,60,90] | warm light leak drifting across a hold or a quiet stretch; 0.6 to 1.5 s |
| `film_burn` | dur 0.25-0.4, side="right" (left/top/bottom), amount=1.0, color=[255,110,20], seed | covers a section change; keep amount 0.7 or less if the next frame must read |
| `grade` | dur or t1, grade="sukuna" (sukuna, sukuna_blood, gojo, purple, jogo, mahoraga, yuji, mono, night_lift or a 6-list), mix=1, ease_in=0, ease_out=0 | a timed colour filter: snaps on at t, off at t1, both on the grid; mix 0.3 to 0.5 for a tint over an already graded shot; ease_in/ease_out (s) only on a swell |
| `mono` | t1 | black and white for one roar or a flashback |
| `vignette_pulse` | dur, amount=0.8 | edges darken on a hit then recover; pair with a zoom punch |

Shot `grade` (on the shot itself, not an fx): name or `[r, g, b gain, contrast, saturation, lift]`. Dark night shots
need gain 1.5 to 3 and lift 0.05 to 0.1: measure mean luma of a test frame, aim for 0.15 or more.

## Glitch and texture
| type | params | when to use |
|---|---|---|
| `chroma` | px=14, dur=0.25 | RGB split that decays; on cuts with glitch or electric sounds |
| `rgb_shake` | px=18 (px), dur | red and blue jump apart at random each frame; electric hits |
| `scanline` | dur 0.1-0.3, amount=1, px=60, split=8 | CRT lines and horizontal tears; glitch sounds, switch cuts |
| `datamosh` | dur 0.15-0.3, amount=1, block=32 | blocks of the previous frame smear over the new shot; put `t` on the cut |
| `pixelate` | dur 0.1, block=40 (px) | mosaic that resolves; a glitch-in to a new shot |
| `impact_frame` | frames 2-4, invert=false, alternate=false, ink=[0,0,0], paper=[255,255,255], threshold | posterised manga ink frames on the hardest hits; alternate=true flips ink and paper each frame |

## Motion and speed
| type | params | when to use |
|---|---|---|
| `zoom` | amount=0.15, dur=0.3 | zoom punch that decays; big beats (the camera engine already punches every kick, so use this for extra-big ones) |
| `shake` | px=30, dur=0.35 | deterministic shake (motion blur samples it); hits. 50 to 60 only on the payoff |
| `blur` | px=40, dur=0.12 | gaussian blur that clears; cover a cut |
| `radial_blur` | amount=0.12, c=[0.5,0.5], dur | zoom blur from a centre; punches and dashes toward camera |
| `mblur` | px=50, angle=0, dur | directional blur at an angle; leaps, swings |
| `echo` | amount=0.45, dur | afterimage trail; fast moves and speed ramps |
| `speed_lines` | amount=0.85, count=90, c=[0.5,0.45], inner=0.32, color, decay=false | REFERENCE ONLY (rule 49): only where the template or a reference edit puts speed lines at that kind of moment; name it in the plan. The owner called them weird on the Sukuna v2 leap and payoff |
| `shake_ring` | px=40, c=[0.5,0.5], reach=0.9, glow=0.7, dur | expanding shock ring that pushes the picture; big hits |

## Transitions (put `t` ON the cut; they act `dur` before and after it)
| type | params | when to use |
|---|---|---|
| `zoom_through` | dur 0.1-0.14, amount=0.45, blur | punch through the centre into the next shot; energy rising, a drop |
| `whip` | dur 0.08-0.12, amount=0.35, dir=1, axis="x", blur | whip pan; carries motion left or right across a cut |
| `spin` | dur 0.1-0.14, angle=70, dir=1, blur | spin out and in; once per edit, on a section change |

The camera engine (motion.py) already adds a small whip, zoom or roll on cuts it is allowed to; these are the big ones.

## Layout and type
| type | params | when to use |
|---|---|---|
| `letterbox` | t1 or dur, size=0.14 | bars slam in for a cinematic hold (payoff, hero), slide out after |
| `split` | t1 or dur 0.4-0.6, n=3, axis="x", zooms=[1,1.35,1.8,2.2] | 2 or 3 panels at different zooms; triple hits, a versus beat |
| `text_slam` | text, t1 or dur, size=190, font="anton", color, stroke=10, x=0.5, y=0.5 | REFERENCE ONLY (rule 49). Use when a reference slams text on an emphasized line. For lyric, dialogue or requested captions use the centered single-word EDL mode in [creative plan](creative-plan.md); never one-word labels in place of editing. |

## Using them well
- No effect more than about 3 times in a row; every section has its own look.
- The biggest stack goes on the biggest moment (the payoff): for example invert 1 frame, impact_frame 2, white 4,
  red 2, shake_ring, shake 60, zoom 0.3, letterbox (speed lines only if a reference has them there).
- Every flash or glitch has a sound within 0.1 s, and every hit has a picture event.
- Look at the frame strip after every preview: a film burn or flash that whites out a key frame, text over a dark
  face, or a spin that turns a shot into a blur are the usual misses.
