#!/usr/bin/env python3
"""Compile a color script and optional captions against a measured beat grid."""

import argparse
from copy import deepcopy
import json
import math
from pathlib import Path


PRESETS = {
    "none": [1, 1, 1, 1, 1, 0],
    "punch": [1, 1, 1, 1.12, 1.15, -.02],
    "sukuna": [1.12, .90, .84, 1.18, 1.18, -.03],
    "sukuna_blood": [1.28, .78, .74, 1.25, 1.25, -.04],
    "gojo": [.88, 1, 1.16, 1.15, 1.15, -.03],
    "purple": [1.06, .86, 1.18, 1.18, 1.2, -.03],
    "mono": [1, 1, 1, 1.35, 0, -.04],
    "jogo": [1.2, .98, .72, 1.15, 1.2, -.02],
    "mahoraga": [.95, 1.02, 1.08, 1.2, .8, -.02],
    "yuji": [1.08, .98, .92, 1.1, 1.1, 0],
    "night_lift": [1.55, 1.5, 1.5, 1.1, 1.2, 0],
}
FRAME_ACCENTS = {"flash", "invert", "impact_frame"}
COLOR_STRENGTH = {"bloom": .8, "glow": .6, "leak": .55, "film_burn": 1}
PARAMETERS = {
    "grade": {"grade", "mix", "ease_in", "ease_out"},
    "mono": set(),
    "bloom": {"amount", "threshold", "tint", "decay", "power"},
    "glow": {"amount"},
    "leak": {"amount", "from", "to", "color", "color2"},
    "film_burn": {"amount", "side", "color", "seed"},
    "echo": {"amount", "power"},
    "chroma": {"px"},
    "shake_ring": {"px", "c", "reach", "glow", "power"},
    "zoom": {"amount"},
    "blur": {"px"},
    "vignette_pulse": {"amount", "power"},
    "mblur": {"px", "angle", "power"},
    "radial_blur": {"amount", "c", "power"},
    "shake": {"px"},
    "flash": {"frames", "color"},
    "invert": {"frames"},
    "impact_frame": {"frames", "ink", "paper", "threshold", "invert", "alternate"},
}


def resolve_grade(value):
    grade = PRESETS.get(value) if isinstance(value, str) else value
    if not isinstance(grade, (list, tuple)) or len(grade) != 6 or not all(
        isinstance(item, (float, int)) and math.isfinite(item) for item in grade
    ):
        raise ValueError(f"Invalid grade {value!r}")
    return grade


def substantial_color(event):
    """Reject nominal color choices, then verify visibility in the rendered frames."""
    kind = event["type"]
    if kind == "grade":
        difference = max(abs(a - b) for a, b in zip(event["grade"], PRESETS["none"]))
        return difference * event.get("mix", 1) >= .08
    if kind in COLOR_STRENGTH:
        return event.get("amount", COLOR_STRENGTH[kind]) >= .25
    return kind == "mono"


def compile_creative(edl, plan, beats):
    result = deepcopy(edl)
    fps = result.get("fps", 60)
    width, height = result.get("size", [1080, 1920])
    duration = sum(shot["dur"] for shot in result["shots"])
    if not beats or beats[0] != 0 or abs(beats[-1] - duration) > .5 / fps:
        raise ValueError("Beat grid must cover the exact edit window")
    if any(a >= b for a, b in zip(beats, beats[1:])):
        raise ValueError("Beats must be strictly increasing")

    def to_frame(beat):
        if not 0 <= beat <= len(beats) - 1 or 2 * beat != round(2 * beat):
            raise ValueError(f"{beat!r} must be a beat or half beat in this edit")
        i = int(beat)
        seconds = beats[i] if beat == i else (beats[i] + beats[i + 1]) / 2
        return round(seconds * fps)

    def span(cue):
        start, end = to_frame(cue["beat"]), to_frame(cue["end"])
        if start >= end or not cue.get("reason", "").strip():
            raise ValueError(f"Need a nonempty timed span and a story reason: {cue!r}")
        return start, end

    seen = set()
    for cue in plan.get("base_grades", []):
        index = cue["shot"]
        if type(index) is not int or not 1 <= index <= len(result["shots"]) or index in seen:
            raise ValueError(f"Invalid or duplicate shot grade {index}")
        value = cue["grade"]
        result["shots"][index - 1]["grade"] = value if value == "none" else resolve_grade(value)
        seen.add(index)

    colors = []
    effects = []
    for cue in plan["effects"]:
        start, end = span(cue)
        event = {k: v for k, v in cue.items() if k not in {"beat", "end", "reason"}}
        kind = event["type"]
        if kind not in PARAMETERS:
            raise ValueError(f"Unknown creative effect {kind}")
        unknown = event.keys() - PARAMETERS[kind] - {"type"}
        if unknown:
            raise ValueError(f"{kind} doesn't use {', '.join(sorted(unknown))}")
        if kind == "grade":
            event["grade"] = resolve_grade(event.get("grade"))
        if kind in FRAME_ACCENTS:
            frames = event.setdefault("frames", 2)
            if type(frames) is not int or not 1 <= frames <= min(2, end - start):
                raise ValueError(f"Keep the impact accent to 1 or 2 frames: {cue!r}")
            end = start + frames
        elif substantial_color(event):
            colors.append(start)
        event.update(t=start / fps, t1=end / fps, dur=(end - start) / fps)
        effects.append(event)

    edits = set()
    seconds = 0
    for shot in result["shots"]:
        edits.add(round(seconds * fps))
        seconds += shot["dur"]
    if len(set(colors)) < 3 or not any(f not in edits for f in colors):
        raise ValueError("Use three distinct timed color changes, with at least one inside a shot")
    if all(fx["type"] in {"grade", "mono", *COLOR_STRENGTH} for fx in effects):
        raise ValueError("Give the reversal or payoff one picture effect beyond a color treatment")

    if not all(str(plan.get(key, "")).strip() for key in ("concept", "palette")):
        raise ValueError("Write a visual concept and a palette arc")
    # Captions are optional. An instrumental edit can play with no text: write "captions": [] so the
    # choice is explicit. Use cues for lyrics, dialogue, text the owner asked for, or context the
    # picture cannot show, never as one-word labels standing in for an edit.
    captions = plan.get("captions")
    if not isinstance(captions, list):
        raise ValueError('List the caption cues under "captions", or write "captions": [] when the '
                         "picture tells the story without text")
    previous_end = 0
    cards = []
    for cue in sorted(captions, key=lambda row: row["beat"]):
        start, end = span(cue)
        words = cue["words"]
        if not isinstance(words, list) or not 1 <= len(words) <= 5 or any(
            not isinstance(word, str) or not word or len(word) > 18
            or any(char.isspace() for char in word) for word in words
        ):
            raise ValueError(f"Use 1–5 separate, short words per caption cluster: {cue!r}")
        spacing = (end - start) / len(words)
        word_frames = [start + round(i * spacing) for i in range(len(words))]
        boundaries = word_frames + [end]
        shortest = min(b - a for a, b in zip(boundaries, boundaries[1:]))
        if start < previous_end or shortest / fps < .18:
            raise ValueError(f"Captions overlap or change too quickly to read: {cue!r}")
        cards.append({
            "t": start / fps, "t1": end / fps,
            "words": [[word, frame / fps] for word, frame in zip(words, word_frames)],
            "mode": "single", "x": .5, "y": .5, "caps": False,
            "size": round(min(height * .231, width * .19)), "font": "coolvetica-heavy",
            "stroke": max(4, round(height * .008)), "glow": 0,
            "color": cue.get("color", [255, 255, 255]),
        })
        previous_end = end

    result["fx"] = sorted(effects, key=lambda event: event["t"])
    result["text"] = cards
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("base", "plan", "grid", "edl", "video"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    encoded = compile_creative(
        json.loads(args.base.read_text()),
        json.loads(args.plan.read_text()),
        json.loads(args.grid.read_text())["beats"],
    )
    encoded["out"] = str(args.video.resolve())
    args.edl.write_text(json.dumps(encoded, indent=2) + "\n")


if __name__ == "__main__":
    main()
