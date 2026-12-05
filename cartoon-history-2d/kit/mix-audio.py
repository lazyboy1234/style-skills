#!/usr/bin/env python3
"""Join rendered PNG frames with the narration, real recorded SFX cues and an optional real music bed.

usage:
  python3 mix-audio.py --frames DIR --voice narration.wav --out final.mp4
                       [--prefix f_] [--fps 30]
                       [--cues cues.json --manifest sfx-manifest.json]
                       [--music bed.wav] [--music-db -20] [--music-start 0] [--music-fade 0.6]
                       [--lufs -15] [--keep-temp DIR] [--dry-run]

What it does
  1. Checks every input and stops on the first problem (exit 2):
     - frames: <prefix><digits>.png, one padding width, no gaps in the numbering
     - voice: a real WAV on disk (RIFF/WAVE or RF64 header, PCM or float stream), not longer than the picture
     - every cue file: listed in the manifest with a non-empty "source", on disk, a real WAV, sha256 matches when given
     - music: on disk with a real audio stream
  2. Premix: narration at 0 dB (its timing and content are never changed), each cue placed with adelay at its
     own gain, the music bed low-passed at 15 kHz and set to --music-db, all summed with amix (normalize=0).
  3. Two-pass loudnorm on the premix to --lufs (must be -16 to -14), true peak -1.5 dBTP.
  4. Encode H.264 High, yuv420p, --fps, AAC 192k 48 kHz, +faststart.
  5. Measures the finished file with ebur128 and fails (exit 3) if it is outside -16 to -14 LUFS.

This tool only reads recorded files. It contains no tone, noise or signal source of any kind, and it never
writes a sound that did not come from a file you supplied.

cues.json:     [{"t": 1.0, "file": "sfx/chomp.wav", "db": -4}, ...]   (or {"cues": [...]}; paths relative to cues.json)
manifest:      {"sfx": [{"file": "sfx/chomp.wav", "source": "recorded by us, kitchen, 2026-11-30", "sha256": "optional"}]}
               (or a plain list; paths relative to the manifest)
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

LUFS_MIN, LUFS_MAX = -16.0, -14.0


def die(msg, code=2):
    print(f"mix-audio: {msg}", file=sys.stderr)
    sys.exit(code)


def run(cmd, capture=False):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        die(f"command failed ({r.returncode}): {' '.join(cmd)}\n{r.stderr[-2000:]}")
    return r.stderr if capture else None


def probe_audio(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
                        "stream=codec_name,sample_rate,channels:format=duration", "-of", "json", str(path)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        return None
    data = json.loads(r.stdout or "{}")
    streams = data.get("streams") or []
    if not streams:
        return None
    s = streams[0]
    try:
        dur = float((data.get("format") or {}).get("duration") or 0)
    except ValueError:
        dur = 0.0
    return {"codec": s.get("codec_name", ""), "rate": s.get("sample_rate"), "channels": s.get("channels"), "duration": dur}


def check_wav(path, what):
    p = Path(path)
    if not p.is_file():
        die(f"{what}: file missing: {p}")
    with open(p, "rb") as fh:
        head = fh.read(12)
    if len(head) < 12 or head[0:4] not in (b"RIFF", b"RF64") or head[8:12] != b"WAVE":
        die(f"{what}: not a WAV file (no RIFF/WAVE header): {p}")
    info = probe_audio(p)
    if not info or not info["codec"].startswith("pcm_"):
        die(f"{what}: WAV has no PCM/float audio stream: {p}")
    if info["duration"] <= 0:
        die(f"{what}: WAV is empty: {p}")
    return info


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_frames(frames_dir, prefix):
    d = Path(frames_dir)
    if not d.is_dir():
        die(f"frames folder missing: {d}")
    pat = re.compile(r"^" + re.escape(prefix) + r"(\d+)\.png$")
    found = sorted((int(m.group(1)), len(m.group(1))) for n in os.listdir(d) if (m := pat.match(n)))
    if not found:
        die(f"no {prefix}<number>.png frames in {d}")
    widths = {w for _, w in found}
    if len(widths) != 1:
        die(f"frame numbers use mixed padding widths {sorted(widths)} in {d}")
    nums = [n for n, _ in found]
    missing = sorted(set(range(nums[0], nums[-1] + 1)) - set(nums))
    if missing:
        die(f"{len(missing)} frames missing, first {missing[:10]} (render them before mixing)")
    return d, nums[0], len(nums), widths.pop()


def load_manifest(path):
    p = Path(path).resolve()
    if not p.is_file():
        die(f"manifest missing: {p}")
    data = json.loads(p.read_text())
    items = data.get("sfx", data.get("files", [])) if isinstance(data, dict) else data
    out = {}
    for it in items:
        if not isinstance(it, dict) or not it.get("file"):
            die(f"manifest entry without a file: {it}")
        f = (p.parent / it["file"]).resolve()
        if not str(it.get("source", "")).strip():
            die(f"manifest entry has no source (where the recording came from): {it['file']}")
        out[str(f)] = it
    return out


def main():
    ap = argparse.ArgumentParser(description="Mux frames + narration + real SFX + optional music, loudness -16..-14 LUFS.")
    ap.add_argument("--frames", required=True)
    ap.add_argument("--prefix", default="f_")
    ap.add_argument("--fps", type=float, default=30.0)
    ap.add_argument("--voice", required=True)
    ap.add_argument("--cues")
    ap.add_argument("--manifest")
    ap.add_argument("--music")
    ap.add_argument("--music-db", type=float, default=-20.0)
    ap.add_argument("--music-start", type=float, default=0.0)
    ap.add_argument("--music-fade", type=float, default=0.6)
    ap.add_argument("--lufs", type=float, default=-15.0)
    ap.add_argument("--crf", type=int, default=16)
    ap.add_argument("--out", required=True)
    ap.add_argument("--keep-temp")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            die(f"{tool} not found on PATH")
    if not (LUFS_MIN <= a.lufs <= LUFS_MAX):
        die(f"--lufs {a.lufs} is outside {LUFS_MIN}..{LUFS_MAX}")

    fdir, start, count, width = load_frames(a.frames, a.prefix)
    dur = count / a.fps
    print(f"frames: {count} ({a.prefix}{start:0{width}d}.png ..) = {dur:.3f} s at {a.fps:g} fps")

    voice = Path(a.voice).resolve()
    vinfo = check_wav(voice, "voice")
    if vinfo["duration"] > dur + 0.1:
        die(f"narration is {vinfo['duration']:.2f} s but the picture is {dur:.2f} s: render more frames, never cut the voice")
    print(f"voice: {voice.name} {vinfo['codec']} {vinfo['rate']} Hz x{vinfo['channels']}, {vinfo['duration']:.2f} s")

    cues = []
    if a.cues:
        if not a.manifest:
            die("--cues needs --manifest: every SFX must be traced to a real recording")
        manifest = load_manifest(a.manifest)
        cp = Path(a.cues).resolve()
        if not cp.is_file():
            die(f"cues file missing: {cp}")
        raw = json.loads(cp.read_text())
        raw = raw.get("cues", []) if isinstance(raw, dict) else raw
        for i, c in enumerate(raw):
            if "file" not in c or "t" not in c:
                die(f"cue {i} needs t and file: {c}")
            f = (cp.parent / c["file"]).resolve()
            ent = manifest.get(str(f))
            if ent is None:
                die(f"cue {i} file is not in the manifest: {f}")
            info = check_wav(f, f"cue {i}")
            if ent.get("sha256") and sha256(f) != str(ent["sha256"]).lower():
                die(f"cue {i} sha256 does not match the manifest: {f}")
            t = float(c["t"])
            if not (0 <= t < dur):
                die(f"cue {i} at {t} s is outside the picture (0..{dur:.2f} s)")
            cues.append({"t": t, "file": f, "db": float(c.get("db", 0.0)), "dur": info["duration"]})
        print(f"cues: {len(cues)} real recorded WAVs, all traced to the manifest")
    elif a.manifest:
        print("manifest given without --cues: no SFX placed")

    music = None
    if a.music:
        music = Path(a.music).resolve()
        if not music.is_file():
            die(f"music file missing: {music}")
        minfo = probe_audio(music)
        if not minfo or minfo["duration"] < 1.0:
            die(f"music has no usable audio stream: {music}")
        print(f"music: {music.name} {minfo['duration']:.1f} s, low-passed at 15 kHz, {a.music_db:+.1f} dB")

    # ---------- premix graph ----------
    fmt = "aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo"
    inputs, parts, labels = ["-i", str(voice)], [f"[0:a]{fmt},apad[v]"], ["[v]"]
    for i, c in enumerate(cues, start=1):
        inputs += ["-i", str(c["file"])]
        ms = int(round(c["t"] * 1000))
        parts.append(f"[{i}:a]{fmt},volume={c['db']}dB,adelay={ms}:all=1[c{i}]")
        labels.append(f"[c{i}]")
    if music:
        m = len(cues) + 1
        inputs += ["-stream_loop", "-1", "-ss", str(a.music_start), "-i", str(music)]
        fade_st = max(0.0, dur - a.music_fade)
        parts.append(f"[{m}:a]{fmt},lowpass=f=15000,volume={a.music_db}dB,afade=t=out:st={fade_st:.3f}:d={a.music_fade}[m]")
        labels.append("[m]")
    parts.append(f"{''.join(labels)}amix=inputs={len(labels)}:normalize=0:duration=first,atrim=0:{dur:.6f}[mix]")
    graph = ";".join(parts)

    tmp_ctx = None
    if a.keep_temp:
        tmp = Path(a.keep_temp).resolve()
        tmp.mkdir(parents=True, exist_ok=True)
    else:
        tmp_ctx = tempfile.TemporaryDirectory(prefix="mixaudio-")
        tmp = Path(tmp_ctx.name)
    premix, master = tmp / "premix.wav", tmp / "master.wav"
    out = Path(a.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)

    cmd_premix = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *inputs, "-filter_complex", graph,
                  "-map", "[mix]", "-t", f"{dur:.6f}", "-ar", "48000", "-c:a", "pcm_f32le", str(premix)]
    ln = f"loudnorm=I={a.lufs}:TP=-1.5:LRA=11"
    cmd_pass1 = ["ffmpeg", "-hide_banner", "-nostats", "-i", str(premix), "-af", f"{ln}:print_format=json", "-f", "null", "-"]
    pattern = str(fdir / f"{a.prefix}%0{width}d.png")
    cmd_mux = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-framerate", f"{a.fps:g}", "-start_number", str(start),
               "-i", pattern, "-i", str(master), "-map", "0:v:0", "-map", "1:a:0",
               "-c:v", "libx264", "-profile:v", "high", "-preset", "slow", "-crf", str(a.crf), "-pix_fmt", "yuv420p",
               "-r", f"{a.fps:g}", "-frames:v", str(count), "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
               "-t", f"{dur:.6f}", "-movflags", "+faststart", str(out)]
    if a.dry_run:
        print("\n[dry run] all inputs passed. Commands:")
        for c in (cmd_premix, cmd_pass1, ["ffmpeg", "...", "-af", f"{ln}:measured_*...:linear=true", str(master)], cmd_mux):
            print("  " + " ".join(c))
        return

    run(cmd_premix)
    err = run(cmd_pass1, capture=True)
    js = err[err.rfind("{"):err.rfind("}") + 1]
    try:
        m1 = json.loads(js)
    except json.JSONDecodeError:
        die("could not read loudnorm measurement")
    ln2 = (f"{ln}:measured_I={m1['input_i']}:measured_TP={m1['input_tp']}:measured_LRA={m1['input_lra']}"
           f":measured_thresh={m1['input_thresh']}:offset={m1['target_offset']}:linear=true")
    run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(premix), "-af", f"{ln2},aresample=48000",
         "-ar", "48000", "-c:a", "pcm_s24le", str(master)])
    run(cmd_mux)

    rep = run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(out), "-map", "0:a:0", "-af", "ebur128=peak=true",
               "-f", "null", "-"], capture=True)
    summary = rep[rep.rfind("Summary:"):]
    mi = re.search(r"I:\s+(-?[\d.]+) LUFS", summary)
    mp = re.search(r"Peak:\s+(-?[\d.]+) dBFS", summary)
    if not mi:
        die("could not measure the finished file's loudness", 3)
    lufs = float(mi.group(1))
    print(f"wrote {out}\n  loudness {lufs:.1f} LUFS integrated, true peak {mp.group(1) if mp else '?'} dBTP, {dur:.3f} s")
    if tmp_ctx:
        tmp_ctx.cleanup()
    if not (LUFS_MIN <= lufs <= LUFS_MAX):
        die(f"finished file is {lufs:.1f} LUFS, outside {LUFS_MIN}..{LUFS_MAX}", 3)


if __name__ == "__main__":
    main()
