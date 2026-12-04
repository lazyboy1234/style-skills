# Creative direction: the song-first anime edit

The workflow, the craft rules and the case study behind them. SKILL.md has the commands; this file has the why.
Follow the current SKILL.md. Section 11 records which historical example guidance changed.

## Contents
1. What the owner asked for
2. The song-first workflow (research, song card, story map, source cards, shot plan)
3. Story: hook, geography, escalation, payoff, held reaction
4. Framing: centred by default, off-centre on purpose
5. Holds: let the action read, put the beat inside the hold
6. Effects with a job
7. Camera: support the song, do not fight the shot
8. A textured mix
9. Captions and brand mark (now in captions.md)
10. Crisp, phone-safe frames and precise QA
11. Older lines this file replaces
12. Case study: Sukuna "say u wanna love me", v1 to v8

## 1. What the owner asked for
Owner, 2026-12-02, in order:
- v1 to v3: "we need music"; "the beat ain't on time"; "cuts don't make sense and song doesn't amkes sne and color
  grading is bad"; then the template and the song: "make an edit with that song".
- v2: "now the effects with speed linem and text got weird it just needs better wide shots ... when a color filter is
  applied oyu gotta time that too" (video rule 49).
- v3 to v4: "learn to center the subject for the edit", "also think about compositon like golden rule".
- v4: "idk has to be longer andd like story tell I guesss".
- v5: "for some clips it gotta be longerl ke the jogo smashing the skyscrape it is better to add an overlay effect or
  color filter if you need to do sonething on the beat" and "even the temp rising is a good like clip".
- v6 to v7: "add ing some captiosn like they don't wanna love me like taht", then "do word by word center coolvetica
  bold big font size".
- After v8: "now that I guided you on this now make this a full creative skill for it get new clips make the mr super
  video new clips dn all new. format new song".
- Gojo vs Toji remake: "there is no captios there is no color effect" and "use the same music actually as before".
  Keep the exact song window on this revision and make the color transitions visible on the export. Each design
  needs a recognizable idea that returns at the payoff. Captions wanted on an instrumental follow section 9.
- 2026-12-02: the owner rejected filler words like BLIND used as a substitute for editing and asked for rotation,
  sliding, contrast and color adjustment. The picture tells the story; the action must read muted with no text.

Read together: an edit is a short story told by footage and a song. The song comes first and sets the structure.
Each new edit gets a new song and new footage; the craft carries over, the material does not. Effects, colour and
camera exist to make the story and the beat land, so each one needs a reason you can say out loud.

## 2. The song-first workflow
Each step leaves a small written card in the project folder (plain markdown or JSON). The cards are how a reviewer,
or the next chat, can see why the edit looks the way it does. The shapes below are examples, not forms to fill.

**Fresh material, every edit.** A new edit starts from a new song and newly pulled footage sections. Reusing a
previous edit's song, clips or cut plan only happens when the owner asks for a revision of that edit. The reason:
the owner judges the channel as a stream of edits, and repeated material reads as the same video twice.

1. **Research card.** Find 3 or more live reference edits for this character or fight and this kind of song (top
   views on TikTok or Shorts, the owner's own references first; your saved references
   before the web). Watch them, measure them (`shots.py`, frame
   sheets, `motioncheck.py`). Write, per reference: URL, views, length, cut rate, how it opens, how long it holds
   the payoff, whether it uses text and where, its colour moves. Then one line: what we take, what we skip.
2. **Song card.** Pick the song before any footage (from your music library). Short-form may use a trending copyrighted song; long-form YouTube needs no-copyright music.
   Card: title, source URL, 3 candidates with their numbers and why one won, the window (start, length), the fitted
   grid (`kickgrid.py`: BPM, t0, median attack offset in ms), every bass entry and drop with its time, the quiet
   breaths, and the sung phrases with times (from an isolated vocal stem plus Whisper) if you may caption them.
   The window starts loud, ideally on a bass entry, so frame 0 is a hit.
3. **Story map.** Lay the story (section 3) over the song: one story beat per song section, the biggest story
   moment on the biggest bass entry, the breath before it as tension, the last bars as the held reaction.
4. **Source cards.** Now hunt footage for each story beat. One card per pulled section: show, episode, URL,
   source in and out, resolution and fps, what happens in it (who, what, which direction they move or look),
   how long the action needs to read, dark or dissolve frames to avoid, and the subject point measured on gridded
   exact frames. Pull only the sections you use, from the sharpest source (Blu-ray or 4K first), and delete the
   full download the same session (video rule 49). Fetch by short snippets (`asset-ingest`, `sourcer` agent pattern).
5. **Shot plan** (in the generator header, see `assets/example_make_edl_v3_sukuna.py` and the v5 generator in the case
   study): per shot the story beat, size, framing (centred or the named offset and why), hold length and the beats
   marked inside it, and the effect or colour change with its job.
6. **Render, then QA** with the commands in SKILL.md (Method). Fix only the piece that failed.

## 3. Story: hook, geography, escalation, payoff, held reaction
- **Hook (first 1 to 2 s).** The strongest bright, readable frame of the main character with a hit at 0.00 s on the
  song. No black opening, no white flash on frame 0 (it is the thumbnail).
- **Geography.** Establish where we are and who faces whom early: a wide of the place, then the two sides. Keep
  screen direction: if A is left and B right, keep it (or `hflip` the odd shot). Carry motion and aim across cuts
  (v5: the fire arrow aims screen-left, the pan follows left, the fire takes Jogo on the left).
- **Escalation.** Each section raises the stakes on the next bass entry: challenge, attack, consequence (the place
  pays), answer, retaliation. Each shot is caused by the one before; a viewer should be able to retell it with
  "because".
- **Payoff.** One technique, one hit, on the deepest bass entry, after a breath. This is the only place for the full
  effect stack. Let it run as one readable shot if the source allows (v5: one 3.6 s shot through the bass stutter).
- **Held reaction.** End on the result: the winner's face, the aftermath, held 1.3 s or more over the last bars.
  Never black. An end title is optional.
- **One focus per section.** Wide or medium before close: each section opens on its establishing shot, then the
  close-up. Not more than 2 close shots in a row.

## 4. Framing: centred by default, off-centre on purpose
Video rule 29 and the owner's v4 note. A 9:16 crop of a 16:9 frame keeps about a third of the width, so a small
subject-point error moves the subject a long way: v3 points 0.04 to 0.13 of the source width off put faces 0.2 to
0.4 of the frame off centre and cut heads and hands at the edge.
- **Default: the face or the action centred**, measured on exact gridded frames (ffmpeg `-ss` with a `drawgrid`
  overlay at the in point, middle and end), checked again on the renderer's own crop. Use `subject_to` when the
  subject moves inside the slice.
- **Headroom and lead room.** Eyes near the upper third line with the body below; room in front of where a
  character looks, moves or aims.
- **Off-centre only with a motive you can name:** an eyeline to the other fighter, an aim or a move direction,
  negative space that carries meaning (a lava wave above a silhouette), keeping a bright or ugly area out. Then put
  the subject on a third (0.333/0.667) or golden line (0.382/0.618) and write the motive in the shot plan. v4 kept 4
  such offsets out of 30 shots.
- Check the whole subject is in frame at the first, middle, main-action and last frame of every shot; camera whips
  that push a face off for a few frames at a cut are a known v4 gap, keep them small.

## 5. Holds: let the action read, put the beat inside the hold
The owner on v5: some clips "gotta be longer". Readable action (a temperature sign climbing, a fist crushing a
skyscraper) is worth more than an extra cut.
- Hold a shot until its action has read: v6 held the temperature rise and the skyscraper smash 2.7 s each (v5 had
  1.8 and 1.35). Cut rate falls; that is fine (v5 to v8: 31 cuts in 42.9 s, 0.72 a second).
- Mark the beats inside a hold with a timed grade change or overlay on the grid (v6: a desaturated cool grade, then
  a warm grade snapping on the impact beat), a camera kick, or a local effect on one part of the frame. Not with an
  extra cut.
- Every section still breathes: at least one hold of about 1.2 s, and the edit has one of 2 s or more (the payoff
  or the reaction).

## 6. Effects with a job
Effects make the story and the beat land. Before adding one, name its job:
| job | typical effects |
|---|---|
| sell a contact or impact frame | 1 to 2 frame flash in the fighter's colour, shake, zoom punch, impact frame |
| mark a beat inside a hold | grade snap, leak or bloom wash, vignette pulse, a local glow on the eyes or technique |
| bridge a cut and carry motion | whip in the motion's direction, zoom-through, datamosh on a glitch sound |
| mark a section change | mono or invert snap, film burn, spin (once) |
| the payoff (once) | the full stack: invert, ink frames, flash cluster, shock ring, heavy shake and zoom, letterbox |
- A flash is a choice for a cut that lands on a hit, not a default on most cuts. Clean cuts on the beat read fine;
  v2's runs of 3 to 4 white frames were a gap.
- Speed lines and text slams only where a reference uses them at that kind of moment (rule 49).
- No effect type more than about 3 times in a row; every section gets its own look; save the biggest moves for the
  payoff. Invent new effects freely (`fx_` functions in fxlib.py) when a moment needs one; prove them on fx_demo first.
- Colour filters are timed like cuts: start and end on a beat, half beat, drop or section change, within 1 frame,
  through the `CF()` helper (rule 49).

## 7. Camera: support the song, do not fight the shot
The audio-driven camera (motion.py, references/motion.md) fixed the "weak movement" note on v1. It also has a cost:
whips push subjects off centre, and big motion on a held, readable shot hides the action.
- Fight runs: the camera follows kicks, snares and energy; check the motion-vs-audio plot.
- Readable holds: lower the gain there (`--sections` with a smaller gain, or `--no-whip` on those cuts) so the action
  reads; a slow push keeps it alive. v5 measured r 0.15 against the 0.20 reference bar because of its long holds,
  and the holds were the owner's ask. The motion bars are references for fight runs, not a quota for every shot.
- Effects that move pixels (shake, zoom) add to the camera; on a hold, pick one.

## 8. A textured mix
The song is the loudest layer the whole time (owner, v3: "music is not loud enough the swwosh sound effects are way
too fucking loud").
- Whooshes, slashes, glitches 6 dB or more under the music (v5: 9 dB under). Impacts at or a little under the music
  (v5: -4 to 0 dB). Only the payoff sits above (v5: +6.5). Duck the music 1 to 3 dB under bass hits, 3 to 4 on the payoff.
- Texture comes from layering, not level: transient + body or sub + tail per hit, `max_len` on every impact, varied
  files (no file more than twice), longer explosion or roar tails only under the big story moments. No risers.
- Sound sits on the picture event within a frame or two (v5: attack offsets median 4 ms, max 16 ms).
- You cannot hear: every level is measured on the final file; say "measured, not heard" until someone listens.

## 9. Captions and brand mark
Text sizes, fonts, placement and timing now live in [captions.md](captions.md) (v4 kinetic type) and are checked on the
rendered file by `capcheck.py`. The v8 look (205 px Coolvetica, no caps, thin stroke, centred on the face) is retired:
the owner judged it too small. What stays from v8:
- Caption the words actually heard. On an instrumental, add text only when the owner asks for it or the picture cannot
  show the context (a name, a place). Never use isolated labels such as BLIND, STILL or HUNT in place of editing: the
  action must read with the sound muted and no text.
- Word times come from an isolated vocal stem plus speech recognition, frame-rounded, and stay in a JSON file.
- **Brand mark.** A small translucent handle (about 2% of H, opacity 0.3-0.4) inside the platform safe zone, or the
  `watermark_flicker` kit element (kit.md). Take the handle from the owner's brand note, never from memory.

## 10. Crisp, phone-safe frames and precise QA
- Sharpest source (Blu-ray or 4K web, 24 to 30 fps), render 1080x1920 60 fps at crf 16 or better. Look for soft
  upscales, burned-in subtitles, watermarks and letterbox bars in the crop.
- Dark shots lifted to mean luma 0.15 or more on a test frame, or swapped.
- Every frame is judged at phone size: shot-phase sheets (first, middle, main action, last frame of every shot), a
  crop-vs-source sheet, a safe-zone tint, and a same-size comparison with the previous version.
- The receipt (`DELIVERY.json` plus a short receipt.md) holds: export path and sha256, ffprobe streams, full decode
  pass, cut offsets against the grid, colour filter edges on the grid, hit offsets and levels, loudness and true
  peak, motion numbers, sheet paths, known gaps, and the state words: rendered, machine-checked, listening PENDING,
  owner review PENDING. Never call it done before the owner has seen it.

## 11. Older lines this file replaces
| older line (where) | now |
|---|---|
| "subject's eye point on a third ... not the centre" (SKILL.md Artistry 3, before 2026-12-02 rewrite) | centred by default; thirds or golden lines with a named motive (section 4) |
| "a flash or glitch on most cuts, 1 to 2 frames" (SKILL.md director rules; recipe.md 1.4; effects.md `flash` row) | flashes where a cut lands on a hit; clean cuts are fine (section 6) |
| "cuts on beats: 1 to 2 beats ... target 0.8 to 1.2 cuts a second" as a target (SKILL.md Method 4; recipe.md 1.3) | cuts on the beat, length set by the action; readable holds win (section 5); 0.8 to 1.2 is the fight-run reference |
| "a hit on every cut or flash, 7 to 10 per 10 s" (SKILL.md Method 4) | a sound on every picture event you add; the count follows the story |
| "about 1 wide in every 4 or 5 shots", shot-size percentages (SKILL.md) | guides for the plan; geography and story decide (section 3) |
| "one word-by-word text card per voice line", "end card with the matchup ... never black" (SKILL.md Method 4) | caption the words actually heard and any text the owner asks for, placed as in captions.md; an instrumental can play with no text; end on the held reaction |
| camera "never fully still", whips on every cut, motion bars as gates (SKILL.md, motion.md) | follow the song in fight runs; calm readable holds (section 7) |
| "large bold Coolvetica, centered", 205 px, `caps: false`, `stroke: 6` (SKILL.md v3, section 9 v8 look) | v4 kinetic type: sung word 14% of H, hero 28%, ALL CAPS, stroke 10% of cap height, never on the face (captions.md) |
| cuts on the beat grid; "no two cuts within 1.0 s" (contest days) | cuts on music accents, 0-2 frames early at 60 fps, never late; 70%+ on weight-2+ accents (cuts.md) |
| static holds | eased push on every hold by default, shake only on impacts (camera-v4.md) |

## 12. Case study: Sukuna "say u wanna love me", v1 to v8
Project: a Sukuna edit to "say u wanna love me". **v5 to v8 are machine-checked; owner review and
continuous listening are PENDING on all of them.** Treat them as the best verified example, not an approved template.
| version | what changed (owner note) | receipt |
|---|---|---|
| v1 | template cut (stealthy.vfx), song from frame 0, no SFX | `receipt.md` |
| v2 | effects, SFX, audio-driven camera ("effects seem weak") | `edit-v2.manifest.json` |
| v3 | no speed lines or text, wides, colour filters on the grid (rule 49) | `work/make_edl_v3.py`, `work/sync_v3.txt`, `filter-timing-v3.tsv` |
| v4 | centred crops, 4 named offsets (centre the subject, golden rule) | `v4/receipt-v4.md`, `v4/DELIVERY.json` |
| v5 | 42.9 s story: challenge, attack, consequence, answer, retaliation, payoff, reaction ("story tell") | `v5/receipt-v5.md`, `v5/DELIVERY.json`, `v5/make_edl_v5.py` |
| v6 | 2.7 s holds on the temperature rise and skyscraper smash with grade beats inside; closing line; brand mark | `v6/DELIVERY.json`, `v6/plan.json` |
| v7 | three grouped lyric captions | `v7/DELIVERY.json`, `v7/captions.json` |
| v8 | word-by-word centred Coolvetica captions, 205 px | `v8/DELIVERY.json`, `v8/captions.json`, `v8/qa/` |
Measured on v5 (v6 to v8 keep its audio byte for byte): 31 cuts all within 7.8 ms of a grid beat in the manifest;
121 of 121 colour filter edges on the grid; 35 hits, attack offsets median 4 ms; whooshes 9 dB under the music,
impacts -4 to 0, payoff +6.5; -10.2 LUFS integrated (the render target was -10, outside check.py's -14 band; state
which target you used); shot time ECU 5.4%, CU 21%, MED 37.8%, WIDE 35.7%; motion r 0.15, still 8.3%.
Known gaps carried in the receipts: the 72 C frame fades dark in the source before the cut; section B opens on two
close-ups; the dome blast reads abstract at phone size; camera whips push subjects off centre for a few frames.
