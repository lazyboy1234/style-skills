# Sources and credit

Everything in this skill was learned from the public work below, then rebuilt as our own text and
code. No video footage, pack files or pack art from anyone else is included in this repo; the
showcase GIFs in `docs/` are our own Studio captures (the wind one is made of the free pack effects
credited below, placed and timed by us). Pack ids are listed so you can find the packs
yourself on the Creator Store.

## Tutorials and studies

| source | URL | what we took |
|---|---|---|
| Plebarae (showcase) | https://www.youtube.com/watch?v=V-zNBHnx1kY | the brightness curve in [timing.md](timing.md): measured frame by frame (charge pulses, dark gap, one-frame peak, hold, darker ending) |
| Plebarae (showcase) | https://www.youtube.com/watch?v=UimSdBlsDzo | second measurement of the same curve; camera snap, pull back, off-axis settle |
| qutsune | https://www.tiktok.com/@qutsune/video/7697256891591724308 | animation principles applied to particles: anticipation, squash and stretch, follow-through, hit-stop timing, arcs |
| BlenderBuilder | https://www.youtube.com/watch?v=1_5dpzFk3L8 | one of ten tutorials studied together for emitter and beam settings |
| YorusDevs | https://www.youtube.com/watch?v=7VQpF5ERE0M | one of ten tutorials studied together for emitter and beam settings |
| VoiceLessDev34 | https://www.youtube.com/watch?v=ITd1yAZs1As | one of ten tutorials studied together for emitter and beam settings |
| just7 (Arc) | https://www.youtube.com/watch?v=J__D6_ab-Vo | arc effects; studied with the others |
| ghxstying | https://www.youtube.com/watch?v=_EciT4WQizk | small specks with LightEmission 0 so they read against bright layers |
| 30dev | https://www.youtube.com/watch?v=i4R1KWs3nGc | flipbooks baked from real fire into 8x8 sheets with 64 distinct frames |
| MaskedFaces | https://www.youtube.com/watch?v=ivILbr1D5e8 | one of ten tutorials studied together for emitter and beam settings |
| AzurusDIY (Eclipse) | https://www.youtube.com/watch?v=xglTirsrnWs | a flare at LightEmission 0 with high Brightness; studied with the others |
| DatBoiEle | YouTube tutorials (flipbook VFX, game feel, lighting) | flipbook workflow and game feel |
| Roblox DevForum: Introduction to VFX particles | https://devforum.roblox.com/t/introduction-to-vfx-particles/2068650 | emitter property basics, life arcs |
| Roblox DevForum: flipbooks | https://devforum.roblox.com/t/2029388 | flipbook layouts and modes |
| Roblox Creator Docs: raycasting | https://create.roblox.com/docs/workspace/raycasting | RaycastParams include filters, RaycastResult Position and Normal |
| Roblox Creator Docs: TweenService GetValue | https://create.roblox.com/docs/reference/engine/classes/TweenService#GetValue | easing a custom curve with tween easing styles |
| Roblox Creator Docs: beams | https://create.roblox.com/docs/effects/beams | beam width, curve and transparency settings |

## Packs (free on the Creator Store; check each listing before use)

| pack | creator | asset id | what we took |
|---|---|---|---|
| Wind VFX Pack | cchimpkinn | 88348191251190 | beam settings for wind (widths, curve, segments, transparency) |
| VFX PACK (EuphoricPack) | Euphoric Games Community | 112672322113504 | layer counts; the charge aura and the tornado in the README wind clip |
| Yona VFX Pack | horte132 | 18170940328 | Brightness, LightEmission and ZOffset bands, spark and smoke settings, dark backing twins; the ground cracks and an explosion in the README wind clip |
| Wind VFX | mrsquiggly9 | 122486229235935 | charge, wind, smoke, crescent and dust effects in the README wind clip |
| Wind Breathing VFX | dragonquest51 | 6942606939 | the wind storm and a wind form in the README wind clip |
| Rock Module V1.0 | LxckyDev | 18226131230 | the crater ring and flying rocks in the README wind clip (DevForum topic 3041562) |
| Bezier DebrisModule | UnseenFilm | 131611036977182 | dust puffs where the rocks land in the README wind clip (DevForum topic 4755754; the author asks for credit) |
| VFX Auras | nico_pi31 | 14628750884 | charge aura layering (creator asks for credit) |
| FlipBook Particle Pack! | OThePrinceOfDarkness | 10546526860 | flipbook grid use |

Values were read offline from the pack files with `scripts/pack-inspect/`; no pack script was run.

## Code

| source | URL | licence | what we took |
|---|---|---|---|
| klimbu2306/Medieval-Battlegrounds-Game, `ClientScripts/FX/Crater.luau` | https://github.com/klimbu2306/Medieval-Battlegrounds-Game | MIT | read only, as a check that the 16-segment ring is a common pattern; no code copied |
| ScreenCaptureKit (Apple) | https://developer.apple.com/documentation/screencapturekit | Apple SDK | `wincap.swift` is written against it |
