# /// script
# dependencies = ["numpy", "opencv-python-headless"]
# ///
"""cutscan v4: list the CUTS, FLASHES and PUNCHES in a video, separately.

  uv run --with numpy --with opencv-python-headless scripts/cutscan.py VIDEO [--start S --end E]
         [--thr 0.35] [--fps F] [--json out.json] [--no-punches]

  cuts     hard picture changes (also ones hidden inside a source pick). Score = 0.5*histogram distance +
           0.5*normalised mean abs difference at 160x90; a cut is a local peak above --thr whose new picture
           does NOT return to the old one within 4 frames.
  flashes  a luma/colour spike (white, red, black or inverted frames) that returns to the previous picture
           within 4 frames: {"t", "frame", "frames", "peak"} (peak = mean luma change). Flashes are not cuts,
           so synccheck counts them apart and flashes can run at full strength again.
  punches  big geometric motion with an unchanged histogram (zoom punch, shake, whip on the same shot):
           median Farneback flow > 2.2 px at 160x90 and histogram distance < 0.12.

JSON (v4): {"video", "fps", "start", "cuts": [{"t","frame","score"}], "flashes": [...], "punches": [...]}.
Times are file seconds (start included); "frame" is the frame index in the file. Import: `scan(video, ...)`.
"""
import argparse, json, subprocess
import numpy as np
import cv2

W, H = 160, 90


def probe_fps(video):
    r = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries",
                                 "stream=r_frame_rate", "-of", "csv=p=0", video]).decode().strip()
    a, b = r.split("/") if "/" in r else (r, 1)
    return float(a) / float(b)


def frames(video, start=0.0, end=None, w=W, h=H):
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{start:.4f}"] + (["-t", f"{end - start:.4f}"] if end else []) + \
          ["-i", video, "-vf", f"scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3)


def hist(f):
    h = cv2.calcHist([f], [0, 1, 2], None, [8, 8, 8], [0, 256] * 3).ravel()
    return h / h.sum()


def pair_score(p, q, hp=None, hq=None):
    hp = hist(p) if hp is None else hp; hq = hist(q) if hq is None else hq
    hd = 0.5 * np.abs(hp - hq).sum()
    md = np.abs(p.astype(np.float32) - q.astype(np.float32)).mean() / 80
    return 0.5 * hd + 0.5 * min(md, 1.5), hd


def scan(video, start=0.0, end=None, thr=0.35, fps=None, punches=True, fr=None):
    fps = fps or probe_fps(video)
    fr = frames(video, start, end) if fr is None else fr
    n = len(fr)
    hs = [hist(f) for f in fr]
    luma = fr.astype(np.float32).mean(axis=(1, 2, 3))
    sc, hd = np.zeros(n), np.zeros(n)
    for i in range(1, n):
        sc[i], hd[i] = pair_score(fr[i - 1], fr[i], hs[i - 1], hs[i])
    cuts, flashes, used = [], [], set()
    for i in range(1, n):
        if i in used or sc[i] <= thr or sc[i] < sc[max(0, i - 2):i + 3].max():
            continue
        # does the picture come back within 4 frames? then it is a flash, not a cut
        back = None
        for k in range(1, 5):
            if i + k < n and pair_score(fr[i - 1], fr[i + k], hs[i - 1], hs[i + k])[0] < 0.5 * thr:
                back = k; break
        if back:
            flashes.append({"t": round(start + i / fps, 4), "frame": i, "frames": back,
                            "peak": round(float(luma[i:i + back].mean() - luma[i - 1]), 1)})
            used.update(range(i, i + back + 1))
        else:
            cuts.append({"t": round(start + i / fps, 4), "frame": i, "score": round(float(sc[i]), 3)})
    pun = []
    if punches:
        g = [cv2.cvtColor(f, cv2.COLOR_RGB2GRAY) for f in fr]
        cutf = {c["frame"] for c in cuts}
        run = None
        for i in range(1, n):
            if i in cutf or i in used:
                run = None; continue
            fl = cv2.calcOpticalFlowFarneback(g[i - 1], g[i], None, 0.5, 3, 15, 3, 5, 1.2, 0)
            m = float(np.median(np.hypot(fl[..., 0], fl[..., 1])))
            if m > 2.2 and hd[i] < 0.12:
                if run and i - run["frame"] - run["frames"] <= 1:
                    run["frames"] += 1; run["flow"] = max(run["flow"], round(m, 2))
                else:
                    run = {"t": round(start + i / fps, 4), "frame": i, "frames": 1, "flow": round(m, 2)}
                    pun.append(run)
            else:
                run = None
    return {"video": video, "fps": fps, "start": start, "cuts": cuts, "flashes": flashes, "punches": pun}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video"); ap.add_argument("--start", type=float, default=0); ap.add_argument("--end", type=float)
    ap.add_argument("--thr", type=float, default=0.35); ap.add_argument("--fps", type=float); ap.add_argument("--json")
    ap.add_argument("--no-punches", action="store_true")
    a = ap.parse_args()
    r = scan(a.video, a.start, a.end, a.thr, a.fps, not a.no_punches)
    for c in r["cuts"]:
        print(f"cut    {c['t']:8.3f}  frame {c['frame']:5d}  score {c['score']:.2f}")
    for f in r["flashes"]:
        print(f"flash  {f['t']:8.3f}  frame {f['frame']:5d}  {f['frames']} frames  luma {f['peak']:+.0f}")
    for p in r["punches"]:
        print(f"punch  {p['t']:8.3f}  frame {p['frame']:5d}  {p['frames']} frames  flow {p['flow']}")
    print(f"cutscan: {len(r['cuts'])} cuts, {len(r['flashes'])} flashes, {len(r['punches'])} punches")
    if a.json:
        json.dump(r, open(a.json, "w"), indent=1)


if __name__ == "__main__":
    main()
