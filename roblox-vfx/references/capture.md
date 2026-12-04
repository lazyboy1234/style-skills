# Capture: record the Studio viewport cleanly

Goal: a real-speed 60 fps clip of the effect at the viewport's native resolution, with no cursor,
no UI and no dropped beats. Proof tools only measure what was recorded, so bad capture means bad proof.

## Plan

1. Play the timeline slowed, at quarter speed (every wait and tween times 4, emitter `TimeScale = 0.25`,
   animation speed 0.25). At full speed most capture paths drop frames, and a one-frame peak is easy
   to lose.
2. Put a black marker right before frame 0: `Hit.new{ speed = 0.25, marker = 4 }` in
   [HitTimeline.luau](../examples/HitTimeline.luau) drops the exposure by 5 stops for enough rendered
   frames to leave 4 black frames after the 4x retime, then restores it and starts the timeline on the
   next frame. If you make the marker yourself instead, restore the exposure before `play()`, or the
   timeline reads the dark value as its base. The retime tool trims on it.
3. Record the Studio window at native pixels.
4. Crop to the 3D viewport, speed it back up 4x, resample to 60 fps, trim on the marker.

## macOS: ScreenCaptureKit window capture (scripts/wincap.swift)

```
swiftc -O scripts/wincap.swift -o wincap
./wincap --list "Roblox Studio"      # window id, app, size in points, title
./wincap <windowID> 20 raw.mov       # record that window for 20 s
```

It records one window at its real pixel size (points times the display scale, so a Retina window is
recorded at 2x), with no cursor, at up to 60 frames per second, and it keeps recording while other
windows cover it. Only complete frames are written: when nothing in the window changes, no frame is
written, so the file has a variable frame rate. That is fine, because `retime.py` resamples by
timestamp. Needs macOS 13 or later and Screen Recording permission for the terminal that runs it.
Our test: a 2 s recording of a 960x540-point window gave 118 frames at 1920x1080. We have not yet
run this copy on a Studio effect.

## Any platform: a generic fallback

- OBS Studio: a Window Capture source on the Studio window, cursor capture off, canvas and output at
  the window's native size, 60 fps, a high bitrate or lossless (CQP 12 to 16). Record to `.mkv` or `.mov`.
- ffmpeg directly: `-f avfoundation` (macOS), `-f gdigrab -i title="..."` (Windows) or `-f x11grab`
  (Linux) at `-framerate 60`, then crop.
- Studio's own video capture works, but its frame rate drops with load and its size is capped by the
  window; check the frame count before trusting it.

Whatever you use, check the raw file: `ffprobe` the frame rate and frame count, and look at the frames
around the peak. A dropped frame at the peak is the most common silent failure.

## Retime, crop, trim (scripts/retime.py)

```
python3 scripts/retime.py raw.mov clip.mp4 --slow 0.25 --marker --len 4.67 --scale none
```

Add `--crop W:H:X:Y` (or `--skip-left N`) only when the capture has window chrome beside the viewport.

- `--slow 0.25` speeds the recording back to real time with `setpts=PTS*0.25`, then resamples to 60 fps.
- `--crop auto` (the default) keeps the widest centred 16:9 box. Use `--crop W:H:X:Y` when you know
  the exact viewport box. `--skip-left N` drops a strip of N pixels on the left first; use it only when
  your capture has one (a docked panel or the menu button area), and measure N on your own frame.
  There is no right value for everyone.
- `--scale` resizes with lanczos (default 1920x1080, `none` keeps the cropped size). Scale down, not up,
  when you can.
- `--marker` starts the clip on the first frame after 3 or more frames with mean luma under 3.

Our run, with exactly the command above: a 1520x768 Studio capture at about 15 frames per second of a
quarter-speed effect became 280 frames (4.667 s) of 1364x766 at 60 fps (auto crop 1364:766:78:1),
trimmed on the marker at frame 13. That capture had no strip to skip.
