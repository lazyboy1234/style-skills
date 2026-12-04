# RESTORED 2026-12-02 as the documented example: a byte-for-byte copy of the Sukuna v3 generator
# (./projects/sukuna-sayu-edit/work/make_edl_v3.py), checked to rebuild that
# project's work/edit_v3.json exactly. Copy it into a new project and change it; it is a pattern, not a template.
# What to copy: the CF() grid helper, B()/fr() beat and frame rounding, S() SFX lookup, H()/F() hit and fx helpers,
# the per-section plan block. What NOT to copy: its subject/place crops (several sat on thirds with no motive and
# were re-centred in v4, see v4/receipt-v4.md) and the v2 plan lines below that still mention speed lines and a text
# slam (v3 removed both). The newer story cut is v5/make_edl_v5.py in the same project (see
# references/creative-direction.md, case study).
# v3 (owner on v2: "now the effects with speed linem and text got weird it just needs better wide shots and like it
# needs like waht I call when a color filter is applied oyu gotta time that too"). Same cuts, camera and SFX as v2.
# Changes: (1) no speed lines, no text slam (the 3 reference edits show no speed-line overlay; their text cards
# carry spoken voice lines, which this edit has none of; template shot 23's speed lines are drawn in the manga
# panel itself). (2) Wides: 10 shots swapped for full-figure or establishing wides (verse 2, 3, 4, 5, 7, 9; later 13,
# 19, 21, 22), subject on a third, filling 9:16. (3) Every colour filter is a timed event: start and end on a beat,
# half beat, drop, kick or section change (COLOUR SCRIPT below; checked by synccheck's filter track).
#
# (v2 header) Builds edit_v2.json: v1's 28-shot cut plan and footage (cuts on the same frames, song from frame 0) plus
# audio-driven motion (motion_v2.json from the skill's motion.py), the skill's effects library and an SFX layer.
# Owner on v1: "idk give more effects and stuff use whatever u wnana use as many as u want" and
# "idk the effects seem weak comapred ot the audio movemenr wise idk".
#
# CREATIVE DIRECTOR (section concepts, written before cutting; skill step "Direct")
#  A 0.00-7.10   verse, energy ~0.35. Focus: Sukuna watching. Signature: slow red push, roll ticks on the backbeat,
#                light leaks over the face holds. Flashes alternate red/white; whooshes under the music. Saved: invert,
#                impact frames, speed lines, letterbox, shake ring.
#  B 7.10-10.45  the breath (energy dips to 0.05 at 8.2, then climbs). Focus: Sukuna and Jogo face off. Signature:
#                a speed ramp that slows on the smirk then rips into the bass; scanline glitch at 9.10.
#  C 10.45-11.65 bass entry, three hits. Focus: the blast. Signature: zoom-through into a white-out + shock ring,
#                RGB shake on the hand, a 3-panel split on Jogo's eye.
#  D 11.65-14.52 strobe and sign. Focus: Sukuna's hands. Signature: manga ink strobe (impact frames), motion-blurred
#                hand swing, bloom on the eyes, pixel glitch into the sign; spin transition out of the strobe.
#  E 14.52-17.97 single-beat run. Focus: speed. Signature: whip pans with directional blur, a datamosh cut,
#                speed lines on the leap, the grin held with a ramp and one text slam.
#  F 17.97-19.02 PAYOFF on the bass return. Biggest effects only here: invert frame, ink frames, flash cluster,
#                shock ring, speed lines, letterbox slam, the heaviest punch and shake; trailer boom + sub-drop.
#  G 19.02-21.30 outro. Focus: fire in the hand. Signature: film burn into the fire, bloom, warm leak, fade to black.
# Camera (run before this script, in work/):
#   uv run motion.py sound60.wav --start 3.597 --dur 21.3 --cuts planned.json --beats song60_beats.json --beats-song-time
#     --no-whip 10.45,11.65,12.7,14.367,14.517,15.867,17.967,18.117,20.817 --drops 10.457,18.123
#     --sections motion_sections_v2.json -o motion_v2.json --plot motion_v2.png     (sections: verse 0-10.45 gain 2.2)
import json, os, csv
E = './projects/sukuna-sayu-edit'
C = E + '/clips/'
LIB = './sfx-library'
FPS = 60
def CP(name):
    for c in (C + name + '.mp4', C + 'raw/' + name + '.webm', C + 'raw/' + name + '.mp4'):
        if os.path.exists(c): return c
    raise SystemExit('missing clip ' + name)
GR = json.load(open(E + '/work/grades.json'))
idx = [r['file'] for r in csv.DictReader(open(LIB + '/index.tsv'), delimiter='\t')]
def S(p):
    m = [f for f in idx if os.path.basename(f).startswith(p + '_')]
    assert len(m) == 1, (p, m); return m[0]
RED, WHITE, BLACK, BLUE, PURPLE = [255, 40, 40], [255, 255, 255], [0, 0, 0], [110, 150, 255], [175, 80, 255]
fr = lambda t: round(t * FPS) / FPS
f1 = 1 / FPS
P = [0.0, 1.883, 2.803, 3.703, 4.603, 5.503, 6.403, 7.303, 8.203, 9.103,
     10.457, 10.686, 10.916, 11.653, 11.803, 12.703, 13.603, 14.373, 14.523, 14.963, 15.423, 15.863, 16.323, 16.763,
     17.970, 18.123, 19.023, 20.823, 21.300]
P = [fr(t) for t in P]
# v1 plan with the v2 shot fixes: 1 (crop above the lit lower face), 17 and 18 (bright grade), 24 (red grade, ramp)
BRIGHT_SIGN = [1.22, 0.95, 0.9, 1.3, 1.15, -0.02]
GRIN_RED = [3.0, 1.0, 0.78, 1.3, 1.1, 0.08]     # preview read near black (luma 0.04); this measures 0.17 on the grin
plan = [
 (1,  's01_face',   0.42, dict(speed=0.15, subject=[0.4, 0.42], place=[0.5, 0.62], scale=1.7, grade=[1.05, 0.82, 0.78, 1.25, 1.1, -0.06])),
 (2,  'w_corridor', 1.00, dict(subject=[0.52, 0.5], place=[0.64, 0.5], grade=[1.55, 1.5, 1.5, 1.1, 1.2, 0.0])),   # WIDE full figure, Shibuya station
 (3,  'w_skyline',  0.05, dict(subject=[0.47, 0.72], place=[0.5, 0.667], scale=1.1, grade='none')),   # EWIDE burning skyline
 (4,  'w_corridor', 2.00, dict(subject=[0.52, 0.45], place=[0.6, 0.45], scale=1.15, push=0.05, grade=[1.55, 1.5, 1.5, 1.1, 1.2, 0.0])),  # WIDE same panel continued, desaturated (template shots 2 to 4)
 (5,  'w_flame',    0.00, dict(speed=0.82, subject=[0.48, 0.5], place=[0.36, 0.5], grade='none')),  # WIDE full figure in the flames
 (6,  's05b_face',  0.63, dict(speed=0.7, subject=[0.56, 0.45], place=[0.5, 0.45], scale=1.1, push=0.05)),
 (7,  'w_spiral',   1.60, dict(subject=[0.55, 0.55], place=[0.62, 0.6], grade=[1.25, 1.2, 1.15, 1.1, 1.05, 0.02])),  # WIDE looking up the ruin spiral
 (8,  's08_two',    0.30, dict(subject=[0.52, 0.4], place=[0.5, 0.4], push=0.05)),
 (9,  'w_lava',     0.00, dict(speed=0.98, subject=[0.5, 0.62], place=[0.4, 0.667], scale=1.3, grade='none')),  # WIDE silhouette in the lava
 (10, 's10_smirk',  0.60, dict(subject=[0.5, 0.4], place=[0.5, 0.45], scale=1.25, ramp=[[0, 1.0], [0.55, 0.3], [0.88, 0.3], [1, 2.4]])),
 (11, 'm2_blue_night', 0.0, dict(subject=[0.5, 0.5], place=[0.5, 0.5])),
 (12, 's12_hand',   0.30, dict(subject=[0.5, 0.5], place=[0.5, 0.5])),
 (13, 'w_pillar',   0.50, dict(subject=[0.55, 0.5], place=[0.4, 0.5], grade='none')),   # EWIDE fire pillar over the city
 (14, 'STROBE14',   0, {}),
 (15, 's15_handball', 0.15, dict(subject=[0.42, 0.5], place=[0.5, 0.5], subject_to=[0.6, 0.5], ramp=[[0, 0.6], [0.45, 1.9], [1, 0.7]])),
 (16, 's16_eyes',   0.10, dict(subject=[0.53, 0.3], place=[0.5, 0.35], push=0.06)),
 (17, 'm2_sign',    0.60, dict(subject=[0.5, 0.45], place=[0.5, 0.45], grade=BRIGHT_SIGN)),
 (18, 'm2_sign',    1.37, dict(subject=[0.5, 0.45], place=[0.5, 0.45], grade=BRIGHT_SIGN)),
 (19, 'w_shrine',   0.10, dict(subject=[0.5, 0.42], place=[0.5, 0.333], grade='none')),  # WIDE Malevolent Shrine
 (20, 'm2_sign',    2.00, dict(subject=[0.5, 0.4], place=[0.5, 0.42], scale=1.15, push=-0.05)),
 (21, 'w_shibuya',  0.80, dict(subject=[0.49, 0.55], place=[0.36, 0.55], grade='none')),  # EWIDE Shibuya from above at night (v2's dark wheel-city frame read as a black blob)
 (22, 'm2_fire_field', 0.80, dict(subject=[0.52, 0.72], place=[0.5, 0.667], scale=1.35, grade='none')),  # WIDE Sukuna in the fire field
 (23, 's23_leap',   0.30, dict(subject=[0.55, 0.3], place=[0.5, 0.35], ramp=[[0, 2.0], [1, 0.6]])),
 (24, 's24_grin',   0.25, dict(subject=[0.44, 0.45], place=[0.5, 0.45], push=0.07, grade=GRIN_RED, ramp=[[0, 0.3], [0.75, 0.42], [1, 1.4]])),
 (25, 's26_hand',   0.35, dict(subject=[0.6, 0.45], place=[0.5, 0.45], grade=[1.0, 1.0, 1.0, 0.8, 0.1, 0.25])),
 (26, 's26_hand',   0.50, dict(subject=[0.6, 0.45], place=[0.5, 0.45], push=0.04)),
 (27, 's27_fire',   0.50, dict(subject=[0.5, 0.55], place=[0.5, 0.5], push=0.05, ramp=[[0, 1.6], [0.2, 0.5], [1, 0.8]])),
 (28, 'black',      0.0, dict(autocrop=False)),
]
assert len(plan) == len(P) - 1 == 28
shots, fx, hits = [], [], []
def F(t, typ, **kw): fx.append(dict(t=round(t, 4), type=typ, **kw))
def H(t, over, *layers, duck=0, hold=0.12):
    hits.append(dict(t=round(t, 4), over_db=over, duck_db=duck, duck_hold=hold,
                     layers=[dict(file=S(l[0]), **l[1]) if isinstance(l, tuple) else dict(file=S(l)) for l in layers]))
for i, (n, clip, tin, ex) in enumerate(plan):
    t0, t1 = P[i], P[i + 1]
    g = GR.get(str(n), 'none')
    if clip == 'STROBE14':   # 3 panels, 3 frames each, as manga ink impact frames (v1 was inverted; v2 keeps invert for the payoff)
        sub = [('s24_grin', 0.4, [0.47, 0.45]), ('m2_sign', 2.3, [0.5, 0.4]), ('s16_eyes', 0.6, [0.53, 0.3])]
        d = round((t1 - t0) / 3 * FPS) / FPS
        for k, (c2, i2, sj) in enumerate(sub):
            dd = d if k < 2 else round(t1 - t0 - 2 * d, 4)
            shots.append(dict(clip=CP(c2), **{'in': i2}, dur=round(dd, 4), subject=sj, place=[0.5, 0.45], grade='none', tshot=n))
        F(t0, 'impact_frame', frames=round((t1 - t0) * FPS), alternate=True)
        continue
    ex = dict(ex); g = ex.pop('grade', g)
    shots.append(dict(clip=CP(clip), **{'in': tin}, dur=round(t1 - t0, 4), grade=g, tshot=n, **ex))
T = {n: P[i] for i, (n, *_) in enumerate(plan)}
END = {n: P[i + 1] for i, (n, *_) in enumerate(plan)}
# ---- COLOUR SCRIPT (v3): every colour filter is an event placed like a cut. CF() refuses a start or end that is
# not on the grid (beat, half beat, drop, kick, section change, planned cut), within 1 ms. Hard snaps on kicks and
# drops; the one eased blend is the B swell into the first drop. Template reference: shots 2 to 4 of the
# stealthy.vfx template are one panel that snaps natural, red tint, desaturated grey on three cuts.
FG = json.load(open(E + '/work/plan_grid_v3.json'))['filter_grid']
GRID = sorted(set([round(x, 4) for k in ('beat', 'half', 'drop', 'kick', 'section') for x in FG[k]] + [round(x, 4) for x in P]))
def on_grid(t):
    assert min(abs(t - g) for g in GRID) < 0.001, f'filter time {t} is off the grid'
    return t
def CF(t0, t1, typ, **kw):
    on_grid(t0); on_grid(t1)
    if typ in ('grade', 'glow', 'mono'): F(t0, typ, t1=round(t1, 4), **kw)
    else: F(t0, typ, dur=round(t1 - t0, 4), **kw)
RED_WASH = dict(grade='sukuna_blood', mix=0.4)
DESAT = [1.0, 1.0, 1.0, 1.05, 0.12, 0.04]
# ---- A: verse ----
CF(0.0, END[1], 'glow', amount=0.45)
CF(0.083, T[2], 'leak', amount=0.45, **{'from': [-0.2, 0.1], 'to': [0.5, 0.0]})
F(0.0, 'vignette_pulse', dur=0.5, amount=0.6)
F(T[2], 'flash', frames=2, color=WHITE)
F(T[3], 'flash', frames=1, color=RED); F(T[3], 'chroma', px=10, dur=0.15)
CF(T[3], END[3], 'grade', grade='sukuna_blood', mix=0.85)              # red tint snap (template shot 3)
F(T[4], 'flash', frames=2, color=WHITE)
CF(T[4], END[4], 'grade', grade=DESAT)                                  # desaturated grey snap (template shot 4)
F(T[5], 'flash', frames=1, color=RED)
CF(T[5], T[7], 'leak', amount=0.4, color=[255, 70, 40], **{'from': [1.1, 0.7], 'to': [0.3, 0.4]})
CF(T[5], END[5], 'grade', **RED_WASH); CF(T[6], END[6], 'grade', **RED_WASH)
F(T[6], 'flash', frames=1, color=BLACK); F(T[6], 'rgb_shake', px=12, dur=0.15)
F(T[7], 'flash', frames=2, color=RED)
CF(6.863, END[7], 'grade', grade='sukuna_blood', mix=0.75)             # red snaps on mid-shot on the beat
F(6.863, 'chroma', px=8, dur=0.15)
# ---- B: the breath ----
F(T[8], 'flash', frames=1, color=WHITE); F(T[8], 'echo', dur=0.5, amount=0.35, power=1)
F(T[9], 'flash', frames=1, color=RED); F(T[9], 'scanline', dur=0.22, px=70)
CF(T[9], END[9], 'grade', **RED_WASH)
F(T[10], 'letterbox', t1=END[10] - 0.08, size=0.1); CF(T[10], END[10], 'glow', amount=0.35)
CF(T[10], END[10], 'grade', grade=DESAT, ease_in=10.003 - T[10])     # the swell: eased to grey by beat 10.003, snaps off on the drop
# ---- C: bass entry ----
F(T[11], 'zoom_through', dur=0.1, amount=0.5, blur=0.22)
F(T[11], 'flash', frames=7, color=WHITE); F(T[11], 'shake_ring', dur=0.35, px=50, c=[0.5, 0.5])
CF(T[11], END[11], 'bloom', amount=1.0)
F(T[11], 'shake', px=26, dur=0.3)
F(T[12], 'flash', frames=1, color=RED); F(T[12], 'rgb_shake', px=26, dur=0.2)
CF(T[12], END[12], 'glow', amount=0.5); CF(T[12], END[12], 'grade', grade='sukuna_blood', mix=0.6)
F(T[13], 'split', t1=T[13] + 0.25, n=3); F(T[13], 'flash', frames=1, color=WHITE); F(T[13], 'vignette_pulse', dur=0.4, amount=0.8)
# ---- D: strobe and sign ----
F(T[15], 'flash', frames=2, color=RED); F(T[15] + 0.3, 'mblur', px=70, angle=0, dur=0.25, power=0.8)
CF(T[15], END[15], 'grade', **RED_WASH)
F(END[15] - 0.12, 'radial_blur', amount=0.14, dur=0.12)
F(T[16], 'flash', frames=1, color=WHITE)
CF(T[16], END[16], 'bloom', amount=0.8, decay=False, tint=[255, 120, 100]); CF(T[16], END[16], 'grade', **RED_WASH)
F(T[17], 'pixelate', dur=0.12, block=50); CF(T[17], END[17], 'glow', amount=0.35)
for k, c in enumerate([WHITE, RED, WHITE, RED, WHITE, BLACK, WHITE, RED, BLACK]):   # strobe 18
    F(T[18] + k * f1, 'flash', frames=1, color=c)
# ---- E: single-beat run ----
F(T[19], 'spin', dur=0.1, angle=60)
CF(T[19], END[19], 'grade', grade='mono')                              # black and white snap on the section change (the Shrine)
F(T[20], 'flash', frames=2, color=RED); F(T[20], 'chroma', px=16, dur=0.22)
CF(T[20], END[20], 'grade', **RED_WASH)
F(T[21], 'datamosh', dur=0.2, block=36); CF(T[21], END[21], 'glow', amount=0.4)
F(T[22], 'whip', dur=0.08, dir=1, amount=0.35)
CF(T[22], END[22], 'grade', **RED_WASH)
F(T[23], 'flash', frames=1, color=WHITE)
F(T[23], 'mblur', px=60, angle=60, dur=0.2)
F(T[24], 'flash', frames=2, color=BLUE); CF(T[24], END[24], 'glow', amount=0.45)
F(17.203, 'rgb_shake', px=18, dur=0.15); F(17.203, 'scanline', dur=0.15, px=50)
CF(17.203, 17.663, 'grade', grade='mono')                              # grin goes black and white on the beat, red again on the next
F(17.663, 'echo', dur=round(END[24] - 17.663, 4), amount=0.4, power=0)
# ---- F: payoff ----
for k, c in enumerate([WHITE, WHITE, WHITE, None, None, None, WHITE, WHITE, WHITE]):        # strobe 25
    if c: F(T[25] + k * f1, 'flash', frames=1, color=c)
F(T[26], 'invert', frames=1)
F(T[26] + f1, 'impact_frame', frames=2, invert=False)
F(T[26] + 3 * f1, 'flash', frames=4, color=WHITE)
F(T[26] + 7 * f1, 'flash', frames=2, color=RED)
CF(T[26], END[26], 'grade', grade='sukuna_blood', mix=0.7)            # hard red on the bass return
F(T[26], 'shake_ring', dur=0.45, px=80, c=[0.5, 0.45]); F(T[26], 'shake', px=60, dur=0.5); F(T[26], 'zoom', amount=0.3, dur=0.4)
F(T[26], 'letterbox', t1=END[26] - 0.1, size=0.12)
# ---- G: outro ----
CF(18.803, END[26], 'film_burn', side='right', amount=0.7)            # half beat to the cut
CF(T[27], END[27], 'bloom', amount=0.6, decay=False, tint=[255, 170, 90])
CF(19.483, END[27], 'leak', amount=0.4, **{'from': [1.0, 0.1], 'to': [0.2, 0.3]})
F(19.943, 'flash', frames=2, color=PURPLE); F(19.943, 'chroma', px=12, dur=0.4); F(19.943, 'rgb_shake', px=14, dur=0.2)
CF(19.943, 20.383, 'grade', grade='purple', mix=0.8)                  # purple tint for one beat

# ---- SFX: every sound on a cut, flash or hit frame. Whoosh/transition/slash/glitch/electric at -9 (under the
# music), impacts and sub-drops above it only on the big beats (bass hits, strobe landings, payoff, fire).
H(0.0, -4, 'sub-drop_06')
H(T[2], -9, 'whoosh_30'); H(T[3], -9, 'slash_15'); H(T[4], -9, 'transition_22'); H(T[5], -9, 'whoosh_31')
H(T[6], -9, 'glitch_13'); H(T[7], -9, 'whoosh_14'); H(T[8], -9, 'whoosh_29'); H(T[9], -9, 'glitch_05')
H(T[11], 2, ('impact_06', dict(max_len=0.6)), ('sub-drop_04', dict(db=-2, max_len=0.9)), duck=2, hold=0.15)
H(T[12], 1, ('impact_03', dict(max_len=0.5)), ('glitch_01', dict(db=-6)), duck=1)
H(T[13], 1, ('impact_29', dict(max_len=0.6)), ('sub-drop_06', dict(db=-3, max_len=0.7)), duck=1)
H(T[14], -9, 'glitch_14')
H(T[15], 1, ('impact_12', dict(max_len=0.6)), duck=1)
H(T[16], -9, 'whoosh_32'); H(T[17], -9, 'glitch_15')
H(T[18], -9, 'glitch_02')
H(T[19], 1, ('impact_39', dict(max_len=0.4)), duck=1)
H(T[20], -9, 'slash_05'); H(T[21], -9, 'glitch_11'); H(T[22], -9, 'whoosh_35'); H(T[23], -9, 'whoosh_28')
H(T[24], -1, ('impact_13', dict(max_len=0.4)), duck=0)
H(17.203, -9, 'electric_01')
H(T[25], -9, 'glitch_12')
H(T[26], 3.5, ('impact_04', dict(max_len=0.8)), ('sub-drop_01', dict(db=-3, max_len=1.2)), ('explosion-rumble_10', dict(db=-8, max_len=0.85)), duck=3, hold=0.3)
H(T[27], -1, ('impact_14', dict(max_len=0.8)), ('whoosh_33', dict(db=-8)), duck=1)
H(19.943, -9, 'electric_16')
H(T[28], -9, 'whoosh_34')
hits[:] = [h for h in hits if h]
edl = dict(
  out=E + '/edit-v3.mp4', size=[1080, 1920], fps=FPS, lufs=-10, crf=16, sfx_root=LIB, sfx_ref='local',
  music=dict(file=E + '/work/sound60.wav', start=3.597, gain_db=0, duck_db=3, fade_in=0, fade_out=0.45, dropouts=[]),
  camera=E + '/work/motion_v3.json', camera_gain=1.3, shutter=0.5,
  shots=shots, fx=fx, hits=hits, text=[])
edl['global'] = dict(vignette=0.0, grade='none')
json.dump(edl, open(E + '/work/edit_v3.json', 'w'), indent=1)
# busiest 5 s: most cuts + fx + hits per window (for the preview)
ev = [s for s in P] + [e['t'] for e in fx] + [h['t'] for h in hits]
best = max(((sum(1 for t in ev if a <= t < a + 5), a) for a in [x / 10 for x in range(0, 164)]))
print('shots', len(shots), 'fx', len(fx), 'hits', len(hits), 'busiest 5 s from', best[1], 'events', best[0])
print('fx types', len(set(e['type'] for e in fx)), sorted(set(e['type'] for e in fx)))
