# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "opencv-python-headless", "pillow"]
# ///
"""Render an anime edit from an edit decision list (EDL JSON).

uv run --with numpy --with opencv-python-headless --with pillow render_edl.py edit.json [--preview] [--work DIR]
    [--frames A-B]   only output frames A..B (inclusive) to OUT_fA-B.mp4, picture only (fast test)
    [--still T]      one PNG at edit time T (s) to OUT_still_T.png (testframes, look checks)
    [--out PATH]     override the output path

Picture: shots laid end to end (cuts), per-shot speed or speed ramp, crop focus,
slow push, colour grade; built-in timeline effects flash, invert, shake, zoom punch,
chroma split, glow, blur, mono, plus every named effect in fxlib.py (references/effects.md);
audio-driven camera curves from motion.py ("camera": "work/motion.json") with shutter
motion blur; word-by-word text cards; vignette.
v4 (any v4 key, or "version": 4; references/edl-schema.md "v4 keys"): plug-ins auto-discovered from
scripts/fx_*.py (EFFECTS and LAYERS), "layers" with z behind|front|over and the subject re-paste from the
matte cache ("mattes"), "grade_preset" (grades.py), "finish" (preset, .cube LUT, sharpen, bloom, grain,
vignette), "crop_keys", "words", "accents", "eyes", integer frame math, and the default eased push/settle
camera (references/camera-v4.md). A v3 EDL with none of these keys renders byte-identically to v3.
Sound: music bed from a start time, ducked under every hit, optional drop-outs;
layered SFX hits trimmed to their first loud moment and set N dB over the bed;
two-pass loudnorm to the target LUFS / -1 dBTP.
Writes OUT.mp4, OUT.manifest.json (every cut / fx / text change / hit time, for
check.py) and stems in --work (music.wav, sfx.wav). Schema: references/edl-schema.md
"""
import argparse, json, math, os, subprocess, sys, time
import numpy as np, cv2
import zlib


def _salt_int(salt):
    """rng salt: ints as given, strings (plug-ins pass their own name) hashed stably."""
    try:
        return int(salt)
    except (TypeError, ValueError):
        return zlib.crc32(str(salt).encode())
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PIL import Image, ImageDraw, ImageFont, ImageFilter

SR = 48000
FONTS = {
    "anton": "~/Library/Fonts/Anton-Regular.ttf",
    "coolvetica-heavy": "~/Library/Fonts/Coolvetica Hv Comp.otf",
    "impact": "/System/Library/Fonts/Supplemental/Impact.ttf",
    "poppins": "~/Library/Fonts/Poppins-Black.ttf",
    "montserrat": "~/Library/Fonts/Montserrat-Black.ttf",
}
# (r, g, b gain, contrast, saturation, lift)
GRADES = {
    "none": (1, 1, 1, 1, 1, 0),
    "punch": (1.0, 1.0, 1.0, 1.12, 1.15, -0.02),
    "sukuna": (1.12, 0.90, 0.84, 1.18, 1.18, -0.03),   # red / orange
    "gojo": (0.88, 1.0, 1.16, 1.15, 1.15, -0.03),      # blue
    "purple": (1.06, 0.86, 1.18, 1.18, 1.2, -0.03),    # hollow purple
    "mono": (1, 1, 1, 1.35, 0.0, -0.04),               # black and white impact
}


def probe(path):
    j = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                   "stream=width,height,r_frame_rate:format=duration", "-of", "json", path],
                                  capture_output=True, text=True, check=True).stdout)
    s = j["streams"][0]
    n, d = map(int, s["r_frame_rate"].split("/"))
    return s["width"], s["height"], n / d, float(j["format"]["duration"])


def speed_at(shot, u):
    r = shot.get("ramp")
    if not r:
        return float(shot.get("speed", 1.0))
    xs = [k[0] for k in r]
    ys = [k[1] for k in r]
    return float(np.interp(u, xs, ys))


def shot_source_times(shot, nframes, fps):
    """source time (s, relative to shot in) for each output frame, integrating speed."""
    ts, acc = [], 0.0
    for k in range(nframes):
        ts.append(acc)
        u = (k + 0.5) / max(1, nframes)
        acc += speed_at(shot, u) / fps
    return np.array(ts)


_BARS = {}


def bars(path):
    """black letterbox / pillarbox bars over the whole clip (cropdetect keeps the union of
    picture areas, so a dark scene never over-crops). Returns (w, h, x, y) of the picture."""
    if path not in _BARS:
        r = subprocess.run(["ffmpeg", "-hide_banner", "-i", path, "-vf", "cropdetect=limit=0.07:round=2:reset=0",
                            "-f", "null", "-"], capture_output=True, text=True).stderr
        import re
        m = re.findall(r"crop=(\d+):(\d+):(\d+):(\d+)", r)
        _BARS[path] = tuple(map(int, m[-1])) if m else None
    return _BARS[path]


def decode_shot(shot, W, H, t0, t1, want_geo=False, snap=False):
    """decode the shot's source window cropped and scaled to W x H (RGB frames).
    want_geo: also return the crop geometry (for matte warps and src_to_out). snap: v4 integer seek, the
    first decoded frame is exactly source frame floor(t0*sfps + 1e-6) (returned as geo["in_f"])."""
    sw, sh, sfps, sdur = probe(shot["clip"])
    in_f = None
    if snap:
        in_f = int(math.floor(t0 * sfps + 1e-6))
        t1 = t1 - t0 + in_f / sfps
        t0 = max(0.0, (in_f - 0.5) / sfps) if in_f > 0 else 0.0
    ox = oy = 0
    if shot.get("autocrop", True):
        b = bars(shot["clip"])
        if b and (b[0] < sw - 8 or b[1] < sh - 8) and b[0] > sw * 0.5 and b[1] > sh * 0.5:
            sw, sh, ox, oy = b
            print(f"  autocrop {os.path.basename(shot['clip'])}: picture {sw}x{sh}+{ox}+{oy}")
    ar = W / H
    sc = float(shot.get("scale", 1.0))
    if sw / sh > ar:
        ch = sh / sc; cw = ch * ar
    else:
        cw = sw / sc; ch = cw / ar
    fx = float(shot.get("focus", 0.5)); fy = float(shot.get("focus_y", 0.5))
    x = ox + (sw - cw) * fx; y = oy + (sh - ch) * fy
    cw, ch = int(cw) // 2 * 2, int(ch) // 2 * 2
    xexpr, yexpr = f"{int(x)}", f"{int(y)}"
    if shot.get("subject") and shot.get("place"):
        # reframe: the subject point (source fractions) lands on the chosen frame point (thirds or phi);
        # "place_to" pans the frame so it ends on a second point (a motivated move, not a drift)
        def crop_xy(subj, pl):
            cx = ox + subj[0] * sw - pl[0] * cw; cy = oy + subj[1] * sh - pl[1] * ch
            return min(max(cx, ox), ox + sw - cw), min(max(cy, oy), oy + sh - ch)
        sx0, sy0 = crop_xy(shot["subject"], shot["place"])
        got = ((ox + shot["subject"][0] * sw - sx0) / cw, (oy + shot["subject"][1] * sh - sy0) / ch)
        if abs(got[0] - shot["place"][0]) > 0.04 or abs(got[1] - shot["place"][1]) > 0.04:
            print(f"  place {os.path.basename(shot['clip'])}: subject lands at {got[0]:.2f},{got[1]:.2f} "
                  f"(asked {shot['place'][0]:.2f},{shot['place'][1]:.2f}; frame edge)")
        xexpr, yexpr = f"{int(sx0)}", f"{int(sy0)}"
        if shot.get("place_to") or shot.get("subject_to"):
            sx1, sy1 = crop_xy(shot.get("subject_to", shot["subject"]), shot.get("place_to", shot["place"]))
            D = max(0.05, t1 - t0)
            e = f"(1-cos(PI*min(1,t/{D:.4f})))/2"  # eased
            xexpr = f"{sx0:.1f}+({sx1 - sx0:.1f})*{e}"
            yexpr = f"{sy0:.1f}+({sy1 - sy0:.1f})*{e}"
    geo = {"sw": sw, "sh": sh, "ox": ox, "oy": oy, "cw": cw, "ch": ch, "X": int(x), "Y": int(y), "move": None,
           "hflip": bool(shot.get("hflip")), "fit": False, "sfps": sfps, "in_f": in_f}
    if shot.get("subject") and shot.get("place"):
        geo["X"], geo["Y"] = int(sx0), int(sy0)
        if shot.get("place_to") or shot.get("subject_to"):
            geo["move"] = (sx0, sy0, sx1, sy1, D)
    vf = f"crop={cw}:{ch}:'{xexpr}':'{yexpr}',scale={W}:{H}:flags=lanczos"
    if shot.get("hflip"):
        vf += ",hflip"
    fit = shot.get("fit") and abs(sw / sh - ar) > 0.05
    if fit:  # whole frame (or a window of it) centred over a blurred, darkened fill of itself (wide shots in 9:16)
        # "fit_w" keeps that share of the source width (a 4:5..1:1 window keeps a medium a medium; the full
        # 9:16 crop of a 16:9 frame is about 3x closer and turns mediums into close-ups). The window is
        # placed so "subject" lands on "place" x inside it, else on "focus".
        fw_src = int(sw * min(1.0, float(shot.get("fit_w", 1.0)))) // 2 * 2
        if shot.get("subject") and shot.get("place"):
            wx = ox + shot["subject"][0] * sw - shot["place"][0] * fw_src
        else:
            wx = ox + (sw - fw_src) * fx
        wx = int(min(max(wx, ox), ox + sw - fw_src))
        fh = int(round(W * sh / fw_src / 2) * 2)
        vf = f"crop={fw_src}:{sh}:{wx}:{oy},scale={W}:{fh}:flags=lanczos" + (",hflip" if shot.get("hflip") else "")
    geo["fit"] = bool(fit)
    t0 = max(0.0, t0); t1 = min(sdur, t1)
    ss = f"{t0:.5f}" if snap else f"{t0:.4f}"
    raw = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-ss", ss, "-i", shot["clip"], "-t", f"{max(0.05, t1 - t0):.4f}",
                          "-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    if not fit:
        fr = np.frombuffer(raw, np.uint8).reshape(-1, H, W, 3)
        return (fr, sfps, sdur, geo) if want_geo else (fr, sfps, sdur)
    small = np.frombuffer(raw, np.uint8).reshape(-1, fh, W, 3)
    out = np.empty((len(small), H, W, 3), np.uint8)
    y0 = int((H - fh) * float(shot.get("fit_y", 0.5)))
    cw = int(H * W / fh)
    for i, f in enumerate(small):
        if shot.get("fit_fill") == "black":  # cinema band: the whole wide over black, like a film in a phone
            out[i] = 0
            out[i, y0:y0 + fh] = f
            continue
        bg = cv2.resize(f, (W // 8, max(2, int(fh * W / cw) // 8)))
        bg = cv2.GaussianBlur(cv2.resize(bg, (W // 8, H // 8)), (0, 0), 3)
        out[i] = (cv2.resize(bg, (W, H)).astype(np.float32) * 0.45).astype(np.uint8)
        out[i, y0:y0 + fh] = f
    return (out, sfps, sdur, geo) if want_geo else (out, sfps, sdur)


def grade(img, name):
    if not name or name == "none":
        return img
    g = GRADES[name] if isinstance(name, str) else name
    f = img.astype(np.float32) / 255.0
    f *= np.array(g[:3], np.float32)
    f = (f - 0.5) * g[3] + 0.5 + g[5]
    if g[4] != 1:
        gray = f.mean(axis=2, keepdims=True)
        f = gray + (f - gray) * g[4]
    return (np.clip(f, 0, 1) * 255).astype(np.uint8)


def env(T, t, dur, power=2.0):
    if T < t or T >= t + dur:
        return 0.0
    return (1 - (T - t) / dur) ** power


class Sprite:
    def __init__(self, word, font, size, color, stroke, glow):
        f = ImageFont.truetype(os.path.expanduser(font), size)
        bb = f.getbbox(word, stroke_width=stroke)
        pad = glow * 2 + stroke + 8
        w, h = bb[2] - bb[0] + pad * 2, bb[3] - bb[1] + pad * 2
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        if glow:
            gl = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            ImageDraw.Draw(gl).text((pad - bb[0], pad - bb[1]), word, font=f, fill=tuple(color) + (255,),
                                    stroke_width=stroke + 4, stroke_fill=tuple(color) + (255,))
            gl = gl.filter(ImageFilter.GaussianBlur(glow))
            im = Image.alpha_composite(im, gl)
        d = ImageDraw.Draw(im)
        d.text((pad - bb[0], pad - bb[1]), word, font=f, fill=(255, 255, 255, 255) if color != [255, 255, 255] else (255, 255, 255, 255),
               stroke_width=stroke, stroke_fill=(0, 0, 0, 255))
        # tint the letter faces with a vertical gradient white -> colour (metal / neon read)
        a = np.array(im).astype(np.float32)
        face = (a[..., :3].min(axis=2) > 200) & (a[..., 3] > 200)
        grad = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
        col = np.array(color, np.float32)[None, None, :]
        tinted = 255 * (1 - grad * 0.85) + col * grad * 0.85
        a[..., :3] = np.where(face[..., None], tinted, a[..., :3])
        self.rgba = np.clip(a, 0, 255).astype(np.uint8)
        self.w, self.h = w, h
        self.pad = pad


def paste(frame, rgba, cx, cy, scale=1.0, alpha=1.0):
    if scale != 1.0:
        rgba = cv2.resize(rgba, None, fx=scale, fy=scale, interpolation=cv2.INTER_LINEAR)
    h, w = rgba.shape[:2]
    x0, y0 = int(cx - w / 2), int(cy - h / 2)
    H, W = frame.shape[:2]
    xa, ya, xb, yb = max(0, x0), max(0, y0), min(W, x0 + w), min(H, y0 + h)
    if xa >= xb or ya >= yb:
        return
    s = rgba[ya - y0:yb - y0, xa - x0:xb - x0]
    al = (s[..., 3:4].astype(np.float32) / 255.0) * alpha
    reg = frame[ya:yb, xa:xb].astype(np.float32)
    frame[ya:yb, xa:xb] = (reg * (1 - al) + s[..., :3] * al).astype(np.uint8)


class TextCard:
    """Timed words, either revealed on a line or replaced at one fixed point."""
    def __init__(self, item, W, H, k):
        self.t, self.t1 = item["t"], item["t1"]
        self.dim = item.get("dim", 0.0)
        self.opacity = float(item.get("opacity", 1.0))
        self.single_word = item.get("mode") == "single"
        size = int(item.get("size", 150) * k)
        font = FONTS.get(item.get("font", "anton"), item.get("font", FONTS["anton"]))
        color = item.get("color", [255, 255, 255])
        words = item["words"]
        self.words = [(Sprite(wd[0].upper() if item.get("caps", True) else wd[0], font, size,
                              wd[2] if len(wd) > 2 else color,
                              max(2, int(item.get("stroke", 10) * k)), int(item.get("glow", 18) * k)), wd[1])
                      for wd in words]
        self.changes = sorted(set([self.t] + [wd[1] for wd in words]))
        if self.single_word:
            self.center = (item.get("x", 0.5) * W, item.get("y", 0.5) * H)
            self.words.sort(key=lambda word: word[1])
            return
        # layout: wrap into lines within 88% width, centred at y
        maxw = W * 0.88
        lines, cur, cw = [], [], 0
        for i, (sp, _) in enumerate(self.words):
            ww = sp.w - sp.pad * 2 + size * 0.25
            if cur and cw + ww > maxw:
                lines.append(cur); cur, cw = [], 0
            cur.append(i); cw += ww
        if cur:
            lines.append(cur)
        lh = size * 1.05
        y0 = item.get("y", 0.45) * H - lh * (len(lines) - 1) / 2
        self.pos = {}
        for li, ln in enumerate(lines):
            widths = [self.words[i][0].w - self.words[i][0].pad * 2 + size * 0.25 for i in ln]
            x = item.get("x", 0.5) * W - sum(widths) / 2  # "x": put the card in the negative space, opposite the subject
            for i, ww in zip(ln, widths):
                self.pos[i] = (x + ww / 2, y0 + li * lh)
                x += ww

    def draw(self, frame, T):
        if not (self.t <= T < self.t1):
            return
        if self.dim:
            frame[:] = (frame.astype(np.float32) * (1 - self.dim)).astype(np.uint8)
        if self.single_word:
            for sprite, start in reversed(self.words):
                if start <= T:
                    paste(frame, sprite.rgba, *self.center, alpha=self.opacity)
                    break
            return
        fade = self.opacity * min(1.0, (self.t1 - T) / 0.08)
        for i, (sp, wt) in enumerate(self.words):
            if T < wt:
                continue
            age = T - wt
            sc = 1.0 + 0.45 * max(0.0, 1 - age / 0.12) ** 2   # pop in
            paste(frame, sp.rgba, *self.pos[i], scale=sc, alpha=fade)


BUILTIN = {"zoom", "shake", "blur", "chroma", "glow", "flash", "invert", "mono"}
ALIASES = {"flash_white": [255, 255, 255], "flash_red": [255, 40, 40], "flash_black": [0, 0, 0]}


def _hash01(i, salt):
    """deterministic noise in -1..1 for an integer frame index (shake that motion blur can sample)."""
    x = math.sin(i * 12.9898 + salt * 78.233) * 43758.5453
    return 2 * (x - math.floor(x)) - 1


def load_camera(edl, nframes):
    cam = edl.get("camera")
    if not cam:
        return None
    if isinstance(cam, str):
        cam = json.load(open(cam if os.path.isabs(cam) else os.path.join(os.path.dirname(os.path.abspath(edl["_path"])), cam)))
    c = cam.get("camera", cam)
    out = {k: np.asarray(c[k], np.float64) for k in ("z", "x", "y", "r") if k in c}
    g = float(edl.get("camera_gain", 1.0))
    if g != 1.0:
        out["z"] = 1 + (out["z"] - 1) * g
        for k in ("x", "y", "r"):
            out[k] = out[k] * g
    return out


def cam_at(cam, gfq):
    """camera curves at a fractional global frame index (linear between frames)."""
    if cam is None:
        return 1.0, 0.0, 0.0, 0.0
    n = len(cam["z"])
    i = int(math.floor(gfq)); a = gfq - i
    i0, i1 = min(max(i, 0), n - 1), min(max(i + 1, 0), n - 1)
    v = [cam[k][i0] * (1 - a) + cam[k][i1] * a if k in cam else (1.0 if k == "z" else 0.0) for k in ("z", "x", "y", "r")]
    return tuple(float(t) for t in v)


V4_KEYS = {"layers", "mattes", "eyes", "words", "accents", "grade_preset", "finish", "frames", "auto_camera", "version",
           "matte_edge"}
V4_SHOT_KEYS = {"grade_preset", "crop_keys", "push_dir", "t"}


def is_v4(edl, plugin_fx=()):
    """a v3 EDL (no v4 key anywhere) renders exactly as v3 did; any v4 key switches on the v4 pipeline."""
    if edl.get("version", 3) >= 4 or V4_KEYS & set(edl):
        return True
    if any(V4_SHOT_KEYS & set(s) for s in edl.get("shots", [])):
        return True
    return any(e.get("type") in plugin_fx or e.get("type") == "grade_preset" for e in edl.get("fx", []))


def _rel(edl, p):
    return p if os.path.isabs(p) else os.path.join(os.path.dirname(os.path.abspath(edl["_path"])), p)


def shot_bounds(edl, fps, v4):
    """[(f_start, f_end)] per shot. v3: round() of a running float sum (kept for identical output).
    v4: integer frames, frame_of() of each cut time once (shot "t" when given, else the running fsum)."""
    out, start = [], 0.0
    if not v4 or edl.get("frames") == "float":
        for shot in edl["shots"]:
            out.append((int(round(start * fps)), int(round((start + shot["dur"]) * fps))))
            start += shot["dur"]
        return out
    import layers as LY
    ts = []
    acc = []
    for i, shot in enumerate(edl["shots"]):
        ts.append(float(shot["t"]) if "t" in shot else math.fsum(acc))
        acc = [ts[-1], float(shot["dur"])]
    ends = ts[1:] + [ts[-1] + float(edl["shots"][-1]["dur"])]
    for a, b in zip(ts, ends):
        fa, fb = LY.frame_of(a, fps), LY.frame_of(b, fps)
        out.append((fa, max(fa + 1, fb)))
    for i in range(1, len(out)):  # no gaps or overlaps: a shot ends where the next starts
        out[i - 1] = (out[i - 1][0], out[i][0])
    return out


class MatteCache:
    """reads <mattes>/<clip-stem>/<src_frame:06d>.png (+ index.json); nearest cached frame within 2."""
    def __init__(self, root):
        self.root, self.idx, self.mem = root, {}, {}

    def get(self, clip, src_frame):
        if not self.root:
            return None
        stem = os.path.splitext(os.path.basename(clip))[0]
        if stem not in self.idx:
            p = os.path.join(self.root, stem, "index.json")
            if os.path.exists(p):
                self.idx[stem] = json.load(open(p))
            else:   # no index yet (cache still being written): list the PNGs
                import glob as _g
                fr = [int(os.path.basename(q)[:-4]) for q in _g.glob(os.path.join(self.root, stem, "[0-9]*.png"))]
                self.idx[stem] = {"frames": fr} if fr else None
            if self.idx[stem]:
                self.idx[stem]["_set"] = np.array(sorted(self.idx[stem]["frames"]))
        ix = self.idx[stem]
        if not ix or not len(ix["_set"]):
            return None
        fs = ix["_set"]
        j = int(np.argmin(np.abs(fs - src_frame)))
        if abs(int(fs[j]) - src_frame) > 2:
            return None
        key = (stem, int(fs[j]))
        if key not in self.mem:
            if len(self.mem) > 48:
                self.mem.pop(next(iter(self.mem)))
            m = cv2.imread(os.path.join(self.root, stem, f"{int(fs[j]):06d}.png"), cv2.IMREAD_GRAYSCALE)
            self.mem[key] = None if m is None else m.astype(np.float32) * (1.0 / 255)
        return self.mem[key]


def auto_cam_params(edl):
    a = edl.get("auto_camera", True)
    if a is False:
        return None
    a = a if isinstance(a, dict) else {}
    return {"rate": float(a.get("rate", 0.03)), "settle": float(a.get("settle", 0.06)),
            "settle_dur": float(a.get("settle_dur", 0.5)), "min_hold": float(a.get("min_hold", 0.6)),
            "ease": a.get("ease", "in_out_cubic"), "max": float(a.get("max", 0.10))}


def build_frames(edl, W, H, fps, k, pipe, sel=None, still=None):
    """render every output frame. sel=(a, b): only frames a..b (inclusive) are written (shots outside are not
    decoded). still: a path; the single selected frame is saved there as PNG instead of piped."""
    import fxlib, layers as LY, grades as GR
    reserved = {n: "render_edl.py (built-in)" for n in BUILTIN | set(ALIASES) | {"grade_preset"}}
    reserved.update({n: "fxlib.py" for n in fxlib.EFFECTS})
    reserved.update({n: "layers.py (built-in layer)" for n in LY.BUILTIN_LAYERS})
    p_fx, p_layers, _origin = LY.discover(os.path.dirname(os.path.abspath(__file__)), reserved)
    all_layers = dict(LY.BUILTIN_LAYERS, **p_layers)
    v4 = is_v4(edl, p_fx)
    shots = edl["shots"]
    fx = []
    for e in edl.get("fx", []):
        if e["type"] in ALIASES:
            e = dict(e, type="flash", color=e.get("color", ALIASES[e["type"]]))
        if e["type"] not in BUILTIN and e["type"] not in fxlib.EFFECTS and e["type"] not in p_fx and e["type"] != "grade_preset":
            raise SystemExit(f"unknown fx type {e['type']} (see references/effects.md and scripts/fx_*.py)")
        fx.append(e)
    lib = [(e, fxlib.EFFECTS[e["type"]]) for e in fx if e["type"] in fxlib.EFFECTS]
    st_grade = [(e, v[1]) for e, v in lib if v[0] == "grade"]
    st_pixel = [(e, v[1]) for e, v in lib if v[0] == "pixel"]
    st_over = [(e, v[1]) for e, v in lib if v[0] == "over"]
    st_geom = [(e, v[2]) for e, v in lib if v[2] is not None]
    pl_plate = [(e, p_fx[e["type"]]) for e in fx if e["type"] in p_fx and e.get("stage") == "plate"]
    pl_main = [(e, p_fx[e["type"]]) for e in fx if e["type"] in p_fx and e.get("stage") != "plate"]
    gp_timed = [e for e in fx if e["type"] == "grade_preset"]
    lay = []
    for e in edl.get("layers", []):
        if e["type"] not in all_layers:
            raise SystemExit(f"unknown layer type {e['type']} (built-in: {', '.join(LY.BUILTIN_LAYERS)}; plug-ins: "
                             f"{', '.join(p_layers) or 'none'})")
        lay.append((e, all_layers[e["type"]]))
    lay_z = {z: [(e, f) for e, f in lay if e.get("z", "front") == z] for z in ("behind", "front", "over")}
    cards = [TextCard(t, W, H, k) for t in edl.get("text", [])]
    glob = edl.get("global", {})
    vign = float(glob.get("vignette", 0.0))
    if vign:
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        r = np.sqrt(((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2) / math.sqrt(2)
        vmask = (1 - vign * np.clip(r - 0.35, 0, 1) / 0.65)[..., None].astype(np.float32)
    bounds = shot_bounds(edl, fps, v4)
    L = sum(s["dur"] for s in shots)
    cam = load_camera(edl, int(round(L * fps)))
    mb = edl.get("motion_blur", cam is not None)          # shutter motion blur from camera + fx speed
    shutter = float(edl.get("shutter", 0.5))              # fraction of a frame the shutter is open
    max_samples = int(edl.get("mb_samples", 6 if k == 1 else 4))
    cover_cap = float(edl.get("cover_cap", 1.18))
    ctx = {"W": W, "H": H, "k": k, "fps": fps, "prev": None, "cache": {}, "seed": 7}
    shake_fx = [(j, e) for j, e in enumerate(fx) if e["type"] == "shake"]
    # ---- v4 state ----
    acam = auto_cam_params(edl) if (v4 and cam is None) else None
    mattes = MatteCache(_rel(edl, edl["mattes"]) if v4 and edl.get("mattes") else None)
    medge = edl.get("matte_edge", {})
    m_choke, m_feather = float(medge.get("choke", 1.0)) * k, float(medge.get("feather", 1.0)) * k
    gp_global = edl.get("grade_preset") if v4 else None
    gp_stage = edl.get("grade_stage", "plate")
    finish = edl.get("finish") if v4 else None
    if v4:
        ctx["frame_of"] = lambda t: LY.frame_of(t, fps)
        ctx["words"] = json.load(open(_rel(edl, edl["words"]))) if edl.get("words") else []
        acc = json.load(open(_rel(edl, edl["accents"]))) if edl.get("accents") else {}
        ctx["accents"] = acc.get("accents", acc) if isinstance(acc, dict) else acc
        ctx["accents_file"] = acc
        ctx["eyes_dir"] = _rel(edl, edl["eyes"]) if edl.get("eyes") else None
        ctx["mattes_dir"] = mattes.root
    acam_state = {"dir": 0, "amt": 0.0, "on": False}

    def auto_z(T, kf, n):
        """default v4 camera: eased push in/out on holds, opening settle."""
        if acam is None:
            return 0.0
        z = 0.0
        if acam_state["on"]:
            u = LY.ease(acam["ease"], max(0.0, kf) / max(1, n - 1))
            z += acam_state["amt"] * (u if acam_state["dir"] > 0 else 1 - u)
        if acam["settle"] and T < acam["settle_dur"]:
            z += acam["settle"] * (1 - LY.ease("out_cubic", max(0.0, T) / acam["settle_dur"]))
        return z

    def xform(T, kf, n, push, gfq):
        """total zoom, offset (px), roll (deg) at edit time T (fractional frames allowed)."""
        z = 1.0 + push * (max(0.0, kf) / max(1, n - 1)) ** 0.8
        if acam is not None:
            z += auto_z(T, kf, n)
        dx = dy = rot = 0.0
        for e in fx:
            if e["type"] == "zoom":
                z += e.get("amount", 0.15) * env(T, e["t"], e.get("dur", 0.3), 2.5)
        for j, e in shake_fx:
            a = e.get("px", 30) * k * env(T, e["t"], e.get("dur", 0.35), 1.5)
            if a:
                f = T * fps; i = int(math.floor(f)); u = f - i
                nz = lambda s: _hash01(i, s + j * 3) * (1 - u) + _hash01(i + 1, s + j * 3) * u
                dx += a * nz(1); dy += a * nz(2); rot += a * 0.03 * nz(3)
                z += 2 * a / W
        for e, g in st_geom:
            gz, gx, gy, gr = g(T, e, ctx)
            z += gz; dx += gx * W; dy += gy * H; rot += gr
        cz, cx, cy, cr = cam_at(cam, gfq)
        z += cz - 1; dx += cx * W; dy += cy * H; rot += cr
        if cam is not None:   # cover: never show the frame edge for camera float, shake and small rolls
            th = math.radians(abs(cr))
            need = (math.cos(th) + (max(W, H) / min(W, H)) * math.sin(th)) + 2 * max(abs(cx), abs(cy))
            z = max(z, min(need, cover_cap))
        return z, dx, dy, rot

    crop_state = {"keys": None}

    def crop_M(kf):
        """crop_keys (refmatch): [[shot_frame, cx, cy, scale], ...] in shot-frame fractions -> 2x3 affine."""
        ck = crop_state["keys"]
        if not ck:
            return None
        xs = [c[0] for c in ck]
        cx = float(np.interp(kf, xs, [c[1] for c in ck])); cy = float(np.interp(kf, xs, [c[2] for c in ck]))
        s = float(np.interp(kf, xs, [c[3] for c in ck]))
        return np.array([[s, 0, W / 2 - s * cx * W], [0, s, H / 2 - s * cy * H]], np.float64)

    def mat(pc, tr, kf=None):
        z, dx, dy, rot = tr
        M = cv2.getRotationMatrix2D((W * pc[0], H * pc[1]), rot, z)
        M[0, 2] += dx; M[1, 2] += dy
        C = crop_M(kf) if kf is not None else None
        if C is not None:
            M = np.vstack([M, [0, 0, 1]]) @ np.vstack([C, [0, 0, 1]])
            M = M[:2]
        return M

    def warp(img, pc, tr, kf=None):
        z, dx, dy, rot = tr
        if z == 1.0 and not dx and not dy and not rot and (kf is None or crop_state["keys"] is None):
            return img
        M = mat(pc, tr, kf)
        return cv2.warpAffine(img, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)

    def apply_finish(bgr, fin):
        if not fin:
            return bgr
        if isinstance(fin, str):
            fin = {"lut": fin} if fin.endswith(".cube") else {"preset": fin}
        if fin.get("preset"):
            bgr = GR.apply(bgr, fin["preset"], float(fin.get("amount", 1.0)), k)
        if fin.get("lut"):
            bgr = apply_cube(bgr, _rel(edl, fin["lut"]), float(fin.get("lut_amount", 1.0)), ctx["cache"])
        f = None
        if fin.get("sharpen"):
            f = bgr.astype(np.float32)
            bl = cv2.GaussianBlur(f, (0, 0), 1.2 * k + 0.3)
            f = f + (f - bl) * float(fin["sharpen"])
        if fin.get("bloom"):
            f = bgr.astype(np.float32) if f is None else f
            br = np.clip(f - 170, 0, 255)
            f = 255 - (255 - f) * (1 - np.clip(LY.deep_glow(br / 255, k, gains=(0.5, 0.4, 0.3, 0.2)) * float(fin["bloom"]), 0, 1))
        if fin.get("grain"):
            f = bgr.astype(np.float32) if f is None else f
            g = ctx["rng"](99).standard_normal((H // 2, W // 2)).astype(np.float32)
            g = cv2.resize(g, (W, H), interpolation=cv2.INTER_LINEAR)
            f = f + g[..., None] * 255 * float(fin["grain"])
        if fin.get("vignette"):
            f = bgr.astype(np.float32) if f is None else f
            vm = ctx["cache"].get("_fin_vig")
            if vm is None:
                yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
                rr = np.sqrt(((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2) / math.sqrt(2)
                vm = ctx["cache"]["_fin_vig"] = (1 - float(fin["vignette"]) * np.clip(rr - 0.3, 0, 1) / 0.7)[..., None]
            f = f * vm
        return bgr if f is None else np.clip(f, 0, 255).astype(np.uint8)

    def run_layers(bgr, items, T, gf):
        for e, fn in items:
            t0 = e.get("t0", e.get("t", 0.0)); t1 = e.get("t1", t0 + e.get("dur", 0.5))
            if not (LY.frame_of(t0, fps) <= gf < max(LY.frame_of(t1, fps), LY.frame_of(t0, fps) + 1)):
                continue
            rgba = fn(T, e, ctx)
            if rgba is None:
                continue
            if e.get("follow_camera", e.get("z", "front") != "over"):
                rgba = cv2.warpAffine(rgba, ctx["cam_M"], (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
            bgr = LY.blend(bgr, rgba, e.get("blend", "over"), float(e.get("opacity", 1.0)))
        return bgr

    def active(items, gf):
        for e, _ in items:
            t0 = e.get("t0", e.get("t", 0.0)); t1 = e.get("t1", t0 + e.get("dur", 0.5))
            if LY.frame_of(t0, fps) <= gf < max(LY.frame_of(t1, fps), LY.frame_of(t0, fps) + 1):
                return True
        return False


    def v4_plate(img, T, gf, kf, n, tr, pc, geo, fi_src, sfps):
        """v4 composite (BGR inside): plate fx -> grade preset -> plate copy -> behind layers -> subject
        re-paste -> front layers. Sets the per-frame ctx (gf, T, src_frame, src_to_out, matte, plate, rng)."""
        M = mat(pc, tr, kf)
        ctx["cam_M"] = M
        src_frame = (geo["in_f"] or 0) + fi_src
        ctx.update(gf=gf, T=T, src_frame=src_frame, src_t=src_frame / sfps,
                   rng=lambda salt=0, _g=gf: np.random.default_rng((ctx["seed"] * 1000003 + _g * 7919 + _salt_int(salt)) & 0xFFFFFFFF))
        if geo["fit"]:
            ctx["src_to_out"] = ctx["out_to_src"] = None
            ctx["matte"] = lambda: None
        else:
            X, Y = geo["X"], geo["Y"]
            if geo["move"]:
                sx0, sy0, sx1, sy1, D = geo["move"]
                ee = (1 - math.cos(math.pi * min(1.0, (fi_src / sfps) / D))) / 2
                X, Y = sx0 + (sx1 - sx0) * ee, sy0 + (sy1 - sy0) * ee
            cw, ch, sw, sh, ox, oy = geo["cw"], geo["ch"], geo["sw"], geo["sh"], geo["ox"], geo["oy"]
            M3 = np.vstack([M, [0, 0, 1]])
            sxs, sys_ = W / cw, H / ch
            P = np.array([[sxs, 0, (ox - X) * sxs], [0, sys_, (oy - Y) * sys_], [0, 0, 1]])  # src fraction*size -> out
            if geo["hflip"]:
                P = np.array([[-1, 0, W], [0, 1, 0], [0, 0, 1]]) @ P
            F = M3 @ P @ np.diag([sw, sh, 1.0])        # source fractions -> output pixels
            Fi = np.linalg.inv(F)
            ctx["src_to_out"] = lambda x, y, _F=F: tuple((_F @ [x, y, 1.0])[:2])
            ctx["out_to_src"] = lambda x, y, _F=Fi: tuple((_F @ [x, y, 1.0])[:2])
            memo = {}

            def matte():
                if "m" in memo:
                    return memo["m"]
                m = mattes.get(shot["clip"], src_frame)
                if m is None:
                    memo["m"] = None
                    return None
                mh, mw = m.shape
                # pixel-centre mapping: matte px -> source px -> output px
                a_x, a_y = sw / mw * sxs, sh / mh * sys_
                S = np.array([[a_x, 0, (0.5 * sw / mw + ox - X) * sxs - 0.5],
                              [0, a_y, (0.5 * sh / mh + oy - Y) * sys_ - 0.5], [0, 0, 1]])
                if geo["hflip"]:
                    S = np.array([[-1, 0, W - 1], [0, 1, 0], [0, 0, 1]]) @ S
                A = (M3 @ S)[:2]
                o = cv2.warpAffine(m, A, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
                if m_choke >= 0.5:
                    r = int(round(m_choke))
                    o = cv2.erode(o, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1)))
                if m_feather > 0.2:
                    o = cv2.GaussianBlur(o, (0, 0), m_feather)
                memo["m"] = o
                return o
            ctx["matte"] = matte
        bgr = np.ascontiguousarray(img[..., ::-1])
        for e, fn in pl_plate:
            bgr = fn(bgr, T, e, ctx)
        if shot_gp and gp_stage != "post":
            bgr = GR.apply(bgr, shot_gp, float(edl.get("grade_amount", 1.0)), k)
        for e in gp_timed:
            if e.get("stage") != "post" and LY.frame_of(e["t"], fps) <= gf < LY.frame_of(e.get("t1", e["t"] + e.get("dur", 0.5)), fps):
                bgr = GR.apply(bgr, e["name"], float(e.get("amount", 1.0)), k)
        plate = bgr.copy()
        plate.flags.writeable = False
        ctx["plate"] = plate
        if lay_z["behind"] and active(lay_z["behind"], gf):
            bgr = run_layers(bgr, lay_z["behind"], T, gf)
            a = ctx["matte"]()
            if a is not None:   # subject re-paste: the subject comes back over everything behind it
                a3 = a[..., None]
                bgr = (bgr.astype(np.float32) * (1 - a3) + plate.astype(np.float32) * a3 + 0.5).astype(np.uint8)
            elif not ctx["cache"].get("_warn_nomatte"):
                ctx["cache"]["_warn_nomatte"] = True
                print(f"  warn: behind-layer at {T:.2f}s but no matte for {os.path.basename(shot['clip'])} "
                      f"frame {src_frame} (set \"mattes\" and run fx_matte.py)")
        bgr = run_layers(bgr, lay_z["front"], T, gf)
        return np.ascontiguousarray(bgr[..., ::-1])

    cuts, gf = [], 0
    qual = 0
    written = 0
    shot_gp = None
    for si, shot in enumerate(shots):
        f_start, f_end = bounds[si]
        n = f_end - f_start
        cuts.append(round(f_start / fps, 4))
        gf = f_start
        if sel and (f_end - 1 < sel[0] or f_start > sel[1]):
            if acam and n / fps > acam["min_hold"]:
                qual += 1
            continue
        st = shot_source_times(shot, n, fps)
        if v4:
            frames, sfps, sdur, geo = decode_shot(shot, W, H, shot["in"], shot["in"] + st[-1] + 2 / 24, want_geo=True, snap=True)
        else:
            frames, sfps, sdur = decode_shot(shot, W, H, shot["in"], shot["in"] + st[-1] + 2 / 24)
        if len(frames) == 0:
            raise SystemExit(f"shot {si} decoded no frames: {shot}")
        if shot["in"] + st[-1] > sdur:
            print(f"  warn shot {si} {os.path.basename(shot['clip'])}: needs {shot['in'] + st[-1]:.2f}s of a {sdur:.2f}s clip, holds last frame")
        push = float(shot.get("push", 0.0))
        pc = shot.get("push_c") or shot.get("place") or [0.5, 0.5]
        if v4:
            crop_state["keys"] = shot.get("crop_keys")
            if acam:
                d = shot.get("push_dir", "auto")
                acam_state["on"] = n / fps > acam["min_hold"] and d != "none"
                if acam_state["on"]:
                    acam_state["dir"] = {"in": 1, "out": -1}.get(d, 1 if qual % 2 == 0 else -1)
                    acam_state["amt"] = min(acam["max"], float(shot.get("push_rate", acam["rate"])) * n / fps)
                    qual += 1
                if "push_c" not in shot and "place" not in shot:
                    pc = [0.5, 0.45]
            ctx.update(shot=shot, si=si, shot_t0=f_start / fps, src_path=shot["clip"])
            shot_gp = shot.get("grade_preset", gp_global)
            shot_grade = shot.get("grade", glob.get("grade", "none" if (shot_gp or finish) else "punch"))
        for kf in range(n):
            gf = f_start + kf
            if sel and not (sel[0] <= gf <= sel[1]):
                continue
            T = (f_start + kf) / fps
            sp = speed_at(shot, (kf + 0.5) / n)
            pos = st[kf] * sfps
            i0 = min(int(pos), len(frames) - 1)
            if sp < 0.75 and i0 + 1 < len(frames):
                a = pos - int(pos)
                img = cv2.addWeighted(frames[i0], 1 - a, frames[i0 + 1], a, 0)
                fi_src = i0
            else:
                fi_src = min(int(round(pos)), len(frames) - 1)
                img = frames[fi_src].copy()
            img = grade(img, shot_grade if v4 else shot.get("grade", glob.get("grade", "punch")))
            for e, fn in st_grade:
                img = fn(img, T, e, ctx)
            # geometry: push + zoom punches + shake + transitions + camera in one warp; motion blur samples
            # the warp across the open shutter when the frame moves fast
            tr = xform(T, kf, n, push, f_start + kf)
            ckf = kf if v4 else None
            if mb:
                dt = shutter / fps
                tp = xform(T - dt, kf - shutter, n, push, f_start + kf - shutter)
                R = max(W, H) / 2
                disp = abs(tr[0] - tp[0]) * R + math.hypot(tr[1] - tp[1], tr[2] - tp[2]) + abs(math.radians(tr[3] - tp[3])) * R
                ns = int(min(max_samples, max(1, math.ceil(disp / (6 * k)))))
            else:
                ns = 1
            if ns == 1:
                img = warp(img, pc, tr, ckf)
            else:
                acc = np.zeros((H, W, 3), np.float32)
                for s_i in range(ns):
                    u = s_i / (ns - 1)
                    acc += warp(img, pc, xform(T - dt * (1 - u), kf - shutter * (1 - u), n, push, f_start + kf - shutter * (1 - u)), ckf)
                img = (acc / ns).astype(np.uint8)
            if v4:
                img = v4_plate(img, T, gf, kf, n, tr, pc, geo, fi_src, sfps)
            blur = 0
            chroma = 0.0
            glow = float(glob.get("glow", 0.0))
            flash = None; inv = False; mono = False
            for e in fx:
                t, ty = e["t"], e["type"]
                if ty == "blur":
                    blur = max(blur, int(e.get("px", 40) * k * env(T, t, e.get("dur", 0.12), 1.0)))
                elif ty == "chroma":
                    chroma = max(chroma, e.get("px", 14) * k * env(T, t, e.get("dur", 0.25), 1.5))
                elif ty == "glow":
                    if t <= T < e.get("t1", t + e.get("dur", 0.5)):
                        glow = max(glow, e.get("amount", 0.6))
                elif ty == "flash":
                    nfr = e.get("frames", 3)
                    fi = int(round((T - t) * fps))
                    if 0 <= fi < nfr:
                        flash = (e.get("color", [255, 255, 255]), 1.0 - fi / nfr)
                elif ty == "invert":
                    if 0 <= int(round((T - t) * fps)) < e.get("frames", 3):
                        inv = True
                elif ty == "mono":
                    if t <= T < e.get("t1", t + e.get("dur", 0.2)):
                        mono = True
            if blur > 2:
                small = cv2.resize(img, (W // 2, H // 2))
                small = cv2.blur(small, (max(3, blur // 2), 1))
                img = cv2.resize(small, (W, H))
            if mono:
                img = grade(img, "mono")
            if glow:
                f = img.astype(np.float32)
                br = np.clip(f - 150, 0, 255)
                br = cv2.resize(cv2.GaussianBlur(cv2.resize(br, (W // 4, H // 4)), (0, 0), 6 * k + 2), (W, H))
                img = np.clip(f + br * glow * 1.6, 0, 255).astype(np.uint8)
            if chroma >= 1:
                c = int(chroma)
                out = img.copy()
                out[:, c:, 0] = img[:, :-c, 0]
                out[:, :-c, 2] = img[:, c:, 2]
                img = out
            for e, fn in st_pixel:
                img = fn(img, T, e, ctx)
            if v4:
                bgr = np.ascontiguousarray(img[..., ::-1])
                for e, fn in pl_main:
                    bgr = fn(bgr, T, e, ctx)
                if shot_gp and gp_stage == "post":
                    bgr = GR.apply(bgr, shot_gp, float(edl.get("grade_amount", 1.0)), k)
                for e in gp_timed:
                    if e.get("stage") == "post" and LY.frame_of(e["t"], fps) <= gf < LY.frame_of(e.get("t1", e["t"] + e.get("dur", 0.5)), fps):
                        bgr = GR.apply(bgr, e["name"], float(e.get("amount", 1.0)), k)
                bgr = run_layers(bgr, lay_z["over"], T, gf)
                bgr = apply_finish(bgr, shot.get("finish", finish))
                img = np.ascontiguousarray(bgr[..., ::-1])
            if inv:
                img = 255 - img
            if flash:
                col, a = flash
                img = (img.astype(np.float32) * (1 - a) + np.array(col, np.float32) * a).astype(np.uint8)
            if vign:
                img = (img.astype(np.float32) * vmask).astype(np.uint8)
            for e, fn in st_over:
                img = fn(img, T, e, ctx)
            for c in cards:
                c.draw(img, T)
            img = np.ascontiguousarray(img)
            ctx["prev"] = img
            written += 1
            if still:
                cv2.imwrite(still, img[..., ::-1])
            else:
                pipe.write(img.tobytes())
        del frames
        print(f"  shot {si + 1}/{len(shots)} {os.path.basename(shot['clip'])} {shot['dur']:.3f}s done", flush=True)
    return cuts, [c.changes for c in cards], written


def apply_cube(bgr, path, amount=1.0, cache=None):
    """apply a .cube 3D LUT (Resolve/AE format, RGB order) with trilinear lookup; amount mixes it in."""
    key = "_cube_" + path
    lut = cache.get(key) if cache is not None else None
    if lut is None:
        size, rows = None, []
        for ln in open(path):
            p = ln.strip().split()
            if not p or p[0].startswith("#"):
                continue
            if p[0] == "LUT_3D_SIZE":
                size = int(p[1])
            elif len(p) == 3:
                try:
                    rows.append([float(v) for v in p])
                except ValueError:
                    pass
        lut = np.array(rows, np.float32).reshape(size, size, size, 3)   # [b][g][r] -> rgb (R fastest)
        if cache is not None:
            cache[key] = lut
    n = lut.shape[0]
    f = bgr.astype(np.float32) * ((n - 1) / 255.0)
    b, g, r = f[..., 0], f[..., 1], f[..., 2]
    i = [np.clip(np.floor(c).astype(np.int32), 0, n - 2) for c in (b, g, r)]
    d = [c - ii for c, ii in zip((b, g, r), i)]
    out = np.zeros(bgr.shape, np.float32)
    for db in (0, 1):
        for dg in (0, 1):
            for dr in (0, 1):
                w = (d[0] if db else 1 - d[0]) * (d[1] if dg else 1 - d[1]) * (d[2] if dr else 1 - d[2])
                out += lut[i[0] + db, i[1] + dg, i[2] + dr] * w[..., None]
    out = out[..., ::-1] * 255
    if amount < 1:
        out = bgr.astype(np.float32) * (1 - amount) + out * amount
    return np.clip(out, 0, 255).astype(np.uint8)


def load_audio(path, start=0.0, dur=None):
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{start:.4f}", "-i", path]
    if dur:
        cmd += ["-t", f"{dur:.4f}"]
    cmd += ["-f", "f32le", "-ac", "2", "-ar", str(SR), "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2).copy()


def rms_db(x):
    return 20 * np.log10(np.sqrt(np.mean(x.astype(np.float64) ** 2)) + 1e-9)


def loudest_db(x, win=0.15):
    """RMS (dB) of the loudest 150 ms window: how loud a hit reads, whatever its attack."""
    m = x.astype(np.float64).mean(axis=1) if x.ndim > 1 else x.astype(np.float64)
    w = int(win * SR)
    if len(m) <= w:
        return rms_db(m)
    c = np.cumsum(np.r_[0, m ** 2])
    return 10 * np.log10(((c[w:] - c[:-w]) / w).max() + 1e-18)


def climb_s(x, win=0.01):
    """Riser test for a sound as played (after the onset trim). Returns the seconds it
    takes to reach 3 dB under its peak when it starts quiet (first 150 ms 12+ dB under
    the peak), else 0. 0.6 s or more is a riser: banned by video rule 28 (owner
    disliked risers 2026-12-02). Tested on all 350 library sounds: flags every
    riser/ file plus slow swells in other folders."""
    m = np.abs(x).max(axis=1) if x.ndim > 1 else np.abs(x)
    w = max(1, int(win * SR)); k = len(m) // w
    if k < 2:
        return 0.0
    e = 20 * np.log10(np.sqrt((m[:k * w].astype(np.float64) ** 2).reshape(k, w).mean(axis=1)) + 1e-9)
    p = e.max()
    if e[:15].max() - p > -12:
        return 0.0
    return int(np.argmax(e >= p - 3)) * win


def build_audio(edl, L, work):
    n = int(L * SR)
    m = edl.get("music")
    music = np.zeros((n, 2), np.float32)
    if m:
        a = load_audio(m["file"], m.get("start", 0.0), L)
        music[:len(a)] = a[:n] * 10 ** (m.get("gain_db", 0) / 20)
        fi, fo = int(m.get("fade_in", 0.0) * SR), int(m.get("fade_out", 0.5) * SR)
        if fi:
            music[:fi] *= np.linspace(0, 1, fi)[:, None]
        if fo:
            music[n - fo:] *= np.linspace(1, 0, fo)[:, None]
    mus_ref = rms_db(music[music.any(axis=1)]) if music.any() else -20.0
    gain_db = np.zeros(n, np.float32)
    # "sfx_ref": "local" (owner 2026-12-02: SFX sit UNDER the music) levels each hit against the music in the
    # same 150 ms window as the hit's loudest 150 ms (drop-outs applied), not against the song average.
    local = edl.get("sfx_ref", "song") == "local"
    if local:
        dg = np.ones(n, np.float32)
        for d0, d1 in (m.get("dropouts", []) if m else []):
            dg[int(d0 * SR):int(d1 * SR)] = 0.0
        mono_m = (music.astype(np.float64).mean(axis=1) * dg) ** 2
        cm = np.cumsum(np.r_[0, mono_m])
    duck = float(m.get("duck_db", 6)) if m else 0
    root = edl.get("sfx_root", "")
    sfx = np.zeros((n, 2), np.float32)
    used, placed, risers = {}, [], []
    for h in edl.get("hits", []):
        t = h["t"]
        layers = []
        for ly in h["layers"]:
            p = ly["file"] if os.path.isabs(ly["file"]) else os.path.join(root, ly["file"])
            x = load_audio(p)
            pk = np.abs(x).max() + 1e-9
            onset = int(np.argmax(np.abs(x).max(axis=1) > pk * 0.1))
            x = x[max(0, onset - int(0.004 * SR)):]
            if ly.get("max_len"):
                x = x[:int(ly["max_len"] * SR)]
                f = min(len(x), int(0.05 * SR)); x[-f:] *= np.linspace(1, 0, f)[:, None]
            cl = climb_s(x)
            if cl >= 0.6:
                risers.append({"t": t, "file": ly["file"], "climb_s": round(cl, 2)})
                print(f"  RISER {ly['file']} at {t:.2f}s climbs {cl:.2f}s (banned, swap it)", flush=True)
            x = x * 10 ** ((ly.get("db", 0) - loudest_db(x)) / 20)
            x = x * (10 ** (ly.get("pre_db", 0) / 20))
            lead = ly.get("offset", 0.0)
            layers.append((x, lead))
            used[ly["file"]] = used.get(ly["file"], 0) + 1
        L_h = max(int((lead + 0.0) * SR) + len(x) for x, lead in layers) + 1
        hit = np.zeros((L_h, 2), np.float32)
        for x, lead in layers:
            o = max(0, int(lead * SR)); hit[o:o + len(x)] += x[:L_h - o]
        over = h.get("over_db", edl.get("sfx_over_db", 8))
        i = int(t * SR)
        ref_db = mus_ref
        if local:
            w = int(0.15 * SR); hm = hit.astype(np.float64).mean(axis=1)
            ch = np.cumsum(np.r_[0, hm ** 2])
            k = int(np.argmax(ch[w:] - ch[:-w])) if len(hm) > w else 0
            a0, a1 = min(n, i + k), min(n, i + k + w)
            if a1 > a0:
                loc = 10 * np.log10((cm[a1] - cm[a0]) / (a1 - a0) + 1e-18)
                ref_db = loc if loc > mus_ref - 25 else mus_ref - 25
        hit *= 10 ** ((ref_db + over - loudest_db(hit)) / 20)
        if i < n:
            e = min(n, i + len(hit)); sfx[i:e] += hit[:e - i]
        placed.append({"t": t, "files": [ly["file"] for ly in h["layers"]], "over_db": over, "ref_db": round(ref_db, 1)})
        if duck and h.get("duck", True):
            d = h.get("duck_db", duck)
            a0, hold, rel = i - int(0.012 * SR), int(h.get("duck_hold", 0.12) * SR), int(0.35 * SR)
            seg = np.concatenate([np.linspace(0, -d, int(0.012 * SR)), np.full(hold, -d), np.linspace(-d, 0, rel)])
            s0 = max(0, a0); s1 = min(n, a0 + len(seg))
            gain_db[s0:s1] = np.minimum(gain_db[s0:s1], seg[s0 - a0:s1 - a0])
    voices = []
    vox = np.zeros((n, 2), np.float32)
    for vo in edl.get("voice", []):
        p = vo["file"] if os.path.isabs(vo["file"]) else os.path.join(root, vo["file"])
        x = load_audio(p)
        x = x * 10 ** ((mus_ref + vo.get("over_db", 6) - rms_db(x[np.abs(x).max(axis=1) > 0.02])) / 20)
        i = int(vo["t"] * SR); e = min(n, i + len(x))
        vox[i:e] += x[:e - i]
        d = vo.get("duck_db", 8); f = int(0.05 * SR)
        seg = np.concatenate([np.linspace(0, -d, f), np.full(max(0, e - i), -d), np.linspace(-d, 0, 4 * f)])
        s0 = max(0, i - f); s1 = min(n, s0 + len(seg))
        gain_db[s0:s1] = np.minimum(gain_db[s0:s1], seg[:s1 - s0])
        voices.append({"t": vo["t"], "file": vo["file"], "dur": round(len(x) / SR, 3)})
        used[vo["file"]] = used.get(vo["file"], 0) + 1
    for d0, d1 in (m.get("dropouts", []) if m else []):
        i0, i1, f = int(d0 * SR), int(d1 * SR), int(0.02 * SR)
        seg = np.concatenate([np.linspace(0, -60, f), np.full(max(0, i1 - i0 - 2 * f), -60), np.linspace(-60, 0, f)])
        gain_db[i0:i0 + len(seg)] = np.minimum(gain_db[i0:i0 + len(seg)], seg[:max(0, min(len(seg), n - i0))])
    music_d = music * (10 ** (gain_db / 20))[:, None]
    mix = music_d + sfx + vox
    os.makedirs(work, exist_ok=True)
    for name, x in (("music.wav", music_d), ("sfx.wav", sfx), ("voice.wav", vox), ("mix_raw.wav", mix)):
        write_wav(os.path.join(work, name), x)
    return placed, used, mus_ref, voices, risers


def write_wav(path, x):
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ac", "2", "-ar", str(SR), "-i", "-",
                          "-c:a", "pcm_f32le", path], stdin=subprocess.PIPE)
    p.stdin.write(x.astype(np.float32).tobytes()); p.stdin.close(); p.wait()


def lufs(path):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", path, "-af", "ebur128=peak=true", "-f", "null", "-"],
                       capture_output=True, text=True).stderr
    import re
    return float(re.findall(r"I:\s+(-?[\d.]+) LUFS", r)[-1]), float(re.findall(r"Peak:\s+(-?[\d.]+) dBFS", r)[-1])


def master(src, dst, I=-14.0, ceiling_db=-2.5):
    """gain to the target loudness, then a fast brickwall limiter (ceiling -2 dBFS keeps
    true peak under -1 dBTP after AAC). Returns (gain_db, limiter_max_gr_db, I, TP)."""
    try:
        i0, _ = lufs(src)
    except IndexError:          # silent mix (no music, no hits: effects tests): pass it through
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-c:a", "pcm_s16le", dst], check=True)
        return 0.0, 0.0, -70.0, -70.0
    g = I - i0
    lim = 10 ** (ceiling_db / 20)
    for _ in range(6):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-af",
                        f"volume={g:.2f}dB,alimiter=limit={lim:.4f}:attack=1:release=60:level=disabled:latency=1,aresample=48000",
                        "-c:a", "pcm_s16le", dst], check=True)
        i1, tp = lufs(dst)
        if tp > -1.2:  # limiter overshoot: lower the ceiling and go again
            lim *= 10 ** ((-1.3 - tp) / 20)
            continue
        if abs(i1 - I) <= 0.3:
            break
        g += I - i1
    # limiter gain reduction: compare 10 ms peaks of the gained input and the output
    def peaks(pth, gain=0.0):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", pth, "-af", f"volume={gain:.2f}dB", "-f", "f32le", "-ac", "1",
                              "-ar", "48000", "-"], capture_output=True, check=True).stdout
        x = np.abs(np.frombuffer(raw, np.float32)); n = len(x) // 480
        return x[:n * 480].reshape(n, 480).max(axis=1)
    pin, pout = peaks(src, g), peaks(dst)
    m = min(len(pin), len(pout))
    gr = 20 * np.log10(np.maximum(pin[:m], 1e-6) / np.maximum(pout[:m], 1e-6))
    return round(g, 2), round(float(gr.max()), 1), i1, tp


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("edl")
    ap.add_argument("--preview", action="store_true", help="half size, faster")
    ap.add_argument("--work", help="folder for stems and temp files (default OUT_work)")
    ap.add_argument("--frames", help="render only output frames A-B (inclusive, e.g. 0-120) to OUT_fA-B.mp4, no audio")
    ap.add_argument("--still", type=float, help="write the one frame at edit time T (s) to OUT_still_T.png")
    ap.add_argument("--out", help="override the output path (mp4, or png with --still)")
    a = ap.parse_args()
    edl = json.load(open(a.edl))
    edl["_path"] = a.edl
    out = a.out if (a.out and not (a.frames or a.still is not None)) else edl["out"]
    W, H = edl.get("size", [1080, 1920])
    fps = edl.get("fps", 60)
    k = 1.0
    if a.preview:
        W, H, k = W // 2 // 2 * 2, H // 2 // 2 * 2, 0.5
        out = out.replace(".mp4", "_preview.mp4")
    if a.frames or a.still is not None:   # fast tests: picture only, no audio, no manifest
        import layers as LY
        t0 = time.time()
        base = os.path.splitext(out)[0]
        if a.still is not None:
            f = LY.frame_of(a.still, fps)
            dst = a.out or f"{base}_still_{a.still:.2f}.png"
            os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
            build_frames(edl, W, H, fps, k, None, sel=(f, f), still=dst)
            print(f"wrote {dst} (frame {f}, T={f / fps:.3f}s) in {time.time() - t0:.1f}s")
            return
        fa, fb = (int(v) for v in a.frames.split("-"))
        dst = a.out or f"{base}_f{fa}-{fb}.mp4"
        os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
        enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                                "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "medium",
                                "-crf", str(edl.get("crf", 17)), "-pix_fmt", "yuv420p", dst], stdin=subprocess.PIPE)
        _, _, nf = build_frames(edl, W, H, fps, k, enc.stdin, sel=(fa, fb))
        enc.stdin.close(); enc.wait()
        print(f"wrote {dst} ({nf} frames {fa}-{fb}) in {time.time() - t0:.1f}s")
        return
    work = a.work or os.path.splitext(out)[0] + "_work"
    os.makedirs(work, exist_ok=True)
    L = sum(s["dur"] for s in edl["shots"])
    t0 = time.time()
    vtmp = os.path.join(work, "video.mp4")
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                            "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "medium",
                            "-crf", str(edl.get("crf", 17)), "-pix_fmt", "yuv420p", vtmp], stdin=subprocess.PIPE)
    cuts, text_changes, nf = build_frames(edl, W, H, fps, k, enc.stdin)
    enc.stdin.close(); enc.wait()
    print(f"video {nf} frames in {time.time() - t0:.0f}s")
    placed, used, mus_ref, voices, risers = build_audio(edl, nf / fps, work)
    lf = edl.get("lufs", -14.0)
    mg, gr, mi, mtp = master(os.path.join(work, "mix_raw.wav"), os.path.join(work, "mix.wav"), I=lf)
    print(f"master: gain {mg:+.1f} dB, limiter max reduction {gr:.1f} dB, {mi:.1f} LUFS, {mtp:.1f} dBFS peak")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", vtmp, "-i", os.path.join(work, "mix.wav"), "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "320k", "-shortest", "-movflags", "+faststart", out], check=True)
    man = {"out": out, "edl": os.path.abspath(a.edl), "fps": fps, "size": [W, H], "dur": nf / fps,
           "cuts": cuts[1:], "shots": [{"clip": os.path.basename(s["clip"]), "t": c, "dur": s["dur"]} for s, c in zip(edl["shots"], cuts)],
           "fx": [{"t": e["t"], "type": e["type"]} for e in edl.get("fx", [])],
           "camera": edl.get("camera") if isinstance(edl.get("camera"), str) else bool(edl.get("camera")),
           "text_changes": sorted(set(t for ch in text_changes for t in ch)),
           "hits": placed, "risers": risers, "voice": voices, "sfx_use_count": used, "music": edl.get("music"), "music_ref_db": round(mus_ref, 2), "master_gain_db": mg, "limiter_max_gr_db": gr,
           "work": work}
    json.dump(man, open(os.path.splitext(out)[0] + ".manifest.json", "w"), indent=1)
    print(f"wrote {out} ({nf / fps:.2f}s, {W}x{H}@{fps}) in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
