#!/bin/sh
# Known-good one-command example: speed ramp with interpolation, SVG slash mask reveal, SVG keyframe motif,
# beat-timed grades, bespoke synthesised SFX under the Windburn song. About 3 s, 1280x720, 30 fps.
#   sh example.sh OUT_DIR [CLIP_A] [CLIP_B] [SONG_START_S] [SONG]
# Defaults point at a contest toolkit's ../shared folder; pass CLIP_A, CLIP_B and SONG anywhere else.
# Example only: copy the plumbing, choose your own clips, timing, motif, grade and sound.
set -e
K=$(cd "$(dirname "$0")" && pwd); O=${1:?usage: sh example.sh OUT_DIR [CLIP_A] [CLIP_B] [SONG_START_S] [SONG]}
A=${2:-$K/../shared/ready-clips/05_blue.mp4}; B=${3:-$K/../shared/ready-clips/06_blue_burst.mp4}; SS=${4:-0}; SONG=${5:-$K/../shared/windburn-21s.wav}
mkdir -p "$O"; F="ffmpeg -nostdin -y -v error"
HIT=1.0; REV=1.9; DUR=3.2
# 1 speed ramp: 0-1 s real time, 1-1.6 s of source slowed 2x with motion interpolation, then real time again
$F -i "$A" -filter_complex "[0:v]fps=30,scale=1280:720,setsar=1,split=3[a][b][c];\
[a]trim=0:1,setpts=PTS-STARTPTS[a1];\
[b]trim=1:1.6,setpts=2*(PTS-STARTPTS),minterpolate=fps=60:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1,fps=30[b1];\
[c]trim=1.6:2.6,setpts=PTS-STARTPTS[c1];[a1][b1][c1]concat=n=3:v=1:a=0[v]" -map "[v]" -c:v libx264 -crf 14 "$O/1-ramp.mp4"
# 2 SVG matte: clip B shows through a slash that opens at REV
node "$K/svgfx.mjs" "$K/scenes/slash-mask.js" --under "$O/1-ramp.mp4" --reveal "$B" --reveal-at $REV --dur $DUR --p "{\"at\":$REV}" -o "$O/2-mask.mp4"
# 3 SVG keyframes: the motif draws in and turns one notch on HIT
node "$K/svgfx.mjs" "$K/scenes/wheel.js" --under "$O/2-mask.mp4" --dur $DUR --p "{\"hit\":$HIT}" -o "$O/3-fx.mp4"
# 4 grades on the beat: cold before HIT, red monochrome hold until REV, 2-frame white flash, warm payoff
$F -i "$O/3-fx.mp4" -vf "eq=saturation=0.55:contrast=1.05:enable='lt(t,$HIT)',\
hue=s=0:enable='between(t,$HIT,$REV)',colorchannelmixer=rr=1.15:gg=0.42:bb=0.38:enable='between(t,$HIT,$REV)',eq=contrast=1.3:enable='between(t,$HIT,$REV)',\
eq=brightness=0.45:enable='between(t,$REV,$REV+0.066)',\
colorbalance=rm=0.10:gm=0.03:bm=-0.12:enable='gte(t,$REV+0.066)'" -c:v libx264 -crf 14 "$O/4-grade.mp4"
# 5 sound: song in front, bespoke SFX on the visible causes
for k in ring slash thump crack; do sh "$K/sfx.sh" $k "$O/sfx-$k.wav" >/dev/null; done
ms() { /usr/bin/python3 -c "print(int(round(($1)*1000)))"; }
$F -ss $SS -t $DUR -i "$SONG" -i "$O/sfx-ring.wav" -i "$O/sfx-slash.wav" -i "$O/sfx-thump.wav" -i "$O/sfx-crack.wav" -filter_complex "\
[0:a]aformat=sample_rates=48000:channel_layouts=stereo[m];\
[1:a]adelay=$(ms $HIT):all=1,volume=-14dB[r];[2:a]adelay=$(ms "$REV-0.12"):all=1,volume=-16dB[s];\
[3:a]adelay=$(ms $REV):all=1,volume=-8dB[t];[4:a]adelay=$(ms $REV):all=1,volume=-12dB[c];\
[m][r][s][t][c]amix=inputs=5:normalize=0:duration=first,alimiter=limit=0.95" -c:a pcm_s16le "$O/5-mix.wav"
$F -i "$O/4-grade.mp4" -i "$O/5-mix.wav" -map 0:v -map 1:a -c:v copy -c:a aac -b:a 256k -shortest -movflags +faststart "$O/example.mp4"
# 6 proof: decode check and a frame strip around each event
$F -i "$O/example.mp4" -xerror -f null -
$F -i "$O/example.mp4" -vf "select='eq(n\,15)+eq(n\,31)+eq(n\,36)+eq(n\,56)+eq(n\,58)+eq(n\,62)+eq(n\,80)',scale=426:-1,tile=7x1" -frames:v 1 -fps_mode vfr "$O/strip.png"
rm -f "$O"/[1-5]-*.mp4 "$O/5-mix.wav" "$O"/sfx-*.wav
echo "$O/example.mp4  $O/strip.png"
