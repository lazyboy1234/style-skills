# Camera v4: eased push and settle by default

Pro fan edits (FicTic, Clinjo's recreation) never leave a hold dead still and never shake on every beat.
v4 makes that the default; nothing has to be written in the EDL.

## Default (`auto_camera`, on in v4 when no `camera` json is given)

- Every shot longer than `min_hold` (0.6 s) gets a slow push: zoom of `rate` x duration (3% per second,
  capped at `max` 10%), eased `in_out_cubic` over the whole shot, so it starts and lands without a jerk.
- Directions alternate in, out, in, out across qualifying shots (push-out starts zoomed and settles to 1.0, so
  no frame edge ever shows). Force one with shot `"push_dir": "in" | "out" | "none"`; change speed with
  `"push_rate": 0.04`.
- Push centre: shot `push_c` or `place`, else [0.5, 0.45] (slightly above centre, where faces sit).
- Opening settle: the first `settle_dur` (0.5 s) of the edit starts `settle` (6%) zoomed in and eases out
  (`out_cubic`), the "camera finds the frame" open.
- Shots of 0.6 s and under (cut bursts) get no auto push: on fast cuts the cut is the motion.
- v3 `push` on a shot still adds on top; zoom punches, shake and geometry transitions add as before.

## Rules for the agent

- Shake (`shake` fx) only on impact accents (weight 3+ kicks, hits, the drop), never as decoration.
- Zoom punches (`zoom` fx) on kicks and hard words; keep 0.08 to 0.15 at 1080p.
- Behind/front layers follow the camera by default, so text behind a subject and lightning behind a body
  stay glued to the scene while it pushes; `over` text stays still unless `"follow_camera": true`.
- The matte is warped with exactly the same matrix as the picture (crop, flip, crop_keys, push, shake), so
  text behind the subject stays locked during the push (checked in the v4 build tests).
- Turn it off: `"auto_camera": false` (or give a `camera` json from motion.py, which replaces it).

## Tuning

| look | settings |
|---|---|
| calm hero hold (FicTic intro) | `rate` 0.02, `ease` in_out_sine |
| default | `rate` 0.03, in_out_cubic |
| hype verse | `rate` 0.04, `min_hold` 0.4 |
| payoff 4-8 beat hold | shot `push_dir: in`, `push_rate` 0.035, plus a deep_glow or eye layer |
