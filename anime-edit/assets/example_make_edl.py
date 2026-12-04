# builds edit.json for the skill test (Gojo vs Sukuna, 18.3 s, 9:16, Tikman from its drop at 29.52 s)
import json, os, csv
T = './projects/anime-edit-skill-test'
C = './projects/intro-v2/clips/'
LIB = './sfx-library'
idx = [r['file'] for r in csv.DictReader(open(LIB + '/index.tsv'), delimiter='\t')]
def S(pfx):
    m = [f for f in idx if os.path.basename(f).startswith(pfx + '_')]
    assert len(m) == 1, (pfx, m); return m[0]
B = json.load(open(T + '/work/beats.json'))['beats']
b = lambda i: B[i]
BLUE, PURP, RED, WHITE = [110, 170, 255], [200, 120, 255], [255, 70, 50], [255, 255, 255]
# shots: (clip, in, beat_from, beat_to, extra)
plan = [
  ('f_eye', 0.15, 0, 1, dict(speed=0.65, focus=0.45, grade='gojo', push=0.05)),
  ('f_sukuna_grin', 0.45, 1, 2, dict(focus=0.62, grade='sukuna', push=0.06)),
  ('f_gojo_profile', 0.3, 2, 4, dict(focus=0.42, grade='gojo', push=0.08)),
  ('m_sukuna_yell', 0.5, 4, 6, dict(speed=0.85, focus=0.5, grade='sukuna', push=0.05)),
  ('f_sukuna_laugh', 0.0, 6, 8, dict(speed=0.8, focus=0.45, grade='sukuna')),
  ('f_gojo_sign', 0.6, 8, 10, dict(speed=0.85, focus=0.33, grade='gojo', push=0.06)),
  ('f_ring', 0.0, 10, 12, dict(focus=0.5, grade='purple')),
  ('v_purple', 2.3, 12, 14, dict(speed=0.75, focus=0.5, grade='purple')),
  ('v_pillar', 1.6, 14, 16, dict(focus=0.5, grade='purple', push=0.05)),
  ('f_clash', 0.2, 16, 17, dict(focus=0.5, grade='punch')),
  ('f_red_fist', 0.0, 17, 18, dict(focus=0.38, grade='sukuna')),
  ('f_red_hit', 0.0, 18, 19, dict(focus=0.5, grade='sukuna')),
  ('m_slash', 0.15, 19, 20, dict(focus=0.5, grade='punch')),
  ('m_roar_white', 0.0, 20, 22, dict(speed=0.95, focus=0.55, grade='mono')),
  ('f_blue_action', 0.0, 22, 24, dict(focus=0.5, grade='gojo')),
  ('f_orbs', 0.3, 24, 25, dict(focus=0.5, grade='purple')),
  ('m_teeth', 0.3, 25, 26, dict(focus=0.5, grade='punch')),
  ('v_orbs', 2.0, 26, 28, dict(fit=True, grade='purple', push=0.12, ramp=[[0, 1.0], [0.6, 0.7], [1, 0.3]])),
  ('m_explode', 0.8, 28, 30, dict(focus=0.5, grade='sukuna', ramp=[[0, 1.4], [0.4, 1.0], [1, 0.7]])),
  ('v_pillar', 4.0, 30, 32, dict(focus=0.5, grade='purple', push=0.08)),
  ('m_domain', 1.3, 32, 34, dict(focus=0.5, grade='sukuna', push=0.06)),
  ('v_split', 2.4, 34, 36, dict(fit=True, grade='punch', push=0.06)),
  ('m_fire', 1.0, 36, 40, dict(focus=0.5, grade='sukuna', push=0.05)),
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
# 0: hook on the blue eye
H(0.0, 'impact_05', ('sub-drop_06', {'db': -2})); F(0, 'zoom', amount=0.08, dur=0.3); F(0, 'chroma', px=10, dur=0.2)
H(b(1), 'glitch_01', ('whoosh_31', {'db': -4})); F(b(1), 'chroma', px=16, dur=0.25)
H(b(4), 'impact_03', ('creature-roar_10', {'db': -3, 'max_len': 0.8})); F(b(4), 'shake', px=36, dur=0.4); F(b(4), 'flash', frames=2, color=RED)
# voice: domain expansion
H(b(8), ('sub-drop_03', {'max_len': 0.7}), over=5); F(b(8), 'flash', frames=2)
H(b(9), ('energy_11', {'max_len': 0.5}), over=4); F(b(9), 'flash', frames=2, color=BLUE); F(b(9), 'glow', t1=b(10), amount=0.5)
F(b(10), 'glow', t1=b(14), amount=0.7)
H(b(13), 'impact_29', ('glitch_13', {'db': -3})); F(b(13), 'flash', frames=3, color=PURP); F(b(13), 'chroma', px=14)
H(b(14), 'impact_15', ('sub-drop_04', {'db': -2})); F(b(14), 'zoom', amount=0.12, dur=0.35); F(b(14), 'shake', px=24, dur=0.3)
# fight run, a hit per cut
H(b(16), 'impact_20'); F(b(16), 'shake', px=30, dur=0.25); F(b(16), 'flash', frames=1)
H(b(17), 'impact_13', ('impact_23', {'db': -4})); F(b(17), 'shake', px=34, dur=0.3); F(b(17), 'zoom', amount=0.1, dur=0.2)
H(b(18), 'impact_11', ('smash_05', {'db': -3})); F(b(18), 'flash', frames=2, color=[255, 150, 60]); F(b(18), 'shake', px=28, dur=0.25)
H(b(19), 'slash_01'); F(b(19), 'blur', px=60, dur=0.12)
H(b(20), ('creature-roar_09', {'max_len': 1.2}), ('sub-drop_15', {'db': -3})); F(b(20), 'shake', px=40, dur=0.5)
H(b(22), 'whoosh_09'); F(b(22), 'blur', px=50, dur=0.15)
H(b(25), 'glitch_05'); F(b(25), 'chroma', px=18, dur=0.3)
H(b(26), ('transition_23', {'max_len': 1.0})); F(b(26), 'glow', t1=b(28), amount=0.8)  # no risers (video rule 28)
# payoff on the downbeat after a 1-beat music drop-out: loudest hit, invert + flash + shake + zoom
H(b(28), 'impact_04', ('sub-drop_01', {'db': -1}), ('explosion-rumble_07', {'db': -4, 'max_len': 2.0}), over=11, duck_db=9, duck_hold=0.4)
F(b(28), 'invert', frames=3); F(b(28) + 3 / 60, 'flash', frames=4); F(b(28), 'shake', px=50, dur=0.7); F(b(28), 'zoom', amount=0.2, dur=0.45)
H(b(32), 'metal-ring_03', ('glitch_02', {'db': -4})); F(b(32), 'flash', frames=2, color=RED); F(b(32), 'chroma', px=12)
H(b(34), 'transition_22'); F(b(34), 'blur', px=50, dur=0.12)
H(b(36), 'impact_28', ('sub-drop_07', {'db': -3})); F(b(36), 'flash', frames=3); F(b(36), 'zoom', amount=0.1, dur=0.3)
vt = b(8)
edl = dict(
  out=T + '/test-edit.mp4', size=[1080, 1920], fps=60, lufs=-14, sfx_root=LIB, sfx_over_db=6,
  music=dict(file='./music/tikman-lil-puyat-ave.wav',
             start=29.52, gain_db=0, duck_db=7, fade_out=0.8, dropouts=[[b(27), b(28) - 0.01]]),
  voice=[dict(t=vt, file=S('voice_20'), over_db=7, duck_db=7)],
  shots=shots, fx=fx, hits=hits,
  text=[
    dict(t=vt, t1=vt + 1.62, words=[['DOMAIN', vt + 0.05], ['EXPANSION', vt + 0.72]], color=BLUE, y=0.40, size=175),
    dict(t=vt + 1.70, t1=b(14), words=[['UNLIMITED', vt + 1.70], ['VOID', vt + 2.40]], color=PURP, y=0.40, size=185),
    dict(t=b(36), t1=L + 1, words=[['GOJO', b(36), BLUE], ['VS', b(36) + 0.23, WHITE], ['SUKUNA', b(36) + 0.46, RED]],
         y=0.46, size=190, dim=0.3),
  ],
  global_=None,
)
edl.pop('global_'); edl['global'] = dict(vignette=0.3)
json.dump(edl, open(T + '/work/edit.json', 'w'), indent=1)
print('shots', len(shots), 'len', round(L, 3), 'hits', len(hits), 'fx', len(fx))
