# /// script
# requires-python = ">=3.10"
# dependencies = ["librosa>=0.10", "numpy", "soundfile"]
# ///
"""Beat map for an anime edit.

uv run beatmap.py SONG.wav -o beats.json [--start 28.6] [--dur 20]

Writes JSON with times RELATIVE TO --start (so 0.0 = the first frame of the edit):
  bpm, beats[], downbeats[] (every 4th beat, phase picked by onset strength),
  onsets[] {t, strength 0..1}, strong[] (top onsets = hit candidates),
  drops[] (biggest rises in loudness = where the payoff goes),
  rms_db[] at 10 Hz for spotting quiet stretches.
Also prints a short human summary.

Tip: run it once on the whole song (no --start) to pick the start so a drop or a
strong downbeat sits at 0.0, then again with --start/--dur for the edit window.
"""
import argparse, json
import numpy as np, librosa


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("audio")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--start", type=float, default=0.0)
    ap.add_argument("--dur", type=float, default=None)
    ap.add_argument("--top", type=int, default=24, help="how many strong onsets to keep")
    a = ap.parse_args()

    sr = 22050
    # analyse with up to 6 s of lead-in so the tracker is locked by edit time 0
    pad = min(6.0, a.start)
    yp, _ = librosa.load(a.audio, sr=sr, mono=True, offset=a.start - pad,
                         duration=None if a.dur is None else a.dur + pad)
    y = yp[int(pad * sr):]
    hop = 256
    envp = librosa.onset.onset_strength(y=yp, sr=sr, hop_length=hop)
    tempo, bfp = librosa.beat.beat_track(onset_envelope=envp, sr=sr, hop_length=hop, tightness=100)
    bpm = float(np.atleast_1d(tempo)[0])
    sh = int(round(pad * sr / hop))
    env = envp[sh:]
    bf = np.array([b - sh for b in bfp if b - sh >= 0], int)
    beats = librosa.frames_to_time(bf, sr=sr, hop_length=hop)

    # downbeat phase: which of the 4 beat phases has the strongest onsets
    if len(bf) >= 8:
        strength = [env[bf[p::4]].mean() for p in range(4)]
        ph = int(np.argmax(strength))
        downbeats = beats[ph::4]
    else:
        downbeats = beats[:1]

    of = librosa.onset.onset_detect(onset_envelope=env, sr=sr, hop_length=hop, backtrack=False)
    ot = librosa.frames_to_time(of, sr=sr, hop_length=hop)
    os_ = env[of] / (env.max() + 1e-9) if len(of) else np.array([])
    onsets = [{"t": round(float(t), 3), "s": round(float(s), 3)} for t, s in zip(ot, os_)]
    strong = sorted(onsets, key=lambda o: -o["s"])[: a.top]
    strong = sorted(strong, key=lambda o: o["t"])

    # loudness curve at 10 Hz and drops (largest 1 s rise)
    fr = sr // 10
    n = len(y) // fr
    rms = np.array([np.sqrt(np.mean(y[i * fr:(i + 1) * fr] ** 2) + 1e-12) for i in range(n)])
    rdb = 20 * np.log10(rms + 1e-9)
    # drop = section-level rise: power of the next 4 s vs the previous 4 s (dB)
    pw = rms ** 2
    rise = np.zeros(n)
    for i in range(40, n - 40):
        rise[i] = 10 * np.log10(pw[i:i + 40].mean() / (pw[i - 40:i].mean() + 1e-12))
    drops = []
    for i in np.argsort(-rise):
        if rise[i] < 3:
            break
        if all(abs(i / 10 - d["t"]) > 6.0 for d in drops):
            # snap to nearest beat
            t = float(i / 10)
            if len(beats):
                t = float(beats[np.argmin(abs(beats - t))])
            drops.append({"t": round(t, 3), "rise_db": round(float(rise[i]), 1)})
        if len(drops) >= 8:
            break

    out = {
        "audio": a.audio, "start": a.start, "dur": round(len(y) / sr, 3),
        "bpm": round(bpm, 2), "beat_s": round(60 / bpm, 4) if bpm else None,
        "beats": [round(float(t), 3) for t in beats],
        "downbeats": [round(float(t), 3) for t in downbeats],
        "onsets": onsets, "strong": strong, "drops": sorted(drops, key=lambda d: d["t"]),
        "rms_db_10hz": [round(float(v), 1) for v in rdb],
    }
    json.dump(out, open(a.out, "w"), indent=1)
    print(f"{a.audio} from {a.start}s, {out['dur']}s: {bpm:.1f} BPM, {len(beats)} beats, "
          f"{len(onsets)} onsets, drops at {[d['t'] for d in out['drops']]}")
    print("first beats:", out["beats"][:8])
    print("downbeats:", out["downbeats"][:8])
    print("strong onsets:", [o["t"] for o in strong][:16])


if __name__ == "__main__":
    main()
