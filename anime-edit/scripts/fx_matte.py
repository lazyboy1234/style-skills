#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "opencv-python-headless<5", "pillow", "rembg", "onnxruntime"]
# ///
"""fx_matte.py: subject mattes (rotoscope) for anime shots, plus the matte-driven layers.

Makes the cutout that every Level 2 effect needs: text behind the subject, lightning
behind the body, background plate replacement, rim light, eye glow that stays under
the hair. Writes the shared matte cache (references/edl-schema.md) that render_edl.py reads.

Usage
  uv run --with rembg --with onnxruntime --with opencv-python-headless \
      scripts/fx_matte.py SRC.mp4 --in 75.0 --dur 2.0 -o work/mattes
  # heavy: run one heavy job at a time (inside a memory queue if you have one): uv run ... scripts/fx_matte.py ...

  options
    --model isnet-anime | birefnet-general-lite | u2net_human_seg | isnet-general-use
            (rembg session; isnet-anime is the anime default, ~0.9 GB peak)
    --max-side 1024     inference size (masks are upsampled and edge-refined at full res)
    --every 1           infer every Nth frame, the rest are flow-warped from the nearest
    --refine guided|off guided filter on the full-res frame: snaps edges to the line art,
                        keeps hair spikes (default guided)
    --temporal 3        cut-aware temporal median window (1 = off); kills flicker on holds
    --tighten 0.15,0.7  alpha = clip((a - lo) / span)  (Claude/Clinjo render.py numbers)
    --feather 1.5       final gaussian feather in px at 1080p
    --sam2 box|off      SAM 2.1 hiera-small video propagation from a BOX taken from the
                        first isnet mask (never point prompts: a face click tracks only
                        the face). Needs: --python 3.11 --with "sam-2 @ git+https://github.com/facebookresearch/sam2"
                        (run via the --sam2-python command). Dell/MPS recommended.
    --device cpu|mps|cuda
    --crop auto|none|W:H:X:Y   letterbox crop (auto = cropdetect over the window)
    --sheet PATH        8-frame checkerboard sheet (default <out>/<stem>/sheet.jpg)

Outputs (references/edl-schema.md)
  <out>/<clip-stem>/<src_frame:06d>.png   8-bit grey, source res after crop
  <out>/<clip-stem>/index.json            {clip, fps, size, crop, frames, model, stats}
  <out>/<clip-stem>/sheet.jpg

Plug-ins (auto-discovered by render_edl.py)
  LAYERS["subject_rim"]  glowing outline from the matte edge.
        params: color [r,g,b] (default [190,230,255]), width px@1080 (6), inner 0..1 (1.0),
                outer 0..1 (0.7), bloom 0..2 (0.8), flicker 0..1 (0), z "front"
  EFFECTS["bg_dim"]      darken / blur / desaturate everything outside the matte.
        params: amount 0..1 (0.45), blur px@1080 (6), desat 0..1 (0.5)
  helpers: load_matte(root, clip, src_frame), read_frames(src, t_in, dur, crop)
"""
import argparse, json, math, os, subprocess, sys, time

import numpy as np

try:
    import cv2
except ImportError:  # plug-in import inside render_edl without opencv is an error there anyway
    cv2 = None

# --------------------------------------------------------------------------- decoding

def probe(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height,r_frame_rate", "-of", "json", path],
                       capture_output=True, text=True, check=True)
    s = json.loads(r.stdout)["streams"][0]
    n, d = s["r_frame_rate"].split("/")
    return int(s["width"]), int(s["height"]), float(n) / float(d)


def cropdetect(path, t_in, dur):
    """letterbox picture box over the window, same accept rule as render_edl.bars()."""
    import re
    w, h, _ = probe(path)
    r = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-ss", f"{t_in}", "-i", path, "-t", f"{dur}",
                        "-vf", "cropdetect=limit=0.07:round=2:reset=0", "-f", "null", "-"],
                       capture_output=True, text=True).stderr
    m = re.findall(r"crop=(\d+):(\d+):(\d+):(\d+)", r)
    if not m:
        return None
    b = tuple(map(int, m[-1]))
    if (b[0] < w - 8 or b[1] < h - 8) and b[0] > w * 0.5 and b[1] > h * 0.5:
        return b
    return None


def parse_crop(spec, path, t_in, dur):
    if spec in (None, "none", ""):
        return None
    if spec == "auto":
        return cropdetect(path, t_in, dur)
    return tuple(int(v) for v in spec.split(":"))


def first_index(t_in, fps):
    """index of the first frame ffmpeg emits after an accurate -ss t_in."""
    return int(math.ceil(t_in * fps - 1e-6))


def read_frames(path, t_in, dur, crop=None):
    """yield (src_frame, BGR uint8) for the window, decoded by ffmpeg (frame accurate)."""
    w, h, fps = probe(path)
    vf = []
    if crop:
        cw, ch, cx, cy = crop
        vf = ["-vf", f"crop={cw}:{ch}:{cx}:{cy}"]
        w, h = cw, ch
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{t_in:.6f}", "-i", path, "-t", f"{dur:.6f}",
           *vf, "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    idx = first_index(t_in, fps)
    n = w * h * 3
    try:
        while True:
            buf = p.stdout.read(n)
            if len(buf) < n:
                break
            yield idx, np.frombuffer(buf, np.uint8).reshape(h, w, 3).copy()
            idx += 1
    finally:
        p.stdout.close()
        p.wait()


def cut_flags(frames, thr=28.0):
    """True at i when frame i starts a new source shot (mean abs diff on a 240 px grey)."""
    flags = [True]
    prev = None
    for f in frames:
        g = cv2.resize(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), (240, 135), interpolation=cv2.INTER_AREA).astype(np.float32)
        if prev is not None:
            flags.append(float(np.abs(g - prev).mean()) > thr)
        prev = g
    return flags[:len(frames)]

# --------------------------------------------------------------------------- matte maths

def box(x, r):
    return cv2.boxFilter(x, -1, (2 * r + 1, 2 * r + 1), borderType=cv2.BORDER_REFLECT)


def guided(I, p, r=4, eps=1e-3):
    """He et al. guided filter (grey guide). I, p float32 0..1, same size."""
    mI, mp = box(I, r), box(p, r)
    cov = box(I * p, r) - mI * mp
    var = box(I * I, r) - mI * mI
    a = cov / (var + eps)
    b = mp - a * mI
    return box(a, r) * I + box(b, r)


def tighten(a, lo, span):
    return np.clip((a - lo) / span, 0.0, 1.0)


def temporal_median(alphas, cuts, win=3):
    """median over win neighbours inside the same source shot (never across a cut)."""
    if win <= 1:
        return alphas
    h = win // 2
    seg = np.cumsum([1 if c else 0 for c in cuts])
    out = []
    for i in range(len(alphas)):
        js = [j for j in range(i - h, i + h + 1) if 0 <= j < len(alphas) and seg[j] == seg[i]]
        if len(js) < 3:
            out.append(alphas[i])
        else:
            out.append(np.median(np.stack([alphas[j] for j in js]), axis=0).astype(np.float32))
    return out


def flow_warp(alpha, g_from, g_to):
    """warp an alpha from frame g_from to g_to (DIS optical flow on 1/2 res)."""
    s = 0.5
    a = cv2.resize(g_to, None, fx=s, fy=s)
    b = cv2.resize(g_from, None, fx=s, fy=s)
    flow = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_FAST).calc(a, b, None)
    flow = cv2.resize(flow, (g_to.shape[1], g_to.shape[0])) / s
    h, w = g_to.shape
    gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    return cv2.remap(alpha, gx + flow[..., 0], gy + flow[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

# --------------------------------------------------------------------------- inference

def rembg_masks(frames, model, max_side, every):
    from PIL import Image
    from rembg import new_session
    sess = new_session(model)
    out = {}
    todo = sorted(set(range(0, len(frames), every)) | {len(frames) - 1})
    for i in todo:
        f = frames[i]
        h, w = f.shape[:2]
        s = min(1.0, max_side / max(h, w))
        small = cv2.resize(f, (int(round(w * s)), int(round(h * s))), interpolation=cv2.INTER_AREA) if s < 1 else f
        m = sess.predict(Image.fromarray(cv2.cvtColor(small, cv2.COLOR_BGR2RGB)))[0]
        a = np.asarray(m, np.float32) / 255.0
        out[i] = cv2.resize(a, (w, h), interpolation=cv2.INTER_CUBIC).clip(0, 1)
    return out


SAM2_SCRIPT = r'''
import sys, os, numpy as np, torch
from PIL import Image
from sam2.build_sam import build_sam2_video_predictor_hf
d, out, boxs, dev = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
if dev == "auto":
    dev = "cuda" if torch.cuda.is_available() else ("mps" if torch.backends.mps.is_available() else "cpu")
pred = build_sam2_video_predictor_hf("facebook/sam2.1-hiera-small", device=dev)
os.makedirs(out, exist_ok=True)
with torch.inference_mode(), torch.autocast(dev, dtype=torch.bfloat16, enabled=dev == "cuda"):
    st = pred.init_state(video_path=d)
    pred.add_new_points_or_box(st, frame_idx=0, obj_id=1, box=np.array([float(v) for v in boxs.split(",")], np.float32))
    for fi, ids, logits in pred.propagate_in_video(st):
        p = torch.sigmoid(logits[0, 0].float()).cpu().numpy()
        Image.fromarray((p * 255).astype(np.uint8)).save(f"{out}/{fi:05d}.png")
print("sam2 device", dev)
'''


def sam2_masks(frames, first_alpha, workdir, device, python_cmd):
    """SAM 2.1 box-prompt propagation. Frames are written as temp JPEGs (a render
    product, deleted after), masks read back."""
    import shutil
    fd, md = os.path.join(workdir, "_sam2_frames"), os.path.join(workdir, "_sam2_masks")
    os.makedirs(fd, exist_ok=True)
    for i, f in enumerate(frames):
        cv2.imwrite(f"{fd}/{i:05d}.jpg", f, [cv2.IMWRITE_JPEG_QUALITY, 95])
    ys, xs = np.where(first_alpha > 0.5)
    pad = 0.03 * max(first_alpha.shape)
    bx = f"{max(0, xs.min() - pad)},{max(0, ys.min() - pad)},{min(first_alpha.shape[1] - 1, xs.max() + pad)},{min(first_alpha.shape[0] - 1, ys.max() + pad)}"
    sp = os.path.join(workdir, "_sam2_run.py")
    open(sp, "w").write(SAM2_SCRIPT)
    subprocess.run(python_cmd.split() + [sp, fd, md, bx, device], check=True)
    out = []
    for i, f in enumerate(frames):
        m = cv2.imread(f"{md}/{i:05d}.png", cv2.IMREAD_GRAYSCALE)
        out.append(cv2.resize(m, (f.shape[1], f.shape[0])).astype(np.float32) / 255.0)
    shutil.rmtree(fd); shutil.rmtree(md); os.remove(sp)
    return out

# --------------------------------------------------------------------------- outputs

def checker(h, w, s=24):
    yy, xx = np.mgrid[0:h, 0:w]
    c = (((yy // s) + (xx // s)) % 2).astype(np.float32)
    return (0.35 + 0.3 * c)[..., None] * np.ones(3, np.float32)


def make_sheet(frames, alphas, idxs, path, n=8, cols=4, tw=480):
    pick = np.linspace(0, len(frames) - 1, n).round().astype(int)
    tiles = []
    for i in pick:
        f = frames[i].astype(np.float32) / 255.0
        a = alphas[i][..., None]
        th = int(round(f.shape[0] * tw / f.shape[1]))
        comp = f * a + checker(*f.shape[:2]) * (1 - a)
        t = cv2.resize((comp * 255).astype(np.uint8), (tw, th), interpolation=cv2.INTER_AREA)
        cv2.putText(t, f"f{idxs[i]}", (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
        tiles.append(t)
    rows = [np.hstack(tiles[r * cols:(r + 1) * cols]) for r in range(math.ceil(n / cols))]
    cv2.imwrite(path, np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 90])


def flicker_stats(alphas, cuts):
    """1 - IoU between neighbours inside a shot (lower is steadier)."""
    vals = []
    for i in range(1, len(alphas)):
        if cuts[i]:
            continue
        a, b = alphas[i - 1] > 0.5, alphas[i] > 0.5
        u = np.logical_or(a, b).sum()
        if u:
            vals.append(1 - np.logical_and(a, b).sum() / u)
    return {"neighbour_1_minus_iou_mean": round(float(np.mean(vals)), 4) if vals else None,
            "neighbour_1_minus_iou_max": round(float(np.max(vals)), 4) if vals else None}


def run(args):
    t0 = time.time()
    w, h, fps = probe(args.src)
    crop = parse_crop(args.crop, args.src, args.t_in, args.dur)
    stem = os.path.splitext(os.path.basename(args.src))[0]
    od = os.path.join(args.out, stem)
    os.makedirs(od, exist_ok=True)
    pairs = list(read_frames(args.src, args.t_in, args.dur, crop))
    idxs = [p[0] for p in pairs]
    frames = [p[1] for p in pairs]
    print(f"decoded {len(frames)} frames from f{idxs[0]} ({time.time() - t0:.1f}s)", flush=True)
    cuts = cut_flags(frames)
    greys = [cv2.cvtColor(f, cv2.COLOR_BGR2GRAY) for f in frames]
    grey01 = [g.astype(np.float32) / 255.0 for g in greys]

    raw = rembg_masks(frames, args.model, args.max_side, args.every)
    print(f"{args.model}: {len(raw)} inferences ({time.time() - t0:.1f}s)", flush=True)
    alphas = []
    for i in range(len(frames)):
        if i in raw:
            alphas.append(raw[i]); continue
        # nearest inferred frame in the same shot, flow-warped
        seg = np.cumsum(cuts)
        cand = sorted((abs(j - i), j) for j in raw if seg[j] == seg[i])
        j = cand[0][1] if cand else min(raw, key=lambda j: abs(j - i))
        alphas.append(flow_warp(raw[j], greys[j], greys[i]) if cand else raw[j])

    if args.sam2 == "box":
        sam = sam2_masks(frames, alphas[0], od, args.device, args.sam2_python)
        # SAM gives the stable silhouette, isnet the soft hair edge inside a band around it
        k = int(max(3, 0.012 * h))
        ker = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * k + 1, 2 * k + 1))
        alphas = [np.maximum(np.minimum(a, cv2.dilate(s, ker)), cv2.erode(s, ker)) for a, s in zip(alphas, sam)]
        print(f"sam2 merged ({time.time() - t0:.1f}s)", flush=True)

    k1080 = h / 1080.0
    if args.refine == "guided":
        r = max(2, int(round(3 * k1080)))
        alphas = [guided(g, a, r, 2e-3).clip(0, 1) for g, a in zip(grey01, alphas)]
    alphas = temporal_median(alphas, cuts, args.temporal)
    lo, span = (float(v) for v in args.tighten.split(","))
    alphas = [tighten(a, lo, span) for a in alphas]
    if args.feather > 0:
        alphas = [cv2.GaussianBlur(a, (0, 0), args.feather * k1080) for a in alphas]

    for i, a in zip(idxs, alphas):
        cv2.imwrite(os.path.join(od, f"{i:06d}.png"), (a * 255 + 0.5).astype(np.uint8))
    ip = os.path.join(od, "index.json")
    old = json.load(open(ip)) if os.path.exists(ip) else {}
    allf = sorted(set(old.get("frames", [])) | set(idxs))
    stats = flicker_stats(alphas, cuts)
    idx = {"clip": os.path.abspath(args.src), "fps": fps, "size": [frames[0].shape[1], frames[0].shape[0]],
           "crop": list(crop) if crop else None, "frames": allf,
           "model": args.model + ("+sam2.1-small" if args.sam2 == "box" else ""),
           "params": {"max_side": args.max_side, "every": args.every, "refine": args.refine,
                      "temporal": args.temporal, "tighten": args.tighten, "feather": args.feather},
           "stats": {**old.get("stats", {}), f"{idxs[0]}-{idxs[-1]}": {**stats, "cuts": [idxs[i] for i, c in enumerate(cuts) if c][1:]}}}
    json.dump(idx, open(ip, "w"), indent=1)
    sheet = args.sheet or os.path.join(od, "sheet.jpg")
    make_sheet(frames, alphas, idxs, sheet)
    print(json.dumps({"out": od, "frames": len(idxs), "first": idxs[0], "last": idxs[-1], "sheet": sheet,
                      "flicker": stats, "seconds": round(time.time() - t0, 1)}))

# --------------------------------------------------------------------------- cache reader

_INDEX = {}


def load_matte(root, clip, src_frame, size=None):
    """matte for a source frame from the 2.2 cache: exact, else nearest cached within 2
    frames, else None. Returns float32 0..1 at cache res (or resized to size=(w,h))."""
    stem = os.path.splitext(os.path.basename(clip))[0]
    d = os.path.join(root, stem)
    if d not in _INDEX:
        ip = os.path.join(d, "index.json")
        _INDEX[d] = set(json.load(open(ip))["frames"]) if os.path.exists(ip) else set()
    have = _INDEX[d]
    for off in (0, -1, 1, -2, 2):
        if src_frame + off in have:
            m = cv2.imread(os.path.join(d, f"{src_frame + off:06d}.png"), cv2.IMREAD_GRAYSCALE)
            if m is None:
                continue
            a = m.astype(np.float32) / 255.0
            return cv2.resize(a, size, interpolation=cv2.INTER_LINEAR) if size and (a.shape[1], a.shape[0]) != tuple(size) else a
    return None

# --------------------------------------------------------------------------- plug-ins

def _rgb(e, key, default):
    c = e.get(key, default)
    return np.array([c[2], c[1], c[0]], np.float32) / 255.0  # RGB in EDL -> BGR


def _env(T, e, fade=0.08):
    t0, t1 = e.get("t0"), e.get("t1")
    v = 1.0
    if t0 is not None:
        v = min(v, max(0.0, (T - t0) / fade) if fade > 0 else 1.0)
    if t1 is not None:
        v = min(v, max(0.0, (t1 - T) / fade) if fade > 0 else 1.0)
    return min(1.0, v)


def subject_rim(T, e, ctx):
    """glowing outline from the matte edge, additive (premultiplied BGRA, alpha 0)."""
    a = ctx["matte"]() if callable(ctx.get("matte")) else None
    if a is None:
        return None
    k = ctx.get("k", a.shape[0] / 1080.0)
    wpx = max(1.0, float(e.get("width", 6)) * k)
    col = _rgb(e, "color", [190, 230, 255])
    inner = np.clip(a - cv2.GaussianBlur(a, (0, 0), wpx * 0.6), 0, 1) * 2.2
    outer = np.clip(cv2.GaussianBlur(a, (0, 0), wpx) - a, 0, 1) * 1.6
    rim = float(e.get("inner", 1.0)) * inner + float(e.get("outer", 0.7)) * outer
    s = 0.5
    small = cv2.resize(rim, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    bl = cv2.GaussianBlur(small, (0, 0), wpx * 2.5 * s) * 0.8 + cv2.GaussianBlur(small, (0, 0), wpx * 7 * s) * 0.6
    rim = rim + float(e.get("bloom", 0.8)) * cv2.resize(bl, (a.shape[1], a.shape[0]))
    g = _env(T, e) * float(e.get("intensity", 1.0))
    fl = float(e.get("flicker", 0))
    if fl:
        rng = ctx["rng"]("subject_rim") if callable(ctx.get("rng")) else np.random.default_rng(int(T * 1000))
        g *= 1 - fl * 0.6 * rng.random()
    out = np.zeros(a.shape + (4,), np.float32)
    out[..., :3] = np.clip(rim, 0, 4)[..., None] * col * g
    return out


def bg_dim(img, T, e, ctx):
    """darken, blur and desaturate everything outside the subject."""
    a = ctx["matte"]() if callable(ctx.get("matte")) else None
    if a is None:
        return img
    k = ctx.get("k", img.shape[0] / 1080.0)
    g = _env(T, e)
    f = img.astype(np.float32)
    bg = f
    b = float(e.get("blur", 6)) * k
    if b > 0.3:
        bg = cv2.GaussianBlur(bg, (0, 0), b)
    ds = float(e.get("desat", 0.5))
    if ds:
        grey = bg.mean(axis=2, keepdims=True)
        bg = bg * (1 - ds) + grey * ds
    bg = bg * (1 - float(e.get("amount", 0.45)))
    a3 = a[..., None]
    out = f * a3 + bg * (1 - a3)
    out = f * (1 - g) + out * g
    return np.clip(out, 0, 255).astype(np.uint8)


EFFECTS = {"bg_dim": bg_dim}
LAYERS = {"subject_rim": subject_rim}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src")
    ap.add_argument("--in", dest="t_in", type=float, required=True)
    ap.add_argument("--dur", type=float, required=True)
    ap.add_argument("-o", "--out", default="work/mattes")
    ap.add_argument("--model", default="isnet-anime")
    ap.add_argument("--every", type=int, default=1)
    ap.add_argument("--max-side", type=int, default=1024)
    ap.add_argument("--refine", choices=["guided", "off"], default="guided")
    ap.add_argument("--temporal", type=int, default=3)
    ap.add_argument("--tighten", default="0.15,0.7")
    ap.add_argument("--feather", type=float, default=1.5)
    ap.add_argument("--sam2", choices=["box", "off"], default="off")
    ap.add_argument("--sam2-python", default='uv run --python 3.11 --with sam-2@git+https://github.com/facebookresearch/sam2 --with pillow python')
    ap.add_argument("--device", default="auto")
    ap.add_argument("--crop", default="auto")
    ap.add_argument("--sheet")
    run(ap.parse_args())


if __name__ == "__main__":
    main()
