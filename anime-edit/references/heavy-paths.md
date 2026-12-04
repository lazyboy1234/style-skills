# Heavy and optional paths

The skill runs on a normal Mac (Level 1-2). Everything here is optional: it raises the ceiling but is never required. `python3 scripts/doctor.py` shows what works on the machine and the fallback for anything missing.

## Install ladder

| Level | What | Install |
|---|---|---|
| 1 | ffmpeg, uv, numpy/OpenCV/Pillow/librosa, fonts | `bash setup.sh` |
| 2 | + matte (isnet-anime), eyes (imgutils), beats (beat_this), ocr (RapidOCR), gl (moderngl + gl-transitions) | `bash setup.sh --extras matte,eyes,beats,ocr,gl` |
| 3 | + rife (rife-ncnn-vulkan), depth (DA-V2 Small), upscale (Real-ESRGAN ncnn), sam2 | `bash setup.sh --extras all` |

Measured on the Mac mini (M4 Pro, 24 GB), 2026-12-03: `setup.sh --extras all` took 2 min 30 s. The RIFE dev copy was linked, so the 830 MB zip was not downloaded. `doctor.py` reported all 10 extras OK in 42 s, capability level 3.

## Mac GPU

- **RIFE** (`fx_rife.py`): rife-ncnn-vulkan through MoltenVK. Measured earlier at 1080p 4x: 480 frames in 220 s, peak 2.6 GB. Splits at source cuts and smear frames, dedupes held drawings. `--blur N` gives real motion blur.
- **Depth** (`fx_depth.py`): Depth Anything V2 Small on MPS, about 9 s cold for one frame. The isnet-anime matte plus a depth-connected limb fill makes the subject layer, and a guided filter snaps its alpha to the line art.
- **moderngl** (`fx_gl.py`): GL 4.1 on Metal, about 0.5 s per 1080p transition frame. The 467 gl-transitions store uniform defaults in comments, and `parse_defaults` reads them. Without that, shaders render black.
- **Real-ESRGAN** (`fx_upscale.py`): realesr-animevideov3, 15 frames of 1080p x2 then back down to 1080p in 32 s. Use it on 720p or soft sources only.

## A CUDA box over ssh (any Linux machine with an NVIDIA GPU)

Called `gpu` below (ours is an unattended Dell with a Quadro RTX 5000). Run one job at a time; if you have a memory-queue wrapper, run the job through it. The command and its inputs must exist on the box, so stream them to `/tmp/<job>/` first:

```bash
ssh gpu 'mkdir -p /tmp/m6-depth'
ffmpeg -nostdin -v error -ss 75.0 -i SRC.mp4 -frames:v 1 -f image2pipe -c:v png - | ssh gpu 'cat > /tmp/m6-depth/still.png'
ffmpeg -nostdin -v error -ss 39.33 -i SRC.mp4 -t 2.05 -c:v libx264 -crf 8 -an -f matroska - | ssh gpu 'cat > /tmp/m6-rife/clip.mkv'
scp scripts/fx_depth.py ~/.u2net/isnet-anime.onnx gpu:/tmp/m6-depth/
ssh gpu 'cd /tmp/m6-depth && ANIME_EDIT_ISNET=/tmp/m6-depth/isnet-anime.onnx ~/.local/bin/uv run -q fx_depth.py still.png --at 0 --move push -o parallax.mp4'
scp gpu:/tmp/m6-depth/parallax.mp4 work/ && ssh gpu 'rm -r /tmp/m6-depth'
```

Excerpts are streamed over ssh into the job's /tmp folder and deleted afterwards. Never copy sources into project folders. If the box is unattended, never touch its sshd or network: ssh is the only way back in.

Measured 2026-12-03: depth push (3 layers, isnet matte) 17-31 s, peak 1.5-2.3 GB. RIFE v4.26 4x on 2 s of 1080p: 153 s, peak 5.2 GB RAM. **On the CUDA box, ncnn ran on the CPU** (GPU 0%): the ubuntu binary did not pick up the NVIDIA Vulkan ICD from a non-interactive session. For CUDA speed there, use Practical-RIFE (PyTorch, MIT) or set `VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/nvidia_icd.json`. The second one is untested.

Worth doing on CUDA: SAM 2.1 large for long shots (`--extras sam2` installs hiera-small; large is the same API), BiRefNet at full resolution, Practical-RIFE / GMFSS for heavy slow motion, Video Depth Anything Small for moving-camera parallax. **MatAnyone is non-commercial**: mention it, never ship it in a free edit.

## After Effects owners (`ae_export.py`)

```bash
python3 scripts/ae_export.py edit.json -o build.jsx   # File > Scripts > Run Script File in AE
```

This builds a comp with footage layers (time-stretched, in and out points), Scale and Position keys from `crop_keys`, and effects by matchName. It is the same idea as Clinjo's `ae.js` / `build.jsx` bridge. Render with `aerender` or a nexrender JSON job (put `build.jsx` in the job's script asset). Clinjo found AE did not beat the Python route, so this is a finishing convenience.

| Our EDL | AE |
|---|---|
| shot clip / in / dur / speed | footage layer, startTime, in/outPoint, stretch |
| crop_keys, scale | Scale + Position keyframes |
| fx zoom | Scale keys, easy ease |
| fx shake | `wiggle(18, px)` expression, gated in time |
| fx blur / dir_whip | `ADBE Gaussian Blur 2` / `ADBE Motion Blur` |
| fx zoom_whip / radial | `CC Radial Fast Blur` |
| fx glow / deep_glow | `ADBE Glo2` (or Deep Glow if installed) |
| fx bw / tint | `ADBE Tint` (try `ADBE Tritone` for a colour B&W) |
| fx flash | white solid, Opacity 100 → 0 |
| text layers | text layers (size, stroke 10%, position) |
| unknown fx | comp marker with the effect name |

## HTML motion graphics

For UI-style pieces (pill labels, node diagrams, title bars like Clinjo's own video), use HyperFrames (Apache-2.0, preferred) or Remotion (free for individuals and companies of up to 3 people, paid above that). Run one headless Chrome at a time and render to PNG frames or ProRes 4444, then put them on top as an `over` layer.

## Licence traps (do not vendor these into the MIT repo)

MatAnyone (S-Lab non-commercial), CoTracker (CC BY-NC 4.0), madmom models (CC BY-NC-SA), Depth Anything V2 Base/Large/Giant (CC BY-NC 4.0; **Small is Apache-2.0**), lygia (Prosperity), DepthFlow (AGPL-3.0), Essentia (AGPL), RobustVideoMatting (GPL-3.0), Remotion (team-size limit). The defaults we ship are all permissive: isnet-anime, BiRefNet, SAM 2.1, RIFE, DA-V2-Small, beat_this, imgutils, moderngl, gl-transitions (MIT per file), Real-ESRGAN ncnn (BSD-3), RapidOCR (Apache-2.0).
