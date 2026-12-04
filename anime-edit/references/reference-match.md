# Reference-match mode (measure, match, compare)

Use this when the owner gives a reference edit (a pro fan edit, a top TikTok) and says "like this", "remake this" or "match the editing". This is the route Clinjo's Claude used to get 26 of 43 cuts within ±1 frame of a FicTic edit: download the reference, match every frame to the source, render, compare single frames, fix, repeat. The reference is the bar. Our own taste never is.

## 1. Measure first: `refmeasure.py`

```bash
uv run scripts/refmeasure.py REF.mp4 -o work/targets.json [--song SONG.wav]
```

You get cuts (flashes removed), cuts per second, a shot-length histogram (stutter < 0.27 s, beat 0.27-0.8, hold 0.8-2, hero > 2), the signed offset from each cut to the nearest kick, flashes, blur transitions, shake bursts, caption size from OCR (cap height as a % of H, coverage), and saturation, luma and shadow tint per shot. Copy these numbers into the plan as targets.

Measured on FicTic "The Big Three" (28.5 s, 1440x1600, 60 fps), 12 s on a Mac mini:
38 cuts, 1.33 cuts/s, median shot 0.60 s, 11 stutter / 18 beat / 8 hold / 2 hero shots, 1 flash, 21 blur transitions, 8 shake bursts, caption cap height median 4.4% of H (p90 7.4%, max 16.4%). The hand-labelled list has 37 cuts, and 31 of them match ours within 20 ms. The differences are the fire stutter at 10.2-10.6 s, which we count as cuts and the old list counted as flashes, and 3 soft cuts inside blur transitions.

How cuts are found: the score is half histogram difference and half pixel difference at 160x90. A cut is a local spike that is either over 0.35, or over 0.17 and at least 2x its local baseline + 0.08. Soft cuts between similar shots only reach 0.2-0.3, while their neighbours sit near 0.01. A brightness jump (> 40 luma) that returns to the same picture within 3 frames counts as a flash, not a cut. Cuts are at least 4 frames apart.

## 2. Match every frame: `refmatch.py`

```bash
uv run scripts/refmatch.py REF.mp4 --sources ep1.mp4 ep2.mp4 -o work/refedl.json [--song SONG.wav] [--thr 0.55]
uv run scripts/refmatch.py render work/refedl.json -o work/remake.mp4      # quick preview, no effects
```

1. **Bank**: each source is decoded once at 12 fps to 192x108 grey and cached in `work/refindex/<stem>-12fps.npy`. Features (32x18 grey + Sobel edges, zero-mean, unit norm) are built for 3 zooms x up to 3 horizontal positions, so zoomed or reframed shots still match. Portrait references get portrait crop candidates.
2. **Score**: all ref frames x all bank features in one matrix product.
3. **Segment**: ref cuts by frame difference. Inside a segment the source and time offset are the median of the per-frame hits (the continuity prior). Segments that continue the same source run (offset within 0.15 s) are merged, which also absorbs plates of 6 frames or fewer between them (impact frames, flashes). A segment where under 30% of frames clear `--thr` becomes a **plate** (`src = -1`: title cards, stock fire, solid colours).
4. **Crop box**: ECC affine (scale + translation) of the ref frame onto the matched source frame every 4th frame, then a 3-tap median. This gives `crop_keys: [[shot_frame, rx0, ry0, rx1, ry1], ...]` in source fractions, interpolated linearly.
5. **Refine**: at the source's native fps, the integer in-point offset (±12 frames) is chosen by mean correlation, using per-frame ECC crops and a 64x36-equivalent feature.

The output has `frames` (per ref frame: src, t, score, box), `shots` (v4 EDL shots with `clip`, `in`, `dur`, `speed`, `crop_keys`, `ref_t0`), `plates`, and `music.start` when `--song` is given. `render_edl.py` (M1) reads `crop_keys`. The preview renderer ignores effects.

**Done test (6 s self-made reference with known truth):** 94.2% of frames within ±1 frame (66.7% exact), all 4 cuts found within ±1 frame, crop box error median 0.003 (p90 0.12 on the pushing shot with a text overlay), 6 s total on the Mac. On the compare sheet, 4 of 5 pairs score SSIM 0.87-0.996. The 5th (0.565) is the shot with a text overlay and a push. See the v4 build tests.

Known limits: speed is constant (1.0) inside a shot, so a speed ramp shows up as a low score. Mirrored shots are not searched. Heavy grades lower scores, so lower `--thr` to 0.45. ECC drifts under big text overlays. A segment that starts on a held drawing can lock to the wrong drawing run (the 8-frame first piece of the test's push shot did). Anime holds a drawing for 2-3 frames, so "exact frame" is ambiguous on holds. The scorer also reports `within_1f_or_same_drawing`.

## 3. Compare single frames: `testframes.py`

```bash
uv run scripts/testframes.py REF.mp4 OURS.mp4 1.0 3.0 5.0 [--offset 0] -o work/compare.jpg
uv run scripts/testframes.py REF.mp4 OURS.mp4 --every 1.0 -o work/compare.jpg
```

Each row puts REF and OURS side by side with SSIM, luma, saturation and shadow tint for both, and turns red when SSIM < 0.5. Read the numbers: on a grade gap the shapes match but luma, saturation or shadow differ (in the test, sat 163 vs 94 showed the missing "punch" grade). Fix the biggest gap, rerender, compare again.

## 4. The loop the skill follows

measure (targets) → match (refedl) → render (render_edl with our effects layered on the matched cuts) → testframes at every cut and every effect peak → name each gap in plain words → fix only that piece → repeat. Stop when the owner's bar is met, not when our score says so.
