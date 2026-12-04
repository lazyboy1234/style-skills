# /// script
# requires-python = ">=3.10"
# dependencies = ["librosa>=0.10", "numpy", "soundfile", "matplotlib"]
# ///
"""Beat grid of the exact song segment the edit uses, fitted to the drum attacks at 1 ms.

beatmap.py tracks the whole song with librosa at about 11 ms frames; its grid sat 30 to 130 ms
off the drums on "zany - slowed" (owner 2026-12-02: "the beat ain't on time"). This reads the
segment exactly as render_edl.py loads it (same -ss start, same duration), builds an onset
strength curve at 1 ms hops (spectral flux, full band and under 200 Hz), fits a straight grid
t = t0 + k * P by maximising the onset strength on the grid (a comb search over tempo and phase),
then finds the real attack near every beat and half beat and reports how far it sits from the
grid. The plot shows the attacks against the grid so you can see they line up.

  uv run kickgrid.py SONG --start S --dur D --bpm 99.4 -o work/grid.json --plot work/grid.png

Times out are edit times (0 = first sample of the segment). "beats": grid beats, "half": half
beats, "attacks": for each grid point the measured attack and its offset, "fit": median and max
offset (ms) of the strong attacks.
"""
import argparse, json, subprocess
import numpy as np

SR = 48000
HOP = 48  # 1 ms


def decode(path, start, dur):
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{start:.4f}", "-i", path, "-t", f"{dur:.4f}",
           "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"]
    return np.frombuffer(subprocess.run(cmd, capture_output=True, check=True).stdout, np.float32).copy()


def onset_curves(x):
    import librosa
    S = librosa.feature.melspectrogram(y=x, sr=SR, n_fft=1024, hop_length=HOP, n_mels=64, fmax=12000, center=True)
    L = librosa.power_to_db(S)
    freqs = librosa.mel_frequencies(n_mels=64, fmax=12000)
    flux = np.maximum(0, np.diff(L, axis=1, prepend=L[:, :1]))
    full = flux.mean(axis=0)
    low = flux[freqs < 200].mean(axis=0)
    sm = lambda v: np.convolve(v, np.ones(5) / 5, mode="same")
    return sm(full), sm(low)


def comb(o, P, t0, n):
    idx = np.round((t0 + np.arange(n) * P) * 1000).astype(int)
    idx = idx[(idx >= 0) & (idx < len(o))]
    return o[idx].mean() if len(idx) else 0


def fit_grid(o, dur, P0):
    best = (-1, P0, 0.0)
    for P in np.arange(P0 * 0.985, P0 * 1.015, 0.0002):
        n = int(dur / P) + 1
        for t0 in np.arange(0, P, 0.001):
            s = comb(o, P, t0, n)
            if s > best[0]:
                best = (s, P, t0)
    return best[1], best[2]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("song"); ap.add_argument("--start", type=float, required=True); ap.add_argument("--dur", type=float, required=True)
    ap.add_argument("--bpm", type=float, required=True, help="tempo hint from beatmap.py")
    ap.add_argument("-o", "--out", required=True); ap.add_argument("--plot")
    a = ap.parse_args()
    x = decode(a.song, a.start, a.dur)
    full, low = onset_curves(x)
    o = full / full.max() + low / low.max()
    P, t0 = fit_grid(o, a.dur, 60 / a.bpm)
    n = int(a.dur / P) + 1
    # which lattice (t0 or t0+P/2) is the beat: the one with more low-band (kick) energy
    if comb(low, P, (t0 + P / 2) % P, n) > comb(low, P, t0, n):
        t0 = (t0 + P / 2) % P
    beats = [round(t0 + k * P, 4) for k in range(int((a.dur - t0) / P) + 1)]
    half = [round(b + P / 2, 4) for b in beats if b + P / 2 < a.dur]
    if t0 - P / 2 >= 0:
        half.insert(0, round(t0 - P / 2, 4))
    att, thr = [], np.percentile(o, 95)
    for kind, pts in (("beat", beats), ("half", half)):
        for g in pts:
            i0, i1 = max(0, int(g * 1000) - 45), min(len(o), int(g * 1000) + 46)
            if i1 <= i0:
                continue
            j = i0 + int(np.argmax(o[i0:i1]))
            att.append({"grid": kind, "t_grid": g, "t_attack": round(j / 1000, 4), "off_ms": round(j - g * 1000, 1),
                        "strength": round(float(o[j]), 3), "strong": bool(o[j] >= thr)})
    att.sort(key=lambda r: r["t_grid"])
    strong = [abs(r["off_ms"]) for r in att if r["strong"]]
    out = {"song": a.song, "start": a.start, "dur": a.dur, "bpm": round(60 / P, 3), "beat_s": round(P, 5), "t0": round(t0, 4),
           "beats": beats, "half": half, "attacks": att,
           "fit": {"strong_attacks": len(strong), "median_ms": round(float(np.median(strong)), 1) if strong else None,
                   "max_ms": round(float(np.max(strong)), 1) if strong else None,
                   "within_1_frame": int(sum(1 for s in strong if s <= 16.7))}}
    json.dump(out, open(a.out, "w"), indent=1)
    f = out["fit"]
    print(f"grid {60 / P:.3f} BPM, beat {P:.4f}s, first beat {t0:.4f}s; strong attacks {f['strong_attacks']}: "
          f"offset median {f['median_ms']} ms, max {f['max_ms']} ms, within 1 frame {f['within_1_frame']}")
    if a.plot:
        import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
        tt = np.arange(len(o)) / 1000
        fig, ax = plt.subplots(2, 1, figsize=(22, 7), gridspec_kw={"height_ratios": [3, 2]})
        ax[0].plot(tt, full / full.max(), color="#7a7", lw=0.5, label="onset strength, full band")
        ax[0].plot(tt, -low / low.max(), color="#c22", lw=0.6, label="onset strength under 200 Hz (kick, 808), drawn down")
        for b in beats: ax[0].axvline(b, color="#06c", lw=0.8)
        for b in half: ax[0].axvline(b, color="#06c", lw=0.5, ls=":")
        s = [r for r in att if r["strong"]]
        ax[0].scatter([r["t_attack"] for r in s], [1.05] * len(s), color="k", s=10, label="strong attack")
        ax[0].set_xlim(0, a.dur); ax[0].legend(loc="lower right", fontsize=8)
        ax[0].set_title(f"drum attacks vs grid (blue beats, dotted half beats), {60 / P:.2f} BPM")
        ax[1].bar([r["t_grid"] for r in att], [r["off_ms"] for r in att], width=0.06,
                  color=["#2a2" if abs(r["off_ms"]) <= 16.7 else "#d80" for r in att])
        ax[1].axhline(16.7, color="#c22", lw=0.5, ls="--"); ax[1].axhline(-16.7, color="#c22", lw=0.5, ls="--")
        ax[1].set_xlim(0, a.dur); ax[1].set_ylim(-50, 50); ax[1].set_ylabel("attack minus grid, ms")
        fig.tight_layout(); fig.savefig(a.plot, dpi=90)
        print("plot:", a.plot)


if __name__ == "__main__":
    main()
