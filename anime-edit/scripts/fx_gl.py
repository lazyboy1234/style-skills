# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "opencv-python-headless", "moderngl"]
# ///
"""fx_gl.py - GPU transitions (467 gl-transitions) and a post pass (bloom, chromatic
aberration, grain, vignette) through moderngl, headless (GL 4.1 on Metal, or EGL/GL on Linux).

Usage
  uv run scripts/fx_gl.py list                                  # shaders setup.sh fetched
  uv run scripts/fx_gl.py transition CrossZoom A.png B.png --frames 12 -o out_dir/ [--mp4 t.mp4]
  uv run scripts/fx_gl.py transition DirectionalWarp a.mp4@3.20 b.mp4@10.0 --frames 10 --mp4 t.mp4
        (clip@seconds: A is read ending at that time, B starting at it)
  uv run scripts/fx_gl.py post in.mp4 out.mp4 [--bloom 0.55 --thresh 0.80 --ca 1.5 --grain 0.03 --vignette 0.55]

Shaders: NAME resolves to ~/.cache/anime-edit/gl-transitions/transitions/NAME.glsl (setup.sh
--extras gl clones github.com/gl-transitions/gl-transitions, MIT per file; check each header),
then the repo dev copies, or a .glsl path. Uniform defaults live in comments
("uniform float strength; // = 0.4"): they are parsed, or the shader renders black.
Good picks for anime edits: CrossZoom (zoom-blur whip), DirectionalWarp, GlowDissolve,
LinearBlur, Swirl, GlitchMemories, directional-easing, morph, ZoomInCircles.
Plug-in contract: EFFECTS["gl_post"] (bloom/ca/grain per frame inside render_edl; params
bloom, thresh, ca, grain, vignette, dur). Falls back to the input frame when moderngl is
missing, so an EDL never breaks.
"""
import argparse, glob, os, re, subprocess, sys
import numpy as np, cv2

HERE = os.path.dirname(os.path.abspath(__file__))
SEARCH = [os.path.expanduser("~/.cache/anime-edit/gl-transitions/transitions"),
          os.path.join(HERE, "..", "assets", "glsl"), os.path.join(HERE, "..", "work", "toolkit", "glsl", "dl")]
VS = "#version 330\nin vec2 p; out vec2 uv; void main(){uv=p*0.5+0.5; gl_Position=vec4(p,0,1);}"
POST = """#version 330
in vec2 uv; out vec4 o; uniform sampler2D img; uniform vec2 res; uniform float t;
uniform float bloom; uniform float thresh; uniform float ca; uniform float grain; uniform float vig;
float h(vec2 p){return fract(sin(dot(p,vec2(12.9898,78.233)))*43758.5453);}
vec3 bright(vec2 u){vec3 c=texture(img,u).rgb; float l=dot(c,vec3(.299,.587,.114)); return c*smoothstep(thresh,1.,l);}
void main(){
  vec2 d=uv-.5; float r=length(d);
  float k=0.004*ca*r*r*4.;
  vec3 c=vec3(texture(img,uv-d*k).r, texture(img,uv).g, texture(img,uv+d*k).b);
  vec3 g=vec3(0.);
  for(int i=0;i<64;i++){float a=float(i)*2.39996; float rr=sqrt(float(i)/64.);
    for(int s=1;s<=3;s++){vec2 off=vec2(cos(a),sin(a))*rr*float(s*s)*12./res; g+=bright(uv+off)/float(s);} }
  c+=g/64.*bloom;
  c*=1.-vig*pow(r*1.35,2.5);
  c+=(h(uv*res+t)-.5)*grain*2.;
  o=vec4(c,1.);
}"""


class GL:
    def __init__(self):
        import moderngl
        self.mgl = moderngl
        try:
            self.ctx = moderngl.create_standalone_context(require=330)
        except Exception:
            self.ctx = moderngl.create_standalone_context(require=330, backend="egl")
        self.quad = self.ctx.buffer(np.array([-1, -1, 1, -1, -1, 1, 1, 1], "f4").tobytes())
        self.progs = {}

    def tex(self, bgr):
        rgba = cv2.cvtColor(np.ascontiguousarray(bgr[::-1]), cv2.COLOR_BGR2RGBA)
        t = self.ctx.texture((bgr.shape[1], bgr.shape[0]), 4, rgba.tobytes())
        t.filter = (self.mgl.LINEAR, self.mgl.LINEAR); t.repeat_x = t.repeat_y = False
        return t

    def run(self, key, fs, size, texs, uniforms):
        if key not in self.progs:
            p = self.ctx.program(vertex_shader=VS, fragment_shader=fs)
            self.progs[key] = (p, self.ctx.vertex_array(p, [(self.quad, "2f", "p")]))
        prog, vao = self.progs[key]
        fbo = self.ctx.simple_framebuffer(size); fbo.use()
        for i, (name, t) in enumerate(texs):
            t.use(i)
            if name in prog: prog[name] = i
        for k, v in uniforms.items():
            if k in prog: prog[k] = v
        vao.render(self.mgl.TRIANGLE_STRIP)
        out = np.frombuffer(fbo.read(components=3), np.uint8).reshape(size[1], size[0], 3)[::-1]
        fbo.release()
        for _, t in texs: t.release()
        return cv2.cvtColor(out, cv2.COLOR_RGB2BGR)

    def post(self, bgr, bloom=0.55, thresh=0.80, ca=1.5, grain=0.03, vig=0.55, t=0.0):
        size = (bgr.shape[1], bgr.shape[0])
        return self.run("post", POST, size, [("img", self.tex(bgr))],
                        {"res": size, "t": float(t), "bloom": bloom, "thresh": thresh, "ca": ca, "grain": grain, "vig": vig})

    def transition(self, glsl_path, a, b, p):
        body = open(glsl_path).read()
        fs = ("#version 330\nin vec2 uv; out vec4 o; uniform sampler2D from, to; uniform float progress; uniform float ratio;\n"
              "vec4 getFromColor(vec2 u){return texture(from,u);} vec4 getToColor(vec2 u){return texture(to,u);}\n"
              + body + "\nvoid main(){o=transition(uv);}")
        size = (a.shape[1], a.shape[0])
        return self.run(glsl_path, fs, size, [("from", self.tex(a)), ("to", self.tex(b))],
                        {**parse_defaults(body), "progress": float(p), "ratio": size[0] / size[1]})


def parse_defaults(body):
    """gl-transitions keep uniform defaults in comments: 'uniform float strength; // = 0.4'."""
    out = {}
    for m in re.finditer(r"uniform\s+(\w+)\s+(\w+)\s*;\s*//\s*=\s*(.+)", body):
        typ, name, val = m.groups()
        val = re.sub(r"^\s*[a-z]+\d?\s*\(", "(", val)
        nums = [float(x) for x in re.findall(r"-?\d*\.?\d+(?:e-?\d+)?", val)]
        if typ in ("float", "int") and nums: out[name] = nums[0] if typ == "float" else int(nums[0])
        elif typ == "bool": out[name] = "true" in val
        elif typ.startswith(("vec", "ivec")) and nums: out[name] = tuple(nums)
    return out


def resolve(name):
    if os.path.isfile(name): return name
    for d in SEARCH:
        for cand in (os.path.join(d, name + ".glsl"), os.path.join(d, name.lower() + ".glsl")):
            if os.path.isfile(cand): return cand
        hits = [p for p in glob.glob(os.path.join(d, "*.glsl")) if os.path.basename(p).lower() == name.lower() + ".glsl"]
        if hits: return hits[0]
    sys.exit(f"shader {name} not found (run setup.sh --extras gl, or pass a .glsl path)")


def read_still(spec, end=False):
    if "@" in spec:
        path, t = spec.rsplit("@", 1); cap = cv2.VideoCapture(path); fps = cap.get(cv2.CAP_PROP_FPS)
        cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, int(np.floor(float(t) * fps + 1e-6)) - (1 if end else 0)))
        ok, f = cap.read(); cap.release(); return f
    return cv2.imread(spec)


_GL = None


def _fx_gl_post(img, T, e, ctx):
    global _GL
    try:
        if _GL is None: _GL = GL()
        return _GL.post(img, e.get("bloom", 0.55), e.get("thresh", 0.80), e.get("ca", 1.5), e.get("grain", 0.03),
                        e.get("vignette", 0.55), T)
    except Exception:
        return img


EFFECTS = {"gl_post": _fx_gl_post}
LAYERS = {}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    t = sub.add_parser("transition"); t.add_argument("name"); t.add_argument("a"); t.add_argument("b")
    t.add_argument("--frames", type=int, default=12); t.add_argument("-o", "--out"); t.add_argument("--mp4"); t.add_argument("--fps", type=float, default=60)
    p = sub.add_parser("post"); p.add_argument("inp"); p.add_argument("out")
    for k, v in (("bloom", 0.55), ("thresh", 0.80), ("ca", 1.5), ("grain", 0.03), ("vignette", 0.55)):
        p.add_argument("--" + k, type=float, default=v)
    a = ap.parse_args()
    if a.cmd == "list":
        for d in SEARCH:
            n = sorted(os.path.basename(x)[:-5] for x in glob.glob(os.path.join(d, "*.glsl")))
            if n: print(f"{d}: {len(n)}\n  " + " ".join(n))
        return
    g = GL()
    if a.cmd == "transition":
        A, B = read_still(a.a, end=True), read_still(a.b)
        B = cv2.resize(B, (A.shape[1], A.shape[0]))
        path = resolve(a.name); frames = []
        for i in range(a.frames):
            u = (i + 1) / (a.frames + 1); frames.append(g.transition(path, A, B, u))
        if a.out:
            os.makedirs(a.out, exist_ok=True)
            for i, f in enumerate(frames): cv2.imwrite(os.path.join(a.out, f"{a.name}_{i:03d}.png"), f)
        if a.mp4:
            h, w = A.shape[:2]
            pp = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}",
                                   "-r", str(a.fps), "-i", "-", "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", a.mp4], stdin=subprocess.PIPE)
            for f in [A] + frames + [B]: pp.stdin.write(f.tobytes())
            pp.stdin.close(); pp.wait()
        print(f"{a.name}: {len(frames)} frames ({path})")
    else:
        cap = cv2.VideoCapture(a.inp); fps = cap.get(cv2.CAP_PROP_FPS); pp = None; i = 0
        while True:
            ok, f = cap.read()
            if not ok: break
            if pp is None:
                h, w = f.shape[:2]
                pp = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}",
                                       "-r", str(fps), "-i", "-", "-i", a.inp, "-map", "0:v", "-map", "1:a?", "-c:v", "libx264",
                                       "-crf", "16", "-pix_fmt", "yuv420p", "-c:a", "copy", a.out], stdin=subprocess.PIPE)
            pp.stdin.write(g.post(f, a.bloom, a.thresh, a.ca, a.grain, a.vignette, i / fps).tobytes()); i += 1
        pp.stdin.close(); pp.wait(); print(f"post: {i} frames -> {a.out}")


if __name__ == "__main__":
    main()
