# /// script
# requires-python = ">=3.10,<3.13"
# dependencies = ["numpy", "opencv-python-headless", "librosa", "soundfile", "scipy", "rapidocr-onnxruntime"]
# ///
"""refmeasure.py - measure a reference edit so the plan copies its numbers, not our taste.

Usage
  uv run scripts/refmeasure.py REF.mp4 -o targets.json [--song SONG.wav] [--no-ocr] [--t0 0 --t1 30]

Measures (all from the file itself, read in place):
  cuts            hard cuts (histogram + pixel difference, local max) with flashes removed
  flashes         1-3 frame brightness spikes that return to the same picture (not cuts)
  pace            cuts per second, shot-length histogram (stutter <0.27 s, beat 0.27-0.8,
                  hold 0.8-2, hero >2), longest hold
  kicks           low-band onsets of the ref audio (or --song aligned by log-mel xcorr)
  cut_to_kick_ms  signed offset of each cut to the nearest kick (negative = cut early)
  blur_transitions frames where sharpness collapses (<35% of the local median) around a cut
  shake_bursts    runs of high-frequency global jitter (phase correlation between frames)
  captions        RapidOCR at 2 fps: cap height as % of H, box width %, coverage (% frames
                  with text), words per box
  look            per shot: mean saturation, luma, shadow tint (mean BGR of darkest 10%)
Prints a short summary and writes targets.json that the plan step reads.
"""
import argparse, json, subprocess
import numpy as np, cv2

SW, SH = 160, 90


def decode(path, t0=0.0, t1=None, w=SW, h=SH, fps=None):
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-ss", str(t0)] + (["-t", str(t1 - t0)] if t1 else []) + ["-i", path]
    cmd += ["-vf", (f"fps={fps}," if fps else "") + f"scale={w}:{h}:flags=area", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3)


def diff_score(p, q):
    hp = cv2.calcHist([p], [0, 1, 2], None, [8, 8, 8], [0, 256] * 3).ravel()
    hq = cv2.calcHist([q], [0, 1, 2], None, [8, 8, 8], [0, 256] * 3).ravel()
    hd = 0.5 * np.abs(hp / hp.sum() - hq / hq.sum()).sum()
    md = np.abs(p.astype(np.float32) - q).mean() / 80
    return 0.5 * hd + 0.5 * min(md, 1.5)


def cuts_and_flashes(fr, fps, thr=0.35):
    """fr: N x h x w x 3 uint8. Returns (cut frame indices, flash frame indices)."""
    n = len(fr); sc = np.zeros(n)
    for i in range(1, n): sc[i] = diff_score(fr[i - 1], fr[i])
    luma = fr.reshape(n, -1).mean(1)
    # a cut is a spike: over thr, or over 0.18 and well above its local baseline (soft cuts
    # between similar shots score only 0.2-0.3 but their neighbours sit near 0.01)
    cands, last = [], -99
    for i in range(1, n):
        if sc[i] < sc[max(0, i - 2):i + 3].max() or i - last < 4: continue
        base = np.median(np.r_[sc[max(1, i - 7):max(1, i - 1)], sc[i + 2:i + 8]]) if n > 3 else 0
        if sc[i] > thr or (sc[i] >= 0.17 and sc[i] >= 2.0 * base + 0.08):
            cands.append(i); last = i
    cuts, flashes, skip = [], [], set()
    for i in cands:
        if i in skip: continue
        is_flash = False
        if luma[i] - luma[i - 1] > 40:
            for j in range(i + 1, min(n, i + 4)):
                if diff_score(fr[i - 1], fr[j]) < thr:      # picture comes back: a flash, not a cut
                    is_flash = True; skip.update(range(i + 1, j + 1)); break
        (flashes if is_flash else cuts).append(i)
    return cuts, flashes


def kicks_from_audio(path, t0=0.0, dur=None, sr=22050):
    import librosa, scipy.signal as ss
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-ss", str(t0)] + (["-t", str(dur)] if dur else []) + \
          ["-i", path, "-vn", "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"]
    y = np.frombuffer(subprocess.run(cmd, capture_output=True, check=True).stdout, np.float32).copy()
    b, a = ss.butter(4, 150 / (sr / 2), "low"); low = ss.filtfilt(b, a, y)
    env = librosa.onset.onset_strength(y=low, sr=sr, hop_length=128)
    pk = librosa.util.peak_pick(env, pre_max=6, post_max=6, pre_avg=20, post_avg=20, delta=env.std() * 0.6, wait=20)
    tempo, _ = librosa.beat.beat_track(y=y, sr=sr)
    return (librosa.frames_to_time(pk, sr=sr, hop_length=128)).tolist(), float(np.atleast_1d(tempo)[0])


def sharpness(fr):
    return np.array([cv2.Laplacian(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), cv2.CV_32F).var() for f in fr])


def jitter(fr):
    g = [cv2.cvtColor(f, cv2.COLOR_BGR2GRAY).astype(np.float32) for f in fr]
    win = cv2.createHanningWindow((SW, SH), cv2.CV_32F)
    d = [np.zeros(2)] + [np.array(cv2.phaseCorrelate(a, b, win)[0]) for a, b in zip(g, g[1:])]
    return np.array(d)


def ocr_track(path, t0, t1, H):
    try:
        from rapidocr_onnxruntime import RapidOCR
    except Exception as e:
        return {"note": f"OCR skipped ({e.__class__.__name__}); install the ocr extra"}
    eng = RapidOCR(); fr = decode(path, t0, t1, w=960, h=int(round(960 * H[1] / H[0] / 2)) * 2, fps=2)
    caps, widths, words, hit = [], [], [], 0
    for f in fr:
        res, _ = eng(f)
        res = [r for r in (res or []) if r[2] > 0.6 and len(r[1].strip()) >= 2]
        if res: hit += 1
        for box, txt, _ in res:
            b = np.array(box); h = (b[:, 1].max() - b[:, 1].min()) / f.shape[0]; w = (b[:, 0].max() - b[:, 0].min()) / f.shape[1]
            caps.append(h * 0.72 * 100); widths.append(w * 100); words.append(len(txt.split()))
    pct = lambda a, q: round(float(np.percentile(a, q)), 1) if a else None
    return {"samples": len(fr), "coverage_pct": round(100 * hit / max(1, len(fr)), 1),
            "cap_height_pct_H": {"p25": pct(caps, 25), "median": pct(caps, 50), "p90": pct(caps, 90), "max": pct(caps, 100)},
            "box_width_pct_W": {"median": pct(widths, 50), "p90": pct(widths, 90)},
            "words_per_box_median": pct(words, 50)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ref"); ap.add_argument("-o", "--out", required=True); ap.add_argument("--song")
    ap.add_argument("--t0", type=float, default=0.0); ap.add_argument("--t1", type=float)
    ap.add_argument("--thr", type=float, default=0.35); ap.add_argument("--no-ocr", action="store_true")
    a = ap.parse_args()
    pr = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                    "stream=width,height,r_frame_rate:format=duration", "-of", "json", a.ref],
                                   capture_output=True, text=True).stdout)
    s = pr["streams"][0]; nn, dd = s["r_frame_rate"].split("/"); fps = float(nn) / float(dd)
    W, H = int(s["width"]), int(s["height"]); dur = float(pr["format"]["duration"]); t1 = a.t1 or dur
    fr = decode(a.ref, a.t0, t1)
    cuts, flashes = cuts_and_flashes(fr, fps, a.thr)
    ct = [a.t0 + i / fps for i in cuts]
    bounds = [a.t0] + ct + [t1]; shots = np.diff(bounds)
    hist = {"stutter_lt_0.27": int((shots < 0.27).sum()), "beat_0.27_0.8": int(((shots >= 0.27) & (shots < 0.8)).sum()),
            "hold_0.8_2": int(((shots >= 0.8) & (shots < 2)).sum()), "hero_gt_2": int((shots >= 2).sum())}
    # audio: kicks from the ref's own track (the song is in it), or the given song aligned
    kicks, tempo, music_start = [], None, None
    try:
        if a.song:
            import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            from refmatch import song_align
            music_start, _ = song_align(a.ref, a.song)
            k, tempo = kicks_from_audio(a.song, max(0.0, music_start + a.t0), t1 - a.t0)
            kicks = [x + a.t0 for x in k]
        else:
            k, tempo = kicks_from_audio(a.ref, a.t0, t1 - a.t0); kicks = [x + a.t0 for x in k]
    except Exception as e:
        print("audio skipped:", e)
    c2k = [int(round(1000 * (t - kicks[int(np.argmin(np.abs(np.array(kicks) - t)))]))) for t in ct] if kicks else []
    # blur transitions: sharpness collapse within 6 frames of a cut
    shp = sharpness(fr); blur = []
    for i in cuts:
        lo, hi = max(0, i - 8), min(len(fr), i + 8)
        med = np.median(shp[max(0, i - 30):i + 30]) + 1e-6
        if shp[lo:hi].min() < 0.35 * med: blur.append(round(a.t0 + (lo + int(np.argmin(shp[lo:hi]))) / fps, 3))
    # shake bursts: jitter = frame shift minus its 5-frame moving average, outside cuts
    J = jitter(fr); mag = np.linalg.norm(J - cv2.blur(J.astype(np.float32).reshape(-1, 1, 2), (1, 5)).reshape(-1, 2), axis=1)
    for i in cuts + flashes:
        mag[max(0, i - 1):i + 2] = 0
    hot = mag > 2.0; bursts, i = [], 0
    while i < len(hot):
        if hot[i]:
            j = i
            while j + 1 < len(hot) and hot[j + 1:j + 4].any(): j += 1
            if j - i >= 4: bursts.append([round(a.t0 + i / fps, 3), round(a.t0 + j / fps, 3)])
            i = j + 1
        else: i += 1
    # look per shot
    look = []
    for b0, b1 in zip([0] + cuts, cuts + [len(fr)]):
        seg = fr[b0:b1:max(1, (b1 - b0) // 6)]
        hsv = cv2.cvtColor(seg.reshape(-1, SW, 3), cv2.COLOR_BGR2HSV)
        L = hsv[..., 2].ravel(); px = seg.reshape(-1, 3); dark = px[L <= np.percentile(L, 10)]
        look.append({"t0": round(a.t0 + b0 / fps, 3), "dur": round((b1 - b0) / fps, 3), "sat": round(float(hsv[..., 1].mean()), 1),
                     "luma": round(float(L.mean()), 1), "shadow_bgr": [int(x) for x in dark.mean(0)]})
    out = {"ref": a.ref, "fps": fps, "size": [W, H], "span": [a.t0, round(t1, 3)],
           "cuts": [round(t, 3) for t in ct], "n_cuts": len(ct),
           "cuts_per_s": round(len(ct) / (t1 - a.t0), 3),
           "shot_len": {"median": round(float(np.median(shots)), 3), "longest": round(float(shots.max()), 3), "hist": hist},
           "flashes": [round(a.t0 + i / fps, 3) for i in flashes],
           "tempo_librosa_unchecked": tempo, "music_start": music_start, "kicks": [round(k, 3) for k in kicks],
           "cut_to_kick_ms": c2k,
           "cut_to_kick_summary": {"median": int(np.median(c2k)), "within_50ms_pct": round(100 * np.mean(np.abs(c2k) <= 50), 1)} if c2k else None,
           "blur_transitions": blur, "shake_bursts": bursts, "look": look}
    if not a.no_ocr:
        out["captions"] = ocr_track(a.ref, a.t0, t1, (W, H))
    json.dump(out, open(a.out, "w"), indent=1)
    print(json.dumps({k: out[k] for k in ("n_cuts", "cuts_per_s", "shot_len", "cut_to_kick_summary")} |
                     {"n_flashes": len(out["flashes"]), "n_blur": len(blur), "n_shake": len(bursts),
                      "captions": out.get("captions", {}).get("cap_height_pct_H")}))


if __name__ == "__main__":
    main()
