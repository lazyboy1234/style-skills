#!/usr/bin/env python3
"""Editorial fix: scale the brightness of the one peak frame so it lands on a target ratio over rest.

    python3 peak_trim.py IN.mp4 OUT.mp4 [--target 2.85] [--window 1.5:2.0] [--frame N] [--rest-seconds 0.28]

This is a grade on a single frame, done after capture. It does not change the game. Use it only
when the in-engine peak is close (for example 2.3x or 3.4x against the 2.6 to 3x band) and say in
your proof notes that the peak was trimmed, with the before and after numbers this tool prints.
If the in-engine peak is far off, fix the timeline grade instead (references/timing.md).

The peak frame is the brightest frame inside --window (seconds, default 1.5:2.0) unless --frame
gives it. Its RGB is multiplied by k with ffmpeg colorchannelmixer on that frame only; k is
refined up to 4 times until the measured ratio is within 0.08 of --target. Every other frame is
re-encoded but not graded; the largest luma change on any other frame is printed so you can
check that nothing else moved. The audio track, if there is one, is copied through unchanged.

Side effect you must also disclose: scaling the peak frame down also lowers its white share (the
share of pixels at 250 or more that luma_gate.py's no-white-out gate counts), often to 0, because
every pixel is multiplied by k < 1. The tool prints the white share before and after, so a
white-out gate that passes only after the trim is reported as trimmed, not as passed in engine.

Prints one JSON line. Needs ffmpeg on PATH (or FFMPEG), numpy.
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


def decode(path):
    b = subprocess.run([FFMPEG, "-nostdin", "-v", "error", "-i", path, "-vf", "scale=320:180,format=rgb24", "-f", "rawvideo", "-"],
                       capture_output=True).stdout
    return np.frombuffer(b, np.uint8).reshape(-1, 180, 320, 3)


def luma(path):
    f = decode(path).astype(np.float32)
    return (0.2126 * f[..., 0] + 0.7152 * f[..., 1] + 0.0722 * f[..., 2]).mean(axis=(1, 2))


def white_share(path, n):
    """Share of pixels at 250 or more in any channel on frame n (same measure as luma_gate.py)."""
    return float((decode(path)[n].max(axis=2) >= 250).mean())


def fps_of(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=avg_frame_rate", "-of", "csv=p=0", path],
                       capture_output=True, text=True).stdout.strip()
    n, d = r.split("/")
    return float(n) / float(d or 1)


def main():
    p = argparse.ArgumentParser(description="One-frame peak trim (see module docstring).",
                                formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    p.add_argument("src"); p.add_argument("out")
    p.add_argument("--target", type=float, default=2.85)
    p.add_argument("--window", default="1.5:2.0", help="search window in seconds, A:B")
    p.add_argument("--frame", type=int, help="peak frame index (skips the search)")
    p.add_argument("--rest-seconds", type=float, default=0.28)
    p.add_argument("--crf", type=int, default=16)
    a = p.parse_args()
    if _MISSING:
        print(f"missing Python package ({_MISSING.name}): pip install numpy pillow", file=sys.stderr); sys.exit(2)
    if not os.path.isfile(a.src):
        print(f"no such file: {a.src}", file=sys.stderr); sys.exit(2)
    fps = fps_of(a.src)
    y0 = luma(a.src)
    rest = float(np.median(y0[:max(1, round(a.rest_seconds * fps))]))
    if a.frame is None:
        lo, hi = [round(float(v) * fps) for v in a.window.split(":")]
        F = lo + int(np.argmax(y0[lo:hi]))
    else:
        F = a.frame
    r0 = float(y0[F] / rest)
    k = a.target / r0
    r1, y1 = r0, y0
    for _ in range(4):
        vf = f"format=gbrp,colorchannelmixer=rr={k:.4f}:gg={k:.4f}:bb={k:.4f}:enable='eq(n\\,{F})',format=yuv420p"
        subprocess.run([FFMPEG, "-nostdin", "-v", "error", "-y", "-i", a.src, "-vf", vf, "-c:v", "libx264", "-crf", str(a.crf),
                        "-preset", "slow", "-r", f"{fps:g}", "-map", "0:v:0", "-map", "0:a?", "-c:a", "copy", a.out], check=True)
        y1 = luma(a.out); r1 = float(y1[F] / rest)
        if abs(r1 - a.target) < 0.08:
            break
        k *= a.target / r1
    n = min(len(y0), len(y1))
    others = float(np.abs(np.delete(y1[:n], F) - np.delete(y0[:n], F)).max())
    print(json.dumps({"frame": F, "t": round(F / fps, 3), "rest_luma": round(rest, 1), "before_ratio": round(r0, 2),
                      "after_ratio": round(r1, 2), "gain": round(k, 3), "max_luma_change_other_frames": round(others, 2),
                      "white_share_before": round(white_share(a.src, F), 3), "white_share_after": round(white_share(a.out, F), 3),
                      "frames": len(y1)}))


if __name__ == "__main__":
    main()
