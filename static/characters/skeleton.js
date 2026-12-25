// A skeleton in a top hat, built round the bones of one of the people, and the drawn face some other characters have.
//   bones(list): `list` is a body.bin's, all in their resting places. features(on, size): mouth, eyes and brows on any round head
import * as T from "../vendor/three/three.module.js";

const V = (x = 0, y = 0, z = 0) => new T.Vector3(x, y, z), clamp = (v, lo = 0, hi = 1) => Math.max(lo, Math.min(hi, v)), mix = (a, b, u) => a + (b - a) * u;
const UP = V(0, 1), INK = 0x20140a, SOLE = -.001;
const noise = n => { const x = Math.sin(n * 127.1 + 11.7) * 43758.5453; return x - Math.floor(x); };
const mat = (color, roughness = .6, more = {}) => new T.MeshStandardMaterial({ color, roughness, ...more });
const mesh = (g, m, x = 0, y = 0, z = 0) => { const o = new T.Mesh(g, m); o.position.set(x, y, z); o.castShadow = true; return o; };
const lathe = (points, n = 40) => new T.LatheGeometry(points.map(p => new T.Vector2(...p)), n);
const ball = (r, n = 24) => new T.SphereGeometry(r, n, Math.round(n * .7));
const tube = (points, r, n = 32, closed = false) => new T.TubeGeometry(new T.CatmullRomCurve3(points, closed), n, r, 10, closed);

// ---------------------------------------------------------------- the clay a body is made of

// A round bar from a to b, ra and rb thick, with round ends; its second texture coordinate runs from a to b.
function bar(a, b, ra, rb, n = 16) {
  const L = a.distanceTo(b), p = []; for (let k = 0; k <= 6; k++) p.push([ra * Math.sin(k * Math.PI / 12), -ra * Math.cos(k * Math.PI / 12)]); for (let k = 0; k <= 6; k++) p.push([rb * Math.cos(k * Math.PI / 12), L + rb * Math.sin(k * Math.PI / 12)]);
  const g = lathe(p, n), P = g.attributes.position, U = g.attributes.uv; for (let i = 0; i < P.count; i++) U.setY(i, clamp(P.getY(i) / L));
  return g.applyQuaternion(new T.Quaternion().setFromUnitVectors(UP, b.clone().sub(a).normalize())).translate(a.x, a.y, a.z);
}

function clay(bones) {
  const at = {}, nr = {}, d = { position: [], normal: [], uv: [], skinIndex: [], skinWeight: [] }, index = [], v = V();
  bones.forEach(([name, , p], i) => { at[name] = V(...p); nr[name] = i; });
  const add = (g, hold, paint) => {
    const { position: P, normal: N, uv: U } = g.attributes, from = d.position.length / 3;
    for (let i = 0; i < P.count; i++) {
      v.fromBufferAttribute(P, i); d.position.push(v.x, v.y, v.z); d.normal.push(N.getX(i), N.getY(i), N.getZ(i)); d.uv.push(...paint(U.getX(i), U.getY(i)));
      const h = typeof hold === "string" ? [[hold, 1]] : hold(v); for (let k = 0; k < 4; k++) { d.skinIndex.push(h[k] ? nr[h[k][0]] : 0); d.skinWeight.push(h[k] ? h[k][1] : 0); }
    }
    if (g.index) for (const i of g.index.array) index.push(from + i); else for (let i = 0; i < P.count; i++) index.push(from + i);
  };
  const done = material => { const g = new T.BufferGeometry(); for (const k in d) g.setAttribute(k, k === "skinIndex" ? new T.Uint16BufferAttribute(d[k], 4) : new T.Float32BufferAttribute(d[k], { uv: 2, skinWeight: 4 }[k] || 3)); g.setIndex(index); const m = new T.SkinnedMesh(g, material); m.castShadow = true; m.frustumCulled = false; return m; };
  return { at, add, done };
}
const SPINE = ["Pelvis", "Spine", "Spine1", "Spine2", "Neck"];
const spine = at => v => { let k = 0; while (k < 3 && v.y > at[SPINE[k + 1]].y) k++; const u = clamp((v.y - at[SPINE[k]].y) / (at[SPINE[k + 1]].y - at[SPINE[k]].y)); return [[SPINE[k], 1 - u], [SPINE[k + 1], u]]; };

// ---------------------------------------------------------------- a face on anything
// on(x, y, out) is the place on the head's front, x to the side and y up from the eyes, `out` before it. k: how large.
function features(on, k, { eyes = true, brows = true, cheek = 0xd64828, mouth = true, ink = INK } = {}) {
  const g = new T.Group(), out = V(), normal = (x, y) => { const p = on(x, y, 0), a = on(x + .004, y, 0).sub(p), b = on(x, y + .004, 0).sub(p); return a.cross(b).normalize(); };
  const put = (o, x, y, z = 0) => { o.position.copy(on(x, y, z)); o.quaternion.setFromUnitVectors(V(0, 0, 1), normal(x, y)); g.add(o); return o; }, both = f => [1, -1].map(f);  // her left first: it is on the right of the picture
  const white = mat(0xffffff, .18), dark = mat(INK, .25), line = mat(ink, .3), look = eyes ? both(s => {
    const eye = put(new T.Group(), s * .05 * k, 0), pupil = new T.Group(); eye.add(mesh(ball(1, 28).scale(.036 * k, .047 * k, .02 * k), white), pupil);
    pupil.add(mesh(ball(1, 20).scale(.0185 * k, .026 * k, .008 * k), dark), mesh(ball(.0065 * k, 10), mat(0xffffff, .2, { emissive: 0xffffff, emissiveIntensity: .7 }), .007 * k, .011 * k, .006 * k)); return { eye, pupil }; }) : [];
  const lids = brows ? both(s => { const o = put(new T.Group(), s * .052 * k, .072 * k, .008), b = mesh(tube([V(-.03 * k, -.006 * k), V(0, .004 * k), V(.03 * k, -.006 * k)], .0068 * k, 12), line); o.add(b); return { o, b, at: o.position.clone() }; }) : [];
  const warm = cheek && both(s => put(mesh(ball(1, 16).scale(.021 * k, .015 * k, .003 * k), mat(cheek, .9, { transparent: true, opacity: .55, depthWrite: false })), s * .092 * k, -.062 * k));
  // the mouth: strips from corner to corner, moved every picture. The hole, the tongue, the teeth, and a line round them
  const N = 26, strips = [[0x5a1510, .002], [0xf0705a, .0035], [0xfffdf6, .005], [ink, .0065], [ink, .0065]], pos = new T.Float32BufferAttribute(new Float32Array(strips.length * N * 6), 3), nor = new T.Float32BufferAttribute(new Float32Array(strips.length * N * 6), 3), col = [], index = [], c = new T.Color();
  strips.forEach(([color], s) => { c.set(color); for (let i = 0; i < N; i++) { col.push(c.r, c.g, c.b, c.r, c.g, c.b); const a = 2 * (s * N + i); if (i < N - 1) index.push(a, a + 2, a + 1, a + 2, a + 3, a + 1); } });
  const m = new T.BufferGeometry(); m.setAttribute("position", pos); m.setAttribute("normal", nor); m.setAttribute("color", new T.Float32BufferAttribute(col, 3)); m.setIndex(index);
  const lips = new T.Mesh(m, mat(0xffffff, .45, { vertexColors: true, side: T.DoubleSide })); lips.frustumCulled = false; if (mouth) g.add(lips);
  function face(w) {
    const get = n => w[n] || 0, smile = [get("smileL"), get("smileR")], joy = (smile[0] + smile[1]) / 2, round = clamp(get("O") + get("U")), shut = clamp(get("PP") + .6 * get("FF"));
    const open = clamp(1.25 * get("jaw") + .8 * get("aa") + .5 * get("O") + .35 * get("E") + .2 * get("I") + .2 * get("U") + .22 * get("grin")) * (1 - shut), W = (.068 + .016 * joy) * (1 - .42 * round) * k, H = (.006 + .085 * open) * k, y0 = -.088 * k;
    const edge = .0042 * k, row = (s, i, x, low, high) => [low, high].forEach((y, e) => { const j = 2 * (s * N + i) + e; out.copy(on(x, y, strips[s][1])); pos.setXYZ(j, out.x, out.y, out.z); });
    if (mouth) for (let i = 0; i < N; i++) {
      const u = 2 * i / (N - 1) - 1, x = u * W, lift = u * u * (.036 * (u > 0 ? smile[0] : smile[1]) - .02 * get("frown") + .004) * k, bow = Math.sqrt(Math.max(0, 1 - u * u)), hi = y0 + lift + .2 * H * bow * (.4 + round), lo = hi - H * (bow ** (1.1 - .3 * round)) - .15 * H * round * bow;
      row(0, i, x, lo, hi); const t = Math.max(0, 1 - (u / .62) ** 2); row(1, i, x, lo, lo + (hi - lo) * .42 * Math.sqrt(t)); row(2, i, x, hi - Math.min(.02 * k, .4 * (hi - lo)) * (1 - u ** 6) * (1 - .8 * round), hi); row(3, i, x, hi - edge, hi + edge); row(4, i, x, lo - edge, lo + edge);
    }
    if (mouth && !nor.done) { for (let j = 0; j < pos.count; j++) { const n = normal(clamp((j >> 1) % N / (N - 1) * 2 - 1, -1, 1) * .07 * k, y0); nor.setXYZ(j, n.x, n.y, n.z); } nor.done = true; nor.needsUpdate = true; } pos.needsUpdate = true;
    look.forEach(({ eye }, i) => { const n = i ? "R" : "L"; eye.scale.y = clamp(1 + .22 * get("wide") + .08 * get("brow" + n) - .2 * get("squint") - .95 * get("blink" + n), .07, 1.3); eye.scale.x = 1 + .1 * get("wide"); });
    lids.forEach(({ o, b, at }, i) => { const n = i ? "R" : "L", s = i ? -1 : 1; o.position.copy(at); o.position.y += (.026 * get("brow" + n) + .012 * get("browIn") - .02 * get("frown") + .01 * get("wide")) * k; b.rotation.z = s * (-.12 + .5 * get("frown") - .3 * get("browIn")); });
    if (warm) warm.forEach((o, i) => { const s = .8 + .5 * smile[i]; o.scale.set(s, s, 1); });
  }
  const open = w => clamp(1.25 * (w.jaw || 0) + .8 * (w.aa || 0) + .5 * (w.O || 0) + .35 * (w.E || 0) + .2 * (w.I || 0) + .2 * (w.U || 0) + .25 * (w.grin || 0));
  return { g, face, open, gaze: q => { const z = V(0, 0, 1).applyQuaternion(q); look.forEach(({ pupil }) => pupil.position.set(clamp(z.x, -.4, .4) * .04 * k, clamp(z.y, -.3, .3) * .05 * k, .0165 * k)); } };
}

function skeleton(bones) {
  const body = clay(bones), { at, add } = body, hold = spine(at), paint = () => [.5, .5], stiff = p => { const h = hold(p); return () => h; };
  const long = (a, b, r, bone, knob = 1.9) => { const d = b.clone().sub(a), L = d.length(), g = lathe([[0, -r * 1.3], [r * knob * .8, -r], [r * knob, 0], [r * knob * .85, r * 1.1], [r * 1.05, r * 3.4], [r * .9, L * .5], [r * 1.05, L - r * 3.4], [r * knob * .85, L - r * 1.1], [r * knob, L], [r * knob * .8, L + r], [0, L + r * 1.3]], 14); add(g.applyQuaternion(new T.Quaternion().setFromUnitVectors(UP, d.normalize())).translate(a.x, a.y, a.z), bone, paint); };
  // the back: a vertebra every four centimetres, each with its three points
  for (let y = .93; y < 1.6; y += .038) { const c = V(0, y, -.045 + .02 * Math.sin((y - .93) * 7)), h = y > at.Neck.y ? () => [["Neck", 1]] : stiff(c), r = mix(.027, .017, (y - .93) / .67); add(lathe([[0, -.014], [r, -.014], [r * .86, 0], [r, .014], [0, .014]], 14).translate(c.x, c.y, c.z), h, paint); add(bar(c, c.clone().add(V(0, -.014, -r * 1.7)), r * .3, r * .22, 8), h, paint); for (const s of [-1, 1]) add(bar(c, c.clone().add(V(s * r * 1.75, .002, -r * .5)), r * .3, r * .22, 8), h, paint); }
  // the chest: nine pairs of ribs, the upper seven round to the breastbone
  for (let i = 0; i < 9; i++) for (const s of [-1, 1]) {
    const y = 1.45 - .036 * i, w = [.075, .11, .134, .148, .155, .157, .154, .145, .13][i], d = [.07, .09, .102, .11, .114, .114, .11, .1, .085][i], free = i > 6, pts = [];
    for (let k = 0; k <= 12; k++) { const u = k / 12 * (free ? .72 : 1), a = Math.PI * u; pts.push(V(s * w * Math.sin(a) ** .8 * (1 - .06 * u) + s * .012, y - .085 * Math.sin(a * .62) ** 1.3 + (u > .8 ? .05 * (u - .8) / .2 : 0), -.035 - d * Math.cos(a) * (u < .5 ? .75 : 1))); }
    add(tube(pts, .0078, 26), hold, paint);
  }
  { const g = ball(1, 18); g.scale(.021, .095, .009).translate(0, 1.325, .083); add(g, hold, paint); add(ball(.026, 14).scale(1.15, .8, .5).translate(0, 1.418, .06), "Spine2", paint); }
  // the hips: a ring with two wings
  for (const s of [-1, 1]) {
    const wing = ball(1, 26), P = wing.attributes.position; for (let i = 0; i < P.count; i++) { const x = P.getX(i), y = P.getY(i), z = P.getZ(i); P.setXYZ(i, s * (.085 + .05 * y + .013 * x + .035 * (1 - z * z) * .6), .955 + .072 * y, -.005 + .072 * z); } wing.computeVertexNormals(); if (s < 0) { const I = wing.index.array; for (let i = 0; i < I.length; i += 3) [I[i], I[i + 1]] = [I[i + 1], I[i]]; wing.computeVertexNormals(); } add(wing, "Pelvis", paint);
    add(new T.TorusGeometry(.034, .0125, 10, 24).scale(1, 1.15, 1).rotateY(s * .5).translate(s * .045, .872, .03), "Pelvis", paint); add(ball(.034, 16).translate(s * .09, .895, 0), "Pelvis", paint);
  }
  add(ball(1, 18).scale(.045, .062, .022).rotateX(.25).translate(0, .925, -.055), "Pelvis", paint);
  for (const s of ["L_", "R_"]) {
    const [collar, arm, fore, hand, thigh, calf, foot, toe] = ["Clavicle", "UpperArm", "Forearm", "Hand", "Thigh", "Calf", "Foot", "Toe0"].map(n => at[s + n]), side = Math.sign(arm.x), off = V(0, .012, .014);
    add(tube([V(side * .02, 1.425, .055), V(side * .08, 1.452, .05), V(side * .15, 1.458, .01), arm.clone().add(V(0, .022))], .0105, 20), s + "Clavicle", paint);
    { const g = ball(1, 20), P = g.attributes.position; for (let i = 0; i < P.count; i++) { const y = P.getY(i); P.setXYZ(i, side * .135 + .045 * P.getX(i) * (.65 + .5 * y), 1.375 + .068 * y, -.105 + .009 * P.getZ(i) + .02 * P.getX(i) * side); } g.computeVertexNormals(); add(g, s + "Clavicle", paint); }
    long(arm, fore, .0145, s + "UpperArm"); add(ball(.031, 16).translate(arm.x, arm.y, arm.z), s + "UpperArm", paint); long(fore.clone().add(off), hand.clone().add(off.clone().multiplyScalar(.8)), .0095, s + "Forearm"); long(fore.clone().sub(off), hand.clone().sub(off.clone().multiplyScalar(.8)), .009, s + "Forearm");
    for (let i = 0; i < 5; i++) { const [a, b, c] = ["", "1", "2"].map(e => at[`${s}Finger${i}${e}`]), tip = c.clone().add(c.clone().sub(b).setLength(.02)); if (i) long(hand.clone().lerp(a, .22), a, .0062, s + "Hand", 1.5); [[a, b, ""], [b, c, "1"], [c, tip, "2"]].forEach(([p, q, e]) => long(p, q, .0058, `${s}Finger${i}${e}`, 1.45)); }
    for (let i = 0; i < 6; i++) add(ball(.0125, 10).translate(...hand.clone().lerp(at[`${s}Finger${1 + i % 4}`], i < 4 ? .12 : -.02).toArray()), s + "Hand", paint);
    long(thigh, calf, .019, s + "Thigh", 2); add(ball(.026, 16).scale(1, 1, .55).translate(calf.x, calf.y + .005, calf.z + .043), s + "Calf", paint); long(calf.clone().add(V(-side * .008)), foot.clone().add(V(-side * .008)), .0155, s + "Calf", 2); long(calf.clone().add(V(side * .026, -.03, -.01)), foot.clone().add(V(side * .022)), .008, s + "Calf", 1.6);
    const way = toe.clone().sub(foot).setY(0).normalize(), across = V(way.z, 0, -way.x); add(ball(.03, 16).scale(.85, .95, 1.25).translate(foot.x - .035 * way.x, SOLE + .032, foot.z - .035 * way.z), s + "Foot", paint); add(ball(.03, 14).scale(1, .8, 1.2).translate(foot.x + .03 * way.x, .055, foot.z + .03 * way.z), s + "Foot", paint);
    for (let i = 0; i < 5; i++) { const k = (i - 2) * -side, a = foot.clone().addScaledVector(way, .045).addScaledVector(across, k * .009).setY(.035), b = foot.clone().addScaledVector(way, .142 - .009 * Math.abs(i - 1)).addScaledVector(across, k * .0185).setY(SOLE + .014), c = b.clone().addScaledVector(way, .048 - .004 * i); long(a, b, .0075, s + "Foot", 1.4); long(b, c, .0075, s + "Toe0", 1.4); }
  }
  const out = body.done(mat(0xf1e6cc, .5)); return out;
}
function skull() {
  const o = new T.Group(), bone = mat(0xf1e6cc, .5, { vertexColors: true }), plain = mat(0xf1e6cc, .5), black = mat(0x0d0806, .95), c = new T.Color(), g = new T.SphereGeometry(1, 96, 72), P = g.attributes.position, col = [], v = V(), dip = (x, y, cx, cy, rx, ry) => { const d = Math.hypot((x - cx) / rx, (y - cy) / ry); return 1 - clamp((d - .72) / .36); };
  for (let i = 0; i < P.count; i++) {  // a skull out of a ball: a high forehead, hollow temples, cheekbones, sockets and a nose
    v.fromBufferAttribute(P, i); const { x, y, z } = v, front = clamp((z + .15) * 1.4), low = clamp(-y * 1.25); let X = x * .098, Y = y * .108, Zz = z * .118;
    X *= 1 - .3 * low ** 1.4 * clamp(.5 + z) - .09 * front * clamp(1 - Math.abs(y - .12) * 3); if (z > 0) { const cheek = Math.exp(-(((Math.abs(x) - .7) / .22) ** 2 + ((y + .28) / .16) ** 2)); X += Math.sign(x) * .011 * cheek; Zz += .012 * cheek; } Zz -= .026 * low * front; if (y < -.55) Y = -.55 * .108 + (Y + .55 * .108) * .75;
    const hole = z > 0 ? Math.max(dip(X, Y, .037, -.012, .031, .029), dip(X, Y, -.037, -.012, .031, .029)) : 0, nose = z > 0 ? dip(X, Y, 0, -.052 - .4 * Math.abs(X), .0135, .019) : 0, brow = z > 0 ? Math.exp(-(((Math.abs(X) - .036) / .026) ** 2 + ((Y - .024) / .009) ** 2)) : 0;
    Zz += .009 * brow - .046 * hole - .024 * nose; P.setXYZ(i, X, Y, Zz); const k = 1 - .97 * Math.max(clamp(1.25 * hole), nose); c.setRGB(k, k * .97, k * .95); col.push(c.r, c.g, c.b);
  }
  g.setAttribute("color", new T.Float32BufferAttribute(col, 3)); g.computeVertexNormals(); const skull = new T.Group(); skull.add(mesh(g, bone)); skull.position.y = .115;
  const arch = (y, r, d, z) => Array.from({ length: 11 }, (_, i) => { const a = (i / 10 - .5) * 2.5; return V(r * Math.sin(a), y, z + d * Math.cos(a)); }), teeth = (y, h, r, d, z, into) => { for (let i = 0; i < 10; i++) { const a = (i - 4.5) * .245; const t = mesh(new T.CapsuleGeometry(.0062, h, 4, 8), mat(0xfffaea, .3), r * Math.sin(a), y, z + d * Math.cos(a)); t.scale.set(1, 1, .7); t.rotation.y = a; into.add(t); } };
  skull.add(mesh(tube(arch(-.079, .043, .05, .032), .0125, 24), plain)); teeth(-.0945, .009, .044, .052, .034, skull);
  const jaw = new T.Group(); jaw.position.set(0, -.045, -.005); jaw.add(mesh(tube([V(-.061, .012, -.012), V(-.058, -.042, .004), V(-.043, -.07, .052), V(-.018, -.077, .083), V(.018, -.077, .083), V(.043, -.07, .052), V(.058, -.042, .004), V(.061, .012, -.012)], .0125, 48), plain)); teeth(-.0635, .008, .041, .049, .036, jaw); skull.add(jaw); skull.add(mesh(ball(.04, 16).scale(1, .8, 1).translate(0, -.078, .012), black));
  const fire = [1, -1].map(s => { const e = mesh(ball(.0125, 16), new T.MeshBasicMaterial({ color: 0xff8a1e, toneMapped: false }), s * .036, -.012, .083); e.castShadow = false; const halo = mesh(ball(.021, 16), new T.MeshBasicMaterial({ color: 0xff6a00, transparent: true, opacity: .32, depthWrite: false })); e.add(halo); halo.castShadow = false; skull.add(e); return e; });
  const brows = [1, -1].map(s => { const b = mesh(tube([V(-.024, -.003, 0), V(0, .004, .004), V(.024, -.003, 0)], .0075, 12), plain, s * .038, .026, .108); b.rotation.y = s * .28; skull.add(b); return b; });
  const hat = new T.Group(), felt = mat(0x4a2b63, .8); hat.add(mesh(lathe([[.07, -.006], [.15, -.008], [.155, -.002], [.15, .004], [.096, .008], [.092, .02], [.106, .163], [.101, .17], [0, .17]], 48), felt), mesh(lathe([[.092, .011], [.0965, .013], [.0985, .05], [.095, .052]], 48), mat(0xff7a1a, .5))); hat.position.set(.01, .052, -.012); hat.rotation.set(-.1, 0, -.16); skull.add(hat); o.add(skull);
  let was = null, look = V();
  return { o, gaze: q => look.set(0, 0, 1).applyQuaternion(q), alive(t, at) { was = was ? was.lerp(at, .2) : at.clone(); hat.position.y = .052 + clamp(.5 * (was.y - at.y), 0, .035); hat.rotation.z = -.16 + clamp(1.1 * (at.x - was.x), -.14, .14); }, face(w) {
    const get = n => w[n] || 0, open = clamp(1.1 * get("jaw") + .75 * get("aa") + .5 * get("O") + .35 * get("E") + .2 * get("I") + .16 * get("grin") + .1 * (get("smileL") + get("smileR"))); jaw.rotation.x = .5 * open; jaw.position.z = -.005 - .004 * open;
    fire.forEach((e, i) => { const n = i ? "R" : "L", joy = 1 + .5 * get("wide") + .15 * get("smile" + n); e.scale.set(joy, joy * clamp(1 - get("blink" + n), .08), 1); e.position.x = (i ? -1 : 1) * .036 + .02 * clamp(look.x, -.4, .4); e.position.y = -.012 + .02 * clamp(look.y, -.3, .3); });
    brows.forEach((b, i) => { const n = i ? "R" : "L", s = i ? -1 : 1; b.position.y = .026 + .014 * get("brow" + n) + .006 * get("browIn") - .008 * get("frown"); b.rotation.z = s * (-.06 + .5 * get("frown") - .35 * get("browIn")); }); } };
}

export { features };
export function bones(list) {
  const body = skeleton(list), head = skull(), here = V(); let by = null;
  return { mesh: body, face: w => { head.gaze(by.LEye.quaternion); head.face(w); }, alive(t) { head.alive(t, by.Head.getWorldPosition(here)); },
    dress(all) { by = all; by.Head.add(head.o); for (const s of ["L_Hand", "R_Hand"]) by[s].scale.setScalar(1.12); } };
}
