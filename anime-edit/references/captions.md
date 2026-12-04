# Captions v4: kinetic type (scripts/kinetic.py, scripts/capcheck.py)

Owner critiques this fixes: "I still don't like how static the placement of the text is" (default is now
`kinetic_side`: moving text that changes spot every shot) and "the word size is not big enough". v3 used 205 px Coolvetica centred, no caps,
thin stroke. v4 sizes are cap heights as a share of frame height, measured from the FicTic edit and
Clinjo's recreation (references/captions.md), and `capcheck.py` measures them on the rendered file with OCR.

## Pick a preset per section
| Preset | When | Sizes (cap % of H, 16:9 / 9:16) | Font | Placement | Entry |
|---|---|---|---|---|---|
| `kinetic_side` | **default** for dialogue and lyrics: word groups beside the subject (FicTic side text) | filler 2.7, main 5.5, hero 8 (about 3x filler), slam 14 | filler Montserrat Medium Italic, main/hero Black Italic, case kept | negative space beside the subject (matte, else empty region); a new spot every shot and every group (cut found from the plate); right-aligned toward the subject when left of it; tucks behind the subject where it overlaps, re-placed when the subject covers 20%+ | slide 6% W + directional blur, scale pop 0.6->1 (hero slams 1.5->1), 5-7 deg rotation to a 1 deg tilt, staggered by each word's onset, settled by the appear frame; drifts up to 4.5% W while it holds; exits with slide + blur + fade over 5 f |
| `lyric_slam` | sung words, one at a time, for a drop, a title or a slam | main 14 / 8, hero 28 / 14, slam max 60 / 25; width fit 30-70% (9:16 55-90%) | Montserrat Black caps, 10% black stroke, shadow, hero glow | behind the subject when a matte exists (auto re-placed when a cut buries it), else largest empty region, else y 0.72 (9:16 0.62) | 1.25->1.0 in 3 f; hero 1.6->1.0 in 2 f + shake 2% W, slams in FRONT (face kept clear) then drops behind |
| `negative_space` | spoken line beside the face (FicTic) | filler 3.5, main 6, hero 12 | filler Montserrat Medium Italic, main/hero Black Italic, case kept | largest empty block on the side away from the subject, at face height, left aligned | opacity + blur 8 px->0 over 5 f, newest word ghosted 60% for 3 f; colour re-sampled per frame (steel grey-blue, dark on bright, light on dark) |
| `stacked_title` | "THE / BIG / THREE" | 6 / 10 / 16 | Bebas Neue + grunge holes | negative space, centred column | pop 0.85->1.0 |
| `bw_line` | line on a B&W switch | 8 / 12 | Oswald Bold, sheared italic | negative space | slide 6% W + directional blur 24 px->0 in 4 f, slides out the same way |
| `subtitle_glow` | Clinjo-style commentary | 5 | Montserrat ExtraBold | lower third y 0.84 | karaoke: spoken white + glow, upcoming grey, 2 px RGB split |

Frame counts are at 30 fps and scale with fps (3 f = 6 frames at 60 fps).

## Rules
- No fixed spot: `capcheck.py` FAILs STATIC (kinetic_side, lyric_slam) when more than 60% of the sampled
  captioned frames show their text in one spot, or when 4+ s of text uses fewer than 3 spots.
  `--allow-static` skips it for a deliberate fixed title.
- Every word moves: in, drift, out. A word that pops on and sits still is the look the owner rejected.
- Hero words: the song-title words or the biggest line, 1 to 3 per edit. Never centre text on the face.
- Text appears on `frame_of(t)` or 1 frame before (`lead`, default 1), never later.
- lyric_slam holds until the next word's appear frame (when it is within 1.2 s), else word end + 2 f;
  the last word of a phrase fades over 3 f. Aim for text on 60%+ of frames in captioned sections.
- Long words keep the role floor up to 92% of W before shrinking; short words grow to 30% W or 22% H.

## words.json (references/edl-schema.md)
`[{"w": "WIN", "t": 1.02, "t1": 1.8, "role": "hero", "block": 1, "line": 0}]`, edit seconds.
Roles: filler | main | hero | slam. `block` groups a negative_space/stacked/bw block, `line` its rows.
kinetic_side groups words by `block` when given, else by pauses (`gap`, default 0.45 s) and `max_words`
(default 4); a slam is its own group. Rows wrap at 30% of W, a hero gets its own row.

## EDL
```json
"words": "words.json",
"layers": [
  {"type": "kinetic", "preset": "kinetic_side", "t0": 0, "t1": 8, "z": "over"},
  {"type": "kinetic", "preset": "lyric_slam", "t0": 8, "t1": 12, "z": "over"},
  {"type": "kinetic", "preset": "negative_space", "block": 2, "t0": 12, "t1": 16, "z": "over"}
]
```
Use `z: "over"`: kinetic text occludes itself with `ctx.matte()` (same result as the host's subject
re-paste), so it stays above fx and grain. Options per layer: `lead`, `x`/`y` (fixed centre, fractions;
pins the text, so capcheck will flag STATIC), `color`, `glow`, `stroke`, `occlude: false`, `align`
(left|center), inline `words`; kinetic_side also `behind: true` (aim blocks behind the subject), `caps`,
`gap`, `max_words`.

## Quick look and check
```
uv run --with numpy --with "opencv-python-headless<5" --with pillow --with onnxruntime \
  scripts/kinetic.py --clip SRC.mp4 --in 96.5 --dur 4 --preset kinetic_side,lyric_slam,negative_space,kit --sheet -o work/m3/
uv run --with numpy --with "opencv-python-headless<5" --with pillow --with rapidocr-onnxruntime \
  scripts/capcheck.py work/m3/kinetic_side.mp4 work/m3/kinetic_side-layers.json --preset kinetic_side --faces
```
`--words words.json` replaces the demo words. The CLI makes an isnet-anime matte (onnxruntime,
`~/.u2net/isnet-anime.onnx`) cached in the references/edl-schema.md layout under `work/mattes/`; M4's
`fx_matte.py` cache is read the same way. `--no-matte` places text in empty regions instead.

capcheck sizes each word by OCRing the same word rendered by kinetic.py at the target size on grey
(same OCR route), so stroke, shadow and OCR padding cancel out. Tolerance: 10% (20% for roles under
7% of H). Big words are read at half resolution (RapidOCR misses very large glyphs at full size),
small words at full resolution too. Filler words of negative_space and kinetic_side only WARN when missed
or read late (OCR confuses I and l on 30 px italics; check those frames by eye). Words fully hidden behind the subject can read as LATE; the hero
front-slam keeps the first frames readable.
