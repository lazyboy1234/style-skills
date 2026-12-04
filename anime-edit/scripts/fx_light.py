# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "opencv-python-headless<5", "pillow"]
# ///
"""Light effects for render_edl.py (v4 plug-in): deep glow, branching lightning, sparks/embers/dust, flash
stutter, bloom flash and screen/add overlays of real clips. Catalogue and accent-weight menu: references/effects-v4.md.

Plug-in contract (references/edl-schema.md): EFFECTS{name: fn(img, T, e, ctx) -> img}, LAYERS{name: fn(T, e, ctx) -> premult
BGRA float | None}. Effects live in the EDL "fx" list ({"t", "type", ...}); layers in "layers"
({"type", "t0", "t1", "z": "behind"|"front"|"over", ...}). Every size is given at 1080p and scaled by ctx["k"].
Every random choice is seeded from the frame index, so a re-render gives the same pixels.

EFFECTS
  deep_glow     {"t","t1"|"dur", "threshold":0.80 (0.9+ on white-haired or bright anime frames), "gain":0.55, "tint":[r,g,b]|null, "radii":[4,12,32,80]}
                AE Deep Glow: only pixels above threshold glow, four stacked gaussians, screen-added.
  flash_stutter {"t", "frames":[0,2], "peak":0.9, "tint":[255,255,255], "tail":0.35}
                FicTic 1-3 frame exposure jumps: frame offsets from t that blow toward tint; tail = next frame.
  bloom_flash   {"t", "dur":0.30, "peak":0.92, "rise":0.25, "blur":0.03}
                frame blows out to near white with a wide bloom and blur, then decays (white bloom into a jump).

LAYERS
  lightning  {"t0","t1","z":"behind", "bolts":3, "from":"edge"|[x,y]|[[x,y],..], "to":"subject"|[x,y]|..,
              "color":[120,175,255], "width":3, "branches":0.45, "reseed_every":2, "flicker":0.35,
              "dim":0.35, "spill":0.25, "glow":1.0, "seed":1}
             midpoint-displacement bolts with forks; behind the subject (host re-pastes the matte on top),
             darkens the plate by `dim` and lights it blue by `spill`. "to":"subject" aims at the matte box.
  sparks     {"t0","t1","z":"front", "origin":[x,y]|"bottom"|"subject", "rate":260, "speed":0.85, "dir":-90,
              "spread":70, "gravity":0.9, "drag":1.2, "life":[0.3,0.9], "size":2.2, "streak":1.0,
              "color":[255,170,80], "glow":0.8, "seed":3}  orange-white additive streaks, speed in H/s.
  embers     same keys, slow upward drift with wobble (rate 45, life 1.5-3 s, from the bottom edge).
  dust       same keys, small pale motes drifting sideways across the frame (rate 60, life 2-4 s).
  overlay    {"t0","t1","z":"front", "clip":"/abs/path.mp4", "in":0.0, "speed":1.0, "blend":"screen"|"add",
              "opacity":1.0, "fit":"cover", "key":0.06, "tint":[r,g,b]|null, "loop":true}
             a lightning / fire / spark pack shot on black, read in place, blended screen or add.

CLI (preview one effect on a still):
  python3 scripts/fx_light.py still.jpg out.jpg lightning [--json '{"bolts":4}'] [--matte matte.png]
"""
import json, math, os, sys

import numpy as np, cv2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from layers import deep_glow as _deep_glow, frame_of, ease
except Exception:  # standalone use without the M1 host
    def frame_of(t, fps):
        return int(math.floor(t * fps + 1e-6))

    def ease(name, u):
        u = min(1.0, max(0.0, float(u)))
        return 1 - (1 - u) ** 3 if name == "out_cubic" else u

    def _deep_glow(em, k=1.0, radii=(4, 12, 32, 80), gains=(1.0, 0.8, 0.6, 0.45)):
        out = np.zeros_like(em, dtype=np.float32)
        h, w = em.shape[:2]
        for r, g in zip(radii, gains):
            r = max(1.0, r * k)
            s = cv2.resize(em, (max(2, w // 4), max(2, h // 4)), interpolation=cv2.INTER_AREA) if r >= 24 else em
            s = cv2.GaussianBlur(s, (0, 0), r / 4 if r >= 24 else r)
            out += g * (cv2.resize(s, (w, h)) if r >= 24 else s).reshape(out.shape)
        return out


# ---------- shared helpers (fx_blur / fx_look import these) ----------
def span(T, e, ctx, default_dur=0.5):
    """(u 0..1, n local frame, nframes) for an item with t/t0 and t1/dur/frames; None when inactive."""
    fps = ctx["fps"]
    t0 = float(e.get("t0", e.get("t", 0.0)))
    f0 = frame_of(t0, fps)
    if "frames" in e and isinstance(e["frames"], (int, float)):
        nf = int(e["frames"])
    elif "t1" in e:
        nf = frame_of(float(e["t1"]), fps) - f0
    else:
        nf = int(round(float(e.get("dur", default_dur)) * fps))
    nf = max(1, nf)
    n = frame_of(T, fps) - f0
    if n < 0 or n >= nf:
        return None
    return n / max(1, nf - 1), n, nf


def rng(ctx, T, salt=0):
    if "rng" in ctx and callable(ctx["rng"]):
        try:
            return ctx["rng"](salt)
        except TypeError:
            pass
    return np.random.default_rng((frame_of(T, ctx["fps"]) * 7919 + int(salt) * 104729 + 17) % (2 ** 32))


def bgr(c, default=(255, 255, 255)):
    """RGB list (0-255) -> float BGR 0..1 array."""
    c = default if c is None else c
    return np.array([c[2], c[1], c[0]], np.float32) / 255.0


def to_f(img):
    return img.astype(np.float32) * (1.0 / 255)


def to_u8(f):
    return (np.clip(f, 0, 1) * 255 + 0.5).astype(np.uint8)


def fast_blur(x, sigma):
    """gaussian blur; big sigmas run at reduced size (same look, 10-20x faster)."""
    if sigma <= 0:
        return x
    if sigma < 10:
        return cv2.GaussianBlur(x, (0, 0), sigma)
    h, w = x.shape[:2]
    s = max(2, int(sigma / 4))
    small = cv2.resize(x, (max(2, w // s), max(2, h // s)), interpolation=cv2.INTER_AREA)
    small = cv2.GaussianBlur(small, (0, 0), sigma / s)
    return cv2.resize(small, (w, h), interpolation=cv2.INTER_LINEAR).reshape(x.shape)


def get_matte(ctx):
    m = ctx.get("matte")
    try:
        return m() if callable(m) else m
    except Exception:
        return None


def matte_box(ctx, pad=0.0):
    """subject bbox (x0,y0,x1,y1) in output px from the matte, or None."""
    a = get_matte(ctx)
    if a is None:
        return None
    ys, xs = np.nonzero(a > 0.5)
    if len(xs) < 50:
        return None
    x0, x1, y0, y1 = np.percentile(xs, 2), np.percentile(xs, 98), np.percentile(ys, 2), np.percentile(ys, 98)
    return x0 - pad, y0 - pad, x1 + pad, y1 + pad


def point(p, ctx, r, kind="to"):
    """resolve a point spec to output px: [x,y] fractions | 'edge' | 'top' | 'subject' | 'center'."""
    W, H = ctx["W"], ctx["H"]
    if isinstance(p, (list, tuple)) and len(p) == 2 and not isinstance(p[0], (list, tuple)):
        return np.array([p[0] * W, p[1] * H], float)
    if p == "subject":
        b = matte_box(ctx)
        if b is not None:
            x0, y0, x1, y1 = b
            return np.array([r.uniform(x0 + 0.2 * (x1 - x0), x1 - 0.2 * (x1 - x0)),
                             r.uniform(y0 + 0.15 * (y1 - y0), y0 + 0.6 * (y1 - y0))], float)
        p = "center"
    if p == "center":
        return np.array([W * r.uniform(0.4, 0.6), H * r.uniform(0.4, 0.6)], float)
    if p == "top":
        return np.array([r.uniform(0, W), -5.0], float)
    side = r.integers(0, 4) if p == "edge" else 0
    if side == 0:
        return np.array([r.uniform(0, W), -5.0], float)
    if side == 1:
        return np.array([W + 5.0, r.uniform(0, H * 0.7)], float)
    if side == 2:
        return np.array([-5.0, r.uniform(0, H * 0.7)], float)
    return np.array([r.uniform(0, W), r.uniform(0, H * 0.25)], float)


# ---------- EFFECTS ----------
def fx_deep_glow(img, T, e, ctx):
    if "t" in e and span(T, e, ctx, default_dur=1e6) is None:
        return img
    f = to_f(img)
    lum = f.max(axis=2)
    th = float(e.get("threshold", 0.80))
    m = np.clip((lum - th) / max(1e-3, 1 - th), 0, 1)[..., None]
    em = f * m
    if e.get("tint"):
        em = em * 0.4 + m * bgr(e["tint"]) * 0.6
    radii = tuple(e.get("radii", (4, 12, 32, 80)))
    g = _deep_glow(em, ctx["k"], radii=radii) * float(e.get("gain", 0.55))
    return to_u8(1 - (1 - f) * (1 - np.clip(g, 0, 1)))


def fx_flash_stutter(img, T, e, ctx):
    fps = ctx["fps"]
    n = frame_of(T, fps) - frame_of(e["t"], fps)
    frames = e.get("frames", [0, 2])
    if isinstance(frames, (int, float)):
        frames = list(range(int(frames)))
    peak = float(e.get("peak", 0.9))
    if n in frames:
        s = peak
    elif (n - 1) in frames and (n not in frames):
        s = peak * float(e.get("tail", 0.35))
    else:
        return img
    f = to_f(img)
    tint = bgr(e.get("tint", [255, 255, 255]))
    expo = np.clip(f * (1 + 2.5 * s), 0, 1)                    # exposure push keeps the drawing readable
    out = expo * (1 - s * 0.75) + tint * (s * 0.75)
    return to_u8(out)


def fx_bloom_flash(img, T, e, ctx):
    sp = span(T, e, ctx, default_dur=0.30)
    if sp is None:
        return img
    u = sp[0]
    rise = float(e.get("rise", 0.25))
    a = ease("out_cubic", u / rise) if u < rise else (1 - (u - rise) / (1 - rise)) ** 1.6
    a *= float(e.get("peak", 0.92))
    f = to_f(img)
    H = ctx["H"]
    bl = fast_blur(f, max(1.0, float(e.get("blur", 0.03)) * H * a))
    glow = fast_blur(np.clip(f * 1.6 - 0.3, 0, 1), 0.05 * H)
    out = 1 - (1 - bl) * (1 - glow * a * 1.4)
    out = out * (1 - a * 0.85) + a * 0.85 * np.float32(0.97)
    return to_u8(out)


# ---------- lightning ----------
def _bolt(p0, p1, disp, depth, r, branch_p, pts, forks):
    """in-order midpoint displacement; pts collects the main chain, forks collects branch chains."""
    if depth == 0:
        pts.append(p1)
        return
    d = p1 - p0
    nrm = np.array([-d[1], d[0]]) / (np.linalg.norm(d) + 1e-6)
    m = (p0 + p1) / 2 + nrm * r.normal(0, disp)
    _bolt(p0, m, disp / 2, depth - 1, r, branch_p, pts, forks)
    if branch_p > 0 and depth >= 3 and r.random() < branch_p:
        ang = r.normal(0, 0.55)
        R = np.array([[math.cos(ang), -math.sin(ang)], [math.sin(ang), math.cos(ang)]])
        end = m + R @ (d * r.uniform(0.3, 0.6))
        ch = [m]
        _bolt(m, end, disp / 2.2, depth - 1, r, branch_p * 0.5, ch, forks)
        forks.append((np.array(ch), 0.55))
    _bolt(m, p1, disp / 2, depth - 1, r, branch_p, pts, forks)


def bolt_paths(p0, p1, r, branches=0.45, depth=8, jag=0.18):
    """main chain + forks as [(Nx2 array, weight)], points in px."""
    L = float(np.linalg.norm(p1 - p0))
    pts, forks = [p0], []
    _bolt(np.asarray(p0, float), np.asarray(p1, float), L * jag, depth, r, branches, pts, forks)
    return [(np.array(pts), 1.0)] + forks


def ly_lightning(T, e, ctx):
    sp = span(T, e, ctx)
    if sp is None:
        return None
    W, H, k, fps = ctx["W"], ctx["H"], ctx["k"], ctx["fps"]
    n = sp[1]
    every = max(1, int(e.get("reseed_every", 2)))
    gen = frame_of(T, fps) // every
    r = np.random.default_rng((gen * 7907 + int(e.get("seed", 1)) * 31) % (2 ** 32))
    fr = rng(ctx, T, 991)
    flick = float(e.get("flicker", 0.35))
    inten = 1.0 if fr.random() > flick * 0.5 else fr.uniform(0.15, 0.6)
    if fr.random() < flick * 0.25:
        inten = 0.0                                                # a dark frame between strikes
    fade_in = min(1.0, (n + 1) / max(1, int(e.get("fade_frames", 2))))
    inten *= fade_in
    core = np.zeros((H, W), np.float32)
    froms, tos = e.get("from", "edge"), e.get("to", "subject")
    nb = int(e.get("bolts", 3))
    for b in range(nb):
        f_ = froms[b % len(froms)] if isinstance(froms, list) and froms and isinstance(froms[0], (list, tuple)) else froms
        t_ = tos[b % len(tos)] if isinstance(tos, list) and tos and isinstance(tos[0], (list, tuple)) else tos
        p0, p1 = point(f_, ctx, r), point(t_, ctx, r)
        for path, wgt in bolt_paths(p0, p1, r, float(e.get("branches", 0.45)), int(e.get("depth", 8))):
            th = max(1, int(round(float(e.get("width", 3)) * k * wgt)))
            cv2.polylines(core, [np.round(path).astype(np.int32)], False, float(wgt), th, cv2.LINE_AA)
    col = bgr(e.get("color", [120, 175, 255]))
    gl = _deep_glow(core[..., None], k, radii=(3, 10, 30, 95), gains=(1.6, 1.3, 1.1, 0.9))[..., 0] * float(e.get("glow", 1.0))
    em = np.clip(core[..., None] * 1.0 + gl[..., None] * col, 0, 1) * inten
    spill = float(e.get("spill", 0.25))
    if spill:
        em = em + fast_blur(core, 0.18 * H)[..., None] * col * (spill * 8 * inten)
    dim = float(e.get("dim", 0.35))
    a = np.full((H, W, 1), dim, np.float32)
    em = np.clip(em, 0, 1)
    return np.dstack([em, a]).astype(np.float32)


# ---------- particles ----------
_PRESETS = {
    "sparks": dict(origin="bottom", rate=260, speed=0.85, dir=-90, spread=70, gravity=0.9, drag=1.2,
                   life=[0.3, 0.9], size=2.2, streak=1.0, color=[255, 170, 80], glow=0.8, wobble=0.0, alpha=1.0),
    "embers": dict(origin="bottom", rate=45, speed=0.12, dir=-90, spread=40, gravity=-0.03, drag=0.4,
                   life=[1.5, 3.0], size=2.6, streak=0.25, color=[255, 120, 40], glow=1.0, wobble=0.04, alpha=0.9),
    "dust": dict(origin="frame", rate=60, speed=0.05, dir=-10, spread=60, gravity=0.0, drag=0.2,
                 life=[2.0, 4.0], size=1.6, streak=0.0, color=[235, 230, 220], glow=0.4, wobble=0.02, alpha=0.45),
}


def _origin(o, ctx, r, n):
    W, H = ctx["W"], ctx["H"]
    if o == "bottom":
        return np.stack([r.uniform(0, W, n), np.full(n, H + 4.0)], 1)
    if o == "frame":
        return np.stack([r.uniform(0, W, n), r.uniform(0, H, n)], 1)
    if o == "subject":
        b = matte_box(ctx)
        if b is not None:
            return np.stack([r.uniform(b[0], b[2], n), r.uniform(b[1], b[3], n)], 1)
        return np.stack([r.uniform(0.3 * W, 0.7 * W, n), r.uniform(0.3 * H, 0.7 * H, n)], 1)
    x, y = o
    jit = 0.01 * H
    return np.stack([x * W + r.normal(0, jit, n), y * H + r.normal(0, jit, n)], 1)


def _particles(kind):
    def fn(T, e, ctx):
        if span(T, e, ctx, default_dur=2.0) is None:
            return None
        P = dict(_PRESETS[kind])
        P.update({k_: v for k_, v in e.items() if k_ in P})
        W, H, k, fps = ctx["W"], ctx["H"], ctx["k"], ctx["fps"]
        t0 = float(e.get("t0", e.get("t", 0.0)))
        tau = T - t0
        lmin, lmax = P["life"]
        rate = float(P["rate"])
        # particles are born on a fixed 1/rate grid; each one's motion is analytic in its own seed
        i0 = max(0, int(math.floor((tau - lmax) * rate)))
        i1 = int(math.floor(tau * rate))
        if i1 < i0:
            return None
        idx = np.arange(i0, i1 + 1)
        seed = int(e.get("seed", 3))
        # per-particle randoms derived from index for stability across frames
        def u(salt):
            x = np.sin(idx * 12.9898 + salt * 78.233 + seed * 3.17) * 43758.5453
            return x - np.floor(x)
        born = idx / rate
        age = tau - born
        life = lmin + (lmax - lmin) * u(1)
        alive = (age >= 0) & (age < life)
        if not alive.any():
            return None
        idx, age, life = idx[alive], age[alive], life[alive]
        ang = np.deg2rad(P["dir"] + (u(2) - 0.5) * P["spread"])
        spd = P["speed"] * H * (0.45 + 0.9 * u(3))
        o = P["origin"]
        if isinstance(o, str):
            if o == "bottom":
                p0 = np.stack([u(4) * W, np.full(len(idx), H + 4.0)], 1)
            elif o == "frame":
                p0 = np.stack([u(4) * W, u(5) * H], 1)
            else:
                p0 = _origin(o, ctx, np.random.default_rng(seed + 5), len(idx))
        else:
            p0 = np.stack([o[0] * W + (u(4) - 0.5) * 0.03 * H, o[1] * H + (u(5) - 0.5) * 0.03 * H], 1)
        v0 = np.stack([np.cos(ang), np.sin(ang)], 1) * spd[:, None]
        dr = max(1e-3, P["drag"])
        g = P["gravity"] * H

        def pos(a):
            dec = (1 - np.exp(-dr * a)) / dr
            p = p0 + v0 * dec[:, None]
            p[:, 1] += g * (a - dec) / dr
            if P["wobble"]:
                p[:, 0] += np.sin(a * 3.0 + idx * 1.7) * P["wobble"] * H
            return p
        p1 = pos(age)
        sdt = max(1.0 / fps, 0.035 * P["streak"]) if P["streak"] else 0
        p_prev = pos(np.maximum(0, age - sdt)) if sdt else p1
        fade = np.clip(1 - age / life, 0, 1) ** 0.7 * np.clip(age / 0.04, 0, 1)
        core = np.zeros((H, W), np.float32)
        sz = P["size"] * k * (0.6 + 0.8 * u(6))
        for a_, b_, s_, f_ in zip(p_prev, p1, sz, fade):
            if not (-50 < b_[0] < W + 50 and -50 < b_[1] < H + 50):
                continue
            th = max(1, int(round(s_)))
            if sdt:
                cv2.line(core, (int(a_[0]), int(a_[1])), (int(b_[0]), int(b_[1])), float(f_), th, cv2.LINE_AA)
            else:
                cv2.circle(core, (int(b_[0]), int(b_[1])), th, float(f_), -1, cv2.LINE_AA)
        col = bgr(P["color"])
        hot = np.clip(core, 0, 1)[..., None]
        gl = _deep_glow(core[..., None], k, radii=(3, 10, 30), gains=(1.0, 0.7, 0.4))
        em = hot * (col * 0.5 + 0.5) + gl * col * P["glow"]   # white-hot core, coloured glow
        em = np.clip(em * P["alpha"], 0, 1)
        return np.dstack([em, np.zeros((H, W, 1), np.float32)])  # alpha 0 = pure additive
    fn.__name__ = "ly_" + kind
    fn.__doc__ = f"{kind} particle layer (additive). Keys: {sorted(_PRESETS[kind])}"
    return fn


# ---------- overlay of a real clip (lightning / fire pack on black) ----------
def ly_overlay(T, e, ctx):
    sp = span(T, e, ctx, default_dur=1.0)
    if sp is None:
        return None
    W, H = ctx["W"], ctx["H"]
    cache = ctx.setdefault("cache", {})
    key = ("overlay", e["clip"])
    if key not in cache:
        cap = cv2.VideoCapture(e["clip"])
        cache[key] = {"cap": cap, "fps": cap.get(cv2.CAP_PROP_FPS) or 30.0,
                      "n": int(cap.get(cv2.CAP_PROP_FRAME_COUNT)), "last": -1, "img": None}
    c = cache[key]
    t0 = float(e.get("t0", e.get("t", 0.0)))
    fi = int((float(e.get("in", 0.0)) + (T - t0) * float(e.get("speed", 1.0))) * c["fps"])
    if e.get("loop", True) and c["n"] > 0:
        fi %= c["n"]
    if fi != c["last"]:
        if fi != c["last"] + 1:
            c["cap"].set(cv2.CAP_PROP_POS_FRAMES, fi)
        ok, fr = c["cap"].read()
        if not ok:
            return None
        c["img"], c["last"] = fr, fi
    fr = c["img"]
    h, w = fr.shape[:2]
    s = max(W / w, H / h) if e.get("fit", "cover") == "cover" else min(W / w, H / h)
    fr = cv2.resize(fr, (int(round(w * s)), int(round(h * s))), interpolation=cv2.INTER_LINEAR)
    y0, x0 = (fr.shape[0] - H) // 2, (fr.shape[1] - W) // 2
    canvas = np.zeros((H, W, 3), np.uint8)
    sy0, sx0 = max(0, y0), max(0, x0)
    dy0, dx0 = max(0, -y0), max(0, -x0)
    hh, ww = min(H - dy0, fr.shape[0] - sy0), min(W - dx0, fr.shape[1] - sx0)
    canvas[dy0:dy0 + hh, dx0:dx0 + ww] = fr[sy0:sy0 + hh, sx0:sx0 + ww]
    f = to_f(canvas)
    kk = float(e.get("key", 0.06))
    f = np.clip((f - kk) / (1 - kk), 0, 1)                          # crush the pack's grey black
    if e.get("tint"):
        f = f.max(axis=2, keepdims=True) * bgr(e["tint"]) * 0.7 + f * 0.3
    f *= float(e.get("opacity", 1.0))
    if e.get("blend", "screen") == "add":
        return np.dstack([f, np.zeros((H, W, 1), np.float32)])
    return np.dstack([f, f.max(axis=2, keepdims=True)])            # premult over with a=max(c) ~ screen


EFFECTS = {
    "deep_glow": fx_deep_glow,
    "flash_stutter": fx_flash_stutter,
    "bloom_flash": fx_bloom_flash,
}
LAYERS = {
    "lightning": ly_lightning,
    "sparks": _particles("sparks"),
    "embers": _particles("embers"),
    "dust": _particles("dust"),
    "overlay": ly_overlay,
}
DEFAULT_Z = {"lightning": "behind", "sparks": "front", "embers": "front", "dust": "front", "overlay": "front"}


def still_ctx(img, matte=None, T=0.0, fps=60.0):
    """a minimal ctx for previews and tests (the real one comes from render_edl.py)."""
    H, W = img.shape[:2]
    return {"W": W, "H": H, "fps": fps, "k": H / 1080.0, "gf": frame_of(T, fps), "T": T,
            "frame_of": lambda t: frame_of(t, fps), "matte": (lambda: matte), "plate": img.copy(),
            "prev": img, "cache": {}}


def apply_layer(img, rgba, matte=None, z="front"):
    """composite for previews: behind layers go under the matte (subject re-paste), others on top."""
    f = to_f(img)
    out = f * (1 - rgba[..., 3:4]) + rgba[..., :3]
    if z == "behind" and matte is not None:
        a = matte[..., None]
        out = out * (1 - a) + f * a
    return to_u8(out)


def _cli():
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("still"); ap.add_argument("out"); ap.add_argument("name")
    ap.add_argument("--json", default="{}"); ap.add_argument("--matte"); ap.add_argument("--t", type=float, default=0.0)
    a = ap.parse_args()
    img = cv2.imread(a.still)
    m = cv2.imread(a.matte, 0).astype(np.float32) / 255 if a.matte else None
    if m is not None and m.shape != img.shape[:2]:
        m = cv2.resize(m, (img.shape[1], img.shape[0]))
    e = {"t": 0.0, "t0": 0.0, "dur": 2.0}
    e.update(json.loads(a.json))
    ctx = still_ctx(img, m, a.t)
    if a.name in EFFECTS:
        out = EFFECTS[a.name](img, a.t, e, ctx)
    else:
        lay = LAYERS[a.name](a.t, e, ctx)
        out = img if lay is None else apply_layer(img, lay, m, e.get("z", DEFAULT_Z.get(a.name, "front")))
    cv2.imwrite(a.out, out)
    print(a.out)


if __name__ == "__main__":
    _cli()
