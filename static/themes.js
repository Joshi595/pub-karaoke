// Song themes for the TV, each a scene drawn on the graphics chip by backdrop.js. Each theme: { cls, main, glow?,
// start(el, ctl) -> { stop(), pause(on) } }. ctl.palette is three CSS colours from the cover, ctl.seed the song slug;
// on the TV also ctl.motion, ctl.bands(), ctl.box(), ctl.time() and ctl.scope (see backdrop.js). Phones' strips
// (look.js) pass ctl.banner.
window.THEMES = {};

// Most colourful palette entry, lifted so sung words glow against any background.
function vivid(palette, lightness = 64) {
  const hsl = palette.map(css => {
    const [r, g, b] = css.match(/\d+/g).map(n => n / 255);
    const max = Math.max(r, g, b), min = Math.min(r, g, b), l = (max + min) / 2, d = max - min;
    const s = d === 0 ? 0 : d / (1 - Math.abs(2 * l - 1));
    let h = 0;
    if (d) h = max === r ? ((g - b) / d) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
    return { h: (h * 60 + 360) % 360, s };
  });
  const best = hsl.reduce((a, b) => (b.s > a.s ? b : a));
  return best.s < 0.15 ? "hsl(45 90% 62%)" : `hsl(${Math.round(best.h)} ${Math.max(70, Math.round(best.s * 100))}% ${lightness}%)`;
}

// A scene for backdrop.js: GLSL `main` and an optional quarter-size `glow`, and the CSS colours and fonts it gives the
// song scene (ctl.scope, the TV only: phones keep their page's own colours).
function gpuTheme(cls, shaders, colours) {
  const theme = { cls, ...shaders, start(el, ctl) {
    if (colours && ctl.scope) Object.entries(colours(ctl)).forEach(([k, v]) => ctl.scope.style.setProperty(k, v));
    return BACKDROP.start(el, ctl, theme);
  } };
  return theme;
}

// cover: an aurora in the album's own colours over a dark ridge. Three curtains, far to near, hang from slow wavy
// edges in fine rays; the bass lets them down a little, the mids shift their colour, the highs stir the rays.
// Drawn by backdrop.js: the curtains at quarter size (they are soft anyway), sky, stars and hills at full size.
THEMES.cover = (() => {
  const strong = `
vec3 vivid(vec3 c) {  // the colour at full strength, a little softened, about as bright whatever its hue; grey glows silver
  vec3 w = vec3(0.2126, 0.7152, 0.0722), h = (c + 0.004) / (max(max(c.r, c.g), c.b) + 0.004);
  h = mix(vec3(dot(h, w)), h, 0.85);
  return h * 0.6 / (0.3 + dot(h, w));
}`;
  return {
    cls: "theme-cover",
    glow: strong + `
vec3 curtain(vec2 p, float k, float base, float reach, vec3 low, vec3 high) {
  float t = u_time * (0.012 + 0.004 * k), z = 9.0 * k;
  float x = p.x + 0.6 * noise(vec2(p.x * 0.35 + t, z));  // the curtain folds
  float edge = base + 0.3 * (noise(vec2(x * 0.7 - t * 1.5, z + 5.0)) - 0.5) + 0.08 * (noise(vec2(x * 2.6 + t * 2.0, z + 6.0)) - 0.5)
    - 0.025 * u_music.x;
  float above = p.y - edge;
  float rays = 0.55 * noise(vec2(x * 9.0 + 1.6 * noise(vec2(x * 2.3, z + 2.0)) + t * 3.0, above * 1.5 + z + 3.0))  // rays bunch up
    + 0.45 * noise(vec2(x * 40.0 - t * 4.0 + 0.3 * u_music.z, above * 3.0 + z + 7.0));
  float patchy = smoothstep(0.3, 0.72, noise(vec2(x * 0.9 - t * 0.9, z + 1.0)));  // bright and faint stretches
  float body = smoothstep(-0.02, 0.01, above) * exp(-max(above, 0.0) / reach), hem = exp(-abs(above - 0.006) / 0.016);
  return mix(low, high, smoothstep(0.0, reach * 1.6, above + 0.1 * u_music.y)) * patchy * (body * (0.15 + 1.4 * rays * rays) + 0.6 * hem * rays);
}
vec3 glow(vec2 uv) {
  vec2 p = vec2(uv.x * u_aspect, uv.y);
  vec3 a = vivid(u_c0), b = vivid(u_c1), c = vivid(u_c2);
  vec3 light = 0.5 * curtain(p, 1.0, 0.84, 0.10, b, c) + 0.8 * curtain(p, 2.0, 0.75, 0.16, a, b) + 1.05 * curtain(p, 3.0, 0.66, 0.24, c, a);
  return 1.0 - exp(-light);  // bright edges roll off instead of clipping
}`,
    main: strong + `
vec3 scene(vec2 uv) {
  vec2 p = vec2(uv.x * u_aspect, uv.y);
  vec3 a = vivid(u_c0), c = vivid(u_c2), light = glowAt(uv);
  vec3 col = mix(vec3(0.0004, 0.0005, 0.0009), vec3(0.0012, 0.0016, 0.0035) + 0.003 * a, uv.y) + light;
  float s = texture2D(u_noise, p * 0.3 + 0.31).b;  // stars, fading where the aurora is bright
  col += 0.4 * smoothstep(0.982, 1.0, s) * smoothstep(0.3, 0.75, uv.y) * (1.0 - smoothstep(0.01, 0.08, dot(light, vec3(0.33))))
    * (0.7 + 0.3 * sin(u_time * 1.3 + s * 900.0));
  float ridge = 0.15 + 0.05 * noise(vec2(p.x * 2.2, 40.0)) + 0.015 * noise(vec2(p.x * 9.0, 41.0));
  col += (a + c) * 0.03 * exp(-max(uv.y - ridge, 0.0) * 9.0);  // the aurora's light low over the hills
  col = mix(col, vec3(0.0003, 0.0003, 0.0004), smoothstep(ridge + 0.002, ridge - 0.002, uv.y));
  vec2 v = uv - 0.5;
  return col * (1.0 - 0.5 * dot(v, v));
}`,
    start(el, ctl) {
      if (ctl.scope) Object.entries({ "--sung": vivid(ctl.palette), "--accent": vivid(ctl.palette, 70) }).forEach(([k, v]) => ctl.scope.style.setProperty(k, v));
      return BACKDROP.start(el, ctl, THEMES.cover);
    },
  };
})();

// ballad: a slow night sky; the stars breathe, a warm candle glow rises with the voice, now and then a star falls.
THEMES.ballad = gpuTheme("theme-ballad", {
  glow: `
vec3 glow(vec2 uv) {
  vec2 p = vec2((uv.x - 0.5) * u_aspect, uv.y);
  float warm = exp(-length(vec2(p.x * 0.9, p.y + 0.05)) * 4.0) * (0.5 + 0.5 * u_music.y);  // the candle, with the voice
  float milky = exp(-abs(p.y - 0.78 + 0.18 * p.x) * 9.0) * (0.35 + 0.65 * noise(vec2(p.x * 2.0 - u_time * 0.01, p.y * 3.0)));
  return vec3(0.9, 0.36, 0.08) * warm * 0.55 + vec3(0.16, 0.18, 0.32) * milky * 0.4;
}`,
  main: `
vec3 scene(vec2 uv) {
  vec2 p = vec2(uv.x * u_aspect, uv.y);
  vec3 col = mix(vec3(0.0008, 0.0012, 0.006), vec3(0.002, 0.003, 0.014), uv.y) + glowAt(uv);
  vec2 g = p * 55.0 + vec2(u_time * 0.12, 0.0), cell = floor(g), f = fract(g) - 0.5;  // one star at most per cell, drifting
  vec4 r = texture2D(u_noise, (cell + 0.5) / 256.0);
  float star = step(0.78, r.z) * smoothstep(0.07 + 0.09 * r.w, 0.0, length(f - (r.xy - 0.5) * 0.6));
  col += star * (0.6 + 0.4 * sin(u_time * (0.6 + 1.6 * r.w) + r.x * 40.0)) * vec3(0.8, 0.85, 1.0) * (0.3 + 0.7 * r.w) * smoothstep(0.15, 0.5, uv.y);
  float k = floor(u_time / 11.0), age = fract(u_time / 11.0) * 11.0;  // a falling star every 11 s, for 0.9 s
  vec4 s = texture2D(u_noise, vec2(k + 0.5, 17.5) / 256.0);
  vec2 head = vec2(0.2 + 0.6 * s.x * u_aspect, 0.72 + 0.2 * s.y) + vec2(0.5, -0.2) * age, dir = normalize(vec2(0.5, -0.2));
  vec2 rel = p - head;
  float along = dot(rel, -dir), across = abs(dot(rel, vec2(-dir.y, dir.x)));
  col += step(age, 0.9) * (1.0 - age / 0.9) * smoothstep(0.0025, 0.0, across) * smoothstep(0.16, 0.0, along) * step(0.0, along) * vec3(0.8);
  return col;
}`,
}, () => ({ "--sung": "#FFC98B", "--accent": "#FFC98B", "--title-font": "Fell, Georgia, serif" }));

// rock: embers climb out of the dark with smoke curling behind them; a hit on the beat stokes the fire.
THEMES.rock = gpuTheme("theme-rock", {
  glow: `
vec3 glow(vec2 uv) {
  vec2 p = vec2(uv.x * u_aspect, uv.y);
  float t = u_time * 0.05;
  float smoke = noise(p * 2.2 + vec2(noise(p * 1.3 + t) * 1.5, -t * 2.0)) * noise(p * 4.0 - vec2(0.0, t * 3.0));
  float fire = exp(-uv.y * 4.5) * (0.6 + 0.4 * noise(vec2(p.x * 3.0, u_time * 0.4))) * (0.7 + 0.5 * u_music.x);
  return vec3(0.9, 0.22, 0.03) * fire * 0.6 + vec3(0.08, 0.05, 0.04) * smoke * smoothstep(0.0, 0.6, uv.y);
}`,
  main: `
vec3 scene(vec2 uv) {
  vec2 p = vec2(uv.x * u_aspect, uv.y);
  vec3 col = vec3(0.002, 0.0012, 0.001) + glowAt(uv);
  vec3 size = vec3(0.22, 0.11, 0.06), bright = vec3(0.22, 0.8, 0.45);
  for (int i = 0; i < 3; i++) {  // three layers of embers rising and swaying: big and out of focus up close, then small and far
    float z = float(i), sc = 7.0 + 8.5 * z;
    vec2 g = p * sc - vec2(0.0, u_time * (1.5 - 0.4 * z)), cell = floor(g);
    vec4 r = texture2D(u_noise, (cell + vec2(0.5 + 31.0 * z, 0.5)) / 256.0);
    vec2 f = fract(g) - 0.5 - vec2(0.21 * sin(u_time * 1.3 + r.w * 6.3), 0.0) - (r.xy - 0.5) * 0.4;
    float e = step(0.8 + 0.1 * step(z, 0.5), r.z) * smoothstep(size[i], size[i] * 0.25 * z, length(f)) * smoothstep(0.9, 0.1, uv.y);
    col += e * mix(vec3(1.0, 0.55, 0.12), vec3(1.0, 0.25, 0.04), r.w) * bright[i] * (0.7 + 0.3 * sin(u_time * 5.0 + r.x * 30.0));
  }
  return col;
}`,
}, () => ({ "--sung": "#FF7A1A", "--accent": "#FFB000", "--lyric-font": "Oswald, sans-serif", "--lyric-transform": "uppercase", "--title-font": "Oswald, sans-serif" }));

// neon80s: a sun sliced by scanlines sets over a grid that rushes toward you faster on the beat.
THEMES.neon80s = gpuTheme("theme-neon80s", {
  glow: `
vec3 glow(vec2 uv) {
  vec2 p = vec2((uv.x - 0.5) * u_aspect, uv.y - 0.46);
  float sun = exp(-max(length(p - vec2(0.0, 0.16)) - 0.2, 0.0) * 9.0);
  return mix(vec3(1.0, 0.12, 0.55), vec3(1.0, 0.55, 0.1), smoothstep(0.0, 0.35, p.y)) * sun * 0.35;
}`,
  main: `
vec3 scene(vec2 uv) {
  vec2 p = vec2((uv.x - 0.5) * u_aspect, uv.y - 0.46);  // the horizon a little under the middle
  vec3 col = mix(vec3(0.004, 0.0, 0.014), vec3(0.016, 0.002, 0.03), smoothstep(0.0, 0.5, p.y)) + glowAt(uv);
  float r = length(p - vec2(0.0, 0.16)), sun = smoothstep(0.201, 0.197, r) * step(0.0, p.y);
  float slice = step(0.0, p.y - 0.16) + step(0.5, fract((p.y - 0.16) * 40.0 + u_time * 0.4) + (0.16 - p.y) * 2.2 * step(p.y, 0.16));  // gaps widen downwards
  col = mix(col, mix(vec3(1.0, 0.1, 0.45), vec3(1.0, 0.7, 0.12), smoothstep(0.0, 0.36, p.y)) * 0.55, sun * min(slice, 1.0));
  if (p.y < 0.0) {  // the grid: lines toward the horizon, rows rushing at you
    float d = -p.y, z = 0.12 / d;
    vec2 g = vec2(p.x * z, z + u_time * (0.9 + 0.8 * u_music.x));
    vec2 w = abs(fract(g) - 0.5);  // a line's width in grid units grows with distance: about the same on screen
    float line = max(smoothstep(0.5 - 0.012 * z, 0.5, w.x), smoothstep(0.5 - min(0.4, 0.006 * z * z), 0.5, w.y) * smoothstep(0.02, 0.1, d));
    col += vec3(0.9, 0.08, 0.75) * line * smoothstep(0.0, 0.35, d) * 0.35 + vec3(0.25, 0.0, 0.25) * exp(-d * 10.0) * 0.2;
  }
  return col;
}`,
}, () => ({ "--sung": "#FF4FD8", "--accent": "#3FF0FF", "--title-font": "Orbitron, sans-serif" }));

// disco: a mirror ball turns overhead and throws light spots across the room; the spots flare on loud beats.
THEMES.disco = gpuTheme("theme-disco", {
  glow: `
vec3 glow(vec2 uv) {
  vec2 p = vec2((uv.x - 0.5) * u_aspect, uv.y - 0.84);
  float halo = exp(-length(p) * 7.0);
  vec3 spots = vec3(0.0);
  for (int i = 0; i < 2; i++) {  // the thrown spots, two layers turning with the ball at different speeds
    float z = float(i), turn = u_time * (0.05 + 0.03 * z);
    vec2 q = vec2(uv.x * u_aspect, uv.y) * (5.0 + 3.0 * z) + vec2(turn * 9.0, 0.0), cell = floor(q);
    vec4 r = texture2D(u_noise, (cell + vec2(0.5, 0.5 + 40.0 * z)) / 256.0);
    float spot = step(0.55, r.z) * smoothstep(0.22, 0.05, length(fract(q) - 0.5 - (r.xy - 0.5) * 0.4));
    spots += spot * mix(vec3(1.0, 0.3, 0.75), vec3(0.3, 0.6, 1.0), r.w) * (0.5 + 0.5 * sin(u_time * 2.0 + r.x * 20.0));
  }
  return vec3(0.6, 0.55, 0.7) * halo * 0.25 + spots * (0.12 + 0.12 * u_music.x);
}`,
  main: `
vec3 scene(vec2 uv) {
  vec2 p = vec2((uv.x - 0.5) * u_aspect, uv.y - 0.84);
  vec3 col = mix(vec3(0.004, 0.0015, 0.008), vec3(0.002, 0.001, 0.005), uv.y) + glowAt(uv);
  float r = length(p);
  if (r < 0.1) {  // the ball: facets on a sphere, turning, each catching the light in its own moment
    vec3 n = vec3(p / 0.1, 0.0); n.z = sqrt(max(0.0, 1.0 - dot(n.xy, n.xy)));
    vec2 f = vec2(atan(n.x, n.z) + u_time * 0.4, asin(n.y)) * vec2(8.0, 8.0) / 3.1416;
    vec4 k = texture2D(u_noise, (floor(f) + 0.5) / 256.0);
    float edge = smoothstep(0.5, 0.42, max(abs(fract(f.x) - 0.5), abs(fract(f.y) - 0.5)));
    float glint = pow(k.x, 8.0) * (0.6 + 0.4 * sin(u_time * 3.0 + k.y * 30.0));
    col = mix(col, vec3(0.08, 0.08, 0.1) * n.z * edge + vec3(1.0) * glint * edge, smoothstep(0.1, 0.098, r));
  }
  col += vec3(0.25) * smoothstep(0.003, 0.0, abs(p.x)) * step(0.1, p.y);  // its wire
  return col;
}`,
}, () => ({ "--sung": "#FF6EC7", "--accent": "#FFD36E" }));

// pop: candy-coloured blobs drift and swell to the beat while confetti tumbles down.
THEMES.pop = gpuTheme("theme-pop", {
  glow: `
vec3 glow(vec2 uv) {
  vec2 p = vec2(uv.x * u_aspect, uv.y);
  vec3 col = vec3(0.0);
  for (int i = 0; i < 5; i++) {  // five soft blobs on slow looping paths
    float k = float(i);
    vec2 c = vec2((0.5 + 0.42 * sin(u_time * (0.07 + 0.013 * k) + k * 2.1)) * u_aspect, 0.5 + 0.42 * sin(u_time * (0.09 + 0.011 * k) + k * 1.3));
    vec3 hue = k < 1.0 ? vec3(1.0, 0.11, 0.3) : k < 2.0 ? vec3(1.0, 0.65, 0.03) : k < 3.0 ? vec3(0.05, 0.62, 0.42) : k < 4.0 ? vec3(0.11, 0.2, 1.0) : u_c0 * 2.0;
    col += hue * exp(-length(p - c) / (0.16 + 0.04 * u_music.x));
  }
  return col * 0.16;
}`,
  main: `
vec3 scene(vec2 uv) {
  vec2 p = vec2(uv.x * u_aspect, uv.y);
  vec3 col = vec3(0.008, 0.002, 0.02) + glowAt(uv);
  vec2 g = p * 22.0 + vec2(0.0, u_time * 0.9), cell = floor(g);  // confetti: a flake in some cells, tumbling
  vec4 r = texture2D(u_noise, (cell + vec2(0.5, 120.5)) / 256.0);
  vec2 f = fract(g) - 0.5 - (r.xy - 0.5) * 0.5;
  float a = u_time * (1.0 + 2.0 * r.w) + r.x * 6.3, c = cos(a), s = sin(a);
  vec2 q = vec2(c * f.x - s * f.y, s * f.x + c * f.y);
  float flake = step(0.82, r.z) * smoothstep(0.02, 0.0, max(abs(q.x) - 0.09 * abs(cos(a * 1.7)), abs(q.y) - 0.045));
  vec3 hue = r.w < 0.25 ? vec3(1.0, 0.11, 0.3) : r.w < 0.5 ? vec3(1.0, 0.65, 0.03) : r.w < 0.75 ? vec3(0.05, 0.62, 0.42) : vec3(0.11, 0.2, 1.0);
  return col + flake * hue * 0.5;
}`,
}, () => ({ "--sung": "#FFD23F", "--accent": "#FF5D8F", "--lyric-font": "Fredoka, sans-serif", "--lyric-weight": "600", "--title-font": "Fredoka, sans-serif" }));

// Shared pieces of the Halloween scenes: a plum night, a moon with its halo, a hill line.
const NIGHT = `
vec3 night(vec2 uv) { return mix(vec3(0.006, 0.002, 0.012), vec3(0.016, 0.006, 0.03), uv.y); }
float moonDisc(vec2 p, vec2 c, float r) { return smoothstep(r + 0.002, r - 0.002, length(p - c)); }
float hill(float x, float base, float z) { return base + 0.05 * noise(vec2(x * 1.6, z)) + 0.015 * noise(vec2(x * 7.0, z + 3.0)); }
`;

// halloween: bats cross a full moon, fog creeps over the hills and the jack-o'-lanterns flicker with the music.
// It shares its name with the Halloween look, so that look shows it for the lobby and every song (tv.js).
THEMES.halloween = gpuTheme("theme-halloween", {
  glow: NIGHT + `
vec3 glow(vec2 uv) {
  vec2 p = vec2(uv.x * u_aspect, uv.y), m = vec2(0.78 * u_aspect, 0.74);
  float halo = exp(-max(length(p - m) - 0.1, 0.0) * 6.0);
  float fog = smoothstep(0.32, 0.08, uv.y) * noise(vec2(p.x * 2.0 - u_time * 0.03, p.y * 5.0)) * noise(vec2(p.x * 4.5 + u_time * 0.05, p.y * 9.0));
  float lanterns = 0.0;
  for (int i = 0; i < 4; i++) {  // four lanterns along the hill, each flickering in its own way
    float k = float(i), x = (0.12 + 0.25 * k) * u_aspect;
    lanterns += exp(-length(p - vec2(x, hill(x, 0.14, 2.0) + 0.02)) * 22.0) * (0.6 + 0.4 * noise(vec2(u_time * 3.0, k * 7.0)) + 0.4 * u_music.x);
  }
  return vec3(1.0, 0.62, 0.3) * halo * 0.22 + vec3(0.22, 0.12, 0.3) * fog * 0.5 + vec3(1.0, 0.35, 0.02) * lanterns * 0.5;
}`,
  main: NIGHT + `
vec3 scene(vec2 uv) {
  vec2 p = vec2(uv.x * u_aspect, uv.y), m = vec2(0.78 * u_aspect, 0.74);
  vec3 col = night(uv) + glowAt(uv);
  float craters = 0.85 + 0.15 * noise((p - m) * 30.0);
  col = mix(col, vec3(0.9, 0.62, 0.3) * craters, moonDisc(p, m, 0.1));
  for (int i = 0; i < 3; i++) {  // bats on long loops, crossing now and then, wings beating
    float k = float(i), t = u_time * (0.07 + 0.02 * k) + k * 0.37;
    vec2 b = vec2((fract(t) * 1.4 - 0.2) * u_aspect, 0.62 + 0.12 * sin(t * 9.0 + k) + 0.05 * k);
    vec2 q = (p - b) / (0.018 + 0.006 * k);
    float flap = sin(u_time * 14.0 + k * 2.0);
    float body = smoothstep(1.1, 0.9, length(q * vec2(1.6, 1.0)));
    float wing = step(abs(q.x), 3.2) * smoothstep(0.6, 0.0, abs(q.y - 0.55 * flap * abs(q.x) + 0.12 * q.x * q.x - 0.3));
    col = mix(col, vec3(0.002, 0.001, 0.003), max(body, wing));
  }
  float h = hill(p.x, 0.14, 2.0);
  col = mix(col, vec3(0.002, 0.001, 0.003), smoothstep(h + 0.002, h - 0.002, uv.y));
  for (int i = 0; i < 4; i++) {  // the lanterns: a pumpkin on the hill, a lit face
    float k = float(i), x = (0.12 + 0.25 * k) * u_aspect;
    vec2 q = (p - vec2(x, hill(x, 0.14, 2.0) + 0.012)) / 0.022;
    float body = smoothstep(1.05, 0.95, length(q * vec2(0.8, 1.0)));
    float face = step(abs(q.x), 0.5) * step(abs(q.y + 0.2), 0.12) + smoothstep(0.25, 0.2, length(abs(q) - vec2(0.35, -0.25)) ) * step(0.0, q.y);
    float lit = 0.6 + 0.4 * noise(vec2(u_time * 3.0, k * 7.0)) + 0.4 * u_music.x;
    col = mix(col, mix(vec3(0.35, 0.09, 0.0), vec3(1.0, 0.55, 0.05) * lit, face), body);
  }
  return col;
}`,
}, () => ({ "--sung": "#FF8A1F", "--accent": "#FF7A1A" }));  // titles in the look's Oswald: Creepster is for the venue's name

// ---- more scenes for one theme all night: tonight's look picks a family of them (look.js), a different one each song

const spooky = () => ({ "--accent": "#FF7A1A" });

// graveyard: ghosts drift up out of the graves under a thin moon, swaying to the music.
THEMES.graveyard = gpuTheme("theme-graveyard", {
  glow: NIGHT + `
vec3 glow(vec2 uv) {
  vec2 p = vec2(uv.x * u_aspect, uv.y);
  vec3 col = vec3(0.6, 0.7, 0.9) * exp(-max(length(p - vec2(0.2 * u_aspect, 0.8)) - 0.06, 0.0) * 8.0) * 0.12;
  for (int i = 0; i < 4; i++) {  // the ghosts: soft, rising from their graves and fading, then again
    float k = float(i), x = (0.15 + 0.23 * k) * u_aspect, life = fract(u_time * 0.045 + k * 0.29);
    vec2 g = vec2(x + 0.04 * sin(u_time * 0.8 + k * 3.0) * (1.0 + u_music.y), 0.18 + life * 0.55);
    vec2 q = (p - g) / vec2(0.035, 0.06);
    float shape = exp(-dot(q, q) * 0.9) + 0.6 * exp(-dot(q - vec2(0.0, -1.4), q - vec2(0.0, -1.4)) * 1.6);
    col += vec3(0.55, 0.9, 0.78) * shape * sin(life * 3.1416) * 0.35;
  }
  return col;
}`,
  main: NIGHT + `
vec3 scene(vec2 uv) {
  vec2 p = vec2(uv.x * u_aspect, uv.y);
  vec3 col = night(uv) * vec3(0.6, 0.8, 1.0) + glowAt(uv);
  vec2 m = vec2(0.2 * u_aspect, 0.8);
  col = mix(col, vec3(0.75, 0.8, 0.85), moonDisc(p, m, 0.06) * (1.0 - moonDisc(p, m + vec2(0.025, 0.012), 0.058)));  // a thin moon
  float ground = hill(p.x, 0.16, 5.0);
  for (int i = 0; i < 6; i++) {  // the stones: rounded tops and one cross
    float k = float(i), x = (0.08 + 0.17 * k) * u_aspect, w = 0.022 + 0.008 * fract(k * 0.61), top = hill(x, 0.16, 5.0) + 0.06 + 0.02 * fract(k * 0.37);
    vec2 q = p - vec2(x, top - w);
    float stone = step(abs(q.x), w) * step(q.y, 0.0) + step(length(q), w);
    if (i == 3) stone = step(abs(q.x), 0.006) * step(q.y, w) + step(abs(q.y - w * 0.4), 0.006) * step(abs(q.x), w * 0.8);
    col = mix(col, vec3(0.008, 0.008, 0.014), stone * step(ground - 0.01, uv.y));
  }
  return mix(col, vec3(0.002, 0.003, 0.004), smoothstep(ground + 0.002, ground - 0.002, uv.y));
}`,
}, () => ({ ...spooky(), "--sung": "#9FE8C6" }));

// webs: dew on the spider webs in the corners glints on the beat, spiders drop on their threads and climb back up.
THEMES.webs = gpuTheme("theme-webs", {
  glow: NIGHT + `
vec3 glow(vec2 uv) { return vec3(0.3, 0.12, 0.4) * exp(-length(vec2((uv.x - 0.5) * u_aspect, uv.y - 0.55)) * 2.2) * 0.25; }`,
  main: NIGHT + `
float web(vec2 p, vec2 corner, float size) {  // spokes from a corner and sagging rings between them
  vec2 q = abs(p - corner);
  float r = length(q), a = atan(q.y, q.x);
  float spokes = smoothstep(0.012, 0.0, abs(fract(a / 0.2618 + 0.5) - 0.5) * r * 4.0);  // every 15 degrees
  float sag = r - 0.01 * sin(fract(a / 0.2618) * 3.1416);
  float rings = smoothstep(0.004, 0.0, abs(fract(sag / 0.045 + 0.5) - 0.5) * 0.045);
  return max(spokes, rings) * smoothstep(size, size * 0.8, r);
}
vec3 scene(vec2 uv) {
  vec2 p = vec2(uv.x * u_aspect, uv.y);
  vec3 col = night(uv) + glowAt(uv);
  float w = max(web(p, vec2(0.0, 1.0), 0.42), web(p, vec2(u_aspect, 1.0), 0.36));
  float dew = step(0.93, texture2D(u_noise, p * 4.0).r) * w;
  col += vec3(0.18, 0.16, 0.22) * w + vec3(0.9, 0.8, 1.0) * dew * (0.3 + 0.7 * u_music.x);
  for (int i = 0; i < 3; i++) {  // spiders on their threads, dropping and climbing
    float k = float(i), x = (0.12 + 0.36 * k + 0.1 * fract(k * 0.7)) * u_aspect;
    float y = 1.0 - (0.18 + 0.2 * (0.5 + 0.5 * sin(u_time * (0.25 + 0.07 * k) + k * 2.0)));
    float thread = smoothstep(0.0025, 0.0, abs(p.x - x)) * step(y, uv.y) * 0.25;
    vec2 q = (p - vec2(x, y)) / 0.012;
    float body = smoothstep(1.1, 0.9, length(q)) + smoothstep(0.75, 0.6, length(q - vec2(0.0, 1.1)));
    float legs = smoothstep(0.25, 0.0, abs(abs(q.y) - 0.5 * abs(q.x) + 0.2)) * step(abs(q.x), 2.3) * step(1.0, abs(q.x));
    col += vec3(0.25, 0.22, 0.3) * thread;
    col = mix(col, vec3(0.003, 0.002, 0.004), clamp(body + legs, 0.0, 1.0));
  }
  return col;
}`,
}, () => ({ ...spooky(), "--sung": "#FF8A1F" }));

// cauldron: a witch's brew bubbles over the fire, green bubbles rise and pop with the beat; now and then a witch
// rides her broom across the moon.
THEMES.cauldron = gpuTheme("theme-cauldron", {
  glow: NIGHT + `
vec3 glow(vec2 uv) {
  vec2 p = vec2((uv.x - 0.5) * u_aspect, uv.y);
  float brew = exp(-length(vec2(p.x * 0.8, p.y - 0.2)) * 5.0) * (0.7 + 0.5 * u_music.x);
  float fire = exp(-length(vec2(p.x * 1.4, p.y - 0.06)) * 9.0) * (0.7 + 0.3 * noise(vec2(u_time * 2.0, 3.0)));
  return vec3(0.2, 1.0, 0.3) * brew * 0.25 + vec3(1.0, 0.35, 0.03) * fire * 0.4;
}`,
  main: NIGHT + `
vec3 scene(vec2 uv) {
  vec2 p = vec2((uv.x - 0.5) * u_aspect, uv.y);
  vec3 col = night(uv) + glowAt(uv);
  col = mix(col, vec3(0.85, 0.75, 0.5), moonDisc(p, vec2(-0.3 * u_aspect, 0.78), 0.08));
  float ride = fract(u_time / 23.0) * 23.0;  // the witch: every 23 s, a 6 s ride across the moon
  if (ride < 6.0) {
    vec2 q = (p - vec2((-0.6 + ride / 6.0 * 0.7) * u_aspect, 0.74 + 0.03 * sin(ride * 2.0))) / 0.02;
    float broom = step(abs(q.y + 0.1 * q.x), 0.18) * step(abs(q.x), 3.0) + smoothstep(1.2, 0.8, length((q - vec2(-3.0, 0.0)) * vec2(0.7, 1.2)));
    float witch = smoothstep(1.0, 0.8, length((q - vec2(0.4, 0.9)) * vec2(1.4, 0.8))) + step(abs(q.x - 0.5), 0.9 - (q.y - 1.7)) * step(1.7, q.y) * step(q.y, 2.8);
    col = mix(col, vec3(0.002), clamp(broom + witch, 0.0, 1.0));
  }
  vec2 c = (p - vec2(0.0, 0.13)) / vec2(0.15, 0.1);  // the cauldron, its brew and its bubbles
  float pot = smoothstep(1.02, 0.98, length(c)) * step(c.y, 0.55);
  col = mix(col, vec3(0.004, 0.004, 0.005) + vec3(0.02, 0.06, 0.01) * smoothstep(0.0, 0.6, c.y), pot);
  col = mix(col, vec3(0.08, 0.45, 0.06), step(abs(c.y - 0.6), 0.05) * step(abs(c.x), 0.82));
  for (int i = 0; i < 5; i++) {
    float k = float(i), life = fract(u_time * (0.18 + 0.03 * k) + k * 0.31);
    vec2 b = vec2((k - 2.0) * 0.045 + 0.02 * sin(life * 9.0 + k), 0.2 + life * 0.25);
    float rr = 0.012 + 0.006 * fract(k * 0.53) + 0.004 * u_music.x;
    col += vec3(0.25, 0.9, 0.25) * smoothstep(0.003, 0.0, abs(length(p - b) - rr)) * (1.0 - life) * 0.6;
  }
  return col;
}`,
}, () => ({ ...spooky(), "--sung": "#7CFF8A" }));

// Shared pieces of the pub scenes: a deep bottle green, gold light, a three-leaf shape.
const GREEN = `
vec3 bottle(vec2 uv) { return mix(vec3(0.001, 0.008, 0.004), vec3(0.002, 0.018, 0.009), uv.y); }
const vec3 GOLD = vec3(0.8, 0.5, 0.12);
float leaf3(vec2 q) {  // a shamrock: three round leaves and a stem, about one unit wide
  float a = atan(q.y, q.x), r = length(q);
  float leaves = smoothstep(0.02, -0.02, r - 0.5 * (0.55 + 0.45 * abs(cos(1.5 * (a - 1.5708)))));
  float stem = step(abs(q.x + 0.25 * q.y), 0.05) * step(q.y, 0.0) * step(-0.75, q.y);
  return max(leaves, stem);
}`;

// celtic: gold motes ride a three-armed (triskele) swirl while shamrocks drift up out of the dark green.
THEMES.celtic = gpuTheme("theme-celtic", {
  glow: GREEN + `
vec3 glow(vec2 uv) {
  vec2 p = vec2((uv.x - 0.5) * u_aspect, uv.y - 0.5);
  float r = length(p), a = atan(p.y, p.x);
  float arms = pow(0.5 + 0.5 * cos(3.0 * a - 7.0 * log(r + 0.05) + u_time * 0.25), 6.0);  // three arms winding out
  float motes = smoothstep(0.75, 0.95, noise(vec2(a * 6.0 + u_time * 0.4, r * 30.0 - u_time)));
  return GOLD * (arms * exp(-r * 2.2) * 0.35 + motes * arms * 0.5 * (0.6 + 0.6 * u_music.x)) * mix(0.4, 1.0, smoothstep(0.05, 0.3, abs(p.y)));
}`,
  main: GREEN + `
vec3 scene(vec2 uv) {
  vec2 p = vec2(uv.x * u_aspect, uv.y);
  vec3 col = bottle(uv) + glowAt(uv);
  vec2 g = p * 7.0 - vec2(0.0, u_time * 0.25), cell = floor(g);  // shamrocks rising, turning slowly
  vec4 r = texture2D(u_noise, (cell + vec2(0.5, 60.5)) / 256.0);
  vec2 f = fract(g) - 0.5 - (r.xy - 0.5) * 0.4;
  float a = u_time * 0.3 * (r.w - 0.5) + r.x * 6.3, c = cos(a), s = sin(a);
  float leaf = step(0.8, r.z) * leaf3(vec2(c * f.x - s * f.y, s * f.x + c * f.y) / (0.22 + 0.08 * r.w));
  return col + leaf * vec3(0.03, 0.16, 0.06) * (0.6 + 0.4 * r.w);
}`,
}, () => ({ "--sung": "#E9C46A", "--accent": "#E9C46A" }));

const irish = () => ({ "--sung": "#E9C46A", "--accent": "#E9C46A" });

// knot: a golden Celtic knot of three interlaced rings turns slowly in a ring, its strands brightening with the beat while gold motes circle.
THEMES.knot = gpuTheme("theme-knot", {
  glow: GREEN + `
vec3 glow(vec2 uv) {
  vec2 p = vec2((uv.x - 0.5) * u_aspect, uv.y - 0.5);
  float r = length(p), a = atan(p.y, p.x) - u_time * 0.04;
  float motes = smoothstep(0.82, 0.97, noise(vec2(a * 9.0, r * 40.0))) * smoothstep(0.02, 0.0, abs(r - 0.4));
  return GOLD * (exp(-abs(r - 0.3) * 9.0) * 0.12 + motes * 0.6);
}`,
  main: GREEN + `
vec3 scene(vec2 uv) {
  vec2 p = vec2((uv.x - 0.5) * u_aspect, uv.y - 0.5);
  vec3 col = bottle(uv) + glowAt(uv);
  float d = 1.0, over = -1.0;
  for (int i = 0; i < 3; i++) {  // three interlaced rings: at a crossing the strand riding higher there is on top
    float a = u_time * 0.04 + float(i) * 2.0944;
    vec2 q = p - 0.1 * vec2(cos(a), sin(a));
    float e = abs(length(q) - 0.17), h = sin(atan(q.y, q.x) * 2.0 - a * 2.0 + float(i) * 2.0);
    if (e < 0.03 && h > over) { over = h; d = e; }
  }
  float strand = smoothstep(0.022, 0.016, d), edge = smoothstep(0.03, 0.022, d) - strand;
  col = mix(col, vec3(0.002, 0.006, 0.003), edge);
  col = mix(col, GOLD * (0.35 + 0.15 * over) * (0.8 + 0.4 * u_music.x), strand);
  return col + GOLD * 0.15 * smoothstep(0.004, 0.0, abs(length(p) - 0.42));  // the ring
}`,
}, irish);

// hills: green hills roll away under a soft rainbow at dusk; clouds drift and fireflies rise with the music.
THEMES.hills = gpuTheme("theme-hills", {
  glow: GREEN + `
vec3 glow(vec2 uv) {
  vec2 p = vec2(uv.x * u_aspect, uv.y);
  float band = (length(p - vec2(0.3 * u_aspect, 0.05)) - 0.62) / 0.07;  // the rainbow's arc, red outside, rising at the left
  vec3 bow = clamp(vec3(1.0 - abs(band - 0.7) * 1.6, 1.0 - abs(band) * 1.6, 1.0 - abs(band + 0.7) * 1.6), 0.0, 1.0);
  float clouds = smoothstep(0.45, 0.8, noise(vec2(p.x * 1.5 - u_time * 0.02, uv.y * 4.0))) * smoothstep(0.6, 0.9, uv.y);
  return bow * 0.09 * smoothstep(0.2, 0.45, uv.y) * smoothstep(0.75, 0.0, p.x / u_aspect)
    + vec3(0.35, 0.22, 0.28) * clouds * 0.12 + vec3(0.7, 0.32, 0.12) * exp(-abs(uv.y - 0.3) * 9.0) * 0.07;
}`,
  main: GREEN + `
vec3 scene(vec2 uv) {
  vec2 p = vec2(uv.x * u_aspect, uv.y);
  vec3 col = mix(vec3(0.01, 0.006, 0.012), vec3(0.004, 0.006, 0.02), uv.y) + glowAt(uv);
  for (int i = 0; i < 3; i++) {  // three ridges, far to near, darker as they come
    float k = float(i), h = 0.3 - 0.08 * k + 0.11 * noise(vec2(p.x * (0.8 + 0.5 * k) + 3.0 * k, 10.0 * k)) + 0.015 * noise(vec2(p.x * 5.0, 10.0 * k + 3.0));
    col = mix(col, vec3(0.006, 0.03, 0.012) * (1.0 - 0.3 * k), smoothstep(h + 0.002, h - 0.002, uv.y));
  }
  vec2 g = p * 18.0 - vec2(0.0, u_time * 0.35), cell = floor(g);  // fireflies, rising with the music
  vec4 r = texture2D(u_noise, (cell + vec2(0.5, 90.5)) / 256.0);
  float fly = step(0.86, r.z) * smoothstep(0.1, 0.0, length(fract(g) - 0.5 - 0.3 * vec2(sin(u_time + r.x * 6.0), cos(u_time * 0.8 + r.y * 6.0))));
  return col + fly * vec3(0.9, 0.85, 0.3) * (0.3 + 0.5 * u_music.y) * (0.5 + 0.5 * sin(u_time * 2.0 + r.w * 20.0)) * smoothstep(0.45, 0.1, uv.y);
}`,
}, irish);

// harp: the strings of an Irish harp shimmer gold on green, plucked by the music, while shamrock leaves float down.
THEMES.harp = gpuTheme("theme-harp", {
  glow: GREEN + `
vec3 glow(vec2 uv) {
  float x = (uv.x - 0.5) * u_aspect;
  return GOLD * exp(-length(vec2(x * 0.6, uv.y - 0.55)) * 3.0) * 0.12;
}`,
  main: GREEN + `
vec3 scene(vec2 uv) {
  vec2 p = vec2((uv.x - 0.5) * u_aspect, uv.y);
  vec3 col = bottle(uv) + glowAt(uv);
  float x0 = -0.42, x1 = 0.4;  // the pillar's x and the soundbox's top end
  float neck = 0.8 - 0.1 * smoothstep(x0, x1, p.x) + 0.05 * sin((p.x - x0) * 7.0);  // the neck, an S over the top
  float box = 0.14 + (p.x - x0) / (x1 - x0) * 0.534;  // the soundbox slants up from the pillar's foot to the neck's end
  float inside = step(x0 + 0.02, p.x) * step(p.x, x1) * step(box, uv.y) * step(uv.y, neck);
  float n = (p.x - x0) / (x1 - x0) * 24.0, s = floor(n), f = abs(fract(n) - 0.5);  // 24 strings, each plucked in its own time
  float pluck = pow(max(0.0, sin(u_time * (0.7 + 0.13 * mod(s, 5.0)) + s * 1.7)), 12.0) * (0.4 + 0.8 * u_music.z);
  float wobble = 0.08 * pluck * sin(uv.y * 60.0 + u_time * 30.0);
  col += GOLD * smoothstep(0.07, 0.0, abs(f - wobble)) * inside * (0.16 + 0.5 * pluck);
  col = mix(col, GOLD * 0.3, smoothstep(0.012, 0.005, abs(uv.y - neck)) * step(x0 - 0.02, p.x) * step(p.x, x1));
  col = mix(col, GOLD * 0.22, smoothstep(0.016, 0.008, abs(p.x - x0 + 0.03 * sin(uv.y * 9.0))) * step(0.1, uv.y) * step(uv.y, 0.84));  // the pillar
  col = mix(col, GOLD * 0.18, smoothstep(0.022, 0.012, abs(uv.y - box)) * step(x0, p.x) * step(p.x, x1));  // the soundbox
  vec2 g = vec2(uv.x * u_aspect, uv.y) * 6.0 + vec2(0.0, u_time * 0.2), cell = floor(g);  // leaves falling
  vec4 r = texture2D(u_noise, (cell + vec2(0.5, 150.5)) / 256.0);
  vec2 q = fract(g) - 0.5 - (r.xy - 0.5) * 0.4;
  float a = u_time * 0.4 + r.x * 6.3, c = cos(a), si = sin(a);
  return col + step(0.85, r.z) * leaf3(vec2(c * q.x - si * q.y, si * q.x + c * q.y) / 0.2) * vec3(0.02, 0.12, 0.04);
}`,
}, irish);

// ---- one scene of its own for each venue look (look.js LOOK_THEMES): the look's world, behind the songs

// curtain: the stage look's velvet curtain, its folds swaying a little, lit from below by warm footlights.
THEMES.curtain = gpuTheme("theme-curtain", {
  glow: `
vec3 glow(vec2 uv) { return vec3(1.0, 0.55, 0.2) * exp(-uv.y * 5.0) * (0.12 + 0.06 * u_music.x); }`,
  main: `
vec3 scene(vec2 uv) {
  vec2 p = vec2(uv.x * u_aspect, uv.y);
  float sway = 0.015 * sin(u_time * 0.3 + p.y * 2.0) * (1.0 - uv.y);  // the hem moves more than the top
  float x = p.x * (6.0 + 2.0 * uv.y) + 1.4 * noise(vec2(p.x * 1.3, 2.0)) + 0.5 * noise(vec2(p.x * 3.1, 7.0)) + sway * 7.0;
  float fold = 0.5 + 0.5 * sin(x * 3.1416), deep = pow(fold, 2.2);  // a fold's ridge catches light, its trough stays dark
  float lit = 0.45 + 0.55 * exp(-uv.y * 2.2);  // the footlights reach the hem more than the top
  vec3 velvet = mix(vec3(0.012, 0.001, 0.004), vec3(0.17, 0.012, 0.03), deep * lit) * (0.8 + 0.2 * noise(vec2(x * 0.5, uv.y * 6.0)));
  vec3 col = velvet + glowAt(uv) * (0.4 + 0.6 * deep);
  float valance = 0.86 + 0.02 * sin(p.x * 18.0);  // the gathered top
  col = mix(col, vec3(0.1, 0.008, 0.02) * (0.7 + 0.3 * sin(p.x * 60.0)), smoothstep(valance - 0.004, valance + 0.004, uv.y));
  col += vec3(0.6, 0.4, 0.12) * 0.12 * smoothstep(0.006, 0.0, abs(uv.y - valance));  // its gold braid
  vec2 v = uv - 0.5;
  return col * (1.0 - 0.6 * dot(v, v));
}`,
}, () => ({ "--sung": "#FFB13B", "--accent": "#FFB13B" }));

// spotlight: three follow-spots sweep the haze of an empty stage, crossing as they look for the singer; dust glints in the beams
// and their pools on the boards swell with the bass.
THEMES.spotlight = gpuTheme("theme-spotlight", {
  glow: `
vec3 glow(vec2 uv) {  // the pools the beams make on the floor, soft
  vec2 p = vec2(uv.x * u_aspect, uv.y);
  vec3 c = vec3(0.0);
  for (int i = 0; i < 3; i++) {
    float k = float(i), x = (0.2 + 0.3 * k + 0.17 * sin(u_time * (0.09 + 0.03 * k) + k * 2.1)) * u_aspect;
    c += mix(vec3(1.0, 0.62, 0.22), vec3(0.9, 0.88, 1.0), step(0.5, k) * step(k, 1.5)) * exp(-length((p - vec2(x, 0.1)) * vec2(1.0, 3.5)) * 6.0);
  }
  return c * (0.22 + 0.12 * u_music.x);
}`,
  main: `
vec3 scene(vec2 uv) {
  vec2 p = vec2(uv.x * u_aspect, uv.y);
  vec3 col = mix(vec3(0.004, 0.002, 0.006), vec3(0.008, 0.004, 0.012), uv.y);
  float haze = 0.5 + 0.5 * noise(vec2(p.x * 4.0 - u_time * 0.06, p.y * 3.0 + u_time * 0.04));
  vec2 dg = p * 70.0 + vec2(u_time * 0.4, -u_time * 0.15), dc = floor(dg);  // dust, glinting where a beam catches it
  vec4 dr = texture2D(u_noise, (dc + vec2(0.5, 240.5)) / 256.0);
  float dust = step(0.75, dr.z) * smoothstep(0.12, 0.0, length(fract(dg) - 0.5 - (dr.xy - 0.5) * 0.6)) * (0.5 + 0.5 * sin(u_time * 2.0 + dr.w * 30.0));
  for (int i = 0; i < 3; i++) {  // a lamp high on the left, one in the middle, one on the right, each on its own slow sweep
    float k = float(i);
    vec2 lamp = vec2((0.12 + 0.38 * k) * u_aspect, 1.06);
    vec2 aim = vec2((0.2 + 0.3 * k + 0.17 * sin(u_time * (0.09 + 0.03 * k) + k * 2.1)) * u_aspect, 0.1);
    vec2 dir = normalize(aim - lamp), rel = p - lamp;
    float along = dot(rel, dir), across = abs(dot(rel, vec2(-dir.y, dir.x))), w = 0.012 + 0.085 * along;
    float beam = smoothstep(w, w * 0.55, across) * smoothstep(0.0, 0.05, along) * smoothstep(0.04, -0.04, along - length(aim - lamp));
    col += mix(vec3(1.0, 0.62, 0.22), vec3(0.9, 0.88, 1.0), step(0.5, k) * step(k, 1.5)) * beam * (haze * 0.06 + dust * 0.2) * (0.85 + 0.25 * u_music.x);
  }
  col += glowAt(uv);
  col += smoothstep(0.16, 0.155, uv.y) * vec3(0.006, 0.004, 0.003) * (0.8 + 0.2 * step(0.5, fract(p.x * 14.0)));  // the boards
  vec2 v = uv - 0.5;
  return col * (1.0 - 0.5 * dot(v, v));
}`,
}, () => ({ "--sung": "#FFB13B", "--accent": "#FFB13B" }));

// brass: the pub look's light: warm brass caustics drift over dark bottle green, like light through a glass of beer.
THEMES.brass = gpuTheme("theme-brass", {
  glow: `
vec3 glow(vec2 uv) {  // light bent by a moving surface: four warping steps, at quarter size
  vec2 p = vec2(uv.x * u_aspect, uv.y) * 4.0 - 250.0, i = p;
  float c = 1.0;
  for (int n = 0; n < 4; n++) {
    float t = u_time * 0.1 * (1.0 - 3.5 / float(n + 1));
    i = p + vec2(cos(t - i.x) + sin(t + i.y), sin(t - i.y) + cos(t + i.x));
    c += 1.0 / length(vec2(p.x / (sin(i.x + t) / 0.006), p.y / (cos(i.y + t) / 0.006)));
  }
  c = 1.17 - pow(c / 4.0, 1.4);
  float light = pow(abs(c), 8.0);
  return vec3(0.85, 0.55, 0.16) * min(light, 1.5) * (0.16 + 0.06 * u_music.y) * (0.4 + 0.6 * smoothstep(0.0, 0.8, uv.y));
}`,
  main: `
vec3 scene(vec2 uv) {
  vec3 col = mix(vec3(0.001, 0.008, 0.004), vec3(0.002, 0.016, 0.008), uv.y) + glowAt(uv);
  vec2 g = vec2(uv.x * u_aspect, uv.y) * 26.0 - vec2(0.0, u_time * 0.6), cell = floor(g);  // bubbles rising in the glass
  vec4 r = texture2D(u_noise, (cell + vec2(0.5, 200.5)) / 256.0);
  float ring = smoothstep(0.02, 0.0, abs(length(fract(g) - 0.5 - (r.xy - 0.5) * 0.5) - 0.06 - 0.06 * r.w));
  return col + step(0.88, r.z) * ring * vec3(0.5, 0.35, 0.1) * 0.25;
}`,
}, () => ({ "--sung": "#E9C46A", "--accent": "#E9C46A" }));

// tubes: the neon look's sign shop: glowing tubes in hot pink and cyan hum on a dark brick wall; one flickers now and then.
THEMES.tubes = gpuTheme("theme-tubes", {
  glow: `
float tubes(vec2 p) {  // a few bent tubes: a wave, a ring and a zigzag, as distances
  float wave = abs(p.y - 0.8 - 0.03 * sin(p.x * 10.0));
  float ring = abs(length(p - vec2(0.18 * u_aspect, 0.3)) - 0.1);
  float zig = abs(p.y - 0.25 - 0.05 * abs(fract(p.x * 6.0) - 0.5) * 2.0) + max(0.0, abs(p.x - 0.78 * u_aspect) - 0.22);
  return min(wave, min(ring, zig));
}
vec3 glow(vec2 uv) {
  vec2 p = vec2(uv.x * u_aspect, uv.y);
  float d = tubes(p), flicker = step(0.15, fract(u_time * 0.13)) * 0.7 + 0.3 + 0.3 * step(0.97, noise(vec2(u_time * 20.0, 1.0)));
  vec3 pink = vec3(1.0, 0.12, 0.6), cyan = vec3(0.1, 0.85, 1.0);
  vec3 hue = p.y > 0.6 ? pink : p.x < 0.5 * u_aspect ? cyan : pink * flicker;
  return hue * exp(-d * 28.0) * (0.35 + 0.15 * u_music.x);
}`,
  main: `
float tubes(vec2 p) {
  float wave = abs(p.y - 0.8 - 0.03 * sin(p.x * 10.0));
  float ring = abs(length(p - vec2(0.18 * u_aspect, 0.3)) - 0.1);
  float zig = abs(p.y - 0.25 - 0.05 * abs(fract(p.x * 6.0) - 0.5) * 2.0) + max(0.0, abs(p.x - 0.78 * u_aspect) - 0.22);
  return min(wave, min(ring, zig));
}
vec3 scene(vec2 uv) {
  vec2 p = vec2(uv.x * u_aspect, uv.y);
  vec2 b = vec2(p.x * 14.0 + 0.5 * step(0.5, fract(p.y * 14.0)), p.y * 28.0), f = abs(fract(b) - 0.5);  // brick
  vec3 wall = vec3(0.012, 0.005, 0.012) * (0.75 + 0.25 * noise(floor(b) * 3.0)) * smoothstep(0.42, 0.5, 1.0 - max(f.x * 0.6, f.y));
  float core = smoothstep(0.004, 0.0015, tubes(p));
  return wall + glowAt(uv) + core * vec3(0.9, 0.85, 0.95) * 0.6;
}`,
}, () => ({ "--sung": "#FF4FD8", "--accent": "#3FF0FF", "--title-font": "Orbitron, sans-serif" }));

// sky: the daylight look's evening: stars come out over two banks of cloud drifting past, their undersides
// lit warm by a sun just gone down behind the hills; the stars twinkle with the high notes.
THEMES.sky = gpuTheme("theme-sky", {
  glow: `
vec3 glow(vec2 uv) {  // the afterglow low in the sky, soft
  float x = (uv.x - 0.6) * u_aspect;
  return vec3(1.0, 0.42, 0.18) * exp(-length(vec2(x * 0.45, uv.y + 0.05)) * 3.2) * (0.3 + 0.08 * u_music.y);
}`,
  main: `
float cloud(vec2 p) { return noise(p) * 0.6 + noise(p * 2.3 + 7.0) * 0.28 + noise(p * 5.1 - 3.0) * 0.12; }
vec3 scene(vec2 uv) {
  vec2 p = vec2(uv.x * u_aspect, uv.y);
  vec3 col = mix(vec3(0.04, 0.014, 0.02), vec3(0.002, 0.004, 0.022), smoothstep(0.0, 0.8, uv.y)) + glowAt(uv);
  vec2 g = p * 55.0, cell = floor(g);  // stars, more of them higher up where the sky is darker
  vec4 r = texture2D(u_noise, (cell + vec2(0.5, 220.5)) / 256.0);
  float star = step(0.92, r.z) * smoothstep(0.12, 0.0, length(fract(g) - 0.5 - (r.xy - 0.5) * 0.6)) * smoothstep(0.4, 0.9, uv.y);
  col += vec3(0.75, 0.8, 1.0) * star * (0.4 + 0.2 * sin(u_time * (1.0 + 2.0 * r.w) + r.x * 20.0) + 0.3 * u_music.z);
  for (int i = 0; i < 2; i++) {  // a far bank, slow, and a nearer one, faster; each lit from below and dark on top
    float k = float(i);
    vec2 q = vec2(p.x * (1.4 + 0.8 * k) + u_time * (0.01 + 0.012 * k) + 10.0 * k, uv.y * (4.5 + 2.0 * k));
    float d = cloud(q), lit = clamp((d - cloud(q - vec2(0.0, 0.3))) * 5.0, 0.0, 1.0);
    float shape = smoothstep(0.5, 0.6, d) * smoothstep(0.18 + 0.22 * k, 0.4 + 0.22 * k, uv.y);
    vec3 c = mix(vec3(0.012, 0.01, 0.03), vec3(0.42, 0.15, 0.08) * exp(-uv.y * 1.8), lit);
    col = mix(col, c, shape * (0.9 - 0.2 * k));
  }
  float hill = 0.08 + 0.035 * noise(vec2(p.x * 2.0, 3.0)) + 0.012 * noise(vec2(p.x * 9.0, 5.0));  // the hills the sun went behind
  return mix(col, vec3(0.003, 0.003, 0.006), smoothstep(hill + 0.002, hill - 0.002, uv.y));
}`,
}, () => ({ "--sung": "#8FB0FF", "--accent": "#8FB0FF" }));

// How each theme shows its lyrics, not just its background; staff can override both on the admin page.
Object.entries({
  cover: ["classic", "wipe"], celtic: ["ball", "wipe"], neon80s: ["classic", "glow"], disco: ["classic", "pop"],
  rock: ["bigline", "pop"], ballad: ["scroll", "glow"], pop: ["classic", "pop"], halloween: ["classic", "glow"],
  graveyard: ["classic", "glow"], webs: ["bigline", "glow"], cauldron: ["classic", "pop"],
  knot: ["classic", "glow"], hills: ["classic", "wipe"], harp: ["ball", "wipe"],
  curtain: ["classic", "wipe"], spotlight: ["bigline", "glow"], brass: ["classic", "wipe"], tubes: ["classic", "glow"], sky: ["scroll", "wipe"],
}).forEach(([name, [layout, highlight]]) => Object.assign(THEMES[name], { layout, highlight }));
// Scenes that belong to one venue look: the TV lobby's mixed rotation shows them only in that look.
Object.entries({ stage: ["curtain", "spotlight"], pub: ["brass", "celtic", "knot", "hills", "harp"], neon: ["tubes"], daylight: ["sky"],
                 halloween: ["halloween", "graveyard", "webs", "cauldron"] })
  .forEach(([look, names]) => names.forEach(n => { THEMES[n].look = look; }));
