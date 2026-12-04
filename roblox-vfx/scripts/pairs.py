#!/usr/bin/env python3
"""Put the reference and our clip side by side, one row per beat, at full size.

    python3 pairs.py --ref REF.mp4 --ours OURS.mp4 --beats "1.10:1.41:pre-flash,1.42:1.75:peak,2.6:2.9:hold end" OUT.jpg
                     [--width 1280] [--md OUT.md] [--rows-per-image 4]

Each beat is "ref_seconds:our_seconds:label". Line the beats up by what happens (the peak with the
peak, the hold end with the hold end), not by clock time, because the two clips start at
different moments. Every tile is scaled to --width (default 1280, so each tile is close to full
size; use 800 for a quick look). Tiles are never cropped.

With more beats than --rows-per-image, the sheet is split into OUT_1.jpg, OUT_2.jpg and so on.
--md writes a PASS/DIFF table skeleton with one row per beat for you to fill in by eye: what the
reference shows, what ours shows, and the verdict. Only write PASS after looking at the full-size
pair. Needs ffmpeg on PATH (or FFMPEG) and Pillow.
"""
import argparse
import io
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


def grab(path, t, w):
    png = subprocess.run([FFMPEG, "-nostdin", "-v", "error", "-ss", f"{max(0.0, t):.4f}", "-i", path, "-frames:v", "1",
                          "-vf", f"scale={w}:-2:flags=lanczos", "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True).stdout
    if not png:
        sys.exit(f"no frame at {t} s in {path}")
    return Image.open(io.BytesIO(png)).convert("RGB")


def main():
    p = argparse.ArgumentParser(description="Beat-by-beat reference vs ours pairs (see module docstring).",
                                formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    p.add_argument("out")
    p.add_argument("--ref", required=True); p.add_argument("--ours", required=True)
    p.add_argument("--beats", required=True, help='comma list of "ref_t:our_t:label"')
    p.add_argument("--width", type=int, default=1280)
    p.add_argument("--rows-per-image", type=int, default=4)
    p.add_argument("--md", help="write a PASS/DIFF table skeleton here")
    a = p.parse_args()
    if _MISSING:
        print(f"missing Python package ({_MISSING.name}): pip install numpy pillow", file=sys.stderr); sys.exit(2)
    for f in (a.ref, a.ours):
        if not os.path.isfile(f):
            print(f"no such file: {f}", file=sys.stderr); sys.exit(2)
    beats = []
    for item in a.beats.split(","):
        parts = item.split(":")
        if len(parts) < 2:
            p.error(f"bad beat {item!r}; use ref_t:our_t:label")
        beats.append((float(parts[0]), float(parts[1]), ":".join(parts[2:]).strip() or f"beat {len(beats) + 1}"))
    rows = [(grab(a.ref, rt, a.width), grab(a.ours, ot, a.width), rt, ot, lab) for rt, ot, lab in beats]
    head = 26
    chunks = [rows[i:i + a.rows_per_image] for i in range(0, len(rows), a.rows_per_image)]
    root, ext = os.path.splitext(a.out)
    written = []
    for ci, chunk in enumerate(chunks):
        rh = max(max(r.size[1], o.size[1]) for r, o, *_ in chunk) + head
        sheet = Image.new("RGB", (a.width * 2 + 8, rh * len(chunk)), (8, 8, 10))
        d = ImageDraw.Draw(sheet)
        for i, (r, o, rt, ot, lab) in enumerate(chunk):
            y = i * rh
            sheet.paste(r, (0, y + head)); sheet.paste(o, (a.width + 8, y + head))
            d.text((8, y + 7), f"REFERENCE  {lab}  t={rt:.3f}s", fill=(255, 190, 120))
            d.text((a.width + 16, y + 7), f"OURS  {lab}  t={ot:.3f}s", fill=(140, 210, 255))
        path = a.out if len(chunks) == 1 else f"{root}_{ci + 1}{ext}"
        sheet.save(path, quality=92); written.append(path)
    if a.md:
        with open(a.md, "w") as fh:
            fh.write("| beat | ref t | our t | reference shows | ours shows | verdict |\n|---|---|---|---|---|---|\n")
            for rt, ot, lab in beats:
                fh.write(f"| {lab} | {rt:.3f} | {ot:.3f} |  |  | PASS or DIFF |\n")
    print(f"{len(beats)} pairs -> " + ", ".join(written))


if __name__ == "__main__":
    main()
