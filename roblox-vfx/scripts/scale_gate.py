#!/usr/bin/env python3
"""Density and size gate: crop the reference and our frame so the avatar is the same height in both.

    python3 scale_gate.py OUT.png --ref REF.mp4 --ref-t 1.42 --ref-feet 640,610 --ref-height 120 \
                                  --ours OURS.mp4 --our-t 1.78 --our-feet 700,690 --our-height 95
                          [--px-per-avatar 50] [--box-w 24] [--box-h 9] [--up 6]

An effect only reads "as big as the reference" when it is measured against the character. For each
clip you give one frame time, the pixel position of the avatar's feet (x,y in the source frame) and
the avatar's height in pixels at that frame (feet to top of head). Both frames are scaled so the
avatar is --px-per-avatar pixels tall (default 50), then cropped to a box --box-w avatar heights
wide and --box-h avatar heights tall. The feet line sits --up + 1 avatar heights below the top
edge (one for the avatar, --up of room above its head for tall effects); the rest of the box is
below the feet. Tick marks on the left edge count avatar heights up from the feet (red mark).

Read the pair for: how many avatar heights tall and wide each layer is, how dense the debris and
particles are inside the same box, and where the brightest area sits relative to the body. Areas
outside the source frame come out black. Needs ffmpeg and Pillow.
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


def grab(path, t):
    png = subprocess.run([FFMPEG, "-nostdin", "-v", "error", "-ss", f"{max(0.0, t):.4f}", "-i", path, "-frames:v", "1",
                          "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True).stdout
    if not png:
        sys.exit(f"no frame at {t} s in {path}")
    return Image.open(io.BytesIO(png)).convert("RGB")


def norm_crop(img, feet, height, a, label, col):
    s = a.px_per_avatar / float(height)
    big = img.resize((max(1, round(img.width * s)), max(1, round(img.height * s))), Image.LANCZOS)
    fx, fy = feet[0] * s, feet[1] * s
    W, H = round(a.box_w * a.px_per_avatar), round(a.box_h * a.px_per_avatar)
    top = fy - (a.up + 1) * a.px_per_avatar  # feet line sits up + 1 avatar heights below the top edge
    left = fx - W / 2
    out = Image.new("RGB", (W, H), (40, 40, 44))
    out.paste(big.crop((round(left), round(top), round(left) + W, round(top) + H)), (0, 0))
    d = ImageDraw.Draw(out)
    feet_y = (a.up + 1) * a.px_per_avatar
    for k in range(int(a.box_h) + 1):
        yk = feet_y - k * a.px_per_avatar
        if 0 <= yk <= H:
            d.line([(0, yk), (10, yk)], fill=(255, 255, 255)); d.text((13, yk - 6), str(k), fill=(255, 255, 255))
    d.line([(W / 2 - 6, feet_y), (W / 2 + 6, feet_y)], fill=(255, 80, 80))
    d.text((8, 6), label, fill=col)
    return out


def xy(s):
    x, y = s.split(",")
    return float(x), float(y)


def main():
    p = argparse.ArgumentParser(description="Same-avatar-height crops for a density and size check (see module docstring).",
                                formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    p.add_argument("out")
    p.add_argument("--ref", required=True); p.add_argument("--ref-t", type=float, required=True)
    p.add_argument("--ref-feet", type=xy, required=True); p.add_argument("--ref-height", type=float, required=True)
    p.add_argument("--ours", required=True); p.add_argument("--our-t", type=float, required=True)
    p.add_argument("--our-feet", type=xy, required=True); p.add_argument("--our-height", type=float, required=True)
    p.add_argument("--px-per-avatar", type=int, default=50)
    p.add_argument("--box-w", type=float, default=24, help="box width in avatar heights (default 24)")
    p.add_argument("--box-h", type=float, default=9, help="box height in avatar heights (default 9)")
    p.add_argument("--up", type=float, default=6, help="avatar heights of room above the head (default 6)")
    a = p.parse_args()
    if _MISSING:
        print(f"missing Python package ({_MISSING.name}): pip install numpy pillow", file=sys.stderr); sys.exit(2)
    for f in (a.ref, a.ours):
        if not os.path.isfile(f):
            print(f"no such file: {f}", file=sys.stderr); sys.exit(2)
    if a.up + 1 > a.box_h:
        p.error("--up + 1 must be at most --box-h")
    r = norm_crop(grab(a.ref, a.ref_t), a.ref_feet, a.ref_height, a, f"REFERENCE t={a.ref_t}s (1 tick = 1 avatar height)", (255, 190, 120))
    o = norm_crop(grab(a.ours, a.our_t), a.our_feet, a.our_height, a, f"OURS t={a.our_t}s", (140, 210, 255))
    sheet = Image.new("RGB", (r.width + o.width + 8, max(r.height, o.height)), (8, 8, 10))
    sheet.paste(r, (0, 0)); sheet.paste(o, (r.width + 8, 0))
    sheet.save(a.out)
    print(f"-> {a.out} ({sheet.width}x{sheet.height}), {a.px_per_avatar} px per avatar height")


if __name__ == "__main__":
    main()
