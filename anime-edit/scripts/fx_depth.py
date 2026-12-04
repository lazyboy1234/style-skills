# /// script
# requires-python = ">=3.10,<3.13"
# dependencies = ["numpy", "opencv-python-headless", "pillow", "torch", "transformers", "onnxruntime"]
# ///
"""fx_depth.py - 2.5D depth parallax on a held frame (3D camera move, no 3D app).

Usage
  uv run scripts/fx_depth.py SRC.mp4 --at 75.0 --dur 2.0 --move push|orbit|dolly [--amount 0.06]
         [--matte auto|none] [--layers 3] [--fps 60] [--sheet sheet.jpg] -o parallax.mp4
  # heavy: run one heavy job at a time (inside a memory queue if you have one): uv run scripts/fx_depth.py ...

How
  - Depth Anything V2 **Small** only (Apache-2.0; Base/Large/Giant are CC BY-NC, never use
    them in a free/commercial edit). MPS on Mac, CUDA on a GPU box, else CPU. Depth is
    cached in <work>/depth/<stem>-<frame>.npy.
  - Subject layer: the isnet-anime matte (rembg's model, ~/.u2net/isnet-anime.onnx or
    ~/.cache/anime-edit/models/) when present, so hair spikes keep clean edges; else the
    nearest depth band. Remaining pixels split into mid and far by depth (2-3 layers).
  - Each layer behind another gets a Telea-inpainted plate so the revealed edge is filled,
    not smeared. Layers are warped about the subject centre with eased motion; near layers
    move more. Dolly is capped under 1/3 of the foreground distance (scale <= 1.33).
  Moves: push (all zoom in, subject most: the pop-out), orbit (lateral slide, subject one
  way, background the other), dolly (vertigo: subject fixed, background zooms out).
Plug-in contract: exports empty EFFECTS / LAYERS (offline pre-render: EDL shots can name
the output as their clip).
"""
import argparse, os, sys, time
import numpy as np, cv2

EFFECTS, LAYERS = {}, {}
HERE = os.path.dirname(os.path.abspath(__file__))


def depth_map(img_bgr, cache=None):
    if cache and os.path.exists(cache): return np.load(cache)
    import torch
    from PIL import Image
    from transformers import pipeline
    dev = "mps" if torch.backends.mps.is_available() else ("cuda" if torch.cuda.is_available() else "cpu")
    pipe = pipeline("depth-estimation", model="depth-anything/Depth-Anything-V2-Small-hf", device=dev)
    d = np.array(pipe(Image.fromarray(img_bgr[:, :, ::-1]))["predicted_depth"].squeeze().cpu().float())
    d = cv2.resize(d, (img_bgr.shape[1], img_bgr.shape[0]), interpolation=cv2.INTER_CUBIC)
    d = (d - d.min()) / (d.max() - d.min() + 1e-6)          # 1 = near
    if cache:
        os.makedirs(os.path.dirname(cache), exist_ok=True); np.save(cache, d.astype(np.float16))
    return d.astype(np.float32)


def find_isnet():
    for p in (os.environ.get("ANIME_EDIT_ISNET", ""), os.path.expanduser("~/.cache/anime-edit/models/isnet-anime.onnx"), os.path.expanduser("~/.u2net/isnet-anime.onnx")):
        if os.path.exists(p): return p
    return None


def isnet_matte(img_bgr, path):
    import onnxruntime as ort
    s = ort.InferenceSession(path, providers=["CPUExecutionProvider"])
    x = cv2.resize(img_bgr[:, :, ::-1], (1024, 1024), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0 - 0.5
    y = s.run(None, {s.get_inputs()[0].name: x.transpose(2, 0, 1)[None]})[0][0, 0]
    y = (y - y.min()) / (y.max() - y.min() + 1e-6)
    return cv2.resize(y, (img_bgr.shape[1], img_bgr.shape[0]), interpolation=cv2.INTER_LINEAR)


def guided(img, p, r=6, eps=1e-3):
    """Grey guided filter (He et al.), then a contrast snap: alpha edges follow the image."""
    I = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255; p = p.astype(np.float32)
    bf = lambda x: cv2.boxFilter(x, -1, (2 * r + 1, 2 * r + 1))
    mI, mp = bf(I), bf(p); a = (bf(I * p) - mI * mp) / (bf(I * I) - mI * mI + eps); b = mp - a * mI
    q = bf(a) * I + bf(b)
    return np.clip((q - 0.5) * 1.8 + 0.5, 0, 1)


def inpaint(img, hole, r=6):
    """Telea at half res (fast), original pixels kept outside the hole."""
    h, w = hole.shape
    small = cv2.inpaint(cv2.resize(img, (w // 2, h // 2), interpolation=cv2.INTER_AREA),
                        cv2.resize(hole, (w // 2, h // 2), interpolation=cv2.INTER_NEAREST), r, cv2.INPAINT_TELEA)
    up = cv2.resize(small, (w, h), interpolation=cv2.INTER_CUBIC)
    m = (hole > 0)[..., None]
    return np.where(m, up, img)


def warp(img, s, dx, dy, cx, cy, interp=cv2.INTER_LINEAR):
    M = np.array([[s, 0, (1 - s) * cx + dx], [0, s, (1 - s) * cy + dy]], np.float32)
    return cv2.warpAffine(img, M, (img.shape[1], img.shape[0]), flags=interp, borderMode=cv2.BORDER_REFLECT)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src"); ap.add_argument("--at", type=float, required=True); ap.add_argument("--dur", type=float, default=2.0)
    ap.add_argument("--move", default="push", choices=["push", "orbit", "dolly"]); ap.add_argument("--amount", type=float, default=0.06)
    ap.add_argument("--matte", default="auto", choices=["auto", "none"]); ap.add_argument("--layers", type=int, default=3, choices=[2, 3])
    ap.add_argument("--fps", type=float, default=60); ap.add_argument("--work", default=os.path.join(HERE, "..", "work"))
    ap.add_argument("--sheet"); ap.add_argument("-o", "--out", required=True)
    a = ap.parse_args(); t0 = time.time()
    if a.src.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):   # a still (e.g. shipped to a GPU box)
        img = cv2.imread(a.src); ok = img is not None; fi = 0
    else:
        cap = cv2.VideoCapture(a.src); sfps = cap.get(cv2.CAP_PROP_FPS); fi = int(np.floor(a.at * sfps + 1e-6))
        cap.set(cv2.CAP_PROP_POS_FRAMES, fi); ok, img = cap.read(); cap.release()
    if not ok: sys.exit("could not read frame")
    H, W = img.shape[:2]
    stem = os.path.splitext(os.path.basename(a.src))[0]
    d = depth_map(img, os.path.join(a.work, "depth", f"{stem}-{fi:06d}.npy")).astype(np.float32)
    d = cv2.bilateralFilter(d, 9, 0.1, 9)
    mp = find_isnet() if a.matte == "auto" else None
    if mp:
        near = isnet_matte(img, mp)
        near = np.clip((near - 0.15) / 0.7, 0, 1)
        # the matte can drop limbs (a raised arm); add pixels as near as the subject's body
        core = d[near > 0.6]
        if core.size:
            dq = np.percentile(core, 5)
            limb = np.clip((d - dq + 0.06) / 0.05, 0, 1)
            n_lab, lab = cv2.connectedComponents((np.maximum(near, limb) > 0.5).astype(np.uint8))
            keep_ids = set(np.unique(lab[near > 0.6])) - {0}
            limb = limb * np.isin(lab, list(keep_ids))          # only regions touching the subject
            near = np.maximum(near, limb)
    else:
        q = np.percentile(d, 72); near = np.clip((d - q) / 0.08, 0, 1)
    near = guided(img, near)       # snap the alpha to the drawn line art (no soft ghost edges)
    rest = d[near < 0.5]
    split = np.percentile(rest, 55) if len(rest) else 0.5
    mid = np.clip((d - split) / 0.06, 0, 1) * (1 - near) if a.layers == 3 else np.zeros_like(d)
    mid = cv2.GaussianBlur(mid, (0, 0), 2.0)
    k = np.ones((3, 3), np.uint8)
    hole_n = cv2.dilate((near > 0.05).astype(np.uint8) * 255, k, iterations=max(6, W // 120))
    hole_m = cv2.dilate(((mid + near) > 0.05).astype(np.uint8) * 255, k, iterations=max(6, W // 120))
    plate_mid = inpaint(img, hole_n)
    plate_far = inpaint(img, hole_m) if a.layers == 3 else plate_mid
    ys, xs = np.nonzero(near > 0.5)
    cx, cy = (float(xs.mean()), float(ys.mean())) if len(xs) else (W / 2, H / 2)
    amt = min(a.amount, 0.33)                     # dolly / push under 1/3 of foreground distance
    n = int(round(a.dur * a.fps))
    import subprocess
    pp = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
                           "-r", str(a.fps), "-i", "-", "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", a.out], stdin=subprocess.PIPE)
    keep = {}
    for i in range(n):
        u = i / max(1, n - 1); e = 1 - (1 - u) ** 3 if a.move != "orbit" else u * u * (3 - 2 * u)
        if a.move == "push":
            P = {"far": (1 + 0.02 + amt * 0.35 * e, 0, 0), "mid": (1 + 0.02 + amt * 0.65 * e, 0, 0), "near": (1 + 0.02 + amt * e, 0, 0)}
        elif a.move == "orbit":
            sx = amt * W * (e - 0.5)
            P = {"far": (1.06, -0.45 * sx, 0), "mid": (1.06, 0.1 * sx, 0), "near": (1.06, 0.6 * sx, 0)}
        else:  # dolly zoom: subject constant, background widens
            P = {"far": (1 + amt * 1.2 * (1 - e) + 0.03, 0, 0), "mid": (1 + amt * 0.6 * (1 - e) + 0.03, 0, 0), "near": (1.03, 0, 0)}
        out = warp(plate_far, *P["far"], cx, cy)
        if a.layers == 3:
            am = warp(mid, *P["mid"], cx, cy)[..., None]
            out = (out * (1 - am) + warp(plate_mid, *P["mid"], cx, cy) * am)
        an = warp(near, *P["near"], cx, cy)[..., None]
        out = np.clip(out * (1 - an) + warp(img, *P["near"], cx, cy) * an, 0, 255).astype(np.uint8)
        pp.stdin.write(out.tobytes())
        if i in (0, n // 2, n - 1): keep[i] = out
    pp.stdin.close(); pp.wait()
    print(f"{a.move} {n} frames -> {a.out} ({'isnet matte + ' if mp else ''}DA-V2-Small depth, {a.layers} layers) in {time.time() - t0:.1f}s")
    if a.sheet:
        tw = 640; th = int(tw * H / W); r = lambda x: cv2.resize(x, (tw, th), interpolation=cv2.INTER_AREA)
        dm = cv2.applyColorMap((d * 255).astype(np.uint8), cv2.COLORMAP_INFERNO)
        lay = np.zeros_like(img); lay[..., 2] = (near * 255).astype(np.uint8); lay[..., 1] = (mid * 255).astype(np.uint8); lay[..., 0] = ((1 - near - mid).clip(0, 1) * 120).astype(np.uint8)
        diff = cv2.absdiff(keep[0], keep[n - 1]); diff = cv2.convertScaleAbs(diff, alpha=3)
        top = np.hstack([r(dm), r(lay), r(plate_far)])
        bot = np.hstack([r(keep[0]), r(keep[n - 1]), r(diff)])
        for im, lab in ((top, ["depth (near=bright)", "layers R=near G=mid", "far plate (inpainted)"]),
                        (bot, ["first frame", "last frame", "first-last diff x3"])):
            for j, s in enumerate(lab):
                cv2.putText(im, s, (j * tw + 10, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 0), 4, cv2.LINE_AA)
                cv2.putText(im, s, (j * tw + 10, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2, cv2.LINE_AA)
        cv2.imwrite(a.sheet, np.vstack([top, bot]), [cv2.IMWRITE_JPEG_QUALITY, 88])


if __name__ == "__main__":
    main()
