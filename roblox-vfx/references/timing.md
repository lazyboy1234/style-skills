# Timing: the shape of a hit

These numbers come from a frame-by-frame brightness study of a public Roblox VFX showcase (credited in
[sources.md](sources.md)), measured at 20 fps and checked again on our own 60 fps Studio captures.
Brightness means mean luma (BT.709 Y) of the whole frame. Every value is a ratio over the resting
frame, so it does not matter how bright your set is, only how the hit moves against it.

## The curve

| phase | when | brightness over rest | what the viewer sees |
|---|---|---|---|
| rest | 0 to 0.3 s | 1.0x | the set, the caster, the target. Nothing moves yet. |
| charge | about 1.1 s | 1.0x rising to about 1.1x, with pulses | an aura or swirl builds. Pulses come 0.5 s apart, then 0.2 s apart; each adds 5 to 15 %. |
| pre-flash | one or two frames | 1.3x to 1.9x (about 1.55x) | a short flare: the caster commits. |
| dark gap | 0.2 to 0.4 s | at or below rest (about 0.45x) | the set drops dark. This is what makes the peak feel bright. |
| peak | one frame (1/60 s) | 2.6x to 3x | the hit. Brightest frame of the clip, and only one frame. |
| after peak | within 0.1 s | 1.6x to 1.9x | the burst is still big but no longer blinding. |
| hit-stop | 0.05 to 0.1 s | holds | particles, animation and camera freeze. |
| shake | about 0.35 s | | camera shake that dies out: amplitude times (1 minus t over duration) squared. |
| hold | 1.0 to 1.2 s | above 1.5x, sagging to about 1.65x | the effect stays on screen long enough to read. |
| decay | 0.6 to 1.0 s | down to 1.0x | layers fade in order: light first, then the bright core, then smoke. |
| ending | to the end | under rest (about 0.47x) | the set ends darker than it started: smoke, scorch, cracks. |

About 90 % of the reference frames are white, grey and black. Color is used on the charge and the
marks left behind, not on the peak. The camera snaps close on the hit, pulls back to show the whole
blast, then settles off axis.

## Rules that follow from the curve

- One frame of peak. A peak that lasts 4 frames reads as a flash bang, not a hit. If the peak sits on
  more than 2 frames within 10 % of its value, shorten it.
- Do not white out the frame. At the peak, at most about a third of the pixels should be at full
  white (`luma_gate.py` reports this as the white share). A frame that is all white hides the effect.
  We do not use full-screen white impact frames at all.
- The dark gap is not optional. Without it the peak is only 1.5x to 2x brighter than what came just
  before, and the eye reads it as "a bit brighter".
- Anticipation: the charge accelerates. Pulses that come faster, a caster pose that winds back, an aura
  that tightens. Uniform timing is the most common cheap look.
- Hit-stop freezes everything that moves: `ParticleEmitter.TimeScale = 0`, `AnimationTrack:AdjustSpeed(0)`,
  and the camera holds. If the camera keeps shaking through the hit-stop, the freeze does not read (our
  measuring tool will also not see it, because the picture keeps moving).
- Hold long enough to read: 1.0 to 1.2 s above 1.5x. Shorter holds feel like a glitch; longer ones go stale.
- End darker than you started. The darker ending is what makes the hit feel like it cost something.

## Animation principles applied to particles

- Anticipation: the charge and the dark gap.
- Squash and stretch: `Orientation = VelocityParallel` plus `Squash` on sparks and streaks, so fast
  particles stretch along their motion.
- Follow-through: smoke and dust keep drifting after the core is gone; cracks keep growing for a
  moment after the hit.
- Timing: hit-stop 0.05 to 0.1 s; hold 1.0 to 1.2 s.
- Arcs: sparks and debris use `Acceleration` (gravity) plus `Drag` so they arc and slow down, never fly
  in straight lines forever.

## A timeline that hits the curve

`examples/HitTimeline.luau` drives the grade with these keys (seconds from the start, real speed):

```
rest 0 to 0.3, charge 0.3 to 1.4, pulses at 0.3, 0.75, 1.05, 1.25, 1.38
pre-flash 1.40, dark gap 1.45 to 1.75, HIT 1.75, hit-stop 0.07 s
hold to about 2.8, decay to about 3.2, ending 0.47x from about 4.15, length 4.6 s
```

Brightness is driven with `Lighting.ExposureCompensation = base + log2(gain)` (each step of 1 is
double or half the light), plus a little `ColorCorrectionEffect.Contrast` on the bright beats. The keys
are eased with `TweenService:GetValue(alpha, style, direction)`, so you can use the same easing names as
tweens. A real light inside the blast (a `PointLight` with shadows) does the rest; see [layers.md](layers.md).

The exposure curve is a starting point, not a measurement of your clip. Pack effects add their own light,
so always measure the exported clip ([proof.md](proof.md)) and adjust the keys until the gates pass.

## Recording slowed

Studio cannot record a 60 fps viewport reliably while an effect plays at full speed. Play the whole
timeline at quarter speed (every wait and tween times 4, every emitter `TimeScale = 0.25`), record it,
and speed the recording back up 4x with `scripts/retime.py --slow 0.25`. See [capture.md](capture.md).
