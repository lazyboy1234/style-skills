# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "opencv-python-headless", "librosa", "soundfile", "scipy", "pytest"]
# ///
"""Tests for the M6 reference-match tools.

Unit tests (fast, no footage):
  uv run --with pytest --with numpy --with opencv-python-headless --with librosa --with soundfile --with scipy \
      python -m pytest tests/test_refmatch.py -q

Done test (a) on real footage, read in place:
  uv run tests/test_refmatch.py fake  work/m6 G.mp4 R.mp4     # writes fake-ref.mp4 + truth.json
  uv run scripts/refmatch.py work/m6/fake-ref.mp4 --sources G.mp4 R.mp4 -o work/m6/refedl.json
  uv run tests/test_refmatch.py score work/m6/refedl.json work/m6/truth.json
The fake reference is a 6 s 60 fps edit with known in-points, crops, a slow push,
a grade, a text overlay and a white title card, so the score is exact.
"""
import json, os, subprocess, sys
import numpy as np, cv2

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))

# (source index, in seconds, frames, box at start, box at end, grade, text)
FAKE = [
    (0, 75.0, 90, (0, 0, 1, 1), (0, 0, 1, 1), None, None),
    (1, 39.33, 60, (0.10, 0.12, 0.10 + 1 / 1.3, 0.12 + 1 / 1.3), (0.10, 0.12, 0.10 + 1 / 1.3, 0.12 + 1 / 1.3), None, None),
    (0, 96.5, 120, (0.115, 0.065, 0.985, 0.935), (0.193, 0.093, 0.907, 0.807), None, "GOJO"),
    (-1, 0, 30, None, None, None, "THE STRONGEST"),
    (0, 5.0, 60, (0, 0, 1, 1), (0, 0, 1, 1), "punch", None),
]


def make_fake(outdir, srcs, W=1920, H=1080, fps=60):
    os.makedirs(outdir, exist_ok=True)
    out = os.path.join(outdir, "fake-ref.mp4"); truth = []
    pp = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
                           "-r", str(fps), "-i", "-", "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", out], stdin=subprocess.PIPE)
    f_out = 0
    for si, tin, n, b0, b1, grade, text in FAKE:
        if si < 0:
            for k in range(n):
                img = np.full((H, W, 3), 245, np.uint8)
                cv2.putText(img, text, (W // 2 - 620, H // 2 + 40), cv2.FONT_HERSHEY_DUPLEX, 4, (20, 20, 20), 10, cv2.LINE_AA)
                pp.stdin.write(img.tobytes()); truth.append({"f": f_out, "src": -1, "t": None}); f_out += 1
            continue
        cap = cv2.VideoCapture(srcs[si]); sf = cap.get(cv2.CAP_PROP_FPS)
        start = int(round(tin * sf)); cap.set(cv2.CAP_PROP_POS_FRAMES, start)
        for k in range(n):
            ok, img = cap.read()
            u = k / max(1, n - 1); e = u * u * (3 - 2 * u)
            bx = [b0[c] + (b1[c] - b0[c]) * e for c in range(4)]
            sh, sw = img.shape[:2]
            M = np.array([[(bx[2] - bx[0]) * sw / W, 0, bx[0] * sw], [0, (bx[3] - bx[1]) * sh / H, bx[1] * sh]], np.float32)
            o = cv2.warpAffine(img, M, (W, H), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REFLECT)
            if grade == "punch":
                o = np.clip((o.astype(np.float32) - 128) * 1.35 + 118, 0, 255).astype(np.uint8)
                hsv = cv2.cvtColor(o, cv2.COLOR_BGR2HSV); hsv[..., 1] = np.clip(hsv[..., 1] * 1.4, 0, 255).astype(np.uint8)
                o = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
            if text:
                cv2.putText(o, text, (120, H - 160), cv2.FONT_HERSHEY_DUPLEX, 6, (0, 0, 0), 30, cv2.LINE_AA)
                cv2.putText(o, text, (120, H - 160), cv2.FONT_HERSHEY_DUPLEX, 6, (255, 255, 255), 12, cv2.LINE_AA)
            pp.stdin.write(o.tobytes())
            truth.append({"f": f_out, "src": si, "t": round((start + k) / sf, 5), "box": [round(x, 4) for x in bx]}); f_out += 1
        cap.release()
    pp.stdin.close(); pp.wait()
    json.dump({"fps": fps, "frames": truth, "sources": [os.path.abspath(s) for s in srcs]}, open(os.path.join(outdir, "truth.json"), "w"))
    print("fake ref", out, f_out, "frames")
    return out


def score(edl_path, truth_path, src_fps=60.0):
    E = json.load(open(edl_path)); T = json.load(open(truth_path))
    ok = 0; ok_exact = 0; ok_draw = 0; box_err = []; caps = {}

    def grab(si, t):  # 240 px grey source frame, for the "same drawing" check (anime holds drawings 2-3 frames)
        cap = caps.setdefault(si, cv2.VideoCapture(T["sources"][si]))
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(round(t * src_fps))); okk, f = cap.read()
        return cv2.cvtColor(cv2.resize(f, (240, 135)), cv2.COLOR_BGR2GRAY).astype(np.float32) if okk else None
    for fr, tr in zip(E["frames"], T["frames"]):
        if tr["src"] < 0:
            ok += fr["src"] < 0; ok_exact += fr["src"] < 0; ok_draw += fr["src"] < 0; continue
        if fr["src"] == tr["src"] and fr["t"] is not None:
            d = abs(fr["t"] - tr["t"]) * src_fps
            ok += d <= 1.01; ok_exact += d <= 0.01
            if d <= 1.01: ok_draw += 1
            else:
                a, b = grab(tr["src"], tr["t"]), grab(fr["src"], fr["t"])
                ok_draw += a is not None and b is not None and np.abs(a - b).mean() < 1.5
            if fr.get("box"): box_err.append(np.abs(np.array(fr["box"]) - np.array(tr["box"])).max())
    n = len(T["frames"])
    truth_cuts = [i for i in range(1, n) if T["frames"][i]["src"] != T["frames"][i - 1]["src"] or
                  (T["frames"][i]["t"] or 0) - (T["frames"][i - 1]["t"] or 0) > 0.05]
    got_cuts = [int(round(s["ref_t0"] * E["fps"])) for s in E["shots"]] + [int(round(p["ref_t0"] * E["fps"])) for p in E["plates"]]
    got_cuts = sorted(c for c in got_cuts if c > 0)
    cut_ok = sum(1 for c in truth_cuts if any(abs(c - g) <= 1 for g in got_cuts))
    r = {"frames": n, "within_1f": round(ok / n, 4), "exact": round(ok_exact / n, 4), "within_1f_or_same_drawing": round(ok_draw / n, 4),
         "cuts_truth": len(truth_cuts), "cuts_found_within_1f": cut_ok, "cuts_reported": len(got_cuts),
         "box_err_max_median": round(float(np.median(box_err)), 4) if box_err else None,
         "box_err_max_p90": round(float(np.percentile(box_err, 90)), 4) if box_err else None}
    print(json.dumps(r)); return r


# ---------------- unit tests ----------------
def test_feat_unit_norm_and_shift_sensitive():
    import refmatch
    rng = np.random.default_rng(0); a = (rng.random((108, 192)) * 255).astype(np.uint8)
    a = cv2.GaussianBlur(a, (0, 0), 6)
    fa = refmatch.feat(a)
    assert abs(np.linalg.norm(fa) - 1) < 1e-3
    assert fa @ refmatch.feat(a) > 0.999
    assert fa @ refmatch.feat(np.roll(a, 40, axis=1)) < 0.9


def test_crop_cands_inside_frame():
    import refmatch
    for ar in (16 / 9, 9 / 16, 0.9):
        for b in refmatch.crop_cands(ar):
            assert 0 <= b[0] < b[2] <= 1 and 0 <= b[1] < b[3] <= 1


def test_ecc_recovers_crop():
    import refmatch
    rng = np.random.default_rng(1)
    src = cv2.GaussianBlur((rng.random((270, 480)) * 255).astype(np.uint8), (0, 0), 3)
    box = (0.1, 0.12, 0.1 + 1 / 1.3, 0.12 + 1 / 1.3)
    ref = cv2.resize(refmatch.crop(src, box), (480, 270), interpolation=cv2.INTER_LINEAR)
    got = refmatch.ecc_box(ref, src, (0.08, 0.1, 0.08 + 1 / 1.25, 0.1 + 1 / 1.25))
    assert got is not None and max(abs(g - b) for g, b in zip(got, box)) < 0.02


def test_song_align_synthetic(tmp_path):
    import refmatch, soundfile as sf
    sr = 22050; rng = np.random.default_rng(2)
    song = np.zeros(sr * 8, np.float32)
    for t in np.cumsum(rng.uniform(0.2, 0.6, 30)):
        i = int(t * sr)
        if i < len(song) - 2000: song[i:i + 2000] += np.sin(np.arange(2000) * rng.uniform(0.05, 0.4)) * np.exp(-np.arange(2000) / 400)
    ref = song[int(2.5 * sr):int(6.5 * sr)]
    sf.write(tmp_path / "song.wav", song, sr); sf.write(tmp_path / "ref.wav", ref, sr)
    st, _ = refmatch.song_align(str(tmp_path / "ref.wav"), str(tmp_path / "song.wav"))
    assert abs(st - 2.5) < 0.03


def test_refmeasure_cut_scan_synthetic():
    import refmeasure
    a = np.zeros((14, 90, 160, 3), np.uint8); a[8:] = 200; a[2] = 255  # cut at 8, flash at 2 (returns)
    cuts, flashes = refmeasure.cuts_and_flashes(a, 60.0)
    assert cuts == [8] and flashes == [2]


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "fake":
        make_fake(sys.argv[2], sys.argv[3:])
    elif len(sys.argv) >= 2 and sys.argv[1] == "score":
        score(sys.argv[2], sys.argv[3])
    else:
        print(__doc__)
