// The recorded movement on any body whose bones stand in a T or hang down beside it, however long its legs are.
//   rig(root, by): `by` names its bones as in dancers.js, `root` stands straight and faces the room; arms: room for a belly, nod: a long snout points down a little
import * as T from "../vendor/three/three.module.js";
import { BONES, FINGERS, Q, V, clamp, finger, moves, turnTo } from "../dancers.js";

const down = V(0, -1), LEG = .8553, ANKLE = .068, SIDE = .095;  // of the recorded dancers
export function rig(root, by, { arms = 0, nod = 0 } = {}) {  // by: { Pelvis, Spine, ... : a bone }; root stands straight, facing +z
  root.updateMatrixWorld(true); const at = {}, rest = {}, inv = root.getWorldQuaternion(Q()).invert(), o = root.getWorldPosition(V());
  for (const n in by) { at[n] = by[n].getWorldPosition(V()).sub(o); rest[n] = by[n].getWorldQuaternion(Q()); }
  const ideal = { UpperArm: V(1), Forearm: V(1), Thigh: down, Calf: down }, next = { UpperArm: "Forearm", Forearm: "Hand", Thigh: "Calf", Calf: "Foot" };
  for (const n in by) { const [, s, part] = /^([LR]_)?(.*)$/.exec(n); if (!s || !ideal[part] || !by[s + next[part]]) continue; const d = at[s + next[part]].clone().sub(at[n]).normalize(), w = ideal[part].clone(); if (s === "R_") w.x *= -1; rest[n].premultiply(Q().setFromUnitVectors(d, w)); }
  for (const s of ["L_", "R_"]) { if (!at[s + "Finger2"] || !at[s + "Hand"]) continue; const q = Q().setFromUnitVectors(at[s + "Finger2"].clone().sub(at[s + "Hand"]).normalize(), V(s === "L_" ? 1 : -1)); for (const n in by) if (n.startsWith(s + "Finger") || n === s + "Hand") rest[n].premultiply(q); }
  const mid = at.L_Thigh.clone().add(at.R_Thigh).multiplyScalar(.5), hipOff = mid.clone().sub(at.Pelvis), side = Math.abs(at.L_Thigh.x - at.R_Thigh.x) / 2, thigh = at.L_Thigh.distanceTo(at.L_Calf), calf = at.L_Calf.distanceTo(at.L_Foot), scale = (thigh + calf) / LEG, lift = at.L_Foot.y - ANKLE * scale, long = thigh + calf, home = mid.z;
  const J = {}, order = Object.keys(by).sort((a, b) => depth(by[a]) - depth(by[b])); function depth(b) { let n = 0; while (b = b.parent) n++; return n; }
  const fixed = Object.fromEntries(order.map(n => { let p = by[n].parent; const chain = []; while (p && !order.some(k => by[k] === p) && p !== root.parent) { chain.push(p); p = p.parent; } const up = order.find(k => by[k] === p); return [n, { up, q: up ? by[up].getWorldQuaternion(Q()).invert().multiply(by[n].parent.getWorldQuaternion(Q())) : by[n].parent.getWorldQuaternion(Q()) }]; }));
  const names = moves.joints.map(j => BONES[j]);
  return { look: turnTo(root, at.Head.y - at.Pelvis.y, nod), stand(p) {
    const W = {}; names.forEach((n, i) => { W[n] = p.q[i].clone(); }); const hip = p.hip.clone().multiplyScalar(scale); hip.y += lift; hip.z += home; W.Spine1 ||= W.Spine;
    if (arms) for (const [s, k] of [["L_", 1], ["R_", -1]]) { const d = V(k).applyQuaternion(W[s + "UpperArm"]), low = clamp(-d.y * 1.2 - .2); const t = Q().setFromAxisAngle(V(0, 0, 1), k * arms * low); for (const n of ["UpperArm", "Forearm", "Hand"]) W[s + n].premultiply(t); }  // room for a belly
    for (const [s, w] of [["L_", 0], ["R_", 1]]) for (const i of FINGERS) ["", "1", "2"].forEach((e, k) => { W[`${s}Finger${i}${e}`] = W[s + "Hand"].clone().multiply(finger(p.hands[w], !w, i, k)); });
    const across = V(1).applyQuaternion(W.Pelvis).setY(0).normalize();
    for (const [s, i, sign] of [["L_", 0, 1], ["R_", 1, -1]]) {
      const from = V(sign * side).applyQuaternion(W.Pelvis).add(hip), foot = p.feet[i].clone().multiplyScalar(scale).addScaledVector(across, sign * (side - SIDE * scale)); foot.y += lift; foot.z += home;
      const d = foot.sub(from), L = Math.min(d.length(), long * .9995); d.normalize(); const k = down.clone().applyQuaternion(W[s + "Thigh"]), bend = k.addScaledVector(d, -k.dot(d)); if (bend.lengthSq() < 1e-8) bend.set(0, 0, 1).applyQuaternion(W.Pelvis); bend.normalize();
      const c = clamp((thigh ** 2 + L * L - calf ** 2) / (2 * thigh * L), -1, 1), knee = from.clone().addScaledVector(d, thigh * c).addScaledVector(bend, thigh * Math.sqrt(Math.max(0, 1 - c * c))), end = from.clone().addScaledVector(d, L);
      for (const [n, a, b] of [["Thigh", from, knee], ["Calf", knee, end]]) W[s + n].premultiply(Q().setFromUnitVectors(down.clone().applyQuaternion(W[s + n]).normalize(), b.clone().sub(a).normalize()));
    }
    return { W, hip };
  }, wear({ W, hip }) {
    const world = {}; for (const n of order) { if (!W[n]) { const u = fixed[n].up; W[n] = u ? W[u].clone() : Q(); } const q = world[n] = W[n].clone().multiply(rest[n]), f = fixed[n]; by[n].quaternion.copy((f.up ? world[f.up].clone().multiply(f.q) : f.q.clone()).invert().multiply(q)); }
    const pel = hip.sub(hipOff.clone().applyQuaternion(W.Pelvis)).add(root.getWorldPosition(V())); by.Pelvis.parent.worldToLocal(pel); by.Pelvis.position.copy(pel);
  } };
}
