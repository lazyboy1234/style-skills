# Compile and verify a creative picture pass

Use this after locking the story, cuts and music. It works on a base edit decision list (EDL) and places the color and caption choices before rendering. For a remake, duplicate the base EDL and keep the approved music, cut map and audio design. A fresh edit starts with its own clips and timing.

## Direct the picture

Write down the image the viewer remembers and show it twice with a changed meaning. Give the opening, reversal and aftermath different moods. Pick one surprising event that belongs to the action. Examples include a monochrome freeze on a change in control, warm light entering a still wide on the return, or a shock ring centered where an object actually lands.

Text is optional. On an instrumental the picture tells the story through cuts, camera, rotation, slides, contrast and color, and the action must read with the sound muted. Never caption shots with one-word labels such as BLIND, STILL or HUNT as a substitute for editing (owner, 2026-12-02); write `"captions": []` instead. Use cues for words that are sung or spoken, for text the owner asks for, or for context the picture cannot show. Place each word at center over a setup image and clear the caption before the most expressive frame. A clean final image can carry the ending.

## JSON plan

```json
{
  "concept": "Gojo's open hand starts as a challenge and ends as the source of the reversal.",
  "palette": "Cold dust, drained impact, gold return, violet payoff.",
  "base_grades": [{"shot": 1, "grade": [0.85, 0.96, 1.14, 1.10, 0.82, 0.025]}],
  "captions": [],
  "effects": [
    {"beat": 1.5, "end": 3, "type": "grade", "grade": "gojo", "mix": 0.9, "reason": "Shift to Gojo's point of view inside his eye hold."},
    {"beat": 18, "end": 21, "type": "mono", "reason": "Let the fight appear over after the ambush."},
    {"beat": 26, "end": 29, "type": "bloom", "tint": [255, 187, 85], "amount": 0.46, "reason": "Golden light returns with Gojo."},
    {"beat": 37, "end": 38, "type": "impact_frame", "frames": 2, "ink": [20, 6, 34], "paper": [242, 219, 255], "reason": "Turn impact into one inked image."}
  ]
}
```

`"captions"` must be present; `[]` means the edit plays without text. A cue, when the song has words or the owner asked for text, looks like `{"beat": 12, "end": 14, "words": ["SAY", "U", "WANNA"], "reason": "Sung line over the held stare."}`. The compiler spaces the words evenly inside the cue, so for sung or spoken words put the measured word times in the EDL text card instead.

Beat indices are zero-based integers or half integers from an ordered `{"beats":[...]}` file starting at zero and ending at the cut's duration. Shot numbers are one-based. Start and end are frame-rounded and the end is exclusive. Use one to five words per cue, up to 18 characters each, at least 0.18 s per word after frame rounding. Caption cues have their own windows and do not overlap. Use the exact parameters in the [effects catalogue](effects.md). Timed light and color need three distinct, substantial starts including one inside a held shot. A strong grade or a clearly visible change in light is easier to read than several low-strength layers. The plan replaces the base EDL's visual FX and text fields. Carry forward the visual effects and captions that serve the new direction. The base shots, cut times, music and SFX stay intact apart from explicit shot grade overrides.

```sh
python3 scripts/creative_plan.py BASE.json CREATIVE.json GRID.json EDIT.json OUT.mp4
uv run scripts/render_edl.py EDIT.json --preview
uv run scripts/render_edl.py EDIT.json
```

Proof is at least one before/after color edge within a shot, frames at and after the payoff, and, when there are captions, a frame from each actual caption word plus a muted watch of a preview compiled with `"captions": []`. Compare to the same source time or old export. If the treatment only shows up as a tiny numeric difference, revise the effect the viewer should see. To claim exact audio preservation, mux the original audio stream via AAC stream copy and compare the encoded-packet SHA-256 after exporting.
