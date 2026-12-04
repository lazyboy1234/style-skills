# SFX library map

Path: `./sfx-library` (set it as `sfx_root` in the EDL).
350 sounds in 17 folders, all 48 kHz wav. Index: `index.tsv` (tab separated).
Columns: file, category, length_s, peak_db, lufs, source_pack, source_url, licence, original.
Licences vary by pack (freesound CC0, owned packs, free editor packs with no stated licence); see the licence column.
Other files: receipt.md (how it was built), listen.mp3 + listen_cues.tsv (an audition reel), packs/, tools/.

## Folders
| folder | count | use it for |
|---|---|---|
| impact | 40 | hits on punches, clashes, the payoff (impact_04 is a movie-trailer boom) |
| whoosh | 35 | camera whips, fast moves, slashes without a blade |
| voice | 25 | anime voice lines (see below) |
| transition | 25 | section changes: swipes, shutters, tape stops, record scratches |
| slash | 25 | blades, cuts |
| energy | 25 | techniques, beams, charge (chidori, rasengan, haki) |
| ui-pop | 20 | text word pops |
| riser | 20 | BANNED (owner disliked risers 2026-12-02). Only riser_09 and riser_10 pass the swell test |
| glitch | 20 | chroma / glitch picture moments |
| electric | 20 | lightning, sparks |
| sub-drop | 15 | under every big hit and text card |
| smash | 15 | breaking, debris |
| metal-ring | 15 | blade clash, ring-out after a hit |
| explosion-rumble | 15 | tails under the payoff (use max_len 1.5 to 2.0) |
| ambience | 15 | wind, fire, rain beds (rarely needed in a 20 s edit) |
| thunder | 10 | lightning hits |
| creature-roar | 10 | roars, screams (max_len about 1) |

Names: `<folder>/<folder>_<NN>_<slug>.wav`. Resolve by prefix in the EDL generator so typos fail loudly:
```python
idx = [r['file'] for r in csv.DictReader(open(LIB + '/index.tsv'), delimiter='\t')]
def S(pfx):   # S('impact_04') -> 'impact/impact_04_mixkit-cool-impact-movie-trailer-2909.wav'
    m = [f for f in idx if os.path.basename(f).startswith(pfx + '_')]
    assert len(m) == 1, (pfx, m); return m[0]
```
Query by shell: `awk -F'\t' '$2=="impact" && $3<1.5 {print $1, $3}' index.tsv`

## Voice lines (check before use)
Whisper-heard (2026-12-02):
- voice_20 (gojo-voice3, 3.2 s): "Ryoiki tenkai, Muryokusho" (Domain Expansion, Unlimited Void). Word starts about 0.05, 0.72, 1.70, 2.40 s. Used in the test edit.
- voice_12 (filename "gojo domain expansion", 1.1 s).
- voice_19: Megumi "domain expansion".
- voice_21, voice_25: Sukuna. voice_06, 09, 15: Gojo. voice_04, 10: Itadori. voice_16: Nobara. voice_11: Mahito. voice_13: Toge "stop".
- Not JJK: voice_22 and 18 are Saber ("Excalibur"), voice_01 Akaza, 02 Sung Jin-Woo, 03 Tanjiro, 07 Luffy/Doflamingo, 08 Ichigo, 14 Aizen, 17 Isagi, 23 Kise, 24 Doflamingo.
Run Whisper on any line before you put its words on a text card (rule: a card shows the exact words said).

## Sounds that fail the riser test as played
Measured 2026-12-02 with render_edl.climb_s (starts 12+ dB under its peak, 0.6 s or more to the peak).
render_edl.py flags them at render time and check.py fails the edit, so avoid them up front:
- riser/ all except riser_09 and riser_10
- impact_09, whoosh_04, whoosh_21, sub-drop_05, sub-drop_10, sub-drop_12, sub-drop_13, energy_13, energy_15,
  electric_07, thunder_01, thunder_04, explosion-rumble_03, smash_11, smash_14, voice_15,
  ambience_08, 09, 10, 11, 14
A `max_len` cut can make a file pass or fail: the test runs on the part that plays.

## Gaps
No heartbeat, no clean trailer "braam", no TV static, no reverse-cymbal folder. Add from freesound CC0 with
Search your existing library first; keep the index columns filled.

## Levels (owner 2026-12-02 03:50: "make the music louder btw and like sfx switches quiter")
Picking a sound is not enough; place it at the right level. Every switch, transition and whoosh sits at least 6 dB under the music at its own moment (and 8 to 16 dB under the voice when there is one). Only the single payoff hit may poke above the bed. The music is never buried: measure music vs voice and each SFX vs music on the final mix and put the table in the receipt.
