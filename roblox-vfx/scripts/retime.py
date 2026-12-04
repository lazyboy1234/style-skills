#!/usr/bin/env python3
"""Turn a slowed Studio viewport recording into a real-speed 60 fps clip, cropped to 16:9 and trimmed on a black marker.

    python3 retime.py RAW.mov OUT.mp4 --slow 0.25 [--marker] [--len 4.67] [--crop auto|W:H:X:Y]
                      [--skip-left N] [--scale 1920x1080] [--fps 60] [--crf 14]

--slow is the game speed during the recording. If the effect was played at quarter speed
(every tween time, wait and emitter TimeScale multiplied by 4, or 0.25), pass --slow 0.25 and the
clip is sped back up with setpts=PTS*0.25, then resampled to --fps.

--marker trims the clip to start on the first frame after a black marker: a run of 3 or more
frames whose mean luma is under 3 (set Lighting.ExposureCompensation to -5 for a few frames
right before frame 0 of the effect). Without a marker the clip starts at the first frame.

--crop auto keeps the full height and the widest centred 16:9 box, after dropping --skip-left
pixels on the left (default 0). Use it only when your capture has a strip of window beside the
viewport, and measure N on your own frame; there is no value that fits every setup. W:H:X:Y crops
exactly.

--scale resizes with lanczos (default 1920x1080; pass "none" to keep the cropped size).
Prints one JSON line: input size, crop, marker frame, output frames and duration.
Needs ffmpeg and ffprobe on PATH (or FFMPEG / FFPROBE), numpy.
"""
import argparse
import json
import os
import subprocess
import sys

try:
    import numpy as np
except ImportError as _e:  # --help still works without them
    _MISSING = _e
else:
    _MISSING = None

FFMPEG = os.environ.get("FFMPEG", "ffmpeg")
FFPROBE = os.environ.get("FFPROBE", "ffprobe")


def size(path):
    r = subprocess.run([FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0", path],
                       capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"ffprobe failed: {r.stderr.strip()}")
    w, h = r.stdout.strip().split(",")[:2]
    return int(w), int(h)


def lumas(path, vf):
    b = subprocess.run([FFMPEG, "-nostdin", "-v", "error", "-i", path, "-vf", vf + ",scale=160:90,format=gray", "-f", "rawvideo", "-"],
                       capture_output=True).stdout
    return np.frombuffer(b, np.uint8).reshape(-1, 90, 160).mean(axis=(1, 2))


def main():
    p = argparse.ArgumentParser(description="Retime, crop and trim a slowed viewport capture (see module docstring).",
                                formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    p.add_argument("raw"); p.add_argument("out")
    p.add_argument("--slow", type=float, default=1.0, help="game speed during capture, e.g. 0.25 (default 1, no retime)")
    p.add_argument("--fps", type=int, default=60)
    p.add_argument("--marker", action="store_true", help="start on the first frame after a black marker")
    p.add_argument("--marker-frames", type=int, default=3, help="frames under luma 3 that count as a marker (default 3)")
    p.add_argument("--len", type=float, help="output length in seconds (default: to the end)")
    p.add_argument("--crop", default="auto", help="auto, none or W:H:X:Y")
    p.add_argument("--skip-left", type=int, default=0, help="pixels to drop on the left before an auto crop")
    p.add_argument("--scale", default="1920x1080", help="WxH or none")
    p.add_argument("--crf", type=int, default=14)
    a = p.parse_args()
    if _MISSING:
        print(f"missing Python package ({_MISSING.name}): pip install numpy pillow", file=sys.stderr); sys.exit(2)
    if not os.path.isfile(a.raw):
        print(f"no such file: {a.raw}", file=sys.stderr); sys.exit(2)
    w, h = size(a.raw)
    if a.crop == "auto":
        aw = w - a.skip_left
        cw = min(aw, int(h * 16 / 9)) // 2 * 2; ch = min(h, int(cw * 9 / 16)) // 2 * 2
        crop = f"{cw}:{ch}:{a.skip_left + (aw - cw) // 2}:{(h - ch) // 2}"
    elif a.crop == "none":
        crop = None
    else:
        crop = a.crop
    chain = [f"setpts=PTS*{a.slow}", f"fps={a.fps}"]
    if crop:
        chain.append(f"crop={crop}")
    base = ",".join(chain)
    start = 0
    if a.marker:
        y = lumas(a.raw, base)
        run, start = 0, None
        for i, v in enumerate(y):
            if v < 3:
                run += 1
            else:
                if run >= a.marker_frames:
                    start = i; break
                run = 0
        if start is None:
            print("no black marker found; nothing written", file=sys.stderr); sys.exit(1)
    vf = base + f",trim=start_frame={start}" + (f":end_frame={start + round(a.len * a.fps)}" if a.len else "") + ",setpts=PTS-STARTPTS"
    if a.scale != "none":
        sw, sh = a.scale.lower().split("x")
        vf += f",scale={sw}:{sh}:flags=lanczos"
    vf += ",format=yuv420p"
    r = subprocess.run([FFMPEG, "-nostdin", "-v", "error", "-y", "-i", a.raw, "-an", "-vf", vf, "-r", str(a.fps), "-c:v", "libx264",
                        "-crf", str(a.crf), "-preset", "slow", a.out])
    if r.returncode:
        sys.exit(2)
    n = subprocess.run([FFPROBE, "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries", "stream=nb_read_frames,width,height",
                        "-of", "csv=p=0", a.out], capture_output=True, text=True).stdout.strip().split(",")
    print(json.dumps({"in": f"{w}x{h}", "crop": crop, "slow": a.slow, "marker_frame": start if a.marker else None,
                      "out": f"{n[0]}x{n[1]}", "frames": int(n[2]), "seconds": round(int(n[2]) / a.fps, 3)}))


if __name__ == "__main__":
    main()
