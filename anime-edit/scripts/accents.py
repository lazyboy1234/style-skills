# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "librosa", "soundfile", "pillow"]
# ///
"""Music accents for cutting: beat grid + tempo check + kicks + strong onsets + off-beats + words + sections.

  uv run --with "beat_this @ git+https://github.com/CPJKU/beat_this" --with torch --with torchaudio \
         --with soundfile --with soxr --with rotary-embedding-torch --with einops --with librosa --with pillow \
         scripts/accents.py SONG.wav --start 0 --dur 37.6 --fps 60 -o work/accents.json --sheet work/accents.png

  Options: --words words.json (whisper words, song seconds unless --words-edit-time), --stems drums.wav
  (kick band from the drum stem), --bpm-hint 96 (only breaks ties), --sections "0:intro,8.6:verse,20.7:drop"
  (manual section map, edit seconds), --no-beat-this (librosa grid, lower quality), --device cpu|mps|cuda.
  SONG may be any file ffmpeg reads (an .mp4 reference works: its audio is used). Read in place, never copied.

What it does (references/cuts.md, references/cuts.md):
  1. Grid: beat_this beats + downbeats (MIT, final0 checkpoint). Its times sit on a 20 ms grid, so a constant
     tempo line (period, t0) is FITTED by least squares with outlier rejection; raw times are never snapped to.
  2. Tempo check: the fitted BPM is compared with the kick autocorrelation tempo. When the ratio is near
     4/3, 3/4, 2, 1/2, 3/2 or 2/3, every candidate tempo is scored by kicks within 40 ms of its grid (chance-
     corrected) and the best one wins, with a WARNING (FicTic "The Big Three": librosa says 129, true 95.7).
  3. Kicks: positive flux of the < 150 Hz band; attack = backtracked rise start of the low-passed envelope.
  4. Strong: top 30% of full-band onset strength. Offbeat: strong onsets on an eighth or sixteenth between beats.
  5. Words: given word onsets (weight 2). 6. Sections: novelty on bar-synchronous chroma + RMS; drop = largest
     RMS rise. Weights: section/drop 5, kick on a beat 4, strong (or kick off the beat) 3, word 2,
     offbeat strong 2, beat 1, half beat 0.5.

Output accents.json (edit timeline: 0 = --start in the song):
  {"song", "start", "dur", "fps", "bpm", "period", "t0", "meter", "beats", "downbeats", "sections": [{"t","label"}],
   "drop", "tempo_check": {...}, "accents": [{"t", "attack", "kind", "kinds", "w", "frame"}]}
  "attack" is the rise start; cut frames are floor(attack*fps) - lead (0-2 frames at 60 fps), never later.
"""
import argparse, json, math, os, subprocess, sys
import numpy as np

SR = 44100
KIND_W = {"section": 5, "drop": 5, "kick": 4, "strong": 3, "word": 2, "offbeat": 2, "beat": 1, "half": 0.5}


def frame_of(t, fps):
    return int(math.floor(t * fps + 1e-6))


def load(path, start=0.0, dur=None, sr=SR):
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{start:.4f}", "-i", path]
    if dur:
        cmd += ["-t", f"{dur:.4f}"]
    cmd += ["-vn", "-f", "f32le", "-ac", "1", "-ar", str(sr), "-"]
    return np.frombuffer(subprocess.run(cmd, capture_output=True, check=True).stdout, np.float32).astype(np.float64)


# ---------------------------------------------------------------- grid
def fit_grid(times, period=None):
    """Least-squares constant-tempo line through beat times. Returns (period, t0, residuals_s)."""
    b = np.asarray(sorted(times), float)
    if len(b) < 3:
        raise ValueError("need 3+ beats")
    p = period or float(np.median(np.diff(b)))
    keep = np.ones(len(b), bool)
    # beat indices from cumulative rounded gaps, so a small period error never drifts a whole beat
    n = np.r_[0, np.cumsum(np.maximum(1, np.round(np.diff(b) / p)))]
    for _ in range(4):
        A = np.c_[n[keep], np.ones(keep.sum())]
        (p, t0), *_ = np.linalg.lstsq(A, b[keep], rcond=None)
        res = b - (t0 + n * p)
        keep = np.abs(res) < max(0.035, 3 * np.std(res[keep]))
        n = np.round((b - t0) / p)
    t0 = t0 + n.min() * p  # first grid point at/near the first detected beat
    return float(p), float(t0), res


def grid_points(p, t0, dur):
    k0 = int(math.ceil((-t0) / p - 1e-9))
    return np.array([t0 + k * p for k in range(k0, int((dur - t0) / p) + 1)])


def onset_env(y, sr, hop, band=None, n_fft=2048, percussive=False):
    """Log spectral flux. percussive=True keeps only the HPSS percussive part, so bass NOTES stop reading as kicks."""
    import librosa
    S = np.abs(librosa.stft(y, n_fft=n_fft, hop_length=hop))
    if percussive:
        _, S = librosa.decompose.hpss(S, margin=2.0)
    if band:
        f = librosa.fft_frequencies(sr=sr, n_fft=n_fft)
        S = S[(f >= band[0]) & (f < band[1])]
    L = np.log1p(100 * S)
    flux = np.maximum(0, np.diff(L, axis=1)).sum(0)
    return np.r_[0, flux]


def autocorr_bpm(env, hop_s, lo=70, hi=180):
    e = env - env.mean()
    ac = np.correlate(e, e, "full")[len(e) - 1:]
    lags = np.arange(len(ac)) * hop_s
    ok = (lags >= 60 / hi) & (lags <= 60 / lo)
    i = np.argmax(ac * ok)
    # parabolic refine
    if 0 < i < len(ac) - 1:
        a, b, c = ac[i - 1], ac[i], ac[i + 1]
        i = i + 0.5 * (a - c) / (a - 2 * b + c + 1e-12)
    return 60 / (i * hop_s)


def grid_score(kicks, p, dur, win=0.040):
    """Best phase for period p and chance-corrected share of kicks within win of a grid point."""
    k = np.asarray(kicks)
    if len(k) == 0:
        return 0.0, 0.0
    ph = (k % p) / p * 2 * np.pi
    t0 = (np.angle(np.exp(1j * ph).mean()) % (2 * np.pi)) / (2 * np.pi) * p
    d = np.abs(((k - t0 + p / 2) % p) - p / 2)
    hit = float((d <= win).mean())
    return hit - min(1.0, 2 * win / p), t0


def tempo_check(p_fit, kicks, kick_env, hop_s, dur, hint=None):
    bpm_fit = 60 / p_fit
    bpm_ac = autocorr_bpm(kick_env, hop_s)
    r = bpm_fit / bpm_ac
    rel = {"1": 1.0, "4/3": 4 / 3, "3/4": 3 / 4, "2": 2.0, "1/2": 0.5, "3/2": 1.5, "2/3": 2 / 3}
    near = [k for k, v in rel.items() if k != "1" and abs(r / v - 1) < 0.06]
    cands = {"fit": bpm_fit}
    if near:  # candidates: the fit, the kick tempo, and fit/ratio
        cands["kick_autocorr"] = bpm_ac
        for k in near:
            cands[f"fit/({k})"] = bpm_fit / rel[k]
    scores = {}
    for name, bpm in cands.items():
        s, _ = grid_score(kicks, 60 / bpm, dur)
        if hint:
            s += 0.02 * (abs(bpm - hint) < 3)
        scores[name] = round(s, 4)
    best = max(scores, key=lambda n: (scores[n], n == "fit"))
    return {"bpm_fit": round(bpm_fit, 3), "bpm_kick_autocorr": round(bpm_ac, 3), "ratio": round(r, 3),
            "suspect": near, "candidates": {k: round(v, 3) for k, v in cands.items()}, "scores": scores,
            "chosen": best, "bpm": cands[best], "warning": best != "fit"}


# ---------------------------------------------------------------- onsets with attacks
def peaks(env, hop_s, min_gap_s=0.09, k=1.2, win_s=1.0, rel=0.0):
    """Adaptive peak pick: above median + k*MAD, local max within min_gap, and >= rel x the max within +-win_s."""
    w = max(3, int(win_s / hop_s))
    med = np.array([np.median(env[max(0, i - w):i + w]) for i in range(len(env))])
    mad = np.array([np.median(np.abs(env[max(0, i - w):i + w] - med[i])) for i in range(len(env))])
    thr = med + k * (mad + 1e-9) + 0.02 * env.max()
    out, last = [], -1e9
    g = int(min_gap_s / hop_s)
    for i in range(1, len(env) - 1):
        if env[i] > thr[i] and env[i] >= env[max(0, i - g):i + g + 1].max() and env[i] >= rel * env[max(0, i - w):i + w].max():
            if i - last >= g:
                out.append(i); last = i
    return np.array(out, int)


def lowpass(y, sr, fc):
    Y = np.fft.rfft(y)
    f = np.fft.rfftfreq(len(y), 1 / sr)
    Y *= 1 / (1 + (f / fc) ** 8)
    return np.fft.irfft(Y, len(y))


def envelope(y, sr, hop_s=0.001, win_s=0.004):
    h, w = max(1, int(hop_s * sr)), max(2, int(win_s * sr))
    c = np.cumsum(np.r_[0, y ** 2])
    idx = np.arange(0, len(y) - w, h)
    return np.sqrt((c[idx + w] - c[idx]) / w), h / sr, w / sr / 2   # true hop (int samples), never the nominal one


def attack_of(t_peak, env, ehop, eoff, back=0.03, fwd=0.09, valley=0.08, frac=0.05):
    """Rise start of an onset. STFT flux peaks from a centred window sit up to ~45 ms EARLY, so: find the
    envelope max in [t-back, t+fwd], then the valley in the `valley` seconds before it, then the first sample
    above valley + frac*(max-valley). Checked on Body Rock: lands within ~5 ms of the kick click."""
    i0, i1 = max(0, int((t_peak - back) / ehop)), min(len(env) - 1, int((t_peak + fwd) / ehop))
    if i1 - i0 < 3:
        return t_peak
    im = i0 + int(np.argmax(env[i0:i1]))
    v0 = max(0, im - int(valley / ehop))
    lo = v0 + int(np.argmin(env[v0:im + 1]))
    lv, hv = env[lo], env[im]
    j = lo + int(np.argmax(env[lo:im + 1] > lv + frac * (hv - lv)))
    return j * ehop + eoff


# ---------------------------------------------------------------- sections
def sections(y, sr, downbeats, dur, manual=None):
    if manual:
        out = []
        for part in manual.split(","):
            t, lab = part.split(":")
            out.append({"t": float(t), "label": lab.strip()})
        return out, next((s["t"] for s in out if s["label"] == "drop"), None)
    import librosa
    hop = 512
    chroma = librosa.feature.chroma_stft(y=y, sr=sr, hop_length=hop)
    rms = librosa.feature.rms(y=y, hop_length=hop)[0]
    ft = np.arange(len(rms)) * hop / sr
    db = [t for t in downbeats if t < dur - 0.5]
    if len(db) < 4:
        return [{"t": 0.0, "label": "intro"}], None
    edges = list(db) + [dur]
    F, E = [], []
    for a, b in zip(edges, edges[1:]):
        m = (ft >= a) & (ft < b)
        F.append(np.r_[chroma[:, m].mean(1), 3 * np.log1p(20 * rms[m].mean())]); E.append(rms[m].mean())
    F, E = np.array(F), np.array(E)
    Fn = F / (np.linalg.norm(F, axis=1, keepdims=True) + 1e-9)
    nov = np.zeros(len(F))
    for i in range(1, len(F)):
        a, b = Fn[max(0, i - 2):i].mean(0), Fn[i:i + 2].mean(0)
        nov[i] = 1 - float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))
    rise = np.array([np.log((E[i:i + 2].mean() + 1e-6) / (E[max(0, i - 2):i].mean() + 1e-6)) if i else 0 for i in range(len(E))])
    drop_i = int(np.argmax(rise[1:]) + 1)
    score = nov / (nov.max() + 1e-9) + np.maximum(rise, 0) / (rise.max() + 1e-9)
    cut = [0] + [i for i in range(2, len(F) - 1) if score[i] >= score[max(1, i - 2):i + 3].max() and score[i] > 0.6]
    if drop_i not in cut:
        cut.append(drop_i)
    cut = sorted(set(cut))
    # merge sections shorter than 2 bars (drop wins)
    merged = []
    for i in cut:
        if merged and i - merged[-1] < 2 and not (i == drop_i and merged[-1] == 0):
            if i == drop_i:
                merged[-1] = i
            continue
        merged.append(i)
    Edrop = E[drop_i:drop_i + 4].mean()
    out = []
    for j, i in enumerate(merged):
        nxt = merged[j + 1] if j + 1 < len(merged) else len(E)
        e = E[i:nxt].mean()
        if j == 0:
            lab = "intro"
        elif i == drop_i:
            lab = "drop"
        elif nxt == drop_i:
            lab = "build"
        elif i > drop_i:
            lab = "drop" if e > 0.75 * Edrop else "outro"
        else:
            lab = "verse"
        out.append({"t": round(float(edges[i]) if i else 0.0, 4), "label": lab})
    return out, round(float(edges[drop_i]), 4)


# ---------------------------------------------------------------- main
def beat_this_grid(y, sr, device):
    from beat_this.inference import Audio2Beats
    import torch
    if device == "auto":
        device = "cuda" if torch.cuda.is_available() else ("mps" if torch.backends.mps.is_available() else "cpu")
    a2b = Audio2Beats(checkpoint_path="final0", device=device, dbn=False)
    b, d = a2b(y.astype(np.float32), sr)
    return np.asarray(b, float), np.asarray(d, float), device


def librosa_grid(y, sr):
    import librosa
    _, bt = librosa.beat.beat_track(y=y, sr=sr, units="time")
    bt = np.asarray(bt, float)
    return bt, bt[::4], "librosa"


def analyse(y, sr, fps=60, use_bt=True, device="auto", stems=None, words=None, bpm_hint=None, manual_sections=None,
            log=print):
    dur = len(y) / sr
    if use_bt:
        try:
            bts, dbs, dev = beat_this_grid(y, sr, device)
        except ImportError:
            log("beat_this not installed: falling back to librosa (install the beats extra for the real grid)")
            bts, dbs, dev = librosa_grid(y, sr)
    else:
        bts, dbs, dev = librosa_grid(y, sr)
    p, t0, res = fit_grid(bts)
    # kicks
    hop = 256; hop_s = hop / sr
    yk = stems if stems is not None else y
    kenv = onset_env(yk, sr, hop, band=(30, 150), n_fft=4096, percussive=True)
    kp = peaks(kenv, hop_s, min_gap_s=0.18, k=2.5, rel=0.45)
    lp = lowpass(yk, sr, 150)
    env_k, ehop, eoff = envelope(lp, sr, win_s=0.016)   # 16 ms: one 60 Hz cycle, no ripple
    # STFT flux peaks (centred 93 ms window) can sit up to ~45 ms off: search both sides for the rise
    kicks = [(attack_of(i * hop_s, env_k, ehop, eoff), i * hop_s, float(kenv[i])) for i in kp]
    # tempo check
    tc = tempo_check(p, [k[0] for k in kicks], kenv, hop_s, dur, bpm_hint)
    if tc["warning"]:
        log(f"WARNING tempo check: grid said {tc['bpm_fit']:.2f} BPM, kicks say {tc['bpm_kick_autocorr']:.2f}; "
            f"chose {tc['chosen']} = {tc['bpm']:.2f} BPM")
        p_new = 60 / tc["bpm"]
        # re-fit the phase on the beat_this beats that sit on the new grid, else on the kicks
        _, kt0 = grid_score([k[0] for k in kicks], p_new, dur)
        p, t0 = p_new, kt0 % p_new
    beats = grid_points(p, t0, dur)
    # downbeats: phase of the beat_this downbeats on the fitted grid
    meter = int(round(np.median(np.diff(dbs)) / p)) if len(dbs) > 2 else 4
    meter = meter if meter in (2, 3, 4, 6) else 4
    if len(dbs) and not tc["warning"]:
        idx = np.round((dbs - t0) / p).astype(int) % meter
        ph = int(np.bincount(idx, minlength=meter).argmax())
    else:  # strongest kicks decide the bar phase
        idx = np.round((np.array([k[0] for k in kicks]) - t0) / p).astype(int) % meter if kicks else np.zeros(1, int)
        ph = int(np.bincount(idx, minlength=meter).argmax())
    k0 = int(round((beats[0] - t0) / p))
    downbeats = np.array([b for j, b in enumerate(beats) if (k0 + j - ph) % meter == 0])
    # strong onsets (full band)
    fenv = onset_env(y, sr, hop)
    fp = peaks(fenv, hop_s, min_gap_s=0.07, k=1.0)
    env_f, _, _ = envelope(y, sr, win_s=0.008)
    if len(fp):
        cut30 = np.quantile(fenv[fp], 0.70)
        strong = [(attack_of(i * hop_s, env_f, ehop, eoff, fwd=0.06, valley=0.05), i * hop_s, float(fenv[i])) for i in fp if fenv[i] >= cut30]
    else:
        strong = []
    sec, drop = sections(y, sr, downbeats, dur, manual_sections)

    acc = []
    def add(t, attack, kind, w, **kw):
        acc.append({"t": round(t, 4), "attack": round(max(0.0, attack), 4), "kind": kind, "w": w, **kw})

    def beat_dist(t):
        d = np.abs(beats - t); return float(d.min()) if len(d) else 9

    def sub_phase(t):
        u = ((t - t0) / p) % 1.0
        return min(abs(u - 0.5), abs(u - 0.25), abs(u - 0.75))

    for a, t, s in kicks:
        if beat_dist(a) <= 0.05:
            add(t, a, "kick", 4)
        else:
            add(t, a, "kick", 3, offbeat=bool(sub_phase(a) * p <= 0.04))
    for a, t, s in strong:
        if beat_dist(a) > 0.05 and sub_phase(a) * p <= 0.04:
            add(t, a, "offbeat", 2)
        add(t, a, "strong", 3)
    for w in words or []:
        add(w["t"], w["t"], "word", 2, word=w.get("w"))
    for b in beats:
        add(b, b, "beat", 1, downbeat=bool(np.min(np.abs(downbeats - b)) < 1e-3) if len(downbeats) else False)
        if b + p / 2 < dur:
            add(b + p / 2, b + p / 2, "half", 0.5)
    for s in sec:
        lab = "drop" if (drop is not None and abs(s["t"] - drop) < 1e-3) else "section"
        add(s["t"], s["t"], lab, 5, label=s["label"])
    # merge accents whose attacks lie within 25 ms; the heaviest keeps its attack, kinds are pooled
    acc.sort(key=lambda a: a["attack"])
    merged = []
    for a in acc:
        if merged and a["attack"] - merged[-1]["_a0"] <= 0.025:
            m = merged[-1]
            m["kinds"] = sorted(set(m["kinds"]) | {a["kind"]})
            if a["kind"] in ("section", "drop"):
                m["label"] = a.get("label")
            better = a["w"] > m["w"] or (a["w"] == m["w"] and a["kind"] == "kick")
            onset_kind = a["kind"] in ("kick", "strong", "offbeat", "word")
            if better:
                keep_attack = m["attack"] if (a["kind"] in ("section", "drop", "beat") and m["kind"] in ("kick", "strong", "offbeat")) else a["attack"]
                for k in ("t", "kind", "w"):
                    m[k] = a[k]
                m["attack"] = keep_attack
            elif onset_kind and m["kind"] in ("section", "drop", "beat", "half"):
                m["attack"] = a["attack"]  # a real onset beats a grid time for the attack
            # weights stack a little: a kick on a section start is 5, a kick + strong on a beat stays 4
            if {"kick", "strong"} <= set(m["kinds"]) and m["w"] < 4:
                m["w"] = 4 if beat_dist(m["attack"]) <= 0.05 else 3
            continue
        a["kinds"] = [a["kind"]]; a["_a0"] = a["attack"]
        merged.append(a)
    for m in merged:
        m.pop("_a0", None)
        m["frame"] = frame_of(m["attack"], fps)
    return {"fps": fps, "bpm": round(60 / p, 3), "period": round(p, 6), "t0": round(t0, 5), "meter": meter,
            "grid_source": dev if dev == "librosa" else f"beat_this final0 ({dev})",
            "grid_residual_ms": round(float(np.median(np.abs(res))) * 1000, 2),
            "beats": [round(float(b), 4) for b in beats], "downbeats": [round(float(b), 4) for b in downbeats],
            "sections": sec, "drop": drop, "tempo_check": tc,
            "counts": {k: sum(1 for m in merged if k in m["kinds"]) for k in KIND_W},
            "accents": merged}


def sheet(res, y, sr, path, start=0.0):
    from PIL import Image, ImageDraw
    dur = len(y) / sr
    W, H = 2400, 520
    im = Image.new("RGB", (W, H), (16, 16, 20)); d = ImageDraw.Draw(im)
    X = lambda t: int(t / dur * (W - 20)) + 10
    n = W - 20; step = max(1, len(y) // n)
    env = np.abs(y[: step * n]).reshape(n, step).max(1)
    env = env / (env.max() + 1e-9)
    for i, v in enumerate(env):
        d.line([(10 + i, 330 - v * 110), (10 + i, 330 + v * 110)], fill=(70, 80, 95))
    for b in res["beats"]:
        d.line([(X(b), 210), (X(b), 450)], fill=(55, 55, 70))
    for b in res["downbeats"]:
        d.line([(X(b), 200), (X(b), 460)], fill=(120, 120, 150), width=2)
    col = {"kick": (255, 70, 60), "strong": (255, 200, 60), "offbeat": (80, 220, 255), "word": (180, 120, 255),
           "section": (255, 255, 255), "drop": (255, 0, 200)}
    rows = {"section": 40, "drop": 40, "kick": 80, "strong": 115, "offbeat": 150, "word": 185}
    for a in res["accents"]:
        for k in a["kinds"]:
            if k in rows:
                x = X(a["attack"]); y0 = rows[k]
                d.rectangle([x - 2, y0, x + 2, y0 + 24], fill=col[k])
                if k in ("section", "drop"):
                    d.text((x + 5, y0 + 4), a.get("label") or k, fill=col[k])
    for k, y0 in [("section/drop", 40), ("kick", 80), ("strong", 115), ("offbeat", 150), ("word", 185)]:
        d.text((W - 110, y0 + 6), k, fill=(200, 200, 200))
    for s in range(int(dur) + 1):
        d.text((X(s) + 2, 470), f"{s + start:.0f}s", fill=(150, 150, 150))
    tc = res["tempo_check"]
    d.text((10, 8), f"{res['bpm']:.2f} BPM ({res['grid_source']}), meter {res['meter']}, drop {res['drop']}, "
                    f"tempo check {tc['chosen']} (fit {tc['bpm_fit']}, kicks {tc['bpm_kick_autocorr']}), "
                    f"{res['counts']['kick']} kicks {res['counts']['strong']} strong {res['counts']['offbeat']} offbeat",
           fill=(230, 230, 230))
    im.save(path)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("song")
    ap.add_argument("--start", type=float, default=0.0); ap.add_argument("--dur", type=float, default=None)
    ap.add_argument("--fps", type=float, default=60)
    ap.add_argument("--words"); ap.add_argument("--words-edit-time", action="store_true")
    ap.add_argument("--stems", help="drum stem (same timeline as SONG) for the kick band")
    ap.add_argument("--bpm-hint", type=float); ap.add_argument("--sections")
    ap.add_argument("--no-beat-this", action="store_true"); ap.add_argument("--device", default="auto")
    ap.add_argument("-o", "--out", required=True); ap.add_argument("--sheet")
    a = ap.parse_args()
    y = load(a.song, a.start, a.dur)
    st = load(a.stems, a.start, a.dur) if a.stems else None
    words = None
    if a.words:
        ws = json.load(open(a.words))
        ws = ws.get("words", ws) if isinstance(ws, dict) else ws
        off = 0.0 if a.words_edit_time else a.start
        words = [{"t": float(w.get("t", w.get("start"))) - off, "w": w.get("w", w.get("word"))} for w in ws]
        words = [w for w in words if 0 <= w["t"] < len(y) / SR]
    res = analyse(y, SR, a.fps, not a.no_beat_this, a.device, st, words, a.bpm_hint, a.sections)
    res = {"song": os.path.abspath(a.song), "start": a.start, "dur": round(len(y) / SR, 4), **res}
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    json.dump(res, open(a.out, "w"), indent=1)
    if a.sheet:
        sheet(res, y, SR, a.sheet, a.start)
    c = res["counts"]
    print(f"accents: {res['bpm']:.3f} BPM ({res['grid_source']}, residual {res['grid_residual_ms']} ms), "
          f"tempo check {res['tempo_check']['chosen']}, {len(res['beats'])} beats, {len(res['downbeats'])} bars, "
          f"{c['kick']} kicks, {c['strong']} strong, {c['offbeat']} offbeat, {c['word']} words, "
          f"sections {[(s['t'], s['label']) for s in res['sections']]}, drop {res['drop']} -> {a.out}")


if __name__ == "__main__":
    main()
