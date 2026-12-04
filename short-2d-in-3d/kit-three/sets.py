"""Set builder, three.js edition (no Blender). A line-by-line port of kit/scene.py build_set/prop and the v2 extra_props.py kinds.
Instead of bpy objects it writes a flat node list (name, geometry, material, world matrix, flags) that site/player.js turns into three.js meshes.
Names follow Blender's rule (a taken name gets .001, .002) and the list keeps Blender's name order, so 'look' and 'show' lookups by name prefix
find the same objects as before."""
import math, random
from pathlib import Path
import mat as M

V = lambda *a: tuple(float(x) for x in a)

class Graph:
    def __init__(self, story, run, adir):
        self.story, self.run, self.adir = story, Path(run), Path(adir)
        self.nodes = []; self.names = set(); self.mats = {}; self.cards = []; self.suns = {}
    # ---- names
    def uname(self, name):
        if name not in self.names: self.names.add(name); return name
        k = 1
        while f'{name}.{k:03d}' in self.names: k += 1
        n = f'{name}.{k:03d}'; self.names.add(n); return n
    # ---- nodes
    def add(self, name, kind, geo=None, mat=None, loc=(0, 0, 0), rot=(0, 0, 0), sc=(1, 1, 1), parent=None, R3=None, **flags):
        n = {'id': len(self.nodes), 'name': self.uname(name), 'kind': kind, 'geo': geo, 'mat': mat, 'parent': parent,
             'loc': V(*loc), 'rot': V(*rot), 'sc': V(*sc), 'R3': R3, 'shadow': True}
        n.update(flags); self.nodes.append(n); return n
    def local(self, n): return M.obj(n['loc'], n['rot'], n['sc'], n['R3'])
    def world(self, n):
        W = self.local(n); p = n['parent']
        while p is not None: W = M.mul4(self.local(p), W); p = p['parent']
        return W
    def wpos(self, n):
        W = self.world(n); return (W[0][3], W[1][3], W[2][3])
    # ---- materials (same keys and defaults as scene.py mat())
    def lin(self, rgb): return [round(pow(v / 255, 2.2), 6) for v in rgb]
    def mat(self, name, rgb=(200, 200, 200), rough=0.6, emit=0.0, tex=None, tile=1.0, metal=0.0, tint=None, alpha=1.0):
        key = repr((name, list(rgb), emit, tex, tile, tint, rough, metal, alpha))
        if key in self.mats: return key
        td = self.adir / 'textures' / tex if tex else None
        t = None
        if td and (td / 'diff.jpg').exists():
            t = {'dir': str(td), 'rough': (td / 'rough.jpg').exists(), 'nor': (td / 'nor.jpg').exists()}
        self.mats[key] = {'kind': 'std', 'name': name, 'rgb': self.lin(rgb), 'rough': rough, 'metal': metal, 'emit': emit, 'tex': t, 'tile': tile,
                          'tint': self.lin(tint) if (tint and t) else None, 'alpha': alpha}
        return key
    def card_mat(self, png, emit=0.35):
        k = repr(('card', str(png), emit))
        if k not in self.mats: self.mats[k] = {'kind': 'card', 'png': str(png), 'emit': emit, 'rough': 0.85}
        return k
    def img_mat(self, kind, png, emit, rough):
        k = repr((kind, str(png), emit))
        if k not in self.mats: self.mats[k] = {'kind': kind, 'png': str(png), 'emit': emit, 'rough': rough}
        return k
    def misc_mat(self, key, spec):
        if key not in self.mats: self.mats[key] = spec
        return key
    # ---- primitives (Blender primitive defaults: cylinder 32 verts unless given, uv sphere 32x16, torus 48x12)
    def box(self, name, loc, size, m, bevel=0.0, parent=None):
        return self.add(name, 'mesh', {'t': 'box', 's': V(*size), 'bevel': bevel}, m, loc, parent=parent)
    def cyl(self, name, loc, r, h, m, verts=24, rot=None, parent=None):
        return self.add(name, 'mesh', {'t': 'cyl', 'r': r, 'h': h, 'n': verts}, m, loc, rot or (0, 0, 0), parent=parent)
    def sph(self, name, loc, r, m, sc_=(1, 1, 1), parent=None):
        return self.add(name, 'mesh', {'t': 'sph', 'r': r}, m, loc, sc=sc_, parent=parent)
    def torus(self, name, loc, R, r, m, rot=(0, 0, 0)):
        return self.add(name, 'mesh', {'t': 'torus', 'R': R, 'r': r}, m, loc, rot)
    def lathe(self, name, loc, prof, m, thick=0.008):
        return self.add(name, 'mesh', {'t': 'lathe', 'p': [list(p) for p in prof], 'n': 48, 'thick': thick}, m, loc)
    def curve(self, name, pts, r, m):
        return self.add(name, 'mesh', {'t': 'tube', 'p': [list(V(*p)) for p in pts], 'r': r}, m)
    def mesh(self, name, vs, fs, uvs, m, loc=(0, 0, 0), parent=None, **fl):
        return self.add(name, 'mesh', {'t': 'mesh', 'v': [round(c, 6) for p in vs for c in p], 'f': [list(f) for f in fs], 'uv': [c for p in uvs for c in p] if uvs else None}, m, loc, parent=parent, **fl)
    def light(self, kind, loc, rgb, energy, size=1.0, aim=None, spot=60, parent=None):
        R3 = M.track_negz_y(M.sub(aim, loc)) if aim is not None else None
        return self.add('L', 'light', {'type': kind, 'rgb': [round(pow(v / 255, 2.2), 6) for v in rgb], 'W': energy, 'size': size, 'spot': spot, 'blend': 0.6}, None, loc, R3=R3, parent=parent)
    def empty(self, name, loc, rotz):
        return self.add(name, 'empty', None, None, loc, (0, 0, math.radians(rotz)))
    def quad(self, name, W, Hh, m, x0=None):
        x0 = -W / 2 if x0 is None else x0
        return self.mesh(name, [(x0, 0, 0), (x0 + W, 0, 0), (x0 + W, 0, Hh), (x0, 0, Hh)], [(0, 1, 2, 3)], [(1, 0), (0, 0), (0, 1), (1, 1)], m)
    def squad(self, name, W, H, m):
        return self.mesh(name, [(W / 2, 0, -H / 2), (-W / 2, 0, -H / 2), (-W / 2, 0, H / 2), (W / 2, 0, H / 2)], [(0, 1, 2, 3)], [(0, 0), (1, 0), (1, 1), (0, 1)], m)

def img_size(png):
    """PNG/JPEG width, height without PIL."""
    b = Path(png).read_bytes()
    if b[:8] == b'\x89PNG\r\n\x1a\n': return int.from_bytes(b[16:20], 'big'), int.from_bytes(b[20:24], 'big')
    i = 2
    while i < len(b):
        if b[i] != 0xFF: i += 1; continue
        mk = b[i + 1]; ln = int.from_bytes(b[i + 2:i + 4], 'big')
        if mk in (0xC0, 0xC1, 0xC2): return int.from_bytes(b[i + 7:i + 9], 'big'), int.from_bytes(b[i + 5:i + 7], 'big')
        i += 2 + ln
    raise ValueError(png)

IRON = (30, 30, 34); BRASS = (200, 155, 70); ENAMEL = (240, 240, 236); BLUE = (40, 70, 140)

def build(G, set_names, all_sets):
    """Build the listed sets at their scene.py offsets (index in story.sets * 80 m)."""
    story, run = G.story, G.run
    SPACING = 80.0
    def off(n): return (all_sets.index(n) * SPACING, 0.0, 0.0)
    mat, box, cyl, sph, torus, lathe, curve, light = G.mat, G.box, G.cyl, G.sph, G.torus, G.lathe, G.curve, G.light

    def card(cid, loc, height, face='cam', emit=0.35):
        png = run / 'cards' / f'{cid}.png'
        if not png.exists(): print('MISSING card', cid); return None
        w, h = img_size(png)
        o = G.quad('card_' + cid, height * w / h, height, G.card_mat(png, emit)); o['loc'] = V(*loc)
        if face == 'cam': o['bb'] = True; G.cards.append(o)
        else: o['rot'] = (0.0, 0.0, math.radians(face))
        return o
    def asset(aid, loc, rotz=0.0, scale=1.0, name=None):
        g = sorted((G.adir / 'models' / aid).glob('*.gltf'))
        if not g: print('MISSING asset', aid); return None
        return G.add(name or aid, 'asset', {'t': 'asset', 'id': aid, 'file': str(g[0])}, None, loc, (0, 0, math.radians(rotz)), (scale,) * 3)
    G.card = card; G.asset = asset

    def hero_basin(L):
        iron = mat('iron', IRON, 0.35, metal=0.9); en = mat('enamel', ENAMEL, 0.12); bl = mat('enblue', BLUE, 0.2)
        lathe('basin', L(0, 0, 0.86), [(0.0, 0.0), (0.09, 0.0), (0.13, 0.025), (0.22, 0.08), (0.29, 0.13), (0.32, 0.15), (0.335, 0.155)], en)
        torus('basin_rim', L(0, 0, 0.86 + 0.155), 0.335, 0.012, bl)
        cyl('basin_water', L(0, 0, 0.86 + 0.11), 0.27, 0.004, mat('chlorine', (150, 200, 175), 0.03, alpha=0.9), 48)
        torus('stand_ring', L(0, 0, 0.87), 0.30, 0.018, iron); torus('stand_ring2', L(0, 0, 0.32), 0.21, 0.014, iron)
        for k in range(3):
            a = k * 2 * math.pi / 3; ca, sa = math.cos(a), math.sin(a); P_ = lambda r, z: L(r * ca, r * sa, z)
            curve('stand_leg', [P_(0.30, 0.87), P_(0.20, 0.62), P_(0.24, 0.42), P_(0.20, 0.32), P_(0.30, 0.12), P_(0.36, 0.02)], 0.016, iron)
            torus('scroll', P_(0.27, 0.56), 0.05, 0.010, iron, rot=(math.pi / 2, 0, a + math.pi / 2)); sph('foot', P_(0.36, 0.02), 0.03, iron)
        cyl('shelf', L(0, 0, 0.33), 0.2, 0.02, mat('shelfwood', (110, 70, 40), tex='dark_wooden_planks', tile=0.5), 32)
        lathe('jug', L(0.05, 0.02, 0.34), [(0.0, 0.0), (0.07, 0.0), (0.095, 0.05), (0.10, 0.12), (0.07, 0.2), (0.055, 0.24), (0.075, 0.27)], en)
        torus('jug_band', L(0.05, 0.02, 0.34 + 0.12), 0.1, 0.006, bl); torus('jug_handle', L(0.05 - 0.1, 0.02, 0.34 + 0.15), 0.06, 0.01, en, rot=(math.pi / 2, 0, 0))
        sph('soap', L(-0.16, 0.0, 0.36), 0.04, mat('soap', (220, 200, 150), 0.5), (1.4, 0.9, 0.5))
    def sign(L, x, y, z, name):
        png = run / 'chars' / f'sign_{name}.png'
        m = G.misc_mat(repr(('sign', str(png))), {'kind': 'sign', 'png': str(png) if png.exists() else None, 'metal': 0.7, 'rough': 0.3})
        G.mesh('Plane', [(-0.5, -0.5, 0), (0.5, -0.5, 0), (0.5, 0.5, 0), (-0.5, 0.5, 0)], [(0, 1, 2, 3)], [(0, 0), (1, 0), (1, 1), (0, 1)], m, L(x, y, z))['rot'] = (math.pi / 2, 0, math.pi)
        G.nodes[-1]['sc'] = (0.7, 0.35, 1.0)
        box('sign_frame', L(x, y - 0.02, z), (0.76, 0.03, 0.41), mat('brass', BRASS, 0.3, metal=1.0))
    def curtain(base, h, s):
        vs = []; fs = []; nx, nz = 24, 6
        for j in range(nz + 1):
            for i in range(nx + 1): u = i / nx; vs.append(((u - 0.5) * 0.7, 0.06 * math.sin(u * math.pi * 7), h * j / nz))
        for j in range(nz):
            for i in range(nx): a = j * (nx + 1) + i; fs.append((a, a + 1, a + nx + 2, a + nx + 1))
        G.mesh('curtain', vs, fs, None, mat('curtain', (150, 40, 40), 0.9, tex='fabric_pattern_05', tile=0.3, tint=s.get('curtain', (190, 60, 60))), base, smooth=True)
        cyl('rod', M.add(base, (0, 0, h + 0.03)), 0.02, 0.9, mat('brass', BRASS, 0.3, metal=1), 12, rot=(0, math.pi / 2, 0))

    # ---------------- v2 extra kinds (extra_props.py)
    def _parented(e, objs):
        for ob in objs: ob['parent'] = e
    def _scr_mat(png, emit=1.0): return G.img_mat('scr', png, emit, 0.25)
    def _pic_mat(png, emit=0.18): return G.img_mat('pic', png, emit, 0.6)
    def _screens(e, ids, W, H, y, z, emit=1.0):
        out = []
        for k, sid in enumerate(ids):
            png = run / 'cards' / f'{sid}.png'
            if not png.exists(): print('MISSING screen', sid); continue
            q = G.squad(sid, W, H, _scr_mat(png, emit)); q['loc'] = V(0, y + 0.002 + 0.0005 * k, z); q['parent'] = e; out.append(q)
        return out
    def k_monitor(p, s, o, L):
        _, x, y, z, rz, w = p[:6]; ids = p[6] if len(p) > 6 else []; h = w * 0.625
        e = G.empty('monitor', L(x, y, z), rz); black = mat('bezel', (22, 22, 26), 0.35); grey = mat('kbgrey', (60, 62, 70), 0.5)
        zc = 0.16 + h / 2
        obs = [box('bezel', (0, -0.02, zc), (w + 0.05, 0.035, h + 0.05), black, 0.01), box('stand', (0, -0.04, 0.08), (0.05, 0.03, 0.16), black), box('foot', (0, -0.02, 0.006), (0.26, 0.18, 0.012), black),
               box('glass_off', (0, 0.0, zc), (w, 0.004, h), mat('glassoff', (8, 10, 14), 0.1)),
               box('keyboard', (0, 0.30, 0.012), (0.46, 0.15, 0.022), grey, 0.004), box('mouse', (0.33, 0.30, 0.015), (0.06, 0.1, 0.03), grey, 0.01)]
        _parented(e, obs); _screens(e, ids, w, h, 0.002, zc)
    def k_tv(p, s, o, L):
        _, x, y, z, rz, w = p[:6]; ids = p[6] if len(p) > 6 else []; h = w * 0.5625
        e = G.empty('tv', L(x, y, z), rz); black = mat('bezel', (22, 22, 26), 0.35)
        obs = [box('tvbezel', (0, -0.03, h / 2), (w + 0.06, 0.05, h + 0.06), black, 0.01), box('glass_off', (0, 0.0, h / 2), (w, 0.004, h), mat('glassoff', (8, 10, 14), 0.1))]
        _parented(e, obs); _screens(e, ids, w, h, 0.002, h / 2, 1.3)
    def k_screen(p, s, o, L):
        _, sid, x, y, z, w = p[:6]; rz = p[6] if len(p) > 6 else 0
        png = run / 'cards' / f'{sid}.png'; iw, ih = img_size(png)
        q = G.squad('pic_' + sid, w, w * ih / iw, G.card_mat(png, 0.5)); q['loc'] = L(x, y, z); q['rot'] = (0, 0, math.radians(rz))
    def k_shed(p, s, o, L):
        _, x, y, z, rz = p[:5]; k = p[5] if len(p) > 5 else 1.0
        e = G.empty('shed', L(x, y, z), rz); e['sc'] = (k, k, k)
        plank = mat('plank', (190, 150, 110), 0.8, tex='weathered_plank_siding', tile=0.9); roof = mat('rooftile', (90, 90, 100), 0.7, tex='grey_roof_tiles', tile=0.8)
        dark = mat('doorwood', (90, 60, 40), 0.7, tex='worn_planks', tile=0.7); trim = mat('trim_w', (235, 230, 215), 0.5)
        W_, D_, H_ = 2.8, 2.2, 2.1; obs = [box('shed_body', (0, 0, H_ / 2), (W_, D_, H_), plank)]
        for sgn in (-1, 1):
            r = box('shed_roof', (0, sgn * D_ / 4, H_ + 0.28), (W_ + 0.3, D_ / 2 + 0.35, 0.07), roof); r['rot'] = (math.radians(-27 * sgn), 0, 0); obs.append(r)
        vs = []
        for xx in (-W_ / 2, W_ / 2): vs += [(xx, -D_ / 2, H_), (xx, D_ / 2, H_), (xx, 0, H_ + 0.56)]
        obs.append(G.mesh('gable', vs, [(0, 1, 2), (3, 5, 4)], None, plank))
        obs += [box('shed_door', (-0.55, D_ / 2 + 0.03, 0.95), (0.85, 0.06, 1.9), dark), box('door_frame', (-0.55, D_ / 2 + 0.02, 1.92), (0.97, 0.07, 0.07), trim),
                sph('shed_knob', (-0.22, D_ / 2 + 0.08, 0.95), 0.035, mat('brass', (200, 155, 70), 0.3, metal=1.0)),
                box('shed_window', (0.7, D_ / 2 + 0.02, 1.25), (0.8, 0.03, 0.6), mat('winglow', (255, 196, 110), emit=3.0)),
                box('win_m1', (0.7, D_ / 2 + 0.04, 1.25), (0.04, 0.03, 0.62), trim), box('win_m2', (0.7, D_ / 2 + 0.04, 1.25), (0.82, 0.03, 0.04), trim),
                box('win_frame', (0.7, D_ / 2 + 0.035, 1.25), (0.9, 0.02, 0.7), trim)]
        lc = obs[-1]['loc']; obs[-1]['loc'] = (lc[0], lc[1] - 0.01, lc[2])
        if not (len(p) > 6 and p[6]):
            sg = G.squad('shed_sign', 1.3, 1.3 * 360 / 1400, G.card_mat(run / 'cards' / 'sign_shed.png', 0.6)); sg['loc'] = V(0, D_ / 2 + 0.06, H_ + 0.2); obs.append(sg)
        _parented(e, obs)
        lt = light('POINT', L(x, y, z), (255, 190, 110), 90, 0.2); lt['parent'] = e; lt['loc'] = V(0.0, D_ / 2 + 0.5, 1.9)
    def k_plate(p, s, o, L):
        _, x, y, z, kd = p[:5]; c = L(x, y, z); white = mat('china', (245, 245, 240), 0.2); A = lambda a, b, cc: M.add(c, (a, b, cc))
        if kd == 'meal':
            box('tray', A(0, 0, 0.015), (0.26, 0.19, 0.03), mat('tray', (25, 25, 28), 0.3), 0.01)
            sph('mash', A(-0.05, 0, 0.035), 0.06, mat('mash', (240, 215, 150), 0.6), (1.2, 1.3, 0.45)); sph('pie', A(0.06, 0, 0.035), 0.055, mat('gravy', (140, 70, 30), 0.5), (1, 1.4, 0.5))
            for i in range(5): sph('pea', A(-0.08 + i * 0.02, 0.06, 0.04), 0.012, mat('pea', (90, 170, 50), 0.4))
            return
        cyl('plate', A(0, 0, 0.01), 0.15, 0.02, white, 40); cyl('plate_rim', A(0, 0, 0.022), 0.105, 0.004, mat('china2', (235, 235, 228), 0.2), 40)
        if kd == 'foam':
            for i, (dx, dy, r) in enumerate(((0, 0, 0.055), (0.04, 0.02, 0.04), (-0.035, 0.025, 0.042), (0.01, -0.04, 0.04), (0.0, 0.0, 0.035))):
                sph('foam', A(dx, dy, 0.05 + (0.04 if i == 4 else 0)), r, mat('foam', (255, 255, 255), 0.9, emit=0.2))
            sph('garnish', A(0.02, 0.0, 0.11), 0.015, mat('pea', (90, 170, 50), 0.4))
        if kd == 'sponge':
            box('sponge', A(0, 0, 0.055), (0.14, 0.09, 0.05), mat('sponge', (255, 214, 60), 0.9), 0.01); box('scrub', A(0, 0, 0.087), (0.14, 0.09, 0.016), mat('scrub', (40, 150, 70), 0.9), 0.004)
            for i in range(3): sph('sauce', A(-0.08 + i * 0.05, -0.07, 0.03), 0.012, mat('sauce', (170, 30, 30), 0.3))
    def k_counter(p, s, o, L):
        _, x, y, w, d, h = p[:6]; rz = p[6] if len(p) > 6 else 0; tt = p[7] if len(p) > 7 else 'wood_table'
        e = G.empty('counter', L(x, y, 0), rz)
        obs = [box('counter_body', (0, 0, (h - 0.04) / 2), (w, d, h - 0.04), mat('cabinet', (235, 228, 210), 0.6)), box('counter_top', (0, 0, h - 0.02), (w + 0.04, d + 0.04, 0.04), mat('ctop', (170, 120, 80), 0.4, tex=tt, tile=0.6))]
        for i in range(int(w / 0.6)): obs.append(box('cdoor', (-w / 2 + 0.3 + i * 0.6, d / 2 + 0.005, (h - 0.04) / 2), (0.54, 0.01, h - 0.12), mat('cdoorm', (220, 212, 192), 0.6)))
        _parented(e, obs)
    def k_bulbs(p, s, o, L):
        _, x0, y0, z0, x1, y1, z1, n = p[:8]; sag = p[8] if len(p) > 8 else 0.25; a, b = L(x0, y0, z0), L(x1, y1, z1)
        glow = mat('bulbglow', (255, 205, 130), emit=8.0); wire = mat('wire', (20, 20, 20), 0.5); pts = []
        for i in range(n + 1):
            t = i / n; q = M.sub(M.lerp(a, b, t), (0, 0, sag * 4 * t * (1 - t))); pts.append(q)
            if 0 < i < n: sph('bulb', M.sub(q, (0, 0, 0.05)), 0.035, glow)
        curve('wire', pts, 0.006, wire)
    def k_hen(p, s, o, L):
        _, x, y, z, hgt = p[:5]; flap = p[5] if len(p) > 5 else 0; ph = p[6] if len(p) > 6 else 0
        c = card('hen_flap' if flap else 'hen', L(x, y, z), hgt)
        if not c: return
        c['anim'] = {'z0': z + o[2], 'zamp': 0.06 if flap else 0.015, 'zk': 1.6 if flap else 0.45, 'ph': ph, 'x0': (x + o[0]) if flap else None}
    def k_flatcard(p, s, o, L):
        card(p[1], L(*p[2:5]), p[5], p[6] if len(p) > 6 else 0)
    def k_pic(p, s, o, L):
        _, pid, x, y, z, h = p[:6]; rz = p[6] if len(p) > 6 else 0; fr = p[7] if len(p) > 7 else (40, 30, 26)
        png = run / 'cards' / f'{pid}.png'; iw, ih = img_size(png); w = h * iw / ih
        e = G.empty('pic', L(x, y, z), rz)
        obs = [box('picframe', (0, 0.0, 0), (w + 0.07, 0.035, h + 0.07), mat('picframe_%d_%d_%d' % tuple(fr), fr, 0.45), 0.008)]
        q = G.squad('pic_' + pid, w, h, _pic_mat(png)); q['loc'] = V(0, 0.02, 0); obs.append(q); _parented(e, obs)
    def k_viewwin(p, s, o, L):
        _, x, y, z, w, h, vid = p[:7]; lrgb = p[7] if len(p) > 7 else (255, 190, 150); lw = p[8] if len(p) > 8 else 120; rz = p[9] if len(p) > 9 else 0
        e = G.empty('viewwin', L(x, y, z), rz); frm = mat('winframe', (238, 232, 220), 0.5); vm = _scr_mat(run / 'cards' / f'{vid}.png', 1.0)
        q = G.squad('view_' + vid, w, h, vm); q['loc'] = V(0, 0, 0); q['shadow'] = False
        obs = [q, box('wf_l', (-w / 2 - 0.04, 0.03, 0), (0.08, 0.07, h + 0.16), frm), box('wf_r', (w / 2 + 0.04, 0.03, 0), (0.08, 0.07, h + 0.16), frm),
               box('wf_t', (0, 0.03, h / 2 + 0.04), (w + 0.16, 0.07, 0.08), frm), box('wf_b', (0, 0.03, -h / 2 - 0.04), (w + 0.16, 0.07, 0.08), frm),
               box('wf_m', (0, 0.04, 0), (0.05, 0.05, h), frm), box('wf_h', (0, 0.04, h * 0.18), (w, 0.05, 0.05), frm),
               box('wsill', (0, 0.13, -h / 2 - 0.1), (w + 0.36, 0.26, 0.05), frm)]
        _parented(e, obs)
        if not (len(p) > 10 and p[10] == 'nocurtain'):
            for sx in (-1, 1): curtain(L(x + sx * (w / 2 + 0.36), y + 0.16, 0), z + h / 2 + 0.25, s)
        lt = light('AREA', L(x, y, z), lrgb, lw, max(w, h) * 0.8); lt['parent'] = e; lt['loc'] = V(0, 0.25, 0); lt['rot'] = (math.radians(90), 0, 0); lt['R3'] = None
    def k_tlamp(p, s, o, L):
        _, x, y, z = p[:4]; k = p[4] if len(p) > 4 else 1.0; wt = p[5] if len(p) > 5 else 30
        c = L(x, y, z); dark = mat('lampbase', (50, 40, 36), 0.4)
        cyl('lbase', M.add(c, (0, 0, 0.015 * k)), 0.08 * k, 0.03 * k, dark, 20); cyl('lstem', M.add(c, (0, 0, 0.2 * k)), 0.012 * k, 0.37 * k, dark, 10)
        lathe('lshade', M.add(c, (0, 0, 0.3 * k)), [(0.16 * k, 0.0), (0.1 * k, 0.2 * k)], mat('lshade', (255, 220, 170), 0.6, emit=2.5), 0.004)
        light('POINT', M.add(c, (0, 0, 0.38 * k)), (255, 176, 96), wt, 0.12)
    def k_rug(p, s, o, L):
        _, rid, x, y, w, dd = p[:6]; rz = p[6] if len(p) > 6 else 0
        q = G.squad('rug_' + rid, w, dd, _pic_mat(run / 'cards' / f'{rid}.png', 0.0)); q['loc'] = L(x, y, 0.006); q['rot'] = (math.radians(-90), 0, math.radians(rz))
    def k_books(p, s, o, L):
        _, x, y, z, n = p[:5]; rz = p[5] if len(p) > 5 else 0; rnd = random.Random(p[6] if len(p) > 6 else 1)
        cols = [(150, 40, 40), (40, 70, 130), (220, 180, 60), (60, 110, 70), (230, 225, 210), (120, 60, 110), (200, 110, 50), (40, 40, 44)]
        e = G.empty('books', L(x, y, z), rz); obs = []; th = [rnd.uniform(0.03, 0.055) for _ in range(n)]; xx = -sum(th) / 2
        for t in th:
            hgt = rnd.uniform(0.17, 0.27); ob = box('book', (xx + t / 2, 0, hgt / 2), (t * 0.92, rnd.uniform(0.14, 0.19), hgt), mat('book%d' % rnd.randrange(8), cols[rnd.randrange(8)], 0.7)); obs.append(ob); xx += t
        _parented(e, obs)
    def k_mug(p, s, o, L):
        _, x, y, z = p[:4]; rgb = p[4] if len(p) > 4 else (230, 90, 60); c = L(x, y, z)
        cyl('mug', M.add(c, (0, 0, 0.05)), 0.04, 0.1, mat('mug_%d_%d_%d' % tuple(rgb), rgb, 0.3), 20); cyl('tea', M.add(c, (0, 0, 0.096)), 0.034, 0.004, mat('tea', (90, 50, 25), 0.2), 20)
    def k_papers(p, s, o, L):
        _, x, y, z = p[:4]; rz = p[4] if len(p) > 4 else 0; n = p[5] if len(p) > 5 else 5; rnd = random.Random(int(x * 100) + n)
        for i in range(n):
            b_ = box('paper', L(x, y, z + 0.003 + i * 0.004), (0.21, 0.297, 0.003), mat('paper', (245, 243, 236), 0.8)); b_['rot'] = (0, 0, math.radians(rz + rnd.uniform(-12, 12)))
    def k_aboard(p, s, o, L):
        _, cid, x, y = p[:4]; rz = p[4] if len(p) > 4 else 0; h = p[5] if len(p) > 5 else 1.1
        e = G.empty('aboard', L(x, y, 0), rz); wood = mat('aboardwood', (120, 78, 45), 0.6, tex='worn_planks', tile=0.5); bw = h * 0.82; tilt = math.radians(12)
        obs = []
        for sgn in (1, -1):
            b_ = box('aboard_b', (0, sgn * (h / 2) * math.sin(tilt), h / 2 * math.cos(tilt)), (bw + 0.06, 0.035, h), wood, 0.006); b_['rot'] = (sgn * -tilt, 0, 0); obs.append(b_)
        png = run / 'cards' / f'{cid}.png'
        q = G.squad('chalk_' + cid, bw - 0.06, h - 0.08, _pic_mat(png, 0.25)); q['loc'] = V(0, (h / 2) * math.sin(tilt) + 0.02, h / 2 * math.cos(tilt)); q['rot'] = (-tilt, 0, 0); obs.append(q)
        _parented(e, obs)
    def k_opendoor(p, s, o, L):
        _, x, y, w, h = p[:5]; wt = p[5] if len(p) > 5 else 120; c = L(x, y, 0)
        box('doorglow', M.add(c, (0, 0.01, h / 2)), (w, 0.02, h), mat('doorglow', (255, 160, 80), emit=1.3))
        lf = box('doorleaf', (0, 0, 0), (w, 0.05, h), mat('doorwood', (90, 60, 40), 0.7, tex='worn_planks', tile=0.7))
        e = G.empty('doorhinge', M.add(c, (w / 2, 0.04, 0)), -75); lf['parent'] = e; lf['loc'] = V(-w / 2, 0, h / 2)
        light('POINT', M.add(c, (0, 0.5, h * 0.7)), (255, 180, 100), wt, 0.3)
    def k_lantern(p, s, o, L):
        _, x, y, z = p[:4]; k = p[4] if len(p) > 4 else 0.6; wt = p[5] if len(p) > 5 else 15
        asset('wooden_lantern_01', L(x, y, z), 0, k); sph('lflame', L(x, y, z + 0.2 * k), 0.03 * k / 0.6, mat('flame2', (255, 190, 100), emit=10.0)); light('POINT', L(x, y, z + 0.22 * k), (255, 170, 90), wt, 0.1)
    def k_house(p, s, o, L):
        _, x, y, w, h, dd = p[:6]; lit = p[6] if len(p) > 6 else 0.4; rnd = random.Random(p[7] if len(p) > 7 else 1); tx = p[8] if len(p) > 8 else 'red_brick_03'
        c = L(x, y, 0); A = lambda a, b, cc: M.add(c, (a, b, cc))
        brick = mat('house_' + tx, (150, 90, 70), 0.85, tex=tx, tile=1.0, tint=(200, 160, 140)); roof = mat('rooftile', (90, 90, 100), 0.7, tex='grey_roof_tiles', tile=0.8)
        box('house', A(0, 0, h / 2), (w, dd, h), brick)
        for sgn in (-1, 1):
            r = box('house_roof', A(0, sgn * dd / 4, h + 0.35), (w + 0.2, dd / 2 + 0.3, 0.1), roof); r['rot'] = (math.radians(-35 * sgn), 0, 0)
        box('chimney', A(w * 0.3, 0, h + 0.9), (0.4, 0.5, 1.0), brick)
        warm = mat('hwin_on', (255, 190, 110), emit=1.1); dark = mat('hwin_off', (40, 46, 60), 0.2); frm = mat('winframe', (238, 232, 220), 0.5)
        nx = max(1, int(w / 1.3))
        for fl in range(int((h - 0.6) / 2.0)):
            for i in range(nx):
                wx = -w / 2 + (i + 0.5) * w / nx; wz = 1.2 + fl * 2.0
                box('hframe', A(wx, dd / 2 + 0.01, wz), (0.8, 0.03, 1.1), frm)
                box('hwin', A(wx, dd / 2 + 0.03, wz), (0.68, 0.03, 0.98), warm if rnd.random() < lit else dark)
    EXTRA = {'monitor': k_monitor, 'tv': k_tv, 'screen': k_screen, 'shed': k_shed, 'plate': k_plate, 'counter': k_counter, 'bulbs': k_bulbs, 'hen': k_hen, 'flatcard': k_flatcard, 'house': k_house,
             'pic': k_pic, 'viewwin': k_viewwin, 'tlamp': k_tlamp, 'rug': k_rug, 'books': k_books, 'mug': k_mug, 'papers': k_papers, 'aboard': k_aboard, 'opendoor': k_opendoor, 'lantern': k_lantern}

    def skyplate(n, o, grad):
        m = G.misc_mat(repr(('sky', n)), {'kind': 'sky', 'grad': [list(g) for g in grad]})
        q = G.squad('sky_' + n, 70, 34, m); q['loc'] = M.add(o, (0, -16, 12)); q['shadow'] = False
        for sx in (-1, 1):
            q = G.squad('skyside_' + n, 40, 34, m); q['loc'] = M.add(o, (sx * 18, 0, 12)); q['rot'] = (0, 0, math.radians(-90 * sx)); q['shadow'] = False
    def dirv(az, el):
        a, e = math.radians(az), math.radians(el); return (math.sin(a) * math.cos(e), math.cos(a) * math.cos(e), math.sin(e))

    def prop(p, s, o):
        kind = p[0]; L = lambda a, b, c: M.add(o, (a, b, c))
        if kind == 'asset':
            _, aid, x, y, z = p[:5]; asset(aid, L(x, y, z), p[5] if len(p) > 5 else 0, p[6] if len(p) > 6 else 1.0); return
        if kind == 'card':
            card(p[1], L(*p[2:5]), p[5], p[6] if len(p) > 6 else 'cam'); return
        x, y, z = p[1:4]
        wood = mat('wood', (120, 80, 50), tex='dark_wooden_planks', tile=0.6)
        if kind in EXTRA: EXTRA[kind](p, s, o, L); return
        if kind in ('basin', 'bowl_stand'): hero_basin(lambda a, b, c: L(x + a, y + b, z + c))
        elif kind in ('table', 'bench'):
            h = 0.78 if kind == 'table' else 0.45; box(kind, L(x, y, h), (1.6, 0.8 if kind == 'table' else 0.4, 0.06), wood, 0.01)
            for dx in (-0.7, 0.7):
                for dy in ((-0.3, 0.3) if kind == 'table' else (-0.12, 0.12)): box('leg', L(x + dx, y + dy, h / 2), (0.06, 0.06, h), wood)
        elif kind == 'shelf':
            for i in range(5): box('board', L(x, y, 0.1 + i * 0.5), (1.4, 0.35, 0.04), wood)
            for dx in (-0.7, 0.7): box('side', L(x + dx, y, 1.1), (0.04, 0.35, 2.2), wood)
        elif kind == 'bars':
            for i in range(9): cyl('bar', L(x - 1.2 + i * 0.3, y, z), 0.025, 2.8, mat('iron', IRON, 0.35, metal=0.9), 10)
        elif kind == 'sign': sign(L, x, y, z, p[4])
        elif kind == 'door':
            box('doorframe', L(x, y, 1.25), (1.5, 0.2, 2.6), wood); box('door', L(x, y + 0.07, 1.15), (1.15, 0.12, 2.3), mat('doorwood', (150, 100, 60), tex='dark_paneled_wood', tile=0.8))
            sph('knob', L(x + 0.42, y + 0.2, 1.1), 0.05, mat('brass', BRASS, 0.3, metal=1))
            box('doorglass', L(x, y + 0.14, 1.85), (0.7, 0.02, 0.5), mat('doorglass', (255, 220, 160), emit=1.5))
        elif kind == 'lamp':
            sph('glow', L(x, y, z), 0.09, mat('flame', s['light'], emit=12.0)); light('POINT', L(x, y, z), s['light'], 60, 0.3)
            lathe('shade', L(x, y, z - 0.02), [(0.06, 0.0), (0.1, 0.08), (0.08, 0.2), (0.03, 0.24)], mat('lampglass', (255, 235, 200), 0.1, emit=1.0), 0.004)
            cyl('chain', L(x, y, z + 0.8), 0.012, 1.4, mat('brass', BRASS, 0.3, metal=1))
        elif kind == 'window':
            box('win', L(x, y, z), (1.4, 0.06, 1.9), mat('sky', (200, 215, 245), emit=1.2))
            box('mull', L(x, y + 0.05, z), (0.07, 0.06, 1.9), wood); box('mull', L(x, y + 0.05, z + 0.3), (1.4, 0.06, 0.07), wood)
            box('sill', L(x, y + 0.12, z - 1.0), (1.7, 0.25, 0.08), wood)
            light('SPOT', L(x + 0.8, y - 2.5, z + 1.6), (255, 240, 215), 2500, 0.2, aim=L(x - 0.5, y + 3.0, 0.0), spot=35)
            for sx in (-1, 1): curtain(L(x + sx * 0.95, y + 0.15, 0), z + 1.15, s)
        elif kind == 'curtain': curtain(L(x, y, z), p[4] if len(p) > 4 else 2.6, s)
        elif kind == 'tiers':
            for i in range(4):
                box('tier', L(x, y - i * 0.7, 0.25 + i * 0.5), (6.5, 0.7, 0.5 + i * 1.0), wood, 0.02)
                box('rail', L(x, y - i * 0.7 + 0.33, 0.7 + i * 0.5), (6.5, 0.05, 0.3), mat('panel', (120, 80, 50), tex='dark_paneled_wood', tile=0.8))
        else:
            print('kind not ported to three.js yet:', kind)
    G.prop = prop

    def build_set(n):
        s = story['sets'][n]; o = off(n); T = lambda k, d: s.get(k, d); A = lambda a, b, c: M.add(o, (a, b, c))
        wallm = mat('wall_' + n, T('wall', (200, 190, 170)), 0.85, tex=T('wall_tex', None), tile=1.2, tint=T('wall_tint', None))
        lowm = mat('wain_' + n, T('trim', (110, 80, 60)), 0.6, tex=T('wainscot_tex', None), tile=1.0, tint=T('wainscot_tint', None))
        box('floor', A(0, 0, -0.05), (T('floor_w', 9), 10, 0.1), mat('floor_' + n, T('floor', (100, 70, 50)), 0.6, tex=T('floor_tex', None), tile=T('floor_tile', 1.5), tint=T('floor_tint', None)))
        wh = T('wall_h', 5.2)
        if not T('noback', False): box('wall', A(0, -3.5, wh / 2), (9, 0.2, wh), wallm)
        if not T('nosides', False):
            for sx in (-1, 1): box('wall', A(sx * 3.6, 0, wh / 2), (0.2, 10, wh), wallm)
        if T('sky_grad', None): skyplate(n, o, T('sky_grad', None))
        bdn = str(T('backdrop', f'bd_{n}')).replace('<set>', n)
        plate = (run / 'gen' / (bdn + '.png')).exists()
        if not plate and not T('nowain', False): box('wain', A(0, -3.37, 0.6), (9, 0.06, 1.2), lowm)
        if not T('nowain', False) and not T('nosides', False):
            for sx in (-1, 1): box('wain', A(sx * 3.47, 0, 0.6), (0.06, 10, 1.2), lowm)
        if not plate and not T('nowain', False): box('wainrail', A(0, -3.33, 1.22), (9, 0.1, 0.06), mat('wood', (120, 80, 50), tex='dark_wooden_planks', tile=0.6))
        bd = run / 'gen' / bdn; bd = bd if bd.suffix else bd.with_suffix('.png')
        if bd.exists():
            iw, ih = img_size(bd); pw = T('plate_w', 7.4); ph = pw * ih / iw
            pl = G.quad('plate_' + n, pw, ph, G.card_mat(bd, T('plate_emit', 0.55))); pl['loc'] = A(0, -3.36, T('plate_z', -0.35))
        elif not T('outdoor', False):
            for i in range(-3, 4): box('beam', A(i * 1.3, 0, 4.35), (0.2, 10, 0.25), mat('wood', (120, 80, 50), tex='dark_wooden_planks', tile=0.6))
            box('ceil', A(0, 0, 4.5), (9, 10, 0.1), mat('ceil_' + n, [v * 0.7 for v in T('wall', (200, 190, 170))], tex=T('wall_tex', None), tile=1.2))
        su = T('sun', None)
        if su:
            so = G.add('sun_' + n, 'light', {'type': 'SUN', 'rgb': G.lin(su[:3]), 'W': su[3], 'angle': T('sun_soft', 4), 'dir': list(dirv(su[4], su[5]))}, None, o)
            G.suns[n] = so
        for p in s['props']: prop(p, s, o)
        light('AREA', A(0, 2.0, 4.0), s['fill'], s.get('fill_w', 250), 5.0, aim=A(0, -2, 0))
    for n in set_names: build_set(n)
    G.dirv = dirv
