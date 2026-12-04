"""Small 3D maths for the three.js kit (stdlib only). Matrices are row-major lists m[row][col], column vectors (M @ v), Blender conventions:
Euler XYZ = Rz @ Ry @ Rx, object matrix = T @ R @ S, child world = parent_world @ child_local, quaternions (w, x, y, z)."""
import math

def add(a, b): return (a[0] + b[0], a[1] + b[1], a[2] + b[2])
def sub(a, b): return (a[0] - b[0], a[1] - b[1], a[2] - b[2])
def scale(a, k): return (a[0] * k, a[1] * k, a[2] * k)
def dot(a, b): return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
def cross(a, b): return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
def length(a): return math.sqrt(dot(a, a))
def norm(a):
    l = length(a); return (a[0] / l, a[1] / l, a[2] / l) if l > 1e-12 else (0.0, 0.0, 0.0)
def lerp(a, b, t): return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)

def ident(): return [[1.0 if r == c else 0.0 for c in range(4)] for r in range(4)]
def mul4(A, B): return [[sum(A[r][k] * B[k][c] for k in range(4)) for c in range(4)] for r in range(4)]
def mul4p(A, p): return tuple(A[r][0] * p[0] + A[r][1] * p[1] + A[r][2] * p[2] + A[r][3] for r in range(3))
def mul3v(A, v): return tuple(A[r][0] * v[0] + A[r][1] * v[1] + A[r][2] * v[2] for r in range(3))
def rot3(A): return [[A[r][c] for c in range(3)] for r in range(3)]
def transpose3(A): return [[A[c][r] for c in range(3)] for r in range(3)]
def inv3(A):
    a, b, c = A[0]; d, e, f = A[1]; g, h, i = A[2]
    det = a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g)
    return [[(e * i - f * h) / det, (c * h - b * i) / det, (b * f - c * e) / det],
            [(f * g - d * i) / det, (a * i - c * g) / det, (c * d - a * f) / det],
            [(d * h - e * g) / det, (b * g - a * h) / det, (a * e - b * d) / det]]
def from3(R3, t=(0, 0, 0)):
    return [[R3[0][0], R3[0][1], R3[0][2], t[0]], [R3[1][0], R3[1][1], R3[1][2], t[1]], [R3[2][0], R3[2][1], R3[2][2], t[2]], [0.0, 0.0, 0.0, 1.0]]
def inv4_rigid(A):
    Rt = transpose3(rot3(A)); t = (A[0][3], A[1][3], A[2][3]); nt = mul3v(Rt, t); return from3(Rt, (-nt[0], -nt[1], -nt[2]))
def inv4(A):
    R3 = inv3(rot3(A)); t = (A[0][3], A[1][3], A[2][3]); nt = mul3v(R3, t); return from3(R3, (-nt[0], -nt[1], -nt[2]))

def euler3(rx, ry, rz):
    cx, sx, cy, sy, cz, sz = math.cos(rx), math.sin(rx), math.cos(ry), math.sin(ry), math.cos(rz), math.sin(rz)
    Rx = [[1, 0, 0], [0, cx, -sx], [0, sx, cx]]; Ry = [[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]]; Rz = [[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]]
    m = lambda A, B: [[sum(A[r][k] * B[k][c] for k in range(3)) for c in range(3)] for r in range(3)]
    return m(Rz, m(Ry, Rx))
def quat3(q):
    w, x, y, z = q
    return [[1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
            [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
            [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]]
def quat_axis(axis, ang):
    s = math.sin(ang / 2); return (math.cos(ang / 2), axis[0] * s, axis[1] * s, axis[2] * s)
def trs(t, q, s):
    R3 = quat3(q); return from3([[R3[r][c] * s[c] for c in range(3)] for r in range(3)], t)
def obj(loc=(0, 0, 0), rot=(0, 0, 0), sc=(1, 1, 1), R3=None):
    R3 = R3 or euler3(*rot); return from3([[R3[r][c] * sc[c] for c in range(3)] for r in range(3)], loc)

def bone_rest(head, tail, roll=0.0):
    """Blender vec_roll_to_mat3 (roll 0) + translation to the head: bone Y runs head -> tail."""
    x, y, z = norm(sub(tail, head))
    theta = 1 + y; theta_alt = x * x + z * z
    if theta > 1e-5 or theta_alt > 1e-10:
        if theta <= 6.1e-3: theta = theta_alt * 0.5 + theta_alt * theta_alt * 0.125
        c0 = (1 - x * x / theta, -x, -x * z / theta); c1 = (x, y, z); c2 = (-x * z / theta, -z, 1 - z * z / theta)
    else:
        c0, c1, c2 = (-1, 0, 0), (0, -1, 0), (0, 0, 1)
    R3 = [[c0[r], c1[r], c2[r]] for r in range(3)]
    return from3(R3, head)

def track_negz_y(d):
    """Blender Vector.to_track_quat('-Z', 'Y') as a 3x3: local -Z points along d, local Y as close to world Z as possible."""
    z = norm(scale(d, -1.0)); up = (0.0, 0.0, 1.0)
    if abs(dot(z, up)) > 0.9999: up = (0.0, 1.0, 0.0)
    x = norm(cross(up, z)); y = cross(z, x)
    return [[x[0], y[0], z[0]], [x[1], y[1], z[1]], [x[2], y[2], z[2]]]

def flat16(A): return [round(A[r][c], 6) for c in range(4) for r in range(4)]   # column-major, as THREE.Matrix4.fromArray
def flat12(A): return [round(A[r][c], 6) for r in range(3) for c in range(4)]   # row-major 3x4 for the CPU skinning loop
