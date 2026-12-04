# Anime fight edit recipe: the measured bar

Built 2026-12-01/02 from three of our own studies plus the best online material.
Read this before planning an edit. Numbers are measured, not guessed; each says where it came from.

**Music first** (owner 2026-12-02 02:13: "we need music"): a trending song loud from frame 0, never a quiet build, hits on its drops; full-bleed 9:16 only, no windows (SKILL.md, Music first). **Artistry comes first** (owner 2026-12-02, after the first test edit: "too many super close up ... think about
direction the golden ratio ... think about artistry"). The shot-size mix, composition, direction and structure bar is
in SKILL.md (Artistry) and is measured by scripts/artcheck.py against the owner's two references. Everything below is the floor.

## Contents
1. The 10-point recipe (from the measured JJK reference edits)
2. Per-edit numbers of the three reference edits
3. The Lokio /sfx-designer bar (sound locked to picture)
4. Cut craft (beat grid, phrases, ramps, arc)
5. Effects per event
6. Self-review rules

## 1. The creative starting points
Source: a frame-by-frame study of three JJK reference edits (Noctryxae 764k views, Kuroroox 279k, Molob 85k; every frame decoded and measured).

1. **Audio first.** Pick the song and map its strongest sections before cutting. Use isolated voice lines and SFX if the story calls for them.
2. **Text when it helps.** Time selected caption words to the voice or song. Match the approved typography and leave payoff action clear.
3. **Cut rate.** Let each section and action set the pace. Land planned cuts on the beat grid and use grade or effect beats inside longer shots.
4. **Flashes.** Try a short flash on a visible impact when it adds force. Watch the incoming and outgoing frames for readability.
5. **Colour by story.** Set a palette per section or technique. Time grade changes to the music and preserve the intended full-bleed composition.
6. **Effects.** Choose a signature effect per section and save the strongest stack for the payoff. Small motion and light changes can carry intermediate beats.
7. **SFX layer.** Match sounds to visible actions, align hit transients to the intended frame, and keep the song dominant. Whooshes sit at least 6 dB under the song and only payoff hits can sit above it. Skip risers.
8. **Opening.** Start on the best frame (Sukuna's grin in fire, the fire arrow, or Gojo's blue eye) with a hit at 0 s. No black opening. Do not flash white on frame 0: frame 0 is the thumbnail.
9. **Ending.** Hold on the consequence or reaction so the story can land. Add an end title only when it serves the edit.
10. **Source.** Sharpest footage available, 24 to 30 fps. A clean Blu-ray source beats the refs' soft 4K upscales.

## 2. Per-edit numbers (ref-anime-edits/REPORT.md)
| Measure | Noctryxae | Kuroroox | Molob (tightest) |
|---|---|---|---|
| Length, fps | 90.2 s, 30 | 52.3 s, 30 | 39.4 s, 24 |
| Cuts a second, median shot | 1.19, 0.27 s | 0.59, 1.17 s | 0.79, 0.62 s |
| Cuts within 50 ms of a beat (chance) | 33% (26%) | 26% (22%) | 58% (16%) |
| Tempo | 156 BPM | 134 BPM | 99 BPM |
| SFX per 10 s | 10.5 | 4.0 | 7.6 |
| SFX on a cut or flash within 0.1 s | 21 of 95 | most on text changes | 16 of 30 |
| SFX over song: median, max | +9.9, +34.7 dB | +7.0, +13.0 dB | +7.0, +15.1 dB |
| SFX types | sub-drop 33, glitch 26, transition 14, impact 7 | glitch 11, sub-drop 8 | transition 13, impact 11, glitch 3 |
| Voice share of run time | 50% narrator | 40%, 9 anime lines | 49% narrator |
| Flash frames | 41 | 46 | 25 |
| Effects seen | text 20, flash 12, glow 6, zoom 1, split 1 | text 24, flash 22, glow 8, zoom 3, split 3, ramp 2, invert 1? | text 9, flash 6, glow 6, split 2, shock ring |
| Weak spots | card 3 s late, black ending | dark start, typo, watermark | soft, heavy blur |

Every reference hook is weak (dark slow start, first hit 0.3 to 2.3 s): opening on the best frame with a hit at 0 s is the easiest way to beat them.
Most-viewed JJK edits overall (SXILWIX 12.2M) are phonk edits with almost no SFX: 3 to 8 effect moments in 2 to 3 min. The bar above is for SFX-carried fight edits.

## 3. The Lokio /sfx-designer bar (ref-edits/REPORT.md)
Lokio's 29 s Roblox VFX clip, sound made by a private Claude skill "/sfx-designer" (not public; not found on GitHub or any skills directory 2026-12-02).
- About 16 of 23 hits within 70 ms of a flash or impact frame; only 2 of 23 on the song beat. **Picture sync beats beat sync for SFX.**
- Music ducks 4 to 8 dB under hits; effects about +6 dB over the song.
- Loudest hit on the black-and-white invert impact frame AND on a beat.
- Built from layers: about 13 sources per big hit (transient + body + sub + tail + character layer), e.g. a lion roar pitched -4 st, high-passed 420 Hz, -10 dB at 275 Hz.
- Its 7 steps: get the video; study frame by frame; brief (style, bed); beat sheet with named moments; pick and measure sources; recipe JSON, render, measure, fix; mux and deliver (-12.14 LUFS, -1 dBTP, 14/14 checks).
- About 1 s of music drop-out before the payoff.

## 4. Cut craft
From iart-ai/motion-design-skills `beat-sync-editing` (MIT) and our measures.
- frames per beat = 60 / BPM x fps. Round cumulative beat times, never per step, or cuts drift.
- Cut on phrases: 2 beats when establishing, 1 beat (or half) in the fight run, one long hold after the climax. No soft build: the song is loud from frame 0.
- Arc: establish (longer holds) -> develop (shortening) -> climax (fastest, the drop, biggest visual, loudest hit) -> resolve (end card holds).
- Cut on action: mid-motion, matching direction across the cut.
- Speed ramp into a hit: 100% -> about 25 to 40% eased into the impact frame, impact on the beat, then snap back. Blend frames in slow parts (render_edl.py blends below 0.75x).
- Never cut the same close-up twice from the start; a second use continues the action (later slice). No SFX file more than twice in a short.

## 5. Effects per event
| Event in the picture | Picture effect | Sound layers |
|---|---|---|
| Opening / best frame | zoom punch 0.08 to 0.15, chroma | impact + sub-drop |
| Punch / clash | shake 25 to 40 px 0.25 s, 1 frame flash | punch + small impact or smash |
| Big impact / explosion (one per edit) | invert 2 to 3 frames + white flash 3 to 4 frames + shake 50 px 0.7 s + zoom 0.2 | trailer impact + sub-drop + explosion tail, about +4 to +6 dB over the local song (limiter squash 8 dB or less), music ducked 3 to 4 dB, after a 1-beat music drop-out (owner 2026-12-02: the song stays loud) |
| Technique / beam / burst | colour flash in the fighter's colour, glow, chroma | energy / electric / whoosh |
| Slash | whip blur 50 to 60 px 0.12 s | slash |
| Roar / scream | mono grade, shake | creature roar + sub-drop |
| Text word appears | word pops (1.45x -> 1x in 0.12 s) | sub-drop or glitch on the card start |
| Transition to a new section | blur or flash | transition / swipe |
| Build-up | glow ramp, slow push, speed ramp down | music drop-out, a short non-rising whoosh; never a riser |

**No risers** (owner disliked the riser sound 2026-12-02; video rule 28). A riser is any sound
that starts quiet and takes 0.6 s or more to swell to its peak. The refs use them; we do not.
render_edl.py measures every layer as played and lists risers in the manifest; check.py fails them.
18 of the 20 files in `riser/` and about 20 others (slow sub-drops, swells, rain) are risers:
see references/sfx-library.md for the list. Build tension with a music drop-out and the picture instead.

## 6. Self-review rules
From browser-use/video-use (MIT) and our own rules.
- Look at the rendered output, never the sources: a frame every 0.25 s (sheet.py) plus every hit frame and the frame 2 frames later (`--at hits`).
- Check each cut for black or dissolve frames from the source, letterbox bars, a text card over a dark or blank frame, a shot that holds still too long.
- Measure the audio, do not assume it: loudness, true peak, hit levels over the song, duck depth, limiter squash. You cannot listen: say "measured, not heard".
- Cap at 3 fix passes; then report what is still wrong.
