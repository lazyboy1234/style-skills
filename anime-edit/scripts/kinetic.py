#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "opencv-python-headless<5", "pillow", "onnxruntime"]
# ///
"""kinetic.py - kinetic type engine and motion-design kit (anime-edit v4, module M3).

Library: exports LAYERS = {"kinetic": fn, "kit": fn}, auto-discovered by render_edl.py
(contract references/edl-schema.md: fn(T, e, ctx) -> float32 HxWx4 premultiplied BGRA 0..1, or None).

EDL usage (render_edl.py v4):
  "words": "words.json",
  "layers": [
    {"type": "kinetic", "preset": "lyric_slam", "t0": 0, "t1": 8, "z": "behind"},
    {"type": "kinetic", "preset": "negative_space", "block": 2, "t0": 8, "t1": 12, "z": "over"},
    {"type": "kit", "el": "title_bar", "text": "“Nah, I'd Win”", "t0": 1, "t1": 4, "z": "over"}]

Presets (cap height = share of frame height; 9:16 values in brackets):
  kinetic_side    DEFAULT. Word groups in negative space beside the subject (matte or empty region),
                  a new spot every shot and every group. Each word enters with motion (slide + directional
                  blur, scale pop, small rotation; staggered by its onset), drifts while it holds and exits
                  with slide + blur. filler 2.7%, main 5.5%, hero 8% (about 3x filler), slam 14%.
                  Words tuck behind the subject where they overlap it (never cover it); a block the
                  subject covers by 20%+ is re-placed. "behind": true aims blocks behind the subject.
  lyric_slam      one sung word at a time, Montserrat Black caps. main 14% [8%], hero 28% [14%],
                  slam up to 60% [25%]. Width fit 30-70% of W [55-90%]. Behind the subject when a
                  matte exists, else the largest empty region, else lower third y=0.72 [0.62].
                  Entry 1.25->1.0 in 3 frames (hero 1.6->1.0 in 2 frames + 2-frame shake 2% W).
  negative_space  FicTic dialogue beside the face: filler 3.5% Montserrat Medium Italic,
                  main 6% / hero 12% Montserrat Black Italic, colour sampled from the shot.
                  Words fade in (opacity + blur 8px->0, 5 frames), newest word ghosted 60%.
  stacked_title   "THE / BIG / THREE": Bebas Neue, 6/10/16%, grunge holes, beside the subject.
  bw_line         white Oswald Bold sheared italic caps 8/12%, slides 6% W with directional blur.
  subtitle_glow   Clinjo commentary line 5%, karaoke white/grey 55%, glow + 2 px RGB split.
  (Frame counts are at 30 fps and scale with fps: 3 frames = 6 frames at 60 fps.)

Kit elements ("type": "kit", "el": ...): title_bar, pill, arrow, ring, badge, stamp, title_pair,
  watermark_flicker, credit_outro. Common keys: t0, t1, x, y (fractions), text, color, anchor
  ("face" or "eyes" follow the detected face / M4 eye track).

Words file (references/edl-schema.md): [{"w","t","t1","role":"filler|main|hero|slam","block","line"}],
edit-timeline seconds. Text always appears on frame_of(t) or 1 frame before, never later.

CLI (quick look over one clip, no render_edl needed; source read in place):
  uv run --with numpy --with "opencv-python-headless<5" --with pillow --with onnxruntime \\
    scripts/kinetic.py --clip SRC.mp4 --in 96.5 --dur 4 --preset lyric_slam,negative_space,kit \\
    [--words words.json] [--mattes work/mattes] [--no-matte] [--size 1920x1080] [--fps 60] \\
    [--grade bw] [--audio song.wav --audio-in 12.3] [--sheet] -o work/m3/
  Without --words each preset uses built-in demo words. With onnxruntime and
  ~/.u2net/isnet-anime.onnx the CLI makes a subject matte (cached in the 2.2 layout under
  --mattes) so lyric_slam text goes behind the character.
"""
import argparse, glob, json, math, os, subprocess, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

try:
    import cv2
except ImportError:  # pragma: no cover
    cv2 = None

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FONT_DIR = os.path.join(ROOT, "assets", "fonts")
FONTS = {
    "black": "Montserrat-Black.ttf", "xbold": "Montserrat-ExtraBold.ttf",
    "med_it": "Montserrat-MediumItalic.ttf", "black_it": "Montserrat-BlackItalic.ttf",
    "anton": "Anton-Regular.ttf", "bebas": "BebasNeue-Regular.ttf", "oswald": "Oswald-Bold.ttf",
    "poppins": "Poppins-Black.ttf", "cinzel": "Cinzel-Black.ttf",
    "playfair_it": "PlayfairDisplay-MediumItalic.ttf", "fraktur": "UnifrakturMaguntia-Book.ttf",
}

# role -> cap height share of H; "v" = 9:16 values
PRESETS = {
    "lyric_slam": dict(roles={"main": .14, "hero": .28, "slam": .60, "filler": .14},
                       roles_v={"main": .08, "hero": .14, "slam": .25, "filler": .08},
                       font={"*": "black"}, caps=True, fit=(.30, .70), fit_v=(.55, .90),
                       entry="slam", place="behind", fallback_y=.72, fallback_y_v=.62,
                       fill=(255, 255, 255), glow=(90, 170, 255)),
    "negative_space": dict(roles={"filler": .035, "main": .06, "hero": .12, "slam": .16},
                           font={"filler": "med_it", "*": "black_it"}, caps=False,
                           entry="fade_blur", place="negative", fill="sample", stroke=0.0,
                           shadow=0.6),
    "stacked_title": dict(roles={"filler": .06, "main": .10, "hero": .16, "slam": .16},
                          font={"*": "bebas"}, caps=True, entry="pop", place="negative",
                          fill="contrast", grunge=0.30, stroke=0.0, shadow=0.0),
    "bw_line": dict(roles={"main": .08, "hero": .12, "filler": .08, "slam": .12},
                    font={"*": "oswald"}, caps=True, entry="slide_blur", place="negative",
                    fill=(255, 255, 255), shear=0.21, stroke=0.0, shadow=0.55),
    # default for captions (owner: "I still don't like how static the placement of the text is"):
    # word groups in negative space beside the subject, a new spot every shot and every group, every
    # word enters with motion (slide + directional blur, scale pop, small rotation, staggered by onset),
    # drifts while it holds, exits with motion. hero = 8% of H, about 3x filler.
    "kinetic_side": dict(roles={"filler": .027, "main": .055, "hero": .08, "slam": .14},
                         font={"filler": "med_it", "*": "black_it"}, caps=False, entry="kinetic",
                         place="side", fill="sample", stroke=0.0, shadow=0.8, glow=(90, 170, 255)),
    "subtitle_glow": dict(roles={"main": .05, "hero": .05, "filler": .05, "slam": .05},
                          font={"*": "xbold"}, caps=False, entry="karaoke", place="lower",
                          fill=(255, 255, 255), stroke=0.0, shadow=0.5),
}


# ---------------------------------------------------------------- basics
def frame_of(t, fps):
    return int(math.floor(t * fps + 1e-6))


def ease_out(u, p=3.0):
    u = min(max(u, 0.0), 1.0)
    return 1 - (1 - u) ** p


def ease_back(u, s=1.7):
    u = min(max(u, 0.0), 1.0) - 1
    return u * u * ((s + 1) * u + s) + 1


def font_path(key):
    p = key if os.path.sep in key else os.path.join(FONT_DIR, FONTS.get(key, key))
    if not os.path.exists(p):
        raise FileNotFoundError(f"font {key!r} missing at {p}; run setup.sh or fetch from google/fonts")
    return p


_CAP = {}


def cap_ratio(key):
    """cap height / font size for a font (measured on 'H')."""
    if key not in _CAP:
        f = ImageFont.truetype(font_path(key), 400)
        b = f.getbbox("H")
        _CAP[key] = (b[3] - b[1]) / 400.0
    return _CAP[key]


def font_for_cap(key, cap_px):
    return ImageFont.truetype(font_path(key), max(4, int(round(cap_px / cap_ratio(key)))))


def to_premult(rgba):
    """PIL RGBA -> float32 premultiplied BGRA."""
    a = np.asarray(rgba, dtype=np.float32) / 255.0
    out = np.empty_like(a)
    out[..., 0], out[..., 1], out[..., 2] = a[..., 2], a[..., 1], a[..., 0]
    out[..., :3] *= a[..., 3:4]
    out[..., 3] = a[..., 3]
    return out


def over(dst, src, x, y, alpha=1.0):
    """premult src over premult dst at integer x, y (clipped)."""
    H, W = dst.shape[:2]
    h, w = src.shape[:2]
    x0, y0, x1, y1 = max(x, 0), max(y, 0), min(x + w, W), min(y + h, H)
    if x1 <= x0 or y1 <= y0:
        return dst
    s = src[y0 - y:y1 - y, x0 - x:x1 - x] * alpha
    d = dst[y0:y1, x0:x1]
    d *= (1 - s[..., 3:4])
    d += s
    return dst


def fractal_noise(h, w, seed, octaves=4):
    rng = np.random.default_rng(seed)
    acc = np.zeros((h, w), np.float32)
    amp, tot = 1.0, 0.0
    for o in range(octaves):
        gh, gw = max(2, h // (48 >> o) + 2), max(2, w // (48 >> o) + 2)
        g = rng.random((gh, gw)).astype(np.float32)
        acc += amp * cv2.resize(g, (w, h), interpolation=cv2.INTER_CUBIC)
        tot += amp
        amp *= 0.55
    acc /= tot
    return (acc - acc.min()) / max(1e-6, acc.max() - acc.min())


# ---------------------------------------------------------------- text sprite
_SPRITES = {}


def text_sprite(text, font, cap_px, fill=(255, 255, 255), stroke=0.10, stroke_fill=(0, 0, 0),
                shadow=0.5, glow=None, shear=0.0, tracking=0.0, grunge=0.0, seed=0):
    """Render one line of text as a premultiplied BGRA sprite.
    Returns (sprite, info) where info has cap box (x, y, w, h) inside the sprite."""
    key = (text, font, int(cap_px), tuple(fill) if not isinstance(fill, str) else fill, stroke,
           shadow, tuple(glow) if glow else None, shear, tracking, grunge, seed)
    if key in _SPRITES:
        return _SPRITES[key]
    f = font_for_cap(font, cap_px)
    sw = int(round(max(stroke * cap_px, 6 * cap_px / 151 if stroke else 0))) if stroke else 0
    pad = int(cap_px * 0.6) + sw * 2
    # measure with tracking
    adv = []
    for ch in text:
        adv.append(f.getlength(ch) + tracking * cap_px)
    tw = int(sum(adv) - (tracking * cap_px if text else 0)) + 1
    hb = f.getbbox("H")
    asc_top = hb[1]
    full = f.getbbox(text or "H")
    th = max(full[3], hb[3]) - min(full[1], asc_top)
    W = tw + 2 * pad + int(abs(shear) * (th + 2 * pad))
    Hh = th + 2 * pad
    oy = pad - min(full[1], asc_top)
    ox = pad + (int(abs(shear) * Hh) if shear > 0 else 0) // 2

    def draw_layer(color, sw_):
        im = Image.new("RGBA", (W, Hh), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        x = ox
        for ch, a in zip(text, adv):
            d.text((x, oy), ch, font=f, fill=color + (255,), stroke_width=sw_,
                   stroke_fill=(stroke_fill + (255,)) if sw_ else None)
            x += a
        return im

    body = draw_layer(tuple(fill), sw)
    if grunge > 0:
        n = fractal_noise(Hh, W, seed + 7)
        speck = np.random.default_rng(seed).random((Hh, W)).astype(np.float32)
        hole = (n < grunge * 0.9) & (speck < 0.55) | (speck < grunge * 0.12)
        a = np.asarray(body).copy()
        a[..., 3] = (a[..., 3] * np.where(hole, 0.0, 1.0)).astype(np.uint8)
        body = Image.fromarray(a, "RGBA")
    layers = []
    alpha = body.split()[3]
    if glow:
        r = max(2, int(cap_px * 0.25))
        g = alpha.filter(ImageFilter.GaussianBlur(r))
        g = g.point(lambda v: min(255, int(v * 1.6)))
        gl = Image.new("RGBA", (W, Hh), tuple(glow) + (0,))
        gl.putalpha(g)
        layers.append(gl)
    if shadow:
        off = max(1, int(cap_px * 0.04))
        s = alpha.filter(ImageFilter.GaussianBlur(max(1, cap_px * 0.06)))
        s = s.point(lambda v: int(v * shadow))
        sh = Image.new("RGBA", (W, Hh), (0, 0, 0, 0))
        sh.paste(Image.new("RGBA", (W, Hh), (0, 0, 0, 255)), (off, off), s)
        layers.append(sh)
    out = Image.new("RGBA", (W, Hh), (0, 0, 0, 0))
    for l in layers:
        out = Image.alpha_composite(out, l)
    out = Image.alpha_composite(out, body)
    if shear:
        out = out.transform(out.size, Image.AFFINE, (1, shear, -shear * Hh * 0.5, 0, 1, 0),
                            resample=Image.BICUBIC)
    spr = to_premult(out)
    # tight crop of alpha
    ys, xs = np.where(spr[..., 3] > 0.01)
    if len(xs):
        x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
        spr = spr[y0:y1, x0:x1].copy()
    else:
        x0 = y0 = 0
    info = dict(cap_y=oy + asc_top - y0, cap_h=hb[3] - hb[1], w=spr.shape[1], h=spr.shape[0])
    _SPRITES[key] = (spr, info)
    return spr, info


def transform_sprite(spr, scale=1.0, blur=0.0, dblur=0.0, rot=0.0):
    out = spr
    if abs(scale - 1) > 1e-3:
        h, w = spr.shape[:2]
        out = cv2.resize(spr, (max(1, int(w * scale)), max(1, int(h * scale))),
                         interpolation=cv2.INTER_LINEAR if scale > 1 else cv2.INTER_AREA)
    if rot:
        h, w = out.shape[:2]
        pad = int(0.3 * max(h, w))
        out = cv2.copyMakeBorder(out, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=0)
        M = cv2.getRotationMatrix2D((out.shape[1] / 2, out.shape[0] / 2), rot, 1.0)
        out = cv2.warpAffine(out, M, (out.shape[1], out.shape[0]), flags=cv2.INTER_LINEAR)
    if blur > 0.3:
        p = int(blur * 3)
        out = cv2.copyMakeBorder(out, p, p, p, p, cv2.BORDER_CONSTANT, value=0)
        out = cv2.GaussianBlur(out, (0, 0), blur)
    if dblur > 1:
        n = int(dblur) | 1
        k = np.zeros((1, n), np.float32)
        k[0, :] = 1.0 / n
        out = cv2.copyMakeBorder(out, 0, 0, n, n, cv2.BORDER_CONSTANT, value=0)
        out = cv2.filter2D(out, -1, k)
    return out


def paste_center(canvas, spr, cx, cy, alpha=1.0):
    h, w = spr.shape[:2]
    return over(canvas, spr, int(round(cx - w / 2)), int(round(cy - h / 2)), alpha)


# ---------------------------------------------------------------- scene analysis
_CASCADE = None


def detect_faces(img_bgr, matte=None):
    """Face boxes (x, y, w, h) in pixels: anime cascade, plus a head box from the matte top."""
    global _CASCADE
    H, W = img_bgr.shape[:2]
    boxes = []
    xml = os.path.join(ROOT, "assets", "lbpcascade_animeface.xml")
    if cv2 is not None and hasattr(cv2, "CascadeClassifier") and os.path.exists(xml):
        if _CASCADE is None:
            _CASCADE = cv2.CascadeClassifier(xml)
        g = cv2.equalizeHist(cv2.cvtColor(cv2.resize(img_bgr, (W // 2, H // 2)), cv2.COLOR_BGR2GRAY))
        for (x, y, w, h) in _CASCADE.detectMultiScale(g, 1.1, 4, minSize=(H // 20, H // 20)):
            boxes.append((int(x * 2 - w * 0.2), int(y * 2 - h * 0.2), int(w * 2.4), int(h * 2.4)))
    if matte is not None and matte.max() > 0.5:
        m = matte > 0.5
        rows = np.where(m.any(1))[0]
        if len(rows):
            top = rows[0]
            hb = int((rows[-1] - top) * 0.30)
            band = m[top:top + max(hb, 1)]
            cols = np.where(band.any(0))[0]
            if len(cols):
                cx = int(np.median(np.where(band)[1]))
                hw = int(min(cols[-1] - cols[0], H * 0.38) * 0.55)
                boxes.append((cx - hw, top, 2 * hw, max(hb, int(H * 0.12))))
    return boxes


def _box_overlap(b, boxes):
    x, y, w, h = b
    tot = 0
    for (fx, fy, fw, fh) in boxes:
        ix = max(0, min(x + w, fx + fw) - max(x, fx))
        iy = max(0, min(y + h, fy + fh) - max(y, fy))
        tot += ix * iy
    return tot / max(1, w * h)


def place_box(bw, bh, W, H, matte, faces, mode, vertical=False, fallback_y=.72, avoid=None):
    """Pick the centre (cx, cy) for a bw x bh text box. mode: behind | front | negative | lower.
    avoid: [(x, y), ...] spots used just before; boxes near them score lower (the spot moves)."""
    if mode == "lower":
        return W / 2, H * (0.80 if not vertical else 0.70)
    m = matte if matte is not None else None
    integ = None
    if m is not None:
        integ = cv2.integral(m.astype(np.float32))
    mx = 0.04 * W
    best, bs = None, -1e9
    if m is not None and m.max() > 0.5:
        ys, xs = np.where(m > 0.5)
        mcx, mcy = xs.mean(), ys.mean()
    else:
        mcx, mcy = W / 2, H / 2
    fcx = np.mean([f[0] + f[2] / 2 for f in faces]) if faces else mcx
    fcy = np.mean([f[1] + f[3] / 2 for f in faces]) if faces else H * 0.4
    for cy in np.linspace(0.12, 0.88, 20) * H:
        for cx in np.linspace(0.15, 0.85, 22) * W:
            x0, y0 = cx - bw / 2, cy - bh / 2
            if x0 < mx or y0 < 0.04 * H or x0 + bw > W - mx or y0 + bh > H * 0.96:
                continue
            b = (int(x0), int(y0), int(bw), int(bh))
            cov = 0.0
            if integ is not None:
                xa, ya, xb, yb = b[0], b[1], b[0] + b[2], b[1] + b[3]
                cov = (integ[yb, xb] - integ[ya, xb] - integ[yb, xa] + integ[ya, xa]) / (b[2] * b[3])
            fo = _box_overlap(b, faces)
            if mode == "behind" and m is not None:
                vis = 1 - cov
                s = 2.0 * vis - 5.0 * (vis < 0.80) - 0.9 * abs(cy / H - 0.42) - 0.6 * abs(cx / W - 0.5)
                s += 0.5 * (0.04 < cov < 0.20)          # a little depth overlap reads as "behind"
            elif mode == "negative":
                side = np.sign(cx - fcx) == np.sign(W / 2 - mcx) if abs(W / 2 - mcx) > W * 0.03 else True
                s = -8.0 * cov - 10.0 * fo + 1.0 * side - 1.6 * abs(cy - fcy) / H \
                    - 1.4 * max(0, abs(cx - fcx) / W - 0.18)
            else:  # front: never on a face
                s = -12.0 * fo - 3.0 * cov - 1.0 * abs(cy / H - fallback_y) - 0.4 * abs(cx / W - 0.5)
            for (ax, ay) in (avoid or ()):
                s -= 2.5 * math.exp(-(((cx - ax) / (0.22 * W)) ** 2 + ((cy - ay) / (0.22 * H)) ** 2))
            if s > bs:
                bs, best = s, (cx, cy)
    if best is None or (mode == "front" and bs < -3):
        return W / 2, H * fallback_y
    return best


def sample_text_color(img, box):
    """Steel grey-blue sampled from the shot: dark on bright regions, light on dark ones."""
    x, y, w, h = [int(v) for v in box]
    H, W = img.shape[:2]
    reg = img[max(0, y):min(H, y + h), max(0, x):min(W, x + w)]
    if reg.size == 0:
        return (255, 255, 255)
    b, g, r = [float(v) for v in reg.reshape(-1, 3).mean(0)]
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    if lum > 140:
        base = np.array([r, g, b]) * 0.35 + np.array([70, 88, 112]) * 0.65
        return tuple(int(v) for v in base * 0.85)
    base = np.array([r, g, b]) * 0.15 + np.array([214, 224, 238]) * 0.85
    return tuple(int(min(255, v)) for v in base)


# ---------------------------------------------------------------- kinetic layer
def _roles(preset, H, W):
    P = PRESETS[preset]
    return P["roles_v"] if (H > W and "roles_v" in P) else P["roles"]


def _font(preset, role):
    f = PRESETS[preset]["font"]
    return f.get(role, f["*"])


def _words_for(e, ctx):
    ws = e.get("words")
    if ws is None:
        ws = ctx.get("words") or []
        if "block" in e:
            ws = [w for w in ws if w.get("block") == e["block"]]
        t0, t1 = e.get("t0", -1e9), e.get("t1", 1e9)
        ws = [w for w in ws if t0 - 1e-6 <= w["t"] < t1]
    ws = sorted(ws, key=lambda w: w["t"])
    for w in ws:
        if "role" not in w:
            w["role"] = "filler" if len(w["w"]) <= 3 and e.get("preset") == "negative_space" else "main"
    return ws


def _sc(fps):
    return fps / 30.0


def _state(e, ctx):
    key = ("kin", id(e))
    c = ctx["cache"]
    if key not in c:
        c[key] = {"place": {}, "words": _words_for(e, ctx)}
    return c[key]


def _plate_and_matte(ctx):
    m = ctx["matte"]() if callable(ctx.get("matte")) else None
    return ctx.get("plate"), m


def layer_kinetic(T, e, ctx):
    preset = e.get("preset", "lyric_slam")
    fn = {"lyric_slam": _lyric_slam, "negative_space": _block_preset, "stacked_title": _block_preset,
          "bw_line": _block_preset, "subtitle_glow": _subtitle_glow, "kinetic_side": _kinetic_side}[preset]
    W, H = ctx["W"], ctx["H"]
    if T < e.get("t0", -1e9) - 0.5 or T > e.get("t1", 1e9) + 1.0:
        return None
    canvas = np.zeros((H, W, 4), np.float32)
    drawn = fn(canvas, T, e, ctx, preset)
    return canvas if drawn else None


def _fit_cap(text, font, cap, W, H, fit, floor_cap, max_cap):
    """Fit a word to fit[0]..fit[1] of W: short words grow (to 30% W or 22% H cap, never shrink a
    hero), long words shrink but keep the role floor up to 92% of W."""
    w = max(1.0, font_for_cap(font, cap).getlength(text))
    lo, hi = fit
    if w < lo * W:
        cap = min(cap * lo * W / w, max(cap, 0.22 * H))
    elif w > hi * W:
        c2 = cap * hi * W / w
        if c2 < floor_cap:
            c2 = min(floor_cap, cap * 0.92 * W / w)
        cap = c2
    return min(cap, max_cap)


def _lyric_slam(canvas, T, e, ctx, preset):
    P = PRESETS[preset]
    W, H, fps = ctx["W"], ctx["H"], ctx["fps"]
    vert = H > W
    st = _state(e, ctx)
    ws = st["words"]
    gf = frame_of(T, fps)
    sc = _sc(fps)
    roles = _roles(preset, H, W)
    fit = P["fit_v"] if vert else P["fit"]
    drawn = False
    for i, w in enumerate(ws):
        fa = frame_of(w["t"], fps) - int(e.get("lead", 1))
        nxt = frame_of(ws[i + 1]["t"], fps) - int(e.get("lead", 1)) if i + 1 < len(ws) else None
        own = frame_of(w["t1"], fps) + 2 if "t1" in w else fa + int(18 * sc)
        end = nxt if (nxt is not None and nxt - fa <= int(36 * sc)) else own
        end = max(end, fa + int(4 * sc))
        last = nxt is None or (nxt - end) > int(6 * sc) or w.get("last")
        fade_n = int(3 * sc) if last else 0
        if not (fa <= gf < end + fade_n):
            continue
        role = w.get("role", "main")
        text = w["w"].upper() if P["caps"] else w["w"]
        cap = roles.get(role, roles["main"]) * H
        cap = _fit_cap(text, _font(preset, role), cap, W, H, fit, roles["main"] * H, roles["slam"] * H)
        glow = e.get("glow", P["glow"]) if role in ("hero", "slam") else None
        spr, info = text_sprite(text, _font(preset, role), cap, fill=tuple(e.get("color", P["fill"])),
                                stroke=e.get("stroke", 0.10), shadow=0.5, glow=glow)
        plate, m = _plate_and_matte(ctx)
        behind = m is not None and e.get("occlude", True) and e.get("z", "over") in ("behind", "over")
        need = i not in st["place"]
        if not need and behind and "x" not in e:
            # a cut or a move can bury the word: re-place when under 50% stays visible
            (px, py) = st["place"][i]
            x0, y0 = int(max(0, px - info["w"] / 2)), int(max(0, py - info["h"] / 2))
            box = m[y0:y0 + info["h"], x0:x0 + info["w"]]
            need = box.size > 0 and float(box.mean()) > 0.35
        if need:
            faces = detect_faces(plate, m) if plate is not None else []
            mode = "behind" if behind else "front"
            if "x" in e or "y" in e:
                pos = (e.get("x", .5) * W, e.get("y", P["fallback_y"]) * H)
            else:
                pos = place_box(info["w"], info["h"], W, H, m, faces, mode, vert,
                                P["fallback_y_v"] if vert else P["fallback_y"])
            st["place"][i] = pos
            st["occ"] = behind
            st["faces"] = faces
        cx, cy = st["place"][i]
        k = gf - fa
        hero = role in ("hero", "slam")
        n_in = int((2 if hero else 3) * sc)
        s0 = 1.6 if hero else 1.25
        s0 = max(1.0, min(s0, 0.98 * W / max(1, info["w"])))   # entry never spills off frame (stays readable)
        s = s0 + (1 - s0) * ease_out(k / max(1, n_in))
        alpha = 1.0
        if gf >= end:
            alpha = 1 - (gf - end + 1) / (fade_n + 1)
        dx = dy = 0
        if hero and k < n_in + int(2 * sc):
            r = ctx["rng"](f"shake{i}") if callable(ctx.get("rng")) else np.random.default_rng(gf)
            amp = 0.02 * W * (1 - k / (n_in + 2 * sc))
            dx, dy = (r.random() - .5) * 2 * amp, (r.random() - .5) * 2 * amp * 0.6
        paste_center(canvas, transform_sprite(spr, s), cx + dx, cy + dy, alpha)
        drawn = True
        if st.get("occ"):
            m = _plate_and_matte(ctx)[1]
            if m is not None:   # text behind the subject (same result as the host's subject re-paste)
                if hero and k < n_in + int(2 * sc):
                    # pro move: the hero slams IN FRONT for its entry, then drops behind;
                    # only the face stays clear during the slam
                    fm = np.zeros_like(m)
                    for (fx, fy, fw, fh) in st.get("faces", []):
                        cv2.ellipse(fm, (int(fx + fw / 2), int(fy + fh / 2)), (int(fw / 2), int(fh / 2)),
                                    0, 0, 360, 1.0, -1)
                    fm = cv2.GaussianBlur(fm, (0, 0), max(2, H * 0.02))
                    m = m * fm
                canvas *= (1.0 - m)[..., None]
    return drawn


def _block_preset(canvas, T, e, ctx, preset):
    """negative_space, stacked_title, bw_line: a block of lines, words revealed by time."""
    P = PRESETS[preset]
    W, H, fps = ctx["W"], ctx["H"], ctx["fps"]
    st = _state(e, ctx)
    ws = st["words"]
    if not ws:
        return False
    gf = frame_of(T, fps)
    sc = _sc(fps)
    roles = _roles(preset, H, W)
    lead = int(e.get("lead", 1))
    first = frame_of(ws[0]["t"], fps) - lead - (int(2 * sc) if P["entry"] == "fade_blur" else 0)
    t_end = e.get("t1", max(w.get("t1", w["t"] + 0.4) for w in ws) + 0.25)
    end = frame_of(t_end, fps)
    fade_n = int(3 * sc)
    if not (first <= gf < end + fade_n):
        return False
    # ---- layout (once): lines -> list of (word, sprite, info, x_offset)
    if "layout" not in st:
        plate, m = _plate_and_matte(ctx)
        lines = {}
        for w in ws:
            lines.setdefault(w.get("line", 0), []).append(w)
        col = P["fill"]
        L = []
        for li in sorted(lines):
            row = []
            for w in lines[li]:
                role = w.get("role", "main")
                text = w["w"].upper() if P["caps"] else w["w"]
                row.append((w, role, text, roles.get(role, roles["main"]) * H))
            L.append(row)
        # measure block with a provisional colour
        def build(colr):
            out, bw, bh = [], 0, 0
            for row in L:
                items, rw, rh = [], 0, 0
                for (w, role, text, cap) in row:
                    spr, info = text_sprite(text, _font(preset, role), cap, fill=colr,
                                            stroke=P.get("stroke", 0.0), shadow=P.get("shadow", 0.4),
                                            shear=P.get("shear", 0.0), grunge=P.get("grunge", 0.0),
                                            seed=hash(text) & 0xffff, tracking=0.02 if preset == "stacked_title" else 0)
                    items.append((w, spr, info, cap))
                    rw += info["w"] + (int(cap * 0.28) if preset != "stacked_title" else 0)
                    rh = max(rh, max(info["cap_h"], cap))
                out.append((items, rw, rh))
                bw = max(bw, rw)
                bh += rh * (1.18 if preset != "stacked_title" else 1.06)
            return out, bw, bh
        rows, bw, bh = build((255, 255, 255))
        faces = detect_faces(plate, m) if plate is not None else []
        if "x" in e or "y" in e:
            cx, cy = e.get("x", .25) * W, e.get("y", .4) * H
        else:
            cx, cy = place_box(bw * 1.05, bh * 1.05, W, H, m, faces, "negative", H > W)
        if col in ("sample", "contrast") and plate is not None:
            c = sample_text_color(plate, (cx - bw / 2, cy - bh / 2, bw, bh))
            if col == "contrast":
                c = (36, 36, 38) if sum(c) < 384 else (240, 240, 240)
            rows, bw, bh = build(tuple(e.get("color", c)))
        elif "color" in e:
            rows, bw, bh = build(tuple(e["color"]))
        st["layout"] = (rows, bw, bh, cx, cy)
        st["build"], st["col"] = build, (col if "color" not in e else None)
        st["cur"] = None
    rows, bw, bh, cx, cy = st["layout"]
    if st.get("col") in ("sample", "contrast") and ctx.get("plate") is not None:
        # re-sample the shot each frame so the block keeps contrast across flashes and cuts
        c = sample_text_color(ctx["plate"], (cx - bw / 2, cy - bh / 2, bw, bh))
        if st["col"] == "contrast":
            c = (36, 36, 38) if sum(c) < 384 else (240, 240, 240)
        c = tuple(int(v) // 24 * 24 for v in c)
        if st["cur"] is None or sum(abs(a - b) for a, b in zip(c, st["cur"])) > 60:
            st["cur"] = c
            rows = st["build"](c)[0]
            st["layout"] = (rows, bw, bh, cx, cy)
    align = e.get("align", "center" if preset == "stacked_title" else "left")
    y = cy - bh / 2
    out_a = 1.0 if gf < end else 1 - (gf - end + 1) / (fade_n + 1)
    exit_k = gf - end
    for (items, rw, rh) in rows:
        x = cx - (rw / 2 if align == "center" else bw / 2)
        base_y = y + rh  # baseline-ish: bottom-align caps on the row
        for (w, spr, info, cap) in items:
            fa = frame_of(w["t"], fps) - lead
            k = gf - fa
            wx, wy = x, base_y - info["cap_y"] - info["cap_h"]
            x += info["w"] + (int(cap * 0.28) if preset != "stacked_title" else 0)
            if P["entry"] == "fade_blur":
                n = int(5 * sc)
                k2 = k + int(2 * sc)          # fade starts 2 frames (30 fps) early: legible on the onset
                if k2 < 0:
                    continue
                u = ease_out(k2 / n, 2)
                sp = transform_sprite(spr, 1.0, blur=8 * (1 - u) * H / 1080)
                ox = (sp.shape[1] - spr.shape[1]) / 2
                over(canvas, sp, int(wx - ox), int(wy - ox), u * out_a)
                g = int(3 * sc)
                if 0 <= k < g:   # ghost of the newest word, 60% and slightly larger
                    gs = transform_sprite(spr, 1.10, blur=3)
                    over(canvas, gs, int(wx - (gs.shape[1] - spr.shape[1]) / 2),
                         int(wy - (gs.shape[0] - spr.shape[0]) / 2), 0.6 * (1 - k / g) * out_a)
            elif P["entry"] == "pop":
                if k < 0:
                    continue
                n = int(3 * sc)
                u = ease_back(k / n)
                s = 0.85 + 0.15 * u
                sp = transform_sprite(spr, s)
                over(canvas, sp, int(wx + (spr.shape[1] - sp.shape[1]) / 2),
                     int(wy + (spr.shape[0] - sp.shape[0]) / 2), min(1, k / max(1, n - 1) + 0.5) * out_a)
            else:  # slide_blur
                if k < 0:
                    continue
                n = int(4 * sc)
                u = ease_out(k / n)
                d = 0.06 * W * (1 - u)
                bl = 24 * (1 - u) * H / 1080
                if exit_k >= 0:
                    ue = (exit_k + 1) / (fade_n + 1)
                    d -= 0.06 * W * ue
                    bl = 24 * ue
                sp = transform_sprite(spr, 1.0, dblur=bl)
                over(canvas, sp, int(wx - d - (sp.shape[1] - spr.shape[1]) / 2), int(wy), min(1, u * 1.5))
        y += rh * (1.18 if preset != "stacked_title" else 1.06)
    return True


def _shot_id(ctx):
    """Shot counter for the current frame: ctx["shot_i"] when the host gives it, else a cut test
    (source frame jump, or a normalised 32x18 thumbnail that stops correlating; flashes do not count)."""
    if "shot_i" in ctx:
        return ctx["shot_i"]
    c = ctx["cache"].setdefault("_kin_shot", {"gf": None, "id": 0, "th": None, "sf": None})
    gf = ctx.get("gf")
    if c["gf"] == gf or ctx.get("plate") is None:
        return c["id"]
    th = cv2.resize(cv2.cvtColor(ctx["plate"], cv2.COLOR_BGR2GRAY), (32, 18),
                    interpolation=cv2.INTER_AREA).astype(np.float32)
    th = (th - th.mean()) / (th.std() + 4.0)
    sf = ctx.get("src_frame")
    cut = False
    if c["th"] is not None:
        corr = float((th * c["th"]).mean())
        cut = corr < 0.35 or (sf is not None and c["sf"] is not None and not (0 <= sf - c["sf"] <= 3))
    if cut:
        c["id"] += 1
    c.update(gf=gf, th=th, sf=sf)
    return c["id"]


def _side_groups(ws, e):
    """Split words into on-screen groups: a block id, a pause, max_words, or a slam starts a new group."""
    groups, cur = [], []
    for w in ws:
        if cur:
            p = cur[-1]
            gap = w["t"] - p.get("t1", p["t"] + 0.3)
            if (w.get("block") != p.get("block")) or gap > e.get("gap", 0.45) \
                    or len(cur) >= int(e.get("max_words", 4)) or "slam" in (w.get("role"), p.get("role")):
                groups.append(cur)
                cur = []
        cur.append(w)
    if cur:
        groups.append(cur)
    return groups


def _kinetic_side(canvas, T, e, ctx, preset):
    """kinetic_side: moving caption groups beside the subject; the spot changes each shot and group."""
    P = PRESETS[preset]
    W, H, fps = ctx["W"], ctx["H"], ctx["fps"]
    st = _state(e, ctx)
    ws = st["words"]
    if not ws:
        return False
    gf = frame_of(T, fps)
    sc = _sc(fps)
    roles = _roles(preset, H, W)
    lead = int(e.get("lead", 1))
    n_in, pre, n_out = int(5 * sc), int(4 * sc), int(5 * sc)   # entry settles by the appear frame
    caps = e.get("caps", P["caps"])
    if "groups" not in st:
        gs = _side_groups(ws, e)
        meta = []
        for gi, g in enumerate(gs):
            g0 = frame_of(g[0]["t"], fps) - lead - pre
            last = g[-1]
            ge = frame_of(last.get("t1", last["t"] + 0.5), fps) + int(6 * sc)
            ge = max(ge, frame_of(last["t"], fps) + int(8 * sc))
            meta.append([g0, ge])
        for gi in range(len(meta) - 1):   # exit finishes as the next group enters
            meta[gi][1] = max(min(meta[gi][1], meta[gi + 1][0] + int(2 * sc) - n_out),
                              frame_of(gs[gi][-1]["t"], fps) + int(4 * sc))
        if "t1" in e and meta:
            meta[-1][1] = min(meta[-1][1], frame_of(e["t1"], fps))
        st.update(groups=gs, gmeta=meta, lay={}, recent=[])
    shot = _shot_id(ctx)
    drawn = occ = False
    plate, m = _plate_and_matte(ctx)
    for gi, g in enumerate(st["groups"]):
        g0, ge = st["gmeta"][gi]
        if not (g0 <= gf < ge + n_out):
            continue
        lay = st["lay"].get(gi)
        if lay is not None and lay["shot"] == shot and m is not None and gf - lay["made"] >= int(2 * sc):
            # the subject moved over the block: re-place it (a word may tuck behind, never vanish)
            (bx, by), (bw_, bh_) = lay["c"], lay["wh"]
            y0, y1 = int(max(0, by - bh_ / 2)), int(min(H, by + bh_ / 2))
            x0, x1 = int(max(0, bx - bw_ / 2)), int(min(W, bx + bw_ / 2))
            if y1 > y0 and x1 > x0 and float(m[y0:y1, x0:x1].mean()) > lay["cov_max"]:
                lay = None
        if lay is None or lay["shot"] != shot:
            old = st["lay"].get(gi)
            # ---- layout: rows of words (auto-wrap at 30% W, hero on its own row), placed in negative space
            rows, row = [], []
            for w in g:
                role = w.get("role", "main")
                cap = roles.get(role, roles["main"]) * H
                text = w["w"].upper() if caps else w["w"]
                wid = font_for_cap(_font(preset, role), cap).getlength(text)
                rw = sum(it[3] + it[2] * 0.28 for it in row)
                brk = row and ("line" in w and w["line"] != row[-1][0].get("line")
                               or "line" not in w and (rw + wid > 0.30 * W or role in ("hero", "slam")
                                                       or row[-1][1] in ("hero", "slam")))
                if brk:
                    rows.append(row)
                    row = []
                row.append((w, role, cap, wid, text))
            rows.append(row)
            bw = max(sum(it[3] + it[2] * 0.28 for it in r) for r in rows)
            rhs = [max(it[2] for it in r) * 1.30 for r in rows]
            bh = sum(rhs)
            faces = detect_faces(plate, m) if plate is not None else []
            mode = "behind" if (m is not None and e.get("behind", False)) else "negative"
            avoid = list(st["recent"][-3:]) + ([old["c"]] if old else [])
            if "x" in e or "y" in e:
                cx, cy = e.get("x", .25) * W, e.get("y", .4) * H
            else:
                cx, cy = place_box(bw * 1.05, bh * 1.05, W, H, m, faces, mode, H > W, avoid=avoid)
            if m is not None and m.max() > 0.5:
                ys_, xs_ = np.where(m > 0.5)
                scx = float(xs_.mean())
            else:
                scx = W / 2
            right = cx < scx            # block left of the subject: right-align toward it, enter from the left
            n_g = len(st["recent"])
            d = (0.0, -1.0) if n_g % 3 == 2 else ((1.0, 0.0) if right else (-1.0, 0.0))
            items, y = [], cy - bh / 2
            for r, rh in zip(rows, rhs):
                rw = sum(it[3] + it[2] * 0.28 for it in r) - r[-1][2] * 0.28
                x = (cx + bw / 2 - rw) if right else (cx - bw / 2)
                for (w, role, cap, wid, text) in r:
                    colr = tuple(e.get("color", sample_text_color(plate, (x, y, wid, rh))   # per word: contrast
                                       if plate is not None and P["fill"] == "sample" else (240, 240, 240)))
                    spr, info = text_sprite(text, _font(preset, role), cap, fill=colr, stroke=P.get("stroke", 0.0),
                                            shadow=P.get("shadow", 0.6),
                                            glow=e.get("glow", P["glow"]) if role == "slam" else None)
                    wcy = y + rh * 0.85 - info["cap_y"] - info["cap_h"] + info["h"] / 2   # shared baseline per row
                    items.append(dict(w=w, role=role, spr=spr, cap=cap, cx=x + info["w"] / 2, cy=wcy))
                    x += wid + cap * 0.28
                y += rh
            # entry start per word: its onset (stagger comes from the onsets), never later
            for j, it in enumerate(items):
                it["f0"] = frame_of(it["w"]["t"], fps) - lead - pre
                it["rot0"] = (7.0 if it["role"] in ("hero", "slam") else 5.0) * (1 if (j + gi) % 2 else -1)
            lay = dict(c=(cx, cy), wh=(bw, bh), d=d, items=items, tilt=1.2 * (1 if gi % 2 else -1), shot=shot,
                       made=gf, cov_max=0.45 if mode == "behind" else 0.20,
                       occ=m is not None and e.get("occlude", True), rentry=gf if old else None)
            st["lay"][gi] = lay
            st["recent"].append((cx, cy))
        dx_, dy_ = lay["d"]
        hold_s = max(0.0, (gf - g0) / fps)
        drift = min(0.045 * W, 0.022 * W * hold_s)              # slow drift while it holds
        gx, gy = dx_ * drift, dy_ * drift * 0.6
        ux = (gf - ge + 1) / (n_out + 1) if gf >= ge else 0.0  # exit progress
        ex = ux * ux
        for it in lay["items"]:
            k = gf - it["f0"]
            if lay["rentry"] is not None:                       # re-placed after a cut: quick re-entry
                k = min(k, int(1.5 * sc) + (gf - lay["rentry"]) * 2)
            if k < 0:
                continue
            u = min(1.0, k / max(1, n_in))
            ue = ease_out(u, 3)
            hero = it["role"] in ("hero", "slam")
            s = (1.5 + (1.0 - 1.5) * ue) if hero else (0.6 + 0.4 * ease_back(u))
            s *= 1.0 + 0.015 * hold_s + 0.12 * ex
            rot = lay["tilt"] + (it["rot0"] - lay["tilt"]) * (1 - ue)
            off = -0.06 * W * (1 - ue) + 0.08 * W * ex
            horiz = abs(dx_) > 0
            dbl = min(36 * H / 1080, 1.1 * it["cap"]) * (1 - ue) + 30 * ex * H / 1080   # blur scales with the word
            spr = transform_sprite(it["spr"], s, blur=(10 * ex + (0 if horiz else 6 * (1 - ue))) * H / 1080,
                                   dblur=dbl if horiz else 0.0, rot=rot)
            a = min(1.0, 0.25 + ue) * (1.0 - ux)
            if a <= 0.01:
                continue
            paste_center(canvas, spr, it["cx"] + gx + dx_ * off, it["cy"] + gy + dy_ * off, a)
            drawn = True
            occ = occ or lay["occ"]
    if drawn and occ and m is not None:   # words sit behind the subject where they overlap it
        canvas *= (1.0 - m)[..., None]
    return drawn


def _subtitle_glow(canvas, T, e, ctx, preset):
    P = PRESETS[preset]
    W, H, fps = ctx["W"], ctx["H"], ctx["fps"]
    st = _state(e, ctx)
    ws = st["words"]
    if not ws:
        return False
    gf = frame_of(T, fps)
    lead = int(e.get("lead", 1))
    first = frame_of(ws[0]["t"], fps) - lead
    end = frame_of(e.get("t1", ws[-1].get("t1", ws[-1]["t"] + 0.5) + 0.2), fps)
    if not (first <= gf < end):
        return False
    cap = _roles(preset, H, W)["main"] * H
    sp_w, sp_g = [], []
    for w in ws:
        sp_w.append(text_sprite(w["w"], "xbold", cap, fill=(255, 255, 255), stroke=0, shadow=0.5,
                                glow=(255, 255, 255))[0])
        sp_g.append(text_sprite(w["w"], "xbold", cap, fill=(140, 140, 140), stroke=0, shadow=0.5)[0])
    gap = cap * 0.30
    total = sum(s.shape[1] for s in sp_w) + gap * (len(ws) - 1)
    x = W / 2 - total / 2
    cy = H * e.get("y", 0.84 if W >= H else 0.70)
    layer = np.zeros_like(canvas)
    for w, a, b in zip(ws, sp_w, sp_g):
        on = gf >= frame_of(w["t"], fps) - lead
        s = a if on else b
        over(layer, s, int(x), int(cy - s.shape[0] / 2), 1.0 if on else 0.85)
        x += a.shape[1] + gap
    # 2 px RGB split: shift B and R channels of the premult layer
    k = max(1, int(2 * H / 1080))
    split = layer.copy()
    split[:, k:, 2] = np.maximum(layer[:, k:, 2], layer[:, :-k, 2] * 0.8)
    split[:, :-k, 0] = np.maximum(layer[:, :-k, 0], layer[:, k:, 0] * 0.8)
    canvas[:] = split
    return True


# ---------------------------------------------------------------- motion-design kit
def _anchor(e, ctx):
    W, H = ctx["W"], ctx["H"]
    a = e.get("anchor")
    if a in ("face", "eyes"):
        c = ctx["cache"].setdefault(("anchor", id(e)), {})
        if "p" not in c:
            plate, m = _plate_and_matte(ctx)
            p = None
            if a == "eyes" and callable(ctx.get("eyes")):
                p = ctx["eyes"]()
            if p is None and plate is not None:
                fb = detect_faces(plate, m)
                if fb:
                    x, y, w, h = fb[0]
                    p = (x + w / 2, y + h * (0.45 if a == "eyes" else 0.5), max(w, h) * 0.55)
            c["p"] = p
        if c["p"] is not None:
            return c["p"]
    return e.get("x", .5) * W, e.get("y", .5) * H, e.get("r", .12) * H


def _pil_layer(W, H):
    return Image.new("RGBA", (W, H), (0, 0, 0, 0))


def _wobble_path(pts, seed, amp):
    r = np.random.default_rng(seed)
    pts = np.asarray(pts, np.float32)
    n = len(pts)
    noise = np.cumsum(r.normal(0, 1, (n, 2)), 0)
    noise -= np.linspace(noise[0], noise[-1], n)
    return pts + noise / max(1, np.abs(noise).max()) * amp


def layer_kit(T, e, ctx):
    W, H, fps = ctx["W"], ctx["H"], ctx["fps"]
    t0, t1 = e.get("t0", 0.0), e.get("t1", e.get("t0", 0.0) + 2.0)
    sc = _sc(fps)
    f0, f1, gf = frame_of(t0, fps), frame_of(t1, fps), frame_of(T, fps)
    el = e.get("el", "pill")
    tail = int(8 * sc) if el == "title_bar" else int(4 * sc)
    if gf < f0 or gf >= f1 + tail:
        return None
    k = gf - f0
    ko = gf - f1  # >= 0 during the exit
    canvas = np.zeros((H, W, 4), np.float32)
    seed = e.get("seed", 1)
    col = tuple(e.get("color", (255, 255, 255)))
    if el == "title_bar":
        bh = int(0.09 * H)
        u = ease_out(k / (8 * sc))
        if ko >= 0:
            u = 1 - ease_out(ko / (8 * sc), 2)
        y = int(-bh + bh * u)
        bar = Image.new("RGBA", (W, bh), tuple(e.get("bar", (244, 244, 244))) + (255,))
        d = ImageDraw.Draw(bar)
        f = font_for_cap("black_it", 0.032 * H)
        txt = e.get("text", "“Title”")
        tw = f.getlength(txt)
        bb = f.getbbox("H")
        d.text(((W - tw) / 2, (bh - (bb[3] - bb[1])) / 2 - bb[1]), txt, font=f, fill=(12, 12, 12, 255))
        sh = to_premult(bar)
        over(canvas, sh, 0, y)
        # soft shadow under the bar
        shadow = np.zeros((int(0.02 * H), W, 4), np.float32)
        shadow[..., 3] = np.linspace(0.35, 0, shadow.shape[0])[:, None]
        over(canvas, shadow, 0, y + bh)
        return canvas
    if el in ("pill", "stamp", "badge"):
        cx, cy, _ = _anchor(e, ctx)
        if el == "pill":
            cap = e.get("size", 0.028) * H
            f = font_for_cap("black", cap)
            txt = e.get("text", "LABEL").upper()
            tw = int(f.getlength(txt))
            pw, ph = tw + int(cap * 1.6), int(cap * 2.2)
            im = Image.new("RGBA", (pw + 8, ph + 8), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            fill = tuple(e.get("fill", (255, 200, 40)))
            d.rounded_rectangle((4, 4, pw + 4, ph + 4), radius=ph // 2, fill=fill + (255,),
                                outline=(20, 20, 20, 255), width=max(2, int(cap * 0.12)))
            bb = f.getbbox("H")
            d.text((4 + (pw - tw) / 2, 4 + (ph - (bb[3] - bb[1])) / 2 - bb[1]), txt, font=f,
                   fill=tuple(e.get("text_color", (15, 15, 15))) + (255,))
            spr = to_premult(im)
            u = ease_back(k / (6 * sc))
            s, rot = 0.8 + 0.2 * u, 0
        elif el == "stamp":
            cap = e.get("size", 0.09) * H
            gold = tuple(e.get("color", (236, 190, 70)))
            spr, _ = text_sprite(e.get("text", "S-TIER").upper(), "cinzel", cap, fill=(0, 0, 0),
                                 stroke=0.0, shadow=0.0)
            # outlined: gold stroke ring around transparent letters, plus a box frame
            txt = e.get("text", "S-TIER").upper()
            f = font_for_cap("cinzel", cap)
            tw = int(f.getlength(txt))
            bb = f.getbbox("H")
            pad = int(cap * 0.45)
            im = Image.new("RGBA", (tw + 2 * pad, int(cap * 1.0) + 2 * pad), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            d.text((pad, pad - bb[1]), txt, font=f, fill=(0, 0, 0, 0), stroke_width=max(2, int(cap * .06)),
                   stroke_fill=gold + (255,))
            lw = max(3, int(cap * 0.07))
            d.rectangle((lw, lw, im.width - lw, im.height - lw), outline=gold + (255,), width=lw)
            a = np.asarray(im).copy()
            hole = fractal_noise(im.height, im.width, seed) < 0.18
            a[..., 3] = np.where(hole, (a[..., 3] * 0.25).astype(np.uint8), a[..., 3])
            spr = to_premult(Image.fromarray(a))
            u = ease_out(k / (3 * sc), 4)
            s, rot = 1.4 - 0.4 * u, e.get("rot", -8)
        else:  # badge
            r = int(e.get("size", 0.06) * H)
            im = Image.new("RGBA", (r * 2 + 8, r * 2 + 8), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            g = tuple(e.get("color", (52, 199, 89)))
            d.ellipse((4, 4, 2 * r + 4, 2 * r + 4), fill=g + (255,), outline=(255, 255, 255, 255),
                      width=max(2, r // 12))
            d.line([(r * 0.55 + 4, r * 1.05 + 4), (r * 0.88 + 4, r * 1.38 + 4), (r * 1.5 + 4, r * 0.66 + 4)],
                   fill=(255, 255, 255, 255), width=max(3, r // 5), joint="curve")
            spr = to_premult(im)
            u = ease_back(k / (6 * sc), 2.4)
            s, rot = 0.3 + 0.7 * u, 0
            # sparkles
            rng = np.random.default_rng(seed)
            n = 14
            ang = rng.random(n) * 2 * np.pi
            sp = (0.6 + rng.random(n)) * r * 2.2
            life = k / (14 * sc)
            if 0 < life < 1:
                pl = _pil_layer(W, H)
                d2 = ImageDraw.Draw(pl)
                for a_, v in zip(ang, sp):
                    px, py = cx + math.cos(a_) * v * ease_out(life), cy + math.sin(a_) * v * ease_out(life)
                    z = max(1, int(r * 0.12 * (1 - life)))
                    d2.line([(px - z * 2, py), (px + z * 2, py)], fill=(255, 240, 160, 255), width=max(1, z // 2))
                    d2.line([(px, py - z * 2), (px, py + z * 2)], fill=(255, 240, 160, 255), width=max(1, z // 2))
                over(canvas, to_premult(pl), 0, 0, 1 - life)
        a_out = 1.0 if ko < 0 else max(0, 1 - (ko + 1) / (tail + 1))
        paste_center(canvas, transform_sprite(spr, s, rot=rot), cx, cy, a_out)
        return canvas
    if el in ("arrow", "ring"):
        cx, cy, r = _anchor(e, ctx)
        red = tuple(e.get("color", (235, 40, 40) if el == "arrow" else (60, 230, 90)))
        lw = max(3, int(e.get("width", 0.008) * H))
        n_draw = 8 * sc
        u = ease_out(k / n_draw, 2)
        if el == "ring":
            rx, ry = r * e.get("rx", 1.25), r * e.get("ry", 0.9)
            ang = np.linspace(-0.4, 2 * np.pi + 0.35, 90)
            pts = np.stack([cx + rx * np.cos(ang), cy + ry * np.sin(ang)], 1)
        else:
            x0 = e.get("x0", 0.18) * W
            y0 = e.get("y0", 0.80) * H
            tip = np.array([cx, cy]) + np.array([x0 - cx, y0 - cy]) / max(1, math.hypot(x0 - cx, y0 - cy)) * r * 0.9
            tt = np.linspace(0, 1, 60)[:, None]
            mid = (np.array([x0, y0]) + tip) / 2 + np.array([-(tip[1] - y0), tip[0] - x0]) * 0.18
            pts = (1 - tt) ** 2 * np.array([x0, y0]) + 2 * (1 - tt) * tt * mid + tt ** 2 * tip
        pts = _wobble_path(pts, seed, 0.006 * H)
        m = max(2, int(len(pts) * u))
        pl = _pil_layer(W, H)
        d = ImageDraw.Draw(pl)
        P = [tuple(p) for p in pts[:m]]
        d.line(P, fill=(0, 0, 0, 120), width=lw + 4, joint="curve")
        d.line(P, fill=red + (255,), width=lw, joint="curve")
        if el == "arrow" and u > 0.95:
            tip, prev = pts[-1], pts[-6]
            v = (tip - prev) / max(1e-3, np.linalg.norm(tip - prev))
            nrm = np.array([-v[1], v[0]])
            L = 0.035 * H
            for sgn in (1, -1):
                q = tip - v * L + nrm * L * 0.6 * sgn
                d.line([tuple(tip), tuple(q)], fill=red + (255,), width=lw, joint="curve")
        a_out = 1.0 if ko < 0 else max(0, 1 - (ko + 1) / (tail + 1))
        return over(canvas, to_premult(pl), 0, 0, a_out)
    if el == "title_pair":
        cx, cy, _ = _anchor(e, ctx)
        a, b = e.get("text", "THE"), e.get("text2", "Strongest")
        sa, ia = text_sprite(a.upper(), "black", 0.045 * H, fill=col, stroke=0.0, shadow=0.5)
        sb, ib = text_sprite(b, "playfair_it", 0.06 * H, fill=tuple(e.get("gold", (232, 192, 96))),
                             stroke=0.0, shadow=0.5, glow=(160, 110, 30))
        u = ease_out(k / (6 * sc))
        a_out = u if ko < 0 else max(0, 1 - (ko + 1) / (tail + 1))
        gap = 0.012 * W
        tw = ia["w"] + gap + ib["w"]
        rise = (1 - u) * 0.03 * H
        base = cy + 0.03 * H
        over(canvas, sa, int(cx - tw / 2), int(base - ia["cap_y"] - ia["cap_h"] + rise), a_out)
        over(canvas, sb, int(cx - tw / 2 + ia["w"] + gap), int(base - ib["cap_y"] - ib["cap_h"] + rise * 1.6), a_out)
        return canvas
    if el == "watermark_flicker":
        cx, cy, _ = _anchor(e, ctx)
        txt = e.get("text", "lazyboy")
        cap = e.get("size", 0.03) * H
        rng = np.random.default_rng(seed)
        order = rng.permutation(len(txt))
        dur = 1.0 * fps
        shown = int(len(txt) * min(1, k / dur)) + (1 if k >= 0 else 0)
        vis = set(order[:shown].tolist())
        f = font_for_cap("fraktur", cap)
        tw = f.getlength(txt)
        x = cx - tw / 2
        pl = _pil_layer(W, H)
        d = ImageDraw.Draw(pl)
        bb = f.getbbox("H")
        flick = 0.7 + 0.3 * np.random.default_rng(seed * 997 + gf).random()
        for i, ch in enumerate(txt):
            if i in vis:
                d.text((x, cy - (bb[3] - bb[1]) / 2 - bb[1]), ch, font=f, fill=col + (255,))
            x += f.getlength(ch)
        a_out = e.get("opacity", 0.35) * flick * (1.0 if ko < 0 else max(0, 1 - (ko + 1) / (tail + 1)))
        return over(canvas, to_premult(pl), 0, 0, a_out)
    if el == "credit_outro":
        cx, cy, _ = _anchor(e, ctx)
        small, big = e.get("text", "MADE BY").upper(), e.get("text2", "LAZYBOY").upper()
        ss, si = text_sprite(small, "black", 0.03 * H, fill=col, stroke=0.0, shadow=0.4, tracking=0.6)
        bs, bi = text_sprite(big, "anton", 0.14 * H, fill=tuple(e.get("big_color", (70, 70, 74))),
                             stroke=0.0, shadow=0.0, tracking=0.45, grunge=0.28, seed=seed)
        u = ease_out(k / (10 * sc))
        a_out = u if ko < 0 else max(0, 1 - (ko + 1) / (tail + 1))
        over(canvas, ss, int(cx - si["w"] / 2), int(cy - bi["h"] * 0.5 - si["h"] * 1.6), a_out)
        bsp = transform_sprite(bs, 1.06 - 0.06 * u)
        paste_center(canvas, bsp, cx, cy, a_out)
        return canvas
    raise ValueError(f"unknown kit element {el!r}")


LAYERS = {"kinetic": layer_kinetic, "kit": layer_kit}


# ---------------------------------------------------------------- demos
def demo_words(preset):
    if preset == "lyric_slam":
        return [dict(w="NAH", t=0.10, role="main"), dict(w="I'D", t=0.55, role="main"),
                dict(w="WIN", t=1.02, t1=1.80, role="hero"), dict(w="THE", t=2.05, role="main"),
                dict(w="STRONGEST", t=2.45, t1=3.05, role="main"), dict(w="GOJO", t=3.10, t1=3.90, role="hero")]
    if preset == "negative_space":
        L = [("throughout", "filler", 0), ("heaven", "main", 0), ("and", "filler", 1), ("earth", "main", 1),
             ("I", "filler", 2), ("alone", "filler", 2), ("am", "filler", 2), ("the", "filler", 3),
             ("Honored", "hero", 3), ("One", "main", 4)]
        t = [0.15, 0.55, 0.95, 1.15, 1.60, 1.75, 2.05, 2.30, 2.50, 3.05]
        return [dict(w=w, role=r, line=l, t=tt, block=1) for (w, r, l), tt in zip(L, t)]
    if preset == "kinetic_side":
        L = [("nah", "filler", 0.10), ("I'd", "filler", 0.30), ("win", "hero", 0.55),
             ("throughout", "filler", 1.40), ("heaven", "main", 1.50), ("and", "filler", 1.85),
             ("earth", "main", 2.05), ("I", "filler", 2.75), ("alone", "main", 2.95), ("STRONGEST", "hero", 3.35)]
        return [dict(w=w, role=r, t=t, t1=t + 0.30) for (w, r, t) in L]
    if preset == "stacked_title":
        return [dict(w="THE", t=0.2, role="filler", line=0), dict(w="HONORED", t=0.6, role="main", line=1),
                dict(w="ONE", t=1.0, role="hero", line=2)]
    if preset == "bw_line":
        return [dict(w="NAH", t=0.3, role="main", line=0), dict(w="I'D WIN", t=0.7, role="hero", line=1)]
    if preset == "subtitle_glow":
        ws = "can AI really make this edit".split()
        return [dict(w=w, t=0.2 + 0.32 * i) for i, w in enumerate(ws)]
    return []


def demo_layers(preset, dur):
    if preset == "kit":
        return [
            dict(type="kit", el="title_bar", text="“Nah, I'd Win”", t0=0.0, t1=dur - 0.3, z="over"),
            dict(type="kit", el="ring", anchor="face", t0=0.4, t1=2.2, z="over", rx=1.1, ry=1.25),
            dict(type="kit", el="arrow", anchor="face", x0=0.16, y0=0.82, t0=0.7, t1=2.2, z="over"),
            dict(type="kit", el="pill", text="Gojo Satoru", x=0.16, y=0.88, t0=0.9, t1=2.4, z="over"),
            dict(type="kit", el="stamp", text="S-TIER", x=0.80, y=0.70, t0=1.4, t1=3.0, z="over"),
            dict(type="kit", el="badge", x=0.88, y=0.22, t0=2.3, t1=dur, z="over"),
            dict(type="kit", el="title_pair", text="THE", text2="Strongest", x=0.5, y=0.86, t0=2.6, t1=dur, z="over"),
            dict(type="kit", el="watermark_flicker", text="lazyboy edits", x=0.86, y=0.95, t0=0.0, t1=dur, z="over"),
        ]
    if preset == "credit":
        return [dict(type="kit", el="credit_outro", x=0.5, y=0.30, t0=0.2, t1=dur, z="behind")]
    return [dict(type="kinetic", preset=preset, t0=0.0, t1=dur, z="over", words=demo_words(preset))]


# ---------------------------------------------------------------- quick-look host (CLI)
def probe(path):
    o = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height,r_frame_rate", "-of", "json", path],
                       capture_output=True, text=True, check=True)
    s = json.loads(o.stdout)["streams"][0]
    n, d = s["r_frame_rate"].split("/")
    return s["width"], s["height"], float(n) / float(d)


class FrameReader:
    """Streams source frames in order through one ffmpeg pipe, keeping a 4-frame window (low RAM)."""

    def __init__(self, path, t_in, dur, w, h):
        cmd = ["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{t_in:.4f}", "-i", path, "-t", f"{dur + 0.1:.4f}",
               "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
        self.p = subprocess.Popen(cmd, stdout=subprocess.PIPE)
        self.w, self.h, self.buf, self.n, self.eof = w, h, {}, 0, False

    def _read(self):
        b = self.p.stdout.read(self.w * self.h * 3)
        if len(b) < self.w * self.h * 3:
            self.eof = True
            return False
        self.buf[self.n] = np.frombuffer(b, np.uint8).reshape(self.h, self.w, 3)
        self.n += 1
        for k in [k for k in self.buf if k < self.n - 4]:
            del self.buf[k]
        return True

    def get(self, i):
        while i >= self.n and not self.eof:
            self._read()
        if i >= self.n:
            i = self.n - 1
        return i, self.buf[max(i, min(self.buf))]

    def close(self):
        self.p.kill()


class Matter:
    """isnet-anime subject matte (onnxruntime), cached as references/edl-schema.md PNGs. M4's fx_matte.py is
    preferred when present: its cache is read the same way."""

    def __init__(self, cache_dir, clip, fps, size):
        self.dir = os.path.join(cache_dir, os.path.splitext(os.path.basename(clip))[0])
        os.makedirs(self.dir, exist_ok=True)
        self.clip, self.fps, self.size = clip, fps, size
        self.sess = None

    def _model(self):
        if self.sess is None:
            import onnxruntime as ort
            p = os.path.expanduser("~/.u2net/isnet-anime.onnx")
            if not os.path.exists(p):
                p2 = os.path.expanduser("~/.cache/anime-edit/isnet-anime.onnx")
                p = p2 if os.path.exists(p2) else p
            self.sess = ort.InferenceSession(p, providers=["CoreMLExecutionProvider", "CPUExecutionProvider"]
                                             if sys.platform == "darwin" else ["CPUExecutionProvider"])
        return self.sess

    def get(self, sf, img):
        p = os.path.join(self.dir, f"{sf:06d}.png")
        if os.path.exists(p):
            return cv2.imread(p, cv2.IMREAD_GRAYSCALE).astype(np.float32) / 255.0
        s = self._model()
        x = cv2.resize(img[..., ::-1], (1024, 1024), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
        x = (x - np.array([0.485, 0.456, 0.406], np.float32)) / 1.0
        x = x.transpose(2, 0, 1)[None]
        y = s.run(None, {s.get_inputs()[0].name: x})[0][0, 0]
        y = (y - y.min()) / max(1e-6, y.max() - y.min())
        m = cv2.resize(y, (img.shape[1], img.shape[0]), interpolation=cv2.INTER_LINEAR)
        m = np.clip((m - 0.25) / 0.5, 0, 1)
        cv2.imwrite(p, (m * 255).astype(np.uint8))
        self._index(sf)
        return m

    def _index(self, sf):
        ip = os.path.join(self.dir, "index.json")
        d = {"clip": os.path.abspath(self.clip), "fps": self.fps, "size": list(self.size), "frames": [],
             "model": "isnet-anime"}
        if os.path.exists(ip):
            try:
                d = json.load(open(ip))
            except Exception:
                pass
        if sf not in d["frames"]:
            d["frames"].append(sf)
            d["frames"].sort()
        json.dump(d, open(ip, "w"))


def cover(img, W, H):
    h, w = img.shape[:2]
    s = max(W / w, H / h)
    r = cv2.resize(img, (int(math.ceil(w * s)), int(math.ceil(h * s))), interpolation=cv2.INTER_AREA
                   if s < 1 else cv2.INTER_LINEAR)
    y0, x0 = (r.shape[0] - H) // 2, (r.shape[1] - W) // 2
    return r[y0:y0 + H, x0:x0 + W]


def render_quick(clip, t_in, dur, layers, out, W=1920, H=1080, fps=60, words=None, mattes=None,
                 use_matte=True, grade=None, audio=None, audio_in=0.0, sheet=False, push=0.04):
    sw, sh, sfps = probe(clip)
    rd = FrameReader(clip, t_in, dur, sw, sh)
    sf0 = frame_of(t_in, sfps)
    matter = None
    if use_matte:
        try:
            import onnxruntime  # noqa: F401
            matter = Matter(mattes or os.path.join(ROOT, "work", "mattes"), clip, sfps, (sw, sh))
        except ImportError:
            print("onnxruntime missing: no matte, text falls back to empty-region placement", file=sys.stderr)
    N = int(round(dur * fps))
    os.makedirs(os.path.dirname(os.path.abspath(out)) or ".", exist_ok=True)
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
           "-r", str(fps), "-i", "-"]
    if audio:
        cmd += ["-ss", f"{audio_in:.4f}", "-t", f"{dur:.4f}", "-i", audio, "-map", "0:v", "-map", "1:a",
                "-c:a", "aac", "-b:a", "256k"]
    cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p", out]
    enc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    cache, mcache, mraw, prev = {}, {}, {}, None
    stills = []
    for gf in range(N):
        T = gf / fps
        si, cur = rd.get(int(math.floor(T * sfps + 1e-6)))
        _, nxt_f = rd.get(si + 1)
        u = gf / max(1, N - 1)
        z = 1.0 + push * (1 - (1 - u) ** 2)      # eased push-in (M1 does this for real EDLs)
        Wz, Hz = int(W * z), int(H * z)

        def geo(img, inter=cv2.INTER_AREA):
            r = cover(img, Wz, Hz) if img.ndim == 3 else cv2.resize(img, (Wz, Hz), interpolation=inter)
            y0, x0 = (Hz - H) // 2, (Wz - W) // 2
            return r[y0:y0 + H, x0:x0 + W]

        plate = geo(cur).copy()
        if grade == "bw":
            g = cv2.cvtColor(plate, cv2.COLOR_BGR2GRAY)
            g = np.clip((g.astype(np.float32) - 128) * 1.35 + 128, 0, 255).astype(np.uint8)
            plate = cv2.cvtColor(g, cv2.COLOR_GRAY2BGR)
        mat = None
        if matter is not None:
            if si not in mcache:
                for j in (si - 1, si, si + 1):
                    if j >= 0 and j not in mraw:
                        jj, fj = rd.get(j)
                        mraw[j] = matter.get(sf0 + jj, fj)
                for j in [j for j in mraw if j < si - 1]:
                    del mraw[j]
                mm = np.median(np.stack([mraw[j] for j in (si - 1, si, si + 1) if j in mraw]), 0)
                mcache = {si: mm}
            mm = mcache[si]
            mz = cv2.resize(mm, (int(math.ceil(sw * max(Wz / sw, Hz / sh))), int(math.ceil(sh * max(Wz / sw, Hz / sh)))))
            yy, xx = (mz.shape[0] - Hz) // 2, (mz.shape[1] - Wz) // 2
            mz = mz[yy:yy + Hz, xx:xx + Wz]
            y0, x0 = (Hz - H) // 2, (Wz - W) // 2
            mat = mz[y0:y0 + H, x0:x0 + W]
        rng = lambda salt, _gf=gf: np.random.default_rng(abs(hash((salt, _gf))) % (2 ** 32))
        ctx = dict(W=W, H=H, fps=fps, k=H / 1080, gf=gf, T=T, frame_of=lambda t: frame_of(t, fps),
                   src_path=clip, src_t=t_in + T, src_frame=sf0 + si, plate=plate, prev=prev,
                   matte=(lambda m=mat: m), cache=cache, rng=rng, words=words or [])
        img = plate.astype(np.float32) / 255.0
        any_behind = False
        for z_ in ("behind", "front", "over"):
            for L in layers:
                if L.get("z", "over") != z_:
                    continue
                lay = LAYERS[L["type"]](T, L, ctx)
                if lay is None:
                    continue
                if z_ == "behind":
                    any_behind = True
                img = img * (1 - lay[..., 3:4]) + lay[..., :3]
            if z_ == "behind" and any_behind and mat is not None:
                a = mat[..., None]
                img = img * (1 - a) + (plate.astype(np.float32) / 255.0) * a
        frame = np.clip(img * 255 + 0.5, 0, 255).astype(np.uint8)
        enc.stdin.write(frame.tobytes())
        prev = frame
        if sheet and gf % max(1, N // 12) == 0 and len(stills) < 12:
            stills.append((gf, frame))
    enc.stdin.close()
    enc.wait()
    rd.close()
    if sheet and stills:
        tw, th = 480, 270
        S = np.zeros((th * 3, tw * 4, 3), np.uint8)
        for i, (g, f) in enumerate(stills):
            t = cv2.resize(f, (tw, th), interpolation=cv2.INTER_AREA)
            cv2.putText(t, f"f{g}", (6, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 2)
            S[(i // 4) * th:(i // 4 + 1) * th, (i % 4) * tw:(i % 4 + 1) * tw] = t
        cv2.imwrite(os.path.splitext(out)[0] + "-sheet.jpg", S, [cv2.IMWRITE_JPEG_QUALITY, 88])
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--clip", required=True)
    ap.add_argument("--in", dest="t_in", type=float, default=0.0)
    ap.add_argument("--dur", type=float, default=4.0)
    ap.add_argument("--preset", default="lyric_slam",
                    help="comma list of kinetic_side,lyric_slam,negative_space,stacked_title,bw_line,subtitle_glow,kit,credit")
    ap.add_argument("--words", help="words.json (edit seconds; t relative to --in)")
    ap.add_argument("--layers", help="JSON file with a list of layer dicts (overrides --preset)")
    ap.add_argument("--mattes", help="matte cache dir (references/edl-schema.md); default work/mattes")
    ap.add_argument("--no-matte", action="store_true")
    ap.add_argument("--size", default="1920x1080")
    ap.add_argument("--fps", type=float, default=60)
    ap.add_argument("--grade", choices=["bw"], default=None)
    ap.add_argument("--audio")
    ap.add_argument("--audio-in", type=float, default=0.0)
    ap.add_argument("--sheet", action="store_true", help="also write a 12-frame contact sheet")
    ap.add_argument("-o", "--out", required=True, help="mp4 path, or a directory for several presets")
    a = ap.parse_args()
    W, H = [int(v) for v in a.size.lower().split("x")]
    words = json.load(open(a.words)) if a.words else None
    jobs = []
    if a.layers:
        jobs.append(("layers", json.load(open(a.layers))))
    else:
        for p in [s.strip() for s in a.preset.split(",") if s.strip()]:
            L = demo_layers(p, a.dur)
            if words is not None and p in PRESETS:
                L = [dict(type="kinetic", preset=p, t0=0, t1=a.dur, z="over")]
            jobs.append((p, L))
    multi = len(jobs) > 1 or a.out.endswith(os.sep) or os.path.isdir(a.out)
    for name, L in jobs:
        out = os.path.join(a.out, f"{name}.mp4") if multi else a.out
        import time
        t = time.time()
        render_quick(a.clip, a.t_in, a.dur, L, out, W, H, a.fps, words, a.mattes, not a.no_matte,
                     a.grade if name != "kit" else None, a.audio, a.audio_in, a.sheet)
        json.dump(L, open(os.path.splitext(out)[0] + "-layers.json", "w"), indent=1)
        print(f"{out}  {time.time() - t:.1f}s")


if __name__ == "__main__":
    main()
