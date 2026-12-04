// Render a bake.py JSON to PNG frames with three.js in headless Chromium (playwright-core). Never opens a visible window; always closes the browser.
// usage: node render.mjs bake.json out_dir [--res 720] [--samples 16] [--frames A-B|A,B,C] [--k name=value ...] [--prefix f_]
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright-core';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const argv = process.argv.slice(2);
const opt = (k, d) => (argv.includes(k) ? argv[argv.indexOf(k) + 1] : d);
const bake = path.resolve(argv[0]), outDir = path.resolve(argv[1]);
const data = JSON.parse(fs.readFileSync(bake, 'utf8'));
const K = { res: +opt('--res', 720), samples: +opt('--samples', 16) };
argv.forEach((a, i) => { if (a === '--k') { const [k, v] = argv[i + 1].split('='); K[k] = v.includes(',') ? v.split(',').map(Number) : Number(v); } });
let frames = [];
const fr = opt('--frames', `${data.F0}-${data.F1}`);
for (const part of fr.split(',')) { const [a, b] = part.split('-').map(Number); for (let f = a; f <= (b ?? a); f++) frames.push(f); }
const prefix = opt('--prefix', 'f_');
fs.mkdirSync(outDir, { recursive: true });

// files the page may read: the kit, three.js, the bake, and the asset / run folders the bake points at (read in place, never copied)
const roots = new Set([path.dirname(bake)]);
const scan = (s) => { const m = String(s).match(/^(\/.+?\/(run|assets))\//); if (m) roots.add(m[1]); };
JSON.stringify(data, (k, v) => { if (typeof v === 'string' && v.startsWith('/')) scan(v); return v; });
const MIME = { '.html': 'text/html', '.js': 'text/javascript', '.json': 'application/json', '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.gltf': 'model/gltf+json', '.bin': 'application/octet-stream' };
const server = http.createServer((req, res) => {
  const u = decodeURIComponent(new URL(req.url, 'http://x').pathname); let p = null;
  if (u.startsWith('/site/')) p = path.join(HERE, u);
  else if (u.startsWith('/nm/')) p = path.join(HERE, 'node_modules', u.slice(4));
  else if (u === '/') p = path.join(HERE, 'site/index.html');
  else if (u.startsWith('/fs/')) { const q = path.resolve(u.slice(3)); if ([...roots].some((r) => q.startsWith(r + '/')) || q === bake) p = q; }
  if (!p || !fs.existsSync(p) || fs.statSync(p).isDirectory()) { res.writeHead(404); res.end(); if (u !== '/favicon.ico') console.error('404', u); return; }
  res.writeHead(200, { 'Content-Type': MIME[path.extname(p).toLowerCase()] || 'application/octet-stream' }); fs.createReadStream(p).pipe(res);
});
await new Promise((r) => server.listen(0, '127.0.0.1', r));
const port = server.address().port;
let browser;
const shutdown = async (code) => { try { if (browser) await browser.close(); } catch {} server.close(); process.exit(code); };
process.on('SIGINT', () => shutdown(130)); process.on('SIGTERM', () => shutdown(143));
try {
  browser = await chromium.launch({ headless: true, args: [`--use-angle=${process.env.KIT_ANGLE || (process.platform === 'darwin' ? 'metal' : 'default')}`, '--enable-gpu', '--ignore-gpu-blocklist', '--enable-unsafe-webgpu'] });
  const page = await browser.newPage({ viewport: { width: K.res, height: Math.round(K.res * 16 / 9) } });
  page.on('console', (m) => { if (m.type() === 'error' || m.type() === 'warning') console.error('[page]', m.text()); });
  page.on('pageerror', (e) => console.error('[pageerror]', e.message));
  await page.goto(`http://127.0.0.1:${port}/`);
  await page.waitForFunction(() => window.KIT_READY === true, null, { timeout: 60000 });
  const t0 = Date.now();
  const info = await page.evaluate(([u, k]) => window.KIT.load(u, k), ['/fs' + bake, K]);
  console.log('loaded', JSON.stringify(info), `${Date.now() - t0} ms`);
  for (const f of frames) {
    const t = Date.now();
    const url = await page.evaluate((f) => window.KIT.frame(f), f);
    fs.writeFileSync(path.join(outDir, `${prefix}${String(f).padStart(5, '0')}.png`), Buffer.from(url.split(',')[1], 'base64'));
    console.log('frame', f, `${Date.now() - t} ms`);
  }
  await shutdown(0);
} catch (e) { console.error(e); await shutdown(1); }
