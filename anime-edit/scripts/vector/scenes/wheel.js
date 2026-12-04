// Example only: an 8-spoke wheel draws itself in, then turns one notch (45 deg) on P.hit seconds with a flash ring.
const { createTimeline, svg } = anime;
const NS = 'http://www.w3.org/2000/svg';
const el = (tag, at, parent = stage) => { const e = document.createElementNS(NS, tag); for (const k in at) e.setAttribute(k, at[k]); parent.appendChild(e); return e; };
const cx = P.x ?? W * 0.88, cy = P.y ?? H * 0.17, r = P.r ?? 70, hit = (P.hit ?? 1.0) * 1000;
const g = el('g', { transform: `translate(${cx} ${cy})`, opacity: 0.9 });
const rot = el('g', {}, g);
const arc = q => `M${q} 0 A${q} ${q} 0 1 1 ${-q} 0 A${q} ${q} 0 1 1 ${q} 0`; // circles as paths so draw works
const ring = el('path', { d: arc(r), fill: 'none', stroke: '#f4ead2', 'stroke-width': 5 }, rot);
const hub = el('path', { d: arc(r * 0.22), fill: 'none', stroke: '#f4ead2', 'stroke-width': 4 }, rot);
const spokes = [...Array(8)].map((_, i) => { const a = i * Math.PI / 4; return el('path', { d: `M${Math.cos(a) * r * 0.22} ${Math.sin(a) * r * 0.22} L${Math.cos(a) * r * 1.25} ${Math.sin(a) * r * 1.25}`, stroke: '#f4ead2', 'stroke-width': 6, 'stroke-linecap': 'round' }, rot); });
const flash = el('circle', { r, fill: 'none', stroke: '#ffffff', 'stroke-width': 10, opacity: 0 }, g);
const tl = createTimeline({ autoplay: false });
tl.add(svg.createDrawable([ring, hub, ...spokes]), { draw: ['0 0', '0 1'], duration: Math.max(200, hit - 250), ease: 'outQuad' }, 0)
  .add(rot, { rotate: [0, 45], duration: 260, ease: 'outBack(3)' }, hit)
  .add(flash, { r: [r, r * 3.2], opacity: [0.95, 0], 'stroke-width': [10, 1], duration: 420, ease: 'outCubic' }, hit)
  .add(g, { opacity: [0.9, 0.35], duration: 600, ease: 'inQuad' }, hit + 500);
return tl;
