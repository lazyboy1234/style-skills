#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "opencv-python-headless<5"]
# ///
"""Measured object tracker for anime footage.

Tracks ONE object through a frame range with real image measurements, then checks
the result against hand-inspected keyframes and an independent optical-flow pass.

Methods (pick per object in the spec):
  color     HSV threshold, connected component nearest the last position.
            Gives centre + equivalent radius. Best for a uniquely coloured blob
            (a red orb on a blue sky, a glowing eye).
  template  Normalised cross-correlation (cv2.TM_CCOEFF_NORMED) in a search
            window around the last position, multi-scale so a shrinking or
            growing object keeps locking. The template is re-seeded from the
            match each frame and blended with the seed so it cannot drift away.
  bright    Centroid of the top-percentile luminance pixels inside a window
            (a glowing hand, a light source).
Every method also runs pyramidal Lucas-Kanade flow on corner features inside the
object box; the median flow step is stored as an independent check
("flow_err_px": distance between the method step and the flow step).

Hand correction: "corrections": {"FRAME": [x, y, "why"]} overrides a frame after
measurement, and is written to the output with its reason. Frames between two
corrected/measured frames are never invented: a lost frame is marked lost.

Usage:
  track.py SPEC.json -o OUTDIR          # OUTDIR/track_<name>.json, track_plot.png, keyframes.jpg
Spec:
  {"clip": "path.mp4", "objects": [
     {"name": "red", "method": "color", "from": 85, "to": 150, "seed": [568, 510],
      "hsv_lo": [[0,90,120]], "hsv_hi": [[12,255,255]], "hsv_lo2": [[168,90,120]], "hsv_hi2": [[180,255,255]],
      "keyframes": {"120": [568, 510]}, "corrections": {}},
     {"name": "blue", "method": "template", "from": 85, "to": 150, "seed": [722, 250], "seed_r": 52, ...}]}
Paths in the spec are relative to the spec file.
"""
import argparse, json, math, os, sys
import cv2
import numpy as np


def read_frames(path, a, b):
    cap = cv2.VideoCapture(path)
    cap.set(cv2.CAP_PROP_POS_FRAMES, a)
    out = {}
    for i in range(a, b + 1):
        ok, f = cap.read()
        if not ok:
            break
        out[i] = f
    return out


def flow_step(g0, g1, cx, cy, r):
    """Median LK displacement of corner features in the object box. None if no features."""
    h, w = g0.shape
    rr = max(8, int(r * 1.2))
    x0, x1 = max(0, int(cx - rr)), min(w, int(cx + rr))
    y0, y1 = max(0, int(cy - rr)), min(h, int(cy + rr))
    mask = np.zeros_like(g0)
    mask[y0:y1, x0:x1] = 255
    pts = cv2.goodFeaturesToTrack(g0, 40, 0.01, 3, mask=mask)
    if pts is None or len(pts) < 3:
        return None
    nxt, st, _ = cv2.calcOpticalFlowPyrLK(g0, g1, pts, None, winSize=(21, 21), maxLevel=3)
    ok = st.ravel() == 1
    if ok.sum() < 3:
        return None
    d = (nxt[ok] - pts[ok]).reshape(-1, 2)
    return float(np.median(d[:, 0])), float(np.median(d[:, 1]))


def color_detect(f, o, prev):
    hsv = cv2.cvtColor(f, cv2.COLOR_BGR2HSV)
    m = np.zeros(f.shape[:2], np.uint8)
    for lo, hi in zip(o.get("hsv_lo", []) + o.get("hsv_lo2", []), o.get("hsv_hi", []) + o.get("hsv_hi2", [])):
        m |= cv2.inRange(hsv, np.array(lo, np.uint8), np.array(hi, np.uint8))
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    k = int(o.get("close_px", 7))  # join the blob across its specular highlight
    if k > 1:
        m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    n, lab, stats, cents = cv2.connectedComponentsWithStats(m)
    best, bd = None, 1e9
    gate = o.get("gate_px", 90)
    for k in range(1, n):
        area = stats[k, cv2.CC_STAT_AREA]
        if area < o.get("min_area", 12):
            continue
        d = math.hypot(cents[k][0] - prev[0], cents[k][1] - prev[1])
        if d < bd and d < gate:
            best, bd = k, d
    if best is None:
        return None
    # fill the blob (specular highlight is inside the orb but outside the hue band)
    blob = (lab == best).astype(np.uint8) * 255
    cnts, _ = cv2.findContours(blob, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    (ex, ey), er = cv2.minEnclosingCircle(max(cnts, key=cv2.contourArea))
    return float(ex), float(ey), float(er), 1.0


def template_detect(f, o, prev, state):
    g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY).astype(np.float32)
    tpl, r = state["tpl"], state["r"]
    best = None
    for s in o.get("scales", [0.9, 0.95, 1.0, 1.05]):
        rs = max(4.0, r * s)
        side = int(round(rs * 2.4)) | 1
        t = cv2.resize(tpl, (side, side), interpolation=cv2.INTER_AREA)
        win = int(max(rs * 3.0, o.get("search_px", 60)))
        x0, y0 = int(max(0, prev[0] - win)), int(max(0, prev[1] - win))
        x1, y1 = int(min(g.shape[1], prev[0] + win)), int(min(g.shape[0], prev[1] + win))
        roi = g[y0:y1, x0:x1]
        if roi.shape[0] <= side or roi.shape[1] <= side:
            continue
        res = cv2.matchTemplate(roi, t, cv2.TM_CCOEFF_NORMED)
        _, mv, _, ml = cv2.minMaxLoc(res)
        if best is None or mv > best[0]:
            best = (mv, x0 + ml[0] + side / 2.0, y0 + ml[1] + side / 2.0, rs)
    if best is None or best[0] < o.get("min_score", 0.45):
        return None
    mv, cx, cy, rs = best
    # reseed: crop at the match, blend 70/30 with the seed so the look cannot drift
    side = state["tpl"].shape[0]
    crop = cv2.getRectSubPix(g, (int(rs * 2.4) | 1, int(rs * 2.4) | 1), (cx, cy))
    crop = cv2.resize(crop, (side, side), interpolation=cv2.INTER_AREA)
    state["tpl"] = 0.7 * crop + 0.3 * state["seed_tpl"]
    state["r"] = rs
    return cx, cy, rs, float(mv)


def bright_detect(f, o, prev):
    lum = cv2.cvtColor(f, cv2.COLOR_BGR2LAB)[:, :, 0].astype(np.float32)
    win = o.get("search_px", 120)
    x0, y0 = int(max(0, prev[0] - win)), int(max(0, prev[1] - win))
    x1, y1 = int(min(lum.shape[1], prev[0] + win)), int(min(lum.shape[0], prev[1] + win))
    roi = cv2.GaussianBlur(lum[y0:y1, x0:x1], (0, 0), 3)
    thr = np.percentile(roi, o.get("percentile", 99.0))
    ys, xs = np.nonzero(roi >= thr)
    if len(xs) < 5:
        return None
    w = roi[ys, xs] - thr + 1
    cx, cy = x0 + float((xs * w).sum() / w.sum()), y0 + float((ys * w).sum() / w.sum())
    r = float(math.sqrt(len(xs) / math.pi))
    return cx, cy, r, 1.0


def track_object(clip, o):
    a, b = int(o["from"]), int(o["to"])
    frames = read_frames(clip, a, b)
    prev = tuple(o["seed"])
    state = {}
    if o["method"] == "template":
        g = cv2.cvtColor(frames[a], cv2.COLOR_BGR2GRAY).astype(np.float32)
        r = float(o["seed_r"])
        side = int(round(r * 2.4)) | 1
        state = {"tpl": cv2.getRectSubPix(g, (side, side), prev), "r": r}
        state["seed_tpl"] = state["tpl"].copy()
    rows, last_r, lost_run = [], float(o.get("seed_r", 20)), 0
    gprev = None
    for i in range(a, b + 1):
        if i not in frames:
            break
        f = frames[i]
        if o["method"] == "color":
            det = color_detect(f, o, prev)
        elif o["method"] == "template":
            det = template_detect(f, o, prev, state)
        else:
            det = bright_detect(f, o, prev)
        g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
        fl = None
        if gprev is not None and rows and rows[-1]["x"] is not None:
            fl = flow_step(gprev, g, rows[-1]["x"], rows[-1]["y"], rows[-1]["r"])
        row = {"frame": i, "x": None, "y": None, "r": None, "score": 0.0, "source": "lost", "flow_step": fl, "flow_err_px": None}
        if det is not None:
            cx, cy, r, sc = det
            row.update(x=round(cx, 2), y=round(cy, 2), r=round(r, 2), score=round(sc, 3), source=o["method"])
            if fl is not None and rows and rows[-1]["x"] is not None:
                sx, sy = cx - rows[-1]["x"], cy - rows[-1]["y"]
                row["flow_err_px"] = round(math.hypot(sx - fl[0], sy - fl[1]), 2)
            prev, last_r, lost_run = (cx, cy), r, 0
        else:
            lost_run += 1
        rows.append(row)
        gprev = g
    # hand corrections, recorded with their reason
    for k, v in (o.get("corrections") or {}).items():
        for row in rows:
            if row["frame"] == int(k):
                row.update(x=float(v[0]), y=float(v[1]), source="hand", note=v[2] if len(v) > 2 else "")
                if row["r"] is None:
                    row["r"] = last_r
    # keyframe check: hand-inspected positions vs measured
    kf = []
    for k, v in (o.get("keyframes") or {}).items():
        row = next((r for r in rows if r["frame"] == int(k)), None)
        if row and row["x"] is not None:
            kf.append({"frame": int(k), "hand": v, "measured": [row["x"], row["y"]],
                       "err_px": round(math.hypot(row["x"] - v[0], row["y"] - v[1]), 2)})
        else:
            kf.append({"frame": int(k), "hand": v, "measured": None, "err_px": None})
    fe = [r["flow_err_px"] for r in rows if r["flow_err_px"] is not None]
    summary = {"frames": len(rows), "measured": sum(r["source"] == o["method"] for r in rows),
               "hand": sum(r["source"] == "hand" for r in rows), "lost": sum(r["source"] == "lost" for r in rows),
               "flow_err_median_px": round(float(np.median(fe)), 2) if fe else None,
               "flow_err_p90_px": round(float(np.percentile(fe, 90)), 2) if fe else None,
               "keyframe_err_max_px": max([k["err_px"] for k in kf if k["err_px"] is not None], default=None)}
    return {"name": o["name"], "clip": clip, "method": o["method"], "summary": summary, "keyframes": kf, "rows": rows}


def plot(tracks, clip, out_png, bg_frame):
    """Track plot: path over a real frame + x/y/radius vs frame + per-frame flow disagreement."""
    cap = cv2.VideoCapture(clip)
    cap.set(cv2.CAP_PROP_POS_FRAMES, bg_frame)
    ok, bg = cap.read()
    bg = (bg * 0.55).astype(np.uint8)
    cols = [(60, 60, 255), (255, 200, 60), (80, 255, 120), (255, 80, 255)]
    for ti, t in enumerate(tracks):
        pts = [(r["x"], r["y"], r["source"]) for r in t["rows"] if r["x"] is not None]
        for (x0, y0, _), (x1, y1, s) in zip(pts, pts[1:]):
            cv2.line(bg, (int(x0), int(y0)), (int(x1), int(y1)), cols[ti % 4], 2, cv2.LINE_AA)
        for r in t["rows"]:
            if r["x"] is not None and r["frame"] % 10 == 0:
                cv2.circle(bg, (int(r["x"]), int(r["y"])), 4, (255, 255, 255), -1)
                cv2.putText(bg, str(r["frame"]), (int(r["x"]) + 6, int(r["y"]) - 6), 0, 0.45, (255, 255, 255), 1, cv2.LINE_AA)
            if r["source"] == "hand":
                cv2.drawMarker(bg, (int(r["x"]), int(r["y"])), (0, 255, 255), cv2.MARKER_TILTED_CROSS, 14, 2)
        cv2.putText(bg, t["name"] + " (" + t["method"] + ")", (20, 30 + 26 * ti), 0, 0.8, cols[ti % 4], 2, cv2.LINE_AA)
    # graphs
    H, W = 360, bg.shape[1]
    gimg = np.full((H, W, 3), 24, np.uint8)
    allf = [r["frame"] for t in tracks for r in t["rows"]]
    fa, fb = min(allf), max(allf)
    def X(f): return int(40 + (f - fa) / max(1, fb - fa) * (W - 60))
    panels = [("x px", "x", 0, 1280), ("y px", "y", 0, 720), ("radius px", "r", 0, 80), ("flow err px", "flow_err_px", 0, 12)]
    ph = H // 4
    for pi, (lab, key, lo, hi) in enumerate(panels):
        y0 = pi * ph
        cv2.rectangle(gimg, (40, y0 + 4), (W - 20, y0 + ph - 4), (70, 70, 70), 1)
        cv2.putText(gimg, lab, (44, y0 + 18), 0, 0.45, (200, 200, 200), 1, cv2.LINE_AA)
        for ti, t in enumerate(tracks):
            pts = [(X(r["frame"]), int(y0 + ph - 6 - (min(hi, r[key]) - lo) / (hi - lo) * (ph - 12)))
                   for r in t["rows"] if r.get(key) is not None]
            for p, q in zip(pts, pts[1:]):
                cv2.line(gimg, p, q, cols[ti % 4], 1, cv2.LINE_AA)
            for r in t["rows"]:
                if r["source"] == "lost":
                    cv2.line(gimg, (X(r["frame"]), y0 + 4), (X(r["frame"]), y0 + ph - 4), (0, 0, 160), 1)
    for f in range(fa - fa % 10 + 10, fb + 1, 10):
        cv2.putText(gimg, str(f), (X(f) - 10, H - 2), 0, 0.35, (160, 160, 160), 1)
    cv2.imwrite(out_png, np.vstack([bg, gimg]))


def keyframe_sheet(tracks, clip, out_jpg, every=10, crop=110):
    """Inspected keyframes: a crop around every measured position, crosshair on the measurement."""
    tiles = []
    cap = cv2.VideoCapture(clip)
    allf = sorted({r["frame"] for t in tracks for r in t["rows"] if r["frame"] % every == 0})
    for fi in allf:
        cap.set(cv2.CAP_PROP_POS_FRAMES, fi)
        ok, f = cap.read()
        if not ok:
            continue
        for t in tracks:
            r = next((r for r in t["rows"] if r["frame"] == fi), None)
            if not r or r["x"] is None:
                continue
            c = cv2.getRectSubPix(f, (crop * 2, crop * 2), (r["x"], r["y"]))
            c = cv2.resize(c, (180, 180))
            cv2.line(c, (90, 70), (90, 82), (0, 255, 0), 1); cv2.line(c, (90, 98), (90, 110), (0, 255, 0), 1)
            cv2.line(c, (70, 90), (82, 90), (0, 255, 0), 1); cv2.line(c, (98, 90), (110, 90), (0, 255, 0), 1)
            rr = int(r["r"] * 180 / (crop * 2)) if r["r"] else 0
            if rr: cv2.circle(c, (90, 90), rr, (0, 255, 0), 1, cv2.LINE_AA)
            cv2.putText(c, f"{t['name']} {fi} {r['source'][0]}", (4, 14), 0, 0.42, (255, 255, 255), 1, cv2.LINE_AA)
            tiles.append(c)
    cols = 8
    while len(tiles) % cols:
        tiles.append(np.zeros((180, 180, 3), np.uint8))
    cv2.imwrite(out_jpg, np.vstack([np.hstack(tiles[i:i + cols]) for i in range(0, len(tiles), cols)]), [cv2.IMWRITE_JPEG_QUALITY, 88])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("spec")
    ap.add_argument("-o", "--out", required=True)
    a = ap.parse_args()
    spec = json.load(open(a.spec))
    base = os.path.dirname(os.path.abspath(a.spec))
    clip = os.path.normpath(os.path.join(base, spec["clip"]))
    os.makedirs(a.out, exist_ok=True)
    tracks = []
    for o in spec["objects"]:
        t = track_object(clip, o)
        tracks.append(t)
        json.dump(t, open(os.path.join(a.out, f"track_{o['name']}.json"), "w"), indent=1)
        print(o["name"], json.dumps(t["summary"]), "keyframes:", [(k["frame"], k["err_px"]) for k in t["keyframes"]])
    plot(tracks, clip, os.path.join(a.out, "track_plot.png"), spec.get("plot_frame", tracks[0]["rows"][len(tracks[0]["rows"]) // 2]["frame"]))
    keyframe_sheet(tracks, clip, os.path.join(a.out, "keyframes.jpg"), spec.get("sheet_every", 10))


if __name__ == "__main__":
    main()
