# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "pillow"]
# ///
"""Measure a rendered anime edit against the reference bars.

uv run check.py OUT.mp4 --beats beats.json [--timeline timeline.png] [--json report.json]

Needs OUT.manifest.json (written by render_edl.py) beside the video. beats.json must
be made with beatmap.py --start <music start> so beat times are edit times.
Prints one line per measure with PASS / WARN / FAIL against the bars in
references/recipe.md, and (with --timeline) draws beats, cuts, fx, text changes and
hits on one time axis over the SFX and music waveforms.
"""
import argparse, json, os, re, subprocess
import numpy as np
from PIL import Image, ImageDraw, ImageFont

SR = 48000


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def load(path):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32)


def db(x):
    return 20 * np.log10(np.sqrt(np.mean(x.astype(np.float64) ** 2)) + 1e-9)


def frame_luma(path, t):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0, t):.3f}", "-i", path, "-frames:v", "1",
                          "-vf", "scale=64:-2,format=gray", "-f", "rawvideo", "-"], capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).mean() / 255 if raw else None


def nearest(t, xs):
    xs = np.asarray(xs, float)
    return float(np.min(np.abs(xs - t))) if len(xs) else 9.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--beats", required=True)
    ap.add_argument("--timeline")
    ap.add_argument("--json")
    a = ap.parse_args()
    man = json.load(open(os.path.splitext(a.video)[0] + ".manifest.json"))
    bj = json.load(open(a.beats))
    beats = np.array(bj["beats"])
    rows = []

    def row(name, val, ok, bar):
        rows.append({"measure": name, "value": val, "result": ok, "bar": bar})
        print(f"{ok:4s}  {name:34s} {val:28s} bar: {bar}")

    # format
    p = json.loads(run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,r_frame_rate:format=duration",
                        "-of", "json", a.video]).stdout)
    v = [s for s in p["streams"] if s["codec_type"] == "video"][0]
    n_, d_ = map(int, v["r_frame_rate"].split("/"))
    dur = float(p["format"]["duration"])
    fmt_ok = (v["width"], v["height"]) in ((1080, 1920), (1920, 1080)) and abs(n_ / d_ - 60) < 0.1
    row("format", f"{v['width']}x{v['height']} {n_ / d_:.2f} fps {dur:.2f}s", "PASS" if fmt_ok else "WARN",
        "1080x1920 or 1920x1080, 60 fps")

    # loudness
    r = run(["ffmpeg", "-hide_banner", "-nostats", "-i", a.video, "-af", "ebur128=peak=true", "-f", "null", "-"]).stderr
    I = float(re.findall(r"I:\s+(-?[\d.]+) LUFS", r)[-1])
    tp = float(re.findall(r"Peak:\s+(-?[\d.]+) dBFS", r)[-1])
    row("loudness", f"{I:.1f} LUFS, TP {tp:.1f} dBTP", "PASS" if -15 <= I <= -12 and tp <= -0.9 else "FAIL",
        "-14 (-12..-15) LUFS, <= -1 dBTP")

    # cuts
    cuts = np.array(man["cuts"])
    shots = [s["dur"] for s in man["shots"]]
    cps = len(cuts) / dur
    row("cuts per second", f"{cps:.2f} ({len(cuts)} cuts)", "PASS" if 0.8 <= cps <= 2.0 else "WARN",
        "0.8..1.2 (fight parts up to ~2)")
    row("median shot", f"{np.median(shots):.2f}s", "PASS" if np.median(shots) <= 1.2 else "WARN", "0.3..1.2 s")
    if len(cuts):
        off = np.array([nearest(c, beats) for c in cuts])
        share = float((off <= 0.05).mean())
        # chance level: share of time within 50 ms of a beat
        chance = min(1.0, 0.1 / (np.median(np.diff(beats)) if len(beats) > 1 else 1))
        row("cuts within 50 ms of a beat", f"{share * 100:.0f}% (chance {chance * 100:.0f}%)",
            "PASS" if share >= 0.5 else "FAIL", ">= 50% (Molob 58%)")

    # hits
    hits = man["hits"]
    ht = np.array([h["t"] for h in hits])
    per10 = len(hits) / dur * 10
    row("SFX hits per 10 s", f"{per10:.1f} ({len(hits)} hits)", "PASS" if 7 <= per10 <= 11 else "WARN", "7..10 per 10 s (Molob 7.6, Noctryxae 10.5)")
    pic = sorted(set(list(cuts) + [0.0] + [e["t"] for e in man["fx"]] + man["text_changes"]))
    on_pic = [nearest(t, pic) <= 0.1 for t in ht]
    row("hits within 0.1 s of a picture event", f"{sum(on_pic)}/{len(hits)}", "PASS" if all(on_pic) else "FAIL",
        "every hit on a cut, flash or text change")
    on_beat = [nearest(t, beats) <= 0.07 for t in ht]
    row("hits within 70 ms of a beat", f"{sum(on_beat)}/{len(hits)}", "INFO", "Lokio 2/23, picture matters more")
    row("first hit", f"{ht.min():.2f}s" if len(ht) else "none", "PASS" if len(ht) and ht.min() <= 0.05 else "FAIL",
        "a hit at 0 s on the best frame")

    # levels from stems
    work = man["work"]
    sfx = load(os.path.join(work, "sfx.wav")); mus = load(os.path.join(work, "music.wav"))
    mref = man["music_ref_db"]
    overs, duck = [], []
    for t in ht:
        i = int(t * SR)
        seg = sfx[max(0, i - int(0.02 * SR)):i + int(0.6 * SR)].astype(np.float64)
        w = int(0.15 * SR); c = np.cumsum(np.r_[0, seg ** 2])
        overs.append(10 * np.log10(((c[w:] - c[:-w]) / w).max() + 1e-18) - mref if len(seg) > w else db(seg) - mref)
        pre = mus[max(0, i - int(0.6 * SR)):max(1, i - int(0.1 * SR))]
        dk = mus[i + int(0.02 * SR):i + int(0.12 * SR)]
        if len(pre) and len(dk):
            duck.append(db(pre) - db(dk))
    if overs:
        mo = float(np.median(overs))
        print("      per hit dB over song:", " ".join(f"{t:.2f}:{o:+.0f}" for t, o in zip(ht, overs)))
        row("SFX over song (median, max)", f"+{mo:.1f} dB, +{max(overs):.1f} dB", "PASS" if 6 <= mo <= 11 else "WARN",
            "+7..10 dB (Lokio +6)")
        loud_i = int(np.argmax(overs))
        lt = ht[loud_i]
        impact_fx = [e["t"] for e in man["fx"] if e["type"] in ("invert", "flash", "mono")]
        row("loudest hit", f"{lt:.2f}s beat {nearest(lt, beats) * 1000:.0f}ms, impact fx {nearest(lt, impact_fx) * 1000:.0f}ms",
            "PASS" if nearest(lt, beats) <= 0.07 and nearest(lt, impact_fx) <= 0.07 else "WARN",
            "on an impact frame (flash/invert) and a beat")
    if duck:
        row("music duck under hits (median)", f"{np.median(duck):.1f} dB", "PASS" if 3.5 <= np.median(duck) <= 9 else "WARN",
            "4..8 dB")
    if "limiter_max_gr_db" in man:
        gr = man["limiter_max_gr_db"]
        row("master limiter max squash", f"{gr:.1f} dB", "PASS" if gr <= 8 else "WARN",
            "<= 8 dB (more = hits flattened; lower over_db)")
    if "risers" in man:
        rz = man["risers"]
        row("risers (slow swell >= 0.6 s)", ", ".join(f"{r['t']:.2f}s {os.path.basename(r['file'])}" for r in rz) or "0",
            "PASS" if not rz else "FAIL", "0: no risers (video rule 28)")
    uses = man["sfx_use_count"]
    mx = max(uses.values()) if uses else 0
    row("most-used SFX file", f"{mx}x ({len(uses)} distinct files)", "PASS" if mx <= 2 else "WARN",
        "no file more than twice in a short")

    # picture ends
    l0, l1 = frame_luma(a.video, 0.0), frame_luma(a.video, dur - 0.05)
    row("first frame brightness", f"{l0:.2f}", "PASS" if l0 and l0 > 0.12 else "FAIL", "> 0.12 (no black opening)")
    row("last frame brightness", f"{l1:.2f}", "PASS" if l1 and l1 > 0.08 else "FAIL", "> 0.08 (end card, never black)")
    bd = run(["ffmpeg", "-hide_banner", "-nostats", "-i", a.video, "-vf", "blackdetect=d=0.1:pix_th=0.06", "-an", "-f", "null", "-"]).stderr
    nb = len(re.findall(r"black_start", bd))
    row("black stretches >= 0.1 s", str(nb), "PASS" if nb == 0 else "WARN", "0")
    row("text changes", str(len(man["text_changes"])), "INFO", "one card per voice line, word by word")

    if a.json:
        json.dump(rows, open(a.json, "w"), indent=1)

    if a.timeline:
        W, H = 1800, 360
        im = Image.new("RGB", (W, H), (12, 12, 16)); d = ImageDraw.Draw(im)
        X = lambda t: int(40 + (W - 60) * t / dur)
        try:
            F = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 12)
        except Exception:
            F = ImageFont.load_default()
        def wave(sig, y0, h, col):
            step = max(1, len(sig) // (W - 60))
            env_ = np.abs(sig[:step * (len(sig) // step)]).reshape(-1, step).max(axis=1)
            env_ = env_ / (env_.max() + 1e-9)
            for i, e in enumerate(env_):
                d.line([(40 + i, y0 + h), (40 + i, y0 + h - e * h)], fill=col)
        wave(mus, 230, 50, (60, 90, 160)); wave(sfx, 290, 50, (200, 120, 40))
        for t in beats:
            d.line([(X(t), 20), (X(t), 60)], fill=(90, 90, 90))
        for t in bj.get("downbeats", []):
            d.line([(X(t), 20), (X(t), 60)], fill=(200, 200, 200))
        for t in cuts:
            d.line([(X(t), 70), (X(t), 110)], fill=(80, 220, 80), width=2)
        for e in man["fx"]:
            col = {"flash": (255, 255, 255), "invert": (255, 0, 255), "shake": (255, 80, 80), "zoom": (80, 200, 255)}.get(e["type"], (160, 160, 0))
            d.rectangle([X(e["t"]) - 2, 118, X(e["t"]) + 2, 150], fill=col)
        for t in man["text_changes"]:
            d.line([(X(t), 158), (X(t), 180)], fill=(255, 220, 0), width=2)
        for t, ok in zip(ht, on_pic):
            d.ellipse([X(t) - 4, 190, X(t) + 4, 198], fill=(255, 140, 0) if ok else (255, 0, 0))
        for lab, y in (("beats", 30), ("cuts", 80), ("fx", 125), ("text", 160), ("hits", 186), ("music", 240), ("sfx", 300)):
            d.text((2, y), lab, fill=(220, 220, 220), font=F)
        for s in range(int(dur) + 1):
            d.text((X(s), 4), f"{s}s", fill=(150, 150, 150), font=F)
        im.save(a.timeline)
        print("timeline:", a.timeline)


if __name__ == "__main__":
    main()
