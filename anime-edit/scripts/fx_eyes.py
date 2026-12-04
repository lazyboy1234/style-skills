#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "opencv-python-headless<5", "pillow", "dghs-imgutils", "onnxruntime", "rembg"]
# ///
"""fx_eyes.py: tracked glowing eyes (Thor white, Gojo cyan) and eye recolor (Tony green).

The signature effect of the FicTic "Big Three" edit that Clinjo's Claude recreated:
eyes that burn white with a deep bloom and an anamorphic streak, locked to the face.

Usage
  # 1. track (anime: deepghs imgutils ONNX detector, CPU, about 1 s per detection)
  uv run --with dghs-imgutils --with onnxruntime --with opencv-python-headless \
      scripts/fx_eyes.py track SRC.mp4 --in 96.5 --dur 2.0 -o work/eyes/<stem>.json
      [--every 6] [--min-score 0.45] [--detector imgutils|mediapipe] [--no-face-gate]
      [--keys "5790:0.61,0.27,0.012|0.70,0.26,0.012;5850:..."]   manual keys win
  # 2. look at the track
  scripts/fx_eyes.py preview SRC.mp4 --eyes work/eyes/<stem>.json -o sheet.jpg
  # 3. render a test clip through the M4 harness (same composite order as render_edl.py)
  scripts/fx_eyes.py render SRC.mp4 --in 96.5 --dur 2.0 --eyes work/eyes/<stem>.json \
      [--mattes work/mattes] --preset thor [--look cool] -o work/m4/eyes.mp4 [--sheet sheet.jpg]

Tracking: detect every Nth frame (and on the first frame after every source cut),
Lucas-Kanade optical flow on corner features around each eye in between, drift
removed by spreading each detection's correction linearly over the gap, detections
that jump more than 4% of H rejected, gaps under 0.5 s interpolated, tracks never
cross a source cut. Writes references/edl-schema.md:
  {"clip", "fps", "frames": {"<src_frame>": [[x, y, r, score], ...]}, "keys": {...}}
  x, y = source fractions, r = eye radius / source height.

Plug-ins (auto-discovered by render_edl.py), EDL "layers" entries:
  {"type": "eye_glow", "eyes": "work/eyes/<stem>.json", "t0", "t1", "z": "front",
   "preset": "thor"|"gojo"|"tony"|"crimson", "color": [r,g,b], "core": 1.0, "bloom": 1.0,
   "streak": 0.12, "flicker": 0.15, "dark": 0.2, "ignite": true}
  {"type": "eye_recolor", "eyes": ..., "color": [40,255,170], "iris": 0.85,
   "sat": 1.6, "lift": 1.35, "glow": 0.6, "cheek": 0.25}
"""
import argparse, json, math, os, sys, time

import numpy as np
import cv2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
# --matte-lib PATH/fx_matte.py: for remote runners  that ship only the files a command names
if "--matte-lib" in sys.argv:
    _i = sys.argv.index("--matte-lib")
    sys.path.insert(0, os.path.dirname(os.path.abspath(sys.argv[_i + 1])))
    del sys.argv[_i:_i + 2]
from fx_matte import read_frames, cut_flags, probe, load_matte, parse_crop  # noqa: E402

PRESETS = {
    # colour RGB, core size, bloom, streak (share of W), flicker, plate darkening
    "thor":    {"color": [205, 235, 255], "core": 1.0, "bloom": 1.1, "streak": 0.10, "flicker": 0.12, "dark": 0.22},
    "gojo":    {"color": [120, 215, 255], "core": 0.95, "bloom": 1.2, "streak": 0.14, "flicker": 0.10, "dark": 0.20},
    "tony":    {"color": [60, 255, 170], "core": 0.7, "bloom": 0.7, "streak": 0.05, "flicker": 0.05, "dark": 0.15},
    "crimson": {"color": [255, 60, 50], "core": 0.9, "bloom": 1.2, "streak": 0.12, "flicker": 0.15, "dark": 0.25},
}

# --------------------------------------------------------------------------- detection

def detect_imgutils(frame, min_score, face_gate=True):
    from PIL import Image
    from imgutils.detect import detect_eyes, detect_faces
    im = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
    eyes = [(b, s) for b, _, s in detect_eyes(im) if s >= min_score]
    if face_gate and eyes:
        faces = [b for b, _, s in detect_faces(im) if s >= 0.3]
        if faces:
            def inside(b):
                cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
                for x0, y0, x1, y1 in faces:
                    px, py = 0.2 * (x1 - x0), 0.2 * (y1 - y0)
                    if x0 - px <= cx <= x1 + px and y0 - py <= cy <= y1 + py:
                        return True
                return False
            eyes = [e for e in eyes if inside(e[0])]
    out = []
    for (x0, y0, x1, y1), s in sorted(eyes, key=lambda e: -e[1])[:4]:
        out.append(((x0 + x1) / 2, (y0 + y1) / 2, max(x1 - x0, (y1 - y0) * 1.4) / 2, float(s)))
    return out


def detect_mediapipe(frame, min_score, face_gate=True):
    """live action: MediaPipe FaceMesh iris landmarks (468-477)."""
    import mediapipe as mp
    if not hasattr(detect_mediapipe, "fm"):
        detect_mediapipe.fm = mp.solutions.face_mesh.FaceMesh(static_image_mode=True, refine_landmarks=True, max_num_faces=2)
    h, w = frame.shape[:2]
    r = detect_mediapipe.fm.process(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
    out = []
    for fl in (r.multi_face_landmarks or []):
        for ids in ((468, 469, 470, 471, 472), (473, 474, 475, 476, 477)):
            pts = np.array([[fl.landmark[i].x * w, fl.landmark[i].y * h] for i in ids])
            c = pts[0]
            rad = np.linalg.norm(pts[1:] - c, axis=1).mean() * 1.6
            out.append((float(c[0]), float(c[1]), float(rad), 0.9))
    return out

# --------------------------------------------------------------------------- tracking

LK = dict(winSize=(21, 21), maxLevel=3, criteria=(cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 30, 0.01))


def lk_step(g0, g1, x, y, r):
    """median displacement of corner features in a 3r box around (x, y); None when lost."""
    h, w = g0.shape
    R = int(max(12, 3 * r))
    x0, y0, x1, y1 = max(0, int(x - R)), max(0, int(y - R)), min(w, int(x + R)), min(h, int(y + R))
    if x1 - x0 < 8 or y1 - y0 < 8:
        return None
    mask = np.zeros_like(g0)
    mask[y0:y1, x0:x1] = 255
    pts = cv2.goodFeaturesToTrack(g0, 40, 0.01, max(3, r / 4), mask=mask)
    if pts is None or len(pts) < 4:
        return None
    p1, st, _ = cv2.calcOpticalFlowPyrLK(g0, g1, pts, None, **LK)
    p0b, st2, _ = cv2.calcOpticalFlowPyrLK(g1, g0, p1, None, **LK)
    fb = np.linalg.norm((p0b - pts).reshape(-1, 2), axis=1)
    ok = (st.ravel() == 1) & (st2.ravel() == 1) & (fb < 1.0)
    if ok.sum() < 3:
        return None
    d = (p1 - pts).reshape(-1, 2)[ok]
    return float(np.median(d[:, 0])), float(np.median(d[:, 1]))


def track_segment(greys, dets, H, jump):
    """greys: frames of one source shot; dets: {i: [(x,y,r,s)]} on detection frames.
    Returns {i: [(x,y,r,s)]}."""
    n = len(greys)
    order = sorted(dets)
    seeds = next((i for i in order if dets[i]), None)
    if seeds is None:
        return {}
    tracks = [{"start": seeds, "path": {seeds: (x, y)}, "anch": {seeds: (x, y, r, s)}, "alive": True}
              for x, y, r, s in dets[seeds][:2]]

    def run_forward(tr, i0):
        x, y = tr["path"][i0]
        r = tr["anch"][max(a for a in tr["anch"] if a <= i0)][2]
        for i in range(i0 + 1, n):
            d = lk_step(greys[i - 1], greys[i], x, y, r)
            if d is None:
                tr["end"] = i - 1
                return
            x, y = x + d[0], y + d[1]
            tr["path"][i] = (x, y)
            if i in dets:
                best = min(dets[i], key=lambda e: math.hypot(e[0] - x, e[1] - y), default=None)
                if best and math.hypot(best[0] - x, best[1] - y) <= jump:
                    tr["anch"][i] = best
                    r = best[2]
        tr["end"] = n - 1

    def run_backward(tr, i0, others=()):
        """backfill frames before i0 with backward LK; stops on a lost track or when it
        lands on another track (same eye)."""
        x, y = tr["path"][i0]
        r = tr["anch"][i0][2]
        for i in range(i0 - 1, -1, -1):
            d = lk_step(greys[i + 1], greys[i], x, y, r)
            if d is None:
                break
            x, y = x + d[0], y + d[1]
            if any(i in o["path"] and math.hypot(o["path"][i][0] - x, o["path"][i][1] - y) < jump * 0.5 for o in others):
                break
            tr["path"][i] = (x, y)
            if i in dets:
                best = min(dets[i], key=lambda e: math.hypot(e[0] - x, e[1] - y), default=None)
                if best and math.hypot(best[0] - x, best[1] - y) <= jump:
                    tr["anch"][i] = best
        tr["start"] = min(tr["path"])

    for tr in tracks:
        run_forward(tr, seeds)
    for tr in tracks:
        run_backward(tr, seeds)
    # eyes detected later that no track explains get their own forward track
    for i in order:
        for e in dets[i]:
            near = [tr for tr in tracks if i in tr["path"] and math.hypot(tr["path"][i][0] - e[0], tr["path"][i][1] - e[1]) <= jump]
            if not near and len([tr for tr in tracks if i in tr["path"]]) < 2:
                tr = {"start": i, "path": {i: (e[0], e[1])}, "anch": {i: e}}
                run_forward(tr, i)
                run_backward(tr, i, others=list(tracks))
                tracks.append(tr)

    out = {}
    for tr in tracks:
        fr = sorted(tr["path"])
        an = sorted(tr["anch"])
        # drift correction: offset at anchors, linear in between, held outside
        offs = np.array([[tr["anch"][a][0] - tr["path"][a][0], tr["anch"][a][1] - tr["path"][a][1]] for a in an])
        rs = np.array([tr["anch"][a][2] for a in an])
        ss = np.array([tr["anch"][a][3] for a in an])
        xs = np.array([tr["path"][i][0] for i in fr]) + np.interp(fr, an, offs[:, 0])
        ys = np.array([tr["path"][i][1] for i in fr]) + np.interp(fr, an, offs[:, 1])
        if len(fr) >= 5:  # light smoothing (5-tap binomial), endpoints kept
            kk = np.array([1, 4, 6, 4, 1], np.float32) / 16
            xs = np.concatenate([xs[:2], np.convolve(xs, kk, "valid"), xs[-2:]])
            ys = np.concatenate([ys[:2], np.convolve(ys, kk, "valid"), ys[-2:]])
        rr = np.interp(fr, an, rs)
        sc = np.interp(fr, an, ss)
        # a track that ran far past its last anchor (no confirmation for 0.5 s) is cut there
        for i, x, y, r, s in zip(fr, xs, ys, rr, sc):
            out.setdefault(i, []).append((float(x), float(y), float(r), float(s)))
    return out


def parse_keys(spec):
    keys = {}
    if not spec:
        return keys
    for part in spec.split(";"):
        f, eyes = part.split(":")
        keys[str(int(f))] = [[float(v) for v in e.split(",")] for e in eyes.split("|")]
    return keys


def cmd_track(a):
    t0 = time.time()
    W, H, fps = probe(a.src)
    crop = parse_crop(a.crop, a.src, a.t_in, a.dur)
    pairs = list(read_frames(a.src, a.t_in, a.dur, crop))
    idxs = [p[0] for p in pairs]
    frames = [p[1] for p in pairs]
    h, w = frames[0].shape[:2]
    cuts = cut_flags(frames)
    greys = [cv2.cvtColor(f, cv2.COLOR_BGR2GRAY) for f in frames]
    det = detect_mediapipe if a.detector == "mediapipe" else detect_imgutils
    seg_starts = [i for i, c in enumerate(cuts) if c] + [len(frames)]
    out, ndet = {}, 0
    gap_max = int(round(0.5 * fps))
    for s0, s1 in zip(seg_starts[:-1], seg_starts[1:]):
        want = sorted(set(range(s0, s1, a.every)) | {s1 - 1})
        dets = {}
        for i in want:
            dets[i - s0] = det(frames[i], a.min_score, not a.no_face_gate)
            ndet += 1
        res = track_segment(greys[s0:s1], dets, h, a.jump * h)
        # drop eyes that ran more than gap_max frames without any detection support
        anchored = sorted(i for i, v in dets.items() if v)
        for li, eyes in res.items():
            if anchored and min(abs(li - x) for x in anchored) > gap_max:
                continue
            out[str(idxs[s0 + li])] = [[round(x / w, 5), round(y / h, 5), round(r / h, 5), round(s, 3)] for x, y, r, s in eyes]
    doc = {"clip": os.path.abspath(a.src), "fps": fps, "size": [w, h], "crop": list(crop) if crop else None,
           "detector": a.detector, "every": a.every, "frames": out, "keys": parse_keys(a.keys)}
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    json.dump(doc, open(a.out, "w"))
    cov = sum(1 for i in idxs if str(i) in out)
    two = sum(1 for i in idxs if len(out.get(str(i), [])) >= 2)
    print(json.dumps({"out": a.out, "frames": len(idxs), "with_eyes": cov, "with_2_eyes": two,
                      "detections": ndet, "cuts": [idxs[i] for i, c in enumerate(cuts) if c][1:],
                      "seconds": round(time.time() - t0, 1)}))

# --------------------------------------------------------------------------- eye lookup

_EYES = {}


def eyes_at(path, src_frame):
    """[(x, y, r)] source fractions for a source frame: manual keys (interpolated) win,
    else the tracked frame, else the nearest tracked frame within 2."""
    if path not in _EYES:
        _EYES[path] = json.load(open(path))
    d = _EYES[path]
    keys = d.get("keys") or {}
    if keys:
        ks = sorted(int(k) for k in keys)
        if ks[0] <= src_frame <= ks[-1]:
            j = max(k for k in ks if k <= src_frame)
            k2 = min(k for k in ks if k >= src_frame)
            A, B = keys[str(j)], keys[str(k2)]
            u = 0 if k2 == j else (src_frame - j) / (k2 - j)
            return [tuple(a_ * (1 - u) + b_ * u for a_, b_ in zip(ea[:3], eb[:3])) for ea, eb in zip(A, B)]
    fr = d["frames"]
    for off in (0, -1, 1, -2, 2):
        v = fr.get(str(src_frame + off))
        if v:
            return [tuple(e[:3]) for e in v]
    return []

# --------------------------------------------------------------------------- rendering

def _params(e):
    p = dict(PRESETS.get(e.get("preset", "thor"), PRESETS["thor"]))
    p.update({k: v for k, v in e.items() if k in ("color", "core", "bloom", "streak", "flicker", "dark", "intensity", "ignite")})
    return p


def _out_eyes(e, ctx):
    path = e.get("eyes") or ctx.get("eyes_path")
    if not path:
        return []
    H = ctx["H"]
    s2o = ctx.get("src_to_out")
    res = []
    for x, y, r in eyes_at(path, ctx["src_frame"]):
        if s2o:
            ox, oy = s2o(x, y)
            ox2, oy2 = s2o(x, y + r)
            ro = math.hypot(ox2 - ox, oy2 - oy)
        else:
            ox, oy, ro = x * ctx["W"], y * H, r * H
        res.append((ox, oy, ro))
    return res


def _ellipse_field(shape, eyes, sx, sy, sharp=2.0):
    """sum of soft ellipses (exp(-sharp*d^2)), computed in ROIs only."""
    h, w = shape
    m = np.zeros((h, w), np.float32)
    for x, y, r in eyes:
        ax, ay = max(1.0, sx * r), max(1.0, sy * r)
        R = int(3 * max(ax, ay)) + 2
        x0, y0, x1, y1 = max(0, int(x) - R), max(0, int(y) - R), min(w, int(x) + R), min(h, int(y) + R)
        if x1 <= x0 or y1 <= y0:
            continue
        yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
        d2 = ((xx - x) / ax) ** 2 + ((yy - y) / ay) ** 2
        m[y0:y1, x0:x1] += np.exp(-sharp * d2)
    return np.clip(m, 0, 1.5)


def _intensity(T, e, p, ctx):
    g = float(p.get("intensity", 1.0))
    t0, t1 = e.get("t0"), e.get("t1")
    if t0 is not None and p.get("ignite", True):
        dt = T - t0
        g *= (min(1.0, max(0.0, dt / (2.0 / ctx.get("fps", 60)))) * (1 + 0.9 * math.exp(-max(0, dt) / 0.09)))
    if t1 is not None:
        g *= min(1.0, max(0.0, (t1 - T) / 0.06))
    fl = float(p.get("flicker", 0))
    if fl:
        rng = ctx["rng"]("eye_glow") if callable(ctx.get("rng")) else np.random.default_rng(ctx.get("gf", 0))
        g *= 1 - fl * rng.random()
    return g


def _bloom_streak(core, hot, W, k, p, color):
    """deep multi-radius bloom + thin anamorphic streak, computed at 1/4 res."""
    h, w = core.shape
    s = 0.25
    small = cv2.resize(core, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    bl = np.zeros_like(small)
    for rad, gain in ((4, 0.8), (11, 0.55), (28, 0.32), (70, 0.16)):
        bl += gain * cv2.GaussianBlur(small, (0, 0), rad * k * s)
    em = color[None, None, :] * (float(p["bloom"]) * bl * 1.6)[..., None]
    L = float(p["streak"]) * W * s
    if L > 2:
        hs = cv2.resize(hot, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
        xs = np.arange(-int(L), int(L) + 1, dtype=np.float32)
        ker = np.exp(-np.abs(xs) / (L / 3.5))
        ker /= ker.sum()
        st = cv2.filter2D(hs, -1, ker[None, :]) * (L / 3.5) * 0.55
        st = cv2.GaussianBlur(st, (0, 0), max(0.6, 1.2 * k * s * 2))
        st_col = color * 0.7 + 0.3
        em += st_col[None, None, :] * st[..., None]
    return cv2.resize(em, (w, h), interpolation=cv2.INTER_LINEAR)


def eye_glow(T, e, ctx):
    """white-hot core + deep bloom + anamorphic streak; plate darkened under the eyes;
    additive (premultiplied BGRA: rgb = emission, alpha = darkening)."""
    eyes = _out_eyes(e, ctx)
    if not eyes:
        return None
    p = _params(e)
    H, W = ctx["H"], ctx["W"]
    k = ctx.get("k", H / 1080.0)
    g = _intensity(T, e, p, ctx)
    if g <= 0:
        return None
    c = np.array(p["color"][::-1], np.float32) / 255.0
    cs = float(p["core"])
    core = _ellipse_field((H, W), eyes, 0.62 * cs, 0.36 * cs, 2.4)       # iris-sized glow
    hot = _ellipse_field((H, W), eyes, 0.30 * cs, 0.18 * cs, 2.6)        # white-hot pupil
    em = _bloom_streak(core, hot, W, k, p, c)
    em += (core[..., None] * (c * 0.7 + 0.3) * 0.9) + hot[..., None] * 1.4   # near-white core
    out = np.zeros((H, W, 4), np.float32)
    out[..., :3] = em * g
    dark = float(p.get("dark", 0.2))
    if dark:
        region = _ellipse_field((H, W), eyes, 4.0, 3.0, 1.0)
        out[..., 3] = np.clip(region, 0, 1) * dark * min(1.0, g)
    return out


def eye_recolor(T, e, ctx):
    """iris hue shift + saturation boost + glow + faint cheek streaks (Tony green)."""
    eyes = _out_eyes(e, ctx)
    plate = ctx.get("plate")
    if not eyes or plate is None:
        return None
    H, W = ctx["H"], ctx["W"]
    k = ctx.get("k", H / 1080.0)
    col = e.get("color", [60, 255, 170])
    hue = cv2.cvtColor(np.uint8([[col[::-1]]]), cv2.COLOR_BGR2HSV)[0, 0, 0]
    iris = float(e.get("iris", 0.85))
    m = _ellipse_field((H, W), eyes, iris, iris * 0.85, 3.0)
    m = np.clip(m * 1.6, 0, 1)
    hsv = cv2.cvtColor(plate, cv2.COLOR_BGR2HSV).astype(np.float32)
    hsv[..., 0] = hue
    hsv[..., 1] = np.clip(np.maximum(hsv[..., 1], 90) * float(e.get("sat", 1.6)), 0, 255)
    hsv[..., 2] = np.clip(hsv[..., 2] * float(e.get("lift", 1.35)) + 18, 0, 255)
    rec = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR).astype(np.float32) / 255.0
    g = _env_simple(T, e)
    a = m * g
    out = np.zeros((H, W, 4), np.float32)
    out[..., :3] = rec * a[..., None]
    out[..., 3] = a
    c = np.array(col[::-1], np.float32) / 255.0
    p = {"bloom": float(e.get("glow", 0.6)) * 0.6, "streak": 0.0}
    out[..., :3] += _bloom_streak(m * 0.6, m, W, k, p, c) * g
    ch = float(e.get("cheek", 0.25))
    if ch:
        cheek = [(x, y + 2.6 * r, r) for x, y, r in eyes]
        cm = _ellipse_field((H, W), cheek, 2.2, 0.08, 1.5)
        cm = cv2.GaussianBlur(cm, (0, 0), 1.5 * k)
        out[..., :3] += (c * 0.5 + 0.5)[None, None, :] * cm[..., None] * ch * g
    return out


def _env_simple(T, e, fade=0.06):
    v = 1.0
    if e.get("t0") is not None:
        v = min(v, max(0.0, (T - e["t0"]) / fade))
    if e.get("t1") is not None:
        v = min(v, max(0.0, (e["t1"] - T) / fade))
    return v


LAYERS = {"eye_glow": eye_glow, "eye_recolor": eye_recolor}

# --------------------------------------------------------------------------- M4 harness

LOOKS = {
    # stand-in grades for the harness only (render_edl uses grades.py presets)
    "none": None,
    "cool": lambda f: np.clip((((f.mean(2, keepdims=True) * 0.5 + f * 0.5) - 0.5) * 1.18 + 0.44) * np.array([1.10, 1.02, 0.84]), 0, 1),
    "dark": lambda f: np.clip(f ** 1.25 * 0.85, 0, 1),
}


def composite(img, layers, T, ctx, look=None):
    """plate -> behind -> subject re-paste -> front -> over -> look (references/edl-schema.md order)."""
    from fx_matte import LAYERS as ML, EFFECTS as ME
    reg = {**ML, **LAYERS}
    f = img.astype(np.float32) / 255.0
    if look:
        f = look(f)
    plate = f.copy()
    ctx["plate"] = (plate * 255).astype(np.uint8)
    behind = False
    for z in ("behind", "front", "over"):
        if z == "front" and behind and ctx["matte"]() is not None:
            a = ctx["matte"]()[..., None]
            f = f * (1 - a) + plate * a
        for e in layers:
            if e.get("z", "front") != z or not (e.get("t0", -1e9) <= T < e.get("t1", 1e9)):
                continue
            if e["type"] in ME:
                f = ME[e["type"]]((f * 255).astype(np.uint8), T, e, ctx).astype(np.float32) / 255.0
                continue
            L = reg[e["type"]](T, e, ctx)
            if L is None:
                continue
            f = L[..., :3] + f * (1 - L[..., 3:4])
            behind |= z == "behind"
    return (np.clip(f, 0, 1) * 255 + 0.5).astype(np.uint8)


def cmd_render(a):
    import subprocess
    t0 = time.time()
    crop = parse_crop(a.crop, a.src, a.t_in, a.dur)
    _, _, fps = probe(a.src)
    if a.preset_layers:
        layers = json.loads(a.preset_layers)
    else:
        layers = [{"type": "eye_glow", "eyes": a.eyes, "preset": a.preset, "t0": 0.0, "z": "front"}]
        if a.mattes and a.rim:
            layers.insert(0, {"type": "subject_rim", "z": "front", "color": [170, 220, 255], "width": 5, "bloom": 0.9, "outer": 0.8})
    for e in layers:
        if e["type"] in ("eye_glow", "eye_recolor"):
            e.setdefault("eyes", a.eyes)
    pairs = read_frames(a.src, a.t_in, a.dur, crop)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    ff = None
    shots = []
    n = 0
    total = int(round(a.dur * fps))
    pick = set(np.linspace(0, total - 1, 12).round().astype(int).tolist())
    for i, (sf, img) in enumerate(pairs):
        H, W = img.shape[:2]
        if ff is None:
            ff = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24",
                                   "-s", f"{W}x{H}", "-r", f"{fps}", "-i", "-", "-c:v", "libx264", "-crf", "16",
                                   "-preset", "fast", "-pix_fmt", "yuv420p", a.out], stdin=subprocess.PIPE)
        T = i / fps
        mcache = {}

        def matte(sf=sf, W=W, H=H):
            if "m" not in mcache:
                mcache["m"] = load_matte(a.mattes, a.src, sf, (W, H)) if a.mattes else None
            return mcache["m"]
        ctx = {"W": W, "H": H, "fps": fps, "k": H / 1080.0, "gf": i, "T": T, "src_frame": sf,
               "src_t": sf / fps, "src_path": a.src, "matte": matte,
               "src_to_out": lambda x, y, W=W, H=H: (x * W, y * H),
               "rng": lambda salt, i=i: np.random.default_rng(abs(hash((salt, i))) % (2 ** 32))}
        out = composite(img, layers, T, ctx, LOOKS.get(a.look))
        ff.stdin.write(out.tobytes())
        if i in pick:
            shots.append((sf, out, img))
        n += 1
    ff.stdin.close(); ff.wait()
    if a.sheet and shots:
        tiles = []
        for sf, out, img in shots:
            t = cv2.resize(out, (640, int(640 * out.shape[0] / out.shape[1])), interpolation=cv2.INTER_AREA)
            cv2.putText(t, f"f{sf}", (8, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 255), 2)
            tiles.append(t)
        rows = [np.hstack(tiles[r:r + 4]) for r in range(0, len(tiles), 4)]
        cv2.imwrite(a.sheet, np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 88])
    print(json.dumps({"out": a.out, "frames": n, "sheet": a.sheet, "seconds": round(time.time() - t0, 1)}))


def cmd_preview(a):
    d = json.load(open(a.eyes))
    fr = sorted(int(k) for k in d["frames"])
    if not fr:
        sys.exit("no tracked frames")
    fps = d["fps"]
    t_in = fr[0] / fps
    dur = (fr[-1] - fr[0] + 1) / fps
    crop = tuple(d["crop"]) if d.get("crop") else None
    pick = set(np.linspace(fr[0], fr[-1], a.n).round().astype(int).tolist())
    tiles = []
    for sf, img in read_frames(a.src, t_in, dur, crop):
        if sf not in pick:
            continue
        h, w = img.shape[:2]
        v = img.copy()
        for x, y, r in eyes_at(a.eyes, sf):
            cv2.circle(v, (int(x * w), int(y * h)), max(3, int(r * h)), (0, 0, 255), 3)
            cv2.drawMarker(v, (int(x * w), int(y * h)), (0, 255, 255), cv2.MARKER_CROSS, 18, 2)
        t = cv2.resize(v, (480, int(480 * h / w)), interpolation=cv2.INTER_AREA)
        cv2.putText(t, f"f{sf}", (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
        tiles.append(t)
    while len(tiles) % 4:
        tiles.append(np.zeros_like(tiles[0]))
    cv2.imwrite(a.out, np.vstack([np.hstack(tiles[r:r + 4]) for r in range(0, len(tiles), 4)]), [cv2.IMWRITE_JPEG_QUALITY, 88])
    print(json.dumps({"out": a.out, "tiles": len(tiles)}))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    t = sp.add_parser("track")
    t.add_argument("src"); t.add_argument("--in", dest="t_in", type=float, required=True)
    t.add_argument("--dur", type=float, required=True); t.add_argument("-o", "--out", required=True)
    t.add_argument("--detector", choices=["imgutils", "mediapipe"], default="imgutils")
    t.add_argument("--every", type=int, default=6); t.add_argument("--min-score", type=float, default=0.45)
    t.add_argument("--jump", type=float, default=0.04, help="reject detections further than this share of H")
    t.add_argument("--no-face-gate", action="store_true"); t.add_argument("--keys", default="")
    t.add_argument("--crop", default="none")
    p = sp.add_parser("preview")
    p.add_argument("src"); p.add_argument("--eyes", required=True); p.add_argument("-o", "--out", required=True)
    p.add_argument("-n", type=int, default=12)
    r = sp.add_parser("render")
    r.add_argument("src"); r.add_argument("--in", dest="t_in", type=float, required=True)
    r.add_argument("--dur", type=float, required=True); r.add_argument("--eyes", required=True)
    r.add_argument("--mattes"); r.add_argument("--preset", default="thor", choices=sorted(PRESETS))
    r.add_argument("--rim", action="store_true", help="add subject_rim (needs --mattes)")
    r.add_argument("--layers", dest="preset_layers", help="JSON list of layer dicts (overrides --preset)")
    r.add_argument("--look", default="none", choices=sorted(LOOKS)); r.add_argument("--crop", default="none")
    r.add_argument("-o", "--out", required=True); r.add_argument("--sheet")
    a = ap.parse_args()
    {"track": cmd_track, "preview": cmd_preview, "render": cmd_render}[a.cmd](a)


if __name__ == "__main__":
    main()
