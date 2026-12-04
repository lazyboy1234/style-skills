// three.js player for bake.py scenes. Z-up world, Blender units (metres). Headless only: driven by render.mjs.
// window.KIT.load(bakeUrl, opts) builds the scene; window.KIT.frame(f) renders frame f and returns a PNG data URL.
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { RectAreaLightUniformsLib } from 'three/addons/lights/RectAreaLightUniformsLib.js';

THREE.Object3D.DEFAULT_UP.set(0, 0, 1);
const FS = (p) => '/fs' + encodeURI(p);
const K = { res: 720, samples: 16, sens: 24, KP: 0.32, KSP: 1, KA: 1, KS: 1, KAMB: 0.3, refl: 1, reflBlur: 2, reflRough: 9, nb: 0.015, gi: 0, giCol: null, fstop: 1.4, rmax: 22, dof: 1, shadows: 1 };
let R, scene, camera, D, rtScene, rtAccum, dofMat, outMat, quad, qscene, qcam;
const texCache = new Map(), gltfCache = new Map(), objs = [], lights = [], rigs = [], floors = [];
const REFL = { tRefl: { value: null }, uTexM: { value: new THREE.Matrix4() }, uOn: { value: 0 } };
let rtRefl, vcam, floorZ = 0;
function reflMat(base) {     // floor material + mirrored-scene sample fed into three's own indirect-specular term (roughness and Fresnel stay physical)
  const m = base.clone();
  m.onBeforeCompile = (sh) => {
    Object.assign(sh.uniforms, REFL);
    sh.vertexShader = 'uniform mat4 uTexM; varying vec4 vReflP;\n' + sh.vertexShader.replace('#include <worldpos_vertex>',
      '#include <worldpos_vertex>\n vReflP = uTexM * (modelMatrix * vec4(transformed, 1.0));');
    sh.fragmentShader = '#define K_LOD0 ' + K.reflBlur.toFixed(2) + '\n#define K_LODR ' + K.reflRough.toFixed(2) + '\nuniform sampler2D tRefl; uniform float uOn; varying vec4 vReflP;\n' + sh.fragmentShader.replace('#include <lights_fragment_maps>',
      `#include <lights_fragment_maps>
      if (uOn > 0.5) { vec2 ruv = vReflP.xy / vReflP.w; float rr = clamp(roughnessFactor, 0.0, 1.0);
        radiance += textureLod(tRefl, ruv, K_LOD0 + rr * K_LODR).rgb * (1.0 - smoothstep(0.45, 0.6, rr)); }`);
  };
  return m;
}
function reflPass() {         // three.js Reflector camera maths, plane z = floorZ, rendered with a clip plane
  const n = new THREE.Vector3(0, 0, 1), P = new THREE.Vector3(camera.position.x, camera.position.y, floorZ), cpos = camera.position.clone();
  const view = P.clone().sub(cpos); if (view.dot(n) > 0) { REFL.uOn.value = 0; return; }
  view.reflect(n).negate().add(P);
  const rot = new THREE.Matrix4().extractRotation(camera.matrixWorld);
  const look = new THREE.Vector3(0, 0, -1).applyMatrix4(rot).add(cpos);
  const tgt = P.clone().sub(look).reflect(n).negate().add(P);
  vcam.position.copy(view); vcam.up.set(0, 1, 0).applyMatrix4(rot).reflect(n); vcam.lookAt(tgt);
  vcam.near = camera.near; vcam.far = camera.far; vcam.updateMatrixWorld(); vcam.projectionMatrix.copy(camera.projectionMatrix);
  REFL.uTexM.value.set(0.5, 0, 0, 0.5, 0, 0.5, 0, 0.5, 0, 0, 0.5, 0.5, 0, 0, 0, 1).multiply(vcam.projectionMatrix).multiply(vcam.matrixWorldInverse);
  for (const f of floors) f.visible = false;
  R.clippingPlanes = [new THREE.Plane(n, -floorZ - 0.001)];
  R.setRenderTarget(rtRefl); R.setClearColor(scene.background, 1); R.clear(); R.render(scene, vcam);
  R.clippingPlanes = []; for (const f of floors) f.visible = visibleAt(f.userData.n, f.userData.f);
  REFL.uOn.value = 1;
}

const texLoader = new THREE.TextureLoader();
function tex(path, srgb = true) {
  const k = path + (srgb ? ':s' : ':l');
  if (!texCache.has(k)) texCache.set(k, new Promise((res, rej) => texLoader.load(FS(path), (t) => {
    t.colorSpace = srgb ? THREE.SRGBColorSpace : THREE.NoColorSpace; t.anisotropy = 8; t.wrapS = t.wrapT = THREE.RepeatWrapping; res(t);
  }, undefined, () => rej(new Error('texture ' + path)))));
  return texCache.get(k);
}
const lin = (c) => new THREE.Color().setRGB(c[0], c[1], c[2], THREE.LinearSRGBColorSpace);

// ---------------------------------------------------------------- materials (Blender Principled equivalents)
async function makeMat(m) {
  const side = THREE.DoubleSide;
  if (m.kind === 'std') {
    const p = { color: lin(m.rgb), roughness: m.rough, metalness: m.metal, side };
    if (m.emit) { p.emissive = lin(m.rgb); p.emissiveIntensity = m.emit; }
    if (m.alpha < 1) { p.transparent = true; p.opacity = m.alpha; }
    const mat = new THREE.MeshStandardMaterial(p);
    if (m.tex) {
      const rep = 1 / m.tile;
      const d = (await tex(m.tex.dir + '/diff.jpg')).clone(); d.repeat.set(rep, rep); d.needsUpdate = true; mat.map = d;
      mat.color = m.tint ? lin(m.tint) : new THREE.Color(1, 1, 1);
      if (m.tex.rough) { const r = (await tex(m.tex.dir + '/rough.jpg', false)).clone(); r.repeat.set(rep, rep); r.needsUpdate = true; mat.roughnessMap = r; mat.roughness = 1; }
      mat.userData.boxuv = true;
    }
    return mat;
  }
  if (m.kind === 'card' || m.kind === 'scr' || m.kind === 'pic') {
    const t = await tex(m.png); t.wrapS = t.wrapT = THREE.ClampToEdgeWrapping; t.needsUpdate = true;
    const mat = new THREE.MeshPhysicalMaterial({ map: t, emissive: new THREE.Color(1, 1, 1), emissiveMap: t, emissiveIntensity: m.emit, roughness: m.rough, side });
    if (m.kind === 'card') { mat.alphaHash = true; mat.specularIntensity = 0.2; mat.userData.cut = t; }
    return mat;
  }
  if (m.kind === 'sign') {
    const mat = new THREE.MeshStandardMaterial({ color: 0xffffff, metalness: m.metal, roughness: m.rough, side });
    if (m.png) mat.map = await tex(m.png);
    return mat;
  }
  if (m.kind === 'sky') {
    const c = document.createElement('canvas'); c.width = 4; c.height = 256; const g = c.getContext('2d'); const img = g.createImageData(4, 256);
    const [top, hor, glow] = [m.grad[0], m.grad[1], m.grad[2] || m.grad[1]].map((x) => x.map((v) => v / 255));
    for (let y = 0; y < 256; y++) {
      const v = 1 - y / 255; const t = Math.pow(Math.min(1, v / 0.75), 0.8); const gg = Math.exp(-(((v - 0.18) / 0.1) ** 2));
      for (let ch = 0; ch < 3; ch++) {
        let col = hor[ch] * (1 - t) + top[ch] * t; col = col * (1 - 0.5 * gg) + glow[ch] * 0.5 * gg;
        for (let x = 0; x < 4; x++) img.data[(y * 4 + x) * 4 + ch] = Math.round(255 * Math.min(1, col));
      }
      for (let x = 0; x < 4; x++) img.data[(y * 4 + x) * 4 + 3] = 255;
    }
    g.putImageData(img, 0, 0); const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace;
    return new THREE.MeshBasicMaterial({ map: t, side });
  }
  if (m.kind === 'blob') {
    const n = 96, c = document.createElement('canvas'); c.width = c.height = n; const g = c.getContext('2d'); const img = g.createImageData(n, n);
    for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
      const r = Math.hypot((x - n / 2 + 0.5) / (n / 2), (y - n / 2 + 0.5) / (n / 2)); const a = Math.pow(Math.max(0, 1 - r), 1.5) * m.a;
      const i = (y * n + x) * 4; img.data[i] = img.data[i + 1] = img.data[i + 2] = Math.round(255 * a); img.data[i + 3] = 255;
    }
    g.putImageData(img, 0, 0); const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.NoColorSpace;
    return new THREE.MeshBasicMaterial({ color: lin([0.012, 0.009, 0.007]), alphaMap: t, transparent: true, depthWrite: false, side });
  }
  throw new Error('material kind ' + m.kind);
}

// ---------------------------------------------------------------- geometry
function boxUV(g) {          // Blender BOX projection on object coordinates (mapping scale 1/tile lives in texture.repeat)
  g = g.index ? g.toNonIndexed() : g; const p = g.attributes.position.array, uv = new Float32Array((p.length / 3) * 2);
  const a = new THREE.Vector3(), b = new THREE.Vector3(), c = new THREE.Vector3();
  for (let i = 0; i < p.length; i += 9) {
    a.fromArray(p, i); b.fromArray(p, i + 3); c.fromArray(p, i + 6); const n = b.clone().sub(a).cross(c.clone().sub(a));
    const ax = Math.abs(n.x), ay = Math.abs(n.y), az = Math.abs(n.z);
    for (let k = 0; k < 3; k++) {
      const x = p[i + k * 3], y = p[i + k * 3 + 1], z = p[i + k * 3 + 2], o = ((i / 3) + k) * 2;
      if (ax >= ay && ax >= az) { uv[o] = n.x < 0 ? -y : y; uv[o + 1] = z; }
      else if (ay >= az) { uv[o] = n.y > 0 ? -x : x; uv[o + 1] = z; }
      else { uv[o] = n.z > 0 ? -y : y; uv[o + 1] = x; }
    }
  }
  g.setAttribute('uv', new THREE.BufferAttribute(uv, 2)); return g;
}
function polyMesh(v, faces, uv) {
  const idx = []; for (const f of faces) for (let k = 1; k + 1 < f.length; k++) idx.push(f[0], f[k], f[k + 1]);
  const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(v, 3));
  if (uv) g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
  g.setIndex(idx); return g;
}
function makeGeo(geo, smooth) {
  let g;
  switch (geo.t) {
    case 'box': g = new THREE.BoxGeometry(geo.s[0], geo.s[1], geo.s[2]); break;
    case 'cyl': g = new THREE.CylinderGeometry(geo.r, geo.r, geo.h, geo.n); g.rotateX(Math.PI / 2); break;
    case 'sph': g = new THREE.SphereGeometry(geo.r, 32, 16); g.rotateX(Math.PI / 2); break;
    case 'torus': g = new THREE.TorusGeometry(geo.R, geo.r, 12, 48); break;
    case 'lathe': g = new THREE.LatheGeometry(geo.p.map(([r, z]) => new THREE.Vector2(Math.max(r, 1e-4), z)), geo.n); g.rotateX(Math.PI / 2); break;
    case 'tube': {
      const cv = new THREE.CatmullRomCurve3(geo.p.map((q) => new THREE.Vector3(...q)), false, 'centripetal');
      g = new THREE.TubeGeometry(cv, Math.max(16, geo.p.length * 12), geo.r, 12, false); break;
    }
    case 'mesh': g = polyMesh(geo.v, geo.f, geo.uv); break;
    default: throw new Error('geo ' + geo.t);
  }
  if (geo.t === 'mesh') { if (smooth) g.computeVertexNormals(); else { g = g.toNonIndexed(); g.computeVertexNormals(); } }
  return g;
}
function cutDepth(mesh, mat) {   // alpha cut-outs cast cut-out shadows (Blender DITHERED)
  const t = mat.userData.cut; if (!t) return;
  mesh.customDepthMaterial = new THREE.MeshDepthMaterial({ depthPacking: THREE.RGBADepthPacking, map: t, alphaTest: 0.5, side: THREE.DoubleSide });
  mesh.customDistanceMaterial = new THREE.MeshDistanceMaterial({ map: t, alphaTest: 0.5, side: THREE.DoubleSide });
}

async function loadGLTF(file) {
  if (!gltfCache.has(file)) gltfCache.set(file, new Promise((res, rej) => new GLTFLoader().load(FS(file), (g) => res(g.scene), undefined, rej)));
  return gltfCache.get(file);
}

// ---------------------------------------------------------------- lights (Blender watts -> three.js units, see RECEIPT-THREE.md)
function addLight(n) {
  const L = n.geo, M4 = new THREE.Matrix4().fromArray(n.m), pos = new THREE.Vector3(), q = new THREE.Quaternion(), s = new THREE.Vector3();
  M4.decompose(pos, q, s); const fwd = new THREE.Vector3(0, 0, -1).applyQuaternion(q); const col = lin(L.rgb);
  let l, soft = 0;
  if (L.type === 'POINT') { l = new THREE.PointLight(col, L.W / (4 * Math.PI) * K.KP, 0, 2); soft = L.size * 0.3; l.shadow.mapSize.set(1024, 1024); }
  else if (L.type === 'SPOT') {
    l = new THREE.SpotLight(col, L.W / (4 * Math.PI) * K.KSP, 0, (L.spot * Math.PI / 180) / 2, L.blend, 2); soft = L.size * 0.3;
    l.target.position.copy(pos).add(fwd); scene.add(l.target); l.shadow.mapSize.set(2048, 2048);
  } else if (L.type === 'AREA') {
    l = new THREE.RectAreaLight(col, L.W / (Math.PI * L.size * L.size) * K.KA, L.size, L.size); l.quaternion.copy(q);
  } else if (L.type === 'SUN') {
    l = new THREE.DirectionalLight(col, L.W * K.KS); const d = new THREE.Vector3(...L.dir);
    l.target.position.copy(pos); scene.add(l.target); pos.add(d.multiplyScalar(30)); soft = 30 * Math.tan((L.angle || 4) * Math.PI / 360);
    const c = l.shadow.camera; c.left = c.bottom = -9; c.right = c.top = 9; c.near = 1; c.far = 80; l.shadow.mapSize.set(4096, 4096);
  }
  l.position.copy(pos);
  if (L.type !== 'AREA' && K.shadows) { l.castShadow = true; l.shadow.bias = -0.0004; l.shadow.normalBias = L.type === 'SUN' ? 0.015 : K.nb; if (L.type !== 'SUN') { l.shadow.camera.near = 0.02; l.shadow.camera.updateProjectionMatrix(); } }
  scene.add(l); lights.push({ l, n, base: pos.clone(), soft });
}

// ---------------------------------------------------------------- 2D rigs (CPU skinning of the bake's bone matrices)
async function buildRig(r) {
  const def = D.rigdefs[r.cid], grp = new THREE.Group(); grp.matrixAutoUpdate = false; scene.add(grp);
  const parts = [];
  for (const m of def.meshes) {
    const nv = m.v.length / 3, g = polyMesh(m.v, m.f, m.uv.length ? m.uv : null);
    let mat;
    if (m.mat.kind === 'card') mat = await makeMat({ kind: 'card', png: m.mat.png, emit: D.art.char_emit, rough: 0.85 });
    else {
      mat = m.mat.cols.map((c) => new THREE.MeshPhysicalMaterial({ color: lin(c.map((v) => Math.pow(v / 255, 2.2))), emissive: lin(c.map((v) => Math.pow(v / 255, 2.2))),
        emissiveIntensity: D.art.char_emit, roughness: 0.85, specularIntensity: 0.2, side: THREE.DoubleSide }));
      const idx = []; const by = mat.map(() => []);
      m.f.forEach((f, i) => { for (let k = 1; k + 1 < f.length; k++) by[m.fmat[i]].push(f[0], f[k], f[k + 1]); });
      let st = 0; by.forEach((b, mi) => { g.addGroup(st, b.length, mi); st += b.length; idx.push(...b); }); g.setIndex(idx);
    }
    const mesh = new THREE.Mesh(g, mat); mesh.castShadow = !!m.shadow; mesh.receiveShadow = true; mesh.frustumCulled = false;
    if (!Array.isArray(mat)) cutDepth(mesh, mat);
    const keys = [];   // per shape key: sparse [index, dx, dy, dz]
    const KEYS = ['blink', 'happy', 'half', 'wide', 'open', 'wide_m', 'oo', 'smile', 'frown', 'grin'];
    for (const kn of KEYS) { const d = m.keys[kn]; keys.push(d ? Object.entries(d).map(([i, v]) => [+i, ...v]) : []); }
    grp.add(mesh); parts.push({ mesh, base: Float32Array.from(m.v), w: m.w, keys, body: m.body, nv });
  }
  rigs.push({ r, grp, parts });
}
function poseRig(rg, f) {
  const fr = rg.r.frames[f], vis = !!fr && f >= rg.r.a && f < rg.r.b; rg.grp.visible = vis; if (!vis) return;
  const yaw = Math.atan2(-(camera.position.x - fr.loc[0]), camera.position.y - fr.loc[1]);
  rg.grp.matrix.makeRotationZ(yaw).setPosition(fr.loc[0], fr.loc[1], fr.loc[2]); rg.grp.matrixWorldNeedsUpdate = true;
  const S = fr.skin;
  for (const p of rg.parts) {
    p.mesh.visible = !(rg.r.bed && p.body);
    const v = Float32Array.from(p.base);
    p.keys.forEach((ks, ki) => { const k = fr.keys[ki]; if (k > 0) for (const [i, dx, dy, dz] of ks) { v[i * 3] += k * dx; v[i * 3 + 1] += k * dy; v[i * 3 + 2] += k * dz; } });
    const pos = p.mesh.geometry.attributes.position;
    for (let i = 0; i < p.nv; i++) {
      const x = v[i * 3], y = v[i * 3 + 1], z = v[i * 3 + 2], ws = p.w[i]; let X = 0, Y = 0, Z = 0, tw = 0;
      for (const [b, w] of ws) { const m = S[b]; X += w * (m[0] * x + m[1] * y + m[2] * z + m[3]); Y += w * (m[4] * x + m[5] * y + m[6] * z + m[7]); Z += w * (m[8] * x + m[9] * y + m[10] * z + m[11]); tw += w; }
      if (tw > 0) pos.setXYZ(i, X / tw, Y / tw, Z / tw); else pos.setXYZ(i, x, y, z);
    }
    pos.needsUpdate = true; p.mesh.geometry.computeVertexNormals();
  }
}

// ---------------------------------------------------------------- post: DOF gather + accumulation + exposure / sRGB ("Standard")
const VS = 'varying vec2 vUv; void main(){ vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }';
const DOF_FS = `#include <packing>
varying vec2 vUv; uniform sampler2D tCol, tDep; uniform vec2 res; uniform float near, far, S, fm, N, sens, rmax, rot, on;
float vd(vec2 uv){ return -perspectiveDepthToViewZ(texture2D(tDep, uv).x, near, far); }
float coc(float d){ return min(rmax, 0.5 * abs(fm * fm / (N * (S - fm)) * (d - S) / d) / sens * res.y); }
void main(){
  vec3 c0 = texture2D(tCol, vUv).rgb; if (on < 0.5) { gl_FragColor = vec4(c0, 1.0); return; }
  float d0 = vd(vUv), r0 = coc(d0); vec3 acc = c0; float ws = 1.0;
  const int NS = 96;
  for (int i = 0; i < NS; i++) {
    float r = rmax * sqrt((float(i) + 0.5) / float(NS)); float a = float(i) * 2.39996323 + rot;
    vec2 uv = vUv + r * vec2(cos(a), sin(a)) / res; float d = vd(uv); float rs = coc(d);
    float rr = d > d0 ? min(rs, r0) : rs; float w = clamp(rr - r + 1.0, 0.0, 1.0);
    acc += texture2D(tCol, uv).rgb * w; ws += w;
  }
  gl_FragColor = vec4(acc / ws, 1.0);
}`;
const OUT_FS = `varying vec2 vUv; uniform sampler2D tAcc; uniform float expo, inv;
vec3 oetf(vec3 c){ c = clamp(c, 0.0, 1.0); return mix(c * 12.92, 1.055 * pow(c, vec3(1.0 / 2.4)) - 0.055, step(0.0031308, c)); }
void main(){ gl_FragColor = vec4(oetf(texture2D(tAcc, vUv).rgb * inv * expo), 1.0); }`;

function setupPost(W, H) {
  rtScene = new THREE.WebGLRenderTarget(W, H, { type: THREE.HalfFloatType, depthTexture: new THREE.DepthTexture(W, H, THREE.UnsignedIntType) });
  rtAccum = new THREE.WebGLRenderTarget(W, H, { type: THREE.FloatType });
  dofMat = new THREE.ShaderMaterial({ vertexShader: VS, fragmentShader: DOF_FS, depthTest: false, depthWrite: false, blending: THREE.AdditiveBlending, transparent: true,
    uniforms: { tCol: { value: rtScene.texture }, tDep: { value: rtScene.depthTexture }, res: { value: new THREE.Vector2(W, H) }, near: { value: 0.1 }, far: { value: 300 },
      S: { value: 2 }, fm: { value: 0.03 }, N: { value: K.fstop }, sens: { value: K.sens / 1000 }, rmax: { value: K.rmax * W / 720 }, rot: { value: 0 }, on: { value: K.dof } } });
  outMat = new THREE.ShaderMaterial({ vertexShader: VS, fragmentShader: OUT_FS, depthTest: false, depthWrite: false,
    uniforms: { tAcc: { value: rtAccum.texture }, expo: { value: Math.pow(2, D.art.exposure) }, inv: { value: 1 } } });
  quad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), dofMat); quad.frustumCulled = false; qscene = new THREE.Scene(); qscene.add(quad); qcam = new THREE.Camera();
}

// ---------------------------------------------------------------- load + frame
async function load(url, opts = {}) {
  Object.assign(K, opts); D = await (await fetch(url)).json();
  const W = K.res, H = Math.round(K.res * 16 / 9);
  R = new THREE.WebGLRenderer({ antialias: false, preserveDrawingBuffer: true, powerPreference: 'high-performance' });
  R.setPixelRatio(1); R.setSize(W, H); R.autoClear = false; R.toneMapping = THREE.NoToneMapping; R.outputColorSpace = THREE.LinearSRGBColorSpace;
  R.shadowMap.enabled = !!K.shadows; R.shadowMap.type = THREE.PCFSoftShadowMap; R.shadowMap.autoUpdate = false;
  document.body.appendChild(R.domElement); RectAreaLightUniformsLib.init();
  scene = new THREE.Scene(); scene.background = lin(D.art.sky.map((v) => v * D.art.sky_strength));
  scene.add(new THREE.AmbientLight(lin(D.art.sky), Math.PI * D.art.sky_strength * K.KAMB));
  if (K.gi) scene.add(new THREE.AmbientLight(lin(K.giCol || [1, 0.8, 0.6]), Math.PI * K.gi));
  camera = new THREE.PerspectiveCamera(40, W / H, 0.1, 300); camera.up.set(0, 0, 1);
  const mats = await Promise.all(D.mats.map(makeMat));
  for (const n of D.nodes) {
    if (n.kind === 'light') { addLight(n); continue; }
    let o;
    if (n.kind === 'asset') {
      const src = await loadGLTF(n.geo.file); const wrap = src.clone(true); wrap.rotation.x = Math.PI / 2;
      wrap.traverse((c) => { if (c.isMesh) { c.castShadow = true; c.receiveShadow = true; } });
      o = new THREE.Group(); o.add(wrap);
    } else {
      const mat = mats[n.mat]; let g = makeGeo(n.geo, n.smooth); if (mat.userData.boxuv) g = boxUV(g);
      const isFloor = /^floor(\.\d+)?$/.test(n.name) && K.refl;
      o = new THREE.Mesh(g, isFloor ? reflMat(mat) : mat); o.castShadow = !n.noshadow; o.receiveShadow = true; cutDepth(o, mat);
      if (isFloor) { floors.push(o); floorZ = n.m[14] + n.geo.s[2] / 2; }
      if (D.mats[n.mat].kind === 'blob') { o.renderOrder = 1; o.castShadow = false; o.receiveShadow = false; }
    }
    o.matrixAutoUpdate = false; o.matrix.fromArray(n.m); o.userData.n = n; scene.add(o); objs.push(o);
  }
  for (const r of D.rigs) await buildRig(r);
  setupPost(W, H);
  rtRefl = new THREE.WebGLRenderTarget(W, H, { type: THREE.HalfFloatType, generateMipmaps: true, minFilter: THREE.LinearMipmapLinearFilter });
  REFL.tRefl.value = rtRefl.texture; vcam = new THREE.PerspectiveCamera(); vcam.up.set(0, 0, 1);
  return { nodes: D.nodes.length, lights: lights.length, rigs: rigs.length, W, H };
}
function visibleAt(n, f) { return !n.vis || n.vis.some(([a, b]) => f >= a && f < b); }
function rnd(i) { const x = Math.sin(i * 12.9898 + 78.233) * 43758.5453; return x - Math.floor(x); }

function frame(f) {
  const c = D.cam[String(f)]; if (!c) throw new Error('no camera for frame ' + f);
  camera.position.set(...c.p); camera.lookAt(new THREE.Vector3(...c.t));
  camera.fov = 2 * Math.atan(K.sens / 2 / c.lens) * 180 / Math.PI; camera.updateProjectionMatrix();
  const S = new THREE.Vector3(...c.t).sub(camera.position).dot(camera.getWorldDirection(new THREE.Vector3()));
  for (const o of objs) {
    const n = o.userData.n; o.visible = visibleAt(n, f); o.userData.f = f;
    if (o.visible && (n.bb || n.anim)) {
      const p = new THREE.Vector3().setFromMatrixPosition(new THREE.Matrix4().fromArray(n.m));
      if (n.anim) { p.z = n.anim.z0 + n.anim.zamp * Math.abs(Math.sin(f * n.anim.zk + n.anim.ph)); if (n.anim.x0 !== null) p.x = n.anim.x0 + 0.03 * Math.sin(f * 0.9 + n.anim.ph); }
      if (n.bb) o.matrix.makeRotationZ(Math.atan2(-(camera.position.x - p.x), camera.position.y - p.y)).setPosition(p);
      else o.matrix.fromArray(n.m).setPosition(p);
      o.matrixWorldNeedsUpdate = true;
    }
  }
  for (const L of lights) L.l.visible = visibleAt(L.n, f);
  for (const rg of rigs) poseRig(rg, f);
  const W = rtScene.width, H = rtScene.height, N = K.samples;
  Object.assign(dofMat.uniforms, {}); dofMat.uniforms.S.value = S; dofMat.uniforms.fm.value = c.lens / 1000;
  R.setRenderTarget(rtAccum); R.setClearColor(0x000000, 1); R.clear();
  for (let s = 0; s < N; s++) {
    const jx = s === 0 ? 0 : rnd(s * 2 + f * 0.001) - 0.5, jy = s === 0 ? 0 : rnd(s * 2 + 1 + f * 0.001) - 0.5;
    camera.setViewOffset(W, H, jx, jy, W, H);
    for (const L of lights) if (L.soft && L.l.castShadow) {
      const u = rnd(s * 7 + 3) * 2 - 1, v = rnd(s * 7 + 4) * 2 - 1, w = rnd(s * 7 + 5) * 2 - 1;
      L.l.position.copy(L.base).add(new THREE.Vector3(u, v, w).multiplyScalar(s === 0 ? 0 : L.soft));
    }
    camera.updateMatrixWorld(); R.shadowMap.needsUpdate = true;
    if (floors.length) reflPass();
    R.setRenderTarget(rtScene); R.setClearColor(scene.background, 1); R.clear(); R.render(scene, camera);
    dofMat.uniforms.rot.value = s * 0.7853981; quad.material = dofMat; R.setRenderTarget(rtAccum); R.render(qscene, qcam);
  }
  camera.clearViewOffset();
  outMat.uniforms.inv.value = 1 / N; quad.material = outMat; R.setRenderTarget(null); R.clear(); R.render(qscene, qcam);
  return R.domElement.toDataURL('image/png');
}
window.KIT = { load, frame, K };
window.KIT_READY = true;
