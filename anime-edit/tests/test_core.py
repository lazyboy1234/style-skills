"""M1 core tests (no footage needed). Run: uv run --with numpy --with opencv-python-headless --with pillow --with pytest pytest tests/test_core.py
(or plain python tests/test_core.py)."""
import os, sys, tempfile, json
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import layers as LY, grades as GR, render_edl as R


def test_frame_of():
    assert LY.frame_of(1.0, 60) == 60
    assert LY.frame_of(0.1, 30) == 3            # 0.1*30 = 2.9999999 in float: the epsilon keeps it on 3
    assert LY.frame_of(118 / 60, 60) == 118
    assert LY.frame_of(0.0083, 60) == 0


def test_ease_endpoints():
    for n in LY.EASES:
        assert abs(LY.ease(n, 0)) < 1e-6 and abs(LY.ease(n, 1) - 1) < 1e-6, n
    assert LY.ease("ease_in_out_cubic", 0.5) == 0.5


def test_composite_and_blend():
    img = np.full((4, 4, 3), 100, np.uint8)
    lay = LY.rect_layer(4, 4, (0, 0, 1, 1), (0, 0, 255), 1.0)
    out = LY.composite_over(img, lay)
    assert tuple(out[0, 0]) == (0, 0, 255) and tuple(out[3, 3]) == (100, 100, 100)
    em = np.zeros((4, 4, 4), np.float32); em[..., 2] = 0.5; em[..., 3] = 0.5
    assert LY.blend(img, em, "screen")[0, 0, 2] > 100
    assert LY.blend(img, em, "add")[0, 0, 2] == 228


def test_glow_streak_shapes():
    em = np.zeros((90, 160, 3), np.float32); em[45, 80] = 1
    g = LY.deep_glow(em, 0.5); s = LY.streak(em, 30)
    assert g.shape == em.shape and g[45, 80].max() > g[45, 100].max() > 0
    assert s[45, 100].max() > s[60, 80].max()


def test_discover_clash():
    d = tempfile.mkdtemp()
    open(os.path.join(d, "fx_a.py"), "w").write("EFFECTS={'zap': lambda i,T,e,c: i}\nLAYERS={}\n")
    open(os.path.join(d, "fx_b.py"), "w").write("EFFECTS={'zap': lambda i,T,e,c: i}\n")
    try:
        LY.discover(d)
        assert False, "clash not caught"
    except SystemExit as ex:
        assert "fx_a.py" in str(ex) and "fx_b.py" in str(ex)
    os.remove(os.path.join(d, "fx_b.py"))
    fx, lay, org = LY.discover(d, {"flash": "built-in"})
    assert "zap" in fx and org["zap"] == "fx_a.py"


def test_grades_all_presets():
    rng = np.random.default_rng(1)
    img = rng.integers(0, 255, (54, 96, 3), dtype=np.uint8)
    for n in GR.PRESETS:
        o = GR.apply(img, n)
        assert o.shape == img.shape and o.dtype == np.uint8, n
    bw = GR.apply(img, "bw_hard").astype(int)
    assert np.abs(bw[..., 0] - bw[..., 2]).mean() < 10


def test_is_v4_and_bounds():
    v3 = {"shots": [{"clip": "a", "in": 0, "dur": 0.125}] * 3, "fx": [{"t": 0, "type": "flash"}]}
    assert not R.is_v4(v3)
    assert R.is_v4(dict(v3, layers=[]))
    assert R.is_v4(dict(v3, fx=[{"t": 0, "type": "lightning"}]), {"lightning"})
    b3 = R.shot_bounds(v3, 60, False)
    b4 = R.shot_bounds(v3, 60, True)
    assert b3 == [(0, 8), (8, 15), (15, 22)]          # v3 round(): 7.5 -> 8 (kept for identical output)
    assert b4 == [(0, 7), (7, 15), (15, 22)]          # v4: floor of each cut time once; no gaps, no drift
    assert all(a[1] == b[0] for a, b in zip(b4, b4[1:]))
    beats = {"shots": [{"clip": "a", "in": 0, "dur": 60 / 118.39 / 2} for _ in range(64)]}
    b = R.shot_bounds(beats, 60, True)
    assert b[-1][1] == LY.frame_of(64 * 60 / 118.39 / 2, 60)   # 32 beats, no accumulated rounding drift


def test_cube_identity():
    d = tempfile.mkdtemp(); p = os.path.join(d, "id.cube")
    n = 5
    with open(p, "w") as f:
        f.write(f"LUT_3D_SIZE {n}\n")
        for b in range(n):
            for g in range(n):
                for r in range(n):
                    f.write(f"{r/(n-1)} {g/(n-1)} {b/(n-1)}\n")
    img = np.random.default_rng(2).integers(0, 255, (20, 30, 3), dtype=np.uint8)
    out = R.apply_cube(img, p, 1.0, {})
    assert np.abs(out.astype(int) - img).max() <= 1


if __name__ == "__main__":
    for k, v in list(globals().items()):
        if k.startswith("test_"):
            v(); print("ok", k)
