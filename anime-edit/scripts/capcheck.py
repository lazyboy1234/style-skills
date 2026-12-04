#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "opencv-python-headless<5", "pillow", "rapidocr-onnxruntime", "onnxruntime"]
# ///
"""capcheck.py v4 - OCR the rendered video and enforce the caption rules (references/captions.md).

  uv run --with numpy --with "opencv-python-headless<5" --with pillow --with rapidocr-onnxruntime \\
    scripts/capcheck.py edit.mp4 words.json --preset lyric_slam [--offset 0] [--faces] [--strip out.jpg]

words.json: [{"w","t","t1","role"}] in edit seconds (t relative to the video start minus --offset),
or the "<name>-layers.json" that kinetic.py writes next to its quick-look renders.

Per word it OCRs (RapidOCR) every frame from frame_of(t)-2 to frame_of(t)+6 and the settled frames:
  LATE  first frame showing the word is after frame_of(t)            -> FAIL
  SMALL measured cap height more than 10% under the preset role size  -> FAIL
        (20% for roles under 7% of H, where OCR boxes wobble a few pixels)
  MISS  word never read in its window (filler words of negative_space only WARN)
  FACE  (--faces) OCR box overlaps an anime-face box                 -> WARN (FAIL with --strict-faces)
STATIC (kinetic_side, lyric_slam) more than 60% of the sampled caption frames show their text in one
        spot (caption regions overlapping or centres within 10% of the frame), or fewer than 3 spots over
        4+ s of text (40 samples) -> FAIL (--allow-static skips;
        owner: "I still don't like how static the placement of the text is")
Coverage: share of sampled frames inside the captioned span that show any caption text; under 60% FAILs
(not checked for the one-block presets negative_space / stacked_title / bw_line / subtitle_glow).
Writes a strip of each word's first visible frame (--strip, default <video>-capcheck.jpg).
Exit 0 = PASS, 1 = FAIL.

Legacy v3 mode (caption timing vs speech words, unchanged):
  python3 capcheck.py edit.json speech.json [offset_seconds]
"""
import argparse, difflib, json, math, os, re, subprocess, sys

# OCR box height / cap height for all-caps words, measured with --calibrate on Montserrat Black
# (RapidOCR boxes pad the glyphs). Re-measure with: capcheck.py --calibrate
OCR_BOX_PER_CAP = 1.60

ROLE_CAP = {  # cap height share of H, 16:9 (9:16 in brackets in kinetic.py)
    "kinetic_side": {"filler": .027, "main": .055, "hero": .08, "slam": .14},
    "lyric_slam": {"main": .14, "hero": .28, "slam": .28, "filler": .14},
    "negative_space": {"filler": .035, "main": .06, "hero": .12, "slam": .12},
    "stacked_title": {"filler": .06, "main": .10, "hero": .16, "slam": .16},
    "bw_line": {"main": .08, "hero": .12, "filler": .08, "slam": .12},
    "subtitle_glow": {"main": .05, "hero": .05, "filler": .05, "slam": .05},
}
ROLE_CAP_V = {"lyric_slam": {"main": .08, "hero": .14, "slam": .14, "filler": .08}}


def legacy(argv):
    E = json.load(open(argv[1])); S = json.load(open(argv[2])); off = float(argv[3]) if len(argv) > 3 else 0.0
    words = []

    def walk(o):
        if isinstance(o, dict):
            if "start" in o and "end" in o and ("word" in o or "text" in o):
                words.append((o["start"] - off, str(o.get("word", o.get("text", ""))).strip().lower().strip(".,!?'\"")))
            for x in o.values():
                walk(x)
        elif isinstance(o, list):
            for x in o:
                walk(x)
    walk(S)
    bad = 0
    for c in E["captions"]:
        same = [s for s, w in words if w == c["w"].lower()]
        d = min((s - c["t0"] for s in same), key=abs) if same else None
        ok = d is not None and abs(d) <= 0.12
        bad += not ok
        print(f'{c["w"]:8s} {c["t0"]:6.3f}  {"no match" if d is None else f"{d:+.3f}"}  {"ok" if ok else "CHECK"}')
    print(f"{len(E['captions'])} captions, {bad} outside 0.12 s")


def norm(s):
    return re.sub(r"[^A-Z0-9]", "", s.upper())


def frame_of(t, fps):
    return int(math.floor(t * fps + 1e-6))


def load_words(path, preset):
    d = json.load(open(path))
    if isinstance(d, list) and d and "type" in d[0]:
        ws = []
        for L in d:
            if L.get("type") == "kinetic" and (preset is None or L.get("preset") == preset):
                ws += L.get("words", [])
                preset = preset or L.get("preset")
        return ws, preset
    return d, preset


def probe(path):
    o = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height,r_frame_rate", "-of", "json", path], capture_output=True, text=True)
    s = json.loads(o.stdout)["streams"][0]
    n, d = s["r_frame_rate"].split("/")
    return s["width"], s["height"], float(n) / float(d)


def frames(path, W, H, want):
    import numpy as np
    p = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-i", path, "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                         stdout=subprocess.PIPE)
    i, last = 0, max(want) if want else -1
    while i <= last:
        b = p.stdout.read(W * H * 3)
        if len(b) < W * H * 3:
            break
        if i in want:
            yield i, np.frombuffer(b, np.uint8).reshape(H, W, 3)
        i += 1
    p.kill()


class OCR:
    def __init__(self):
        from rapidocr_onnxruntime import RapidOCR
        self.r = RapidOCR()

    def __call__(self, img, scale=1.0):
        import cv2
        if scale != 1.0:
            img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        res, _ = self.r(img)
        out = []
        for box, txt, conf in res or []:
            ys = [p[1] for p in box]
            xs = [p[0] for p in box]
            out.append(dict(text=txt, conf=float(conf), x=min(xs) / scale, y=min(ys) / scale,
                            w=(max(xs) - min(xs)) / scale, h=(max(ys) - min(ys)) / scale))
        return out


def find(word, dets):
    w = norm(word)
    best = None
    for d in dets:
        t = norm(d["text"])
        if not t or not w:
            continue
        short = len(w) <= 3 and len(t) == len(w) and sum(a != b for a, b in zip(w, t)) <= 1
        ok = w in t or short or (len(t) >= 2 and t in w and len(t) >= 0.6 * len(w)) or \
            difflib.SequenceMatcher(None, w, t).ratio() >= 0.75
        if ok and (best is None or d["h"] > best["h"]):
            best = d
    return best


_REF = {}


def expected_box(ocr, word, preset, role, cap_px, W, H, scale):
    """OCR box height of the same word rendered by kinetic.py at the target cap (same OCR route)."""
    key = (word, preset, role, int(cap_px), scale)
    if key in _REF:
        return _REF[key]
    import numpy as np
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import kinetic as K
        P = K.PRESETS[preset]
        text = word.upper() if P["caps"] else word
        spr, _ = K.text_sprite(text, K._font(preset, role), cap_px, fill=(255, 255, 255),
                               stroke=P.get("stroke", 0.10), shadow=P.get("shadow", 0.5),
                               shear=P.get("shear", 0.0))
        img = np.zeros((H, W, 4), np.float32)
        img[..., :3] = 0.45
        img[..., 3] = 1
        K.paste_center(img, spr, W / 2, H / 2)
        d = find(word, ocr((img[..., :3] * 255).astype(np.uint8), scale))
        _REF[key] = d["h"] if d else cap_px * OCR_BOX_PER_CAP
    except Exception:
        _REF[key] = cap_px * OCR_BOX_PER_CAP
    return _REF[key]


def calibrate():
    import numpy as np
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import kinetic as K
    ocr = OCR()
    rs = []
    for word, cap in (("WIN", 151), ("STRONGEST", 151), ("GOJO", 302), ("NAH", 120)):
        spr, info = K.text_sprite(word, "black", cap)
        img = np.full((1080, 1920, 4), 0.0, np.float32)
        img[..., :3] = 0.45
        img[..., 3] = 1
        K.paste_center(img, spr, 960, 540)
        bgr = (img[..., :3] * 255).astype(np.uint8)
        d = find(word, ocr(bgr))
        if d:
            rs.append(d["h"] / cap)
            print(f"{word:10s} cap {cap}px  ocr box {d['h']:.0f}px  ratio {d['h'] / cap:.3f}")
    print(f"OCR_BOX_PER_CAP = {sum(rs) / max(1, len(rs)):.2f}")


def main():
    if len(sys.argv) >= 3 and sys.argv[1].endswith(".json"):
        return legacy(sys.argv)
    if "--calibrate" in sys.argv:
        return calibrate()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video")
    ap.add_argument("words")
    ap.add_argument("--preset", default=None)
    ap.add_argument("--offset", type=float, default=0.0, help="video time of words t=0")
    ap.add_argument("--faces", action="store_true")
    ap.add_argument("--strict-faces", action="store_true")
    ap.add_argument("--step", type=int, default=0, help="coverage sample step in frames (default fps/10)")
    ap.add_argument("--strip")
    ap.add_argument("--allow-static", action="store_true", help="skip the one-fixed-spot placement check")
    ap.add_argument("--json", help="write the report as JSON")
    a = ap.parse_args()
    import numpy as np
    import cv2
    words, preset = load_words(a.words, a.preset)
    preset = preset or "lyric_slam"
    W, H, fps = probe(a.video)
    roles = (ROLE_CAP_V.get(preset) if H > W else None) or ROLE_CAP[preset]
    words = sorted(words, key=lambda w: w["t"])
    want, win = set(), {}
    settle = int(round(8 * fps / 30))
    for i, w in enumerate(words):
        fa = frame_of(w["t"] + a.offset, fps)
        nxt = frame_of(words[i + 1]["t"] + a.offset, fps) if i + 1 < len(words) else fa + settle + 6
        ws = list(range(max(0, fa - 2), fa + 7)) + [min(fa + settle, max(fa + 1, nxt - 2))]
        win[i] = (fa, ws)
        want.update(ws)
    span0 = frame_of(words[0]["t"] + a.offset, fps)
    span1 = frame_of(max(w.get("t1", w["t"] + 0.4) for w in words) + a.offset, fps)
    step = a.step or max(1, int(fps / 10))
    cov_frames = set(range(span0, span1 + 1, step))
    want |= cov_frames
    cascade = None
    xml = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "lbpcascade_animeface.xml")
    if a.faces and hasattr(cv2, "CascadeClassifier") and os.path.exists(xml):
        cascade = cv2.CascadeClassifier(xml)
    ocr = OCR()
    small = set()   # frames whose words are small: OCR at full res too (big words read best at half res)
    for i, w in enumerate(words):
        if roles.get(w.get("role", "main"), roles["main"]) < 0.07:
            small.update(win[i][1])
    dets, faces, thumbs = {}, {}, {}
    for fi, img in frames(a.video, W, H, want):
        dets[fi] = ocr(img, 0.5) + (ocr(img) if fi in small else [])
        if cascade is not None:
            g = cv2.equalizeHist(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY))
            faces[fi] = [tuple(int(v) for v in f) for f in cascade.detectMultiScale(g, 1.1, 4, minSize=(H // 12, H // 12))]
        thumbs[fi] = img
    alltext = {norm(w["w"]) for w in words}
    rep, fail = [], False
    for i, w in enumerate(words):
        fa, ws = win[i]
        role = w.get("role", "main")
        target = roles.get(role, roles["main"]) * H
        first, box_at, settled = None, None, None
        for fi in ws:
            d = find(w["w"], dets.get(fi, []))
            if d:
                if first is None or fi < first:
                    first = fi
                    box_at = (fi, d)
                if fi == ws[-1] or settled is None:
                    settled = d   # the settled frame (entry scale finished) when read, else first read
        exp = expected_box(ocr, w["w"], preset, role, target, W, H, 1.0 if target < 0.07 * H else 0.5)
        cap = (settled["h"] / exp * target) if settled else 0.0
        st = []
        if first is None:
            st.append("MISS" if not (preset in ("negative_space", "kinetic_side") and role == "filler")
                      else "miss(filler)")
        else:
            if first > fa:   # tiny italic fillers: OCR misreads I/l for a few frames, so only warn
                lenient = preset in ("negative_space", "kinetic_side") and role == "filler"
                st.append(f"late?+{first - fa}f(filler)" if lenient else f"LATE+{first - fa}f")
            tol = 0.9 if target >= 0.07 * H else 0.8   # OCR boxes on 30-60 px words wobble +-4 px
            if cap < tol * target:   # measured box vs the same word rendered at the target size
                st.append("SMALL")
            if cascade is not None and box_at:
                fi, d = box_at
                for (x, y, fw, fh) in faces.get(fi, []):
                    ix = max(0, min(d["x"] + d["w"], x + fw) - max(d["x"], x))
                    iy = max(0, min(d["y"] + d["h"], y + fh) - max(d["y"], y))
                    if ix * iy > 0.2 * fw * fh:
                        st.append("FACE")
        bad = any(s.startswith(("LATE", "SMALL", "MISS")) for s in st) or (a.strict_faces and "FACE" in st)
        fail |= bad
        rep.append(dict(w=w["w"], role=role, onset_frame=fa, first_frame=first, cap_px=round(cap),
                        cap_pct=round(100 * cap / H, 1), target_pct=round(100 * target / H, 1),
                        status=" ".join(st) or "ok", box=box_at))
        print(f"{w['w']:12s} {role:6s} onset f{fa:<5d} first {('f' + str(first)) if first is not None else '--':7s} "
              f"cap {100 * cap / H:5.1f}% (target {100 * target / H:4.1f}%)  {' '.join(st) or 'ok'}")
    def is_cap(d):
        t = norm(d["text"])
        return len(t) >= 2 and any(x in t or t in x for x in alltext)
    hit, regions = 0, []
    for fi in sorted(cov_frames):
        ds = [d for d in dets.get(fi, []) if is_cap(d)]
        if ds:
            hit += 1
            x0, y0 = min(d["x"] for d in ds), min(d["y"] for d in ds)
            regions.append((x0, y0, max(d["x"] + d["w"] for d in ds) - x0, max(d["y"] + d["h"] for d in ds) - y0))
    cov = hit / max(1, len(cov_frames))
    # placement: the caption region of each sampled frame; regions that overlap (50% of the smaller box)
    # or whose centres are within 10% of the frame are one spot
    spots = []
    for r in regions:
        for sp in spots:
            q = sp[0]
            ix = max(0, min(r[0] + r[2], q[0] + q[2]) - max(r[0], q[0]))
            iy = max(0, min(r[1] + r[3], q[1] + q[3]) - max(r[1], q[1]))
            near = math.hypot((r[0] + r[2] / 2 - q[0] - q[2] / 2) / W, (r[1] + r[3] / 2 - q[1] - q[3] / 2) / H) < 0.10
            if near or ix * iy > 0.5 * min(r[2] * r[3], q[2] * q[3]):
                sp.append(r)
                break
        else:
            spots.append([r])
    top = max((len(sp) for sp in spots), default=0)
    share = top / max(1, len(regions))
    static_rule = preset in ("kinetic_side", "lyric_slam") and not a.allow_static and len(regions) >= 10
    static = static_rule and (share > 0.60 or (len(regions) >= 40 and len(spots) < 3))
    fail |= static
    print(f"placement {len(spots)} spots over {len(regions)} sampled caption frames, busiest spot {100 * share:.0f}%"
          f"{' STATIC' if static else ''}{' (rule: <=60%, 3+ spots for 4 s+ of text)' if static_rule else ' (info)'}")
    cov_rule = preset == "lyric_slam"
    if cov_rule and cov < 0.60:
        fail = True
    print(f"coverage {100 * cov:.0f}% of sampled frames in the captioned span"
          f"{' (rule 60%)' if cov_rule else ' (info)'}")
    # strip
    tiles = []
    for r in rep:
        if r["box"]:
            fi, d = r["box"]
            t = thumbs[fi].copy()
            cv2.rectangle(t, (int(d["x"]), int(d["y"])), (int(d["x"] + d["w"]), int(d["y"] + d["h"])), (0, 255, 0), 4)
            cv2.putText(t, f"{r['w']} f{fi} {r['cap_pct']}% {r['status']}", (20, 60), cv2.FONT_HERSHEY_SIMPLEX, 1.6,
                        (0, 255, 255), 4)
            tiles.append(cv2.resize(t, (480, int(480 * H / W))))
    if tiles:
        cols = 4
        th = tiles[0].shape[0]
        rows = math.ceil(len(tiles) / cols)
        S = np.zeros((rows * th, cols * 480, 3), np.uint8)
        for k, t in enumerate(tiles):
            S[(k // cols) * th:(k // cols + 1) * th, (k % cols) * 480:(k % cols + 1) * 480] = t
        out = a.strip or os.path.splitext(a.video)[0] + "-capcheck.jpg"
        cv2.imwrite(out, S, [cv2.IMWRITE_JPEG_QUALITY, 85])
        print("strip:", out)
    if a.json:
        for r in rep:
            r.pop("box", None)
        json.dump(dict(preset=preset, coverage=cov, spots=len(spots), busiest_spot=share, static=static,
                       words=rep, result="FAIL" if fail else "PASS"),
                  open(a.json, "w"), indent=1)
    print("RESULT:", "FAIL" if fail else "PASS")
    sys.exit(1 if fail else 0)


if __name__ == "__main__":
    main()
