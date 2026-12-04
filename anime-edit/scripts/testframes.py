# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "opencv-python-headless"]
# ///
"""testframes.py - single-frame compare of a reference edit and ours (Clinjo chapter 6).

Usage
  uv run scripts/testframes.py REF.mp4 OURS.mp4 1.0 3.0 5.0 [--offset 0.0] [--width 640] -o compare.jpg
  uv run scripts/testframes.py REF.mp4 OURS.mp4 --every 1.0 -o compare.jpg     # a row per second

Each row: REF frame | OURS frame (at t + offset) | a stats line with SSIM (grey, 320 px),
mean luma, saturation, shadow tint (mean BGR of the darkest 10%) for both, and the
difference so a grade gap reads as numbers. A row turns red when SSIM < 0.5.
Prints a JSON summary too (median SSIM, rows).
"""
import argparse, json, subprocess
import numpy as np, cv2


def grab(path, t, w):
    cap = cv2.VideoCapture(path); fps = cap.get(cv2.CAP_PROP_FPS) or 60
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(np.floor(t * fps + 1e-6))); ok, f = cap.read(); cap.release()
    if not ok: return None
    return cv2.resize(f, (w, int(round(f.shape[0] * w / f.shape[1]))), interpolation=cv2.INTER_AREA)


def ssim(a, b):
    a = cv2.cvtColor(cv2.resize(a, (320, int(320 * a.shape[0] / a.shape[1]))), cv2.COLOR_BGR2GRAY).astype(np.float64)
    b = cv2.cvtColor(cv2.resize(b, (a.shape[1], a.shape[0])), cv2.COLOR_BGR2GRAY).astype(np.float64)
    C1, C2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    g = lambda x: cv2.GaussianBlur(x, (11, 11), 1.5)
    ma, mb = g(a), g(b); va, vb, cab = g(a * a) - ma * ma, g(b * b) - mb * mb, g(a * b) - ma * mb
    return float((((2 * ma * mb + C1) * (2 * cab + C2)) / ((ma * ma + mb * mb + C1) * (va + vb + C2))).mean())


def stats(img):
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV); l = hsv[..., 2].astype(np.float32)
    dark = img[l <= np.percentile(l, 10)]
    return {"luma": round(float(l.mean()), 1), "sat": round(float(hsv[..., 1].mean()), 1),
            "shadow_bgr": [int(x) for x in dark.mean(0)] if len(dark) else [0, 0, 0]}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ref"); ap.add_argument("ours"); ap.add_argument("times", nargs="*", type=float)
    ap.add_argument("--offset", type=float, default=0.0); ap.add_argument("--width", type=int, default=640)
    ap.add_argument("--every", type=float); ap.add_argument("-o", "--out", required=True)
    a = ap.parse_args()
    times = a.times
    if a.every:
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", a.ref],
                                   capture_output=True, text=True).stdout)
        times = list(np.arange(a.every / 2, dur, a.every))
    rows, res = [], []
    for t in times:
        r, o = grab(a.ref, t, a.width), grab(a.ours, t + a.offset, a.width)
        if r is None or o is None: continue
        o = cv2.resize(o, (r.shape[1], r.shape[0]))
        s = ssim(r, o); sr, so = stats(r), stats(o)
        bar = np.full((44, r.shape[1] * 2, 3), (30, 30, 30) if s >= 0.5 else (30, 30, 150), np.uint8)
        txt = (f"t={t:.2f}  SSIM {s:.3f}  luma {sr['luma']}/{so['luma']}  sat {sr['sat']}/{so['sat']}  "
               f"shadow {sr['shadow_bgr']}/{so['shadow_bgr']}")
        cv2.putText(bar, txt, (10, 29), cv2.FONT_HERSHEY_SIMPLEX, 0.62, (255, 255, 255), 1, cv2.LINE_AA)
        for img, lab in ((r, "REF"), (o, "OURS")):
            cv2.putText(img, lab, (12, 34), cv2.FONT_HERSHEY_DUPLEX, 1.0, (0, 0, 0), 5, cv2.LINE_AA)
            cv2.putText(img, lab, (12, 34), cv2.FONT_HERSHEY_DUPLEX, 1.0, (255, 255, 255), 2, cv2.LINE_AA)
        rows.append(np.vstack([np.hstack([r, o]), bar]))
        res.append({"t": round(t, 3), "ssim": round(s, 4), "ref": sr, "ours": so})
    cv2.imwrite(a.out, np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 88])
    print(json.dumps({"out": a.out, "median_ssim": round(float(np.median([x["ssim"] for x in res])), 4) if res else None, "rows": res}))


if __name__ == "__main__":
    main()
