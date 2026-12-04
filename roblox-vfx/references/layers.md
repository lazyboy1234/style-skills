# Layers: what a finished hit is made of

A good hit is 5 to 8 layers, each doing one job, stacked front to back. These values were measured
from complete free packs (read offline with `scripts/pack-inspect/`), not invented. Every property
name below was checked against the Roblox API dump.

## The layers, back to front

| layer | Roblox objects | job |
|---|---|---|
| dark backing | `ParticleEmitter` copy, `Color` black, `LightEmission = 0`, `ZOffset = -1` | gives additive light something to glow against, so bright layers do not wash into grey |
| smoke and dust | `ParticleEmitter` with a flipbook (`FlipbookLayout = Grid4x4` or `Grid8x8`, `FlipbookMode = OneShot`) | volume, follow-through, the darker ending |
| ground contact | raycast parts: crater slabs, cracks, rocks (`examples/GroundContact.luau`) | ties the hit to the floor; cracks and slabs sit on and tilt with the real surface |
| core energy | the pack's main burst, pillar, slash or wind `ParticleEmitter`s and `Beam`s | the shape of the move |
| sparks | `ParticleEmitter` with `Orientation = VelocityParallel`, `Squash`, `Acceleration`, `Drag` | speed and arcs |
| flare | one big soft `ParticleEmitter` at the centre, `ZOffset` about 10 | the bright point the eye locks on |
| real light | `PointLight` or `SpotLight` inside the blast, `Shadows = true` | lights the caster, target and floor, so the effect belongs to the scene |
| 2D streaks | a `ScreenGui` with a few `ImageLabel`s for 2 or 3 frames on the hit | the drawn anime accent; removed after hit-stop |

## Measured pack values

Texture carries the art. In the packs we read, `Color` stays white (or near white) on almost every
emitter and the hue lives in the texture. `LightInfluence = 0` on energy so scene light does not dim it.

| property | bolts and slashes | hits and sparks | rings | smoke |
|---|---|---|---|---|
| `Brightness` | 15 to 20 | 5 to 10 | 1 to 2 | 0.6 to 1.7 |
| `LightEmission` | 1 | 1 | 1 | 0 to 0.2 |
| `ZOffset` | 2.7 to 3.9 | hit 4, sparks 2 | | -0.04 (dark backing -1, flare 10) |

- Bursts use `Enabled = false` and are fired with `ParticleEmitter:Emit(count)`. Packs often store the
  count in an `EmitCount` attribute; read it with `GetAttribute("EmitCount")`. `Emit()` with no count
  emits 16.
- Life arcs: `Transparency` starts at 1, reaches 0 by 3 to 10 % of the lifetime, holds, then fades.
  `Size` punches up early and eases out.
- Sparks: `Orientation = VelocityParallel`, `Size` from about 0.87 to 0, `Acceleration = (0, -10, 0)`,
  `Drag = 5`, `SpreadAngle` about 100, `Lifetime` 0.5 to 1.
- Smoke burst: very high `Speed` (about 169) with high `Drag` (about 10), so it bursts out and stops dead.
- Ground rings: `Orientation = VelocityPerpendicular`, so the flat sprite lies on the floor.
- Wind-pack beams: `Width0 = 0` to `Width1` 3 to 20, `Segments = 20`, `CurveSize0 = 10`, `CurveSize1 = 0`,
  `TextureMode = Stretch`, `Transparency` 1 to 0.78 to 1 along the beam, `LightInfluence = 1`.
- A round arc from a beam: `CurveSize0` and `CurveSize1` of 4/3 times half the gap between the two
  attachments gives a close match to a half circle.
- Pack parts: `Anchored = true`, `CanCollide`, `CanQuery` and `CanTouch` false, `CastShadow = false`.
  `CanQuery = false` matters: it stops your own effect parts from blocking the ground raycasts.

## Ground contact rules

- Cast a ray down onto the real stage for every mark: `workspace:Raycast(origin, direction, params)` with
  `RaycastParams.FilterType = Enum.RaycastFilterType.Include` and only the stage in
  `FilterDescendantsInstances`. Use the hit's `Position` and `Normal`.
- Build each mark's CFrame from the normal (`CFrame.fromMatrix(pos, right, normal)`) so it tilts with
  the slope. Lay crack segments between two ground points with `CFrame.lookAt(mid, b, normal)`.
- Crater: a double ring of 16 flat slabs, each `2 * pi * r / 16` long, outer edge tilted up, popping up
  from under the floor in about 0.08 s. Skip slabs where the ray finds no ground. Heal after 2 to 3 s.
- Cracks: long, thin and dark (`Transparency = 0`), starting at the crater rim and growing outward over
  about 0.3 s. A `Beam` crack works too, but its default `Transparency` is 0.5 and a soft striped texture
  reads as a glow, not a crack: set it to `NumberSequence.new(0)` and use a hard-edged texture.
- Debris: flat rocks on arcs (gravity each frame), a ray along each frame's motion to find the landing,
  then set on the surface on their flat side.
- Nothing upright. No spike crowns, no standing shards, no cones of rock. Flat broken plates and long
  cracks read as force going into the ground; upright spikes read as a toy.
- Every mark is born on camera. Fire ground contact on the hit's beat signal, and make sure the turf
  is whole on the frame the ground shot starts.

## What cheap looks like

- `Neon` blocks as bolts, perfect circles, static props that pop in and out.
- Everything on the same timing, every layer starting and ending together.
- Screen-wide noise or flashing that covers the character.
- Additive white with no dark backing: the frame turns milky grey instead of bright.
- Soft effects (glows, smoke, shockwaves) built from scaled spheres, cylinders or plain parts. Use a
  pack's textured emitters for anything soft.
- A white-out frame instead of a real one-frame peak.

## Composition

- Keep the caster visible, in the lower middle third.
- A cross structure: one strong vertical (pillar, caster) against one strong horizontal (ground ring, slab
  line).
- Value before hue: about 70 % dark, 20 % mid, 10 % bright. The bright 10 % is the hit.
- Three depths: something in front of the caster, the caster and effect, and the set behind.
- Motion order: in (the charge pulls toward the caster), out (the burst), then down and out (debris,
  dust, cracks).
