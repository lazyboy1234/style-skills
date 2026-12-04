"""Side-by-side proof sheet: reference frames on the top row, three.js frames below, same frame numbers, labelled.
usage: /usr/bin/python3 sbs.py out.jpg REF_VIDEO RENDER_DIR F1 F2 F3 ... [--w 480] [--ref-label v2] [--label three.js]"""
import subprocess, sys, tempfile
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
a = sys.argv[1:]; opt = lambda k, d: a[a.index(k) + 1] if k in a else d
out, vid, rdir = Path(a[0]), a[1], Path(a[2]); fr = [int(x) for x in a[3:] if x.isdigit()]
W = int(opt('--w', 480)); H = round(W * 16 / 9); rl, tl = opt('--ref-label', 'v2'), opt('--label', 'three.js')
try: font = ImageFont.truetype('/System/Library/Fonts/Helvetica.ttc', 22)
except Exception: font = ImageFont.load_default()
sheet = Image.new('RGB', (W * len(fr), H * 2 + 2), (0, 0, 0)); d = ImageDraw.Draw(sheet)
with tempfile.TemporaryDirectory() as td:
    for i, f in enumerate(fr):
        p = Path(td) / f'r{f}.png'
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', vid, '-vf', f'select=eq(n\\,{f})', '-vframes', '1', str(p)], check=True)
        for row, src in ((0, p), (1, rdir / f'f_{f:05d}.png')):
            im = Image.open(src).convert('RGB').resize((W, H), Image.LANCZOS); sheet.paste(im, (i * W, row * (H + 2)))
            lab = f'{rl if row == 0 else tl}  f{f}'; d.rectangle((i * W, row * (H + 2), i * W + 12 * len(lab) + 10, row * (H + 2) + 30), fill=(0, 0, 0))
            d.text((i * W + 6, row * (H + 2) + 4), lab, fill=(255, 255, 255), font=font)
sheet.save(out, quality=88); print(out, sheet.size)
