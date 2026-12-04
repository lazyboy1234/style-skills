# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "opencv-python-headless", "pillow"]
# ///
"""cutplan: turn a draft shot list into integer-frame shots that cut ON music accents (references/cuts.md rules 1-9).

  uv run --with numpy --with opencv-python-headless --with pillow scripts/cutplan.py draft.json accents.json \
         -o shots.json [--lead 1] [--pace intro=2,verse=1,build=1,drop=0.5,payoff=8,outro=2] [--intro-hold 4.2]
         [--fx-hits] [--sheet plan.png]

draft.json: any render_edl.py EDL keys (out, size, fps, music, fx, ...) plus
  "song_start": song seconds at edit 0 (default: music.start, else accents start),
  "end": edit seconds where the last shot should end (optional; default: its wanted length),
  "shots": [{"clip", "in": source s, "want": seconds | "2b" (beats), "role": hold|run|stutter|payoff|impact,
             "impact": source s of the hit frame (optional), "speed": 1.0, ...any v3 shot keys}]
Output: a render_edl.py EDL (v3 renders it as is) whose shots carry "in", "dur" plus integer "in_frame",
"dur_frames", "start_frame", the accent each cut sits on, a "hits" list (strong accents inside shots, phrase
marks and off-beat hits that need a flash/punch/SFX) and a "report" (rule checks).

Rules (references/cuts.md):
 1 cut frame = floor(attack*fps) - lead, lead 0..2 frames at 60 fps (0..1 at 30); never after the attack.
 2 each boundary snaps to the heaviest accent within +-0.5 beat of the wanted length; ties go to kicks, then nearest.
 3 lengths from the palette 0.5/1/2/4 beats (8 for payoff); stutters 8-15 frames at 60 fps, 2-4 per burst,
   only into an impact or the drop (the burst is planned BACKWARD from its target accent).
 4 runs fill whole bars; every 8-beat phrase boundary gets a cut or a hit (missing ones go to "hits").
 5 pace per section from --pace when "want" is absent (intro 2, verse 1, drop 0.5-1, payoff 8 beats).
 6 every 2-bar span with an off-beat strong onset gets a cut or a hit on it.
 7 impact alignment: in = impact - (accent frame - shot start)/fps * speed, so the hit frame sits on its accent.
 8 drawing-aware in-points: anime is drawn on 2s/3s; the in-point moves to the first frame of a new drawing.
 9 source-cut guard: no source cut in the first or last 3 frames of a shot (the in-point moves instead).
"""
import argparse, json, math, os, subprocess, sys
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def frame_of(t, fps):
    return int(math.floor(t * fps + 1e-6))


def probe(clip):
    r = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries",
                                 "stream=r_frame_rate:format=duration", "-of", "json", clip]).decode()
    j = json.loads(r)
    a, b = j["streams"][0]["r_frame_rate"].split("/")
    return float(a) / float(b), float(j["format"]["duration"])


def src_frames(clip, t0, dur, w=96, h=54):
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{max(0, t0):.4f}", "-t", f"{dur:.4f}", "-i", clip,
           "-vf", f"scale={w}:{h},format=gray", "-f", "rawvideo", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w).astype(np.float32)


def parse_pace(s):
    out = {"intro": 2, "verse": 1, "build": 1, "drop": 0.5, "payoff": 8, "outro": 2, "section": 1}
    for part in (s or "").split(","):
        if "=" in part:
            k, v = part.split("="); out[k.strip()] = float(v)
    return out


PALETTE = (0.5, 1, 2, 4, 8)


class Plan:
    def __init__(self, acc, fps, song_start, lead):
        self.fps, self.lead = fps, lead
        self.p = acc["period"]
        S = song_start - acc.get("start", 0.0)          # accents are relative to acc["start"] in the song
        self.A = [dict(a, attack=a["attack"] - S, t=a["t"] - S) for a in acc["accents"] if a["attack"] - S >= -0.05]
        self.beats = np.array([b - S for b in acc["beats"] if b - S >= -1e-6])
        self.downbeats = np.array([b - S for b in acc["downbeats"] if b - S >= -1e-6])
        self.sections = [dict(s, t=s["t"] - S) for s in acc["sections"]]
        self.drop = (acc["drop"] - S) if acc.get("drop") is not None else None

    def section_at(self, t):
        lab = self.sections[0]["label"] if self.sections else "verse"
        for s in self.sections:
            if s["t"] <= t + 1e-6:
                lab = s["label"]
        return lab

    def cut_frame(self, a):
        return frame_of(a["attack"], self.fps) - self.lead

    def snap(self, tb, win, lo_frame, wmin=2, prefer=None):
        """Heaviest accent with attack within +-win of tb whose cut frame is > lo_frame. Returns (accent|None, frame)."""
        best, bs = None, -1e9
        for a in self.A:
            if a["w"] < wmin or abs(a["attack"] - tb) > win:
                continue
            f = self.cut_frame(a)
            if f <= lo_frame:
                continue
            s = a["w"] + (0.4 if "kick" in a["kinds"] else 0) + (3 if prefer and a["kind"] in prefer else 0) \
                - 1.5 * abs(a["attack"] - tb) / win
            if s > bs:
                best, bs = a, s
        if best is None:  # fall back to the nearest grid beat / half beat
            g = np.r_[self.beats, self.beats + self.p / 2]
            g = g[np.abs(g - tb) <= win]
            g = [x for x in g if frame_of(x, self.fps) - self.lead > lo_frame]
            if not g:
                return None, max(lo_frame + 1, frame_of(tb, self.fps) - self.lead)
            x = min(g, key=lambda x: abs(x - tb))
            return {"attack": float(x), "t": float(x), "kind": "grid", "kinds": ["grid"], "w": 1}, frame_of(x, self.fps) - self.lead
        return best, self.cut_frame(best)


def want_seconds(sh, plan, t, pace, intro_hold, first):
    w = sh.get("want")
    if isinstance(w, str) and w.endswith("b"):
        return float(w[:-1]) * plan.p
    if w is not None:
        return float(w)
    if first and sh.get("role") == "hold" and intro_hold:
        return intro_hold
    if sh.get("role") == "payoff":
        return pace.get("payoff", 8) * plan.p
    beats = pace.get(plan.section_at(t), 1)
    return min(PALETTE, key=lambda x: abs(x - beats)) * plan.p


def plan_cuts(draft, plan, pace, intro_hold, log):
    """Returns the list of cut frames (len = shots+1, first 0, last = end) and the accent of each cut."""
    fps, shots = plan.fps, draft["shots"]
    n = len(shots)
    cuts, cut_acc = [0], [None]
    i = 0
    while i < n - 1:
        t = cuts[-1] / fps
        if shots[i + 1].get("role") == "stutter" or shots[i].get("role") == "stutter":
            # a burst: shots j..k-1 are stutters, k is the impact/drop shot. Plan it backward from its target.
            j = i + 1 if shots[i].get("role") != "stutter" else i
            k = j
            while k < n and shots[k].get("role") == "stutter":
                k += 1
            nst = k - j
            slen = min(15, max(8, round(plan.p / 2 * fps))) / fps if plan.p / 2 * fps <= 15.5 else 12 / fps
            if j > i:  # shot i ends where the burst starts; its nominal end:
                nominal_end = t + want_seconds(shots[i], plan, t, pace, intro_hold, i == 0) + nst * slen
            else:
                nominal_end = t + nst * slen
            # target = the drop if it is near, else the heaviest accent near the nominal end
            if plan.drop is not None and abs(plan.drop - nominal_end) <= 2.5 * plan.p and plan.drop > t + nst * 8 / fps:
                tgt = next((a for a in plan.A if abs(a["attack"] - plan.drop) < 0.03 and a["w"] >= 5), None) or \
                      {"attack": plan.drop, "t": plan.drop, "kind": "drop", "kinds": ["drop"], "w": 5}
                tf = plan.cut_frame(tgt)
            else:
                tgt, tf = plan.snap(nominal_end, plan.p, cuts[-1] + nst * 8, wmin=3)
            inner = []
            nxt = tf
            for s in range(nst):
                tb = nxt / fps - slen
                a, f = plan.snap(tb + plan.lead / fps, 3 / fps, cuts[-1] + 7 if s == nst - 1 and j > i else -1, wmin=2)
                if a is None or not (8 <= nxt - f <= 15):
                    f = nxt - round(slen * fps)
                    a = {"attack": (f + plan.lead) / fps, "kind": "stutter", "kinds": ["stutter"], "w": 0}
                inner.append((f, a)); nxt = f
            inner.reverse()
            if j > i:
                if inner[0][0] - cuts[-1] < 8:
                    log(f"WARN shot {i + 1}: burst leaves it {inner[0][0] - cuts[-1]} frames")
            for f, a in inner:
                if f > cuts[-1]:
                    cuts.append(f); cut_acc.append(a)
            cuts.append(tf); cut_acc.append(tgt)
            i = k
            continue
        L = want_seconds(shots[i], plan, t, pace, intro_hold, i == 0)
        tb = t + L
        prefer = ("drop", "section") if shots[i + 1].get("role") in ("impact", "payoff") else None
        a, f = plan.snap(tb, 0.5 * plan.p, cuts[-1] + 7, wmin=2, prefer=prefer)
        cuts.append(f); cut_acc.append(a)
        i += 1
    # last shot
    t = cuts[-1] / fps
    end = draft.get("end")
    L = (float(end) - t) if end else want_seconds(shots[-1], plan, t, pace, intro_hold, False)
    a, f = plan.snap(t + L, 0.5 * plan.p, cuts[-1] + 7, wmin=2)
    cuts.append(f); cut_acc.append(a)
    return cuts, cut_acc


def dup_runs(fr, thr=0.8):
    """True where frame i repeats frame i-1 (same drawing)."""
    d = np.r_[99, np.abs(np.diff(fr, axis=0)).mean(axis=(1, 2))]
    return d < thr


def fix_in_point(sh, n_frames, fps, plan, impact_pinned, log, si):
    from cutscan import pair_score
    clip, sp = sh["clip"], sh.get("speed", 1.0)
    sfps, sdur = probe(clip)
    need = n_frames / fps * sp
    t_in = sh["in"]
    # rule 8: first frame of a new drawing at or after the in-point
    fr = src_frames(clip, t_in, 6 / sfps)
    moved = 0
    if len(fr) > 2:
        dup = dup_runs(fr)
        # frame 0 is our in-point; if frame 0 repeats the frame before it, step to the next new drawing
        prev = src_frames(clip, max(0, t_in - 1 / sfps), 2 / sfps)
        if len(prev) >= 2 and np.abs(prev[0] - prev[1]).mean() < 0.8:
            for k in range(1, min(4, len(fr))):
                if not dup[k]:
                    moved = k; break
        if impact_pinned and moved > 1:
            moved = 0
    t_in += moved / sfps
    # rule 9: source cuts in the first/last 3 output frames
    span = src_frames(clip, t_in, need + 2 / sfps)
    m = min(len(span), int(round(need * sfps)) + 1)
    sc = [0] + [pair_score(span[q - 1].astype(np.uint8)[..., None].repeat(3, 2), span[q].astype(np.uint8)[..., None].repeat(3, 2))[0]
                for q in range(1, m)]
    hidden = []
    for q in range(1, m):
        if sc[q] > 0.35 and sc[q] >= max(sc[max(0, q - 2):q + 3]):
            of = q / sfps / sp * fps  # output frame of the source cut inside the shot
            if of < 3:
                t_in += (q + 1) / sfps; log(f"  shot {si + 1}: source cut in first 3 frames, in-point +{q + 1} src frames")
            elif of > n_frames - 3:
                t_in -= (m - q + 1) / sfps; log(f"  shot {si + 1}: source cut in last 3 frames, in-point -{m - q + 1} src frames")
            else:
                hidden.append(round(of))
    if hidden:
        log(f"  WARN shot {si + 1}: hidden source cut(s) at shot frame {hidden}: they will read as cuts; move the in-point")
    t_in = min(max(0.0, t_in), max(0.0, sdur - need - 1 / sfps))
    in_frame = int(round(t_in * sfps))
    return in_frame, sfps, moved, hidden


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("draft"); ap.add_argument("accents"); ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--lead", type=int, default=None, help="frames before the attack (default 1 at 60 fps, 0 at 30)")
    ap.add_argument("--pace"); ap.add_argument("--intro-hold", type=float)
    ap.add_argument("--fx-hits", action="store_true", help="add zoom punches on kick hits inside shots (drop + payoff)")
    ap.add_argument("--no-source-check", action="store_true"); ap.add_argument("--sheet")
    a = ap.parse_args()
    draft = json.load(open(a.draft)); acc = json.load(open(a.accents))
    fps = float(draft.get("fps", acc.get("fps", 60)))
    lead = a.lead if a.lead is not None else (1 if fps >= 50 else 0)
    if lead > (2 if fps >= 50 else 1):
        sys.exit("lead over 2 frames at 60 fps (1 at 30) breaks rule 1")
    S = draft.get("song_start", draft.get("music", {}).get("start", acc.get("start", 0.0)))
    plan = Plan(acc, fps, S, lead)
    msgs = []
    log = lambda s: (msgs.append(s), print(s))
    cuts, cut_acc = plan_cuts(draft, plan, parse_pace(a.pace), a.intro_hold, log)
    shots_out, hits = [], []
    for si, sh in enumerate(draft["shots"]):
        f0, f1 = cuts[si], cuts[si + 1]
        n = f1 - f0
        sp = sh.get("speed", 1.0)
        o = {k: v for k, v in sh.items() if k not in ("want", "impact")}
        # rule 7: impact alignment on the heaviest accent inside the shot (or the shot start)
        pinned = False
        if sh.get("impact") is not None:
            inside = [x for x in plan.A if f0 + 3 <= frame_of(x["attack"], fps) < f1 - 2 and x["w"] >= 3]
            tgt = max(inside, key=lambda x: (x["w"], -x["attack"])) if inside else None
            af = frame_of(tgt["attack"], fps) if tgt else f0 + lead
            o["in"] = sh["impact"] - (af - f0) / fps * sp
            o["impact_frame"] = af
            pinned = True
        if not a.no_source_check:
            inf, sfps, moved, hidden = fix_in_point(o, n, fps, plan, pinned, log, si)
            o["in_frame"] = inf; o["in"] = round((inf + 0.25) / sfps, 5)
            if moved:
                o["drawing_shift"] = moved
        o["start_frame"], o["dur_frames"] = f0, n
        o["dur"] = round(n / fps, 6)
        ca = cut_acc[si]
        if ca is not None:
            o["cut_on"] = {"kind": ca["kind"], "w": ca["w"], "attack": round(ca["attack"], 4),
                           "offset_frames": f0 - frame_of(ca["attack"], fps)}
        shots_out.append(o)
    # hits: heavy accents inside shots (not cut), phrase marks, off-beat rule
    cutset = set(cuts)
    end_f = cuts[-1]
    def covered(f):
        return any(abs(f - c) <= 2 for c in cutset)
    for x in plan.A:
        f = frame_of(x["attack"], fps)
        if 0 < f < end_f and not covered(f + 0) and not covered(f - lead) and x["w"] >= 4:
            hits.append({"t": round(f / fps, 4), "frame": f, "kind": x["kind"], "w": x["w"], "why": "heavy accent inside a shot"})
    p = plan.p
    for k, b in enumerate(plan.beats):
        if k % 8 == 0 and 0 < b < end_f / fps:
            f = frame_of(b, fps)
            if not covered(f - lead) and not any(abs(h["frame"] - f) <= 2 for h in hits):
                hits.append({"t": round(f / fps, 4), "frame": f, "kind": "phrase", "w": 3, "why": "8-beat phrase boundary (rule 4)"})
    off = [x for x in plan.A if "offbeat" in x["kinds"] and 0 < x["attack"] < end_f / fps]
    for bar0 in np.arange(0, end_f / fps, 8 * p):
        span = [x for x in off if bar0 <= x["attack"] < bar0 + 8 * p]
        if span and not any(covered(frame_of(x["attack"], fps) - lead) for x in span):
            x = max(span, key=lambda x: x["w"])
            f = frame_of(x["attack"], fps)
            if not any(abs(h["frame"] - f) <= 2 for h in hits):
                hits.append({"t": round(f / fps, 4), "frame": f, "kind": "offbeat", "w": 2, "why": "off-beat rule 6"})
    hits.sort(key=lambda h: h["frame"])
    edl = {k: v for k, v in draft.items() if k not in ("shots", "song_start", "end")}
    edl.setdefault("fps", fps)
    if "music" in edl:
        edl["music"]["start"] = S
    edl["shots"] = shots_out
    if a.fx_hits:
        fx = list(edl.get("fx", []))
        for h in hits:
            sec = plan.section_at(h["t"])
            if h["kind"] in ("kick", "phrase", "drop", "section") and sec in ("drop", "payoff", "build"):
                fx.append({"t": round(h["frame"] / fps, 4), "type": "zoom", "amount": 0.05, "dur": 0.2})
        for si, o in enumerate(shots_out):
            if (o.get("cut_on") or {}).get("kind") in ("drop", "section") and si:
                fx.append({"t": round(o["start_frame"] / fps, 4), "type": "shake", "px": 26, "dur": 0.3})
                fx.append({"t": round(o["start_frame"] / fps, 4), "type": "zoom", "amount": 0.12, "dur": 0.35})
        edl["fx"] = sorted(fx, key=lambda e: e["t"])
    on = [o["cut_on"] for o in shots_out[1:] if o.get("cut_on")]
    heavy = [c for c in on if c["w"] >= 2]
    lens = [o["dur_frames"] for o in shots_out]
    rep = {"lead": lead, "cuts": len(on), "cuts_on_w2plus": len(heavy), "share_w2plus": round(len(heavy) / max(1, len(on)), 3),
           "late_cuts": sum(1 for c in on if c["offset_frames"] > 0), "median_offset_frames": float(np.median([c["offset_frames"] for c in on])) if on else None,
           "cuts_per_s": round(len(on) / (end_f / fps), 2), "shot_frames": lens,
           "shot_beats": [round(n / fps / p, 2) for n in lens], "hits": len(hits), "messages": msgs}
    edl["cuts"] = [round(c / fps, 6) for c in cuts[1:-1]]
    edl["cut_hits"] = hits   # not "hits": render_edl reads that key for SFX
    edl["report"] = rep
    json.dump(edl, open(a.out, "w"), indent=1)
    if a.sheet:
        from PIL import Image, ImageDraw
        Wd, Hd = 2000, 260; L = end_f / fps
        im = Image.new("RGB", (Wd, Hd), (16, 16, 20)); d = ImageDraw.Draw(im)
        X = lambda t: int(10 + t / L * (Wd - 20))
        for b in plan.beats[plan.beats < L]:
            d.line([(X(b), 120), (X(b), 200)], fill=(60, 60, 75))
        for x in plan.A:
            if x["attack"] < L and x["w"] >= 2:
                d.rectangle([X(x["attack"]) - 1, 200 - 12 * x["w"], X(x["attack"]) + 1, 200], fill=(255, 80, 60) if "kick" in x["kinds"] else (255, 200, 60))
        cols = [(70, 130, 220), (220, 120, 60)]
        for si, o in enumerate(shots_out):
            d.rectangle([X(o["start_frame"] / fps), 20, X((o["start_frame"] + o["dur_frames"]) / fps), 90], fill=cols[si % 2])
            d.text((X(o["start_frame"] / fps) + 3, 24), f"{si + 1} {o.get('role', '')}", fill=(255, 255, 255))
        for h in hits:
            d.ellipse([X(h["t"]) - 4, 100, X(h["t"]) + 4, 108], fill=(255, 255, 255))
        d.text((10, 220), f"{rep['cuts']} cuts, {rep['share_w2plus']:.0%} on weight-2+ accents, {rep['late_cuts']} late, lead {lead} f, "
                          f"{rep['cuts_per_s']} cuts/s; dots = hits to mark", fill=(230, 230, 230))
        im.save(a.sheet)
    print(f"cutplan: {len(shots_out)} shots, {rep['cuts']} cuts, {rep['share_w2plus']:.0%} on weight-2+ accents, "
          f"{rep['late_cuts']} late, median offset {rep['median_offset_frames']} f, {len(hits)} hits -> {a.out}")


if __name__ == "__main__":
    main()
