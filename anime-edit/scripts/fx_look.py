# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "opencv-python-headless<5", "pillow"]
# ///
"""Looks for render_edl.py (v4 plug-in): ink, bw_hard, white_box, theater, bg_plate and the finish pass.
Catalogue: references/effects-v4.md. Sizes at 1080p scale by ctx["k"]; windows are t..t1 (or t + dur) with a hard
switch on the first frame (put t on the accent frame).

EFFECTS
  ink        {"t","t1", "thresh":0.27, "slope":24, "soften":0.6, "keep_glow":0.6}
             Thor "ink" (slope 16 = Clinjo soft, 24 default = hard): grey, blur (sigma 0.6*W/360 * soften), sigmoid threshold; the brightest points (eyes,
             techniques) keep a white deep glow so they survive the crush.
  bw_hard    {"t","t1", "sat":0.08, "contrast":1.35, "crush":0.05}  near-B&W switch with crushed blacks.
  white_box  {"t","t1", "mode":"bars"|"inset", "scale":0.78, "bg":245, "shadow":0.012, "desat":0.45}
             picture inside a 245-grey frame with soft linspace(0,0.35) shadows (the Thanos box).
  theater    {"t","t1", "slide":0.35, "drop":0.16, "screen":0.82, "rows":2, "blur":0.12, "seed":4}
             the shot slides down into a cinema screen, black above, audience head silhouettes along the
             bottom lit by the screen, radial blur while sliding.
  finish     {"t"?, "t1"?, "sharpen":0.6, "radius":1.2, "paint":0, "grain":0.03, "lut":"/abs/x.cube",
              "lut_mix":1.0, "vignette":0.0}  last pass: unsharp, optional bilateral "paint", grain, .cube LUT.
             Without t it runs on every frame it is listed for (put it on the EDL "finish" key).

LAYERS
  bg_plate   {"t0","t1","z":"behind", "src":"/abs/clip.mp4", "src_t":12.3 | "image":"/abs/still.png" |
              "freeze":true, "wash":0.6, "lift":62, "desat":0.85, "zoom":0.04, "blur":0.16,
              "blur_center":[0.43,0.15], "strip":0.05, "tint":[r,g,b]|null}
             replaces everything outside the subject matte with a plate (read in place): grey wash
             plate*0.6+62, slow zoom 1+0.04*t, radial zoom blur, white strip on top with sqrt falloff
             (the AMERICA plate). Needs the matte: the host re-pastes the subject over behind layers.

CLI: python3 scripts/fx_look.py still.jpg out.jpg ink [--json '{"thresh":0.3}'] [--matte m.png]
"""
import json, math, os, sys

import numpy as np, cv2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fx_light import (span, to_f, to_u8, fast_blur, frame_of, bgr, rng, still_ctx, apply_layer,  # noqa: E402
                      _deep_glow)
from fx_blur import zoom_blur  # noqa: E402

try:
    import grades as _grades  # M1 presets (ink, bw_hard ...) when present
except Exception:
    _grades = None


def _active(T, e, ctx, default_dur=0.5):
    if "t" not in e and "t0" not in e:
        return (0.0, 0, 1)
    return span(T, e, ctx, default_dur)


def ink_frame(img, k_w, thresh=0.27, slope=24, soften=0.6, keep_glow=0.6, k=1.0):
    f = to_f(img)
    g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
    g = cv2.GaussianBlur(g, (0, 0), max(0.3, soften * k_w / 360))
    v = 1 / (1 + np.exp(-(g - thresh) * slope))
    out = np.repeat(v[..., None], 3, 2)
    if keep_glow:
        hot = np.clip((f.max(axis=2) - 0.85) / 0.15, 0, 1)[..., None]
        gl = _deep_glow(hot, k, radii=(4, 12, 32, 80))
        out = 1 - (1 - out) * (1 - np.clip(gl * keep_glow, 0, 1))
    return out


def fx_ink(img, T, e, ctx):
    if _active(T, e, ctx) is None:
        return img
    out = ink_frame(img, ctx["W"], float(e.get("thresh", 0.27)), float(e.get("slope", 24)),
                    float(e.get("soften", 0.6)), float(e.get("keep_glow", 0.6)), ctx["k"])
    return to_u8(out)


def fx_bw_hard(img, T, e, ctx):
    if _active(T, e, ctx) is None:
        return img
    f = to_f(img)
    g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)[..., None]
    sat = float(e.get("sat", 0.08))
    out = g + (f - g) * sat
    out = (out - 0.5) * float(e.get("contrast", 1.35)) + 0.5
    cr = float(e.get("crush", 0.05))
    out = np.clip((out - cr) / (1 - cr), 0, 1)
    return to_u8(out)


def fx_white_box(img, T, e, ctx):
    sp = _active(T, e, ctx)
    if sp is None:
        return img
    W, H = ctx["W"], ctx["H"]
    bgv = float(e.get("bg", 245)) / 255
    f = to_f(img)
    d = float(e.get("desat", 0.45))
    g = f.mean(axis=2, keepdims=True)
    f = f * (1 - d) + g * d
    out = np.full_like(f, bgv)
    sc = float(e.get("scale", 0.78))
    if e.get("mode", "bars") == "bars":                       # full width, band of the picture
        bh = int(round(H * sc))
        y0 = (H - bh) // 2
        out[y0:y0 + bh] = f[y0:y0 + bh]
        x0, x1, y1 = 0, W, y0 + bh
    else:                                                     # whole picture scaled inside the frame
        w2, h2 = int(W * sc), int(H * sc)
        x0, y0 = (W - w2) // 2, (H - h2) // 2
        out[y0:y0 + h2, x0:x0 + w2] = cv2.resize(f, (w2, h2), interpolation=cv2.INTER_AREA)
        x1, y1 = x0 + w2, y0 + h2
    r = max(2, int(round(float(e.get("shadow", 0.012)) * H)))
    ramp = np.linspace(0, 0.35, r, dtype=np.float32)[::-1]   # darkest at the picture edge
    if y0 - r >= 0:
        out[y0 - r:y0, x0:x1] *= (1 - ramp[::-1])[:, None, None]
    if y1 + r <= H:
        out[y1:y1 + r, x0:x1] *= (1 - ramp)[:, None, None]
    return to_u8(out)


def _audience(W, H, rows, seed, k):
    """black head-and-shoulder silhouettes along the bottom; returns (alpha HxW, rim HxW)."""
    r = np.random.default_rng(seed)
    a = np.zeros((H, W), np.float32)
    for row in range(rows):
        base = H * (1.02 - 0.075 * (rows - 1 - row))
        hr = H * (0.055 + 0.012 * row)
        x = -r.uniform(0, hr)
        while x < W + hr:
            cx = x + r.uniform(-0.2, 0.2) * hr
            cy = base - hr * r.uniform(1.25, 1.55)
            cv2.ellipse(a, (int(cx), int(cy)), (int(hr * r.uniform(0.62, 0.78)), int(hr * r.uniform(0.82, 0.95))),
                        r.uniform(-8, 8), 0, 360, 1.0, -1, cv2.LINE_AA)
            cv2.ellipse(a, (int(cx), int(base)), (int(hr * r.uniform(1.5, 1.9)), int(hr * 1.0)), 0, 180, 360, 1.0, -1,
                        cv2.LINE_AA)
            cv2.rectangle(a, (int(cx - hr * 1.7), int(base)), (int(cx + hr * 1.7), H), 1.0, -1)
            x += hr * r.uniform(1.9, 2.6)
    a = cv2.GaussianBlur(a, (0, 0), 1.2 * k)
    edge = np.clip(a - cv2.erode(a, np.ones((5, 5), np.uint8)), 0, 1)
    up = np.zeros_like(edge)
    up[:-3] = edge[3:]                                         # top edges catch the screen light
    return a, np.clip(edge * (1 - up) * 2, 0, 1)


def fx_theater(img, T, e, ctx):
    sp = _active(T, e, ctx, default_dur=1.2)
    if sp is None:
        return img
    W, H, k, fps = ctx["W"], ctx["H"], ctx["k"], ctx["fps"]
    t_loc = sp[1] / fps
    slide = float(e.get("slide", 0.35))
    s = min(1.0, t_loc / max(1e-3, slide))
    s = 1 - (1 - s) ** 3
    sc = 1 + (float(e.get("screen", 0.82)) - 1) * s
    drop = float(e.get("drop", 0.16)) * H * s
    f = to_f(img)
    if s < 1:
        f = zoom_blur(cv2.resize(f, (W // 2, H // 2)), W / 4, H / 4, float(e.get("blur", 0.12)) * (1 - s), 10)
        f = cv2.resize(f, (W, H))
    sw, sh = int(W * sc), int(H * sc)
    pic = cv2.resize(f, (sw, sh), interpolation=cv2.INTER_AREA)
    out = np.zeros_like(f)
    x0, y0 = (W - sw) // 2, int(drop + (H - sh) * 0.15 * s)
    y1 = min(H, y0 + sh)
    out[y0:y1, x0:x0 + sw] = pic[:y1 - y0]
    # screen light spills on the room below
    light = fast_blur(out, 0.08 * H) * 0.6
    out = np.maximum(out, light)
    ck = ctx.setdefault("cache", {})
    key = ("aud", W, H, int(e.get("rows", 2)), int(e.get("seed", 4)))
    if key not in ck:
        ck[key] = _audience(W, H, int(e.get("rows", 2)), int(e.get("seed", 4)), k)
    a, rim = ck[key]
    yoff = int((1 - s) * 0.25 * H)                            # the crowd rises in with the slide
    if yoff:
        a = np.vstack([np.zeros((yoff, W), np.float32), a[:-yoff]])
        rim = np.vstack([np.zeros((yoff, W), np.float32), rim[:-yoff]])
    scr = pic.mean(axis=(0, 1))
    out = out * (1 - a[..., None]) + rim[..., None] * np.clip(scr * 1.8, 0, 1) * 0.6
    return to_u8(out)


def _read_still(e, ctx, img_now):
    ck = ctx.setdefault("cache", {})
    key = ("bgplate", e.get("src"), e.get("src_t"), e.get("image"))
    if key in ck:
        return ck[key]
    pl = None
    if e.get("image"):
        pl = cv2.imread(e["image"])
    elif e.get("src"):
        cap = cv2.VideoCapture(e["src"])
        cap.set(cv2.CAP_PROP_POS_MSEC, float(e.get("src_t", 0.0)) * 1000)
        ok, pl = cap.read()
        cap.release()
        pl = pl if ok else None
    if pl is None:
        if img_now is None:
            return None
        pl = img_now.copy()
    W, H = ctx["W"], ctx["H"]
    h, w = pl.shape[:2]
    s = max(W / w, H / h)
    pl = cv2.resize(pl, (int(round(w * s)), int(round(h * s))))
    y0, x0 = (pl.shape[0] - H) // 2, (pl.shape[1] - W) // 2
    ck[key] = pl[y0:y0 + H, x0:x0 + W].copy()
    return ck[key]


def ly_bg_plate(T, e, ctx):
    sp = span(T, e, ctx, default_dur=1.0)
    if sp is None:
        return None
    W, H, fps = ctx["W"], ctx["H"], ctx["fps"]
    plate = ctx.get("plate")
    base = _read_still(e, ctx, plate if (e.get("freeze") or not (e.get("src") or e.get("image"))) else None)
    if base is None:
        return None
    t_loc = sp[1] / fps
    f = to_f(base)
    d = float(e.get("desat", 0.85))
    g = f.mean(axis=2, keepdims=True)
    f = f * (1 - d) + g * d
    if e.get("tint"):
        f = f * 0.6 + g * bgr(e["tint"]) * 0.4
    f = f * float(e.get("wash", 0.6)) + float(e.get("lift", 62)) / 255
    z = 1 + float(e.get("zoom", 0.04)) * t_loc
    bc = e.get("blur_center", [0.43, 0.15])
    small = cv2.resize(f, (W // 2, H // 2), interpolation=cv2.INTER_AREA)
    small = zoom_blur(small, bc[0] * W / 2, bc[1] * H / 2, float(e.get("blur", 0.16)), 12, z)
    f = cv2.resize(small, (W, H), interpolation=cv2.INTER_LINEAR)
    st = float(e.get("strip", 0.05))
    if st > 0:
        n = max(2, int(st * H * 2))
        y = np.linspace(0, 1, n, dtype=np.float32)
        w8 = np.clip(1 - np.sqrt(y), 0, 1)[:, None, None]       # white at the top, sqrt falloff
        f[:n] = f[:n] * (1 - w8) + (248 / 255) * w8
    a = float(e.get("opacity", 1.0))
    f = np.clip(f, 0, 1)
    return np.dstack([f * a, np.full((H, W, 1), a, np.float32)])


def _load_cube(path):
    size, rows = None, []
    with open(path) as fh:
        for ln in fh:
            ln = ln.strip()
            if not ln or ln.startswith("#"):
                continue
            if ln.upper().startswith("LUT_3D_SIZE"):
                size = int(ln.split()[-1])
            elif ln[0].isdigit() or ln[0] in "-.":
                rows.append([float(x) for x in ln.split()[:3]])
    lut = np.array(rows, np.float32).reshape(size, size, size, 3)  # [b][g][r] -> rgb (red fastest)
    return lut


def apply_cube(f_bgr, lut):
    """trilinear .cube LUT on float BGR 0..1."""
    n = lut.shape[0]
    r, g, b = f_bgr[..., 2] * (n - 1), f_bgr[..., 1] * (n - 1), f_bgr[..., 0] * (n - 1)
    r0, g0, b0 = [np.clip(np.floor(x).astype(np.int32), 0, n - 2) for x in (r, g, b)]
    fr, fg, fb = (r - r0)[..., None], (g - g0)[..., None], (b - b0)[..., None]
    out = 0
    for db in (0, 1):
        for dg in (0, 1):
            for dr in (0, 1):
                w = (fb if db else 1 - fb) * (fg if dg else 1 - fg) * (fr if dr else 1 - fr)
                out = out + w * lut[b0 + db, g0 + dg, r0 + dr]
    return out[..., ::-1]


def fx_finish(img, T, e, ctx):
    if _active(T, e, ctx, default_dur=1e6) is None:
        return img
    k = ctx["k"]
    f = to_f(img)
    if e.get("paint"):
        p = int(e["paint"])
        f = cv2.bilateralFilter(f, max(3, int(5 * k)) | 1, 0.08 * p, 3 * k * p)
    if e.get("lut"):
        ck = ctx.setdefault("cache", {})
        key = ("lut", e["lut"])
        if key not in ck:
            ck[key] = _load_cube(e["lut"])
        m = float(e.get("lut_mix", 1.0))
        f = f * (1 - m) + apply_cube(np.clip(f, 0, 1), ck[key]) * m
    amt = float(e.get("sharpen", 0.6))
    if amt:
        bl = cv2.GaussianBlur(f, (0, 0), float(e.get("radius", 1.2)) * k)
        f = f + (f - bl) * amt
    v = float(e.get("vignette", 0.0))
    if v:
        H, W = f.shape[:2]
        yy, xx = np.ogrid[:H, :W]
        rr = ((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2
        f = f * (1 - v * np.clip(rr - 0.3, 0, 1))[..., None]
    gr = float(e.get("grain", 0.03))
    if gr:
        H, W = f.shape[:2]
        r = rng(ctx, T, 4242)
        n = r.standard_normal((H // 2, W // 2)).astype(np.float32)
        n = cv2.resize(n, (W, H), interpolation=cv2.INTER_LINEAR)[..., None]
        f = f + n * gr * (0.6 + 0.4 * (1 - np.abs(f - 0.5) * 2))   # grain sits in the mids
    return to_u8(f)


EFFECTS = {
    "ink": fx_ink,
    "bw_hard": fx_bw_hard,
    "white_box": fx_white_box,
    "theater": fx_theater,
    "finish": fx_finish,
}
LAYERS = {"bg_plate": ly_bg_plate}
DEFAULT_Z = {"bg_plate": "behind"}


def _cli():
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("still"); ap.add_argument("out"); ap.add_argument("name")
    ap.add_argument("--json", default="{}"); ap.add_argument("--matte"); ap.add_argument("--n", type=int, default=30)
    a = ap.parse_args()
    img = cv2.imread(a.still)
    m = cv2.imread(a.matte, 0).astype(np.float32) / 255 if a.matte else None
    if m is not None and m.shape != img.shape[:2]:
        m = cv2.resize(m, (img.shape[1], img.shape[0]))
    e = {"t": 0.0, "t0": 0.0, "dur": 2.0}
    e.update(json.loads(a.json))
    T = a.n / 60.0
    ctx = still_ctx(img, m, T)
    if a.name in EFFECTS:
        out = EFFECTS[a.name](img, T, e, ctx)
    else:
        lay = LAYERS[a.name](T, e, ctx)
        out = img if lay is None else apply_layer(img, lay, m, "behind")
    cv2.imwrite(a.out, out)
    print(a.out)


if __name__ == "__main__":
    _cli()
