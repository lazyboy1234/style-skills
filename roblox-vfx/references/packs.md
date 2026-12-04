# Packs: find complete free effects, inspect them offline, use them whole

The fastest route to a hit that looks professional is a complete free pack made by a VFX artist,
used whole: its textures, emitter curves and beam settings together. Rebuilding soft effects from
parts and spheres, or rewriting an artist's emitter from memory, is how hits end up looking cheap.
Your job is staging, timing, layering and density, not redrawing the art.

## Candidate packs

All of these were looked up on the public Roblox asset details endpoint on 2026-12-03: each is a free
Model (public domain flag set) with the creator shown. Listings change. **Check the listing before
use**: that it is still free, still by that creator, and what the description says about credit. VFX
Auras says "credit me" on its listing.

| pack | creator | asset id | what is inside (from our offline read or the listing) | status |
|---|---|---|---|---|
| Wind VFX Pack | cchimpkinn | 88348191251190 | 47 MeshParts plus wind beams and emitters; spiral and gust shapes | check the listing before use |
| VFX PACK | Euphoric Games Community (group) | 112672322113504 | general combat effects | check the listing before use |
| Yona VFX Pack | horte132 | 18170940328 | bolts, hits, sparks, smoke with flipbooks; the source of most values in [layers.md](layers.md) | check the listing before use |
| VFX Auras | nico_pi31 | 14628750884 | charge auras for the caster | creator asks for credit |
| Wind VFX | mrsquiggly9 | 122486229235935 | charge, wind, smoke, crescent and dust effects; used in the README wind clip | check the listing before use |
| Wind Breathing VFX | dragonquest51 | 6942606939 | a wind storm and wind forms; its spinning meshes need the stripped script, so hide them; used in the README wind clip | check the listing before use |
| FlipBook Particle Pack! | OThePrinceOfDarkness | 10546526860 | flipbook smoke and fire; ships 6 scripts, strip them | check the listing before use |

To find more: search the Creator Store (Toolbox, Models) for "VFX pack", "impact", "wind vfx", "slash
vfx", "aura". Prefer packs whose preview shows the effect next to an avatar, with textured emitters and
beams. Skip packs that are mostly Neon parts or that need a paid plugin to play.

## Open-source crater and debris

- `examples/GroundContact.luau` in this repo (MIT): crater ring of flat slabs, cracks that grow over the
  real ground, debris that arcs and lands. All raycast against your stage.
- Rock Module V1.0 ("Modular Rock System") by LxckyDev, Creator Store 18226131230, DevForum topic
  3041562, whose post says it "can be used for VFX/Effects in your games": a crater ring of tilted rocks
  and an explosion of flying rocks. The README wind clip uses it for its crater and rocks.
- Bezier Debris / DebrisModule by UnseenFilm, Creator Store 131611036977182 (public domain flag not
  set; the listing points to the DevForum post), DevForum topic 4755754, whose post says "credit me":
  debris on bezier arcs with dust puffs where it lands. The README wind clip uses it for the landing
  dust. Credit the author if you use it.
- Both are code, so the strip-every-script rule below does not apply to them the same way: read the whole module
  first, as with any code you require, and change only what you need (the README clip moved only their
  clocks onto its own world clock so slowed capture retimes them correctly).
- klimbu2306/Medieval-Battlegrounds-Game, file `ClientScripts/FX/Crater.luau` (MIT licence on the
  repo, checked 2026-12-03): a 16-piece raycast crater ring with tweens. We read its code; we have not
  run it. It expects `ReplicatedStorage.Assets.Fireball`, `workspace.Map` and `workspace.FX`, so adapt
  those paths. Check the repo before use.
- To find others: search GitHub code for `crater` with language Luau, and only take code from a repo
  with an explicit licence (MIT, Apache 2.0, BSD). Most game repos have no licence, which means no right
  to copy. Read the whole module before you require it.

## Get the pack file without running anything

1. In Studio, open an empty place. Insert the pack from the Toolbox while in Edit mode (scripts do not run
   in Edit mode). Select the inserted model and use Save to File to write a `.rbxm`. Close the place
   without saving and without pressing Play.
2. Read it offline, with networking denied, with both readers:

```
sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  /usr/bin/python3 -I scripts/pack-inspect/rbxm_vfx_manifest.py out/ pack.rbxm
sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  lune run scripts/pack-inspect/lune_vfx_dump.luau out/ pack.rbxm
python3 -I scripts/pack-inspect/recipe_tables.py out/ out/ out/tables/
```

The Python reader is standard library only and never executes anything from the file. It writes a JSON
manifest of every ParticleEmitter, Beam, Trail, light, mesh and attachment with its decoded properties
and attributes, and saves every script's source as `.luau.txt` for reading. `recipe_tables.py`
cross-checks the two readers and prints per-class tables (Brightness, LightEmission, ZOffset, flipbooks,
beam curves). If the two readers disagree, trust neither until you know why.

## Security check on bundled scripts

Free packs sometimes carry scripts: some harmless (a demo loop), some not (a backdoor that loads remote
code or hands out admin). Before you import a pack, run this on the saved script sources and read every
hit:

```
grep -n -E 'require|loadstring|getfenv|setfenv|getgenv|getrenv|shared|_G|[Hh]ttp|webhook|MarketplaceService|TeleportService|InsertService|LoadAsset|GetObjects|DataStore|MessagingService|RemoteEvent|RemoteFunction|FireServer|FireClient|FireAllClients|InvokeServer|InvokeClient|PostAsync|GetAsync|RequestAsync|ServerScriptService|PlayerAdded|Kick|string\.(char|byte|reverse)|\\[0-9]{2,3}|\\x[0-9a-fA-F]{2}|\\u\{' <out_dir>/*.luau.txt
```

It flags remote code loading (`require` by id, `loadstring`), environment tricks, HTTP and webhooks,
purchase and teleport prompts, asset insertion, data stores, remotes, player joins and kicks, and
escaped or reversed strings used to hide any of these. A hit is not proof of a backdoor, but a pack
that needs any of these to show particles is not one to use.

Whatever the grep says, use the art only:

- Delete every `Script`, `LocalScript` and `ModuleScript` from the pack after import.
- Set every effect part `Anchored = true`, `CanCollide = false`, `CanQuery = false`, `CanTouch = false`,
  `CastShadow = false`.
- Some packs store `Transparency` above 1 on hidden parts; clamp it to 1.
- Keep emitter, beam and trail settings exactly as the artist made them. Change only placement, scale
  (scale the whole effect, not single curves), timing and `TimeScale`.

## Credit

When you publish a game or video that uses a pack, credit the creator the way the listing asks. This
repo includes no pack files and no pack art; only the ids above.
