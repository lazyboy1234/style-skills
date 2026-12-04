# Proof: measure the exported clip, then look beside the reference

"Looks good" is not proof. A hit is done when the exported clip passes the brightness gates and a
beat-by-beat side by side against the reference shows no gap you cannot name. Measure the file you
will ship, not a preview and not the Studio viewport.

## 1. Brightness-curve gates (scripts/luma_gate.py)

```
python3 scripts/luma_gate.py clip.mp4 --ref reference.mp4 --json luma.json --plot luma.png
```

Every frame is decoded at 320 px wide and its mean luma taken. Rest is the median of the first 0.28 s,
so start the clip on the resting set. The tool prints a table with a PASS or DIFF per gate and exits 1
if any gate is DIFF.

| gate | band | why |
|---|---|---|
| dark gap length | 0.2 to 0.4 s below rest | the contrast that makes the peak read |
| dark gap depth | mean under 0.8x | a gap that is only slightly darker does nothing |
| pre-flash | 1.3x to 1.9x | the commit before the gap |
| peak brightness | 2.6x to 3x | bright enough to land, not a white-out |
| peak is one frame | at most 2 frames within 10 % of the peak | a long peak reads as a flash bang |
| hit-stop | 0.05 to 0.1 s of near-frozen frames after the peak | the freeze that sells weight |
| hold | 1.0 to 1.2 s with the 7-frame smoothed ratio at or above 1.5x | long enough to read |
| darker ending | last 12 frames under 0.9x (target about 0.47x) | the aftermath |
| no white-out | at most 35 % of pixels at full white on the peak frame | the effect stays visible |

With `--ref`, the reference is measured the same way and printed beside ours, and three more gates
compare to it: coverage at the peak, coverage in the hold (share of pixels that changed from the
resting frame, a rough size check) and wind-up length, each PASS within 25 % of the reference. It also
prints the mean hue per phase (charge, peak, hold, end).

The hit-stop gate scales every frame to the same mean brightness before it compares frames, so a grade
change alone does not count as motion. If your camera shakes during the hit-stop the freeze will not
be found; that is a real problem with the shot, not with the tool.

The white-share gate only counts pixels at full white. A flat grey-white wash over the whole frame
passes it and still hides the effect (we had one: white share 0.0, but the peak frame was a grey
wash). The pairs sheet in step 3 is where you catch that.

Rest is the median of the first 0.28 s. If that stretch is near black (a fade in or a title card), the
tool says so and exits 2 instead of printing meaningless ratios; trim the clip or pass `--rest-start`.

All bands are flags (`--peak-min`, `--hold-max` and so on). Change them only to match a measured
reference, never to make a failing clip pass.

### A fix that is allowed: one-frame peak trim

If the in-engine peak lands close but outside the band (2.3x or 3.4x), `scripts/peak_trim.py` scales the
brightness of that one frame to a target and leaves every other frame alone:

```
python3 scripts/peak_trim.py clip.mp4 clip_trim.mp4 --target 2.85
```

It prints the before and after ratio, the largest change on any other frame (re-encoding moves
other frames by about 1 luma step) and the white share of the peak frame before and after. The audio
track is copied through unchanged. Scaling the frame down also lowers its white share, often to 0, so a
clip whose white-out gate passes only after the trim must be reported as trimmed. Our run on an earlier wind
take (not the pack-built clip in the README): peak 3.32x to 2.82x, white share 0.371 to 0.0, other frames moved at most 1.31 luma steps, audio
kept. It is an editorial grade, so say so in your notes with both numbers. If the peak is far off, fix
the timeline instead.

## 2. Beat sheet (scripts/beat_sheet.py)

```
python3 scripts/beat_sheet.py clip.mp4 beats.jpg --auto luma.json
```

Twelve labelled frames picked from the measured curve: rest, charge, pre-flash, dark gap, peak, hit-stop,
hold, hold end, decay, end. Each tile shows its time and brightness ratio. Use `--beats "t:label,..."`
for your own picks.

## 3. Beat by beat beside the reference (scripts/pairs.py)

```
python3 scripts/pairs.py pairs.jpg --ref reference.mp4 --ours clip.mp4 \
  --beats "1.10:1.41:pre-flash,1.30:1.60:dark gap,1.42:1.75:peak,2.6:2.9:hold end,3.9:4.5:end" \
  --md verdict.md
```

Line the beats up by event, not by clock time. Tiles are 1280 px wide by default, close to full size;
never judge from thumbnails. `--md` writes a table skeleton. Fill it in by eye, row by row:

| beat | reference shows | ours shows | verdict |
|---|---|---|---|
| peak | white core about 3 avatar heights tall, floor lit, caster readable | core 2 heights, floor dark | DIFF: core smaller, no floor light |

Write PASS only when nothing you can name is different. A DIFF is fine to ship as long as it is written
down; it is never fine to hide.

## 4. Density and size against the avatar (scripts/scale_gate.py)

The most common gap is not timing but density: the reference fills a bigger area with more layers.
Measure it against the character, because the two clips are filmed at different distances.

```
python3 scripts/scale_gate.py scale.png \
  --ref reference.mp4 --ref-t 1.45 --ref-feet 640,610 --ref-height 120 \
  --ours clip.mp4 --our-t 1.78 --our-feet 700,690 --our-height 95
```

Give the frame time, the avatar's feet pixel and its height in pixels for each clip. Both are scaled so
the avatar is 50 px tall and cropped to the same box, with tick marks every avatar height. Then write
down, for each layer: how many avatar heights tall and wide it is, how many debris pieces and sparks are
inside the box, and where the brightest area sits relative to the body. Match those, layer by layer.

## Done means

- `luma_gate.py` passes every gate on the exported file, or each DIFF is written down with the number.
- The pairs sheet has a filled PASS/DIFF row for every beat.
- The scale check lists each layer's size and count next to the reference.
- No spike crowns, no white-out frames, no grey dummy, no static camera, no floating cracks.
