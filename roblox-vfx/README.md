<p align="center">
  <img src="docs/hero.png" alt="roblox-vfx: a free Claude Code skill for Roblox combat VFX" width="100%">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Claude_Code-skill-9288ff?style=for-the-badge" alt="Claude Code skill">
  <img src="https://img.shields.io/badge/price-free-6ee6a0?style=for-the-badge" alt="free">
  <img src="https://img.shields.io/badge/license-MIT-ff5ca8?style=for-the-badge" alt="MIT">
  <img src="https://img.shields.io/badge/needs-Roblox_Studio_+_Python_+_FFmpeg-ffc440?style=for-the-badge" alt="needs Roblox Studio, Python and FFmpeg">
</p>

<p align="center">
  <b>Give it a reference clip of the effect you want. It measures the timing, stages and layers the hit in Studio,<br>
  then measures your exported clip and puts it beside the reference, beat by beat.</b>
</p>

<table>
  <tr>
    <th align="center">Wind blast</th>
    <th align="center">Slash</th>
    <th align="center">Pillar</th>
  </tr>
  <tr>
    <td><img src="docs/wind.gif" alt="Wind blast" width="100%"></td>
    <td><img src="docs/slash.gif" alt="Slash" width="100%"></td>
    <td><img src="docs/pillar.gif" alt="Pillar" width="100%"></td>
  </tr>
  <tr>
    <td>A green ring <b>charges around the caster</b>, the floor cracks, then the hit throws up <b>a crater ring and rocks</b> that settle over about a second.</td>
    <td>The blade winds up, a <b>blue hit with speed streaks</b>, and the target gets knocked down.</td>
    <td>Rings mark the target, then a <b>beam drops on it</b> and holds before the scene goes dark.</td>
  </tr>
</table>

<p align="center"><sub>Our own Roblox Studio captures at real speed. The wind is built from free Creator Store packs used whole (step 2); the slash and pillar were built by script in earlier passes.</sub></p>

---

## Why it's free

I wanted to make this skill free. Good Roblox VFX usually means paying an artist or spending months learning emitters, and I wanted anyone with Claude Code to be able to make effects that hold up next to a reference. This is the skill Claude used to go from a plain test floor to the wind blast above, one step at a time.

---

## How it works

<p align="center"><img src="docs/pipeline.png" alt="The seven steps the skill follows, with the same names as SKILL.md" width="100%"></p>

Most Roblox effects start with particles. This skill starts with the moment: **a hit looks good because of its timing, its staging and its layers, far more than its particles.** The seven steps have the same names in `SKILL.md`, so you can ask Claude for any one of them.

1. **Reference first.** Before building anything, `luma_gate.py` and `beat_sheet.py` measure the reference clip frame by frame: wind-up length, dark gap, peak, hit-stop, hold, the hue of each phase, and how big and dense each layer is next to the avatar.
2. **Find the pack.** Pull complete free pro effects from the Creator Store (plus an open-source crater or debris module), read them offline with the `pack-inspect/` readers, strip every bundled script and use the effects whole. Candidates and the security check are in `references/packs.md`.
3. **Stage the moment.** An animated caster, a target that reacts, a dark set and a camera that pushes in and pulls back. Never a grey dummy with a static camera. See `references/staging.md`.
4. **Time the hit.** Anticipation, an accelerating charge, a dark gap of 0.2 to 0.4 s, a one-frame peak at 2.6 to 3x resting brightness, a hit-stop of 0.05 to 0.1 s, a hold of 1.0 to 1.2 s and a darker ending. `examples/HitTimeline.luau` drives all of it, lands the burst on the same frame as the brightest grade, and fires each beat as a signal.
5. **Layer it.** Real light inside the blast, raycast ground contact (cracks, slabs and rocks that sit on and tilt with the real surface), flipbook dust, sparks that arc and a short 2D streak layer on the hit. `examples/GroundContact.luau` and `references/layers.md` cover this.
6. **Capture clean.** Record the Studio viewport at native resolution at quarter speed, then retime it to real speed. `wincap.swift` records the window on macOS and `retime.py` speeds it back up, crops and trims on a black marker.
7. **Prove it.** `luma_gate.py` measures the exported clip against brightness gates, and `pairs.py` puts full-size frames beside the reference, beat by beat, with a plain PASS/DIFF list. A preview in Studio never counts as proof.

---

## The timing that makes a hit land

<p align="center"><img src="docs/timing.png" alt="The wind blast's measured brightness, frame by frame, with the timing targets shaded" width="100%"></p>

The green line is the brightness of every frame of the wind blast, divided by the brightness of the resting set, measured from the exported clip with `luma_gate.py`. This wind was matched beat by beat to a reference move with three beats (a ground hit, a tornado and a wave), so the curve has three bumps instead of one, and it shows plainly where it still misses the skill's own hit model. Reading it left to right:

| Beat | When | What the curve shows |
|---|---|---|
| **Charge** | 0.4 to 2.2 s | a green ring builds the set up to 1.76x rest, then fades |
| **Pre-hit** | 4.25 to 4.95 s | a camera cut and the first cracks hold the set at about 1.4x |
| **Dark gap** | none | the set never drops below rest before the hit, so the hit reads less bright than it measures |
| **Ground hit** | 4.97 s, peak at 5.08 s | 9 frames over 2x (0.15 s), peaking at 2.70x rest |
| **Hit-stop** | none | the rocks keep flying right after the peak |
| **Hold** | 1.02 s | the crater stays above 1.5x until 6.10 s |
| **Tornado and wave** | 7.3 to 10.9 s | the second and third beats; the wave peaks at 3.80x with 74% of the frame at full white |
| **End** | 12.18 s | 2.14x rest, brighter than it started |

On the ground hit, the peak (2.70x), the hold (1.02 s) and the white share pass. The dark gap, the one-frame peak, the hit-stop and the darker ending do not. Over the whole clip, the wave at 10.2 s is the brightest frame, and it is a white-out. So this clip is marked DIFF on those gates, not passed.

<details>
<summary><b>What <code>luma_gate.py</code> prints for the same clip</b></summary>
<br>

Run on the whole 12.2 s wind clip, `luma_gate.py` takes the wave as the peak: 3.80x at 10.20 s with a white share of 0.736 (the share of pixels at full white on the peak frame, which should stay at or under 0.35). It passes only the one-frame peak gate (2 frames) and fails the rest: no dark gap, pre-flash 3.2x, no hit-stop, hold 2.0 s, ending 2.14x and the white share. It exits with code 1.

Run on the first 7.2 s only (the charge, the ground hit and the crater), it passes the peak (2.70x at 5.08 s), the hold (1.02 s) and the white share (0.168), and fails the dark gap (none), the pre-flash (2.46x), the one-frame peak (6 frames within 10% of the peak), the hit-stop (none) and the ending (1.40x, the clip is cut before the end). It also exits with code 1.

The chart above is drawn from the same JSON that `luma_gate.py --json` wrote for the whole clip, so the numbers match. Its rest is the median of the first 0.28 s with BT.709 colour weights. The dotted lines are camera cuts: each one steps the brightness up or down without any effect changing.

`peak_trim.py` does not fit this clip. It lowers one frame, and the wave is bright for about a second (56 frames above 2.5x, 17 above 3x), so the fix belongs in the timeline. The slash clip above had its one hit frame toned down in editing.
</details>

<details>
<summary><b>Eight beats of the wind blast</b></summary>
<br>
<img src="docs/beats.png" alt="Eight beats of the wind blast, from the set to the end" width="100%">

The same clip as the curve, one frame per beat with its time and brightness: the set, the charge ring, the pre-hit cracks, the ground hit, the rocks going up, the tornado, the wave (the brightest frame) and the end. `beat_sheet.py` makes this kind of grid from your own clip or from the reference.
</details>

---

## One hit, five layers

<p align="center"><img src="docs/layers.png" alt="One hit split into its layers: light, ground contact, dust, streaks and sparks" width="100%"></p>

A hit that reads as cheap usually has one layer. The skill builds five and matches the reference's density layer by layer:

| Layer | What it does | Where to see it |
|---|---|---|
| **1. Light** | a real light inside the blast lights the floor, so the effect sits in the scene instead of on top of it | not in these frames: no light was added to the pack wind clip |
| **2. Ground contact** | cracks, rocks and slabs on the floor around the hit | the crater ring, the rocks and the dark cracks, wind frame |
| **3. Dust** | a soft flipbook cloud that hangs through the hold | the pale dust around the crater, wind frame |
| **4. Streaks** | flat 2D speed lines for a few frames on the hit | top slash frame; the white wind streaks in the wind frame |
| **5. Sparks** | bright bits that arc away from the contact point | bottom slash frame; the small bright dots in the wind frame |

The skill places every crack, slab and rock with a raycast so it sits on and tilts with the real surface: that is what `examples/GroundContact.luau` does. In the wind frame, the crater ring and rocks come from Rock Module V1.0 and the cracks from a pack, not from `GroundContact.luau`. Measured Brightness, LightEmission and ZOffset values for each layer are in `references/layers.md`.

---

## Pro packs, used whole

Soft effects (glows, smoke, shockwaves, auras) built from spheres and cylinders in code read as solid geometry, not as light or air. A VFX artist's pack already has the textures, emitter curves and beam settings that make them read right. So the skill takes complete free packs from the Creator Store and uses them whole. Claude's job is the staging, timing, layering and density, not redrawing the art.

How it handles a pack:

1. Insert the pack into an empty place in Edit mode (scripts do not run in Edit mode) and save it to a `.rbxm` file.
2. Read the file offline, with the network denied, using two separate readers (`rbxm_vfx_manifest.py`, standard library Python, and `lune_vfx_dump.luau`). `recipe_tables.py` cross-checks them and prints the emitter and beam values. Nothing from the file is executed.
3. Run the security grep from `references/packs.md` on every bundled script. It flags remote code loading, HTTP, webhooks, purchase and teleport prompts, data stores, remotes and hidden strings.
4. Delete every script from the pack whatever the grep says, make the parts anchored and non-colliding, and change only placement, overall scale, timing and `TimeScale`.

<details>
<summary><b>Packs and credit</b></summary>
<br>

Every pack and module below was on the Creator Store when we checked on 2026-12-03. Listings change. **Check the listing before use**: that it is still free, still by that creator, and how the creator wants to be credited. This repo includes no pack files and no pack art, only the ids.

Used in the wind clip on this page (every soft effect is a whole pack effect; we only picked, placed, scaled, rotated, timed and layered them):

| Pack | Creator | Asset id | What it gave the wind |
|---|---|---|---|
| Yona VFX Pack | horte132 | 18170940328 | ground cracks and an explosion |
| Wind VFX | mrsquiggly9 | 122486229235935 | charge, wind, smoke, crescents and dust |
| Wind Breathing VFX | dragonquest51 | 6942606939 | the wind storm and a wind form |
| VFX PACK (EuphoricPack) | Euphoric Games Community (group) | 112672322113504 | the charge aura and the tornado |
| Rock Module V1.0 | LxckyDev | 18226131230 | the crater ring and the flying rocks ([DevForum post](https://devforum.roblox.com/t/3041562)) |
| Bezier DebrisModule | UnseenFilm | 131611036977182 | dust puffs where the rocks land ([DevForum post](https://devforum.roblox.com/t/4755754)); the author asks for credit |

Read offline for the values in `references/layers.md`, not in the clip:

| Pack | Creator | Asset id | What we took |
|---|---|---|---|
| Wind VFX Pack | cchimpkinn | 88348191251190 | beam settings for wind |
| VFX Auras | nico_pi31 | 14628750884 | charge aura layering; the creator asks for credit |
| FlipBook Particle Pack! | OThePrinceOfDarkness | 10546526860 | flipbook grid use |

Open-source crater code: [klimbu2306/Medieval-Battlegrounds-Game](https://github.com/klimbu2306/Medieval-Battlegrounds-Game), file `ClientScripts/FX/Crater.luau` (MIT). We read its code but have not run it. Check the repo before use.
</details>

<details>
<summary><b>Before and after</b></summary>
<br>
<img src="docs/before-after.png" alt="Earlier and later versions at the same moments, so each change can be checked" width="100%">

The top rows are the same wind move at the same three moments (2.10 s, 6.50 s and 9.67 s). The earlier take built its effects from parts in code: thin rings, flat cracks with no rocks and a plain glowing sphere. The pack take uses complete free effects: a textured ring with dust and wind, a Rock Module crater ring with rocks, and a pack ring orb at the hand. The bottom pair is the pillar charge at the same frame in the fourth and fifth passes: a flat pale disc on the floor became 3D rings around the target.
</details>

---

## Install and use

```bash
git clone https://github.com/lazyboy1234/roblox-vfx ~/.claude/skills/roblox-vfx
```

Claude Code picks up the skill from that folder. Then open Claude Code in a folder with your reference clip and say:

```text
Make this wind blast in my Roblox place. Reference: reference.mp4
```

or ask for one step:

```text
Prove my slash against reference.mp4 and give me the PASS/DIFF list.
```

The scripts also run on their own, from any folder, by their full path:

```bash
python3 ~/.claude/skills/roblox-vfx/scripts/luma_gate.py clip.mp4 --ref reference.mp4 --plot luma.png
```

| Tool | Used for | Required? |
|---|---|---|
| [Roblox Studio](https://create.roblox.com/) | building, staging and playing the effect | yes |
| Python 3 with `numpy` and `Pillow` | the measuring and proof scripts | yes |
| [FFmpeg](https://ffmpeg.org/) (with `ffprobe`) | reading and writing clips | yes |
| macOS 13+ and `swiftc` | `wincap.swift`, the native window recorder | optional; on other systems use OBS or FFmpeg screen capture (see `references/capture.md`) |
| [lune](https://github.com/lune-org/lune) | the second offline pack reader | optional |

---

## What's inside

```text
roblox-vfx/
├── SKILL.md                      ← the 7 steps Claude follows
├── LICENSE                       ← MIT
├── references/
│   ├── timing.md                 ← the brightness curve, timing rules, timeline keys
│   ├── layers.md                 ← layers back to front, measured pack values, ground contact
│   ├── packs.md                  ← candidate packs, offline reading, security grep, strip rules
│   ├── staging.md                ← caster, target, set and camera
│   ├── capture.md                ← recording the viewport, retime, crop and trim
│   ├── proof.md                  ← brightness gates, beat sheet, side by sides, done criteria
│   └── sources.md                ← tutorials, packs and code credited
├── scripts/
│   ├── luma_gate.py              ← brightness curve and PASS/DIFF gates, JSON and plot
│   ├── beat_sheet.py             ← labelled grid of beats from a clip
│   ├── pairs.py                  ← reference vs ours at full size, per beat, plus a PASS/DIFF table
│   ├── scale_gate.py             ← both clips cropped so the avatar is the same height
│   ├── peak_trim.py              ← one-frame peak brightness trim (an editorial fix, keeps audio)
│   ├── retime.py                 ← slowed capture back to real speed, 60 fps, 16:9, marker trim
│   ├── wincap.swift              ← macOS window recorder (ScreenCaptureKit)
│   └── pack-inspect/
│       ├── rbxm_vfx_manifest.py  ← offline .rbxm reader, standard library only
│       ├── lune_vfx_dump.luau    ← second offline reader, built on lune
│       ├── recipe_tables.py      ← cross-checks the two readers, prints value tables
│       └── tests/                ← offline tests and made-up fixture files
├── examples/
│   ├── HitTimeline.luau          ← marker, charge, dark gap, peak, hit-stop, hold, camera, beat signals
│   └── GroundContact.luau        ← raycast crater slabs, growing cracks, debris that lands
└── docs/                         ← the images and GIFs on this page
```

---

## Honest limits

- **The Luau examples have not been run in Studio.** `HitTimeline.luau` and `GroundContact.luau` compile with Luau, every engine member they use was checked against the Roblox API dump, and the frame order of the hit (one peak frame with the burst on it, then the hit-stop) was checked in a small offline model at full, half and quarter speed. Test them in your own place.
- **Only the wind is built from packs.** The slash and pillar clips were built by script in Studio before step 2 was written. In the wind, two pack effects were dropped and a few pack meshes were hidden (meshes a stripped script used to spin, and a pack's display dummy), so not every effect is used exactly as shipped.
- **The wind misses most hit gates.** On the ground hit there is no dark gap, no hit-stop and the peak spreads over 6 frames. Over the whole clip, the wave at 10.2 s turns 74% of the frame white at 3.80x, and the clip ends brighter than it started (2.14x). Next to the reference it was matched to, the tornado, the hit and the swirl still look different, and the rocks read as cubes rather than flat shards. The slash hit frame was toned down in editing. The pillar's bright moment spreads over several frames instead of one, and its ending is very dark.
- **The wind's crater, rocks and cracks come from Rock Module V1.0 and the packs**, not from `GroundContact.luau`.
- **The GIFs are previews**: 480x270, 12 frames per second and at most 128 colours, so the dust and the slash hit show banding and dither that the 60 fps clips do not have. The wind GIF shows 2.0 to 7.3 s of the 12.2 s clip (the charge ring, the hit and the crater). The first 2 s (rest and the aura building up, with short upright green streaks) and the tornado and wave beats are left out; the tornado and wave are in the timing chart and the beat grid.
- **`wincap.swift` is macOS only** and has been tested on a normal app window, not yet on a Studio effect. OBS or FFmpeg capture is the fallback on other systems.
- **The white-share gate misses a flat grey wash** over the whole frame. The side-by-side pairs are where you catch that; `references/proof.md` explains it.
- **The pack table is a snapshot.** Pack contents come from earlier offline reads and the listings.

## Credits

- Tutorials, showcases and docs the skill learned from are listed in [`references/sources.md`](references/sources.md). No footage from anyone else is in this repo; every image and GIF here is our own Studio capture.
- Packs: credited above and in `references/sources.md`, by creator and asset id. Rock Module V1.0 by LxckyDev and Bezier DebrisModule by UnseenFilm make the wind's crater, rocks and landing dust.
- Crater pattern checked against [klimbu2306/Medieval-Battlegrounds-Game](https://github.com/klimbu2306/Medieval-Battlegrounds-Game) (MIT, read only, no code copied).

## License

MIT. Use it, fork it, make better effects than ours.
