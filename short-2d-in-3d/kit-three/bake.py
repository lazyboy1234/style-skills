"""Bake one frame range of a story into a JSON scene for the three.js player (site/player.js). No Blender anywhere.
usage: /usr/bin/python3 bake.py story.json run_dir F0 F1 out.json [--assets DIR] [--patch shots_patch.json]
  story.json, run_dir/timeline.json, run_dir/{cards,rig,gen,chars}: the same files the old Blender kit read.
  --patch: {"<shot index>": {key: value, ...}} merged over the story shot (reframes without touching the story file);
  a null value removes that key (e.g. "az": null with "from"/"to" for a hand-placed camera).
  Optional framing keys (story or patch): "frame": [[x, y, z, half_width], ...] set-relative points the auto-framer keeps in shot;
  "frame_low": lowest framed point as a share of each character's height (0.3 default = knees up, 0.5 = waist up);
  a number for everyone or {"<cast id>": share, "*": share} per character.
Python does all the scene logic (sets, props, auto-framing, camera moves, lights per shot, visibility keys, 2D rig poses);
the browser only builds meshes and draws. Port of kit/scene.py (v2) + extra_props.py + rig2d.py."""
import json, math, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
import mat as M, rig as RG, sets as SB

argv = sys.argv[1:]
opt = lambda k, d: argv[argv.index(k) + 1] if k in argv else d
story_p = Path(argv[0]); story = json.loads(story_p.read_text()); run = Path(argv[1]); F0, F1 = int(argv[2]), int(argv[3]); out = Path(argv[4])
ADIR = Path(opt('--assets', story.get('asset_dir', str(run / 'assets'))))
if not ADIR.is_absolute(): ADIR = story_p.resolve().parent / ADIR
tl = json.loads((run / 'timeline.json').read_text())
_seen = {}
for _sh in tl['shots']:
    _k = _seen.get(_sh['line'], 0); _seen[_sh['line']] = _k + 1
    _src = next(l for l in story['lines'] if l['id'] == _sh['line'])['shots'][_k]
    _sh.update({k: v for k, v in _src.items() if k != 'at'})
if '--patch' in argv:
    for k, v in json.loads(Path(opt('--patch', '')).read_text()).items():
        if k.startswith('_'): continue
        sh_ = tl['shots'][int(k)]; sh_.update(v); [sh_.pop(kk) for kk, vv in v.items() if vv is None]; print('patched shot', k, sorted(v))
SETS = list(story['sets']); SPACING = 80.0
def off(n): return (SETS.index(n) * SPACING, 0.0, 0.0)
live = [(si, sh) for si, sh in enumerate(tl['shots']) if sh['start'] <= F1 and sh['end'] > F0]
need_sets = sorted({sh['set'] for _, sh in live}, key=SETS.index)
G = SB.Graph(story, run, ADIR); SB.build(G, need_sets, SETS)
n_set_nodes = len(G.nodes)

art = story.get('art', {}); fps = tl['fps']; ASP = 9 / 16
RIGD = run / 'rig'; CAST_IDS = list(story['cast']); MT = RG.mouth_track(tl)
def ease(t): return 0.6 * t + 0.4 * (t * t * (3 - 2 * t))
def dirv(az, el):
    a, e = math.radians(az), math.radians(el); return (math.sin(a) * math.cos(e), math.cos(a) * math.cos(e), math.sin(e))
def find(name, o):
    c = [G.wpos(x) for x in sorted(G.nodes, key=lambda n: n['name'].lower()) if x['name'].startswith(name) and M.length(M.sub(G.wpos(x), o)) < 40]
    print('FIND', name, c[:1], 'set', o); return c[0] if c else o
def fit(F, d, pts, lens, fill):
    """Same auto-framing search as the Blender kit (tan half-angle 18/lens): keeps every v2 shot framed exactly as before."""
    tv = 18 / lens * fill; th = tv * ASP
    f = M.scale(d, -1); r = M.cross(f, (0, 0, 1)); r = M.norm(r) if M.length(r) > 1e-4 else (1.0, 0.0, 0.0); u = M.cross(r, f)
    def ok(D):
        C = M.add(F, M.scale(d, D))
        for p, hw in pts:
            v = M.sub(p, C); z = M.dot(v, f)
            if z < 0.2 or abs(M.dot(v, r)) + hw > th * z or abs(M.dot(v, u)) > tv * z: return False
        return True
    lo, hi = 0.6, 14.0
    for _ in range(30):
        mid = (lo + hi) / 2
        if ok(mid): hi = mid
        else: lo = mid
    return hi, r

# visibility keys, Blender hide_render style: dict frame -> hidden (a later key on the same frame wins), constant interpolation
VIS = {}; HID0 = set()
def key(n, f, hidden): VIS.setdefault(n['id'], {})[f] = hidden
def hide_outside(objs, a, b):
    for p in objs:
        if p['id'] not in HID0: HID0.add(p['id']); key(p, 0, True)
        key(p, a, False); key(p, b, True)
STATIC_HIDDEN = {n['id'] for n in G.nodes if n['name'].startswith('scr_')}

cam = {}; rigs = []; rigdefs = {}
for si, sh in live:
    o = off(sh['set']); a, b = sh['start'], sh['end']; s = story['sets'][sh['set']]
    pts, blobs, rg = [], [], []
    for ci, ce in enumerate(sh['chars']):
        cid, x, y, st = ce[:4]; dest = M.add(o, (ce[4][0], ce[4][1], 0)) if len(ce) > 4 else None
        bed = st.startswith('bed'); base = M.add(o, (x, y, 0))
        if bed:
            pil = sorted((q for q in G.nodes if q['name'].startswith('pillow')), key=lambda q: M.length(M.sub(q['loc'], base)))
            if pil: base = M.add(pil[0]['loc'], (0, 0.12, -0.08))
        if not (RIGD / cid / 'rig.json').exists():
            print('WARNING: no rig for', cid, '- swapped-card characters are not ported; skipped'); continue
        W, Hh = (0.55, 0.5) if bed else RG.dims(RIGD / cid)
        pts += [((base[0], base[1], base[2] + (0 if bed else Hh * (lambda v: v.get(cid, v.get('*', 0.3)) if isinstance(v, dict) else v)(sh.get('frame_low', 0.3)))), W * 0.45), ((base[0], base[1], base[2] + Hh), W * 0.45)]
        rg.append((cid, base, st, CAST_IDS.index(cid) * 3 + si, dest, bed))
        if dest is not None: pts.append((M.add(dest, (0, 0, Hh * 0.6)), W * 0.45))
        if not bed and dest is None and art.get('blob', 0.62) > 0:
            w_, d_ = W * 0.8 * 0.62, W * 0.8 * 0.3
            bn = G.mesh(f's{si}_{cid}_sh', [(-w_, -d_, 0), (w_, -d_, 0), (w_, d_, 0), (-w_, d_, 0)], [(0, 1, 2, 3)], [(0, 0), (1, 0), (1, 1), (0, 1)],
                        G.misc_mat('blob', {'kind': 'blob', 'a': art.get('blob', 0.62)}), M.add(base, (0, 0, 0.012)))
            bn['shadow'] = False; blobs.append(bn)
    lk = sh.get('look', sh.get('focus'))
    F = M.add(find(lk, o), (0, 0, sh.get('look_dz', 0.0))) if isinstance(lk, str) else M.add(o, tuple(lk))
    if isinstance(lk, str): pts.append((F, 0.25))
    for q in sh.get('frame', []): pts.append((M.add(o, tuple(q[:3])), q[3] if len(q) > 3 else 0.1))   # extra points the camera must keep in frame (props, signs)
    lens = sh.get('lens', 28)
    if 'az' in sh:
        el = sh.get('el', 5); az = sh['az']; mv = sh.get('move', 'push'); D, r = fit(F, dirv(az, el), pts, lens, sh.get('fill', 0.8))
        D = max(D, sh.get('min_dist', 0.8)); rev = mv.endswith('-'); mv = mv.rstrip('-')
        def pose(t, F=F, az=az, el=el, D=D, r=r, mv=mv, rev=rev):
            P = lambda d, k: M.add(F, M.scale(d, D * k))
            if rev: t = 1 - t
            if mv == 'orbit50': return P(dirv(az - 25 + 50 * t, el), 1.1)
            if mv == 'pushorbit': return P(dirv(az - 18 + 36 * t, el), 1.25 - 0.25 * t)
            if mv == 'pullorbit': return P(dirv(az + 18 - 36 * t, el), 1.0 + 0.22 * t)
            if mv == 'rise': return P(dirv(az + 8 * t, el - 10 + 22 * t), 1.1)
            if mv == 'dolly': return P(dirv(az, el), 1.5 - 0.5 * t)
            if mv == 'slide': return M.add(P(dirv(az, el), 1.08), M.scale(r, (-0.5 + t) * D * 0.35))
            if mv == 'push': return P(dirv(az, el), 1.28 - 0.28 * t)
            if mv == 'pull': return P(dirv(az, el), 1.0 + 0.25 * t)
            if mv == 'orbit': return P(dirv(az - 14 + 28 * t, el), 1.1)
            if mv == 'crane': return P(dirv(az, el + 14 - 14 * t), 1.12)
            if mv == 'top': return P(dirv(az + 25 * t, el), 1.15 - 0.15 * t)
            raise ValueError(mv)
        end = pose(1.0)
    else:
        p0, p1 = M.add(o, tuple(sh['from'])), M.add(o, tuple(sh['to'])); pose = lambda t, p0=p0, p1=p1: M.lerp(p0, p1, t); end = p1
    for f in range(a, b):
        t = ease((f - a) / max(1, b - a - 1)); P = M.sub(pose(t), o)
        P = M.add((max(-2.9, min(2.9, P[0])), max(-2.9, min(4.6, P[1])), max(0.35, min(3.4, P[2]))), o)
        cam[f] = {'p': [round(c, 6) for c in M.add(P, (0.015 * math.sin(f * 0.21), 0, 0.01 * math.sin(f * 0.17)))], 't': [round(c, 6) for c in F], 'lens': lens}
    fgs = []; before = len(G.nodes)
    fwd = M.norm(M.sub(F, end)); rt = M.norm(M.cross(fwd, (0, 0, 1)))
    for g in sh.get('fg', []):
        kind, frac, side, dz = g[0], g[1], g[2], g[3]
        fh = M.norm((fwd[0], fwd[1], 0)) if dz == 'floor' else fwd
        pos = M.add(M.add(M.add(end, M.scale(fh, frac)), M.scale(rt, side)), (0, 0, 0 if dz == 'floor' else dz))
        if dz == 'floor': pos = (pos[0], pos[1], o[2])
        if kind.startswith('asset:'): G.asset(kind[6:], pos, g[4] if len(g) > 4 else 0, g[5] if len(g) > 5 else 1.0, name=f'fg{si}')
        else: G.prop([kind, pos[0] - o[0], pos[1] - o[1], pos[2] - o[2]], s, o)
    for g in sh.get('props', []): G.prop(g, s, o)
    fgs = G.nodes[before:]
    cen = M.scale((sum(p[0] for p, _ in pts), sum(p[1] for p, _ in pts), sum(p[2] for p, _ in pts)), 1 / max(1, len(pts)))
    kl = G.light('SPOT', M.add(M.add(end, M.scale(rt, 1.1)), (0, 0, 1.2)), s['light'], sh.get('key', 400), 0.6, aim=cen, spot=55)
    rl = G.light('SPOT', M.add(M.add(M.sub(cen, M.scale(fwd, 2.2)), M.scale(rt, -0.8)), (0, 0, 1.8)), s['fill'], 300, 0.4, aim=cen, spot=50)
    shown = [x for x in G.nodes if any(x['name'] == k or x['name'].startswith(k + '.') for k in sh.get('show', []))]
    hide_outside(shown + fgs + blobs + [kl, rl] + ([G.suns[sh['set']]] if sh['set'] in G.suns else []), a, b)
    for cid, base, st, seed, dest, bed in rg:
        if cid not in rigdefs:
            R = RG.build(RIGD / cid)
            rigdefs[cid] = {'R': R, 'json': {'bones': R.bones, 'meshes': R.meshes}}
        R = rigdefs[cid]['R']; fr = {}
        for f in range(max(a, F0), min(b - 1, F1) + 1):
            skin, kv = RG.frame(R, st, f, a, fps, MT, seed)
            loc = base if dest is None else M.lerp(base, dest, max(0.0, min(1.0, (f - a) / max(1, b - a - 1))))
            fr[f] = {'loc': [round(c, 6) for c in loc], 'skin': [M.flat12(S) for S in skin], 'keys': [round(k, 4) for k in kv]}
        rigs.append({'name': f's{si}_{cid}', 'cid': cid, 'a': a, 'b': b, 'bed': bed, 'frames': fr})

# ------------------------------------------------------------------ write
def vis_of(n):
    ks = VIS.get(n['id'])
    if not ks: return None if n['id'] not in STATIC_HIDDEN else []
    fs = sorted(ks); spans = []; cur = None
    def hidden_at(f):
        h = ks[fs[0]]
        for k in fs:
            if k <= f: h = ks[k]
            else: break
        return h
    for f in range(F0, F1 + 1):
        v = not hidden_at(f)
        if v and cur is None: cur = [f, f + 1]
        elif v: cur[1] = f + 1
        elif cur is not None: spans.append(cur); cur = None
    if cur is not None: spans.append(cur)
    return spans    # visible in [a, b) spans; None = always visible
mats = list(G.mats.items()); mid = {k: i for i, (k, _) in enumerate(mats)}
nodes = []
for n in G.nodes:
    if n['kind'] == 'empty': continue
    v = vis_of(n)
    if v == [] : continue          # never visible inside this range
    W = G.world(n); rec = {'name': n['name'], 'kind': n['kind'], 'm': M.flat16(W)}
    if n['geo'] is not None: rec['geo'] = n['geo']
    if n['mat'] is not None: rec['mat'] = mid[n['mat']]
    if v is not None: rec['vis'] = v
    if not n.get('shadow', True): rec['noshadow'] = True
    if n.get('bb'): rec['bb'] = True
    if n.get('anim'): rec['anim'] = n['anim']
    if n.get('smooth'): rec['smooth'] = True
    nodes.append(rec)
data = {'F0': F0, 'F1': F1, 'fps': fps, 'art': {'exposure': art.get('exposure', 0.0), 'sky': G.lin(art.get('sky', (40, 40, 48))), 'sky_strength': art.get('sky_strength', 1.0),
        'char_emit': art.get('char_emit', 0.45)}, 'sets': need_sets, 'shots': [si for si, _ in live],
        'mats': [m for _, m in mats], 'nodes': nodes, 'cam': {str(f): cam[f] for f in range(F0, F1 + 1) if f in cam},
        'rigdefs': {k: v['json'] for k, v in rigdefs.items()}, 'rigs': rigs}
out.parent.mkdir(parents=True, exist_ok=True); out.write_text(json.dumps(data, separators=(',', ':')))
print(f'baked {F0}-{F1}: sets {need_sets}, shots {[si for si, _ in live]}, {len(nodes)} nodes, {len(mats)} materials, {len(rigs)} rigs -> {out} ({out.stat().st_size // 1024} KB)')
