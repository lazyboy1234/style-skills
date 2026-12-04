# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "pillow"]
# ///
"""Artistry check: does the edit read like an edit made with an editor's eye?

uv run artcheck.py OURS_shots.json --sections 0,8.2,17,24 [--sizes 3:MED,7:WIDE]
                   [--ref REF_shots.json:0,3.7,6.5,13.8,17.2,20.4 ...]
                   [--sbs out.png --frames OURS_mids --ref-frames REF_mids ...]

Reads shots.py output. Shot sizes from shots.py are hints: correct them by eye with --sizes i:SIZE
(write what you see on the shot sheet). Sections are the edit's own story beats (build, drop, payoff,
outro); each needs its own focus. The bar comes from the owner's references (2026-12-02):
  size mix by time        ECU <= 10%, ECU+CU <= 45%, MED >= 25%, WIDE+EWIDE >= 15%
                          (refs: A wide 64 / med 35 / close 0; B close 40 / med 39 / wide 21)
  close-up runs           at most 2 close shots (ECU/CU) in a row
  establish               every section opens on MED or wider before any close-up
  composition             subject eye on a third or phi line (within 0.06, not centre) in >= 35% of
                          subject shots (refs A 52%, B 31% with centred faces in close-ups)
  eye travel              median eye jump across cuts <= 0.18 frame widths (refs A 0.13, B 0.10)
  motion carry            >= 50% of cuts where both sides move keep the direction (ref A 64%)
  breathing room          every section has a hold >= 1.2 s; the longest hold >= 2.0 s (A 3.2, B 5.7)
  camera                  25..75% of shots carry a camera move (refs 50%, 53%)
--sbs draws one column per section slot: reference frames on top rows, ours on the bottom row,
picked at the same place inside matching sections, labelled with time and size.
"""
import argparse, json, os, glob
import numpy as np
from PIL import Image, ImageDraw, ImageFont

CLOSE = {"ECU", "CU"}
WIDE = {"WIDE", "EWIDE"}


def load(path, sizes=None):
    d = json.load(open(path))
    shots = d["shots"]
    if sizes:
        for kv in sizes.split(","):
            i, s = kv.split(":")
            shots[int(i)]["size"] = s.strip().upper()
    return d, shots


def mix(shots):
    tot = sum(s["dur"] for s in shots) or 1
    m = {}
    for s in shots:
        m[s["size"]] = m.get(s["size"], 0) + s["dur"]
    return {k: round(100 * v / tot) for k, v in m.items()}


def check(shots, cuts, sections):
    rows = []
    def row(name, val, ok, bar):
        rows.append((name, val, "PASS" if ok else "FAIL", bar))
    m = mix(shots)
    ecu, cu, med = m.get("ECU", 0), m.get("CU", 0), m.get("MED", 0)
    wide = m.get("WIDE", 0) + m.get("EWIDE", 0)
    row("size mix by time", m, ecu <= 10 and ecu + cu <= 45 and med >= 25 and wide >= 15,
        "ECU<=10 close<=45 MED>=25 WIDE>=15")
    run = best = 0
    for s in shots:
        run = run + 1 if s["size"] in CLOSE else 0
        best = max(best, run)
    row("longest close-up run", best, best <= 2, "<=2")
    bad = []
    for a, b in zip(sections, sections[1:]):
        ss = [s for s in shots if a - 0.01 <= s["t0"] < b and s["size"] != "FX"]
        if ss and ss[0]["size"] in CLOSE:
            bad.append(f"{a:.1f}s opens {ss[0]['size']}")
    row("each section opens MED or wider", bad or "all", not bad, "no section opens on a close-up")
    subj = [s for s in shots if s.get("power_x")]
    on = [s for s in subj if s["power_x"][0] != "centre" and s["power_x"][1] < 0.06]
    pct = round(100 * len(on) / max(1, len(subj)))
    row("eye on a third or phi line", f"{pct}% of {len(subj)}", pct >= 35, ">=35%")
    jumps = [c["eye_jump"] for c in cuts if c.get("eye_jump") is not None]
    mj = round(float(np.median(jumps)), 3) if jumps else None
    row("eye travel across cuts (median)", mj, mj is not None and mj <= 0.18, "<=0.18 frame widths")
    mc = [c["motion_carry"] for c in cuts if c.get("motion_carry") is not None]
    cp = round(100 * np.mean([x > 0.5 for x in mc])) if mc else None
    row("motion carried across cuts", f"{cp}% of {len(mc)}" if mc else "no moving cuts", cp is None or cp >= 50, ">=50%")
    holds = []
    for a, b in zip(sections, sections[1:]):
        ss = [s for s in shots if a - 0.01 <= s["t0"] < b]
        holds.append(max([s["dur"] for s in ss], default=0))
    longest = max(s["dur"] for s in shots)
    row("breathing room", f"longest per section {[round(h, 2) for h in holds]}, overall {longest:.2f}",
        all(h >= 1.2 for h in holds) and longest >= 2.0, "each section >=1.2 s, longest >=2.0 s")
    cam = [abs(s["cam"]["zoom_pct_s"]) > 4 or np.hypot(s["cam"]["pan_x"], s["cam"]["pan_y"]) > 0.06 or
           abs(s["cam"]["roll_deg_s"]) > 4 for s in shots]
    cpct = round(100 * np.mean(cam))
    row("shots with a camera move", f"{cpct}%", 25 <= cpct <= 75, "25..75%")
    return rows


def pick(shots, sections, per):
    """per section, `per` evenly spaced times; returns (time, shot) at each slot."""
    out = []
    for a, b in zip(sections, sections[1:]):
        for k in range(per):
            t = a + (b - a) * (k + 0.5) / per
            s = next((s for s in shots if s["t0"] <= t < s["t1"]), shots[-1])
            out.append((t, s))
    return out


def mid_image(frames_dir, s):
    hits = glob.glob(os.path.join(frames_dir, f"shot{s['i']:03d}_*.jpg"))
    return Image.open(hits[0]).convert("RGB") if hits else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ours")
    ap.add_argument("--sections", required=True, help="our section starts and end, e.g. 0,8.2,17,24")
    ap.add_argument("--sizes", help="eye corrections i:SIZE,...")
    ap.add_argument("--ref", action="append", default=[], help="REF_shots.json:sections[:sizes]")
    ap.add_argument("--sbs")
    ap.add_argument("--frames")
    ap.add_argument("--ref-frames", action="append", default=[])
    ap.add_argument("--per", type=int, default=2, help="sheet columns per section")
    ap.add_argument("--names", default="build,drop,payoff,outro", help="section names for the sheet")
    ap.add_argument("-o", "--out")
    a = ap.parse_args()
    secs = [float(x) for x in a.sections.split(",")]
    d, shots = load(a.ours, a.sizes)
    rows = check(shots, d["cuts"], secs)
    print(f"{'measure':34s} {'ours':58s} result  bar")
    for name, val, res, bar in rows:
        print(f"{name:34s} {str(val):58s} {res:6s}  {bar}")
    refs = []
    for r in a.ref:
        parts = r.split(":", 2)  # path:sections[:i:SIZE,...]
        rd, rs = load(parts[0], parts[2] if len(parts) > 2 else None)
        rsec = [float(x) for x in parts[1].split(",")]
        refs.append((parts[0], rs, rsec))
        print(f"ref {os.path.basename(os.path.dirname(parts[0]))}: mix {mix(rs)}")
    if a.out:
        json.dump({"rows": rows, "mix": mix(shots)}, open(a.out, "w"), indent=1)
    if a.sbs:
        try:
            font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial Bold.ttf", 22)
            big = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial Bold.ttf", 30)
        except OSError:
            font = big = ImageFont.load_default()
        ours_slots = pick(shots, secs, a.per)
        n = len(ours_slots)
        CW, CH = 300, 420  # each tile fits inside, keeping its own aspect
        lines = []
        for (path, rs, rsec), fdir in zip(refs, a.ref_frames):
            lines.append((os.path.basename(os.path.dirname(path)), pick(rs, rsec, a.per)[:n], fdir))  # same section count as ours
        lines.append(("OURS", ours_slots, a.frames))
        names = a.names.split(",")
        sheet = Image.new("RGB", (160 + n * (CW + 6), 50 + len(lines) * (CH + 40)), (25, 25, 25))
        d2 = ImageDraw.Draw(sheet)
        for k in range(len(secs) - 1):
            d2.text((160 + k * a.per * (CW + 6) + 6, 10), names[k] if k < len(names) else f"s{k}", font=big, fill=(255, 220, 0))
        for li, (lab, slots, fdir) in enumerate(lines):
            y = 50 + li * (CH + 40)
            d2.text((8, y + CH // 2), lab, font=big, fill=(255, 255, 255))
            for ci, (t, s) in enumerate(slots[:n]):
                im = mid_image(fdir, s) if fdir else None
                x = 160 + ci * (CW + 6)
                if im is None:
                    continue
                im.thumbnail((CW, CH))
                sheet.paste(im, (x + (CW - im.width) // 2, y + (CH - im.height) // 2))
                d2.text((x + 4, y + CH + 6), f"{s['t0']:.1f}s {s['size']} {s['dur']:.1f}s", font=font, fill=(220, 220, 220))
        sheet.save(a.sbs)
        print("sheet:", a.sbs)


if __name__ == "__main__":
    main()
