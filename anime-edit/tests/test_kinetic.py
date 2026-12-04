"""M3 tests: kinetic type sizes, timing, placement and kit elements (no video needed).
uv run --with pytest --with numpy --with "opencv-python-headless<5" --with pillow pytest -q tests/test_kinetic.py"""
import os, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import kinetic as K

W, H, FPS = 1920, 1080, 60


def ctx(gf, matte=None, plate=None):
    plate = plate if plate is not None else np.full((H, W, 3), 110, np.uint8)
    c = dict(W=W, H=H, fps=FPS, k=1.0, gf=gf, T=gf / FPS, plate=plate, matte=lambda: matte,
             rng=lambda s: np.random.default_rng(abs(hash((s, gf))) % 2 ** 32), words=[])
    return c


def test_fonts_present():
    for k in K.FONTS:
        assert os.path.exists(K.font_path(k)), k


def test_cap_height_exact():
    for font in ("black", "anton", "bebas", "oswald"):
        spr, info = K.text_sprite("HIT", font, 151, stroke=0, shadow=0)
        assert abs(info["cap_h"] - 151) <= 151 * 0.03, (font, info["cap_h"])


def test_fit_rules():
    main = 0.14 * H
    # short word grows toward 30% W but a hero never shrinks
    assert K._fit_cap("NAH", "black", main, W, H, (.30, .70), main, .60 * H) >= main
    assert K._fit_cap("WIN", "black", .28 * H, W, H, (.30, .70), main, .60 * H) >= .28 * H - 1
    # long word keeps the 14% floor while it fits in 92% of W
    c = K._fit_cap("STRONGEST", "black", main, W, H, (.30, .70), main, .60 * H)
    assert c >= main * 0.99


def test_appears_on_onset_or_one_before():
    e = dict(type="kinetic", preset="lyric_slam", z="over", words=[dict(w="WIN", t=1.0, role="hero")])
    c = ctx(0)
    c["cache"] = {}
    fa = K.frame_of(1.0, FPS)
    assert K.layer_kinetic((fa - 2) / FPS, e, dict(c, gf=fa - 2)) is None or \
        K.layer_kinetic((fa - 2) / FPS, e, dict(c, gf=fa - 2))[..., 3].max() == 0
    lay = K.layer_kinetic((fa - 1) / FPS, e, dict(c, gf=fa - 1))
    assert lay is not None and lay[..., 3].max() > 0.9


def test_place_avoids_face_and_goes_behind():
    m = np.zeros((H, W), np.float32)
    m[200:1080, 700:1250] = 1.0
    faces = [(820, 220, 300, 300)]
    cx, cy = K.place_box(600, 200, W, H, None, faces, "front")
    assert K._box_overlap((int(cx - 300), int(cy - 100), 600, 200), faces) == 0
    cx, cy = K.place_box(500, 160, W, H, m, faces, "negative")
    assert not (700 < cx < 1250)


def test_every_preset_and_kit_element_draws():
    for p in K.PRESETS:
        e = dict(type="kinetic", preset=p, z="over", t0=0, t1=4, words=K.demo_words(p))
        c = ctx(0)
        c["cache"] = {}
        hit = False
        for gf in range(0, 240, 20):
            lay = K.layer_kinetic(gf / FPS, e, dict(c, gf=gf, T=gf / FPS))
            hit |= lay is not None and lay[..., 3].max() > 0.5
        assert hit, p
    for el in ("title_bar", "pill", "arrow", "ring", "badge", "stamp", "title_pair", "watermark_flicker",
               "credit_outro"):
        e = dict(type="kit", el=el, t0=0, t1=2, x=.5, y=.5)
        c = ctx(30)
        c["cache"] = {}
        lay = K.layer_kit(1.0, e, c)
        assert lay is not None and lay[..., 3].max() > 0.2, el


def test_layers_contract():
    assert set(K.LAYERS) == {"kinetic", "kit"}
    c = ctx(60)
    c["cache"] = {}
    lay = K.layer_kit(1.0, dict(type="kit", el="pill", t0=0, t1=2), c)
    assert lay.dtype == np.float32 and lay.shape == (H, W, 4)
    assert (lay[..., :3] <= lay[..., 3:4] + 1e-4).all()   # premultiplied


def _centroid(lay):
    a = lay[..., 3]
    ys, xs = np.where(a > 0.3)
    return xs.mean(), ys.mean()


def test_kinetic_side_moves_and_changes_spot_on_cut():
    """owner: "I still don't like how static the placement of the text is" """
    m = np.zeros((H, W), np.float32)
    m[150:1080, 760:1160] = 1.0                      # subject in the middle
    e = dict(type="kinetic", preset="kinetic_side", z="over", t0=0, t1=3,
             words=[dict(w="nah", t=0.2, t1=0.5, role="filler"), dict(w="win", t=0.5, t1=2.5, role="hero")])
    cache = {}
    plate_a = np.full((H, W, 3), 110, np.uint8)
    plate_a[:, :W // 2] = 40
    plate_b = plate_a[:, ::-1].copy()               # a hard cut: the picture flips
    fa = K.frame_of(0.5, FPS)

    def at(gf, plate):
        c = ctx(gf, m, plate)
        c["cache"] = cache
        return K.layer_kinetic(gf / FPS, e, c)

    first = at(K.frame_of(0.2, FPS) - 1, plate_a)    # on the appear frame, readable
    assert first is not None and first[..., 3].max() > 0.5
    l1, l2 = at(fa + 10, plate_a), at(fa + 50, plate_a)
    (x1, y1), (x2, y2) = _centroid(l1), _centroid(l2)
    assert abs(x2 - x1) + abs(y2 - y1) > 4             # drifts while it holds
    l3 = at(fa + 52, plate_b)                         # cut: new spot
    for _ in range(12):
        l3 = at(fa + 53 + _, plate_b)
    x3, y3 = _centroid(l3)
    assert abs(x3 - x2) + abs(y3 - y2) > 0.10 * W
    assert (l3[..., 3] * m).max() < 0.05 or (l3[..., 3] * m).sum() < 0.2 * l3[..., 3].sum()   # never on the subject
