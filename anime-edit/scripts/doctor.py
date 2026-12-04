#!/usr/bin/env python3
"""doctor.py - what works on this machine, and what the skill falls back to when it does not.

Usage
  python3 scripts/doctor.py                 # every check (each extra runs a 1-frame smoke test)
  python3 scripts/doctor.py core rife gl    # only these
  python3 scripts/doctor.py --json          # machine-readable

Each extra runs in its own `uv run --with ...` process, one at a time (no two models in memory
at once). Run `bash setup.sh --extras <names>` first; doctor never downloads big files itself
(imgutils/beat_this/transformers may fetch small model files on first use).
Levels (SKILL.md): Level 1 = core only; Level 2 = + matte, eyes, beats, ocr, gl;
Level 3 = + rife, depth, upscale, sam2 (Dell/CUDA optional).
"""
import json, os, shutil, subprocess, sys, tempfile, time
if any(a in ("-h", "--help") for a in sys.argv[1:]):
    print(__doc__); sys.exit(0)

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
CACHE = os.path.expanduser("~/.cache/anime-edit")
UV = shutil.which("uv") or os.path.expanduser("~/.local/bin/uv")
CORE = ["numpy", "opencv-python-headless", "pillow", "librosa", "soundfile", "scipy"]
DEPS = {
    "core": CORE,
    "matte": ["numpy", "opencv-python-headless", "onnxruntime"],
    "eyes": ["numpy", "pillow", "dghs-imgutils", "onnxruntime"],
    "beats": ["numpy", "soundfile", "soxr", "einops", "rotary-embedding-torch", "torch", "torchaudio",
              "beat_this @ git+https://github.com/CPJKU/beat_this"],
    "ocr": ["numpy", "opencv-python-headless", "rapidocr-onnxruntime"],
    "rife": ["numpy", "opencv-python-headless"],
    "depth": ["numpy", "pillow", "torch", "transformers"],
    "gl": ["numpy", "opencv-python-headless", "moderngl"],
    "upscale": ["numpy", "opencv-python-headless"],
    "sam2": ["numpy", "torch", "sam-2 @ git+https://github.com/facebookresearch/sam2"],
}
PYVER = {"ocr": "3.12", "depth": "3.12", "sam2": "3.11", "beats": "3.12"}
FALLBACK = {
    "core": "none: the skill needs ffmpeg, uv and the core Python libs",
    "matte": "text-behind and subject re-paste off; placement uses the empty region from saliency",
    "eyes": "eye glow from manual keys only (eyes json 'keys')",
    "beats": "librosa beat grid + tempo sanity check (rejects 4/3, 2x, 1/2)",
    "ocr": "capcheck measures our own caption boxes from the EDL, not the pixels",
    "rife": "frame blending (soft slow motion); or run fx_rife on the Dell",
    "depth": "flat eased push instead of 2.5D parallax",
    "gl": "numpy transitions in fx_blur / fxlib",
    "upscale": "Lanczos + unsharp",
    "sam2": "isnet-anime per frame + temporal median (fx_matte default)",
}
SMOKE = {
    "core": r"""
import numpy, cv2, PIL, librosa, soundfile, scipy, subprocess
f = subprocess.run(['ffmpeg','-hide_banner','-filters'],capture_output=True,text=True).stdout
have = [x for x in ('drawtext','minterpolate','zscale','libplacebo') if (' '+x+' ') in f]
print('cv2', cv2.__version__, 'librosa', librosa.__version__, 'ffmpeg filters:', ','.join(have) or 'basic')""",
    "matte": r"""
import os, numpy as np, onnxruntime as ort
p = next((x for x in (os.environ.get('ANIME_EDIT_ISNET',''), os.path.expanduser('~/.cache/anime-edit/models/isnet-anime.onnx'), os.path.expanduser('~/.u2net/isnet-anime.onnx')) if x and os.path.exists(x)), None)
assert p, 'isnet-anime.onnx not found: run bash setup.sh --extras matte'
s = ort.InferenceSession(p, providers=['CPUExecutionProvider'])
y = s.run(None, {s.get_inputs()[0].name: np.zeros((1,3,1024,1024),np.float32)})[0]
print('isnet-anime', y.shape, os.path.basename(p))""",
    "eyes": r"""
from PIL import Image
from imgutils.detect import detect_eyes, detect_faces
r = detect_faces(Image.new('RGB',(256,256),(200,180,170)))
print('imgutils detect_faces ok,', len(r), 'faces on a blank frame')""",
    "beats": r"""
import numpy as np, soundfile as sf, tempfile, os
from beat_this.inference import File2Beats
sr=22050; y=np.zeros(sr*6,np.float32)
for k in range(12): y[int(k*0.5*sr):int(k*0.5*sr)+800]+=np.random.default_rng(k).normal(0,0.6,800).astype(np.float32)*np.exp(-np.arange(800)/150)
p=os.path.join(tempfile.mkdtemp(),'c.wav'); sf.write(p,y,sr)
b,d = File2Beats(checkpoint_path='final0', device='cpu', dbn=False)(p)
print('beat_this final0:', len(b), 'beats on a 120 BPM click')""",
    "ocr": r"""
import numpy as np, cv2
from rapidocr_onnxruntime import RapidOCR
im = np.full((160,640,3),255,np.uint8); cv2.putText(im,'BODY ROCK',(20,110),cv2.FONT_HERSHEY_DUPLEX,3,(0,0,0),6)
r,_ = RapidOCR()(im); txt=' '.join(x[1] for x in (r or []))
assert 'BODY' in txt.upper(), txt
print('rapidocr read:', txt)""",
    "rife": r"""
import sys, os, subprocess, tempfile, numpy as np, cv2
sys.path.insert(0, os.environ['AE_SCRIPTS']); import fx_rife
b = fx_rife.find_rife(); assert b, 'rife-ncnn-vulkan not found'
d = tempfile.mkdtemp(); os.makedirs(d+'/i'); os.makedirs(d+'/o')
for i,x in enumerate((40,90)):
    im=np.zeros((128,128,3),np.uint8); cv2.circle(im,(x,64),20,(255,255,255),-1); cv2.imwrite(f'{d}/i/{i+1:08d}.png',im)
r = subprocess.run([b,'-i',d+'/i','-o',d+'/o','-m',os.path.join(os.path.dirname(b),'rife-v4.26'),'-n','3','-f','%08d.png'],capture_output=True,text=True)
mid = cv2.imread(sorted(os.listdir(d+'/o')) and d+'/o/'+sorted(os.listdir(d+'/o'))[1])
ys,xs = np.nonzero(mid[...,0]>128); print('rife v4.26 mid-frame ball x =', int(xs.mean()), '(expect ~65)', b)""",
    "depth": r"""
import torch, numpy as np
from PIL import Image
from transformers import pipeline
dev = 'mps' if torch.backends.mps.is_available() else ('cuda' if torch.cuda.is_available() else 'cpu')
p = pipeline('depth-estimation', model='depth-anything/Depth-Anything-V2-Small-hf', device=dev)
d = p(Image.new('RGB',(128,96),(120,90,60)))['predicted_depth']
print('Depth-Anything-V2-Small on', dev, tuple(d.shape))""",
    "gl": r"""
import sys, os, numpy as np
sys.path.insert(0, os.environ['AE_SCRIPTS']); import fx_gl
g = fx_gl.GL(); im = np.full((90,160,3),128,np.uint8); o = g.post(im)
n = len([f for d in fx_gl.SEARCH if os.path.isdir(d) for f in os.listdir(d) if f.endswith('.glsl')])
print('moderngl', g.ctx.info['GL_RENDERER'], '| post ok', o.shape, '|', n, 'transition shaders')""",
    "upscale": r"""
import sys, os, subprocess, tempfile, numpy as np, cv2
sys.path.insert(0, os.environ['AE_SCRIPTS']); import fx_upscale
b = fx_upscale.find_bin(); assert b, 'realesrgan-ncnn-vulkan not found'
d = tempfile.mkdtemp(); im=np.zeros((48,64,3),np.uint8); cv2.circle(im,(32,24),12,(0,200,255),2); cv2.imwrite(d+'/a.png',im)
r = subprocess.run([b,'-i',d+'/a.png','-o',d+'/b.png','-n','realesr-animevideov3','-s','2','-m',os.path.join(os.path.dirname(b),'models')],capture_output=True,text=True)
print('realesr-animevideov3 x2 ->', cv2.imread(d+'/b.png').shape)""",
    "sam2": r"""
import os, sam2, torch
from sam2.build_sam import build_sam2
ck = os.path.expanduser('~/.cache/anime-edit/models/sam2.1_hiera_small.pt'); assert os.path.exists(ck), 'checkpoint missing'
m = build_sam2('configs/sam2.1/sam2.1_hiera_s.yaml', ck, device='cpu')
print('SAM 2.1 hiera-small loaded,', sum(p.numel() for p in m.parameters())//10**6, 'M params')""",
}


def check(name):
    if name == "core" and not shutil.which("ffmpeg"):
        return False, "ffmpeg not on PATH", 0.0
    cmd = [UV, "run", "-q", "--no-project"] + (["--python", PYVER[name]] if name in PYVER else [])
    for d in DEPS[name]: cmd += ["--with", d]
    cmd += ["python", "-c", SMOKE[name]]
    env = dict(os.environ, AE_SCRIPTS=HERE, PYTORCH_ENABLE_MPS_FALLBACK="1")
    t = time.time()
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=900, env=env, cwd=tempfile.gettempdir())
    except subprocess.TimeoutExpired:
        return False, "timed out", time.time() - t
    out = (r.stdout.strip().splitlines() or [""])[-1]
    if r.returncode == 0: return True, out, time.time() - t
    err = [l for l in r.stderr.strip().splitlines() if l.strip()]
    return False, (err[-1] if err else "failed")[:160], time.time() - t


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    names = args or list(DEPS)
    fonts = len([f for f in os.listdir(os.path.join(ROOT, "assets", "fonts")) if f.lower().endswith((".ttf", ".otf"))]) \
        if os.path.isdir(os.path.join(ROOT, "assets", "fonts")) else 0
    rows = []
    for n in names:
        ok, msg, dt = check(n)
        rows.append({"extra": n, "ok": ok, "detail": msg, "s": round(dt, 1), "fallback": None if ok else FALLBACK[n]})
        if "--json" not in sys.argv:
            print(f"{n:8s} {'OK  ' if ok else 'MISS'} {dt:6.1f}s  {msg}" + ("" if ok else f"\n{'':8s}      fallback: {FALLBACK[n]}"), flush=True)
    if "--json" in sys.argv:
        print(json.dumps({"rows": rows, "fonts": fonts}, indent=1))
    else:
        print(f"fonts    {'OK  ' if fonts else 'MISS'}         {fonts} font files in assets/fonts")
        lvl = 1 if all(r["ok"] for r in rows if r["extra"] == "core") else 0
        have = {r["extra"] for r in rows if r["ok"]}
        if lvl and {"matte", "beats", "ocr", "gl"} <= have: lvl = 2
        if lvl == 2 and {"rife", "depth", "upscale"} <= have: lvl = 3
        print(f"capability level: {lvl}  ({sum(r['ok'] for r in rows)}/{len(rows)} OK)")
    sys.exit(0 if all(r["ok"] for r in rows) else 1)


if __name__ == "__main__":
    main()
