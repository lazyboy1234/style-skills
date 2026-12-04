# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "opencv-python-headless<5", "pillow"]
# ///
"""Shared compositing helpers and the plug-in contract for render_edl.py (v4).

Plug-ins: any file scripts/fx_*.py (and scripts/kinetic.py) may export
    EFFECTS = {"name": fn}   # fn(img uint8 HxWx3 BGR, T, e, ctx) -> uint8 HxWx3 BGR
    LAYERS  = {"name": fn}   # fn(T, e, ctx) -> None | float32 HxWx4 premultiplied BGRA in 0..1
discover() imports them all; a name clash (between two plug-ins, or with fxlib / built-in names) is an error
that names both files. See references/edl-schema.md (v4 keys) for the ctx contract.

Helpers every module shares (M3 text, M4 eyes, M5 light all use these, never their own copies):
    frame_of(t, fps)            integer frame of an edit or source time: floor(t*fps + 1e-6)
    ease(name, u)               linear, in_cubic, out_cubic, in_out_cubic, out_expo, in_expo, out_back, in_out_sine
    composite_over(img, rgba)   premultiplied BGRA over a uint8 BGR frame
    blend(img, layer, mode)     over | screen | add | multiply, with an optional alpha
    deep_glow(em, k)            four stacked gaussians (radii 4, 12, 32, 80 px at 1080p): the AE "Deep Glow" look
    streak(em, length, angle)   anamorphic light streak through bright points
    rect_layer(...)             a solid premultiplied box (demo layer, title bars, white boxes)
"""
import glob, importlib.util, math, os
import numpy as np, cv2

HERE = os.path.dirname(os.path.abspath(__file__))


def frame_of(t, fps):
    """integer frame index of time t (s): floor(t*fps + 1e-6). Use it once per time; never sum float frames."""
    return int(math.floor(t * fps + 1e-6))


def _back(u, s=1.70158):
    u -= 1
    return u * u * ((s + 1) * u + s) + 1


EASES = {
    "linear": lambda u: u,
    "in_cubic": lambda u: u ** 3,
    "out_cubic": lambda u: 1 - (1 - u) ** 3,
    "in_out_cubic": lambda u: 4 * u ** 3 if u < 0.5 else 1 - (-2 * u + 2) ** 3 / 2,
    "out_expo": lambda u: 1.0 if u >= 1 else 1 - 2 ** (-10 * u),
    "in_expo": lambda u: 0.0 if u <= 0 else 2 ** (10 * u - 10),
    "out_back": _back,
    "in_out_sine": lambda u: (1 - math.cos(math.pi * u)) / 2,
}


def ease(name, u):
    """eased 0..1 for progress u (clamped). name from EASES (also 'ease_in_out_cubic' style aliases)."""
    u = min(1.0, max(0.0, float(u)))
    name = (name or "linear").replace("ease_", "")
    return float(EASES.get(name, EASES["linear"])(u))


def window(T, e, fps, default_dur=0.5):
    """(u, active) for a layer/effect item with t0/t1 (or t + dur): u = 0..1 progress inside the window."""
    t0 = float(e.get("t0", e.get("t", 0.0)))
    t1 = float(e.get("t1", t0 + e.get("dur", default_dur)))
    if not (frame_of(t0, fps) <= frame_of(T, fps) < max(frame_of(t1, fps), frame_of(t0, fps) + 1)):
        return 0.0, False
    return (T - t0) / max(1e-6, t1 - t0), True


def composite_over(img, rgba, alpha=1.0):
    """premultiplied float BGRA (0..1) over uint8 BGR; returns uint8 BGR."""
    if rgba is None:
        return img
    a = rgba[..., 3:4] * alpha
    f = img.astype(np.float32) * (1.0 / 255)
    out = f * (1 - a) + rgba[..., :3] * alpha
    return (np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8)


def blend(img, layer, mode="over", alpha=1.0):
    """blend a premultiplied BGRA float layer (or a BGR float 0..1 emission) onto uint8 BGR img."""
    if layer is None:
        return img
    if mode == "over":
        return composite_over(img, layer, alpha)
    f = img.astype(np.float32) * (1.0 / 255)
    c = layer[..., :3] * alpha
    if mode == "screen":
        out = 1 - (1 - f) * (1 - np.clip(c, 0, 1))
    elif mode == "add":
        out = f + c
    elif mode == "multiply":
        a = layer[..., 3:4] * alpha if layer.shape[2] == 4 else 1.0
        straight = np.where(a > 1e-4, c / np.maximum(a, 1e-4), 1.0) if layer.shape[2] == 4 else c
        out = f * (1 - a) + f * straight * a
    else:
        raise ValueError(f"blend mode {mode} (over|screen|add|multiply)")
    return (np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8)


def deep_glow(em, k=1.0, radii=(4, 12, 32, 80), gains=(1.0, 0.8, 0.6, 0.45)):
    """stacked gaussian glow of an emission image (float, any channels). Big radii run at quarter size."""
    out = np.zeros_like(em, dtype=np.float32)
    h, w = em.shape[:2]
    for r, g in zip(radii, gains):
        r = max(1.0, r * k)
        if r >= 24:
            s = cv2.resize(em, (max(2, w // 4), max(2, h // 4)), interpolation=cv2.INTER_AREA)
            s = cv2.GaussianBlur(s, (0, 0), r / 4)
            out += g * cv2.resize(s, (w, h), interpolation=cv2.INTER_LINEAR).reshape(out.shape)
        else:
            out += g * cv2.GaussianBlur(em, (0, 0), r).reshape(out.shape)
    return out


def streak(em, length=220, angle=0.0, gain=6.0):
    """anamorphic streak: exponential 1D kernel along angle (deg, 0 = horizontal) through bright points."""
    length = max(4, int(length))
    kx = np.exp(-np.abs(np.arange(-length, length + 1)) / (length / 4)).astype(np.float32)
    kx /= kx.sum()
    if not angle:
        return cv2.filter2D(em, -1, kx[None, :] * gain)
    n = 2 * length + 1
    ker = np.zeros((n, n), np.float32)
    ker[length, :] = kx
    M = cv2.getRotationMatrix2D((length, length), angle, 1.0)
    ker = cv2.warpAffine(ker, M, (n, n))
    ker *= 1.0 / max(1e-6, ker.sum())
    return cv2.filter2D(em, -1, ker * gain)


def rect_layer(W, H, box, color_bgr=(0, 0, 255), alpha=1.0, feather=0.0, radius=0):
    """premultiplied BGRA float box. box = (x0, y0, x1, y1) in output pixels."""
    a = np.zeros((H, W), np.float32)
    x0, y0, x1, y1 = [int(round(v)) for v in box]
    if radius:
        cv2.rectangle(a, (x0 + radius, y0), (x1 - radius, y1), 1.0, -1)
        cv2.rectangle(a, (x0, y0 + radius), (x1, y1 - radius), 1.0, -1)
        for cx, cy in ((x0 + radius, y0 + radius), (x1 - radius, y0 + radius), (x0 + radius, y1 - radius), (x1 - radius, y1 - radius)):
            cv2.circle(a, (cx, cy), radius, 1.0, -1, cv2.LINE_AA)
    else:
        cv2.rectangle(a, (x0, y0), (x1, y1), 1.0, -1)
    if feather:
        a = cv2.GaussianBlur(a, (0, 0), feather)
    a *= alpha
    col = np.array(color_bgr, np.float32) / 255
    return np.dstack([a[..., None] * col, a])


def _load(path):
    name = "animeedit_" + os.path.splitext(os.path.basename(path))[0]
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def discover(scripts_dir=HERE, reserved=None, strict=False):
    """import every scripts_dir/fx_*.py; return (effects, layers, origin) where origin maps name -> file.
    reserved: {name: source} already taken (built-ins, fxlib). Clash -> SystemExit naming both files.
    A plug-in that fails to import is skipped with a warning (strict=True raises), so a missing optional
    dependency in one module never stops a render that does not use it."""
    effects, lays, origin = {}, {}, dict(reserved or {})
    extra = [os.path.join(scripts_dir, "kinetic.py")]  # kinetic type + kit layers live outside the fx_ prefix
    for path in sorted(glob.glob(os.path.join(scripts_dir, "fx_*.py"))) + [q for q in extra if os.path.exists(q)]:
        try:
            mod = _load(path)
        except Exception as ex:  # optional extras (rembg, torch...) may be missing
            if strict:
                raise
            print(f"  plug-in {os.path.basename(path)} skipped: {type(ex).__name__}: {ex}")
            continue
        for kind, src, dst in (("effect", getattr(mod, "EFFECTS", {}), effects), ("layer", getattr(mod, "LAYERS", {}), lays)):
            for name, fn in src.items():
                if name in origin:
                    raise SystemExit(f"plug-in name clash: {kind} '{name}' in {os.path.basename(path)} "
                                     f"and {origin[name]}")
                origin[name] = os.path.basename(path)
                dst[name] = fn
    return effects, lays, origin


# ---- built-in layers (always available) --------------------------------------------------------------------

def layer_box(T, e, ctx):
    """solid box (demo / title bar / white box). box: [x0,y0,x1,y1] output fractions; color RGB; alpha;
    feather px@1080; radius px@1080; pop: frames of scale-in."""
    u, on = window(T, e, ctx["fps"])
    if not on:
        return None
    W, H, k = ctx["W"], ctx["H"], ctx["k"]
    b = e.get("box", [0.3, 0.2, 0.7, 0.6])
    x0, y0, x1, y1 = b[0] * W, b[1] * H, b[2] * W, b[3] * H
    pop = int(e.get("pop", 0))
    if pop:
        fi = ctx["gf"] - frame_of(e.get("t0", e.get("t", 0.0)), ctx["fps"])
        s = ease("out_back", min(1.0, (fi + 1) / pop))
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        x0, x1 = cx + (x0 - cx) * s, cx + (x1 - cx) * s
        y0, y1 = cy + (y0 - cy) * s, cy + (y1 - cy) * s
    r, g, bl = e.get("color", [230, 30, 40])
    return rect_layer(W, H, (x0, y0, x1, y1), (bl, g, r), float(e.get("alpha", 1.0)),
                      float(e.get("feather", 0.0)) * k, int(e.get("radius", 0) * k))


def layer_glow_matte(T, e, ctx):
    """rim light from the subject matte: deep glow of the matte edge in a colour (behind the subject reads as
    an aura; 'front' reads as a rim). color RGB, gain."""
    _, on = window(T, e, ctx["fps"])
    if not on:
        return None
    m = ctx["matte"]()
    if m is None:
        return None
    edge = np.clip(m - cv2.erode(m, np.ones((5, 5), np.uint8)), 0, 1) if e.get("edge", True) else m
    r, g, b = e.get("color", [120, 200, 255])
    em = edge[..., None] * (np.array([b, g, r], np.float32) / 255)
    gl = deep_glow(em, ctx["k"]) * float(e.get("gain", 1.0))
    a = np.clip(gl.max(axis=2, keepdims=True), 0, 1)
    return np.dstack([np.clip(gl, 0, 1), a])


BUILTIN_LAYERS = {"box": layer_box, "glow_matte": layer_glow_matte}
