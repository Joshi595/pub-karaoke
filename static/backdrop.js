// The TV's song backdrops, drawn on the graphics chip. A scene is GLSL: an optional `vec3 glow(vec2 uv)` drawn at
// quarter size (soft light, glow, blur) and `vec3 scene(vec2 uv)` for the full picture, both in linear light; so at
// most two passes, each one full-screen triangle. Built for a small built-in chip: at most 1920x1080 even on a 4K TV
// (the words are page text and stay sharp), smaller by itself when frames come late, noise read from a small texture.
// The engine keeps every scene safe and readable: dark and calm behind the lyric block, a kick brightens by 12% at
// most and never more than three times a second, dithered so dark gradients don't band on a big TV.
// ctl: { palette: three CSS rgb() colours, seed, motion: "full" | "calm" | "still", bands() -> { bass, mid, high,
// kick } (0..1), box() -> the lyric block's DOMRect or null, time() -> seconds, banner: a phone's strip, drawn in its
// element's shape, meter: measure what a frame costs (/tv?meter=1) }; all but palette are optional.
// The handle tells how it goes: frames drawn, fps (the last second), scale (the draw size in use, 0.5 to 1), chip (the
// graphics chip's name, "none" without WebGL), and with the meter ms (what one full frame costs) and repeat.
// One global name: BACKDROP.
window.BACKDROP = (() => {
  const KICK_LIFT = 0.12, FLASH_GAP = 0.34, QUIET = { bass: 0, mid: 0, high: 0, kick: 0 };
  const LITE = new URLSearchParams(location.search).has("lite");  // /tv?lite=1, a slow laptop: half size at 30 fps

  const HEAD = `precision highp float;
uniform vec2 u_res;
uniform float u_time, u_aspect;
uniform vec4 u_music;          // bass, mid, high (0..1, smoothed); the kick is the engine's
uniform vec3 u_c0, u_c1, u_c2; // the scene's three colours, linear light
uniform sampler2D u_noise, u_glow;
// smooth value noise from the 256x256 random texture: one read
float noise(vec2 p) { vec2 i = floor(p), f = fract(p); return texture2D(u_noise, (i + f * f * (3.0 - 2.0 * f) + 0.5) / 256.0).r; }
vec3 glowAt(vec2 uv) { vec3 g = texture2D(u_glow, uv).rgb; return g * g; }  // the quarter-size pass, kept as its square root
`;
  const GLOW_MAIN = `
void main() { gl_FragColor = vec4(sqrt(clamp(glow(gl_FragCoord.xy / u_res), 0.0, 1.0)), 1.0); }`;
  const MAIN = `
uniform vec4 u_box;   // the lyric block: left, bottom, right, top in 0..1; empty when there is none
uniform float u_lift; // 1 + up to 0.12 on a kick
void main() {
  vec2 uv = gl_FragCoord.xy / u_res, a = vec2(u_aspect, 1.0);
  vec2 q = abs(uv - (u_box.xy + u_box.zw) * 0.5) * a - (u_box.zw - u_box.xy) * 0.5 * a;
  float d = length(max(q, 0.0)) + min(max(q.x, q.y), 0.0);
  float behind = u_box.z > u_box.x ? 1.0 - smoothstep(-0.02, 0.1, d) : 0.0;  // the words' block, with a soft edge
  vec3 c = pow(max(scene(uv) * mix(u_lift, 0.22, behind), 0.0), vec3(1.0 / 2.2));
  vec2 n = texture2D(u_noise, gl_FragCoord.xy / 256.0).gb;
  gl_FragColor = vec4(c + (n.x + n.y - 1.0) / 255.0, 1.0);  // dither: no bands in dark gradients
}`;

  // mulberry32: the seed's own noise, so a song's backdrop is the same every time it is sung
  const random = seed => () => {
    seed = (seed + 0x6D2B79F5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  const hash = s => { let h = 2166136261; for (const c of String(s)) h = Math.imul(h ^ c.charCodeAt(0), 16777619); return h >>> 0; };
  const numbers = css => (String(css).match(/\d+/g) || [0, 0, 0]).slice(0, 3).map(Number);

  // The kick, made safe: brightness rises only at a kick that comes 0.34 s or more after the last one, then decays.
  function limiter() {
    let level = 0, last = -Infinity, then = null;
    return (kick, t) => {
      level *= Math.exp(-Math.max(0, t - (then ?? t)) / 0.15);
      then = t;
      if (kick > level && t - last >= FLASH_GAP) { level = Math.min(1, kick); last = t; }
      return level;
    };
  }

  // No WebGL (or the chip gave up): a still gradient in the scene's colours, dark in the middle where the words are.
  function still(el, palette) {
    const [a, b, c] = [0, 1, 2].map(i => `rgba(${numbers(palette[i % palette.length]).join(",")},.4)`);
    el.style.background = `radial-gradient(90% 55% at 25% 0%, ${a}, transparent 70%), radial-gradient(80% 50% at 80% 0%, ${b}, transparent 70%),`
      + ` radial-gradient(120% 45% at 50% 115%, ${c}, transparent 70%), #07080c`;
    return { frames: 0, fps: 0, scale: 0, chip: "none", stop() { el.style.background = ""; }, pause() {} };
  }

  function program(gl, source) {
    const p = gl.createProgram();
    for (const [kind, text] of [[gl.VERTEX_SHADER, "attribute vec2 p; void main() { gl_Position = vec4(p, 0.0, 1.0); }"], [gl.FRAGMENT_SHADER, source]]) {
      const s = gl.createShader(kind);
      gl.shaderSource(s, text); gl.compileShader(s); gl.attachShader(p, s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS) && !gl.isContextLost()) console.error(gl.getShaderInfoLog(s));
    }
    gl.bindAttribLocation(p, 0, "p");
    gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) return null;
    const where = {};
    return { p, at: name => where[name] ??= gl.getUniformLocation(p, name) };
  }

  function start(el, ctl, scene) {
    const palette = ctl.palette?.length ? ctl.palette : ["rgb(60,90,160)"];
    const motion = ctl.motion || (matchMedia("(prefers-reduced-motion: reduce)").matches ? "still" : "full");
    const canvas = document.createElement("canvas");
    const gl = canvas.getContext("webgl", { alpha: false, antialias: false, depth: false, stencil: false });
    const main = gl && program(gl, HEAD + scene.main + MAIN), glow = gl && scene.glow && program(gl, HEAD + scene.glow + GLOW_MAIN);
    if (!main || (scene.glow && !glow)) return still(el, palette);
    el.append(canvas);

    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);  // one triangle covers the screen
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
    const texture = (unit, wrap) => {
      const t = gl.createTexture();
      gl.activeTexture(gl.TEXTURE0 + unit); gl.bindTexture(gl.TEXTURE_2D, t);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, wrap); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, wrap);
      return t;
    };
    const rand = random(hash(ctl.seed)), noise = new Uint8Array(256 * 256 * 4).map(() => rand() * 256);
    texture(0, gl.REPEAT);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 256, 256, 0, gl.RGBA, gl.UNSIGNED_BYTE, noise);
    const glowTex = glow && texture(1, gl.CLAMP_TO_EDGE), fbo = glow && gl.createFramebuffer();
    const colours = palette.map(css => numbers(css).map(n => (n / 255) ** 2.2));
    const named = gl.getExtension("WEBGL_debug_renderer_info");
    // The meter's frame cost: the chip's own timer where the browser offers it; otherwise the scene is drawn several
    // times a frame, at full size, more while the rate holds and fewer once it drops: one draw costs a frame's time / repeat.
    const timer = ctl.meter && gl.getExtension("EXT_disjoint_timer_query");
    let query = null;

    let scale = LITE ? 0.5 : 1, w = 0, h = 0, gw = 0, gh = 0;
    function resize() {  // the screen's own shape, 1920x1080 at most (a phone's strip: its own shape, 640x360 at most), times the scale
      const strip = !!ctl.banner, dpr = devicePixelRatio || 1, cw = (strip ? el.clientWidth : innerWidth) * dpr, ch = (strip ? el.clientHeight : innerHeight) * dpr;
      const k = Math.min(1, (strip ? 640 : 1920) / cw, (strip ? 360 : 1080) / ch) * scale;
      const nw = Math.max(16, Math.round(cw * k)), nh = Math.max(16, Math.round(ch * k));
      if (nw === w && nh === h) return false;
      canvas.width = w = nw; canvas.height = h = nh;
      if (glow) {
        gw = Math.ceil(w / 4); gh = Math.ceil(h / 4);
        gl.activeTexture(gl.TEXTURE1);
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gw, gh, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
        gl.bindFramebuffer(gl.FRAMEBUFFER, fbo);
        gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, glowTex, 0);
      }
      return true;
    }

    // Frames that come late (below ~48 per second) make the picture smaller, down to half; on-time frames let it grow
    // back, at most every few seconds so it never pumps.
    // ponytail: judged from the frame interval against 60 Hz, so a TV running at 30 Hz would settle at half size;
    // the R5.7 meter's timer query can replace this guess.
    const gaps = [];
    let upAfter = 0;
    function pace(gap, now) {
      if (LITE || (ctl.meter && !timer) || gaps.push(gap) < 30) return;  // the meter's own test draws at full size
      const median = gaps.sort((x, y) => x - y)[15];
      gaps.length = 0;
      if (median > 21 && scale > 0.5) { scale = Math.max(0.5, scale * 0.85); upAfter = now + 20000; }
      else if (median <= 21 && scale < 1 && now > upAfter) { scale = Math.min(1, scale * 1.1); upAfter = now + 5000; }
    }

    let box = [0, 0, 0, 0], boxAt = -1e9;
    function followBox(now) {  // the lyric block, looked at twice a second: it moves only when the layout changes
      if (now - boxAt < 500) return false;
      boxAt = now;
      const r = ctl.box?.(), next = r ? [r.left / innerWidth, 1 - r.bottom / innerHeight, r.right / innerWidth, 1 - r.top / innerHeight] : [0, 0, 0, 0];
      if (next.every((v, i) => Math.abs(v - box[i]) < 0.002)) return false;
      box = next;
      return true;
    }

    const kick = limiter();
    function draw() {
      const t = ctl.time ? ctl.time() : performance.now() / 1000, m = motion === "full" ? ctl.bands?.() || QUIET : QUIET;
      const set = (p, size) => {
        gl.useProgram(p.p);
        gl.uniform2f(p.at("u_res"), size[0], size[1]);
        gl.uniform1f(p.at("u_time"), motion === "calm" ? t * 0.35 : t);
        gl.uniform1f(p.at("u_aspect"), w / h);
        gl.uniform4f(p.at("u_music"), m.bass, m.mid, m.high, 0);
        [0, 1, 2].forEach(i => gl.uniform3fv(p.at(`u_c${i}`), colours[i % colours.length]));
        gl.uniform1i(p.at("u_noise"), 0);
        gl.uniform1i(p.at("u_glow"), p === glow ? 0 : 1);  // the glow pass draws into unit 1: never read it there
      };
      const timed = timer && !query && (query = timer.createQueryEXT());
      if (timed) timer.beginQueryEXT(timer.TIME_ELAPSED_EXT, query);
      for (let n = 0; n < handle.repeat; n++) {
        if (glow) {
          gl.bindFramebuffer(gl.FRAMEBUFFER, fbo);
          gl.viewport(0, 0, gw, gh);
          set(glow, [gw, gh]);
          gl.drawArrays(gl.TRIANGLES, 0, 3);
        }
        gl.bindFramebuffer(gl.FRAMEBUFFER, null);
        gl.viewport(0, 0, w, h);
        set(main, [w, h]);
        gl.uniform4fv(main.at("u_box"), box);
        gl.uniform1f(main.at("u_lift"), 1 + KICK_LIFT * kick(m.kick, t));
        gl.drawArrays(gl.TRIANGLES, 0, 3);
      }
      if (timed) timer.endQueryEXT(timer.TIME_ELAPSED_EXT);
      handle.frames++;
    }

    let counted = 0, countFrom = 0;
    function measure(now) {  // the frames of the last second; with the meter, what one frame costs
      if (query && timer.getQueryObjectEXT(query, timer.QUERY_RESULT_AVAILABLE_EXT)) {
        if (!gl.getParameter(timer.GPU_DISJOINT_EXT)) handle.ms = timer.getQueryObjectEXT(query, timer.QUERY_RESULT_EXT) / 1e6;
        timer.deleteQueryEXT(query); query = null;
      }
      counted++;
      if (now - countFrom < 1000) return;
      handle.fps = countFrom ? Math.round(counted * 1000 / (now - countFrom)) : 0;
      counted = 0; countFrom = now;
      if (!ctl.meter || timer || !handle.fps) return;
      handle.ms = 1000 / handle.fps / handle.repeat;  // exact once the chip holds the rate back; a ceiling while it keeps up
      handle.repeat = Math.max(1, handle.repeat + (handle.fps >= 57 ? 1 : handle.fps < 45 ? -1 : 0));
    }

    let raf = 0, last = 0, lost = false;
    function loop(now) {
      raf = requestAnimationFrame(loop);
      if (LITE && now - last < 1000 / 30 - 4) return;  // lite: every other frame
      const moved = followBox(now) | resize();
      if (motion === "still" && !moved && handle.frames) return;  // still: drawn again only when the words' block moves
      if (last && motion !== "still") pace(now - last, now);
      last = now;
      draw();
      measure(now);
    }
    const handle = {
      frames: 0, fps: 0, ms: null, repeat: 1,
      get scale() { return scale; },
      chip: String(gl.getParameter(named ? named.UNMASKED_RENDERER_WEBGL : gl.RENDERER) || "unknown"),
      stop() { cancelAnimationFrame(raf); raf = 0; gl.getExtension("WEBGL_lose_context")?.loseContext(); canvas.remove(); fallback?.stop(); },
      pause(on) { cancelAnimationFrame(raf); raf = on || lost ? 0 : requestAnimationFrame(loop); },
    };
    let fallback = null;
    canvas.addEventListener("webglcontextlost", () => {  // the chip gave up: a still picture until the next song
      if (!raf) return;
      lost = true; cancelAnimationFrame(raf); raf = 0; canvas.remove(); fallback = still(el, palette);
    });
    raf = requestAnimationFrame(loop);
    return handle;
  }

  return { start, limiter };
})();
