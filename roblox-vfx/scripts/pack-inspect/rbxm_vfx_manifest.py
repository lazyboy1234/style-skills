#!/usr/bin/env python3
"""Read a Roblox binary model (.rbxm) WITHOUT Studio and write a VFX manifest.

Pure standard library; nothing from the file is executed. Per instance it writes the path,
class and decoded VFX properties (ParticleEmitter, Beam, Trail, lights, Highlight, MeshPart,
Part, Attachment, Sound ...) plus Attributes (EmitCount, Size0 ...). CFrames come out as
{"pos": [x, y, z], "ori": [rx, ry, rz]} (ori = Roblox Orientation in degrees), enums as
"Enum.<Type>.<Item>" names, and Ref properties (Beam.Attachment0 ...) as instance paths. Sibling
names can repeat, so a Ref to something with a CFrame also gets <prop>_cframe (the target's own CFrame),
and paths that name more than one instance are listed in "ambiguous_ref_paths".
Every non-empty Script Source is saved as <file>.NN.<Class>.<Name>.luau.txt, for reading only.

Nothing is dropped silently:
- a chunk that cannot be decompressed (zstd needs Python 3.14+, and /usr/bin/python3 on macOS
  is 3.9) prints a WARNING, is listed in "skipped_chunks", and the run exits 3;
- a property or attribute blob that fails to decode prints a WARNING, is listed in
  "decode_errors", is marked "<decode failed ...>" on the rows, and the run exits 4;
- a row property whose type has no decoder here (SharedString, PhysicalProperties ...) is
  listed in "not_decoded", and a row enum with no name table stays an int and is listed in
  "enums_unnamed". For those, use the second reader
  scripts/pack-inspect/lune_vfx_dump.luau
Classes outside the VFX list (Humanoid, GUI ...) are read for asset ids and paths only.

Usage: /usr/bin/python3 -I scripts/pack-inspect/rbxm_vfx_manifest.py OUT_DIR file1.rbxm [file2.rbxm ...]
Run it inside: sandbox-exec -p '(version 1)(allow default)(deny network*)' ...
Exit: 0 complete, 2 usage, 3 a chunk was skipped, 4 a property failed to decode,
5 a file could not be read at all.
"""
import sys, os, struct, json, re, math, collections

READER = 'rbxm_vfx_manifest.py 2026-11-30'
LUNE_DUMP = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'lune_vfx_dump.luau')
ZSTD_MAGIC = b'\x28\xb5\x2f\xfd'
TYPE_NAMES = {
    0x01: 'String', 0x02: 'Bool', 0x03: 'Int32', 0x04: 'Float32', 0x05: 'Float64', 0x06: 'UDim',
    0x07: 'UDim2', 0x08: 'Ray', 0x09: 'Faces', 0x0A: 'Axes', 0x0B: 'BrickColor', 0x0C: 'Color3',
    0x0D: 'Vector2', 0x0E: 'Vector3', 0x0F: 'Vector2int16', 0x10: 'CFrame', 0x11: 'Quaternion',
    0x12: 'Enum', 0x13: 'Ref', 0x14: 'Vector3int16', 0x15: 'NumberSequence', 0x16: 'ColorSequence',
    0x17: 'NumberRange', 0x18: 'Rect', 0x19: 'PhysicalProperties', 0x1A: 'Color3uint8', 0x1B: 'Int64',
    0x1C: 'SharedString', 0x1D: 'Bytecode', 0x1E: 'OptionalCFrame', 0x1F: 'UniqueId', 0x20: 'Font',
    0x21: 'SecurityCapabilities', 0x22: 'Content'}


def warn(msg):
    print('WARNING: ' + msg, file=sys.stderr, flush=True)


def lz4_block(src):
    out = bytearray(); i = 0; n = len(src)
    while i < n:
        t = src[i]; i += 1; l = t >> 4
        if l == 15:
            while True:
                b = src[i]; i += 1; l += b
                if b != 255: break
        out += src[i:i + l]; i += l
        if i >= n: break
        off = src[i] | (src[i + 1] << 8); i += 2; m = t & 15
        if m == 15:
            while True:
                b = src[i]; i += 1; m += b
                if b != 255: break
        m += 4; s = len(out) - off
        if off == 0 or s < 0: raise ValueError('bad lz4 match offset %d' % off)
        for k in range(m): out.append(out[s + k])
    return bytes(out)


def decompress(raw, size):
    """Return (bytes, None) or (None, why it could not be read)."""
    if raw[:4] == ZSTD_MAGIC:
        try:
            import compression.zstd as z
        except ImportError:
            return None, ('zstd-compressed chunk, but Python %d.%d has no compression.zstd (needs 3.14+). '
                          'Rerun with a Python 3.14+ (this Mac: python3.14 -I) or read the '
                          'file with %s' % (sys.version_info[0], sys.version_info[1], LUNE_DUMP))
        try:
            out = z.decompress(raw)
        except Exception as e:
            return None, 'zstd decompress failed: %s: %s' % (type(e).__name__, e)
    else:
        try:
            out = lz4_block(raw)
        except Exception as e:
            return None, 'lz4 decompress failed: %s: %s' % (type(e).__name__, e)
    if len(out) != size:
        return None, 'decompressed %d bytes but the chunk header says %d' % (len(out), size)
    return out, None


def chunks(data):
    """Yield (name, body or None, problem or None, offset)."""
    if data[:8] != b'<roblox!':
        if data.lstrip()[:8] == b'<roblox ' or data.lstrip()[:5] == b'<?xml':
            raise ValueError('XML model (.rbxmx): this reader takes binary .rbxm only; use ' + LUNE_DUMP)
        raise ValueError('not a binary .rbxm (no <roblox! header)')
    p = 32
    while p + 16 <= len(data):
        name = data[p:p + 4].decode('latin1'); cl, ul = struct.unpack('<II', data[p + 4:p + 12]); start = p; p += 16
        if cl == 0:
            body, problem = data[p:p + ul], None; p += ul
        else:
            body, problem = decompress(data[p:p + cl], ul); p += cl
        yield name, body, problem, start
        if name.startswith('END'): break


def u32(b, p): return struct.unpack('<I', b[p:p + 4])[0]
def zz(v): return (v >> 1) ^ -(v & 1)
def il32(b, p, n):  # interleaved big-endian 32-bit
    if p + 4 * n > len(b): raise ValueError('truncated: need %d bytes at %d, have %d' % (4 * n, p, len(b)))
    return [(b[p+i] << 24) | (b[p+i+n] << 16) | (b[p+i+2*n] << 8) | b[p+i+3*n] for i in range(n)], p + 4 * n
def ints(b, p, n):
    v, p = il32(b, p, n); return [zz(x) for x in v], p
def rbxf(x):  # roblox float: sign bit rotated to the end
    x = ((x >> 1) | ((x & 1) << 31)) & 0xFFFFFFFF
    return struct.unpack('>f', struct.pack('>I', x))[0]
def floats(b, p, n):
    v, p = il32(b, p, n); return [round(rbxf(x), 4) for x in v], p
def r4(x): return round(x, 4)


def parse_attrs(b):
    """Return (attributes dict, error text or None). Partial results are kept on error.
    Type bytes and layouts were checked against attributes written by lune 0.11.1 (rbx-dom)."""
    out = {}

    def take(fmt):
        nonlocal p
        size = struct.calcsize(fmt)
        if p + size > len(b): raise ValueError('truncated attribute blob')
        v = struct.unpack(fmt, b[p:p + size]); p += size
        return v

    def text():
        nonlocal p
        L = take('<I')[0]
        if p + L > len(b): raise ValueError('truncated attribute string')
        s = b[p:p + L].decode('utf8', 'replace'); p += L
        return s

    try:
        p = 0; n = take('<I')[0]
        for _ in range(n):
            k = text(); t = take('<B')[0]
            if t == 0x02: v = text()
            elif t == 0x03: v = bool(take('<B')[0])
            elif t == 0x05: v = r4(take('<f')[0])
            elif t == 0x06: v = r4(take('<d')[0])
            elif t == 0x09: s, o = take('<fi'); v = {'scale': r4(s), 'offset': o}  # UDim
            elif t == 0x0A:  # UDim2
                xs, xo, ys, yo = take('<fifi'); v = {'x': {'scale': r4(xs), 'offset': xo}, 'y': {'scale': r4(ys), 'offset': yo}}
            elif t == 0x0E: v = take('<I')[0]  # BrickColor number
            elif t == 0x0F: v = [r4(x) for x in take('<3f')]  # Color3
            elif t == 0x10: v = [r4(x) for x in take('<2f')]  # Vector2
            elif t == 0x11: v = [r4(x) for x in take('<3f')]  # Vector3
            elif t == 0x14:  # CFrame: position, rotation id, 9 floats only when the id is 0
                pos = [r4(x) for x in take('<3f')]; i = take('<B')[0]
                m = list(take('<9f')) if i == 0 else basic_rotation(i)
                if m is None: raise ValueError('unknown CFrame rotation id 0x%02x in attribute %r' % (i, k))
                v = {'pos': pos, 'ori': orientation(m)}
            elif t == 0x15:  # EnumItem: enum name, value
                en = text(); val = take('<I')[0]
                v = 'Enum.%s.%s' % (en, ENUMS[en][val]) if val in ENUMS.get(en, {}) else [en, val]
            elif t == 0x17:  # NumberSequence: stored envelope, time, value; written [time, value, envelope] like the property
                c = take('<I')[0]; v = []
                for _ in range(c):
                    env, tm, val = take('<3f'); v.append([r4(tm), r4(val), r4(env)])
            elif t == 0x19:  # ColorSequence: stored envelope, time, r, g, b; written [time, '#hex'] like the property
                c = take('<I')[0]; v = []
                for _ in range(c):
                    env, tm, cr, cg, cb = take('<5f')
                    v.append([r4(tm), '#%02x%02x%02x' % (int(cr * 255 + .5), int(cg * 255 + .5), int(cb * 255 + .5))])
            elif t == 0x1B: v = [r4(x) for x in take('<2f')]  # NumberRange
            elif t == 0x1C: v = [r4(x) for x in take('<4f')]  # Rect: min x, min y, max x, max y
            elif t == 0x21:  # Font: weight, style, family, cached face id
                w, st = take('<HB'); fam = text(); text(); v = {'family': fam, 'weight': w, 'style': {0: 'Normal', 1: 'Italic'}.get(st, st)}
            else:
                out[k] = '<attr type 0x%02x not decoded>' % t
                return out, 'attribute %r has type 0x%02x, which has no decoder; later attributes lost' % (k, t)
            out[k] = v
    except Exception as e:
        return out, '%s: %s' % (type(e).__name__, e)
    return out, None


# CFrame: 24 axis-aligned rotations are stored as one byte. (id - 1) = 6 * a + b where a and b index
# DIRS for the first two matrix columns (RightVector, UpVector); the third column is their cross product.
DIRS = [(1, 0, 0), (0, 1, 0), (0, 0, 1), (-1, 0, 0), (0, -1, 0), (0, 0, -1)]


def basic_rotation(i):
    a, b = divmod(i - 1, 6)
    if not 0 <= a < 6 or a % 3 == b % 3: return None
    c0, c1 = DIRS[a], DIRS[b]
    c2 = (c0[1]*c1[2] - c0[2]*c1[1], c0[2]*c1[0] - c0[0]*c1[2], c0[0]*c1[1] - c0[1]*c1[0])
    return [c0[0], c1[0], c2[0], c0[1], c1[1], c2[1], c0[2], c1[2], c2[2]]


def orientation(m):
    """Row-major rotation matrix -> Roblox Orientation (CFrame:ToOrientation, YXZ) in degrees."""
    r00, r01, r02, r10, r11, r12, r20, r21, r22 = m
    rx = math.asin(max(-1.0, min(1.0, -r12)))
    if abs(r12) < 0.99999:
        ry = math.atan2(r02, r22); rz = math.atan2(r10, r11)
    else:  # gimbal lock: put the whole yaw in ry
        ry = math.atan2(-r20, r00); rz = 0.0
    return [r4(math.degrees(rx)), r4(math.degrees(ry)), r4(math.degrees(rz))]


def cframes(b, p, n):
    rots = []
    for _ in range(n):
        if p >= len(b): raise ValueError('truncated CFrame rotations')
        i = b[p]; p += 1
        if i == 0:
            if p + 36 > len(b): raise ValueError('truncated CFrame matrix')
            rots.append(list(struct.unpack('<9f', b[p:p + 36]))); p += 36
        else:
            m = basic_rotation(i)
            if m is None: raise ValueError('unknown CFrame rotation id 0x%02x' % i)
            rots.append(m)
    x, p = floats(b, p, n); y, p = floats(b, p, n); z, p = floats(b, p, n)
    return [{'pos': [x[i], y[i], z[i]], 'ori': orientation(rots[i])} for i in range(n)]


class Ref(int):
    """A referent; turned into an instance path once the whole file is read."""


# Enum names, from the Roblox API reference (rbxkb enums/*.yaml, checked 2026-11-30).
ENUMS = {
    'ParticleFlipbookLayout': {0: 'None', 1: 'Grid2x2', 2: 'Grid4x4', 3: 'Grid8x8', 4: 'Custom'},
    'ParticleFlipbookMode': {0: 'Loop', 1: 'OneShot', 2: 'PingPong', 3: 'Random'},
    'ParticleOrientation': {0: 'FacingCamera', 1: 'FacingCameraWorldUp', 2: 'VelocityParallel', 3: 'VelocityPerpendicular'},
    'NormalId': {0: 'Right', 1: 'Top', 2: 'Back', 3: 'Left', 4: 'Bottom', 5: 'Front'},
    'ParticleEmitterShape': {0: 'Box', 1: 'Sphere', 2: 'Cylinder', 3: 'Disc'},
    'ParticleEmitterShapeInOut': {0: 'Outward', 1: 'Inward', 2: 'InAndOut'},
    'ParticleEmitterShapeStyle': {0: 'Volume', 1: 'Surface'},
    'TextureMode': {0: 'Stretch', 1: 'Wrap', 2: 'Static'},
    'HighlightDepthMode': {0: 'AlwaysOnTop', 1: 'Occluded'},
    'Material': {256: 'Plastic', 272: 'SmoothPlastic', 288: 'Neon', 512: 'Wood', 528: 'WoodPlanks', 784: 'Marble',
                 788: 'Basalt', 800: 'Slate', 804: 'CrackedLava', 816: 'Concrete', 820: 'Limestone', 832: 'Granite',
                 836: 'Pavement', 848: 'Brick', 864: 'Pebble', 880: 'Cobblestone', 896: 'Rock', 912: 'Sandstone',
                 1040: 'CorrodedMetal', 1056: 'DiamondPlate', 1072: 'Foil', 1088: 'Metal', 1280: 'Grass',
                 1284: 'LeafyGrass', 1296: 'Sand', 1312: 'Fabric', 1328: 'Snow', 1344: 'Mud', 1360: 'Ground',
                 1376: 'Asphalt', 1392: 'Salt', 1536: 'Ice', 1552: 'Glacier', 1568: 'Glass', 1584: 'ForceField',
                 1792: 'Air', 2048: 'Water', 2304: 'Cardboard', 2305: 'Carpet', 2306: 'CeramicTiles',
                 2307: 'ClayRoofTiles', 2308: 'RoofShingles', 2309: 'Leather', 2310: 'Plaster', 2311: 'Rubber'},
    'RenderFidelity': {0: 'Automatic', 1: 'Precise', 2: 'Performance'},
    'PartType': {0: 'Ball', 1: 'Block', 2: 'Cylinder', 3: 'Wedge', 4: 'CornerWedge'},
    'MeshType': {0: 'Head', 1: 'Torso', 2: 'Wedge', 3: 'Sphere', 4: 'Cylinder', 5: 'FileMesh', 6: 'Brick',
                 7: 'Prism', 8: 'Pyramid', 9: 'ParallelRamp', 10: 'RightAngleRamp', 11: 'CornerWedge'},
    'RollOffMode': {0: 'Inverse', 1: 'Linear', 2: 'LinearSquare', 3: 'InverseTapered'},
    'RunContext': {0: 'Legacy', 1: 'Server', 2: 'Client', 3: 'Plugin'},
    'AnimationPriority': {0: 'Idle', 1: 'Movement', 2: 'Action', 3: 'Action2', 4: 'Action3', 5: 'Action4', 1000: 'Core'},
}
ENUM_OF = {  # (class, serialized property) -> enum; class None = any class
    ('ParticleEmitter', 'FlipbookLayout'): 'ParticleFlipbookLayout',
    ('ParticleEmitter', 'FlipbookMode'): 'ParticleFlipbookMode',
    ('ParticleEmitter', 'Orientation'): 'ParticleOrientation',
    ('ParticleEmitter', 'EmissionDirection'): 'NormalId',
    ('ParticleEmitter', 'Shape'): 'ParticleEmitterShape',
    ('ParticleEmitter', 'ShapeInOut'): 'ParticleEmitterShapeInOut',
    ('ParticleEmitter', 'ShapeStyle'): 'ParticleEmitterShapeStyle',
    ('Beam', 'TextureMode'): 'TextureMode', ('Trail', 'TextureMode'): 'TextureMode',
    ('Highlight', 'DepthMode'): 'HighlightDepthMode',
    ('Decal', 'Face'): 'NormalId', ('Texture', 'Face'): 'NormalId',
    ('SpotLight', 'Face'): 'NormalId', ('SurfaceLight', 'Face'): 'NormalId',
    (None, 'Material'): 'Material',
    ('MeshPart', 'RenderFidelity'): 'RenderFidelity',
    ('Part', 'shape'): 'PartType',
    ('SpecialMesh', 'MeshType'): 'MeshType',
    ('Sound', 'RollOffMode'): 'RollOffMode',
    ('Script', 'RunContext'): 'RunContext', ('LocalScript', 'RunContext'): 'RunContext',
    ('KeyframeSequence', 'Priority'): 'AnimationPriority',
}


def enum_names(cn, pn, vals, unnamed):
    e = ENUM_OF.get((cn, pn)) or ENUM_OF.get((None, pn))
    table = ENUMS.get(e, {})
    out = []
    for v in vals:
        if v in table: out.append('Enum.%s.%s' % (e, table[v]))
        else:
            out.append(v)
            if shown(cn, pn): unnamed.setdefault(cn + '.' + pn, set()).add(v)
    return out


KEEP = {'ParticleEmitter', 'Beam', 'Trail', 'PointLight', 'SpotLight', 'SurfaceLight', 'Highlight',
        'MeshPart', 'Part', 'Attachment', 'Sound', 'SpecialMesh', 'Decal', 'Texture', 'Animation',
        'Script', 'LocalScript', 'ModuleScript', 'Model', 'Folder', 'Bone', 'Weld', 'WeldConstraint',
        'Motor6D', 'KeyframeSequence', 'ColorCorrectionEffect', 'BloomEffect', 'Explosion', 'Fire', 'Smoke', 'Sparkles'}
SKIP_PROPS = {'Tags', 'Capabilities', 'DefinesCapabilities', 'SourceAssetId', 'HistoryId', 'UniqueId', 'ScriptGuid'}
SHAPE_ONLY = ('Part', 'MeshPart', 'Attachment', 'Model', 'Folder', 'Motor6D', 'Weld', 'WeldConstraint', 'Bone')
SHAPE_PROPS = ('Size', 'Color3uint8', 'Material', 'Transparency', 'MeshId', 'MeshContent', 'TextureID', 'TextureContent',
               'AttributesSerialize', 'size', 'CastShadow', 'Anchored', 'CanCollide', 'CFrame', 'shape')


def shown(cn, pn):
    """True when this property lands on a manifest row (the rest is read only for asset ids and paths)."""
    return cn in KEEP and pn != 'Name' and not (cn in SHAPE_ONLY and pn not in SHAPE_PROPS)


def decode_prop(t, b, p, n):
    """Return a list of n values, or None when this type has no decoder. Raises on bad data."""
    if t == 0x01:
        v = []
        for _ in range(n):
            L = u32(b, p); p += 4
            if p + L > len(b): raise ValueError('truncated string')
            v.append(b[p:p+L]); p += L
        return v
    if t == 0x02:
        if p + n > len(b): raise ValueError('truncated bool array')
        return [bool(x) for x in b[p:p+n]]
    if t == 0x03: return ints(b, p, n)[0]
    if t == 0x04: return floats(b, p, n)[0]
    if t == 0x05:
        if p + 8 * n > len(b): raise ValueError('truncated float64 array')
        return [r4(struct.unpack('<d', b[p+8*i:p+8*i+8])[0]) for i in range(n)]
    if t == 0x0C:
        r, p = floats(b, p, n); g, p = floats(b, p, n); bl, p = floats(b, p, n)
        return [[r[i], g[i], bl[i]] for i in range(n)]
    if t == 0x0E:
        x, p = floats(b, p, n); y, p = floats(b, p, n); z, p = floats(b, p, n)
        return [[x[i], y[i], z[i]] for i in range(n)]
    if t == 0x0D:
        x, p = floats(b, p, n); y, p = floats(b, p, n)
        return [[x[i], y[i]] for i in range(n)]
    if t == 0x10: return cframes(b, p, n)
    if t == 0x12: return il32(b, p, n)[0]
    if t == 0x13:
        d, p = ints(b, p, n); out = []; acc = 0
        for x in d: acc += x; out.append(Ref(acc))
        return out
    if t == 0x15:
        v = []
        for _ in range(n):
            c = u32(b, p); p += 4; seq = []
            if p + 12 * c > len(b): raise ValueError('truncated NumberSequence')
            for _ in range(c): seq.append([r4(x) for x in struct.unpack('<3f', b[p:p+12])]); p += 12
            v.append(seq)
        return v
    if t == 0x16:
        v = []
        for _ in range(n):
            c = u32(b, p); p += 4; seq = []
            if p + 20 * c > len(b): raise ValueError('truncated ColorSequence')
            for _ in range(c):
                tt, r, g, bb, env = struct.unpack('<5f', b[p:p+20]); p += 20
                seq.append([r4(tt), '#%02x%02x%02x' % (int(r*255+.5), int(g*255+.5), int(bb*255+.5))])
            v.append(seq)
        return v
    if t == 0x17:
        if p + 8 * n > len(b): raise ValueError('truncated NumberRange array')
        return [[r4(x) for x in struct.unpack('<2f', b[p+8*i:p+8*i+8])] for i in range(n)]
    if t == 0x1A:
        if p + 3 * n > len(b): raise ValueError('truncated Color3uint8 array')
        return ['#%02x%02x%02x' % (b[p+i], b[p+n+i], b[p+2*n+i]) for i in range(n)]
    if t == 0x22:  # Content: source types (0 none, 1 uri, 2 object), then the uris
        st, p2 = ints(b, p, n); cnt = u32(b, p2); p2 += 4; uris = []
        for _ in range(cnt):
            L = u32(b, p2); p2 += 4; uris.append(b[p2:p2+L].decode('latin1')); p2 += L
        if sum(1 for s in st if s == 1) != cnt: raise ValueError('Content uri count does not match source types')
        it = iter(uris)
        return [next(it) if s == 1 else ('<object content>' if s == 2 else '') for s in st]
    return None


def manifest(path, outdir):
    data = open(path, 'rb').read()
    base = os.path.basename(path)
    cls = {}; inst_cls = {}; order = {}; props = {}; parent = {}
    skipped = []; errors = []; not_decoded = {}; unnamed = {}; attr_err = []
    if len(data) >= 24 and data[:8] == b'<roblox!':
        head_classes, head_insts = struct.unpack('<ii', data[16:24])
    else:
        head_classes = head_insts = None
    for name, body, problem, off in chunks(data):
        if problem:
            skipped.append({'chunk': name.rstrip('\x00'), 'offset': off, 'problem': problem})
            warn('%s: %s chunk at byte %d SKIPPED: %s. The manifest is INCOMPLETE.' % (base, name.rstrip('\x00'), off, problem))
            continue
        if name == 'INST':
            cid = u32(body, 0); L = u32(body, 4); cn = body[8:8+L].decode(); p = 9 + L
            n = u32(body, p); p += 4; refs, _ = ints(body, p, n)
            acc = 0; rl = []
            for r in refs: acc += r; rl.append(acc)
            cls[cid] = cn; order[cid] = rl
            for r in rl: inst_cls[r] = cn; props[r] = {}
        elif name == 'PROP':
            cid = u32(body, 0); L = u32(body, 4); pn = body[8:8+L].decode(); t = body[8+L]
            rl = order.get(cid, []); n = len(rl); cn = cls.get(cid, '?')
            if pn in SKIP_PROPS or n == 0: continue
            try:
                vals = decode_prop(t, body, 9 + L, n)
            except Exception as e:
                msg = '%s: %s' % (type(e).__name__, e)
                errors.append({'class': cn, 'prop': pn, 'type': TYPE_NAMES.get(t, '0x%02x' % t), 'instances': n, 'error': msg})
                warn('%s: %s.%s (%s) failed to decode on %d instance(s): %s. Marked on the rows.'
                     % (base, cn, pn, TYPE_NAMES.get(t, '0x%02x' % t), n, msg))
                vals = ['<decode failed: %s>' % msg] * n
            if vals is None:
                if shown(cn, pn): not_decoded[cn + '.' + pn] = TYPE_NAMES.get(t, '0x%02x' % t)
                continue
            if t == 0x12: vals = enum_names(cn, pn, vals, unnamed)
            for r, v in zip(rl, vals):
                if isinstance(v, bytes):
                    if pn == 'AttributesSerialize':
                        if v:
                            v, err = parse_attrs(v)
                            if err: v['_error'] = err; attr_err.append((r, err))
                        else: v = {}
                    elif pn == 'Source': props[r]['_source'] = v; continue
                    else: v = v.decode('utf8', 'replace')
                props[r][pn] = v
        elif name == 'PRNT':
            n = u32(body, 1); ch, p = ints(body, 5, n); pa, _ = ints(body, p, n)
            a = 0; b2 = 0
            for c, q in zip(ch, pa): a += c; b2 += q; parent[a] = b2

    def pth(r):
        segs = []
        while r in inst_cls and len(segs) < 40:
            segs.append(str(props[r].get('Name', inst_cls[r]))); r = parent.get(r, -1)
        return '/'.join(reversed(segs))

    def resolve(v):
        if isinstance(v, Ref):
            if v == -1: return None
            return pth(v) if v in inst_cls else '<ref %d not in file>' % v
        return v

    for r, err in attr_err:
        errors.append({'class': inst_cls[r], 'prop': 'AttributesSerialize', 'path': pth(r), 'error': err})
        warn('%s: attributes of %s (%s) failed to decode: %s. Kept the part read, marked _error.' % (base, pth(r), inst_cls[r], err))
    if head_insts is not None and head_insts != len(inst_cls):
        skipped.append({'chunk': 'header', 'offset': 0, 'problem': 'header says %d instances, read %d' % (head_insts, len(inst_cls))})
        warn('%s: header says %d instances but %d were read. The manifest is INCOMPLETE.' % (base, head_insts, len(inst_cls)))
    rows = []; counts = {}; assets = set(); srcn = 0
    path_count = collections.Counter(pth(r) for r in inst_cls)
    ambiguous = set()
    for r, cn in inst_cls.items():
        counts[cn] = counts.get(cn, 0) + 1
        pr = props[r]
        extra = {}
        for k in list(pr):
            v = pr[k]
            if isinstance(v, Ref) and v in inst_cls and shown(cn, k):
                # Sibling names repeat (two Attachments both called "Attachment"), so a path alone can be
                # ambiguous: also give the target's own CFrame (local to its parent), e.g. Attachment0_cframe.
                if isinstance(props[v].get('CFrame'), dict): extra[k + '_cframe'] = props[v]['CFrame']
                if path_count[pth(v)] > 1: ambiguous.add(pth(v))
            pr[k] = resolve(v)
        pr.update(extra)
        for v in pr.values():
            for m in re.findall(r'rbxassetid://\d+|rbxasset://[\w/\.\-]+|asset/\?id=\d+', json.dumps(v, default=str)): assets.add(m)
        if '_source' in pr and pr['_source'].strip():
            srcn += 1
            fn = f'{base}.{srcn:02d}.{cn}.{re.sub(r"[^A-Za-z0-9_-]", "_", str(pr.get("Name", cn)))}.luau.txt'
            with open(os.path.join(outdir, fn), 'wb') as fh: fh.write(pr['_source'])
        if cn not in KEEP: continue
        row = {'path': pth(r), 'class': cn}
        for k, v in pr.items():
            if k.startswith('_') or k == 'Name': continue
            if cn in SHAPE_ONLY and k not in SHAPE_PROPS: continue
            row[k] = v
        rows.append(row)
    out = {'file': base, 'bytes': len(data), 'reader': READER, 'python': '%d.%d.%d' % sys.version_info[:3],
           'complete': not skipped and not errors, 'skipped_chunks': skipped, 'decode_errors': errors,
           'not_decoded': dict(sorted(not_decoded.items())),
           'enums_unnamed': {k: sorted(v) for k, v in sorted(unnamed.items())},
           'ambiguous_ref_paths': sorted(ambiguous),
           'class_counts': dict(sorted(counts.items())),
           'asset_refs': sorted(assets), 'scripts_saved': srcn, 'instances': rows}
    with open(os.path.join(outdir, base + '.manifest.json'), 'w') as f: json.dump(out, f, indent=1, default=str)
    if not_decoded:
        print('note: %s: %d property type(s) have no decoder here and are listed under not_decoded (%s); '
              'use %s if one matters' % (base, len(not_decoded), ', '.join(sorted(set(not_decoded.values()))), LUNE_DUMP),
              file=sys.stderr)
    if ambiguous:
        print('note: %s: %d referenced path(s) name more than one instance (siblings share a Name), listed under '
              'ambiguous_ref_paths; tell the targets apart with the <prop>_cframe keys' % (base, len(ambiguous)), file=sys.stderr)
    return out


def main(argv):
    if len(argv) > 1 and argv[1] in ('-h', '--help'):
        print(__doc__); return 0
    if len(argv) < 3:
        print(__doc__, file=sys.stderr); return 2
    od = argv[1]; os.makedirs(od, exist_ok=True)
    unreadable = skipped = failed = False
    for f in argv[2:]:
        try:
            m = manifest(f, od)
        except Exception as e:
            print('ERROR: %s could not be read: %s: %s' % (f, type(e).__name__, e), file=sys.stderr)
            unreadable = True; continue
        skipped = skipped or bool(m['skipped_chunks']); failed = failed or bool(m['decode_errors'])
        pe = [r for r in m['instances'] if r['class'] == 'ParticleEmitter']
        print(f"{m['file']}: {sum(m['class_counts'].values())} instances, {len(pe)} emitters, "
              f"{m['class_counts'].get('Beam', 0)} beams, {m['class_counts'].get('Trail', 0)} trails, "
              f"{len(m['asset_refs'])} asset refs, {m['scripts_saved']} scripts, "
              f"{len(m['decode_errors'])} decode errors, {len(m['skipped_chunks'])} skipped chunks")
    return 5 if unreadable else 3 if skipped else 4 if failed else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
