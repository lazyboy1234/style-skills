# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy"]
# ///
"""synccheck v4 (accents track) + the v3 sync and mix check on a FINAL render.

v4 ACCENTS TRACK (references/cuts.md, references/cuts.md). Grid-only sync is no longer the bar:

  uv run --with numpy --with opencv-python-headless scripts/synccheck.py VIDEO --accents accents.json
         [--manifest VIDEO.manifest.json] [--lead-max 2] [--late-window 6] [-o sync.json]

  Finds every cut in the file (cutscan v4: flashes and punches are listed apart, never counted as cuts),
  measures where the song sits in the file (audio cross-correlation, encoder delay included), maps each
  weight-2+ accent attack to a file frame and gives each cut a SIGNED frame offset (cut frame - attack frame).
  hit  = offset in [-lead_max, 0]  (on the accent or up to 2 frames early at 60 fps)
  late = offset in (0, late_window] with no accent in the hit window: the picture changes after the sound. FAIL.
  off  = no weight-2+ accent near the cut.
  Prints the share of hits next to the chance rate (share of all frames that sit in some hit window), a signed
  histogram, the median offset, and grid offsets as info. PASS: hits >= 70% of cuts and 0 late cuts.
  The music start comes from the manifest (music.start) or accents.json "start".
  With --grid as well, the v3 checks below also run (needs the render manifest and its work folder).

v3 checks: Sync and mix check on a FINAL render (owner 2026-12-02: "music is not loud enough the swwosh sound
effects are way too fucking loud and like the beat ain't on time").

  uv run synccheck.py VIDEO --grid work/grid.json [--manifest VIDEO.manifest.json] [-o work/sync.json]

1. Where the song sits in the file: cross-correlates the file's audio with the song segment
   (grid.json song/start) to get the real audio offset (encoder delay included).
2. Cuts on the beat: finds every cut in the file's video (largest frame change within 6 frames of
   each manifest cut), turns it into file time, and gives its offset to the nearest grid beat or
   half beat (shifted by the measured song offset). Bar: every cut within 1 frame (16.7 ms at 60 fps).
3. Hits on the beat: each hit's attack in the SFX stem (first sample over 10% of its peak) against
   the grid. Same bar.
4. SFX level vs music level per hit, from the stems in the manifest's work folder: the hit's loudest
   150 ms (RMS) against the music stem in the same 150 ms. Bars (owner): whoosh, swish, slash,
   transition and ring sounds at least 6 dB UNDER the music; impacts level (0 dB or under); only the
   payoff (the loudest hit) may sit above. Also the limiter squash at each hit.
5. Loudness of the file: integrated LUFS, short-term (3 s) LUFS median and max over the song, true peak.
6. Filter-change track (video rule 49, owner 2026-12-02: "when a color filter is applied oyu gotta time that
   too"): every colour filter in the EDL (grade, mono, invert, impact_frame ink, bloom wash, leak tint, glow,
   film burn, flash and strobe runs) becomes an event with a start and an end. Each edge is matched to the
   filter grid (grid.json "filter_grid": beat, half, drop, kick, section; plus the manifest cuts) and must sit
   within 1 frame. The file is measured too: the frame with the largest colour change (mean RGB, saturation)
   within 3 frames of each snap edge is found and its offset reported. Eased edges (leak, ease_in/ease_out,
   a decaying bloom's tail) are listed as eased and skip the frame test. --filters-tsv writes the list.
"""
import argparse, json, os, re, subprocess, sys
import numpy as np

SR = 48000
SWISH = ("whoosh", "transition", "slash", "metal-ring", "swish", "swipe")


def pcm(path, start=None, dur=None, sr=SR):
    cmd = ["ffmpeg", "-nostdin", "-v", "error"]
    if start is not None:
        cmd += ["-ss", f"{start:.4f}"]
    cmd += ["-i", path]
    if dur is not None:
        cmd += ["-t", f"{dur:.4f}"]
    cmd += ["-f", "f32le", "-ac", "1", "-ar", str(sr), "-"]
    return np.frombuffer(subprocess.run(cmd, capture_output=True, check=True).stdout, np.float32).astype(np.float64)


def audio_offset(file_a, song_a, max_lag_s=0.25):
    """lag (s) of the song inside the file: file[t] ~ song[t - lag]. Envelope-free raw correlation."""
    n = min(len(file_a), len(song_a), 8 * SR)
    a, b = file_a[:n], song_a[:n]
    L = 1 << int(np.ceil(np.log2(2 * n)))
    c = np.fft.irfft(np.fft.rfft(a, L) * np.conj(np.fft.rfft(b, L)), L)
    m = int(max_lag_s * SR)
    lags = np.r_[np.arange(0, m + 1), np.arange(-m, 0)]
    vals = np.r_[c[:m + 1], c[-m:]]
    k = int(np.argmax(vals))
    return lags[k] / SR, float(vals[k] / (np.sqrt((a ** 2).sum() * (b ** 2).sum()) + 1e-12))


def frame_diffs(video, fps):
    raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", video, "-vf", "scale=72:128,format=gray",
                          "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    f = np.frombuffer(raw, np.uint8).reshape(-1, 128, 72).astype(np.float32)
    d = np.r_[0, np.abs(np.diff(f, axis=0)).mean(axis=(1, 2))]
    return d, len(f)


FILTER_TYPES = {"grade": "grade", "mono": "black and white", "invert": "invert", "impact_frame": "ink black and white",
                "bloom": "bloom wash", "leak": "tint leak", "glow": "glow", "film_burn": "film burn",
                "flash": "flash", "strobe": "strobe", "flash_white": "flash", "flash_red": "flash", "flash_black": "flash"}


def grade_label(e):
    g = e.get("grade", "sukuna")
    if g == "mono":
        return "black and white"
    if isinstance(g, str):
        return {"sukuna_blood": "red grade", "sukuna": "red grade", "purple": "purple tint", "gojo": "blue tint",
                "jogo": "orange tint", "mahoraga": "cold tint"}.get(g, g + " grade") + f" mix {e.get('mix', 1.0):g}"
    return ("desaturate" if g[4] < 0.5 else "tint") + f" mix {e.get('mix', 1.0):g}"


def filter_events(edl, fps):
    """colour filters from the EDL fx list as (start, end, label, start_kind, end_kind)."""
    ev = []
    for e in sorted(edl.get("fx", []), key=lambda e: e["t"]):
        ty = e["type"]
        if ty not in FILTER_TYPES:
            continue
        t0 = e["t"]
        if "frames" in e or ty in ("flash", "invert", "flash_white", "flash_red", "flash_black"):
            t1 = t0 + e.get("frames", 3) / fps
        elif "t1" in e:
            t1 = e["t1"]
        else:
            t1 = t0 + e.get("dur", 0.25)
        label = grade_label(e) if ty == "grade" else FILTER_TYPES[ty]
        if ty == "flash" and e.get("color"):
            label = "flash " + {(255, 255, 255): "white", (0, 0, 0): "black"}.get(tuple(e["color"]), "colour " + ",".join(map(str, e["color"])))
        # leak and film burn sweep in and out; a flash fades over its frames; a decaying bloom fades out
        k0 = "eased" if (ty in ("leak", "film_burn") or e.get("ease_in")) else "snap"
        k1 = "eased" if (ty in ("leak", "film_burn") or e.get("ease_out") or ty.startswith("flash")
                         or (ty == "bloom" and e.get("decay", True))) else "snap"
        if ty == "grade" and e.get("ease_in"):
            label += f", eased in over {e['ease_in']:.3f} s"
        ev.append([t0, t1, label, k0, k1])
    # frame-length hits that follow each other (a strobe, or the payoff's invert > ink > flash chain, gaps of up
    # to 3 frames) are one event: its start is the edge that has to sit on the grid
    FR = ("flash", "strobe", "invert", "ink", "cluster")
    cuts, c = [], 0.0
    for sh in edl.get("shots", []):
        c += sh["dur"]; cuts.append(c)
    out = []
    for x in ev:
        on_cut = any(abs(x[0] - t) < 0.5 / fps for t in cuts)
        last = next((o for o in reversed(out) if o[2].startswith(FR)), None)
        if last and not on_cut and x[2].startswith(FR) and -0.5 / fps < x[0] - last[1] < 3.5 / fps:
            both_flash = x[2].startswith(("flash", "strobe")) and last[2].startswith(("flash", "strobe"))
            names = last[2].replace("cluster: ", "").split(" > ")
            if x[1] >= last[1]:
                last[1], last[4] = x[1], x[4]
            last[2] = "strobe run" if both_flash else "cluster: " + " > ".join(dict.fromkeys(names + [x[2]]))
            continue
        out.append(x)
    return out


def color_diffs(video):
    raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", video, "-vf", "scale=36:64", "-pix_fmt", "rgb24",
                          "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    f = np.frombuffer(raw, np.uint8).reshape(-1, 64, 36, 3).astype(np.float32)
    feat = np.concatenate([f.mean(axis=(1, 2)), (f.max(axis=3) - f.min(axis=3)).mean(axis=(1, 2))[:, None]], axis=1)
    return np.r_[0, np.abs(np.diff(feat, axis=0)).sum(axis=1)]


def filter_track(man, g, fps, video, tsv=None):
    fg = g["filter_grid"]
    pts = sorted([(t, k) for k in ("drop", "kick", "section", "beat", "half") for t in fg.get(k, [])] +
                 [(t, "cut") for t in man["cuts"]])
    order = {"drop": 0, "kick": 1, "section": 2, "beat": 3, "cut": 4, "half": 5}

    def where(t):
        near = [(abs(t - p), order[k], p, k) for p, k in pts if abs(t - p) <= 1.0 / fps + 1e-6]
        if not near:
            p, k = min(pts, key=lambda x: abs(t - x[0]))
            return k, p, (t - p) * 1000, False
        near.sort(key=lambda x: (round(x[0] * fps), x[1]))
        _, _, p, k = near[0]
        return k, p, (t - p) * 1000, True

    edl = json.load(open(man["edl"]))
    ev = filter_events(edl, fps)
    cd = color_diffs(video); nf = len(cd)
    # frames covered by flash, strobe, invert or ink hits: their own colour jumps would swamp a grade edge next
    # to them, so a grade edge is searched outside them (the hit's own edges are searched as usual)
    FRH = ("flash", "strobe", "invert", "ink", "cluster")
    spans = [(i, set(range(int(round(t0 * fps)), int(round(t1 * fps))))) for i, (t0, t1, lab, _, _) in enumerate(ev)
             if lab.startswith(FRH)]
    rows = []
    for j, (t0, t1, label, k0, k1) in enumerate(ev):
        busy = set().union(*[sp for i, sp in spans if i != j]) if spans else set()
        r = {"start": round(t0, 4), "end": round(t1, 4), "filter": label}
        for side, t, kind in (("start", t0, k0), ("end", t1, k1)):
            gk, gp, off, ok = where(t)
            r[side + "_on"] = f"{gk} {gp:.3f}"; r[side + "_off_ms"] = round(float(off), 1); r[side + "_ok"] = bool(ok or (side == "end" and kind == "eased" and label.startswith(FRH)))  # a flash's fade-out tail
            r[side + "_kind"] = kind
            f0 = int(round(t * fps))
            if kind == "snap" and t1 - t0 >= 1.5 / fps and 1 <= f0 < nf - 1 and t < man["dur"] - 0.5 / fps:
                cand = [f for f in range(max(1, f0 - 3), min(nf, f0 + 4))
                        if f == f0 or f not in busy]
                fm = max(cand, key=lambda f: cd[f])
                r[side + "_measured_frames"] = int(fm - f0)
            else:
                r[side + "_measured_frames"] = None
        rows.append(r)
    print("\nfilter-change track (colour filters as timed events; bar: every edge within 1 frame of the grid)")
    print("  start   end      filter                                  start on        off ms  meas  end on          off ms  meas")
    for r in rows:
        ms = lambda v: "  -" if v is None else f"{v:+3d}f"
        print(f"{r['start']:7.3f} {r['end']:7.3f}  {r['filter'][:38]:38s}  {r['start_on']:14s} {r['start_off_ms']:+6.1f} {ms(r['start_measured_frames'])}"
              f"  {r['end_on']:14s} {r['end_off_ms']:+6.1f} {ms(r['end_measured_frames'])}{'' if r['end_kind'] == 'snap' else ' eased'}"
              f"{'' if r['start_ok'] and r['end_ok'] else '  OFF GRID'}")
    edges = [(r[s + "_ok"]) for r in rows for s in ("start", "end") if not (s == "end" and r["end"] >= man["dur"] - 0.5 / fps)]
    meas = [abs(r[s + "_measured_frames"]) for r in rows for s in ("start", "end") if r[s + "_measured_frames"] is not None]
    print(f"filters: {len(rows)} events, edges on the grid within 1 frame {sum(edges)}/{len(edges)}; "
          f"measured snap edges within 1 frame of plan {sum(m <= 1 for m in meas)}/{len(meas)}")
    if tsv:
        keys = list(rows[0].keys()) if rows else []
        with open(tsv, "w") as fh:
            fh.write("\t".join(keys) + "\n")
            for r in rows:
                fh.write("\t".join("" if r[k] is None else str(r[k]) for k in keys) + "\n")
    return {"events": rows, "edges_on_grid": sum(edges), "edges": len(edges),
            "measured_within_1f": sum(m <= 1 for m in meas), "measured": len(meas)}


def loud_db(x):
    return 10 * np.log10(np.mean(x ** 2) + 1e-18)


def classify_cuts(cut_frames, acc_frames, lead_max=2, late_window=6):
    """cut_frames: file frames of cuts; acc_frames: file frames of weight-2+ accent attacks (sorted).
    Returns a list of (offset or None, verdict) with verdict hit | late | off."""
    A = np.asarray(sorted(acc_frames), int)
    out = []
    for c in cut_frames:
        if len(A) == 0:
            out.append((None, "off")); continue
        d = c - A                       # signed: negative = cut before the attack
        hit = d[(d >= -lead_max) & (d <= 0)]
        if len(hit):
            out.append((int(hit.max()), "hit")); continue
        late = d[(d > 0) & (d <= late_window)]
        if len(late):
            out.append((int(late.min()), "late")); continue
        out.append((int(d[np.argmin(np.abs(d))]), "off"))
    return out


def chance_rate(acc_frames, n_frames, lead_max=2):
    win = set()
    for f in acc_frames:
        win.update(range(f - lead_max, f + 1))
    return len([f for f in win if 0 <= f < n_frames]) / max(1, n_frames)


def accents_track(video, acc_path, man, lead_max=2, late_window=6):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import cutscan
    acc = json.load(open(acc_path))
    fps = (man or {}).get("fps") or cutscan.probe_fps(video)
    song = (man or {}).get("music", {}).get("file") or acc["song"]
    mstart = (man or {}).get("music", {}).get("start", acc.get("start", 0.0))
    fa = pcm(video)
    dur = len(fa) / SR
    lag, corr = audio_offset(fa, pcm(song, mstart, dur + 1))
    print(f"song offset in the file: {lag * 1000:+.1f} ms (correlation {corr:.2f}); music start {mstart} s in the song")
    sc = cutscan.scan(video, thr=0.35, fps=fps, punches=False)
    S = mstart - acc.get("start", 0.0)
    def ff(t_song_rel):                 # accent time (relative to acc start) -> file frame
        return int(np.floor((t_song_rel - S + lag) * fps + 1e-6))
    n = int(round(dur * fps))
    heavy = [a for a in acc["accents"] if a["w"] >= 2 and 0 <= a["attack"] - S + lag < dur]
    AF = sorted(ff(a["attack"]) for a in heavy)
    cuts = [c["frame"] for c in sc["cuts"]]
    res = classify_cuts(cuts, AF, lead_max, late_window)
    beats = np.array([ff(b) for b in acc["beats"]])
    rows = []
    print("\ncut  file t   frame  offset  verdict  accent         grid")
    for c, (off, v) in zip(cuts, res):
        a = None
        if off is not None:
            af = c - off
            a = next((x for x in heavy if ff(x["attack"]) == af), None)
        g = int(c - beats[np.argmin(np.abs(beats - c))]) if len(beats) else None
        rows.append({"t": round(c / fps, 4), "frame": c, "offset_frames": off, "verdict": v,
                     "accent": (a or {}).get("kind"), "w": (a or {}).get("w"), "grid_offset_frames": g})
        print(f"{len(rows):3d}  {c / fps:7.3f}  {c:5d}  {'' if off is None else f'{off:+d}':>6s}  {v:7s}  "
              f"{((a or {}).get('kind') or '-'):8s} w{(a or {}).get('w', '-')}  {g:+d} f")
    hits = sum(v == "hit" for _, v in res); late = sum(v == "late" for _, v in res)
    offs = [o for o, v in res if v in ("hit", "late")]
    ch = chance_rate(AF, n, lead_max)
    share = hits / max(1, len(res))
    hist = {k: sum(1 for o in offs if o == k) for k in range(-lead_max, late_window + 1)}
    med = float(np.median(offs)) if offs else None
    ok = share >= 0.70 and late == 0
    print(f"\naccents: {hits}/{len(res)} cuts on weight-2+ accents = {share:.0%} (chance {ch:.0%}), late {late}, "
          f"median offset {med} f, signed histogram {hist}")
    print(f"flashes (not cuts): {len(sc['flashes'])} at {[f['t'] for f in sc['flashes']]}")
    print(f"ACCENTS {'PASS' if ok else 'FAIL'} (bar: 70%+ hits, 0 late)")
    return {"song_offset_ms": round(lag * 1000, 1), "fps": fps, "cuts": rows, "hits": hits, "late": late,
            "share": round(share, 3), "chance": round(ch, 3), "median_offset_frames": med, "histogram": hist,
            "flashes": sc["flashes"], "pass": ok}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video"); ap.add_argument("--grid"); ap.add_argument("--manifest")
    ap.add_argument("--accents", help="accents.json from accents.py: runs the v4 accents track")
    ap.add_argument("--lead-max", type=int, default=None, help="frames a cut may lead its accent (2 at 60 fps, 1 at 30)")
    ap.add_argument("--late-window", type=int, default=6)
    ap.add_argument("-o", "--out"); ap.add_argument("--filters-tsv", help="write the filter-timing list here")
    a = ap.parse_args()
    mp = a.manifest or os.path.splitext(a.video)[0] + ".manifest.json"
    man = json.load(open(mp)) if os.path.exists(mp) else None
    acc_out = None
    if a.accents:
        fps = (man or {}).get("fps", 60)
        lm = a.lead_max if a.lead_max is not None else (2 if fps >= 50 else 1)
        acc_out = accents_track(a.video, a.accents, man, lm, a.late_window)
        if not a.grid:
            if a.out:
                json.dump({"accents": acc_out}, open(a.out, "w"), indent=1)
            sys.exit(0 if acc_out["pass"] else 1)
    if not a.grid:
        ap.error("give --accents (v4) and/or --grid (v3)")
    print("\n(v3 grid checks below are INFO for cuts; the accents track is the bar)")
    g = json.load(open(a.grid)); fps = man["fps"]
    grid = sorted([(t, "beat") for t in g["beats"]] + [(t, "half") for t in g["half"]])
    gt = np.array([t for t, _ in grid])
    fa = pcm(a.video)
    song = man.get("music", {}).get("file") or g["song"]
    if abs(man.get("music", {}).get("start", g["start"]) - g["start"]) > 0.0005:
        print(f"WARNING: grid start {g['start']} is not the music start {man['music']['start']} (grid from another segment)")
    sa = pcm(song, g["start"], man["dur"] + 1)
    lag, corr = audio_offset(fa, sa)
    print(f"song offset in the file: {lag * 1000:+.1f} ms (correlation {corr:.2f})")

    def near(t):
        i = int(np.argmin(np.abs(gt + lag - t)))
        return grid[i][1], (t - (gt[i] + lag)) * 1000

    d, nf = frame_diffs(a.video, fps)
    cuts = []
    for c in man["cuts"]:
        f0 = int(round(c * fps)); lo, hi = max(1, f0 - 6), min(nf, f0 + 7)
        f = lo + int(np.argmax(d[lo:hi]))
        kind, off = near(f / fps)
        cuts.append({"planned": c, "frame": f, "t_file": round(f / fps, 4), "grid": kind, "off_ms": round(off, 1),
                     "change": round(float(d[f]), 1)})
    print("\ncut  planned   in file  nearest   offset")
    for i, c in enumerate(cuts, 1):
        print(f"{i:3d}  {c['planned']:7.3f}  {c['t_file']:7.3f}  {c['grid']:5s}  {c['off_ms']:+7.1f} ms")
    co = np.abs([c["off_ms"] for c in cuts])
    print(f"cuts: max {co.max():.1f} ms, median {np.median(co):.1f} ms, within 1 frame (16.7 ms) {int((co <= 16.7).sum())}/{len(co)}")

    work = man["work"] if os.path.isabs(man["work"]) else os.path.join(os.path.dirname(os.path.abspath(a.video)), man["work"])
    if not os.path.isdir(work):
        work = os.path.join(os.path.dirname(os.path.abspath(a.video)), os.path.basename(man["work"]))
    if not os.path.isdir(work) and man.get("edl"):   # a relative --work is relative to where the EDL was rendered
        work = os.path.join(os.path.dirname(os.path.abspath(man["edl"])), man["work"])
    sfx = pcm(os.path.join(work, "sfx.wav")); mus = pcm(os.path.join(work, "music.wav"))
    raw = pcm(os.path.join(work, "mix_raw.wav")); mix = pcm(os.path.join(work, "mix.wav"))
    G = 10 ** (man.get("master_gain_db", 0) / 20)
    hits = []
    ts = [h["t"] for h in man["hits"]]
    w = int(0.15 * SR)
    for j, h in enumerate(man["hits"]):
        i0 = int(h["t"] * SR); i1 = min(len(sfx), int((ts[j + 1] if j + 1 < len(ts) else h["t"] + 1.0) * SR), i0 + SR)
        seg = sfx[i0:i1]
        pk = np.abs(seg).max() + 1e-12
        att = i0 + int(np.argmax(np.abs(seg) > 0.1 * pk))
        c = np.cumsum(np.r_[0, seg ** 2]); k = int(np.argmax(c[w:] - c[:-w])) if len(seg) > w else 0
        s_db = loud_db(sfx[i0 + k:i0 + k + w]); m_db = loud_db(mus[i0 + k:i0 + k + w])
        pr = np.abs(raw[i0:i1]).max() * G; po = np.abs(mix[i0:i1]).max() + 1e-12
        names = [os.path.basename(f) for f in h["files"]]
        swish = any(names[0].startswith(p) for p in SWISH)
        kind, off = near(att / SR + lag)
        hits.append({"t": h["t"], "sound": names[0].split(".")[0][:28], "class": "swish" if swish else "impact",
                     "sfx_db": round(s_db, 1), "music_db": round(m_db, 1), "sfx_minus_music_db": round(s_db - m_db, 1),
                     "limiter_db": round(20 * np.log10(max(pr, 1e-12) / po), 1),
                     "attack_file_s": round(att / SR + lag, 4), "grid": kind, "off_ms": round(off, 1)})
    loudest = max(range(len(hits)), key=lambda i: hits[i]["sfx_db"]) if hits else None
    print("\n  t (s)  sound                         class    SFX dB  music dB  SFX-music  limiter  on grid")
    for i, h in enumerate(hits):
        bar = -6 if h["class"] == "swish" else (99 if i == loudest else 0)
        h["pass"] = bool(h["sfx_minus_music_db"] <= bar)
        tag = "payoff" if i == loudest else ""
        print(f"{h['t']:7.3f}  {h['sound']:28s}  {h['class']:7s} {h['sfx_db']:6.1f}  {h['music_db']:7.1f}  "
              f"{h['sfx_minus_music_db']:+7.1f} {'ok' if h['pass'] else 'OVER':4s}  {h['limiter_db']:5.1f}  "
              f"{h['grid']} {h['off_ms']:+.1f} ms {tag}")
    ho = np.abs([h["off_ms"] for h in hits]) if hits else np.zeros(1)
    print(f"hits: attack vs grid max {ho.max():.1f} ms, median {np.median(ho):.1f} ms; "
          f"swishes {sum(h['class'] == 'swish' for h in hits)}, all under bar: {all(h['pass'] for h in hits)}")

    r = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-v", "verbose", "-i", a.video, "-af",
                        "ebur128=peak=true:framelog=verbose", "-f", "null", "-"], capture_output=True, text=True).stderr
    st = [(float(t), float(s)) for t, s in re.findall(r"t:\s*([\d.]+)\s+TARGET.*?S:\s*(-?[\d.]+)", r)]
    I = float(re.findall(r"I:\s+(-?[\d.]+) LUFS", r)[-1]); tp = float(re.findall(r"Peak:\s+(-?[\d.]+) dBFS", r)[-1])
    sv = np.array([s for t, s in st if t >= 3.0 and s > -70])
    print(f"\nloudness: integrated {I:.1f} LUFS, short-term median {np.median(sv):.1f} max {sv.max():.1f} LUFS, true peak {tp:.1f} dBTP")
    filters = filter_track(man, g, fps, a.video, a.filters_tsv) if g.get("filter_grid") else None
    out = {"filters": filters, "song_offset_ms": round(lag * 1000, 1), "cuts": cuts, "cut_max_ms": round(float(co.max()), 1),
           "cut_median_ms": round(float(np.median(co)), 1), "hits": hits, "hit_max_ms": round(float(ho.max()), 1),
           "hit_median_ms": round(float(np.median(ho)), 1), "lufs_i": I, "lufs_s_median": round(float(np.median(sv)), 1),
           "lufs_s_max": round(float(sv.max()), 1), "true_peak": tp,
           "short_term": [{"t": t, "s": s} for t, s in st[::10]]}
    out["accents"] = acc_out
    if a.out:
        json.dump(out, open(a.out, "w"), indent=1)


if __name__ == "__main__":
    main()
