# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "opencv-python-headless<5", "onnxruntime", "pillow"]
# ///
"""Shot-by-shot composition and direction analysis of an edit (a reference or ours).

uv run shots.py VIDEO -o shots.json [--sheet shots.jpg] [--frames DIR] [--model anime|general]

Every frame is decoded. Per shot it measures:
  t0, t1, dur          cut times (flash frames are not cuts)
  size                 ECU / CU / MED / WIDE / EWIDE / FX  (hint: confirm on the sheet)
  eye                  where the eye lands (face centre if an anime face is found, else the subject
                       mask centroid), x and y as 0..1 of the frame, at the start, middle and end
  power                nearest composition line per axis: centre, third (1/3, 2/3) or phi (.382, .618)
  cam                  camera move fitted from optical flow: pan (frame widths a second), zoom
                       (% a second, + is push in), roll (deg a second)
  act                  the main moving thing after the camera is removed: direction and speed
And per cut: eye-trace jump (how far the eye travels from the end of one shot to the start of the
next), motion carry (does the action direction continue across the cut), zoom carry.
Subject masks come from the isnet-anime model (~/.u2net/isnet-anime.onnx); faces from
assets/lbpcascade_animeface.xml. The sheet draws thirds (white), phi lines (gold), the mask outline,
the face box, the eye point (red) and the action arrow (yellow) on each shot's middle frame.
"""
import argparse, json, math, os, subprocess
import numpy as np, cv2
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
CASCADE = os.path.join(HERE, "..", "assets", "lbpcascade_animeface.xml")
MODELS = {"anime": "~/.u2net/isnet-anime.onnx", "general": "~/.u2net/isnet-general-use.onnx"}
LINES = {"third": (1 / 3, 2 / 3), "phi": (0.382, 0.618)}


def probe(path):
    j = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                   "stream=width,height,r_frame_rate:format=duration", "-of", "json", path],
                                  capture_output=True, text=True, check=True).stdout)
    s = j["streams"][0]
    n, d = map(int, s["r_frame_rate"].split("/"))
    return s["width"], s["height"], n / d, float(j["format"]["duration"])


def stream(path, w, h, fmt="gray"):
    ch = 1 if fmt == "gray" else 3
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-i", path, "-vf", f"scale={w}:{h}", "-f", "rawvideo",
                          "-pix_fmt", fmt if fmt == "gray" else "rgb24", "-"], stdout=subprocess.PIPE)
    while True:
        b = p.stdout.read(w * h * ch)
        if len(b) < w * h * ch:
            break
        yield np.frombuffer(b, np.uint8).reshape((h, w) if ch == 1 else (h, w, 3))
    p.wait()


def hsv_hist(rgb):
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    h = cv2.calcHist([hsv], [0, 1, 2], None, [16, 4, 4], [0, 180, 0, 256, 0, 256])
    return cv2.normalize(h, h).flatten()


def detect_cuts(hd, luma, fps, thr):
    """hd[i] = histogram distance between frame i-1 and i. Returns cut frame indices and flash frames."""
    n = len(hd)
    cand = []
    for i in range(1, n):
        lo, hi = max(1, i - int(fps)), min(n, i + int(fps))
        loc = np.median(hd[lo:hi])
        if hd[i] > thr and hd[i] > 2.5 * loc + 0.05:
            cand.append(i)
    return cand


def fit_camera(flow):
    """Similarity fit u = s*x - r*y + tx, v = r*x + s*y + ty on a grid (x, y centred, in widths)."""
    h, w = flow.shape[:2]
    ys, xs = np.mgrid[0:h:4, 0:w:4]
    u = flow[0:h:4, 0:w:4, 0].ravel() / w
    v = flow[0:h:4, 0:w:4, 1].ravel() / w
    x = (xs.ravel() - w / 2) / w
    y = (ys.ravel() - h / 2) / w
    A = np.zeros((2 * len(x), 4))
    A[0::2] = np.c_[x, -y, np.ones_like(x), np.zeros_like(x)]
    A[1::2] = np.c_[y, x, np.zeros_like(x), np.ones_like(x)]
    b = np.empty(2 * len(x)); b[0::2] = u; b[1::2] = v
    sol, *_ = np.linalg.lstsq(A, b, rcond=None)
    s, r, tx, ty = sol
    pu = s * x - r * y + tx; pv = r * x + s * y + ty
    ru, rv = (u - pu).reshape(xs.shape), (v - pv).reshape(xs.shape)
    mag = np.hypot(ru, rv)
    thr = max(np.percentile(mag, 85), 0.002)
    m = mag >= thr
    act = (float(ru[m].mean()), float(rv[m].mean())) if m.sum() > 5 else (0.0, 0.0)
    return s, r, tx, ty, act, float(mag.mean())


class Subject:
    def __init__(self, model):
        import onnxruntime as ort
        path = os.path.expanduser(MODELS[model])
        self.sess = ort.InferenceSession(path, providers=["CPUExecutionProvider"])
        self.inp = self.sess.get_inputs()[0].name
        self.face = cv2.CascadeClassifier(CASCADE) if os.path.exists(CASCADE) else None

    def mask(self, rgb):
        im = cv2.resize(rgb, (1024, 1024), interpolation=cv2.INTER_AREA).astype(np.float32)
        im = im / max(im.max(), 1e-6)
        im = (im - np.array([0.485, 0.456, 0.406], np.float32)).transpose(2, 0, 1)[None]
        p = self.sess.run(None, {self.inp: im.astype(np.float32)})[0][0, 0]
        return cv2.resize(p, (rgb.shape[1], rgb.shape[0]))

    def faces(self, rgb):
        if self.face is None:
            return []
        g = cv2.equalizeHist(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY))
        m = max(24, min(rgb.shape[:2]) // 12)
        f = self.face.detectMultiScale(g, 1.1, 5, minSize=(m, m))
        return sorted([tuple(int(v) for v in r) for r in f], key=lambda r: -r[2] * r[3])


def nearest_line(v):
    best = ("centre", abs(v - 0.5))
    for name, ls in LINES.items():
        for l in ls:
            if abs(v - l) < best[1]:
                best = (name, abs(v - l))
    return best[0], round(best[1], 3)


def classify(m, faces, W, H):
    """Shot size hint from the face (preferred) or the subject mask."""
    short = min(W, H)
    b = m > 0.5
    area = float(b.mean())
    if faces:
        fx, fy, fw, fh = faces[0]
        r = fh / short
        size = "ECU" if r > 0.7 else "CU" if r > 0.3 else "MED" if r > 0.13 else "WIDE" if r > 0.05 else "EWIDE"
        return size, area, r
    if area < 0.01:
        return "FX", area, None
    ys, xs = np.where(b)
    edges = (xs.min() <= 2) + (xs.max() >= W - 3) + (ys.min() <= 2) + (ys.max() >= H - 3)
    if area > 0.5 or (edges >= 3 and area > 0.3):
        size = "ECU"
    elif area > 0.25:
        size = "CU"
    elif area > 0.09:
        size = "MED"
    elif area > 0.025:
        size = "WIDE"
    else:
        size = "EWIDE"
    return size, area, None


def eye_point(m, faces, W, H):
    if faces:
        fx, fy, fw, fh = faces[0]
        return (fx + fw / 2) / W, (fy + fh / 2) / H, "face"
    b = m > 0.5
    if b.mean() < 0.01:  # no subject: the brightest region carries the eye
        return None
    ys, xs = np.mgrid[0:H, 0:W]
    wgt = m * b
    return float((xs * wgt).sum() / wgt.sum() / W), float((ys * wgt).sum() / wgt.sum() / H), "mask"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--sheet")
    ap.add_argument("--frames", help="save each shot's middle frame here (jpg) for side-by-side sheets")
    ap.add_argument("--model", default="anime", choices=list(MODELS))
    ap.add_argument("--cut-thr", type=float, default=0.35)
    ap.add_argument("--cuts", help="comma list of cut times in s, or a render manifest.json (its 'cuts'), "
                    "instead of detection: use it on our own renders, where flashes and inverts fool the detector")
    ap.add_argument("--fast", action="store_true", help="source scan: no optical flow, subject on the middle frame only")
    a = ap.parse_args()

    W, H, fps, dur = probe(a.video)
    aw = 192 if W < H else 256
    ah = int(round(H * aw / W / 2) * 2)
    grays, hd, luma, prev = [], [0.0], [], None
    for f in stream(a.video, aw, ah, "rgb"):
        g = cv2.cvtColor(f, cv2.COLOR_RGB2GRAY)
        grays.append(g)
        luma.append(float(g.mean()) / 255)
        h = hsv_hist(f)
        if prev is not None:
            hd.append(float(cv2.compareHist(prev, h, cv2.HISTCMP_BHATTACHARYYA)))
        prev = h
    n = len(grays)
    hd = np.array(hd[:n])
    if a.cuts:
        ts = json.load(open(a.cuts))["cuts"] if a.cuts.endswith(".json") else [float(t) for t in a.cuts.split(",")]
        cuts = sorted(int(round(float(t) * fps)) for t in ts)
    else:
        cand = detect_cuts(hd, luma, fps, a.cut_thr)
        # a cut followed within 4 frames by another whose outer frames match is a flash, not a cut
        cuts, flashes, i = [], [], 0
        while i < len(cand):
            c = cand[i]
            if i + 1 < len(cand) and cand[i + 1] - c <= 4:
                c2 = cand[i + 1]
                before = cv2.calcHist([grays[c - 1]], [0], None, [32], [0, 256])
                after = cv2.calcHist([grays[c2]], [0], None, [32], [0, 256])
                same = cv2.compareHist(cv2.normalize(before, before), cv2.normalize(after, after),
                                       cv2.HISTCMP_BHATTACHARYYA) < 0.2
                if same:
                    flashes.append(c); i += 2; continue
                cuts.append(c2 if luma[c] > 0.8 else c); i += 2; continue
            cuts.append(c); i += 1
    bounds = [0] + [c for c in cuts if 0 < c < n] + [n]
    shots = [(bounds[k], bounds[k + 1]) for k in range(len(bounds) - 1) if bounds[k + 1] - bounds[k] >= 2]

    # camera and action per frame pair inside each shot
    per = {}
    for s0, s1 in shots:
        rows = []
        for i in (range(s0 + 1, s1) if not a.fast else ()):
            fl = cv2.calcOpticalFlowFarneback(grays[i - 1], grays[i], None, 0.5, 3, 15, 3, 5, 1.2, 0)
            rows.append(fit_camera(fl))
        per[(s0, s1)] = rows

    # subject on 3 frames per shot, from a mid-size decode
    need = {}
    for s0, s1 in shots:
        L = s1 - s0
        picks = (("start", s0 + min(2, L - 1)), ("mid", s0 + L // 2), ("end", s1 - 1 - min(2, L - 1)))
        if a.fast:
            picks = tuple((t, s0 + L // 2) for t in ("start", "mid", "end"))
        for tag, k in picks:
            need.setdefault(k, []).append((s0, tag))
    mw = 540 if W < H else 640
    mh = int(round(H * mw / W / 2) * 2)
    subj = Subject(a.model)
    got, mids = {}, {}
    for i, f in enumerate(stream(a.video, mw, mh, "rgb")):
        if i in need:
            m = subj.mask(f)
            fc = subj.faces(f)
            for s0, tag in need[i]:
                got[(s0, tag)] = (m, fc)
                if tag == "mid":
                    mids[s0] = f.copy()

    out = []
    for k, (s0, s1) in enumerate(shots):
        rows = per[(s0, s1)]
        arr = np.array([[r[0], r[1], r[2], r[3], r[4][0], r[4][1], r[5]] for r in rows]) if rows else np.zeros((1, 7))
        moving = arr[:, 6] > 0.0008  # skip held animation frames
        use = arr[moving] if moving.sum() else arr
        s, r, tx, ty = use[:, 0].mean(), use[:, 1].mean(), use[:, 2].mean(), use[:, 3].mean()
        q = max(1, int(round(fps * 0.25)))
        def vec(rr):
            rr = rr[rr[:, 6] > 0.0008] if (rr[:, 6] > 0.0008).sum() else rr
            v = rr[:, 4:6].mean(0) + rr[:, 2:4].mean(0)  # screen motion = action + pan
            return [round(float(v[0]) * fps, 3), round(float(v[1]) * fps, 3)], round(float(rr[:, 0].mean()) * fps * 100, 1)
        head, headz = vec(arr[:q]); tail, tailz = vec(arr[-q:])
        act = use[:, 4:6].mean(0) * fps
        m, fc = got[(s0, "mid")]
        size, area, face_r = classify(m, fc, mw, mh)
        eyes = {}
        for tag in ("start", "mid", "end"):
            mm, ff = got[(s0, tag)]
            e = eye_point(mm, ff, mw, mh)
            eyes[tag] = None if e is None else [round(e[0], 3), round(e[1], 3), e[2]]
        em = eyes["mid"]
        out.append({
            "i": k, "f0": s0, "f1": s1, "t0": round(s0 / fps, 3), "t1": round(s1 / fps, 3),
            "dur": round((s1 - s0) / fps, 3), "size": size, "subject_area": round(area, 3),
            "face_ratio": None if face_r is None else round(face_r, 3),
            "eye": eyes,
            "power_x": None if em is None else nearest_line(em[0]),
            "power_y": None if em is None else nearest_line(em[1]),
            "cam": {"pan_x": round(tx * fps, 3), "pan_y": round(ty * fps, 3),
                    "zoom_pct_s": round(s * fps * 100, 1), "roll_deg_s": round(math.degrees(r * fps), 1)},
            "act": {"dx": round(float(act[0]), 3), "dy": round(float(act[1]), 3),
                    "speed": round(float(np.hypot(*act)), 3)},
            "head_motion": head, "head_zoom": headz, "tail_motion": tail, "tail_zoom": tailz,
            "luma": round(float(np.mean(luma[s0:s1])), 3),
        })
    cuts_out = []
    for A, B in zip(out, out[1:]):
        ea, eb = A["eye"]["end"], B["eye"]["start"]
        jump = None if ea is None or eb is None else round(math.hypot(ea[0] - eb[0], (ea[1] - eb[1]) * (H / W)), 3)
        va, vb = np.array(A["tail_motion"]), np.array(B["head_motion"])
        na, nb = np.linalg.norm(va), np.linalg.norm(vb)
        carry = None if na < 0.15 or nb < 0.15 else round(float(va @ vb / na / nb), 2)
        cuts_out.append({"t": B["t0"], "from": A["i"], "to": B["i"], "eye_jump": jump, "motion_carry": carry,
                         "zoom_carry": [A["tail_zoom"], B["head_zoom"]], "sizes": [A["size"], B["size"]]})
    sizes = {}
    for s in out:
        sizes[s["size"]] = sizes.get(s["size"], 0) + s["dur"]
    tot = sum(sizes.values()) or 1
    ex = [s["eye"]["mid"][0] for s in out if s["eye"]["mid"]]
    summ = {
        "video": a.video, "fps": fps, "w": W, "h": H, "dur": round(n / fps, 3), "shots": len(out),
        "avg_shot": round(n / fps / max(1, len(out)), 3),
        "size_mix_time_pct": {k: round(v / tot * 100) for k, v in sorted(sizes.items())},
        "size_mix_count": {k: sum(1 for s in out if s["size"] == k) for k in sizes},
        "eye_x_off_centre_mean": round(float(np.mean([abs(x - 0.5) for x in ex])), 3) if ex else None,
        "eye_on_power_line_pct": round(100 * np.mean([s["power_x"][0] != "centre" and s["power_x"][1] < 0.06
                                                       for s in out if s["power_x"]]), 1) if ex else None,
        "eye_jump_median": float(np.median([c["eye_jump"] for c in cuts_out if c["eye_jump"] is not None]))
        if any(c["eye_jump"] is not None for c in cuts_out) else None,
        "motion_carry_pct": round(100 * np.mean([c["motion_carry"] > 0.5 for c in cuts_out
                                                  if c["motion_carry"] is not None]), 1)
        if any(c["motion_carry"] is not None for c in cuts_out) else None,
        "shots_with_cam_move_pct": round(100 * np.mean([abs(s["cam"]["zoom_pct_s"]) > 4 or
                                                        math.hypot(s["cam"]["pan_x"], s["cam"]["pan_y"]) > 0.06 or
                                                        abs(s["cam"]["roll_deg_s"]) > 4 for s in out]), 1),
    }
    json.dump({"summary": summ, "shots": out, "cuts": cuts_out}, open(a.out, "w"), indent=1)
    print(json.dumps(summ, indent=1))

    if a.frames:
        os.makedirs(a.frames, exist_ok=True)
        for s in out:
            Image.fromarray(mids[s["f0"]]).save(os.path.join(a.frames, f"shot{s['i']:03d}_{s['t0']:.2f}.jpg"), quality=85)
    if a.sheet:
        tw = 270 if W < H else 360
        th = int(tw * mh / mw)
        cols = 8 if W < H else 6
        rows = math.ceil(len(out) / cols)
        sheet = Image.new("RGB", (cols * (tw + 4), rows * (th + 4)), (40, 40, 40))
        try:
            font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial Bold.ttf", 15)
        except OSError:
            font = ImageFont.load_default()
        for s in out:
            f = mids[s["f0"]]
            m, fc = got[(s["f0"], "mid")]
            im = Image.fromarray(f).convert("RGB")
            d = ImageDraw.Draw(im, "RGBA")
            for l in LINES["third"]:
                d.line([(l * mw, 0), (l * mw, mh)], fill=(255, 255, 255, 110), width=2)
                d.line([(0, l * mh), (mw, l * mh)], fill=(255, 255, 255, 110), width=2)
            for l in LINES["phi"]:
                d.line([(l * mw, 0), (l * mw, mh)], fill=(255, 200, 0, 110), width=2)
                d.line([(0, l * mh), (mw, l * mh)], fill=(255, 200, 0, 110), width=2)
            cs, _ = cv2.findContours(((m > 0.5) * 255).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            for c in cs:
                if cv2.contourArea(c) > mw * mh * 0.003:
                    d.line([tuple(p[0]) for p in c] + [tuple(c[0][0])], fill=(0, 255, 120, 200), width=3)
            for (fx, fy, fw, fh) in fc[:1]:
                d.rectangle([fx, fy, fx + fw, fy + fh], outline=(0, 220, 255, 255), width=3)
            e = s["eye"]["mid"]
            if e:
                x, y = e[0] * mw, e[1] * mh
                d.ellipse([x - 12, y - 12, x + 12, y + 12], fill=(255, 30, 30, 230))
                dx, dy = s["act"]["dx"], s["act"]["dy"]
                L = math.hypot(dx, dy)
                if L > 0.05:
                    k = min(mw * 0.3, 60 + L * 200) / L
                    d.line([(x, y), (x + dx * k, y + dy * k)], fill=(255, 240, 0, 255), width=6)
            im = im.resize((tw, th))
            d = ImageDraw.Draw(im)
            z = s["cam"]["zoom_pct_s"]
            lab = f"#{s['i']} {s['t0']:.2f}s {s['size']}"
            lab2 = f"{s['dur']:.2f}s z{z:+.0f}%/s p{s['cam']['pan_x']:+.2f},{s['cam']['pan_y']:+.2f}"
            d.rectangle([0, 0, tw, 38], fill=(0, 0, 0))
            d.text((4, 2), lab, font=font, fill=(255, 230, 0))
            d.text((4, 19), lab2, font=font, fill=(200, 200, 200))
            sheet.paste(im, ((s["i"] % cols) * (tw + 4), (s["i"] // cols) * (th + 4)))
        sheet.save(a.sheet, quality=88)


if __name__ == "__main__":
    main()
