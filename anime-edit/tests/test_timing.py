# /// script
# dependencies = ["numpy", "librosa", "opencv-python-headless", "pytest"]
# ///
"""M2 timing tests (no beat_this, no footage needed):

  uv run --with numpy --with librosa --with opencv-python-headless --with pytest pytest -q tests/test_timing.py
"""
import os, sys
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import accents, cutplan, cutscan, synccheck  # noqa: E402

SR = 22050


def click_track(bpm=120.0, dur=12.0, t0=0.25, sr=SR):
    y = np.zeros(int(dur * sr))
    p = 60 / bpm
    t = t0
    kicks = []
    while t < dur - 0.3:
        i = int(t * sr); n = int(0.12 * sr)
        env = np.exp(-np.arange(n) / (0.03 * sr))
        y[i:i + n] += 0.8 * env * np.sin(2 * np.pi * 55 * np.arange(n) / sr)
        y[i:i + 200] += 0.3 * np.random.default_rng(int(t * 1000)).standard_normal(200)  # click
        kicks.append(t); t += p
    return y, kicks


def test_fit_grid_from_quantised_beats():
    p, t0 = 0.50668, 0.4748
    true = t0 + p * np.arange(74)
    q = np.round(true / 0.02) * 0.02          # beat_this quantises to 20 ms
    fp, ft0, _ = accents.fit_grid(q)
    assert abs(60 / fp - 60 / p) < 0.05
    assert abs(ft0 - t0) < 0.006


def test_kick_attacks_land_on_clicks():
    y, kicks = click_track()
    hop = 256; hop_s = hop / SR
    env = accents.onset_env(y, SR, hop, band=(30, 150), n_fft=2048)
    kp = accents.peaks(env, hop_s, min_gap_s=0.18, k=2.5, rel=0.45)
    lp = accents.lowpass(y, SR, 150)
    e, eh, eo = accents.envelope(lp, SR, win_s=0.016)
    att = np.array([accents.attack_of(i * hop_s, e, eh, eo) for i in kp])
    d = np.array([np.min(np.abs(att - k)) for k in kicks])
    assert (d < 0.012).mean() > 0.9, d


def test_tempo_check_rejects_four_thirds():
    y, kicks = click_track(bpm=96.0, dur=20.0)
    hop = 256; hop_s = hop / SR
    env = accents.onset_env(y, SR, hop, band=(30, 150))
    tc = accents.tempo_check(60 / 128.0, kicks, env, hop_s, 20.0)   # a grid that wrongly says 128 = 96 * 4/3
    assert tc["warning"] and abs(tc["bpm"] - 96.0) < 1.0, tc


def test_cut_frames_never_late():
    acc = {"period": 0.5, "start": 0.0, "beats": list(np.arange(0, 10, 0.5)), "downbeats": list(np.arange(0, 10, 2.0)),
           "sections": [{"t": 0, "label": "verse"}, {"t": 6.0, "label": "drop"}], "drop": 6.0,
           "accents": [{"t": b + 0.003, "attack": b + 0.003, "kind": "kick", "kinds": ["kick"], "w": 4} for b in np.arange(0, 10, 0.5)]
                      + [{"t": 6.0, "attack": 6.0, "kind": "drop", "kinds": ["drop"], "w": 5}]}
    plan = cutplan.Plan(acc, 60, 0.0, 1)
    draft = {"shots": [{"want": "4b"}, {"want": "4b"}, {"want": "2b"}, {"role": "stutter"}, {"role": "stutter"},
                       {"role": "impact", "want": "2b"}, {"want": "2b"}]}
    cuts, ca = cutplan.plan_cuts(draft, plan, cutplan.parse_pace(None), None, print)
    assert cuts == sorted(cuts) and len(cuts) == 8
    for f, a in zip(cuts[1:-1], ca[1:-1]):
        af = cutplan.frame_of(a["attack"], 60)
        assert -2 <= f - af <= 0, (f, af)
    # the burst ends ON the drop and stutters are 8-15 frames
    assert cuts[5] == cutplan.frame_of(6.0, 60) - 1
    assert all(8 <= cuts[k + 1] - cuts[k] <= 15 for k in (3, 4))


def test_synccheck_classifies_late():
    res = synccheck.classify_cuts([99, 100, 103, 160], [100, 200], lead_max=2, late_window=6)
    assert [v for _, v in res] == ["hit", "hit", "late", "off"]
    assert res[0][0] == -1 and res[2][0] == 3


def test_cutscan_separates_flash_from_cut():
    rng = np.random.default_rng(0)
    a = (rng.random((90, 160, 3)) * 120).astype(np.uint8)
    b = (rng.random((90, 160, 3)) * 120 + 120).astype(np.uint8)
    white = np.full_like(a, 255)
    fr = np.stack([a] * 10 + [white] * 2 + [a] * 10 + [b] * 10)
    r = cutscan.scan("synthetic", fps=60, punches=False, fr=fr)
    assert [f["frame"] for f in r["flashes"]] == [10]
    assert [c["frame"] for c in r["cuts"]] == [22]
