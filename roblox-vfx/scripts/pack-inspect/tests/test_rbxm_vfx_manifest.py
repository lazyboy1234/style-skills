#!/usr/bin/env python3
"""Offline tests for roblox-vfx pack inspector: the Python reader
(scripts/pack-inspect/rbxm_vfx_manifest.py), the cross-check against the lune
reader (scripts/pack-inspect/recipe_tables.py) and the security grep in references/packs.md.
Paths are found from this file's own folder, so the copy you run tests the scripts beside it.

Inputs are scripts/pack-inspect/tests/fixtures/ only, built by
scripts/pack-inspect/tests/make_fixture.luau (our own lune script, made-up asset
ids). No pack file, no Studio, no network. Run it on both Pythons (3.14 also covers the zstd path):
  sandbox-exec -p '(version 1)(allow default)(deny network*)' /usr/bin/python3 -I -B \\
    scripts/pack-inspect/tests/test_rbxm_vfx_manifest.py -v
  sandbox-exec -p '(version 1)(allow default)(deny network*)' python3.14 -I -B \\
    scripts/pack-inspect/tests/test_rbxm_vfx_manifest.py -v
Outputs go under $RBXM_TEST_OUT/py<major>.<minor>/ when that is set (kept), else to a temporary folder
that is removed at the end. Nothing is written inside the skill folder.
"""
import importlib.util
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)  # scripts/pack-inspect
READER = os.path.join(ROOT, 'rbxm_vfx_manifest.py')
TABLES = os.path.join(ROOT, 'recipe_tables.py')
SKILL = os.path.join(ROOT, '..', '..', 'references', 'packs.md')  # holds the one security grep
FIX = os.path.join(HERE, 'fixtures')
LZ4 = os.path.join(FIX, 'fixture.rbxm')
ZSTD = os.path.join(FIX, 'fixture_zstd.rbxm')
LUNE = os.path.join(FIX, 'fixture.rbxm.lune.json')
GREP = '/usr/bin/grep'
ZSTD_MAGIC = b'\x28\xb5\x2f\xfd'

_spec = importlib.util.spec_from_file_location('rbxm_vfx_manifest', READER)
R = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(R)

# The fixture's script sources, as set in scripts/pack-inspect/tests/make_fixture.luau.
CLIENT_SRC = '-- clean client script\nlocal t = 0.3\n'
TIMELINE_SRC = '\n'.join([
    '-- fixture timeline: text for the reader tests, never run',
    'local fx = script.Parent',
    'task.wait(0.25)',
    'local h = game:GetService("HttpService") -- flag',
    'local m = require(1234567) -- flag',
    'loadstring("return 1") -- flag',
    'local s = string.char(104, 105) -- flag',
    'local e = "\\104\\105" -- flag',
    'game.ReplicatedStorage.Remote:FireServer() -- flag',
    'local url = "https://example.invalid/webhook" -- flag',
    'getfenv(1) -- flag',
    'shared.x = 1 -- flag',
]) + '\n'

OUT = None
KEEP_OUT = bool(os.environ.get('RBXM_TEST_OUT'))


def setUpModule():
    global OUT
    if KEEP_OUT:
        OUT = os.path.join(os.environ['RBXM_TEST_OUT'], 'py%d.%d' % sys.version_info[:2])
        os.makedirs(OUT, exist_ok=True)
    else:
        OUT = tempfile.mkdtemp(prefix='rbxm-vfx-test-')


def tearDownModule():
    if not KEEP_OUT and OUT and os.path.basename(OUT).startswith('rbxm-vfx-test-'):
        shutil.rmtree(OUT)  # only the temporary folder this run made


def py(*args):
    """Run a script with this same Python, isolated (-I) and without bytecode files (-B)."""
    return subprocess.run([sys.executable, '-I', '-B'] + [str(a) for a in args], capture_output=True, text=True)


def outdir(*parts):
    d = os.path.join(OUT, *parts)
    os.makedirs(d, exist_ok=True)
    return d


def load(path):
    with open(path, encoding='utf8') as fh:
        return json.load(fh)


def write(path, data):
    with open(path, 'wb') as fh:
        fh.write(data)
    return path


def manifest(d, base):
    return load(os.path.join(d, base + '.manifest.json'))


def row(m, path, cls):
    hits = [r for r in m['instances'] if r['path'] == path and r['class'] == cls]
    if len(hits) != 1:
        raise AssertionError('%d rows for %s %s' % (len(hits), cls, path))
    return hits[0]


def close(a, b, tol=1e-3):
    return len(a) == len(b) and all(abs(x - y) <= tol for x, y in zip(a, b))


def rot(ori):
    """Orientation in degrees (applied Y, then X, then Z) -> row-major 3x3, as in recipe_tables.py."""
    x, y, z = (math.radians(a) for a in ori)
    cx, sx, cy, sy, cz, sz = math.cos(x), math.sin(x), math.cos(y), math.sin(y), math.cos(z), math.sin(z)
    ry = [[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]]
    rx = [[1, 0, 0], [0, cx, -sx], [0, sx, cx]]
    rz = [[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]]
    mul = lambda a, b: [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]
    return mul(mul(ry, rx), rz)


def same_matrix(a, b, tol=2e-3):
    return all(abs(a[i][j] - b[i][j]) <= tol for i in range(3) for j in range(3))


def split_chunks(data):
    """Header bytes plus [name, plain body, reserved] per chunk, unpacked with the reader's own code."""
    chs, p = [], 32
    while p + 16 <= len(data):
        name = data[p:p + 4]
        cl, ul, res = struct.unpack('<III', data[p + 4:p + 16])
        p += 16
        if cl == 0:
            body = data[p:p + ul]
            p += ul
        else:
            body, problem = R.decompress(data[p:p + cl], ul)
            p += cl
            if problem:
                raise AssertionError(problem)
        chs.append([name, body, res])
        if name.startswith(b'END'):
            break
    return data[:32], chs


def join_plain(head, chs):
    """Write every chunk uncompressed (compressed length 0), which the format allows."""
    out = bytearray(head)
    for name, body, res in chs:
        out += name + struct.pack('<III', 0, len(body), res) + body
    return bytes(out)


def class_ids(chs):
    out = {}
    for name, body, _ in chs:
        if name == b'INST':
            L = struct.unpack('<I', body[4:8])[0]
            out[body[8:8 + L].decode()] = (struct.unpack('<I', body[0:4])[0], struct.unpack('<I', body[9 + L:13 + L])[0])
    return out  # class name -> (class id, instance count)


def find_prop(chs, cls_name, prop):
    cid = class_ids(chs)[cls_name][0]
    for i, (name, body, _) in enumerate(chs):
        if name == b'PROP':
            L = struct.unpack('<I', body[4:8])[0]
            if struct.unpack('<I', body[0:4])[0] == cid and body[8:8 + L].decode() == prop:
                return i, 9 + L  # chunk index, offset of the first value (just after the type byte)
    raise KeyError((cls_name, prop))


def chunk_kinds(data):
    kinds, p = [], 32
    while p + 16 <= len(data):
        name = data[p:p + 4]
        cl, ul = struct.unpack('<II', data[p + 4:p + 12])
        body = data[p + 16:p + 16 + (cl or ul)]
        kinds.append('raw' if cl == 0 else 'zstd' if body[:4] == ZSTD_MAGIC else 'lz4')
        p += 16 + (cl or ul)
        if name.startswith(b'END'):
            break
    return kinds


def expected_rotation_ids():
    """r01..r24 in scripts/pack-inspect/tests/make_fixture.luau:
    RightVector DIRS[a], UpVector DIRS[b] -> stored id 6a + b + 1."""
    out, n = {}, 0
    for a in range(6):
        for b in range(6):
            if a % 3 != b % 3:
                n += 1
                out['r%02d' % n] = 6 * a + b + 1
    return out


class ReaderOnFixture(unittest.TestCase):
    """The LZ4 fixture holds one of everything the reader decodes."""

    @classmethod
    def setUpClass(cls):
        cls.out = outdir('lz4')
        cls.proc = py(READER, cls.out, LZ4)  # not "run": that name is TestCase.run
        cls.m = manifest(cls.out, 'fixture.rbxm')

    def test_exit_0_and_complete(self):
        self.assertEqual(self.proc.returncode, 0, self.proc.stderr)
        self.assertNotIn('WARNING', self.proc.stderr)
        m = self.m
        self.assertTrue(m['complete'])
        self.assertEqual((m['skipped_chunks'], m['decode_errors'], m['not_decoded'], m['enums_unnamed']), ([], [], {}, {}))
        self.assertEqual(m['reader'], R.READER)
        self.assertEqual(m['python'], '%d.%d.%d' % sys.version_info[:3])

    def test_class_counts(self):
        self.assertEqual(self.m['class_counts'], {
            'Attachment': 26, 'Beam': 2, 'Decal': 1, 'Highlight': 1, 'LocalScript': 1, 'MeshPart': 1, 'Model': 1,
            'ModuleScript': 1, 'Part': 3, 'ParticleEmitter': 1, 'Script': 1, 'Sound': 1, 'SpecialMesh': 1, 'Trail': 1})

    def test_asset_refs(self):
        self.assertEqual(self.m['asset_refs'], ['rbxasset://fonts/families/GothamSSm.json'] +
                         ['rbxassetid://%d' % i for i in range(1001, 1006)])

    def test_scripts_saved_as_text_only(self):
        self.assertEqual(self.m['scripts_saved'], 2)
        saved = sorted(f for f in os.listdir(self.out) if f.endswith('.luau.txt'))
        self.assertEqual(saved, ['fixture.rbxm.01.LocalScript.client.luau.txt', 'fixture.rbxm.02.Script.timeline.luau.txt'])
        with open(os.path.join(self.out, saved[0]), encoding='utf8') as fh:
            self.assertEqual(fh.read(), CLIENT_SRC)
        with open(os.path.join(self.out, saved[1]), encoding='utf8') as fh:
            self.assertEqual(fh.read(), TIMELINE_SRC)
        self.assertEqual(row(self.m, 'fx/timeline', 'Script')['RunContext'], 'Enum.RunContext.Server')
        self.assertNotIn('Source', row(self.m, 'fx/timeline', 'Script'))

    def test_part_cframe_and_enum_names(self):
        r = row(self.m, 'fx/arc', 'Part')
        self.assertEqual(r['CFrame']['pos'], [1.0, 2.0, 3.0])
        self.assertTrue(close(r['CFrame']['ori'], [10, 20, 30]), r['CFrame'])
        self.assertEqual((r['Material'], r['shape'], r['Transparency']), ('Enum.Material.Neon', 'Enum.PartType.Ball', 0.25))

    def test_same_name_attachments_keep_their_own_cframes(self):
        rs = [r for r in self.m['instances'] if r['path'] == 'fx/arc/Attachment']
        self.assertEqual(len(rs), 2)
        a0 = [r for r in rs if r['CFrame']['pos'] == [12.0, 0.0, 0.0]]
        a1 = [r for r in rs if r['CFrame']['pos'] == [-12.0, 0.5, 0.0]]
        self.assertEqual((len(a0), len(a1)), (1, 1))
        self.assertTrue(close(a0[0]['CFrame']['ori'], [0, -90, 0]), a0[0])
        self.assertTrue(close(a1[0]['CFrame']['ori'], [-35, 120, 15]), a1[0])
        self.assertEqual(self.m['ambiguous_ref_paths'], ['fx/arc/Attachment'])

    def test_beam_and_trail_refs_carry_target_cframes(self):
        for path, cls in (('fx/arc/Attachment/slash', 'Beam'), ('fx/arc/trail', 'Trail')):
            r = row(self.m, path, cls)
            self.assertEqual((r['Attachment0'], r['Attachment1']), ('fx/arc/Attachment', 'fx/arc/Attachment'))
            self.assertEqual(r['Attachment0_cframe']['pos'], [12.0, 0.0, 0.0])
            self.assertEqual(r['Attachment1_cframe']['pos'], [-12.0, 0.5, 0.0])
        loose = row(self.m, 'fx/arc/loose', 'Beam')
        self.assertIsNone(loose['Attachment1'])
        self.assertNotIn('Attachment1_cframe', loose)
        self.assertEqual(loose['TextureContent'], '')
        self.assertEqual(row(self.m, 'fx/arc/trail', 'Trail')['TextureMode'], 'Enum.TextureMode.Static')

    def test_beam_look(self):
        r = row(self.m, 'fx/arc/Attachment/slash', 'Beam')
        want = {'TextureContent': 'rbxassetid://1001', 'TextureMode': 'Enum.TextureMode.Wrap', 'CurveSize0': -14.87,
                'CurveSize1': -14.87, 'Segments': 40, 'Width0': 0.8, 'Width1': 25.0, 'FaceCamera': True,
                'LightEmission': 1.0, 'Brightness': 5.0, 'ZOffset': -0.1,
                'Transparency': [[0.0, 1.0, 0.0], [0.19, 0.0, 0.0], [0.78, 0.0, 0.0], [1.0, 1.0, 0.0]],
                'Color': [[0.0, '#7b70f8'], [1.0, '#fddf9e']], 'AttributesSerialize': {'Width0': 0.8, 'Width1': 25.0}}
        self.assertEqual({k: r.get(k) for k in want}, want)

    def test_emitter_and_its_enum_names(self):
        r = row(self.m, 'fx/arc/Attachment/burst', 'ParticleEmitter')
        want = {'Enabled': False, 'Rate': 0.0, 'TextureContent': 'rbxassetid://1002', 'Lifetime': [0.3, 0.35],
                'Speed': [4.0, 16.7], 'Size': [[0.0, 1.0, 0.5], [1.0, 14.0, 0.0]],
                'Transparency': [[0.0, 0.0, 0.0], [1.0, 1.0, 0.0]], 'Color': [[0.0, '#7b70f8'], [1.0, '#fddf9e']],
                'LightEmission': 1.0, 'ZOffset': 0.5,
                'FlipbookLayout': 'Enum.ParticleFlipbookLayout.Grid4x4', 'FlipbookMode': 'Enum.ParticleFlipbookMode.OneShot',
                'Orientation': 'Enum.ParticleOrientation.VelocityPerpendicular', 'EmissionDirection': 'Enum.NormalId.Front',
                'Shape': 'Enum.ParticleEmitterShape.Disc', 'ShapeInOut': 'Enum.ParticleEmitterShapeInOut.Inward',
                'ShapeStyle': 'Enum.ParticleEmitterShapeStyle.Surface'}
        self.assertEqual({k: r.get(k) for k in want}, want)

    def test_attribute_of_every_type(self):
        a = dict(row(self.m, 'fx/arc/Attachment/burst', 'ParticleEmitter')['AttributesSerialize'])
        self.assertNotIn('_error', a)
        cfb, cfr = a.pop('CFb'), a.pop('CFr')
        self.assertEqual(cfb['pos'], [1.0, 2.0, 3.0])
        self.assertTrue(close(cfb['ori'], [0, 0, 0]), cfb)
        self.assertEqual(cfr['pos'], [4.0, 5.0, 6.0])
        self.assertTrue(close(cfr['ori'], [10, 20, 30]), cfr)
        self.assertEqual(a, {
            'EmitCount': 3.0, 'Label': 'slash', 'On': True, 'U': {'scale': 0.25, 'offset': 7},
            'U2': {'x': {'scale': 0.5, 'offset': -3}, 'y': {'scale': 1.5, 'offset': 12}}, 'BC': 21,
            'Col': [1.0, 0.5, 0.0], 'V2': [1.0, 2.0], 'Size1': [35.0, 5.0, 35.0], 'En': 'Enum.Material.Neon',
            'NS': [[0.0, 0.0, 0.0], [1.0, 1.0, 0.0]], 'CS': [[0.0, '#ff0000'], [1.0, '#0000ff']], 'NR': [0.2, 0.4],
            'R': [1.0, 2.0, 3.0, 4.0],
            'F': {'family': 'rbxasset://fonts/families/GothamSSm.json', 'weight': 700, 'style': 'Italic'}})

    def test_meshpart_quirk_is_kept_as_stored(self):
        r = row(self.m, 'fx/shell', 'MeshPart')
        want = {'Transparency': 3.0, 'CastShadow': True, 'Anchored': False, 'Material': 'Enum.Material.Glass',
                'MeshContent': 'rbxassetid://1003', 'AttributesSerialize': {'Transparency': 3.0, 'EndTransparency': 1.0}}
        self.assertEqual({k: r.get(k) for k in want}, want)

    def test_other_enum_names(self):
        self.assertEqual(row(self.m, 'fx/ring/Decal', 'Decal')['Face'], 'Enum.NormalId.Top')
        self.assertEqual(row(self.m, 'fx/ring/Decal', 'Decal')['TextureContent'], 'rbxassetid://1004')
        self.assertEqual(row(self.m, 'fx/ring/SpecialMesh', 'SpecialMesh')['MeshType'], 'Enum.MeshType.Sphere')
        h = row(self.m, 'fx/glow', 'Highlight')
        self.assertEqual((h['DepthMode'], h['FillTransparency']), ('Enum.HighlightDepthMode.Occluded', 0.5))
        s = row(self.m, 'fx/whoosh', 'Sound')
        self.assertEqual((s['RollOffMode'], s['AudioContent']), ('Enum.RollOffMode.Linear', 'rbxassetid://1005'))


class BasicRotations(unittest.TestCase):
    """The 24 axis-aligned CFrame rotations stored as one byte."""

    def test_table_is_24_proper_distinct_rotations(self):
        valid = {}
        for i in range(0, 40):
            m = R.basic_rotation(i)
            a, b = divmod(i - 1, 6)
            if not 0 <= a < 6 or a % 3 == b % 3:
                self.assertIsNone(m, i)
                continue
            self.assertIsNotNone(m, i)
            M = [m[0:3], m[3:6], m[6:9]]
            for r in range(3):
                for c in range(3):
                    self.assertEqual(sum(M[r][k] * M[c][k] for k in range(3)), 1 if r == c else 0)
            det = (M[0][0] * (M[1][1] * M[2][2] - M[1][2] * M[2][1]) - M[0][1] * (M[1][0] * M[2][2] - M[1][2] * M[2][0])
                   + M[0][2] * (M[1][0] * M[2][1] - M[1][1] * M[2][0]))
            self.assertEqual(det, 1, i)
            self.assertTrue(same_matrix(rot(R.orientation(m)), M, 1e-6), (i, R.orientation(m)))
            valid[i] = tuple(m)
        self.assertEqual(len(valid), 24)
        self.assertEqual(len(set(valid.values())), 24)
        self.assertEqual(R.basic_rotation(2), [1, 0, 0, 0, 1, 0, 0, 0, 1])

    def test_fixture_stores_every_rotation_id(self):
        with open(LZ4, 'rb') as fh:
            _, chs = split_chunks(fh.read())
        n = class_ids(chs)['Attachment'][1]
        i, off = find_prop(chs, 'Attachment', 'CFrame')
        body, ids, p = chs[i][1], [], off
        for _ in range(n):
            ids.append(body[p])
            p += 37 if body[p] == 0 else 1
        j, noff = find_prop(chs, 'Attachment', 'Name')
        names = [x.decode() for x in R.decode_prop(0x01, chs[j][1], noff, n)]
        by_name = dict(zip(names, ids))
        want = expected_rotation_ids()
        self.assertEqual({k: by_name[k] for k in want}, want)
        self.assertEqual(sorted(want.values()), sorted(k for k in range(1, 37) if R.basic_rotation(k)))
        self.assertIn(0, ids)  # the tilted Attachment is stored as a full matrix

    def test_decoded_rotations_match_lune(self):
        d = outdir('rotations')
        r = py(READER, d, LZ4)
        self.assertEqual(r.returncode, 0, r.stderr)
        m, lune = manifest(d, 'fixture.rbxm'), load(LUNE)
        pr = {x['path']: x for x in m['instances'] if x['class'] == 'Attachment' and x['path'].startswith('fx/rots/')}
        lr = {x['path']: x for x in lune['instances'] if x['class'] == 'Attachment' and x['path'].startswith('fx/rots/')}
        self.assertEqual(len(lr), 24)
        self.assertEqual(set(pr), set(lr))
        want = expected_rotation_ids()
        for path in sorted(lr):
            ours, theirs = pr[path]['CFrame'], lr[path]['Position']
            self.assertTrue(close(ours['pos'], theirs['pos']), path)
            self.assertTrue(same_matrix(rot(ours['ori']), rot(theirs['ori'])), (path, ours, theirs))
            m9 = R.basic_rotation(want[path.split('/')[-1]])
            self.assertTrue(same_matrix(rot(ours['ori']), [m9[0:3], m9[3:6], m9[6:9]]), path)


class ZstdChunks(unittest.TestCase):

    def test_fixture_really_is_zstd(self):
        with open(ZSTD, 'rb') as fh:
            kinds = chunk_kinds(fh.read())
        self.assertGreater(kinds.count('zstd'), 0)
        self.assertEqual(kinds.count('lz4'), 0)

    @unittest.skipIf(sys.version_info >= (3, 14), 'this Python reads zstd; the 3.14 test covers it')
    def test_old_python_warns_and_exits_3(self):
        d = outdir('zstd-old-python')
        r = py(READER, d, ZSTD)
        self.assertEqual(r.returncode, 3, r.stderr)
        for word in ('WARNING', 'SKIPPED', 'INCOMPLETE', '3.14', 'lune_vfx_dump.luau'):
            self.assertIn(word, r.stderr)
        m = manifest(d, 'fixture_zstd.rbxm')
        self.assertFalse(m['complete'])
        with open(ZSTD, 'rb') as fh:
            n_zstd = chunk_kinds(fh.read()).count('zstd')
        skipped = [s for s in m['skipped_chunks'] if s['chunk'] != 'header']
        self.assertEqual(len(skipped), n_zstd)
        self.assertTrue(all('compression.zstd' in s['problem'] for s in skipped))

    @unittest.skipIf(sys.version_info < (3, 14), 'needs Python 3.14+ (compression.zstd): run this file with python3.14')
    def test_new_python_reads_zstd_like_lz4(self):
        d1, d2 = outdir('zstd-new-python', 'lz4'), outdir('zstd-new-python', 'zstd')
        r1, r2 = py(READER, d1, LZ4), py(READER, d2, ZSTD)
        self.assertEqual((r1.returncode, r2.returncode), (0, 0), r2.stderr)
        a, b = manifest(d1, 'fixture.rbxm'), manifest(d2, 'fixture_zstd.rbxm')
        for k in ('file', 'bytes'):
            a.pop(k)
            b.pop(k)
        self.assertEqual(a, b)
        with open(os.path.join(d2, 'fixture_zstd.rbxm.02.Script.timeline.luau.txt'), encoding='utf8') as fh:
            self.assertEqual(fh.read(), TIMELINE_SRC)


class BrokenInput(unittest.TestCase):
    """Nothing is dropped silently: each failure has its own exit code and a WARNING or ERROR line."""

    @classmethod
    def setUpClass(cls):
        with open(LZ4, 'rb') as fh:
            cls.data = fh.read()
        cls.head, cls.chs = split_chunks(cls.data)
        cls.d = outdir('broken')
        cls.ref_dir = outdir('broken-reference')
        r = py(READER, cls.ref_dir, LZ4)
        assert r.returncode == 0, r.stderr

    def copy_chunks(self):
        return [list(c) for c in self.chs]

    def test_uncompressed_rewrite_reads_the_same(self):
        f = write(os.path.join(self.d, 'plain.rbxm'), join_plain(self.head, self.chs))
        r = py(READER, self.d, f)
        self.assertEqual(r.returncode, 0, r.stderr)
        a, b = manifest(self.ref_dir, 'fixture.rbxm'), manifest(self.d, 'plain.rbxm')
        for k in ('file', 'bytes'):
            a.pop(k)
            b.pop(k)
        self.assertEqual(a, b)

    def test_truncated_property_exits_4_and_marks_rows(self):
        chs = self.copy_chunks()
        i, _ = find_prop(chs, 'Part', 'CFrame')
        chs[i][1] = chs[i][1][:-10]
        f = write(os.path.join(self.d, 'truncated.rbxm'), join_plain(self.head, chs))
        r = py(READER, self.d, f)
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertIn('WARNING: truncated.rbxm: Part.CFrame (CFrame) failed to decode on 3 instance(s)', r.stderr)
        m = manifest(self.d, 'truncated.rbxm')
        self.assertFalse(m['complete'])
        self.assertEqual([(e['class'], e['prop'], e['type'], e['instances']) for e in m['decode_errors']],
                         [('Part', 'CFrame', 'CFrame', 3)])
        for path in ('fx/arc', 'fx/rots', 'fx/ring'):
            self.assertTrue(row(m, path, 'Part')['CFrame'].startswith('<decode failed: ValueError: truncated'), path)
        self.assertEqual(row(m, 'fx/arc', 'Part')['Material'], 'Enum.Material.Neon')  # the rest is still read

    def test_unknown_attribute_type_exits_4_with_error(self):
        chs = self.copy_chunks()
        i, off = find_prop(chs, 'ParticleEmitter', 'AttributesSerialize')
        body = bytearray(chs[i][1])
        blob = off + 4                                            # one emitter: u32 blob length, then the blob
        keylen = struct.unpack('<I', body[blob + 4:blob + 8])[0]  # blob: u32 count, u32 key length, key, type byte
        body[blob + 8 + keylen] = 0x7F
        chs[i][1] = bytes(body)
        f = write(os.path.join(self.d, 'badattr.rbxm'), join_plain(self.head, chs))
        r = py(READER, self.d, f)
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertIn('attributes of fx/arc/Attachment/burst (ParticleEmitter) failed to decode', r.stderr)
        m = manifest(self.d, 'badattr.rbxm')
        a = row(m, 'fx/arc/Attachment/burst', 'ParticleEmitter')['AttributesSerialize']
        self.assertIn('0x7f', a['_error'])
        self.assertEqual([(e['prop'], e['path']) for e in m['decode_errors']], [('AttributesSerialize', 'fx/arc/Attachment/burst')])
        self.assertFalse(m['complete'])

    def test_chunk_size_mismatch_exits_3(self):
        data, p = bytearray(self.data), 32
        while True:
            name = bytes(data[p:p + 4])
            cl, ul = struct.unpack('<II', data[p + 4:p + 12])
            if name == b'PROP' and cl:
                break
            p += 16 + (cl or ul)
        struct.pack_into('<I', data, p + 8, ul + 1)
        f = write(os.path.join(self.d, 'sizemismatch.rbxm'), bytes(data))
        r = py(READER, self.d, f)
        self.assertEqual(r.returncode, 3, r.stderr)
        self.assertIn('SKIPPED', r.stderr)
        m = manifest(self.d, 'sizemismatch.rbxm')
        self.assertEqual(len(m['skipped_chunks']), 1)
        self.assertIn('the chunk header says %d' % (ul + 1), m['skipped_chunks'][0]['problem'])

    def test_not_rbxm_exits_5(self):
        f = write(os.path.join(self.d, 'note.rbxm'), b'hello, not a model\n')
        r = py(READER, self.d, f)
        self.assertEqual(r.returncode, 5)
        self.assertIn('not a binary .rbxm', r.stderr)

    def test_xml_model_exits_5(self):
        f = write(os.path.join(self.d, 'model.rbxmx'), b'<roblox version="4">\n</roblox>\n')
        r = py(READER, self.d, f)
        self.assertEqual(r.returncode, 5)
        self.assertIn('XML model', r.stderr)

    def test_bad_file_does_not_stop_the_others(self):
        d = outdir('broken-mixed')
        f = write(os.path.join(d, 'note.rbxm'), b'hello\n')
        r = py(READER, d, f, LZ4)
        self.assertEqual(r.returncode, 5)
        self.assertTrue(manifest(d, 'fixture.rbxm')['complete'])

    def test_no_arguments_exits_2(self):
        r = py(READER)
        self.assertEqual(r.returncode, 2)
        self.assertIn('Usage', r.stderr)


class CrossCheckWithLune(unittest.TestCase):
    """recipe_tables.py must pass on the real lune dump and fail on each kind of difference."""

    @classmethod
    def setUpClass(cls):
        cls.base = outdir('crosscheck')
        cls.py_dir = outdir('crosscheck', 'python')
        r = py(READER, cls.py_dir, LZ4)
        assert r.returncode == 0, r.stderr
        cls.lune = load(LUNE)

    def tables(self, name, mutate=None):
        lune_dir = outdir('crosscheck', name, 'lune')
        data = json.loads(json.dumps(self.lune))
        if mutate:
            mutate(data)
        with open(os.path.join(lune_dir, 'fixture.rbxm.lune.json'), 'w', encoding='utf8') as fh:
            json.dump(data, fh, indent=1)
        return py(TABLES, lune_dir, self.py_dir, os.path.join(self.base, name, 'tables'))

    @staticmethod
    def lrow(data, path, cls):
        hits = [r for r in data['instances'] if r['path'] == path and r['class'] == cls]
        assert len(hits) == 1, (path, cls)
        return hits[0]

    def test_equal_dumps_exit_0(self):
        r = self.tables('equal')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('cross-check: all 1 files equal on every check', r.stdout)
        with open(os.path.join(self.base, 'equal', 'tables', 'fixture.recipe.md'), encoding='utf8') as fh:
            md = fh.read()
        self.assertIn('| (12, 0, 0) / (-12, 0.5, 0) |', md)
        self.assertIn('EmitCount=3', md)
        self.assertIsNone(re.search(r'[\x00-\x08\x0b-\x1f\x7f]', md))
        st = load(os.path.join(self.base, 'equal', 'tables', 'pack-stats.json'))['fixture']
        self.assertTrue(all(st['cross_check_vs_python_reader'].values()), st['cross_check_vs_python_reader'])
        self.assertEqual((st['emitters'], st['beams'], st['trails'], st['attachments']), (1, 2, 1, 26))

    def check_fails(self, name, mutate, key):
        r = self.tables(name, mutate)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('fixture: %s is False' % key, r.stderr)
        self.assertIn('CROSS-CHECK FAILED', r.stderr)

    def test_moved_attachment_fails(self):
        def mutate(d):
            self.lrow(d, 'fx/rots/r05', 'Attachment')['Position']['pos'][0] += 1
        self.check_fails('moved', mutate, 'attachments_equal')

    def test_turned_attachment_fails(self):
        def mutate(d):
            self.lrow(d, 'fx/rots/r05', 'Attachment')['Position']['ori'] = list(self.lrow(d, 'fx/rots/r06', 'Attachment')['Position']['ori'])
        self.check_fails('turned', mutate, 'attachments_equal')

    def test_changed_enum_fails(self):
        def mutate(d):
            self.lrow(d, 'fx/arc/Attachment/burst', 'ParticleEmitter')['FlipbookLayout'] = 'Enum.ParticleFlipbookLayout.Grid8x8'
        self.check_fails('enum', mutate, 'enums_equal')

    def test_changed_curve_fails(self):
        def mutate(d):
            self.lrow(d, 'fx/arc/Attachment/slash', 'Beam')['CurveSize0'] = 15.8
        self.check_fails('curve', mutate, 'beams_equal')

    def test_swapped_same_name_targets_fail(self):
        # Both targets have the path fx/arc/Attachment, so only their own CFrames tell the swap apart.
        def mutate(d):
            b = self.lrow(d, 'fx/arc/Attachment/slash', 'Beam')
            self.assertEqual(b['Attachment0'], b['Attachment1'])
            b['Attachment0_cframe'], b['Attachment1_cframe'] = b['Attachment1_cframe'], b['Attachment0_cframe']
        self.check_fails('swapped', mutate, 'refs_equal')

    def test_missing_partner_fails(self):
        d = outdir('crosscheck', 'lonely', 'lune')
        with open(os.path.join(d, 'other.rbxm.lune.json'), 'w', encoding='utf8') as fh:
            json.dump(self.lune, fh)
        r = py(TABLES, d, self.py_dir, os.path.join(self.base, 'lonely', 'tables'))
        self.assertEqual(r.returncode, 1)
        self.assertIn('other has no Python manifest', r.stderr)

    def test_usage_exits_2(self):
        self.assertEqual(py(TABLES).returncode, 2)


class SecurityGrep(unittest.TestCase):
    """The grep in references/packs.md must flag every marked line of the fixture script and nothing clean."""

    def test_skill_grep_flags_every_marked_line(self):
        with open(SKILL, encoding='utf8') as fh:
            text = fh.read()
        found = re.findall(r"grep -n -E '([^']+)'", text)
        self.assertEqual(len(found), 1, 'references/packs.md should hold exactly one grep -n -E pattern')
        d = outdir('grep')
        r = py(READER, d, LZ4)
        self.assertEqual(r.returncode, 0, r.stderr)
        files = sorted(os.path.join(d, f) for f in os.listdir(d) if f.endswith('.luau.txt'))
        g = subprocess.run([GREP, '-n', '-E', found[0]] + files, capture_output=True, text=True)
        self.assertIn(g.returncode, (0, 1), g.stderr)
        hits = set()
        for line in g.stdout.splitlines():
            f, n, _ = line.split(':', 2)
            hits.add((os.path.basename(f), int(n)))
        flagged, clean = set(), set()
        for f in files:
            with open(f, encoding='utf8') as fh:
                for n, src in enumerate(fh.read().splitlines(), 1):
                    (flagged if src.endswith('-- flag') else clean).add((os.path.basename(f), n))
        self.assertEqual(len(flagged), 9)
        self.assertEqual(flagged - hits, set(), 'marked lines the grep missed')
        self.assertEqual(hits & clean, set(), 'clean lines the grep hit')


if __name__ == '__main__':
    unittest.main()
