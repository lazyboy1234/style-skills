#!/usr/bin/env python3
"""Build a beat sheet: one labelled frame per beat of an effect, in a grid.

    python3 beat_sheet.py CLIP.mp4 OUT.jpg --beats "0.15:rest,1.41:pre-flash,1.55:dark gap,1.75:PEAK"
    python3 beat_sheet.py CLIP.mp4 OUT.jpg --auto LUMA.json     (JSON written by luma_gate.py --json)

--auto picks 12 beats from the measured curve: rest, two charge points, pre-flash, middle of the
dark gap, the peak frame, the frame after it (hit-stop), early hold, middle of the hold, hold end,
decay and the last frame. Each tile is labelled with the beat name, its time and, when a luma
JSON is given, its brightness ratio over rest.

--cols sets the grid width (default 4), --tile the tile width in pixels (default 480; use the clip
width for full-size tiles). Needs ffmpeg on PATH (or FFMPEG) and Pillow.
"""
import argparse
import io
import json
import os
import subprocess
import sys

try:
    from PIL import Image, ImageDraw
except ImportError as _e:  # --help still works without them
    _MISSING = _e
else:
    _MISSING = None

FFMPEG = os.environ.get("FFMPEG", "ffmpeg")


def frame(path, t, w):
    png = subprocess.run([FFMPEG, "-nostdin", "-v", "error", "-ss", f"{max(0.0, t):.4f}", "-i", path, "-frames:v", "1",
                          "-vf", f"scale={w}:-2", "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True).stdout
    if not png:
        return None
    return Image.open(io.BytesIO(png)).convert("RGB")


def auto_beats(m):
    fps, pk, gap, hold = m["fps"], m["peak_t"], m["dark_gap_s"], m["hold_s_above_1p5x"]
    g0 = pk - gap - 1 / fps
    n = m["frames"]
    return [(0.1, "rest"), (g0 * 0.45, "charge"), (g0 * 0.8, "charge late"), (max(0, g0 - 0.03), "pre-flash"),
            (pk - gap / 2 - 1 / fps, "dark gap"), (pk, "PEAK"), (pk + 1 / fps, "hit-stop"), (pk + 0.15, "early hold"),
            (pk + hold / 2, "hold"), (pk + hold, "hold end"), (pk + hold + 0.5, "decay"), ((n - 2) / fps, "end")]


def main():
    p = argparse.ArgumentParser(description="Labelled beat sheet (see module docstring).",
                                formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    p.add_argument("clip"); p.add_argument("out")
    p.add_argument("--beats", help='comma list of "seconds:label"')
    p.add_argument("--auto", metavar="LUMA_JSON", help="pick beats from a luma_gate.py --json file")
    p.add_argument("--cols", type=int, default=4)
    p.add_argument("--tile", type=int, default=480)
    a = p.parse_args()
    if _MISSING:
        print(f"missing Python package ({_MISSING.name}): pip install numpy pillow", file=sys.stderr); sys.exit(2)
    if not os.path.isfile(a.clip):
        print(f"no such file: {a.clip}", file=sys.stderr); sys.exit(2)
    m = None
    if a.auto:
        m = json.load(open(a.auto))
        m = m.get("ours", m)
        beats = auto_beats(m)
    elif a.beats:
        beats = []
        for item in a.beats.split(","):
            t, _, lab = item.partition(":")
            beats.append((float(t), lab.strip() or t))
    else:
        p.error("give --beats or --auto")
    tiles = []
    for t, lab in beats:
        im = frame(a.clip, t, a.tile)
        if im is None:
            print(f"no frame at {t:.3f} s, skipped", file=sys.stderr); continue
        txt = f"{lab}  t={t:.3f}s"
        if m:
            i = min(len(m["ratio_curve"]) - 1, max(0, round(t * m["fps"])))
            txt += f"  {m['ratio_curve'][i]:.2f}x"
        tiles.append((im, txt))
    if not tiles:
        sys.exit("no frames decoded")
    tw, th = tiles[0][0].size
    rows = (len(tiles) + a.cols - 1) // a.cols
    sheet = Image.new("RGB", (tw * a.cols, (th + 22) * rows), (10, 10, 12))
    d = ImageDraw.Draw(sheet)
    for i, (im, txt) in enumerate(tiles):
        x, y = (i % a.cols) * tw, (i // a.cols) * (th + 22)
        sheet.paste(im, (x, y + 22)); d.text((x + 6, y + 5), txt, fill=(230, 230, 230))
    sheet.save(a.out, quality=90)
    print(f"{len(tiles)} beats -> {a.out} ({sheet.size[0]}x{sheet.size[1]})")


if __name__ == "__main__":
    main()
