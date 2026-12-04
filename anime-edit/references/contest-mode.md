# Contest mode

Use when several editors (people or models) make entries from the same inputs and a host episode compares them, such as a Mr Super contest.

## Shared brief (give every entrant the same one)
- Share the footage, song window, deliverable length, aspect ratio, frame rate, tools and any owner-set deadline. Give each editor the requested effort and enough time for a rough cut, a meaningful alternative and a revision. Record time spent separately from the running time of the video.
- Equal access does not require identical editing choices. Each entrant picks their own clips, story, motif, grade, timing and sound. The toolkit example only proves the tools work; an entry that copies it is a weak entry.
- When the owner asks to hear the part through, measure the sustained beat and its release in the original song. Share that exact source window. Let each editor retime, lower and restore tracks on separate curves. Keep a clear final image while the music tails off.
- Give each editor a named folder for that round and list it in the brief. The host owns `shared/` and `host/`.
- Each entry leaves its export, its plan or EDL, and a short receipt: visual idea, song window, what was checked on the export.

## Host episode order

The owner asked for “I need time to process each edit” and “give an opinion after each” on December 2, 2026.

1. Open on the approved hook and state the common assignment.
2. Introduce each entrant immediately before its own film. Say the name and version aloud. Give its release, one plain strength and a brief price comparison using dated sources. Keep the name on screen long enough to read.
3. Play the whole film with its own sound. Let the last image and sound settle before the host speaks. Give a first-person opinion immediately afterward. Return to a particular moment in the submitted film to show what earned the reaction, including a weakness when the host sees one. Bring in the next editor only after that idea lands.
4. Write the verdict after seeing the exact final submissions. Ground it in a visible event, an editing choice or an audible cue. The editor's working time and the episode's running time are separate. For Mr Super's December director's cut the owner asked for four to five minutes to process all three films.
5. If a different brief explicitly requests logos only or matched excerpts, build that presentation from the agreed logos or shared action. Refer back to the full-submission evidence for any judgement.

## Inventing a shot

Look at the source before proposing a treatment. Ask what could happen *because of* a particular touch, look, motion or sound in that shot, and what evidence of it could survive the next cut. The owner's death-drop still shows a person hitting the stairs, objects scattering onto individual steps and little shadows holding them there. The subject causes the effect. For another film, invent a different event. An entrant can combine rotoscoping, depth, new artwork, time shifts, typography, material simulation or any other suitable technique. Keep a clean source frame and the new event at the same size and watch the approach, contact and aftermath. No effects menu or prescribed number of layers is required.

## Vector tools over live footage (scripts/vector)
- `svgfx.mjs`: anime.js 4.5.0 timeline in headless Chromium, seeked frame by frame, composited by FFmpeg. Overlay, matte reveal (`--reveal`) or alpha export (`--alpha`). Usage at the top of the file.
- `scenes/`: example scenes (keyframed wheel motif, slash matte). A scene returns a timeline built with `autoplay: false`.
- `sfx.sh`: synthesised thump, ring, slash and crack. Place each on a visible cause and keep it under the song.
- `example.sh`: one command for the whole chain: speed ramp with interpolation, matte reveal, keyframes, beat-timed grades, SFX mix, decode check and frame strip. Pass `CLIP_A CLIP_B SONG_START SONG` outside a contest folder.
- `scripts/grade-motion/gm.py` (card `scripts/grade-motion/CARD.md`): camera moves and grades on real footage as a native EffectCraft project. Eased rotation around a pivot, slides, punch-ins with no black corners, contrast, curves, palette, separate sky and ground grades, grade keys on a beat. `all` renders and writes a same-frame source vs export proof with measured rotation, zoom and color; `ab` renders one changed setting and measures what it changed.
- Use the tested tracked camera and audio curves (`scripts/tracked-camera/`, `scripts/ramps/`) when a move should follow an object or change through contact. The control uses the same source action. Compare the render with the untouched view and preserve the editable plan.
- In a new contest folder, link these files (and `gm.py` with `CARD.md` into `toolkit/grade-motion/`) into `toolkit/` and write a short `TOOLS.md` listing them.

Seek without muting callbacks; shapes updated in `onUpdate` stay frozen otherwise. Draw circles as arc paths so `createDrawable` works. Check interpolated frames on fast action before keeping a ramp.

anime.js: MIT, github.com/juliangarnier/anime, vendored at `scripts/vector/vendor/animejs-4.5.0`.
