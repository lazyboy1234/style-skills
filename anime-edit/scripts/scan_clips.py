# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "opencv-python-headless<5", "onnxruntime", "pillow"]
# ///
"""Scan a folder of clips for the frames an edit is built on.

uv run scan_clips.py CLIPS_DIR -o clips.json [--sheet clips_sheet.jpg]

Per clip: duration, fps, size, mean brightness, sharpness (Laplacian variance at
480 px wide, higher = sharper), and per-frame events:
  flash  = brightness jumps >= 0.12 in one frame (white or colour flash, beam, burst)
  impact = top motion peaks (frame-to-frame change), the frames a hit SFX sits on
  best   = the sharpest frame with high contrast (open the edit on the best one)
Times are in seconds from the clip start, so EDL "in" = event_t - offset_in_shot.
--sheet writes one row per clip (6 frames incl. best and first impact) to eyeball.
Subject track (shots.py models, --model anime|general, --no-subject to skip): every 0.25 s the shot
size (ECU/CU/MED/WIDE/EWIDE/FX) and the eye point [x, y] as source fractions, plus "sizes" (share of
the clip per size). The EDL generator reads the track to set "subject" and "place" (see SKILL.md,
Artistry). The sheet draws the eye point (red) and the size on each tile.
"""
import sys
import argparse, json, os, subprocess
import numpy as np, cv2


def frames(path, w=320):
    p = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height,r_frame_rate:format=duration", "-of", "json", path],
                       capture_output=True, text=True, check=True)
    j = json.loads(p.stdout)
    st = j["streams"][0]
    W, H = st["width"], st["height"]
    num, den = map(int, st["r_frame_rate"].split("/"))
    fps = num / den
    h = int(round(H * w / W / 2) * 2)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vf", f"scale={w}:{h}", "-f", "rawvideo",
                          "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    arr = np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3)
    return arr, fps, (W, H), float(j["format"]["duration"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("clips")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--sheet")
    ap.add_argument("--model", default="anime", choices=["anime", "general"])
    ap.add_argument("--no-subject", action="store_true")
    a = ap.parse_args()
    subj = None
    if not a.no_subject:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import shots as _shots
        subj = _shots.Subject(a.model)
    files = sorted(f for f in os.listdir(a.clips) if f.lower().endswith((".mp4", ".mov", ".mkv", ".webm")))
    res, rows = [], []
    for f in files:
        path = os.path.join(a.clips, f)
        arr, fps, size, dur = frames(path)
        g = arr.astype(np.float32).mean(axis=3) / 255.0
        luma = g.mean(axis=(1, 2))
        diff = np.r_[0, np.abs(np.diff(g, axis=0)).mean(axis=(1, 2))]
        sharp = np.array([cv2.Laplacian((x * 255).astype(np.uint8), cv2.CV_32F).var() for x in g])
        contrast = g.std(axis=(1, 2))
        flashes = [round(i / fps, 3) for i in range(1, len(luma)) if luma[i] - luma[i - 1] >= 0.12]
        order = np.argsort(-diff)
        impacts = []
        for i in order:
            if diff[i] < max(0.04, np.median(diff) * 3):
                break
            if all(abs(i - j) > fps * 0.25 for j in impacts):
                impacts.append(int(i))
            if len(impacts) >= 4:
                break
        score = sharp / (sharp.max() + 1e-9) + contrast / (contrast.max() + 1e-9)
        best = int(np.argmax(score))
        r = {"file": path, "name": f, "dur": round(dur, 3), "fps": round(fps, 3), "size": size,
             "frames": len(arr), "mean_luma": round(float(luma.mean()), 3),
             "sharpness": round(float(np.median(sharp)), 1),
             "best_t": round(best / fps, 3), "impacts_t": sorted(round(i / fps, 3) for i in impacts),
             "flashes_t": flashes[:12], "motion_mean": round(float(diff.mean()), 4)}
        cd = subprocess.run(["ffmpeg", "-hide_banner", "-i", path, "-vf", "cropdetect=limit=0.07:round=2:reset=0",
                             "-f", "null", "-"], capture_output=True, text=True).stderr
        import re
        m = re.findall(r"crop=(\d+):(\d+):(\d+):(\d+)", cd)
        if m and (int(m[-1][0]) < size[0] - 8 or int(m[-1][1]) < size[1] - 8):
            r["bars_crop"] = "crop=" + ":".join(m[-1])  # letterbox / pillarbox; render_edl autocrops it
        track = []
        if subj is not None:
            full = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vf", "fps=4,scale=640:-2", "-f", "rawvideo",
                                   "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
            fh = int(round(size[1] * 640 / size[0] / 2) * 2)
            fr = np.frombuffer(full, np.uint8).reshape(-1, fh, 640, 3)
            for j, im in enumerate(fr):
                m = subj.mask(im); fc = subj.faces(im)
                sz, area, _ = _shots.classify(m, fc, 640, fh)
                e = _shots.eye_point(m, fc, 640, fh)
                track.append([round(j / 4, 2), None if e is None else round(e[0], 3), None if e is None else round(e[1], 3),
                              sz, round(area, 3)])
            r["track"] = track
            cnt = {}
            for t in track:
                cnt[t[3]] = cnt.get(t[3], 0) + 1
            r["sizes"] = {k: round(v / len(track), 2) for k, v in sorted(cnt.items(), key=lambda kv: -kv[1])}
        res.append(r)
        print(f"{f:24s} {r.get('sizes', '')}")
        print(f"{f:24s} {dur:5.2f}s sharp {r['sharpness']:7.1f} luma {r['mean_luma']:.2f} "
              f"best {r['best_t']:.2f} impacts {r['impacts_t']} flashes {r['flashes_t'][:4]}"
              f"{'  BARS ' + r['bars_crop'] if 'bars_crop' in r else ''}")
        if a.sheet:
            idx = sorted(set([0, best, len(arr) - 1] + impacts[:1] + list(np.linspace(0, len(arr) - 1, 6).astype(int))))
            idx = idx[:6] + [idx[-1]] * (6 - len(idx[:6]))
            tiles = []
            for i in idx:
                t = arr[i].copy()
                lab_sz = ""
                if track:
                    tr = min(track, key=lambda q: abs(q[0] - i / fps))
                    lab_sz = " " + tr[3]
                    if tr[1] is not None:
                        cv2.circle(t, (int(tr[1] * t.shape[1]), int(tr[2] * t.shape[0])), 5, (255, 30, 30), -1)
                cv2.putText(t, f"{i / fps:.2f}{' BEST' if i == best else ''}{' HIT' if i in impacts else ''}{lab_sz}",
                            (4, 14), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 0), 1)
                tiles.append(t)
            row = np.concatenate(tiles, axis=1)
            lab = np.zeros((18, row.shape[1], 3), np.uint8)
            cv2.putText(lab, f, (4, 13), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1)
            rows.append(np.concatenate([lab, row], axis=0))
    json.dump(res, open(a.out, "w"), indent=1)
    if a.sheet and rows:
        wmax = max(r.shape[1] for r in rows)
        rows = [np.pad(r, ((0, 0), (0, wmax - r.shape[1]), (0, 0))) for r in rows]
        cv2.imwrite(a.sheet, cv2.cvtColor(np.concatenate(rows, axis=0), cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 80])
        print("sheet:", a.sheet)


if __name__ == "__main__":
    main()
