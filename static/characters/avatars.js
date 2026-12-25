// The free characters: 17 of the 100Avatars R3 (CC0). Each is one file in dancers/avatars/, packed from its VRM: a header as
// JSON, then for every mesh its places, normals, picture places, bones, weights, corners, bones at rest and mouth shapes, then
// its pictures as WebP. What hangs on them (ears, tails) swings.
import * as T from "../vendor/three/three.module.js";
import { Q, V, clamp, load, opened } from "../dancers.js";
import { rig } from "./rig.js";

// A dark line round the figure, as in a cartoon
const outline = (mesh, width, color = 0x0a0810) => { const m = new T.MeshBasicMaterial({ color, side: T.BackSide }); m.onBeforeCompile = s => { s.vertexShader = s.vertexShader.replace("#include <skinning_vertex>", "#include <skinning_vertex>\n vec3 on_ = normal;\n #ifdef USE_SKINNING\n on_ = mat3(bindMatrixInverse) * mat3(boneMatX * skinWeight.x + boneMatY * skinWeight.y + boneMatZ * skinWeight.z + boneMatW * skinWeight.w) * mat3(bindMatrix) * normal;\n #endif\n transformed += normalize(on_) * " + width.toFixed(5) + ";"); };
  const o = new T.SkinnedMesh(mesh.geometry, m); o.bind(mesh.skeleton, mesh.bindMatrix); o.morphTargetInfluences = mesh.morphTargetInfluences; o.morphTargetDictionary = mesh.morphTargetDictionary; o.frustumCulled = false; mesh.parent.add(o); return o; };

export async function avatar(name, opt = {}) {
  const buffer = await load(`avatars/${name}.bin`), [head, start] = opened(buffer), root = new T.Group(), turn = new T.Group(), skins = [], shapes = {}; let at = start; turn.rotation.y = Math.PI; root.add(turn);  // a VRM looks away from the room
  const take = (Kind, count) => { const a = new Kind(buffer, at, count); at += a.byteLength + 3 & ~3; return a; }, float = (Kind, count, by) => Float32Array.from(take(Kind, count), by);
  const nodes = head.nodes.map(([, bone, ...n]) => { const o = bone ? new T.Bone() : new T.Group(); o.position.fromArray(n); o.quaternion.fromArray(n, 3).normalize(); o.scale.fromArray(n, 7); return o; }); head.nodes.forEach(([up], i) => (up < 0 ? turn : nodes[up]).add(nodes[i])); root.updateMatrixWorld(true);
  const parts = head.meshes.map(m => {
    const n = m.verts, g = new T.BufferGeometry(), put = (key, a, k) => g.setAttribute(key, new T.BufferAttribute(a, k)), P = float(Uint16Array, 3 * n, (v, i) => m.lo[i % 3] + v / 65535 * m.wide[i % 3]); put("position", P, 3); put("normal", float(Int8Array, 3 * n, v => v / 127), 3); put("uv", take(Float32Array, 2 * n).slice(), 2);
    if (m.joints) { put("skinIndex", take(Uint8Array, 4 * n).slice(), 4); put("skinWeight", float(Uint8Array, 4 * n, v => v / 255), 4); } g.setIndex(new T.BufferAttribute(take(Uint16Array, 3 * m.tris).slice(), 1));
    const rest = m.joints && take(Float32Array, 16 * m.joints.length).slice(); g.morphTargetsRelative = true;
    if (m.morphs.length) g.morphAttributes.position = m.morphs.map(([, count, far]) => { const who = take(Uint16Array, count), by = take(Int16Array, 3 * count), d = new Float32Array(3 * n); who.forEach((v, i) => { for (let k = 0; k < 3; k++) d[3 * v + k] = by[3 * i + k] / 32767 * far; }); return new T.BufferAttribute(d, 3); });
    const o = m.joints ? new T.SkinnedMesh(g) : new T.Mesh(g); nodes[m.node].add(o); if (m.joints) o.bind(new T.Skeleton(m.joints.map(j => nodes[j]), m.joints.map((_, j) => new T.Matrix4().fromArray(rest, 16 * j))), new T.Matrix4());
    m.morphs.forEach(([key], i) => (shapes[key] ||= []).push([o, i])); o.frustumCulled = false; o.castShadow = o.receiveShadow = true; skins.push(o); return [o, m]; });
  const pictures = await Promise.all(head.pictures.map(size => { const bytes = new Uint8Array(buffer, at, size); at += size; return size ? createImageBitmap(new Blob([bytes], { type: "image/webp" })) : null; }));
  const picture = (i, color) => { if (i < 0) return null; const t = new T.Texture(pictures[i]); t.flipY = false; t.wrapS = t.wrapT = T.RepeatWrapping; t.anisotropy = 8; if (color) t.colorSpace = T.SRGBColorSpace; t.needsUpdate = true; return t; };
  for (const [o, m] of parts) { const glow = picture(m.glow, true); o.material = new T.MeshStandardMaterial({ color: 0xdedede, map: picture(m.map, true), normalMap: picture(m.bumps), emissiveMap: glow, emissive: glow ? 0xffffff : 0, emissiveIntensity: 1.4, roughness: opt.rough ?? .62, metalness: opt.metal ?? 0, alphaTest: m.alpha, side: m.both ? T.DoubleSide : T.FrontSide }); }
  const box = new T.Box3().setFromObject(turn, true), k = (opt.tall || 1.75) / (box.max.y - box.min.y); turn.scale.setScalar(k); turn.position.y = -box.min.y * k; root.updateMatrixWorld(true);
  const by = Object.fromEntries(Object.entries(head.by).map(([n, i]) => [n, nodes[i]])); if (!by.Spine2 && by.Spine1) { by.Spine2 = by.Spine1; delete by.Spine1; }
  skins.forEach(o => { if (o.isSkinnedMesh) outline(o, .0055 / k); });
  function face(w) { for (const o of skins) o.morphTargetInfluences?.fill(0); const open = clamp((w.aa || 0) + .5 * (w.jaw || 0) + (w.O || 0) + (w.E || 0) + (w.I || 0) + (w.U || 0)), set = (n, x) => { for (const [o, i] of shapes[n] || []) o.morphTargetInfluences[i] = Math.min(1, o.morphTargetInfluences[i] + x); };
    set("a", (w.aa || 0) * .9 + .4 * (w.jaw || 0)); set("o", w.O || 0); set("e", w.E || 0); set("i", w.I || 0); set("u", w.U || 0); set("joy", clamp(.55 * ((w.smileL || 0) + (w.smileR || 0))) * (1 - .7 * open)); const b = Math.max(w.blinkL || 0, w.blinkR || 0); if (b > .02) { for (const [o, i] of shapes.blink || []) o.morphTargetInfluences[i] = Math.max(o.morphTargetInfluences[i], b); } }
  const springs = []; for (const [i, drag, stiff, fall] of head.springs) { const chain = b => { const c = b.children.find(x => x.isBone); springs.push({ b, axis: c ? c.position.clone() : b.position.clone().normalize().multiplyScalar(.07 / k), q: b.quaternion.clone(), g: { dragForce: drag, stiffiness: stiff, gravityPower: fall } }); if (c) b.children.filter(x => x.isBone).forEach(chain); }; chain(nodes[i]); }
  let last = null;
  function swing(t) { root.updateMatrixWorld(true); const dt = last === null ? 0 : clamp(t - last, 0, .05); last = t;
    for (const s of springs) { const at = s.b.getWorldPosition(V()), pq = s.b.parent.getWorldQuaternion(Q()), L = s.b.parent.localToWorld(s.b.position.clone().add(s.axis.clone().applyQuaternion(s.q))).distanceTo(at) || .01, still = s.axis.clone().applyQuaternion(s.q).applyQuaternion(pq).normalize();
      if (!s.now || !dt) { s.now = at.clone().addScaledVector(still, L); s.was = s.now.clone(); s.b.quaternion.copy(s.q); continue; }
      const drag = clamp(s.g.dragForce ?? .4, .1, .9), n = s.now.clone().add(s.now.clone().sub(s.was).multiplyScalar(1 - drag)).addScaledVector(still, dt * (s.g.stiffiness ?? 1) * .9).add(V(0, -1).multiplyScalar(dt * (s.g.gravityPower || 0))); n.sub(at).normalize().multiplyScalar(L).add(at); s.was = s.now; s.now = n;
      const to = n.clone().sub(at).normalize(), swingQ = Q().setFromUnitVectors(still, to); s.b.quaternion.copy(pq.clone().invert().multiply(swingQ).multiply(pq).multiply(s.q)); s.b.updateMatrixWorld(true); } }
  return { ...rig(root, by, opt), root, by, face, swing };
}
