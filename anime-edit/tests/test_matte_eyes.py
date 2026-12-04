"""M4 tests (no models, no footage): matte maths, cache reader, eye tracker, layers.

  uv run --with pytest --with numpy --with opencv-python-headless pytest -q tests/test_matte_eyes.py
"""
import json, math, os, sys

import numpy as np
import cv2
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import fx_matte as M  # noqa: E402
import fx_eyes as E  # noqa: E402


def test_tighten_and_guided_keep_edge():
    I = np.zeros((64, 64), np.float32); I[:, 32:] = 1.0
    p = np.clip((np.arange(64, dtype=np.float32) - 24) / 16, 0, 1)[None, :].repeat(64, 0)  # blurry mask
    q = M.guided(I, p, 3, 1e-4)
    assert q[:, 34].mean() > p[:, 34].mean() and q[:, 29].mean() < p[:, 29].mean()  # snapped toward the line
    t = M.tighten(np.array([0.1, 0.15, 0.5, 0.85, 0.95], np.float32), 0.15, 0.7)
    assert t[0] == 0 and t[1] == 0 and abs(t[2] - 0.5) < 1e-6 and t[3] == 1 and t[4] == 1


def test_temporal_median_never_crosses_a_cut():
    a = [np.full((4, 4), v, np.float32) for v in (0, 0, 1, 1, 1)]
    cuts = [True, False, True, False, False]
    out = M.temporal_median(a, cuts, 3)
    assert out[1].max() == 0 and out[2].min() == 1  # no blend across the cut at index 2
    flick = [np.full((4, 4), v, np.float32) for v in (1, 0, 1, 1)]
    out = M.temporal_median(flick, [True, False, False, False], 3)
    assert out[1].min() == 1  # a one-frame dropout is removed


def test_load_matte_nearest_within_two(tmp_path):
    d = tmp_path / "clip"; d.mkdir()
    cv2.imwrite(str(d / "000010.png"), np.full((8, 8), 255, np.uint8))
    json.dump({"frames": [10]}, open(d / "index.json", "w"))
    M._INDEX.clear()
    assert M.load_matte(str(tmp_path), "/x/clip.mp4", 12) is not None
    assert M.load_matte(str(tmp_path), "/x/clip.mp4", 13) is None
    assert M.load_matte(str(tmp_path), "/x/clip.mp4", 10, (16, 4)).shape == (4, 16)


def _ctx(H=216, W=384, matte=None, plate=None, eyes=None):
    return {"W": W, "H": H, "k": H / 1080, "fps": 60, "gf": 0, "src_frame": 0,
            "matte": (lambda: matte), "plate": plate, "rng": lambda s: np.random.default_rng(1),
            "src_to_out": lambda x, y: (x * W, y * H)}


def test_subject_rim_is_additive_on_the_edge():
    a = np.zeros((216, 384), np.float32); cv2.circle(a, (192, 108), 50, 1.0, -1)
    L = M.subject_rim(0.5, {"width": 6}, _ctx(matte=a))
    assert L.shape == (216, 384, 4) and L[..., 3].max() == 0
    edge, centre, far = L[108, 192 + 50, :3].sum(), L[108, 192, :3].sum(), L[5, 5, :3].sum()
    assert edge > centre and edge > far


def test_bg_dim_darkens_outside_only():
    a = np.zeros((216, 384), np.float32); a[:, 192:] = 1
    img = np.full((216, 384, 3), 200, np.uint8)
    out = M.bg_dim(img, 0.5, {"amount": 0.5, "blur": 0, "desat": 0}, _ctx(matte=a))
    assert out[100, 50].mean() < 110 and out[100, 300].mean() == 200


def test_lk_tracker_follows_a_moving_eye():
    H, W = 270, 480
    rng = np.random.default_rng(0)
    tex = (rng.random((H, W)) * 255).astype(np.uint8)
    tex = cv2.GaussianBlur(tex, (0, 0), 1.5)
    greys, truth = [], []
    for i in range(30):  # texture slides 2 px right, 1 px down per frame
        Mx = np.float32([[1, 0, 2 * i], [0, 1, i]])
        greys.append(cv2.warpAffine(tex, Mx, (W, H), borderMode=cv2.BORDER_REFLECT))
        truth.append((200 + 2 * i, 120 + i))
    dets = {0: [(200, 120, 10, 0.8)], 12: [(224, 132, 10, 0.8)], 24: [(248, 144, 10, 0.8)], 29: []}
    out = E.track_segment(greys, dets, H, 0.04 * H)
    errs = [math.hypot(out[i][0][0] - truth[i][0], out[i][0][1] - truth[i][1]) for i in range(30) if i in out]
    assert len(errs) >= 28 and max(errs) < 2.0


def test_tracker_rejects_a_jump():
    H, W = 270, 480
    tex = cv2.GaussianBlur((np.random.default_rng(1).random((H, W)) * 255).astype(np.uint8), (0, 0), 1.5)
    greys = [tex.copy() for _ in range(13)]
    dets = {0: [(200, 120, 10, 0.8)], 6: [(300, 40, 10, 0.9)], 12: [(200, 121, 10, 0.8)]}  # f6 is a false hit
    out = E.track_segment(greys, dets, H, 0.04 * H)
    assert all(abs(out[i][0][0] - 200) < 2 for i in range(13))


def test_keys_win_and_interpolate(tmp_path):
    p = tmp_path / "e.json"
    json.dump({"clip": "x", "fps": 60, "frames": {"5": [[0.9, 0.9, 0.01, 0.8]]},
               "keys": {"0": [[0.2, 0.3, 0.02]], "10": [[0.4, 0.3, 0.02]]}}, open(p, "w"))
    E._EYES.clear()
    x, y, r = E.eyes_at(str(p), 5)[0]
    assert abs(x - 0.3) < 1e-6 and abs(y - 0.3) < 1e-6
    assert E.eyes_at(str(p), 12) == []  # outside keys, no tracked frame within 2


def test_eye_glow_peaks_on_the_eyes_and_darkens_around(tmp_path):
    p = tmp_path / "e.json"
    json.dump({"clip": "x", "fps": 60, "frames": {"0": [[0.4, 0.4, 0.02, 0.8], [0.6, 0.4, 0.02, 0.8]]}}, open(p, "w"))
    E._EYES.clear()
    ctx = _ctx(H=540, W=960)
    L = E.eye_glow(1.0, {"eyes": str(p), "preset": "thor", "flicker": 0}, ctx)
    assert L.shape == (540, 960, 4)
    lum = L[..., :3].sum(2)
    assert lum[216, 384] > 2.0 and lum[216, 576] > 2.0  # white-hot cores
    assert lum[216, 384 + 80] > lum[300, 384 + 80]      # horizontal streak beats vertical spread
    assert 0.1 < L[216, 384, 3] <= 0.25                  # plate darkened about 20 %


def test_eye_recolor_turns_iris_green(tmp_path):
    p = tmp_path / "e.json"
    json.dump({"clip": "x", "fps": 60, "frames": {"0": [[0.5, 0.5, 0.05, 0.8]]}}, open(p, "w"))
    E._EYES.clear()
    plate = np.full((216, 384, 3), (60, 80, 120), np.uint8)  # brownish iris
    L = E.eye_recolor(1.0, {"eyes": str(p), "color": [40, 255, 170]}, _ctx(plate=plate))
    b, g, r = L[108, 192, :3]
    assert g > r and g > b and L[108, 192, 3] > 0.9
