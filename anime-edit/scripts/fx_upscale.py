# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "opencv-python-headless"]
# ///
"""fx_upscale.py - clean up low-res or soft anime sources with Real-ESRGAN realesr-animevideov3.

Usage
  uv run scripts/fx_upscale.py SRC.mp4 --in 12.0 --dur 3.0 --scale 2 -o up.mp4 [--down 1920x1080]
  uv run scripts/fx_upscale.py still.png --scale 2 -o still_up.png
  # heavy: run one heavy job at a time (inside a memory queue if you have one): uv run scripts/fx_upscale.py ...

Uses the realesrgan-ncnn-vulkan binary (BSD-3, models: realesr-animevideov3 x2/x3/x4) found at
$ANIME_EDIT_ESRGAN, ~/.cache/anime-edit/realesrgan/realesrgan-ncnn-vulkan (setup.sh --extras
upscale) or PATH. --down resamples the result back to delivery size: upscale-then-downscale
gives clean lines on 720p or blurry sources without changing the edit size. No binary: Lanczos
plus a light unsharp mask (warned). Audio is not carried (it is a clip for an EDL shot).
Plug-in contract: exports empty EFFECTS / LAYERS (offline pre-render).
"""
import argparse, glob, os, shutil, subprocess, sys, tempfile, time
import numpy as np, cv2

EFFECTS, LAYERS = {}, {}


def find_bin():
    for p in [os.environ.get("ANIME_EDIT_ESRGAN"), os.path.expanduser("~/.cache/anime-edit/realesrgan/realesrgan-ncnn-vulkan"),
              shutil.which("realesrgan-ncnn-vulkan")]:
        if p and os.path.isfile(p) and os.access(p, os.X_OK): return os.path.realpath(p)
    return None


def fallback(img, s):
    up = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_LANCZOS4)
    return cv2.addWeighted(up, 1.5, cv2.GaussianBlur(up, (0, 0), 1.2), -0.5, 0)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src"); ap.add_argument("--in", dest="t_in", type=float, default=0.0); ap.add_argument("--dur", type=float)
    ap.add_argument("--scale", type=int, default=2, choices=[2, 3, 4]); ap.add_argument("--down")
    ap.add_argument("--model", default="realesr-animevideov3"); ap.add_argument("-o", "--out", required=True)
    a = ap.parse_args(); t0 = time.time(); b = find_bin()
    if not b: print("WARNING: realesrgan-ncnn-vulkan not found; Lanczos fallback (run setup.sh --extras upscale)")
    tmp = tempfile.mkdtemp(prefix="esr-", dir=os.path.dirname(os.path.abspath(a.out)))
    try:
        di, do = os.path.join(tmp, "in"), os.path.join(tmp, "out"); os.makedirs(di); os.makedirs(do)
        still = a.src.lower().endswith((".png", ".jpg", ".jpeg", ".webp"))
        fps = 60.0
        if still:
            cv2.imwrite(os.path.join(di, "00000001.png"), cv2.imread(a.src))
        else:
            cap = cv2.VideoCapture(a.src); fps = cap.get(cv2.CAP_PROP_FPS)
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(np.floor(a.t_in * fps + 1e-6)))
            n = int(round((a.dur or (cap.get(cv2.CAP_PROP_FRAME_COUNT) / fps - a.t_in)) * fps))
            for i in range(n):
                ok, f = cap.read()
                if not ok: break
                cv2.imwrite(os.path.join(di, f"{i + 1:08d}.png"), f, [cv2.IMWRITE_PNG_COMPRESSION, 1])
            cap.release()
        if b:
            mdir = os.path.join(os.path.dirname(b), "models")
            r = subprocess.run([b, "-i", di, "-o", do, "-n", a.model, "-s", str(a.scale), "-m", mdir, "-f", "png"],
                               capture_output=True, text=True)
            if r.returncode != 0: sys.exit(f"realesrgan failed: {r.stderr[-400:]}")
        else:
            for p in sorted(glob.glob(os.path.join(di, "*.png"))):
                cv2.imwrite(os.path.join(do, os.path.basename(p)), fallback(cv2.imread(p), a.scale))
        outs = sorted(glob.glob(os.path.join(do, "*.png")))
        size = tuple(int(x) for x in a.down.split("x")) if a.down else None
        rd = lambda p: (lambda im: cv2.resize(im, size, interpolation=cv2.INTER_AREA) if size else im)(cv2.imread(p))
        if still:
            cv2.imwrite(a.out, rd(outs[0]))
        else:
            first = rd(outs[0]); h, w = first.shape[:2]
            pp = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}",
                                   "-r", str(fps), "-i", "-", "-c:v", "libx264", "-crf", "15", "-pix_fmt", "yuv420p", a.out], stdin=subprocess.PIPE)
            pp.stdin.write(first.tobytes())
            for p in outs[1:]: pp.stdin.write(rd(p).tobytes())
            pp.stdin.close(); pp.wait()
        print(f"{len(outs)} frames x{a.scale} ({'esrgan ' + a.model if b else 'lanczos fallback'}) -> {a.out} in {time.time() - t0:.1f}s")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
