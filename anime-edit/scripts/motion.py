# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "scipy", "matplotlib"]
# ///
"""Audio-driven motion engine (owner 2026-12-02: "the effects seem weak comapred ot the audio movemenr wise").

  uv run motion.py SONG --start S --dur D [--fps 60] [--cuts planned.json] [--beats beats.json [--beats-song-time]]
                   [--no-whip 11.65,11.70] [--drops 10.457,18.123] [--gain 1.0] [--sections sections.json]
                   -o work/motion.json [--plot work/motion.png]

1. Analyses the song window: RMS energy envelope (per frame, 0..1), section energy (1.5 s), onsets per band
   (kick/bass < 150 Hz, snare 150 Hz..5 kHz body+crack, hat > 6 kHz) with strength 0..1, drops (low band
   jumps 6 dB+ from the second before), quiet stretches (energy < 0.25 for 1 s+).
2. Writes per-frame camera curves the renderer adds to every shot (EDL key "camera": "work/motion.json"):
     z  zoom (1 = none, added to push/fx), x, y  offset in frame fractions, r  roll in degrees.
   Built from: a slow drift and handheld float on every frame (never still; bigger when louder),
   a zoom punch with spring recovery and a shake burst on every kick (sized by strength x section energy),
   a roll snap on every snare (alternating side), a micro bump on hats, a whip / zoom / roll transition
   across every cut (skip with --no-whip), and a big punch + shake + roll on each drop.
   The renderer turns frame-to-frame camera speed into real motion blur (shutter blur).
3. Suggests speed ramps per shot (slow into the hit, fast out of it) under "ramps" (shot index -> keyframes).
All times are edit times (0 = first frame). Same input, same output (fixed seed).
"""
import argparse, json, subprocess
import numpy as np
from scipy.ndimage import uniform_filter1d, maximum_filter1d

SR = 22050


def load(path, start, dur):
    raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{start:.4f}", "-i", path, "-t", f"{dur:.4f}",
                          "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).astype(np.float64)


def norm01(x, lo=10, hi=97):
    a, b = np.percentile(x, lo), np.percentile(x, hi)
    return np.clip((x - a) / (b - a + 1e-9), 0, 1)


def analyse(y, fps, n):
    hop = SR / fps
    win = 2048
    spec = np.zeros((n, win // 2 + 1))
    w = np.hanning(win)
    rms = np.zeros(n)
    for i in range(n):
        s = y[int(i * hop) - win // 2 if int(i * hop) >= win // 2 else 0: int(i * hop) + win // 2]
        if len(s) < win:
            s = np.r_[s, np.zeros(win - len(s))]
        rms[i] = np.sqrt(np.mean(s ** 2) + 1e-12)
        spec[i] = np.abs(np.fft.rfft(s * w))
    freqs = np.fft.rfftfreq(win, 1 / SR)
    db = 20 * np.log10(rms + 1e-9)
    energy = uniform_filter1d(norm01(db, 5, 99), max(1, int(0.12 * fps)))
    section = uniform_filter1d(energy, max(1, int(1.5 * fps)))
    bands = {"kick": (20, 150), "snare": (150, 5000), "hat": (6000, 11000)}
    on = {}
    for name, (lo, hi) in bands.items():
        m = (freqs >= lo) & (freqs < hi)
        e = np.log1p(spec[:, m].sum(axis=1))
        flux = np.r_[0, np.maximum(0, np.diff(e))]
        if name == "snare":   # snare = broadband crack: needs the band to rise while the low band does not dominate
            flux = flux * 1.0
        thr = uniform_filter1d(flux, int(0.5 * fps)) + 1.4 * np.std(flux) * 0.5
        gap = {"kick": 0.16, "snare": 0.16, "hat": 0.08}[name]
        pk = (flux == maximum_filter1d(flux, max(3, int(gap * fps)))) & (flux > thr) & (flux > np.percentile(flux, 75))
        idx = np.where(pk)[0]
        st = norm01(flux[idx], 0, 100) if len(idx) > 1 else np.ones(len(idx))
        on[name] = [(round(i / fps, 4), round(float(0.35 + 0.65 * s), 3)) for i, s in zip(idx, st)]
        on[name + "_flux"] = flux
    allf = on["kick_flux"] / (on["kick_flux"].std() + 1e-9) + on["snare_flux"] / (on["snare_flux"].std() + 1e-9)
    low = uniform_filter1d(np.log1p(spec[:, (freqs >= 20) & (freqs < 150)].sum(axis=1)), int(0.1 * fps))
    k = fps
    drops = []
    for i in range(k, n - k // 2):
        before, after = low[i - k:i - 2].mean(), low[i:i + k // 2].mean()
        if after - before > 0.69 and (not drops or i / fps - drops[-1] > 2.0):   # ~6 dB in log1p power terms
            drops.append(round(i / fps, 4))
    quiet, q0 = [], None
    for i in range(n):
        if energy[i] < 0.25 and q0 is None:
            q0 = i
        if (energy[i] >= 0.25 or i == n - 1) and q0 is not None:
            if i - q0 > fps:
                quiet.append([round(q0 / fps, 3), round(i / fps, 3)])
            q0 = None
    return dict(energy=energy, section=section, db=db, kicks=on["kick"], snares=on["snare"], hats=on["hat"],
                kick_flux=on["kick_flux"], all_flux=allf, drops=drops, quiet=quiet)


def beat_pulses(A, beats, fps, n):
    """Songs with no drum stem (or soft drums): give every beat a pulse. Even beats are kicks, odd beats snares
    (backbeat); strength = onset flux at the beat (+-3 frames) x local energy. Strong off-beat low onsets stay kicks."""
    kf, E = A["kick_flux"], A["energy"]
    bf = np.array(A.get("all_flux", kf))
    vals = []
    for b in beats:
        i = int(round(b * fps))
        if 0 <= i < n:
            vals.append(bf[max(0, i - 3):i + 4].max())
    vals = norm01(np.array(vals), 0, 100) if len(vals) > 1 else np.ones(len(vals))
    kicks, snares, j = [], [], 0
    for b in beats:
        i = int(round(b * fps))
        if not 0 <= i < n:
            continue
        s = round(float(0.3 + 0.35 * vals[j] + 0.35 * E[i]), 3); j += 1
        (kicks if j % 2 == 1 else snares).append((round(b, 4), s))
    for t, s in A["kicks"]:
        if s > 0.8 and all(abs(t - b) > 0.06 for b, _ in kicks):
            kicks.append((t, s))
    return sorted(kicks), snares


def spring(t, tau=0.12, period=0.36):
    """1 at the hit, decays with one small overshoot below 0 (recover and settle)."""
    t = np.maximum(t, 0)
    return np.exp(-t / tau) * np.cos(2 * np.pi * t / period * 0.5)


def synth(A, n, fps, cuts, no_whip, drops, gain, sections, seed=7):
    rng = np.random.default_rng(seed)
    T = np.arange(n) / fps
    E, S = A["energy"], A["section"]
    # how hard the camera moves right now: quiet ~0.25, loud ~1.6 (fast energy and section energy both count)
    lvl = gain * (0.2 + 1.4 * (0.5 * S + 0.5 * E) ** 1.3)
    if sections:
        for s in sections:
            m = (T >= s["t0"]) & (T < s["t1"])
            lvl[m] *= s.get("gain", 1.0)
    z = np.ones(n); x = np.zeros(n); y = np.zeros(n); r = np.zeros(n)
    # 1. never still: slow drift per shot + smooth handheld float (sum of slow sines), louder = bigger
    bounds = [0.0] + list(cuts) + [n / fps]
    for k in range(len(bounds) - 1):
        a, b = int(round(bounds[k] * fps)), int(round(bounds[k + 1] * fps))
        if b <= a:
            continue
        u = np.linspace(0, 1, b - a)
        sgn = 1 if k % 2 == 0 else -1
        z[a:b] += (0.025 + 0.03 * S[a:b]) * u * gain
        x[a:b] += sgn * (0.006 + 0.012 * S[a:b]) * (u - 0.5) * gain
    ph = rng.uniform(0, 2 * np.pi, 6)
    float_x = 0.6 * np.sin(2 * np.pi * 0.31 * T + ph[0]) + 0.4 * np.sin(2 * np.pi * 0.83 * T + ph[1])
    float_y = 0.6 * np.sin(2 * np.pi * 0.27 * T + ph[2]) + 0.4 * np.sin(2 * np.pi * 0.71 * T + ph[3])
    float_r = 0.6 * np.sin(2 * np.pi * 0.19 * T + ph[4]) + 0.4 * np.sin(2 * np.pi * 0.57 * T + ph[5])
    x += 0.004 * lvl * float_x; y += 0.003 * lvl * float_y; r += 0.3 * lvl * float_r
    # 2. kicks: zoom punch with spring recovery + shake burst
    for t, s in A["kicks"]:
        i = int(round(t * fps)); L = lvl[min(i, n - 1)]
        d = T - t; m = d >= 0
        z[m] += (0.02 + 0.07 * s) * L * spring(d[m], 0.09, 0.42)
        amp = (0.002 + 0.012 * s) * L
        decay = np.exp(-np.maximum(d, 0) / 0.11) * m
        x += amp * decay * rng.uniform(-1, 1, n); y += amp * decay * rng.uniform(-1, 1, n) * 0.7
    # 3. snares: roll snap, alternating side, plus a small sideways kick
    for j, (t, s) in enumerate(A["snares"]):
        i = int(round(t * fps)); L = lvl[min(i, n - 1)]
        d = T - t; m = d >= 0; sg = 1 if j % 2 == 0 else -1
        r[m] += sg * (0.3 + 1.2 * s) * L * spring(d[m], 0.1, 0.5)
        x[m] += sg * 0.006 * s * L * spring(d[m], 0.08, 0.4)
    # 4. hats: micro vertical bump
    for t, s in A["hats"]:
        d = T - t; m = (d >= 0) & (d < 0.12)
        y[m] -= 0.0018 * s * lvl[m] * np.exp(-d[m] / 0.04)
    # 5. transitions across cuts: whip (x), zoom-through (z), roll whip (r); 4 frames out, 5 frames in
    kinds = ["whip", "zoom", "roll", "whip", "zoom"]
    whips = []
    for k, c in enumerate(cuts):
        if any(abs(c - w) < 0.5 / fps for w in no_whip):
            continue
        i = int(round(c * fps)); L = lvl[min(i, n - 1)]
        kind = kinds[k % len(kinds)]; sg = 1 if k % 2 == 0 else -1
        whips.append({"t": c, "kind": kind})
        for o in range(-4, 5):
            f = i + o
            if not 0 <= f < n:
                continue
            if o < 0:
                u = ((o + 5) / 5) ** 2.2           # accelerate out of the outgoing shot
            else:
                u = (1 - o / 5) ** 2.2             # decelerate into the incoming shot
            if kind == "whip":
                x[f] += sg * 0.09 * L * u * (1 if o < 0 else -1)
            elif kind == "zoom":
                z[f] += 0.10 * L * u
            else:
                r[f] += sg * 2.6 * L * u * (1 if o < 0 else -1)
    # 6. drops: big punch-in, shake, roll
    for t in drops:
        d = T - t; m = d >= 0
        z[m] += 0.22 * spring(d[m], 0.16, 0.6)
        decay = np.exp(-np.maximum(d, 0) / 0.25) * m
        x += 0.02 * decay * rng.uniform(-1, 1, n); y += 0.015 * decay * rng.uniform(-1, 1, n)
        r[m] += 2.5 * spring(d[m], 0.15, 0.5)
    return dict(z=z, x=x, y=y, r=r, level=lvl), whips


def ramps_for(cuts, n, fps, kicks, drops):
    """per-shot ramp suggestion: a hit inside the shot's last 40% -> slow into it, fast after."""
    bounds = [0.0] + list(cuts) + [n / fps]
    out = {}
    big = sorted(set([t for t, s in kicks if s > 0.75] + list(drops)))
    for k in range(len(bounds) - 1):
        a, b = bounds[k], bounds[k + 1]
        if b - a < 0.4:
            continue
        hit = [t for t in big if a + 0.15 * (b - a) < t < b - 0.05]
        if hit:
            u = (hit[0] - a) / (b - a)
            out[k] = [[0, 1.0], [max(0.05, u - 0.12), 0.45], [u, 1.7], [1, 1.0]]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("song"); ap.add_argument("--start", type=float, default=0.0); ap.add_argument("--dur", type=float, required=True)
    ap.add_argument("--fps", type=int, default=60); ap.add_argument("--cuts", help="planned.json ({planned:[...]}) or a JSON list of cut times")
    ap.add_argument("--beats", help="beats.json; turns on beat-locked kick/snare pulses (songs without a drum stem)")
    ap.add_argument("--beats-song-time", action="store_true", help="beat times are song time: subtract --start")
    ap.add_argument("--no-whip", default=""); ap.add_argument("--drops", default="")
    ap.add_argument("--gain", type=float, default=1.0); ap.add_argument("--sections")
    ap.add_argument("-o", "--out", required=True); ap.add_argument("--plot")
    a = ap.parse_args()
    n = int(round(a.dur * a.fps))
    y = load(a.song, a.start, a.dur + 0.2)
    A = analyse(y, a.fps, n)
    cuts = []
    if a.cuts:
        c = json.load(open(a.cuts))
        cuts = c["planned"][1:-1] if isinstance(c, dict) else c
    if a.beats:
        bj = json.load(open(a.beats)); bt = bj["beats"] if isinstance(bj, dict) else bj
        off = a.start if a.beats_song_time else 0.0
        bt = [b - off for b in bt if 0 <= b - off < a.dur]
        A["kicks"], A["snares"] = beat_pulses(A, bt, a.fps, n)
    drops = [float(t) for t in a.drops.split(",") if t] or A["drops"]
    no_whip = [float(t) for t in a.no_whip.split(",") if t]
    sections = json.load(open(a.sections)) if a.sections else None
    cam, whips = synth(A, n, a.fps, cuts, no_whip, drops, a.gain, sections)
    out = {"fps": a.fps, "n": n, "song": a.song, "start": a.start,
           "analysis": {"energy": np.round(A["energy"], 4).tolist(), "section": np.round(A["section"], 4).tolist(),
                        "kicks": A["kicks"], "snares": A["snares"], "hats": A["hats"], "drops": drops,
                        "auto_drops": A["drops"], "quiet": A["quiet"]},
           "camera": {k: np.round(v, 5).tolist() for k, v in cam.items()},
           "whips": whips, "ramps": ramps_for(cuts, n, a.fps, A["kicks"], drops)}
    json.dump(out, open(a.out, "w"))
    sp = np.r_[0, np.abs(np.diff(cam["z"])) + np.abs(np.diff(cam["x"])) + np.abs(np.diff(cam["y"])) + np.abs(np.diff(cam["r"])) / 40]
    print(f"frames {n}, kicks {len(A['kicks'])}, snares {len(A['snares'])}, hats {len(A['hats'])}, drops {drops} "
          f"(auto {A['drops']}), quiet {A['quiet']}, whips {len(whips)}")
    print(f"camera: zoom {cam['z'].min():.3f}..{cam['z'].max():.3f}, roll {cam['r'].min():.2f}..{cam['r'].max():.2f} deg, "
          f"still frames (speed < 1e-4) {int((sp < 1e-4).sum())}, corr(camera speed, energy) {np.corrcoef(uniform_filter1d(sp, 12), A['energy'])[0, 1]:.2f}")
    if a.plot:
        import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
        T = np.arange(n) / a.fps
        fig, ax = plt.subplots(3, 1, figsize=(14, 7), sharex=True)
        ax[0].plot(T, A["energy"], label="energy"); ax[0].plot(T, A["section"], label="section")
        for nm, c in (("kicks", "r"), ("snares", "g"), ("hats", "0.6")):
            for t, s in A[nm]:
                ax[0].axvline(t, color=c, alpha=0.25 * s, lw=1)
        for t in drops:
            ax[0].axvline(t, color="k", lw=2)
        ax[0].legend(loc="upper left"); ax[0].set_title("song: energy, kicks (red), snares (green), hats (grey), drops (black)")
        ax[1].plot(T, cam["z"] - 1, label="zoom-1"); ax[1].plot(T, cam["x"] * 10, label="x*10"); ax[1].plot(T, cam["r"] / 10, label="roll/10")
        for c in cuts:
            ax[1].axvline(c, color="k", alpha=0.15)
        ax[1].legend(loc="upper left"); ax[1].set_title("camera curves (cuts grey)")
        ax[2].plot(T, uniform_filter1d(sp, 6)); ax[2].set_title("camera speed per frame"); ax[2].set_xlabel("edit time (s)")
        fig.tight_layout(); fig.savefig(a.plot, dpi=90)


if __name__ == "__main__":
    main()
