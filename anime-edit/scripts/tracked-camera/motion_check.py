#!/opt/homebrew/bin/python3.14
# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "opencv-python-headless<5", "pillow", "scipy", "soundfile"]
# ///
"""Measure a motion_edit.py export against its edit file and its clean control.

  motion_check.py EDIT.json      -> <out>/CHECK.json, curves.png, audio_ramp.png, frames.jpg, easings.png, ab.mp4

Every number comes from the DECODED exports (motion.mp4, control.mp4, their AAC audio), not from the
renderer's own state, except where a test says it compares against the edit (the plan).
"""
import json, math, subprocess, sys
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'ramps'))
sys.path.insert(0, str(HERE))
import ramps  # noqa: E402
import motion_edit as me  # noqa: E402
import track as trk  # noqa: E402

SR = 48000


def probe(p):
    out = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'stream=codec_type,width,height,r_frame_rate,nb_frames,channels,sample_rate:format=duration',
                          '-of', 'json', str(p)], capture_output=True, text=True).stdout
    return json.loads(out)


def pcm(p):
    raw = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-i', str(p), '-f', 'f32le', '-ac', '2', '-ar', str(SR), '-'], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2).astype(np.float64)


def frames(p):
    cap = cv2.VideoCapture(str(p))
    out = []
    while True:
        ok, f = cap.read()
        if not ok:
            break
        out.append(f)
    return out


def sharp(img, mask):
    lap = cv2.Laplacian(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), cv2.CV_32F)
    return float(lap[mask].var())


def stft_track(x, hop, win=4096):
    w = np.hanning(win)
    n = (len(x) - win) // hop
    spec = np.array([np.abs(np.fft.rfft(x[i * hop:i * hop + win] * w)) for i in range(n)])
    return spec, np.fft.rfftfreq(win, 1 / SR), (np.arange(n) * hop + win / 2) / SR


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        print(__doc__); sys.exit(0)
    ep = Path(sys.argv[1]).resolve()
    E = json.load(open(ep))
    out = (ep.parent / E.get('out', '.')).resolve()
    fm = json.load(open(out / 'frame_map.json'))
    rows = fm['rows']
    fps, size, n = E['fps'], tuple(E['size']), len(rows)
    W, H = size
    R = {'edit': str(ep)}
    # 1 container
    pm, pc = probe(out / 'motion.mp4'), probe(out / 'control.mp4')
    v = [s for s in pm['streams'] if s['codec_type'] == 'video'][0]
    a = [s for s in pm['streams'] if s['codec_type'] == 'audio'][0]
    dur = float(pm['format']['duration'])
    R['container'] = {'duration_s': dur, 'size': [v['width'], v['height']], 'fps': v['r_frame_rate'], 'frames': int(v['nb_frames']),
                      'audio_channels': a['channels'], 'audio_rate': int(a['sample_rate']),
                      'pass': 5.5 <= dur <= 7.5 and v['width'] == 1280 and v['height'] == 720 and v['r_frame_rate'] == '30/1' and a['channels'] == 2}
    mv, cv_ = frames(out / 'motion.mp4'), frames(out / 'control.mp4')
    clip = (ep.parent / E['clip']).resolve()
    src = me.read_all(clip)
    # 2 variable playback: source frame per output frame (plan) + control is constant
    sf = np.array([r['source_frame'] for r in rows])
    step = np.diff(sf)
    R['playback'] = {'source_in': E['source_in'], 'source_end': round(float(sf[-1]), 2), 'step_min_frames': round(float(step.min()), 3),
                     'step_max_frames': round(float(step.max()), 3), 'slowest_x': round(min(r['speed'] for r in rows), 3),
                     'fastest_x': round(max(r['speed'] for r in rows), 3), 'control_step_frames': round((E['source_out'] - E['source_in']) / (n - 1), 3),
                     'pass': step.max() / step.min() > 4}
    # 3 tracked pivot, measured in the RENDERED picture: re-find each orb near where the camera says it is
    errs = {'blue': [], 'red': []}
    merge = E['merge_frame']
    for r in rows:
        if r['source_frame'] > merge - 2 or r['frame'] % 3:
            continue
        for name, ch in (('blue', 'gray'), ('red', 'red')):
            ex = r[f'{name}_out']
            if not (40 < ex[0] < W - 40 and 40 < ex[1] < H - 40):
                continue
            tr = json.load(open((ep.parent / E['tracks'][name]).resolve()))
            rr = np.interp(r['source_frame'], [q['frame'] for q in tr['rows']], [q['r'] for q in tr['rows']]) * r['zoom_final']
            o = {'channel': ch, 'seed_r': rr, 'span': 0.5, 'min_edge': 0}
            st = {'r': rr}
            d = trk.ring_detect(mv[r['frame']], o, ex, st, 0)
            if d:
                errs[name].append(math.hypot(d[0] - ex[0], d[1] - ex[1]) / max(1.0, d[2]))
    R['pivot_in_render'] = {k: {'checked_frames': len(v_), 'median_err_in_orb_radii': round(float(np.median(v_)), 3) if v_ else None,
                                'p90_err_in_orb_radii': round(float(np.percentile(v_, 90)), 3) if v_ else None} for k, v_ in errs.items()}
    R['pivot_in_render']['pass'] = all(v_ and np.median(v_) < 0.35 for v_ in errs.values())
    # 4 localized negative: inside the disc the blue sky turns orange (R > B), outside it stays blue
    neg = [r for r in rows if r['neg'] > 0.5]
    nres = []
    for r in neg:
        img = mv[r['frame']].astype(np.int32)
        po = r['pivot_out']
        rad = r['neg_r'] * r['zoom_final'] * 0.7
        yy, xx = np.mgrid[0:H, 0:W]
        d = np.hypot(xx - po[0], yy - po[1])
        warm = img[..., 2] > img[..., 0] + 25
        inside, outside = d < rad, (d > rad * 1.6 + 40)
        nres.append({'frame': r['frame'], 'timecode': r['timecode'], 'warm_inside': round(float(warm[inside].mean()), 3), 'warm_outside': round(float(warm[outside].mean()), 3)})
    R['local_negative'] = {'frames': nres, 'pass': bool(nres) and all(q['warm_inside'] > 0.4 and q['warm_outside'] < 0.1 for q in nres)}
    # 5 focal aperture + localized blur. Reference = the exact same in-between drawing through the
    # same camera warp and vignette with blur effects off, so zoom softness and drawing changes cancel.
    # Measure: fine-detail (band-pass) energy of motion / reference, outside the focus vs at the centre.
    foot = me.Footage(src, E['source_in'], E['source_out'])
    def band(img):
        g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
        return np.abs(cv2.GaussianBlur(g, (0, 0), 1.5) - cv2.GaussianBlur(g, (0, 0), 5))
    ap = []
    for r in rows:
        if r['frame'] % 15 or r['aperture_sigma'] < 1 and r['local_blur'] < 0.03 or r['neg'] > 0.002 or not r['covered']:
            continue
        Hm = me.homography(np.array(r['pivot_src']), np.array(r['anchor_out']), r['zoom_final'], r['roll'], r['yaw'], r['pitch'], r['lens'], size)
        ref = me.vignette(cv2.warpPerspective(foot.at(r['source_frame'], r['interp']), Hm, size, flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT), r['vignette'])
        po = r['pivot_out']
        yy, xx = np.mgrid[0:H, 0:W]
        d = np.hypot(xx - po[0], yy - po[1])
        rf = min(r['aperture_r'] if r['aperture_sigma'] >= 1 else 1e9, r['local_r'] if r['local_blur'] >= 0.03 else 1e9)
        inner, outer = d < max(50, rf * 0.5), d > rf * 1.15
        if outer.sum() < 5000:
            continue
        bm, br = band(mv[r['frame']]), band(ref)
        e_out = float(bm[outer].mean() / max(1e-6, br[outer].mean()))
        e_in = float(bm[inner].mean() / max(1e-6, br[inner].mean()))
        ap.append({'frame': r['frame'], 'timecode': r['timecode'], 'aperture_r': round(r['aperture_r']), 'aperture_sigma': round(r['aperture_sigma'], 2), 'local_blur': round(r['local_blur'], 3),
                   'detail_kept_outside_focus': round(e_out, 3), 'detail_kept_at_centre': round(e_in, 3)})
    R['aperture_and_local_blur'] = {'frames': ap, 'measure': 'band-pass detail of motion / same drawing+camera with blur off',
                                    'pass': bool(ap) and float(np.median([q['detail_kept_outside_focus'] for q in ap])) < 0.8
                                    and float(np.median([q['detail_kept_at_centre'] for q in ap])) > 0.85}
    # 6 vignette: corner/centre luminance, motion vs control
    vg = []
    for r in rows[::20]:
        if not r['covered']:
            continue
        ci = int(round((r['source_frame'] - E['source_in']) / (E['source_out'] - E['source_in']) * (n - 1)))
        def ratio(img):
            g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(float)
            return g[:60, :60].mean() / max(1, g[300:420, 580:700].mean())
        vg.append({'timecode': r['timecode'], 'vignette_lane': r['vignette'], 'corner_over_centre_motion': round(ratio(mv[r['frame']]), 3), 'control': round(ratio(cv_[ci]), 3)})
    R['vignette'] = {'samples': vg}
    # 7 canvas colour where the turned picture leaves the frame
    cvs = []
    for r in rows:
        if r['covered'] or r['frame'] % 4:
            continue
        Hm = me.homography(np.array(r['pivot_src']), np.array(r['anchor_out']), r['zoom_final'], r['roll'], r['yaw'], r['pitch'], r['lens'], size)
        mask = cv2.warpPerspective(np.full((H, W), 255, np.uint8), Hm, size)
        far = cv2.erode((mask == 0).astype(np.uint8), np.ones((25, 25), np.uint8)).astype(bool)
        if far.sum() < 200:
            continue
        bg = me.vignette(me.canvas(size, (r['canvas_r'], r['canvas_g'], r['canvas_b']), r['canvas_glow'], np.array(r['anchor_out'])), r['vignette'])
        diff = np.abs(mv[r['frame']].astype(int) - bg.astype(int))[far].mean()
        cvs.append({'frame': r['frame'], 'timecode': r['timecode'], 'canvas_px': int(far.sum()), 'mean_abs_diff_from_keyed_colour': round(float(diff), 2),
                    'keyed_rgb': [r['canvas_r'], r['canvas_g'], r['canvas_b']]})
    R['canvas'] = {'frames': cvs, 'pass': bool(cvs) and np.median([q['mean_abs_diff_from_keyed_colour'] for q in cvs]) < 6}
    # 8 deep perspective turn: the picture's outline is a non-parallel quad (keystone) on turn frames
    turn = [r for r in rows if abs(r['yaw']) > 10]
    R['perspective_turn'] = {'frames_over_10deg': len(turn), 'max_yaw_deg': round(max(abs(r['yaw']) for r in rows), 2), 'lens_px': rows[0]['lens'],
                             'from': turn[0]['timecode'] if turn else None, 'to': turn[-1]['timecode'] if turn else None}
    # 9 clean control: matches the untouched source frame it claims
    ps = []
    draw = fm['drawings']
    for i in range(0, n, 13):
        s = E['source_in'] + (E['source_out'] - E['source_in']) * i / (n - 1)
        k = draw[max(0, np.searchsorted(draw, s, side='right') - 1)]
        ps.append(cv2.PSNR(cv_[i], src[k]))
    R['control'] = {'psnr_vs_source_db_min': round(float(min(ps)), 2), 'pass': min(ps) > 32}
    # 10 audio, decoded from the AAC in motion.mp4 and control.mp4
    am, ac = pcm(out / 'motion.mp4'), pcm(out / 'control.mp4')
    hop = SR // fps
    def rms_db(x):
        m = x.mean(1)
        k = len(m) // hop
        return 20 * np.log10(np.sqrt((m[:k * hop].reshape(k, hop) ** 2).mean(1)) + 1e-9)
    rm, rc = rms_db(am), rms_db(ac)
    def win(arr, t0, t1):
        return float(np.median(arr[int(t0 * fps):int(t1 * fps)]))
    A = E['audio']
    R['audio_level'] = {'opening_0.0-0.5s_db': round(win(rm, 0, .5), 1), 'lowered_1.4-2.5s_db': round(win(rm, 1.4, 2.5), 1),
                        'merge_3.2-3.5s_db': round(win(rm, 3.2, 3.5), 1), 'end_6.2-6.5s_db': round(win(rm, 6.2, 6.5), 1),
                        'control_spread_db_p10_p90': round(float(np.percentile(rc[5:-5], 90) - np.percentile(rc[5:-5], 10)), 1),
                        'motion_spread_db_p10_p90': round(float(np.percentile(rm[5:-5], 90) - np.percentile(rm[5:-5], 10)), 1)}
    al = R['audio_level']
    al['pass'] = al['lowered_1.4-2.5s_db'] < al['opening_0.0-0.5s_db'] - 5 and al['merge_3.2-3.5s_db'] > al['lowered_1.4-2.5s_db'] + 8 and al['end_6.2-6.5s_db'] < al['merge_3.2-3.5s_db'] - 15
    # pitch: blue tone fundamental follows 660 Hz x audio speed lane (until the merge)
    spec, fr, ts = stft_track(am.mean(1), hop)
    plan_rate = ramps.lane(ts, A['speed'])
    cents = []
    for i, t in enumerate(ts):
        if t > A['merge_s'] - 0.05 or t < 0.1:
            continue
        exp = A['blue_hz'] * plan_rate[i]
        band = (fr > exp * 0.8) & (fr < exp * 1.25)
        f = fr[band][np.argmax(spec[i][band])]
        cents.append(1200 * math.log2(f / exp))
    specc, frc, tsc = stft_track(ac.mean(1), hop)
    band = (frc > 500) & (frc < 820)
    cpk = [frc[band][np.argmax(s[band])] for s in specc]
    R['audio_pitch'] = {'blue_tone_plan_hz_range': [round(A['blue_hz'] * float(plan_rate[ts < A['merge_s']].min()), 1), round(A['blue_hz'] * float(plan_rate[ts < A['merge_s']].max()), 1)],
                        'median_abs_err_cents': round(float(np.median(np.abs(cents))), 1), 'p90_abs_err_cents': round(float(np.percentile(np.abs(cents), 90)), 1),
                        'control_peak_hz_range': [round(float(min(cpk)), 1), round(float(max(cpk)), 1)]}
    R['audio_pitch']['pass'] = R['audio_pitch']['median_abs_err_cents'] < 40
    # stereo: blue tone's left/right balance follows the blue orb's tracked screen x
    pan_m, pan_p = [], []
    sl, frl, tsl = stft_track(am[:, 0], hop)
    sr_, _, _ = stft_track(am[:, 1], hop)
    bx = np.array([r['blue_x'] for r in rows])
    for i, t in enumerate(ts):
        if t > A['merge_s'] - 0.05 or t < 0.1:
            continue
        exp = A['blue_hz'] * plan_rate[i]
        b = np.argmin(np.abs(frl - exp))
        l_, r_ = sl[i][b - 2:b + 3].sum() ** 2, sr_[i][b - 2:b + 3].sum() ** 2
        pan_m.append(r_ / (l_ + r_ + 1e-12))
        pan_p.append(math.sin(np.clip(np.interp(t, np.arange(n) / fps, bx) / W, 0, 1) * math.pi / 2) ** 2)
    cc = float(np.corrcoef(pan_m, pan_p)[0, 1]) if np.std(pan_p) > 1e-3 else None
    R['audio_stereo'] = {'blue_pan_measured_range': [round(min(pan_m), 3), round(max(pan_m), 3)], 'blue_pan_plan_range': [round(min(pan_p), 3), round(max(pan_p), 3)],
                         'median_abs_diff': round(float(np.median(np.abs(np.array(pan_m) - np.array(pan_p)))), 3), 'corr': round(cc, 3) if cc is not None else None,
                         'lr_differ': bool(np.abs(am[:, 0] - am[:, 1]).max() > 1e-3)}
    R['audio_stereo']['pass'] = R['audio_stereo']['lr_differ'] and R['audio_stereo']['median_abs_diff'] < 0.08
    R['all_pass'] = all(v_.get('pass', True) for v_ in R.values() if isinstance(v_, dict))
    json.dump(R, open(out / 'CHECK.json', 'w'), indent=1, default=lambda o: o.item() if hasattr(o, 'item') else str(o))
    plots(E, rows, out, am, rm, ts, plan_rate)
    sheet(E, rows, mv, cv_, out)
    ab(out, fps)
    print(json.dumps({k: bool(v_.get('pass')) for k, v_ in R.items() if isinstance(v_, dict) and 'pass' in v_}), 'ALL', bool(R['all_pass']))


# ---------------------------------------------------------------- evidence pictures
def plots(E, rows, out, am, rm, ts, plan_rate):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    t = np.array([r['time'] for r in rows])
    lanes = [('speed', 'footage speed (x)', E['speed']), ('zoom', 'camera zoom', E['lanes']['zoom']), ('zoom_final', 'zoom after cover', None),
             ('roll', 'roll (deg)', E['lanes']['roll']), ('yaw', 'yaw turn (deg)', E['lanes']['yaw']), ('pitch', 'pitch (deg)', E['lanes']['pitch']),
             ('pivot_mix', 'pivot blue(0) to midpoint(1)', E['lanes']['pivot_mix']), ('ring_mix', 'pivot to ring centre', E['lanes']['ring_mix']),
             ('neg', 'local negative', E['lanes']['neg']), ('local_blur', 'localized blur', E['lanes']['local_blur']),
             ('aperture_r', 'aperture radius (px)', E['lanes']['aperture_r']), ('aperture_sigma', 'aperture blur sigma', E['lanes']['aperture_sigma']),
             ('vignette', 'vignette', E['lanes']['vignette']), ('canvas_glow', 'canvas glow', E['lanes']['canvas_glow'])]
    fig, axs = plt.subplots(len(lanes), 1, figsize=(13, 2.0 * len(lanes)), sharex=True)
    for ax, (k, lab, keys) in zip(axs, lanes):
        ax.plot(t, [r[k] for r in rows], color='#6b4cff', lw=1.8)
        if keys:
            for key in keys:
                ax.plot(key[0], key[1], 'o', color='#ff3d8b', ms=5)
                if len(key) > 2:
                    ax.annotate(key[2], (key[0], key[1]), fontsize=7, xytext=(3, 4), textcoords='offset points', color='#444')
        ax.set_ylabel(lab, rotation=0, ha='right', fontsize=8)
        for m, c in ((E['audio']['merge_s'], 'r'), (E['audio']['reveal_s'], 'm')):
            ax.axvline(m, color=c, lw=0.7, ls='--')
        ax.grid(alpha=0.25)
    axs[-1].set_xlabel('output seconds  (red dashed = merge 00:03.20, magenta = reveal 00:03.45)')
    fig.tight_layout()
    fig.savefig(out / 'curves.png', dpi=80)
    plt.close(fig)
    # audio ramp picture in the spirit of the owner's "speed ramp your audio" screenshot
    A = E['audio']
    m = am.mean(1)
    tt = np.arange(len(m)) / SR
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(13, 6.5), facecolor='#0b0b14', gridspec_kw={'height_ratios': [3, 2]})
    for ax in (a1, a2):
        ax.set_facecolor('#0b0b14')
        ax.tick_params(colors='#ccc')
        for s in ax.spines.values():
            s.set_color('#444')
    k = 400
    env = np.abs(m[:len(m) // k * k]).reshape(-1, k).max(1)
    te = tt[:len(env) * k:k]
    cols = plt.cm.cool(np.linspace(0.05, 0.95, len(env)))
    a1.vlines(te, -env, env, colors=cols, lw=1.2)
    g = 10 ** (ramps.lane(te, A['gain_db']['master']) / 20)
    a1.plot(te, g * env.max(), color='white', lw=2.2)
    for key in A['gain_db']['master']:
        a1.plot(key[0], 10 ** (key[1] / 20) * env.max(), 'o', color='white', ms=8)
        a1.annotate(f"{key[1]} dB {key[2] if len(key) > 2 else ''}", (key[0], 10 ** (key[1] / 20) * env.max()), color='#ddd', fontsize=8, xytext=(4, 6), textcoords='offset points')
    a1.set_title('Motion sound: decoded waveform from motion.mp4 + master gain ramp (white, keys = dots)', color='white')
    a2.plot(ts, plan_rate, color='#7af', lw=2, label='audio speed = pitch/tempo (x)')
    for key in A['speed']:
        a2.plot(key[0], key[1], 'o', color='#f6c', ms=7)
        a2.annotate(key[2] if len(key) > 2 else '', (key[0], key[1]), color='#ddd', fontsize=8, xytext=(4, 5), textcoords='offset points')
    a2.plot([r['time'] for r in rows], [r['speed'] for r in rows], color='#fc6', lw=1.4, ls='--', label='footage speed (x)')
    a2.set_xlabel('output seconds', color='#ccc')
    a2.legend(facecolor='#1a1a2a', labelcolor='white', fontsize=8)
    for ax in (a1, a2):
        ax.axvline(A['merge_s'], color='#f44', lw=0.8, ls='--')
    fig.tight_layout()
    fig.savefig(out / 'audio_ramp.png', dpi=80, facecolor=fig.get_facecolor())
    plt.close(fig)
    # every easing family the edit can use, with the ones this edit uses marked
    used = set()
    def collect(keys):
        for key in keys:
            if len(key) > 2:
                used.add(key[2])
    collect(E['speed'])
    for v in E['lanes'].values():
        collect(v)
    collect(A['speed'])
    for v in A['gain_db'].values():
        collect(v)
    fams = ['linear', 'smooth', 'smoother', 'hold', 'sine', 'quad', 'cubic', 'quart', 'quint', 'exponential', 'circular', 'back', 'bounce', 'elastic']
    fig, axs = plt.subplots(3, 14, figsize=(22, 5.2))
    x = np.linspace(0, 1, 200)
    for c, f in enumerate(fams):
        for rI, d in enumerate(['-in', '-out', '-in-out']):
            ax = axs[rI, c]
            name = f if f in ('linear', 'smooth', 'smoother', 'hold') else f + d
            if f in ('linear', 'smooth', 'smoother', 'hold') and rI:
                ax.axis('off')
                continue
            on = name in used
            ax.plot(x, ramps.ease(x, name), color='#ff3d8b' if on else '#999', lw=2.2 if on else 1)
            ax.set_title(name + (' *' if on else ''), fontsize=7, color='#c00' if on else '#333')
            ax.set_xticks([]); ax.set_yticks([])
    fig.suptitle(f'Easings available in every lane (red * = used in this edit: {len(used)} kinds)')
    fig.tight_layout()
    fig.savefig(out / 'easings.png', dpi=70)
    plt.close(fig)


def sheet(E, rows, mv, cv_, out):
    marks = [0.0, 0.5, 1.2, 2.0, 2.8, 3.17, 3.2, 3.27, 3.4, 3.7, 4.1, 4.6, 5.2, 5.9, 6.47]
    tiles = []
    n = len(rows)
    for tm in marks:
        i = min(n - 1, int(round(tm * E['fps'])))
        r = rows[i]
        ci = int(round((r['source_frame'] - E['source_in']) / (E['source_out'] - E['source_in']) * (n - 1)))
        a = cv2.resize(mv[i], (384, 216))
        b = cv2.resize(cv_[ci], (384, 216))
        for im, lab in ((a, f"MOTION {r['timecode']}  src {r['source_frame']:.1f}  x{r['speed']:.2f}"), (b, f"CONTROL same src frame")):
            cv2.rectangle(im, (0, 0), (384, 18), (0, 0, 0), -1)
            cv2.putText(im, lab, (4, 13), 0, 0.42, (255, 255, 255), 1, cv2.LINE_AA)
        tiles.append(np.hstack([a, b]))
    while len(tiles) % 2:
        tiles.append(np.zeros_like(tiles[0]))
    cv2.imwrite(str(out / 'frames.jpg'), np.vstack([np.hstack([tiles[k], np.full((216, 6, 3), 255, np.uint8), tiles[k + 1]]) for k in range(0, len(tiles), 2)]), [cv2.IMWRITE_JPEG_QUALITY, 86])


def ab(out, fps):
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(out / 'control.mp4'), '-i', str(out / 'motion.mp4'), '-filter_complex',
                    '[0:v]scale=640:360[c];[1:v]scale=640:360[m];[c][m]hstack=inputs=2,pad=1280:720:0:180:black[v]',
                    '-map', '[v]', '-map', '1:a', '-c:v', 'libx264', '-crf', '18', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k', str(out / 'ab.mp4')], check=True)


if __name__ == '__main__':
    main()
