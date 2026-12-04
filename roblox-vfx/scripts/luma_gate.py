#!/usr/bin/env python3
"""Measure the brightness curve of a VFX clip and gate it against the hit timing model.

    python3 luma_gate.py CLIP.mp4 [--ref REF.mp4] [--json out.json] [--plot out.png]

Every frame is decoded small (320 px wide) and its mean luma (BT.709 Y, 0 to 255) is taken.
"Rest" is the median luma of --rest-seconds of the clip starting at --rest-start (default the
first frame), so start the clip on the resting set, before the charge. All ratios are luma divided
by rest. If the rest stretch is near black (rest luma under --min-rest, default 3), as it is when a
clip fades in from black or opens on a title card, the ratios mean nothing: the tool says so and
exits 2. Trim the clip or pass --rest-start at the first resting frame.

What it finds:
  peak        the brightest frame (after --min-t), its ratio and how many frames sit within 10 % of it
  dark gap    the run of frames before the peak that sit below rest (length and mean ratio); up to
              3 frames of rise right before the peak are skipped
  pre-flash   the highest ratio in the 0.3 s before the dark gap
  wind-up     time from the first frame that rises 5 % over rest to the start of the dark gap
  hit-stop    the run of near-frozen frames right after the peak: mean pixel change per frame
              under --freeze-diff (0 to 255 scale), after scaling every frame to the same mean
              brightness so a grade change alone does not count as motion
  hold        seconds after the peak that the 7-frame smoothed ratio stays at or above 1.5x
  end         mean ratio of the last 12 frames
  white       share of pixels at 250 or more in any channel, on the peak frame and at its worst
  coverage    share of pixels whose luma moved more than 25 from the resting frame, at the peak
              and averaged over the hold (how much of the frame the effect fills)
  hue         mean hue (degrees) of saturated pixels per phase: charge, peak, hold, end

Bands (from references/timing.md): dark gap 0.2 to 0.4 s and below 0.8x, pre-flash 1.3 to 1.9x,
peak 2.6 to 3x on 1 or 2 frames, hit-stop 0.05 to 0.1 s, hold 1.0 to 1.2 s, end under 0.9x,
peak white share at most 0.35 (no white-out). Every band can be changed with a flag.

With --ref, the reference clip is measured the same way and printed in its own column. Coverage
and wind-up have no fixed band; with --ref they PASS when ours is within 25 % of the reference.

Exit 0 when every gate passes, 1 when any is DIFF, 2 on usage or decode errors.
Needs ffmpeg on PATH (or FFMPEG=/path/to/ffmpeg), numpy and Pillow.
"""
import argparse
import colorsys
import json
import os
import subprocess
import sys

try:
    import numpy as np
    from PIL import Image, ImageDraw
except ImportError as _e:  # --help still works without them
    _MISSING = _e
else:
    _MISSING = None

FFMPEG = os.environ.get("FFMPEG", "ffmpeg")
FFPROBE = os.environ.get("FFPROBE", "ffprobe")


def probe_fps(path):
    r = subprocess.run([FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=avg_frame_rate,width,height",
                        "-of", "json", path], capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"ffprobe failed on {path}: {r.stderr.strip()}")
    s = json.loads(r.stdout)["streams"][0]
    n, d = s["avg_frame_rate"].split("/")
    return float(n) / float(d or 1), int(s["width"]), int(s["height"])


def decode(path, width=320):
    fps, w, h = probe_fps(path)
    sh = int(round(width * h / w / 2)) * 2
    raw = subprocess.run([FFMPEG, "-nostdin", "-v", "error", "-i", path, "-vf", f"scale={width}:{sh},format=rgb24",
                          "-f", "rawvideo", "-"], capture_output=True)
    if raw.returncode or not raw.stdout:
        sys.exit(f"ffmpeg could not decode {path}: {raw.stderr.decode()[-300:]}")
    fr = np.frombuffer(raw.stdout, np.uint8).reshape(-1, sh, width, 3)
    return fr, fps


def phase_hue(frames):
    """Mean hue in degrees of pixels with saturation > 0.35 and value > 0.25 (circular mean), or None."""
    a = frames.reshape(-1, 3).astype(np.float32) / 255.0
    if len(a) > 200000:
        a = a[:: len(a) // 200000]
    mx, mn = a.max(1), a.min(1)
    sat = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1e-6), 0)
    keep = (sat > 0.35) & (mx > 0.25)
    if keep.sum() < 50:
        return None
    hs = np.array([colorsys.rgb_to_hsv(*p)[0] for p in a[keep][:: max(1, keep.sum() // 4000)]]) * 2 * np.pi
    ang = np.degrees(np.arctan2(np.sin(hs).mean(), np.cos(hs).mean())) % 360
    return round(float(ang), 1)


def measure(path, a):
    fr, fps = decode(path)
    f32 = fr.astype(np.float32)
    Yimg = 0.2126 * f32[..., 0] + 0.7152 * f32[..., 1] + 0.0722 * f32[..., 2]
    y = Yimg.mean(axis=(1, 2))
    n = len(y)
    rs = int(round(a.rest_start * fps))
    nrest = max(1, int(round(a.rest_seconds * fps)))
    if rs + nrest > n:
        sys.exit(f"{os.path.basename(path)}: --rest-start {a.rest_start} s is past the end of the clip")
    rest = float(np.median(y[rs:rs + nrest]))
    if rest < a.min_rest:
        print(f"{os.path.basename(path)}: the rest stretch ({a.rest_start} s to {a.rest_start + a.rest_seconds:.2f} s) is near black "
              f"(rest luma {rest:.2f}, under {a.min_rest}), so every ratio would be meaningless. Trim the clip so it starts on "
              f"the resting set, or pass --rest-start at the first resting frame.", file=sys.stderr)
        sys.exit(2)
    r = y / max(rest, 1e-3)
    first = int(round(a.min_t * fps))
    pk = first + int(np.argmax(r[first:]))
    peak = float(r[pk])
    width = int((r >= 0.9 * peak).sum())
    # dark gap: frames before the peak below rest (skip one frame of ramp right before the peak)
    i = pk - 1
    ramp = 0
    while i >= 0 and r[i] >= 1.0 and ramp < 3:  # allow up to 3 frames of rise into the peak
        i -= 1; ramp += 1
    g1 = i
    while i >= 0 and r[i] < 1.0:
        i -= 1
    g0 = i + 1
    gap_n = max(0, g1 - g0 + 1)
    gap_mean = float(r[g0:g1 + 1].mean()) if gap_n else None
    pre_lo = max(0, g0 - int(round(0.3 * fps)))
    pre = float(r[pre_lo:g0].max()) if g0 > pre_lo else None
    sm = np.convolve(np.pad(r, 3, mode="edge"), np.ones(7) / 7, mode="valid")
    up = np.where(sm[:g0 if gap_n else pk] > 1.05)[0]
    windup = (g0 - int(up[0])) / fps if len(up) else None
    # motion between frames, with each frame scaled to the same mean so a grade change alone is not motion
    norm = Yimg / np.maximum(y, 1e-3)[:, None, None] * rest
    diff = np.abs(np.diff(norm, axis=0)).mean(axis=(1, 2))  # diff[k] = change from frame k to k+1
    k = pk + 1
    while k < n - 1 and diff[k] < a.freeze_diff:
        k += 1
    stop_n = k - (pk + 1)
    hl = 0
    for v in sm[pk + 2:]:
        if v >= 1.5:
            hl += 1
        else:
            break
    hold_s = (hl + 2) / fps if hl else 0.0
    end = float(r[-12:].mean())
    white = (fr.max(axis=3) >= 250).mean(axis=(1, 2))
    restimg = np.median(Yimg[rs:rs + nrest], axis=0)
    cov = (np.abs(Yimg - restimg) > 25).mean(axis=(1, 2))
    h0, h1 = pk + 2, min(n, pk + 2 + max(hl, 1))
    hue = {
        "charge": phase_hue(fr[rs + nrest:g0]) if g0 > rs + nrest else None,
        "peak": phase_hue(fr[pk:pk + 1]),
        "hold": phase_hue(fr[h0:h1]),
        "end": phase_hue(fr[max(0, n - 12):]),
    }
    return {
        "clip": os.path.basename(path), "frames": n, "fps": round(fps, 3), "rest_luma": round(rest, 1),
        "peak_ratio": round(peak, 2), "peak_t": round(pk / fps, 3), "peak_frames_within_10pct": width,
        "dark_gap_s": round(gap_n / fps, 3), "dark_gap_mean_ratio": None if gap_mean is None else round(gap_mean, 2),
        "pre_flash_ratio": None if pre is None else round(pre, 2), "windup_s": None if windup is None else round(windup, 2),
        "hitstop_s": round(stop_n / fps, 3), "hold_s_above_1p5x": round(hold_s, 2), "end_ratio": round(end, 2),
        "white_share_peak": round(float(white[pk]), 3), "white_share_max": round(float(white.max()), 3),
        "white_share_max_t": round(int(white.argmax()) / fps, 3),
        "coverage_peak": round(float(cov[pk]), 3), "coverage_hold_mean": round(float(cov[h0:h1].mean()), 3) if h1 > h0 else None,
        "hue_deg": hue, "ratio_curve": [round(float(v), 3) for v in r],
    }


def gates(m, a, ref=None):
    rows = []

    def band(name, val, lo, hi, unit=""):
        ok = val is not None and lo <= val <= hi
        rows.append((name, f"{lo}{unit} to {hi}{unit}", val, "PASS" if ok else "DIFF"))

    band("dark gap length", m["dark_gap_s"], a.gap_min, a.gap_max, " s")
    v = m["dark_gap_mean_ratio"]
    rows.append(("dark gap depth", f"under {a.gap_depth}x", v, "PASS" if v is not None and v < a.gap_depth else "DIFF"))
    band("pre-flash", m["pre_flash_ratio"], a.pre_min, a.pre_max, "x")
    band("peak brightness", m["peak_ratio"], a.peak_min, a.peak_max, "x")
    w = m["peak_frames_within_10pct"]
    rows.append(("peak is one frame", f"at most {a.peak_frames} frames", w, "PASS" if w <= a.peak_frames else "DIFF"))
    band("hit-stop", m["hitstop_s"], a.stop_min, a.stop_max, " s")
    band("hold above 1.5x", m["hold_s_above_1p5x"], a.hold_min, a.hold_max, " s")
    v = m["end_ratio"]
    rows.append(("darker ending", f"under {a.end_max}x", v, "PASS" if v < a.end_max else "DIFF"))
    v = m["white_share_peak"]
    rows.append(("no white-out (peak)", f"at most {a.max_white}", v, "PASS" if v <= a.max_white else "DIFF"))
    if ref:
        for key, name in (("coverage_peak", "coverage at peak"), ("coverage_hold_mean", "coverage in hold"), ("windup_s", "wind-up length")):
            o, rv = m[key], ref[key]
            ok = o is not None and rv and abs(o - rv) <= 0.25 * rv
            rows.append((name, f"within 25% of ref ({rv})", o, "PASS" if ok else "DIFF"))
    return rows


def plot(m, path, ref=None):
    r = np.array(m["ratio_curve"]); fps = m["fps"]
    W, H = 1400, 520
    im = Image.new("RGB", (W, H), (16, 17, 22)); d = ImageDraw.Draw(im)
    x0, y0, x1, y1 = 60, 30, W - 20, H - 70
    curves = [(r, (120, 200, 255))]
    if ref:
        curves.insert(0, (np.array(ref["ratio_curve"]), (255, 170, 90)))
    tmax = max(len(c) for c, _ in curves) / fps
    ymax = max(3.3, max(float(c.max()) for c, _ in curves)) * 1.05
    X = lambda s: x0 + (x1 - x0) * s / tmax
    Yp = lambda v: y1 - (y1 - y0) * v / ymax
    for v, col in ((1.0, (90, 90, 100)), (1.5, (60, 80, 60)), (2.6, (100, 60, 60)), (3.0, (100, 60, 60)), (0.47, (70, 70, 70))):
        d.line([(x0, Yp(v)), (x1, Yp(v))], fill=col); d.text((x0 - 50, Yp(v) - 6), f"{v:.2f}x", fill=col)
    for c, col in curves:
        d.line([(X(i / fps), Yp(float(v))) for i, v in enumerate(c)], fill=col, width=2)
    pt = m["peak_t"]
    d.line([(X(pt), y0), (X(pt), y1)], fill=(80, 80, 95)); d.text((X(pt) + 4, y0), "peak", fill=(170, 170, 180))
    g = m["dark_gap_s"]
    if g:
        d.rectangle([X(pt - g - 1 / fps), y1 - 6, X(pt - 1 / fps), y1], fill=(70, 70, 160))
    lab = f"{m['clip']}: luma / rest (rest {m['rest_luma']})  peak {m['peak_ratio']}x at {pt}s  gap {g}s  hold {m['hold_s_above_1p5x']}s  end {m['end_ratio']}x"
    d.text((x0, H - 40), lab, fill=(220, 220, 230))
    if ref:
        d.text((x0, H - 24), f"orange: reference {ref['clip']}", fill=(255, 170, 90))
    for k in range(int(tmax) + 1):
        d.text((X(k) - 4, y1 + 4), f"{k}s", fill=(140, 140, 150))
    im.save(path)


def main():
    p = argparse.ArgumentParser(description="Brightness-curve gates for a VFX clip (see module docstring).",
                                formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    p.add_argument("clip")
    p.add_argument("--ref", help="reference clip, measured the same way and printed beside ours")
    p.add_argument("--json", help="write all measurements (and the per-frame ratio curve) here")
    p.add_argument("--plot", help="write a PNG of the ratio curve here")
    p.add_argument("--rest-seconds", type=float, default=0.28, help="length of the resting stretch (default 0.28)")
    p.add_argument("--rest-start", type=float, default=0.0, help="where the resting stretch starts, in seconds (default 0)")
    p.add_argument("--min-rest", type=float, default=3.0, help="exit 2 if the rest luma is under this, 0 to 255 (default 3)")
    p.add_argument("--min-t", type=float, default=0.5, help="ignore peaks before this time in seconds (default 0.5)")
    p.add_argument("--freeze-diff", type=float, default=1.2, help="mean pixel change per frame that counts as frozen (default 1.2)")
    p.add_argument("--gap-min", type=float, default=0.2); p.add_argument("--gap-max", type=float, default=0.4)
    p.add_argument("--gap-depth", type=float, default=0.8)
    p.add_argument("--pre-min", type=float, default=1.3); p.add_argument("--pre-max", type=float, default=1.9)
    p.add_argument("--peak-min", type=float, default=2.6); p.add_argument("--peak-max", type=float, default=3.0)
    p.add_argument("--peak-frames", type=int, default=2)
    p.add_argument("--stop-min", type=float, default=0.05); p.add_argument("--stop-max", type=float, default=0.1)
    p.add_argument("--hold-min", type=float, default=1.0); p.add_argument("--hold-max", type=float, default=1.2)
    p.add_argument("--end-max", type=float, default=0.9)
    p.add_argument("--max-white", type=float, default=0.35)
    a = p.parse_args()
    if _MISSING:
        print(f"missing Python package ({_MISSING.name}): pip install numpy pillow", file=sys.stderr); sys.exit(2)
    for f in [a.clip] + ([a.ref] if a.ref else []):
        if not os.path.isfile(f):
            print(f"no such file: {f}", file=sys.stderr); sys.exit(2)
    m = measure(a.clip, a)
    ref = measure(a.ref, a) if a.ref else None
    rows = gates(m, a, ref)
    refrows = {name: v for name, _, v, _ in gates(ref, a)} if ref else {}
    head = f"{'measure':<22} {'target':<28} {'ours':>8}" + (f" {'ref':>8}" if ref else "") + "  verdict"
    print(head); print("-" * len(head))
    for name, target, v, verdict in rows:
        rv = refrows.get(name, "")
        print(f"{name:<22} {target:<28} {str(v):>8}" + (f" {str(rv):>8}" if ref else "") + f"  {verdict}")
    print(f"\nrest luma {m['rest_luma']}, peak at {m['peak_t']} s, wind-up {m['windup_s']} s, "
          f"coverage peak {m['coverage_peak']} hold {m['coverage_hold_mean']}, hue {m['hue_deg']}")
    if a.json:
        with open(a.json, "w") as fh:
            json.dump({"ours": m, "ref": ref, "gates": [dict(zip(("measure", "target", "value", "verdict"), r)) for r in rows]}, fh, indent=1)
    if a.plot:
        plot(m, a.plot, ref)
    sys.exit(0 if all(r[3] == "PASS" for r in rows) else 1)


if __name__ == "__main__":
    main()
