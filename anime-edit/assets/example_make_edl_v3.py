# builds edit_v3.json: Sukuna vs Mahoraga, 9:16 full-bleed only (no window), music first.
# Song: "zany - slowed" (DJ SENSX, WiNDeiL, HRXSTAL), from 13.36 s where the 808 comes back in,
# so frame 0 is the bass hit. Song map in edit time: loud 0-7.42, bass break 7.42-9.82, bass back 9.82, loud to the end.
# Story: hook (bright red hit) -> the fight, Sukuna left / Mahoraga right -> break: red city, the sign, 1 beat of
# silence -> THE HIT on the bass return -> Sukuna walks off -> fire hold.
import json, os, csv
T = './projects/anime-edit-skill-test'
C = T + '/clips2/'
LIB = './sfx-library'
idx = [r['file'] for r in csv.DictReader(open(LIB + '/index.tsv'), delimiter='\t')]
def S(pfx):
    m = [f for f in idx if os.path.basename(f).startswith(pfx + '_')]
    assert len(m) == 1, (pfx, m); return m[0]
B = json.load(open(T + '/work2/beats_v3.json'))['beats']   # B[0] = 0.0 bass entry, B[1..] the grid
b = lambda i: B[i]
RED, WHITE = [255, 70, 50], [255, 255, 255]
L3, R3, PL, PR = 0.333, 0.667, 0.382, 0.618
BRIGHT = [1.55, 1.5, 1.5, 1.1, 1.2, 0.0]      # lift for the night shots (gain, then contrast)
def bleed(sx, sy, px, **kw):  # full-bleed 9:16 crop, subject (source fraction) on frame x px
    return dict(subject=[sx, sy], place=[px, sy], **kw)
BREAK, HIT = 7.42, b(17)          # bass cuts at 7.42, comes back on b(17) = 9.825
plan = [
  # HOOK + FIGHT 0-7.42 (song loud, bass in)
  ('m2_red_spread', 0.0, 0.0, b(3), bleed(0.5, 0.5, PR, subject_to=[0.47, 0.5], push=0.06)),                      # bright red Mahoraga, hit at 0
  ('m2_twoshot', 2.4, b(3), b(5), bleed(0.32, 0.6, L3, subject_to=[0.17, 0.6], grade=BRIGHT)),   # Sukuna small, left third
  ('m2_blue_night', 1.35, b(5), b(6), bleed(0.557, 0.55, R3, grade=BRIGHT)),                 # Mahoraga small, right third
  ('m2_dodge', 0.15, b(6), b(7), bleed(0.48, 0.5, 0.5, speed=0.7, grade=BRIGHT)),                     # both in frame: Sukuna left, Mahoraga right
  ('m2_clash', 1.0, b(7), b(8), bleed(0.22, 0.4, L3, speed=0.5)),                                    # Sukuna takes the hit, left third
  ('m2_street_run', 0.9, b(8), b(10), bleed(0.27, 0.5, L3, subject_to=[0.36, 0.5], speed=0.6, grade=BRIGHT)),  # Sukuna thrown down the road
  ('m2_punch', 0.9, b(10), b(11), bleed(0.42, 0.5, PR)),
  ('m2_train_fall', 0.0, b(11), BREAK, bleed(0.35, 0.6, R3, speed=0.75, grade=BRIGHT)),
  # BREAK 7.42-9.82: the red city, the sign, last beat silent
  ('m2_red_ewide', 2.6, BREAK, b(15), bleed(0.5, 0.4, 0.5, push=0.07, grade='none')),
  ('m2_sign', 0.6, b(15), HIT, bleed(0.5, 0.3, 0.5, push=0.08, grade='none')),
  # THE HIT on the bass return, then the aftermath
  ('m2_red_ewide', 0.98, HIT, b(19), bleed(0.45, 0.4, PR, subject_to=[0.56, 0.4], speed=0.6, grade='none')),
  ('m2_wheel_city', 0.4, b(19), b(20), bleed(0.58, 0.35, R3, grade=BRIGHT)),             # the wheel turns over the city, right third
  ('m2_sukuna_street', 1.5, b(20), b(22), bleed(0.53, 0.62, L3, grade=BRIGHT)),
  # OUTRO: Sukuna small in the fire on the left phi line, held 8 beats
  ('m2_fire_field', 0.0, b(22), b(30), bleed(0.56, 0.66, PL, subject_to=[0.55, 0.66], speed=0.8, push=0.07, grade='none')),
]
shots = []
for clip, tin, t0, t1, ex in plan:
    shots.append(dict(clip=C + clip + '.mp4', **{'in': tin}, dur=round(t1 - t0, 4), **ex))
L = sum(s['dur'] for s in shots)
fx, hits = [], []
def H(t, *layers, over=None, **kw):
    h = dict(t=round(t, 4), layers=[dict(file=S(l[0]) if isinstance(l, tuple) else S(l), **(l[1] if isinstance(l, tuple) else {})) for l in layers])
    if over is not None: h['over_db'] = over
    h.update(kw); hits.append(h)
def F(t, typ, **kw): fx.append(dict(t=round(t, 4), type=typ, **kw))
# hook: the bass comes in on frame 0
H(0.0, 'impact_05', ('sub-drop_04', {'db': -3})); F(0.0, 'flash', frames=2, color=RED); F(0.0, 'shake', px=32, dur=0.35); F(0.0, 'zoom', amount=0.08, dur=0.3)
H(b(3), 'whoosh_29')
H(b(5), 'whoosh_31')
H(b(6), 'impact_20'); F(b(6), 'shake', px=26, dur=0.25); F(b(6), 'flash', frames=1)
H(b(7), 'impact_11'); F(b(7), 'flash', frames=1, color=[255, 150, 60]); F(b(7), 'shake', px=24, dur=0.25)
H(b(8), 'whoosh_09'); F(b(8), 'blur', px=40, dur=0.12)
H(b(10), 'impact_13', ('smash_05', {'db': -4})); F(b(10), 'shake', px=28, dur=0.25)
H(b(11), 'whoosh_16')
# break
H(BREAK, ('transition_22', {'max_len': 1.0})); F(BREAK, 'flash', frames=2, color=RED)
H(b(15), 'metal-ring_03'); F(b(15), 'glow', t1=HIT, amount=0.4)
# the hit
H(HIT, 'impact_04', ('sub-drop_01', {'db': -1}), ('explosion-rumble_07', {'db': -4, 'max_len': 2.0}), over=9, duck_db=5, duck_hold=0.3)
F(HIT, 'invert', frames=3); F(HIT + 3 / 60, 'flash', frames=4); F(HIT, 'shake', px=50, dur=0.7); F(HIT, 'zoom', amount=0.15, dur=0.45)
H(b(19), 'slash_01'); F(b(19), 'blur', px=50, dur=0.12)
H(b(20), 'impact_03'); F(b(20), 'shake', px=20, dur=0.25)
H(b(22), 'impact_14'); F(b(22), 'flash', frames=2, color=[255, 150, 60])
edl = dict(
  out=T + '/test-edit-v3.mp4', size=[1080, 1920], fps=60, lufs=-14, sfx_root=LIB, sfx_over_db=4,
  music=dict(file=T + '/work2/song_zany.wav', start=13.36, gain_db=0, duck_db=3, fade_in=0, fade_out=1.8,
             dropouts=[[b(16), HIT - 0.01]]),
  shots=shots, fx=fx, hits=hits,
  text=[
    dict(t=b(3), t1=b(6) - 0.02, words=[['SUKUNA', b(3), RED], ['VS', b(4), WHITE], ['MAHORAGA', b(5), WHITE]],
         y=0.2, size=96, stroke=6, glow=10),
    dict(t=b(25), t1=L + 1, words=[['the', b(25)], ['king', b(25) + 0.3], ['of', b(25) + 0.6], ['curses', b(25) + 0.9]],
         caps=False, x=0.62, y=0.28, size=76, stroke=5, glow=12, font='poppins'),
  ],
)
edl['global'] = dict(vignette=0.25, grade='punch')
out = T + '/work2/edit_v3.json'
json.dump(edl, open(out, 'w'), indent=1)
print('shots', len(shots), 'len', round(L, 3), 'hits', len(hits), 'fx', len(fx), '->', out)
print('cuts', [round(sum(s['dur'] for s in shots[:i]), 3) for i in range(len(shots))])
print('sections 0,%.3f,%.3f,%.3f,%.3f' % (BREAK, HIT, b(22), L))
