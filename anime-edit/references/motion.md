# Motion recipe: the camera follows the song

Owner 2026-12-02: "the effects seem weak comapred ot the audio movemenr wise". Video rule 49:
**Motion follows the song: measure energy and kick/snare onsets first and drive zoom punches, shake, rotation snaps
and whips from them where the shot supports it. Protect readable action and use the motion-vs-audio plot to diagnose the result.**

## 1. Measure the song window
```
uv run motion.py SONG --start S --dur D --cuts work/planned.json \
    [--beats work/beats.json --beats-song-time] [--drops 10.457,18.123] [--no-whip 11.65] \
    -o work/motion.json --plot work/motion.png
```
- Energy: RMS per frame, normalised 0..1; section energy smoothed over 1.5 s.
- Onsets per band: kick/bass under 150 Hz, snare 150 Hz to 5 kHz, hats over 6 kHz, each with a strength 0..1.
- Drops: the low band jumps 6 dB or more over the second before. Check them against your ears-free measurement of
  the bass stem; pass the real ones with `--drops` (the payoff bass return, the bass entry).
- Quiet stretches: energy under 0.25 for 1 s or more (try a gentle drift or hold framing).
- Songs with no real drums (pads, vocals, lo-fi): pass `--beats`. Even beats become kicks, odd beats snares, sized
  by spectral flux and energy. Without it the snare picker fires on every vocal syllable.
Look at the plot: energy curve, onset ticks, the camera curves under it.

## 2. What the engine writes (per frame, added to every shot)
| layer | size | shape |
|---|---|---|
| level L | gain x (0.2 + 1.4 x (0.5 section + 0.5 energy)^1.3) | everything below scales by L: gentle when quiet, hard when loud |
| drift and float | slow push per shot + handheld sines | gentle motion where it serves the image |
| kick | zoom +(0.02 + 0.07 x strength) x L, damped spring (tau 0.09 s), shake burst | every kick |
| snare | roll (0.3 + 1.2 x strength) x L degrees, alternating side, spring back | every snare |
| hat | micro zoom bump | texture only |
| cut transition | 4 frames out, 5 in: whip x 0.09 L, zoom 0.10 L or roll 2.6 L, rotating through the three | every cut not in `--no-whip` |
| drop | zoom +0.22 spring, heavy shake, roll 2.5 | each `--drops` time |
Output keys: `camera` {z, x, y, r, level}, `analysis` {energy, section, kicks, snares, hats, drops, quiet},
`whips`, and `ramps` (suggested speed ramps per shot: slow into the hit, fast out).

## 3. Wire it into the EDL
```
"camera": "work/motion.json", "camera_gain": 1.0..1.4, "shutter": 0.5, "motion_blur": true, "cover_cap": 1.18
```
- The renderer adds the camera to the shot's own push, fx zoom and shake, then adds a cover zoom so the frame edge
  never shows (capped by `cover_cap`).
- Motion blur: the warp is sampled across an open shutter (`shutter` 0.5 = 180 degrees), more samples when the
  frame moves further (`mb_samples` caps it: 6 full size, 4 preview). Fast whips smear like a real camera.
- Shake in fx is deterministic per frame, so motion blur samples it too.
- `camera_gain` scales the whole camera. 1.3 lifted mean motion from 0.38 to 0.40 widths/s on the Sukuna edit;
  `--sections` on motion.py lifts one section only (see Traps).

## 4. Prove it
```
uv run motioncheck.py OUT.mp4 REF1.mp4 REF2.mp4 --labels ours,ref1,ref2 -o work/motion_check.json --plot motion-vs-audio.png
```
Measured from the rendered file's own picture and sound (optical flow at 135x240, cut and flash frames skipped).
Reference values from the three JJK edits (measured 2026-12-02) are diagnostic guides. Judge holds and framing on their own frames:
| measure | Molob | Kuroroox | Noctryxae | bar |
|---|---|---|---|---|
| r (motion vs energy, 0.25 s smoothing) | +0.20 | +0.26 | +0.37 | 0.2 or more |
| onset lift (motion after onsets / mean) | 1.20 | 1.04 | 1.34 | over 1.0 |
| still frames | 3.9% | 4.1% | 10.2% | under 5% |
| mean speed (screen widths/s) | 0.50 | 0.70 | 0.38 | 0.35 or more |
A cut-only edit with no camera (Sukuna v1) measured r +0.32 but 37.7% still frames, onset lift 0.69 (motion fell on
the beats) and mean speed 0.19: correlation alone does not prove motion. Read all four numbers and look at the plot.

## Traps
- A verse that is loud in RMS but has no drums gets a small level L: on Sukuna v2 the verse moved 0.1 widths/s while
  the references pulse 0.5 to 1 on every beat. Read the plot per section and lift weak ones with
  `--sections sections.json` (`[{"t0": 0, "t1": 10.45, "gain": 2.2}]`): verse mean went 0.1 to 0.27, whole edit
  0.41 to 0.44 widths/s, r stayed in the reference band.
- Whips on every cut drowned the beat motion: whip size scales with L and quiet cuts get a small one.
- Effects like speed_lines and text_slam register as motion in optical flow; check the plot for a single spike
  that carries the r value.
- Zoom through a burned-in subtitle: a camera zoom-out can reveal subtitles cropped out at rest. Check holds.
