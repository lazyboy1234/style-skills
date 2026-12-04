"""Tests and the done-test reel for the M5 pixel FX library (fx_light, fx_blur, fx_look).

  python3 tests/test_fx.py                 unit tests (numpy + OpenCV only, synthetic frames, ~10 s)
  python3.14 tests/test_fx.py --reel DIR   done test on real footage read in place: computes isnet-anime mattes
                                           (rembg library, every 2nd frame) into DIR/mattes/<stem>/ in the V4-PLAN
                                           2.2 layout, renders DIR/fx-reel.mp4 (6 segments x 2 s, 1920x1080 60 fps)
                                           and DIR/fx-sheet.jpg. It is heavy: run it alone (inside a memory queue if you have one).

The reel uses a small stand-in host with the V4-PLAN 2.1 composite order (behind layers -> subject re-paste ->
front layers -> fx -> grade), so it does not depend on render_edl.py being finished.
"""
import json, math, os, subprocess, sys, time

import numpy as np, cv2

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import fx_light, fx_blur, fx_look  # noqa: E402

# --reel needs two anime clips: set ANIME_EDIT_TEST_FOOTAGE to the folder that holds them
FOOT = os.environ.get("ANIME_EDIT_TEST_FOOTAGE", os.path.join(ROOT, "work", "footage"))
GOJO = os.environ.get("ANIME_EDIT_CLIP_A", os.path.join(FOOT, "qlMdC9k3180.mp4"))
TOJI = os.environ.get("ANIME_EDIT_CLIP_B", os.path.join(FOOT, "yQlL70K_Aq8.mp4"))
FPS = 60.0


# ---------------------------------------------------------------- unit tests
def _synthetic(W=640, H=360):
    img = np.zeros((H, W, 3), np.uint8)
    img[:] = (90, 120, 60)
    cv2.circle(img, (W // 2, H // 2), H // 5, (230, 230, 240), -1)
    for x in range(0, W, 24):
        cv2.line(img, (x, 0), (x, H), (20, 20, 20), 2)
    m = np.zeros((H, W), np.float32)
    cv2.ellipse(m, (W // 2, int(H * 0.6)), (W // 8, H // 3), 0, 0, 360, 1.0, -1)
    return img, m


def _sharp(img):
    return float(cv2.Laplacian(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), cv2.CV_32F).var())


def test_contract():
    img, m = _synthetic()
    names = set()
    for mod in (fx_light, fx_blur, fx_look):
        for n, fn in getattr(mod, "EFFECTS", {}).items():
            assert n not in names, n
            names.add(n)
            ctx = fx_light.still_ctx(img, m, 0.05)
            out = fn(img, 0.05, {"t": 0.0, "t1": 1.0, "dur": 1.0}, ctx)
            assert out.dtype == np.uint8 and out.shape == img.shape, n
        for n, fn in getattr(mod, "LAYERS", {}).items():
            assert n not in names, n
            names.add(n)
            if n == "overlay":
                continue
            ctx = fx_light.still_ctx(img, m, 0.5)
            lay = fn(0.5, {"t0": 0.0, "t1": 2.0}, ctx)
            assert lay is not None and lay.dtype == np.float32 and lay.shape == img.shape[:2] + (4,), n
            assert lay.min() >= 0 and lay.max() <= 1.0001, n
    clash = names & {"flash", "invert", "zoom", "shake", "blur", "chroma", "glow", "mono", "box", "glow_matte"}
    try:
        import fxlib
        clash |= names & set(fxlib.EFFECTS)
    except Exception:
        pass
    assert not clash, clash


def test_deterministic():
    img, m = _synthetic()
    a = fx_light.LAYERS["lightning"](0.3, {"t0": 0, "t1": 1}, fx_light.still_ctx(img, m, 0.3))
    b = fx_light.LAYERS["lightning"](0.3, {"t0": 0, "t1": 1}, fx_light.still_ctx(img, m, 0.3))
    assert np.array_equal(a, b)
    s1 = fx_light.LAYERS["sparks"](0.5, {"t0": 0, "t1": 2}, fx_light.still_ctx(img, m, 0.5))
    s2 = fx_light.LAYERS["sparks"](0.5, {"t0": 0, "t1": 2}, fx_light.still_ctx(img, m, 0.5))
    assert np.array_equal(s1, s2) and s1[..., :3].max() > 0.5


def test_zoom_whip_snaps():
    img, _ = _synthetic()
    e = {"t": 0.0, "frames": 6, "amount": 0.28}
    sh = [_sharp(fx_blur.EFFECTS["zoom_whip"](img, n / FPS, e, fx_light.still_ctx(img, None, n / FPS))) for n in range(8)]
    base = _sharp(img)
    assert sh[0] < 0.35 * base, (sh[0], base)
    assert sh[6] > 0.97 * base and sh[7] == base, (sh, base)
    assert all(sh[i] <= sh[i + 1] + 1e-6 for i in range(6)), sh


def test_dir_whip_sides():
    img, _ = _synthetic()
    out_side = fx_blur.EFFECTS["dir_whip"](img, -1 / FPS, {"t": 0.0, "side": "out"}, fx_light.still_ctx(img, None, 0))
    assert _sharp(out_side) < 0.3 * _sharp(img)
    assert np.array_equal(fx_blur.EFFECTS["dir_whip"](img, 0.0, {"t": 0.0, "side": "out"}, fx_light.still_ctx(img, None, 0)), img)


def test_ink_is_hard():
    img, _ = _synthetic()
    out = fx_look.EFFECTS["ink"](img, 0.1, {"t": 0.0, "t1": 1.0, "keep_glow": 0}, fx_light.still_ctx(img, None, 0.1))
    g = out[..., 0]
    assert ((g < 60) | (g > 200)).mean() > 0.9         # soft 1-2 px edges are intended


def test_lightning_behind_matte():
    img, m = _synthetic()
    lay = fx_light.LAYERS["lightning"](0.3, {"t0": 0, "t1": 1, "flicker": 0}, fx_light.still_ctx(img, m, 0.3))
    out = fx_light.apply_layer(img, lay, m, "behind")
    inside = m > 0.99
    assert np.array_equal(out[inside], img[inside])          # subject untouched
    assert (out[~inside].astype(int) - img[~inside]).max() > 120   # bolts visible outside


def test_bg_plate_and_cube(tmp="/tmp"):
    img, m = _synthetic()
    lay = fx_look.LAYERS["bg_plate"](0.5, {"t0": 0, "t1": 1, "freeze": True}, fx_light.still_ctx(img, m, 0.5))
    assert lay[..., 3].min() == 1.0
    n = 2
    cube = os.path.join(tmp, "m5_identity.cube")
    with open(cube, "w") as fh:
        fh.write("LUT_3D_SIZE 2\n")
        for b in (0, 1):
            for g in (0, 1):
                for r in (0, 1):
                    fh.write(f"{r} {g} {b}\n")
    out = fx_look.EFFECTS["finish"](img, 0.0, {"lut": cube, "sharpen": 0, "grain": 0}, fx_light.still_ctx(img, None, 0))
    assert np.abs(out.astype(int) - img).max() <= 1


# ---------------------------------------------------------------- done-test reel
def ffmpeg_frames(path, t, n, W=1920, H=1080):
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{t:.4f}", "-i", path, "-frames:v", str(n),
           "-vf", f"scale={W}:{H}", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, H, W, 3)


def build_mattes(path, t, n, outdir, step=2, mw=960):
    """isnet-anime mattes for frames [t, t+n) every `step` frames, 2.2 layout (source frame index at 60 fps)."""
    from rembg import new_session, remove
    stem = os.path.splitext(os.path.basename(path))[0]
    d = os.path.join(outdir, stem)
    os.makedirs(d, exist_ok=True)
    idx_path = os.path.join(d, "index.json")
    idx = json.load(open(idx_path)) if os.path.exists(idx_path) else {"clip": path, "fps": FPS, "frames": [],
                                                                        "model": "isnet-anime", "size": [mw, mw * 9 // 16]}
    f0 = int(math.floor(t * FPS + 1e-6))
    need = [f0 + i for i in range(0, n + step, step) if f0 + i not in idx["frames"]]
    if not need:
        return d
    sess = new_session("isnet-anime")
    frames = ffmpeg_frames(path, t, n + step, mw, mw * 9 // 16)
    for fi in need:
        img = frames[min(len(frames) - 1, fi - f0)]
        a = remove(img, session=sess, only_mask=True)
        cv2.imwrite(os.path.join(d, f"{fi:06d}.png"), a)
        idx["frames"].append(fi)
    idx["frames"].sort()
    json.dump(idx, open(idx_path, "w"))
    return d


def load_matte(d, fi, W, H, cache={}):
    """nearest-two blend of cached mattes, tightened like Clinjo's clip((a-0.15)/0.7)."""
    key = (d, fi)
    if key in cache:
        return cache[key]
    idx = json.load(open(os.path.join(d, "index.json")))["frames"]
    lo = max([x for x in idx if x <= fi], default=None)
    hi = min([x for x in idx if x >= fi], default=None)
    if lo is None and hi is None:
        return None
    lo = hi if lo is None else lo
    hi = lo if hi is None else hi
    rd = lambda x: cv2.imread(os.path.join(d, f"{x:06d}.png"), 0).astype(np.float32) / 255
    a = rd(lo) if lo == hi else rd(lo) * (1 - (fi - lo) / (hi - lo)) + rd(hi) * ((fi - lo) / (hi - lo))
    a = cv2.resize(a, (W, H), interpolation=cv2.INTER_LINEAR)
    a = np.clip((a - 0.15) / 0.7, 0, 1)
    if len(cache) > 4:
        cache.clear()                                     # keep memory flat (8 MB per 1080p matte)
    cache[key] = a
    return a


def teal_storm(img):
    """stand-in for grades.teal_storm (M1): saturation ~50%, shadows pushed to teal-blue."""
    try:
        import grades
        return grades.apply(img, "teal_storm") if hasattr(grades, "apply") else img
    except Exception:
        pass
    f = img.astype(np.float32) / 255
    g = f.mean(axis=2, keepdims=True)
    f = g + (f - g) * 0.5
    sh = np.clip(1 - g * 1.6, 0, 1)
    f = f + sh * (np.array([109, 75, 27], np.float32) / 255 - 0.25) * 0.45
    f = (f - 0.5) * 1.18 + 0.5
    return (np.clip(f, 0, 1) * 255).astype(np.uint8)


SEGMENTS = [
    # (label, clip, src_t, matte?, layers, fx, grade)
    ("lightning behind + deep glow + teal storm", GOJO, 75.0, True,
     [{"type": "lightning", "t0": 0.0, "t1": 2.0, "z": "behind", "bolts": 4, "from": "edge", "to": "subject",
       "dim": 0.5, "spill": 0.3, "flicker": 0.3}],
     [{"type": "flash_stutter", "t": 0.0, "frames": [0, 2]}, {"type": "deep_glow", "t": 0.0, "t1": 2.0, "threshold": 0.92, "gain": 0.4},
      {"type": "flash_stutter", "t": 1.0, "frames": [0], "tint": [190, 220, 255]}], "teal"),
    ("zoom whip in (6 f) + ink switch + bloom flash", GOJO, 96.5, False, [],
     [{"type": "zoom_whip", "t": 0.0, "frames": 6, "amount": 0.30, "center": [0.6, 0.45]},
      {"type": "ink", "t": 0.30, "t1": 0.65, "thresh": 0.42},
      {"type": "flash_stutter", "t": 0.30, "frames": [0]},
      {"type": "bloom_flash", "t": 0.65, "dur": 0.35},
      {"type": "dir_whip", "t": 2.0, "side": "out", "frames": 5, "angle": 0}], None),
    ("bg plate replace + sparks + finish", GOJO, 5.0, True,
     [{"type": "bg_plate", "t0": 0.0, "t1": 2.0, "z": "behind", "src": TOJI, "src_t": 40.9, "blur_center": [0.5, 0.2]},
      {"type": "sparks", "t0": 0.0, "t1": 2.0, "z": "front", "origin": [0.22, 1.02], "dir": -60, "spread": 50, "rate": 300, "size": 3.0},
      {"type": "sparks", "t0": 0.0, "t1": 2.0, "z": "front", "origin": [0.85, 1.02], "dir": -120, "spread": 50, "rate": 240, "size": 3.0, "seed": 9}],
     [{"type": "dir_whip", "t": 0.0, "side": "in", "frames": 5, "angle": 0},
      {"type": "finish", "sharpen": 0.6, "grain": 0.03}], None),
    ("blur in + flow motion blur + embers", TOJI, 39.33, False,
     [{"type": "embers", "t0": 0.0, "t1": 2.0, "z": "front", "rate": 60}],
     [{"type": "blur_in", "t": 0.0, "dur": 0.35}, {"type": "flow_mblur", "t": 0.0, "t1": 2.0, "shutter": 0.6},
      {"type": "zoom_whip", "t": 2.0, "side": "out", "frames": 5, "amount": 0.2}], None),
    ("white box, then theater screen", GOJO, 76.0, False, [],
     [{"type": "white_box", "t": 0.0, "t1": 0.95}, {"type": "flash_stutter", "t": 0.95, "frames": [0]},
      {"type": "theater", "t": 0.95, "t1": 2.0}], None),
    ("bw hard, then white spin outro", TOJI, 40.2, False,
     [{"type": "dust", "t0": 0.0, "t1": 2.0, "z": "front"}],
     [{"type": "bw_hard", "t": 0.0, "t1": 0.9}, {"type": "flash_stutter", "t": 0.9, "frames": [0, 2]},
      {"type": "spin_blur", "t": 0.9, "t1": 2.0}], None),
]

ALL_FX = {**fx_light.EFFECTS, **fx_blur.EFFECTS, **fx_look.EFFECTS}
ALL_LY = {**fx_light.LAYERS, **fx_look.LAYERS}


def render_segment(seg, mdir, W=1920, H=1080, n=120, prev_tail=None):
    """list of output frames (small n only; the reel streams with iter_segment)."""
    return list(iter_segment(seg, mdir, W, H, n, prev_tail))


def iter_segment(seg, mdir, W=1920, H=1080, n=120, prev_tail=None):
    label, clip, t, use_matte, layers, fxs, grade = seg
    frames = ffmpeg_frames(clip, t, n, W, H)
    stem = os.path.splitext(os.path.basename(clip))[0]
    d = os.path.join(mdir, stem)
    f0 = int(math.floor(t * FPS + 1e-6))
    prev, cache = prev_tail, {}
    for i, img in enumerate(frames):
        T = i / FPS
        a = load_matte(d, f0 + i, W, H) if use_matte else None
        ctx = {"W": W, "H": H, "fps": FPS, "k": H / 1080.0, "gf": i, "T": T, "frame_of": lambda x: int(math.floor(x * FPS + 1e-6)),
               "src_t": t + T, "src_frame": f0 + i, "matte": (lambda a=a: a), "plate": img, "prev": prev, "cache": cache}
        cur = img.astype(np.float32) / 255
        behind = False
        for L in layers:
            if L.get("z", "front") != "behind":
                continue
            lay = ALL_LY[L["type"]](T, L, ctx)
            if lay is not None:
                cur = cur * (1 - lay[..., 3:4]) + lay[..., :3]
                behind = True
        if behind and a is not None:
            cur = cur * (1 - a[..., None]) + (img.astype(np.float32) / 255) * a[..., None]
        for L in layers:
            if L.get("z", "front") == "behind":
                continue
            lay = ALL_LY[L["type"]](T, L, ctx)
            if lay is not None:
                cur = cur * (1 - lay[..., 3:4]) + lay[..., :3]
        fr = (np.clip(cur, 0, 1) * 255 + 0.5).astype(np.uint8)
        for e in fxs:
            if e["type"] == "flow_mblur":
                ctx["prev"] = prev if prev is not None else img
            fr = ALL_FX[e["type"]](fr, T, e, ctx)
        if grade == "teal":
            fr = teal_storm(fr)
        yield fr
        prev = img


def reel(outdir):
    os.makedirs(outdir, exist_ok=True)
    mdir = os.path.join(outdir, "mattes")
    t0 = time.time()
    for seg in SEGMENTS:
        if seg[3]:
            build_mattes(seg[1], seg[2], 120, mdir)
    tm = time.time() - t0
    W, H = 1920, 1080
    mp4 = os.path.join(outdir, "fx-reel.mp4")
    enc = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
                            "-r", "60", "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", mp4],
                           stdin=subprocess.PIPE)
    picks = {0: [8, 40, 75], 1: [0, 2, 4, 6, 30, 46], 2: [8, 70], 3: [3, 60], 4: [30, 70, 110], 5: [20, 100]}
    sheet = []
    t1 = time.time()
    timings = []
    for si, seg in enumerate(SEGMENTS):
        ts = time.time()
        for i, fr in enumerate(iter_segment(seg, mdir)):
            enc.stdin.write(fr.tobytes())
            if i in picks[si]:
                th = cv2.resize(fr, (480, 270), interpolation=cv2.INTER_AREA)
                cv2.rectangle(th, (0, 0), (480, 22), (0, 0, 0), -1)
                cv2.putText(th, f"S{si + 1} f{i}: {seg[0][:46]}", (6, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (255, 255, 255), 1, cv2.LINE_AA)
                sheet.append(th)
        timings.append(round(time.time() - ts, 1))
    enc.stdin.close()
    enc.wait()
    while len(sheet) % 4:
        sheet.append(np.zeros_like(sheet[0]))
    rows = [np.hstack(sheet[i:i + 4]) for i in range(0, len(sheet), 4)]
    cv2.imwrite(os.path.join(outdir, "fx-sheet.jpg"), np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 88])
    info = {"mattes_s": round(tm, 1), "render_s": round(time.time() - t1, 1), "per_segment_s": timings, "reel": mp4}
    json.dump(info, open(os.path.join(outdir, "timings.json"), "w"), indent=1)
    print(json.dumps(info))


def main():
    if len(sys.argv) > 2 and sys.argv[1] == "--reel":
        return reel(sys.argv[2])
    ok = 0
    tests = [v for k, v in globals().items() if k.startswith("test_") and callable(v)]
    for fn in tests:
        t = time.time()
        fn()
        ok += 1
        print(f"ok  {fn.__name__}  {time.time() - t:.2f}s")
    print(f"{ok}/{len(tests)} passed")


if __name__ == "__main__":
    main()
