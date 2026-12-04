# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "opencv-python-headless<5", "pillow"]
# ///
"""Named, parameterised effects for render_edl.py (catalogue with when-to-use notes: references/effects.md).

Every effect is an EDL fx item {"t": seconds, "type": NAME, ...params}. Timing params, by effect:
  frames  (flash-like: lasts N frames from t)      dur  (decays over dur seconds)      t1  (holds from t to t1)
Transitions (zoom_through, whip, spin) are centred on a cut at t and run `dur` seconds each side.

Stages (render order inside one frame):
  grade  colour, before geometry          geom   adds zoom / offset / roll to the frame's warp (motion-blurred)
  pixel  after the warp                     over   last, on top of flashes (text, bars, strobe)
The renderer keeps its built-in types (flash, invert, zoom, shake, blur, chroma, glow, mono) and sends every
other name here. Add an effect: write fn(img, T, e, ctx) (or geom(T, e, ctx) -> (dz, dx, dy, droll)), register it
in EFFECTS with its stage and a one-line note. ctx: W, H, k (1 full size, 0.5 preview), fps, prev (last output
frame), cache (dict), seed. Effects must be deterministic for a given frame (seed from the frame index).
"""
import math, os
import numpy as np, cv2

# (r, g, b gain, contrast, saturation, lift): character grades for "grade" fx and shot grades
CHAR_GRADES = {
    "sukuna": (1.12, 0.90, 0.84, 1.18, 1.18, -0.03),
    "sukuna_blood": (1.28, 0.78, 0.74, 1.25, 1.25, -0.04),
    "gojo": (0.88, 1.0, 1.16, 1.15, 1.15, -0.03),
    "purple": (1.06, 0.86, 1.18, 1.18, 1.2, -0.03),
    "jogo": (1.2, 0.98, 0.72, 1.15, 1.2, -0.02),
    "mahoraga": (0.95, 1.02, 1.08, 1.2, 0.8, -0.02),
    "yuji": (1.08, 0.98, 0.92, 1.1, 1.1, 0.0),
    "mono": (1, 1, 1, 1.35, 0.0, -0.04),
    "night_lift": (1.55, 1.5, 1.5, 1.1, 1.2, 0.0),
}


def apply_grade(img, g):
    g = CHAR_GRADES[g] if isinstance(g, str) else g
    f = img.astype(np.float32) / 255.0
    f *= np.array(g[:3], np.float32)
    f = (f - 0.5) * g[3] + 0.5 + g[5]
    if g[4] != 1:
        gray = f.mean(axis=2, keepdims=True)
        f = gray + (f - gray) * g[4]
    return (np.clip(f, 0, 1) * 255).astype(np.uint8)


# ---------- timing helpers ----------
def fidx(T, e, fps):
    return int(round((T - e["t"]) * fps))


def win(T, e, fps, default_dur=0.25):
    """local 0..1 progress and decaying strength for dur/t1/frames effects; None when inactive."""
    t = e["t"]
    if "frames" in e:
        d = e["frames"] / fps
    elif "t1" in e:
        d = e["t1"] - t
    else:
        d = e.get("dur", default_dur)
    if T < t - 1e-9 or T >= t + d - 1e-9 or d <= 0:
        return None
    u = (T - t) / d
    return u, (1 - u) ** e.get("power", 1.5)


def around(T, e, default=0.1):
    """transition progress around a cut at t: returns signed s in (-1, 1) (negative before the cut)."""
    d = e.get("dur", default)
    s = (T - e["t"]) / d
    if s < -1 or s >= 1:
        return None
    return s


def rng_for(ctx, T, salt=0):
    return np.random.default_rng((int(round(T * ctx["fps"])) * 7919 + salt + ctx.get("seed", 7)) % (2 ** 32))


def amt(e, key, default, ctx):
    return e.get(key, default) * ctx["k"]


# ---------- colour / light ----------
def fx_strobe(img, T, e, ctx):
    w = win(T, e, ctx["fps"], 0.2)
    if w is None:
        return img
    cols = e.get("colors", [[255, 255, 255], [0, 0, 0]])
    rate = max(1, e.get("rate", 1))
    i = fidx(T, e, ctx["fps"]) // rate
    c = cols[i % len(cols)]
    if c is None:
        return img
    a = e.get("alpha", 1.0)
    return (img.astype(np.float32) * (1 - a) + np.array(c, np.float32) * a).astype(np.uint8)


def fx_bloom(img, T, e, ctx):
    w = win(T, e, ctx["fps"], 0.5)
    if w is None:
        return img
    a = e.get("amount", 0.8) * (w[1] if e.get("decay", True) else 1.0)
    thr = e.get("threshold", 0.62) * 255
    f = img.astype(np.float32)
    br = np.clip(f - thr, 0, 255) * (255 / (255 - thr + 1))
    H, W = img.shape[:2]
    s = cv2.resize(br, (W // 8, H // 8), interpolation=cv2.INTER_AREA)
    s = cv2.GaussianBlur(s, (0, 0), 5) + cv2.GaussianBlur(s, (0, 0), 14)
    br = cv2.resize(s, (W, H))
    tint = np.array(e.get("tint", [255, 235, 220]), np.float32) / 255
    return np.clip(f + br * a * tint, 0, 255).astype(np.uint8)


def fx_leak(img, T, e, ctx):
    """light leak: two soft warm blobs that drift across the frame (screen blend)."""
    w = win(T, e, ctx["fps"], 1.0)
    if w is None:
        return img
    u = w[0]
    a = e.get("amount", 0.55) * math.sin(math.pi * min(1, u)) ** 0.7
    H, W = img.shape[:2]
    key = ("leak", W, H)
    if key not in ctx["cache"]:
        yy, xx = np.mgrid[0:H // 4, 0:W // 4].astype(np.float32)
        ctx["cache"][key] = (xx / (W // 4), yy / (H // 4))
    xx, yy = ctx["cache"][key]
    p0 = e.get("from", [-0.1, 0.2]); p1 = e.get("to", [0.6, 0.0])
    cx, cy = p0[0] + (p1[0] - p0[0]) * u, p0[1] + (p1[1] - p0[1]) * u
    m1 = np.exp(-(((xx - cx) / 0.35) ** 2 + ((yy - cy) / 0.25) ** 2))
    m2 = np.exp(-(((xx - cx - 0.35) / 0.2) ** 2 + ((yy - cy - 0.35) / 0.3) ** 2)) * 0.6
    c1 = np.array(e.get("color", [255, 120, 40]), np.float32); c2 = np.array(e.get("color2", [255, 60, 90]), np.float32)
    layer = m1[..., None] * c1 + m2[..., None] * c2
    layer = cv2.resize(layer, (W, H)) * a
    f = img.astype(np.float32)
    return (255 - (255 - f) * (255 - np.clip(layer, 0, 255)) / 255).astype(np.uint8)


def fx_film_burn(img, T, e, ctx):
    """film burn: a hot orange-white burn eats in from one edge, then clears (section change, cut cover)."""
    w = win(T, e, ctx["fps"], 0.35)
    if w is None:
        return img
    u = w[0]
    H, W = img.shape[:2]
    key = ("burn", W, H, e.get("seed", 3))
    if key not in ctx["cache"]:
        r = np.random.default_rng(e.get("seed", 3))
        n = cv2.resize(r.random((12, 7)).astype(np.float32), (W // 4, H // 4), interpolation=cv2.INTER_CUBIC)
        n = cv2.GaussianBlur(n, (0, 0), 3)
        yy, xx = np.mgrid[0:H // 4, 0:W // 4].astype(np.float32)
        side = e.get("side", "right")
        g = {"right": xx / (W // 4), "left": 1 - xx / (W // 4), "top": 1 - yy / (H // 4), "bottom": yy / (H // 4)}[side]
        ctx["cache"][key] = g * 0.8 + n * 0.4
    field = ctx["cache"][key]
    lev = 1.2 - 1.3 * math.sin(math.pi * u)          # burn front sweeps in and back out
    m = np.clip((field - lev) * 4, 0, 1)
    m = cv2.resize(m, (W, H))[..., None] * e.get("amount", 1.0)
    hot = np.array(e.get("color", [255, 110, 20]), np.float32)
    f = img.astype(np.float32)
    out = f * (1 - m) + (hot * (1 - m) + 255 * m) * m
    return np.clip(out, 0, 255).astype(np.uint8)


def fx_impact_frame(img, T, e, ctx):
    """impact frame: posterised black and white (manga ink), optionally inverted or tinted."""
    w = win(T, e, ctx["fps"], 0.05)
    if w is None:
        return img
    g = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    g = cv2.GaussianBlur(g, (0, 0), 1.0 * ctx["k"] + 0.5)
    thr = e.get("threshold", int(np.percentile(g, 55)))
    bw = np.where(g > thr, 255, 0).astype(np.uint8)
    if e.get("invert", False) ^ (e.get("alternate", False) and fidx(T, e, ctx["fps"]) % 2 == 1):
        bw = 255 - bw
    ink = np.array(e.get("ink", [0, 0, 0]), np.float32); paper = np.array(e.get("paper", [255, 255, 255]), np.float32)
    m = (bw.astype(np.float32) / 255)[..., None]
    return (ink * (1 - m) + paper * m).astype(np.uint8)


def fx_grade(img, T, e, ctx):
    """a timed colour filter: snaps on at t and off at t1 (put both on a beat, drop or section change; video
    rule 49). ease_in / ease_out (seconds) blend it in or out with a smoothstep, only where the song swells;
    end the ease on a beat too."""
    t0, t1 = e["t"], e.get("t1", e["t"] + e.get("dur", 0.5))
    if not (t0 <= T < t1):
        return img
    g = apply_grade(img, e.get("grade", "sukuna"))
    a = e.get("mix", 1.0)
    for d, u in ((e.get("ease_in", 0), T - t0), (e.get("ease_out", 0), t1 - T)):
        if d > 0 and u < d:
            x = u / d
            a *= x * x * (3 - 2 * x)
    return g if a >= 1 else cv2.addWeighted(img, 1 - a, g, a, 0)


def fx_vignette_pulse(img, T, e, ctx):
    w = win(T, e, ctx["fps"], 0.4)
    if w is None:
        return img
    H, W = img.shape[:2]
    key = ("vig", W, H)
    if key not in ctx["cache"]:
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        ctx["cache"][key] = np.clip(np.sqrt(((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2) / 1.41 - 0.3, 0, 1) / 0.7
    m = 1 - e.get("amount", 0.8) * w[1] * ctx["cache"][key][..., None]
    return (img.astype(np.float32) * m).astype(np.uint8)


# ---------- glitch ----------
def fx_rgb_shake(img, T, e, ctx):
    w = win(T, e, ctx["fps"], 0.3)
    if w is None:
        return img
    p = amt(e, "px", 18, ctx) * w[1]
    if p < 1:
        return img
    r = rng_for(ctx, T, 11)
    out = img.copy()
    for ch in (0, 2):
        dx, dy = int(r.uniform(-p, p)), int(r.uniform(-p, p) * 0.5)
        out[..., ch] = np.roll(np.roll(img[..., ch], dx, axis=1), dy, axis=0)
    return out


def fx_scanline(img, T, e, ctx):
    """scanline glitch: dark CRT lines + random horizontal slice tears + a small colour split."""
    w = win(T, e, ctx["fps"], 0.25)
    if w is None:
        return img
    a = w[1] * e.get("amount", 1.0)
    H, W = img.shape[:2]
    r = rng_for(ctx, T, 23)
    out = img.copy()
    px = amt(e, "px", 60, ctx) * a
    for _ in range(int(3 + 9 * a)):
        y0 = int(r.integers(0, H)); h = int(r.integers(4, max(6, int(90 * ctx["k"]))))
        out[y0:y0 + h] = np.roll(img[y0:y0 + h], int(r.uniform(-px, px)), axis=1)
    step = max(2, int(4 * ctx["k"]))
    out[::step] = (out[::step].astype(np.float32) * (1 - 0.45 * a)).astype(np.uint8)
    c = int(amt(e, "split", 8, ctx) * a)
    if c >= 1:
        o2 = out.copy(); o2[:, c:, 0] = out[:, :-c, 0]; o2[:, :-c, 2] = out[:, c:, 2]; out = o2
    return out


def fx_datamosh(img, T, e, ctx):
    """datamosh-style smear: blocks of the last output frame dragged over the new one (pixel-bleed glitch)."""
    w = win(T, e, ctx["fps"], 0.3)
    prev = ctx.get("prev")
    if w is None or prev is None or prev.shape != img.shape:
        return img
    a = w[1] * e.get("amount", 1.0)
    H, W = img.shape[:2]
    b = max(8, int(e.get("block", 32) * ctx["k"]))
    r = rng_for(ctx, T, 37)
    out = img.copy()
    gy, gx = H // b, W // b
    mask = r.random((gy, gx)) < (0.25 + 0.5 * a)
    vx, vy = r.uniform(-1, 1) * b * 1.5 * a, r.uniform(-1, 1) * b * a
    for yy, xx in zip(*np.nonzero(mask)):
        y0, x0 = yy * b, xx * b
        sy, sx = int(np.clip(y0 + vy, 0, H - b)), int(np.clip(x0 + vx, 0, W - b))
        out[y0:y0 + b, x0:x0 + b] = prev[sy:sy + b, sx:sx + b]
    return cv2.addWeighted(out, 0.85, img, 0.15, 0)


def fx_pixelate(img, T, e, ctx):
    w = win(T, e, ctx["fps"], 0.15)
    if w is None:
        return img
    b = max(2, int(amt(e, "block", 40, ctx) * w[1]))
    H, W = img.shape[:2]
    s = cv2.resize(img, (max(1, W // b), max(1, H // b)), interpolation=cv2.INTER_AREA)
    return cv2.resize(s, (W, H), interpolation=cv2.INTER_NEAREST)


def fx_echo(img, T, e, ctx):
    """ghost trail: blend the last output frame back in (afterimage on fast moves)."""
    w = win(T, e, ctx["fps"], 0.3)
    prev = ctx.get("prev")
    if w is None or prev is None or prev.shape != img.shape:
        return img
    a = e.get("amount", 0.45) * w[1]
    return cv2.addWeighted(img, 1 - a, prev, a, 0)


# ---------- blur / speed ----------
def fx_radial_blur(img, T, e, ctx):
    w = win(T, e, ctx["fps"], 0.15)
    if w is None:
        return img
    s = e.get("amount", 0.12) * w[1]
    if s < 0.004:
        return img
    H, W = img.shape[:2]
    c = e.get("c", [0.5, 0.5]); cx, cy = W * c[0], H * c[1]
    n = 6
    acc = img.astype(np.float32)
    for i in range(1, n):
        z = 1 + s * i / (n - 1)
        M = np.float32([[z, 0, cx * (1 - z)], [0, z, cy * (1 - z)]])
        acc += cv2.warpAffine(img, M, (W, H), borderMode=cv2.BORDER_REFLECT)
    return (acc / n).astype(np.uint8)


def motion_blur_kernel(px, angle):
    L = max(3, int(px) | 1)
    k = np.zeros((L, L), np.float32); k[L // 2, :] = 1
    R = cv2.getRotationMatrix2D((L / 2 - 0.5, L / 2 - 0.5), angle, 1.0)
    k = cv2.warpAffine(k, R, (L, L)); return k / max(k.sum(), 1e-6)


def fx_mblur(img, T, e, ctx):
    """directional motion blur at an angle (fast moves, whips): px length, angle degrees (0 = horizontal)."""
    w = win(T, e, ctx["fps"], 0.12)
    if w is None:
        return img
    px = amt(e, "px", 50, ctx) * w[1]
    if px < 3:
        return img
    H, W = img.shape[:2]
    s = cv2.resize(img, (W // 2, H // 2))
    s = cv2.filter2D(s, -1, motion_blur_kernel(px / 2, e.get("angle", 0)))
    return cv2.resize(s, (W, H))


def fx_speed_lines(img, T, e, ctx):
    """anime speed lines: thin radial streaks from the edges toward a centre, re-drawn every 2 frames."""
    w = win(T, e, ctx["fps"], 0.4)
    if w is None:
        return img
    H, W = img.shape[:2]
    a = e.get("amount", 0.85) * (w[1] if e.get("decay", False) else 1.0)
    fi = fidx(T, e, ctx["fps"]) // 2
    key = ("lines", W, H, fi, e.get("count", 90))
    if key not in ctx["cache"]:
        r = np.random.default_rng(fi * 31 + 5)
        m = np.zeros((H, W), np.uint8)
        c = e.get("c", [0.5, 0.45]); cx, cy = int(W * c[0]), int(H * c[1])
        R = int(math.hypot(W, H))
        inner = e.get("inner", 0.32) * min(W, H)
        for _ in range(e.get("count", 90)):
            th = r.uniform(0, 2 * math.pi); r0 = inner * r.uniform(0.9, 1.6)
            wid = r.uniform(0.004, 0.018)
            p = [(cx + R * math.cos(th - wid), cy + R * math.sin(th - wid)), (cx + R * math.cos(th + wid), cy + R * math.sin(th + wid)),
                 (cx + r0 * math.cos(th), cy + r0 * math.sin(th))]
            cv2.fillConvexPoly(m, np.array(p, np.int32), 255)
        ctx["cache"] = {k: v for k, v in ctx["cache"].items() if not (isinstance(k, tuple) and k[0] == "lines")}
        ctx["cache"][key] = cv2.GaussianBlur(m, (0, 0), 1.2 * ctx["k"] + 0.3)
    m = (ctx["cache"][key].astype(np.float32) / 255 * a)[..., None]
    col = np.array(e.get("color", [255, 255, 255]), np.float32)
    return (img.astype(np.float32) * (1 - m) + col * m).astype(np.uint8)


def fx_shake_ring(img, T, e, ctx):
    """shock ring: an expanding ring that pushes the picture outward and leaves a bright edge (impact centre)."""
    w = win(T, e, ctx["fps"], 0.35)
    if w is None:
        return img
    u = w[0]
    H, W = img.shape[:2]
    key = ("ring", W, H)
    if key not in ctx["cache"]:
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        ctx["cache"][key] = (xx, yy)
    xx, yy = ctx["cache"][key]
    c = e.get("c", [0.5, 0.5]); cx, cy = W * c[0], H * c[1]
    dx, dy = xx - cx, yy - cy
    d = np.sqrt(dx * dx + dy * dy) + 1e-3
    R = (0.05 + u ** 0.6 * e.get("reach", 0.9)) * max(W, H)
    band = 0.06 * max(W, H)
    prof = np.exp(-((d - R) / band) ** 2) * (1 - u)
    push = prof * amt(e, "px", 40, ctx)
    out = cv2.remap(img, xx - dx / d * push, yy - dy / d * push, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    edge = (np.exp(-((d - R) / (band * 0.25)) ** 2) * (1 - u) * e.get("glow", 0.7))[..., None]
    return np.clip(out.astype(np.float32) + edge * 255, 0, 255).astype(np.uint8)


# ---------- layout ----------
def fx_letterbox(img, T, e, ctx):
    """letterbox slam: bars slam in (3 frames, overshoot), hold to t1, then slide out (4 frames)."""
    t, t1 = e["t"], e.get("t1", e["t"] + e.get("dur", 1.0))
    fps = ctx["fps"]
    out_len = 4 / fps
    if T < t or T >= t1 + out_len:
        return img
    H, W = img.shape[:2]
    full = e.get("size", 0.14) * H
    f = (T - t) * fps
    if f < 3:
        h = full * (f + 1) / 3 * 1.15
    elif f < 5:
        h = full * (1.15 - 0.075 * (f - 2))
    elif T < t1:
        h = full
    else:
        h = full * (1 - (T - t1) / out_len)
    h = int(max(0, h))
    out = img.copy()
    if h:
        out[:h] = 0; out[H - h:] = 0
    return out


def fx_split(img, T, e, ctx):
    """split screen: the frame cut into N vertical (or horizontal) panels, each at its own zoom and offset,
    sliding in from alternate sides with black borders (versus, reaction, triple-hit moments)."""
    t, t1 = e["t"], e.get("t1", e["t"] + e.get("dur", 0.6))
    if not (t <= T < t1):
        return img
    H, W = img.shape[:2]
    n = e.get("n", 3); vert = e.get("axis", "x") == "x"
    out = np.zeros_like(img)
    slide = min(1.0, (T - t) * ctx["fps"] / 5)
    bw = max(2, int(8 * ctx["k"]))
    for i in range(n):
        z = e.get("zooms", [1.0, 1.35, 1.8, 2.2])[i % 4]
        if vert:
            x0, x1 = i * W // n, (i + 1) * W // n
            cx = (x0 + x1) / 2
            M = np.float32([[z, 0, cx * (1 - z) + (cx - W / 2)], [0, z, H / 2 * (1 - z)]])
            sh = int((1 - slide) * H * (1 if i % 2 else -1))
            panel = cv2.warpAffine(img, M, (W, H), borderMode=cv2.BORDER_REFLECT)
            panel = np.roll(panel, sh, axis=0)
            out[:, x0:x1] = panel[:, x0:x1]
            out[:, max(0, x1 - bw // 2):x1 + bw // 2] = 0
        else:
            y0, y1 = i * H // n, (i + 1) * H // n
            cy = (y0 + y1) / 2
            M = np.float32([[z, 0, W / 2 * (1 - z)], [0, z, cy * (1 - z) + (cy - H / 2)]])
            sh = int((1 - slide) * W * (1 if i % 2 else -1))
            panel = np.roll(cv2.warpAffine(img, M, (W, H), borderMode=cv2.BORDER_REFLECT), sh, axis=1)
            out[y0:y1] = panel[y0:y1]
            out[max(0, y1 - bw // 2):y1 + bw // 2] = 0
    return out


_FONT_CACHE = {}


def fx_text_slam(img, T, e, ctx):
    """text slam: a word drops in from 2.6x size in 4 frames, lands with a jolt, holds to t1, cuts out."""
    t, t1 = e["t"], e.get("t1", e["t"] + e.get("dur", 0.8))
    if not (t <= T < t1):
        return img
    from PIL import Image, ImageDraw, ImageFont, ImageFilter
    H, W = img.shape[:2]
    size = int(e.get("size", 190) * ctx["k"])
    key = (e["text"], size, e.get("font", "anton"))
    if key not in _FONT_CACHE:
        fp = os.path.expanduser({"anton": "~/Library/Fonts/Anton-Regular.ttf", "impact": "/System/Library/Fonts/Supplemental/Impact.ttf"}
                                .get(e.get("font", "anton"), e.get("font", "anton")))
        font = ImageFont.truetype(fp, size)
        x0, y0, x1, y1 = font.getbbox(e["text"], stroke_width=int(10 * ctx["k"]))
        pad = int(30 * ctx["k"])
        im = Image.new("RGBA", (x1 - x0 + 2 * pad, y1 - y0 + 2 * pad), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.text((pad - x0, pad - y0), e["text"], font=font, fill=tuple(e.get("color", [255, 255, 255])) + (255,),
               stroke_width=int(e.get("stroke", 10) * ctx["k"]), stroke_fill=(0, 0, 0, 255))
        glow = im.filter(ImageFilter.GaussianBlur(14 * ctx["k"]))
        base = Image.alpha_composite(glow, im)
        _FONT_CACHE[key] = np.array(base)
    spr = _FONT_CACHE[key]
    f = (T - t) * ctx["fps"]
    sc = 2.6 - 1.6 * min(1, f / 4) ** 1.5 if f < 4 else (1.0 + 0.06 * math.exp(-(f - 4) / 2) * math.cos(f))
    hs, ws = int(spr.shape[0] * sc), int(spr.shape[1] * sc)
    if hs < 2 or ws < 2:
        return img
    s = cv2.resize(spr, (ws, hs))
    jx = int((4 * ctx["k"]) * math.sin(f * 2.3)) if f < 10 else 0
    cx, cy = int(W * e.get("x", 0.5)) + jx, int(H * e.get("y", 0.5))
    x0, y0 = cx - ws // 2, cy - hs // 2
    xa, ya, xb, yb = max(0, x0), max(0, y0), min(W, x0 + ws), min(H, y0 + hs)
    if xb <= xa or yb <= ya:
        return img
    sub = s[ya - y0:yb - y0, xa - x0:xb - x0].astype(np.float32)
    al = sub[..., 3:4] / 255 * (min(1, f / 2 + 0.3))
    out = img.copy()
    out[ya:yb, xa:xb] = (out[ya:yb, xa:xb].astype(np.float32) * (1 - al) + sub[..., :3] * al).astype(np.uint8)
    return out


# ---------- geometry (transitions): return (dz, dx frac of W, dy frac of H, roll deg) ----------
def ease_tr(s):
    """0 far from the cut, 1 at the cut: accelerate into it, decelerate out of it."""
    return (1 - abs(s)) ** 2.4


def geo_zoom_through(T, e, ctx):
    s = around(T, e, 0.1)
    if s is None:
        return 0, 0, 0, 0
    return e.get("amount", 0.45) * ease_tr(s), 0, 0, 0


def geo_whip(T, e, ctx):
    s = around(T, e, 0.08)
    if s is None:
        return 0, 0, 0, 0
    d = e.get("dir", 1) * e.get("amount", 0.35) * ease_tr(s)
    return 0.04 * ease_tr(s), (d if s < 0 else -d) if e.get("axis", "x") == "x" else 0, 0 if e.get("axis", "x") == "x" else (d if s < 0 else -d), 0


def geo_spin(T, e, ctx):
    s = around(T, e, 0.1)
    if s is None:
        return 0, 0, 0, 0
    a = e.get("dir", 1) * e.get("angle", 70) * ease_tr(s)
    return 0.25 * ease_tr(s), 0, 0, (a if s < 0 else -a)


def px_transition_blur(img, T, e, ctx):
    """the blur half of a transition: radial for zoom_through/spin, directional for whip."""
    s = around(T, e, {"zoom_through": 0.1, "whip": 0.08, "spin": 0.1}[e["type"]])
    if s is None:
        return img
    k = ease_tr(s)
    if e["type"] == "whip":
        return fx_mblur(img, T, {"t": T, "dur": 1, "px": e.get("blur", 120) * k, "angle": 0 if e.get("axis", "x") == "x" else 90, "power": 0}, ctx)
    return fx_radial_blur(img, T, {"t": T, "dur": 1, "amount": e.get("blur", 0.18) * k, "power": 0}, ctx)


EFFECTS = {
    # name: (stage, fn, geom fn or None, note)
    "strobe": ("over", fx_strobe, None, "alternating colour frames (white/black, red/black) on a run of hits; 0.1 to 0.3 s"),
    "bloom": ("pixel", fx_bloom, None, "wide soft highlight bloom on bright techniques, fire, eyes; stronger than glow"),
    "leak": ("pixel", fx_leak, None, "warm light leak drifting across a hold or a quiet section; 0.6 to 1.5 s"),
    "film_burn": ("pixel", fx_film_burn, None, "orange-white burn from an edge to cover a section change; 0.25 to 0.4 s"),
    "impact_frame": ("pixel", fx_impact_frame, None, "posterised black/white manga ink frames on the hardest hit; 2 to 4 frames"),
    "grade": ("grade", fx_grade, None, "character colour over a window: sukuna, sukuna_blood, gojo, purple, jogo, mahoraga, yuji, mono"),
    "vignette_pulse": ("pixel", fx_vignette_pulse, None, "edges darken on a hit then recover; pairs with a zoom punch"),
    "rgb_shake": ("pixel", fx_rgb_shake, None, "red and blue channels jump apart randomly; glitch sounds, electric hits"),
    "scanline": ("pixel", fx_scanline, None, "CRT lines plus horizontal tears; glitch sounds, switch cuts; 0.1 to 0.3 s"),
    "datamosh": ("pixel", fx_datamosh, None, "blocks of the last frame smear over the new one across a cut; 0.15 to 0.3 s"),
    "pixelate": ("pixel", fx_pixelate, None, "mosaic that resolves; a glitch-in to a new shot; 0.1 s"),
    "echo": ("pixel", fx_echo, None, "afterimage trail on fast moves and speed ramps"),
    "radial_blur": ("pixel", fx_radial_blur, None, "zoom blur out from a centre on punches and dashes toward camera"),
    "mblur": ("pixel", fx_mblur, None, "directional motion blur at an angle on fast moves (leaps, swings)"),
    "speed_lines": ("pixel", fx_speed_lines, None, "anime radial speed lines around a charging or lunging subject; 0.3 to 0.8 s"),
    "shake_ring": ("pixel", fx_shake_ring, None, "expanding shock ring from the impact point on a big hit"),
    "letterbox": ("over", fx_letterbox, None, "black bars slam in for a cinematic hold (payoff, hero moment), slide out after"),
    "split": ("pixel", fx_split, None, "2 or 3 panels of the frame at different zooms, sliding in; triple hits, versus"),
    "text_slam": ("over", fx_text_slam, None, "one word slams in from big to size with a jolt; one per section at most"),
    "zoom_through": ("pixel", px_transition_blur, geo_zoom_through, "transition: punch through the centre into the next shot (energy rising)"),
    "whip": ("pixel", px_transition_blur, geo_whip, "transition: whip pan with directional blur; carries motion left/right across a cut"),
    "spin": ("pixel", px_transition_blur, geo_spin, "transition: spin out and spin in with radial blur; once per edit, on a section change"),
}
