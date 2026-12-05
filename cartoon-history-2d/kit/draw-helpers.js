// draw-helpers.js: Canvas 2D primitives for the cartoon-history-2d house style (v2, "clean SVG" look).
// Design space is always 1080 x 1920. render.mjs scales the context for --res previews, so draw in 1080 units.
// Deterministic: nothing here reads Math.random or a clock. Random choices come from rng(seed) and motion
// comes from the time t you pass in, so any frame renders the same in any chunk or on any machine.
// Works in the browser (drawing) and in Node (parseWords, lint helpers): no DOM is touched at import time.
//
// The look, in one line: flat colour + ONE hard-edged shade crescent (cel), near-black 6 to 9 px outlines, white shine
// dots in every eye, props with gems / trim / pattern, and painted sets that are baked once with a slight blur so
// the crisp characters pop in front. No airbrush on characters or props.

export const SIZE = { w: 1080, h: 1920 };

// ---------- palette ----------
export const PAL = {
  line: '#2B1D22', lineDeep: '#1A1014', eye: '#2B1D22',
  skin: '#FBF8F5', skinShade: '#DAD3DC', skin2: '#F4F0F0', skinShadow: '#DAD3DC', skinPink: '#F29A9A', blush: '#F29A9A',
  mouth: '#5A1E26', tongue: '#E46A74',
  wall: '#7E2A30', wallDark: '#5A1C23',
  wood: '#8A5A36', woodDark: '#5A331F', woodLight: '#D7B46F',
  floor: '#7A4A2E', floorDark: '#5A331F',
  gold: '#F4C64A', goldDark: '#C48D2A', goldLight: '#FFE7A0',
  red: '#E0242A', ruby: '#D8232F', sapphire: '#2F7ED8', emerald: '#2FA35A', amethyst: '#9A5AC9',
  royal: '#3456B0', royalDark: '#22397C', crimson: '#A3243A', crimsonDark: '#701628',
  cream: '#F1E2BD', parchment: '#F1E2BD', navy: '#141A3A', purple: '#5A55A8', wash: '#7B5BB0', teal: '#3E8C93',
  black: '#0B0706', white: '#FFFFFF', ermine: '#FBF8F2', metal: '#C5CBD6', metalDark: '#8A91A0', stone: '#9A8A7A',
};
// one hue floods a whole character (or the frame) for death, poison and dread; outlines stay dark
export const FLOODS = { poison: '#A77BE0', dread: '#93A6C2', sick: '#A9CF74', fire: '#F08A5A', ice: '#8FC3F0' };
export const LINE = { out: 7, inner: 4.5 };
export const floodColor = (c) => FLOODS[c] || c;

// ---------- maths ----------
export const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
export const lerp = (a, b, k) => a + (b - a) * k;
export const seg = (t, a, b) => (b <= a ? (t >= b ? 1 : 0) : clamp((t - a) / (b - a)));
export const easeIn = (k) => k * k * k;
export const easeOut = (k) => 1 - Math.pow(1 - k, 3);
export const easeInOut = (k) => (k < 0.5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2);
export const easeBack = (k) => { const c1 = 1.9, c3 = c1 + 1; return 1 + c3 * Math.pow(k - 1, 3) + c1 * Math.pow(k - 1, 2); };
export function rng(seed = 1) {
  let a = (seed >>> 0) || 1;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
export function hashStr(s) { let h = 2166136261; for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); } return h >>> 0; }
// caption pop: appears at peak, dips to about 0.92, settles to 1 in dur seconds
export function popScale(dt, dur = 0.15, peak = 1.4) {
  if (dt < 0) return 0;
  if (dt >= dur) return 1;
  const k = dt / dur;
  return k < 0.6 ? lerp(peak, 0.92, easeOut(k / 0.6)) : lerp(0.92, 1, easeInOut((k - 0.6) / 0.4));
}
// prop / head pop-in: 0 -> overshoot -> 1
export function bounceIn(dt, dur = 0.22) {
  if (dt < 0) return 0;
  if (dt >= dur) return 1;
  return easeBack(dt / dur);
}
// camera hits: punch() is a zoom bump, shakeAt() a decaying jitter amplitude, at the listed times
export const punch = (t, hits = [], amt = 0.07, d = 0.3) => hits.reduce((a, h) => a + (t >= h && t < h + d ? amt * Math.sin(((t - h) / d) * Math.PI) : 0), 0);
export const shakeAt = (t, hits = [], amp = 22, d = 0.35) => hits.reduce((a, h) => a + (t >= h && t < h + d ? amp * (1 - (t - h) / d) : 0), 0);

// ---------- colour ----------
function hex2rgb(h) {
  let s = String(h).trim();
  if (s.startsWith('rgb')) return s.match(/[\d.]+/g).slice(0, 3).map(Number);
  s = s.replace('#', '');
  if (s.length === 3) s = s.split('').map((c) => c + c).join('');
  const n = parseInt(s.slice(0, 6), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}
export function mix(a, b, k) {
  const A = hex2rgb(a), B = hex2rgb(b);
  return '#' + A.map((v, i) => Math.round(lerp(v, B[i], k)).toString(16).padStart(2, '0')).join('');
}
export const darker = (c, k = 0.22) => mix(c, '#000000', k);
export const lighter = (c, k = 0.25) => mix(c, '#FFFFFF', k);
export function rgba(c, a) { const [r, g, b] = hex2rgb(c); return `rgba(${r},${g},${b},${a})`; }
export const lineFor = (r) => clamp(r * 0.05, 5, 9); // outline width for a shape of radius r (6 to 9 px on close-ups)

// ---------- frame log (for the self-check) ----------
// character(), prop() and drawCaptions() record screen boxes (1080 x 1920 units) here; render.mjs --check reads them.
export const LOG = { on: false, items: [] };
export function logReset(on = true) { LOG.on = on; LOG.items = []; }
function devScale(ctx) { return ctx.canvas.width / SIZE.w; }
// box = [x0, y0, x1, y1] in the current local space; the four corners go through the current transform
export function mark(ctx, kind, box, extra = {}) {
  if (!LOG.on) return;
  const m = ctx.getTransform(), k = devScale(ctx);
  const pts = [[box[0], box[1]], [box[2], box[1]], [box[0], box[3]], [box[2], box[3]]].map(([x, y]) => [(m.a * x + m.c * y + m.e) / k, (m.b * x + m.d * y + m.f) / k]);
  const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
  LOG.items.push({ kind, box: [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)], ...extra });
}

// ---------- canvas pools and caches ----------
const POOL = [];
function makeCanvas(w, h) {
  const cv = typeof OffscreenCanvas !== 'undefined' ? new OffscreenCanvas(w, h) : document.createElement('canvas');
  cv.width = w; cv.height = h; return cv;
}
function poolGet(w, h) { const cv = POOL.pop() || makeCanvas(w, h); cv.width = w; cv.height = h; return cv; }
function poolPut(cv) { if (POOL.length < 6) POOL.push(cv); }
export function renderLayer(ctx, drawFn) {
  const cv = poolGet(ctx.canvas.width, ctx.canvas.height);
  const l = cv.getContext('2d');
  l.setTransform(ctx.getTransform());
  drawFn(l);
  return cv;
}
export const releaseLayer = poolPut;
export function blit(ctx, cv) { ctx.save(); ctx.setTransform(1, 0, 0, 1, 0, 0); ctx.drawImage(cv, 0, 0); ctx.restore(); }
// multiply one hue into everything already drawn on a layer, keep its alpha, keep dark outlines dark
export function floodLayer(cv, color, amt = 1) {
  const l = cv.getContext('2d'), tmp = poolGet(cv.width, cv.height);
  tmp.getContext('2d').drawImage(cv, 0, 0);
  l.save(); l.setTransform(1, 0, 0, 1, 0, 0);
  l.globalCompositeOperation = 'multiply'; l.globalAlpha = amt; l.fillStyle = color; l.fillRect(0, 0, cv.width, cv.height);
  l.globalAlpha = 1; l.globalCompositeOperation = 'destination-in'; l.drawImage(tmp, 0, 0);
  l.restore(); poolPut(tmp);
}
export function floodScreen(ctx, color, amt = 0.6) {
  ctx.save(); ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.globalCompositeOperation = 'multiply'; ctx.globalAlpha = amt; ctx.fillStyle = floodColor(color);
  ctx.fillRect(0, 0, ctx.canvas.width, ctx.canvas.height); ctx.restore();
}
// static layers (sets, washes) are painted once per size and reused; blur (px at 1080) softens a set behind the crisp cast
const CACHE = new Map();
export function cached(ctx, key, x, y, w, h, drawFn, blur = 0) {
  const dev = devScale(ctx), full = key + '@' + dev.toFixed(3) + '/' + blur;
  let cv = CACHE.get(full);
  if (!cv) {
    const over = 1.12; // headroom for camera pushes
    const a = makeCanvas(Math.ceil(w * dev * over), Math.ceil(h * dev * over));
    const c = a.getContext('2d');
    c.scale(a.width / w, a.height / h); c.translate(-x, -y); drawFn(c);
    if (blur > 0) {
      cv = makeCanvas(a.width, a.height);
      const b = cv.getContext('2d'); b.filter = `blur(${(blur * a.width / w).toFixed(2)}px)`; b.drawImage(a, 0, 0); b.filter = 'none';
    } else cv = a;
    CACHE.set(full, cv);
    if (CACHE.size > 24) CACHE.delete(CACHE.keys().next().value);
  }
  ctx.drawImage(cv, x, y, w, h);
}

// ---------- path + ink primitives ----------
export function oval(c, x, y, rx, ry, rot = 0) { rx = Math.abs(rx); ry = Math.abs(ry); c.moveTo(x + rx * Math.cos(rot), y + rx * Math.sin(rot)); c.ellipse(x, y, rx, ry, rot, 0, Math.PI * 2); }
export function circ(c, x, y, r) { c.moveTo(x + r, y); c.arc(x, y, r, 0, Math.PI * 2); }
export function rrect(c, x, y, w, h, r) { c.roundRect(x, y, w, h, r); }
export function stroke(ctx, lw = LINE.out, color = PAL.line) { ctx.lineWidth = lw; ctx.strokeStyle = color; ctx.lineJoin = 'round'; ctx.lineCap = 'round'; ctx.stroke(); }
export function fillLine(ctx, fill, lw = LINE.out) { ctx.fillStyle = fill; ctx.fill(); if (lw > 0) stroke(ctx, lw); }
// flat fill, optional painting inside (clipped), then the near-black outline on top
export function ink(ctx, pathFn, fill, { lw = LINE.out, line = PAL.line, inside = null } = {}) {
  ctx.save();
  ctx.beginPath(); pathFn(ctx);
  if (fill) { ctx.fillStyle = fill; ctx.fill(); }
  if (inside) { ctx.save(); ctx.clip(); inside(ctx); ctx.restore(); }
  if (lw > 0) { ctx.beginPath(); pathFn(ctx); stroke(ctx, lw, line); }
  ctx.restore();
}
// THE house shading: the whole shape in the shade colour, then the base colour shifted up-left inside it, so a crisp
// shade crescent stays on the lower-right rim. off = [x, y] crescent width. hi = optional pale wash on the lit side.
export function cel(ctx, pathFn, base, { shade = null, off = [14, 8], hi = null, lw = LINE.out, line = PAL.line, inside = null } = {}) {
  shade ??= darker(base, 0.28);
  ctx.save();
  ctx.beginPath(); pathFn(ctx); ctx.fillStyle = shade; ctx.fill(); ctx.clip();
  ctx.save(); ctx.translate(-off[0], -off[1]); ctx.beginPath(); pathFn(ctx); ctx.fillStyle = base; ctx.fill(); ctx.restore();
  if (hi) { ctx.save(); ctx.translate(-off[0] * 1.9, -off[1] * 1.9); ctx.beginPath(); pathFn(ctx); ctx.globalAlpha = 0.35; ctx.fillStyle = hi; ctx.fill(); ctx.restore(); }
  if (inside) inside(ctx);
  ctx.restore();
  if (lw > 0) { ctx.save(); ctx.beginPath(); pathFn(ctx); stroke(ctx, lw, line); ctx.restore(); }
}
export const inkCel = cel;
// several overlapping shapes read as one outlined silhouette (puffy hats, clouds, curls)
export function inkUnion(ctx, pathFns, fill, { lw = LINE.out, line = PAL.line, inside = null, shade = null, off = [10, 6] } = {}) {
  const all = (c) => { c.beginPath(); for (const p of pathFns) p(c); };
  ctx.save(); ctx.lineJoin = 'round'; ctx.lineCap = 'round';
  all(ctx); ctx.lineWidth = lw * 2; ctx.strokeStyle = line; ctx.stroke();
  all(ctx); ctx.fillStyle = shade || fill; ctx.fill('nonzero');
  ctx.save(); ctx.clip('nonzero');
  if (shade) { ctx.save(); ctx.translate(-off[0], -off[1]); all(ctx); ctx.fillStyle = fill; ctx.fill('nonzero'); ctx.restore(); }
  if (inside) inside(ctx);
  ctx.restore(); ctx.restore();
}
// soft radial light: only for glows (candles, fire, magic) and set lighting, never to shade a character
export function glow(ctx, x, y, r, color, a = 0.5) {
  const g = ctx.createRadialGradient(x, y, 0, x, y, r);
  g.addColorStop(0, rgba(color, a)); g.addColorStop(1, rgba(color, 0));
  ctx.fillStyle = g; ctx.fillRect(x - r, y - r, 2 * r, 2 * r);
}
export const airbrush = glow; // v1 name, kept for old scenes
// hard shade band on the lower-right of a box (v1 API; v2 keeps it crisp, no airbrush)
export function celBand(ctx, box, color, side = 1) {
  ctx.fillStyle = color; ctx.beginPath();
  oval(ctx, box.x + box.w / 2 + side * box.w * 0.62, box.y + box.h * 0.55, box.w * 0.5, box.h * 0.85);
  ctx.fill();
}
export function painted(ctx, box, base, side = 1) { celBand(ctx, box, darker(base, 0.22), side); }
// white shine streak on hard props (metal, glass, gems)
export function specular(ctx, x, y, len, ang = -1.15, w = 8) {
  ctx.save(); ctx.lineCap = 'round'; ctx.strokeStyle = 'rgba(255,255,255,0.85)'; ctx.lineWidth = w;
  ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x + Math.cos(ang) * len, y + Math.sin(ang) * len); ctx.stroke();
  ctx.restore();
}
// a faceted gem with a white highlight (crowns, goblets, rings, chests)
export function gem(ctx, x, y, r, color = PAL.ruby, lw = LINE.out * 0.7) {
  ctx.save();
  ctx.beginPath(); oval(ctx, x, y, r, r * 0.88); fillLine(ctx, color, lw);
  ctx.beginPath(); oval(ctx, x + r * 0.15, y + r * 0.15, r * 0.55, r * 0.45); ctx.fillStyle = darker(color, 0.25); ctx.fill();
  ctx.beginPath(); circ(ctx, x - r * 0.32, y - r * 0.32, Math.max(2, r * 0.28)); ctx.fillStyle = 'rgba(255,255,255,0.9)'; ctx.fill();
  ctx.restore();
}
// 8-point sparkle star with outline
export function sparkle(ctx, x, y, r, t = 0, col = '#FFF7C2') {
  ctx.save(); ctx.translate(x, y); ctx.rotate(t * 0.5);
  ctx.beginPath(); for (let k = 0; k < 8; k++) { const a = (k * Math.PI) / 4, rr = k % 2 ? r * 0.28 : r; ctx.lineTo(Math.cos(a) * rr, Math.sin(a) * rr); } ctx.closePath();
  ctx.fillStyle = col; ctx.fill(); ctx.lineWidth = Math.max(2, r * 0.12); ctx.strokeStyle = PAL.line; ctx.lineJoin = 'round'; ctx.stroke(); ctx.restore();
}
export function fleur(ctx, x, y, s, color = PAL.gold, lw = 0) {
  ctx.save(); ctx.translate(x, y); ctx.scale(s / 10, s / 10);
  ctx.beginPath(); oval(ctx, 0, -6, 4, 9); oval(ctx, -7, 0, 6, 3.5, 0.6); oval(ctx, 7, 0, 6, 3.5, -0.6); ctx.rect(-6, 3, 12, 3);
  ctx.fillStyle = color; ctx.fill(); if (lw) stroke(ctx, (lw * 10) / s);
  ctx.restore();
}
// fill a clipped region with a repeating motif: fleur dots stripes diamond check stars
export function pattern(ctx, kind, x, y, w, h, color = PAL.gold, step = 70) {
  ctx.save(); ctx.fillStyle = color; ctx.strokeStyle = color;
  if (kind === 'fleur') { for (let r = 0, yy = y; yy < y + h + step; yy += step, r++) for (let xx = x + (r % 2) * step / 2; xx < x + w + step; xx += step) fleur(ctx, xx, yy, step * 0.13, color); }
  else if (kind === 'dots') { for (let r = 0, yy = y; yy < y + h + step; yy += step / 2, r++) for (let xx = x + (r % 2) * step / 2; xx < x + w + step; xx += step) { ctx.beginPath(); circ(ctx, xx, yy, step * 0.09); ctx.fill(); } }
  else if (kind === 'stripes') { for (let xx = x; xx < x + w; xx += step) ctx.fillRect(xx, y, step * 0.38, h); }
  else if (kind === 'diamond') { ctx.lineWidth = step * 0.08; ctx.beginPath(); for (let k = -h; k < w + h; k += step) { ctx.moveTo(x + k, y); ctx.lineTo(x + k + h, y + h); ctx.moveTo(x + k, y + h); ctx.lineTo(x + k + h, y); } ctx.stroke(); }
  else if (kind === 'check') { for (let r = 0, yy = y; yy < y + h; yy += step / 2, r++) for (let xx = x + (r % 2) * step / 2; xx < x + w; xx += step) ctx.fillRect(xx, yy, step / 2, step / 2); }
  else if (kind === 'stars') { for (let r = 0, yy = y; yy < y + h + step; yy += step, r++) for (let xx = x + (r % 2) * step / 2; xx < x + w + step; xx += step) { ctx.beginPath(); for (let i = 0; i < 10; i++) { const a = -Math.PI / 2 + (i * Math.PI) / 5, rr = i % 2 ? step * 0.06 : step * 0.15; ctx.lineTo(xx + Math.cos(a) * rr, yy + Math.sin(a) * rr); } ctx.closePath(); ctx.fill(); } }
  ctx.restore();
}

// ======================================================================================================
// ---------- characters ----------
// Local rig units: head centre at (0, 0), head about 300 wide, robe from y 96 down to the hem, feet at about y 395.
// character() scales by s (1 = about 535 px tall), flips with flip, and puts the feet on (x, y).
// ======================================================================================================
function headPath(c) {
  c.moveTo(0, -140); c.bezierCurveTo(88, -140, 150, -85, 150, -5); c.bezierCurveTo(150, 72, 96, 130, 0, 134);
  c.bezierCurveTo(-96, 130, -150, 72, -150, -5); c.bezierCurveTo(-150, -85, -88, -140, 0, -140); c.closePath();
}
export function sweat(ctx, x, y, s = 1, lw = LINE.out) {
  ctx.save(); ctx.translate(x, y); ctx.scale(s, s);
  ctx.beginPath(); ctx.moveTo(0, -26); ctx.quadraticCurveTo(18, 0, 14, 12); ctx.arc(0, 12, 14, 0, Math.PI); ctx.quadraticCurveTo(-18, 0, 0, -26); ctx.closePath();
  fillLine(ctx, '#9FD6FF', (lw * 0.8) / s); ctx.fillStyle = '#fff'; ctx.beginPath(); oval(ctx, -4, 8, 4, 6); ctx.fill(); ctx.restore();
}
// eyes: every open eye is a black oval WITH a white shine dot (upper-left). kinds:
// oval (default) dot (small, scared) wide (white eye + pupil + shine) side up closed/happy (arc) shut (line) x spiral
// star coin tears. lids {amt 0..1, tilt + angry / - sad} or [left, right]. look [x, y] in -1..1.
const BLINKABLE = new Set(['oval', 'side', 'up', 'dot']);
export function eyes(ctx, { kind = 'oval', lids = null, look = [0, 0], t = 0, gap = 1, lw = LINE.out, skin = PAL.skin, blink = true, ph = 0 } = {}) {
  const ex = 50 * gap, ey = 8, lx = (look[0] || 0) * 9, ly = (look[1] || 0) * 8;
  for (const [i, sx] of [[0, -1], [1, 1]]) {
    let k = Array.isArray(kind) ? kind[i] : kind;
    if (k === 'normal') k = 'oval';
    if (blink && BLINKABLE.has(k) && ((t + ph * 1.7) % 3.3) < 0.1) k = 'shut';
    const L = Array.isArray(lids) ? lids[i] : lids;
    const x = sx * ex, y = ey;
    ctx.save(); ctx.fillStyle = PAL.eye; ctx.strokeStyle = PAL.eye;
    if (k === 'oval' || k === 'side' || k === 'up' || k === 'dot') {
      const dx = k === 'side' ? 9 : lx, dy = k === 'up' ? -10 : ly, sc = k === 'dot' ? 0.62 : 1;
      const rx = 14 * sc, ry = 22 * sc, cx = x + dx, cy = y + dy;
      ctx.beginPath(); oval(ctx, cx, cy, rx, ry); ctx.fill();
      ctx.fillStyle = '#fff'; ctx.beginPath(); circ(ctx, cx - 4 * sc, cy - 9 * sc, 5 * sc); ctx.fill();
      if (L && L.amt > 0) {
        const cut = cy - ry + 2 * ry * L.amt, tl = (L.tilt || 0) * ry;
        const inX = cx - sx * rx * 1.9, outX = cx + sx * rx * 1.9, inY = cut + tl, outY = cut - tl;
        ctx.save(); ctx.beginPath(); oval(ctx, cx, cy, rx + 2, ry + 2); ctx.clip();
        ctx.fillStyle = skin; ctx.beginPath(); ctx.moveTo(inX, cy - ry * 3); ctx.lineTo(outX, cy - ry * 3); ctx.lineTo(outX, outY); ctx.lineTo(inX, inY); ctx.closePath(); ctx.fill();
        ctx.restore();
        ctx.beginPath(); ctx.moveTo(lerp(cx, inX, 0.8), lerp(cut, inY, 0.8)); ctx.lineTo(lerp(cx, outX, 0.85), lerp(cut, outY, 0.85)); stroke(ctx, lw * 0.9);
      }
    } else if (k === 'wide') {
      ctx.beginPath(); oval(ctx, x, y - 2, 30, 34); fillLine(ctx, '#fff', lw * 0.9);
      ctx.fillStyle = PAL.eye; ctx.beginPath(); circ(ctx, x + lx * 0.8, y + ly * 0.8, 13); ctx.fill();
      ctx.fillStyle = '#fff'; ctx.beginPath(); circ(ctx, x + lx * 0.8 - 4.5, y + ly * 0.8 - 5.5, 5); ctx.fill(); // shine dot must read at phone size
    } else if (k === 'shut' || k === 'line') { ctx.beginPath(); ctx.moveTo(x - 16, y + 2); ctx.lineTo(x + 16, y + 2); stroke(ctx, lw); }
    else if (k === 'closed' || k === 'happy') { ctx.beginPath(); ctx.arc(x, y + 10, 18, Math.PI * 1.1, Math.PI * 1.9); stroke(ctx, lw * 1.1); }
    else if (k === 'sleep') { ctx.beginPath(); ctx.arc(x, y - 6, 18, Math.PI * 0.1, Math.PI * 0.9); stroke(ctx, lw * 1.1); }
    else if (k === 'x') { ctx.beginPath(); ctx.moveTo(x - 15, y - 15); ctx.lineTo(x + 15, y + 15); ctx.moveTo(x + 15, y - 15); ctx.lineTo(x - 15, y + 15); stroke(ctx, lw * 1.1); }
    else if (k === 'spiral') { ctx.beginPath(); for (let a = 0; a < 14; a += 0.25) { const r = a * 1.8, px = x + Math.cos(a * sx + t * 8) * r, py = y + Math.sin(a * sx + t * 8) * r; if (a) ctx.lineTo(px, py); else ctx.moveTo(px, py); } stroke(ctx, lw * 0.7); }
    else if (k === 'star') sparkle(ctx, x, y, 30, 0, '#FFE066');
    else if (k === 'coin') { ctx.beginPath(); circ(ctx, x, y, 22); fillLine(ctx, PAL.gold, lw * 0.8); ctx.beginPath(); circ(ctx, x, y, 13); stroke(ctx, lw * 0.5, PAL.goldDark); }
    else if (k === 'tears') {
      ctx.beginPath(); ctx.arc(x, y + 6, 17, Math.PI * 1.1, Math.PI * 1.9); stroke(ctx, lw * 1.1);
      ctx.globalAlpha = 0.9; ctx.fillStyle = '#7FC4FF'; ctx.beginPath(); ctx.roundRect(x - 8, y + 12, 16, 70 + 12 * Math.sin(t * 9 + sx), 8); ctx.fill();
    }
    ctx.restore();
  }
}
// brows: ang + lowers the inner end (angry), - raises it (sad); lift raises both; bushy = thick hair-coloured
export function brows(ctx, { ang = 0, lift = 0, which = 'both', gap = 1, lw = LINE.out, bushy = null } = {}) {
  for (const sx of [-1, 1]) {
    if ((which === 'left' && sx > 0) || (which === 'right' && sx < 0)) continue;
    const cx = sx * 52 * gap, cy = -36 - lift * 14, len = 46, dy = Math.sin(ang) * len * 0.45;
    ctx.save(); ctx.beginPath();
    if (bushy) { oval(ctx, cx, cy + dy * 0.2, 32, 11, sx * (ang > 0 ? 0.35 : ang < 0 ? -0.35 : -0.1)); fillLine(ctx, bushy, lw * 0.7); }
    else { ctx.moveTo(cx - (sx * len) / 2, cy + dy); ctx.lineTo(cx + (sx * len) / 2, cy - dy); stroke(ctx, lw * 1.15); }
    ctx.restore();
  }
}
// mouths: smile flat(line) smirk frown o grin open scream grit(teeth) wavy(wobble) chomp tongue puff talk
export function mouth(ctx, { kind = 'smile', t = 0, lw = LINE.out, side = 1, open = 1 } = {}) {
  const y = 80;
  if (kind === 'talk') kind = Math.sin(t * 22) > 0 ? 'open' : 'smile';
  if (kind === 'line') kind = 'flat'; if (kind === 'teeth') kind = 'grit'; if (kind === 'wobble') kind = 'wavy'; if (kind === 'shout') kind = 'scream';
  ctx.save(); ctx.beginPath();
  const cavity = (pathFn, tongueY, tongueR) => {
    ctx.beginPath(); pathFn(); ctx.fillStyle = PAL.mouth; ctx.fill();
    ctx.save(); ctx.clip(); ctx.fillStyle = PAL.tongue; ctx.beginPath(); oval(ctx, 0, tongueY, tongueR, tongueR * 0.62); ctx.fill(); ctx.restore();
    ctx.beginPath(); pathFn(); stroke(ctx, lw);
  };
  if (kind === 'smile') { ctx.arc(0, y - 20, 26, Math.PI * 0.2, Math.PI * 0.8); stroke(ctx, lw); }
  else if (kind === 'smirk') { ctx.moveTo(-26 * side, y); ctx.quadraticCurveTo(6 * side, y + 10, 30 * side, y - 12); stroke(ctx, lw); }
  else if (kind === 'flat') { ctx.moveTo(-20, y); ctx.lineTo(20, y); stroke(ctx, lw); }
  else if (kind === 'frown') { ctx.arc(0, y + 22, 24, Math.PI * 1.2, Math.PI * 1.8); stroke(ctx, lw); }
  else if (kind === 'o') { oval(ctx, 0, y, 12, 15); fillLine(ctx, PAL.mouth, lw * 0.8); }
  else if (kind === 'wavy') { ctx.moveTo(-34, y); for (let k = 0; k <= 8; k++) ctx.lineTo(-34 + k * 8.5, y + (k % 2 ? -7 : 7)); stroke(ctx, lw * 0.9); }
  else if (kind === 'grin') {
    const p = () => { ctx.moveTo(-44, y - 12); ctx.quadraticCurveTo(0, y - 4, 44, y - 12); ctx.quadraticCurveTo(30, y + 40, 0, y + 40); ctx.quadraticCurveTo(-30, y + 40, -44, y - 12); ctx.closePath(); };
    ctx.beginPath(); p(); ctx.fillStyle = PAL.mouth; ctx.fill();
    ctx.save(); ctx.clip(); ctx.fillStyle = '#fff'; ctx.fillRect(-50, y - 20, 100, 16); ctx.fillStyle = PAL.tongue; ctx.beginPath(); oval(ctx, 0, y + 40, 22, 14); ctx.fill(); ctx.restore();
    ctx.beginPath(); p(); stroke(ctx, lw);
  } else if (kind === 'open' || kind === 'chomp') {
    const r = 30 * (0.5 + 0.5 * open);
    cavity(() => oval(ctx, 0, y + 6, 30, r), y + 6 + r * 0.9, 22);
    if (kind === 'chomp') { ctx.fillStyle = '#fff'; ctx.beginPath(); ctx.rect(-18, y + 6 - r + 2, 36, 10); ctx.fill(); }
  } else if (kind === 'scream') cavity(() => oval(ctx, 0, y + 14, 34, 44), y + 50, 24);
  else if (kind === 'grit') {
    ctx.roundRect(-42, y - 16, 84, 34, 12); fillLine(ctx, '#fff', lw);
    ctx.beginPath(); ctx.moveTo(-42, y + 1); ctx.lineTo(42, y + 1); for (const xx of [-20, 0, 20]) { ctx.moveTo(xx, y - 16); ctx.lineTo(xx, y + 18); } stroke(ctx, lw * 0.6);
  } else if (kind === 'tongue') { oval(ctx, 0, y + 4, 28, 22); fillLine(ctx, PAL.mouth, lw); ctx.beginPath(); ctx.roundRect(-14, y + 4, 28, 48, 14); fillLine(ctx, PAL.tongue, lw * 0.8); }
  else if (kind === 'puff') { oval(ctx, 0, y, 20, 14); fillLine(ctx, PAL.mouth, lw * 0.8); ctx.globalAlpha = 0.5; ctx.fillStyle = PAL.blush; ctx.beginPath(); circ(ctx, -92, 50, 30); circ(ctx, 92, 50, 30); ctx.fill(); }
  ctx.restore();
}
// beards and moustaches: thin stache full goatee
export function beard(ctx, kind, color, shade, lw = LINE.out, part = 'under') {
  if (!kind || kind === 'none') return;
  if (part === 'under') {
    if (kind === 'full') {
      const p = (c) => { c.moveTo(-140, 24); c.quadraticCurveTo(-132, 130, -60, 182); c.quadraticCurveTo(0, 224, 60, 182); c.quadraticCurveTo(132, 130, 140, 24); c.quadraticCurveTo(116, 66, 70, 58); c.quadraticCurveTo(0, 106, -70, 58); c.quadraticCurveTo(-116, 66, -140, 24); c.closePath(); };
      cel(ctx, p, color, { shade, off: [10, 8], lw });
    } else if (kind === 'goatee') { ctx.beginPath(); ctx.moveTo(-26, 104); ctx.quadraticCurveTo(0, 170, 26, 104); ctx.closePath(); fillLine(ctx, color, lw * 0.8); }
    return;
  }
  if (kind === 'thin') { ctx.beginPath(); ctx.moveTo(-4, 54); ctx.quadraticCurveTo(-26, 46, -44, 60); ctx.moveTo(4, 54); ctx.quadraticCurveTo(26, 46, 44, 60); stroke(ctx, lw * 0.8); }
  if (kind === 'stache' || kind === 'full') {
    for (const sx of [-1, 1]) { ctx.beginPath(); ctx.moveTo(0, 48); ctx.bezierCurveTo(sx * 30, 30, sx * 70, 40, sx * 92, 62); ctx.bezierCurveTo(sx * 110, 70, sx * 116, 46, sx * 104, 40); ctx.bezierCurveTo(sx * 112, 78, sx * 60, 82, 0, 64); ctx.closePath(); fillLine(ctx, color, lw * 0.8); }
  }
}
// expression presets; any explicit field on the character overrides them
export const FACES = {
  neutral: { eyes: 'oval', mouth: 'smile' },
  calm: { eyes: 'oval', mouth: 'flat' },
  smug: { eyes: 'oval', lids: [{ amt: 0.5, tilt: -0.15 }, { amt: 0.42, tilt: -0.1 }], mouth: 'smirk', brow: { which: 'right', lift: 0.6 } },
  wink: { eyes: ['oval', 'closed'], mouth: 'smirk' },
  happy: { eyes: 'closed', mouth: 'grin', blush: true },
  proud: { eyes: 'closed', mouth: 'smirk', blush: true },
  angry: { eyes: 'oval', lids: { amt: 0.35, tilt: 0.45 }, brow: { ang: 0.6 }, mouth: 'grit' },
  furious: { eyes: 'oval', lids: { amt: 0.4, tilt: 0.5 }, brow: { ang: 0.7 }, mouth: 'scream' },
  worried: { eyes: 'oval', brow: { ang: -0.5, lift: 0.4 }, mouth: 'wavy', sweat: true },
  shock: { eyes: 'wide', mouth: 'o', brow: { lift: 1.2 } },
  wow: { eyes: 'wide', mouth: 'open', brow: { lift: 1.2 } },
  scared: { eyes: 'dot', mouth: 'grit', brow: { ang: -0.4, lift: 1 }, sweat: true },
  shout: { eyes: 'oval', brow: { ang: 0.5 }, mouth: 'scream' },
  chomp: { eyes: 'closed', mouth: 'chomp' },
  dizzy: { eyes: 'spiral', mouth: 'wavy' },
  dead: { eyes: 'x', mouth: 'wavy' },
  deadpan: { eyes: 'oval', lids: { amt: 0.45, tilt: 0 }, mouth: 'flat' },
  greedy: { eyes: 'coin', mouth: 'grin' },
  starry: { eyes: 'star', mouth: 'grin' },
  cry: { eyes: 'tears', mouth: 'frown' },
  sick: { eyes: 'oval', lids: { amt: 0.4, tilt: -0.2 }, mouth: 'wavy', tint: '#A9CF74', tintAmt: 0.55 },
  talk: { eyes: 'oval', mouth: 'talk' },
};
export function face(ctx, o = {}) {
  const lw = o.lw ?? LINE.out;
  eyes(ctx, { kind: o.eyes ?? 'oval', lids: o.lids, look: o.look || [0, 0], t: o.t || 0, gap: o.eyeGap ?? 1, lw, skin: o.skin || PAL.skin, blink: o.blink !== false, ph: o.seed ?? 0 });
  if (o.brow || o.bushy) brows(ctx, { gap: o.eyeGap ?? 1, lw, bushy: o.bushy, ...(o.brow || {}) });
  beard(ctx, o.beard, o.beardColor, o.beardShade, lw, 'under');
  mouth(ctx, { kind: o.mouth ?? 'smile', t: o.t || 0, lw, side: o.side ?? 1, open: o.open ?? 1 });
  beard(ctx, o.beard, o.beardColor, o.beardShade, lw, 'over');
}

// ---------- hair (back layer + front layer) ----------
// styles: bob (helmet cut with a fringe) tufts (side tufts, bald top) messy curls long bun bald; old v1 names map:
// clumps -> bob, tuft -> tufts
export function hairBack(ctx, style, color, shade, lw) {
  if (style === 'bob' || style === 'long' || style === 'bun') {
    const low = style === 'long' ? 210 : 86;
    const p = (c) => { c.moveTo(-158, 60); c.bezierCurveTo(-190, -60, -120, -175, 0, -175); c.bezierCurveTo(120, -175, 190, -60, 158, 60); c.quadraticCurveTo(170, low, 130, low + 6); c.lineTo(-130, low + 6); c.quadraticCurveTo(-170, low, -158, 60); c.closePath(); };
    cel(ctx, p, color, { shade, off: [14, 8], lw });
  }
  if (style === 'bun') { ctx.beginPath(); circ(ctx, 0, -190, 56); cel(ctx, (c) => circ(c, 0, -190, 56), color, { shade, off: [10, 6], lw }); }
}
export function hairFront(ctx, style, color, shade, lw) {
  if (style === 'bob' || style === 'long' || style === 'bun') {
    const p = (c) => { c.moveTo(-155, 20); c.bezierCurveTo(-166, -118, -86, -172, 0, -172); c.bezierCurveTo(86, -172, 166, -118, 155, 20); const pts = [[132, -24], [112, -64], [80, -36], [50, -74], [16, -44], [-20, -76], [-52, -42], [-86, -70], [-114, -30], [-136, -48], [-155, 20]]; for (const [x, y] of pts) c.lineTo(x, y); c.closePath(); };
    cel(ctx, p, color, { shade, off: [12, 8], lw });
    ctx.save(); ctx.globalAlpha = 0.35; ctx.beginPath(); ctx.arc(-30, -60, 90, -2.6, -1.9); ctx.strokeStyle = '#fff'; ctx.lineWidth = 10; ctx.lineCap = 'round'; ctx.stroke(); ctx.restore();
  } else if (style === 'messy') {
    for (const sx of [-1, 1]) { ctx.beginPath(); ctx.moveTo(sx * 140, -70); ctx.lineTo(sx * 182, -50); ctx.lineTo(sx * 150, -30); ctx.lineTo(sx * 176, 0); ctx.lineTo(sx * 146, 8); ctx.closePath(); fillLine(ctx, color, lw); }
    ctx.beginPath(); ctx.moveTo(-120, -92); ctx.lineTo(-90, -40); ctx.lineTo(-62, -84); ctx.lineTo(-30, -36); ctx.lineTo(0, -86); ctx.lineTo(34, -40); ctx.lineTo(64, -88); ctx.lineTo(96, -44); ctx.lineTo(122, -92); ctx.lineTo(60, -150); ctx.lineTo(-60, -150); ctx.closePath(); fillLine(ctx, color, lw);
  } else if (style === 'tufts') {
    for (const sx of [-1, 1]) { ctx.beginPath(); ctx.moveTo(sx * 146, -70); ctx.quadraticCurveTo(sx * 176, -30, sx * 150, 30); ctx.quadraticCurveTo(sx * 136, -10, sx * 132, -60); ctx.closePath(); fillLine(ctx, color, lw); }
  } else if (style === 'curls') {
    const lobes = []; for (let i = 0; i < 9; i++) { const a = Math.PI * (0.95 + (1.1 * i) / 8); lobes.push((c) => circ(c, Math.cos(a) * 140, Math.sin(a) * 140 - 10, 42)); }
    lobes.push((c) => oval(c, 0, -120, 110, 50));
    inkUnion(ctx, lobes, color, { lw, shade, off: [8, 6] });
  }
}

// ---------- hats ----------
// kinds: crown (jewelled, ball tips, band, gems) crown2 (tall) crown3 (3 points) toque (cook) cap (soft beret) bonnet
// tall (doctor / scholar) turban helmet (morion) wreath (laurel). o: color shade jewel tilt shine
export function hat(ctx, o = {}, t = 0) {
  const kind = o.kind, lw = o.lw ?? LINE.out;
  if (kind === 'crown' || kind === 'crown2' || kind === 'crown3') {
    ctx.save(); ctx.translate(0, -150); ctx.rotate(o.tilt ?? -0.06);
    const n = kind === 'crown3' ? 3 : 5, top = kind === 'crown2' ? -112 : -96, col = o.color || PAL.gold, sh = o.shade || PAL.goldDark;
    const p = (c) => { c.moveTo(-112, 22); for (let k = 0; k <= n * 2; k++) { const x = -112 + (k * 224) / (n * 2); c.lineTo(x, k % 2 ? -18 : top + (k === n ? -14 : 0)); } c.lineTo(112, 22); c.quadraticCurveTo(0, 40, -112, 22); c.closePath(); };
    cel(ctx, p, col, { shade: sh, off: [12, 6], lw });
    ctx.beginPath(); ctx.moveTo(-112, 0); ctx.quadraticCurveTo(0, 18, 112, 0); stroke(ctx, lw * 0.8);
    for (let k = 0; k <= n; k++) { const x = -112 + (k * 224) / n; ctx.beginPath(); circ(ctx, x, top - 2 + (k * 2 === n ? -14 : 0), 9); fillLine(ctx, col, lw * 0.7); }
    gem(ctx, 0, 12, 13, o.jewel || PAL.ruby, lw * 0.7);
    gem(ctx, -62, 12, 8, o.jewel2 || PAL.sapphire, lw * 0.6); gem(ctx, 62, 12, 8, o.jewel2 || PAL.sapphire, lw * 0.6);
    ctx.fillStyle = 'rgba(255,255,255,0.75)'; ctx.beginPath(); ctx.roundRect(-92, -6, 30, 7, 3); ctx.fill();
    if (o.shine) sparkle(ctx, 70, -60, 22 + 6 * Math.sin(t * 9), t);
    ctx.restore();
  } else if (kind === 'toque') {
    const shapes = (c) => { circ(c, -78, -150, 64); circ(c, 0, -178, 76); circ(c, 80, -150, 64); };
    ctx.save(); ctx.lineJoin = 'round';
    ctx.beginPath(); shapes(ctx); ctx.lineWidth = lw * 2; ctx.strokeStyle = PAL.line; ctx.stroke();
    ctx.beginPath(); ctx.roundRect(-146, -136, 292, 52, 22); ctx.stroke();
    ctx.fillStyle = o.color || '#F4F1EA'; ctx.beginPath(); shapes(ctx); ctx.fill(); ctx.beginPath(); ctx.roundRect(-146, -136, 292, 52, 22); ctx.fill();
    ctx.fillStyle = o.shade || '#D6D0C4'; ctx.beginPath(); ctx.roundRect(-146, -104, 292, 20, 10); ctx.fill();
    ctx.beginPath(); ctx.moveTo(-40, -150); ctx.quadraticCurveTo(-30, -190, -10, -205); ctx.moveTo(40, -150); ctx.quadraticCurveTo(50, -180, 70, -190); stroke(ctx, lw * 0.6);
    ctx.restore();
  } else if (kind === 'cap') {
    const col = o.color || '#6B4A33';
    cel(ctx, (c) => { c.moveTo(-160, -96); c.bezierCurveTo(-170, -200, 150, -230, 176, -120); c.quadraticCurveTo(10, -80, -160, -96); c.closePath(); }, col, { shade: o.shade, off: [12, 8], lw });
    ctx.beginPath(); circ(ctx, 10, -196, 14); fillLine(ctx, darker(col, 0.25), lw * 0.7);
    if (o.feather) { cel(ctx, (c) => { c.moveTo(110, -150); c.quadraticCurveTo(220, -260, 170, -330); c.quadraticCurveTo(150, -230, 96, -160); c.closePath(); }, o.feather, { off: [6, 4], lw: lw * 0.8 }); }
  } else if (kind === 'bonnet') {
    cel(ctx, (c) => { c.moveTo(-170, -120); c.bezierCurveTo(-180, -200, -60, -232, 20, -226); c.bezierCurveTo(130, -222, 196, -178, 168, -118); c.quadraticCurveTo(0, -92, -170, -120); c.closePath(); }, o.color || '#2A2430', { shade: o.shade || '#16121A', off: [12, 8], lw });
    ctx.beginPath(); ctx.moveTo(-160, -120); ctx.quadraticCurveTo(0, -96, 160, -120); ctx.lineTo(156, -98); ctx.quadraticCurveTo(0, -72, -156, -98); ctx.closePath(); fillLine(ctx, o.band || '#4A3F52', lw);
  } else if (kind === 'tall') {
    const col = o.color || '#7C2531';
    cel(ctx, (c) => { c.moveTo(-118, -120); c.lineTo(-104, -268); c.quadraticCurveTo(0, -292, 104, -268); c.lineTo(118, -120); c.quadraticCurveTo(0, -96, -118, -120); c.closePath(); }, col, { shade: o.shade, off: [14, 6], lw });
    ctx.beginPath(); ctx.moveTo(-116, -140); ctx.quadraticCurveTo(0, -116, 116, -140); ctx.lineTo(114, -160); ctx.quadraticCurveTo(0, -136, -114, -160); ctx.closePath(); fillLine(ctx, o.band || PAL.gold, lw * 0.7);
  } else if (kind === 'turban') {
    const col = o.color || '#E0A33A';
    cel(ctx, (c) => { c.moveTo(-160, -90); c.bezierCurveTo(-190, -210, -60, -250, 0, -246); c.bezierCurveTo(80, -250, 190, -210, 160, -90); c.quadraticCurveTo(0, -60, -160, -90); c.closePath(); }, col, { shade: o.shade, off: [12, 8], lw });
    for (const yy of [-120, -160, -200]) { ctx.beginPath(); ctx.moveTo(-150, yy + 20); ctx.quadraticCurveTo(0, yy - 20, 150, yy + 20); stroke(ctx, lw * 0.6); }
    gem(ctx, 0, -150, 16, o.jewel || PAL.ruby, lw * 0.7);
  } else if (kind === 'helmet') {
    cel(ctx, (c) => { c.moveTo(-200, -88); c.quadraticCurveTo(-150, -110, -130, -130); c.bezierCurveTo(-120, -250, 120, -250, 130, -130); c.quadraticCurveTo(150, -110, 200, -88); c.quadraticCurveTo(0, -120, -200, -88); c.closePath(); }, o.color || PAL.metal, { shade: o.shade || PAL.metalDark, off: [12, 8], hi: '#fff', lw });
    ctx.beginPath(); ctx.moveTo(-60, -228); ctx.quadraticCurveTo(0, -300, 60, -228); ctx.closePath(); fillLine(ctx, '#AAB0BC', lw);
    specular(ctx, -70, -150, 50, -0.9, 7);
  } else if (kind === 'wreath') {
    const col = o.color || '#5E9E40';
    for (let i = 0; i < 9; i++) for (const sx of [-1, 1]) { const a = Math.PI * (1.05 + 0.04 * i) * 1, x = sx * Math.cos(a - Math.PI) * 140 * (1 - i * 0.03), y = -60 - i * 12; ctx.save(); ctx.translate(sx * (150 - i * 9), -40 - i * 13); ctx.rotate(sx * (0.5 + i * 0.12)); ctx.beginPath(); oval(ctx, 0, 0, 24, 11); fillLine(ctx, i % 2 ? col : darker(col, 0.15), lw * 0.6); ctx.restore(); void x; void y; }
  }
}

// ---------- bodies ----------
// robe with cel shade. B: fill shade w h pattern patternColor trim hem belt apron sash collar cape
export function body(ctx, B = {}, lw = LINE.out) {
  const wk = (B.w ?? 250) / 250, hk = (B.h ?? 360) / 360, Y = (y) => 96 + (y - 96) * hk;
  const fill = B.fill || PAL.royal, shade = B.shade || darker(fill, 0.32);
  const path = (c) => { c.moveTo(-66 * wk, 96); c.bezierCurveTo(-104 * wk, Y(150), -122 * wk, Y(262), -134 * wk, Y(384)); c.quadraticCurveTo(0, Y(404), 134 * wk, Y(384)); c.bezierCurveTo(122 * wk, Y(262), 104 * wk, Y(150), 66 * wk, 96); c.closePath(); };
  cel(ctx, path, fill, { shade, off: [18, 6], lw: 0 });
  ctx.save(); ctx.beginPath(); path(ctx); ctx.clip();
  if (B.pattern) { pattern(ctx, B.pattern, -160 * wk, Y(160), 320 * wk, Y(410) - Y(160), B.patternColor || '#EFC54A', B.patternStep || 70); }
  if (B.trim) { ctx.fillStyle = B.trim; ctx.fillRect(-16, 90, 32, 330 * hk); ctx.beginPath(); ctx.moveTo(-16, 120); ctx.lineTo(-16, Y(400)); ctx.moveTo(16, 120); ctx.lineTo(16, Y(400)); stroke(ctx, lw * 0.6); }
  if (B.hem) { ctx.fillStyle = B.hem; ctx.beginPath(); ctx.moveTo(-160, Y(352)); ctx.quadraticCurveTo(0, Y(372), 160, Y(352)); ctx.lineTo(160, Y(420)); ctx.lineTo(-160, Y(420)); ctx.closePath(); ctx.fill(); ctx.beginPath(); ctx.moveTo(-160, Y(352)); ctx.quadraticCurveTo(0, Y(372), 160, Y(352)); stroke(ctx, lw * 0.6); }
  if (B.sash) { ctx.save(); ctx.translate(0, Y(236)); ctx.rotate(-0.62); ctx.beginPath(); ctx.rect(-260, -20, 520, 40); fillLine(ctx, B.sash, lw * 0.6); ctx.restore(); }
  ctx.restore();
  ctx.beginPath(); path(ctx); stroke(ctx, lw);
  if (B.apron) {
    const [c1, c2] = Array.isArray(B.apron) ? B.apron : [typeof B.apron === 'string' ? B.apron : '#F2ECE0', null];
    const ap = (c) => { c.moveTo(-74 * wk, Y(196)); c.lineTo(74 * wk, Y(196)); c.quadraticCurveTo(96 * wk, Y(300), 104 * wk, Y(392)); c.quadraticCurveTo(0, Y(410), -104 * wk, Y(392)); c.quadraticCurveTo(-96 * wk, Y(300), -74 * wk, Y(196)); c.closePath(); };
    cel(ctx, ap, c1, { off: [12, 5], lw, inside: c2 ? (c) => pattern(c, 'stripes', -110 * wk, Y(190), 220 * wk, 260 * hk, c2, 44) : null });
    ctx.beginPath(); ctx.moveTo(-74 * wk, Y(200)); ctx.lineTo(-56 * wk, 120); ctx.moveTo(74 * wk, Y(200)); ctx.lineTo(56 * wk, 120); stroke(ctx, lw * 0.8);
  }
  if (B.belt) { ctx.beginPath(); ctx.roundRect(-112 * wk, Y(226), 224 * wk, 26, 8); fillLine(ctx, B.belt === true ? '#5A331F' : B.belt, lw); ctx.beginPath(); ctx.roundRect(-16, Y(222), 32, 34, 6); fillLine(ctx, PAL.gold, lw * 0.8); }
  const collar = B.collar;
  if (collar === 'ermine') {
    const c0 = (c) => { c.moveTo(-118 * wk, 170); c.quadraticCurveTo(-128 * wk, 104, -64, 92); c.lineTo(64, 92); c.quadraticCurveTo(128 * wk, 104, 118 * wk, 170); c.quadraticCurveTo(0, 214, -118 * wk, 170); c.closePath(); };
    cel(ctx, c0, PAL.ermine, { shade: '#D8D2CC', off: [8, 6], lw });
    ctx.fillStyle = PAL.line; for (const [x, y] of [[-80, 150], [-36, 168], [10, 172], [54, 164], [92, 148], [-58, 124], [70, 122]]) { ctx.beginPath(); oval(ctx, x * wk, y, 4, 9); ctx.fill(); }
  } else if (collar === 'ruff') {
    ctx.beginPath(); for (let k = 0; k <= 24; k++) { const a = (k / 24) * Math.PI * 2, r = k % 2 ? 1 : 0.86; const x = Math.cos(a) * 98 * r, y = 106 + Math.sin(a) * 30 * r; if (k) ctx.lineTo(x, y); else ctx.moveTo(x, y); } ctx.closePath(); fillLine(ctx, '#F6F2EA', lw);
  } else if (collar === 'gold' || collar === 'chain') {
    ctx.beginPath(); ctx.moveTo(-70, 104); ctx.quadraticCurveTo(0, 190, 70, 104); stroke(ctx, 16, PAL.line); ctx.beginPath(); ctx.moveTo(-70, 104); ctx.quadraticCurveTo(0, 190, 70, 104); stroke(ctx, 9, PAL.gold);
    ctx.beginPath(); circ(ctx, 0, 150, 18); fillLine(ctx, PAL.gold, lw * 0.8); gem(ctx, 0, 150, 9, PAL.ruby, lw * 0.5);
  } else if (collar === 'plain') {
    ctx.beginPath(); ctx.moveTo(-64, 96); ctx.quadraticCurveTo(0, 150, 64, 96); ctx.lineTo(50, 92); ctx.quadraticCurveTo(0, 126, -50, 92); ctx.closePath(); fillLine(ctx, B.collarColor || '#F2ECE0', lw * 0.8);
  }
  return { hem: Y(400) };
}
// royal cape drawn behind the body (with optional ermine trim)
export function cape(ctx, color, lw = LINE.out, hk = 1, trim = 'ermine') {
  const Y = (y) => 96 + (y - 96) * hk;
  const p = (c) => { c.moveTo(-90, 100); c.bezierCurveTo(-170, 160, -200, Y(300), -196, Y(398)); c.quadraticCurveTo(0, Y(420), 196, Y(398)); c.bezierCurveTo(200, Y(300), 170, 160, 90, 100); c.closePath(); };
  cel(ctx, p, color, { off: [16, 6], lw });
  if (trim === 'ermine') {
    for (const sx of [-1, 1]) {
      const tp = (c) => { c.moveTo(sx * 150, 160); c.bezierCurveTo(sx * 190, Y(260), sx * 200, Y(330), sx * 196, Y(398)); c.lineTo(sx * 160, Y(402)); c.bezierCurveTo(sx * 166, Y(320), sx * 150, Y(240), sx * 120, 150); c.closePath(); };
      cel(ctx, tp, PAL.ermine, { shade: '#D8D2CC', off: [5, 4], lw: lw * 0.8 });
      ctx.fillStyle = PAL.line; for (let k = 0; k < 4; k++) { ctx.beginPath(); oval(ctx, sx * (168 + k * 6), Y(220 + k * 50), 3.5, 8); ctx.fill(); }
    }
  }
}

// ---------- arms and hands ----------
// hand kinds: mit (mitten + thumb) fist open (3 fingers + thumb) point (index finger) grip (curled, holding)
export function hand(ctx, x, y, kind = 'mit', ang = Math.PI / 2, side = 1, { lw = LINE.out, color = PAL.skin } = {}) {
  ctx.save(); ctx.translate(x, y); ctx.rotate(ang - Math.PI / 2);
  if (kind === 'point') { ctx.beginPath(); ctx.roundRect(-9, 6, 18, 56, 9); fillLine(ctx, color, lw); }
  if (kind === 'open') { for (const fx of [-16, -4, 8]) { ctx.beginPath(); ctx.roundRect(fx - 1, 8, 14, 40, 7); fillLine(ctx, color, lw); } ctx.beginPath(); ctx.roundRect(-30, -4, 14, 34, 7); fillLine(ctx, color, lw); }
  ctx.beginPath(); circ(ctx, 0, 0, 27); fillLine(ctx, color, lw);
  if (kind === 'mit' || kind === 'fist' || kind === 'grip') { ctx.beginPath(); oval(ctx, side * 22, -6, 11, 16, side * 0.5); fillLine(ctx, color, lw); }
  if (kind === 'fist' || kind === 'grip') { ctx.beginPath(); ctx.moveTo(-14, 10); ctx.lineTo(-14, 20); ctx.moveTo(0, 12); ctx.lineTo(0, 24); ctx.moveTo(14, 10); ctx.lineTo(14, 20); stroke(ctx, lw * 0.5); }
  ctx.restore();
}
export const mitten = (ctx, x, y, r, ang = 0, side = 1, fill = PAL.skin, lw = LINE.out) => hand(ctx, x, y, 'mit', Math.PI / 2 - ang * side, side, { lw, color: fill });
// two-segment arm (upper arm + forearm, round elbow). ang: 0 hangs down, + swings out, PI/2 sideways, PI straight up.
// bend: forearm angle relative to the upper arm (+ continues outward/up, - folds back toward the body).
export function armPoints({ x = 0, y = 0, ang = 0.25, bend = -0.2, len = 100, side = 1 } = {}) {
  const d1 = [side * Math.sin(ang), Math.cos(ang)], el = [x + d1[0] * len, y + d1[1] * len];
  const d2 = [side * Math.sin(ang + bend), Math.cos(ang + bend)], hd = [el[0] + d2[0] * len * 0.95, el[1] + d2[1] * len * 0.95];
  return [[x, y], el, hd];
}
export function arm(ctx, { x, y, len = 100, ang = 0.25, bend = -0.2, side = 1, w = 50, fill = PAL.royal, cuff = null, hand: hk = 'mit', handColor = PAL.skin, lw = LINE.out, hold = null, t = 0 } = {}) {
  const [sh, el, hd] = armPoints({ x, y, ang, bend, len, side });
  ctx.save(); ctx.lineJoin = 'round'; ctx.lineCap = 'round';
  ctx.beginPath(); ctx.moveTo(...sh); ctx.lineTo(...el); ctx.lineTo(...hd);
  ctx.strokeStyle = PAL.line; ctx.lineWidth = w + lw * 2; ctx.stroke();
  ctx.strokeStyle = fill; ctx.lineWidth = w; ctx.stroke();
  // crisp shade stripe along the lower edge of the sleeve
  ctx.strokeStyle = darker(fill, 0.3); ctx.lineWidth = w * 0.28; ctx.beginPath();
  const o = w * 0.3; ctx.moveTo(sh[0] + o * side * 0.5, sh[1] + o); ctx.lineTo(el[0] + o * side * 0.5, el[1] + o); ctx.lineTo(hd[0] + o * side * 0.3, hd[1] + o * 0.6); ctx.stroke();
  if (cuff) { const a = Math.atan2(hd[1] - el[1], hd[0] - el[0]), cx = hd[0] - Math.cos(a) * 26, cy = hd[1] - Math.sin(a) * 26; ctx.beginPath(); circ(ctx, cx, cy, w * 0.58); fillLine(ctx, cuff, lw); }
  ctx.restore();
  const a = Math.atan2(hd[1] - el[1], hd[0] - el[0]);
  if (hold) { ctx.save(); prop(ctx, { ...hold, x: hd[0] + (hold.dx ?? 0), y: hd[1] + (hold.dy ?? 0), held: true }, t); ctx.restore(); }
  hand(ctx, hd[0], hd[1], hold ? (hk === 'mit' ? 'grip' : hk) : hk, a, side, { lw, color: handColor });
  return hd;
}
// pose presets: {ang, bend, hand}. Arms that cross the body or hold something draw in front of the robe.
export const POSES = {
  idle: { armL: { ang: 0.25, bend: -0.2 }, armR: { ang: 0.25, bend: -0.2 } },
  hips: { armL: { ang: 0.9, bend: -1.9, hand: 'fist' }, armR: { ang: 0.9, bend: -1.9, hand: 'fist' } },
  point: { armL: { ang: 0.25, bend: -0.2 }, armR: { ang: 1.45, bend: 0.15, hand: 'point' } },
  pointUp: { armL: { ang: 0.25, bend: -0.2 }, armR: { ang: 2.5, bend: 0.2, hand: 'point' } },
  wave: { armL: { ang: 0.25, bend: -0.2 }, armR: { ang: 1.8, bend: 0.9, hand: 'open' } },
  shrug: { armL: { ang: 1.1, bend: 1.3, hand: 'open' }, armR: { ang: 1.1, bend: 1.3, hand: 'open' } },
  cheer: { armL: { ang: 2.6, bend: 0.2, hand: 'fist' }, armR: { ang: 2.6, bend: 0.2, hand: 'fist' } },
  present: { armL: { ang: 0.7, bend: 0.9, hand: 'open' }, armR: { ang: 0.7, bend: 0.9, hand: 'open' } },
  offer: { armL: { ang: 0.25, bend: -0.2 }, armR: { ang: 0.6, bend: 1.0, hand: 'open', front: true } },
  clutch: { armL: { ang: 0.25, bend: -0.2 }, armR: { ang: 0.25, bend: -2.2, front: true } },
  gut: { armL: { ang: 0.3, bend: -1.9, front: true }, armR: { ang: 0.3, bend: -1.9, front: true } },
  hold: { armL: { ang: 0.25, bend: -0.2 }, armR: { ang: 0.5, bend: 1.1, front: true } },
  think: { armL: { ang: 0.3, bend: -1.6, front: true }, armR: { ang: 0.15, bend: -2.75, hand: 'point', front: true } },
  panic: { armL: { ang: 2.2, bend: 0.8, hand: 'open' }, armR: { ang: 2.2, bend: 0.8, hand: 'open' } },
  facepalm: { armL: { ang: 0.25, bend: -0.2 }, armR: { ang: 0.1, bend: -2.95, hand: 'open', front: true } },
};

// ---------- whole character ----------
// c: { x, y (feet line), s, flip, rot, lean, tilt (head), squash, body {...}, cape, hair (colour or {style color shade}),
//      beard, bushy, hat ('crown' or {kind color jewel shine}), face preset or eyes/lids/brow/mouth/look/blush/sweat,
//      pose preset or armL/armR {ang bend len hand hold front cuff}, flood, floodAmt, tint, ghost, bob, shadow, seed, id }
const HAIR_MAP = { clumps: 'bob', tuft: 'tufts' };
export function character(ctx, c = {}, t = 0) {
  const st = { ...(FACES[c.face] || {}), ...(POSES[c.pose] || {}), ...c };
  let s = st.s ?? 1; if (st.r) s *= st.r / 95;
  const side = st.flip ? -1 : 1, B = st.body || {}, hk = (B.h ?? 360) / 360, wk = (B.w ?? 250) / 250;
  const lw = 7 / Math.sqrt(Math.max(0.25, s)), ph = st.seed ?? 0;
  const breathe = (st.bob ?? 1) * Math.sin(t * 2.4 + ph) * 3;
  const feet = 96 + 300 * hk;
  const angle = st.angle || 'eye', ay = angle === 'high' ? 0.92 : angle === 'low' ? 1.06 : 1;
  const draw = (g) => {
    g.save();
    g.translate(st.x ?? SIZE.w / 2, st.y ?? 1500);
    if (st.shadow !== false) { g.save(); g.fillStyle = 'rgba(20,8,12,0.28)'; g.beginPath(); oval(g, 0, 4 * s, 150 * s * wk, 22 * s); g.fill(); g.restore(); }
    if (st.rot || st.lean) g.rotate((st.rot || 0) + (st.lean || 0) * 0.12);
    g.scale(s * side, s * ay * (1 + (st.squash || 0)));
    g.translate(0, -feet);
    if (st.ghost) g.globalAlpha = 0.82;
    const hair = typeof st.hair === 'string' ? { color: st.hair } : st.hair || null;
    const hStyle = hair ? HAIR_MAP[hair.style] || hair.style || 'bob' : null, hCol = hair?.color || '#3D2A22', hSh = hair?.shade || darker(hCol, 0.38);
    const robe = B.fill || PAL.royal;
    const arms = [['armL', -1], ['armR', 1]].map(([key, sd]) => {
      const A = { ang: 0.25, bend: -0.2, ...(st[key] || {}) };
      const front = A.front ?? (!!A.hold || A.ang < 0 || A.bend < -1.2);
      return { A, sd, front };
    });
    const drawArm = ({ A, sd }) => {
      if (A.hide) return;
      const len = A.len != null ? (A.len > 60 ? A.len * 0.83 : A.len) : 100;
      arm(g, { x: sd * 80 * wk, y: 150, len, ang: A.ang, bend: A.bend, side: sd, w: 50, fill: A.fill || B.sleeve || robe, cuff: A.cuff ?? B.cuff ?? null, hand: A.hand || 'mit', handColor: st.skin || PAL.skin, lw, hold: A.hold ? { ...A.hold, s: (A.hold.s ?? 1) } : null, t });
    };
    if (st.cape) cape(g, typeof st.cape === 'string' ? st.cape : st.cape.color, lw, hk, st.cape.trim ?? 'ermine');
    for (const a of arms) if (!a.front) drawArm(a);
    g.save(); g.translate(0, breathe * 0.4); body(g, B, lw); g.restore();
    // head group
    g.save(); g.translate(0, breathe + 115); g.rotate(st.tilt || 0); g.translate(0, -115);
    if (hStyle) hairBack(g, hStyle, hCol, hSh, lw);
    const tint = st.flood ? null : st.tint, ta = st.tintAmt ?? 0.6;
    const skin = tint ? mix(st.skin || PAL.skin, tint, ta) : st.ghost ? '#EEF6FF' : st.skin || PAL.skin;
    const skinSh = tint ? mix(PAL.skinShade, tint, Math.min(1, ta * 1.1)) : st.ghost ? '#C6D8EE' : st.skinShade || PAL.skinShade;
    cel(g, headPath, skin, { shade: skinSh, off: [18, 12], lw });
    if (st.blush || st.cheeks) { g.save(); g.globalAlpha = 0.5; g.fillStyle = PAL.blush; g.beginPath(); oval(g, -88, 52, 26, 14); oval(g, 88, 52, 26, 14); g.fill(); g.restore(); }
    face(g, { ...st, t, lw, skin, side: 1, beardColor: st.beardColor || hCol, beardShade: hSh, bushy: st.bushy ? (typeof st.bushy === 'string' ? st.bushy : hCol) : null });
    if (hStyle) hairFront(g, hStyle, hCol, hSh, lw);
    if (st.hat) hat(g, { lw, ...(typeof st.hat === 'string' ? { kind: st.hat } : st.hat) }, t);
    if (st.sweat) sweat(g, 118, -40 + Math.sin(t * 6) * 4, 1, lw);
    mark(g, 'head', [-150, -150, 150, 140], { id: st.id, moving: !!st._moving, offOk: !!st.offOk });
    g.restore();
    for (const a of arms) if (a.front) drawArm(a);
    mark(g, 'char', [-160 * wk, -175, 160 * wk, feet], { id: st.id, moving: !!st._moving, offOk: !!st.offOk });
    g.restore();
  };
  if (st.flood) { const cv = renderLayer(ctx, draw); floodLayer(cv, floodColor(st.flood), st.floodAmt ?? 1); blit(ctx, cv); releaseLayer(cv); if (LOG.on) draw(DUMMY_CTX(ctx)); }
  else draw(ctx);
}
// a no-op drawing context that still tracks transforms, so flooded characters log their boxes
function DUMMY_CTX(ctx) {
  const cv = poolGet(ctx.canvas.width, ctx.canvas.height), d = cv.getContext('2d');
  d.setTransform(ctx.getTransform()); d.globalAlpha = 0; queueMicrotask(() => poolPut(cv)); return d;
}

// ======================================================================================================
// ---------- props ----------
// Every prop draws in LOCAL units around its anchor (x, y), already rotated by rot and scaled by s.
// Standing props (anchor = base centre): goblet bottle candle throne chair chest barrel table vase podium sign banner
// Floating props (anchor = centre): everything else. Register your own with registerProp(name, fn(ctx, p, t), box).
// ======================================================================================================
const P = {};
const BOX = {};
export function registerProp(name, fn, box = [-80, -80, 80, 80]) { P[name] = fn; BOX[name] = box; }
const FX = new Set(['sparkle', 'rays', 'stamp', 'dust', 'speedLines', 'bolt', 'glowSpot', 'question', 'exclaim', 'hearts', 'motion']);
const GROWS = new Set(['scroll', 'vial', 'banner', 'flames']);
export function prop(ctx, p, t = 0) {
  const fn = P[p.type];
  if (!fn) return;
  const s = p.s ?? 1, lw = (LINE.out / Math.sqrt(Math.max(0.25, s))) * (p.lwMul || 1);
  ctx.save();
  ctx.translate(p.x ?? SIZE.w / 2, p.y ?? SIZE.h / 2);
  if (p.rot) ctx.rotate(p.rot);
  ctx.scale(s * (p.flip ? -1 : 1), s);
  if (p.k != null && !GROWS.has(p.type)) ctx.scale(Math.max(0.001, p.k), Math.max(0.001, p.k));
  if (p.alpha != null) ctx.globalAlpha = p.alpha;
  ctx.save(); fn(ctx, { ...p, lw }, t); ctx.restore();
  mark(ctx, FX.has(p.type) ? 'fx' : p.fg ? 'fg' : 'prop', BOX[p.type] || [-80, -80, 80, 80], { type: p.type, held: !!p.held });
  ctx.restore();
}
// --- tableware and food ---
registerProp('goblet', (c, p) => {
  const fill = p.fill || PAL.gold, lw = p.lw;
  cel(c, (g) => { g.moveTo(-40, -130); g.lineTo(40, -130); g.bezierCurveTo(40, -70, 14, -56, 9, -44); g.lineTo(9, -14); g.quadraticCurveTo(36, -8, 36, 0); g.lineTo(-36, 0); g.quadraticCurveTo(-36, -8, -9, -14); g.lineTo(-9, -44); g.bezierCurveTo(-14, -56, -40, -70, -40, -130); g.closePath(); }, fill, { off: [8, 4], lw });
  c.beginPath(); oval(c, 0, -130, 40, 9); fillLine(c, p.drink || '#7A1626', lw * 0.8);
  gem(c, 0, -92, 9, p.jewel || PAL.ruby, lw * 0.6); specular(c, -24, -118, 30, 1.35, 6);
  if (p.drip) { c.beginPath(); c.moveTo(30, -130); c.quadraticCurveTo(44, -110, 34, -98); c.quadraticCurveTo(24, -110, 30, -130); fillLine(c, floodColor(p.drip), lw * 0.6); }
}, [-45, -140, 45, 5]);
registerProp('bowl', (c, p) => {
  const lw = p.lw, fill = p.fill || '#8A5A36';
  c.beginPath(); oval(c, 0, -80, 95, 22); fillLine(c, p.food || '#C9A25A', lw * 0.8);
  if (p.steam) { c.save(); c.globalAlpha = 0.6; for (const sx of [-30, 0, 30]) { c.beginPath(); c.moveTo(sx, -100); c.bezierCurveTo(sx + 20, -130, sx - 20, -150, sx, -180); stroke(c, 8, '#fff'); } c.restore(); }
  cel(c, (g) => { g.moveTo(-95, -80); g.quadraticCurveTo(-95, 0, 0, 0); g.quadraticCurveTo(95, 0, 95, -80); g.quadraticCurveTo(0, -60, -95, -80); g.closePath(); }, fill, { off: [12, 6], lw });
  if (p.emblem) gem(c, 0, -36, 12, p.emblem, lw * 0.6);
  c.beginPath(); c.moveTo(-80, -50); c.quadraticCurveTo(0, -34, 80, -50); stroke(c, lw * 0.6, PAL.gold);
}, [-100, -110, 100, 5]);
registerProp('bottle', (c, p) => {
  const lw = p.lw, fill = p.fill || '#3E7A4A';
  cel(c, (g) => { g.moveTo(-13, -190); g.lineTo(13, -190); g.lineTo(13, -137); g.quadraticCurveTo(40, -118, 40, -86); g.lineTo(40, -10); g.quadraticCurveTo(40, 0, 32, 0); g.lineTo(-32, 0); g.quadraticCurveTo(-40, 0, -40, -10); g.lineTo(-40, -86); g.quadraticCurveTo(-40, -118, -13, -137); g.closePath(); }, fill, { off: [10, 4], lw });
  c.beginPath(); c.rect(-40, -72, 80, 38); fillLine(c, p.label || PAL.cream, lw * 0.6);
  c.beginPath(); c.roundRect(-16, -206, 32, 20, 5); fillLine(c, '#A8743E', lw * 0.8); specular(c, -24, -40, 34, -1.5, 6);
}, [-42, -210, 42, 5]);
registerProp('drumstick', (c, p) => {
  const lw = p.lw; c.rotate(p.ang ?? -0.6);
  inkUnion(c, [(g) => g.rect(0, -9, 70, 18), (g) => circ(g, 72, -12, 13), (g) => circ(g, 72, 12, 13)], PAL.cream, { lw: lw * 0.8 });
  cel(c, (g) => oval(g, -10, 0, 62, 46), p.fill || '#B8743C', { off: [10, 8], lw });
}, [-75, -50, 90, 50]);
registerProp('dish', (c, p) => {
  const lw = p.lw; c.beginPath(); oval(c, 0, 0, 110, 40);
  const g = c.createLinearGradient(-110, -40, 110, 40); g.addColorStop(0, '#F4F7FB'); g.addColorStop(0.5, '#B8C0CC'); g.addColorStop(1, '#8A93A2'); fillLine(c, g, lw);
  c.beginPath(); oval(c, 0, -2, 70, 24); stroke(c, 4, 'rgba(60,60,80,0.5)');
  if (p.food) { c.beginPath(); oval(c, 0, -14, 52, 22); fillLine(c, p.food, lw * 0.8); }
  sparkle(c, -50, -18, 16, 0);
}, [-112, -42, 112, 42]);
registerProp('cup', (c, p) => { const lw = p.lw; c.beginPath(); c.moveTo(-50, -60); c.lineTo(50, -60); c.lineTo(38, 50); c.lineTo(-38, 50); c.closePath(); fillLine(c, p.fill || '#A8743E', lw); c.beginPath(); oval(c, 0, -60, 50, 14); fillLine(c, p.drink || '#7FC8FF', lw); c.fillStyle = 'rgba(255,255,255,0.7)'; c.beginPath(); oval(c, -14, -62, 14, 4); c.fill(); }, [-52, -75, 52, 52]);
// --- glass, potions, medicine ---
registerProp('vial', (c, p, t) => {
  const lw = p.lw, fill = p.k ?? p.fill ?? 0.62, liq = p.liq || '#71D84A';
  if (p.glow) glow(c, 0, 0, 160, liq, p.glow);
  c.beginPath(); c.roundRect(-17, -104, 34, 70, 6); fillLine(c, 'rgba(220,245,255,0.5)', lw);
  c.save(); c.beginPath(); circ(c, 0, 0, 56); c.clip();
  c.fillStyle = 'rgba(220,245,255,0.45)'; c.fillRect(-60, -60, 120, 120);
  const ly = 56 - fill * 112; c.fillStyle = liq; c.beginPath(); c.moveTo(-60, 60); c.lineTo(-60, ly); for (let xx = -60; xx <= 60; xx += 6) c.lineTo(xx, ly + Math.sin(xx / 14 + t * 6) * 4); c.lineTo(60, 60); c.closePath(); c.fill();
  c.fillStyle = 'rgba(0,0,0,0.15)'; c.beginPath(); circ(c, 14, 18, 50); c.fill();
  c.fillStyle = 'rgba(255,255,255,0.75)'; for (let k = 0; k < 4; k++) { const bt = (t * 0.8 + k * 0.27) % 1; c.beginPath(); circ(c, -20 + k * 13, 40 - bt * 80, 4 + (k % 2) * 2); c.fill(); }
  c.restore();
  c.beginPath(); circ(c, 0, 0, 56); stroke(c, lw);
  c.save(); c.globalAlpha = 0.7; c.beginPath(); c.arc(0, 0, 42, Math.PI * 1.1, Math.PI * 1.45); stroke(c, 8, '#fff'); c.restore();
  if (!p.noCork) { c.beginPath(); c.roundRect(-20, -124, 40, 28, 6); fillLine(c, '#A8743E', lw); }
  if (p.label !== false) { c.beginPath(); c.roundRect(-28, -14, 56, 46, 10); fillLine(c, '#F2EAD6', lw * 0.8); if (p.label === 'skull' || p.poison) P.skull(c, { s: 0.55, lw: lw * 0.8, x: 0, y: 8, local: true }); }
}, [-60, -128, 60, 60]);
registerProp('skull', (c, p) => {
  if (p.local) { c.save(); c.translate(p.x, p.y); c.scale(p.s, p.s); }
  c.beginPath(); c.arc(0, -6, 26, Math.PI, 0); c.lineTo(18, 16); c.lineTo(-18, 16); c.closePath(); fillLine(c, '#fff', 6);
  c.fillStyle = PAL.line; c.beginPath(); circ(c, -10, -2, 7); circ(c, 10, -2, 7); c.fill(); c.beginPath(); c.moveTo(0, 6); c.lineTo(-4, 12); c.lineTo(4, 12); c.closePath(); c.fill();
  if (p.local) c.restore();
}, [-28, -34, 28, 18]);
// --- money and treasure ---
export function coin(ctx, x, y, r, spin = 0) { ctx.save(); ctx.translate(x, y); ctx.scale(Math.max(0.15, Math.abs(Math.cos(spin))), 1); ctx.beginPath(); circ(ctx, 0, 0, r); fillLine(ctx, PAL.gold, Math.max(3, r * 0.18)); ctx.beginPath(); circ(ctx, 0, 0, r * 0.62); stroke(ctx, Math.max(2, r * 0.1), PAL.goldDark); ctx.restore(); }
registerProp('coin', (c, p, t) => coin(c, 0, 0, 40, (p.spin ?? 0) * t), [-42, -42, 42, 42]);
registerProp('coinBag', (c, p) => {
  const lw = p.lw;
  cel(c, (g) => { g.moveTo(-30, -70); g.quadraticCurveTo(-110, -10, -90, 50); g.quadraticCurveTo(-70, 92, 0, 92); g.quadraticCurveTo(70, 92, 90, 50); g.quadraticCurveTo(110, -10, 30, -70); g.closePath(); }, '#B78A52', { shade: '#856034', off: [12, 8], lw });
  c.beginPath(); c.moveTo(-30, -70); c.lineTo(-44, -100); c.lineTo(0, -86); c.lineTo(44, -100); c.lineTo(30, -70); c.closePath(); fillLine(c, '#B78A52', lw);
  c.beginPath(); c.roundRect(-40, -78, 80, 14, 6); fillLine(c, '#7A3A2A', lw * 0.7); coin(c, 0, 20, 30);
}, [-100, -105, 100, 95]);
registerProp('chest', (c, p, t) => {
  const lw = p.lw, open = p.open ?? 0;
  if (open > 0) glow(c, 0, -120, 220, '#FFD86A', 0.6 * open);
  cel(c, (g) => g.roundRect(-150, -150, 300, 150, 14), p.fill || '#8A5A36', { off: [14, 6], lw });
  for (const xx of [-110, 110]) { c.beginPath(); c.rect(xx - 14, -150, 28, 150); fillLine(c, PAL.gold, lw * 0.8); }
  if (open > 0) { c.beginPath(); oval(c, 0, -150, 140, 30); fillLine(c, PAL.gold, lw); for (const [x, y] of [[-60, -160], [10, -172], [70, -158]]) coin(c, x, y, 18); gem(c, -20, -150, 14, PAL.ruby, lw * 0.6); sparkle(c, 60, -200, 20, t); }
  c.save(); c.translate(0, -150); c.scale(1, 1 - open * 1.6);
  cel(c, (g) => { g.moveTo(-150, 0); g.lineTo(-150, -50); g.quadraticCurveTo(0, -120, 150, -50); g.lineTo(150, 0); g.closePath(); }, p.fill || '#8A5A36', { off: [12, 6], lw });
  c.restore();
  c.beginPath(); c.roundRect(-24, -170, 48, 50, 8); fillLine(c, PAL.gold, lw * 0.8); c.fillStyle = PAL.line; c.beginPath(); circ(c, 0, -150, 7); c.fill();
}, [-152, -230, 152, 5]);
registerProp('gem', (c, p) => gem(c, 0, 0, 40, p.color || PAL.ruby, p.lw), [-42, -38, 42, 38]);
registerProp('crown', (c, p, t) => { c.translate(0, 150); hat(c, { kind: p.kind || 'crown', lw: p.lw, jewel: p.jewel, shine: p.shine, tilt: 0 }, t); }, [-125, -110, 125, 40]);
// --- royal furniture ---
registerProp('throne', (c, p) => {
  const lw = p.lw * 1.1, gold = p.gold || '#E0B452', pad = p.pad || PAL.crimson;
  cel(c, (g) => { g.moveTo(-260, 0); g.lineTo(-260, -820); g.quadraticCurveTo(-250, -1030, 0, -1080); g.quadraticCurveTo(250, -1030, 260, -820); g.lineTo(260, 0); g.closePath(); }, gold, { shade: '#A8792A', off: [16, 10], lw });
  cel(c, (g) => { g.moveTo(-200, -40); g.lineTo(-200, -790); g.quadraticCurveTo(-190, -960, 0, -1000); g.quadraticCurveTo(190, -960, 200, -790); g.lineTo(200, -40); g.closePath(); }, pad, { shade: darker(pad, 0.32), off: [14, 10], lw });
  c.save(); c.beginPath(); c.rect(-200, -1000, 400, 960); c.clip(); pattern(c, p.pattern || 'dots', -200, -940, 400, 900, 'rgba(255,200,120,0.55)', 110); c.restore();
  for (const sx of [-1, 1]) { cel(c, (g) => g.roundRect(sx * 250 - 40, -420, 80, 420, 18), gold, { shade: '#A8792A', off: [8, 6], lw }); c.beginPath(); circ(c, sx * 250, -430, 34); fillLine(c, gold, lw); gem(c, sx * 250, -430, 13, PAL.sapphire, lw * 0.6); }
  c.save(); c.translate(0, -1070); c.scale(1.3, 1.3); c.beginPath(); oval(c, 0, -30, 18, 40); oval(c, -34, 0, 30, 14, 0.7); oval(c, 34, 0, 30, 14, -0.7); c.rect(-26, 8, 52, 12); fillLine(c, PAL.gold, 6); c.restore();
  gem(c, 0, -880, 22, PAL.ruby, lw * 0.7);
}, [-290, -1140, 290, 5]);
registerProp('chair', (c, p) => {
  const lw = p.lw, w = p.fill || '#8A5A36';
  cel(c, (g) => { g.moveTo(-120, -260); g.lineTo(-120, -560); g.quadraticCurveTo(0, -620, 120, -560); g.lineTo(120, -260); g.closePath(); }, w, { off: [10, 6], lw });
  c.beginPath(); c.roundRect(-140, -280, 280, 50, 10); fillLine(c, lighter(w, 0.1), lw);
  for (const sx of [-1, 1]) { c.beginPath(); c.roundRect(sx * 110 - 14, -240, 28, 240, 8); fillLine(c, darker(w, 0.15), lw); }
}, [-142, -600, 142, 5]);
registerProp('cushion', (c, p) => {
  const lw = p.lw, col = p.fill || PAL.crimson;
  cel(c, (g) => { g.moveTo(-130, -10); g.quadraticCurveTo(-60, -40, 0, -30); g.quadraticCurveTo(60, -40, 130, -10); g.quadraticCurveTo(150, 20, 130, 46); g.quadraticCurveTo(0, 30, -130, 46); g.quadraticCurveTo(-150, 20, -130, -10); g.closePath(); }, col, { shade: darker(col, 0.32), off: [10, 10], hi: '#FF8A9A', lw });
  c.beginPath(); c.moveTo(-110, 6); c.quadraticCurveTo(0, -12, 110, 6); stroke(c, lw * 0.5, PAL.gold);
  for (const sx of [-1, 1]) { c.beginPath(); circ(c, sx * 136, 50, 12); fillLine(c, PAL.gold, lw * 0.7); c.beginPath(); c.moveTo(sx * 136, 60); c.lineTo(sx * 128, 94); c.lineTo(sx * 144, 94); c.closePath(); fillLine(c, PAL.gold, lw * 0.7); }
}, [-150, -42, 150, 96]);
registerProp('candle', (c, p, t) => {
  const lw = p.lw;
  glow(c, 0, -150, 220, '#FFC86E', 0.35 + 0.05 * Math.sin(t * 13 + (p.seed || 0)));
  c.beginPath(); c.roundRect(-22, -120, 44, 150, 10); fillLine(c, '#F5ECD6', lw); c.beginPath(); c.moveTo(-22, -100); c.quadraticCurveTo(-10, -80, 0, -104); stroke(c, 4);
  const fl = 1 + 0.08 * Math.sin(t * 17 + (p.seed || 0)) + 0.05 * Math.sin(t * 29);
  c.save(); c.translate(0, -126); c.scale(1, fl);
  c.beginPath(); c.moveTo(0, -70); c.quadraticCurveTo(28, -20, 18, 0); c.arc(0, 0, 18, 0, Math.PI); c.quadraticCurveTo(-28, -20, 0, -70); c.closePath(); fillLine(c, '#FFB43C', 5);
  c.beginPath(); c.moveTo(0, -40); c.quadraticCurveTo(12, -8, 8, 2); c.arc(0, 2, 8, 0, Math.PI); c.quadraticCurveTo(-12, -8, 0, -40); c.fillStyle = '#FFF3B0'; c.fill();
  c.restore();
  c.beginPath(); oval(c, 0, 34, 50, 14); fillLine(c, '#E0B452', lw);
  if (p.stand) { c.beginPath(); c.roundRect(-12, 40, 24, 260, 8); fillLine(c, '#E0B452', lw); c.beginPath(); oval(c, 0, 300, 70, 18); fillLine(c, '#E0B452', lw); }
}, [-52, -210, 52, 50]);
registerProp('banner', (c, p, t) => {
  const lw = p.lw, col = p.fill || PAL.royal, k = p.k ?? 1, h = 520 * k, sway = Math.sin(t * 1.6 + (p.seed || 0)) * 8;
  c.beginPath(); c.roundRect(-150, -16, 300, 24, 10); fillLine(c, '#E0B452', lw);
  const bp = (g) => { g.moveTo(-120, 0); g.lineTo(120, 0); g.lineTo(120 + sway, h); g.lineTo(sway, h - 70 * k); g.lineTo(-120 + sway, h); g.closePath(); };
  cel(c, bp, col, { off: [14, 0], lw });
  c.save(); c.beginPath(); bp(c); c.clip(); c.fillStyle = PAL.gold; c.fillRect(-120, 20, 240, 14); c.fillRect(-120, h - 130 * k, 240, 10);
  if (p.emblem !== false) { if ((p.emblem || 'fleur') === 'fleur') fleur(c, sway * 0.5, h * 0.42, 70, PAL.gold, lw * 0.6); else if (p.emblem === 'cross') { c.fillRect(-14, h * 0.25, 28, h * 0.35); c.fillRect(-60, h * 0.36, 120, 28); } else if (p.emblem === 'star') pattern(c, 'stars', -40, h * 0.42, 1, 1, PAL.gold, 200); }
  c.restore();
}, [-150, -20, 150, 520]);
registerProp('torch', (c, p, t) => {
  const lw = p.lw; glow(c, 0, -120, 260, '#FFB04A', 0.45 + 0.06 * Math.sin(t * 11));
  c.beginPath(); c.moveTo(-18, 0); c.lineTo(18, 0); c.lineTo(10, 140); c.lineTo(-10, 140); c.closePath(); fillLine(c, '#6B3F26', lw);
  c.beginPath(); oval(c, 0, -6, 34, 18); fillLine(c, '#8A8F9A', lw);
  const fl = 1 + 0.1 * Math.sin(t * 19);
  c.save(); c.translate(0, -16); c.scale(1, fl); c.beginPath(); c.moveTo(0, -110); c.quadraticCurveTo(46, -40, 28, 0); c.lineTo(-28, 0); c.quadraticCurveTo(-46, -40, 0, -110); c.closePath(); fillLine(c, '#FF8A2A', lw * 0.8);
  c.beginPath(); c.moveTo(0, -60); c.quadraticCurveTo(20, -20, 12, 0); c.lineTo(-12, 0); c.quadraticCurveTo(-20, -20, 0, -60); c.fillStyle = '#FFE58A'; c.fill(); c.restore();
}, [-50, -140, 50, 142]);
// --- paper, books, writing ---
registerProp('scroll', (c, p) => {
  const lw = p.lw, w = p.w ?? 260, len = (p.len ?? 360) * (p.k ?? 1);
  c.beginPath(); c.roundRect(-w / 2, 0, w, Math.max(4, len), 10); fillLine(c, PAL.parchment, lw);
  c.save(); c.beginPath(); c.rect(-w / 2, 0, w, len); c.clip();
  if (p.text !== false) { c.strokeStyle = 'rgba(60,40,30,0.75)'; c.lineWidth = 4; c.lineCap = 'round'; for (let yy = 34; yy < len - 18; yy += 26) { c.beginPath(); c.moveTo(-w / 2 + 24, yy); for (let xx = -w / 2 + 24; xx < w / 2 - 24; xx += 12) c.lineTo(xx, yy + Math.sin(xx * 0.7 + yy) * 4); c.stroke(); } }
  if (p.seal) { c.beginPath(); circ(c, w / 4, len - 50, 24); fillLine(c, PAL.crimson, lw * 0.7); }
  c.restore();
  for (const yy of [0, len]) { c.beginPath(); oval(c, 0, yy, w / 2 + 14, 20); fillLine(c, '#D8C08E', lw); }
}, [-150, -22, 150, 380]);
registerProp('book', (c, p) => {
  const lw = p.lw, col = p.fill || '#6E2A2A';
  cel(c, (g) => g.roundRect(-150, -200, 300, 400, 16), col, { off: [12, 8], lw });
  c.beginPath(); c.roundRect(-130, -180, 260, 360, 10); stroke(c, 6, PAL.gold);
  c.beginPath(); c.roundRect(-140, 186, 280, 18, 6); fillLine(c, PAL.parchment, lw * 0.7);
  for (const [x, y] of [[-110, -160], [110, -160], [-110, 160], [110, 160]]) { c.beginPath(); circ(c, x, y, 14); fillLine(c, PAL.gold, lw * 0.6); }
  gem(c, 0, -30, 26, p.jewel || PAL.emerald, lw * 0.7);
}, [-152, -202, 152, 206]);
registerProp('quill', (c, p) => {
  const lw = p.lw; c.rotate(-0.5);
  cel(c, (g) => { g.moveTo(0, 0); g.quadraticCurveTo(-40, -120, 0, -240); g.quadraticCurveTo(40, -120, 0, 0); g.closePath(); }, '#F6F2EA', { off: [6, 4], lw });
  c.beginPath(); c.moveTo(0, 0); c.lineTo(0, -230); stroke(c, lw * 0.5);
}, [-45, -245, 45, 5]);
// --- weapons and tools ---
registerProp('sword', (c, p) => {
  const lw = p.lw;
  cel(c, (g) => { g.moveTo(-16, -60); g.lineTo(-16, -380); g.lineTo(0, -420); g.lineTo(16, -380); g.lineTo(16, -60); g.closePath(); }, PAL.metal, { shade: PAL.metalDark, off: [6, 0], lw });
  c.beginPath(); c.roundRect(-80, -70, 160, 26, 10); fillLine(c, PAL.gold, lw); c.beginPath(); c.roundRect(-13, -46, 26, 90, 8); fillLine(c, '#6B3F26', lw);
  gem(c, 0, -57, 9, PAL.ruby, lw * 0.6); c.beginPath(); circ(c, 0, 56, 18); fillLine(c, PAL.gold, lw);
}, [-82, -422, 82, 76]);
registerProp('barrel', (c, p) => {
  const lw = p.lw;
  cel(c, (g) => { g.moveTo(-110, -260); g.quadraticCurveTo(-150, -130, -110, 0); g.lineTo(110, 0); g.quadraticCurveTo(150, -130, 110, -260); g.closePath(); }, p.fill || '#9A6A40', { off: [14, 6], lw });
  for (const yy of [-220, -40]) { c.beginPath(); c.moveTo(-126, yy); c.quadraticCurveTo(0, yy + 16, 126, yy); stroke(c, 18); c.beginPath(); c.moveTo(-126, yy); c.quadraticCurveTo(0, yy + 16, 126, yy); stroke(c, 8, '#8A8F9A'); }
  c.beginPath(); oval(c, 0, -260, 110, 26); fillLine(c, '#B07A48', lw);
}, [-140, -290, 140, 5]);
// a disembodied arm reaching in from a frame edge (someone hands the hero something): dir = 'left' | 'right' | 'bottom'
registerProp('reach', (c, p, t) => {
  const lw = p.lw, dir = p.dir || 'right', len = p.len ?? 520;
  const a = dir === 'left' ? Math.PI : dir === 'bottom' ? Math.PI / 2 : 0; // arm comes from this direction
  const sx = Math.cos(a) * len, sy = Math.sin(a) * len;
  c.save(); c.lineCap = 'round';
  c.beginPath(); c.moveTo(sx, sy); c.lineTo(0, 0); c.strokeStyle = PAL.line; c.lineWidth = 64 + lw * 2; c.stroke(); c.strokeStyle = p.sleeve || '#433B4E'; c.lineWidth = 64; c.stroke();
  c.beginPath(); circ(c, Math.cos(a) * 40, Math.sin(a) * 40, 38); fillLine(c, p.cuff || '#F6F2EA', lw);
  c.restore();
  if (p.hold) prop(c, { ...p.hold, x: p.hold.dx ?? 0, y: p.hold.dy ?? -30, held: true }, t);
  hand(c, 0, 0, p.hand || (p.hold ? 'grip' : 'open'), a + Math.PI, dir === 'left' ? 1 : -1, { lw });
}, [-60, -60, 60, 60]);
// --- staging effects (fx: not counted as props by the self-check) ---
registerProp('sparkle', (c, p, t) => sparkle(c, 0, 0, 40 + 8 * Math.sin(t * 9 + (p.seed || 0)), t, p.color), [-48, -48, 48, 48]);
registerProp('rays', (c, p, t) => { const n = p.n || 20, len = p.len || 2400; c.rotate((p.spin ?? 0.15) * t); for (let k = 0; k < n; k++) { c.fillStyle = k % 2 ? (p.c1 || 'rgba(255,230,140,0.30)') : (p.c2 || 'rgba(255,230,140,0.08)'); c.beginPath(); c.moveTo(0, 0); c.arc(0, 0, len, (k * Math.PI * 2) / n, ((k + 1) * Math.PI * 2) / n); c.closePath(); c.fill(); } }, [-10, -10, 10, 10]);
registerProp('stamp', (c, p) => { c.lineCap = 'round'; for (const [w, col] of [[64, PAL.line], [44, '#E3242B']]) { c.beginPath(); c.moveTo(-110, -110); c.lineTo(110, 110); c.moveTo(110, -110); c.lineTo(-110, 110); c.strokeStyle = col; c.lineWidth = w; c.stroke(); } }, [-140, -140, 140, 140]);
registerProp('check', (c) => { c.lineCap = 'round'; c.lineJoin = 'round'; for (const [w, col] of [[64, PAL.line], [44, '#3FBF5A']]) { c.beginPath(); c.moveTo(-110, 0); c.lineTo(-30, 90); c.lineTo(120, -100); c.strokeStyle = col; c.lineWidth = w; c.stroke(); } }, [-140, -130, 150, 120]);
registerProp('dust', (c, p, t) => { const k = p.k ?? clamp((t - (p.tStart ?? 0)) / 0.5); if (k <= 0 || k >= 1) return; c.globalAlpha = 1 - k; for (let i = 0; i < 7; i++) { const a = Math.PI + (i / 6) * Math.PI, d = 220 * easeOut(k); c.beginPath(); circ(c, Math.cos(a) * d * 1.3, Math.sin(a) * d * 0.35, 40 * (1 - k * 0.5)); fillLine(c, '#E8DCC8', 5); } }, [-300, -80, 300, 40]);
registerProp('bolt', (c, p) => { const R = rng(p.seed || 3), pts = [[0, 0]]; let x = 0, y = 0; for (let k = 1; k <= 6; k++) { x += (R() - 0.5) * 60; y += 60; pts.push([x, y]); } c.lineJoin = 'miter'; c.lineCap = 'round'; for (const [w, col, a] of [[30, '#B05CFF', 0.55], [16, PAL.line, 1], [9, '#D8F4FF', 1]]) { c.beginPath(); pts.forEach((q, i) => (i ? c.lineTo(q[0], q[1]) : c.moveTo(q[0], q[1]))); c.strokeStyle = col; c.lineWidth = w; c.globalAlpha = a; c.stroke(); } }, [-80, 0, 80, 360]);
registerProp('question', (c, p, t) => { c.rotate(Math.sin(t * 4) * 0.12); c.font = '900 150px sans-serif'; c.textAlign = 'center'; c.textBaseline = 'middle'; c.lineJoin = 'round'; c.lineWidth = 16; c.strokeStyle = PAL.line; c.strokeText('?', 0, 0); c.fillStyle = p.color || '#FFE066'; c.fillText('?', 0, 0); }, [-50, -75, 50, 75]);
registerProp('exclaim', (c, p, t) => { c.rotate(Math.sin(t * 6) * 0.08); c.font = '900 160px sans-serif'; c.textAlign = 'center'; c.textBaseline = 'middle'; c.lineJoin = 'round'; c.lineWidth = 16; c.strokeStyle = PAL.line; c.strokeText('!', 0, 0); c.fillStyle = p.color || '#FF5A4A'; c.fillText('!', 0, 0); }, [-40, -80, 40, 80]);
registerProp('glowSpot', (c, p) => glow(c, 0, 0, p.r || 300, p.color || '#FFE6A0', p.a ?? 0.5), [-10, -10, 10, 10]);
registerProp('motion', (c, p) => { c.lineCap = 'round'; for (let k = 0; k < 4; k++) { c.beginPath(); c.moveTo(-40 - k * 10, -60 + k * 40); c.lineTo(-160 - k * 30, -60 + k * 40); stroke(c, 8, 'rgba(255,255,255,0.8)'); } }, [-10, -10, 10, 10]);
registerProp('cloud', (c, p) => { const sh = (g) => { circ(g, -70, 10, 50); circ(g, 0, -20, 70); circ(g, 70, 10, 50); circ(g, 0, 25, 50); }; inkUnion(c, [sh], p.fill || '#fff', { lw: p.lw, shade: p.shade || '#DCE6F0', off: [10, 8] }); }, [-125, -95, 125, 80]);
registerProp('bars', (c, p) => {
  const n = p.n || 6, w = p.w || 700, h = p.h || 1200, lw = p.lw;
  for (let k = 0; k <= n; k++) { const x = -w / 2 + (k * w) / n; c.beginPath(); c.roundRect(x - 15, -h, 30, h, 12); const g = c.createLinearGradient(x - 15, 0, x + 15, 0); g.addColorStop(0, '#8A8F9A'); g.addColorStop(0.35, '#D0D4DC'); g.addColorStop(1, '#4A4E58'); fillLine(c, g, lw); }
  for (const y of [-h + 60, -120]) { c.beginPath(); c.roundRect(-w / 2 - 30, y - 18, w + 60, 36, 10); fillLine(c, '#7A7F8A', lw); }
}, [-380, -1220, 380, 5]);
// a table edge across the bottom of the frame with a cloth runner (fg) - y is the table top line
registerProp('table', (c, p) => {
  const lw = p.lw, top = p.top || '#8A5A36', cloth = p.cloth || PAL.crimson, h = p.h || 420;
  c.translate(-(p.x ?? SIZE.w / 2), 0);
  cel(c, (g) => g.rect(-40, 0, SIZE.w + 80, h), top, { off: [0, -16], shade: darker(top, 0.25), lw });
  cel(c, (g) => { g.moveTo(SIZE.w * 0.3, 0); g.lineTo(SIZE.w * 0.7, 0); g.lineTo(SIZE.w * 0.78, h); g.lineTo(SIZE.w * 0.22, h); g.closePath(); }, cloth, { off: [10, 0], lw: lw * 0.8 });
  c.beginPath(); c.moveTo(SIZE.w * 0.32, 18); c.lineTo(SIZE.w * 0.68, 18); stroke(c, 8, PAL.gold);
}, [-540, 0, 540, 420]);
registerProp('sign', (c, p) => {
  const lw = p.lw, w = p.w || 260, h = p.h || 90;
  cel(c, (g) => g.roundRect(-w / 2, -h / 2, w, h, 14), p.fill || '#E8D4A6', { off: [8, 6], lw });
  c.fillStyle = p.color || PAL.line; c.textAlign = 'center'; c.textBaseline = 'middle'; c.font = `900 ${Math.round(h * 0.5)}px ${p.font || 'sans-serif'}`; c.fillText(String(p.text || '').toUpperCase(), 0, h * 0.03);
}, [-130, -45, 130, 45]);
registerProp('bush', (c, p) => { const col = p.fill || '#4F8A3A'; inkUnion(c, [(g) => circ(g, -90, 0, 90), (g) => circ(g, 0, -50, 110), (g) => circ(g, 100, 0, 90), (g) => g.rect(-180, 0, 370, 80)], col, { lw: p.lw, shade: darker(col, 0.25), off: [14, 10] }); }, [-185, -165, 195, 85]);
registerProp('vase', (c, p) => {
  const lw = p.lw, col = p.fill || '#3E6FB8';
  cel(c, (g) => { g.moveTo(-40, -260); g.lineTo(40, -260); g.quadraticCurveTo(30, -210, 80, -150); g.quadraticCurveTo(120, -60, 60, 0); g.lineTo(-60, 0); g.quadraticCurveTo(-120, -60, -80, -150); g.quadraticCurveTo(-30, -210, -40, -260); g.closePath(); }, col, { off: [12, 6], lw, inside: (g) => { g.fillStyle = '#F6F2EA'; g.fillRect(-120, -150, 240, 22); g.fillRect(-120, -80, 240, 12); } });
}, [-112, -262, 112, 5]);
registerProp('podium', (c, p) => {
  const lw = p.lw, col = p.fill || '#8A5A36', w = p.w || 300, h = p.h || 260;
  cel(c, (g) => g.roundRect(-w / 2, -h, w, h, 10), col, { off: [12, 6], lw });
  c.beginPath(); c.roundRect(-w / 2 - 20, -h - 26, w + 40, 34, 10); fillLine(c, lighter(col, 0.15), lw);
}, [-170, -290, 170, 5]);

// ======================================================================================================
// ---------- sets (painted backgrounds) ----------
// Each set is a different PLACE with its own pattern and props baked in, cached once, then blurred 1.2 to 2.4 px so
// the crisp cast pops. angle: 'eye' (horizon 1400), 'high' (looking down: horizon 1060, big floor), 'low' (looking up:
// horizon 1660, tall walls and ceiling beams). Never put the same set behind every shot: one set per place.
// ======================================================================================================
const HORIZON = { eye: 1400, high: 1060, low: 1660 };
const inkG = (g, lw = 7) => stroke(g, lw);
function damask(g, x, y, w, h, base, line, sp = 120, alpha = 0.45) {
  g.save(); g.beginPath(); g.rect(x, y, w, h); g.clip();
  g.fillStyle = base; g.fillRect(x, y, w, h);
  const A = sp * 0.5, per = sp * 1.7; g.strokeStyle = line; g.globalAlpha = alpha; g.lineWidth = 4.5;
  for (let x0 = x - sp; x0 < x + w + sp; x0 += sp) for (const sg of [1, -1]) { g.beginPath(); for (let yy = y; yy <= y + h; yy += 5) { const xx = x0 + sg * A * Math.sin(((yy - y) / per) * Math.PI * 2); if (yy === y) g.moveTo(xx, yy); else g.lineTo(xx, yy); } g.stroke(); }
  g.fillStyle = line; for (let x0 = x - sp; x0 < x + w + sp; x0 += sp) for (let k = 0; (k * per) / 2 < h + per; k++) { g.beginPath(); g.arc(x0, y + (k * per) / 2, 6, 0, 7); g.fill(); }
  g.globalAlpha = 1;
  const gr = g.createLinearGradient(0, y, 0, y + h); gr.addColorStop(0, 'rgba(0,0,0,.25)'); gr.addColorStop(0.5, 'rgba(0,0,0,0)'); gr.addColorStop(1, 'rgba(0,0,0,.3)');
  g.fillStyle = gr; g.fillRect(x, y, w, h); g.restore();
}
function goldPillar(g, x, y, w, h, c1 = '#D9B77A', c2 = '#A77F45') {
  const gr = g.createLinearGradient(x, 0, x + w, 0); gr.addColorStop(0, c1); gr.addColorStop(0.6, c1); gr.addColorStop(1, c2);
  g.fillStyle = gr; g.beginPath(); g.rect(x, y, w, h); g.fill(); inkG(g);
  for (let k = 1; k < 4; k++) { g.beginPath(); g.moveTo(x + (w * k) / 4, y + 60); g.lineTo(x + (w * k) / 4, y + h - 60); g.strokeStyle = 'rgba(80,50,20,.35)'; g.lineWidth = 4; g.stroke(); }
  for (const yy of [y + 10, y + h - 60]) { g.fillStyle = c1; g.beginPath(); g.rect(x - 16, yy, w + 32, 50); g.fill(); inkG(g); g.fillStyle = 'rgba(0,0,0,.15)'; g.fillRect(x - 16, yy + 32, w + 32, 18); }
}
function woodFloor(g, y, h, c1 = '#7A4A2E', c2 = '#5A331F', spread = 260) {
  const gr = g.createLinearGradient(0, y, 0, y + h); gr.addColorStop(0, c2); gr.addColorStop(1, c1);
  g.fillStyle = gr; g.fillRect(0, y, SIZE.w, h);
  g.strokeStyle = 'rgba(30,15,8,.5)'; g.lineWidth = 4;
  for (let k = -12; k <= 12; k++) { g.beginPath(); g.moveTo(SIZE.w / 2 + k * 40, y); g.lineTo(SIZE.w / 2 + k * spread, y + h); g.stroke(); }
  for (let k = 1; k < 7; k++) { const yy = y + h * Math.pow(k / 7, 1.6); g.beginPath(); g.moveTo(0, yy); g.lineTo(SIZE.w, yy); g.strokeStyle = 'rgba(30,15,8,.25)'; g.stroke(); }
  g.beginPath(); g.moveTo(0, y); g.lineTo(SIZE.w, y); inkG(g);
}
function stoneFloor(g, y, h, base = '#8A8078', seed = 4) {
  g.fillStyle = base; g.fillRect(0, y, SIZE.w, h); const R = rng(seed);
  for (let r = 0; r < 8; r++) { const y0 = y + h * Math.pow(r / 8, 1.5), y1 = y + h * Math.pow((r + 1) / 8, 1.5), n = 4 + r; for (let k = -n; k <= n; k++) { const v = (R() - 0.5) * 24; g.fillStyle = mix(base, v > 0 ? '#ffffff' : '#000000', Math.abs(v) / 100); const xa = SIZE.w / 2 + ((k - 0.5) * SIZE.w * 1.4) / n * (0.4 + r / 8), xb = SIZE.w / 2 + ((k + 0.5) * SIZE.w * 1.4) / n * (0.4 + r / 8); g.beginPath(); g.rect(xa + 3, y0 + 3, xb - xa - 6, y1 - y0 - 6); g.fill(); } }
  g.beginPath(); g.moveTo(0, y); g.lineTo(SIZE.w, y); inkG(g);
}
function wainscot(g, y, h, c = '#6B3F26') {
  g.fillStyle = c; g.fillRect(0, y, SIZE.w, h);
  for (let x = 20; x < SIZE.w; x += 180) { g.fillStyle = 'rgba(0,0,0,.18)'; g.fillRect(x, y + 30, 150, h - 60); g.strokeStyle = 'rgba(255,220,170,.18)'; g.lineWidth = 4; g.strokeRect(x + 4, y + 34, 142, h - 68); }
  g.fillStyle = '#D7B46F'; g.fillRect(0, y - 14, SIZE.w, 22); g.beginPath(); g.rect(0, y - 14, SIZE.w, 22); inkG(g, 6);
}
function stoneWall(g, x, y, w, h, base, seed = 3, bw = 150, bh = 80) {
  const r = rng(seed); g.fillStyle = darker(base, 0.35); g.fillRect(x, y, w, h);
  for (let row = 0; row * bh < h; row++) for (let col = -1; col * bw < w + bw; col++) {
    const bx = x + col * bw + ((row % 2) * bw) / 2, by = y + row * bh, v = (r() - 0.5) * 0.2;
    g.fillStyle = mix(base, v > 0 ? '#ffffff' : '#000000', Math.abs(v));
    g.beginPath(); g.roundRect(bx + 4, by + 4, bw - 8, bh - 8, 14); g.fill(); g.strokeStyle = 'rgba(20,10,15,.55)'; g.lineWidth = 5; g.stroke();
    g.fillStyle = 'rgba(255,255,255,.08)'; g.fillRect(bx + 12, by + 10, bw - 30, 8);
  }
}
function beams(g, n = 4, col = '#4A2E1E') { for (let k = 0; k < n; k++) { const y = 40 + k * 70; g.fillStyle = col; g.beginPath(); g.rect(-20, y, SIZE.w + 40, 34); g.fill(); inkG(g, 6); } }
function sky(g, h, top = '#5FA8E6', bot = '#BFE4F7') { const sk = g.createLinearGradient(0, 0, 0, h); sk.addColorStop(0, top); sk.addColorStop(1, bot); g.fillStyle = sk; g.fillRect(0, 0, SIZE.w, SIZE.h); }
function bgCloud(g, x, y, s) { g.save(); g.translate(x, y); g.scale(s, s); g.beginPath(); circ(g, -70, 10, 50); circ(g, 0, -20, 70); circ(g, 70, 10, 50); circ(g, 0, 25, 50); g.lineWidth = 12; g.strokeStyle = PAL.line; g.stroke(); g.fillStyle = '#fff'; g.fill(); g.restore(); }
function shelfJars(g, y, seed, cols = ['#5AA86A', '#C9584A', '#5A7AC9', '#D8B04A', '#9A5AC9']) {
  g.fillStyle = '#6B4630'; g.fillRect(0, y + 150, SIZE.w, 34); g.beginPath(); g.rect(0, y + 150, SIZE.w, 34); inkG(g, 6);
  const r = rng(seed); for (let x = 30; x < SIZE.w - 40; x += 70 + r() * 40) { const h = 70 + r() * 70, w = 40 + r() * 30; g.fillStyle = cols[Math.floor(r() * cols.length)]; g.beginPath(); g.roundRect(x, y + 150 - h, w, h, 12); g.fill(); inkG(g, 5); g.fillStyle = 'rgba(255,255,255,.4)'; g.fillRect(x + 8, y + 160 - h, 8, h - 30); g.fillStyle = '#A8743E'; g.fillRect(x + w / 2 - 9, y + 136 - h, 18, 16); }
}
function bookRow(g, y, seed) {
  g.fillStyle = '#5A3A26'; g.fillRect(0, y + 150, SIZE.w, 26); const r = rng(seed);
  for (let x = 10; x < SIZE.w; x += 34 + r() * 22) { const h = 100 + r() * 46, w = 28 + r() * 18; g.fillStyle = ['#7A2A2A', '#2A4A6A', '#5A6A2A', '#8A6A2A', '#4A2A5A'][Math.floor(r() * 5)]; g.fillRect(x, y + 150 - h, w, h); g.strokeStyle = PAL.line; g.lineWidth = 4; g.strokeRect(x, y + 150 - h, w, h); g.fillStyle = 'rgba(255,220,150,.35)'; g.fillRect(x, y + 175 - h, w, 6); }
}
function archWindow(g, x, y, w, h, glass = ['#F7D488', '#F2A25A'], stained = false) {
  g.save(); g.beginPath(); g.moveTo(x, y + h); g.lineTo(x, y + w / 2); g.arc(x + w / 2, y + w / 2, w / 2, Math.PI, 0); g.lineTo(x + w, y + h); g.closePath();
  const sk = g.createLinearGradient(0, y, 0, y + h); sk.addColorStop(0, glass[0]); sk.addColorStop(1, glass[1]); g.fillStyle = sk; g.fill(); g.save(); g.clip();
  if (stained) { const cols = ['#C8323E', '#2F7ED8', '#F4C64A', '#2FA35A', '#9A5AC9']; const R = rng(5); for (let yy = y; yy < y + h; yy += 60) for (let xx = x; xx < x + w; xx += 60) { g.fillStyle = cols[Math.floor(R() * 5)]; g.globalAlpha = 0.75; g.fillRect(xx + 3, yy + 3, 54, 54); } g.globalAlpha = 1; }
  g.strokeStyle = PAL.line; g.lineWidth = 8; g.beginPath(); g.moveTo(x + w / 2, y); g.lineTo(x + w / 2, y + h); g.moveTo(x, y + h * 0.55); g.lineTo(x + w, y + h * 0.55); g.stroke(); g.restore();
  g.beginPath(); g.moveTo(x, y + h); g.lineTo(x, y + w / 2); g.arc(x + w / 2, y + w / 2, w / 2, Math.PI, 0); g.lineTo(x + w, y + h); g.closePath(); inkG(g, 10); g.restore();
}
function lightBeam(g, x0, x1, x2, x3, y1, a = 0.18, col = '#FFE2A8') { g.save(); g.globalAlpha = a; g.fillStyle = col; g.beginPath(); g.moveTo(x0, 0); g.lineTo(x1, 0); g.lineTo(x3, y1); g.lineTo(x2, y1); g.fill(); g.restore(); }
function darkEdges(g, a = 0.45) { const gr = g.createRadialGradient(SIZE.w / 2, SIZE.h * 0.45, SIZE.h * 0.22, SIZE.w / 2, SIZE.h * 0.5, SIZE.h * 0.78); gr.addColorStop(0, 'rgba(0,0,0,0)'); gr.addColorStop(1, `rgba(10,4,12,${a})`); g.fillStyle = gr; g.fillRect(0, 0, SIZE.w, SIZE.h); }

export const SETS = {
  throne(g, o, H) {
    damask(g, 0, 0, SIZE.w, H, o.wall || '#7E2A30', o.wallLine || '#C76A5E', 130);
    lightBeam(g, 300, 780, 100, 980, H);
    for (const x of [-30, 880]) goldPillar(g, x, 0, 230, H);
    for (const x of [290, 790]) { g.save(); g.translate(x, 120); P.banner(g, { lw: 7, fill: o.banner || PAL.royal, emblem: o.emblem || 'fleur', k: (H - 520) / 520 * 0.55 + 0.2 }, 0); g.restore(); }
    if (o.angle === 'low') beams(g, 3, '#5A2A1E');
    wainscot(g, H - 250, 250);
    woodFloor(g, H, SIZE.h - H + 10, '#7A4A2E', '#5A331F', o.angle === 'high' ? 160 : 260);
    g.fillStyle = '#9A1F2C'; g.beginPath(); g.moveTo(380, H); g.lineTo(700, H); g.lineTo(980, 1930); g.lineTo(100, 1930); g.closePath(); g.fill(); inkG(g);
    g.strokeStyle = '#E2B443'; g.lineWidth = 10; g.beginPath(); g.moveTo(405, H); g.lineTo(150, 1930); g.moveTo(675, H); g.lineTo(930, 1930); g.stroke();
  },
  hall(g, o, H) { // great hall / feast hall: stone, tapestries, long table
    stoneWall(g, 0, 0, SIZE.w, H, o.wall || '#A08E78', 13, 170, 90);
    for (const x of [140, 940]) { g.save(); g.translate(x, 160); P.torch(g, { lw: 7 }, 0); g.restore(); }
    for (const x of [380, 700]) { g.save(); g.translate(x, 80); P.banner(g, { lw: 7, fill: o.banner || '#2F6E4A', emblem: o.emblem || 'star' }, 0); g.restore(); }
    if (o.angle === 'low') beams(g, 4);
    stoneFloor(g, H, SIZE.h - H + 10, '#8A7A68', 6);
  },
  kitchen(g, o, H) {
    stoneWall(g, 0, 0, SIZE.w, H, o.wall || '#9A8A7A', 5, 160, 86);
    g.fillStyle = '#3A2A24'; g.beginPath(); g.moveTo(640, H); g.lineTo(640, H - 540); g.quadraticCurveTo(840, H - 680, 1040, H - 540); g.lineTo(1040, H); g.fill(); inkG(g, 8);
    const fg = g.createRadialGradient(840, H - 120, 20, 840, H - 120, 300); fg.addColorStop(0, 'rgba(255,200,80,.95)'); fg.addColorStop(0.4, 'rgba(255,110,30,.7)'); fg.addColorStop(1, 'rgba(255,80,20,0)'); g.fillStyle = fg; g.fillRect(560, H - 440, 560, 460);
    for (const [x, r] of [[140, 70], [300, 54], [460, 62]]) { g.strokeStyle = PAL.line; g.lineWidth = 5; g.beginPath(); g.moveTo(x, 300); g.lineTo(x, 420); g.stroke(); g.fillStyle = '#C87A3E'; g.beginPath(); g.arc(x, 420 + r, r, Math.PI, 0); g.lineTo(x - r, 420 + r); g.closePath(); g.fill(); inkG(g, 6); g.fillStyle = 'rgba(255,230,180,.45)'; g.fillRect(x - r * 0.6, 430 + r * 0.3, 12, r * 0.5); }
    g.fillStyle = '#5A3A24'; g.fillRect(0, 290, 600, 22); g.beginPath(); g.rect(0, 290, 600, 22); inkG(g, 6);
    for (const x of [60, 160, 260, 360, 460]) { g.beginPath(); oval(g, x, 690, 40, 40); g.fillStyle = '#E8E2D6'; g.fill(); inkG(g, 5); g.beginPath(); oval(g, x, 690, 24, 24); g.strokeStyle = '#3E6FB8'; g.lineWidth = 5; g.stroke(); }
    g.fillStyle = '#5A3A24'; g.fillRect(0, 740, 560, 20); g.beginPath(); g.rect(0, 740, 560, 20); inkG(g, 6);
    woodFloor(g, H, SIZE.h - H + 10, '#6A4A34', '#4A3022');
  },
  dungeon(g, o, H) {
    stoneWall(g, 0, 0, SIZE.w, H, o.wall || '#5D5866', 21, 170, 92);
    const sk = g.createLinearGradient(0, 260, 0, 560); sk.addColorStop(0, '#F2A25A'); sk.addColorStop(1, '#F7D488'); g.fillStyle = sk; g.beginPath(); g.roundRect(150, 250, 280, 300, 20); g.fill(); inkG(g, 9);
    g.fillStyle = '#3A2F36'; for (let x = 190; x < 430; x += 60) g.fillRect(x, 250, 14, 300);
    for (const x of [760, 900]) { g.strokeStyle = '#4A4E58'; g.lineWidth = 10; g.setLineDash([22, 10]); g.beginPath(); g.moveTo(x, 300); g.quadraticCurveTo(x + 40, 600, x + 10, 760); g.stroke(); g.setLineDash([]); g.beginPath(); oval(g, x + 10, 780, 30, 20); stroke(g, 10, '#4A4E58'); }
    g.save(); g.translate(560, 420); P.torch(g, { lw: 7 }, 0); g.restore();
    g.fillStyle = '#3A3040'; g.fillRect(0, H, SIZE.w, SIZE.h - H + 10); g.beginPath(); g.moveTo(0, H); g.lineTo(SIZE.w, H); inkG(g);
    const r = rng(5); g.fillStyle = '#D8C070'; for (let k = 0; k < 60; k++) { g.save(); g.translate(r() * SIZE.w, H + 20 + r() * (SIZE.h - H)); g.rotate((r() - 0.5) * 1.2); g.fillRect(-13, -2, 26, 4); g.restore(); }
    darkEdges(g, 0.55);
  },
  library(g, o, H) {
    g.fillStyle = '#3C2A22'; g.fillRect(0, 0, SIZE.w, SIZE.h);
    for (let row = 0; row * 190 + 230 < H; row++) bookRow(g, 80 + row * 190, row * 3 + (o.seed || 1));
    archWindow(g, 400, 160, 280, 460, ['#CFE8FF', '#8AB8E6']); lightBeam(g, 400, 680, 300, 900, H, 0.16, '#FFF2C8');
    woodFloor(g, H, SIZE.h - H + 10, '#6A4A34', '#4A3022');
    g.fillStyle = '#7A2A3A'; g.beginPath(); oval(g, SIZE.w / 2, H + (SIZE.h - H) * 0.45, 420, (SIZE.h - H) * 0.32); g.fill(); inkG(g, 6); g.strokeStyle = PAL.gold; g.lineWidth = 8; g.beginPath(); oval(g, SIZE.w / 2, H + (SIZE.h - H) * 0.45, 380, (SIZE.h - H) * 0.26); g.stroke();
    darkEdges(g, 0.5);
  },
  apothecary(g, o, H) {
    g.fillStyle = '#4A3226'; g.fillRect(0, 0, SIZE.w, SIZE.h);
    for (let row = 0; row * 230 + 300 < H; row++) shelfJars(g, 140 + row * 230, row + 4 + (o.seed || 0));
    for (const x of [120, 360, 600, 840]) { g.strokeStyle = '#5A8A3A'; g.lineWidth = 6; for (let k = 0; k < 5; k++) { g.beginPath(); g.moveTo(x, 40); g.quadraticCurveTo(x + (k - 2) * 14, 90, x + (k - 2) * 22, 140); g.stroke(); } }
    g.fillStyle = '#6B4630'; g.fillRect(0, H - 160, SIZE.w, 160); g.beginPath(); g.rect(0, H - 160, SIZE.w, 160); inkG(g, 7); g.fillStyle = '#8A5A36'; g.fillRect(0, H - 180, SIZE.w, 30); g.beginPath(); g.rect(0, H - 180, SIZE.w, 30); inkG(g, 6);
    woodFloor(g, H, SIZE.h - H + 10, '#5A3A26', '#3A2418');
    const gr = g.createRadialGradient(SIZE.w / 2, 800, 100, SIZE.w / 2, 900, 1300); gr.addColorStop(0, 'rgba(255,190,120,.25)'); gr.addColorStop(1, 'rgba(0,0,0,.5)'); g.fillStyle = gr; g.fillRect(0, 0, SIZE.w, SIZE.h);
  },
  market(g, o, H) {
    sky(g, H - 400, '#6DB2EA', '#D6EEF9'); bgCloud(g, 260, 240, 1.1); bgCloud(g, 820, 340, 0.8);
    stoneWall(g, 0, H - 700, SIZE.w, 700, o.wall || '#B8A58A', 9, 170, 90);
    g.strokeStyle = PAL.line; g.lineWidth = 4; g.beginPath(); g.moveTo(-20, H - 760); g.quadraticCurveTo(540, H - 600, 1100, H - 760); g.stroke();
    const cols = ['#C8323E', '#F4C64A', '#2F7ED8', '#2FA35A']; for (let k = 0; k < 14; k++) { const x = -20 + k * 82, y = H - 760 + Math.sin((k / 13) * Math.PI) * 120; g.fillStyle = cols[k % 4]; g.beginPath(); g.moveTo(x, y); g.lineTo(x + 50, y + 4); g.lineTo(x + 25, y + 60); g.closePath(); g.fill(); inkG(g, 4); }
    stoneFloor(g, H, SIZE.h - H + 10, '#9A8A70', 9);
  },
  field(g, o, H) {
    sky(g, H - 300); bgCloud(g, 220, 300, 1); bgCloud(g, 840, 200, 0.75);
    g.fillStyle = '#9FB4CF'; g.fillRect(760, H - 640, 220, 200); for (const x of [740, 900]) g.fillRect(x, H - 710, 90, 270); g.beginPath(); g.rect(760, H - 640, 220, 200); inkG(g, 5);
    for (const x of [740, 900]) { g.beginPath(); g.moveTo(x - 10, H - 710); g.lineTo(x + 45, H - 790); g.lineTo(x + 100, H - 710); g.closePath(); g.fillStyle = '#5A6FA0'; g.fill(); inkG(g, 5); g.beginPath(); g.rect(x, H - 710, 90, 270); inkG(g, 5); }
    g.fillStyle = '#7FBF5A'; g.beginPath(); g.moveTo(0, H - 420); g.quadraticCurveTo(300, H - 540, 620, H - 440); g.quadraticCurveTo(880, H - 370, SIZE.w, H - 480); g.lineTo(SIZE.w, SIZE.h); g.lineTo(0, SIZE.h); g.fill(); inkG(g);
    g.fillStyle = '#5E9E40'; g.beginPath(); g.moveTo(0, H - 200); g.quadraticCurveTo(500, H - 320, SIZE.w, H - 220); g.lineTo(SIZE.w, SIZE.h); g.lineTo(0, SIZE.h); g.fill(); inkG(g);
    for (let x = 0; x < SIZE.w; x += 150) { g.fillStyle = '#C8A06A'; g.beginPath(); g.rect(x, H - 330, 18, 120); g.fill(); inkG(g, 5); } g.fillStyle = '#C8A06A'; for (const yy of [H - 310, H - 260]) { g.beginPath(); g.rect(0, yy, SIZE.w, 14); g.fill(); inkG(g, 4); }
    const r = rng(11); g.strokeStyle = 'rgba(40,80,20,.45)'; g.lineWidth = 4; for (let k = 0; k < 300; k++) { const x = r() * SIZE.w, y = H - 180 + r() * (SIZE.h - H + 180); g.beginPath(); g.moveTo(x, y); g.lineTo(x + (r() - 0.5) * 14, y - 18 - r() * 16); g.stroke(); }
    for (let k = 0; k < 16; k++) { const x = r() * SIZE.w, y = H - 100 + r() * (SIZE.h - H + 100); g.fillStyle = ['#FFFFFF', '#FFE066', '#F29AB2'][k % 3]; g.beginPath(); circ(g, x, y, 8); g.fill(); }
  },
  night(g, o, H) {
    sky(g, H, '#1A1A3A', '#4A4A7A');
    const r = rng(3); g.fillStyle = '#fff'; for (let k = 0; k < 80; k++) { g.globalAlpha = 0.4 + r() * 0.6; g.beginPath(); g.arc(r() * SIZE.w, r() * (H - 300), 1.5 + r() * 2.5, 0, 7); g.fill(); } g.globalAlpha = 1;
    g.fillStyle = '#F6EFC8'; g.beginPath(); g.arc(800, 360, 110, 0, 7); g.fill(); inkG(g); g.fillStyle = 'rgba(0,0,0,.08)'; g.beginPath(); g.arc(770, 340, 26, 0, 7); g.arc(840, 400, 18, 0, 7); g.fill();
    g.fillStyle = '#2E3A2E'; g.beginPath(); g.moveTo(0, H - 150); g.quadraticCurveTo(540, H - 250, SIZE.w, H - 150); g.lineTo(SIZE.w, SIZE.h); g.lineTo(0, SIZE.h); g.fill(); inkG(g);
    if (o.graves) for (const [x, s] of [[140, 0.5], [960, 0.45]]) { g.fillStyle = '#5A5A6A'; g.beginPath(); g.roundRect(x - 120 * s, H - 220 * s - 150, 240 * s, 220 * s, [60 * s, 60 * s, 0, 0]); g.fill(); inkG(g, 5); }
  },
  chapel(g, o, H) {
    g.fillStyle = '#C8BBA8'; g.fillRect(0, 0, SIZE.w, SIZE.h);
    stoneWall(g, 0, 0, SIZE.w, H, o.wall || '#C8BBA8', 31, 200, 100);
    archWindow(g, 380, 120, 320, 620, ['#FFF2C8', '#F7D488'], true); lightBeam(g, 380, 700, 200, 980, H, 0.2, '#FFF2C8');
    for (const x of [60, 860]) { g.fillStyle = '#B0A28C'; g.beginPath(); g.rect(x, 0, 160, H); g.fill(); inkG(g); }
    g.save(); g.translate(540, H - 60); P.candle(g, { lw: 7, stand: false }, 0); g.restore();
    stoneFloor(g, H, SIZE.h - H + 10, '#A89A86', 12);
    g.fillStyle = '#7A1F2C'; g.beginPath(); g.moveTo(420, H); g.lineTo(660, H); g.lineTo(860, 1930); g.lineTo(220, 1930); g.closePath(); g.fill(); inkG(g);
  },
  tent(g, o, H) { // army camp / tent interior: striped canvas, map table glow
    const c1 = o.wall || '#E8D8B8', c2 = o.stripe || '#C8323E';
    g.fillStyle = c1; g.fillRect(0, 0, SIZE.w, SIZE.h);
    for (let k = -6; k < 12; k += 2) { g.fillStyle = c2; g.beginPath(); g.moveTo(SIZE.w / 2, -200); g.lineTo(SIZE.w / 2 + k * 120, H); g.lineTo(SIZE.w / 2 + (k + 1) * 120, H); g.closePath(); g.fill(); }
    g.strokeStyle = PAL.line; g.lineWidth = 5; for (let k = -6; k < 13; k++) { g.beginPath(); g.moveTo(SIZE.w / 2, -200); g.lineTo(SIZE.w / 2 + k * 120, H); g.stroke(); }
    g.save(); g.translate(170, 500); P.torch(g, { lw: 7 }, 0); g.restore();
    g.fillStyle = '#7A6A4A'; g.fillRect(0, H, SIZE.w, SIZE.h - H + 10); g.beginPath(); g.moveTo(0, H); g.lineTo(SIZE.w, H); inkG(g);
    const r = rng(8); g.strokeStyle = 'rgba(40,30,10,.35)'; g.lineWidth = 4; for (let k = 0; k < 140; k++) { const x = r() * SIZE.w, y = H + r() * (SIZE.h - H); g.beginPath(); g.moveTo(x, y); g.lineTo(x + 14, y - 6); g.stroke(); }
    darkEdges(g, 0.35);
  },
};
export function set(ctx, name, o = {}) {
  const fn = SETS[name]; if (!fn) return false;
  const angle = o.angle || 'eye', H = o.horizon ?? HORIZON[angle] ?? 1400;
  cached(ctx, 'set:' + name + JSON.stringify({ ...o, angle }), 0, 0, SIZE.w, SIZE.h, (g) => { fn(g, { ...o, angle }, H); }, o.blur ?? 1.6);
  return true;
}
export function vignette(ctx, amt = 0.45) {
  const g = ctx.createRadialGradient(SIZE.w / 2, SIZE.h * 0.45, SIZE.w * 0.35, SIZE.w / 2, SIZE.h * 0.45, SIZE.h * 0.75);
  g.addColorStop(0, 'rgba(10,5,4,0)'); g.addColorStop(1, `rgba(10,5,4,${amt})`); ctx.fillStyle = g; ctx.fillRect(-60, -60, SIZE.w + 120, SIZE.h + 120);
}
// hero backdrop: two-tone rays slowly turning (reveals, "behold" moments)
export function raysBg(ctx, t = 0, { c1 = '#3A2340', c2 = '#4A2E52', n = 22, spin = 0.12, cx = SIZE.w / 2, cy = SIZE.h * 0.42 } = {}) {
  ctx.fillStyle = c1; ctx.fillRect(-60, -60, SIZE.w + 120, SIZE.h + 120);
  ctx.save(); ctx.translate(cx, cy); ctx.rotate(t * spin);
  for (let k = 0; k < n; k += 2) { ctx.fillStyle = c2; ctx.beginPath(); ctx.moveTo(0, 0); ctx.arc(0, 0, 2600, (k * Math.PI * 2) / n, ((k + 1) * Math.PI * 2) / n); ctx.closePath(); ctx.fill(); }
  ctx.restore(); vignette(ctx, 0.5);
}
export function darkBg(ctx, { c1 = '#3A2340', c2 = '#120A16' } = {}) { const g = ctx.createRadialGradient(SIZE.w / 2, SIZE.h * 0.42, 50, SIZE.w / 2, SIZE.h * 0.45, SIZE.h * 0.75); g.addColorStop(0, c1); g.addColorStop(1, c2); ctx.fillStyle = g; ctx.fillRect(-60, -60, SIZE.w + 120, SIZE.h + 120); }
export function blackStage(ctx, { lift = 0.22 } = {}) { ctx.fillStyle = PAL.black; ctx.fillRect(-60, -60, SIZE.w + 120, SIZE.h + 120); glow(ctx, SIZE.w / 2, SIZE.h * 0.45, SIZE.w * 0.8, '#3C1E18', lift); vignette(ctx, 0.5); }
export function creamSwirl(ctx, t = 0, { cx = SIZE.w / 2, cy = SIZE.h * 0.42, spin = 0.15, base = '#EFE2C4', arms = 8 } = {}) {
  ctx.fillStyle = base; ctx.fillRect(-60, -60, SIZE.w + 120, SIZE.h + 120);
  ctx.save(); ctx.translate(cx, cy); ctx.rotate(t * spin);
  for (let i = 0; i < arms; i++) {
    ctx.fillStyle = rgba(i % 2 ? lighter(base, 0.45) : darker(base, 0.07), 0.8); ctx.beginPath(); ctx.moveTo(0, 0);
    for (let j = 0; j <= 40; j++) { const k = j / 40, a = (i / arms) * Math.PI * 2 + k * 2.2, rr = k * 1500; ctx.lineTo(Math.cos(a) * rr, Math.sin(a) * rr); }
    for (let j = 40; j >= 0; j--) { const k = j / 40, a = ((i + 0.5) / arms) * Math.PI * 2 + k * 2.2, rr = k * 1500; ctx.lineTo(Math.cos(a) * rr, Math.sin(a) * rr); }
    ctx.closePath(); ctx.fill();
  }
  ctx.restore(); vignette(ctx, 0.25);
}
export function navyLightning(ctx, t = 0, { seed = 5, rate = 8, base = PAL.navy, colors = ['#B26BFF', '#5FE3FF'] } = {}) {
  const g = ctx.createLinearGradient(0, 0, 0, SIZE.h); g.addColorStop(0, base); g.addColorStop(1, lighter(base, 0.15));
  ctx.fillStyle = g; ctx.fillRect(-60, -60, SIZE.w + 120, SIZE.h + 120);
  const step = Math.floor(t * rate);
  for (let i = 0; i < 4; i++) {
    const R = rng(seed * 131 + i * 17 + step * 7919); let px = R() * SIZE.w, py = -20; const pts = [[px, py]];
    while (py < SIZE.h * 0.75) { py += 60 + R() * 90; px += (R() - 0.5) * 220; pts.push([px, py]); }
    const col = colors[i % colors.length]; ctx.save(); ctx.lineJoin = 'round'; ctx.lineCap = 'round';
    for (const [lwid, style] of [[34, rgba(col, 0.25)], [16, rgba(col, 0.7)], [5, 'rgba(255,255,255,0.95)']]) { ctx.beginPath(); pts.forEach(([a, b], j) => (j ? ctx.lineTo(a, b) : ctx.moveTo(a, b))); ctx.lineWidth = lwid; ctx.strokeStyle = style; ctx.stroke(); }
    ctx.restore();
  }
  vignette(ctx, 0.4);
}
export function speedBeams(ctx, t = 0, { cx = SIZE.w / 2, cy = SIZE.h * 0.42, seed = 2, rate = 15, base = '#2E4C8A', colors = ['#FFFFFF', '#A9CBFF'], n = 56 } = {}) {
  ctx.fillStyle = base; ctx.fillRect(-60, -60, SIZE.w + 120, SIZE.h + 120);
  const R = rng(seed * 977 + Math.floor(t * rate) * 31); ctx.save(); ctx.translate(cx, cy);
  for (let i = 0; i < n; i++) { const a = (i / n) * Math.PI * 2 + (R() - 0.5) * 0.08, wd = 0.006 + R() * 0.03, far = 2400; ctx.fillStyle = rgba(colors[i % colors.length], 0.55 + R() * 0.4); ctx.beginPath(); ctx.moveTo(Math.cos(a) * 120, Math.sin(a) * 120); ctx.lineTo(Math.cos(a - wd) * far, Math.sin(a - wd) * far); ctx.lineTo(Math.cos(a + wd) * far, Math.sin(a + wd) * far); ctx.closePath(); ctx.fill(); }
  const g = ctx.createRadialGradient(0, 0, 0, 0, 0, 420); g.addColorStop(0, base); g.addColorStop(1, rgba(base, 0)); ctx.fillStyle = g; ctx.fillRect(-420, -420, 840, 840); ctx.restore();
}
// v1 room is kept as an alias of the throne-room set so old story files still render (in the v2 look)
export function room(ctx, o = {}) { set(ctx, 'throne', { wall: o.wall, angle: o.angle }); }
export function drawBackground(ctx, bg = {}, t = 0) {
  const type = bg.type || 'throne';
  if (type === 'set') { set(ctx, bg.name || 'throne', bg); return; }
  if (SETS[type]) { set(ctx, type, bg); return; }
  if (type === 'room') room(ctx, bg);
  else if (type === 'rays') raysBg(ctx, t, bg);
  else if (type === 'dark') darkBg(ctx, bg);
  else if (type === 'black') blackStage(ctx, bg);
  else if (type === 'swirl') creamSwirl(ctx, t, bg);
  else if (type === 'lightning') navyLightning(ctx, t, bg);
  else if (type === 'beams') speedBeams(ctx, t, bg);
  else { ctx.fillStyle = bg.color || PAL.black; ctx.fillRect(-60, -60, SIZE.w + 120, SIZE.h + 120); }
}

// ---------- camera and transitions ----------
// push / drift over a shot, plus punch zooms and shakes on hit times (seconds from the shot start).
// depth < 1 for far layers, > 1 for foreground (parallax). tilt = dutch angle in radians (sparingly).
export function camera(ctx, { t, start, end, push = 0.05, focus = [SIZE.w / 2, SIZE.h * 0.45], drift = [0, 0], depth = 1, punch: hits = [], shake = [], tilt = 0, zoom = 1 } = {}, fn) {
  const lt = t - start, k = easeInOut(seg(t, start, end));
  const sc = (zoom + push * k + punch(lt, hits)) * (1 + (depth - 1) * 0.05);
  const sh = shakeAt(lt, shake), sx = sh ? Math.sin(t * 91) * sh : 0, sy = sh ? Math.cos(t * 77) * sh : 0;
  ctx.save();
  ctx.translate(focus[0] + drift[0] * k * depth + sx * depth, focus[1] + drift[1] * k * depth + sy * depth);
  if (tilt) ctx.rotate(tilt);
  ctx.scale(sc, sc); ctx.translate(-focus[0], -focus[1]);
  fn(ctx); ctx.restore();
}
export function spinBlur(ctx, sceneFn, k) {
  const cv = renderLayer(ctx, sceneFn), w = cv.width, h = cv.height, n = 7, maxA = 0.6 * easeIn(k);
  ctx.save(); ctx.setTransform(1, 0, 0, 1, 0, 0); ctx.drawImage(cv, 0, 0);
  for (let j = 1; j <= n; j++) { ctx.globalAlpha = 0.24; ctx.setTransform(1, 0, 0, 1, w / 2, h / 2); ctx.rotate((maxA * j) / n); ctx.drawImage(cv, -w / 2, -h / 2); }
  ctx.restore(); releaseLayer(cv);
}
export function doorsWipe(ctx, k, { color = '#5A331F' } = {}) {
  const e = easeIn(clamp(k)), half = SIZE.w / 2;
  for (const side of [-1, 1]) {
    const x0 = side < 0 ? -half + half * e : SIZE.w - half * e;
    cel(ctx, (c) => c.rect(x0, -20, half + 6, SIZE.h + 40), color, { off: [side * 14, 0], lw: 10 });
    for (const yy of [260, 860, 1460]) ink(ctx, (p) => p.rect(x0 + 60, yy, half - 120, 420), lighter(color, 0.08), { lw: 6 });
  }
}

// ---------- captions ----------
export function parseWords(json) {
  let list = json;
  if (list && !Array.isArray(list)) list = list.words || list.wt || (list.segments ? list.segments.flatMap((s) => s.words || []) : []);
  return (list || []).map((x) => {
    if (Array.isArray(x)) return { w: String(x[0]).trim(), s: +x[1], e: +x[2] };
    return { w: String(x.word ?? x.text ?? x.w ?? '').trim(), s: +(x.start ?? x.s), e: +(x.end ?? x.e), red: !!x.red, big: !!x.big };
  }).filter((x) => x.w && Number.isFinite(x.s) && Number.isFinite(x.e)).sort((a, b) => a.s - b.s);
}
const bare = (w) => w.toUpperCase().replace(/[^A-Z0-9']/g, '');
export function captionPages(words, ctx, o = {}) {
  const { maxW = 760, maxWords = 6, gap = 0.32, size = 58, family = 'sans-serif', red = [], big = [], hold = 0.35, bigScale = 1.35 } = o;
  const R = new Set(red.map(bare)), B = new Set(big.map(bare)), space = size * 0.28;
  const toks = words.map((x) => ({ ...x, text: x.w.toUpperCase(), red: x.red || R.has(bare(x.w)), big: x.big || B.has(bare(x.w)) }));
  const groups = []; let cur = [];
  toks.forEach((tk, i) => { const prev = toks[i - 1]; if (cur.length && (cur.length >= maxWords || tk.s - prev.e > gap || /[.?!]$/.test(prev.text))) { groups.push(cur); cur = []; } cur.push(tk); });
  if (cur.length) groups.push(cur);
  const measure = (tk) => { ctx.font = `900 ${size * (tk.big ? bigScale : 1)}px ${family}`; return ctx.measureText(tk.text).width; };
  const pages = [];
  for (const g of groups) {
    let lines = [[]], lw = 0;
    for (const tk of g) {
      const wd = measure(tk);
      if (lines[lines.length - 1].length && lw + space + wd > maxW) { if (lines.length === 2) { pages.push({ lines }); lines = [[]]; lw = 0; } else { lines.push([]); lw = 0; } }
      lines[lines.length - 1].push({ ...tk, width: wd }); lw += (lw ? space : 0) + wd;
    }
    pages.push({ lines });
  }
  for (const p of pages) {
    for (const ln of p.lines) {
      const tot = ln.reduce((a, tk) => a + tk.width, 0) + space * (ln.length - 1);
      let x = SIZE.w / 2 - tot / 2;
      // the pop may grow a word only into the gap beside it, never over a neighbour (v1 bug: peak 1.4 overlapped)
      for (const tk of ln) { tk.cx = x + tk.width / 2; tk.maxK = 1 + (1.7 * space) / tk.width; x += tk.width + space; }
    }
    const all = p.lines.flat(); p.start = all[0].s; p.lastEnd = all[all.length - 1].e;
  }
  pages.forEach((p, i) => { const nx = pages[i + 1]; p.end = !nx ? p.lastEnd + 0.5 : nx.start - p.lastEnd <= 0.6 ? nx.start : p.lastEnd + hold; });
  return pages;
}
export function drawCaptions(ctx, pages, t, o = {}) {
  const { y = 1340, size = 58, family = 'sans-serif', outline = 4.5, lineGap = 1.2, color = '#FFFFFF', redColor = PAL.red, bigScale = 1.35, pop = 0.15, peak = 1.4 } = o;
  const pg = pages.find((p) => t >= p.start && t < p.end);
  if (!pg) return;
  const m = ctx.getTransform(), dev = Math.hypot(m.a, m.b);
  const lh = size * lineGap, y0 = y - ((pg.lines.length - 1) * lh) / 2;
  ctx.save(); ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.lineJoin = 'round'; ctx.miterLimit = 2;
  const space = size * 0.28, room = Math.max(0, space - 2 * outline - 2); // visible gap between two outlined words
  pg.lines.forEach((ln, li) => {
    ln.forEach((tk, wi) => {
      if (t < tk.s) return;
      // the pop grows a word only into free space: the left neighbour is always on screen, the right one only once spoken,
      // so the word slides its pivot right instead of growing over a neighbour (v1 bug: peak 1.4 overlapped)
      let k = popScale(t - tk.s, pop, peak);
      const gL = wi > 0 ? room : Infinity, gR = wi < ln.length - 1 && t >= ln[wi + 1].s ? room : Infinity;
      const grow = ((k - 1) * tk.width) / 2;
      let dx = 0;
      if (k > 1) {
        if (grow > gL && grow > gR) { k = 1 + (gL + gR) / tk.width; dx = (gR - gL) / 2; }
        else if (grow > gL) dx = grow - gL;
        else if (grow > gR) dx = gR - grow;
      }
      const fs = size * (tk.big ? bigScale : 1);
      ctx.save(); ctx.translate(tk.cx + dx, y0 + li * lh); ctx.scale(k, k);
      ctx.font = `900 ${fs}px ${family}`;
      ctx.shadowColor = 'rgba(0,0,0,0.55)'; ctx.shadowBlur = 14 * dev * k; ctx.shadowOffsetY = 6 * dev * k;
      ctx.lineWidth = outline * 2; ctx.strokeStyle = '#000000'; ctx.strokeText(tk.text, 0, 0);
      ctx.shadowColor = 'rgba(0,0,0,0)'; ctx.fillStyle = tk.red ? redColor : color; ctx.fillText(tk.text, 0, 0);
      mark(ctx, 'word', [-tk.width / 2 - outline, -fs * 0.42, tk.width / 2 + outline, fs * 0.42], { text: tk.text, line: li });
      ctx.restore();
    });
  });
  ctx.restore();
}

// ---------- story.json interpreter ----------
export function stepAt(v, lt) {
  if (!v) return null;
  if (!Array.isArray(v)) return v.t == null || lt >= v.t ? v : null;
  let out = null;
  for (const s of v) if (lt >= (s.t ?? 0)) out = { ...(out || {}), ...s };
  return out;
}
// move keyframes [{t, x?, y?, dur?}]: eased travel from the previous position; returns where it is and if it is moving
export function moveAt(keys, lt, x0, y0) {
  let x = x0, y = y0, px = x0, py = y0, moving = false;
  for (const k of keys || []) {
    if (lt < k.t) break;
    const dur = k.dur ?? 0.6, e = easeInOut(seg(lt, k.t, k.t + dur)), nx = k.x ?? px, ny = k.y ?? py;
    x = lerp(px, nx, e); y = lerp(py, ny, e); if (lt < k.t + dur) moving = true;
    px = nx; py = ny;
  }
  return { x, y, moving };
}
// prop motion: move (keyframes) fall {t, y, spin, bounce} grow [t0, t1] spin (rad/s) float (px) shake [t, dur]
function propState(p, lt) {
  const q = { ...p };
  if (p.move) { const m = moveAt(p.move, lt, p.x ?? SIZE.w / 2, p.y ?? SIZE.h / 2); q.x = m.x; q.y = m.y; }
  if (p.fall && lt >= p.fall.t) {
    const f = p.fall, dt = lt - f.t, y0 = q.y ?? SIZE.h / 2, y1 = f.y ?? SIZE.h + 300, g = f.g ?? 4200;
    const tLand = Math.sqrt((2 * Math.max(0, y1 - y0)) / g);
    if (dt < tLand) { q.y = y0 + 0.5 * g * dt * dt; q.rot = (p.rot || 0) + (f.spin ?? 6) * dt; q.x = (q.x ?? SIZE.w / 2) + (f.dx ?? 0) * dt; }
    else { const b = dt - tLand, bounce = f.bounce ?? 60; q.y = y1 - Math.max(0, Math.sin(b * 14) * bounce * Math.exp(-b * 6)); q.rot = (p.rot || 0) + (f.spin ?? 6) * tLand; q.x = (q.x ?? SIZE.w / 2) + (f.dx ?? 0) * tLand; }
  }
  if (p.grow) q.k = easeOut(seg(lt, p.grow[0], p.grow[1]));
  if (p.spin) q.rot = (q.rot || 0) + p.spin * lt;
  if (p.float) q.y = (q.y ?? SIZE.h / 2) + Math.sin(lt * 3 + (p.seed || 0)) * p.float;
  if (p.shake && lt >= p.shake[0] && lt < p.shake[0] + (p.shake[1] ?? 0.4)) q.x = (q.x ?? SIZE.w / 2) + Math.sin(lt * 80) * 10;
  return q;
}
function placed(ctx, p, lt, drawFn) {
  if (p.t0 != null && lt < p.t0) return;
  if (p.t1 != null && lt >= p.t1) return;
  let x = p.x ?? SIZE.w / 2, y = p.y ?? SIZE.h / 2;
  if (p.from) { const k = easeOut(seg(lt, p.t0 ?? 0, (p.t0 ?? 0) + (p.slide ?? 0.3))); x = lerp(p.from[0], x, k); y = lerp(p.from[1], y, k); }
  const k = p.pop === false || p.from ? 1 : bounceIn(lt - (p.t0 ?? -1));
  if (k === 1) { drawFn(x, y); return; }
  ctx.save(); ctx.translate(x, y); ctx.scale(k, k); ctx.translate(-x, -y); drawFn(x, y); ctx.restore();
}
export function charState(story, ch, lt) {
  let st = { ...((story.cast || {})[ch.id] || {}), ...ch };
  delete st.keys;
  for (const key of ch.keys || []) {
    if (lt < key.t) continue;
    if (key.face) for (const f of ['eyes', 'mouth', 'lids', 'brow', 'blush', 'sweat', 'tint']) delete st[f];
    if (key.pose) { delete st.armL; delete st.armR; }
    st = { ...st, ...key };
  }
  return st;
}
// one shot: set (depth 0.6), props, characters, front props (depth 1), blurred foreground (depth 1.3), frame flood, transition
export function drawStory(ctx, story, t) {
  const shots = story.shots || [];
  let shot = shots.find((s) => t >= s.start && t < s.end);
  if (!shot) shot = t < (shots[0]?.start ?? 0) ? shots[0] : shots[shots.length - 1];
  if (!shot) { ctx.fillStyle = PAL.black; ctx.fillRect(0, 0, SIZE.w, SIZE.h); return; }
  const lt = t - shot.start, len = shot.end - shot.start, cam = { t, start: shot.start, end: shot.end, ...(shot.cam || {}) };
  const angle = cam.angle || 'eye', dev = devScale(ctx);
  const scene = (g) => {
    g.fillStyle = PAL.black; g.fillRect(0, 0, SIZE.w, SIZE.h);
    camera(g, { ...cam, depth: 0.6 }, (c) => drawBackground(c, { angle, ...(stepAt(shot.bg, lt) || {}) }, t));
    camera(g, cam, (c) => {
      const drawProps = (front) => { for (const p0 of shot.props || []) { if (!!p0.front !== front) continue; const p = propState(p0, lt); placed(c, p, lt, (x, y) => prop(c, { ...p, x, y }, t)); } };
      drawProps(false);
      for (const ch of shot.chars || []) {
        const st = charState(story, ch, lt);
        const m = moveAt(ch.move, lt, st.x ?? SIZE.w / 2, st.y ?? 1500);
        const walking = m.moving && ch.walk !== false, sc = st.s ?? 1;
        const hop = walking ? -Math.abs(Math.sin(lt * Math.PI * 4)) * 16 * sc : 0;
        const entering = (ch.enter != null && lt < ch.enter + 0.3) || (ch.exit != null && lt > ch.exit - 0.3);
        placed(c, { ...st, x: m.x, y: m.y + hop, t0: ch.enter, t1: ch.exit, pop: ch.enter != null && !ch.from }, lt, (x, y) =>
          character(c, { ...st, x, y, angle, rot: (st.rot || 0) + (walking ? Math.sin(lt * Math.PI * 4) * 0.05 : 0), _moving: m.moving || entering || !!ch.from }, t));
      }
      drawProps(true); // props marked front: true (a hand-off, a stamp, a reveal) draw over the cast
    });
    camera(g, { ...cam, depth: 1.3 }, (c) => {
      for (const p0 of shot.fg || []) {
        const p = propState(p0, lt), b = p.blur ?? 5;
        if (b > 0) c.filter = `blur(${(b * dev).toFixed(1)}px)`;
        placed(c, p, lt, (x, y) => prop(c, { ...p, x, y, fg: true }, t));
        c.filter = 'none';
      }
    });
    const fl = stepAt(shot.flood, lt);
    if (fl && fl.color) floodScreen(g, fl.color, fl.amt ?? 0.55);
    if (shot.vignette !== false) vignette(g, shot.vignette ?? 0.3);
  };
  const tr = shot.transition, dur = tr?.dur ?? 0.3;
  if (tr && lt > len - dur) {
    const k = seg(lt, len - dur, len);
    if (tr.type === 'spin') spinBlur(ctx, scene, k);
    else { scene(ctx); if (tr.type === 'doors') doorsWipe(ctx, k); }
  } else scene(ctx);
}
