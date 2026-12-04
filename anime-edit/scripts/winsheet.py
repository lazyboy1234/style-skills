# /// script
# dependencies = ["pillow","numpy"]
# ///
"""Labelled frame sheet of time windows in one or more sources.
uv run winsheet.py OUT.jpg --fps 4 --w 240 SRC:START:END[:LABEL] ...
"""
import argparse, subprocess, numpy as np
from PIL import Image, ImageDraw
ap=argparse.ArgumentParser(); ap.add_argument("out"); ap.add_argument("wins",nargs="+")
ap.add_argument("--fps",type=float,default=4); ap.add_argument("--w",type=int,default=240); ap.add_argument("--cols",type=int,default=8)
a=ap.parse_args(); tiles=[]
for spec in a.wins:
    p=spec.split(":"); src,s,e=p[0],float(p[1]),float(p[2]); lab=p[3] if len(p)>3 else src.split("/")[-1][:6]
    h=int(a.w*9/16)
    raw=subprocess.run(["ffmpeg","-nostdin","-v","error","-ss",str(s),"-i",src,"-t",str(e-s),"-vf",f"fps={a.fps},scale={a.w}:{h}","-f","rawvideo","-pix_fmt","rgb24","-"],capture_output=True).stdout
    n=len(raw)//(a.w*h*3)
    for i in range(n):
        im=Image.fromarray(np.frombuffer(raw,np.uint8,a.w*h*3,i*a.w*h*3).reshape(h,a.w,3))
        d=ImageDraw.Draw(im); d.rectangle([0,0,a.w,14],fill=(0,0,0)); d.text((2,1),f"{lab} {s+i/a.fps:.2f}",fill=(255,255,0)); tiles.append(im)
    # spacer row break
    while len(tiles)%a.cols: tiles.append(Image.new("RGB",(a.w,h),(40,0,40)))
h=tiles[0].height; rows=len(tiles)//a.cols
sheet=Image.new("RGB",(a.cols*a.w,rows*h))
for i,t in enumerate(tiles): sheet.paste(t,((i%a.cols)*a.w,(i//a.cols)*h))
sheet.save(a.out,quality=85); print(a.out,len(tiles))
