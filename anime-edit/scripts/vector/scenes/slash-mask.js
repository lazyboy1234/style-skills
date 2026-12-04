// Example only: matte for --reveal. A diagonal slash opens from nothing into full frame starting at P.at seconds.
const { createTimeline } = anime;
const poly = document.createElementNS('http://www.w3.org/2000/svg', 'polygon'); poly.setAttribute('fill', '#fff'); stage.appendChild(poly);
const s = { w: 0 }, at = (P.at ?? 1.0) * 1000, len = (P.len ?? 0.28) * 1000;
const L = Math.hypot(W, H), nx = H / L, ny = W / L;            // normal to the bottom-left to top-right diagonal
const a = [-0.2 * W, 1.2 * H], b = [1.2 * W, -0.2 * H];
const draw = () => { const k = s.w * L; poly.setAttribute('points', [[a[0] - nx * k, a[1] - ny * k], [b[0] - nx * k, b[1] - ny * k], [b[0] + nx * k, b[1] + ny * k], [a[0] + nx * k, a[1] + ny * k]].map(p => p.join(',')).join(' ')); };
draw();
const tl = createTimeline({ autoplay: false });
tl.add(s, { w: [0, 0.75], duration: len, ease: 'inQuart', onUpdate: draw }, at);
return tl;
