"""Swap frame ranges of a finished cut for fresh three.js renders, burn the same captions onto the new frames, keep the audio as is.
usage: /usr/bin/python3 swap.py CUT.mp4 OUT.mp4 --seg A:B:DIR [--seg A:B:DIR ...] [--ass caps.ass] [--fonts DIR] [--prefix f_] [--crf 16]
  A:B is the half-open frame range [A, B) in CUT; DIR holds <prefix><frame:05d>.png for every frame in it (render.mjs output).
  --ass: the cut's caption file; it is burned onto the new frames at their real time so captions match the untouched parts.
  --frames-only DIR: instead of a video, write captioned PNGs of the --seg ranges into DIR (for side-by-side sheets).
Needs an ffmpeg with libass (FFMPEG env var, default: ffmpeg-full from Homebrew if present, else ffmpeg)."""
import json, os, subprocess, sys
from pathlib import Path

argv = sys.argv[1:]
opt = lambda k, d=None: argv[argv.index(k) + 1] if k in argv else d
FF = os.environ.get('FFMPEG') or next((p for p in ('/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg',) if Path(p).exists()), 'ffmpeg')
FP = str(Path(FF).with_name('ffprobe')) if Path(FF).is_absolute() else 'ffprobe'
cut, out = argv[0], argv[1]
segs = sorted((int(a), int(b), d) for a, b, d in (s.split(':', 2) for s in [argv[i + 1] for i, x in enumerate(argv) if x == '--seg']))
ass, fonts, prefix, crf = opt('--ass'), opt('--fonts'), opt('--prefix', 'f_'), opt('--crf', '16')
info = json.loads(subprocess.check_output([FP, '-v', 'error', '-select_streams', 'v:0', '-count_packets', '-show_entries',
                                           'stream=r_frame_rate,nb_read_packets,width,height', '-of', 'json', cut]))['streams'][0]
num, den = map(int, info['r_frame_rate'].split('/')); fps = num / den; N = int(info['nb_read_packets'])
for a, b, d in segs:
    miss = [f for f in range(a, b) if not (Path(d) / f'{prefix}{f:05d}.png').exists()]
    if miss: sys.exit(f'missing {len(miss)} frames in {d}, first {miss[0]}')
esc = lambda p: p.replace('\\', '\\\\').replace(':', '\\:').replace("'", "\\'").replace(',', '\\,')
def burn(a):
    s = f'setpts=({a}+N)/({fps}*TB)'
    if ass: s += f",ass='{esc(ass)}'" + (f":fontsdir='{esc(fonts)}'" if fonts else '')
    return s + f",scale={info['width']}:{info['height']},format=yuv420p"

if opt('--frames-only'):
    od = Path(opt('--frames-only')); od.mkdir(parents=True, exist_ok=True)
    for a, b, d in segs:
        subprocess.run([FF, '-v', 'error', '-y', '-framerate', str(fps), '-start_number', str(a), '-i', str(Path(d) / f'{prefix}%05d.png'),
                        '-frames:v', str(b - a), '-vf', burn(a).replace(',format=yuv420p', ''), '-start_number', str(a), str(od / f'{prefix}%05d.png')], check=True)
    print('captioned frames ->', od); sys.exit()

ins, parts, fc, k = ['-i', cut], [], [], 0
cur = 0
for a, b, d in segs:
    if a > cur: fc.append(f'[0:v]trim=start_frame={cur}:end_frame={a},setpts=PTS-STARTPTS,format=yuv420p[p{k}]'); parts.append(f'[p{k}]'); k += 1
    ins += ['-framerate', str(fps), '-start_number', str(a), '-i', str(Path(d) / f'{prefix}%05d.png')]
    n_in = ins.count('-i') - 1
    fc.append(f'[{n_in}:v]trim=end_frame={b - a},{burn(a)},setpts=PTS-STARTPTS[p{k}]'); parts.append(f'[p{k}]'); k += 1
    cur = b
if cur < N: fc.append(f'[0:v]trim=start_frame={cur},setpts=PTS-STARTPTS,format=yuv420p[p{k}]'); parts.append(f'[p{k}]'); k += 1
fc.append(''.join(parts) + f'concat=n={len(parts)}:v=1:a=0[v]')
cmd = [FF, '-v', 'error', '-y', *ins, '-filter_complex', ';'.join(fc), '-map', '[v]', '-map', '0:a?', '-c:v', 'libx264', '-preset', 'slow', '-crf', crf,
       '-pix_fmt', 'yuv420p', '-r', f'{num}/{den}', '-c:a', 'copy', '-movflags', '+faststart', out]
subprocess.run(cmd, check=True)
print('wrote', out)
