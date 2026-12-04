# builds edit_v2.json: Sukuna vs Mahoraga, 23.4 s, 9:16, "two faced - slowed" (purc) from 16 beats before its drop.
# Story: build (where are we, who are they) -> drop (the fight, mediums, one focus: the exchange)
# -> payoff (the domain: red city, the sign, the hit) -> outro (Sukuna alone in the fire, held).
import json, os, csv, sys
T = './projects/anime-edit-skill-test'
C = T + '/clips2/'
LIB = './sfx-library'
idx = [r['file'] for r in csv.DictReader(open(LIB + '/index.tsv'), delimiter='\t')]
def S(pfx):
    m = [f for f in idx if os.path.basename(f).startswith(pfx + '_')]
    assert len(m) == 1, (pfx, m); return m[0]
B = json.load(open(T + '/work2/beats_v2.json'))['beats']
b = lambda i: B[i]
RED, WHITE = [255, 70, 50], [255, 255, 255]
PHI_L, PHI_R, TH_L, TH_R = 0.382, 0.618, 0.333, 0.667
# window: keep a medium a medium (a full 9:16 crop of this 2.2:1 source keeps 25% of the width = 3 to 4x closer)
WIN = dict(fit=True, fit_w=0.6, push_c=[0.5, 0.5])
def bleed(sx, sy, px):  # full-bleed vertical crop with the subject on a vertical power line
    return dict(subject=[sx, sy], place=[px, sy])
plan = [
  # BUILD b0-16: four 4-beat shots, slow pushes; screen geography kept from the source fight: Sukuna left, Mahoraga right
  ('m2_blue_night', 0.55, 0, 4, dict(**bleed(0.6, 0.55, PHI_R), push=0.05, grade='none')),
  ('m2_wheel_city', 0.0, 4, 8, dict(fit=True, fit_w=0.6, focus=0.5, speed=0.76, push=0.05, push_c=[0.5, 0.5], grade='punch')),
  ('m2_sukuna_street', 1.5, 8, 12, dict(**bleed(0.52, 0.62, PHI_L), push=0.05, grade='none')),
  ('m2_twoshot', 2.3, 12, 16, dict(fit=True, fit_w=0.95, focus=0.5, speed=0.88, push=0.04, push_c=[0.5, 0.5], grade='none')),
  # DROP b16-30: mediums in a window, 1-2 beats, the exchange in story order
  ('m2_clash', 0.35, 16, 18, dict(**WIN, subject=[0.5, 0.5], place=[0.5, 0.5])),
  ('m2_street_run', 0.85, 18, 19, dict(**bleed(0.3, 0.5, PHI_L))),
  ('m2_punch', 0.0, 19, 21, dict(**WIN, subject=[0.3, 0.5], place=[0.4, 0.5])),
  ('m2_dodge', 0.15, 21, 22, dict(**WIN, subject=[0.45, 0.5], place=[0.5, 0.5])),
  ('m2_strike', 0.0, 22, 23, dict(**WIN, subject=[0.5, 0.5], place=[0.5, 0.5])),
  ('m2_leap', 0.2, 23, 25, dict(**WIN, subject=[0.5, 0.5], place=[0.5, 0.5])),
  ('m2_red_spread', 0.2, 25, 28, dict(fit=True, fit_w=0.7, subject=[0.5, 0.5], place=[0.5, 0.5], push=0.04, push_c=[0.5, 0.5], grade='none')),
  ('m2_train_fall', 0.0, 28, 30, dict(**bleed(0.33, 0.6, PHI_L), speed=0.62)),
  # PAYOFF b30-38: establish the red city, then the sign, 1 beat of silence, the hit
  ('m2_red_ewide', 2.6, 30, 33, dict(**bleed(0.5, 0.4, 0.5), push=0.06, grade='none')),
  ('m2_sign', 0.6, 33, 36, dict(fit=True, fit_w=0.65, subject=[0.5, 0.3], place=[0.5, 0.3], push=0.08, push_c=[0.5, 0.42], grade='none')),
  ('m2_red_ewide', 0.98, 36, 38, dict(fit=True, fit_w=0.7, subject=[0.4, 0.4], place=[0.5, 0.4], speed=0.8, push_c=[0.5, 0.5], grade='none')),
  # OUTRO b38-46: Sukuna small in the fire on the left phi line, held 8 beats, music fades
  ('m2_fire_field', 0.0, 38, 46, dict(**bleed(0.56, 0.66, PHI_L), subject_to=[0.55, 0.66], speed=0.94, push=0.07, grade='none')),
]
shots = []
for clip, tin, i0, i1, ex in plan:
    t0 = 0.0 if i0 == 0 else b(i0)
    shots.append(dict(clip=C + clip + '.mp4', **{'in': tin}, dur=round(b(i1) - t0, 4), **ex))
L = sum(s['dur'] for s in shots)
fx, hits = [], []
def H(t, *layers, over=None, **kw):
    h = dict(t=round(t, 4), layers=[dict(file=S(l[0]) if isinstance(l, tuple) else S(l), **(l[1] if isinstance(l, tuple) else {})) for l in layers])
    if over is not None: h['over_db'] = over
    h.update(kw); hits.append(h)
def F(t, typ, **kw): fx.append(dict(t=round(t, 4), type=typ, **kw))
# build: soft, no flashes
H(0.0, 'impact_06', over=5)
H(b(4), 'whoosh_29', over=3); H(b(8), 'whoosh_31', over=3)
H(b(12), ('glitch_01', {'db': -2}), over=4)
# drop
H(b(16), 'impact_05', ('sub-drop_04', {'db': -2}), over=10); F(b(16), 'flash', frames=2); F(b(16), 'shake', px=30, dur=0.3)
H(b(18), 'impact_20'); F(b(18), 'shake', px=24, dur=0.25)
H(b(19), 'impact_13', ('smash_05', {'db': -4})); F(b(19), 'shake', px=28, dur=0.25)
H(b(21), 'whoosh_09'); F(b(21), 'blur', px=40, dur=0.12)
H(b(22), 'impact_11'); F(b(22), 'flash', frames=1, color=[255, 150, 60]); F(b(22), 'shake', px=26, dur=0.25)
H(b(23), 'slash_01'); F(b(23), 'blur', px=50, dur=0.12)
H(b(25), 'impact_03'); F(b(25), 'flash', frames=2, color=RED); F(b(25), 'shake', px=34, dur=0.3)
H(b(26), 'impact_15', ('sub-drop_03', {'db': -3, 'max_len': 0.7})); F(b(26), 'flash', frames=2, color=[255, 150, 60]); F(b(26), 'shake', px=24, dur=0.25)
H(b(28), 'whoosh_16', over=5)
# payoff
H(b(30), ('transition_22', {'max_len': 1.0}), over=6)
H(b(33), 'metal-ring_03', over=6); F(b(33), 'glow', t1=b(35), amount=0.4)
H(b(36), 'impact_04', ('sub-drop_01', {'db': -1}), ('explosion-rumble_07', {'db': -4, 'max_len': 2.0}), over=12, duck_db=9, duck_hold=0.4)
F(b(36), 'invert', frames=3); F(b(36) + 3 / 60, 'flash', frames=4); F(b(36), 'shake', px=50, dur=0.7); F(b(36), 'zoom', amount=0.15, dur=0.45)
# outro
H(b(38), 'impact_14', over=5)
edl = dict(
  out=T + '/test-edit-v2.mp4', size=[1080, 1920], fps=60, lufs=-14, sfx_root=LIB, sfx_over_db=7,
  music=dict(file=T + '/work2/song_twofaced.wav', start=23.684, gain_db=0, duck_db=6, fade_in=0, fade_out=2.2,
             dropouts=[[b(35), b(36) - 0.01]]),
  shots=shots, fx=fx, hits=hits,
  text=[
    # title in the empty fill above the window, words on the beats
    dict(t=b(12), t1=b(16) - 0.02, words=[['SUKUNA', b(12), RED], ['VS', b(13), WHITE], ['MAHORAGA', b(14), WHITE]],
         y=0.2, size=96, stroke=6, glow=10),
    # end card in the negative space opposite Sukuna (he sits on the right phi line)
    dict(t=b(42), t1=L + 1, words=[['the', b(42)], ['king', b(42) + 0.25], ['of', b(42) + 0.5], ['curses', b(42) + 0.75]],
         caps=False, x=0.6, y=0.28, size=76, stroke=5, glow=12, font='poppins'),
  ],
)
edl['global'] = dict(vignette=0.25, grade='punch')
out = T + '/work2/edit_v2.json'
json.dump(edl, open(out, 'w'), indent=1)
print('shots', len(shots), 'len', round(L, 3), 'hits', len(hits), 'fx', len(fx), '->', out)
print('sections 0,%.3f,%.3f,%.3f,%.3f' % (b(16), b(30), b(38), L))
