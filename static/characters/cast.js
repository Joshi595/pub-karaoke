// Everybody on the dance floor who isn't one of the people. They dance the same recorded movements as the people do.
import * as T from "../vendor/three/three.module.js";
import { avatar } from "./avatars.js";
import { make as guests } from "./guests.js";
import { make as made } from "./made.js";

// arms: room for a belly under them; tall: metres; nod: how far a long snout points down
const AVATARS = {
  tiger: { nod: .15 }, lizard: { arms: .15, nod: .3 }, tvkid: {}, pumpkin: {}, pig: { arms: .3 }, cyclops: { arms: .25 }, robot: { rough: .3, metal: .5 }, badbot: {}, pineapple: {}, yeti: { arms: .15 }, possum: { nod: .4 }, dino: { arms: .2, nod: .4, tall: 1.5 },
  brain: {}, cat: { arms: .2, tall: 1.6 }, shark: { arms: .3, nod: .35, tall: 1.4 }, bunny: {}, streettv: { tall: 1.7 },
};
const DARK = ["xray", "neon", "lava"];  // these shine by themselves
export const CHARACTERS = [...Object.keys(guests), ...Object.keys(made), ...Object.keys(AVATARS)];

// What glass, foil and mirrors show: the lamps of a photo studio
let lamps = null;
function studio(r) {
  if (lamps) return lamps;
  const s = new T.Scene(), box = (color, k, x, y, z, w, h) => { const m = new T.Mesh(new T.PlaneGeometry(w, h), new T.MeshBasicMaterial({ color: new T.Color(color).multiplyScalar(k), side: T.DoubleSide })); m.position.set(x, y, z); m.lookAt(0, 0, 0); s.add(m); };
  s.background = new T.Color(0x55555f); box(0xffffff, 9, 0, 5, 3, 5, 2); box(0xffffff, 7, -5, 2, 2, 1.5, 5); box(0xffffff, 6, 5, 2, 1, 1.5, 5); box(0xffe0c0, 3, 0, -1, 6, 6, 1); box(0xffffff, 6, 3, 3, -5, 2, 3); box(0x101018, 1, -2, 1, 5, .8, 3);
  const g = new T.PMREMGenerator(r); lamps = g.fromScene(s, .015).texture; g.dispose(); return lamps;
}
export async function character(name, r) {
  const d = await (guests[name] || made[name] || (() => avatar(name, AVATARS[name])))({ r }), light = studio(r);
  d.root.traverse(o => { for (const m of [o.material || []].flat()) if (m.isMeshStandardMaterial && !m.envMap) { m.envMap = light; m.envMapIntensity = DARK.includes(name) ? .25 : .45; } });
  return d;
}
