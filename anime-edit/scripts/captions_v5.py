#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "opencv-python-headless<5", "pillow", "onnxruntime"]
# ///
"""captions_v5.py - every-word caption layer in the Clinjo style (anime-edit v5).

Owner, 2026-12-04: "if you do captions you gotta do every word and you gotta change up the font to be
creative", "we need to create a better tool with a stronger font". The bar is Clinjo's AE edit
(youtube xc-htUB7DJQ): stacked word groups beside the face, a gold heavy serif italic for small words,
heavy white sans caps for the rest, a big condensed or gothic hero word with chrome / extrude, every
spoken or sung word on screen, a new spot every shot, words built on one at a time.

Three commands (all read footage and songs in place):

  1. words  - song word timings (skip it when you already have them)
     uv run --with faster-whisper scripts/captions_v5.py words SONG.wav -o work/words.json \\
         [--lyrics lyrics.txt] [--model small.en]
     Whisper word timestamps; with --lyrics the given lyric words are force-aligned onto them
     (global fuzzy word alignment, unmatched words interpolated), so spelling is yours, timing Whisper's.

  2. render - the caption layer
     uv run --with numpy --with "opencv-python-headless<5" --with pillow --with onnxruntime \\
         scripts/captions_v5.py render --words work/words.json --video PICTURE.mp4 -o work/cap \\
         [--style clinjo|cursed] [--cuts shots.json] [--offset 0] [--audio SONG.wav] [--comp]
     Writes  work/cap/captions.mov     ProRes 4444 with alpha (overlay it on the picture)
             work/cap/placements.json  every word: font, treatment, size, box, show window
             work/cap/comp.mp4         (--comp) picture + captions + audio, for review
     --words takes [{word,start,end}], [{w,t,t1,role}], {"words": [...]} or Whisper segments.
     --offset S: word times are song seconds and the picture starts at song second S.
     --cuts: JSON list of cut seconds, or shots with t0/start; default: detected from the picture.
     A "role" in the words file (filler|main|hero|slam) overrides the automatic role.

  3. check - the gate (exit 1 = FAIL)
     uv run --with numpy --with "opencv-python-headless<5" --with pillow \\
         scripts/captions_v5.py check work/cap [--words work/words.json] [--offset 0]
     FAILs when a sung word has no caption pixels on screen at its onset and mid-point (read from
     captions.mov, not trusted from the JSON), when any frame inside a sung word has no caption at all,
     when fewer than 3 fonts are used, when groups sit in fewer than 4 distinct places (3x3 grid),
     when one place holds over 45% of groups (a fixed band), or when a front group covers a face.
     It also reads work/cap/trace.json (every drawn word on every frame) against the rendered alpha and
     FAILs OCCLUDED (a word behind the subject shows under 80% of its letters on any full-opacity
     frame), OFFFRAME (a word's letters leave the frame while visible), OVERLAP (two groups on screen
     on the same frame) and GHOST (a word half-transparent for more than 6 frames at entry or exit).

Placement per group: the shot's subject matte (isnet-anime, ~/.u2net/isnet-anime.onnx; saliency
fallback) plus the anime face cascade give a cost map; the block goes in the empty space beside the
subject, hugging it (right-aligned when left of it), away from the last three spots, and never closer
to an edge than its drift + pop + shake + exit travel plus a 4% margin. Hero groups on shots with a
clear subject go behind it every other time: the word is cut by a per-frame matte only on frames where
the subject hides at most 18% of its letters (hard limit 20%); otherwise it is drawn in front.

Motion (Clinjo vocabulary, measured from the 2 fps sheets and full-res frames): each word builds on at
its own onset (fade + blur 10px->0 + small rise, 5 frames at 30 fps, starting 2 frames early), small
gold words slide in from the side, hero words pop 1.45->1.0 with a back ease and a 2-frame shake, the
group drifts away from the subject while it holds, and exits with blur + fade + lift in 4 frames.
One group on screen at a time: the next group never starts until the last one is gone, and an exit
only uses frames after the last sung word (no room = a hard cut out), so no half-faded word lingers.
Motion timing and the font catalog approach (pinned upstream file, licence, role tags) follow
OpenMotion (github.com/nexu-io/openmotion, Apache-2.0).
"""
import argparse, difflib, json, math, os, re, subprocess, sys

import numpy as np

try:
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
except ImportError:  # the words command needs only faster-whisper
    Image = ImageDraw = ImageFilter = ImageFont = None

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FONT_DIR = os.path.join(ROOT, "assets", "fonts")
sys.path.insert(0, HERE)

try:
    import cv2
except ImportError:  # words/check-json paths do not need it
    cv2 = None

# ------------------------------------------------------------------ font kit (all OFL, assets/fonts/licenses)
FONTKIT = {
    # Clinjo's gold accent words ("without", "the final", "interesting..."): heavy serif italic
    "serif_it": dict(file="Merriweather-Italic-Variable.ttf", axes=[900, 100, 144], case="keep",
                     licence="merriweather-OFL.txt"),
    # Clinjo's white caps ("USING ANY", "LET'S SEE", "RESULT"), one step heavier
    "sans_black": dict(file="Montserrat-Black.ttf", case="upper", licence="montserrat-OFL.txt"),
    # Clinjo's "WHAT BIG THREE?" condensed hero
    "condensed": dict(file="Anton-Regular.ttf", case="upper", licence="anton-OFL.txt"),
    # Clinjo's grunge "THE / BIG / THREE" stack
    "stack": dict(file="BebasNeue-Regular.ttf", case="upper", licence="bebasneue-OFL.txt"),
    # stronger faces (owner: "a stronger font")
    "gothic": dict(file="DelaGothicOne-Regular.ttf", case="upper", licence="delagothicone-OFL.txt"),
    "archivo": dict(file="ArchivoBlack-Regular.ttf", case="upper", licence="archivoblack-OFL.txt"),
}

# treatments: fill (colour or vertical gradient), stroke (share of cap), glow, extrude, grunge, shadow
TREAT = {
    "gold_glow": dict(fill=(255, 199, 52), glow=(255, 166, 18), glow_r=.32, glow_k=1.25, stroke=0, shadow=.55),
    "white_glow": dict(fill=(255, 255, 255), stroke=.035, stroke_fill=(16, 16, 20), glow=(255, 255, 255),
                       glow_r=.20, glow_k=.45, shadow=.65),
    "chrome": dict(fill=[(255, 255, 255), (236, 238, 242), (138, 146, 160)], stroke=.05, stroke_fill=(10, 10, 12),
                   shadow=.85, glow=(255, 255, 255), glow_r=.18, glow_k=.35),
    "grunge": dict(fill=(214, 218, 226), stroke=.03, stroke_fill=(12, 12, 14), grunge=.26, shadow=.6),
    "extrude_red": dict(fill=[(255, 255, 255), (255, 226, 222)], stroke=.07, stroke_fill=(8, 0, 0),
                        extrude=.11, extrude_fill=(120, 0, 14), glow=(255, 28, 40), glow_r=.38, glow_k=1.0,
                        shadow=.7),
    "blood_glow": dict(fill=(255, 64, 58), glow=(210, 0, 20), glow_r=.32, glow_k=1.2, stroke=.02,
                       stroke_fill=(30, 0, 0), shadow=.6),
}

# style -> role -> list of (font, treatment, cap height share of H). Lists cycle group by group so the
# fonts mix on purpose. Sizes measured on Clinjo full-res frames and pushed up for a full-frame edit
# (owner, v4: "the word size is not big enough").
STYLES = {
    "clinjo": {
        "filler": [("serif_it", "gold_glow", .074)],
        "main": [("sans_black", "white_glow", .062)],
        "hero": [("condensed", "chrome", .135), ("stack", "grunge", .150), ("gothic", "extrude_red", .105),
                 ("archivo", "chrome", .105)],
        "slam": [("gothic", "extrude_red", .190), ("condensed", "chrome", .230)],
    },
    "cursed": {  # Sukuna reds, heavier hero
        "filler": [("serif_it", "gold_glow", .074), ("serif_it", "blood_glow", .074)],
        "main": [("sans_black", "white_glow", .064), ("archivo", "white_glow", .062)],
        "hero": [("gothic", "extrude_red", .115), ("condensed", "chrome", .140), ("stack", "grunge", .155)],
        "slam": [("gothic", "extrude_red", .200), ("condensed", "extrude_red", .240)],
    },
}

FILLER = set("""a an the i i'm im to of in on at for and or but so is it it's its be am are was were
you you're your ya yo me my we us our he she his her him they them this that these those with up as
by if oh ooh ah yeah uh na la do can can't don't just got get all no not now""".split())

# ------------------------------------------------------------------ small helpers
def frame_of(t, fps):
    return int(math.floor(t * fps + 1e-6))


def ease_out(u, p=3.0):
    u = min(max(u, 0.0), 1.0)
    return 1 - (1 - u) ** p


def ease_back(u, s=1.7):
    u = min(max(u, 0.0), 1.0) - 1
    return u * u * ((s + 1) * u + s) + 1


def clean(w):
    return re.sub(r"[^\w'?!$&%-]", "", w.strip())


def norm(w):
    return re.sub(r"[^a-z0-9']", "", w.lower())


_FONTS, _CAP = {}, {}


def get_font(key, px):
    k = (key, px)
    if k not in _FONTS:
        spec = FONTKIT[key]
        f = ImageFont.truetype(os.path.join(FONT_DIR, spec["file"]), px)
        if spec.get("axes"):
            f.set_variation_by_axes(spec["axes"])
        _FONTS[k] = f
    return _FONTS[k]


def cap_ratio(key):
    if key not in _CAP:
        b = get_font(key, 400).getbbox("H")
        _CAP[key] = (b[3] - b[1]) / 400.0
    return _CAP[key]


def to_premult(im):
    a = np.asarray(im, dtype=np.float32) / 255.0
    out = np.empty_like(a)
    out[..., 0], out[..., 1], out[..., 2] = a[..., 2], a[..., 1], a[..., 0]
    out[..., :3] *= a[..., 3:4]
    out[..., 3] = a[..., 3]
    return out


def over(dst, src, x, y, alpha=1.0):
    H, W = dst.shape[:2]
    h, w = src.shape[:2]
    x0, y0, x1, y1 = max(x, 0), max(y, 0), min(x + w, W), min(y + h, H)
    if x1 <= x0 or y1 <= y0:
        return
    s = src[y0 - y:y1 - y, x0 - x:x1 - x]
    if alpha < 1:
        s = s * alpha
    d = dst[y0:y1, x0:x1]
    d *= (1 - s[..., 3:4])
    d += s


def noise(h, w, seed):
    rng = np.random.default_rng(seed)
    acc = np.zeros((h, w), np.float32)
    for o, amp in enumerate((1, .55, .3, .17)):
        g = rng.random((max(2, h // (40 >> o) + 2), max(2, w // (40 >> o) + 2))).astype(np.float32)
        acc += amp * cv2.resize(g, (w, h), interpolation=cv2.INTER_CUBIC)
    return (acc - acc.min()) / max(1e-6, acc.max() - acc.min())


# ------------------------------------------------------------------ word sprite with treatment
_SPR = {}


def word_sprite(text, fkey, tkey, cap_px, seed=0):
    """premultiplied BGRA float32 sprite + (cap box offset). Fill, stroke, extrude, glow, grunge, shadow."""
    key = (text, fkey, tkey, int(cap_px), seed)
    if key in _SPR:
        return _SPR[key]
    T = TREAT[tkey]
    px = max(6, int(round(cap_px / cap_ratio(fkey))))
    f = get_font(fkey, px)
    sw = int(round(T.get("stroke", 0) * cap_px))
    ex = int(round(T.get("extrude", 0) * cap_px))
    pad = int(cap_px * (0.25 + T.get("glow_r", 0) * 1.6)) + sw + ex
    bb = f.getbbox(text, stroke_width=sw)
    hb = f.getbbox("H")
    W, H = bb[2] - bb[0] + 2 * pad, max(bb[3], hb[3]) - min(bb[1], hb[1]) + 2 * pad
    ox, oy = pad - bb[0], pad - min(bb[1], hb[1])

    def mask(stroke):
        m = Image.new("L", (W, H), 0)
        ImageDraw.Draw(m).text((ox, oy), text, font=f, fill=255, stroke_width=stroke, stroke_fill=255)
        return m

    core, outer = mask(0), mask(sw) if sw else None
    fill = T["fill"]
    if isinstance(fill, list):  # vertical gradient over the cap box
        y0, y1 = oy + hb[1], oy + hb[3]
        ys = np.clip((np.arange(H) - y0) / max(1, y1 - y0), 0, 1)
        stops = np.array(fill, np.float32)
        pos = np.linspace(0, 1, len(stops))
        col = np.stack([np.interp(ys, pos, stops[:, c]) for c in range(3)], 1)
        grad = np.repeat(col[:, None, :], W, 1).astype(np.uint8)
        body = Image.fromarray(np.dstack([grad, np.zeros((H, W), np.uint8)]), "RGBA")
    else:
        body = Image.new("RGBA", (W, H), tuple(fill) + (0,))
    body.putalpha(core)
    if T.get("grunge"):
        n = noise(H, W, seed + 7)
        sp = np.random.default_rng(seed).random((H, W)).astype(np.float32)
        hole = ((n < T["grunge"]) & (sp < .55)) | (sp < T["grunge"] * .10)
        a = np.asarray(body).copy()
        a[..., 3] = (a[..., 3] * np.where(hole, 0, 1)).astype(np.uint8)
        body = Image.fromarray(a, "RGBA")
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    silhouette = outer or core
    if T.get("shadow"):
        off = max(1, int(cap_px * .05))
        s = silhouette.filter(ImageFilter.GaussianBlur(max(1, cap_px * .08))).point(lambda v: int(v * T["shadow"]))
        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sh.paste(Image.new("RGBA", (W, H), (0, 0, 0, 255)), (off, off + off // 2), s)
        out = Image.alpha_composite(out, sh)
    if T.get("glow"):
        r = max(2, int(cap_px * T["glow_r"]))
        g = silhouette.filter(ImageFilter.GaussianBlur(r)).point(lambda v: min(255, int(v * T["glow_k"])))
        gl = Image.new("RGBA", (W, H), tuple(T["glow"]) + (0,))
        gl.putalpha(g)
        out = Image.alpha_composite(out, gl)
    if ex:
        ef = np.array(T["extrude_fill"], np.float32)
        for i in range(ex, 0, -1):
            k = 0.45 + 0.55 * (1 - i / ex)
            layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            layer.paste(Image.new("RGBA", (W, H), tuple(int(v * k) for v in ef) + (255,)), (i, i), silhouette)
            out = Image.alpha_composite(out, layer)
    if sw:
        st = Image.new("RGBA", (W, H), tuple(T.get("stroke_fill", (0, 0, 0))) + (0,))
        st.putalpha(outer)
        out = Image.alpha_composite(out, st)
    out = Image.alpha_composite(out, body)
    spr = to_premult(out)
    ys, xs = np.where(spr[..., 3] > 0.01)
    x0, y0 = (int(xs.min()), int(ys.min())) if len(xs) else (0, 0)
    spr = spr[y0:ys.max() + 1, x0:xs.max() + 1].copy() if len(xs) else spr
    # the visible glyph box (core mask) inside the sprite, for layout and the coverage check
    cb = core.getbbox() or (0, 0, W, H)
    info = dict(gx=cb[0] - x0, gy=cb[1] - y0, gw=cb[2] - cb[0], gh=cb[3] - cb[1],
                cap_top=oy + hb[1] - y0, cap_h=hb[3] - hb[1], adv=f.getlength(text))
    _SPR[key] = (spr, info)
    return spr, info


def transform(spr, scale=1.0, blur=0.0, dblur=0.0):
    out = spr
    if abs(scale - 1) > 2e-3:
        h, w = spr.shape[:2]
        out = cv2.resize(spr, (max(1, int(w * scale)), max(1, int(h * scale))),
                         interpolation=cv2.INTER_LINEAR if scale > 1 else cv2.INTER_AREA)
    if blur > 0.4:
        p = int(blur * 3)
        out = cv2.GaussianBlur(cv2.copyMakeBorder(out, p, p, p, p, cv2.BORDER_CONSTANT, value=0), (0, 0), blur)
    if dblur > 1.5:
        n = int(dblur) | 1
        k = np.full((1, n), 1.0 / n, np.float32)
        out = cv2.filter2D(cv2.copyMakeBorder(out, 0, 0, n, n, cv2.BORDER_CONSTANT, value=0), -1, k)
    return out


# ------------------------------------------------------------------ words in
def load_words(path, offset=0.0, dur=None):
    d = json.load(open(path))
    if isinstance(d, dict):
        if "words" in d:
            d = d["words"]
        elif "segments" in d:
            d = [w for s in d["segments"] for w in s.get("words", [])]
    out = []
    for w in d:
        text = w.get("word", w.get("w", w.get("text", "")))
        t = w.get("start", w.get("t"))
        t1 = w.get("end", w.get("t1", (t or 0) + 0.3))
        if t is None or not clean(text):
            continue
        t, t1 = float(t) - offset, float(t1) - offset
        if dur is not None and (t >= dur or t1 <= 0):
            continue
        item = dict(w=clean(text), t=max(0.0, t), t1=max(t + 0.08, t1))
        if w.get("role"):
            item["role"] = w["role"]
        out.append(item)
    out.sort(key=lambda w: w["t"])
    for a, b in zip(out, out[1:]):  # sung words can overlap a hair; keep order clean
        a["t1"] = max(a["t"] + 0.06, a["t1"])
    return out


def cmd_words(a):
    from faster_whisper import WhisperModel
    m = WhisperModel(a.model, device="cpu", compute_type="int8")
    # decode with ffmpeg (16 kHz mono float) so faster-whisper never needs PyAV's decoder
    pcm = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", a.song, "-ac", "1", "-ar", "16000",
                          "-f", "f32le", "-"], capture_output=True, check=True).stdout
    audio = np.frombuffer(pcm, np.float32).copy()
    lyr = [x for x in open(a.lyrics).read().split() if norm(x)] if a.lyrics else []
    # (no initial_prompt: passing the lyrics there makes Whisper skip most of the song)
    segs, _ = m.transcribe(audio, language=a.lang, word_timestamps=True, vad_filter=False,
                           condition_on_previous_text=False)
    rec = [dict(word=w.word.strip(), start=round(w.start, 3), end=round(w.end, 3)) for s in segs for w in s.words]
    out = rec
    if a.lyrics:
        json.dump(rec, open(os.path.splitext(a.out)[0] + ".whisper.json", "w"), indent=1)  # raw, for tuning
        # global word-by-word alignment (Needleman-Wunsch on fuzzy word similarity): sung transcriptions
        # misspell and skip words, and a repeated chorus fools a longest-block matcher
        A, B = [norm(x) for x in lyr], [norm(r["word"]) for r in rec]
        n_, m_, GAP = len(A), len(B), -0.4
        sim = lambda x, y: difflib.SequenceMatcher(None, x, y).ratio()
        D = np.zeros((n_ + 1, m_ + 1))
        T = np.zeros((n_ + 1, m_ + 1), np.int8)
        D[1:, 0], T[1:, 0] = GAP * np.arange(1, n_ + 1), 1
        D[0, 1:], T[0, 1:] = GAP * np.arange(1, m_ + 1), 2
        for i in range(1, n_ + 1):
            for j in range(1, m_ + 1):
                c = (D[i - 1, j - 1] + 2 * sim(A[i - 1], B[j - 1]) - 1, D[i - 1, j] + GAP, D[i, j - 1] + GAP)
                k = int(np.argmax(c))
                D[i, j], T[i, j] = c[k], k
        out = [dict(word=x, start=None, end=None) for x in lyr]
        i, j = n_, m_
        while i > 0 or j > 0:
            if T[i, j] == 0 and i > 0 and j > 0:
                if sim(A[i - 1], B[j - 1]) >= 0.6:
                    out[i - 1].update(start=rec[j - 1]["start"], end=rec[j - 1]["end"], _m=1)
                i, j = i - 1, j - 1
            elif T[i, j] == 1 or j == 0:
                i -= 1
            else:
                j -= 1
        song_end = len(audio) / 16000.0
        tail_end = min(song_end, rec[-1]["end"] + 0.5) if rec else song_end
        # interpolate unmatched runs between their timed neighbours, by character length
        i = 0
        while i < len(out):
            if out[i]["start"] is not None:
                i += 1
                continue
            j = i
            while j < len(out) and out[j]["start"] is None:
                j += 1
            t0 = out[i - 1]["end"] if i > 0 else (out[j]["start"] - 0.3 * (j - i) if j < len(out) else 0.0)
            t1 = out[j]["start"] if j < len(out) else max(tail_end, t0 + 0.15 * (j - i))
            lens = np.cumsum([0] + [max(1, len(norm(out[k]["word"]))) for k in range(i, j)])
            for n, k in enumerate(range(i, j)):
                out[k]["start"] = round(t0 + (t1 - t0) * lens[n] / lens[-1], 3)
                out[k]["end"] = round(t0 + (t1 - t0) * lens[n + 1] / lens[-1], 3)
            i = j
        print(f"aligned {sum(1 for x in out if x.get('_m'))}/{len(lyr)} lyric words to Whisper words")
    for x in out:
        x.pop("_m", None)
    json.dump(out, open(a.out, "w"), indent=1)
    print(f"{len(out)} words -> {a.out} (first {out[0]['start'] if out else '-'} s, last "
          f"{out[-1]['end'] if out else '-'} s)")


# ------------------------------------------------------------------ picture analysis
def probe(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height,r_frame_rate:format=duration", "-of", "json", path],
                       capture_output=True, text=True)
    j = json.loads(r.stdout)
    s = j["streams"][0]
    n, d = s["r_frame_rate"].split("/")
    return int(s["width"]), int(s["height"]), float(n) / float(d), float(j["format"]["duration"])


def read_small(path, w, h):
    p = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-i", path, "-f", "rawvideo", "-pix_fmt",
                          "bgr24", "-s", f"{w}x{h}", "-"], stdout=subprocess.PIPE)
    frames = []
    while True:
        b = p.stdout.read(w * h * 3)
        if len(b) < w * h * 3:
            break
        frames.append(np.frombuffer(b, np.uint8).reshape(h, w, 3))
    p.wait()
    return frames


def detect_cuts(frames, fps):
    cuts = [0.0]
    prev = None
    diffs = []
    for i, f in enumerate(frames):
        g = cv2.cvtColor(f, cv2.COLOR_BGR2HSV)
        hist = cv2.calcHist([g], [0, 1], None, [24, 16], [0, 180, 0, 256])
        cv2.normalize(hist, hist)
        if prev is not None:
            d = cv2.compareHist(prev, hist, cv2.HISTCMP_BHATTACHARYYA)
            px = float(np.mean(cv2.absdiff(f, frames[i - 1]))) / 255.0
            diffs.append((i, d, px))
        prev = hist
    for i, d, px in diffs:
        if (d > 0.42 or (d > 0.28 and px > 0.16)) and i / fps - cuts[-1] >= 0.2:
            cuts.append(i / fps)
    return cuts


def load_cuts(path):
    d = json.load(open(path))
    if isinstance(d, dict):
        d = d.get("shots", d.get("cuts", []))
    cuts = []
    for x in d:
        if isinstance(x, (int, float)):
            cuts.append(float(x))
        else:
            for k in ("t0", "start", "edit_t0", "t"):
                if k in x:
                    cuts.append(float(x[k]))
                    break
    return sorted(set([0.0] + cuts))


class Matte:
    def __init__(self):
        self.sess = None
        p = os.path.expanduser("~/.u2net/isnet-anime.onnx")
        if not os.path.exists(p):
            p = os.path.expanduser("~/.cache/anime-edit/isnet-anime.onnx")
        self.path = p if os.path.exists(p) else None

    def __call__(self, img):
        if self.path is None:
            return saliency(img)
        if self.sess is None:
            import onnxruntime as ort
            self.sess = ort.InferenceSession(self.path, providers=["CPUExecutionProvider"])
        x = cv2.resize(img[..., ::-1], (1024, 1024), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
        x = (x - np.array([0.485, 0.456, 0.406], np.float32)).transpose(2, 0, 1)[None]
        y = self.sess.run(None, {self.sess.get_inputs()[0].name: x})[0][0, 0]
        y = (y - y.min()) / max(1e-6, y.max() - y.min())
        m = cv2.resize(y, (img.shape[1], img.shape[0]), interpolation=cv2.INTER_LINEAR)
        return np.clip((m - 0.25) / 0.5, 0, 1).astype(np.float32)


def saliency(img):
    """fallback subject map: spectral residual on luminance plus local contrast."""
    g = cv2.cvtColor(cv2.resize(img, (128, 72)), cv2.COLOR_BGR2GRAY).astype(np.float32)
    F = np.fft.fft2(g)
    la = np.log(np.abs(F) + 1e-6)
    sr = la - cv2.blur(la, (3, 3))
    s = np.abs(np.fft.ifft2(np.exp(sr + 1j * np.angle(F)))) ** 2
    s = cv2.GaussianBlur(s.astype(np.float32), (0, 0), 3)
    s = (s - s.min()) / max(1e-6, s.max() - s.min())
    return cv2.resize((s > 0.35).astype(np.float32), (img.shape[1], img.shape[0]))


_CASC = None


def faces(img):
    global _CASC
    xml = os.path.join(ROOT, "assets", "lbpcascade_animeface.xml")
    if _CASC is None:
        _CASC = cv2.CascadeClassifier(xml)
    g = cv2.equalizeHist(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY))
    h = img.shape[0]
    return [(int(x), int(y), int(w), int(hh)) for (x, y, w, hh) in
            _CASC.detectMultiScale(g, 1.08, 3, minSize=(h // 9, h // 9))]


def busy(img):
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    e = np.abs(cv2.Sobel(g, cv2.CV_32F, 1, 0)) + np.abs(cv2.Sobel(g, cv2.CV_32F, 0, 1))
    e = cv2.GaussianBlur(e, (0, 0), 4)
    return np.clip(e / (np.percentile(e, 98) + 1e-6), 0, 1)


# ------------------------------------------------------------------ groups, roles, layout
def make_groups(words, cuts, fps, max_words=4, gap=0.45):
    groups, cur = [], []

    def shot_of(t):
        k = 0
        for i, c in enumerate(cuts):
            if c <= t + 1e-6:
                k = i
        return k

    for w in words:
        w["shot"] = shot_of(w["t"])
        if cur:
            p = cur[-1]
            brk = (w["t"] - p["t1"] > gap or w["shot"] != cur[0]["shot"] or len(cur) >= max_words
                   or (p["w"][-1:] in ",.!?" and len(cur) >= 2))
            if brk:
                groups.append(cur)
                cur = []
        cur.append(w)
    if cur:
        groups.append(cur)
    out = []
    for gi, g in enumerate(groups):
        nxt = groups[gi + 1][0]["t"] if gi + 1 < len(groups) else 1e9
        shot = g[0]["shot"]
        shot_end = cuts[shot + 1] if shot + 1 < len(cuts) else 1e9
        last_end = max(w["t1"] for w in g)
        t_end = min(max(last_end + 0.30, g[-1]["t"] + 0.45), nxt + 0.10, shot_end)
        t_end = max(t_end, min(last_end, shot_end))
        out.append(dict(words=[dict(x) for x in g], t0=g[0]["t"], t1=t_end, shot=shot))
    # carry: a word still sung across the cut that closed its group is shown again in the next shot
    fixed = []
    for i, g in enumerate(out):
        fixed.append(g)
        shot_end = cuts[g["shot"] + 1] if g["shot"] + 1 < len(cuts) else 1e9
        if g["t1"] >= shot_end - 1e-6:
            carry = [dict(w, carry=True) for w in g["words"] if w["t1"] > shot_end + 1.0 / fps]
            if carry:
                nxt = out[i + 1] if i + 1 < len(out) else None
                if nxt and nxt["shot"] == g["shot"] + 1 and nxt["t0"] - shot_end < 0.6:
                    nxt["words"] = carry + nxt["words"]
                    nxt["t0"] = shot_end
                else:
                    end = max(w["t1"] for w in carry) + 0.25
                    fixed.append(dict(words=carry, t0=shot_end, t1=min(end, nxt["t0"] + .1 if nxt else end),
                                      shot=g["shot"] + 1))
    return fixed


def assign_roles(groups, style):
    words = [w for g in groups for w in g["words"] if not w.get("carry")]
    held = sorted((w["t1"] - w["t"] for w in words if norm(w["w"]) not in FILLER), reverse=True)
    slam_cut = held[min(1, len(held) - 1)] if len(held) >= 8 else 1e9
    n_slam = 0
    for gi, g in enumerate(groups):
        cands = [w for w in g["words"] if norm(w["w"]) not in FILLER and not w.get("role")]
        hero = max(cands, key=lambda w: (w["t1"] - w["t"], len(w["w"]))) if cands else None
        for w in g["words"]:
            if w.get("role"):
                continue
            if norm(w["w"]) in FILLER:
                w["role"] = "filler"
            elif w is hero and (w["t1"] - w["t"] >= 0.34 or len(g["words"]) == 1 or gi % 2 == 0):
                if w["t1"] - w["t"] >= slam_cut and n_slam < 2 and not w.get("carry"):
                    w["role"] = "slam"
                    n_slam += 1
                else:
                    w["role"] = "hero"
            else:
                w["role"] = "main"
        if all(w["role"] == "filler" for w in g["words"]):  # a group of only small words still gets weight
            g["words"][-1]["role"] = "main"
    # pick font / treatment / size: cycle each role's list group by group
    S = STYLES[style]
    cnt = {r: 0 for r in S}
    for g in groups:
        used = {}
        for w in g["words"]:
            r = w["role"]
            if r not in used:
                used[r] = S[r][cnt[r] % len(S[r])]
                cnt[r] += 1
            w["font"], w["treat"], w["cap"] = used[r]


def text_for(w):
    case = FONTKIT[w["font"]]["case"]
    t = w["w"]
    if case == "upper":
        return t.upper()
    return t.lower() if w["role"] == "filler" else t


def layout_lines(g, W, H, scale=1.0):
    """lines of word slots; a hero/slam gets its own line, filler pairs with the next word."""
    maxw = 0.46 * W
    lines, cur, cw = [], [], 0
    for w in g["words"]:
        spr, info = word_sprite(text_for(w), w["font"], w["treat"], w["cap"] * H * scale, seed=hash(w["w"]) % 97)
        w["_spr"], w["_info"] = spr, info
        space = 0.30 * w["cap"] * H * scale
        big = w["role"] in ("hero", "slam")
        if cur and (big or cur[-1]["role"] in ("hero", "slam") or cw + space + info["gw"] > maxw
                    or (len(cur) >= 2)):
            lines.append(cur)
            cur, cw = [], 0
        cw += (space if cur else 0) + info["gw"]
        cur.append(w)
    if cur:
        lines.append(cur)
    return lines


def block_geometry(lines, H, scale):
    """line sizes and total block size (glyph boxes)."""
    dims = []
    for ln in lines:
        lw = 0
        for i, w in enumerate(ln):
            lw += w["_info"]["gw"] + (0.30 * w["cap"] * H * scale if i else 0)
        lh = max(w["_info"]["cap_h"] for w in ln)
        dims.append((lw, lh))
    gap = 0.28 * np.mean([d[1] for d in dims])
    bw = max(d[0] for d in dims)
    bh = sum(d[1] for d in dims) + gap * (len(dims) - 1)
    return dims, gap, bw, bh


POP = {"hero": 1.45, "slam": 1.8}
DRIFT_X, DRIFT_Y, GROUP_GROW, SHAKE, WHIP, SCALE_OUT = 0.010, 0.006, 0.035, 0.011, 0.03, 0.10


def motion_margins(g, bw, bh, W, H):
    """margin each side = 4% of the frame + the farthest any motion can carry a glyph past the block:
    group drift and growth, hero pop overshoot and shake, and the exit (whip, lift or scale-out)."""
    big = [w for w in g["words"] if w["role"] in POP]
    pop_x = max([(POP[w["role"]] - 1) / 2 * w["_info"]["gw"] for w in big], default=0)
    pop_y = max([(POP[w["role"]] - 1) / 2 * w["_info"]["gh"] for w in big], default=0)
    shake = SHAKE * W if big else 0
    lift = max(0.35 * w["_info"]["cap_h"] for w in g["words"])
    grow_x, grow_y = GROUP_GROW / 2 * bw, GROUP_GROW / 2 * bh
    mx = 0.04 * W + DRIFT_X * W + grow_x + max(pop_x + shake, WHIP * W, SCALE_OUT / 2 * bw) + 2
    my = 0.04 * H + DRIFT_Y * H + grow_y + max(pop_y + shake, lift, SCALE_OUT / 2 * bh) + 2
    return mx, my


def choose_spot(bw, bh, W, H, an, recent, mode, mx=None, my=None):
    """an: dict(matte, faces, busy) at analysis scale; returns centre (cx, cy) in full pixels and score.
    mx, my: reserved margin in full pixels (4% + drift + pop + exit travel) so no word leaves the frame."""
    m, fc, bz = an["matte"], an["faces"], an["busy"]
    h, w = m.shape
    sx, sy = w / W, h / H
    face = np.zeros_like(m)
    for (x, y, fw, fh) in fc:
        face[max(0, int(y - .15 * fh)):int(y + 1.25 * fh), max(0, int(x - .15 * fw)):int(x + 1.15 * fw)] = 1
    subj = cv2.dilate((m > 0.4).astype(np.float32), np.ones((max(3, int(w * .025)),) * 2, np.uint8))
    I_s, I_f, I_b, I_m = (cv2.integral(z) for z in (subj, face, bz, m))

    def box_mean(I, x0, y0, x1, y1):
        return (I[y1, x1] - I[y0, x1] - I[y1, x0] + I[y0, x0]) / max(1, (x1 - x0) * (y1 - y0))

    ys, xs = np.where(m > 0.4)
    mcx = xs.mean() / sx if len(xs) else W / 2
    best, bs = None, -1e9
    bwx, bhy = int(bw * sx), int(bh * sy)
    mx = 0.04 * W if mx is None else mx
    my = 0.04 * H if my is None else my
    for cy in np.linspace(0.06, 0.94, 23) * H:
        for cx in np.linspace(0.06, 0.94, 27) * W:
            if cx - bw / 2 < mx or cx + bw / 2 > W - mx or cy - bh / 2 < my or cy + bh / 2 > H - my:
                continue
            x0, y0 = int((cx - bw / 2) * sx), int((cy - bh / 2) * sy)
            x1, y1 = min(w, x0 + bwx), min(h, y0 + bhy)
            s_sub, s_face = box_mean(I_s, x0, y0, x1, y1), box_mean(I_f, x0, y0, x1, y1)
            s_busy, s_m = box_mean(I_b, x0, y0, x1, y1), box_mean(I_m, x0, y0, x1, y1)
            if mode == "behind":
                # overlap the body (not the face) by a readable share; the matte cuts the letters
                s = -40 * s_face - 6 * abs(s_m - 0.30) - 0.8 * abs(cy / H - 0.45)
            else:
                # empty space beside the subject: low subject/face/busy cost, hug the subject a little
                hug = math.exp(-((abs(cx - mcx) / W - 0.24) / 0.14) ** 2) if len(xs) else 0
                s = -9 * s_sub - 40 * s_face - 1.4 * s_busy + 0.8 * hug
                s -= 1.2 * (abs(cy / H - 0.5) < 0.07 and abs(cx / W - 0.5) < 0.2)  # not the centre band
            for k, (ax, ay) in enumerate(recent[-3:][::-1]):
                s -= (3.2 - 0.8 * k) * math.exp(-(((cx - ax) / (0.20 * W)) ** 2 + ((cy - ay) / (0.20 * H)) ** 2))
            if s > bs:
                bs, best = s, (cx, cy)
    return best, bs


# ------------------------------------------------------------------ render
def cmd_render(a):
    W, H, fps, dur = probe(a.video)
    os.makedirs(a.out, exist_ok=True)
    words = load_words(a.words, a.offset, dur)
    sw, sh = 384, int(round(384 * H / W / 2)) * 2
    print(f"picture {W}x{H} {fps:.3f} fps {dur:.2f} s; {len(words)} words; reading analysis frames ...", flush=True)
    small = read_small(a.video, sw, sh)
    cuts = load_cuts(a.cuts) if a.cuts else detect_cuts(small, fps)
    print(f"{len(cuts)} shots", flush=True)
    groups = make_groups(words, cuts, fps)
    assign_roles(groups, a.style)
    matter = Matte()
    print(f"matte: {'isnet-anime' if matter.path else 'saliency fallback'}", flush=True)
    # per group analysis at the group's first and middle frame (union), at 768 px for faces
    recent, behind_turn, memo = [], 0, {}
    for gi, g in enumerate(groups):
        fa = min(len(small) - 1, frame_of(g["t0"] + 0.05, fps))
        fb = min(len(small) - 1, frame_of((g["t0"] + g["t1"]) / 2, fps))
        mats, fcs, bz = [], [], None
        for fi in sorted({fa, fb}):
            if fi not in memo:  # one matte + face pass per analysed frame
                big = cv2.resize(small[fi], (768, int(768 * H / W)), interpolation=cv2.INTER_LINEAR)
                memo[fi] = (cv2.resize(matter(big), (sw, sh), interpolation=cv2.INTER_AREA),
                            [(x * sw / 768, y * sw / 768, w_ * sw / 768, h_ * sw / 768)
                             for (x, y, w_, h_) in faces(big)])
            mats.append(memo[fi][0])
            fcs += memo[fi][1]
            bz = busy(small[fi]) if bz is None else np.maximum(bz, busy(small[fi]))
        an = dict(matte=np.maximum.reduce(mats), faces=fcs, busy=bz)
        cover = float((an["matte"] > 0.4).mean())
        has_big = any(w["role"] in ("hero", "slam") for w in g["words"])
        mode = "front"
        if has_big and 0.10 < cover < 0.65 and matter.path:
            behind_turn += 1
            mode = "behind" if behind_turn % 2 == 1 else "front"
        scale, spot = 1.0, None
        for _ in range(9):
            lines = layout_lines(g, W, H, scale)
            dims, gap, bw, bh = block_geometry(lines, H, scale)
            mx, my = motion_margins(g, bw, bh, W, H)
            spot, score = choose_spot(bw, bh, W, H, an, recent, mode, mx, my)
            if spot is not None and (mode == "behind" or score > -2.5):
                break
            scale *= 0.85
        if spot is None:  # nothing fits even small: the safe box centre, never past the margins
            spot = (W / 2, H * 0.3)
        cx, cy = spot
        recent.append((cx, cy))
        ys, xs = np.where(an["matte"] > 0.4)
        mcx = xs.mean() * W / sw if len(xs) else W / 2
        align = "right" if cx < mcx - 0.05 * W else ("left" if cx > mcx + 0.05 * W else "center")
        if mode == "behind":
            align = "center"
        # slot positions (glyph box top-left) for every word
        y = cy - bh / 2
        for ln, (lw, lh) in zip(lines, dims):
            x = {"left": cx - bw / 2, "right": cx + bw / 2 - lw, "center": cx - lw / 2}[align]
            for i, w in enumerate(ln):
                inf = w["_info"]
                if i:
                    x += 0.30 * w["cap"] * H * scale
                w["gx"], w["gy"] = x, y + (lh - inf["cap_h"])  # baseline-align on cap height
                # glyph box on the frame at rest (the coverage check reads ink inside it)
                w["box"] = [int(x), int(w["gy"] - inf["cap_top"] + inf["gy"]), int(inf["gw"]), int(inf["gh"])]
                x += inf["gw"]
            y += lh + gap
        g.update(cx=cx, cy=cy, bw=bw, bh=bh, mode=mode, align=align, scale=scale,
                 faces_px=[[int(x * W / sw), int(y_ * W / sw), int(w_ * W / sw), int(h_ * W / sw)]
                           for (x, y_, w_, h_) in an["faces"]],
                 drift=((1 if cx > mcx else -1) * 0.010 * W, -0.006 * H), exitk=gi % 3)
        print(f"  group {gi:2d} {g['t0']:6.2f}-{g['t1']:6.2f} shot {g['shot']:2d} {mode:6s} at "
              f"({cx / W:.2f},{cy / H:.2f}) {len(g['words'])} words "
              f"{'/'.join(sorted({w['font'] for w in g['words']}))}", flush=True)
    # behind groups need a per-frame matte at render size
    mattes = {}
    behind = [g for g in groups if g["mode"] == "behind"]
    if behind:
        print(f"per-frame mattes for {len(behind)} behind groups ...", flush=True)
        mw, mh = 768, int(768 * H / W)
        for g in behind:
            f0, f1 = frame_of(g["t0"], fps) - 3, frame_of(g["t1"], fps) + 1
            for fi in range(max(0, f0), min(len(small), f1), 2):
                if fi in mattes:
                    continue
                t = fi / fps
                r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{t:.4f}", "-i", a.video,
                                    "-frames:v", "1", "-s", f"{mw}x{mh}", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                                   capture_output=True)
                if len(r.stdout) == mw * mh * 3:
                    mattes[fi] = matter(np.frombuffer(r.stdout, np.uint8).reshape(mh, mw, 3)).astype(np.float16)
    # frame loop -> ProRes 4444 with alpha
    n = int(round(dur * fps))
    sc = fps / 30.0
    E, X, LEAD = int(round(5 * sc)), int(round(4 * sc)), int(round(2 * sc))
    # one group on screen at a time. A group starts LEAD frames early (never before its shot, never while the
    # group before it is still being sung). The group before it ends on the frame before; its exit uses only
    # frames after its last sung frame, at most X of them (4 at 30 fps); no room means a hard cut out.
    for i, g in enumerate(groups):
        g["last_sung"] = frame_of(g["t1"], fps) - 1
        f0 = frame_of(g["t0"], fps)
        on = f0 - LEAD
        if i:
            on = max(on, groups[i - 1]["last_sung"] + 1)
        g["f_on"] = max(frame_of(cuts[g["shot"]], fps), min(f0, on))
    for i, g in enumerate(groups):
        f_last = min(n - 1, g["last_sung"] + X)
        if i + 1 < len(groups):
            f_last = min(f_last, groups[i + 1]["f_on"] - 1)
        g["f_last"] = max(g["f_on"], f_last)
        g["f_exit"] = max(g["last_sung"] + 1, g["f_last"] - X + 1, g["f_on"] + 1)  # first exit frame
        g["x_len"] = g["f_last"] - g["f_exit"] + 1  # 0 = hard cut out
    mov = os.path.join(a.out, "captions.mov")
    enc = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba",
                            "-s", f"{W}x{H}", "-r", f"{fps}", "-i", "-", "-c:v", "prores_ks", "-profile:v", "4444",
                            "-pix_fmt", "yuva444p10le", "-alpha_bits", "16", "-vendor", "apl0", mov],
                           stdin=subprocess.PIPE)
    trace = []  # per drawn word per frame: [fi, gi, wi, x0, y0, x1, y1, full_ink, opacity, matted, covered]
    mcache = {}
    for fi in range(n):
        t = fi / fps
        front = np.zeros((H, W, 4), np.float32)
        for gi, g in enumerate(groups):
            if fi < g["f_on"] or fi > g["f_last"]:
                continue
            hold = max(1e-6, g["t1"] - g["t0"])
            u_hold = min(1.0, max(0.0, (t - g["t0"]) / hold))
            dx, dy = g["drift"][0] * ease_out(u_hold, 2), g["drift"][1] * ease_out(u_hold, 2)
            gs = 1.0 + GROUP_GROW * ease_out(u_hold, 2)
            ux = (fi - g["f_exit"] + 1) / (g["x_len"] + 1) if g["x_len"] > 0 and fi >= g["f_exit"] else -1
            for wi, w in enumerate(g["words"]):
                nominal = frame_of(g["t0"] if w.get("carry") else w["t"], fps) - LEAD
                if fi < max(g["f_on"], nominal):
                    continue
                k = fi - nominal  # a start clamped by a cut or the group before begins partway into its entry
                ue = min(1.0, (k + 1) / E)
                role = w["role"]
                alpha, blur, dblur, scale, ox, oy = 1.0, 0.0, 0.0, 1.0, 0.0, 0.0
                cap_px = w["cap"] * H * g["scale"]
                if w.get("carry"):
                    ue, k = 1.0, 99
                if role in POP:
                    kk = max(1, int(round(4 * sc)))
                    scale = 1 + (POP[role] - 1) * (1 - ease_back(min(1.0, (k + 1) / kk)))
                    alpha = min(1.0, (k + 1) / max(1, int(2 * sc)))
                    dblur = 18 * (1 - min(1.0, (k + 1) / kk)) * sc
                    if k < int(3 * sc):
                        rng = np.random.default_rng(fi * 31 + 7)
                        ox, oy = (rng.random(2) - .5) * 2 * SHAKE * W
                elif role == "filler":
                    alpha = ease_out(ue)
                    ox = -0.5 * cap_px * (1 - ease_out(ue))
                    blur = 6 * (1 - ue) * cap_px / 60
                else:
                    alpha = ease_out(ue)
                    blur = 10 * (1 - ue) * cap_px / 60
                    oy = 0.30 * cap_px * (1 - ease_out(ue))
                    scale = 1.10 - 0.10 * ease_out(ue)
                if ux > 0:  # exit: blur + fade + lift, side whip or scale-out (varied by group)
                    v = ease_out(ux, 2)
                    alpha *= 1 - v
                    blur += 12 * v * cap_px / 60
                    if g["exitk"] == 0:
                        oy -= 0.35 * cap_px * v
                    elif g["exitk"] == 1:
                        ox += np.sign(g["drift"][0]) * WHIP * W * v
                        dblur += 30 * v
                    else:
                        scale *= 1 + SCALE_OUT * v
                if alpha <= 0.01:
                    continue
                spr = transform(w["_spr"], scale * gs, blur, dblur)
                inf = w["_info"]
                gcx = g["cx"] + (w["gx"] + inf["gw"] / 2 - g["cx"]) * gs + dx + ox
                gcy = g["cy"] + (w["gy"] + inf["cap_h"] / 2 - g["cy"]) * gs + dy + oy
                ss = scale * gs
                sx = gcx - (inf["gx"] + inf["gw"] / 2) * ss - (spr.shape[1] - w["_spr"].shape[1] * ss) / 2
                sy = gcy - (inf["cap_top"] + inf["cap_h"] / 2) * ss - (spr.shape[0] - w["_spr"].shape[0] * ss) / 2
                ix, iy = int(round(sx)), int(round(sy))
                full = int(np.count_nonzero(spr[..., 3] > 0.5))
                matted, covered = 0, 0.0
                if g["mode"] == "behind" and role in POP and mattes:
                    keys = [kk_ for kk_ in mattes if abs(kk_ - fi) <= 2]
                    if keys:
                        mk = min(keys, key=lambda kk_: abs(kk_ - fi))
                        if mk not in mcache:
                            mcache.clear()
                            mcache[mk] = cv2.resize(mattes[mk].astype(np.float32), (W, H), interpolation=cv2.INTER_LINEAR)
                        m = mcache[mk]
                        hh, ww = spr.shape[:2]
                        x0c, y0c, x1c, y1c = max(ix, 0), max(iy, 0), min(ix + ww, W), min(iy + hh, H)
                        if x1c > x0c and y1c > y0c and full:
                            mreg = np.zeros((hh, ww), np.float32)
                            mreg[y0c - iy:y1c - iy, x0c - ix:x1c - ix] = m[y0c:y1c, x0c:x1c]
                            cut = spr * (1 - mreg)[..., None]
                            lost = np.count_nonzero((spr[..., 3] > 0.5) & (cut[..., 3] <= 0.5))
                            covered = lost / full
                            # hard limit: the subject may hide at most 20% of the letters (18% with margin);
                            # past that the word comes to the front for this frame
                            if covered <= 0.18:
                                spr, matted = cut, 1
                over(front, spr, ix, iy, alpha)
                # glyph extent on the frame (not the glow) for the edge rule
                gx0 = gcx - inf["gw"] / 2 * ss
                gy0 = gcy - inf["cap_h"] / 2 * ss - (inf["cap_top"] - inf["gy"]) * ss
                trace.append([fi, gi, wi, int(round(gx0)), int(round(gy0)), int(round(gx0 + inf["gw"] * ss)),
                              int(round(gy0 + inf["gh"] * ss)), ix, iy, ix + spr.shape[1], iy + spr.shape[0],
                              full, round(float(alpha), 3), matted, round(covered, 3)])
        a8 = front[..., 3:4]
        rgb = np.where(a8 > 1e-4, front[..., :3] / np.maximum(a8, 1e-4), 0)
        out = np.dstack([rgb[..., 2], rgb[..., 1], rgb[..., 0], front[..., 3]])
        enc.stdin.write((np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8).tobytes())
        if fi % int(fps * 5) == 0:
            print(f"  frame {fi}/{n}", flush=True)
    enc.stdin.close()
    enc.wait()
    json.dump(dict(cols=["fi", "group", "word", "gx0", "gy0", "gx1", "gy1", "sx0", "sy0", "sx1", "sy1",
                         "full_ink", "opacity", "matted", "covered"], rows=trace),
              open(os.path.join(a.out, "trace.json"), "w"))
    fonts_used = sorted({w["font"] for g in groups for w in g["words"]})
    pl = dict(version=5, video=os.path.abspath(a.video), words_file=os.path.abspath(a.words), offset=a.offset,
              size=[W, H], fps=fps, dur=dur, style=a.style, cuts=cuts, layer=os.path.abspath(mov),
              fonts_used=[FONTKIT[f]["file"] for f in fonts_used],
              groups=[dict(t0=round(g["t0"], 3), t1=round(g["t1"], 3), shot=g["shot"], mode=g["mode"],
                           align=g["align"], center=[round(g["cx"] / W, 4), round(g["cy"] / H, 4)],
                           box=[int(g["cx"] - g["bw"] / 2), int(g["cy"] - g["bh"] / 2), int(g["bw"]), int(g["bh"])],
                           faces=g["faces_px"],
                           words=[dict(w=w["w"], t=round(w["t"], 3), t1=round(w["t1"], 3), role=w["role"],
                                       font=FONTKIT[w["font"]]["file"], treatment=w["treat"],
                                       cap_px=int(w["cap"] * H * g["scale"]), box=w["box"],
                                       carry=bool(w.get("carry"))) for w in g["words"]])
                      for g in groups])
    json.dump(pl, open(os.path.join(a.out, "placements.json"), "w"), indent=1)
    print(f"layer -> {mov}\nplacements -> {os.path.join(a.out, 'placements.json')}\nfonts: {', '.join(fonts_used)}")
    if a.comp:
        comp = os.path.join(a.out, "comp.mp4")
        cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", a.video, "-i", mov]
        if a.audio:
            cmd += ["-ss", f"{max(0.0, a.offset):.4f}", "-i", a.audio]
        cmd += ["-filter_complex", "[0:v][1:v]overlay=0:0:format=auto,format=yuv420p[v]", "-map", "[v]"]
        cmd += ["-map", "2:a" if a.audio else "0:a?", "-c:v", "libx264", "-crf", "16", "-preset", "fast",
                "-c:a", "aac", "-b:a", "256k", "-shortest", comp]
        subprocess.run(cmd, check=True)
        print(f"comp -> {comp}")


# ------------------------------------------------------------------ check
def cmd_check(a):
    pl = json.load(open(os.path.join(a.dir, "placements.json")))
    W, H = pl["size"]
    fps, dur = pl["fps"], pl["dur"]
    words = load_words(a.words or pl["words_file"], pl["offset"] if a.offset is None else a.offset, dur)
    # word -> its placements (a carried word has two)
    pw = {}
    for gi, g in enumerate(pl["groups"]):
        for w in g["words"]:
            pw.setdefault((round(w["t"], 2), w["w"]), []).append((gi, w))
    # trace of every drawn word on every frame (written by render)
    tp = os.path.join(a.dir, "trace.json")
    tr = json.load(open(tp)) if os.path.exists(tp) else None
    byf = {}
    if tr:
        for r in tr["rows"]:
            byf.setdefault(r[0], []).append(r)
    # read the alpha channel of the layer at full size, one frame at a time; keep a quarter-size copy
    qw, qh = W // 4, H // 4
    p = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-i", pl["layer"], "-vf", "alphaextract",
                          "-f", "rawvideo", "-pix_fmt", "gray", "-"], stdout=subprocess.PIPE)
    A, occl, nexcl = [], [], 0
    fi = 0
    while True:
        b = p.stdout.read(W * H)
        if len(b) < W * H:
            break
        full = np.frombuffer(b, np.uint8).reshape(H, W)
        A.append(cv2.resize(full, (qw, qh), interpolation=cv2.INTER_AREA))
        rows_f = byf.get(fi, [])
        for r in rows_f:
            if not r[13] or r[12] < 0.99 or not r[11]:
                continue  # only words cut by the matte, at full opacity
            x0, y0, x1, y1 = max(0, r[7]), max(0, r[8]), min(W, r[9]), min(H, r[10])
            seen = int(np.count_nonzero(full[y0:y1, x0:x1] > 128))
            alone = not any(o is not r and o[7] < r[9] and r[7] < o[9] and o[8] < r[10] and r[8] < o[10]
                            for o in rows_f)
            nexcl += alone
            # measured on the frame when the word's rect is its own; the render's count when it shares it
            cov = max(r[14], 1 - seen / r[11]) if alone else r[14]
            if cov > 0.20:
                occl.append((fi, r[1], r[2], cov))
        fi += 1
    p.wait()
    nA = len(A)
    fails, rows = [], []

    def ink(fi, box):
        if fi >= nA:
            return 0.0
        x, y, w, h = [int(v / 4) for v in box]
        reg = A[fi][max(0, y):max(0, y) + max(1, h), max(0, x):max(0, x) + max(1, w)]
        return float((reg > 128).mean()) if reg.size else 0.0

    missing = 0
    # a word's own time ends where the next word starts (aligners overlap words by a frame or two)
    for i, w in enumerate(words):
        w["_next"] = words[i + 1]["t"] if i + 1 < len(words) and words[i + 1]["t"] > w["t"] else 1e9
    for w in words:
        k = (round(w["t"], 2), w["w"])
        cands = pw.get(k, [])
        f_on = frame_of(w["t"], fps)
        f_mid = frame_of((w["t"] + min(w["t1"], w["_next"], dur - 1e-3)) / 2, fps)
        ok_on = max((ink(f_on, pw_["box"]) for _, pw_ in cands), default=0)
        ok_mid = max((ink(f_mid, pw_["box"]) for _, pw_ in cands), default=0)
        behind = any(pl["groups"][gi]["mode"] == "behind" for gi, _ in cands)
        thr = 0.015 if behind else 0.04
        good = ok_on >= thr and ok_mid >= thr
        rows.append((w["t"], w["w"], ok_on, ok_mid, good))
        if not good:
            missing += 1
    # any caption at all on every frame inside a sung word
    sung = set()
    for w in words:
        for fi in range(frame_of(w["t"], fps), min(nA, frame_of(w["t1"], fps))):
            sung.add(fi)
    empty = sorted(fi for fi in sung if fi < nA and (A[fi] > 128).sum() < 20)
    fonts = sorted({w["font"] for g in pl["groups"] for w in g["words"]})
    cells = [min(2, int(g["center"][0] * 3)) + 3 * min(2, int(g["center"][1] * 3)) for g in pl["groups"]]
    cnt = {c: cells.count(c) for c in set(cells)}
    top = max(cnt.values()) / max(1, len(cells))
    band = sum(1 for g in pl["groups"] if 0.40 <= g["center"][1] <= 0.60 and 0.30 <= g["center"][0] <= 0.70)
    face_hits = []
    for gi, g in enumerate(pl["groups"]):
        if g["mode"] != "front":
            continue
        for w in g["words"]:
            x, y, bw, bh = w["box"]
            for (fx, fy, fw, fh) in g["faces"]:
                ix = max(0, min(x + bw, fx + fw) - max(x, fx))
                iy = max(0, min(y + bh, fy + fh) - max(y, fy))
                if ix * iy > 0.15 * bw * bh:
                    face_hits.append((g["t0"], w["w"]))
    # edge, overlap and ghost rules from the trace
    def wname(gi, wi):
        return pl["groups"][gi]["words"][wi]["w"] if gi < len(pl["groups"]) else "?"
    off, overl, ghosts = [], [], []
    runs = {}
    if tr:
        for f in sorted(byf):
            rs = byf[f]
            gs = {r[1] for r in rs if r[12] > 0.02}
            if len(gs) > 1:
                overl.append((f, sorted(gs)))
            for r in rs:
                if r[12] >= 0.3 and (r[3] < 0 or r[4] < 0 or r[5] > W or r[6] > H):
                    off.append((f, r[1], r[2], min(r[3], r[4], W - r[5], H - r[6])))
                runs.setdefault((r[1], r[2]), []).append((f, r[12]))
        lim = int(round(6 * fps / 30.0))
        for (gi, wi), seq in runs.items():
            ent = 0
            for f, op in seq:
                if op >= 0.95:
                    break
                ent += 1
            ext = 0
            for f, op in reversed(seq):
                if op >= 0.95:
                    break
                ext += 1
            if ent > lim or ext > lim:
                ghosts.append((seq[0][0], gi, wi, ent, ext))
    print(f"words sung in the picture: {len(words)}; groups: {len(pl['groups'])}; fonts: {len(fonts)}")
    for t, wd, a1, a2, good in rows:
        if not good or a.verbose:
            print(f"  {'ok  ' if good else 'MISS'} {t:6.2f}s {wd!r:14s} ink onset {a1:.3f} mid {a2:.3f}")
    res = [
        ("COVERAGE every sung word on screen at onset and mid", missing == 0, f"{len(words) - missing}/{len(words)}"),
        ("NO-GAP a caption on every frame of every sung word", len(empty) == 0,
         f"{len(empty)} empty frames" + (f" first at {empty[0] / fps:.2f}s" if empty else "")),
        ("FONTS at least 3 font files", len(fonts) >= 3, ", ".join(fonts)),
        ("PLACES at least 4 of 9 grid cells", len(cnt) >= 4, f"{len(cnt)} cells"),
        ("NO-BAND no cell over 45% of groups", top <= 0.45, f"top cell {top:.0%}"),
        ("CENTRE at most 35% of groups in the centre band", band <= 0.35 * len(cells), f"{band}/{len(cells)}"),
        ("FACES front words clear of faces", not face_hits, f"{len(face_hits)} hits"
         + (f" e.g. {face_hits[0][1]!r} at {face_hits[0][0]:.2f}s" if face_hits else "")),
        ("TRACE render wrote trace.json", tr is not None, "present" if tr else "missing: re-render"),
        ("OCCLUDED no word behind the subject loses over 20% of its letters", tr is not None and not occl,
         f"{len(occl)} word-frames" + (f", worst {max(o[3] for o in occl):.0%} {wname(*max(occl, key=lambda o: o[3])[1:3])!r}"
                                       f" at {max(occl, key=lambda o: o[3])[0] / fps:.2f}s" if occl else "")
         + f" ({nexcl} matted word-frames measured on the layer)"),
        ("OFFFRAME letters never leave the frame while visible", tr is not None and not off,
         f"{len(off)} word-frames" + (f", e.g. {wname(off[0][1], off[0][2])!r} at {off[0][0] / fps:.2f}s "
                                      f"{off[0][3]:.0f}px out" if off else "")),
        ("OVERLAP never two groups on screen at once", tr is not None and not overl,
         f"{len(overl)} frames" + (f", first at {overl[0][0] / fps:.2f}s groups {overl[0][1]}" if overl else "")),
        ("GHOST entry and exit fades at most 6 frames (30 fps)", tr is not None and not ghosts,
         f"{len(ghosts)} words" + (f", e.g. {wname(ghosts[0][1], ghosts[0][2])!r} at {ghosts[0][0] / fps:.2f}s "
                                   f"in {ghosts[0][3]} out {ghosts[0][4]}" if ghosts else "")),
    ]
    allok = True
    for name, ok, info in res:
        print(f"{'PASS' if ok else 'FAIL'}  {name}: {info}")
        allok &= ok
    print("RESULT:", "PASS" if allok else "FAIL")
    sys.exit(0 if allok else 1)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("words")
    w.add_argument("song")
    w.add_argument("-o", "--out", required=True)
    w.add_argument("--lyrics")
    w.add_argument("--model", default="small.en")
    w.add_argument("--lang", default="en")
    r = sub.add_parser("render")
    r.add_argument("--words", required=True)
    r.add_argument("--video", required=True)
    r.add_argument("-o", "--out", required=True)
    r.add_argument("--style", default="clinjo", choices=sorted(STYLES))
    r.add_argument("--cuts")
    r.add_argument("--offset", type=float, default=0.0)
    r.add_argument("--audio")
    r.add_argument("--comp", action="store_true")
    c = sub.add_parser("check")
    c.add_argument("dir")
    c.add_argument("--words")
    c.add_argument("--offset", type=float)
    c.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args()
    {"words": cmd_words, "render": cmd_render, "check": cmd_check}[a.cmd](a)


if __name__ == "__main__":
    main()
