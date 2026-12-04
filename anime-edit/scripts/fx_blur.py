# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "opencv-python-headless<5", "pillow"]
# ///
"""Blur transitions and motion blur for render_edl.py (v4 plug-in). Catalogue: references/effects-v4.md.

All EFFECTS: fn(img uint8 BGR, T, e, ctx) -> uint8 BGR. Sizes at 1080p scale by ctx["k"]. A transition item sits on
the cut time t: "side":"in" runs on the new shot from t forward (snaps sharp), "side":"out" runs on the old shot
in the frames before t (smears up). Use both sides with the same t for a full whip across a cut.

  zoom_whip  {"t", "side":"in", "frames":6, "amount":0.28, "center":[0.5,0.45]|"subject", "steps":14,
              "overshoot":1.08, "power":3}
             radial zoom blur (multi-scale average about center), amount eases from `amount` to 0 over `frames`
             with expo-out while the scale settles from `overshoot` to 1. The FicTic Iron Man whip-in.
  dir_whip   {"t", "side":"in"|"out", "frames":6, "angle":0, "px":0.06, "slide":0.5}
             directional smear along angle (deg, 0 = left-right), peak px = 6% of W, frame slides with it:
             sharp -> smear -> sharp across a cut.
  flow_mblur {"t", "t1", "shutter":0.5, "samples":8, "max_px":0.08}
             Farneback optical flow between the previous output frame and this one, average of 8 warps along
             the flow scaled by shutter (RSMB look). Skips frames that look like a cut.
  blur_in    {"t", "dur":0.35, "max":0.02, "bokeh":true}  defocus to sharp, max sigma = 2% of H, out_cubic.
  spin_blur  {"t", "dur":1.0, "deg":14, "zoom":0.06, "samples":16, "white":0.55, "center":[0.5,0.5]}
             rotate-and-zoom average with a lift to white; the white radial outro behind "MADE BY".

CLI: python3 scripts/fx_blur.py still.jpg out.jpg zoom_whip [--json '{"amount":0.3}'] [--n 0]
"""
import json, math, os, sys

import numpy as np, cv2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fx_light import span, to_f, to_u8, fast_blur, matte_box, frame_of, still_ctx  # noqa: E402


def _side_strength(T, e, ctx, nf_default=6, power=3.0):
    """0..1 transition strength: in -> 1 on the cut frame decaying to 0; out -> rising to 1 on the frame before t."""
    fps = ctx["fps"]
    nf = int(e.get("frames", nf_default))
    n = frame_of(T, fps) - frame_of(e["t"], fps)
    if e.get("side", "in") == "in":
        if n < 0 or n >= nf:
            return None
        u = n / max(1, nf)
    else:
        if n >= 0 or n < -nf:
            return None
        u = (-n - 1) / max(1, nf)
    return (1 - u) ** power


def _center(e, ctx, default=(0.5, 0.45)):
    c = e.get("center", list(default))
    if c == "subject":
        b = matte_box(ctx)
        if b is not None:
            return (b[0] + b[2]) / 2, b[1] + 0.3 * (b[3] - b[1])
        c = list(default)
    return c[0] * ctx["W"], c[1] * ctx["H"]


def zoom_blur(img_f, cx, cy, amount, steps=14, base=1.0):
    """multi-scale average about (cx, cy): scales base .. base*(1+amount). img float BGR."""
    H, W = img_f.shape[:2]
    if amount <= 1e-3:
        if abs(base - 1) < 1e-4:
            return img_f
        M = cv2.getRotationMatrix2D((cx, cy), 0, base)
        return cv2.warpAffine(img_f, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    acc = np.zeros_like(img_f)
    for i in range(steps):
        s = base * (1 + amount * i / max(1, steps - 1))
        M = cv2.getRotationMatrix2D((cx, cy), 0, s)
        acc += cv2.warpAffine(img_f, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    return acc / steps


def fx_zoom_whip(img, T, e, ctx):
    s = _side_strength(T, e, ctx, 6, float(e.get("power", 3)))
    if s is None:
        return img
    cx, cy = _center(e, ctx)
    amt = float(e.get("amount", 0.28)) * s
    base = 1 + (float(e.get("overshoot", 1.08)) - 1) * s
    f = to_f(img)
    # do the heavy average at half size when the blur hides the detail anyway
    if amt > 0.06:
        H, W = f.shape[:2]
        small = cv2.resize(f, (W // 2, H // 2), interpolation=cv2.INTER_AREA)
        out = zoom_blur(small, cx / 2, cy / 2, amt, int(e.get("steps", 14)), base)
        out = cv2.resize(out, (W, H), interpolation=cv2.INTER_LINEAR)
    else:
        out = zoom_blur(f, cx, cy, amt, int(e.get("steps", 14)), base)
    return to_u8(out * (1 + 0.25 * s))                      # a touch of exposure on the snap


def dir_smear(img_f, px, angle):
    """directional box smear of length px along angle (deg); runs at reduced size for long smears."""
    px = int(px)
    if px < 2:
        return img_f
    H, W = img_f.shape[:2]
    s = max(1, px // 24)
    src = cv2.resize(img_f, (W // s, H // s), interpolation=cv2.INTER_AREA) if s > 1 else img_f
    L = max(3, px // s) | 1
    ker = np.zeros((L, L), np.float32)
    ker[L // 2, :] = 1
    M = cv2.getRotationMatrix2D((L / 2 - 0.5, L / 2 - 0.5), angle, 1)
    ker = cv2.warpAffine(ker, M, (L, L))
    ker /= max(1e-6, ker.sum())
    out = cv2.filter2D(src, -1, ker, borderType=cv2.BORDER_REFLECT)
    return cv2.resize(out, (W, H), interpolation=cv2.INTER_LINEAR) if s > 1 else out


def fx_dir_whip(img, T, e, ctx):
    s = _side_strength(T, e, ctx, 6, float(e.get("power", 2)))
    if s is None:
        return img
    W, H = ctx["W"], ctx["H"]
    ang = float(e.get("angle", 0.0))
    px = float(e.get("px", 0.06)) * W * s
    f = dir_smear(to_f(img), px, ang)
    sl = float(e.get("slide", 0.5)) * px * (1 if e.get("side", "in") == "in" else -1)
    if sl:
        dx, dy = -sl * math.cos(math.radians(ang)), sl * math.sin(math.radians(ang))
        M = np.float32([[1, 0, dx], [0, 1, dy]])
        f = cv2.warpAffine(f, M, (W, H), borderMode=cv2.BORDER_REFLECT)
    return to_u8(f)


def fx_flow_mblur(img, T, e, ctx):
    if span(T, e, ctx, default_dur=1.0) is None:
        return img
    prev = ctx.get("prev")
    if prev is None or prev.shape != img.shape:
        return img
    H, W = img.shape[:2]
    q = 4
    a = cv2.cvtColor(cv2.resize(prev, (W // q, H // q), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    b = cv2.cvtColor(cv2.resize(img, (W // q, H // q), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    if np.abs(a.astype(np.int16) - b.astype(np.int16)).mean() > 40:   # a cut: no flow
        return img
    flow = cv2.calcOpticalFlowFarneback(b, a, None, 0.5, 3, 21, 3, 5, 1.1, 0)  # where each pixel came from
    flow = cv2.resize(flow, (W, H), interpolation=cv2.INTER_LINEAR) * q
    mx = float(e.get("max_px", 0.08)) * W
    mag = np.linalg.norm(flow, axis=2, keepdims=True)
    flow = flow * np.minimum(1, mx / np.maximum(mag, 1e-3))
    sh = float(e.get("shutter", 0.5))
    n = int(e.get("samples", 8))
    gx, gy = np.meshgrid(np.arange(W, dtype=np.float32), np.arange(H, dtype=np.float32))
    f = to_f(img)
    acc = np.zeros_like(f)
    for i in range(n):
        tt = sh * (i / max(1, n - 1) - 0.5)
        acc += cv2.remap(f, gx + flow[..., 0] * tt, gy + flow[..., 1] * tt, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    return to_u8(acc / n)


def fx_blur_in(img, T, e, ctx):
    sp = span(T, e, ctx, default_dur=0.35)
    if sp is None:
        return img
    u = sp[0]
    s = (1 - u) ** 3
    sig = float(e.get("max", 0.02)) * ctx["H"] * s
    if sig < 0.4:
        return img
    f = to_f(img)
    if e.get("bokeh", True) and sig > 2:
        q = max(1, int(sig / 6))
        H, W = f.shape[:2]
        sm = cv2.resize(f, (W // q, H // q), interpolation=cv2.INTER_AREA)
        r = max(1, int(round(sig * 1.6 / q)))
        disk = np.zeros((2 * r + 1, 2 * r + 1), np.float32)
        cv2.circle(disk, (r, r), r, 1.0, -1, cv2.LINE_AA)
        disk /= disk.sum()
        hi = np.clip(sm - 0.75, 0, 1) * 3                    # bright points bloom into discs
        sm = cv2.filter2D(sm + hi * 0.5, -1, disk, borderType=cv2.BORDER_REFLECT)
        out = cv2.resize(sm, (W, H), interpolation=cv2.INTER_LINEAR)
    else:
        out = fast_blur(f, sig)
    return to_u8(out)


def fx_spin_blur(img, T, e, ctx):
    sp = span(T, e, ctx, default_dur=1.0)
    if sp is None:
        return img
    u = sp[0]
    H, W = img.shape[:2]
    cx, cy = _center(e, ctx, (0.5, 0.5))
    deg, zm, n = float(e.get("deg", 14)), float(e.get("zoom", 0.06)), int(e.get("samples", 16))
    q = 2
    f = cv2.resize(to_f(img), (W // q, H // q), interpolation=cv2.INTER_AREA)
    acc = np.zeros_like(f)
    rot0 = deg * 0.5 * u                                      # the whole spin keeps turning through the hold
    for i in range(n):
        v = i / max(1, n - 1) - 0.5
        M = cv2.getRotationMatrix2D((cx / q, cy / q), rot0 + deg * v, 1 + zm * (u + v))
        acc += cv2.warpAffine(f, M, (W // q, H // q), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    out = cv2.resize(acc / n, (W, H), interpolation=cv2.INTER_LINEAR)
    wh = float(e.get("white", 0.55))
    g = out.mean(axis=2, keepdims=True)
    out = (out * 0.35 + g * 0.65)                              # desaturate toward the white outro
    out = 1 - (1 - out) * (1 - wh)
    return to_u8(out)


EFFECTS = {
    "zoom_whip": fx_zoom_whip,
    "dir_whip": fx_dir_whip,
    "flow_mblur": fx_flow_mblur,
    "blur_in": fx_blur_in,
    "spin_blur": fx_spin_blur,
}


def _cli():
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("still"); ap.add_argument("out"); ap.add_argument("name")
    ap.add_argument("--json", default="{}"); ap.add_argument("--n", type=int, default=0, help="frame offset from t")
    a = ap.parse_args()
    img = cv2.imread(a.still)
    e = {"t": 0.0}
    e.update(json.loads(a.json))
    T = a.n / 60.0
    cv2.imwrite(a.out, EFFECTS[a.name](img, T, e, still_ctx(img, None, T)))
    print(a.out)


if __name__ == "__main__":
    _cli()
