// The dance-along between singers: finds a song's beats, plans the moves and draws the dancer. No state of its own:
// everything is a function of the song's time, so a frame can be drawn again, late or out of order.
// One global name: DANCE.
window.DANCE = (() => {
  // ---------------------------------------------------------------- the beat

  const breathe = () => new Promise(r => setTimeout(r));
  // The beats of a decoded song: { times (seconds), steady (0..1, how many gaps are like their neighbours), bpm }. Loudness rises in
  // three bands, the tempo by self-similarity, then the best chain of beats about that far apart (Ellis 2007).
  async function beats(buffer) {
    const HOP = 256, step = Math.max(1, Math.round(buffer.sampleRate / 22050)), rate = buffer.sampleRate / step, fps = rate / HOP;
    const x = buffer.getChannelData(0), n = Math.floor(buffer.length / step / HOP), rise = new Float32Array(n), kick = new Float32Array(n);
    const pole = hz => 1 - Math.exp(-2 * Math.PI * hz / rate), a = pole(150), b = pole(2000);
    let low = 0, mid = 0, before = [0, 0, 0], sum = 0, square = 0;
    for (let i = 0; i < n; i++) {
      if (i % 1500 === 1499) await breathe();  // in slices: the backdrop goes on moving
      const e = [0, 0, 0];
      for (let j = i * HOP; j < (i + 1) * HOP; j++) {
        let v = 0;
        for (let k = 0; k < step; k++) v += x[j * step + k];
        v /= step; low += a * (v - low); mid += b * (v - mid);
        e[0] += low * low; e[1] += (mid - low) ** 2; e[2] += (v - mid) ** 2;
      }
      const now = e.map(v => Math.log(1 + 1000 * v / HOP)), up = now.map((v, k) => Math.max(0, v - before[k]));
      rise[i] = up[0] + up[1] + up[2]; kick[i] = up[0]; before = now;
    }
    const env = new Float32Array(n), second = Math.round(fps);  // less the last second's average
    for (let i = 0; i < n; i++) { sum += rise[i] - (i >= second ? rise[i - second] : 0); env[i] = rise[i] - sum / Math.min(i + 1, second); square += env[i] ** 2; }
    const sd = Math.sqrt(square / n) || 1;
    for (let i = 0; i < n; i++) env[i] /= sd;
    await breathe();
    let best = 0, lag = 0;
    for (let l = Math.floor(fps * 60 / 190); l <= fps * 60 / 65; l++) {
      let s = 0;
      for (let i = l; i < n; i++) s += env[i] * env[i - l];
      s *= Math.exp(-0.5 * (Math.log2(60 * fps / l / 115) / 0.6) ** 2);  // tempos near 115 a minute are likelier
      if (s > best) { best = s; lag = l; }
    }
    if (!lag) return { times: [], steady: 0, bpm: 0 };
    await breathe();
    const chain = lag => {
      const score = new Float32Array(n), from = new Int32Array(n), near = Math.round(lag / 2);
      const cost = Array.from({ length: 2 * lag + 1 }, (_, d) => 100 * Math.log(Math.max(d, 1) / lag) ** 2);
      for (let i = 0; i < n; i++) {
        let top = 0, at = -1;
        for (let d = near; d <= 2 * lag && d <= i; d++) { const s = score[i - d] - cost[d]; if (s > top) { top = s; at = i - d; } }
        score[i] = env[i] + top; from[i] = at;
      }
      let i = n - 1;
      for (let j = Math.max(0, n - 2 * lag); j < n; j++) if (score[j] > score[i]) i = j;
      const frames = [];
      for (; i >= 0; i = from[i]) frames.unshift(i);
      // every second beat has the bigger kick: the dance starts on one of those
      const weight = [0, 0];
      frames.forEach((f, k) => { weight[k % 2] += Math.max(kick[f - 1] || 0, kick[f], kick[f + 1] || 0); });
      if (weight[1] > weight[0]) frames.shift();
      const times = frames.map(f => f / fps), gaps = times.slice(1).map((t, k) => t - times[k]), middle = list => [...list].sort((p, q) => p - q)[list.length >> 1];
      const alike = gaps.filter((g, k) => { const usual = middle(gaps.slice(Math.max(0, k - 16), k + 17)); return Math.abs(g - usual) < 0.06 * usual; });  // the neighbours: a song may speed up
      return { times, bpm: 60 / middle(gaps), steady: alike.length / Math.max(1, gaps.length) };
    };
    let found = chain(lag);
    if (found.steady < .9) for (const by of [2 / 3, 3 / 2]) {  // unsure: some songs pass for two thirds, or one and a half, of their tempo
      await breathe();
      const other = chain(Math.round(lag * by));
      if (other.steady > found.steady + .05) found = other;  // clearly better, or it stays
    }
    return found;
  }
  // Where a time falls, counted in beats: 12.5 is halfway between beats 12 and 13.
  function beatAt(times, t) {
    const last = times.length - 1;
    let lo = 0, hi = last;
    while (lo < hi) { const m = (lo + hi + 1) >> 1; if (times[m] <= t) lo = m; else hi = m - 1; }
    lo = Math.min(lo, last - 1);
    return lo + (t - times[lo]) / (times[lo + 1] - times[lo]);
  }

  // ---------------------------------------------------------------- the moves

  // The dancer has a person's joints in space: x to the screen's right, y up, z towards the room, a body about 2 high.
  // A move is two layers, as dancers count it: what the legs do and what the arms do, a pose every `per` beats, reached
  // exactly on the beat. The room copies it like a mirror, so L, l and A are what is on the screen's left.
  //   legs: x the weight to one side, y a dip, A and B the feet [x, lifted, forward, turned out, on its toes], hip the
  //         hips' tilt, turn the hips' twist, yaw the whole body's turn, knees apart (or together, below 0)
  //   arms: L and R the hands from between the shoulders [outwards, up, forward, which way the elbow goes?], l and r
  //         what the hands do, roll, twist and bow of the chest, tilt and nod of the head
  const legs = o => ({ x: 0, y: 0, hip: 0, turn: 0, yaw: 0, knees: .3, A: [-.16, 0, 0], B: [.16, 0, 0], ...o });
  const arms = o => ({ roll: 0, twist: 0, bow: 0, tilt: 0, nod: 0, l: "open", r: "open", L: [.33, -.52, .08], R: [.33, -.52, .08], ...o });
  const fist = o => arms({ l: "fist", r: "fist", ...o });
  const over = ([x, ...rest]) => [-x, ...rest];
  const turned = p => ({ ...p, x: -p.x, hip: -p.hip, turn: -p.turn, yaw: -p.yaw, A: over(p.B), B: over(p.A) });
  const other = p => ({ ...p, roll: -p.roll, twist: -p.twist, tilt: -p.tilt, L: p.R, R: p.L, l: p.r, r: p.l });
  const round = (n, f) => Array.from({ length: n }, (_, i) => f(2 * Math.PI * i / n, i));
  const twice = list => [...list, ...list];

  const sides = list => { const l = list.map(legs); return [...l, ...l.map(turned)]; };
  const SHIFT = sides([{ x: .13, hip: .1, A: [-.2, 0, 0, , .5], B: [.2, 0, 0] }]), SWING = sides([{ x: .17, y: -.04, hip: .24, A: [-.21, 0, 0, , .35], B: [.21, 0, 0] }]);
  const HOP = [legs({ y: -.11, A: [-.2, 0, 0], B: [.2, 0, 0] }), legs({ y: .13, A: [-.2, .14, 0, , .8], B: [.2, .14, 0, , .8] })];
  const across4 = way => [0, 1, 2, 3].map(i => { const x = way * (-.3 + .2 * i); return legs(i % 2 ? { x, A: [x - .1, 0, 0, , way > 0 ? .5 : 0], B: [x + .1, 0, 0, , way > 0 ? 0 : .5] } : { x, y: -.04, A: [x - .2, 0, 0], B: [x + .2, 0, 0] }); });
  const STEPS = {
    bounce: { per: 1, poses: [legs({})] },
    shift: { per: 1, poses: SHIFT },  // weight from foot to foot, the hip up on the side that carries it
    slow: { per: 2, poses: sides([{ x: .16, hip: .12, A: [-.24, 0, 0, , .6], B: [.24, 0, 0] }]) },
    touch: { per: 1, poses: sides([{ x: .08, y: -.03, A: [-.32, 0, 0], B: [.32, 0, 0] }, { x: .26, hip: .07, A: [.1, 0, .04, , .9], B: [.32, 0, 0] }]) },  // step, and close: one foot goes, the other stands
    wide: { per: 2, poses: sides([{ x: .14, y: -.05, A: [-.36, 0, 0], B: [.36, 0, 0], hip: .07 }]) },
    march: { per: .5, poses: sides([{ x: .08, hip: .06, A: [-.15, .34, .2, , .5], B: [.15, 0, 0] }, {}]) },  // one foot is always down
    gallop: { per: .5, poses: sides([{ x: .12, y: .02, hip: .06, A: [-.24, .26, .14, , .5], B: [.22, 0, 0] }, { y: -.1, A: [-.24, 0, 0], B: [.24, 0, 0] }]) },
    kick: { per: 1, poses: sides([{ x: .1, A: [-.2, .32, .46, , -.5], B: [.14, 0, 0] }, { y: -.04 }]) },
    heel: { per: 1, poses: [{ x: -.08, B: [.36, .03, .2, .5, -.7] }, {}, { x: .08, A: [-.36, .03, .2, .5, -.7] }, {}].map(legs) },
    stomp: { per: .5, poses: [{ x: .02, y: -.05 }, { x: -.07, B: [.17, .2, .14, , .4] }, { x: -.02, y: -.05 }, {}, {}, {}, {}, { x: .07, A: [-.17, .2, .14, , .4] }].map(legs) },
    jump: { per: .5, poses: HOP },
    knock: { per: .5, poses: [legs({ y: -.1, knees: .9, A: [-.22, 0, 0], B: [.22, 0, 0] }), legs({ y: -.1, knees: -.7, A: [-.22, 0, 0], B: [.22, 0, 0] })] },
    twist: { per: 1, poses: sides([{ x: .06, y: -.08, turn: .55, A: [-.13, 0, 0, -.5, .35], B: [.13, 0, 0, 1.1, .35] }]) },
    hips: { per: 1, poses: SWING },
    lunge: { per: 1, poses: sides([{ x: .18, y: -.07, hip: .05, A: [-.38, 0, 0, , .5], B: [.38, 0, 0] }]) },
    left: { per: 1, poses: across4(-1) },
    right: { per: 1, poses: across4(1) },
    turn: { per: .5, poses: [...round(8, (a, i) => legs({ yaw: a, A: [-.15, i % 2 ? .08 : 0, 0], B: [.15, i % 2 || !i ? 0 : .08, 0] })), ...Array.from({ length: 8 }, () => legs({}))] },  // small steps round
    glide: { per: 1, poses: round(8, (a, i) => legs({ yaw: .85, x: .3 * Math.cos(a), A: i % 2 ? [-.16, 0, .16, 0, .9] : [-.1, 0, -.2, 0, 0], B: i % 2 ? [.1, 0, -.2, 0, 0] : [.16, 0, .16, 0, .9] })) },
    monster: { per: 1, poses: sides([{ x: .15, hip: .05, A: [-.24, .16, .12, , .2], B: [.24, 0, 0] }, { x: .03, A: [-.24, 0, 0], B: [.24, 0, 0] }]) },
  };
  // The famous routines, 16 beats each (ketchup 12, as long as its "aserejé" line), feet and all
  const eight = list => Array.from({ length: 8 }, (_, i) => list[i % list.length]);
  STEPS.macarena = { per: .5, poses: [...Array.from({ length: 24 }, (_, i) => SHIFT[(i >> 1) % 2]), ...Array.from({ length: 6 }, (_, i) => SWING[(i >> 1) % 2]), ...HOP] };
  STEPS.ketchup = { per: .5, poses: [...Array.from({ length: 20 }, (_, i) => SHIFT[(i >> 1) % 2]), ...twice(STEPS.knock.poses)] };
  STEPS.saturday = { per: .5, poses: [...Array.from({ length: 24 }, (_, i) => (i < 8 || i > 15 ? SHIFT : SWING)[(i >> 1) % 2]), ...Array.from({ length: 4 }, (_, i) => SWING[(i >> 1) % 2]), ...HOP, ...HOP] };

  const HIPS = [.21, -.43, .08, [1, .25, -.35]], CLAP = [.025, -.1, .36], TOP = [.04, .64, -.13], OPEN = [.62, -.02, .2], WAIST = [.3, -.27, .26];
  const list = (poses, how = arms) => poses.map(o => how(o)), each = poses => [...poses, ...poses.map(other)];
  const OWN = ["march", "gallop", "kick", "heel", "stomp", "jump", "knock", "twist", "hips", "lunge", "left", "right", "turn", "glide", "monster", "macarena", "ketchup", "saturday"];  // steps that belong to their move
  const m = (steps, poses, per = 1, hold = .1, more = {}) => ({ legs: STEPS[steps], feet: OWN.includes(steps), arms: poses, per, hold, ...more });
  const one = o => ({ L: HIPS, l: "fist", ...o }), both = (p, does = "open", o = {}) => ({ L: p, R: p, l: does, r: does, ...o });
  // Hands that change one after the other: [which, where, what it does], the rest stays
  const chain = (start, changes) => { let now = start; return changes.map(([side, at, does]) => now = { ...now, ...(side ? { [side]: at, [side.toLowerCase()]: does || "open" } : at) }); };
  const F = [.3, 0, .56], CROSS = [-.19, -.06, .2, [.6, -1, .5]], NAPE = [.1, .36, -.2, [1, .3, -.2]], FRONT_HIP = [-.14, -.44, .2, [1, -.3, .3]], BACK_HIP = [.16, -.46, -.24, [1, 0, -.6]];
  const rolling = (n, y = () => -.17) => round(4, a => a).concat(round(4, a => a), round(4, a => a)).slice(0, n).map((a, i) => ({ L: [-.1, y(i) + .13 * Math.sin(a), .34 + .1 * Math.cos(a), [1, -.15, 0]], R: [-.1, y(i) - .13 * Math.sin(a), .34 - .1 * Math.cos(a), [1, -.15, 0]], l: "fist", r: "fist" }));
  const slow2 = list => list.flatMap(p => [p, p]);
  const MOVES = {
    ready: m("shift", each(list([{ roll: .03, L: [.36, -.4, .16], R: [.33, -.46, .06] }], fist))),
    step: m("touch", each(list([{ L: [.4, -.4, .1], R: [.4, -.4, .1] }, { roll: -.05, L: [.2, -.14, .34], R: [.26, -.14, .34] }], fist))),
    clap: m("touch", list([both(OPEN), both(CLAP, "flat", { nod: .1 })])),
    handsUp: m("shift", list([both([.36, .58, .06], "open", { nod: -.12 }), both([.5, .2, .1], "fist")])),
    sway: m("slow", each(list([{ roll: -.14, tilt: -.1, L: [.1, .62, -.13], R: [.6, .48, .06] }])), 2, .04),
    wave: m("shift", each(twice(list([one({ R: [.62, .42, .1] }), one({ R: [.26, .52, .14] })])))),
    point: m("wide", each(twice(list([one({ R: [.64, .52, .08], r: "point", roll: -.1, twist: .22, tilt: -.08 }), one({ R: [-.24, -.34, .28], r: "point", roll: .08, twist: -.3 })]))), 1, .2),
    roll: m("shift", list(rolling(4)), .5, 0),
    twist: m("twist", each(list([{ twist: -.35, L: [.52, -.2, .14], R: [.06, -.2, .36] }], fist))),
    stomp: m("stomp", list([both(WAIST, "fist"), both(WAIST, "fist"), both(TOP, "flat", { nod: -.15 }), both(OPEN)])),
    guitar: m("wide", list([{ L: [.62, .02, .16], R: [-.02, -.22, .28], roll: .1, bow: -.1, tilt: .12 }, { L: [.62, .02, .16], R: [.08, -.42, .26], roll: .1, bow: -.1, tilt: .12 }], fist), .5, .05),
    robot: m("bounce", each(list([{ L: [.52, .3, .08, [1, -1, 0]], R: [.52, -.3, .08, [1, 1, 0]], l: "flat", r: "droop" }, { twist: .25, ...both([.52, .3, .08, [1, -1, 0]], "flat") }])), 1, .5, { stiff: true }),
    turn: m("turn", list([...Array(4).fill(both([.66, .1, .1])), both(OPEN), both(CLAP, "flat"), both(OPEN), both(CLAP, "flat")]), 1, 0, { cue: 4 }),
    march: m("march", each(list([{ L: [.32, -.4, -.12], R: [.22, -.02, .34], twist: -.14 }], fist))),
    pump: m("wide", each(twice(list([{ L: HIPS, R: [.3, .6, .06], roll: -.05, nod: -.12 }, { L: HIPS, R: [.48, .18, .14], nod: .06 }], fist))), .5, .05),
    jump: m("jump", list([both([.5, .16, .14], "fist"), both([.38, .58, .04], "fist")]), .5, .05, { cue: 2 }),
    lasso: m("shift", round(4, a => fist({ L: HIPS, R: [.2 + .17 * Math.cos(a), .58, .06 + .17 * Math.sin(a)], tilt: .06 })), .5, 0, { cue: 4 }),
    heel: m("heel", list([both(HIPS, "fist", { roll: .05 }), both(HIPS, "fist"), both(HIPS, "fist", { roll: -.05 }), both(HIPS, "fist")])),
    claws: m("wide", each(list([{ twist: -.3, roll: .08, L: [.6, .34, .14], R: [.34, .36, .3], l: "claw", r: "claw" }, { twist: -.3, roll: .08, bow: .1, L: [.6, .06, .2], R: [.34, .06, .34], l: "claw", r: "claw" }]))),
    phone: m("shift", list([one({ R: [.3, .2, .14, [1, -.8, 0]], r: "phone", tilt: -.16, roll: -.05 }), one({ R: [.3, .19, .14, [1, -.8, 0]], r: "phone", tilt: -.08 })])),
    hips: m("hips", each(list([both(HIPS, "fist", { roll: .09 })])), 1, .04),
    monster: m("monster", each(list([{ roll: .08, tilt: .16, L: [.26, .1, .5], R: [.26, -.02, .5], l: "droop", r: "droop" }])), 2, .1),
    ymca: m("bounce", list([both([.62, .48, .04], "flat", { nod: -.1 }), both([.2, .02, .2, [1, 1.1, 0]], "droop"), { roll: .16, tilt: .1, L: [-.1, .62, -.13], R: [.5, -.38, .1] }, both(TOP, "flat", { nod: -.1 })]), 1, .3, { feet: true }),
    swim: m("shift", round(4, a => arms({ bow: .22, twist: .22 * Math.sin(a), L: [.24, .5 * Math.sin(a), .1 + .46 * Math.cos(a)], R: [.24, -.5 * Math.sin(a), .1 - .46 * Math.cos(a)], l: "flat", r: "flat" })), 1, 0),
    glide: m("glide", each(list([{ L: [.26, -.34, .3], R: [.28, -.4, -.2], bow: .06 }], fist)), 1, 0),
    shimmy: m("slow", each(list([{ twist: .3, roll: .03, L: [.62, -.12, .2], R: [.62, -.12, .2] }])), .5, 0),
    cheers: m("bounce", list([one({ R: [.2, -.1, .34], r: "fist" }), one({ R: [.3, .6, .08], r: "fist", roll: -.08, nod: -.15 }), one({ R: [.3, .6, .08], r: "fist", roll: -.1, nod: -.15 }), both([.38, .56, .06], "fist", { nod: -.1 })])),
    heart: m("slow", each(list([both([.07, .6, .1, [1, .1, 0]], "fist", { roll: -.08, tilt: -.08 })])), 2, .1),
    punch: m("lunge", each(list([{ twist: -.4, L: [.16, -.06, .28], R: [.66, .1, .34], roll: -.05 }], fist)), 1, .2, { cue: 2 }),
    snap: m("touch", each(list([both([.3, -.3, .24], "fist"), { l: "fist", roll: -.05, tilt: -.1, L: [.36, -.34, .2], R: [.52, .2, .22], r: "one" }]))),
    stack: m("bounce", [-.36, -.25, -.14, -.03].map((y, i) => fist({ L: [-.06, i % 2 ? y - .11 : y, .36, [1, -.1, 0]], R: [-.06, i % 2 ? y : y - .11, .36, [1, -.1, 0]] })), .5, .3),
    wag: m("shift", each(twice(list([one({ R: [.52, .22, .26], r: "one", tilt: -.08 }), one({ R: [.3, .24, .3], r: "one", tilt: .06 })]))), 1, .1, { cue: 4 }),
    // hook steps: the ones people know from the song
    ride: m("gallop", list([both([-.02, -.2, .38], "fist"), both([-.02, -.32, .36], "fist")]), .5, .05),                                      // crossed wrists hold the reins
    kick: m("kick", list([both(HIPS, "fist", { bow: -.08 }), both(HIPS, "fist")])),
    left: m("left", list([one({ R: HIPS, r: "fist", L: [.64, -.02, .14], l: "point" }), { R: [.2, -.14, .34], r: "fist", L: [.4, -.1, .3], l: "fist" }]), 1, .1, { cue: 4 }),
    right: m("right", list([one({ R: [.64, -.02, .14], r: "point" }), { L: [.2, -.14, .34], l: "fist", R: [.4, -.1, .3], r: "fist" }]), 1, .1, { cue: 4 }),
    train: m("shift", round(4, a => fist({ L: [.3, -.24 + .12 * Math.sin(a), .22 + .16 * Math.cos(a)], R: [.3, -.24 - .12 * Math.sin(a), .22 - .16 * Math.cos(a)], bow: .1 })), .5, 0),
    egypt: m("touch", each(list([{ twist: .3, L: [.5, .28, .06, [1, -1, 0]], R: [.5, -.28, -.04, [1, 1, 0]], l: "bend", r: "bend" }])), 2, .4, { stiff: true }),
    macarena: m("macarena", list(chain({ L: [.34, -.48, .08], R: [.34, -.48, .08] }, [["R", F], ["L", F], ["R", F, "palm"], ["L", F, "palm"], ["R", CROSS], ["L", CROSS], ["R", NAPE], ["L", NAPE],
      ["R", FRONT_HIP], ["L", FRONT_HIP], ["R", BACK_HIP], ["L", BACK_HIP], ["", { roll: .09 }], ["", { roll: -.09 }], ["", { roll: .09 }], ["", { ...both(TOP, "flat"), roll: 0 }]])), 1, .3, { whole: true }),
    ketchup: m("ketchup", list([...slow2([1, -1, 1, -1].map(s => ({ L: [-.02 + .11 * s, -.16, .34], R: [-.02 + .11 * s, -.28, .4], l: "blade", r: "blade" }))),                         // hands over each other
      ...slow2([one({ R: [.34, .16, -.02], r: "thumb", tilt: -.1 }), one({ R: [.34, -.06, .3], r: "thumb" }), { R: HIPS, r: "fist", L: [.34, .16, -.02], l: "thumb", tilt: .1 }, { R: HIPS, r: "fist", L: [.34, -.06, .3], l: "thumb" }]),  // a thumb over the shoulder
      ...rolling(4, i => -.34 + .12 * i),                                                                                                                                          // roll the arms, up and up
      ...Array(4).fill({ R: [.03, .38, .24, [1, .2, 0]], r: "blade", L: [.08, .36, -.2, [1, .3, -.2]] })]), .5, .1, { whole: true, cue: 12 }),                                               // one hand in front, one behind, knees knock
    saturday: m("saturday", list([...slow2([{ L: [.1, .5, .16], R: [.6, .4, .08], roll: -.1 }, { L: [.6, .4, .08], R: [.1, .5, .16], roll: .1 }, { L: [.1, .5, .16], R: [.6, .4, .08], roll: -.1 }, { L: [.6, .4, .08], R: [.1, .5, .16], roll: .1 }]),
      ...rolling(8).map(p => ({ ...p, bow: .22 })),
      ...slow2(chain(both(WAIST), [["R", [.22, -.6, .24]], ["L", [.22, -.6, .24]], ["R", BACK_HIP], ["L", BACK_HIP]])),
      ...slow2([{ ...both(BACK_HIP), roll: .09 }, { ...both(BACK_HIP), roll: -.09 }]), ...twice([both([.5, .16, .14], "fist"), both([.38, .58, .04], "fist")])]), .5, .1, { whole: true }),
  };
  // Signs: what the arms say on a sung word, two beats long, while the feet dance on
  const sign = (...poses) => m("shift", list(poses), 2 / poses.length, .12, { sign: true, feet: false });
  const fan = s => one({ R: [.27 + .05 * s, .17, .26], r: "flat", tilt: .05 * s }), wiggle = s => both([.54 + .03 * s, .22 - .03 * s, .24], "open", { roll: .04 * s });
  Object.assign(MOVES, {
    you: sign(one({ R: [.42, .02, .48], r: "point" }), one({ R: [.36, -.03, .4], r: "point" })),
    me: sign(both([.06, -.18, .2], "blade", { bow: -.06 }), both([.07, -.2, .24], "blade")),
    love: sign(both([.055, -.1, .34, [1, -.1, 0]], "droop", { love: 1, tilt: .1 }), both([.055, -.08, .44, [1, -.1, 0]], "droop", { love: 1, tilt: -.1 })),
    look: sign(one({ R: [.1, .38, .22, [1, .1, 0]], r: "blade", twist: .25 }), one({ R: [.1, .38, .22, [1, .1, 0]], r: "blade", twist: -.25 })),
    hear: sign(one({ R: [.29, .24, .02, [1, -.2, -.2]], tilt: -.16 }), one({ R: [.3, .25, .02, [1, -.2, -.2]], tilt: -.1 })),
    think: sign(one({ R: [.26, .34, .12, [1, -.1, 0]], r: "point", tilt: .1 }), one({ R: [.28, .33, .12, [1, -.1, 0]], r: "point", tilt: .04 })),
    crazy: sign(...round(4, a => one({ R: [.32 + .05 * Math.cos(a), .34 + .05 * Math.sin(a), .14, [1, -.1, 0]], r: "point", tilt: .1 * Math.cos(a) }))),
    stop: sign(one({ R: [.3, .06, .52], r: "palm", bow: -.05 }), one({ R: [.3, .05, .48], r: "palm" })),
    no: sign(both([-.08, -.02, .34, [1, -.6, 0]], "blade", { nod: .1 }), both([.42, -.06, .3], "blade", { tilt: .06 })),
    up: sign(both([.32, .6, .06], "one", { nod: -.16 }), both([.34, .48, .1], "one", { nod: -.06 })),
    down: sign(both([.34, -.46, .26], "droop", { bow: .18, nod: .16 }), both([.34, -.36, .3], "droop", { bow: .1 })),
    strong: sign(both([.44, .22, .04, [1, -.6, 0]], "fist"), both([.36, .27, .06, [1, -.6, 0]], "fist", { bow: -.08 })),
    sleep: sign({ L: [-.24, -.03, .27], R: [.28, .01, .2], l: "blade", r: "blade", tilt: -.3 }, { L: [-.24, -.03, .27], R: [.28, .01, .2], l: "blade", r: "blade", tilt: -.24 }),
    wake: sign(both([.24, .02, .22], "fist", { bow: .1 }), both([.56, .5, 0], "open", { bow: -.12, nod: -.16 })),
    clock: sign({ L: [.02, -.18, .34, [1, -.2, 0]], l: "fist", R: [.02, -.04, .4], r: "point", nod: .14 }, { L: [.02, -.18, .34, [1, -.2, 0]], l: "fist", R: [.02, -.1, .4], r: "point", nod: .14 }),
    baby: sign({ L: [-.1, -.24, .32, [1, -.6, 0]], R: [-.1, -.31, .35, [1, -.6, 0]], l: "blade", r: "blade", roll: .12, tilt: .12 }, { L: [-.1, -.24, .32, [1, -.6, 0]], R: [-.1, -.31, .35, [1, -.6, 0]], l: "blade", r: "blade", roll: -.12, tilt: -.12 }),
    kiss: sign(one({ R: [.05, .16, .28], r: "flat" }), one({ R: [.42, .14, .46], r: "palm", nod: -.06 })),
    bye: sign(...[1, 0, 1, 0].map(k => one({ R: [k ? .6 : .34, k ? .4 : .5, .12], roll: -.05 }))),
    gimme: sign(both([.26, -.04, .54], "palm", { bow: .06 }), both([.2, -.24, .26], "fist", { bow: -.06 })),
    fire: sign(both([.16, -.3, .3]), both([.28, .02, .3]), both([.34, .3, .2]), both([.42, .56, .08], "open", { nod: -.1 })),
    hot: sign(fan(1), fan(-1), fan(1), fan(-1)),
    fly: sign(both([.67, .2, 0], "blade", { roll: .1 }), both([.64, -.16, .04], "blade", { roll: -.1 })),
    world: sign(both([.12, .5, .22]), both([.67, .06, .08], "palm", { bow: -.08 })),
    hair: sign(one({ R: [.22, .4, .1], tilt: .14 }), one({ R: [.54, .34, -.08], tilt: -.2 })),
    face: sign(both([.24, .16, .16, [1, -.7, 0]], "flat", { tilt: .12 }), both([.24, .2, .16, [1, -.7, 0]], "flat", { tilt: -.12 })),
    crown: sign(both([.16, .54, .1, [1, .1, 0]], "claw", { nod: -.06 }), both([.17, .5, .1, [1, .1, 0]], "claw")),
    cry: sign(...[1, -1, 1, -1].map(k => both([.1, .28 + .02 * k, .24, [1, -.4, 0]], "fist", { bow: .1, tilt: .08 * k }))),
    free: sign(both([-.08, -.08, .36, [1, -.6, 0]], "fist", { bow: .1 }), both([.62, .34, .06], "open", { bow: -.12, nod: -.1 })),
    rain: sign(...[.5, .24, 0, -.24].map((y, i) => both([.34 + .03 * (i % 2), y, .3], "droop", { nod: y > .3 ? -.1 : 0 }))),
    shh: sign(one({ R: [.0, .07, .27], r: "one", bow: .06 }), one({ R: [.0, .09, .27], r: "one", bow: .1 })),
    jazz: sign(wiggle(1), wiggle(-1), wiggle(1), wiggle(-1)),
    come: sign(...[0, 1, 0, 1].map(k => one({ R: k ? [.3, .1, .28] : [.36, -.02, .5], r: "palm" }))),
    first: sign(one({ R: [.34, .5, .16], r: "one", nod: -.06 }), one({ R: [.34, .42, .2], r: "one" })),
    sing: sign({ R: [.05, .1, .27], r: "fist", L: [.6, .2, .1], nod: -.08 }, { R: [.05, .1, .27], r: "fist", L: [.62, .32, .08], nod: -.12, roll: .06 }),
    push: sign(both([.2, -.06, .28], "palm"), both([.24, 0, .58], "palm", { bow: .08 })),
    shake: sign(...[1, -1, 1, -1].map(k => ({ L: [.02 - .08 * k, .04, .38], R: [.02 + .08 * k, -.2, .4], l: "fist", r: "fist" }))),
    stir: sign(...round(4, a => fist({ L: [.02 - .12 * Math.cos(a), -.2, .36 + .1 * Math.sin(a)], R: [.02 + .12 * Math.cos(a), -.27, .38 + .1 * Math.sin(a)] }))),
    knees: sign(both([.2, -.58, .26], "blade", { bow: .3 }), both([-.02, -.58, .28], "blade", { bow: .3 })),
    ring: sign(...["open", "palm", "open", "palm"].map(r => one({ R: [.36, .28, .24, [1, -.8, 0]], r }))),
    chop: sign(one({ R: [.4, .36, .16], r: "blade" }), one({ R: [.04, -.12, .42], r: "blade", twist: -.2 })),
    thrust: sign(...[1, -1, 1, -1].map(k => both(HIPS, "fist", { bow: .14 * k }))),
  });
  // A freeze holds one of these, funny but easy to hold
  const FREEZES = [[legs({ x: .1, A: [-.34, .34, .16, .8, .3], B: [.1, 0, 0] }), arms({ roll: -.14, tilt: -.2, L: [.66, -.02, .1], R: [.62, .42, .1] })],
                   [legs({ y: -.12, A: [-.4, 0, 0], B: [.4, 0, 0] }), arms({ roll: -.1, tilt: -.2, L: HIPS, l: "fist", R: [.62, .52, .08], r: "point" })],
                   [legs({ x: .04, y: -.05, A: [-.24, 0, 0], B: [.24, 0, 0] }), arms({ L: [.52, .3, .08, [1, -1, 0]], R: [.52, -.3, .08, [1, 1, 0]], l: "flat", r: "droop", tilt: .25 })]];

  // Words that have a sign in every song, in the languages of the pages and a little Italian. The second list is for words
  // that songs are full of: they only get their turn where a line has nothing better to act.
  const SAY = {
    love: "love loves lover loving liebe lieb verliebt amor amo amore amour aime", heart: "heart hearts herz corazón coeur cuore", look: "look looking see watch watching eyes eye read schau sehen augen mira ver ojos regarde yeux",
    hear: "hear hears listen hör hören escucha écoute", crazy: "crazy mad insane verrückt loco loca fou folle matto", stop: "stop halt basta arrête", up: "up high higher rise roof hoch oben arriba", down: "down fall falls falling low floor ground unten runter abajo",
    strong: "strong power survive muscle stark kraft fuerte forte", punch: "fight fighting hit kampf", sleep: "sleep dream dreams night tonight nacht träume traum schlafen noche sueño nuit rêve", clock: "midnight clock hour mitternacht minuit midi", wake: "wake morning sun shine sonne tag sol soleil",
    kiss: "kiss kisses kissy kuss beso baiser bacio", bye: "goodbye bye leave leaving gone tschüss adiós adieu", fire: "fire burn burns burning feuer fuego feu", hot: "hot heat heiß caliente chaud", fly: "fly flying wings bird wind sky fliegen flieg himmel vola volar voler ciel",
    world: "world everything everybody everyone welt mundo monde mondo", hair: "hair haare pelo cheveux", face: "face beautiful pretty smile schön gesicht cara beautiful belle bella", crown: "queen king crown princess königin könig reina rey reine roi", cry: "cry crying tears weinen tränen llorar pleure",
    free: "free freedom break frei freiheit libre libertad liberté", rain: "rain raining regen lluvia pluie", shh: "shut quiet silence secret", jazz: "party fun show magic fiesta fête spaß", phone: "phone telephone telefon", clap: "clap klatsch", handsUp: "hands hände manos mains",
    jump: "jump jumping spring salta saute", march: "walk walked walking run running march geh laufen marche", turn: "turn turning dreh vuelta", swim: "sea seas ocean swim swimming meer schwimm", roll: "dance dancing roll rolling boogie tanz tanzen baila bailar danse danser", shimmy: "shake", hips: "hips",
    twist: "twist", guitar: "guitar music rock gitarre", sing: "sing singing song karaoke lied canta canzone chante", cheers: "drink drinks wine whiskey whisky beer bier trink salud cerveza santé", first: "number eins", baby: "baby babe babies",
  };
  const OFTEN = { you: "you you're your du dich dir tú toi vous", me: "me my i'm mich mir moi", no: "no never can't won't don't nie nein niemals nunca jamais", think: "think know mind remember believe weiß denk pienso", gimme: "want wanna give take need gib nimm quiero", clock: "time now late zeit jetzt tiempo hora", come: "come komm ven viens" };

  // ---------------------------------------------------------------- which moves, when

  // A song's moves as dance-songs.txt has them: "verse moves / chorus moves word=move". A song without any gets those
  // of its kind of music (the song's theme). A name that isn't a move is left out.
  const STYLES = { rock: "guitar step snap / pump jump stomp", neon80s: "step snap roll / twist jump clap", disco: "sway step hips / point roll turn",
                   celtic: "march clap heel / jump stomp swim", halloween: "monster step claws / stomp monster twist", other: "step sway snap / handsUp clap shimmy" };
  const own = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
  const plain = w => String(w).toLowerCase().replace(/\bi['’]m\b/, "iam").replace(/[^\p{L}\p{N}]/gu, "");  // "I'm" isn't the German "im"
  const SIGNS = new Map();  // word -> { move, weight }
  for (const [said, weight] of [[OFTEN, 1], [SAY, 2]]) for (const move in said) for (const w of said[move].split(" ")) SIGNS.set(plain(w), { move, weight });
  function read(text, theme) {
    const words = String(text || "").split(/\s+/).filter(Boolean), cues = [], lists = [[], []];
    let which = 0;
    for (const w of words) {
      const [said, to] = w.split("=");
      if (w === "/") which = 1;
      else if (to) { if (own(MOVES, to) || to === "none") cues.push({ words: said.split("_").map(plain), move: to }); } else if (own(MOVES, w)) lists[which].push(w);
    }
    cues.sort((a, b) => b.words.length - a.words.length);  // "to the left" before "left"
    const style = () => read(own(STYLES, theme) ? STYLES[theme] : STYLES.other);
    if (!lists[0].length && !lists[1].length) return { ...style(), cues };
    return { verse: lists[0].length ? lists[0] : lists[1], chorus: lists[1].length ? lists[1] : lists[0], cues };
  }
  // The chorus, as [start, end] in seconds: runs of lines that come back in the song, a few words apart at most.
  function chorus(lyrics) {
    const lines = lyrics.map(l => new Set(l.text.toLowerCase().split(/\s+/).map(plain).filter(Boolean)));
    const alike = (a, b) => { let n = 0; a.forEach(w => { n += b.has(w); }); return n >= .75 * Math.max(a.size, b.size); };
    const runs = [];
    lyrics.forEach((l, i) => {
      if (!lines[i].size || !lines.some((other, j) => j !== i && other.size && alike(lines[i], other))) return;
      const last = runs[runs.length - 1];
      if (last && l.start - last[1] < 4) last[1] = l.end; else runs.push([l.start, l.end]);
    });
    return runs.filter(([a, b]) => b - a >= 7);
  }
  // The words that are acted: [{ from, to, move, base, cue, said }] in beats. The song's own cues always; a sign from SAY
  // at most twice a line, four beats apart, so there is time to see it, do it and get back. Each line is looked at by
  // itself: a line that comes back is acted the same way again.
  function acted(times, lyrics, cues) {
    const out = [];
    for (const line of lyrics) {
      const words = line.words || [], keys = words.map(w => plain(w.w)), found = [];
      for (let i = 0; i < words.length; i++) {
        const mine = cues.find(c => c.words.every((w, k) => keys[i + k] === w)), sign = SIGNS.get(keys[i]), move = mine ? mine.move : sign?.move;
        if (!move || move === "none") continue;
        const b = beatAt(times, words[i].t), from = MOVES[move].sign ? Math.round(2 * b) / 2 : Math.round(b), n = mine ? mine.words.length : 1;
        const long = MOVES[move].cue || Math.max(2, Math.min(8, MOVES[move].arms.length * MOVES[move].per));
        found.push({ from, to: from + long, move, base: from, cue: true, weight: mine ? 3 : sign.weight, said: words.slice(i, i + n).map(w => w.w).join(" ").replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, "") });
        i += n - 1;
      }
      const kept = [], apart = (a, b) => a.weight === 3 && b.weight === 3 ? 2 : 4;
      for (const c of [...found].sort((a, b) => b.weight - a.weight || a.from - b.from)) {
        const same = kept.find(k => k.move === c.move && c.from >= k.from && c.from <= k.to + 1 && c.to - k.from <= 8);
        if (same) { same.to = Math.max(same.to, c.to); continue; }  // "beat it, beat it": it goes on
        if (kept.every(k => Math.abs(k.from - c.from) >= apart(k, c)) && (c.weight === 3 || kept.filter(k => k.weight < 3).length < 2)) kept.push(c);
      }
      out.push(...kept);
    }
    out.sort((a, b) => a.from - b.from);
    return out.filter((c, i) => {  // across the lines too
      const last = out.slice(0, i).reverse().find(o => !o.gone);
      if (last && c.from < last.to + (c.weight === 3 ? 0 : 1)) { if ((c.weight > last.weight && c.from - last.from >= 1) || (c.move === last.move && c.from - last.from >= 8)) last.to = Math.min(last.to, c.from); else c.gone = true; }
      return !c.gone;
    });
  }
  // The song's plan in beats: [{ from, to, move, base }], base the beat its poses count from. The verse goes through its
  // moves; every chorus has the same routine, so the room learns it. Two or three freezes, best in a verse. A sung word
  // with a move of its own breaks in and the move before it goes on after; for a sign only the arms do, so the plan has a
  // second list, `feet`.
  function plan(times, lyrics = [], moves = "", theme = "") {
    const count = times.length, { verse, chorus: routine, cues } = read(moves, theme), lines = lyrics.map(l => beatAt(times, l.start));
    // Where nearly every line starts on the same count of four, that count is "one" and the routines start on it.
    // Otherwise on any strong beat: lines that start before or after their "one" would mislead.
    const near = (b, step, first) => first + step * Math.round((b - first) / step), same = one => lines.filter(b => Math.abs(b - near(b, 4, one)) < .75).length;
    const one = lines.length < 8 ? undefined : [0, 2].find(o => same(o) >= .8 * lines.length), START = 8 + (one || 0);
    const even = t => Math.max(START, Math.min(count, one === undefined ? near(beatAt(times, t), 2, 0) : near(beatAt(times, t), 4, one)));
    let sung = chorus(lyrics).map(([a, b]) => [even(a), even(b)]).filter(([a, b]) => b - a >= 12);
    if (sung.reduce((n, [a, b]) => n + b - a, 0) < .15 * count) {  // hardly any words, or none that come back: by turns
      sung = [];
      for (let a = START + 32; a < count; a += 64) sung.push([a, Math.min(count, a + 32)]);
    }
    let parts = [{ from: 0, to: START, move: "ready", base: 0 }], at = START, v = 0;
    const lay = (to, big) => {  // blocks of about 16 beats
      const n = to - at;
      if (n < 8) { if (n > 0) parts[parts.length - 1].to = at = to; return; }
      const blocks = Math.max(1, Math.round(n / 16));
      for (let i = 0; i < blocks; i++) {
        const end = i === blocks - 1 ? to : at + 16;
        parts.push({ from: at, to: end, move: big ? routine[i % routine.length] : verse[v++ % verse.length], base: at, big }); at = end;
      }
    };
    for (const [a, b] of sung) { lay(a, false); lay(b, true); }
    lay(count, false);
    for (const share of count > 420 ? [.3, .55, .8] : [.36, .7]) {
      const cost = p => p.move === "freeze" || p.to - p.from < 16 || p.from < 40 || p.to > count - 16 ? Infinity : Math.abs(p.from - share * count) + (p.big ? 40 : 0);
      const best = parts.reduce((a, b) => cost(b) < cost(a) ? b : a), i = parts.indexOf(best);
      if (cost(best) > count * .2) continue;
      parts.splice(i, 1, { from: best.from, to: best.from + 8, move: "freeze", base: best.from }, { ...best, from: best.from + 8, base: best.from + 8, move: MOVES[best.move].whole ? "clap" : best.move });  // a routine starts again at its beginning
    }
    let feet = parts;
    const into = (list, c) => list.flatMap(p => p.to <= c.from || p.from >= c.to ? [p] : [...(p.from < c.from ? [{ ...p, to: c.from }] : []), ...(p.to > c.to ? [{ ...p, from: c.to, back: true }] : [])]).concat(c).sort((a, b) => a.from - b.from);
    for (const c of acted(times, lyrics, cues)) {
      const over = parts.filter(p => p.from < c.to && c.from < p.to);
      if (c.from < START || c.to > count || c.to - c.from < 1 || over.some(p => p.move === "freeze" || (c.weight < 3 && MOVES[p.move].whole))) continue;  // a famous routine stays whole
      parts = into(parts, c);
      if (MOVES[c.move].feet) feet = into(feet, c);
    }
    parts.feet = feet;
    return parts;
  }

  // ---------------------------------------------------------------- from one pose to the next

  // How people really move, measured on 383 dances by professional dancers (the AIST++ recordings, only to learn from):
  // the body lands on the beat and sinks a little after it, the arms are hardly ever still, the forearm follows the upper
  // arm and the head follows the body by a few hundredths of a second, and the trunk is never stiff.
  const mix = (a, b, s) => a + (b - a) * s, clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
  const reachOut = s => s * s * s * (10 - 15 * s + 6 * s * s);  // an arm's way from rest to rest: the least jerk (Flash and Hogan 1985)
  const ease = s => .5 - .5 * Math.cos(Math.PI * s);
  const partAt = (parts, b) => parts.find(p => b < p.to) || parts[parts.length - 1];
  // One layer of the dance ("legs" or "arms") on beat b: the pose it left, the one it goes to and how far it is.
  function layer(all, b, which) {
    const parts = which === "legs" ? all.feet || all : all, at = parts.indexOf(partAt(parts, b)), part = parts[at];
    const pose = (p, k) => {
      if (p.move === "freeze") return FREEZES[Math.round(p.from / 8) % FREEZES.length][which === "legs" ? 0 : 1];
      const mv = MOVES[p.move], poses = which === "legs" ? mv.legs.poses : mv.arms, per = which === "legs" ? mv.legs.per : mv.per, i = Math.floor((k - p.base) / per + 1e-6);
      return poses[((i % poses.length) + poses.length) % poses.length];
    };
    if (part.move === "freeze") return { p: pose(part), q: pose(part), f: 0, hold: 0 };
    const mv = MOVES[part.move], per = which === "legs" ? mv.legs.per : mv.per;
    const k = part.base + Math.floor((b - part.base) / per + 1e-9) * per, end = Math.min(k + per, part.to), next = end >= part.to && parts[at + 1];
    return { p: pose(part, k), q: next ? pose(next, end) : pose(part, k + per), f: clamp((b - k) / (end - k), 0, 1), hold: mv.hold };
  }
  function legsAt(parts, b) {
    const { p, q, f } = layer(parts, b, "legs"), full = 2 * Math.PI, w = ease(f), s = reachOut(clamp((f - .08) / .92, 0, 1));  // the weight goes first, then the foot
    const foot = (u, w) => {
      const way = Math.hypot(w[0] - u[0], (w[2] || 0) - (u[2] || 0)), v = [0, 1, 2, 3, 4].map(i => mix(u[i] ?? (i === 3 ? .42 : 0), w[i] ?? (i === 3 ? .42 : 0), s));
      v[1] += Math.sin(Math.PI * s) * Math.min(.1, way * .45);  // a step lifts the foot
      return v;
    };
    const yaw = q.yaw < p.yaw - Math.PI ? q.yaw + full : q.yaw;  // a full turn goes on round
    return { x: mix(p.x, q.x, w), y: mix(p.y, q.y, w), hip: mix(p.hip, q.hip, w), turn: mix(p.turn, q.turn, w), knees: mix(p.knees, q.knees, w), yaw: mix(p.yaw, yaw, w), A: foot(p.A, q.A), B: foot(p.B, q.B) };
  }
  const SHOULDER = .215, UPPER = .34, FORE = .33, vec = (a, b, f) => [f(a[0], b[0]), f(a[1], b[1]), f(a[2], b[2])], len = v => Math.hypot(...v);
  const add = (a, b) => vec(a, b, (x, y) => x + y), sub = (a, b) => vec(a, b, (x, y) => x - y), times3 = (a, k) => a.map(x => x * k);
  // The joint between two bones that reach from a towards b, bent the way of `pole`; and where the end really gets to.
  function joint(a, b, one, two, pole) {
    let d = sub(b, a), l = len(d) || .001;
    const most = (one + two) * .998, u = times3(d, 1 / l);
    if (l > most) { l = most; b = add(a, times3(u, l)); }
    const along = (one * one - two * two + l * l) / (2 * l), off = Math.sqrt(Math.max(0, one * one - along * along));
    const dot = pole[0] * u[0] + pole[1] * u[1] + pole[2] * u[2], side = sub(pole, times3(u, dot)), n = len(side) || 1;
    return [add(a, add(times3(u, along), times3(side, off / n))), b];
  }
  // An arm as two directions, the upper arm's and the forearm's, for a hand in its place.
  function reach([x, y, z, pole]) {
    const from = [SHOULDER, -.035, 0], way = pole || [.75, -.75 * (1 - ease(clamp(Math.abs(y) / .5, 0, 1))), -.25];  // the elbow: out and down, level with the arms up
    const [elbow, hand] = joint(from, [x, y, z], UPPER, FORE, way);
    return [times3(sub(elbow, from), 1 / UPPER), times3(sub(hand, elbow), 1 / FORE)];
  }
  // Each turns round its own joint, as in a real arm: no elbow flips over and no hand cuts through the body. Between two
  // almost opposite ways (hand on the hip, hand up) it goes round by the front.
  const FRONT = [Math.SQRT1_2, 0, Math.SQRT1_2];
  function swing(a, b, s) {
    const dot = clamp(a[0] * b[0] + a[1] * b[1] + a[2] * b[2], -1, 1), angle = Math.acos(dot);
    if (dot < -.5 && len(sub(a, FRONT)) > .3 && len(sub(b, FRONT)) > .3) return s < .5 ? swing(a, FRONT, 2 * s) : swing(FRONT, b, 2 * s - 1);
    if (angle < .001) return a;
    return add(times3(a, Math.sin((1 - s) * angle) / Math.sin(angle)), times3(b, Math.sin(s * angle) / Math.sin(angle)));
  }
  // The upper arm a little before the beat, the forearm a little after: together the hand is there on it. A robot has no such thing.
  function armsAt(parts, b, still) {
    const now = layer(parts, b, "arms"), stiff = still || MOVES[partAt(parts, b).move]?.stiff, o = {};
    const go = ({ f, hold }) => f < hold ? -.06 * Math.min(1, hold / .2) * Math.sin(Math.PI * f / hold) : reachOut((f - hold) / (1 - hold));  // it winds up a little first
    const at = lag => { const l = stiff || !lag ? now : layer(parts, Math.max(0, b + lag), "arms"); return { ...l, s: go(l) }; }, first = at(.05), late = at(-.05), s = go(now);
    for (const [k, does] of [["L", "l"], ["R", "r"]]) {
      const turn = (l, i) => swing(reach(l.p[k])[i], reach(l.q[k])[i], l.s), fore = turn(late, 1), was = stiff ? fore : turn(at(-.14), 1);
      o[k] = [turn(first, 0), fore];
      o[does] = s < .5 ? now.p[does] : now.q[does];
      o[does + "Lag"] = clamp((was[0] * fore[1] - was[1] * fore[0]) * -.7, -.4, .4);  // the hand trails behind
    }
    for (const k of ["roll", "twist", "bow", "tilt", "nod"]) o[k] = mix(now.p[k], now.q[k], ease(clamp(now.f, 0, 1)));
    o.love = (now.p.love || 0) * (1 - clamp(s, 0, 1)) + (now.q.love || 0) * clamp(s, 0, 1);
    return o;
  }
  // The whole body on beat b: the legs, the arms, and what trunk and head do with the weight and the beat by themselves.
  function poseAt(parts, b, still) {
    const low = legsAt(parts, b), up = armsAt(parts, b, still), head = { turn: 0 };
    if (still) return { low, up, head };
    const wave = late => Math.cos(2 * Math.PI * (b - late)), weight = late => legsAt(parts, Math.max(0, b - late)).x, stiff = MOVES[partAt(parts, b).move]?.stiff ? .3 : 1;
    up.bow += stiff * .15 * wave(.2); up.nod += stiff * .5 * wave(.27);  // the chest gives on the beat, the head nods after it
    up.twist -= stiff * 1.0 * weight(.06); up.tilt -= stiff * .8 * weight(.14); head.turn = stiff * 1.5 * weight(.2);  // the chest turns against the weight, the head goes with it
    return { low, up, head };
  }

  // ---------------------------------------------------------------- the body

  const THIGH = .43, SHIN = .42, ANKLE = .075, SPINE = .5;
  const rotY = ([x, y, z], a) => [x * Math.cos(a) + z * Math.sin(a), y, -x * Math.sin(a) + z * Math.cos(a)];
  const rotZ = ([x, y, z], a) => [x * Math.cos(a) - y * Math.sin(a), x * Math.sin(a) + y * Math.cos(a), z];
  const rotX = ([x, y, z], a) => [x, y * Math.cos(a) - z * Math.sin(a), y * Math.sin(a) + z * Math.cos(a)];
  // Every joint in space for a pose; t is the beat (for the bounce).
  function body({ low, up, head }, t, still) {
    const dip = still ? 0 : .5 + .5 * Math.cos(2 * Math.PI * (t - .13)), root = v => rotY(v, low.yaw);  // down with the beat, lowest just after it
    const feet = [low.A, low.B].map(([x, y, z, out, toe], i) => {
      const spot = add(root([x - low.x, 0, z]), [low.x, y, 0]), yaw = low.yaw + (i ? out : -out) + low.turn * .3;
      const toes = add(spot, rotY([0, 0, .1], yaw)), heel = Math.sin(clamp(toe, -.9, .95)) * .13;  // on its toes the heel is up; on its heel, the toes
      return { ankle: add(spot, [0, ANKLE + Math.max(0, heel), 0]), toe: add(toes, [0, .035 + Math.max(0, -heel) * 1.3, 0]), heel: add(add(spot, rotY([0, 0, -.045], yaw)), [0, .035 + Math.max(0, heel), 0]) };
    });
    const hipAt = (y, i) => add([low.x, y, 0], rotY(rotZ([i ? .095 : -.095, 0, 0], low.hip), low.yaw + low.turn));
    let y = .885 + low.y - .045 * dip;
    feet.forEach((f, i) => { const h = hipAt(0, i), d = Math.hypot(h[0] - f.ankle[0], h[2] - f.ankle[2]); y = Math.min(y, f.ankle[1] - h[1] + Math.sqrt(Math.max(.05, ((THIGH + SHIN) * .985) ** 2 - d * d))); });  // no leg longer than it is
    const pelvis = [low.x, y, 0], chestTurn = v => rotY(rotZ(rotX(v, up.bow), up.roll), low.yaw + up.twist + low.turn * .15);
    const chest = add(pelvis, chestTurn([0, SPINE, 0])), arm = ([upper, fore], i) => {
      const side = i ? 1 : -1, from = add(chest, chestTurn([side * SHOULDER, -.035 + .05 * Math.max(0, upper[1]), 0])), flip = ([a, b, c]) => [side * a, b, c];
      const elbow = add(from, chestTurn(times3(flip(upper), UPPER)));
      return { from, elbow, hand: add(elbow, chestTurn(times3(flip(fore), FORE))) };
    };
    const legs = feet.map((f, i) => {
      const from = hipAt(y, i), [knee, ankle] = joint(from, f.ankle, THIGH, SHIN, rotY([(i ? 1 : -1) * low.knees, 0, 1], low.yaw + low.turn * .6));
      return { from, knee, ankle, toe: add(f.toe, sub(ankle, f.ankle)), heel: add(f.heel, sub(ankle, f.ankle)) };
    });
    return { pelvis, chest, legs, arms: [arm(up.L, 0), arm(up.R, 1)], neck: add(chest, chestTurn([0, .06, 0])), yaw: low.yaw + up.twist * .4 + head.turn, chestYaw: low.yaw + up.twist };
  }

  // ---------------------------------------------------------------- the dancers

  const INK = "#20140a", LOOK_DOWN = .2;
  const stroke = (g, w, colour) => { g.lineWidth = w; g.strokeStyle = colour; g.stroke(); };
  const fill = (g, colour) => { g.fillStyle = colour; g.fill(); };
  const oval = (g, x, y, rx, ry = rx, turn = 0) => { g.beginPath(); g.ellipse(x, y, rx, ry, turn, 0, 7); };
  const across = (g, x, ...stops) => { const c = g.createLinearGradient(-x, 0, x, 0); stops.forEach((s, i) => c.addColorStop(i / (stops.length - 1), s)); return c; };
  // What a camera a little above sees: [x, y, how near], near things a little larger
  const see = ([x, y, z]) => { const near = 1 + z * .16; return [x * near, (y * Math.cos(LOOK_DOWN) - z * Math.sin(LOOK_DOWN)) * near, z, near]; };
  // A limb's piece, thicker at one end
  function piece(g, a, b, wa, wb, colour) {
    const dx = b[0] - a[0], dy = b[1] - a[1], l = Math.hypot(dx, dy) || .001, nx = -dy / l, ny = dx / l, ra = wa * a[3] / 2, rb = wb * b[3] / 2;
    g.beginPath(); g.moveTo(a[0] - nx * ra, a[1] - ny * ra); g.lineTo(b[0] - nx * rb, b[1] - ny * rb); g.lineTo(b[0] + nx * rb, b[1] + ny * rb); g.lineTo(a[0] + nx * ra, a[1] + ny * ra); g.closePath();  // round the same way as the arcs, or they cut holes
    g.moveTo(a[0] + ra, a[1]); g.arc(a[0], a[1], ra, 0, 7); g.moveTo(b[0] + rb, b[1]); g.arc(b[0], b[1], rb, 0, 7); fill(g, colour);
  }

  // Eyes, brows, cheeks and mouth, the eyes at height y. m: { shut, frozen, look, joy }.
  function face(g, y, m) {
    g.save(); g.translate(m.side * .16, 0); g.scale(m.front, 1);  // the head turned: the face goes round with it
    [-1, 1].forEach(side => {
      oval(g, side * .1, y, .068, m.shut ? .012 : m.frozen ? .105 : .09); fill(g, "#fff"); stroke(g, .024, INK);
      const x = side * .1 + (m.frozen ? -side * .025 : m.look);
      if (!m.shut) { oval(g, x, y - .01, .032, .046); fill(g, INK); oval(g, x + .012, y + .01, .012); fill(g, "#fff"); }
      g.beginPath(); g.moveTo(side * .05, y + .125 + .02 * m.joy); g.quadraticCurveTo(side * .11, y + .16 + .03 * m.joy, side * .165, y + .12); stroke(g, .026, INK);
      oval(g, side * .185, y - .13, .04, .026); fill(g, "rgba(214,72,40,.5)");
    });
    mouth(g, y - .16, m);
    g.restore();
  }
  function mouth(g, y, m) {
    if (m.frozen) {
      g.beginPath(); g.moveTo(-.12, y); g.quadraticCurveTo(0, y - .04, .12, y); stroke(g, .028, INK);
      g.beginPath(); g.moveTo(0, y - .02); g.lineTo(.09, y - .02); g.lineTo(.085, y - .1); g.quadraticCurveTo(.045, y - .14, .01, y - .1); g.closePath(); fill(g, "#f0705a"); stroke(g, .02, INK);
      return;
    }
    const open = .2 * m.joy, lips = () => { g.beginPath(); g.moveTo(-.12, y); g.quadraticCurveTo(0, y - .03, .12, y); g.quadraticCurveTo(.1, y - open, 0, y - open); g.quadraticCurveTo(-.1, y - open, -.12, y); g.closePath(); };
    lips(); fill(g, "#6d1a12"); g.save(); g.clip(); oval(g, .01, y - open - .01, .07, .06); fill(g, "#f0705a"); g.restore(); lips(); stroke(g, .024, INK);
  }

  // Each look's dancer: a person's body in a costume, and a head of its own. sides: the colours of the left and the right
  // hand and foot, so the room sees which one to move. top(g, m) draws the costume on the chest: x -.5 to .5 from
  // shoulder to shoulder, y 0 to 1 from the hips to the shoulders. head(g, m) is drawn from the neck up; m has t (beats),
  // slosh (how far loose things lag behind), side and front (which way it looks) and back (seen from behind).
  const DANCERS = {
    pub: { sides: ["#ffffff", "#ff8a2b"], legs: "#4a3a2c", sleeve: "#fff6e2", shirt: "#fff6e2", size: .44, top(g, m) {  // a waistcoat, and a pint for a head
      [-1, 1].forEach(s => { g.beginPath(); g.moveTo(s * .62, -.1); g.lineTo(s * .62, .96); g.lineTo(s * .24, 1.1); g.lineTo(s * .03, .5); g.lineTo(s * .03, -.1); g.closePath(); fill(g, "#1f7a4d"); });
      if (!m.back) [.12, .28, .44].forEach(y => { oval(g, .1, y, .035, .025); fill(g, "#ffd36b"); });
    }, head(g, m) {  // a pint
      const H = 1.02, half = y => .25 + .09 * y / H, s = m.slosh;
      const glass = () => { g.beginPath(); g.moveTo(-half(H), H); g.lineTo(-half(0) - .005, .06); g.quadraticCurveTo(-half(0), 0, -.19, 0); g.lineTo(.19, 0); g.quadraticCurveTo(half(0), 0, half(0) + .005, .06); g.lineTo(half(H), H); g.closePath(); };
      glass(); g.save(); g.clip();
      g.fillStyle = "#e9dcc0"; g.fillRect(-.5, 0, 1, .07); g.fillStyle = "rgba(255,250,235,.25)"; g.fillRect(-.5, .07, 1, 1);
      g.beginPath(); g.moveTo(-.5, .06); g.lineTo(.5, .06); g.lineTo(.5, .84 + s); g.lineTo(-.5, .84 - s); fill(g, across(g, .3, "#d97f0e", "#ffb52e", "#f6a51f", "#e8930f"));
      for (let i = 0; i < 11; i++) {  // bubbles, each on its own way up
        const u = (m.t * (.05 + .013 * (i % 4)) + i * .37) % 1;
        oval(g, -.21 + .042 * i + .015 * Math.sin(u * 20 + i), .1 + u * .68, .008 + .004 * (i % 3)); fill(g, "rgba(255,244,200,.75)");
      }
      g.beginPath(); g.moveTo(-.255, .9); g.lineTo(-.2, .12); g.lineTo(-.15, .12); g.lineTo(-.195, .9); fill(g, "rgba(255,255,255,.34)");
      g.restore(); glass(); stroke(g, .045, INK);
      const foam = [[-.3, .93, .1], [-.19, 1.02, .12], [-.04, 1.07, .135], [.12, 1.04, .125], [.26, .98, .11], [.32, .9, .075], [-.35, .87, .065]];
      const cloud = grow => { g.beginPath(); foam.forEach(([x, y, r], i) => { const px = x - s * (y - .8) * 2.4, py = y + s * x * .8 + .01 * Math.sin(m.t * 3 + i); g.moveTo(px + r + grow, py); g.arc(px, py, r + grow, 0, 7); }); g.rect(-.32 - grow, .86 - grow, .64 + 2 * grow, .12 + 2 * grow); };
      cloud(.024); fill(g, INK); cloud(0); fill(g, "#fff6de"); oval(g, .02, .885, .27, .022); fill(g, "rgba(214,170,96,.35)");
      if (!m.back) face(g, .63, m);
    } },
    stage: { sides: ["#ffffff", "#ffb13b"], legs: "#3b2a63", sleeve: "#c5283d", shirt: "#c5283d", size: .6, rest: .43, top(g, m) {  // a red jacket and a bow tie, and a microphone
      if (m.back) return;
      g.beginPath(); g.moveTo(-.2, 1.1); g.lineTo(.2, 1.1); g.lineTo(0, .42); g.closePath(); fill(g, "#fffdf6");
      [-1, 1].forEach(s => { g.beginPath(); g.moveTo(s * .2, 1.1); g.lineTo(s * .34, .84); g.lineTo(0, .36); g.closePath(); fill(g, "#8d1a2c"); });
      [-1, 1].forEach(s => { g.beginPath(); g.moveTo(0, .92); g.lineTo(s * .2, 1.0); g.lineTo(s * .2, .84); g.closePath(); fill(g, "#ffb13b"); });
    }, head(g, m) {
      const ball = () => oval(g, 0, .8, .37, .36), light = g.createRadialGradient(-.12, .95, .04, 0, .8, .42);
      light.addColorStop(0, "#ffffff"); light.addColorStop(.5, "#cfd3dd"); light.addColorStop(1, "#8b8fa3");
      ball(); fill(g, light); g.save(); g.clip();  // the wire basket, turning a little with the dance
      for (let i = -4; i <= 4; i++) { const a = i * .36 + m.slosh * 2; g.beginPath(); g.ellipse(0, .8, Math.abs(Math.sin(a)) * .37, .36, 0, Math.sin(a) < 0 ? Math.PI / 2 : -Math.PI / 2, Math.sin(a) < 0 ? Math.PI * 1.5 : Math.PI / 2); stroke(g, .011, "rgba(60,56,82,.45)");
        g.beginPath(); g.ellipse(0, .8 + .36 * Math.sin(i * .36), .37 * Math.cos(i * .36), .05, 0, Math.PI, 2 * Math.PI); stroke(g, .011, "rgba(60,56,82,.45)"); }
      g.restore(); ball(); stroke(g, .045, INK);
      g.beginPath(); g.roundRect(-.27, .43, .54, .09, .04); fill(g, across(g, .27, "#b86a12", "#ffe2a0", "#b86a12")); stroke(g, .035, INK);
      if (!m.back) face(g, .87, m);
    } },
    neon: { sides: ["#57e6ff", "#ffe14d"], legs: "#f6f2ff", sleeve: "#f6f2ff", shirt: "#f6f2ff", flare: .19, size: .47, rest: .12, top(g, m) {  // a white seventies suit, and a disco ball
      if (m.back) return;
      g.beginPath(); g.moveTo(-.26, 1.1); g.lineTo(.26, 1.1); g.lineTo(0, .3); g.closePath(); fill(g, "#ff4fb8");
      [-1, 1].forEach(s => { g.beginPath(); g.moveTo(s * .16, 1.1); g.lineTo(s * .5, .92); g.lineTo(s * .24, .74); g.closePath(); fill(g, "#ff8fd2"); });
      g.beginPath(); g.moveTo(0, .3); g.lineTo(0, -.1); stroke(g, .03, "#b9aee6");
    }, head(g, m) {  // a disco ball
      const R = .47, C = .58, ball = () => oval(g, 0, C, R), rows = 9, turn = (m.t * .045 + m.slosh * .6) % 1;
      ball(); fill(g, "#2b1d5c"); g.save(); g.clip();
      const tints = ["#ff7fce", "#8f7bff", "#57d9ff", "#f4f0ff", "#c48bff", "#ff9fdc"];
      for (let i = 0; i < rows; i++) {  // mirror tiles on a turning ball
        const a = -Math.PI / 2 + Math.PI * (i + .5) / rows, y = C + R * Math.sin(a), h = R * Math.PI / rows * Math.cos(a) * .82 + .012, wide = Math.max(4, Math.round(18 * Math.cos(a)));
        for (let j = 0; j < wide; j++) {
          const b = 2 * Math.PI * ((j + .5) / wide + turn), front = Math.cos(b);
          if (front < .08) continue;
          const w = R * Math.cos(a) * 2 * Math.PI / wide * front * .86, x = R * Math.cos(a) * Math.sin(b), shine = .5 + .5 * Math.sin(j * 2.4 + i * 1.7 + m.t * .8);
          g.globalAlpha = .5 + .5 * shine * (.55 + .45 * front); g.fillStyle = tints[(i * 5 + j * 3) % tints.length]; g.fillRect(x - w / 2, y - h / 2, w, h);
        }
      }
      g.globalAlpha = 1; oval(g, -.17, C + .24, .12, .06, .6); fill(g, "rgba(255,255,255,.45)");
      g.restore(); ball(); stroke(g, .045, INK);
      g.beginPath(); g.roundRect(-.09, 1.02, .18, .08, .03); fill(g, "#cfc6ff"); stroke(g, .035, INK);
      if (m.back) return;
      g.save(); g.translate(m.side * .16, 0); g.scale(m.front, 1);
      oval(g, 0, C - .16, .2, .15); fill(g, "rgba(43,29,92,.55)"); mouth(g, C - .1, { ...m, joy: Math.max(.6, m.joy) });
      [-1, 1].forEach(s => {  // sunglasses
        g.beginPath(); g.moveTo(s * .03, C + .17); g.lineTo(s * .33, C + .19); g.quadraticCurveTo(s * .34, C - .02, s * .19, C - .03); g.quadraticCurveTo(s * .05, C - .02, s * .03, C + .17); g.closePath();
        fill(g, m.frozen ? "#57d9ff" : "#ff4fb8"); stroke(g, .038, INK);
        g.beginPath(); g.moveTo(s * .19 - .06, C + .13); g.lineTo(s * .19 - .1, C + .04); stroke(g, .026, "rgba(255,255,255,.8)");
      });
      g.beginPath(); g.moveTo(-.05, C + .15); g.lineTo(.05, C + .15); stroke(g, .045, INK);
      g.restore();
    } },
    daylight: { sides: ["#ff5a4a", "#2347d6"], legs: "#2f5fae", sleeve: "#ffffff", shirt: "#ffffff", size: .4, top(g) {  // a striped shirt, and an ice cream
      [.08, .32, .56, .8].forEach(y => { g.fillStyle = "#35b6a6"; g.fillRect(-.7, y, 1.4, .11); });
    }, head(g, m) {  // an ice cream
      const cup = () => { g.beginPath(); g.moveTo(-.3, .5); g.lineTo(-.19, .03); g.quadraticCurveTo(-.18, 0, -.14, 0); g.lineTo(.14, 0); g.quadraticCurveTo(.18, 0, .19, .03); g.lineTo(.3, .5); g.closePath(); };
      cup(); fill(g, across(g, .3, "#d98f3c", "#f3bd6a", "#d98f3c")); g.save(); g.clip();
      for (let i = -6; i < 7; i++) { g.beginPath(); g.moveTo(i * .1 - .3, 0); g.lineTo(i * .1 + .1, .5); g.moveTo(i * .1 + .3, 0); g.lineTo(i * .1 - .1, .5); stroke(g, .014, "rgba(140,78,20,.55)"); }
      g.restore(); cup(); stroke(g, .045, INK);
      const top = [-m.slosh * .5, 1.06], cream = grow => { oval(g, top[0], top[1], .21 + grow, .2 + grow); g.moveTo(.36 + grow, .74); g.ellipse(0, .74, .36 + grow, .32 + grow, 0, 0, 7); };
      cream(.024); fill(g, INK); oval(g, top[0], top[1], .21, .2); fill(g, "#fff3cf"); oval(g, 0, .74, .36, .32); fill(g, "#ff9fb8");
      g.beginPath(); g.moveTo(-.35, .62);  // it melts over the rim
      [[-.27, .43], [-.18, .52], [-.08, .4], [.03, .53], [.13, .45], [.22, .53], [.3, .44]].forEach(([x, y], i) => { g.quadraticCurveTo(x - .045, y - (i % 2 ? 0 : .03), x, y); g.quadraticCurveTo(x + .03, y + .02, x + .05, .54); });
      g.lineTo(.35, .62); fill(g, "#ff9fb8"); stroke(g, .001, INK);
      oval(g, -.18, .93, .09, .035, .7); fill(g, "rgba(255,255,255,.55)");
      [["#2347d6", -.12, 1.12, .5], ["#ff6b4a", .1, 1.1, -.4], ["#1e9e5a", .0, 1.18, 1.2], ["#ffb52e", -.04, 1.05, .1], ["#7b4be0", .13, 1.0, .9]].forEach(([c, x, y, a]) => { g.beginPath(); g.moveTo(x + top[0], y); g.lineTo(x + top[0] + .045 * Math.cos(a), y + .045 * Math.sin(a)); stroke(g, .024, c); });
      oval(g, top[0] * 1.6 + .02, 1.29, .065); fill(g, "#e0263e"); stroke(g, .028, INK); g.beginPath(); g.moveTo(top[0] * 1.6 + .02, 1.34); g.quadraticCurveTo(top[0] * 2 + .04, 1.42, top[0] * 2.4 + .11, 1.42); stroke(g, .024, INK);
      if (!m.back) face(g, .79, m);
    } },
    halloween: { sides: ["#a6f25d", "#ff7a1a"], legs: "#f4ebdd", sleeve: "#f4ebdd", bones: true, size: .74, head(g, m) {  // a skeleton in a top hat
      const BONE = "#f4ebdd";
      const skull = () => { g.beginPath(); g.moveTo(-.15, .06); g.quadraticCurveTo(-.17, .13, -.24, .17); g.bezierCurveTo(-.36, .5, -.16, .56, 0, .56); g.bezierCurveTo(.16, .56, .36, .5, .24, .17); g.quadraticCurveTo(.17, .13, .15, .06); g.quadraticCurveTo(0, -.03, -.15, .06); g.closePath(); };
      skull(); fill(g, BONE); stroke(g, .045, INK);
      if (!m.back) {
        g.save(); g.translate(m.side * .1, 0); g.scale(m.front, 1);
        [-1, 1].forEach(s => { oval(g, s * .115, .3, .078, m.shut ? .02 : .09, s * .15); fill(g, INK);
          if (!m.shut) { oval(g, s * .115 + (m.frozen ? -s * .02 : m.look), .295, .026 + (m.frozen ? .012 : 0)); fill(g, "#ff7a1a"); } });
        g.beginPath(); g.moveTo(0, .22); g.lineTo(-.028, .165); g.lineTo(.028, .165); g.closePath(); fill(g, INK);
        const drop = m.frozen ? .02 : .05 * m.joy; g.beginPath(); g.moveTo(-.13, .11); g.quadraticCurveTo(0, .08 - drop, .13, .11); stroke(g, .024, INK);
        [-.08, -.04, 0, .04, .08].forEach(x => { g.beginPath(); g.moveTo(x, .125); g.lineTo(x, .07 - drop * .5); stroke(g, .016, INK); });
        g.restore();
      }
      g.translate(.05, .5); g.rotate(-.16 - m.slosh * .7);  // the hat
      g.beginPath(); g.roundRect(-.16, .02, .32, .27, .03); fill(g, "#4a2b63"); stroke(g, .04, INK); g.beginPath(); g.rect(-.16, .06, .32, .06); fill(g, "#ff7a1a");
      g.beginPath(); g.roundRect(-.26, -.02, .52, .06, .03); fill(g, "#4a2b63"); stroke(g, .036, INK);
    } },
  };

  const HANDS = { open: [[-.5, .15], [-.05, .17], [.38, .15]], flat: [[-.12, .17], [.05, .18], [.2, .16]], droop: [[-.22, .15], [.04, .17], [.3, .15]], claw: [[-.55, .14], [-.05, .16], [.45, .14]],
                  point: [[-.02, .23, .045]], one: [[-.04, .23, .05]], phone: [[-1.25, .15]], fist: [], thumb: [], palm: [[-.45, .15], [-.05, .17], [.35, .15]], blade: [[-.12, .17], [.05, .18], [.2, .16]], bend: [[-.12, .17], [.05, .18], [.2, .16]] };
  function glove(g, [x, y, , near], angle, side, does, colour, lag) {
    const up = { flat: Math.PI / 2, claw: Math.PI / 2, droop: -Math.PI / 2, phone: Math.PI / 2, one: Math.PI / 2, palm: Math.PI / 2, thumb: Math.PI / 2, bend: side > 0 ? 0 : Math.PI }[does], thumb = { fist: [.06, .08], one: [-.02, .15], point: [-.02, .15], phone: [.09, .15], thumb: [.0, .19] }[does] || [.05, .13];
    g.save(); g.translate(x, y); g.scale(.82 * near, .82 * near); g.rotate((up ?? angle) + lag); g.scale(1, up ? (does === "droop" ? side : -side) * (does === "phone" ? -1 : 1) : side * (Math.sin(angle) > -.2 ? 1 : -1));
    const shape = (grow, c) => {
      const w = .07 + 2 * grow;
      oval(g, .05, 0, .09 + grow); fill(g, c);
      HANDS[does].forEach(([a, l, edge = 0]) => {  // edge: a first finger grows beside the thumb, never from the middle
        const fx = .05 + Math.cos(a) * l, fy = edge + Math.sin(a) * l;
        g.beginPath(); g.moveTo(.07, edge); if (does === "claw") g.quadraticCurveTo(fx + .03, fy * 1.5, fx + .005, fy * .75); else g.lineTo(fx, fy); stroke(g, w, c);
      });
      g.beginPath(); g.moveTo(.03, .03); g.lineTo(thumb[0] + .02, thumb[1]); stroke(g, w, c);
      g.beginPath(); g.moveTo(-.045, -.055); g.lineTo(-.045, .055); stroke(g, w, c);  // the cuff
    };
    shape(.024, INK); shape(0, colour);
    if (does === "palm") { oval(g, .06, 0, .05, .058); fill(g, "rgba(0,0,0,.2)"); }  // the inside of the hand
    if (does === "fist" || does === "one" || does === "thumb") [-.035, .01, .055].forEach(k => { g.beginPath(); g.moveTo(.09, k); g.lineTo(.125, k); stroke(g, .014, INK); });
    g.restore();
  }

  // g is scaled to the figure's units, y up, the floor at 0.
  function dancer(g, look, pose, t, lag, still) {
    const kit = DANCERS[own(DANCERS, look) ? look : "stage"], b = body(pose, t, still), { low, up } = pose, LINE = .042;
    g.lineCap = g.lineJoin = "round";
    oval(g, low.x, -.03, .42, .07); fill(g, "rgba(0,0,0,.34)");  // the shadow on the floor
    const limb = (points, widths, colours, sewn = 0) => {  // ink round the whole limb first, then its colours; sewn: how far down the ink starts
      points.slice(1).forEach((to, i) => piece(g, i ? points[i] : points[0].map((v, k) => mix(v, to[k], sewn)), to, widths[i] + LINE * 1.7, widths[i + 1] + LINE * 1.7, INK));
      for (let i = 0; i + 1 < points.length; i++) piece(g, points[i], points[i + 1], widths[i], widths[i + 1], colours[i]);
    };
    const knobs = (points, r) => points.forEach(p => { oval(g, p[0], p[1], (r + LINE / 2) * p[3]); fill(g, INK); oval(g, p[0], p[1], r * p[3]); fill(g, kit.legs); });

    const leg = i => () => {
      const l = b.legs[i], [from, knee, ankle, toe, heel] = [l.from, l.knee, l.ankle, l.toe, l.heel].map(see), shoe = kit.sides[i];
      if (kit.bones) { limb([from, knee, ankle], [.065, .06, .055], [kit.legs, kit.legs]); knobs([knee], .048); }
      else limb([from, knee, ankle], [.165, .135, kit.flare || .115], [kit.legs, kit.legs]);
      limb([heel, toe], [.12, .15], [shoe]);
      oval(g, toe[0], toe[1] + .025, .035, .018); fill(g, "rgba(255,255,255,.55)");
    };
    const arm = i => () => {
      const a = b.arms[i], [from, elbow, hand] = [a.from, a.elbow, a.hand].map(see), side = i ? 1 : -1;
      if (kit.bones) { limb([from, elbow, hand], [.055, .052, .05], [kit.sleeve, kit.sleeve]); knobs([from, elbow], .042); }
      else limb([from, elbow, hand], [.12, .1, .085], [kit.sleeve, kit.sleeve], .35);
      glove(g, hand, Math.atan2(hand[1] - elbow[1], hand[0] - elbow[0]), side, i ? up.r : up.l, kit.sides[i], i ? up.rLag : up.lLag);
    };
    const back = Math.cos(b.chestYaw) < 0, trunk = () => {
      const [sl, sr] = b.arms.map(a => see(a.from)), [hl, hr] = b.legs.map(l => see(l.from)), top = see(b.chest), low2 = see(b.pelvis);
      const ax = (sr[0] - sl[0]), ay = (sr[1] - sl[1]), ux = top[0] - low2[0], uy = top[1] - low2[1];
      if (!kit.bones) piece(g, top, see(b.neck), .13, .12, INK);  // the neck
      const wide = Math.max(.26, Math.hypot(ax, ay)) / (Math.hypot(ax, ay) || .001);  // seen from the side a chest is still a chest
      g.save();
      if (kit.bones) {
        g.transform(ax * wide, ay * wide, ux, uy, low2[0], low2[1]);
        const bar = (w, path) => { for (const [grow, c] of [[LINE * 1.7, INK], [0, kit.legs]]) { g.beginPath(); path(); g.save(); g.setTransform(g.base); stroke(g, w + grow, c); g.restore(); } };
        bar(.06, () => { g.moveTo(0, 0); g.lineTo(0, 1.05); });
        bar(.075, () => { g.moveTo(-.3, .06); g.quadraticCurveTo(0, -.16, .3, .06); });
        [[.34, .3], [.54, .4], [.74, .46]].forEach(([y, w]) => bar(.042, () => { g.moveTo(-w, y - .08); g.quadraticCurveTo(-w * .7, y + .1, 0, y + .07); g.quadraticCurveTo(w * .7, y + .1, w, y - .08); }));
        bar(.05, () => { g.moveTo(-.5, .94); g.lineTo(.5, .94); });
        g.restore(); return;
      }
      const shape = () => {
        const out = (p, q, k) => [p[0] + (p[0] - q[0]) * k, p[1] + (p[1] - q[1]) * k], a = out(sl, sr, .02), c = out(sr, sl, .02), d = out(hr, hl, .3), e = out(hl, hr, .3);
        g.beginPath(); g.moveTo(...a); g.quadraticCurveTo(top[0], top[1] + .07, ...c); g.quadraticCurveTo((c[0] + d[0]) / 2 - (c[0] - a[0]) * .06, (c[1] + d[1]) / 2, ...d);
        g.quadraticCurveTo(low2[0], low2[1] - .07, ...e); g.quadraticCurveTo((a[0] + e[0]) / 2 + (c[0] - a[0]) * .06, (a[1] + e[1]) / 2, ...a); g.closePath();
      };
      shape(); stroke(g, .11 + LINE * 1.7, INK); shape(); stroke(g, .11, kit.shirt); fill(g, kit.shirt);
      shape(); g.lineWidth = .1; g.clip();
      g.transform(ax * wide * 1.12, ay * wide * 1.12, ux, uy, low2[0], low2[1]); kit.top(g, { back });
      g.restore();
    };
    const head = () => {
      const n = see(b.neck), yaw = b.yaw;
      g.save(); g.translate(n[0], n[1] - .02 - up.nod * .1); g.rotate(-low.hip * .2 + up.tilt - up.roll * .4); g.scale(kit.size, kit.size); g.translate(0, -(kit.rest || 0));
      kit.head(g, { t, frozen: still, back: Math.cos(yaw) < 0, side: Math.sin(yaw), front: Math.max(.35, Math.abs(Math.cos(yaw))), slosh: clamp(lag * .7, -.09, .09), shut: !still && (t + 3) % 9 < .22,
                    look: 0, joy: clamp(.55 + (up.L[0][1] + up.L[1][1] + up.R[0][1] + up.R[1][1]) * .13, .4, 1) });
      g.restore();
    };
    const order = [[b.pelvis[2], trunk], [b.neck[2] + .07, head]];
    b.legs.forEach((l, i) => order.push([Math.min(l.from[2], l.knee[2]) - .1, leg(i)]));  // the coat hangs over the legs
    b.arms.forEach((a, i) => order.push([(a.elbow[2] + 2 * a.hand[2]) / 3 + (Math.cos(low.yaw) < -.2 ? 0 : .1), arm(i)]));
    order.sort((p, q) => p[0] - q[0]).forEach(([, paint]) => paint());
    if (up.love > .3) {  // a heart between the hands
      const [l, r] = b.arms.map(a => see(a.hand)), k = .13 * up.love;
      g.save(); g.translate((l[0] + r[0]) / 2, (l[1] + r[1]) / 2 + .2); g.scale(k, k);
      g.beginPath(); g.moveTo(0, -1); g.bezierCurveTo(-1.7, .2, -.9, 1.3, 0, .5); g.bezierCurveTo(.9, 1.3, 1.7, .2, 0, -1); g.closePath(); stroke(g, .36, INK); fill(g, "#ff3b5c");
      g.restore();
    }
  }

  function draw(canvas, parts, b, look) {
    const w = canvas.width, h = canvas.height, g = canvas.getContext("2d"), unit = Math.min(h / 2.5, w / 2.2);
    const part = partAt(parts, b), still = part.move === "freeze", at = still ? part.from : b, before = still ? at : Math.max(0, b - .25);
    const pose = poseAt(parts, at, still), was = still ? pose : poseAt(parts, before);
    g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, w, h);
    g.setTransform(unit, 0, 0, -unit, w / 2, h - unit * .14); g.base = g.getTransform();
    dancer(g, look, pose, b, (was.low.x - pose.low.x) + (pose.up.roll - was.up.roll), still);
  }
  // One move by itself, for the card that shows the next one.
  const only = name => [{ from: 0, to: 1e9, move: name, base: 0 }];
  // What the room is told on beat b: the move, and the next one in the last beats before it. A freeze is a surprise, and
  // going on after a sung word is no news. lead: how many beats ahead it is told.
  function now(parts, b) {
    const i = parts.indexOf(partAt(parts, b)), part = parts[i], next = parts.slice(i + 1).find(p => !p.back), lead = next?.cue ? 4 : 8;
    const news = next && next.move !== "freeze" && (next.cue || next.move !== part.move) && next.from - b <= lead;
    return { part, next: news ? next : null, left: news ? next.from - b : 0, lead };
  }
  return { beats, beatAt, plan, draw, now, only, MOVES, DANCERS };
})();
