"""2D deform rig, three.js edition (no Blender). Same puppet, same maths as kit/rig2d.py, written as plain Python data.
Art: run/rig/<id>/{head,body,arm[,hat]}.png + rig.json (from kit/rigparts.py or drawn by code).
build(rd) -> rest meshes (verts, uvs, faces, per-vertex bone weights, shape-key targets) + bone rest matrices.
frame(R, state, f, a, fps, MT, seed) -> per-bone skin matrices (armature space) + shape-key values for one frame.
pose() and mouth_track() are copied unchanged from rig2d.py, so timings stay mirrored with sfxplan.py.
The player (site/player.js) skins on the CPU: v' = sum w_i * skin_i * (basis + sum k_j * delta_j)."""
import json, math
from pathlib import Path
import mat as M

HT = 1.75 * 1150 / 1200          # standing height in metres (same as the old cards)

# ---------------------------------------------------------------- layout (unchanged from rig2d.py)
def layout(rd):
    m = json.loads((Path(rd) / 'rig.json').read_text()); g = lambda k, d: m.get('set_' + k, d)
    hw, hh = m['head']; bw, bh = m['body']; aw, ah = m['arm']; fx0, fy0, fx1, fy1 = m['face']
    L = {'m': m}
    Hb = 0.56 * HT * g('body', 1.0); Wb = bw * Hb / bh
    sh = min(0.46 * HT / ((fx1 - fx0) * hw), 0.74 * HT / hw) * g('head', 1.0); Wh, Hh = hw * sh, hh * sh; Wf = (fx1 - fx0) * Wh
    zc = Hb - 0.035 * HT + g('neck', 0.0) * HT
    L.update(Hb=Hb, Wb=Wb, Wh=Wh, Hh=Hh, Wf=Wf, zc=zc, hx0=-(fx0 + fx1) / 2 * Wh, hz0=zc - (1 - fy1) * Hh)
    La = 0.33 * HT * g('arm', 1.0); Wa = aw * La / ah
    L.update(La=La, Wa=Wa, sx=m.get('shoulder_w', 0.8) * Wb / 2 - 0.04 * Wa + g('shoulder_dx', 0.0) * Wb, sz=Hb * (0.87 + g('shoulder_dz', 0.0)))
    L['ze'] = min(zc + (0.47 + g('eye_z', 0.0)) * Wf, L['hz0'] + Hh * (1 - fy0) - 0.16 * Wf)
    zm = L['hz0'] + Hh * (1 - m.get('mouth_y', 0.75)) + g('mouth_z', 0.0) * Wf
    L['zm'] = max(zc + 0.10 * Wf, min(zm, L['ze'] - 0.17 * Wf))
    L['H'] = L['hz0'] + Hh; L['W'] = max(Wh, Wb + 1.2 * Wa)
    if 'hat' in m:
        tw, th = m['hat']; Wt = 1.04 * Wf * g('hat', 1.0); Ht_ = th * Wt / tw
        L.update(Wt=Wt, Ht=Ht_, tz=zc + (0.60 + g('hat_z', 0.0)) * Wf); L['H'] = max(L['H'], L['tz'] + Ht_)
    return L
def dims(rd):
    L = layout(rd); return L['W'], L['H']

def sstep(a, b, x):
    t = max(0.0, min(1.0, (x - a) / (b - a))); return t * t * (3 - 2 * t)

# ---------------------------------------------------------------- meshes   (screen coords: xs to the right, z up; local X = -xs, +Y faces the camera)
def grid(x0, z0, W, H, nx, nz, y, flip=False):
    vs = [(-(x0 + W * i / nx), y, z0 + H * j / nz) for j in range(nz + 1) for i in range(nx + 1)]
    fs = [(j * (nx + 1) + i, j * (nx + 1) + i + 1, (j + 1) * (nx + 1) + i + 1, (j + 1) * (nx + 1) + i) for j in range(nz) for i in range(nx)]
    uvs = [((1 - i / nx) if flip else i / nx, j / nz) for j in range(nz + 1) for i in range(nx + 1)]
    return vs, fs, uvs, [(x0 + W * i / nx, z0 + H * j / nz) for j in range(nz + 1) for i in range(nx + 1)]

NR = 18
def mouth_pts(u, w=1.0, hu=0.0, hl=0.0, c=0.10, teeth=0.0):
    t = 0.17 * u; W = w * u; out = []
    def fan(rx, zu, zl, cz, k=1.0):
        pts = [(0.0, cz + c * u * -0.5 * k)]
        for i in range(NR):
            th = 2 * math.pi * i / NR; x = rx * math.cos(th); s = math.sin(th)
            pts.append((x, cz + (zu if s > 0 else zl) * s + c * u * ((x / W) ** 2 - 0.5) * k))
        return pts
    out += fan(W, hu * u + t, hl * u + t, 0.0)
    wi = max(W - t * 1.1, 0.0); out += fan(wi, hu * u, hl * u, 0.0)
    if teeth >= 2: out += fan(wi * 0.94, hu * u * 0.86, hl * u * 0.86, 0.0)
    elif teeth > 0: out += fan(wi * 0.80, hu * u * 0.42, hu * u * 0.42, hu * u * 0.50)
    else: out += fan(0.0, 0.0, 0.0, hu * u * 0.5)
    tg = 0.0 if teeth >= 2 else 1.0; out += fan(wi * 0.55 * tg, hl * u * 0.40 * tg, hl * u * 0.40 * tg, -hl * u * 0.52)
    return out
MOUTHS = {'open': dict(w=0.85, hu=0.32, hl=0.95, c=0.0), 'wide_m': dict(w=1.28, hu=0.26, hl=0.52, c=0.06, teeth=1), 'oo': dict(w=0.52, hu=0.46, hl=0.58, c=0.0),
          'smile': dict(w=1.18, c=0.55), 'frown': dict(w=0.95, c=-0.50), 'grin': dict(w=1.22, hu=0.36, hl=0.40, c=-0.12, teeth=2)}
def eye_pts(r, kind='basis'):
    pts = [(0.0, 0.0)]; hl = [(0.30 * r, 0.34 * r)]; hr = 0.30 * r
    for i in range(NR):
        th = 2 * math.pi * i / NR; x, z = r * math.cos(th), r * math.sin(th)
        if kind == 'blink': x, z = x * 1.25, z * 0.13 - 0.25 * r
        elif kind == 'happy': x = x * 1.45; z = z * 0.16 + 0.75 * r * (1 - (x / (1.45 * r)) ** 2) - 0.25 * r
        elif kind == 'half': z = min(z, 0.12 * r)
        elif kind == 'wide': x, z = x * 1.45, z * 1.45
        pts.append((x, z))
    if kind == 'happy': pts[0] = (0.0, 0.5 * r)
    if kind == 'blink': pts[0] = (0.0, -0.25 * r)
    k = {'basis': 1.0, 'wide': 1.45}.get(kind, 0.0); c = hl[0] if k else pts[0]
    for i in range(NR):
        th = 2 * math.pi * i / NR; hl.append((c[0] * (k or 1) + hr * k * math.cos(th), c[1] * (k or 1) + hr * k * math.sin(th)))
    if not k: hl[0] = pts[0]
    else: hl[0] = (hl[0][0] * k, hl[0][1] * k)
    return pts + hl
def fans(n_fans):
    fs = []
    for k in range(n_fans):
        b = k * (NR + 1)
        fs += [(b, b + 1 + i, b + 1 + (i + 1) % NR) for i in range(NR)]
    return fs

FLAT = {'ink': (18, 14, 14), 'white': (250, 248, 244), 'mouth': (96, 22, 30), 'tongue': (232, 120, 128)}

class Rig: pass
def build(rd):
    """Rest data for one puppet. Bones: name -> rest 4x4 (armature space), parent. Meshes: list of dicts for the player."""
    rd = Path(rd); L = layout(rd); R = Rig(); R.L = L; R.rd = rd
    Hb, Wb, Wf, zc, La, Wa, sx, sz = (L[k] for k in ('Hb', 'Wb', 'Wf', 'zc', 'La', 'Wa', 'sx', 'sz'))
    zh = 0.30 * Hb; lx = 0.22 * Wb; ze, zm = L['ze'], L['zm']; ex = 0.205 * Wf
    R.bones = []; R.rest = {}; R.parent = {}
    def bone(n, h, t, parent=None):
        hd = (-h[0], 0.0, h[1]); tl = (-t[0], 0.0, t[1])
        R.bones.append(n); R.parent[n] = parent; R.rest[n] = M.bone_rest(hd, tl)
    bone('root', (0, 0), (0, 0.12)); bone('hips', (0, zh), (0, 0.46 * Hb), 'root'); bone('spine', (0, 0.46 * Hb), (0, 0.68 * Hb), 'hips'); bone('chest', (0, 0.68 * Hb), (0, 0.95 * Hb), 'spine')
    bone('head', (0, zc + 0.04 * Wf), (0, zc + 0.5 * Wf), 'chest'); bone('jaw', (0, zc + 0.30 * Wf), (0, zc), 'head'); bone('face', (0, ze - 0.1 * Wf), (0, ze + 0.1 * Wf), 'head')
    for s, n in ((-1, 'L'), (1, 'R')):
        bone('brow' + n, (s * ex, ze + 0.10 * Wf), (s * ex, ze + 0.2 * Wf), 'face')
        bone('leg' + n, (s * lx, zh), (s * lx, 0), 'root')
        cuts = [0.0, 0.30, 0.58, 0.82, 1.0]; top = sz
        for k in range(4):
            bone(f'arm{n}{k + 1}', (s * sx, top - La * cuts[k]), (s * sx, top - La * cuts[k + 1]), 'chest' if k == 0 else f'arm{n}{k}')
    bone('mouth', (0, zm), (0, zm + 0.1 * Wf), 'face')
    if 'Wt' in L: bone('hat', (0, L['tz']), (0, L['tz'] + L['Ht']), 'head')
    R.inv = {b: M.inv3(M.rot3(R.rest[b])) for b in R.bones}
    R.axis = {b: M.norm(M.mul3v(R.inv[b], (0, 1, 0))) for b in R.bones}
    R.rest_inv = {b: M.inv4_rigid(R.rest[b]) for b in R.bones}
    R.meshes = []
    def skin(name, vs, fs, uvs, table, mat, shadow=False, body=False, fmat=None, keys=None):
        bi = {b: i for i, b in enumerate(R.bones)}; W = []
        for vi in range(len(vs)):
            ws = [(bi[b], t[vi]) for b, t in table.items() if t[vi] > 0.001]
            W.append(ws)
        R.meshes.append(dict(name=name, v=[c for p in vs for c in p], uv=[c for p in (uvs or []) for c in p], f=fs, w=W, mat=mat, shadow=shadow, body=body, fmat=fmat, keys=keys or {}))
    card = lambda part: {'kind': 'card', 'png': str(rd / f'{part}.png')}
    # body
    vs, fs, uvs, P = grid(-Wb / 2, 0, Wb, Hb, 10, 16, 0.0); T = {k: [] for k in ('hips', 'spine', 'chest', 'legL', 'legR')}
    for x, z in P:
        f = z / Hb; wl = 1 - sstep(0.16, 0.38, f); r = sstep(-0.10 * Wb, 0.10 * Wb, x)
        wc = sstep(0.60, 0.86, f); ws = sstep(0.36, 0.60, f) * (1 - wc); wh = max(0.0, 1 - wc - ws) * (1 - wl)
        T['legL'].append(wl * (1 - r)); T['legR'].append(wl * r); T['hips'].append(wh); T['spine'].append(ws); T['chest'].append(wc)
    skin('body', vs, fs, uvs, T, card('body'), shadow=True, body=True)
    # arms
    for s, n in ((-1, 'L'), (1, 'R')):
        vs, fs, uvs, P = grid(s * sx - Wa / 2, sz + 0.42 * Wa - La * 1.0, Wa, La, 4, 20, 0.006, flip=(s < 0))
        top = sz; T = {f'arm{n}{k}': [] for k in (1, 2, 3, 4)}
        for x, z in P:
            d = max(0.0, min(1.0, (top - z) / La)); b1 = sstep(0.20, 0.40, d); b2 = sstep(0.48, 0.68, d); b3 = sstep(0.76, 0.88, d)
            T[f'arm{n}1'].append(1 - b1); T[f'arm{n}2'].append(b1 * (1 - b2)); T[f'arm{n}3'].append(b2 * (1 - b3)); T[f'arm{n}4'].append(b3)
        skin('arm' + n, vs, fs, uvs, T, card('arm'), body=True)
    # head
    vs, fs, uvs, P = grid(L['hx0'], L['hz0'], L['Wh'], L['Hh'], 10, 10, 0.012); T = {'head': [], 'jaw': []}
    for x, z in P:
        wj = 0.85 * (1 - sstep(zc - 0.02 * Wf, zm + 0.10 * Wf, z)) * (1 - sstep(0.30 * Wf, 0.52 * Wf, abs(x))); T['jaw'].append(wj); T['head'].append(1 - wj)
    skin('head', vs, fs, uvs, T, card('head'), shadow=True)
    if 'Wt' in L:
        vs, fs, uvs, P = grid(-L['Wt'] / 2, L['tz'], L['Wt'], L['Ht'], 2, 2, 0.026 if L['m'].get('set_hat_front') else 0.016)
        skin('hat', vs, fs, uvs, {'hat': [1.0] * len(P)}, card('hat'))
    # face: eyes + brows + mouth, shape keys
    u = 0.105 * Wf; er = 0.056 * Wf; bl, bt = 0.088 * Wf, 0.036 * Wf; vs, fs, fm, grp = [], [], [], {'face': [], 'browL': [], 'browR': [], 'mouth': []}
    def add(pts, y, bone_, cx, cz):
        for x, z in pts:
            vs.append((-(cx + x), y, cz + z))
            for k in grp: grp[k].append(1.0 if k == bone_ else 0.0)
    eyes0 = len(vs)
    for s in (-1, 1): add(eye_pts(er), 0.020, 'face', s * ex, ze)
    fs += fans(4); fm += ([0] * NR + [1] * NR) * 2
    mouth0 = len(vs); add(mouth_pts(u), 0.020, 'mouth', 0, zm)
    fs += [tuple(v + mouth0 for v in f) for f in fans(4)]; fm += [0] * NR + [2] * NR + [1] * NR + [3] * NR
    for i, y in ((1, 0.0204), (2, 0.0208), (3, 0.0208)):
        for k in range(mouth0 + i * (NR + 1), mouth0 + (i + 1) * (NR + 1)): vs[k] = (vs[k][0], y, vs[k][2])
    for k in range(eyes0, mouth0):
        if ((k - eyes0) // (NR + 1)) % 2 == 1: vs[k] = (vs[k][0], 0.0204, vs[k][2])
    for s, n in ((-1, 'L'), (1, 'R')):
        b = len(vs); seg = 6
        for i in range(seg + 1):
            x = -bl + 2 * bl * i / seg; th = bt * (0.62 + 0.38 * math.sin(math.pi * i / seg))
            for z in (-th / 2, th / 2):
                vs.append((-(s * ex + x), 0.020, ze + 0.125 * Wf + z))
                for k in grp: grp[k].append(1.0 if k == 'brow' + n else 0.0)
        fs += [(b + 2 * i, b + 2 * i + 2, b + 2 * i + 3, b + 2 * i + 1) for i in range(seg)]; fm += [0] * seg
    keys = {}
    def key(name_, eyes=None, mouth=None):
        kv = list(vs)
        if eyes:
            for j, s in enumerate((-1, 1)):
                for i, (x, z) in enumerate(eye_pts(er, eyes)):
                    k = eyes0 + j * 2 * (NR + 1) + i; kv[k] = (-(s * ex + x), vs[k][1], ze + z)
        if mouth:
            for i, (x, z) in enumerate(mouth_pts(u, **mouth)): kv[mouth0 + i] = (-x, vs[mouth0 + i][1], zm + z)
        d = {}
        for i, (p, q) in enumerate(zip(vs, kv)):
            if p != q: d[i] = [q[0] - p[0], q[1] - p[1], q[2] - p[2]]
        keys[name_] = d
    for e in ('blink', 'happy', 'half', 'wide'): key(e, eyes=e)
    for k, v in MOUTHS.items(): key(k, mouth=v)
    skin('face', vs, fs, None, grp, {'kind': 'flat', 'cols': [FLAT['ink'], FLAT['white'], FLAT['mouth'], FLAT['tongue']]}, fmat=fm, keys=keys)
    R.leg = zh; R.hc = zc + 0.44 * Wf
    return R

# ---------------------------------------------------------------- narration -> mouth (unchanged)
class Track: pass
def mouth_track(tl):
    env = tl['env']; fps = tl['fps']; n = len(env); words = [tuple(w) for w in tl.get('wt', [])]
    if not words:
        for c in tl.get('caps', []):
            ws = c['text'].split(); d = (c['end'] - c['start']) / max(1, len(ws))
            words += [(w, c['start'] + i * d, c['start'] + (i + 1) * d) for i, w in enumerate(ws)]
    op = [max(0.0, min(1.0, (e - 0.05) / 0.40)) ** 0.8 for e in env]; kind = ['open'] * n; said = [False] * n
    for w, s, e in words:
        f0, f1 = int(s * fps), min(n - 1, int(e * fps)); lw = ''.join(ch for ch in w.lower() if ch.isalpha()); vow = [ch for ch in lw if ch in 'aeiouyw'] or ['a']
        for f in range(f0, f1 + 1):
            said[f] = True; v = vow[min(len(vow) - 1, int((f - f0) / max(1, f1 - f0 + 1) * len(vow)))]
            kind[f] = 'oo' if v in 'ouw' else 'wide_m' if v in 'eiy' else 'open'
        if lw[:1] in ('m', 'b', 'p'):
            for f in (f0, f0 + 1):
                if f < n: op[f] = 0.0
    run_ = 0
    for f in range(n):
        if not said[f]: op[f] *= 0.25
        run_ = run_ + 1 if op[f] > 0.5 else 0
        if run_ > 5: op[f] = 0.22; run_ = 0
    T = Track(); T.open = op; T.kind = kind; T.n = n
    T.soft = [sum(op[max(0, f - 3):f + 4]) / len(op[max(0, f - 3):f + 4]) for f in range(n)]; return T

# ---------------------------------------------------------------- action library (unchanged from rig2d.py)
def h01(*k):
    x = math.sin(sum((i + 1) * 12.9898 * float(v) for i, v in enumerate(k)) + 78.233) * 43758.5453; return x - math.floor(x)
def bell(t, a, b):
    return 0.0 if t <= a or t >= b else math.sin(math.pi * (t - a) / (b - a)) ** 2
S2 = 2 * math.pi
ARMS = ('aRs', 'aRc', 'aRh', 'aLs', 'aLc', 'aLh')
def arms(ch, vals, k=1.0):
    for n, v in zip(ARMS, vals): ch[n] = ch[n] * (1 - k) + v * k
def g_point(ch, k, t, side='R'):
    arms(ch, {'R': (98 + 4 * math.sin(S2 * 2.2 * t), 6, 0, 12, -25, 0), 'L': (12, -25, 0, 98 + 4 * math.sin(S2 * 2.2 * t), 6, 0)}[side], k)
    ch['lean'] += (-3 if side == 'R' else 3) * k; ch['look_x'] += (0.05 if side == 'R' else -0.05) * k
def g_shrug(ch, k, t):
    arms(ch, (40, 66, 25, 40, 66, 25), k); ch['shrug'] += k; ch['head'] += 7 * k; ch['brow_dz'] += 0.03 * k; ch['m_frown'] += 0.5 * k
def g_startle(ch, k, t):
    arms(ch, (74, 24, 10, 74, 24, 10), k); ch['jump'] += 0.055 * HT * k; ch['sq'] -= 0.10 * k; ch['wide'] += k; ch['brow_dz'] += 0.05 * k; ch['m_oo'] += 0.9 * k
def g_turn(ch, k, t, d=1):
    ch['look_x'] += 0.085 * d * k; ch['head'] += -5 * d * k; ch['spine'] += -2 * d * k
GEST = {'point': g_point, 'shrug': g_shrug, 'startle': g_startle, 'turn': g_turn}

def pose(st, f, a, fps, MT, seed):
    ch = dict.fromkeys(('jump', 'lean', 'sq', 'root_dx', 'root_dz', 'hip_dx', 'hip_dz', 'hips', 'spine', 'chest', 'breath', 'head', 'head_dz', 'head_s', 'look_x', 'look_z', 'jaw',
                        'shrug', 'legL', 'legR', 'fold', 'blink', 'happy', 'half', 'wide', 'browL', 'browR', 'brow_dz', 'm_open', 'm_wide_m', 'm_oo', 'm_smile', 'm_frown', 'm_grin') + ARMS, 0.0)
    t = (f - a) / fps; T = f / fps; ph = seed * 2.39; fi = min(max(f, 0), MT.n - 1); o = MT.open[fi]; os_ = MT.soft[fi]; kind = MT.kind[fi]
    sn = math.sin; br = sn(S2 * 0.33 * T + ph)
    ch['hip_dz'] = 0.004 * HT * br; ch['breath'] = 0.02 * br; ch['head_dz'] = 0.003 * HT * sn(S2 * 0.33 * T + ph - 0.8)
    ch['head'] = 2.2 * sn(S2 * 0.19 * T + ph * 1.3) + 1.2 * sn(S2 * 0.43 * T + ph); ch['spine'] = 1.2 * sn(S2 * 0.15 * T + ph); ch['chest'] = 0.9 * sn(S2 * 0.23 * T + ph * 0.7)
    arms(ch, (7 + 2.5 * sn(S2 * 0.33 * T + ph - 1.2), -10 + 3 * sn(S2 * 0.4 * T + ph), 0, 7 + 2.5 * sn(S2 * 0.33 * T + ph - 1.7), -10 + 3 * sn(S2 * 0.4 * T + ph + 1), 0))
    per = 2.3 + 1.5 * h01(seed, 1); tb = ((T + seed * 0.7) % per) * fps; ch['blink'] = (0.6, 1.0, 1.0, 0.45)[int(tb)] if tb < 4 else 0.0
    gk = math.floor((T + seed * 1.3) / 1.9); tg = (T + seed * 1.3) - gk * 1.9; pick = lambda k: (-0.05, 0.0, 0.05, 0.0)[int(h01(seed, k, 3) * 4)]
    ch['look_x'] = pick(gk - 1) + (pick(gk) - pick(gk - 1)) * sstep(0, 0.2, tg); ch['head'] += ch['look_x'] * -40; ch['m_smile'] = 0.15
    if t < 0.6: ch['sq'] = -0.08 * math.exp(-t * 8) * math.cos(t * 26)
    talk = False
    if st in GEST:
        GEST[st](ch, bell(t % 2.4, 0.15, 2.2), t)
    elif st == 'idle':
        ch['head'] += 2.5 * os_; ch['head_dz'] -= 0.004 * HT * os_
        k = math.floor((t + seed * 0.9) / 2.9); tk = (t + seed * 0.9) - k * 2.9; r = h01(seed, k, 7); e = bell(tk, 0.3, 2.0)
        if r < 0.42: g_turn(ch, e, t, 1 if h01(seed, k, 9) > 0.5 else -1)
        elif r < 0.62: g_shrug(ch, e, t)
        elif r < 0.74: ch['head'] += 9 * e * sn(S2 * 2.2 * tk)
    elif st == 'talk':
        talk = True; ch['head'] += 9 * os_ - 3; ch['head_dz'] += 0.010 * HT * o; ch['brow_dz'] += 0.07 * o; ch['wide'] = max(ch['wide'], 0.8 * sstep(0.55, 0.9, os_))
        gl = 1.5; k = math.floor(t / gl); x = sstep(0.0, 0.26, t - k * gl); beat = 24 * os_ + 9 * sn(S2 * 2.4 * t)
        side = 'R' if int(seed) % 2 == 0 else 'L'
        def gest(i, kk):
            i = (i + int(seed)) % 3
            if i == 0: arms(ch, (58 + 0.5 * beat, 100 + beat, 0, 10, -22, 0) if side == 'R' else (10, -22, 0, 58 + 0.5 * beat, 100 + beat, 0), kk)
            elif i == 1: g_point(ch, kk, t, side)
            else: arms(ch, (36 + 0.4 * beat, 60 + beat, 22, 36 + 0.4 * beat, 60 + beat, 22), kk); ch['shrug'] += 0.5 * kk
        tilt = lambda j: (-6.0, 5.0, -3.0)[j % 3]; shift = lambda j: (0.010, -0.008, 0.004)[j % 3]
        gest(k - 1, 1.0); gest(k, x); ch['head'] += tilt(k - 1) * (1 - x) + tilt(k) * x; ch['hip_dx'] += HT * (shift(k - 1) * (1 - x) + shift(k) * x)
        ch['lean'] += 4.5 * sn(S2 * 0.6 * t + ph); ch['spine'] += 6 * sn(S2 * 0.6 * t + ph + 0.6); ch['sq'] += 0.035 * bell(t - k * gl, 0.0, 0.3)
    elif st == 'laugh':
        hz = 3.4; b = abs(sn(S2 * hz / 2 * t + ph)); sway = sn(S2 * 0.8 * t + ph)
        ch['happy'] = 1.0; ch['blink'] = 0.0; ch['m_open'] = 0.55 + 0.45 * b; ch['m_wide_m'] = 0.45; ch['jaw'] = 0.6 + 0.4 * b; ch['m_smile'] = 0.6
        ch['lean'] = 8 * sway; ch['spine'] = 16 * sway - 4; ch['chest'] = 10 * sway; ch['head'] = 14 * sway + 7 * sn(S2 * hz * t)
        ch['hip_dz'] = -0.022 * HT * b; ch['sq'] = 0.05 * b; ch['breath'] = 0.06 * b; ch['head_dz'] = 0.02 * HT * b; ch['brow_dz'] = 0.03
        arms(ch, (30 + 18 * b, -112 + 16 * sn(S2 * hz * t), 10, 30 + 18 * (1 - b), -112 - 16 * sn(S2 * hz * t), 10))
    elif st == 'happy':
        talk = True; hop = abs(sn(S2 * 0.8 * t + ph)); ch['jump'] = 0.05 * HT * hop ** 1.4; ch['sq'] = 0.07 * (1 - hop) ** 3 - 0.04 * hop
        ch['m_smile'] = 1.0; ch['brow_dz'] = 0.04; ch['happy'] = 1.0 if hop > 0.75 else 0.0; ch['blink'] = 0.0 if hop > 0.75 else ch['blink']
        w = sn(S2 * 2.0 * t); arms(ch, (122 + 10 * w, 14 + 14 * w, 20 * w, 122 - 10 * w, 14 - 14 * w, -20 * w)); ch['head'] += 6 * sn(S2 * 0.8 * t + ph)
    elif st == 'sad':
        sw = sn(S2 * 0.16 * t + ph); ch['head'] = 4 * sw - 3; ch['head_dz'] = -0.018 * HT; ch['look_z'] = -0.045; ch['look_x'] = 0.045 * sn(S2 * 0.38 * t + ph)
        ch['spine'] = 3.5 * sw; ch['chest'] = 2.5 * sw; ch['lean'] = 1.5 * sw; ch['hip_dz'] = -0.012 * HT + 0.006 * HT * br; ch['breath'] = 0.035 * sn(S2 * 0.2 * t)
        ch['browL'] = 17; ch['browR'] = -17; ch['m_frown'] = 1.0; ch['m_smile'] = 0; ch['half'] = 0.45
        arms(ch, (3 + 2 * sw, -4, 0, 3 - 2 * sw, -4, 0))
    elif st == 'angry':
        talk = True; sh = sn(S2 * 7 * t); k = math.floor((t + seed * 0.5) / 1.7); tk = (t + seed * 0.5) - k * 1.7; e = bell(tk, 0.1, 1.2); stomp = bell(tk, 1.25, 1.65)
        ch['browL'] = -22; ch['browR'] = 22; ch['brow_dz'] = -0.02; ch['m_grin'] = 1.0 - 0.8 * o; ch['m_smile'] = 0; ch['blink'] = 0
        ch['hip_dx'] = 0.004 * HT * sh; ch['head'] += 3 * sh * 0.5 + 4 * sn(S2 * 0.9 * t + ph); ch['spine'] += 3 * sn(S2 * 0.9 * t + ph)
        arms(ch, (34, -78 + 9 * sh, 0, 34, -78 - 9 * sh, 0))
        if k % 2 == int(seed) % 2: g_point(ch, e, t, 'R' if int(seed) % 2 == 0 else 'L'); ch['aRs' if int(seed) % 2 == 0 else 'aLs'] += 9 * e * sn(S2 * 3 * t)
        ch['jump'] += 0.03 * HT * stomp; ch['sq'] += 0.06 * bell(tk, 1.55, 1.7)
    elif st == 'scrub':
        r = sn(S2 * 3.0 * t); ch['look_z'] = -0.05; ch['head'] = 3 * sn(S2 * 0.5 * t + ph); ch['head_dz'] = -0.008 * HT; ch['spine'] = 2 * r * 0.4; ch['hip_dx'] = 0.003 * HT * r
        ch['browL'] = -8; ch['browR'] = 8; ch['m_smile'] = 0
        arms(ch, (36 + 4 * r, -126 + 12 * r, 14 * r, 36 - 4 * r, -126 - 12 * r, -14 * r))
    elif st == 'kneel':
        talk = True; p = sn(S2 * 2.4 * t + ph); ch['fold'] = 0.66; ch['look_z'] = 0.04; ch['head'] = 5 * sn(S2 * 0.7 * t + ph); ch['browL'] = 18; ch['browR'] = -18; ch['m_smile'] = 0; ch['m_frown'] = 0.5
        ch['hip_dz'] += 0.006 * HT * p; ch['spine'] = 3 * sn(S2 * 0.7 * t + ph); arms(ch, (55 + 3 * p, -150 + 6 * p, 0, 55 + 3 * p, -150 - 6 * p, 0))
    elif st in ('bed', 'bedhappy'):
        for k in ('look_x', 'head', 'spine', 'chest', 'sq'): ch[k] = 0.0
        ch['bed'] = 1.0; ch['lean'] = 76 + 3 * sn(S2 * 0.21 * T + ph); ch['head_s'] = 0.02 * sn(S2 * 0.28 * T + ph)
        if st == 'bed': ch['half'] = 0.75; ch['browL'] = 14; ch['browR'] = -14; ch['m_frown'] = 0.8; ch['m_smile'] = 0; ch['m_oo'] = 0.25 * max(0.0, sn(S2 * 0.28 * T + ph))
        else: ch['happy'] = 1.0; ch['blink'] = 0.0; ch['m_smile'] = 1.0; ch['head'] = 3 * sn(S2 * 0.5 * T + ph)
    elif st == 'walk':
        w = sn(S2 * 1.8 * t); ch['legL'] = 20 * w; ch['legR'] = -20 * w; ch['hip_dz'] = 0.012 * HT * abs(math.cos(S2 * 1.8 * t)); ch['lean'] = -3; ch['spine'] = 2 * w
        arms(ch, (4, -18, 0, 4, -18, 0)); ch['aRs'] += 24 * w; ch['aLs'] += 24 * w
    if talk:
        ch['m_' + kind] += o * (1.0 if kind == 'open' else 0.9); ch['m_open'] += 0.35 * o if kind != 'open' else 0.0; ch['jaw'] += o
    ch['aRs'] += ch['jump'] / HT * 220; ch['aLs'] += ch['jump'] / HT * 220
    return ch

KEYS = ('blink', 'happy', 'half', 'wide', 'open', 'wide_m', 'oo', 'smile', 'frown', 'grin')
def apply(R, ch, lag):
    """Channels -> per-bone basis (loc, quat, scale) -> pose matrices -> skin matrices (armature space), plus shape-key values.
    Same channel maths as rig2d.apply; the Blender pose-bone evaluation (parent_pose @ parent_rest^-1 @ rest @ T R S) is done here."""
    L = R.L; Wf = L['Wf']; rad = math.radians
    basis = {b: [None, None, None] for b in R.bones}   # loc, quat, scale in bone-local space
    def rot(n, deg): basis[n][1] = M.quat_axis(R.axis[n], rad(deg))
    def loc(n, dx, dz): basis[n][0] = M.mul3v(R.inv[n], (-dx, 0, dz))
    def scl(n, sx, sz):
        i = R.inv[n]; basis[n][2] = [abs(i[r][0]) * sx + abs(i[r][1]) + abs(i[r][2]) * sz for r in range(3)]
    drag = (lag['lean'] + lag['spine'] + lag['chest']) - (ch['lean'] + ch['spine'] + ch['chest']); bed = ch.get('bed', 0)
    rdx, rdz = ch['root_dx'], ch['jump'] + ch['root_dz']
    if bed:
        th = rad(ch['lean']); rdx += math.sin(th) * R.hc; rdz += 0.26 - math.cos(th) * R.hc
    rot('root', ch['lean']); loc('root', rdx, rdz); scl('root', 1 + ch['sq'] * 0.8, 1 - ch['sq'])
    fold = ch['fold'] * R.leg; hz = ch['hip_dz'] - fold
    rot('hips', ch['hips']); loc('hips', ch['hip_dx'], hz); rot('spine', ch['spine']); rot('chest', ch['chest']); scl('chest', 1 + ch['breath'], 1 + ch['breath'] * 0.4)
    rot('head', ch['head'] + 0.5 * drag); loc('head', 0, ch['head_dz']); scl('head', 1 + ch['head_s'] + 0.012 * ch['jaw'], 1 - ch['head_s'])
    loc('jaw', 0, -ch['jaw'] * 0.05 * Wf); loc('face', ch['look_x'] * Wf, ch['look_z'] * Wf); loc('mouth', 0, -ch['jaw'] * 0.022 * Wf)
    rot('browL', ch['browL']); loc('browL', 0, ch['brow_dz'] * Wf); rot('browR', ch['browR']); loc('browR', 0, ch['brow_dz'] * Wf)
    for s, n in ((-1, 'L'), (1, 'R')):
        sw = 0.9 * drag * -s
        rot(f'arm{n}1', s * (ch[f'a{n}s'] + sw)); loc(f'arm{n}1', 0, ch['shrug'] * 0.035 * HT)
        rot(f'arm{n}2', s * (ch[f'a{n}c'] * 0.5 + sw * 0.6)); rot(f'arm{n}3', s * (ch[f'a{n}c'] * 0.5 + sw * 0.6)); rot(f'arm{n}4', s * ch[f'a{n}h'])
        k = max(0.12, (R.leg + hz) / R.leg); rot('leg' + n, ch['leg' + n]); loc('leg' + n, ch['hip_dx'], hz); scl('leg' + n, 1.0 + (1 - k) * 0.25, k)
    if 'hat' in R.rest:
        rot('hat', 0.9 * (lag['head'] - ch['head']) + 0.6 * drag); loc('hat', 0, 0.8 * ((lag['jump'] - ch['jump']) + (lag['hip_dz'] - ch['hip_dz'])))
    kv = {}
    for kb, v in (('blink', ch['blink'] * (1 - ch['happy'])), ('happy', ch['happy']), ('half', ch['half'] * (1 - ch['blink'])), ('wide', ch['wide']),
                  ('open', ch['m_open']), ('wide_m', ch['m_wide_m']), ('oo', ch['m_oo']), ('smile', ch['m_smile']), ('frown', ch['m_frown']), ('grin', ch['m_grin'])):
        kv[kb] = max(0.0, min(1.0, v))
    pose_m = {}; skin = []
    for b in R.bones:                      # parents come first in R.bones
        lc, q, sc = basis[b]; B = M.trs(lc or (0, 0, 0), q or (1, 0, 0, 0), sc or (1, 1, 1))
        p = R.parent[b]
        P = M.mul4(R.rest[b], B) if p is None else M.mul4(M.mul4(pose_m[p], M.mul4(R.rest_inv[p], R.rest[b])), B)
        pose_m[b] = P; skin.append(M.mul4(P, R.rest_inv[b]))
    return skin, [kv[k] for k in KEYS]

def frame(R, st, f, a, fps, MT, seed):
    return apply(R, pose(st, f, a, fps, MT, seed), pose(st, f - 2, a, fps, MT, seed))
