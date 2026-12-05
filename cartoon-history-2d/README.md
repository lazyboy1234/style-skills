# cartoon-history-2d

A free Claude skill for 60 to 75 s vertical **2D cartoon history Shorts** in a polished vector look: white round heads with shiny highlight-dot eyes, jewelled crowns, ermine and patterned robes, a detailed set for every place (throne room, kitchen, dungeon, apothecary, field and more), crisp dark outlines with hard cel shading, high and low camera angles with foreground layers, word-by-word pop captions and something moving every second, told by a fast second-person narrator ("you are the king").

Everything on screen is drawn in code with the HTML5 Canvas 2D API and rendered frame by frame in headless Chromium. No Blender, no image generation, no stock art, no video generation, and no sound made in code: the mix is your narration, a real music bed and real recorded sound effects traced to a manifest.

## What is inside
| File | What it does |
|---|---|
| `SKILL.md` | The full style spec Claude follows: the look checklist, format and pacing rules, characters, sets and staging, captions, audio rule, story.json schema, checks |
| `kit/draw-helpers.js` | Canvas 2D house-style primitives: cel shading, gems, sparkles, fleur-de-lis and other patterns, characters (shine-dot eyes, 22 faces, 15 poses, five hand shapes, patterned robes with trim, ermine, ruffs, capes, hats, beards), 40+ props, 11 detailed sets, camera angles and punches, prop motion (move, fall, grow, spin, float, shake), colour floods, caption pop-in |
| `kit/render.mjs` | Deterministic PNG frame renderer (1080x1920, 30 fps) from a story.json or your own scene module plus words.json; `--frames A-B` chunks, `--tabs N` parallel tabs, `--cdp` to use a headless Chrome on a render box, `--res` previews, `--lint` pacing and staging check, `--check` frame self-check (edges, overlaps, empty frames, caption collisions) |
| `kit/mix-audio.py` | Joins the frames with the narration, manifest-checked real WAV SFX and an optional low-passed music bed; spike guard; two-pass loudness to -16..-14 LUFS; H.264 High, yuv420p |
| `kit/sbs.py` | Side-by-side sheet: reference video frames over your renders at the same timestamps |
| `kit/example/` | An 11 s original-cast sample story and word timings |

## Needs
- Node 18+ and `playwright-core` (Chromium installed with `npx playwright-core install chromium`)
- Python 3, ffmpeg and ffprobe on PATH, Pillow for `sbs.py`
- A heavy rounded sans font file for captions (an OFL font such as Montserrat Black)

## Quick start
```
cp -R cartoon-history-2d ~/.claude/skills/
cd ~/.claude/skills/cartoon-history-2d/kit && npm install && npx playwright-core install chromium
node render.mjs example/story.json --lint --words example/words.json
node render.mjs example/story.json /tmp/ch2d-frames --words example/words.json --font /path/to/Montserrat-Black.ttf --res 540 --check
```
Then ask Claude for a Short, for example "make a 2D cartoon history Short about how castles kept their wells safe".

## License
MIT, see [LICENSE](LICENSE).
