# /// script
# requires-python = ">=3.10"
# dependencies = ["pillow"]
# ///
"""Frame sheet of a rendered edit, for looking at it yourself.

uv run sheet.py OUT.mp4 -o sheet.jpg [--every 0.5 | --at cuts | --at hits] [--cols 10] [--w 216]

--every N  : a frame every N seconds (default 0.5)
--at cuts  : the first frame after every cut (needs OUT.manifest.json)
--at hits  : the frame of every SFX hit and the frame 2 frames later
Tiles keep the video's aspect; each is labelled with its time, and CUT / HIT marks
when it sits within 1 frame of one. Temp frames are deleted.
"""
import argparse, json, os, subprocess, tempfile, shutil
from PIL import Image, ImageDraw, ImageFont


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--every", type=float, default=0.5)
    ap.add_argument("--at", choices=["cuts", "hits"])
    ap.add_argument("--cols", type=int, default=10)
    ap.add_argument("--w", type=int, default=216)
    a = ap.parse_args()
    p = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                   "stream=width,height:format=duration", "-of", "json", a.video],
                                  capture_output=True, text=True, check=True).stdout)
    W, H = p["streams"][0]["width"], p["streams"][0]["height"]
    dur = float(p["format"]["duration"])
    mp = os.path.splitext(a.video)[0] + ".manifest.json"
    man = json.load(open(mp)) if os.path.exists(mp) else {"cuts": [], "hits": [], "fps": 60}
    fps = man.get("fps", 60)
    cuts = [0.0] + man["cuts"]; hits = [h["t"] for h in man["hits"]]
    if a.at == "cuts":
        ts = [c + 1.5 / fps for c in cuts]
    elif a.at == "hits":
        ts = sorted(set([h + 0.5 / fps for h in hits] + [h + 2.5 / fps for h in hits]))
    else:
        ts, t = [], 0.0
        while t < dur - 0.02:
            ts.append(t + 0.5 / fps); t += a.every
        ts.append(dur - 1.5 / fps)
    w = a.w; h = int(w * H / W)
    d = tempfile.mkdtemp(prefix="sheet_")
    try:
        F = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial Bold.ttf", 13)
    except Exception:
        F = ImageFont.load_default()
    rows = (len(ts) + a.cols - 1) // a.cols
    S = Image.new("RGB", (a.cols * w, rows * (h + 18)), (0, 0, 0))
    dr = ImageDraw.Draw(S)
    try:
        for i, t in enumerate(ts):
            f = os.path.join(d, f"{i:04d}.png")
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.4f}", "-i", a.video, "-frames:v", "1",
                            "-vf", f"scale={w}:{h}", f], check=True)
            x0, y0 = (i % a.cols) * w, (i // a.cols) * (h + 18)
            if os.path.exists(f):
                S.paste(Image.open(f).convert("RGB"), (x0, y0 + 18))
            tag = ""
            if any(abs(t - c) <= 2 / fps for c in cuts): tag += " CUT"
            if any(abs(t - x) <= 2 / fps for x in hits): tag += " HIT"
            dr.text((x0 + 3, y0 + 2), f"{t:5.2f}s{tag}", fill=(255, 230, 0), font=F)
    finally:
        shutil.rmtree(d, ignore_errors=True)
    S.save(a.out, quality=85)
    print(a.out, len(ts), "frames")


if __name__ == "__main__":
    main()
