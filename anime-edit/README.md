<p align="center">
  <img src="https://img.shields.io/badge/Claude_Code-skill-9288ff?style=for-the-badge" alt="Claude Code skill">
  <img src="https://img.shields.io/badge/version-4-ffffff?style=for-the-badge" alt="v4">
  <img src="https://img.shields.io/badge/price-free-6ee6a0?style=for-the-badge" alt="free">
  <img src="https://img.shields.io/badge/license-MIT-ff5ca8?style=for-the-badge" alt="MIT">
  <img src="https://img.shields.io/badge/needs-FFmpeg_+_Python-ffc440?style=for-the-badge" alt="FFmpeg and Python">
</p>

# anime-edit v4

<p align="center">
  <b>A free Claude Code skill for anime fight edits. Give it footage and a song. It finds an idea,<br>
  cuts on the music's accents, layers text behind the character, glowing eyes, lightning and whip-ins,<br>
  renders, then checks the exported video. Free tools only, on a normal Mac.</b>
</p>

v3 was the skill all three models used in Round 4 on the **Mr Super** channel. v4 is the upgrade that makes a pro fan edit possible.

---

## What's new in v4: pro fan-edit level is possible

In Clinjo AE's video *"Can AI Replace Video Editors?"*, Claude recreates FicTic Edits' "The Big Three" with After Effects scripting and Python. v4 makes that level possible with free, open tools. Not every edit has to reach it, but an agent following the skill can now get there.

- **Layers like a pro edit.** A subject matte (isnet-anime, optional SAM 2.1) puts text, lightning and plates **behind the character**, warped with the camera so it never slips.
- **Moving captions beside the character.** The default caption style puts words in the empty space next to the subject and gives them a new spot on every shot. Each word slides and blurs in, drifts while it holds, and blurs out. Sizes are mixed by role: small filler words, bigger main words, and a hero word at 8% of the height or more. Big ALL CAPS slams (14 to 60% of the height) are kept for drops and titles. Words land on the sung frame or 1 frame early and never sit on the face. OCR checks the rendered file and fails captions that sit in one fixed spot. (Round 4: "the word size is not big enough"; v4 review: "I still don't like how static the placement of the text is".)
- **Cuts on accents, never late.** beat_this grid with a tempo check, kicks and strong onsets, cuts 0-2 frames early at 60 fps, stutter bursts only into impacts. A cut after its sound fails the check. (Round 4: "the cuts feel a bit off.")
- **Glowing tracked eyes** (Thor white, Gojo blue, Tony green), lightning with branches, sparks and embers, flash stutters, radial and directional whip-ins, ink and B&W switches, background plates, and an eased push on every hold.
- **Motion-design kit** for commentary over anime clips: title bar, pill, hand-drawn arrow, ring, check badge, stamp, gold title pair, flicker watermark, credit outro.
- **Reference match.** Measure a reference edit, match every frame to your source, render, and compare single frames side by side.
- **Optional heavy extras:** RIFE slow motion that never ghosts across cuts, depth parallax pushes (no 3D app), GL transitions, Real-ESRGAN clean-up, and an After Effects export.
- **A pro fan edit recipe** (`references/pro-fan-edit.md`) that walks through the whole thing step by step.

**What v4 does not do.** It does not make every edit pro level on its own; it makes that level reachable when the agent follows the pro fan-edit recipe and the footage allows it. It does not include footage, songs or sound effects. The heavy extras (slow motion, depth, upscaling, SAM 2.1) are slow on a laptop and optional. Known gaps (long hero words on centred close-ups, OCR misreads, text behind a character losing letters, the untested After Effects export) are listed in the changelog.

Full list in [CHANGELOG.md](CHANGELOG.md).

### Capability ladder

| Level | Install | You get |
|---|---|---|
| 1 | `bash setup.sh` | accent cuts, moving captions, grades, whips, light FX, kit |
| 2 | `bash setup.sh --extras matte,eyes,beats,ocr` | text and lightning behind the character, plates, eye glow, OCR caption check |
| 3 | `bash setup.sh --extras all` | RIFE slow motion, depth parallax, GL transitions, upscaling, SAM 2.1 |

`python3 scripts/doctor.py` smoke-tests each extra and tells the skill which level this machine has.

---

## Round 4 results (made with v3)

Three Claude models, the same 37.6 s Gojo vs Toji fight cut, the same music, this skill, and one prompt:

> *"Use all available tools, including 3D, to make the best anime edit."*

No human editing. Cost is each run's own token use at Anthropic API list prices.

<table>
  <tr>
    <th align="center">Haiku 5.5</th>
    <th align="center">Opus 5.5</th>
    <th align="center">Fable 5.2</th>
  </tr>
  <tr>
    <td><img src="docs/r4-haiku.jpg" alt="Haiku 5.5 edit: Gojo in cold blue after the handover" width="100%"></td>
    <td><img src="docs/r4-opus.jpg" alt="Opus 5.5 edit: Toji with his colour back and the hole through him" width="100%"></td>
    <td><img src="docs/r4-fable.jpg" alt="Fable 5.2 edit: the purple fly-through hitting Toji" width="100%"></td>
  </tr>
  <tr>
    <td><b>Colour handover.</b> Sunset gold while Toji holds the fight, then the whole picture turns Six Eyes blue on one beat at 13.13 s. No 3D.</td>
    <td><b>Colourless Toji.</b> The Six Eyes can't see him, so he is a black void, then a gray man in a coloured world. His colour returns through the Hollow Purple hole, then a 3D push goes through it.</td>
    <td><b>Three holes.</b> Three real 3D fly-throughs: into Gojo's pupil, into the wound, and through Toji behind the Purple.</td>
  </tr>
  <tr>
    <td>About <b>$1.14</b>, 68 min</td>
    <td>About <b>$6.35</b>, 59 min</td>
    <td>About <b>$16.33</b>, 68 min</td>
  </tr>
</table>

Three different ideas from the same skill and prompt, which is what v3 was built to do.

**Honest note:** there were definitely problems. The captions were too small (and some sat on faces), and the cuts felt a bit off in places. Opus's mask edges wobbled, and Fable's middle stretch was ordinary beat cutting. v4 targets each of these.

---

## How it works

1. **Song first.** `accents.py` maps the beat grid, kicks, strong hits, words and sections, with weights.
2. **Find the idea.** Five concepts that differ in kind, strike the obvious ones, keep the one only this footage and song can make.
3. **Read the footage.** `scan_clips.py` and `shots.py` log the action, shot size and facing. `fx_matte.py` and `fx_eyes.py` run on hero shots only.
4. **Plan the cut.** `cutplan.py` turns a draft into whole-frame shots that land on accents.
5. **Layer and render.** One JSON edit list holds the shots, layers, effects, captions and grade. `render_edl.py --still` and `--frames` give quick looks before the full render.
6. **Prove it.** `synccheck.py`, `capcheck.py`, `cutscan.py`, `audiocorr.py` and `testframes.py` measure the **exported file**.

---

## Install

Copy the `anime-edit` folder from this repo into your Claude skills folder, then run setup:

```bash
git clone --depth 1 https://github.com/lazyboy1234/style-skills
cp -R style-skills/anime-edit ~/.claude/skills/anime-edit
cd ~/.claude/skills/anime-edit && bash setup.sh --extras matte,eyes,beats,ocr && python3 scripts/doctor.py
```

Claude Code picks up the skill automatically. If you already have an older version in `~/.claude/skills/anime-edit`, move it out first. Then open Claude Code in a folder with your clips and a song and say the prompt from the episode:

```text
Use all available tools, including 3D, to make the best anime edit.
```

### What you need

| Tool | Used for | Required? |
|---|---|---|
| [FFmpeg](https://ffmpeg.org/) | decoding and encoding (no `drawtext` needed) | yes |
| Python 3.10+ with [uv](https://docs.astral.sh/uv/) | every script (`uv run` installs its packages; `setup.sh` installs uv if missing) | yes |
| isnet-anime via rembg (Apache-2.0 / MIT) | subject mattes | Level 2 |
| deepghs imgutils (MIT) | anime face and eye detection | Level 2 |
| beat_this (MIT) | beat grid (librosa fallback) | Level 2 |
| RapidOCR (Apache-2.0) | caption check on the rendered file | Level 2 |
| rife-ncnn-vulkan (MIT), Depth Anything V2 Small (Apache-2.0), moderngl + gl-transitions (MIT), Real-ESRGAN ncnn (BSD-3), SAM 2.1 (Apache-2.0) | slow motion, parallax, GL transitions, upscaling, long-shot mattes | Level 3 |
| Node + [Playwright](https://playwright.dev/) | drawn SVG motion over footage (`scripts/vector/`) | optional |

Never needed: Blender, After Effects (an optional export exists), or any AI image or video generator. **Bring your own** footage, songs and sound effects. None are included.

---

## What's inside

```text
anime-edit/
├── SKILL.md                  ← the instructions Claude follows
├── setup.sh                  ← core install + --extras
├── references/
│   ├── pro-fan-edit.md       ← optional max-quality recipe, step by step
│   ├── captions.md cuts.md   ← the caption-size and cut-timing rules
│   ├── effects-v4.md         ← light, blur and look effects, menu by accent weight
│   ├── matte-eyes.md kit.md camera-v4.md reference-match.md heavy-paths.md
│   ├── edl-schema.md         ← the JSON edit-list format (v3 + v4 keys)
│   ├── creative-direction.md effects.md motion.md creative-plan.md
│   └── recipe.md contest-mode.md sources.md sfx-library.md
├── scripts/
│   ├── accents.py cutplan.py kickgrid.py beatmap.py       ← song map and cut plan
│   ├── render_edl.py layers.py grades.py fxlib.py          ← compositor and looks
│   ├── kinetic.py                                          ← captions and motion-design kit
│   ├── fx_matte.py fx_eyes.py fx_light.py fx_blur.py fx_look.py  ← plug-in layers and effects
│   ├── fx_rife.py fx_depth.py fx_gl.py fx_upscale.py ae_export.py ← optional heavy extras
│   ├── refmeasure.py refmatch.py testframes.py             ← reference match
│   ├── scan_clips.py shots.py sheet.py labsheet.py winsheet.py ← read the footage
│   ├── synccheck.py capcheck.py cutscan.py audiocorr.py check.py motioncheck.py artcheck.py ← verify
│   ├── doctor.py                                           ← what works on this machine
│   └── grade-motion/  ramps/  tracked-camera/  vector/     ← advanced motion and grading
├── assets/                   ← fonts (OFL), example edit-list builders, anime face detector
├── tests/                    ← unit tests
└── docs/                     ← Round 4 frames
```

---

## Earlier versions

- [anime-edit](https://github.com/lazyboy1234/anime-edit) (v1, Round 1)
- [anime-edit-v2](https://github.com/lazyboy1234/anime-edit-v2) (v2, Opus's Kintsugi edit and the cut, sync and caption checks)
- [anime-edit-v3](https://github.com/lazyboy1234/anime-edit-v3) (v3, the divergence step; used in Round 4)

## Credits

- Inspiration and bar: Clinjo AE, *"Can AI Replace Video Editors?"*, and FicTic Edits, "The Big Three".
- Anime face detection: [`lbpcascade_animeface`](https://github.com/nagadomi/lbpcascade_animeface) by nagadomi (MIT).
- Fonts: Montserrat, Anton, Bebas Neue, Oswald, Poppins, Cinzel, Playfair Display, UnifrakturMaguntia, and for the v5 caption kit Merriweather (variable italic, unmodified), Dela Gothic One and Archivo Black from [google/fonts](https://github.com/google/fonts) (SIL OFL 1.1, licences in `assets/fonts/licenses/`). The v5 files come from the google/fonts commit pinned in OpenMotion's font catalog.
- v5 caption tool (`scripts/captions_v5.py`): the font catalog approach (pinned upstream file, licence, role and mood tags, Archivo Black and Bebas Neue picks) and the native-captions-over-picture rule follow [OpenMotion](https://github.com/nexu-io/openmotion) by nexu-io (Apache-2.0).
- Models and tools fetched by `setup.sh` (not vendored): isnet-anime (SkyTNT, Apache-2.0) via rembg (MIT), SAM 2.1 (Meta, Apache-2.0), beat_this (CPJKU, MIT), imgutils (deepghs, MIT), RapidOCR (Apache-2.0), rife-ncnn-vulkan (MIT), Depth Anything V2 Small (Apache-2.0), gl-transitions (MIT), moderngl (MIT), Real-ESRGAN ncnn (BSD-3). Non-commercial models (MatAnyone, CoTracker, Depth Anything V2 Base/Large) are never used.
- Frames above: *Jujutsu Kaisen* (Gege Akutami / MAPPA), from the three Round 4 edits.
- Built and tested on the **Mr Super** channel on YouTube ([reference edit channel](https://www.youtube.com/reference edit channel)), where AI models battle with the same free skill. Comment who you think did best for the cost, and wait for the next video.

## License

MIT. Use it, fork it, make better edits than ours.
