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
  ring      Circle edge fit: searches centre and radius around the predicted position
            (last position + damped velocity) and keeps the circle whose WHOLE rim is an
            edge (30th percentile of the radial gradient over 72 rim points), so a bright
            arc or an inner highlight cannot win. Channel "gray" or "red" (red minus mean
            of green and blue). "r_prior": {"FRAME": radius} hand-measured radii
            (grid-read keyframes); the fit searches 0.9-1.1x the interpolated prior.
            Without a prior it searches 0.85-1.15x the last radius. Best for round orbs.
  bright    Centroid of the top-percentile luminance pixels inside a window
            (a glowing hand, a light source).
Every method also runs pyramidal Lucas-Kanade flow on corner features inside the
object box; the median flow step is stored as an independent check
("flow_err_px": distance between the method step and the flow step).

Optional circle refinement ("refine": {"channel": "gray"|"sat"|"red", "max_shift": 0.7}):
after the method measures a position, a Hough circle fit on that channel in a window
around it snaps the centre and radius to the round object's edge. The snap is kept
only if it moves less than max_shift * radius; rows record "refined": true/false.
Off unless the spec asks for it, so older specs give identical results (track.v1.py
is the pre-refinement copy).
Optional "smooth": N  centred moving average over N measured frames (odd N), written
to x_s / y_s / r_s so the raw measurement stays in x / y / r.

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


def refine_circle(f, o, cx, cy, r):
    ref = o.get("refine")
    if not ref:
        return None
    ch = ref.get("channel", "gray")
    if ch == "red":
        b, g, rr = cv2.split(f.astype(np.int16))
        img = np.clip(rr - (b + g) // 2 + 128, 0, 255).astype(np.uint8)
    elif ch == "sat":
        img = cv2.cvtColor(f, cv2.COLOR_BGR2HSV)[:, :, 1]
    else:
        img = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
    r = max(6.0, r)
    win = int(max(r * 2.2, 40))
    x0, y0 = int(max(0, cx - win)), int(max(0, cy - win))
    roi = cv2.GaussianBlur(img[y0:y0 + 2 * win, x0:x0 + 2 * win], (5, 5), 1.5)
    if min(roi.shape) < 16:
        return None
    cs = cv2.HoughCircles(roi, cv2.HOUGH_GRADIENT, 1.5, 6, param1=ref.get("canny", 80), param2=ref.get("votes", 16),
                          minRadius=int(r * ref.get("r_lo", 0.6)), maxRadius=int(r * ref.get("r_hi", 1.4)) + 2)
    if cs is None:
        return None
    best = min(cs[0], key=lambda c: math.hypot(c[0] + x0 - cx, c[1] + y0 - cy) + abs(c[2] - r) * 0.5)
    nx, ny, nr = float(best[0] + x0), float(best[1] + y0), float(best[2])
    if math.hypot(nx - cx, ny - cy) > ref.get("max_shift", 0.7) * r:
        return None
    return nx, ny, nr


_TH = np.linspace(0, 2 * np.pi, 72, endpoint=False)
_CO, _SI = np.cos(_TH), np.sin(_TH)


def ring_detect(f, o, prev, state, frame):
    if o.get("channel", "gray") == "red":
        b, g, rr = cv2.split(f.astype(np.float32))
        img = rr - (b + g) / 2
    else:
        img = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY).astype(np.float32)
    img = cv2.GaussianBlur(img, (0, 0), 1.2)
    gx = cv2.Sobel(img, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(img, cv2.CV_32F, 0, 1, ksize=3)
    H, W = img.shape
    prior = o.get("r_prior")
    if prior:
        ks = sorted((int(k), float(v)) for k, v in prior.items())
        r0 = float(np.interp(frame, [k for k, _ in ks], [v for _, v in ks]))
        lo, hi = 0.9, 1.1
    else:
        r0, lo, hi = state.get("r", float(o.get("seed_r", 20))), 0.85, 1.15
    px, py = prev[0] + state.get("vx", 0.0), prev[1] + state.get("vy", 0.0)
    span = o.get("span", 0.45) * r0
    step = max(1.0, r0 / 12)
    best = None
    for rr_ in np.linspace(r0 * lo, r0 * hi, 7):
        for dy in np.arange(-span, span + 0.1, step):
            for dx in np.arange(-span, span + 0.1, step):
                cx, cy = px + dx, py + dy
                xs = np.clip((cx + rr_ * _CO).astype(int), 0, W - 1)
                ys = np.clip((cy + rr_ * _SI).astype(int), 0, H - 1)
                rad = np.abs(gx[ys, xs] * _CO + gy[ys, xs] * _SI)
                sc = float(np.percentile(rad, 30)) - 0.02 * math.hypot(dx, dy)
                if best is None or sc > best[0]:
                    best = (sc, cx, cy, rr_)
    if best is None or best[0] < o.get("min_edge", 8.0):
        return None
    sc, cx, cy, rr_ = best
    state["vx"] = 0.5 * state.get("vx", 0.0) + 0.5 * (cx - prev[0])
    state["vy"] = 0.5 * state.get("vy", 0.0) + 0.5 * (cy - prev[1])
    state["r"] = rr_
    return float(cx), float(cy), float(rr_), round(sc, 2)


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
        elif o["method"] == "ring":
            det = ring_detect(f, o, prev, state, i)
        else:
            det = bright_detect(f, o, prev)
        g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
        fl = None
        if gprev is not None and rows and rows[-1]["x"] is not None:
            fl = flow_step(gprev, g, rows[-1]["x"], rows[-1]["y"], rows[-1]["r"])
        row = {"frame": i, "x": None, "y": None, "r": None, "score": 0.0, "source": "lost", "flow_step": fl, "flow_err_px": None}
        if det is not None:
            cx, cy, r, sc = det
            if o.get("refine"):
                rr_exp = r if o["method"] != "color" else max(r, last_r * 0.85)
                rf = refine_circle(f, o, cx, cy, rr_exp)
                row["refined"] = rf is not None
                if rf is not None:
                    cx, cy, r = rf
            row.update(x=round(cx, 2), y=round(cy, 2), r=round(r, 2), score=round(sc, 3), source=o["method"])
            if fl is not None and rows and rows[-1]["x"] is not None:
                sx, sy = cx - rows[-1]["x"], cy - rows[-1]["y"]
                row["flow_err_px"] = round(math.hypot(sx - fl[0], sy - fl[1]), 2)
            prev, last_r, lost_run = (cx, cy), r, 0
        else:
            lost_run += 1
        rows.append(row)
        gprev = g
    if o.get("smooth"):
        n = int(o["smooth"]) | 1
        good = [r for r in rows if r["x"] is not None]
        for i, row in enumerate(good):
            win = good[max(0, i - n // 2): i + n // 2 + 1]
            win = [w for w in win if abs(w["frame"] - row["frame"]) <= n // 2]
            row["x_s"] = round(float(np.mean([w["x"] for w in win])), 2)
            row["y_s"] = round(float(np.mean([w["y"] for w in win])), 2)
            row["r_s"] = round(float(np.mean([w["r"] for w in win])), 2)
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
