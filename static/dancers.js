// The three dancers of the dance-along, in 3D: loaded with the first dance of the night, as a module, because three.js is one.
//   const stage = await openStage(canvas);  await stage.cast(wish);  stage.draw(parts, beat, seconds, song, look);
// `parts` is DANCE.plan()'s, `song` what DANCE.beats() heard plus { voice, lyrics, shift }. As in dance.js, a picture is a
// function of the song's time (only the joints' way round, the light trails and the speed level remember anything).
//
// The people are Microsoft Rocketbox avatars, everybody else is in characters/. All dance the same movements, most of them read
// from films of real dancers (docs/architecture.md says how, vendor/LICENSES.md names them):
//   dancers/<name>/body.bin  54 bones that all stand straight, one mesh, 15 face shapes for its first `faced` corners
//   dancers/moves.bin        { move: [variant: [take: { n frames, b beats, o first frame }]] }, each frame 75 numbers:
//                            the turns of 22 joints against a T-pose, the hips' place, the feet's places
import * as T from "./vendor/three/three.module.js";

const V = (x = 0, y = 0, z = 0) => new T.Vector3(x, y, z), Q = () => new T.Quaternion(), own = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
const clamp = (v, lo = 0, hi = 1) => Math.max(lo, Math.min(hi, v)), ease = u => { u = clamp(u); return u * u * (3 - 2 * u); }, mix = (a, b, u) => a + (b - a) * u;
const X = V(1), Y = V(0, 1), Z = V(0, 0, 1), HERE = "/static/dancers/";
const chance = (...n) => { let h = 2166136261; for (const c of n.join()) h = Math.imul(h ^ c.charCodeAt(0), 16777619); h ^= h >>> 15; h = Math.imul(h, 2246822519); return ((h ^ h >>> 13) >>> 0) / 4294967296; };  // 0..1, always the same for the same words
const load = async name => { const r = await fetch(HERE + name); if (!r.ok) throw new Error(`${name}: ${r.status}`); return r.arrayBuffer(); };
// A file starts with the length of its header, then the header as JSON.
const opened = buffer => { const n = new Uint32Array(buffer, 0, 1)[0]; return [JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, 4, n))), 4 + n]; };

// ---------------------------------------------------------------- the movements

// The joints of a movement and the bones they turn
const BONES = { Hips: "Pelvis", Spine1: "Spine", Spine2: "Spine1", Chest: "Spine2", Neck1: "Neck", Head: "Head" };
for (const [s, side] of [["L_", "Left"], ["R_", "Right"]]) Object.assign(BONES, { [side + "Shoulder"]: s + "Clavicle", [side + "Arm"]: s + "UpperArm", [side + "ForeArm"]: s + "Forearm", [side + "Hand"]: s + "Hand", [side + "Leg"]: s + "Thigh", [side + "Shin"]: s + "Calf", [side + "Foot"]: s + "Foot", [side + "ToeBase"]: s + "Toe0" });

let moves = null;
async function openMoves() {
  const buffer = await load("moves.bin"), [head, at] = opened(buffer), data = new Int16Array(buffer, at), J = head.joints.length, wide = head.wide;
  const swap = head.joints.map(n => head.joints.indexOf(n.startsWith("Left") ? "Right" + n.slice(4) : n.startsWith("Right") ? "Left" + n.slice(5) : n));
  const turn = (f, j, q) => { const i = f * wide + 3 * j, x = data[i] / 32767, y = data[i + 1] / 32767, z = data[i + 2] / 32767; return q.set(x, y, z, Math.sqrt(Math.max(0, 1 - x * x - y * y - z * z))); };
  const place = (f, k) => { const i = f * wide + 3 * J + 3 * k; return V(data[i] / 1e4, data[i + 1] / 1e4, data[i + 2] / 1e4); }, other = Q();
  // One take on a beat, counted from its beginning: { q: a turn for each joint, hip, feet }. mirror: left is right
  const at_ = (take, beat, mirror) => {
    let f = beat / take.b * take.n % take.n; if (f < 0) f += take.n;
    const a = Math.floor(f) % take.n, u = f - Math.floor(f), A = take.o + a, B = take.o + (a + 1) % take.n, between = k => place(A, k).lerp(place(B, k), u);
    const q = head.joints.map((_, j) => { const s = mirror ? swap[j] : j, r = turn(A, s, Q()).slerp(turn(B, s, other), u); if (mirror) { r.y *= -1; r.z *= -1; } return r; });
    const hip = between(0), feet = mirror ? [between(2), between(1)] : [between(1), between(2)];
    if (mirror) for (const v of [hip, ...feet]) v.x *= -1;
    return { q, hip, feet };
  };
  const arms = head.joints.flatMap((n, i) => /(Shoulder|Arm|Hand)$/.test(n) ? [i] : []);
  return { joints: head.joints, of: head.moves, signs: new Set(head.signs), faces: head.faces, arms, chest: head.joints.indexOf("Chest"), at: at_ };
}

// What the hands do in each move: the thumb (out, and its three bends), three bends for each finger, how far they spread
const SHAPES = (() => {
  const f = (t, ...c) => [...t, ...c.flat(), 0], up = [2, 4, 3], shut = [80, 100, 65], T0 = [-8, 52, 48, 55], OUT = [-78, -6, 0, 0], all = (t, c, spread = 0) => { const a = f(t, c, c, c, c); a[16] = spread; return a; };
  return { relax: f([-22, 14, 12, 6], [12, 22, 20], [16, 24, 20], [20, 24, 18], [22, 22, 14]), open: all([-48, 0, 4, 0], [2, 8, 6], 9), flat: all([-14, 6, 4, 0], [2, 4, 3]), fist: all(T0, shut),
           point: f(T0, up, shut, shut, shut), claw: all([-45, 10, 35, 30], [-4, 58, 45], 11), phone: f(OUT, shut, shut, shut, up), mic: all([5, 40, 30, 20], [55, 62, 35]) };
})();
const HANDS = {};
for (const [k, names] of Object.entries({
  "fist fist": "highlow stomp twist guitar roll march pump lasso punch stack ride train shake stir me strong cry run pot wings feet whip drive", "point fist": "think crazy up down first shh clock you",
  "claw claw": "claws monster", "open open": "circle claphigh hands low skip dip surf hero handsUp wide jump wave sway shimmy turn jazz hot fire free world wake hair rain love knees", "phone fist": "phone", "mic fist": "cheers", "mic open": "sing", "point point": "point sides disco snap wag",
  "flat flat": "hat clap sprinkler cool macarena ymca saturday ketchup swim egypt robot heart stop push fly look chop crown face sleep baby gimme no",
})) for (const n of names.split(" ")) HANDS[n] = k.split(" ").map(s => SHAPES[s]);
const FINGERS = [0, 1, 2, 3, 4], RAD = Math.PI / 180, about = (axis, degrees) => Q().setFromAxisAngle(axis, degrees * RAD);
function finger(shape, left, i, k) {  // the turn of bone k of finger i against the hand
  let q;
  if (!i) q = about(Y, shape[0]).multiply(about(Z, -shape[1])).multiply(about(Y, (k > 0 ? shape[2] : 0) + (k > 1 ? shape[3] : 0)));  // the thumb folds across the palm
  else { let bend = 0; for (let n = 0; n <= k; n++) bend += shape[1 + 3 * i + n]; q = about(Y, shape[16] * (i - 2.5)).multiply(about(Z, -bend)); }
  if (!left) { q.y *= -1; q.z *= -1; }
  return q;
}

// From one pose to another. `kept` remembers which way round each joint goes, so that no arm changes its mind halfway.
function turned(a, b, u, kept, i) {
  const r = a.clone().invert().multiply(b), k = kept[i];
  if (k ? r.dot(k) < 0 : r.w < 0) r.set(-r.x, -r.y, -r.z, -r.w);
  kept[i] = r.clone();
  const half = Math.acos(clamp(r.w, -1, 1)), sin = Math.sin(half);
  if (sin < 1e-4) return a.clone();
  const f = Math.sin(half * u) / sin;
  return a.clone().multiply(r.set(r.x * f, r.y * f, r.z * f, Math.cos(half * u)));
}
// A foot that has to go somewhere else is lifted on its way: it steps there.
const steps = (a, b, u) => { const f = a.clone().lerp(b, u); f.y += .3 * clamp(Math.hypot(b.x - a.x, b.z - a.z) - .03, 0, .4) * Math.sin(Math.PI * u); return f; };
const blend = (a, b, u, kept = []) => ({ q: a.q.map((q, i) => turned(q, b.q[i], u, kept, i)), hip: a.hip.clone().lerp(b.hip, u), feet: a.feet.map((f, i) => steps(f, b.feet[i], u)), hands: a.hands.map((s, i) => s.map((x, k) => mix(x, b.hands[i][k], u))) });
function keep(p, name, b, end, pair) {  // the way round is chosen where a change ends, and followed back to its start
  const all = p.kept ||= {}, was = all[name];
  if (was && b >= was.b && b - was.b < .5) { was.b = b; return was.r; }
  const r = [];
  for (let x = end; x > b; x -= .08) blend(...pair(x), 0, r);
  all[name] = { b, r };
  return r;
}

// "To the left" is the mirror picture of "to the right".
const known = move => { const m = move === "left" ? "right" : move; return own(moves.of, m) ? m : "step"; };
// Dancer `who` in one part of the plan on beat b. Verses go through a move's variants, the chorus has always the first. A
// variant with more than one take never comes twice the same: every time round it is another one, and each dancer has their own.
function inPart(parts, p, b, who) {
  const all = moves.of[known(p.move)], mirror = p.move === "left", made = hands(p.move, mirror);
  if (p.nth === undefined) { p.nth = 0; for (const q of parts) { if (q === p) break; if (q.move === p.move) p.nth++; } }
  const takes = all[p.big || p.cue ? 0 : p.nth % all.length], long = takes[0].b, t = b - p.base, lap = Math.floor(t / long), end = long * (lap + 1);
  const go = (lap, t) => ({ ...moves.at(takes[(((lap + who + p.nth) % takes.length) + takes.length) % takes.length], t, mirror), hands: made }), now = go(lap, t);
  if (end - t > 1 || takes.length < 2 || p.base + end >= p.to) return now;
  return blend(now, go(lap + 1, t), ease(1 - end + t), keep(p, `lap${who}/${end}`, b, p.base + end, x => [go(lap, x - p.base), go(lap + 1, x - p.base)]));
}
const RELAX = [SHAPES.relax, SHAPES.relax], hands = (name, mirror) => { const h = own(HANDS, name) ? HANDS[name] : RELAX; return mirror ? [h[1], h[0]] : h; };
// How long the way into the next move takes, in beats: the further the arms have to go, the longer
let arms = [];
function way(parts, p, n, who) {
  const a = inPart(parts, p, p.to - .7, who), b = inPart(parts, n, p.to, who);
  return Math.min(p.to - p.from, clamp(.55 * Math.max(...arms.map(i => a.q[i].angleTo(b.q[i]))), .85, 1.7));
}
// A sign for a sung word is made with the arms alone: legs, hips and back dance on under it. So is a move of the arms
// (clapping, say) that has a turn of its own: the body does the side step.
function layers(parts) {
  if (parts.layers) return parts.layers;
  const dance = [], signs = [];
  for (const p of parts) {
    const end = dance[dance.length - 1], last = end?.move === "freeze" ? null : end;  // after a freeze it starts anew
    if (last && p.cue && moves.signs.has(p.move)) { signs.push(p); last.to = p.to; }
    else if (last && p.back && p.base === last.base) { last.to = p.to; if (moves.signs.has(p.move)) signs.push(p); }
    else { const arms = moves.signs.has(p.move); if (arms) signs.push(p); dance.push({ ...p, move: arms ? "step" : p.move }); }
  }
  return parts.layers = { dance, signs };
}
const IN = 1, OUT = 1.2;  // beats: the arms are there when the word is sung
// size: 0..1, how big the arms dance: in the quiet places of a song they come down
function pose(all, b, who, size = 1) {
  const now = all.find(p => b < p.to); if (now?.move === "freeze") b = now.from;  // they stay as they are, arms and all
  const { dance, signs } = layers(all), s = danced(dance, b, who);
  if (size < .99) { const calm = moves.at(moves.of.ready[0][0], b, false), chest = s.q[moves.chest].clone().multiply(calm.q[moves.chest].clone().invert()); for (const i of moves.arms) s.q[i] = turned(calm.q[i].premultiply(chest), s.q[i], size, [], i); }
  for (const c of signs) {
    if (b <= c.from - IN || b >= c.to + OUT) continue;
    const takes = moves.of[c.move][0], sign = moves.at(takes[who % takes.length], b - c.base, false), u = b < c.from ? ease((b - c.from + IN) / IN) : 1 - ease((b - c.to) / OUT);
    const chest = s.q[moves.chest].clone().multiply(sign.q[moves.chest].clone().invert()), kept = (c.kept ||= [])[who] ||= [], made = hands(c.move, false);
    for (const i of moves.arms) s.q[i] = turned(s.q[i], chest.clone().multiply(sign.q[i]), u, kept, i);
    s.hands = s.hands.map((h, i) => h.map((x, k) => mix(x, made[i][k], u)));
  }
  return s;
}
function danced(parts, b, who) {
  let i = parts.findIndex(p => b < p.to); if (i < 0) i = parts.length - 1;
  const p = parts[i], n = parts[i + 1], before = parts[i - 1], w = p.way ||= [];
  if (p.move === "freeze") return before ? inPart(parts, before, p.from, who) : inPart(parts, p, 0, who);  // they stand as they were
  const now = inPart(parts, p, b, who);
  if (n && n.move !== "freeze" && n.to > n.from) {  // the new move is there on its first beat
    const W = w[who] ??= way(parts, p, n, who);
    if (p.to - b < W) return blend(now, inPart(parts, n, b, who), ease((b - p.to + W) / W), keep(p, "next" + who, b, p.to, x => [inPart(parts, p, x, who), inPart(parts, n, x, who)]));
  }
  if (before?.move === "freeze" && parts[i - 2] && b - p.from < .9) return blend(inPart(parts, parts[i - 2], before.from, who), now, ease((b - p.from) / .9));
  return now;
}

// ---------------------------------------------------------------- the song in the body

// A drum hit goes through a body like this: it sinks before the hit, is lowest just after it and comes up slowly.
const sink = x => x < -.35 || x > .8 ? 0 : x < .12 ? .5 - .5 * Math.cos(Math.PI * (x + .35) / .47) : .5 + .5 * Math.cos(Math.PI * (x - .12) / .68);
function drum(hits, b) {
  let s = 0;
  for (let k = Math.max(0, Math.floor(4 * (b - .8))), end = Math.min(hits.length - 1, Math.ceil(4 * (b + .35))); k <= end; k++) { const h = hits[k]; if (h > .3) s = Math.max(s, Math.min(1, h) * sink(b - k / 4)); }
  return s;
}
const read = (list, b) => { const k = clamp(Math.floor(b), 0, list.length - 1), n = Math.min(k + 1, list.length - 1); return list.length ? mix(list[k], list[n], clamp(b - k)) : .5; };
// How the song feels on beat b: { low, high: the drums in the body, force: how much there is to dance to, 0.4..1 }
function feel(song, b) {
  const loud = read(song.loud, b), pulse = (.25 + .3 * loud) * Math.max(sink(b - Math.floor(b)), sink(b - Math.floor(b) - 1));  // a dancer never quite loses the beat, also where the drums stop
  return { low: Math.max(pulse, drum(song.kick, b)), high: drum(song.snap, b - .03), force: .45 + .55 * loud };
}

// ---------------------------------------------------------------- a dancer

// `late`: seconds behind the beat, `sings`: also in the verses
const WAYS = [{ late: 0 }, { late: .02 }, { late: .032 }];
const PEOPLE = ["queenie", "marvin", "dolly", "rocky", "danny"];
const REST = { rocky: { frown: -.6, browIn: .2 }, marvin: { frown: -.45, browIn: .15 } };  // these two look stern by nature
const VOWELS = { a: "aa", ä: "E", á: "aa", à: "aa", â: "aa", e: "E", é: "E", è: "E", ê: "E", i: "I", í: "I", î: "I", y: "I", o: "O", ó: "O", ô: "O", ö: "U", u: "U", ú: "U", ü: "U", ù: "U" };
const FIERCE = new Set(["claws", "monster", "strong", "punch", "guitar", "stomp", "fire", "wag", "no", "stop"]);

// Hair is flat strips: lit as one round shape, the same from both sides
const hairOf = map => { const m = new T.MeshStandardMaterial({ map, alphaToCoverage: true, alphaTest: .12, side: T.DoubleSide, roughness: 1 }); m.onBeforeCompile = s => { s.fragmentShader = s.fragmentShader.replace("#include <normal_fragment_begin>", "vec3 normal = normalize(vNormal); vec3 nonPerturbedNormal = normal; float faceDirection = 1.;"); }; return m; };

// The head: the inside of the mouth is lit from the front only, not by the coloured lights behind, and the eyes are wet
const skinOf = (map, normalMap) => { const m = new T.MeshStandardMaterial({ map, normalMap, roughness: .62 }); m.onBeforeCompile = s => {
  s.vertexShader = s.vertexShader.replace("#include <common>", "#include <common>\nattribute vec2 part; varying vec2 vPart;").replace("#include <begin_vertex>", "#include <begin_vertex>\nvPart = part;");
  s.fragmentShader = s.fragmentShader.replace("#include <common>", "#include <common>\nvarying vec2 vPart;").replace("#include <roughnessmap_fragment>", "#include <roughnessmap_fragment>\nroughnessFactor = mix(roughnessFactor, .1, vPart.y);")
    .replace("#include <lights_fragment_end>", "#include <lights_fragment_end>\nreflectedLight.directDiffuse *= 1. - vPart.x; reflectedLight.directSpecular *= 1. - vPart.x; float ahead = saturate(dot(normal, normalize(vViewPosition))); reflectedLight.indirectDiffuse = mix(reflectedLight.indirectDiffuse, diffuseColor.rgb * (.08 + .75 * ahead * ahead), vPart.x);"); }; return m; };

const PICTURES = ["body", "body-n", "head", "head-n", "hair"];
// `pictures`: those there are. Danny's short hair is painted on; of some only the suit or the head is there (characters/guests.js)
async function person(name, pictures = name === "danny" ? PICTURES.slice(0, 4) : PICTURES) {
  const [buffer, ...maps] = await Promise.all([load(`${name}/body.bin`), ...PICTURES.map(async n => {
    if (!pictures.includes(n)) return null;
    const t = await new T.TextureLoader().loadAsync(`${HERE}${name}/${n}.webp`); t.anisotropy = 4; t.flipY = true; if (!n.endsWith("-n")) t.colorSpace = T.SRGBColorSpace; return t; })]);
  const [head, start] = opened(buffer), n = head.verts, nf = head.faced; let at = start;
  const take = (Kind, count) => { const a = new Kind(buffer.slice(at, at + count * Kind.BYTES_PER_ELEMENT)); at += a.byteLength; return a; };
  const places = take(Float32Array, 3 * n), uv = take(Float32Array, 2 * n), normals = take(Int8Array, 4 * n), skin = take(Uint8Array, 4 * n), weights = take(Uint8Array, 4 * n), index = take(Uint16Array, head.tris.reduce((a, b) => a + b)), shapes = take(Int8Array, head.shapes.length * nf * 3), turns = take(Int8Array, head.shapes.length * nf * 3), inside = take(Uint8Array, n);
  const g = new T.BufferGeometry(), spot = new T.BufferAttribute(places, 3).setUsage(T.DynamicDrawUsage), calm = places.slice(0, 3 * nf), shine = new T.BufferAttribute(normals, 4, true).setUsage(T.DynamicDrawUsage), calmly = normals.slice(0, 4 * nf);
  g.setAttribute("position", spot); g.setAttribute("uv", new T.BufferAttribute(uv, 2)); g.setAttribute("normal", shine); g.setAttribute("skinIndex", new T.BufferAttribute(skin, 4)); g.setAttribute("skinWeight", new T.BufferAttribute(weights, 4, true)); g.setIndex(new T.BufferAttribute(index, 1));
  { const part = new Uint8Array(2 * n);  // what is inside the mouth, and what is an eye
    for (let i = 0; i < n; i++) { part[2 * i] = inside[i]; part[2 * i + 1] = 255 * /Eye$/.test(head.bones[skin[4 * i]][0]); }
    g.setAttribute("part", new T.BufferAttribute(part, 2, true)); }
  head.tris.reduce((from, count, i) => { if (count) g.addGroup(from, count, i); return from + count; }, 0);
  const [bodyMap, bodyBumps, headMap, headBumps, hair] = maps, cloth = (map, normalMap, roughness) => new T.MeshStandardMaterial({ map, normalMap, roughness });
  const mesh = new T.SkinnedMesh(g, [cloth(bodyMap, bodyBumps, .78), skinOf(headMap, headBumps), hair ? hairOf(hair) : cloth(headMap, null, 1)]); mesh.castShadow = true; mesh.frustumCulled = false;
  const bent = new Float32Array(3 * nf);
  const nature = REST[name] || {};
  function face(weights) {  // { shape: 0..1 } on top of the calm face; the light on it changes with it
    places.set(calm); bent.fill(0);
    head.shapes.forEach((shape, k) => { const w = (weights[shape] || 0) + (nature[shape] || 0); if (!w) return; const by = w * head.reach[k] / 127, on = w * head.turn[k], o = 3 * nf * k; for (let i = 0; i < 3 * nf; i++) { places[i] += by * shapes[o + i]; bent[i] += on * turns[o + i]; } });
    for (let i = 0; i < nf; i++) { const x = calmly[4 * i] + bent[3 * i], y = calmly[4 * i + 1] + bent[3 * i + 1], z = calmly[4 * i + 2] + bent[3 * i + 2], l = 127 / (Math.hypot(x, y, z) || 1); normals[4 * i] = x * l; normals[4 * i + 1] = y * l; normals[4 * i + 2] = z * l; }
    for (const [a, size] of [[spot, 3], [shine, 4]]) { a.clearUpdateRanges(); a.addUpdateRange(0, size * nf); a.needsUpdate = true; }
  }
  return { ...rigged(head, mesh), head, face };
}
// The face turns to the room, as far as a neck likes to; `up`: from the hips to the eyes
function turnTo(root, up = .72, nod = 0) {
  const gaze = V();
  return ({ W, hip }, target, firm) => {
    const at = root.getWorldPosition(V()).add(hip); at.y += up; const now = Z.clone().applyQuaternion(W.Head), want = target.clone().sub(at).normalize(), front = Z.clone().applyQuaternion(W.Spine2); want.setY(mix(now.y, want.y, .3) - nod).normalize();  // they go on nodding
    const k = firm * clamp(1.4 * front.dot(want) + .1);
    const turn = Q().slerp(Q().setFromUnitVectors(now, want), k), half = Q().slerp(turn, .35);
    W.Neck.premultiply(half); W.Head.premultiply(turn);
    gaze.copy(want).applyQuaternion(W.Head.clone().invert()); W.eyes = Q().setFromUnitVectors(Z, V(clamp(gaze.x, -.3, .3), clamp(gaze.y, -.16, .16), Math.max(.7, gaze.z)).normalize());
  };
}
// The bones under a mesh: how a movement gets into them
function rigged(head, mesh) {
  const root = new T.Group(); root.add(mesh);
  const bones = head.bones.map(([name]) => Object.assign(new T.Bone(), { name })), by = Object.fromEntries(bones.map(b => [b.name, b])), rest = Object.fromEntries(head.bones.map(([name, , p]) => [name, V(...p)])), align = Object.fromEntries(head.bones.map(([name, , , q]) => [name, new T.Quaternion(...q)])), parent = Object.fromEntries(head.bones.map(([name, p]) => [name, p < 0 ? null : head.bones[p][0]]));
  for (const [name] of head.bones) { const up = parent[name]; by[name].position.copy(rest[name]); if (up) { by[name].position.sub(rest[up]); by[up].add(by[name]); } else mesh.add(by[name]); }
  root.updateMatrixWorld(true); mesh.bind(new T.Skeleton(bones));
  const down = V(0, -1), hipOff = V(...head.hip), names = moves.joints.map(j => BONES[j]), limbs = [["L_", 0, 1], ["R_", 1, -1]], long = head.thigh + head.calf;

  function stand(p) {  // the recorded movement on this body
    const W = {}; names.forEach((n, i) => { W[n] = p.q[i].clone(); });
    const hip = p.hip.multiplyScalar(head.scale); hip.y += head.lift;
    for (const [s, w] of limbs) for (const i of FINGERS) ["", "1", "2"].forEach((e, k) => { W[`${s}Finger${i}${e}`] = W[s + "Hand"].clone().multiply(finger(p.hands[w], !w, i, k)); });
    for (const [s, i, sign] of limbs) {  // the feet stand where the recorded feet stand, the knees follow
      const from = V(sign * head.side).applyQuaternion(W.Pelvis).add(hip), foot = p.feet[i].multiplyScalar(head.scale); foot.y += head.lift;
      const d = foot.sub(from), L = Math.min(d.length(), long * .9995); d.normalize();
      const k = down.clone().applyQuaternion(W[s + "Thigh"]), bend = k.addScaledVector(d, -k.dot(d)); if (bend.lengthSq() < 1e-8) bend.set(0, 0, 1).applyQuaternion(W.Pelvis); bend.normalize();
      const c = (head.thigh ** 2 + L * L - head.calf ** 2) / (2 * head.thigh * L), knee = from.clone().addScaledVector(d, head.thigh * c).addScaledVector(bend, head.thigh * Math.sqrt(Math.max(0, 1 - c * c))), end = from.clone().addScaledVector(d, L);
      for (const [n, a, b] of [["Thigh", from, knee], ["Calf", knee, end]]) W[s + n].premultiply(Q().setFromUnitVectors(down.clone().applyQuaternion(W[s + n]).normalize(), b.clone().sub(a).normalize()));
    }
    return { W, hip };
  }
  const eyes = ["LEye", "REye"].filter(n => by[n]);
  function wear({ W, hip }) {
    const world = {};
    for (const [name] of head.bones) { const up = parent[name], q = world[name] = eyes.includes(name) ? W.Head.clone().multiply(W.eyes || Q()) : W[name].multiply(align[name]); by[name].quaternion.copy(up ? world[up].clone().invert().multiply(q) : q); }
    by.Pelvis.position.copy(hip.sub(hipOff.clone().applyQuaternion(W.Pelvis)));
  }
  return { root, by, stand, look: turnTo(root), wear };
}

// ---------------------------------------------------------------- the faces

// The mouth for what is sung at `t` (seconds of the song): the word's vowels one after the other, as loud as the voice is
function singing(song, t) {
  const level = read(song.voice, 50 * (t + .02)); if (!(level > .06)) return null;
  const at = t + song.shift, line = song.lyrics.find(l => at < l.end + .1); if (!line || at < line.start - .1) return null;
  const word = line.words?.find(w => at < w.e + .06); if (!word || at < word.t - .06) return null;
  const letters = String(word.w).toLowerCase(), found = letters.match(/[aäáàâeéèêiíîyoóôöuúüù]+/g) || ["e"], u = clamp((at - word.t) / Math.max(.08, word.e - word.t)) * found.length, i = Math.min(found.length - 1, Math.floor(u));
  const loud = level ** .6, out = {}, say = (v, w) => { const s = v === "ou" || v === "oo" ? "U" : VOWELS[v[0]] || "E"; out[s] = (out[s] || 0) + w * loud; }, soon = ease((u - i - .7) / .3);
  say(found[i], found[i + 1] ? 1 - soon : 1); if (found[i + 1]) say(found[i + 1], soon);
  const first = 1 - clamp((at - word.t) / .09); if (first > 0 && /^[mbp]/.test(letters)) out.PP = first; else if (first > 0 && /^[fvw]/.test(letters)) out.FF = first;
  if (out.PP || out.FF) for (const k of ["aa", "E", "I", "O", "U"]) if (out[k]) out[k] *= 1 - first;
  out.jaw = .28 * loud * (1 - (out.PP || 0)); return out;
}
// Blinks, every few seconds, and when the eyes go elsewhere
const shut = (t, who) => { const n = Math.floor(t / 2.6), at = 2.6 * n + 2.2 * chance("blink", who, n), u = (t - at) / .17, twice = chance("twice", who, n) > .8 ? (t - at - .26) / .17 : -1; return Math.max(u > 0 && u < 1 ? Math.sin(Math.PI * u) : 0, twice > 0 && twice < 1 ? Math.sin(Math.PI * twice) : 0); };
// The front dancer's lips follow the words, softly: the middle of five looks at a fifth of a second
function lips(song, t) { const out = {}; for (const d of [-.08, -.04, 0, .04, .08]) for (const [k, v] of Object.entries(singing(song, t + d) || {})) out[k] = (out[k] || 0) + v / 5; return out; }
// What a real dancer's face did while dancing, read from a film: one recording for about nine seconds, then over into another
function mood(kind, t, who) {
  const all = moves.faces[kind], n = t / 9 + .37 * who, k = Math.floor(n), over = ease((n - k - .88) / .12);
  const at = k => { const r = all[Math.floor(chance("face", kind, who, k) * all.length)], x = 15 * (t + 3.7 * who) % r[0].length, i = Math.floor(x), next = (i + 1) % r[0].length; return r.map(c => mix(c[i], c[next], x - i) / 100); };
  const a = at(k), b = over ? at(k + 1) : a; return Object.fromEntries(moves.faces.shapes.map((s, i) => [s, mix(a[i], b[i], over)]));
}
const towards = (face, other, w) => { for (const k of new Set([...Object.keys(face), ...Object.keys(other)])) face[k] = mix(face[k] || 0, other[k] || 0, w); return face; };
const WOW = { wide: .9, browL: 1, browR: 1, browIn: .9, O: .75, jaw: .3 }, LAUGH = { smileL: .92, smileR: .92, grin: .5, squint: 1, jaw: .48, browL: .3, browR: .3, browIn: .1, blinkL: .32, blinkR: .32 }, CHEEKY = { smileL: .95, smileR: .3, browL: .9, squint: .3, grin: .2 };
const HIGH = { aa: .75, jaw: .42, browIn: .8, browL: .5, browR: .5, smileL: .3, smileR: .3, squint: .3 }, TOUGH = { smileL: .7, smileR: .25, frown: .45, squint: .45, grin: .3, browL: .35 };
// top: 0..1, how far into a high moment of the song; soon: 0..1, one is about to come
function expression(p, frozen, b, t, who, f, song, top, soon) {
  const blink = shut(t, who);
  if (frozen) { const held = { ...[WOW, LAUGH, CHEEKY][(who + Math.round(p.from / 8)) % 3] }; for (const k of ["blinkL", "blinkR"]) held[k] = Math.max(held[k] || 0, blink); return held; }
  let voice = 0; for (const d of [-.4, -.2, 0, .2, .4]) voice += read(song.voice, 50 * (t + d)) / 5; voice = ease(voice / .25);
  const out = mood("happy", t, who), sing = who ? mood("singing", t, who) : lips(song, t), warm = .6 + .4 * f.force, now = ease(Math.min(b - p.from, p.to - b) / .5);
  if (who) towards(out, sing, .7 * voice);
  for (const k of ["smileL", "smileR"]) out[k] = warm * (.4 + .55 * out[k]);  // nobody looks bored on this stage
  out.grin = .3 * (out.smileL + out.smileR) / 2 + .6 * out.grin; out.jaw *= .55; out.frown *= .2; out.O *= .5; out.squint = .45 * out.smileL + .4 * out.squint; out.blinkL = out.blinkR = .16 * out.squint;  // the eyes smile too
  for (const k of ["browL", "browR", "browIn"]) out[k] = 1.4 * out[k] + .22 * f.high * f.force + (p.cue ? .25 * now : 0);
  if (!who) { const said = clamp(2.5 * ((sing.aa || 0) + (sing.E || 0) + (sing.I || 0) + (sing.O || 0) + (sing.U || 0) + (sing.PP || 0) + (sing.FF || 0))), round = clamp((sing.O || 0) + (sing.U || 0) + (sing.PP || 0));
    out.jaw *= 1 - said; out.O *= 1 - said; out.grin *= 1 - .5 * said; out.smileL *= 1 - .5 * round; out.smileR *= 1 - .5 * round;
    for (const [k, v] of Object.entries(sing)) out[k] = (out[k] || 0) + (k === "jaw" ? .6 : .75) * v; }
  if (FIERCE.has(p.move)) towards(out, TOUGH, .7 * now);
  if (soon) towards(out, WOW, .7 * soon);
  if (top) towards(out, p.high && !who ? HIGH : LAUGH, .9 * top);
  const closed = p.high && !who ? .8 * ease((top - .6) / .4) : 0;  // on a high note a singer closes the eyes
  out.blinkL = Math.max(out.blinkL, blink, closed); out.blinkR = Math.max(out.blinkR, blink, closed); return out;
}

// ---------------------------------------------------------------- the stage

const LIGHTS = { neon: [0xff4fb8, 0x57e6ff], stage: [0xff3b4f, 0xffb13b], pub: [0xc9a045, 0x2f9c68], daylight: [0xffd9a0, 0x9fe0ff], halloween: [0xff7a1a, 0x8a3cff] };
const PLACES = [[0, 0], [-1.12, -1.2], [1.12, -1.2]];  // the middle, in front, then left and right as the room sees it

// The light a hand leaves behind it: which hand, which way, at a glance
function trail(scene, cam) {
  const N = 22, g = new T.BufferGeometry(), at = new Float32Array(N * 6), alpha = new Float32Array(N * 2), index = [];
  for (let i = 0; i < N - 1; i++) index.push(2 * i, 2 * i + 1, 2 * i + 2, 2 * i + 1, 2 * i + 3, 2 * i + 2);
  g.setAttribute("position", new T.BufferAttribute(at, 3)); g.setAttribute("a", new T.BufferAttribute(alpha, 1)); g.setIndex(index);
  const m = new T.ShaderMaterial({ transparent: true, depthWrite: false, side: T.DoubleSide, blending: T.AdditiveBlending, uniforms: { c: { value: new T.Color() } },
    vertexShader: "attribute float a; varying float k; void main(){ k = a; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.); }", fragmentShader: "uniform vec3 c; varying float k; void main(){ gl_FragColor = vec4(c, k); }" });
  const band = new T.Mesh(g, m), v = V(), side = V(); band.frustumCulled = false; scene.add(band); let past = [];
  return { color: c => m.uniforms.c.value.set(c), clear: () => { past = []; }, push(p, t) {
    if (past.length && (t < past[0].t || t > past[0].t + .5)) past = [];
    past.unshift({ p: p.clone(), t }); past = past.filter(x => t - x.t < .38).slice(0, 60);
    for (let i = 0; i < N; i++) {
      const want = t - i / (N - 1) * .36; let j = past.findIndex(x => x.t <= want); if (j < 0) j = past.length - 1;
      const b = past[j], a = past[Math.max(0, j - 1)], c = past[Math.min(past.length - 1, j + 1)], u = a.t > b.t ? clamp((want - b.t) / (a.t - b.t)) : 0; v.copy(b.p).lerp(a.p, u); side.copy(a.p).sub(c.p);
      const speed = side.length() / Math.max(.008, a.t - c.t); side.cross(cam.position.clone().sub(v)).normalize().multiplyScalar(.045 * (1 - i / N));
      at.set([v.x + side.x, v.y + side.y, v.z + side.z, v.x - side.x, v.y - side.y, v.z - side.z], 6 * i); alpha[2 * i] = alpha[2 * i + 1] = .7 * (1 - i / (N - 1)) ** 1.5 * clamp(speed / 2 - .3);
    }
    g.attributes.position.needsUpdate = g.attributes.a.needsUpdate = true; } };
}

export async function openStage(canvas) {
  const r = new T.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: "high-performance" });  // throws where there is no WebGL: the song plays as music then
  r.toneMapping = T.ACESFilmicToneMapping; r.toneMappingExposure = 1.15; r.shadowMap.enabled = true; r.shadowMap.type = T.PCFShadowMap;
  const { CHARACTERS, character } = await import("./characters/cast.js"); moves ||= await openMoves(); arms = moves.joints.flatMap((j, i) => /(Arm|ForeArm)$/.test(j) ? [i] : []);
  const scene = new T.Scene(), cam = new T.PerspectiveCamera(27, 16 / 9, .1, 60), flat = (mat, size, y) => { const m = new T.Mesh(new T.PlaneGeometry(size, size), mat); m.rotation.x = -Math.PI / 2; m.position.y = y; scene.add(m); return m; };
  scene.add(new T.HemisphereLight(0xffffff, 0x40404a, 1.1));
  const spark = new T.DirectionalLight(0xfff4e8, .7); spark.position.set(.9, 2.3, 5); scene.add(spark);  // from where the room is: it shines in the eyes
  const foot = new T.DirectionalLight(0xffe6d6, .75); foot.position.set(-.5, -1.2, 5); scene.add(foot);  // from the edge of the stage: under brows, noses and laughing lips
  const key = new T.SpotLight(0xfff1dd, 62, 14, .42, .6, 1.8); key.position.set(1.4, 4.6, 4); key.target.position.set(0, .8, 0); key.castShadow = true; key.shadow.mapSize.set(1024, 1024); key.shadow.bias = -.0008; key.shadow.radius = 5; scene.add(key, key.target);
  const rims = [-1, 1].map(s => { const l = new T.SpotLight(0xffffff, 70, 12, .5, .8, 1.8); l.position.set(2.6 * s, 2.6, -2.6); l.target.position.set(0, 1.1, 0); scene.add(l, l.target); return l; });
  const soft = document.createElement("canvas"); soft.width = soft.height = 256; { const c = soft.getContext("2d"), a = c.createRadialGradient(128, 128, 0, 128, 128, 128); a.addColorStop(0, "#ffff"); a.addColorStop(.45, "#fff7"); a.addColorStop(1, "#fff0"); c.fillStyle = a; c.fillRect(0, 0, 256, 256); }
  const dot = new T.CanvasTexture(soft), shadowOf = PLACES.map(([x, z]) => { const m = flat(new T.MeshBasicMaterial({ map: dot, color: 0, transparent: true, opacity: .8, depthWrite: false }), 1.1, .002); m.position.x = x; m.position.z = z; m.visible = false; return m; });  // the simple shadows of a slow computer
  flat(new T.MeshBasicMaterial({ map: dot, color: 0, transparent: true, opacity: .75, depthWrite: false }), 9, -.004);
  const pool = flat(new T.MeshBasicMaterial({ map: dot, transparent: true, opacity: .3, blending: T.AdditiveBlending, depthWrite: false }), 4.6, -.002), floor = flat(new T.ShadowMaterial({ opacity: .55 }), 9, 0); floor.receiveShadow = true;
  const beams = [-2.2, -.8, .8, 2.2].map(x => {
    const h = 6, g = new T.CylinderGeometry(.06, .95, h, 40, 1, true), m = new T.ShaderMaterial({ transparent: true, depthWrite: false, side: T.DoubleSide, blending: T.AdditiveBlending, uniforms: { c: { value: new T.Color() }, a: { value: .3 } },
      vertexShader: "varying float y; varying vec3 n, v; void main(){ y = uv.y; vec4 p = modelViewMatrix * vec4(position, 1.); n = normalMatrix * normal; v = -p.xyz; gl_Position = projectionMatrix * p; }", fragmentShader: "uniform vec3 c; uniform float a; varying float y; varying vec3 n, v; void main(){ float f = pow(abs(dot(normalize(n), normalize(v))), 2.5); gl_FragColor = vec4(c, a * f * y * y); }" });
    const o = new T.Group(), k = new T.Mesh(g, m); k.position.y = -h / 2; o.add(k); o.position.set(x, 5, -1.6); scene.add(o); return Object.assign(o, { m }); });
  const trails = [trail(scene, cam), trail(scene, cam)]; let team = [], names = [], busy = Promise.resolve(), look = "", near = 0, slow = 0, last = 0, pace = [];

  // Who dances: people and characters, everybody once before anybody comes again. Father Christmas only comes in December.
  const mixed = list => [...list].sort(() => Math.random() - .5), folk = mixed(PEOPLE), crowd = mixed(CHARACTERS); let crew = Math.floor(5 * Math.random());
  const some = (list, not) => { const x = list.find(x => !not.includes(x) && (x !== "santa" || new Date().getMonth() === 11)); list.push(...list.splice(list.indexOf(x), 1)); return x; };
  const free = d => d.root.traverse(o => { o.geometry?.dispose(); o.skeleton?.dispose(); for (const m of [o.material || []].flat()) { for (const k in m) if (m[k]?.isTexture && k !== "envMap") m[k].dispose(); m.dispose(); } });
  // `wish`: who dances in the middle, left and right, "" for anybody. `now`: in the middle of a dance, so whoever isn't asked for stays
  async function change(wish, now) {
    const kinds = ["cpp", "pcc", "cpc", "pcp", "ccc"][now ? 0 : crew++ % 5], who = PLACES.map((_, i) => PEOPLE.includes(wish[i]) || CHARACTERS.includes(wish[i]) ? wish[i] : "");
    if (now) names.forEach((n, i) => { if (!who[i] && !who.includes(n)) who[i] = n; });
    who.forEach((n, i) => { if (!n) who[i] = some(kinds[i] === "p" ? folk : crowd, who); });
    const next = await Promise.all(who.map((n, i) => n === names[i] ? team[i] : PEOPLE.includes(n) ? person(n) : character(n, r))), fresh = next.filter(p => !team.includes(p));
    team.forEach(p => { if (!next.includes(p)) { scene.remove(p.root); free(p); } }); team = next; names = who; team.forEach((p, i) => { p.root.position.set(PLACES[i][0], 0, PLACES[i][1]); p.root.visible = !i || slow < 2; scene.add(p.root); }); trails.forEach(t => t.clear());
    fresh.forEach(p => { p.wear(p.stand(inPart([{ from: 0, to: 9, base: 0, move: "ready" }], { from: 0, to: 9, base: 0, move: "ready" }, 0, 0))); p.face?.({}); p.swing?.(0); }); await r.compileAsync(scene, cam); r.render(scene, cam); last = -1e4;  // the first picture is the slow one
    return who;
  }
  const cast = (wish = [], now = false) => busy = busy.catch(() => {}).then(() => change(wish, now));  // one after the other
  // A computer that can't follow gets simpler pictures: first without the soft shadows and less sharp, then one dancer alone.
  function level() {
    const now = performance.now(), gap = now - last; last = now; if (gap > 3000) { pace = []; return; }
    pace.push(gap); const sum = pace.reduce((a, b) => a + b, 0); if (pace.length < 60 && sum < 3000) return;
    if (sum / pace.length > 36 && slow < 2) { slow++; key.castShadow = false; shadowOf.forEach((m, i) => { m.visible = !i || slow < 2; }); team.forEach((p, i) => { p.root.visible = !i || slow < 2; }); }
    pace = [];
  }
  function size() {
    const k = Math.min(devicePixelRatio || 1, 1080 / innerHeight) * [1, .75, .6][slow], w = Math.round(canvas.clientWidth * k), h = Math.round(canvas.clientHeight * k);
    if (w && h && (canvas.width !== w || canvas.height !== h)) { r.setPixelRatio(1); r.setSize(w, h, false); cam.aspect = w / h; cam.updateProjectionMatrix(); }
  }
  function draw(parts, b, t, song, wanted) {
    level(); size();
    if (look !== wanted) { look = wanted; const [a, c] = own(LIGHTS, look) ? LIGHTS[look] : LIGHTS.pub; rims[0].color.set(a); rims[1].color.set(c); pool.material.color.set(a); beams.forEach((o, i) => o.m.uniforms.c.value.set(i % 2 ? c : a)); trails.forEach((x, i) => x.color(i ? c : a)); }
    const p = parts.find(p => b < p.to) || parts[parts.length - 1], frozen = p.move === "freeze", u = frozen ? clamp((b - p.from) / (p.to - p.from)) : 0, f = frozen ? null : feel(song, b);
    // the high moments: `top` comes and goes with a high note or a lift-off, `soon` is the breath before the lift-off
    const top = p.high || p.lift ? ease(Math.min((b - p.from + .3) / .8, (p.to - b) / .8)) : 0, next = parts.find(q => q.lift && q.from > b && q.from < b + 2), soon = next && !frozen ? ease(1 - (next.from - b) / 2) : 0, flash = p.lift ? Math.exp(-.7 * (b - p.from)) : 0;
    // the camera: a slow sway, closer in the chorus, and once around the dancers while they are frozen
    const side = Math.round(p.from / 8) % 2 ? 1 : -1; near += ((p.big ? 1 : 0) + top - near) * (top ? .06 : .02);
    const far = 5.6 - .25 * near - .7 * Math.sin(Math.PI * u), turn = frozen ? side * 1.15 * Math.sin(Math.PI * ease(u)) : .1 * Math.sin(b * Math.PI / 32);
    cam.position.set(far * Math.sin(turn), 1.25 - .55 * Math.sin(Math.PI * u) - .15 * near, far * Math.cos(turn) - .4 * Math.sin(Math.PI * u)); cam.lookAt(0, 1.06, -.4 * Math.sin(Math.PI * u));
    team.forEach((d, i) => {
      if (!d.root.visible) return;
      const me = WAYS[i], mine = b - me.late * song.bpm / 60, g = feel(song, frozen ? p.from : mine);
      const s = d.stand(pose(parts, frozen ? b : mine, i, .6 + .4 * ease(read(song.loud, frozen ? p.from : b) / .45)));
      if (frozen && i === 2) for (const n of ["Pelvis", "Spine", "Spine1", "Spine2", "Neck", "Head"]) s.W[n].premultiply(about(Z, .9 * Math.sin(5 * t) * u));  // one of them nearly topples
      const glance = !frozen && chance("eyes", i, Math.floor(b / 8)) > .72 && b % 8 < 3.5, at = p.high ? V(PLACES[i][0], 1.35 + 1.6 * top, 4) : glance ? V(PLACES[(i + 1) % 3][0], 1.5, PLACES[(i + 1) % 3][1] + .6) : V(.8 * Math.sin(.21 * t + 2 * i), 1.35, 5.5);  // now and then to each other
      d.look(s, at, frozen ? 0 : glance ? .35 : .5); d.wear(s); d.face?.(expression(p, frozen, b, t, i, g, song, top, soon)); d.swing?.(t); d.alive?.(t);
    });
    if (team[0]) { team[0].root.updateMatrixWorld(true); ["R_Finger2", "L_Finger2"].forEach((k, i) => trails[i].push((team[0].by[k] || team[0].by[k.slice(0, 2) + "Hand"]).getWorldPosition(V()), t)); }
    const hit = f ? f.low : 0; beams.forEach((c, i) => { c.rotation.z = .28 * Math.sin(b * Math.PI / 8 + i * 1.7) - .06 * (i - 1.5); c.m.uniforms.a.value = frozen ? .08 : (.16 + .22 * hit * f.force) * (1 - .7 * soon) + .4 * flash + .12 * top; }); pool.material.opacity = (.2 + .18 * hit) * (1 - .6 * soon) + .35 * flash + .1 * top;
    r.render(scene, cam);
  }
  return { cast, draw, get level() { return slow; }, scene, cam, r, team: () => team, who: () => names };
}

// for the characters
export { BONES, FINGERS, PEOPLE, Q, V, clamp, ease, finger, load, mix, moves, opened, person, rigged, turnTo };
