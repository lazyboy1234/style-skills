#!/usr/bin/env python3
"""Turn the lune dumps (scripts/pack-inspect/lune_vfx_dump.luau) into one
recipe table per rbxm (Markdown) plus pack-stats.json, and cross-check them against the Python reader's manifests
(scripts/pack-inspect/rbxm_vfx_manifest.py).

The cross-check compares, per file: class counts; every emitter's texture, Lifetime, Speed, Rate, LightEmission,
Size, Transparency and Color; every beam's texture, widths, CurveSize0, Segments, LightEmission, Transparency and
Color; every Attachment CFrame (position and rotation, matched by path); enum names on emitters, beams, trails,
parts and meshes; and each Beam/Trail Attachment0/Attachment1 path plus that attachment's own CFrame (sibling
Attachments often share a name, so the path alone can point at two instances).

Usage:
  /usr/bin/python3 -I scripts/pack-inspect/recipe_tables.py LUNE_DIR PYTHON_DIR OUT_DIR [SECURITY_NOTE]
LUNE_DIR holds <file>.rbxm.lune.json, PYTHON_DIR holds <file>.rbxm.manifest.json. SECURITY_NOTE fills the Scripts
table (default: "not read yet: run the security grep in
references/packs.md").
Exit 0 when every cross-check is equal, 1 when one differs or a file has no partner, 2 on usage.
Written for an offline pack test (2026-11-30) and extended.
"""
import sys, os, json, statistics, collections, re, math, glob

if len(sys.argv) > 1 and sys.argv[1] in ('-h', '--help'):
    print(__doc__); sys.exit(0)
if len(sys.argv) < 4:
    print(__doc__, file=sys.stderr); sys.exit(2)
W2, W1, OUT = sys.argv[1:4]
SEC = sys.argv[4] if len(sys.argv) > 4 else ('not read yet: run the security grep '
                                             '(references/packs.md)')
os.makedirs(OUT, exist_ok=True)
FILES = sorted(os.path.basename(p)[:-len('.rbxm.lune.json')] for p in glob.glob(os.path.join(W2, '*.rbxm.lune.json')))
if not FILES:
    print('ERROR: no *.rbxm.lune.json in %s' % W2, file=sys.stderr); sys.exit(1)


def ns(seq):
    """NumberSequence -> 't:v' list, envelope shown as +-e when non zero."""
    if not isinstance(seq, list): return str(seq)
    return ' '.join(f"{k[0]:g}:{k[1]:g}" + (f"±{k[2]:g}" if len(k) > 2 and k[2] else '') for k in seq)


def cs(seq):
    if not isinstance(seq, list): return str(seq)
    cols = [k[1] for k in seq]
    if len(set(cols)) == 1: return cols[0]
    return ' '.join(f"{k[0]:g}:{k[1]}" for k in seq)


def nr(r):
    if isinstance(r, list) and len(r) == 2:
        return f"{r[0]:g}" if r[0] == r[1] else f"{r[0]:g}-{r[1]:g}"
    return str(r)


def tex(t):
    if not t: return '-'
    m = re.search(r'(\d{5,})', str(t))
    return m.group(1) if m else str(t)


def short(path, n=4):
    s = path.split('/')
    return '/'.join(s[-n:])


def cell(s):
    """Keep a Markdown table cell on one line and plain text: binary attribute strings (plugin curve blobs)
    carry NUL and other control bytes, which are written as \\xNN; a pipe would split the cell."""
    s = re.sub(r'[\x00-\x1f\x7f]', lambda m: '\\x%02x' % ord(m.group()), str(s))
    return s.replace('|', '\\|')


def attrs(r, keys=None):
    a = r.get('Attributes') or {}
    if keys: a = {k: v for k, v in a.items() if k in keys}
    return cell(', '.join(f"{k}={v}" for k, v in sorted(a.items()))) or '-'


def enumv(v):
    return str(v).split('.')[-1] if v else '-'


def rot(ori):
    """Roblox Orientation (degrees, applied Y then X then Z) -> row-major 3x3 matrix."""
    x, y, z = (math.radians(a) for a in ori)
    cx, sx, cy, sy, cz, sz = math.cos(x), math.sin(x), math.cos(y), math.sin(y), math.cos(z), math.sin(z)
    ry = [[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]]
    rx = [[1, 0, 0], [0, cx, -sx], [0, sx, cx]]
    rz = [[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]]
    mul = lambda a, b: [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]
    return mul(mul(ry, rx), rz)


def same_cframe(a, b, pos_tol=2e-3, rot_tol=2e-3):
    if not isinstance(a, dict) or not isinstance(b, dict): return a == b
    if any(abs(p - q) > pos_tol for p, q in zip(a['pos'], b['pos'])): return False
    ra, rb = rot(a['ori']), rot(b['ori'])
    return all(abs(ra[i][j] - rb[i][j]) <= rot_tol for i in range(3) for j in range(3))


def cframes_equal(lune_at, py_at):
    """Match Attachment CFrames path by path (paths repeat, so match greedily within a path)."""
    lg, pg = collections.defaultdict(list), collections.defaultdict(list)
    for r in lune_at:
        p = r.get('Position')
        lg[r['path']].append(p if isinstance(p, dict) else None)
    for r in py_at: pg[r['path']].append(r.get('CFrame'))
    if set(lg) != set(pg): return False
    for path, ls in lg.items():
        ps = list(pg[path])
        if len(ls) != len(ps): return False
        for c in ls:
            hit = next((i for i, d in enumerate(ps) if same_cframe(c, d)), None)
            if hit is None: return False
            ps.pop(hit)
    return True


ENUM_PROPS = {'ParticleEmitter': ('FlipbookLayout', 'FlipbookMode', 'Orientation', 'EmissionDirection', 'Shape'),
              'Beam': ('TextureMode',), 'Trail': ('TextureMode',), 'MeshPart': ('Material',),
              'Part': ('Material', 'Shape'), 'SpecialMesh': ('MeshType',), 'Highlight': ('DepthMode',), 'Decal': ('Face',)}
PY_NAME = {('Part', 'Shape'): 'shape'}  # the binary format stores Part.Shape as "shape"


def enum_rows(rows, side):
    out = collections.Counter()
    for r in rows:
        for p in ENUM_PROPS.get(r['class'], ()):
            key = PY_NAME.get((r['class'], p), p) if side == 1 else p
            out[(r['class'], r['path'], p, str(r.get(key)))] += 1
    return out


def ref_rows(rows):
    return collections.Counter((r['class'], r['path'], r.get('Attachment0'), r.get('Attachment1'))
                               for r in rows if r['class'] in ('Beam', 'Trail'))


def refs_equal(lune_rows, py_rows):
    """Attachment0/Attachment1 paths must match, and so must the targets' own CFrames (<prop>_cframe),
    because two sibling Attachments can share one path."""
    if ref_rows(lune_rows) != ref_rows(py_rows): return False
    lg, pg = collections.defaultdict(list), collections.defaultdict(list)
    for side, rows in ((lg, lune_rows), (pg, py_rows)):
        for r in rows:
            if r['class'] in ('Beam', 'Trail'):
                side[(r['class'], r['path'], r.get('Attachment0'), r.get('Attachment1'))].append(
                    (r.get('Attachment0_cframe'), r.get('Attachment1_cframe')))
    for key, ls in lg.items():
        ps = list(pg[key])
        for c0, c1 in ls:
            hit = next((i for i, (d0, d1) in enumerate(ps) if same_cframe(c0, d0) and same_cframe(c1, d1)), None)
            if hit is None: return False
            ps.pop(hit)
    return True


def apos(r, p):
    c = r.get(p + '_cframe')
    return '(%s)' % ', '.join('%g' % x for x in c['pos']) if isinstance(c, dict) else '-'


stats = {}; bad = []
for f in FILES:
    d = json.load(open(os.path.join(W2, f + '.rbxm.lune.json'), encoding='utf8'))
    mp = os.path.join(W1, f + '.rbxm.manifest.json')
    if not os.path.exists(mp):
        print('WARNING: %s has no Python manifest at %s; nothing cross-checked' % (f, mp), file=sys.stderr)
        bad.append(f + ': no Python manifest'); continue
    m1 = json.load(open(mp, encoding='utf8'))
    rows = d['instances']
    by = collections.defaultdict(list)
    for r in rows: by[r['class']].append(r)
    pe, bm, tr, at = by['ParticleEmitter'], by['Beam'], by['Trail'], by['Attachment']
    meshes = by['MeshPart'] + by['SpecialMesh']
    scripts = by['Script'] + by['LocalScript'] + by['ModuleScript']

    # cross check with the Python reader
    def N(v):
        if isinstance(v, bool) or v is None or isinstance(v, str): return v
        if isinstance(v, (int, float)): return round(float(v), 3)
        if isinstance(v, list): return [N(x) for x in v]
        return v
    w1 = collections.defaultdict(list)
    for r in m1['instances']: w1[r['class']].append(r)
    def key_pe(r, w):
        t = r.get('TextureContent') or r.get('Texture') if w == 1 else r.get('Texture')
        return (tex(t), json.dumps(N(r.get('Lifetime'))), json.dumps(N(r.get('Speed'))), N(r.get('Rate')), N(r.get('LightEmission')),
                json.dumps(N([k[:2] for k in r.get('Size', [])])), json.dumps(N([k[:2] for k in r.get('Transparency', [])])),
                json.dumps([k[1] for k in r.get('Color', [])]))
    def key_bm(r, w):
        t = r.get('TextureContent') or r.get('Texture') if w == 1 else r.get('Texture')
        return (tex(t), N(r.get('Width0')), N(r.get('Width1')), N(r.get('CurveSize0')), N(r.get('Segments')), N(r.get('LightEmission')),
                json.dumps(N([k[:2] for k in r.get('Transparency', [])])), json.dumps([k[1] for k in r.get('Color', [])]))
    py_rows = m1['instances']
    xc = {
        'emitters_equal': collections.Counter(key_pe(r, 2) for r in pe) == collections.Counter(key_pe(r, 1) for r in w1['ParticleEmitter']),
        'beams_equal': collections.Counter(key_bm(r, 2) for r in bm) == collections.Counter(key_bm(r, 1) for r in w1['Beam']),
        'class_counts_equal': d['class_counts'] == m1['class_counts'],
        'attachments_equal': cframes_equal(at, w1['Attachment']),
        'enums_equal': enum_rows(rows, 2) == enum_rows([r for r in py_rows if r['class'] in ENUM_PROPS], 1),
        'refs_equal': refs_equal(rows, py_rows),
        'python_manifest_complete': bool(m1.get('complete', False)),
    }
    for k, v in xc.items():
        if not v:
            bad.append(f'{f}: {k} is False')
            print(f'WARNING: {f}: {k} is False', file=sys.stderr)

    ec = [r['Attributes']['EmitCount'] for r in pe if isinstance((r.get('Attributes') or {}).get('EmitCount'), (int, float))]
    lt = [statistics.mean(r['Lifetime']) for r in pe if isinstance(r.get('Lifetime'), list)]
    st = {
        'instances': sum(d['class_counts'].values()), 'emitters': len(pe), 'beams': len(bm), 'trails': len(tr),
        'attachments': len(at), 'meshes': len(meshes), 'scripts': len(scripts),
        'emitters_enabled': sum(1 for r in pe if r.get('Enabled')),
        'emitters_with_EmitCount': len(ec),
        'EmitCount_median': statistics.median(ec) if ec else None, 'EmitCount_max': max(ec) if ec else None,
        'Lifetime_mid_median_s': round(statistics.median(lt), 3) if lt else None,
        'flipbook_share': round(sum(1 for r in pe if 'None' not in str(r.get('FlipbookLayout'))) / len(pe), 2) if pe else None,
        'LightEmission_1_share': round(sum(1 for r in pe if r.get('LightEmission') == 1) / len(pe), 2) if pe else None,
        'unique_textures': len({tex(r.get('Texture')) for r in pe + bm + tr}),
        'beam_CurveSize0': sorted({r.get('CurveSize0') for r in bm}) if bm else [],
        'beam_Segments': sorted({r.get('Segments') for r in bm}) if bm else [],
        'lune_reader': d.get('reader', 'lune (version not recorded)'),
        'python_reader': m1.get('reader', 'rbxm_vfx_manifest.py (version not recorded)'),
        'cross_check_vs_python_reader': xc,
    }
    stats[f] = st

    L = [f"# {f}.rbxm recipe table", '',
         f"Source: {st['lune_reader']} `roblox.deserializeModel` (scripts/pack-inspect/lune_vfx_dump.luau), cross-checked against the Python reader "
         f"({st['python_reader']}): class counts equal {xc['class_counts_equal']}, emitter look props equal {xc['emitters_equal']}, "
         f"beam look props equal {xc['beams_equal']}, attachment CFrames equal {xc['attachments_equal']}, enum names equal {xc['enums_equal']}, "
         f"beam and trail attachment refs equal {xc['refs_equal']}.", '',
         f"Totals: {st['instances']} instances, {len(pe)} ParticleEmitter ({st['emitters_enabled']} Enabled at rest), {len(bm)} Beam, {len(tr)} Trail, "
         f"{len(at)} Attachment, {len(meshes)} mesh, {len(scripts)} script. EmitCount median {st['EmitCount_median']}, max {st['EmitCount_max']}; "
         f"Lifetime midpoint median {st['Lifetime_mid_median_s']} s; flipbook share {st['flipbook_share']}; LightEmission=1 share {st['LightEmission_1_share']}.", '',
         'Sequences are written time:value (NumberSequence, ±envelope) and time:#hex (ColorSequence). Texture is the rbxassetid number.', '']

    L += ['## ParticleEmitter', '',
          '| Path | On | Texture | Rate | Lifetime s | Speed | Size | Transparency | Color | LE | Flipbook | ZOff | Attributes (timing) |',
          '|---|---|---|---|---|---|---|---|---|---|---|---|---|']
    for r in sorted(pe, key=lambda r: r['path']):
        fb = enumv(r.get('FlipbookLayout'))
        if fb != 'None': fb += f" {enumv(r.get('FlipbookMode'))} {r.get('FlipbookFramerate') and nr(r['FlipbookFramerate'])}fps"
        L.append(f"| {short(r['path'])} | {'Y' if r.get('Enabled') else 'n'} | {tex(r.get('Texture'))} | {r.get('Rate'):g} | {nr(r.get('Lifetime'))} | "
                 f"{nr(r.get('Speed'))} | {ns(r.get('Size'))} | {ns(r.get('Transparency'))} | {cs(r.get('Color'))} | {r.get('LightEmission'):g} | {fb} | "
                 f"{r.get('ZOffset'):g} | {attrs(r)} |")
    if bm:
        L += ['', '## Beam', '',
              '| Path | On | Texture | Mode / Len / Speed | Width0 / Width1 | Curve0 / Curve1 | Seg | FaceCam | Transparency | Color | LE | Bright | ZOff | Attachment0 / 1 local pos | Attributes |',
              '|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|']
        for r in sorted(bm, key=lambda r: r['path']):
            L.append(f"| {short(r['path'])} | {'Y' if r.get('Enabled') else 'n'} | {tex(r.get('Texture'))} | {enumv(r.get('TextureMode'))} / {r.get('TextureLength'):g} / {r.get('TextureSpeed'):g} | "
                     f"{r.get('Width0'):g} / {r.get('Width1'):g} | {r.get('CurveSize0'):g} / {r.get('CurveSize1'):g} | {r.get('Segments')} | {'Y' if r.get('FaceCamera') else 'n'} | "
                     f"{ns(r.get('Transparency'))} | {cs(r.get('Color'))} | {r.get('LightEmission'):g} | {r.get('Brightness'):g} | {r.get('ZOffset'):g} | "
                     f"{apos(r, 'Attachment0')} / {apos(r, 'Attachment1')} | {attrs(r)} |")
    if tr:
        L += ['', '## Trail', '', '| Path | On | Texture | Lifetime | WidthScale | Transparency | Color | LE | Bright | FaceCam |', '|---|---|---|---|---|---|---|---|---|---|']
        for r in sorted(tr, key=lambda r: r['path']):
            L.append(f"| {short(r['path'])} | {'Y' if r.get('Enabled') else 'n'} | {tex(r.get('Texture'))} | {r.get('Lifetime'):g} | {ns(r.get('WidthScale'))} | "
                     f"{ns(r.get('Transparency'))} | {cs(r.get('Color'))} | {r.get('LightEmission'):g} | {r.get('Brightness'):g} | {'Y' if r.get('FaceCamera') else 'n'} |")
    if meshes:
        L += ['', '## Mesh (MeshPart, SpecialMesh)', '', '| Path | Class | MeshId | TextureID | Size / Scale | Color | Material | Transp | Anchored | CastShadow | Attributes (timing) |', '|---|---|---|---|---|---|---|---|---|---|---|']
        for r in sorted(meshes, key=lambda r: r['path']):
            sz = r.get('Size') or r.get('Scale')
            L.append(f"| {short(r['path'])} | {r['class']} | {tex(r.get('MeshId'))} | {tex(r.get('TextureID') or r.get('TextureId'))} | {sz} | {r.get('Color', '-')} | "
                     f"{enumv(r.get('Material'))} | {r.get('Transparency', '-')} | {r.get('Anchored', '-')} | {r.get('CastShadow', '-')} | {attrs(r)} |")
    L += ['', f'## Attachment ({len(at)})', '']
    if len(at) <= 60:
        L += ['| Path | Position | Orientation |', '|---|---|---|']
        for r in sorted(at, key=lambda r: r['path']):
            p = r.get('Position'); p = p.get('pos') if isinstance(p, dict) else p
            o = r.get('Orientation'); o = o.get('ori') if isinstance(o, dict) else o
            L.append(f"| {short(r['path'])} | {p} | {o} |")
    else:
        par = collections.Counter('/'.join(r['path'].split('/')[:-1]) for r in at)
        L += [f'{len(at)} attachments; grouped by parent (top 25):', '', '| Parent | Count |', '|---|---|']
        for k, v in par.most_common(25): L.append(f"| {short(k, 4)} | {v} |")
        L += ['', 'Full positions are in the lune JSON.']
    L += ['', '## Scripts', '', '| Path | Class | Source bytes | Security read |', '|---|---|---|---|']
    for r in scripts:
        L.append(f"| {r['path']} | {r['class']} | {r.get('SourceBytes')} | {SEC} |")
    if not scripts: L.append('| none | | | |')
    with open(os.path.join(OUT, f + '.recipe.md'), 'w', encoding='utf8') as fh: fh.write('\n'.join(L) + '\n')
    print(f, json.dumps({k: v for k, v in st.items() if k != 'cross_check_vs_python_reader'}), xc)

for p in glob.glob(os.path.join(W1, '*.rbxm.manifest.json')):
    b = os.path.basename(p)[:-len('.rbxm.manifest.json')]
    if b not in FILES:
        print('WARNING: %s has a Python manifest but no lune dump; nothing cross-checked' % b, file=sys.stderr)
        bad.append(b + ': no lune dump')
with open(os.path.join(OUT, 'pack-stats.json'), 'w', encoding='utf8') as fh: json.dump(stats, fh, indent=1)
if bad:
    print('CROSS-CHECK FAILED: ' + '; '.join(bad), file=sys.stderr); sys.exit(1)
print('cross-check: all %d files equal on every check' % len(FILES))
