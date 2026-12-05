#!/usr/bin/env node
// Render a cartoon-history-2d scene to PNG frames: Canvas 2D in headless Chromium (playwright-core), deterministic, frame by frame.
// The scene is a story.json (drawn by draw-helpers.js drawStory) or your own ES module exporting
//   export const duration = 12.0;                  // seconds (optional if --duration or words.json gives it)
//   export function draw(ctx, t, D, info) { ... }  // D = every export of draw-helpers.js, ctx is in 1080x1920 units
// A story.json may name "extend": "props.js" (relative to the story): a module exporting register(D) that adds your own props
// with D.registerProp(name, fn, box). Never opens a visible window; always closes what it opened. Files are read in place
// through a local server, never copied.
//
// usage: node render.mjs <story.json|scene.js> <out_dir> [--words words.json] [--res 1080] [--fps 30] [--frames A-B|A,B,C]
//                        [--font Caption.ttf] [--prefix f_] [--duration S] [--root DIR ...] [--no-captions]
//                        [--tabs N] [--cdp http://127.0.0.1:9222 --port P] [--check]
//        node render.mjs <story.json|scene.js> --lint [--words words.json]     (pacing + staging lint, no browser)
//        node render.mjs <story.json|scene.js> <out_dir> --check [--words ...]  (frame self-check every 0.5 s, see below)
// --cdp connects to a Chrome that is already running headless (for example on a render box through an ssh tunnel) instead of
// launching one; --port fixes the local file server port so a reverse tunnel can expose it to that Chrome.
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseWords } from './draw-helpers.js';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const VALUE_FLAGS = new Set(['--words', '--res', '--fps', '--frames', '--font', '--prefix', '--duration', '--root', '--tabs', '--cdp', '--port']);
const argv = process.argv.slice(2), pos = [], opt = {}, roots = [];
for (let i = 0; i < argv.length; i++) {
  const a = argv[i];
  if (VALUE_FLAGS.has(a)) { const v = argv[++i]; if (v === undefined) die(`${a} needs a value`); if (a === '--root') roots.push(path.resolve(v)); else opt[a] = v; }
  else if (a.startsWith('--')) opt[a] = true;
  else pos.push(a);
}
function die(msg) { console.error('render.mjs:', msg); process.exit(2); }
if (!pos[0]) die('usage: node render.mjs <story.json|scene.js> <out_dir> [--words words.json] [--res 1080] [--fps 30] [--frames A-B] [--font F.ttf] [--prefix f_] [--lint] [--check]');
const scene = path.resolve(pos[0]);
if (!fs.existsSync(scene)) die(`scene not found: ${scene}`);
const isStory = scene.endsWith('.json');
const story = isStory ? JSON.parse(fs.readFileSync(scene, 'utf8')) : null;
const wordsPath = opt['--words'] ? path.resolve(opt['--words']) : null;
if (wordsPath && !fs.existsSync(wordsPath)) die(`words file not found: ${wordsPath}`);
const words = wordsPath ? parseWords(JSON.parse(fs.readFileSync(wordsPath, 'utf8'))) : [];
const fps = +(opt['--fps'] ?? story?.fps ?? 30);

// ---------- lint: pacing (measured reference: ~198 wpm, pauses <= 0.4 s, a new shot ~every 3 s, a change every 1 to 1.5 s)
// ---------- plus staging variety (a set per place, more than one camera angle, foreground depth)
const setName = (bg) => { const b = Array.isArray(bg) ? bg[0] : bg; if (!b) return 'none'; return b.type === 'set' ? b.name : b.type || 'throne'; };
function lint() {
  const rows = [];
  const add = (ok, what, value) => rows.push(`${ok ? 'PASS' : 'DIFF'}  ${what}: ${value}`);
  if (words.length > 1) {
    const span = words[words.length - 1].e - words[0].s, wpm = (words.length / span) * 60;
    add(wpm >= 195 && wpm <= 210, 'narration pace 195 to 210 wpm', `${wpm.toFixed(0)} wpm (${words.length} words over ${span.toFixed(2)} s)`);
    let worst = 0, at = 0;
    for (let i = 1; i < words.length; i++) { const g = words[i].s - words[i - 1].e; if (g > worst) { worst = g; at = words[i - 1].e; } }
    add(worst <= 0.4, 'longest pause <= 0.4 s', `${worst.toFixed(2)} s at ${at.toFixed(2)} s`);
  } else rows.push('SKIP  narration checks (no --words)');
  if (story) {
    const shots = story.shots || [];
    const lens = shots.map((s) => s.end - s.start);
    const mean = lens.reduce((a, b) => a + b, 0) / Math.max(1, lens.length);
    add(mean <= 3.6, 'mean shot length about 3 s', `${mean.toFixed(2)} s over ${shots.length} shots`);
    shots.forEach((s, i) => { if (s.end - s.start > 4.5) add(false, `shot ${i} length <= 4.5 s`, `${(s.end - s.start).toFixed(2)} s`); });
    for (let i = 1; i < shots.length; i++) if (Math.abs(shots[i].start - shots[i - 1].end) > 1e-6) add(false, `shots ${i - 1} and ${i} touch`, `gap ${(shots[i].start - shots[i - 1].end).toFixed(3)} s`);
    // every key, prop pop, entrance, move, fall, grow, shake, camera hit, background or flood step counts as a visual change
    let worstGap = 0, worstShot = -1;
    shots.forEach((s, i) => {
      const len = s.end - s.start, times = [0, len];
      const steps = (v) => (Array.isArray(v) ? v.map((x) => x.t ?? 0) : v && v.t != null ? [v.t] : []);
      const moves = (m) => (m || []).flatMap((k) => [k.t, k.t + (k.dur ?? 0.6)]);
      times.push(...steps(s.bg), ...steps(s.flood), ...(s.cam?.punch || []), ...(s.cam?.shake || []));
      for (const p of [...(s.props || []), ...(s.fg || [])]) {
        if (p.t0 != null) times.push(p.t0); if (p.t1 != null) times.push(p.t1);
        times.push(...moves(p.move)); if (p.fall) times.push(p.fall.t, p.fall.t + 0.4); if (p.grow) times.push(...p.grow); if (p.shake) times.push(p.shake[0]);
      }
      for (const c of s.chars || []) { if (c.enter != null) times.push(c.enter); if (c.exit != null) times.push(c.exit); for (const k of c.keys || []) times.push(k.t); times.push(...moves(c.move)); }
      const sorted = [...new Set(times.filter((x) => x >= 0 && x <= len))].sort((a, b) => a - b);
      let gap = 0; for (let j = 1; j < sorted.length; j++) gap = Math.max(gap, sorted[j] - sorted[j - 1]);
      if (gap > worstGap) { worstGap = gap; worstShot = i; }
      if (gap > 1.6) add(false, `shot ${i} changes every 1 to 1.5 s`, `${gap.toFixed(2)} s with nothing new`);
    });
    if (worstGap <= 1.6 && shots.length) add(true, 'every shot changes every 1 to 1.5 s', `longest still stretch ${worstGap.toFixed(2)} s (shot ${worstShot})`);
    const special = shots.filter((s) => s.transition && s.transition.type && s.transition.type !== 'cut').length;
    add(special <= 3, 'special transitions <= 3 (hard cuts by default)', `${special}`);
    const castIds = new Set(shots.flatMap((s) => (s.chars || []).map((c) => c.id)));
    add(castIds.size <= 6, 'small recurring cast (<= 6)', `${castIds.size}: ${[...castIds].join(', ')}`);
    const red = (story.captions?.red || []).length + words.filter((w) => w.red).length;
    add(red <= 6, 'red caption words used sparingly', `${red} words`);
    // staging variety: one set per place (no single set behind most shots), several camera angles, foreground depth
    const sets = shots.map((s) => setName(s.bg)), count = {};
    for (const n of sets) count[n] = (count[n] || 0) + 1;
    const [topSet, topN] = Object.entries(count).sort((a, b) => b[1] - a[1])[0] || ['none', 0];
    if (shots.length >= 5) add(topN / shots.length <= 0.6, 'a set per place (no one set behind > 60% of shots)', `${topSet} in ${topN} of ${shots.length} shots; sets: ${Object.keys(count).join(', ')}`);
    const angles = new Set(shots.map((s) => s.cam?.angle || 'eye')), fgShots = shots.filter((s) => (s.fg || []).length).length;
    if (shots.length >= 8) {
      add(angles.size >= 2, 'camera angles vary (eye, high, low)', [...angles].join(', '));
      add(fgShots >= 1, 'at least one foreground-depth shot', `${fgShots} shots with fg props`);
    } else rows.push(`INFO  angles used: ${[...angles].join(', ')}; fg shots: ${fgShots}`);
    if (words.length) {
      const end = shots.length ? shots[shots.length - 1].end : 0, last = words[words.length - 1].e;
      add(end >= last, 'picture covers the narration', `shots end ${end.toFixed(2)} s, last word ${last.toFixed(2)} s`);
    }
  }
  console.log(rows.join('\n'));
  return rows.some((r) => r.startsWith('DIFF')) ? 1 : 0;
}
if (opt['--lint']) process.exit(lint());

// ---------- frame self-check: catches the bug classes judges flag (reads boxes the kit logs while drawing) ----------
const area = (b) => Math.max(0, b[2] - b[0]) * Math.max(0, b[3] - b[1]);
const inter = (a, b) => [Math.max(a[0], b[0]), Math.max(a[1], b[1]), Math.min(a[2], b[2]), Math.min(a[3], b[3])];
const FRAME = [0, 0, 1080, 1920];
function checkFrame(t, items) {
  const out = [], heads = items.filter((x) => x.kind === 'head'), chars = items.filter((x) => x.kind === 'char');
  const props = items.filter((x) => x.kind === 'prop'), fgs = items.filter((x) => x.kind === 'fg'), wordsOn = items.filter((x) => x.kind === 'word');
  for (const h of heads) { const v = area(inter(h.box, FRAME)) / Math.max(1, area(h.box)); if (v < 0.8 && !h.moving && !h.offOk) out.push(`head of ${h.id || 'character'} only ${(v * 100).toFixed(0)}% in frame`); }
  for (const c of chars) { const v = area(inter(c.box, FRAME)) / Math.max(1, area(c.box)); if (v < 0.5 && !c.moving && !c.offOk) out.push(`${c.id || 'character'} only ${(v * 100).toFixed(0)}% in frame (half off the edge)`); }
  for (const p of props) {
    if (p.held) continue;
    for (const h of heads) {
      const top = [h.box[0], h.box[1], h.box[2], (h.box[1] + h.box[3]) / 2], pa = area(p.box);
      const hc = [(h.box[0] + h.box[2]) / 2, (h.box[1] + h.box[3]) / 2];
      if (p.box[0] <= hc[0] && hc[0] <= p.box[2] && p.box[1] <= hc[1] && hc[1] <= p.box[3]) continue; // furniture framing the head (throne back, doorway)
      if (pa < 2.5 * area(h.box) && area(inter(p.box, top)) > 0.25 * pa) out.push(`${p.type} sits over the head of ${h.id || 'a character'}`);
    }
  }
  for (const p of fgs) for (const h of heads) if (area(inter(p.box, h.box)) > 0.3 * area(h.box)) out.push(`foreground ${p.type} covers the face of ${h.id || 'a character'}`);
  const speaking = words.some((w) => t >= w.s - 0.05 && t <= w.e + 0.05);
  if (speaking && !chars.length && !props.length) out.push('empty frame while narration plays (no character or prop)');
  if (wordsOn.length) {
    const cap = wordsOn.reduce((b, w) => [Math.min(b[0], w.box[0]), Math.min(b[1], w.box[1]), Math.max(b[2], w.box[2]), Math.max(b[3], w.box[3])], [1e9, 1e9, -1e9, -1e9]);
    for (const h of heads) if (area(inter(cap, h.box)) > 0.1 * area(h.box)) out.push(`caption covers the face of ${h.id || 'a character'}`);
    for (const p of props) { const pa = area(p.box); if (pa < 300000 && area(inter(cap, p.box)) > 0.35 * pa) out.push(`caption covers the ${p.type}`); }
    for (let i = 0; i < wordsOn.length; i++) for (let j = i + 1; j < wordsOn.length; j++) {
      const a = wordsOn[i], b = wordsOn[j];
      if (a.line === b.line && area(inter(a.box, b.box)) > 4) out.push(`caption words "${a.text}" and "${b.text}" overlap`);
    }
  }
  return out;
}

if (!pos[1]) die('missing out_dir');
const outDir = path.resolve(pos[1]);
const res = +(opt['--res'] ?? 1080), prefix = opt['--prefix'] ?? 'f_';
const fontPath = opt['--font'] ? path.resolve(opt['--font']) : null;
if (fontPath && !fs.existsSync(fontPath)) die(`font not found: ${fontPath}`);
fs.mkdirSync(outDir, { recursive: true });
const extendPath = story?.extend ? path.resolve(path.dirname(scene), story.extend) : null;
if (extendPath && !fs.existsSync(extendPath)) die(`extend module not found: ${extendPath}`);

// files the page may read: the kit folder, the scene's folder, the words file, the font, and any --root folders
const allowed = [HERE, path.dirname(scene), ...(wordsPath ? [path.dirname(wordsPath)] : []), ...(fontPath ? [path.dirname(fontPath)] : []), ...(extendPath ? [path.dirname(extendPath)] : []), ...roots];
const MIME = { '.html': 'text/html', '.js': 'text/javascript', '.mjs': 'text/javascript', '.json': 'application/json', '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.ttf': 'font/ttf', '.otf': 'font/otf', '.woff': 'font/woff', '.woff2': 'font/woff2' };
const PAGE = `<!doctype html><html><head><meta charset="utf-8"><style>html,body{margin:0;background:#000}canvas{display:block}</style></head>
<body><canvas id="c"></canvas><script type="module">
import * as D from '/kit/draw-helpers.js';
window.KIT = {
  async load(cfg) {
    const cv = document.getElementById('c'); cv.width = cfg.w; cv.height = cfg.h;
    const ctx = cv.getContext('2d', { alpha: false });
    let family = cfg.family;
    if (cfg.font) { const ff = new FontFace('KitCaption', 'url(' + cfg.font + ')'); await ff.load(); document.fonts.add(ff); family = '"KitCaption", ' + family; }
    await document.fonts.ready;
    let draw, duration = cfg.duration, story = null, capOpts = {};
    if (cfg.extend) { const ext = await import(cfg.extend); if (typeof ext.register === 'function') ext.register(D); }
    if (cfg.isStory) {
      story = await (await fetch(cfg.scene)).json();
      draw = (c, t) => D.drawStory(c, story, t);
      duration ??= story.duration ?? (story.shots?.length ? story.shots[story.shots.length - 1].end : null);
      capOpts = story.captions || {};
    } else {
      const mod = await import(cfg.scene);
      const fn = mod.draw || mod.default;
      if (typeof fn !== 'function') throw new Error('scene module must export draw(ctx, t, D, info)');
      draw = (c, t, info) => fn(c, t, D, info);
      duration ??= mod.duration; capOpts = mod.captions || {};
    }
    const words = cfg.words ? D.parseWords(await (await fetch(cfg.words)).json()) : [];
    if (duration == null && words.length) duration = words[words.length - 1].e + 0.5;
    if (!(duration > 0)) throw new Error('no duration: set story.duration, export duration, pass --duration or --words');
    const k = cfg.w / D.SIZE.w;
    ctx.setTransform(k, 0, 0, k, 0, 0);
    const opts = { family, ...capOpts };
    const pages = cfg.captions && words.length ? D.captionPages(words, ctx, opts) : [];
    this.s = { cv, ctx, k, draw, fps: cfg.fps, pages, opts, story };
    return { frames: Math.ceil(duration * cfg.fps - 1e-6), duration, words: words.length, pages: pages.length };
  },
  frame(f, log) {
    const { cv, ctx, k, draw, fps, pages, opts, story } = this.s, t = f / fps;
    D.logReset(!!log);
    ctx.setTransform(k, 0, 0, k, 0, 0);
    ctx.fillStyle = '#000'; ctx.fillRect(0, 0, D.SIZE.w, D.SIZE.h);
    ctx.save(); draw(ctx, t, { frame: f, fps, story }); ctx.restore();
    if (pages.length) { ctx.setTransform(k, 0, 0, k, 0, 0); D.drawCaptions(ctx, pages, t, opts); }
    const items = log ? D.LOG.items.slice() : null; D.logReset(false);
    return { url: cv.toDataURL('image/png'), items };
  },
};
window.KIT_READY = true;
</script></body></html>`;
const fsUrl = (p) => '/fs' + p.split(path.sep).map(encodeURIComponent).join('/');
const server = http.createServer((req, res2) => {
  const u = decodeURIComponent(new URL(req.url, 'http://x').pathname);
  if (u === '/') { res2.writeHead(200, { 'Content-Type': 'text/html' }); res2.end(PAGE); return; }
  let p = null;
  if (u.startsWith('/kit/')) p = path.join(HERE, path.normalize(u.slice(5)));
  else if (u.startsWith('/fs/')) p = path.resolve(u.slice(3));
  if (!p || !allowed.some((r) => p === r || p.startsWith(r + path.sep)) || !fs.existsSync(p) || fs.statSync(p).isDirectory()) {
    res2.writeHead(404); res2.end(); if (u !== '/favicon.ico') console.error('404', u); return;
  }
  res2.writeHead(200, { 'Content-Type': MIME[path.extname(p).toLowerCase()] || 'application/octet-stream' });
  fs.createReadStream(p).pipe(res2);
});
await new Promise((r) => server.listen(+(opt['--port'] ?? 0), '127.0.0.1', r));
const port = server.address().port;
let browser, contexts = [];
const shutdown = async (code) => {
  try { for (const c of contexts) await c.close(); } catch {}
  try { if (browser) await browser.close(); } catch {}
  server.close(); process.exit(code);
};
process.on('SIGINT', () => shutdown(130)); process.on('SIGTERM', () => shutdown(143));
try {
  const { chromium } = await import(process.env.PLAYWRIGHT_CORE || 'playwright-core');
  browser = opt['--cdp'] ? await chromium.connectOverCDP(opt['--cdp']) : await chromium.launch({ headless: true, executablePath: process.env.CHROME_PATH || undefined });
  const h = Math.round((res * 16) / 9), tabs = Math.max(1, +(opt['--tabs'] ?? 1));
  const cfg = {
    w: res, h, fps, isStory, scene: fsUrl(scene), words: wordsPath ? fsUrl(wordsPath) : null, font: fontPath ? fsUrl(fontPath) : null,
    extend: extendPath ? fsUrl(extendPath) : null,
    family: '"Montserrat Black", "Montserrat", "Arial Black", "Helvetica Neue", sans-serif', captions: !opt['--no-captions'],
    duration: opt['--duration'] != null ? +opt['--duration'] : null,
  };
  let pageError = null, info = null;
  const pages = [];
  for (let i = 0; i < tabs; i++) {
    const ctxB = await browser.newContext({ viewport: { width: res, height: h }, deviceScaleFactor: 1 }); contexts.push(ctxB);
    const page = await ctxB.newPage();
    page.on('console', (m) => { if (m.type() === 'error' || m.type() === 'warning') console.error('[page]', m.text()); });
    page.on('pageerror', (e) => { pageError = e; console.error('[pageerror]', e.message); });
    await page.goto(`http://127.0.0.1:${port}/`);
    await page.waitForFunction(() => window.KIT_READY === true, null, { timeout: 60000 });
    info = await page.evaluate((c) => window.KIT.load(c), cfg);
    pages.push(page);
  }
  console.log('loaded', JSON.stringify(info), `tabs ${tabs}${opt['--cdp'] ? ' over ' + opt['--cdp'] : ''}`);
  const every = Math.max(1, Math.round(fps / 2)), check = !!opt['--check'];
  const frames = [];
  const spec = opt['--frames'] ?? (check && !opt['--all'] ? null : `0-${info.frames - 1}`);
  if (spec == null) { for (let f = 0; f < info.frames; f += every) frames.push(f); }
  else for (const part of String(spec).split(',')) {
    const [a, b] = part.split('-').map(Number);
    for (let f = a; f <= (Number.isFinite(b) ? b : a); f++) if (f >= 0 && f < info.frames) frames.push(f);
  }
  const t0 = Date.now(), problems = []; let logged = 0;
  let done = 0, next = 0;
  await Promise.all(pages.map(async (page) => {
    while (next < frames.length) {
      const f = frames[next++];
      const log = check && f % every === 0;
      const r = await page.evaluate(([fr, lg]) => window.KIT.frame(fr, lg), [f, log]);
      if (pageError) throw pageError;
      fs.writeFileSync(path.join(outDir, `${prefix}${String(f).padStart(5, '0')}.png`), Buffer.from(r.url.split(',')[1], 'base64'));
      if (r.items) logged++;
      if (r.items) for (const msg of checkFrame(f / fps, r.items)) problems.push(`${(f / fps).toFixed(2)} s  ${msg}`);
      done++;
      if (done % 30 === 0 || done === frames.length) console.log(`  ${done}/${frames.length} frames  ${((Date.now() - t0) / done).toFixed(0)} ms/frame`);
    }
  }));
  console.log(`wrote ${frames.length} frames to ${outDir} (${res}x${h}, ${fps} fps)`);
  if (check) {
    problems.sort((a, b) => parseFloat(a) - parseFloat(b));
    console.log(problems.length ? problems.map((p) => 'DIFF  ' + p).join('\n') : `PASS  self-check: ${logged} sampled frames, no edge, overlap, empty-frame or caption bugs`);
    await shutdown(problems.length ? 1 : 0);
  }
  await shutdown(0);
} catch (e) { console.error(e); await shutdown(1); }
