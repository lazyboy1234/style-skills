# Staging: give the hit a moment to happen in

The same effect looks cheap on a grey dummy in a lit baseplate and expensive on a caster who winds
up, a target who takes it, a dark set and a camera that moves. Staging is most of the difference.

## The cast

- **An animated caster.** A real rig with a wind-up pose, a release and a follow-through. Load the
  animations with `Animator:LoadAnimation` and play them on the timeline's beats
  (`AnimationTrack:Play`, `AnimationTrack:AdjustSpeed` for slowed recording and hit-stop). Even a
  simple three-key pose (crouch, lean back, thrust) beats a T-pose.
- **A target that reacts.** A second rig that flinches or is knocked back on the hit frame, then
  settles. Without a reaction nothing was hit.
- **Never** a grey dummy, a static rig in its default pose, or a target that stays perfectly still.

## The set

- **Dark.** The effect is the light. Low `Lighting.Brightness`, a low `Lighting.ExposureCompensation`
  base, a night or dusk sky, dark ground materials. A bright daylight baseplate leaves no room for a
  dark gap or a peak (see [timing.md](timing.md)).
- **Textured ground** with some relief (slabs, steps, a slope). Flat smooth floors make raycast ground
  contact look like decals. Uneven ground is where `GroundContact.luau` pays off.
- **Something behind**: pillars, ruins, cliffs, a horizon. Three depths: foreground, the action, the
  background.
- **A moon or rim light** that separates the characters from the set before the effect starts.

## The camera

Set `Camera.CameraType = Enum.CameraType.Scriptable` and drive `Camera.CFrame` and
`Camera.FieldOfView` from the timeline.

| beat | camera |
|---|---|
| rest | three-quarter view, both characters in frame, caster in the lower middle third, FOV about 62 |
| charge | slow push-in toward the caster, FOV down to about 52 |
| hit | snap close on the target on the peak frame, FOV about 44 |
| hit-stop | frozen |
| shake | 0.3 to 0.4 s of decaying noise shake (`math.noise`, amplitude times (1 - t/d)^2) |
| hold | pull back wide to show the whole blast and the ground marks, FOV about 66 |
| ending | settle off axis, a little lower, so the last frame reads as aftermath |

Tween a `CFrameValue` and a `NumberValue` rather than the camera itself, and set the camera from them
every `RenderStepped` with the shake offset multiplied on top. Tweens and shake then never fight.

**Never** a static camera on a static wide shot for the whole effect. Never a camera so close that the
caster leaves the frame on the hit: the viewer must see who did it.

## Before you record

- Hide the Studio UI that can leak into the viewport (selection boxes, the 3D grid, plugin widgets).
- Run once at full speed and watch it. Then run at quarter speed for the recording (timeline times 4,
  emitters `TimeScale = 0.25`), with a black marker right before frame 0 (see [capture.md](capture.md)).
- Reset the scene between takes: no leftover debris, cracks or smoke from the last run. The turf
  must be whole on the first frame.
