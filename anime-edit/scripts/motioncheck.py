# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "opencv-python-headless", "matplotlib", "soundfile"]
# ///
"""Proof that motion follows the song: per-frame screen motion against the audio energy envelope.

uv run motioncheck.py A.mp4 [B.mp4 ...] [--labels a,b] [--start S --dur D] -o motion.json --plot motion-vs-audio.png

For every video, from the file's own picture and sound:
  motion  : mean Farneback optical-flow speed per frame at 135x240, in screen widths per second.
            Cut and flash frames (big luma or histogram jumps) are dropped and filled by interpolation,
            so a hard cut does not count as motion.
  energy  : RMS of the mix per video frame, in dB, normalised 0..1 over the clip.
Reports, per video:
  r        : Pearson correlation of motion and energy, both smoothed 0.25 s (lag 0)
  r_best   : best r for a motion lag of 0..0.15 s (motion reacting just after the sound)
  onset_lift: mean motion 0..0.25 s after the strongest audio onsets divided by the mean motion (1 = no reaction)
  still    : share of frames with motion under 0.02 widths/s (the skill wants about 0)
  mean_speed, p90_speed : widths/s
One plot row per video: motion (red) over energy (grey), onsets as ticks.
"""
import argparse, json, os, subprocess, sys, tempfile
import numpy as np
import cv2

W, H = 135, 240


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate,width,height",
                          "-of", "json", path], capture_output=True, text=True, check=True).stdout
    s = json.loads(out)["streams"][0]
    a, b = s["r_frame_rate"].split("/")
    return float(a) / float(b), s["width"], s["height"]


def frames(path, start, dur, fps):
    cmd = ["ffmpeg", "-v", "error"] + (["-ss", str(start)] if start else []) + ["-i", path] + (["-t", str(dur)] if dur else [])
    # centre-crop to 9:16 first so landscape references are measured on the part a phone would show
    cmd += ["-vf", f"fps={fps},crop='min(iw,ih*9/16)':'min(ih,iw*16/9)',scale={W}:{H},format=gray", "-f", "rawvideo", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, H, W)


def audio(path, start, dur, sr=22050):
    with tempfile.TemporaryDirectory() as td:
        wav = os.path.join(td, "a.wav")
        cmd = ["ffmpeg", "-v", "error", "-y"] + (["-ss", str(start)] if start else []) + ["-i", path] + (["-t", str(dur)] if dur else [])
        subprocess.run(cmd + ["-vn", "-ac", "1", "-ar", str(sr), wav], check=True)
        import soundfile as sf
        y, _ = sf.read(wav, dtype="float32")
    return y, sr


def smooth(x, n):
    n = max(1, int(n))
    k = np.ones(n) / n
    return np.convolve(np.pad(x, (n // 2, n - 1 - n // 2), mode="edge"), k, mode="valid")


def measure(path, start=0.0, dur=None):
    fps0, _, _ = probe(path)
    fps = min(60.0, round(fps0))
    g = frames(path, start, dur, fps)
    n = len(g)
    mot = np.zeros(n)
    bad = np.zeros(n, bool)
    hp = None
    for i in range(1, n):
        a, b = g[i - 1], g[i]
        dl = abs(float(b.mean()) - float(a.mean()))
        h = cv2.calcHist([b], [0], None, [32], [0, 256]).ravel()
        h /= h.sum() + 1e-9
        if hp is None:
            hp = cv2.calcHist([a], [0], None, [32], [0, 256]).ravel(); hp /= hp.sum() + 1e-9
        hd = 0.5 * np.abs(h - hp).sum()
        hp = h
        if dl > 18 or hd > 0.35 or b.std() < 4 or a.std() < 4:   # cut, flash or blank frame
            bad[i] = True
            continue
        f = cv2.calcOpticalFlowFarneback(a, b, None, 0.5, 3, 15, 3, 5, 1.2, 0)
        mot[i] = float(np.sqrt((f ** 2).sum(axis=2)).mean()) * fps / W     # screen widths per second
    bad[0] = True
    good = ~bad
    if good.sum() >= 2:
        idx = np.arange(n)
        mot = np.interp(idx, idx[good], mot[good])
    y, sr = audio(path, start, dur)
    hop = sr / fps
    m = min(n, int(len(y) / hop))
    rms = np.array([np.sqrt(np.mean(y[int(i * hop):int((i + 1) * hop)] ** 2) + 1e-12) for i in range(m)])
    db = 20 * np.log10(rms + 1e-9)
    lo, hi = np.percentile(db, 5), np.percentile(db, 99)
    en = np.clip((db - lo) / max(hi - lo, 1e-6), 0, 1)
    mot = mot[:m]; bad = bad[:m]
    # onsets: positive spectral flux of the mix per video frame
    win = 2048
    flux = np.zeros(m)
    prev = None
    hann = np.hanning(win).astype(np.float32)
    for i in range(m):
        c = int(i * hop + hop / 2)
        seg = y[max(0, c - win // 2):c + win // 2]
        if len(seg) < win:
            seg = np.pad(seg, (0, win - len(seg)))
        s = np.log1p(np.abs(np.fft.rfft(seg * hann)))
        if prev is not None:
            flux[i] = np.maximum(s - prev, 0).sum()
        prev = s
    thr = np.percentile(flux, 92)
    gap = int(0.18 * fps)
    ons = [i for i in range(1, m - 1) if flux[i] >= thr and flux[i] == flux[max(0, i - gap):i + gap + 1].max()]
    k = int(0.25 * fps)
    ms, es = smooth(mot, k), smooth(en, k)
    r = float(np.corrcoef(ms, es)[0, 1]) if ms.std() > 0 else 0.0
    best = (r, 0.0)
    for lag in range(1, int(0.15 * fps) + 1):
        rr = float(np.corrcoef(ms[lag:], es[:-lag])[0, 1])
        if rr > best[0]:
            best = (rr, lag / fps)
    avg = float(mot.mean()) + 1e-6
    lifts = [mot[o:o + k].mean() / avg for o in ons if o + k <= m]
    return dict(file=path, fps=fps, frames=m, start=start, dur=round(m / fps, 3),
                r=round(r, 3), r_best=round(best[0], 3), r_best_lag_s=round(best[1], 3),
                onset_lift=round(float(np.mean(lifts)) if lifts else 0.0, 2), onsets=len(ons),
                still=round(float((mot < 0.02).mean()), 3), mean_speed=round(float(mot.mean()), 3),
                p90_speed=round(float(np.percentile(mot, 90)), 3), cut_or_flash_frames=int(bad.sum()),
                _mot=mot, _en=en, _ons=ons)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("videos", nargs="+")
    ap.add_argument("--labels")
    ap.add_argument("--start", type=float, default=0.0)
    ap.add_argument("--dur", type=float)
    ap.add_argument("-o", "--out")
    ap.add_argument("--plot")
    a = ap.parse_args()
    labels = a.labels.split(",") if a.labels else [os.path.basename(v) for v in a.videos]
    res = []
    for v, lab in zip(a.videos, labels):
        m = measure(v, a.start, a.dur)
        m["label"] = lab
        res.append(m)
        print(f"{lab:>14}: r {m['r']:+.2f} (best {m['r_best']:+.2f} at +{m['r_best_lag_s']:.2f}s)  onset lift x{m['onset_lift']:.2f}  "
              f"still {m['still'] * 100:.1f}%  speed mean {m['mean_speed']:.3f} p90 {m['p90_speed']:.3f} w/s  "
              f"({m['dur']}s, {m['cut_or_flash_frames']} cut/flash frames skipped)")
    if a.plot:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, axs = plt.subplots(len(res), 1, figsize=(14, 2.6 * len(res)), squeeze=False)
        for ax, m in zip(axs[:, 0], res):
            t = np.arange(m["frames"]) / m["fps"]
            k = int(0.25 * m["fps"])
            mot = smooth(m["_mot"], k)
            ax.fill_between(t, 0, smooth(m["_en"], k), color="0.75", label="audio energy (0..1)")
            ax2 = ax.twinx()
            ax2.plot(t, m["_mot"], color="#f4a0a0", lw=0.6)
            ax2.plot(t, mot, color="#d01010", lw=1.4, label="screen motion (widths/s)")
            for o in m["_ons"]:
                ax.axvline(o / m["fps"], color="0.4", lw=0.4, ymax=0.08)
            ax.set_xlim(0, t[-1] if len(t) else 1)
            ax.set_ylim(0, 1.05)
            ax2.set_ylim(0, max(0.05, float(np.percentile(m["_mot"], 99)) * 1.1))
            ax.set_title(f"{m['label']}: r {m['r']:+.2f} (best {m['r_best']:+.2f}), onset lift x{m['onset_lift']:.2f}, "
                         f"still {m['still'] * 100:.1f}%, mean {m['mean_speed']:.2f} w/s", fontsize=10, loc="left")
            ax.set_ylabel("energy"); ax2.set_ylabel("motion", color="#d01010")
        axs[-1, 0].set_xlabel("seconds")
        fig.tight_layout()
        fig.savefig(a.plot, dpi=90)
        print("plot", a.plot)
    if a.out:
        json.dump([{k: v for k, v in m.items() if not k.startswith("_")} for m in res], open(a.out, "w"), indent=1)


if __name__ == "__main__":
    main()
