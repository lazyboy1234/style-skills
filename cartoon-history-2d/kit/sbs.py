#!/usr/bin/env python3
"""Side-by-side proof sheet: reference video frames on top, your rendered PNG frames below, same timestamps, labelled.

usage:
  python3 sbs.py out.jpg REFERENCE.mp4 FRAMES_DIR --times 1.0 4.5 10.2 [--fps 30] [--prefix f_]
                 [--w 360] [--cols 6] [--ref-label reference] [--label ours] [--offset 0]
  python3 sbs.py out.jpg REFERENCE.mp4 FRAMES_DIR --every 1.5 [--until 30]

--offset shifts your timeline against the reference (ours = t + offset). Needs ffmpeg and Pillow.
A missing render frame shows as a grey tile marked MISSING, so gaps are visible, never hidden.
"""
import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def font(size):
    for p in ("/System/Library/Fonts/Helvetica.ttc", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
              "C:/Windows/Fonts/arialbd.ttf"):
        try:
            return ImageFont.truetype(p, size)
        except OSError:
            continue
    return ImageFont.load_default()


def ref_duration(video):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", video],
                       capture_output=True, text=True)
    try:
        return float(json.loads(r.stdout)["format"]["duration"])
    except Exception:
        return 0.0


def find_frame(d, prefix, n):
    for w in (5, 4, 6, 3):
        p = d / f"{prefix}{n:0{w}d}.png"
        if p.exists():
            return p
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("ref")
    ap.add_argument("frames")
    ap.add_argument("--times", type=float, nargs="*")
    ap.add_argument("--every", type=float)
    ap.add_argument("--until", type=float)
    ap.add_argument("--fps", type=float, default=30.0)
    ap.add_argument("--prefix", default="f_")
    ap.add_argument("--w", type=int, default=360)
    ap.add_argument("--cols", type=int, default=6)
    ap.add_argument("--offset", type=float, default=0.0)
    ap.add_argument("--ref-label", default="reference")
    ap.add_argument("--label", default="ours")
    a = ap.parse_args()

    times = list(a.times or [])
    if a.every:
        end = a.until or ref_duration(a.ref)
        t = 0.0
        while t < end - 1e-6:
            times.append(round(t, 3))
            t += a.every
    if not times:
        sys.exit("sbs.py: give --times or --every")

    W, H = a.w, round(a.w * 16 / 9)
    cols = max(1, min(a.cols, len(times)))
    bands = (len(times) + cols - 1) // cols
    band_h = H * 2 + 6
    sheet = Image.new("RGB", (W * cols + (cols - 1) * 4, bands * band_h + (bands - 1) * 14), (12, 12, 12))
    d = ImageDraw.Draw(sheet)
    f = font(max(14, W // 18))
    fdir = Path(a.frames)
    with tempfile.TemporaryDirectory(prefix="sbs-") as td:
        for i, t in enumerate(times):
            col, band = i % cols, i // cols
            x0, y0 = col * (W + 4), band * (band_h + 14)
            refp = Path(td) / f"r{i}.png"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", a.ref, "-frames:v", "1", str(refp)], check=False)
            n = round((t + a.offset) * a.fps)
            ours = find_frame(fdir, a.prefix, n)
            for row, src, lab in ((0, refp if refp.exists() else None, f"{a.ref_label}  {t:.2f}s"),
                                  (1, ours, f"{a.label}  {t + a.offset:.2f}s  f{n}")):
                y = y0 + row * (H + 6)
                if src:
                    im = Image.open(src).convert("RGB").resize((W, H), Image.LANCZOS)
                    sheet.paste(im, (x0, y))
                else:
                    d.rectangle((x0, y, x0 + W - 1, y + H - 1), fill=(70, 70, 70))
                    d.text((x0 + W // 2 - 40, y + H // 2), "MISSING", fill=(255, 80, 80), font=f)
                tw = d.textlength(lab, font=f)
                d.rectangle((x0, y, x0 + tw + 14, y + f.size + 10), fill=(0, 0, 0))
                d.text((x0 + 7, y + 4), lab, fill=(255, 255, 255), font=f)
    sheet.save(a.out, quality=88)
    print(a.out, sheet.size, f"{len(times)} timestamps")


if __name__ == "__main__":
    main()
