#!/usr/bin/env node
// SVG keyframes and masks over live footage. Playwright renders an anime.js 4.5.0 timeline frame by frame
// (deterministic seek, transparent background), ffmpeg composites it.
//   node svgfx.mjs SCENE.js --under CLIP.mp4 -o OUT.mp4 [--ss 0] [--dur S] [--fps 30] [--w 1280 --h 720]
//                  [--reveal CLIP_B.mp4 --reveal-at S]   scene alpha becomes a matte: CLIP_B shows through it
//                  [--p '{"hit":1.2}']                    params, read in the scene as P
//   node svgfx.mjs SCENE.js --alpha OUT.mov --dur S       overlay alone as ProRes 4444 with alpha
// SCENE.js is a function body run with (stage, anime, W, H, FPS, P): build SVG inside the <svg> `stage`,
// return an anime.js timeline made with autoplay:false (or a function ms => draw). See scenes/.
import { createRequire } from 'node:module';
import { execSync, spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
const require = createRequire(import.meta.url);
const { chromium } = (() => { try { return require('playwright'); } catch { return require(path.join(execSync('npm root -g').toString().trim(), 'playwright')); } })();
const here = path.dirname(new URL(import.meta.url).pathname);
const args = process.argv.slice(2);
const opt = (k, d) => { const i = args.indexOf(k); return i >= 0 ? args.splice(i, 2)[1] : d; };
const W = +opt('--w', 1280), H = +opt('--h', 720), FPS = +opt('--fps', 30), ss = +opt('--ss', 0);
const under = opt('--under'), reveal = opt('--reveal'), revealAt = +opt('--reveal-at', 0);
const out = opt('-o', opt('--out')), alpha = opt('--alpha'), P = JSON.parse(opt('--p', '{}'));
const durArg = opt('--dur'); let dur = durArg != null ? +durArg : null;
const scene = args[0];
if (!scene || (!out && !alpha) || (out && !under)) { console.error('usage: node svgfx.mjs SCENE.js --under CLIP.mp4 -o OUT.mp4 [--dur S] | --alpha OUT.mov --dur S'); process.exit(2); }
const probe = f => +execSync(`ffprobe -v error -show_entries format=duration -of csv=p=0 "${f}"`).toString();
if (dur == null) dur = under ? probe(under) - ss : null;
const lib = fs.readFileSync(path.join(here, 'vendor/animejs-4.5.0/dist/bundles/anime.umd.min.js'), 'utf8');
const body = fs.readFileSync(scene, 'utf8');
const html = `<!doctype html><html><head><style>html,body{margin:0;background:transparent;overflow:hidden}</style></head><body>
<svg id="stage" xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}"></svg>
<script>${lib}</script><script>
window.__tl = (function(stage, anime, W, H, FPS, P){ ${body}\n })(document.getElementById('stage'), anime, ${W}, ${H}, ${FPS}, ${JSON.stringify(P)});
window.__seek = ms => typeof __tl === 'function' ? __tl(ms) : __tl.seek(ms);
window.__len = typeof __tl === 'function' ? null : __tl.duration;
</script></body></html>`;
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: W, height: H }, deviceScaleFactor: 1 });
const errs = []; page.on('pageerror', e => errs.push(e.message));
await page.setContent(html);
if (errs.length) { console.error('scene error:', errs.join('\n')); await browser.close(); process.exit(1); }
if (dur == null) dur = (await page.evaluate(() => window.__len)) / 1000;
const n = Math.round(dur * FPS);
const vf = `fps=${FPS},scale=${W}:${H}:force_original_aspect_ratio=increase,crop=${W}:${H},setsar=1`;
let ff;
if (alpha) ff = ['-f', 'image2pipe', '-framerate', FPS, '-i', '-', '-c:v', 'prores_ks', '-profile:v', '4444', '-pix_fmt', 'yuva444p10le', alpha];
else {
  const ins = ['-ss', ss, '-t', dur, '-i', under, '-f', 'image2pipe', '-framerate', FPS, '-i', '-'];
  let fc = `[0:v]${vf}[b];[1:v]format=rgba[o];`;
  if (reveal) { ins.push('-i', reveal); fc += `[2:v]${vf},tpad=start_duration=${revealAt}:start_mode=clone,trim=duration=${dur}[r];[o]alphaextract[m];[r][m]alphamerge[rm];[b][rm]overlay=format=auto,format=yuv420p[v]`; }
  else fc += `[b][o]overlay=format=auto,format=yuv420p[v]`;
  ff = [...ins, '-filter_complex', fc, '-map', '[v]', '-frames:v', n, '-c:v', 'libx264', '-crf', '14', '-preset', 'medium', '-an', out];
}
const p = spawn('ffmpeg', ['-nostdin', '-y', '-v', 'error', ...ff.map(String)], { stdio: ['pipe', 'inherit', 'inherit'] });
for (let i = 0; i < n; i++) {
  await page.evaluate(ms => { window.__seek(ms); }, (i / FPS) * 1000);
  const png = await page.screenshot({ omitBackground: true, type: 'png' });
  if (!p.stdin.write(png)) await new Promise(r => p.stdin.once('drain', r));
}
p.stdin.end(); await browser.close();
const code = await new Promise(r => p.on('close', r));
if (code) process.exit(code);
console.log(`${alpha || out}  ${n} frames @ ${FPS} fps  ${W}x${H}${errs.length ? '  scene errors: ' + errs.join('; ') : ''}`);
