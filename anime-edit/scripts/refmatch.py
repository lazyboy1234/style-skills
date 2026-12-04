# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "opencv-python-headless", "librosa", "soundfile", "scipy"]
# ///
"""refmatch.py - reference-match mode (the Clinjo track.py route).

Given a reference edit (a pro fan edit you want to learn from or remake) and the
source episodes it was cut from, find for EVERY reference frame which source
frame it shows, at what crop box and zoom, and write an EDL that render_edl.py
(v4, "crop_keys") can render. Then compare single frames with testframes.py.

Usage
  uv run scripts/refmatch.py REF.mp4 --sources a.mp4 b.mp4 -o refedl.json
         [--song SONG.wav] [--work work] [--thr 0.55] [--search-window 2.0]
  uv run scripts/refmatch.py render refedl.json -o remake.mp4 [--size 1920x1080]
         (quick preview renderer: plays the collapsed shots with their crop_keys,
          no effects; use render_edl.py for the real edit)

How it works
  1. Song alignment (--song): log-mel cross-correlation of the ref audio against
     the song gives music.start (song second at ref t=0).
  2. Source bank: every source is decoded once at 12 fps to 192x108 grey and
     cached in <work>/refindex/<stem>-12fps.npy. Features are built for several
     crop candidates (zoom 1.0 / 1.25 / 1.5, left / centre / right) so zoomed
     and reframed shots still match.
  3. Each ref frame (32x18 grey + edge map, zero-mean, unit norm) is scored
     against the bank by one matrix product. Ref cuts are found by frame
     difference; inside each ref shot the source and offset are the robust
     median of the per-frame hits (the continuity prior: next ref frame = next
     source frame). Frames under --thr are src=-1 (titles, plates, overlays).
  4. Refine: per shot, the source is decoded at its native fps around the hit
     and the integer frame offset (+-8 frames) with the best mean correlation
     wins, so in-points are frame exact.
  5. Crop box: ECC affine fit (scale + translation) of the ref frame onto the
     matched source frame every 4th frame, smoothed per shot -> crop_keys
     [[shot_frame, rx0, ry0, rx1, ry1], ...] in source fractions.

Output JSON
  {"ref", "fps", "size", "music": {"file", "start"} | null,
   "frames": [{"f", "src": clip index | -1, "t": source seconds, "score", "box"}],
   "sources": [paths],
   "shots": [{"clip", "in", "dur", "speed": 1.0, "crop_keys", "score", "ref_t0"}],
   "plates": [{"ref_t0", "dur"}]}   # unmatched spans (title cards, stock overlays)
Gaps: assumes constant speed 1.0 inside a shot (speed ramps are reported as low
scores), mirrored shots are not tested, heavy colour grades lower scores (lower
--thr), and stock overlays (fire, lightning) come out as plates.
"""
import argparse, json, os, subprocess, sys
import numpy as np, cv2

BW, BH = 192, 108          # bank frame size
FW, FH = 32, 18            # feature size
BANK_FPS = 12.0


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height,r_frame_rate:format=duration", "-of", "json", path],
                         capture_output=True, text=True, check=True).stdout
    j = json.loads(out); s = j["streams"][0]; n, d = s["r_frame_rate"].split("/")
    return {"w": int(s["width"]), "h": int(s["height"]), "fps": float(n) / float(d),
            "dur": float(j["format"]["duration"])}


def decode_grey(path, w, h, fps=None, t0=None, dur=None):
    """Decode to uint8 grey frames of size w x h (optionally resampled to fps)."""
    vf = (f"fps={fps}," if fps else "") + f"scale={w}:{h}:flags=area"
    cmd = ["ffmpeg", "-nostdin", "-v", "error"]
    if t0 is not None: cmd += ["-ss", f"{max(0.0, t0):.4f}"]
    cmd += ["-i", path]
    if dur is not None: cmd += ["-t", f"{dur:.4f}"]
    cmd += ["-vf", vf, "-f", "rawvideo", "-pix_fmt", "gray", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w)


def feat(img):
    """img: uint8 grey (any size) -> unit-norm float32 vector (grey + edges)."""
    g = cv2.resize(img, (FW, FH), interpolation=cv2.INTER_AREA).astype(np.float32)
    g = cv2.GaussianBlur(g, (3, 3), 0)
    ex = cv2.Sobel(g, cv2.CV_32F, 1, 0); ey = cv2.Sobel(g, cv2.CV_32F, 0, 1)
    e = np.sqrt(ex * ex + ey * ey)
    v = []
    for a in (g, e):
        a = a.ravel() - a.mean(); a /= (np.linalg.norm(a) + 1e-6); v.append(a)
    return np.concatenate(v) / np.sqrt(2.0)


def crop_cands(ref_ar):
    """Crop boxes (source fractions) the bank is indexed with. ref_ar = ref w/h."""
    src_ar = 16 / 9
    out = []
    for z in (1.0, 1.25, 1.5):
        h = 1.0 / z
        w = min(1.0, h * ref_ar / src_ar)
        xs = [0.5] if w > 0.8 else [0.3, 0.5, 0.7]
        for cx in xs:
            x0 = min(max(cx - w / 2, 0.0), 1.0 - w); y0 = (1 - h) / 2
            out.append((x0, y0, x0 + w, y0 + h))
    return out


def crop(img, box):
    H, W = img.shape[:2]
    x0, y0, x1, y1 = [min(max(v, 0.0), 1.0) for v in box]
    X0, Y0 = min(int(round(x0 * W)), W - 2), min(int(round(y0 * H)), H - 2)
    return img[Y0:max(Y0 + 2, int(round(y1 * H))), X0:max(X0 + 2, int(round(x1 * W)))]


def build_bank(sources, work, cands):
    os.makedirs(os.path.join(work, "refindex"), exist_ok=True)
    feats, meta = [], []
    for si, p in enumerate(sources):
        cache = os.path.join(work, "refindex", os.path.splitext(os.path.basename(p))[0] + "-12fps.npy")
        if os.path.exists(cache):
            fr = np.load(cache)
        else:
            fr = decode_grey(p, BW, BH, fps=BANK_FPS); np.save(cache, fr)
        print(f"bank {os.path.basename(p)}: {len(fr)} frames at {BANK_FPS} fps", flush=True)
        for ci, b in enumerate(cands):
            F = np.stack([feat(crop(f, b)) for f in fr])
            feats.append(F)
            meta.append(np.stack([np.full(len(fr), si), np.arange(len(fr)), np.full(len(fr), ci)], 1))
    return np.concatenate(feats).astype(np.float32), np.concatenate(meta)


def ref_cuts(fr, thr=0.32):
    """Cut indices (first frame of a new shot) from 192x108 grey frames."""
    sc = [0.0]
    for p, q in zip(fr, fr[1:]):
        hp = cv2.calcHist([p], [0], None, [32], [0, 256]).ravel(); hq = cv2.calcHist([q], [0], None, [32], [0, 256]).ravel()
        hd = 0.5 * np.abs(hp / hp.sum() - hq / hq.sum()).sum()
        md = np.abs(p.astype(np.float32) - q).mean() / 60
        sc.append(0.5 * hd + 0.5 * min(md, 1.5))
    sc = np.array(sc)
    return [i for i in range(1, len(sc)) if sc[i] > thr and sc[i] >= sc[max(0, i - 2):i + 3].max()]


def song_align(ref, song, sr=22050):
    import librosa
    a, _ = librosa.load(ref, sr=sr, mono=True); b, _ = librosa.load(song, sr=sr, mono=True)
    def lm(y):
        m = np.log(librosa.feature.melspectrogram(y=y, sr=sr, n_mels=64, hop_length=256) + 1e-6)
        m = (m - m.mean(1, keepdims=True)) / (m.std(1, keepdims=True) + 1e-6); return m
    A, B = lm(a), lm(b)
    n = A.shape[1] + B.shape[1]; N = 1 << int(np.ceil(np.log2(n)))
    c = np.zeros(N)
    for k in range(A.shape[0]):
        c += np.fft.irfft(np.fft.rfft(B[k], N) * np.conj(np.fft.rfft(A[k], N)), N)
    lag = int(np.argmax(c)); lag = lag - N if lag > N // 2 else lag
    return round(lag * 256 / sr, 4), float(c.max() / (A.shape[0] * min(A.shape[1], B.shape[1])))


def ecc_box(ref_img, src_img, init_box):
    """Fit ref = crop(src, box) scaled. Returns box (fractions) or None."""
    H, W = src_img.shape; h, w = ref_img.shape
    x0, y0, x1, y1 = init_box
    # warp maps ref pixel -> src pixel: [sx 0 tx; 0 sy ty]
    M = np.array([[(x1 - x0) * W / w, 0, x0 * W], [0, (y1 - y0) * H / h, y0 * H]], np.float32)
    try:
        _, M = cv2.findTransformECC(ref_img.astype(np.float32), src_img.astype(np.float32), M, cv2.MOTION_AFFINE,
                                    (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 60, 1e-4), None, 3)
    except cv2.error:
        return None
    bx0, by0 = M[0, 2] / W, M[1, 2] / H
    bx1, by1 = (M[0, 2] + M[0, 0] * w) / W, (M[1, 2] + M[1, 1] * h) / H
    return [float(bx0), float(by0), float(bx1), float(by1)]


def match(args):
    rp = probe(args.ref); fps = args.fps_ref or rp["fps"]
    ref_ar = rp["w"] / rp["h"]
    cands = crop_cands(ref_ar)
    sp = [probe(s) for s in args.sources]
    bank, meta = build_bank(args.sources, args.work, cands)
    rfr = decode_grey(args.ref, BW, max(2, int(round(BW / ref_ar / 2)) * 2), fps=fps)
    nR = len(rfr); print(f"ref {nR} frames at {fps} fps", flush=True)
    RF = np.stack([feat(f) for f in rfr]).astype(np.float32)
    S = RF @ bank.T                                # nR x nBank
    best = S.argmax(1); bscore = S[np.arange(nR), best]
    cuts = [0] + ref_cuts(rfr) + [nR]
    src_fps = [p["fps"] for p in sp]
    # pass 1: coarse source + offset per ref segment
    segs = []
    for a, b in zip(cuts[:-1], cuts[1:]):
        idx = np.arange(a, b); good = idx[bscore[idx] >= args.thr]
        if len(good) < max(1, 0.3 * len(idx)):
            segs.append({"a": a, "b": b, "si": -1}); continue
        m = meta[best[good]]
        si = int(np.bincount(m[:, 0]).argmax()); sel = good[m[:, 0] == si]; m = meta[best[sel]]
        segs.append({"a": a, "b": b, "si": si, "ci": int(np.bincount(m[:, 2]).argmax()),
                     "off": float(np.median(m[:, 1] / BANK_FPS - sel / fps))})
    # pass 2: merge segments that continue the same source run (cuts the detector saw inside
    # a source shot: impact frames, flashes) and absorb short plates between them
    merged = []
    for s in segs:
        if merged and s["si"] >= 0:
            j = len(merged) - 1
            if merged[j]["si"] < 0 and merged[j]["b"] - merged[j]["a"] <= 6 and j > 0: j -= 1
            p = merged[j]
            if p["si"] == s["si"] and abs(p["off"] - s["off"]) < 0.15:
                p["b"] = s["b"]; del merged[j + 1:]; continue
        merged.append(dict(s))
    shots, plates, frames = [], [], [None] * nR
    for s in merged:
        a, b, si = s["a"], s["b"], s["si"]
        if si < 0:
            plates.append({"ref_t0": round(a / fps, 4), "dur": round((b - a) / fps, 4)})
            for i in range(a, b): frames[i] = {"f": int(i), "src": -1, "t": None, "score": round(float(bscore[i]), 3), "box": None}
            continue
        sf = src_fps[si]; ci = s["ci"]; t_c = s["off"] + a / fps
        # crop box via ECC on mid-res frames (every 4th ref frame), at the coarse offset
        rmid = decode_grey(args.ref, 480, max(2, int(round(480 / ref_ar / 2)) * 2), fps=fps, t0=a / fps, dur=(b - a) / fps)
        smid = decode_grey(args.sources[si], 480, 270, t0=t_c, dur=(b - a) / fps + 2 / sf)
        keys, prev = [], list(cands[ci])
        for k in sorted(set(list(range(0, b - a, 4)) + [b - a - 1])):
            j = int(round(k * sf / fps))
            if k >= len(rmid) or j >= len(smid): break
            bx = ecc_box(rmid[k], smid[j], prev)
            if bx and 0.15 < bx[2] - bx[0] <= 1.05 and bx[0] >= -0.05 and bx[2] <= 1.05:
                keys.append([k] + bx); prev = bx
        if keys:
            K = np.array(keys, float)
            for c in range(1, 5):
                col = K[:, c].copy()
                for r in range(len(K)): K[r, c] = np.median(col[max(0, r - 1):r + 2])
            keys = [[int(r[0])] + [round(float(x), 4) for x in r[1:]] for r in K]
        else:
            keys = [[0] + [round(x, 4) for x in cands[ci]]]
        K = np.array(keys, float)
        # refine the in-point at native fps with per-frame ECC crops and a finer feature
        pad = 12 / sf
        sfr = decode_grey(args.sources[si], 384, 216, t0=t_c - pad, dur=(b - a) / fps + 2 * pad + 2 / sf)
        base = max(0.0, t_c - pad); n_off = int(round((t_c - base) * sf))
        RFh = np.stack([feat(cv2.resize(rmid[min(k, len(rmid) - 1)], (192, 108))) for k in range(b - a)])
        bxk = [[float(np.interp(k, K[:, 0], K[:, c])) for c in range(1, 5)] for k in range(b - a)]
        best_d, best_s = 0, -9
        for d in range(-12, 13):
            js = n_off + d + np.round(np.arange(b - a) * sf / fps).astype(int)
            ok = np.where((js >= 0) & (js < len(sfr)))[0]
            if len(ok) < 0.6 * (b - a): continue
            ok = ok[::max(1, len(ok) // 40)]
            sc = float(np.mean([RFh[k] @ feat(crop(sfr[js[k]], bxk[k])) for k in ok]))
            if sc > best_s: best_s, best_d = sc, d
        in_f = int(round(base * sf)) + n_off + best_d
        t_in = in_f / sf
        shots.append({"clip": os.path.abspath(args.sources[si]), "in": round(t_in, 4), "dur": round((b - a) / fps, 4),
                      "speed": 1.0, "crop_keys": keys, "score": round(best_s, 3), "ref_t0": round(a / fps, 4)})
        for k in range(b - a):
            frames[a + k] = {"f": int(a + k), "src": si, "t": round(t_in + k / fps, 4),
                             "score": round(float(bscore[a + k]), 3), "box": [round(x, 4) for x in bxk[k]]}
    music = None
    if args.song:
        st, conf = song_align(args.ref, args.song)
        music = {"file": os.path.abspath(args.song), "start": st, "confidence": round(conf, 3)}
        print(f"song: ref t=0 is song t={st:.3f} s (conf {conf:.2f})")
    out = {"ref": os.path.abspath(args.ref), "fps": fps, "size": [rp["w"], rp["h"]], "music": music,
           "sources": [os.path.abspath(s) for s in args.sources], "shots": shots, "plates": plates, "frames": frames}
    with open(args.out, "w") as f: json.dump(out, f, indent=1)
    nm = sum(1 for fr in frames if fr and fr["src"] >= 0)
    print(f"{len(shots)} shots, {len(plates)} plates, {nm}/{nR} frames matched -> {args.out}")


def render(args):
    """Preview renderer: shots + crop_keys (linear), plates as black. No effects."""
    E = json.load(open(args.edl)); fps = E["fps"]
    W, H = (int(x) for x in (args.size or "x".join(map(str, E["size"]))).split("x"))
    items = sorted([("shot", s["ref_t0"], s) for s in E["shots"]] + [("plate", p["ref_t0"], p) for p in E["plates"]], key=lambda x: x[1])
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(fps),
           "-i", "-", "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", args.out]
    pp = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for kind, t0, s in items:
        n = int(round(s["dur"] * fps))
        if kind == "plate":
            for _ in range(n): pp.stdin.write(np.zeros((H, W, 3), np.uint8).tobytes())
            continue
        cap = cv2.VideoCapture(s["clip"]); sf = cap.get(cv2.CAP_PROP_FPS)
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(round(s["in"] * sf)))
        K = np.array(s["crop_keys"], float); fi = -1; img = None
        for k in range(n):
            want = int(round(k * sf / fps))
            while fi < want:
                ok, f = cap.read(); fi += 1
                if ok: img = f
            bx = [np.interp(k, K[:, 0], K[:, c]) for c in range(1, 5)]
            sh, sw = img.shape[:2]
            M = np.array([[(bx[2] - bx[0]) * sw / W, 0, bx[0] * sw], [0, (bx[3] - bx[1]) * sh / H, bx[1] * sh]], np.float32)
            out = cv2.warpAffine(img, M, (W, H), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REFLECT)
            pp.stdin.write(out.tobytes())
        cap.release()
    pp.stdin.close(); pp.wait(); print("rendered", args.out)


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "render":
        ap = argparse.ArgumentParser(prog="refmatch.py render")
        ap.add_argument("cmd"); ap.add_argument("edl"); ap.add_argument("-o", "--out", required=True); ap.add_argument("--size")
        return render(ap.parse_args())
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ref"); ap.add_argument("--sources", nargs="+", required=True)
    ap.add_argument("-o", "--out", required=True); ap.add_argument("--song")
    ap.add_argument("--work", default="work"); ap.add_argument("--fps-ref", type=float, default=None)
    ap.add_argument("--thr", type=float, default=0.55, help="min feature correlation for a frame to count as matched")
    ap.add_argument("--search-window", type=float, default=2.0, help="(reserved) seconds around the continuity prior")
    ap.add_argument("--feat", default="gray64", choices=["gray64"], help="feature type (dino: planned)")
    match(ap.parse_args())


if __name__ == "__main__":
    main()
