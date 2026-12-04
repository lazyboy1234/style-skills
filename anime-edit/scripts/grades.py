# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "opencv-python-headless<5", "pillow"]
# ///
"""Grade presets for v4 (FicTic / Clinjo looks). BGR uint8 in, BGR uint8 out.

Use per shot ("grade_preset": "teal_storm") or timed ({"t", "t1", "type": "grade_preset", "name", "amount"}),
or for the whole edit (top-level "grade_preset"). "amount" 0..1 mixes the preset over the ungraded frame.

  desat_cool     saturation x0.35, cool shadows, crushed blacks, neutral lavender highlights (moody hero holds)
  teal_storm     hue pulled toward teal 195-205 deg, shadows into deep teal, +15% contrast (storm, lightning, Gojo)
  bw_hard        hard black and white: S-curve, p2 -> 3, p98 -> 250 (the "WHAT" beat, impact holds)
  white_blowout  lifted to white with a soft blur (flash-back, transition into white, dream)
  warm_fire      keeps oranges and reds, desaturates everything else (sparks, fire, embers)
  ink            sigmoid threshold of a blurred grey: a hard manga ink frame (1 to 4 frames on the hardest hit)

  python3 grades.py IN.png OUT_DIR    writes one PNG per preset plus a labelled sheet (look test)
"""
import os, sys
import numpy as np, cv2


def _sat(f, s):
    g = f @ np.array([0.114, 0.587, 0.299], np.float32)
    return g[..., None] + (f - g[..., None]) * s


def _levels(f, lo, hi, out_lo=0.0, out_hi=1.0):
    return np.clip((f - lo) / max(1e-6, hi - lo), 0, 1) * (out_hi - out_lo) + out_lo


def desat_cool(f, k):
    f = _sat(f, 0.35)
    g = f.mean(axis=2, keepdims=True)
    sh = np.clip(1 - g * 2.2, 0, 1)                       # shadow weight
    f = f + sh * np.array([4, 0, -2], np.float32) / 255   # +4 B, -2 R in the shadows
    lo, hi = np.percentile(g, 2), np.percentile(g, 99.5)
    f = _levels(f, lo, hi, 4 / 255, 1.0)
    hl = np.clip((g - 0.7) / 0.3, 0, 1)
    lav = np.array([1.0, 0.95, 0.98], np.float32)          # BGR lavender-neutral highlights
    return f * (1 - hl * 0.25) + f * lav * hl * 0.25


TEAL_MAP = np.array([[0.00, 14, 10, 4], [0.22, 62, 46, 16], [0.50, 140, 118, 64], [0.78, 176, 168, 132],
                     [1.00, 232, 236, 226]], np.float32)   # luma -> BGR gradient map (deep teal -> pale cyan)


def teal_storm(f, k):
    """storm look: luma pushed down (gamma 1.3), a teal gradient map mixed 65% over a hue-aware desaturation
    (hues near 200 deg keep colour, far hues such as a yellow sky go grey instead of turning green), skin kept
    a little warm, +15% contrast."""
    hsv = cv2.cvtColor(np.clip(f, 0, 1), cv2.COLOR_BGR2HSV)   # float: H 0..360
    h = hsv[..., 0]
    d = ((200.0 - h + 180) % 360) - 180
    near = np.clip(1 - np.abs(d) / 75.0, 0, 1)
    skin = np.clip(1 - np.abs(((h - 22 + 180) % 360) - 180) / 16.0, 0, 1) * (hsv[..., 2] > 0.35) * (hsv[..., 1] < 0.6)
    hsv[..., 0] = (h + d * near * 0.6) % 360
    hsv[..., 1] *= 0.9 * near + 0.12 * (1 - near)
    f = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
    g = np.clip(f @ np.array([0.114, 0.587, 0.299], np.float32), 0, 1) ** 1.3
    gm = np.stack([np.interp(g, TEAL_MAP[:, 0], TEAL_MAP[:, c + 1] / 255) for c in range(3)], axis=-1).astype(np.float32)
    mix = (0.65 * (1 - 0.6 * skin))[..., None]
    f = (f * 0.8) * (1 - mix) + gm * mix
    return (f - 0.5) * 1.15 + 0.5 - 0.01


def bw_hard(f, k):
    g0 = f @ np.array([0.114, 0.587, 0.299], np.float32)
    lo, hi = np.percentile(g0, 2), np.percentile(g0, 98)
    g = _levels(g0, lo, hi, 3 / 255, 250 / 255)
    g = g * g * (3 - 2 * g) * 0.7 + g * 0.3                   # S-curve
    return g[..., None] + (f - g0[..., None]) * 0.08           # saturation 0.08


def white_blowout(f, k):
    H = f.shape[0]
    f = _sat(f, 0.2) * 0.45 + 140 / 255
    s = max(0.5, 0.006 * H)
    return cv2.GaussianBlur(f, (0, 0), s)


def warm_fire(f, k):
    hsv = cv2.cvtColor(np.clip(f, 0, 1), cv2.COLOR_BGR2HSV)
    h = hsv[..., 0]
    keep = np.clip(1 - np.minimum(np.abs(((h - 25 + 180) % 360) - 180), 999) / 30.0, 0, 1)  # 0..55 deg band
    keep = cv2.GaussianBlur(keep, (0, 0), 2)
    g = f.mean(axis=2, keepdims=True)
    out = g + (f - g) * (0.1 + 1.25 * keep[..., None])
    return (out - 0.5) * 1.12 + 0.5


def ink(f, k):
    H, W = f.shape[:2]
    g = f @ np.array([0.114, 0.587, 0.299], np.float32)
    g = cv2.GaussianBlur(g, (0, 0), max(0.5, 0.6 * W / 360))
    c = float(np.clip(np.percentile(g, 40), 0.2, 0.7)) if k != "fixed" else 0.27  # FicTic used 0.27 on dark footage
    v = 1 / (1 + np.exp(-(g - c) * 16))
    return np.repeat(v[..., None], 3, axis=2)


PRESETS = {"desat_cool": desat_cool, "teal_storm": teal_storm, "bw_hard": bw_hard,
           "white_blowout": white_blowout, "warm_fire": warm_fire, "ink": ink}


def apply(img, name, amount=1.0, k=1.0):
    """apply preset name to a uint8 BGR frame; amount mixes it over the input."""
    if not name or name == "none" or amount <= 0:
        return img
    if name not in PRESETS:
        raise SystemExit(f"unknown grade_preset {name} ({', '.join(PRESETS)})")
    f = img.astype(np.float32) * (1.0 / 255)
    out = PRESETS[name](f, k)
    if amount < 1:
        out = f * (1 - amount) + out * amount
    return (np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8)


def main():
    if len(sys.argv) < 3 or sys.argv[1] in ("-h", "--help"):
        print(__doc__); sys.exit(0 if len(sys.argv) > 1 else 1)
    img = cv2.imread(sys.argv[1]); os.makedirs(sys.argv[2], exist_ok=True)
    tiles = []
    for n in ["none"] + list(PRESETS):
        o = apply(img, n) if n != "none" else img.copy()
        cv2.imwrite(os.path.join(sys.argv[2], f"{n}.png"), o)
        t = cv2.resize(o, (480, int(480 * o.shape[0] / o.shape[1])))
        cv2.putText(t, n, (10, 34), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 0), 5); cv2.putText(t, n, (10, 34), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 255, 255), 2)
        tiles.append(t)
    rows = [np.hstack(tiles[i:i + 4] + [np.zeros_like(tiles[0])] * (4 - len(tiles[i:i + 4]))) for i in range(0, len(tiles), 4)]
    cv2.imwrite(os.path.join(sys.argv[2], "grades-sheet.jpg"), np.vstack(rows))
    print(f"grades: {len(PRESETS)} presets -> {sys.argv[2]}")


if __name__ == "__main__":
    main()
