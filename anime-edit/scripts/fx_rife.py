# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "opencv-python-headless"]
# ///
"""fx_rife.py - shot-split RIFE slow motion (the Twixtor look) with no ghosting across cuts.

Usage
  uv run scripts/fx_rife.py SRC.mp4 --in 39.33 --dur 2.0 --factor 4 -o slow.mp4
         [--blur 0] [--model rife-v4.26] [--height 1080] [--no-dedupe] [--sheet sheet.jpg]
  # heavy: run one heavy job at a time (inside a memory queue if you have one): uv run scripts/fx_rife.py ...

What it does
  1. Decodes the span at native fps (240 px grey copy for analysis).
  2. Splits at source cuts (histogram + pixel difference) AND at smear frames (240 px grey
     mean difference > 25: impact frames, smears, flashes). RIFE never sees a pair that
     straddles a split, so there is no ghosted cross-dissolve; the split frames are held.
  3. Dedupes held drawings (anime animates on 2s and 3s: identical frames make RIFE output
     stutter), interpolates each run alone with rife-ncnn-vulkan (MoltenVK on Mac, Vulkan on
     Linux/Windows) to factor x the run's frame count, joins.
  4. --blur N renders N x more in-betweens and averages each group of N: real motion blur.
  Output plays at the source fps, so --factor 4 is 4x slow motion. EDL shots can name the
  result as their clip ("clip": "slow.mp4").
Binary lookup: $ANIME_EDIT_RIFE, ~/.cache/anime-edit/rife/rife-ncnn-vulkan (setup.sh --extras
rife), PATH, then the repo dev copy work/toolkit/bin/rife-dl/<os>/. No binary: frame blending
fallback (soft, but no crash) and a warning.
Plug-in contract: exports empty EFFECTS / LAYERS (this is an offline pre-render step).
"""
import argparse, glob, os, shutil, subprocess, sys, tempfile, time
import numpy as np, cv2

EFFECTS, LAYERS = {}, {}
HERE = os.path.dirname(os.path.abspath(__file__))


def find_rife():
    osn = "macos" if sys.platform == "darwin" else ("windows" if os.name == "nt" else "ubuntu")
    for p in [os.environ.get("ANIME_EDIT_RIFE"), os.path.expanduser("~/.cache/anime-edit/rife/rife-ncnn-vulkan"),
              shutil.which("rife-ncnn-vulkan"), os.path.join(HERE, "..", "work", "toolkit", "bin", "rife-dl", osn, "rife-ncnn-vulkan")]:
        if p and os.path.isfile(p) and os.access(p, os.X_OK):
            return os.path.realpath(p)
    return None


def analyse(small):
    """small: list of 240 px grey float32 frames. Returns (split_before set, dup flags)."""
    split, dup = set(), [False] * len(small)
    for i in range(1, len(small)):
        a, b = small[i - 1], small[i]
        md = float(np.abs(a - b).mean())
        ha = np.histogram(a, 32, (0, 256))[0] / a.size; hb = np.histogram(b, 32, (0, 256))[0] / b.size
        hd = 0.5 * np.abs(ha - hb).sum()
        if md > 25 or (0.5 * hd + 0.5 * min(md / 80, 1.5)) > 0.35:
            split.add(i)
        elif md < 0.8:
            dup[i] = True
    return split, dup


def rife_run(binary, model, frames_in, n_out, tmp):
    """Interpolate a list of BGR frames to n_out evenly timed frames with RIFE (dir mode)."""
    if len(frames_in) == 1 or n_out <= len(frames_in):
        idx = np.linspace(0, len(frames_in) - 1, n_out).round().astype(int)
        return [frames_in[i] for i in idx]
    di, do = os.path.join(tmp, "in"), os.path.join(tmp, "out")
    for d in (di, do):
        shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
    for i, f in enumerate(frames_in):
        cv2.imwrite(os.path.join(di, f"{i + 1:08d}.png"), f, [cv2.IMWRITE_PNG_COMPRESSION, 1])
    mdir = os.path.join(os.path.dirname(binary), model)
    r = subprocess.run([binary, "-i", di, "-o", do, "-m", mdir, "-n", str(n_out), "-f", "%08d.png"],
                       capture_output=True, text=True)
    outs = sorted(glob.glob(os.path.join(do, "*.png")))
    if r.returncode != 0 or len(outs) < n_out:
        raise RuntimeError(f"rife failed ({r.returncode}): {r.stderr[-400:]}")
    return [cv2.imread(p) for p in outs[:n_out]]


def blend_run(frames_in, n_out):
    if len(frames_in) == 1: return frames_in * n_out
    out = []
    for k in range(n_out):
        x = k * (len(frames_in) - 1) / max(1, n_out - 1); i = min(int(x), len(frames_in) - 2); u = x - i
        out.append(cv2.addWeighted(frames_in[i], 1 - u, frames_in[i + 1], u, 0))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src"); ap.add_argument("--in", dest="t_in", type=float, required=True)
    ap.add_argument("--dur", type=float, required=True); ap.add_argument("--factor", type=float, default=4)
    ap.add_argument("--blur", type=int, default=0, help="average N in-betweens per output frame (motion blur)")
    ap.add_argument("--model", default="rife-v4.26"); ap.add_argument("--height", type=int, default=0)
    ap.add_argument("--no-dedupe", action="store_true"); ap.add_argument("--sheet")
    ap.add_argument("--crf", type=int, default=16); ap.add_argument("-o", "--out", required=True)
    a = ap.parse_args(); t0 = time.time()
    cap = cv2.VideoCapture(a.src); fps = cap.get(cv2.CAP_PROP_FPS)
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(np.floor(a.t_in * fps + 1e-6)))
    frames = []
    for _ in range(int(round(a.dur * fps))):
        ok, f = cap.read()
        if not ok: break
        if a.height and f.shape[0] != a.height:
            f = cv2.resize(f, (int(round(f.shape[1] * a.height / f.shape[0] / 2)) * 2, a.height), interpolation=cv2.INTER_AREA)
        frames.append(f)
    cap.release()
    small = [cv2.cvtColor(cv2.resize(f, (240, int(240 * f.shape[0] / f.shape[1]))), cv2.COLOR_BGR2GRAY).astype(np.float32) for f in frames]
    split, dup = analyse(small)
    bounds = [0] + sorted(split) + [len(frames)]
    binary = find_rife()
    if not binary: print("WARNING: rife-ncnn-vulkan not found; using frame blending (run setup.sh --extras rife)")
    sub = max(1, a.blur) if a.blur > 1 else 1
    tmp = tempfile.mkdtemp(prefix="rife-", dir=os.path.dirname(os.path.abspath(a.out)))
    h, w = frames[0].shape[:2]
    pp = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}",
                           "-r", str(fps), "-i", "-", "-c:v", "libx264", "-crf", str(a.crf), "-pix_fmt", "yuv420p", a.out], stdin=subprocess.PIPE)
    thumbs, marks, n_total = [], [], 0   # stream frames to ffmpeg; keep 320 px thumbs for the sheet
    try:
        for r0, r1 in zip(bounds[:-1], bounds[1:]):
            run = list(range(r0, r1))
            keep = run if a.no_dedupe else [i for i in run if i == r0 or not dup[i]]
            n_out = max(1, int(round((r1 - r0) * a.factor))) * sub
            src = [frames[i] for i in keep]
            res = rife_run(binary, a.model, src, n_out, tmp) if binary else blend_run(src, n_out)
            if sub > 1:
                res = [np.mean(np.stack(res[k:k + sub]).astype(np.float32), 0).astype(np.uint8) for k in range(0, len(res), sub)]
            marks.append(n_total); n_total += len(res)
            for f in res:
                pp.stdin.write(f.tobytes())
                if a.sheet: thumbs.append(cv2.resize(f, (320, int(320 * h / w)), interpolation=cv2.INTER_AREA))
            print(f"run {r0}-{r1}: {len(run)} src, {len(keep)} drawings -> {len(res)} frames", flush=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    pp.stdin.close(); pp.wait()
    print(f"{len(frames)} src frames, splits at {sorted(split)} -> {n_total} frames {a.out} in {time.time() - t0:.0f}s"
          f" ({'rife ' + a.model if binary else 'blend fallback'})")
    if a.sheet:  # 8 consecutive output frames across each split (ghosting check)
        rows = []
        for m in marks[1:] or [n_total // 2]:
            seq = [thumbs[min(max(0, m + d), n_total - 1)].copy() for d in range(-4, 4)]
            for k, s in enumerate(seq):
                cv2.putText(s, f"{m - 4 + k}", (6, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 2)
            rows.append(np.hstack(seq))
        cv2.imwrite(a.sheet, np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 85])


if __name__ == "__main__":
    main()
