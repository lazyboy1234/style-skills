# Motion-design kit (scripts/kinetic.py, LAYERS["kit"])

Clinjo's commentary graphics over anime clips. One layer per element:
`{"type": "kit", "el": "<name>", "t0": s, "t1": s, "z": "over", ...}`. Common keys: `x`, `y`
(centre, fractions of W/H), `text`, `color` (RGB), `seed`, `anchor: "face" | "eyes"` (follows the
detected face, or M4's eye track when the host passes `ctx["eyes"]`). Frame counts at 30 fps.

| el | Look | Keys |
|---|---|---|
| `title_bar` | white bar 9% of H slides down in 8 f (ease-out), black bold italic text 3.2% of H, soft shadow; slides up at t1 | `text`, `bar` |
| `pill` | rounded label, yellow fill, dark outline, pop 0.8->1.0 with overshoot | `text`, `fill`, `text_color`, `size` (cap share, 0.028) |
| `arrow` | hand-drawn red curved stroke drawn on over 8 f, seeded wobble, head at the end | `x0`,`y0` (tail), target `x`,`y` or `anchor`, `r`, `width` |
| `ring` | green hand-drawn ellipse drawn on over 8 f around a point | `x`,`y`,`r` or `anchor`, `rx`,`ry` |
| `badge` | green check badge, pop with overshoot, sparkle burst | `size`, `color` |
| `stamp` | gold outlined Cinzel text in a box, rotated -8 deg, worn, slam 1.4->1.0 | `text`, `rot`, `size` |
| `title_pair` | bold sans caps word + gold italic serif word (Playfair 6% H), rises in | `text`, `text2`, `gold` |
| `watermark_flicker` | small blackletter text, letters appear in seeded random order over 1 s, 35% with flicker | `text`, `size`, `opacity` |
| `credit_outro` | "MADE BY" spaced small caps 3% + big grunge Anton word 14% (the "CLIN" look), settle 1.06->1.0; put it `z: "behind"` for the behind-subject look | `text`, `text2`, `big_color` |

Quick look: `kinetic.py --clip SRC.mp4 --in 96.5 --dur 4 --preset kit -o work/m3/kit.mp4`
(`--preset credit` shows credit_outro). Fonts are OFL from google/fonts in `assets/fonts/`
(licences in `assets/fonts/licenses/`): Montserrat Black/ExtraBold/Medium Italic/Black Italic, Anton,
Bebas Neue, Oswald Bold, Poppins Black, Cinzel Black, Playfair Display Medium Italic,
UnifrakturMaguntia. The Montserrat, Oswald, Cinzel and Playfair statics were made from the variable
fonts with fontTools instancer.
