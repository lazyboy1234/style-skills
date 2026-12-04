# /// script
# dependencies = ["numpy", "soundfile"]
# ///
"""Correlate a video's audio with the locked song from sample zero. Prints best lag (samples) and the correlation at lag 0.
uv run --with numpy --with soundfile audiocorr.py VIDEO SONG.wav"""
import sys, subprocess, numpy as np, soundfile as sf
if len(sys.argv) < 3 or sys.argv[1] in ("-h", "--help"):
    print(__doc__); sys.exit(0)
v, s = sys.argv[1], sys.argv[2]
a = np.frombuffer(subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", v, "-f", "f32le", "-ac", "1", "-ar", "48000", "-"], capture_output=True).stdout, np.float32).astype(np.float64)
b, sr = sf.read(s, always_2d=True); b = b.mean(1)
n = min(len(a), len(b)); a, b = a[:n], b[:n]
print(f"video audio samples {len(a)}, song samples {len(b)}")
def corr(lag):
    if lag >= 0: x, y = a[lag:], b[:n - lag]
    else: x, y = a[:n + lag], b[-lag:]
    return float((x * y).sum() / np.sqrt((x * x).sum() * (y * y).sum()))
lags = range(-480, 481, 1)
cs = [corr(l) for l in lags]; best = int(np.argmax(cs))
print(f"corr at lag 0 = {corr(0):.4f}; best lag = {list(lags)[best]} samples (corr {cs[best]:.4f})")
# per 4 s window at lag 0 (catches local drift)
w = 4 * 48000
print("windowed:", " ".join(f"{float((a[i:i+w]*b[i:i+w]).sum()/np.sqrt((a[i:i+w]**2).sum()*(b[i:i+w]**2).sum())):.3f}" for i in range(0, n - w + 1, w)))
