# Effects self-test: one 0.3 s slot per named effect on two clips, then a labelled sheet (one frame per effect).
#   python3 fx_demo.py CLIP_A CLIP_B OUT_DIR       -> OUT_DIR/fx_demo.json
#   uv run ../scripts/render_edl.py OUT_DIR/fx_demo.json --preview
#   uv run ../scripts/labsheet.py OUT_DIR/fx_demo_preview.mp4 OUT_DIR/fx_labels.json OUT_DIR/fx_sheet.jpg 8 200
# The label of each slot is printed with its time so the sheet can be read.
import json, sys, os
a, b, out = sys.argv[1], sys.argv[2], sys.argv[3]
os.makedirs(out, exist_ok=True)
D = 0.3
tests = [
    ("flash_white", dict(frames=6)), ("flash_red", dict(frames=6)), ("flash_black", dict(frames=6)),
    ("glow", dict(t1=D, amount=0.9)), ("bloom", dict(dur=D, amount=1.2, decay=False)), ("chroma", dict(px=30, dur=D)),
    ("rgb_shake", dict(px=30, dur=D)), ("invert", dict(frames=18)), ("scanline", dict(dur=D, power=0)),
    ("datamosh", dict(dur=D, power=0)), ("leak", dict(dur=D * 2, amount=0.9)), ("film_burn", dict(dur=D * 1.4)),
    ("radial_blur", dict(amount=0.2, dur=D, power=0)), ("mblur", dict(px=90, angle=30, dur=D, power=0)),
    ("speed_lines", dict(dur=D)), ("impact_frame", dict(dur=D)), ("grade", dict(dur=D, grade="sukuna_blood")),
    ("letterbox", dict(t1=D)), ("split", dict(t1=D, n=3)), ("strobe", dict(dur=D, colors=[[255, 40, 40], None], rate=2)),
    ("zoom_through", dict(dur=0.12)), ("whip", dict(dur=0.1)), ("spin", dict(dur=0.12)), ("shake_ring", dict(dur=D, px=60)),
    ("text_slam", dict(t1=D, text="SUKUNA", color=[255, 50, 40], y=0.3)), ("pixelate", dict(dur=D, block=60, power=0.5)),
    ("echo", dict(dur=D, amount=0.6, power=0)), ("vignette_pulse", dict(dur=D, amount=1.0, power=0)),
    ("shake", dict(px=40, dur=D)), ("zoom", dict(amount=0.3, dur=D)), ("mono", dict(dur=D)), ("blur", dict(px=80, dur=D)),
]
shots, fx, labels = [], [], []
for i, (name, p) in enumerate(tests):
    t = round(i * D, 4)
    centred = name in ("zoom_through", "whip", "spin")
    shots.append(dict(clip=a if i % 2 == 0 else b, **{"in": 0.2}, dur=D, grade="none"))
    p = dict(p)
    if "t1" in p:
        p["t1"] = round(t + p["t1"], 4)        # t1 is absolute edit time
    fx.append(dict(t=round(t + (D / 2 if centred else 0), 4), type=name, **p))
    labels.append((round(t + D / 2 - 0.05 if not centred else t + D / 2 - 0.017, 3), name))
edl = dict(out=os.path.join(out, "fx_demo.mp4"), size=[1080, 1920], fps=60, lufs=-14, crf=20, shots=shots, fx=fx,
           hits=[], text=[], music=None, global_={})
edl.pop("global_"); edl["global"] = dict(grade="none")
json.dump(edl, open(os.path.join(out, "fx_demo.json"), "w"), indent=1)
json.dump(labels, open(os.path.join(out, "fx_labels.json"), "w"))
print(len(tests), "effects;", " ".join(f"{t:.2f}:{n}" for t, n in labels))
