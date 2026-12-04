# /// script
# dependencies = ["numpy", "pillow"]
# ///
# labsheet.py VIDEO LABELS.json OUT.jpg [cols] [tile_w]: one labelled frame per (time, label)
import sys, json, subprocess, numpy as np
from PIL import Image, ImageDraw, ImageFont
if len(sys.argv) < 3 or sys.argv[1] in ("-h", "--help"):
    print("usage: labsheet.py VIDEO LABELS.json OUT.jpg [COLS] [THUMB_W]"); sys.exit(0)
v, lab, out = sys.argv[1:4]; cols = int(sys.argv[4]) if len(sys.argv) > 4 else 8; tw = int(sys.argv[5]) if len(sys.argv) > 5 else 200
L = json.load(open(lab)); th = int(tw * 16 / 9)
sheet = Image.new("RGB", (cols * tw, ((len(L) + cols - 1) // cols) * (th + 22)), (20, 20, 20))
d = ImageDraw.Draw(sheet); f = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial Bold.ttf", 15)
for i, (t, name) in enumerate(L):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.4f}", "-i", v, "-frames:v", "1", "-vf", f"scale={tw}:{th}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    if len(raw) == tw * th * 3:
        sheet.paste(Image.fromarray(np.frombuffer(raw, np.uint8).reshape(th, tw, 3)), ((i % cols) * tw, (i // cols) * (th + 22) + 22))
    d.text(((i % cols) * tw + 4, (i // cols) * (th + 22) + 3), f"{name} {t:.2f}", fill=(255, 230, 80), font=f)
sheet.save(out, quality=88); print(sheet.size)
