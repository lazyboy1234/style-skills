#!/opt/homebrew/bin/python3.14
# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "opencv-python-headless<5", "pillow", "scipy", "soundfile"]
# ///
"""Tracked-camera motion edit: one clip, every move on an editable keyframe lane.

  motion_edit.py EDIT.json            renders <out>/motion.mp4, control.mp4, ab.mp4, frame_map.json,
                                       audio stems, curves.png, audio_ramp.png, frames.jpg
  motion_edit.py EDIT.json --preview  every 6th frame only (fast look)

Every lane is a list of keys [seconds, value, "easing to next key"] on the OUTPUT timeline, evaluated
by ../ramps/ramps.py (linear, hold, smooth, smoother, sine, quad, cubic, quart, quint, exponential,
circular, back, bounce, elastic; -in / -out / -in-out). Change a number in EDIT.json and re-run.

Picture pipeline per output frame
  1 footage speed     lane "speed" integrated from source_in (variable playback). Slow parts are
                      flow-interpolated between the clip's real drawings (anime holds on 2s/3s);
                      lane "interp" 0 = hold drawings, 1 = optical-flow in-betweens.
  2 local negative    inverts a feathered disc on the SOURCE picture at the tracked collision point
                      (lanes neg, neg_r), so it rides with the scene.
  3 tracked camera    the pivot is the measured orb track (track_*.json from track.py, smoothed x_s/y_s):
                      lane pivot_mix 0 = blue orb, 1 = midpoint of both orbs; after the orbs merge the
                      pivot is the measured merge point, blended to ring_center by lane ring_mix.
                      lane follow 0 = frame centre, 1 = tracked pivot. The pivot lands at the anchor
                      (anchor_x, anchor_y). zoom, roll (deg), yaw / pitch (deg, 3D turn of the picture
                      plane), lens (focal length in px: small = deep perspective) build one homography.
                      lane cover 1 = auto zoom so no canvas shows; 0 = canvas may show.
  4 canvas            colour behind the turned picture: lanes canvas_r/g/b (0-255) + canvas_glow.
  5 localized blur    radial smear from the pivot, only outside lane local_r (px); amount local_blur.
  6 focal aperture    sharp disc of radius aperture_r around the pivot; outside blurred by aperture_sigma.
  7 vignette          lane vignette (0-1).
Sound: a custom motion sound synthesised here (no samples, no API). Its "bed" (wind + one tone per orb +
riser) is played through the audio speed lane, so pitch and tempo bend with it; each orb's tone pans to
that orb's tracked screen x. "hits" (merge impact, reveal bloom) land on output time. gain_db lanes per
layer and a master gain_db lane ramp the level. Control: same source in/out and length at one constant
speed, no camera, no effects, the same dry sound at flat level and pitch.
"""
import argparse, hashlib, json, math, os, subprocess, sys
from pathlib import Path

import cv2
import numpy as np
from scipy.ndimage import map_coordinates
from scipy.signal import butter, sosfilt

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'ramps'))
import ramps  # noqa: E402  (shared easing + lane + playback code)

SR = 48000


# ---------------------------------------------------------------- footage
def read_all(path):
    cap = cv2.VideoCapture(str(path))
    out = []
    while True:
        ok, f = cap.read()
        if not ok:
            break
        out.append(clean_edges(f))
    return out


def clean_edges(f, depth=3, thr=8.0):
    """Replace a dark or bright encoder edge row/column (e.g. a black bottom line) with the
    nearest clean one, so flow in-betweens and the camera warp never bend it into the picture."""
    g = f.mean(2)
    for k in range(depth - 1, -1, -1):
        if abs(g[-1 - k].mean() - g[-1 - depth].mean()) > thr:
            f[-1 - k] = f[-1 - depth]
        if abs(g[k].mean() - g[depth].mean()) > thr:
            f[k] = f[depth]
        if abs(g[:, -1 - k].mean() - g[:, -1 - depth].mean()) > thr:
            f[:, -1 - k] = f[:, -1 - depth]
        if abs(g[:, k].mean() - g[:, depth].mean()) > thr:
            f[:, k] = f[:, depth]
    return f


def drawings(frames, a, b, thr=0.6):
    """Indices of new drawings (frame differs from the previous one) in [a, b]."""
    keep = [a]
    small = [cv2.resize(f, (160, 90)).astype(np.float32) for f in frames]
    for i in range(a + 1, b + 1):
        if np.abs(small[i] - small[i - 1]).mean() >= thr:
            keep.append(i)
    return keep


class Footage:
    def __init__(self, frames, a, b):
        self.f, self.a, self.b = frames, a, b
        self.draw = drawings(frames, a, b)
        self.dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
        self.cache = {}

    def flow(self, i, j):
        k = (i, j)
        if k not in self.cache:
            g0 = cv2.cvtColor(self.f[i], cv2.COLOR_BGR2GRAY)
            g1 = cv2.cvtColor(self.f[j], cv2.COLOR_BGR2GRAY)
            self.cache[k] = self.dis.calc(g0, g1, None)
        return self.cache[k]

    def at(self, s, interp):
        """Picture at fractional source frame s."""
        s = min(max(s, self.a), self.b)
        d = self.draw
        k = max(0, np.searchsorted(d, s, side='right') - 1)
        i = d[k]
        if interp <= 0.01 or k + 1 >= len(d) or d[k + 1] - i > 4:
            return self.f[i].copy()
        j = d[k + 1]
        u = (s - i) / (j - i)
        if u < 0.02:
            return self.f[i].copy()
        h, w = self.f[i].shape[:2]
        gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
        f01, f10 = self.flow(i, j), self.flow(j, i)
        a_ = cv2.remap(self.f[i], gx - u * f01[..., 0], gy - u * f01[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        b_ = cv2.remap(self.f[j], gx - (1 - u) * f10[..., 0], gy - (1 - u) * f10[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        mid = cv2.addWeighted(a_, 1 - u, b_, u, 0)
        hold = self.f[i] if u < 0.5 else self.f[j]
        return cv2.addWeighted(mid, interp, hold, 1 - interp, 0)


# ---------------------------------------------------------------- tracks
def load_track(path):
    d = json.load(open(path))
    rows = [r for r in d['rows'] if r.get('x') is not None]
    fr = np.array([r['frame'] for r in rows], float)
    x = np.array([r.get('x_s', r['x']) for r in rows], float)
    y = np.array([r.get('y_s', r['y']) for r in rows], float)
    rr = np.array([r.get('r_s', r['r']) for r in rows], float)
    return fr, x, y, rr


def track_at(tr, s):
    fr, x, y, r = tr
    return np.array([np.interp(s, fr, x), np.interp(s, fr, y)]), float(np.interp(s, fr, r))


# ---------------------------------------------------------------- camera
def homography(P, A, zoom, roll, yaw, pitch, lens, size):
    """Source px -> output px. P pivot (source), A anchor (output)."""
    w, h = size
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    q = (src - P) * zoom
    pts = np.c_[q, np.zeros(4)]
    cr, sr = math.cos(math.radians(roll)), math.sin(math.radians(roll))
    cy, sy = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    cp, sp = math.cos(math.radians(pitch)), math.sin(math.radians(pitch))
    Rz = np.array([[cr, -sr, 0], [sr, cr, 0], [0, 0, 1]])
    Ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    Rx = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]])
    X = pts @ (Ry @ Rx @ Rz).T
    Z = X[:, 2] + lens
    if np.any(Z <= lens * 0.05):
        Z = np.maximum(Z, lens * 0.05)
    dst = np.float32(np.c_[lens * X[:, 0] / Z, lens * X[:, 1] / Z] + A)
    return cv2.getPerspectiveTransform(src, dst)


def covers(H, size, margin=-3.0):
    w, h = size
    inv = np.linalg.inv(H)
    c = np.float32([[0, 0], [w, 0], [w, h], [0, h]]).reshape(-1, 1, 2)
    s = cv2.perspectiveTransform(c, inv).reshape(-1, 2)
    return bool(np.all(s[:, 0] >= -margin) and np.all(s[:, 0] <= w + margin) and np.all(s[:, 1] >= -margin) and np.all(s[:, 1] <= h + margin))


def cover_zoom(P, A, z, roll, yaw, pitch, lens, size):
    if covers(homography(P, A, z, roll, yaw, pitch, lens, size), size):
        return z
    lo, hi = z, z * 4
    for _ in range(24):
        m = (lo + hi) / 2
        if covers(homography(P, A, m, roll, yaw, pitch, lens, size), size):
            hi = m
        else:
            lo = m
    return hi


# ---------------------------------------------------------------- effects
def disc_mask(size, c, r, feather):
    w, h = size
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d = np.sqrt((xx - c[0]) ** 2 + (yy - c[1]) ** 2)
    return np.clip((r - d) / max(1.0, feather) + 0.5, 0, 1)


def radial_smear(img, c, amount, n=9):
    if amount <= 0.002:
        return img
    acc = img.astype(np.float32)
    for k in range(1, n):
        s = 1 + amount * k / (n - 1)
        M = np.float32([[s, 0, c[0] * (1 - s)], [0, s, c[1] * (1 - s)]])
        acc += cv2.warpAffine(img, M, (img.shape[1], img.shape[0]), borderMode=cv2.BORDER_REFLECT).astype(np.float32)
    return (acc / n).astype(np.uint8)


def vignette(img, amt):
    if amt <= 0.001:
        return img
    h, w = img.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d = np.sqrt(((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (h / 2)) ** 2) / math.sqrt(2)
    g = 1 - amt * np.clip((d - 0.35) / 0.65, 0, 1) ** 1.6
    return (img.astype(np.float32) * g[..., None]).astype(np.uint8)


def canvas(size, rgb, glow, A):
    w, h = size
    bg = np.zeros((h, w, 3), np.float32)
    bg[:] = (rgb[2], rgb[1], rgb[0])
    if glow > 0.001:
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        m = np.clip(1 - np.sqrt((xx - A[0]) ** 2 + (yy - A[1]) ** 2) / 700.0, 0, 1) ** 2
        bg += glow * 255 * m[..., None] * np.float32([0.95, 0.45, 0.85])
    return np.clip(bg, 0, 255).astype(np.uint8)


# ---------------------------------------------------------------- sound
def pink(n, rng):
    x = np.fft.rfft(rng.standard_normal(n))
    f = np.arange(len(x)); f[0] = 1
    x /= np.sqrt(f)
    y = np.fft.irfft(x, n)
    return y / (np.max(np.abs(y)) + 1e-9)


def bp(y, lo, hi):
    return sosfilt(butter(2, [lo / (SR / 2), hi / (SR / 2)], 'band', output='sos'), y)


def warp(dry, idx):
    return map_coordinates(dry, [idx], order=3, mode='nearest')


def build_audio(E, T_out, src_out, tracks_out, out_dir, flat=False):
    """Returns stereo float32 [n,2] and a dict of stems. tracks_out: per output frame dict of orb screen x."""
    A = E['audio']
    dur = E['duration']
    n = int(round(dur * SR))
    t = np.arange(n) / SR
    rng = np.random.default_rng(A.get('seed', 11))
    if flat:
        idx, rate = t.copy(), np.ones(n)
    else:
        idx, rate = ramps.playback(t, A['speed'], 0.0)
    dry_len = int(math.ceil(idx[-1] * SR)) + SR
    td = np.arange(dry_len) / SR
    # dry layers on the bed's own clock
    wind = pink(dry_len, rng)
    wind = 0.6 * bp(wind, 300, 2400) + 0.4 * bp(wind, 2400, 7000)
    wind *= 0.8 + 0.2 * np.sin(2 * np.pi * 0.9 * td)
    blue = (np.sin(2 * np.pi * A['blue_hz'] * td) + 0.35 * np.sin(2 * np.pi * A['blue_hz'] * 2.01 * td)
            + 0.15 * np.sin(2 * np.pi * A['blue_hz'] * 3.02 * td)) * (0.75 + 0.25 * np.sin(2 * np.pi * 6.0 * td))
    redp = 2 * np.pi * A['red_hz'] * td
    red = np.sin(redp) + 0.45 * np.sin(2 * redp + 0.3) + 0.25 * np.sin(3 * redp + 0.9) + 0.12 * np.sin(5 * redp)
    red *= 0.8 + 0.2 * np.sin(2 * np.pi * 4.0 * td + 1.0)
    # play the bed through the audio speed lane (pitch + tempo bend together)
    wind_o, blue_o, red_o = warp(wind, idx * SR), warp(blue, idx * SR), warp(red, idx * SR)
    def g(name):
        if flat:
            return np.full(n, 10 ** (A['flat_db'].get(name, -12) / 20))
        return 10 ** (ramps.lane(t, A['gain_db'][name]) / 20)
    # stereo: each orb tone pans to its tracked screen x (equal power)
    fr_t = np.arange(len(tracks_out)) / E['fps']
    def pan(key):
        if flat:
            return np.full(n, 0.5)
        xs = np.array([d[key] for d in tracks_out], float)
        return np.clip(np.interp(t, fr_t, xs) / E['size'][0], 0, 1)
    pb, pr = pan('blue_x'), pan('red_x')
    L = wind_o * g('wind') * 0.5 + blue_o * g('blue') * np.cos(pb * np.pi / 2) + red_o * g('red') * np.cos(pr * np.pi / 2)
    R = wind_o * g('wind') * 0.5 + blue_o * g('blue') * np.sin(pb * np.pi / 2) + red_o * g('red') * np.sin(pr * np.pi / 2)
    stems = {'wind': wind_o * g('wind'), 'blue': blue_o * g('blue'), 'red': red_o * g('red')}
    # hits on output time (do not bend): riser into the merge, impact on the merge, bloom on the reveal
    hits = np.zeros(n)
    if not flat:
        tc, tr_ = A['merge_s'], A['reveal_s']
        # riser: exponential sweep up into the merge
        seg = (t > tc - A['riser_len']) & (t < tc)
        u = (t[seg] - (tc - A['riser_len'])) / A['riser_len']
        f = 180 * (2 ** (3.2 * u))
        ph = 2 * np.pi * np.cumsum(f) / SR
        hits[seg] += np.sin(ph) * ramps.ease(u, 'exponential-in') * 0.35 + bp(rng.standard_normal(seg.sum()), 1500, 6000) * ramps.ease(u, 'quart-in') * 0.25
        # impact: sub drop + crack
        k = t >= tc
        u = t[k] - tc
        fsub = 32 + 46 * np.exp(-u * 9)
        sub = np.sin(2 * np.pi * np.cumsum(fsub) / SR) * np.exp(-u * 3.2)
        crack = bp(rng.standard_normal(k.sum()), 2000, 9000) * np.exp(-u * 28)
        hits[k] += 0.95 * sub + 0.55 * crack
        # bloom: detuned shimmer that swells in (circular-out) and tails off
        k = t >= tr_
        u = t[k] - tr_
        sw = ramps.ease(np.clip(u / 0.35, 0, 1), 'circular-out') * np.exp(-u * 1.1)
        bloom = sum(np.sin(2 * np.pi * hz * u + i) for i, hz in enumerate([392, 587.3, 784, 1174.7, 1568])) / 5
        hits[k] += 0.5 * bloom * sw
        hits *= 10 ** (ramps.lane(t, A['gain_db']['hits']) / 20)
    stems['hits'] = hits
    L, R = L + hits, R + hits
    master = np.ones(n) if flat else 10 ** (ramps.lane(t, A['gain_db']['master']) / 20)
    st = np.stack([L * master, R * master], 1).astype(np.float32)
    # 5 ms fades so the file starts and ends clean
    fade = int(0.005 * SR)
    st[:fade] *= np.linspace(0, 1, fade)[:, None]
    st[-fade:] *= np.linspace(1, 0, fade)[:, None]
    pk = float(np.max(np.abs(st)))
    if pk > 0.89:
        st *= 0.89 / pk
    return st, stems, rate


def write_wav(path, st):
    import soundfile as sf
    sf.write(str(path), st, SR, subtype='PCM_24')


# ---------------------------------------------------------------- main render
def lanes_at(E, t):
    out = {}
    for k, keys in E['lanes'].items():
        out[k] = float(ramps.lane(np.array([t]), keys)[0])
    return out


def render(E, out_dir, preview=False):
    fps, size = E['fps'], tuple(E['size'])
    n = int(round(E['duration'] * fps))
    clip = (Path(E['_base']) / E['clip']).resolve()
    frames = read_all(clip)
    a, b = E['source_in'], E['source_out']
    foot = Footage(frames, a, b)
    blue = load_track((Path(E['_base']) / E['tracks']['blue']).resolve())
    red = load_track((Path(E['_base']) / E['tracks']['red']).resolve())
    merge_f = E['merge_frame']
    ring = np.array(E['ring_center'], float)
    t = np.arange(n) / fps
    src_s, rate = ramps.playback(t, E['speed'], a / fps)
    src_f = src_s * fps
    if src_f[-1] > b + 0.01:
        raise SystemExit(f'speed lane runs past source_out: ends at frame {src_f[-1]:.2f} > {b}')
    rows, pics = [], []
    cw, ch = size
    for i in range(n):
        L = lanes_at(E, t[i])
        s = float(src_f[i])
        sm = min(s, merge_f)
        pb_, rb = track_at(blue, sm)
        pr_, rr = track_at(red, sm)
        mid = (pb_ + pr_) / 2
        P = pb_ * (1 - L['pivot_mix']) + mid * L['pivot_mix']
        if s > merge_f:
            P = (track_at(blue, merge_f)[0] + track_at(red, merge_f)[0]) / 2
        P = P * (1 - L['ring_mix']) + ring * L['ring_mix']
        C = np.array([cw / 2, ch / 2])
        Pe = C * (1 - L['follow']) + P * L['follow']
        Aa = np.array([L['anchor_x'], L['anchor_y']])
        Ae = C * (1 - L['follow']) + Aa * L['follow']
        z = L['zoom']
        if L['cover'] > 0:
            zc = cover_zoom(Pe, Ae, z, L['roll'], L['yaw'], L['pitch'], L['lens'], size)
            z = z + (zc - z) * L['cover']
        H = homography(Pe, Ae, z, L['roll'], L['yaw'], L['pitch'], L['lens'], size)
        def proj(p):
            return cv2.perspectiveTransform(np.float32([[p]]), H)[0, 0].tolist()
        row = {'frame': i, 'time': round(t[i], 4), 'timecode': f'{int(t[i] // 60):02d}:{t[i] % 60:05.2f}', 'source_frame': round(s, 3),
               'speed': round(float(rate[i]), 4), 'zoom_final': round(z, 4), 'pivot_src': [round(v, 1) for v in Pe],
               'anchor_out': [round(v, 1) for v in Ae], 'pivot_out': [round(v, 1) for v in proj(Pe)],
               'blue_x': proj(pb_)[0] if s <= merge_f else proj(P)[0], 'red_x': proj(pr_)[0] if s <= merge_f else proj(P)[0],
               'blue_out': [round(v, 1) for v in proj(pb_)], 'red_out': [round(v, 1) for v in proj(pr_)], 'covered': covers(H, size)}
        row.update({k: round(v, 4) for k, v in L.items()})
        rows.append(row)
        if preview and i % 6:
            continue
        img = foot.at(s, L['interp'])
        # 2 localized negative in source space at the merge point
        if L['neg'] > 0.002:
            cp = (track_at(blue, merge_f)[0] + track_at(red, merge_f)[0]) / 2
            m = disc_mask(size, cp, L['neg_r'], 18.0) * L['neg']
            img = (img.astype(np.float32) * (1 - m[..., None]) + (255 - img.astype(np.float32)) * m[..., None]).astype(np.uint8)
        # 3 camera + 4 canvas
        warped = cv2.warpPerspective(img, H, size, flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
        mask = cv2.warpPerspective(np.full((ch, cw), 255, np.uint8), H, size, flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
        bg = canvas(size, (L['canvas_r'], L['canvas_g'], L['canvas_b']), L['canvas_glow'], Ae)
        mf = (mask.astype(np.float32) / 255)[..., None]
        out = (warped.astype(np.float32) * mf + bg.astype(np.float32) * (1 - mf)).astype(np.uint8)
        po = proj(Pe)
        # 5 localized blur: radial smear outside local_r
        if L['local_blur'] > 0.002:
            sm_ = radial_smear(out, po, L['local_blur'])
            keep = disc_mask(size, po, L['local_r'], 90.0)[..., None]
            out = (out.astype(np.float32) * keep + sm_.astype(np.float32) * (1 - keep)).astype(np.uint8)
        # 6 focal aperture
        if L['aperture_sigma'] > 0.05:
            bl = cv2.GaussianBlur(out, (0, 0), L['aperture_sigma'])
            keep = disc_mask(size, po, L['aperture_r'], L['aperture_r'] * 0.35 + 10)[..., None]
            out = (out.astype(np.float32) * keep + bl.astype(np.float32) * (1 - keep)).astype(np.uint8)
        # 7 vignette
        out = vignette(out, L['vignette'])
        pics.append((i, out))
    return rows, pics, frames, foot


def encode(pics, path, fps, size, wav=None):
    cmd = ['ffmpeg', '-nostdin', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{size[0]}x{size[1]}', '-r', str(fps), '-i', '-']
    if wav:
        cmd += ['-i', str(wav), '-c:a', 'aac', '-b:a', '256k', '-ac', '2', '-ar', str(SR)]
    cmd += ['-c:v', 'libx264', '-preset', 'medium', '-crf', '16', '-pix_fmt', 'yuv420p', '-r', str(fps), '-movflags', '+faststart', '-shortest' if wav else '-an', str(path)]
    cmd = [c for c in cmd if c != '-an'] if wav else cmd
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for _, im in pics:
        p.stdin.write(im.tobytes())
    p.stdin.close()
    if p.wait():
        raise SystemExit('ffmpeg failed: ' + path.name)


def control(E, frames, foot, out_dir, n, wav):
    """Same source in/out and length, one constant speed, no camera, no effects."""
    a, b = E['source_in'], E['source_out']
    fps = E['fps']
    pics = []
    for i in range(n):
        s = a + (b - a) * i / (n - 1)
        pics.append((i, foot.at(s, 0.0)))
    encode(pics, out_dir / 'control.mp4', fps, tuple(E['size']), wav)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('edit')
    ap.add_argument('--preview', action='store_true')
    a = ap.parse_args()
    ep = Path(a.edit).resolve()
    E = json.load(open(ep))
    E['_base'] = str(ep.parent)
    out_dir = (ep.parent / E.get('out', '.')).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    rows, pics, frames, foot = render(E, out_dir, a.preview)
    n = len(rows)
    tracks_out = [{'blue_x': r['blue_x'], 'red_x': r['red_x']} for r in rows]
    st, stems, arate = build_audio(E, None, None, tracks_out, out_dir)
    write_wav(out_dir / 'motion_sound.wav', st)
    for k, v in stems.items():
        write_wav(out_dir / f'stem_{k}.wav', np.stack([v, v], 1).astype(np.float32) * 0.9 / max(1e-9, np.max(np.abs(v))) * min(1, np.max(np.abs(v))))
    stc, _, _ = build_audio(E, None, None, tracks_out, out_dir, flat=True)
    write_wav(out_dir / 'control_sound.wav', stc)
    name = 'motion_preview.mp4' if a.preview else 'motion.mp4'
    if a.preview:
        encode([(i, p) for i, p in pics], out_dir / name, E['fps'] / 6, tuple(E['size']))
    else:
        encode(pics, out_dir / name, E['fps'], tuple(E['size']), out_dir / 'motion_sound.wav')
        control(E, frames, foot, out_dir, n, out_dir / 'control_sound.wav')
    t = np.arange(int(round(E['duration'] * SR))) / SR
    json.dump({'edit': str(ep), 'edit_sha256': hashlib.sha256(ep.read_bytes()).hexdigest(),
               'ramps_sha256': hashlib.sha256((HERE.parent / 'ramps' / 'ramps.py').read_bytes()).hexdigest(),
               'drawings': foot.draw, 'rows': rows,
               'audio_speed_per_frame': [round(float(np.interp(r['time'], t, arate)), 4) for r in rows]},
              open(out_dir / 'frame_map.json', 'w'), indent=1)
    print(json.dumps({'frames': n, 'out': str(out_dir / name), 'source_end_frame': rows[-1]['source_frame'],
                      'speed_range': [min(r['speed'] for r in rows), max(r['speed'] for r in rows)],
                      'uncovered_frames': sum(not r['covered'] for r in rows)}))


if __name__ == '__main__':
    main()
