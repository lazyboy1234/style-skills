#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "opencv-python-headless", "pillow"]
# ///
"""grade-motion: camera moves and grades on real footage, built as a native EffectCraft project.

Eased rotation, tilt around a chosen pivot, slides and punch-ins that never show a black
corner, plus contrast, midtones, curves, palette and separate sky and ground grades. The
project stays editable (named layers, eased keys, two switches per shot), EffectCraft renders
it, and the proof measures what changed in the encoded file against the same source frame.

  uv run gm.py all SPEC.json -o OUT        build, render, coverage check, proof board
  uv run gm.py build SPEC.json -o OUT      OUT/project.ecproj only
  uv run gm.py render OUT                  OUT/video.mp4 (song muxed when the spec names one)
  uv run gm.py check OUT [--fast]          renders with alpha; fails on any uncovered pixel
  uv run gm.py proof OUT                   OUT/proof.jpg and OUT/measure.json
  uv run gm.py ab SPEC.json -o OUT --name NAME --set shots.0.grade.contrast=0 [--set ...]

Spec format, defaults and recipes: CARD.md next to this file.
"""

import argparse
import copy
import json
import math
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

EC = os.environ.get("EFFECTCRAFT", "effectcraft-cli")

GRADE = {
    "temperature": "basicCorrection/whiteBalance/temperature",
    "tint": "basicCorrection/whiteBalance/tint",
    "exposure": "basicCorrection/tone/exposure",
    "contrast": "basicCorrection/tone/contrast",
    "highlights": "basicCorrection/tone/highlights",
    "shadows": "basicCorrection/tone/shadows",
    "whites": "basicCorrection/tone/whites",
    "blacks": "basicCorrection/tone/blacks",
    "saturation": "basicCorrection/saturation",
    "look": "creative/look",
    "look_mix": "creative/lookIntensity",
    "faded": "creative/adjustments/fadedFilm",
    "vibrance": "creative/adjustments/vibrance",
    "palette_sat": "creative/adjustments/creativeSaturation",
    "shadow_tint": "creative/adjustments/shadowTint",
    "highlight_tint": "creative/adjustments/highlightTint",
    "tint_balance": "creative/adjustments/tintBalance",
    "curve_shadows": "curves/curveMasterShadows",
    "midtones": "curves/curveMasterMidtones",
    "curve_highlights": "curves/curveMasterHighlights",
    "curve": "curves/rgbCurves/master",
    "curve_red": "curves/rgbCurves/red",
    "curve_green": "curves/rgbCurves/green",
    "curve_blue": "curves/rgbCurves/blue",
    "hue_vs_sat": "curves/hueSaturationCurves/hueVsSat",
    "shadow_color": "colorWheels/shadowsWheel",
    "mid_color": "colorWheels/midtonesWheel",
    "highlight_color": "colorWheels/highlightsWheel",
    "vignette": "vignette/vignetteAmount",
}
QUALIFIER = {
    "hue": "hslSecondary/key/hueCenter",
    "hue_range": "hslSecondary/key/hueRange",
    "hue_soft": "hslSecondary/key/hueSoftness",
    "sat_min": "hslSecondary/key/saturationLow",
    "sat_max": "hslSecondary/key/saturationHigh",
    "sat_soft": "hslSecondary/key/saturationSoftness",
    "light_min": "hslSecondary/key/lightnessLow",
    "light_max": "hslSecondary/key/lightnessHigh",
    "light_soft": "hslSecondary/key/lightnessSoftness",
    "denoise": "hslSecondary/refine/denoise",
    "blur": "hslSecondary/refine/blur",
}
CORRECTION = {
    "temperature": "hslSecondary/correction/temperature",
    "tint": "hslSecondary/correction/tint",
    "contrast": "hslSecondary/correction/contrast",
    "sharpen": "hslSecondary/correction/sharpen",
    "saturation": "hslSecondary/correction/saturation",
    "color": "hslSecondary/correction/correctionWheel",
}
SKY_KEY = {"hue": "auto", "hue_range": 28, "hue_soft": 15, "sat_min": 30, "sat_soft": 10,
           "light_min": 35, "light_soft": 10}
NEUTRAL = {"saturation": 100, "palette_sat": 100, "look_mix": 100}
LOOKS = {"none": 0, "warm film": 2, "cool night": 3, "bleach bypass": 4, "teal & orange": 5,
         "teal orange": 5, "faded matte": 6, "monochrome": 7}
COLOR_KEYS = {"shadow_tint", "highlight_tint", "shadow_color", "mid_color", "highlight_color", "color"}

COVER_EXPRESSION = r'''// grade-motion cover. "No black corners" scales the shot just enough that the frame never
// passes the footage edge. "Steady zoom" on: one constant factor for the whole shot, so your
// zoom keys keep their shape. Off: the zoom follows rotation and slide frame by frame.
var on = effect("No black corners")("Checkbox"), steady = effect("Steady zoom")("Checkbox");
var W = thisLayer.width, H = thisLayer.height, cw = thisComp.width, ch = thisComp.height;
function need(t) {
  var a = transform.anchorPoint.valueAtTime(t), p = transform.position.valueAtTime(t);
  var th = degreesToRadians(transform.rotation.valueAtTime(t));
  var c = Math.cos(th), s = Math.sin(th), n = 0;
  var cs = [[0, 0], [cw, 0], [0, ch], [cw, ch]];
  for (var i = 0; i < 4; i++) {
    var dx = cs[i][0] - p[0], dy = cs[i][1] - p[1];
    var ux = c * dx + s * dy, uy = -s * dx + c * dy;
    n = Math.max(n, ux > 0 ? ux / (W - a[0]) : -ux / a[0], uy > 0 ? uy / (H - a[1]) : -uy / a[1]);
  }
  return 100 * n * 1.004;
}
var z = value[0], k = z;
if (on) {
  if (steady) {
    var f = 1, dt = thisComp.frameDuration;
    for (var t = inPoint; t < outPoint - dt / 2; t += dt) f = Math.max(f, need(t) / transform.scale.valueAtTime(t)[0]);
    k = z * f;
  } else {
    k = Math.max(z, need(time));
  }
}
value.length > 2 ? [k, k, value[2]] : [k, k]'''


def die(message):
    raise SystemExit(f"grade-motion: {message}")


def run(cmd, binary=False):
    result = subprocess.run(cmd, capture_output=True, text=not binary)
    if result.returncode:
        err = result.stderr if not binary else result.stderr.decode(errors="replace")
        out = result.stdout if not binary else b""
        die(f"{' '.join(map(str, cmd[:6]))} ... failed:\n{str(out)[-1500:]}\n{err[-1500:]}")
    return result.stdout


def ec_json(args):
    out = run([EC, *map(str, args)])
    line = out.strip().splitlines()[0] if out.strip() else "{}"
    data = json.loads(line)
    if isinstance(data, dict) and data.get("error"):
        die(f"EffectCraft: {data['error']}")
    return data


def ec_steps(steps, project, new=False):
    path = Path(project).with_suffix(".steps.jsonl") if new else Path(project).with_suffix(".fix.jsonl")
    path.write_text("".join(json.dumps(step) + "\n" for step in steps))
    args = ["--empty", "--save-as", project] if new else ["--project", project, "--save"]
    return ec_json([*args, "--json", "run", "--commands", path])


def probe(path):
    data = json.loads(run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                           "stream=width,height,r_frame_rate:format=duration", "-of", "json", str(path)]))
    stream = data["streams"][0]
    num, den = stream["r_frame_rate"].split("/")
    return {"w": int(stream["width"]), "h": int(stream["height"]), "fps": float(num) / float(den),
            "dur": float(data["format"]["duration"])}


def decode(path, first, count=1, size=None, seek_fps=None):
    """Exact frames first..first+count-1 as RGB uint8 arrays."""
    pre, index = [], first
    if seek_fps and first > 90:
        start = (first - 60) / seek_fps
        pre, index = ["-ss", f"{start:.6f}"], 60
    vf = f"select=between(n\\,{index}\\,{index + count - 1})"
    w, h = size
    raw = run(["ffmpeg", "-nostdin", "-v", "error", *pre, "-i", str(path), "-vf", vf, "-fps_mode", "passthrough",
               "-frames:v", str(count), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], binary=True)
    frames = np.frombuffer(raw, np.uint8)
    if frames.size != count * w * h * 3:
        die(f"could not decode frames {first}..{first + count - 1} of {path}")
    return list(frames.reshape(count, h, w, 3))


# ---------------------------------------------------------------- spec


def load_spec(spec_path):
    spec_path = Path(spec_path).resolve()
    spec = json.loads(spec_path.read_text())
    base = spec_path.parent
    W, H = spec.setdefault("size", [1280, 720])
    fps = spec.setdefault("fps", 30)
    if not spec.get("shots"):
        die("the spec needs at least one shot")
    start = 0
    names = set()
    for i, shot in enumerate(spec["shots"], 1):
        clip = Path(shot["clip"])
        shot["clip"] = str(clip if clip.is_absolute() else (base / clip).resolve())
        if not Path(shot["clip"]).exists():
            die(f"shot {i}: clip not found: {shot['clip']}")
        info = probe(shot["clip"])
        shot["src"] = info
        shot.setdefault("name", Path(shot["clip"]).stem)
        # Source in point: "in_frame" (source frame number) or "in" (seconds), snapped to a source frame.
        in_frame = shot.get("in_frame", round(shot.get("in", 0) * info["fps"]))
        shot["in_frame"] = int(in_frame)
        shot["in"] = in_frame / info["fps"]
        frames = int(shot["frames"]) if "frames" in shot else round(shot["dur"] * fps)
        if frames < 2:
            die(f"shot {i}: a shot needs at least two frames")
        shot["dur"] = frames / fps
        if shot["in"] < 0 or shot["in"] + shot["dur"] > info["dur"] + 0.5 / info["fps"]:
            die(f"shot {i}: in {shot['in']:.3f} + dur {shot['dur']:.3f} runs past the clip ({info['dur']:.3f} s)")
        for key in shot.get("move", []) + shot.get("grade_keys", []):
            key["t"] = round(key["t"] * fps) / fps
        shot["start"] = start / fps
        shot["start_frame"] = start
        shot["frames"] = frames
        start += frames
        shot["comp"] = f"S{i} {shot['name']}"
        shot["layer"] = f"S{i} {shot['name']}"
        if shot["comp"] in names:
            die(f"duplicate shot name {shot['name']}")
        names.add(shot["comp"])
        px, py = shot.setdefault("pivot", [0.5, 0.5])
        if not (0.02 <= px <= 0.98 and 0.02 <= py <= 0.98):
            die(f"shot {i}: keep the pivot inside the frame (0.02 to 0.98)")
        for key in shot.get("move", []):
            if not 0 <= key["t"] <= shot["dur"] + 1e-9:
                die(f"shot {i}: move key t={key['t']} is outside the shot")
        for key in shot.get("grade_keys", []):
            if not 0 < key["t"] <= shot["dur"] + 1e-9:
                die(f"shot {i}: grade key t={key['t']} is outside the shot")
        for part in ("sky", "ground"):
            if shot.get(part):
                qualifier = {**SKY_KEY, **{k: v for k, v in shot[part].items() if k in QUALIFIER}}
                if qualifier["hue"] == "auto":
                    qualifier["hue"] = auto_sky_hue(shot)
                shot[part] = {**shot[part], **qualifier}
    spec["frames"] = start
    spec["dur"] = start / fps
    audio = spec.get("audio")
    if audio:
        song = Path(audio["file"])
        audio["file"] = str(song if song.is_absolute() else (base / song).resolve())
        if not Path(audio["file"]).exists():
            die(f"song not found: {audio['file']}")
    return spec


def auto_sky_hue(shot):
    src = shot["src"]
    frame = decode(shot["clip"], round((shot["in"] + shot["dur"] / 2) * src["fps"]), size=(src["w"], src["h"]),
                   seek_fps=src["fps"])[0]
    h, s, l = hsl(frame[: int(src["h"] * 0.45)].astype(np.float32) / 255)
    pick = (s >= 0.3) & (l >= 0.35) & (l <= 0.92) & (h >= 165) & (h <= 255)
    if pick.mean() < 0.02:
        die(f"shot {shot['name']}: no blue sky found in the top of the frame; set sky.hue (degrees)")
    return round(float(np.median(h[pick])), 1)


def hsl(rgb):
    mx, mn = rgb.max(-1), rgb.min(-1)
    l = (mx + mn) / 2
    d = mx - mn
    s = np.where(d > 1e-6, d / np.maximum(1e-6, 1 - np.abs(2 * l - 1)), 0)
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    safe = np.maximum(d, 1e-6)
    h = np.where(mx == r, ((g - b) / safe) % 6, np.where(mx == g, (b - r) / safe + 2, (r - g) / safe + 4)) * 60
    return np.where(d > 1e-6, h, 0), np.clip(s, 0, 1), l


# ---------------------------------------------------------------- build


def value_for(key, value):
    if key in COLOR_KEYS:
        if len(value) not in (3, 4):
            die(f"{key} takes [r, g, b] from 0 to 1 (0.5 is neutral)")
        return [*map(float, value[:3]), 1.0]
    if key == "look":
        if isinstance(value, int):
            return value
        if value.lower() not in LOOKS:
            die(f"look must be one of {', '.join(LOOKS)}")
        return LOOKS[value.lower()]
    return value


def grade_paths(part, block):
    """Yield (path, value) for one Color Grading instance."""
    if part == "grade":
        for key, value in block.items():
            if key in GRADE:
                yield GRADE[key], value_for(key, value)
            elif "/" in key:
                yield key, value
            else:
                die(f"unknown grade control {key}; see CARD.md")
        return
    for key, value in block.items():
        if key in QUALIFIER:
            yield QUALIFIER[key], value
        elif key in CORRECTION:
            yield CORRECTION[key], value_for(key, value)
        else:
            die(f"unknown {part} control {key}; see CARD.md")
    if part == "ground":
        yield "hslSecondary/key/invertMask", True


def neutral(part, key):
    if key in COLOR_KEYS:
        return [0.5, 0.5, 0.5, 1.0]
    if part == "grade":
        return NEUTRAL.get(key, 0)
    return 100 if key == "saturation" else 0


def keyed(steps, layer, path, keys, time_base="comp"):
    for t, value in keys:
        steps.append({"command": "prop.addKey", "params": {"layer": layer, "path": path, "time": round(t, 6),
                                                         "timeBase": time_base, "value": value}})


def build(spec, out):
    out.mkdir(parents=True, exist_ok=True)
    W, H = spec["size"]
    fps = spec["fps"]
    steps = []

    def add(command, **params):
        steps.append({"command": command, "params": params})

    names = {}
    for shot in spec["shots"]:
        name = Path(shot["clip"]).name
        if names.setdefault(name, shot["clip"]) != shot["clip"]:
            die(f"two different clips are both named {name}; rename one")
    for name, clip in names.items():
        add("file.import", paths=[clip])

    for shot in spec["shots"]:
        add("comp.new", name=shot["comp"], width=W, height=H, frameRate=fps, duration=shot["dur"])
        # A quarter-frame lead keeps each sample inside its source frame, so a shot that starts
        # on a hard cut never shows one frame of the previous shot.
        lead = 0.25 / shot["src"]["fps"]
        add("layer.addItem", item=Path(shot["clip"]).name, time=-round(shot["in"] + lead, 6))
        add("layer.rename", layer=1, name="footage")
        src = shot["src"]
        fit = max(W / src["w"], H / src["h"]) * 100
        if abs(fit - 100) > 1e-6:
            add("prop.set", layer="footage", path="transform/scale", value=[fit, fit, 100])
        shot["fx"] = {}
        for part in ("ground", "sky", "grade"):
            block = shot.get(part) or {}
            if part != "grade" and not block:
                continue
            add("effect.apply", effect="Color Grading", layers=["footage"])
            index = len(shot["fx"]) + 1
            shot["fx"][part] = index
            for path, value in grade_paths(part, block):
                add("prop.set", layer="footage", path=f"effects/#{index}/{path}", value=value)
        grade_keys = sorted(shot.get("grade_keys", []), key=lambda k: k["t"])
        for part in ("ground", "sky", "grade"):
            touched = sorted({key for gk in grade_keys for key in gk.get(part, {})})
            if touched and part not in shot["fx"]:
                die(f"shot {shot['name']}: grade_keys change {part} but the shot has no {part} block")
            table = GRADE if part == "grade" else CORRECTION
            for key in touched:
                if key not in table:
                    die(f"shot {shot['name']}: {part}.{key} cannot be keyed")
                current = value_for(key, (shot.get(part) or {}).get(key, neutral(part, key)))
                keys = [(0.0, current)]
                for gk in grade_keys:
                    if key not in gk.get(part, {}):
                        continue
                    ramp = gk.get("ramp", 2 / fps)
                    if ramp > 0 and gk["t"] - ramp > keys[-1][0] + 1e-6:
                        keys.append((gk["t"] - ramp, current))
                    current = value_for(key, gk[part][key])
                    keys.append((gk["t"], current))
                keyed(steps, "footage", f"effects/#{shot['fx'][part]}/{table[key]}", keys)

    add("comp.new", name="Main", width=W, height=H, frameRate=fps, duration=spec["dur"])
    for shot in spec["shots"]:
        layer = shot["layer"]
        add("layer.addItem", item=shot["comp"], time=shot["start"])
        add("layer.rename", layer=1, name=layer)
        add("effect.apply", effect="Checkbox Control", layers=[layer])
        add("effect.apply", effect="Checkbox Control", layers=[layer])
        add("prop.set", layer=layer, path="effects/#1/checkbox", value=bool(shot.get("cover", True)))
        add("prop.set", layer=layer, path="effects/#2/checkbox", value=bool(shot.get("steady", True)))
        px, py = shot["pivot"][0] * W, shot["pivot"][1] * H
        add("prop.set", layer=layer, path="transform/anchor", value=[px, py, 0])
        moves = sorted(shot.get("move", []), key=lambda k: k["t"])
        tracks = {
            "rotation": ("rot", 0.0, lambda v: float(v)),
            "position": ("slide", [0, 0], lambda v: [px + v[0], py + v[1], 0]),
            "scale": ("zoom", 100.0, lambda v: [float(v), float(v), 100]),
        }
        for prop, (field, default, convert) in tracks.items():
            path = f"transform/{prop}"
            current, values = default, []
            for key in moves:
                current = key.get(field, current)
                values.append(current)
            if not any(field in key for key in moves) or len(moves) < 2:
                add("prop.set", layer=layer, path=path, value=convert(values[0] if values else default))
                continue
            keyed(steps, layer, path, [(shot["start"] + key["t"], convert(v)) for key, v in zip(moves, values)])
            for n, key in enumerate(moves):
                for side in ("in", "out"):
                    if (side == "in" and n == 0) or (side == "out" and n == len(moves) - 1):
                        continue
                    ease = key.get(f"ease_{side}", key.get("ease", 70))
                    if ease == "linear" or not ease:
                        continue
                    add("keys.setEase", layer=layer, path=path, time=round(key["t"], 6), side=side, speed=0,
                        influence=float(ease))

    project = out / "project.ecproj"
    if project.exists():
        project.unlink()
    ec_steps(steps, project, new=True)

    fix = [{"command": "comp.open", "params": {"comp": "Main"}}]
    for shot in spec["shots"]:
        uids = effect_uids("Main", shot["layer"], project)
        for index, name in ((1, "No black corners"), (2, "Steady zoom")):
            fix.append({"command": "prop.renameGroup", "params": {"layer": shot["layer"], "prop": uids[index],
                                                                  "name": name}})
        fix.append({"command": "prop.setExpression", "params": {"layer": shot["layer"], "path": "transform/scale",
                                                                "expression": COVER_EXPRESSION}})
    for shot in spec["shots"]:
        uids = effect_uids(shot["comp"], "footage", project)
        fix.append({"command": "comp.open", "params": {"comp": shot["comp"]}})
        for part, index in shot["fx"].items():
            fix.append({"command": "prop.renameGroup", "params": {"layer": "footage", "prop": uids[index],
                                                                  "name": part.capitalize()}})
    fix.append({"command": "comp.open", "params": {"comp": "Main"}})
    ec_steps(fix, project)
    errors = ec_json(["--project", project, "--json", "exec", "expr.errors", "--params",
                      json.dumps({"comp": "Main", "time": spec["dur"] / 2})])
    if errors.get("count"):
        die(f"expression errors: {errors['errors']}")
    print(f"built {project} ({len(steps)} + {len(fix)} steps, {spec['dur']:.3f} s, {len(spec['shots'])} shots)")
    for shot in spec["shots"]:
        data = ec_json(["--project", project, "--json", "get", "Main", shot["layer"], "transform/scale", "--time",
                        f"{shot['start'] + 0.25 / fps:.6f}"])
        shot["cover_factor"] = round(data["evaluated"][0] / data["value"][0], 4)
        added = (shot["cover_factor"] - 1) * 100
        note = "no extra zoom needed" if added < 0.5 else f"cover adds {added:.1f}% zoom"
        print(f"  {shot['layer']}: {note}" + (" across the shot (steady)" if shot.get("steady", True) and added >= 0.5
                                              else ""))
    (out / "spec.resolved.json").write_text(json.dumps(spec, indent=2) + "\n")
    return project


def effect_uids(comp, layer, project):
    tree = ec_json(["--project", project, "--json", "props", comp, layer])
    found = {}

    def walk(node):
        if isinstance(node, dict):
            path = node.get("path", "")
            if path.startswith("effects/#") and path.count("/") == 1 and "uid" in node:
                found[int(path.split("#")[1])] = node["uid"]
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(tree.get("properties", tree))
    return found


# ---------------------------------------------------------------- render and check


def render(out):
    spec = json.loads((out / "spec.resolved.json").read_text())
    picture = out / "picture.mp4"
    began = time.time()
    run([EC, "--project", out / "project.ecproj", "render", "--comp", "Main", "--out", picture, "--format", "h264",
         "--audio", "off", "--bitrate", "14000"])
    took = time.time() - began
    video = out / "video.mp4"
    audio = spec.get("audio")
    if audio:
        run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", picture, "-ss", str(audio.get("start", 0)), "-t",
             f"{spec['dur']:.6f}", "-i", audio["file"], "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a",
             "aac", "-b:a", "192k", "-af", f"volume={audio.get('gain_db', 0)}dB", "-shortest", video])
        picture.unlink()
    else:
        picture.replace(video)
    info = probe(video)
    frames = int(run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
                      "stream=nb_read_frames", "-of", "csv=p=0", video]).strip())
    run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", video, "-f", "null", "-"])
    result = {"file": str(video), "frames": frames, "expected_frames": spec["frames"], "size": [info["w"], info["h"]],
              "fps": round(info["fps"], 3), "render_seconds": round(took, 1), "decodes_clean": True}
    (out / "render.json").write_text(json.dumps(result, indent=2) + "\n")
    print(f"rendered {video}: {frames} frames ({spec['frames']} expected), {info['w']}x{info['h']} at "
          f"{info['fps']:.3f} fps, EffectCraft took {took:.1f} s")
    if frames != spec["frames"]:
        die("frame count differs from the spec")
    return video


def check(out, fast=False):
    """Render every frame with alpha and count pixels the footage does not cover."""
    spec = json.loads((out / "spec.resolved.json").read_text())
    W, H = spec["size"]
    scale = 4 if fast else 1
    mov = out / "coverage.mov"
    run([EC, "--project", out / "project.ecproj", "render", "--comp", "Main", "--out", mov, "--format", "prores",
         "--channels", "rgba", "--audio", "off", "--resolution", "quarter" if fast else "full"])
    info = probe(mov)
    raw = run(["ffmpeg", "-nostdin", "-v", "error", "-i", mov, "-vf", "alphaextract,format=gray", "-f", "rawvideo",
               "-"], binary=True)
    alpha = np.frombuffer(raw, np.uint8).reshape(-1, info["h"], info["w"])
    uncovered = (alpha < 250).reshape(len(alpha), -1).sum(1)
    mov.unlink()
    bad = [int(i) for i in np.nonzero(uncovered)[0]]
    result = {"frames": len(alpha), "size": [info["w"], info["h"]], "min_alpha": int(alpha.min()),
              "frames_with_uncovered_pixels": bad[:50], "uncovered_pixels_total": int(uncovered.sum()),
              "resolution": "quarter" if fast else "full"}
    (out / "coverage.json").write_text(json.dumps(result, indent=2) + "\n")
    state = "PASS" if not bad else "FAIL"
    print(f"coverage {state}: {len(alpha)} frames at {info['w']}x{info['h']}, min alpha {alpha.min()}, "
          f"{len(bad)} frames with uncovered pixels")
    if bad:
        die(f"uncovered pixels on frames {bad[:12]}; raise the zoom or turn on No black corners")
    return result


# ---------------------------------------------------------------- proof


def transform_at(project, layer, t):
    values = {}
    for prop in ("anchor", "position", "rotation", "scale"):
        data = ec_json(["--project", project, "--json", "get", "Main", layer, f"transform/{prop}", "--time", f"{t:.6f}"])
        values[prop] = data.get("evaluated") if data.get("evaluated") is not None else data["value"]
    return values


def affine_from(values):
    s = values["scale"][0] / 100
    th = math.radians(values["rotation"] if np.isscalar(values["rotation"]) else values["rotation"][0])
    c, si = math.cos(th) * s, math.sin(th) * s
    ax, ay = values["anchor"][:2]
    px, py = values["position"][:2]
    return np.array([[c, -si, px - (c * ax - si * ay)], [si, c, py - (si * ax + c * ay)]])


def fit_matrix(src, W, H):
    k = max(W / src["w"], H / src["h"])
    return np.array([[k, 0, (W - src["w"] * k) / 2], [0, k, (H - src["h"] * k) / 2]])


def compose(a, b):
    """a after b, both 2x3."""
    A = np.vstack([a, [0, 0, 1]])
    B = np.vstack([b, [0, 0, 1]])
    return (A @ B)[:2]


def match(a, b):
    """Similarity transform a->b from features; returns (matrix, inliers)."""
    ga, gb = (cv2.cvtColor(x, cv2.COLOR_RGB2GRAY) for x in (a, b))
    best = (None, 0)
    for detector, norm in ((cv2.SIFT_create(6000), cv2.NORM_L2), (cv2.ORB_create(6000), cv2.NORM_HAMMING)):
        ka, da = detector.detectAndCompute(ga, None)
        kb, db = detector.detectAndCompute(gb, None)
        if da is None or db is None or len(ka) < 8 or len(kb) < 8:
            continue
        pairs = cv2.BFMatcher(norm).knnMatch(da, db, k=2)
        good = [m for m, n in (p for p in pairs if len(p) == 2) if m.distance < 0.8 * n.distance]
        if len(good) < 8:
            continue
        pa = np.float32([ka[m.queryIdx].pt for m in good])
        pb = np.float32([kb[m.trainIdx].pt for m in good])
        matrix, inliers = cv2.estimateAffinePartial2D(pa, pb, method=cv2.RANSAC, ransacReprojThreshold=2.0,
                                                      maxIters=5000, confidence=0.999)
        count = int(inliers.sum()) if inliers is not None else 0
        if matrix is not None and count > best[1]:
            best = (matrix, count)
        if count >= 60:
            break
    return best


def params(matrix):
    scale = math.hypot(matrix[0, 0], matrix[1, 0])
    return scale, math.degrees(math.atan2(matrix[1, 0], matrix[0, 0]))


def lab(rgb):
    return cv2.cvtColor(rgb.astype(np.float32) / 255, cv2.COLOR_RGB2Lab)


def region_stats(before, after, mask):
    if mask.sum() < 200:
        return None
    b, a = lab(before)[mask], lab(after)[mask]

    def summary(x):
        L = x[:, 0]
        chroma = np.hypot(x[:, 1], x[:, 2])
        return {"L_median": round(float(np.median(L)), 2), "L_p5": round(float(np.percentile(L, 5)), 2),
                "L_p95": round(float(np.percentile(L, 95)), 2),
                "contrast_p95_p5": round(float(np.percentile(L, 95) - np.percentile(L, 5)), 2),
                "chroma_mean": round(float(chroma.mean()), 2),
                "hue_deg": round(float(np.degrees(np.arctan2(x[:, 2].mean(), x[:, 1].mean())) % 360), 1),
                "lab_mean": [round(float(v), 2) for v in x.mean(0)]}

    return {"pixels": int(mask.sum()), "before": summary(b), "after": summary(a),
            "mean_dE76": round(float(np.linalg.norm(a - b, axis=1).mean()), 2)}


def qualifier_mask(frame, block):
    """The sky test done independently in numpy on the source frame (hard thresholds)."""
    h, s, l = hsl(frame.astype(np.float32) / 255)
    dh = np.abs((h - block["hue"] + 180) % 360 - 180)
    mask = (dh <= block["hue_range"]) & (s * 100 >= block["sat_min"]) & (l * 100 >= block["light_min"])
    mask &= (s * 100 <= block.get("sat_max", 100)) & (l * 100 <= block.get("light_max", 100))
    return mask


def proof_frames(spec):
    fps = spec["fps"]
    picks = []
    for i, shot in enumerate(spec["shots"]):
        local = []
        for gk in shot.get("grade_keys", []):
            ramp = gk.get("ramp", 2 / fps)
            local += [round((gk["t"] - ramp) * fps) - 1, round(gk["t"] * fps) + 3]
        for f in (shot["frames"] // 2, shot["frames"] - 2):
            if all(abs(f - x) > 3 for x in local):
                local.append(f)
        for f in sorted({x for x in local if 0 <= x < shot["frames"]}):
            picks.append((i, shot["start_frame"] + f))
    return picks


def measure_frame(spec, out, shot_index, frame, video):
    W, H = spec["size"]
    fps = spec["fps"]
    shot = spec["shots"][shot_index]
    src = shot["src"]
    t = frame / fps
    local = t - shot["start"]
    project = out / "project.ecproj"
    values = transform_at(project, shot["layer"], t)
    expected = affine_from(values)
    after = decode(video, frame, size=(W, H))[0]
    fit = fit_matrix(src, W, H)
    guess = round((shot["in"] + local) * src["fps"])
    candidates = decode(shot["clip"], max(0, guess - 1), 3, size=(src["w"], src["h"]), seek_fps=src["fps"])
    best = None
    for offset, raw in enumerate(candidates):
        source = cv2.warpAffine(raw, fit, (W, H), flags=cv2.INTER_AREA)
        measured, inliers = match(source, after)
        if best is None or inliers > best[2]:
            best = (source, measured, inliers, max(0, guess - 1) + offset)
    source, measured, inliers, src_frame = best
    exp_scale, exp_rot = params(expected)
    report = {"shot": shot["name"], "frame": frame, "time": round(t, 4), "shot_time": round(local, 4),
              "source_clip": Path(shot["clip"]).name, "source_frame": src_frame,
              "expected": {"rotation_deg": round(exp_rot, 3), "scale_pct": round(exp_scale * 100, 2),
                           "anchor_px": [round(v, 1) for v in values["anchor"][:2]],
                           "position_px": [round(v, 1) for v in values["position"][:2]]}}
    corners = np.float32([[0, 0], [W, 0], [W, H], [0, H]])
    inverse = cv2.invertAffineTransform(expected)
    window = cv2.transform(corners[None], inverse)[0]
    if measured is not None and inliers >= 12:
        scale, rot = params(measured)
        moved = cv2.transform(window[None], measured)[0]
        report["measured"] = {"rotation_deg": round(rot, 3), "scale_pct": round(scale * 100, 2), "inliers": inliers,
                              "rotation_error_deg": round(rot - exp_rot, 3),
                              "scale_error_pct": round((scale / exp_scale - 1) * 100, 3),
                              "corner_error_px": round(float(np.linalg.norm(moved - corners, axis=1).mean()), 2)}
    else:
        report["measured"] = {"note": "too few matching features on this frame to measure geometry"}
    before = cv2.warpAffine(source, expected, (W, H), flags=cv2.INTER_LINEAR)
    valid = cv2.warpAffine(np.ones((H, W), np.uint8), expected, (W, H), flags=cv2.INTER_NEAREST) > 0
    valid = cv2.erode(valid.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0
    regions = {"frame": valid}
    if shot.get("sky"):
        sky_src = qualifier_mask(source, shot["sky"]).astype(np.uint8)
        sky = cv2.warpAffine(sky_src, expected, (W, H), flags=cv2.INTER_NEAREST)
        sky = cv2.erode(sky, np.ones((7, 7), np.uint8)) > 0
        ground = cv2.erode((~sky).astype(np.uint8), np.ones((7, 7), np.uint8)) > 0
        regions["sky"] = valid & sky
        regions["ground"] = valid & ground
    report["color"] = {name: region_stats(before, after, mask) for name, mask in regions.items()}
    sky_stats, ground_stats = report["color"].get("sky"), report["color"].get("ground")
    if sky_stats and ground_stats:
        shift = lambda r: np.array(r["after"]["lab_mean"]) - np.array(r["before"]["lab_mean"])
        report["color"]["separation_dE"] = round(float(np.linalg.norm(shift(sky_stats) - shift(ground_stats))), 2)
    return report, source, after, window, regions


def font(size):
    for path in ("/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/System/Library/Fonts/Helvetica.ttc",
                 "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default(size)


def proof(out):
    spec = json.loads((out / "spec.resolved.json").read_text())
    video = out / "video.mp4"
    W, H = spec["size"]
    reports, rows = [], []
    tile_w = 640
    tile_h = round(tile_w * H / W)
    big, small = font(22), font(18)
    for shot_index, frame in proof_frames(spec):
        report, source, after, window, regions = measure_frame(spec, out, shot_index, frame, video)
        reports.append(report)
        left = Image.fromarray(source).resize((tile_w, tile_h), Image.LANCZOS)
        shot = spec["shots"][shot_index]
        if shot.get("sky"):
            sky = qualifier_mask(source, shot["sky"]).astype(np.uint8)
            sky = cv2.resize(sky, (tile_w, tile_h), interpolation=cv2.INTER_NEAREST)
            edge = cv2.morphologyEx(sky, cv2.MORPH_GRADIENT, np.ones((2, 2), np.uint8)) > 0
            pixels = np.asarray(left).copy()
            pixels[edge] = (255, 0, 200)
            left = Image.fromarray(pixels)
        draw = ImageDraw.Draw(left)
        k = tile_w / W
        draw.polygon([tuple(p * k) for p in window], outline=(255, 214, 0), width=3)
        right = Image.fromarray(after).resize((tile_w, tile_h), Image.LANCZOS)
        row = Image.new("RGB", (tile_w * 2 + 12, tile_h + 96), (14, 14, 18))
        row.paste(left, (0, 0))
        row.paste(right, (tile_w + 12, 0))
        draw = ImageDraw.Draw(row)
        e, m, c = report["expected"], report["measured"], report["color"]
        draw.text((8, 8), f"SOURCE {report['source_clip']} f{report['source_frame']}", font=small, fill=(255, 214, 0))
        draw.text((8, tile_h - 28), "yellow = export frame" + (", pink = sky test" if shot.get("sky") else ""),
                  font=small, fill=(255, 214, 0))
        draw.text((tile_w + 20, 8), f"EXPORT f{frame}  {report['time']:.2f} s  {report['shot']}", font=small,
                  fill=(255, 255, 255))
        if "rotation_deg" in m:
            geo = (f"rotation {e['rotation_deg']:+.2f} set / {m['rotation_deg']:+.2f} measured    zoom "
                   f"{e['scale_pct']:.1f}% / {m['scale_pct']:.1f}%    frame edge error {m['corner_error_px']:.1f} px")
        else:
            geo = f"rotation {e['rotation_deg']:+.2f} set, zoom {e['scale_pct']:.1f}% set ({m['note']})"
        draw.text((10, tile_h + 10), geo, font=big, fill=(255, 255, 255))
        whole = c["frame"]
        line = (f"contrast (L p95-p5) {whole['before']['contrast_p95_p5']:.0f} -> {whole['after']['contrast_p95_p5']:.0f}"
                f"   midtone L {whole['before']['L_median']:.0f} -> {whole['after']['L_median']:.0f}"
                f"   chroma {whole['before']['chroma_mean']:.0f} -> {whole['after']['chroma_mean']:.0f}")
        if c.get("sky") and c.get("ground"):
            sky, ground = c["sky"], c["ground"]
            line += (f"   sky hue {sky['before']['hue_deg']:.0f}->{sky['after']['hue_deg']:.0f}"
                     f" L {sky['before']['L_median']:.0f}->{sky['after']['L_median']:.0f}"
                     f"   sky dE {sky['mean_dE76']:.0f} / ground dE {ground['mean_dE76']:.0f}")
        draw.text((10, tile_h + 50), line, font=small, fill=(190, 230, 255))
        rows.append(row)
    board = Image.new("RGB", (rows[0].width, sum(r.height for r in rows) + 8 * (len(rows) - 1)), (0, 0, 0))
    y = 0
    for row in rows:
        board.paste(row, (0, y))
        y += row.height + 8
    board.save(out / "proof.jpg", quality=88)
    coverage = json.loads((out / "coverage.json").read_text()) if (out / "coverage.json").exists() else None
    render_info = json.loads((out / "render.json").read_text()) if (out / "render.json").exists() else None
    summary = {"video": str(video), "render": render_info, "coverage": coverage, "frames": reports}
    (out / "measure.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(f"proof: {out / 'proof.jpg'} ({len(rows)} same-frame pairs), numbers in {out / 'measure.json'}")
    for r in reports:
        m = r["measured"]
        geo = (f"rot {r['expected']['rotation_deg']:+.2f}/{m['rotation_deg']:+.2f} zoom {r['expected']['scale_pct']:.1f}/"
               f"{m['scale_pct']:.1f} edge {m['corner_error_px']:.1f}px") if "rotation_deg" in m else m["note"]
        c = r["color"]
        sep = f" sky/ground dE {c['sky']['mean_dE76']:.1f}/{c['ground']['mean_dE76']:.1f}" if c.get("sky") else ""
        print(f"  f{r['frame']:4d} {r['shot']:10s} {geo}; contrast {c['frame']['before']['contrast_p95_p5']:.0f}->"
              f"{c['frame']['after']['contrast_p95_p5']:.0f}, mid L {c['frame']['before']['L_median']:.0f}->"
              f"{c['frame']['after']['L_median']:.0f}{sep}")
    return summary


# ---------------------------------------------------------------- A/B


def set_path(spec, assignment):
    """shots.0.grade.contrast=0, shots.*.move.*.rot=0 (every item), shots.1.sky=null (remove)."""
    path, _, raw = assignment.partition("=")
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        value = raw

    def apply(node, parts):
        part, rest = parts[0], parts[1:]
        if part == "*":
            items = range(len(node)) if isinstance(node, list) else list(node)
            for key in items:
                apply(node, [str(key), *rest])
            return
        key = int(part) if isinstance(node, list) else part
        if rest:
            if isinstance(node, dict):
                node.setdefault(key, {})
            apply(node[key], rest)
        elif value is None and isinstance(node, dict):
            node.pop(key, None)
        else:
            node[key] = value

    apply(spec, path.split("."))


def ab(spec_path, out, name, assignments):
    if not (out / "video.mp4").exists():
        die(f"run `gm.py all {spec_path} -o {out}` first; the A/B compares against that export")
    raw = json.loads(Path(spec_path).read_text())
    variant = copy.deepcopy(raw)
    for assignment in assignments:
        set_path(variant, assignment)
    folder = out / "ab" / name
    folder.mkdir(parents=True, exist_ok=True)
    variant_path = Path(spec_path).resolve().parent / f".gm-ab-{name}.json"
    variant_path.write_text(json.dumps(variant, indent=2))
    try:
        spec_b = load_spec(variant_path)
    finally:
        variant_path.unlink()
    (folder / "spec.json").write_text(json.dumps(variant, indent=2) + "\n")
    build(spec_b, folder)
    render(folder)
    spec_a = json.loads((out / "spec.resolved.json").read_text())
    W, H = spec_a["size"]
    rows, results = [], []
    tile_w = 480
    tile_h = round(tile_w * H / W)
    label = font(18)
    for shot_index, frame in proof_frames(spec_a):
        a = decode(out / "video.mp4", frame, size=(W, H))[0]
        b = decode(folder / "video.mp4", frame, size=(W, H))[0]
        relative, inliers = match(a, b)
        entry = {"frame": frame, "shot": spec_a["shots"][shot_index]["name"]}
        if relative is not None and inliers >= 12:
            scale, rot = params(relative)
            entry["B_vs_A_geometry"] = {"rotation_deg": round(rot, 3), "scale_pct": round(scale * 100, 2),
                                        "shift_px": [round(float(v), 1) for v in relative[:, 2]], "inliers": inliers}
        _, _, _, _, regions = measure_frame(spec_a, out, shot_index, frame, out / "video.mp4")
        entry["color_A_to_B"] = {k: region_stats(a, b, m) for k, m in regions.items()}
        entry["mean_abs_diff_8bit"] = round(float(np.abs(a.astype(int) - b.astype(int)).mean()), 2)
        results.append(entry)
        diff = np.clip(np.abs(a.astype(int) - b.astype(int)) * 3, 0, 255).astype(np.uint8)
        row = Image.new("RGB", (tile_w * 3 + 16, tile_h + 30), (14, 14, 18))
        for i, (img, text) in enumerate(((a, "A: main export"), (b, f"B: {name}"), (diff, "|A-B| x3"))):
            row.paste(Image.fromarray(img).resize((tile_w, tile_h), Image.LANCZOS), (i * (tile_w + 8), 30))
            ImageDraw.Draw(row).text((i * (tile_w + 8) + 6, 6), f"{text}  frame {frame}", font=label,
                                     fill=(255, 255, 255))
        rows.append(row)
    board = Image.new("RGB", (rows[0].width, sum(r.height for r in rows) + 6 * len(rows)), (0, 0, 0))
    y = 0
    for row in rows:
        board.paste(row, (0, y))
        y += row.height + 6
    board.save(folder / "ab.jpg", quality=86)
    (folder / "ab.json").write_text(json.dumps({"set": assignments, "frames": results}, indent=2) + "\n")
    print(f"A/B {name}: {folder / 'ab.jpg'}")
    for entry in results:
        geo = entry.get("B_vs_A_geometry", {})
        regions = entry["color_A_to_B"]
        text = ", ".join(f"{k} dE {v['mean_dE76']:.1f}" for k, v in regions.items() if v)
        print(f"  f{entry['frame']:4d} {entry['shot']:10s} mean diff {entry['mean_abs_diff_8bit']:.1f}; "
              f"{text}; geometry rot {geo.get('rotation_deg', 0):+.2f} zoom {geo.get('scale_pct', 100):.1f}%")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["all", "build", "render", "check", "proof", "ab"])
    parser.add_argument("target", type=Path, help="SPEC.json for all/build/ab, the output folder otherwise")
    parser.add_argument("-o", "--out", type=Path)
    parser.add_argument("--fast", action="store_true", help="coverage check at quarter size")
    parser.add_argument("--name", default="variant")
    parser.add_argument("--set", action="append", default=[], dest="assignments")
    args = parser.parse_args()
    if shutil.which(EC) is None:
        die(f"{EC} is not on PATH (set EFFECTCRAFT to the binary)")
    if args.action in ("all", "build", "ab") and not args.out:
        die("give an output folder with -o")
    out = (args.out or args.target).resolve()
    if args.action == "ab":
        if not args.assignments:
            die("ab needs at least one --set path=value")
        return ab(args.target, out, args.name, args.assignments)
    if args.action in ("all", "build"):
        build(load_spec(args.target), out)
    if args.action in ("all", "render"):
        render(out)
    if args.action in ("all", "check"):
        check(out, args.fast)
    if args.action in ("all", "proof"):
        proof(out)


if __name__ == "__main__":
    main()
