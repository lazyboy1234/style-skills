# Cuts on accents (v4)

Owner, round 4: "the cuts feel a bit off". v3 cut 100% on the beat grid but only 14-17% on kicks. FicTic
("The Big Three") cuts 68% within 70 ms of a kick, median 2 frames EARLY, and only 11% on the plain grid.
So v4 plans in beats, places cuts on accents, and renders in integer frames.

## The four tools

| step | command | gives |
|---|---|---|
| 1 song | `accents.py SONG --start S --dur D --fps 60 -o accents.json --sheet accents.png` | grid, tempo check, kicks, strong, off-beats, words, sections, drop, weights |
| 2 plan | `cutplan.py draft.json accents.json -o shots.json [--fx-hits] --sheet plan.png` | integer-frame shots on accents + a hits list |
| 3 render | `render_edl.py shots.json` | the edit |
| 4 check | `synccheck.py edit.mp4 --accents accents.json` and `cutscan.py edit.mp4` | PASS/FAIL on accent hits and late cuts; cuts, flashes, punches apart |

Install for step 1: `uv run --with "beat_this @ git+https://github.com/CPJKU/beat_this" --with torch --with torchaudio --with soundfile --with soxr --with rotary-embedding-torch --with einops --with librosa --with pillow` (beat_this is MIT, code and weights; about 1 GB RAM, 10-25 s per song on a Mac). Without it `accents.py` falls back to librosa (worse grid, still fitted and tempo checked).

## accents.py (what the numbers mean)

- **Grid**: beat_this beats and downbeats sit on a 20 ms grid, so a constant-tempo line is FITTED (beat indices from cumulative rounded gaps, least squares, outliers dropped). Never snap to raw beat_this times. Body Rock: 118.41 BPM, 5 ms median residual.
- **Tempo check**: fitted BPM vs kick autocorrelation. A ratio near 4/3, 3/4, 2, 1/2, 3/2 or 2/3 triggers a vote: each candidate tempo scores the share of kicks within 40 ms of its grid minus the chance rate; the winner is used and a WARNING printed. (librosa called FicTic's song 129 BPM; the true tempo is about 95-96; accents.py gives 95.09.)
- **Kicks**: HPSS percussive part of the 30-150 Hz band (bass NOTES are harmonic and drop out), adaptive peaks at least 0.18 s apart and 45% of the local max. **Attack** = rise start of the low-passed envelope (16 ms window: one 60 Hz cycle), found from the valley before the envelope max. STFT flux peaks come up to 45 ms early, never use them as cut times.
- **Strong**: top 30% of full-band onsets. **Offbeat**: strong onsets on an eighth or sixteenth between beats.
- **Words**: `--words words.json` (whisper word starts, song seconds; `--words-edit-time` if already on the edit timeline).
- **Sections**: bar-synchronous chroma + RMS novelty; the drop is the bar with the largest RMS rise. Override with `--sections "0:intro,8.6:verse,22.77:drop"` when you know better (you often do: listen once).
- **Weights**: section/drop 5, kick on a beat 4, strong (or kick off the beat) 3, word 2, offbeat strong 2, beat 1, half beat 0.5. Accents within 25 ms merge; a real onset's attack beats a grid time.

## cutplan.py rules (numbers are the rules)

1. **Cut frame = floor(attack x fps) - lead**, lead 0-2 frames at 60 fps (0-1 at 30). Default lead 1. Never after the attack: the picture may lead the sound, never trail it.
2. Each boundary snaps to the **heaviest accent within +-0.5 beat** of the wanted length; ties go to kicks, then to the nearest. With no weight-2+ accent in range it falls back to the nearest beat/half beat (reported, counts as a miss).
3. **Palette** 0.5 / 1 / 2 / 4 beats (8 for the payoff). "want": "2b" in the draft means 2 beats. **Stutters**: 8-15 frames at 60 fps (0.13-0.25 s), 2-4 per burst, **only into an impact or the drop**. The burst is planned BACKWARD from its target (the drop when it is within 2.5 beats, else the heaviest accent), so the last stutter cut lands on it; the shot before the burst absorbs the slack. 3-beat shots only as 3+3+2.
4. Runs fill whole bars; every 8-beat phrase boundary gets a cut or a hit. Missing ones go into `cut_hits` (kind "phrase") for a flash, punch or SFX.
5. **Pace per section** when "want" is absent: intro 2 beats (or one text-carried hold of 2-4.5 s: `--intro-hold 4.2`, FicTic holds 4.2 s), verse 1, build 1, drop 0.5-1, payoff 8 beats with motion inside. Fast sections 1.2-2.0 cuts/s. Change pace at least once per section.
6. **Off-beat rule**: any 2-bar span with an off-beat strong onset gets a cut or a hit on one (added to `cut_hits`).
7. **Impact alignment**: a shot with `"impact": source_s` gets `in = impact - (accent frame - shot start)/fps x speed`, so the hit drawing lands on the heaviest accent inside the shot (flashes then start on that attack frame).
8. **Drawing-aware in-points**: anime is drawn on 2s/3s, so many 60 fps frames repeat. If the in-point frame repeats the frame before it, the in-point moves to the first new drawing (at most 3 source frames; 1 when impact-pinned). A cut onto a held drawing reads late.
9. **Source-cut guard**: a source cut in the first or last 3 frames of a shot reads as a flash cut; the in-point moves instead. Source cuts in the middle are reported ("hidden source cut"): they count as cuts in synccheck, so pick another in-point.

`--fx-hits` adds v3 `zoom` punches on kicks inside drop/build shots and a shake + zoom on the drop cut (shake only on impacts).

## synccheck.py v4 accents track

- Finds the cuts in the file itself (cutscan v4), so hidden source cuts count. Flashes are listed apart.
- Song offset by audio cross-correlation (the encoder delay is measured, not assumed).
- Signed offset per cut = cut frame - accent attack frame. **hit** in [-2, 0] at 60 fps; **late** in (0, 6] with no accent in the hit window (FAIL); **off** otherwise.
- **PASS: 70%+ of cuts are hits and 0 late.** The chance rate (share of frames inside some hit window) is printed next to it, so a dense accent map cannot fake a pass. Grid offsets are info only.

## cutscan.py v4

`cuts` (picture changes that stay), `flashes` (spike that returns to the old picture within 4 frames, e.g. white/red/black/invert frames), `punches` (median flow > 2.2 px at 160x90 with an unchanged histogram: zoom punch, shake, same-shot whip). Flashes are no longer cuts, so they can run at full strength again.

## Measured (2026-12-03)

- Body Rock (37.6 s): 118.413 BPM (target 118.39 +-0.1), 74 beats, 19 bars, drop 22.77 s; kick attacks cluster within +-16 ms of the beat (50 of 120) and the half beat (28).
- FicTic audio (28.5 s): 95.09 BPM, no tempo warning (not 129). Its cuts sit within 70 ms of our detected kicks 51% of the time (the plan's 68% came from another kick detector; this song's low end is orchestral and the detector is less sure there).
- 12-shot Gojo/Toji test (Body Rock from 14.66 s, 12.1 s): 10/11 cuts on weight-2+ accents (91%, chance 17%), 0 late, median -1 frame; the 3-shot stutter burst ends on the drop frame.
- The rule "no two cuts within 1.0 s" from the contest days is deleted.
