// The dance-along between singers: listens to a song (beats, bars, drums, voice) and plans the moves. The dancers
// themselves are in dancers.js. No state of its own: everything is a function of the song's time.
// One global name: DANCE.
window.DANCE = (() => {
  // ---------------------------------------------------------------- what the song does

  const breathe = () => new Promise(r => setTimeout(r));
  const rank = (list, share) => [...list].sort((p, q) => p - q)[Math.min(list.length - 1, Math.floor(share * list.length))] || 0;  // 0.5: the middle one
  // The beats of a decoded song: { times (seconds), steady (0..1, how many gaps are like their neighbours), bpm }, and what
  // the dancers move to: `kick` and `snap`, the low and the high drums on every quarter of a beat (0..1), `loud`, how full
  // each beat sounds (0..1), and `change`, how much the harmony changes on it: most on the "one" of a bar.
  // Loudness rises in three bands, the tempo by self-similarity, then the best chain of beats about that far apart (Ellis 2007).
  async function beats(buffer) {
    const HOP = 256, step = Math.max(1, Math.round(buffer.sampleRate / 22050)), rate = buffer.sampleRate / step, fps = rate / HOP;
    const x = buffer.getChannelData(0), n = Math.floor(buffer.length / step / HOP), rise = new Float32Array(n), kick = new Float32Array(n), snap = new Float32Array(n);
    const full = new Float32Array(n), tone = new Float32Array(n * HOP / 2);  // tone: the song at half the rate, for its harmony
    const pole = hz => 1 - Math.exp(-2 * Math.PI * hz / rate), a = pole(150), b = pole(2000);
    let low = 0, mid = 0, before = [0, 0, 0], sum = 0, square = 0;
    for (let i = 0; i < n; i++) {
      if (i % 1500 === 1499) await breathe();  // in slices: the backdrop goes on moving
      const e = [0, 0, 0];
      for (let j = i * HOP; j < (i + 1) * HOP; j++) {
        let v = 0;
        for (let k = 0; k < step; k++) v += x[j * step + k];
        v /= step; low += a * (v - low); mid += b * (v - mid); tone[j >> 1] += v / 2;
        e[0] += low * low; e[1] += (mid - low) ** 2; e[2] += (v - mid) ** 2;
      }
      const now = e.map(v => Math.log(1 + 1000 * v / HOP)), up = now.map((v, k) => Math.max(0, v - before[k]));
      rise[i] = up[0] + up[1] + up[2]; kick[i] = up[0]; snap[i] = up[1] + up[2]; full[i] = now[0] + now[1] + now[2]; before = now;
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
    const none = { kick: [], snap: [], loud: [], change: [] };
    if (!lag) return { times: [], steady: 0, bpm: 0, ...none };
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
      const times = frames.map(f => f / fps), gaps = times.slice(1).map((t, k) => t - times[k]), middle = list => rank(list, .5);
      const alike = gaps.filter((g, k) => { const usual = middle(gaps.slice(Math.max(0, k - 16), k + 17)); return Math.abs(g - usual) < 0.06 * usual; });  // the neighbours: a song may speed up
      return { times, bpm: 60 / middle(gaps), steady: alike.length / Math.max(1, gaps.length) };
    };
    let found = chain(lag);
    if (found.steady < .9) for (const by of [2 / 3, 3 / 2]) {  // unsure: some songs pass for two thirds, or one and a half, of their tempo
      await breathe();
      const other = chain(Math.round(lag * by));
      if (other.steady > found.steady + .05) found = other;  // clearly better, or it stays
    }
    if (found.times.length < 16) return { ...found, ...none };
    if (found.bpm > 165) {  // nobody steps that fast: a step on every other beat, the ones with the bigger drum
      const weight = [0, 0];
      found.times.forEach((t, k) => { weight[k % 2] += kick[Math.round(t * fps)] || 0; });
      found = { ...found, times: found.times.filter((_, k) => k % 2 === +(weight[1] > weight[0])), bpm: found.bpm / 2 };
    }
    await breathe();
    const { times } = found, gap = k => k + 1 < times.length ? times[k + 1] - times[k] : times[k] - times[k - 1];
    const near = (list, t) => { const f = Math.round(t * fps); let top = 0; for (let i = Math.max(0, f - 2); i <= f + 2 && i < n; i++) top = Math.max(top, list[i]); return top; };
    const drums = list => { const hits = times.flatMap((t, k) => [0, 1, 2, 3].map(q => near(list, t + q / 4 * gap(k)))), top = rank(hits, .92) || 1; return hits.map(v => Math.min(1.2, v / top)); };
    const each = times.map((t, k) => { let s = 0, m = 0; for (let i = Math.round(t * fps); i < (t + gap(k)) * fps && i < n; i++) { s += full[i]; m++; } return m ? s / m : 0; });
    const calm = rank(each, .1), wild = rank(each, .9) || 1, loud = each.map((_, k) => { const by = each.slice(Math.max(0, k - 2), k + 3); return Math.max(0, Math.min(1, (by.reduce((p, q) => p + q, 0) / by.length - calm) / (wild - calm || 1))); });
    return { ...found, kick: drums(kick), snap: drums(snap), loud, change: await harmony(tone, rate / 2, times, gap) };
  }
  // How much the notes change from one beat to the next: the twelve notes in the bass and above it, beat by beat.
  async function harmony(x, rate, times, gap) {
    const N = 4096, half = N / 2, cos = new Float32Array(half), sin = new Float32Array(half), notes = [];
    for (let i = 0; i < half; i++) { cos[i] = Math.cos(2 * Math.PI * i / N); sin[i] = -Math.sin(2 * Math.PI * i / N); }
    for (let k = 0; k < times.length; k++) {
      if (k % 40 === 39) await breathe();
      const re = new Float32Array(N), im = new Float32Array(N), from = Math.round(times[k] * rate), long = Math.min(N, Math.round(gap(k) * rate));
      for (let i = 0, j = 0; i < N; i++) {  // the samples in the order the transform wants them
        if (i < long) re[j] = (x[from + i] || 0) * (.5 - .5 * Math.cos(2 * Math.PI * i / long));
        for (let bit = N >> 1; bit && !((j ^= bit) & bit); bit >>= 1);
      }
      for (let len = 2; len <= N; len <<= 1) for (let h = len / 2, s = N / len, i = 0; i < N; i += len) for (let m = 0; m < h; m++) {
        const p = i + m, q = p + h, r = re[q] * cos[m * s] - im[q] * sin[m * s], t = re[q] * sin[m * s] + im[q] * cos[m * s];
        re[q] = re[p] - r; im[q] = im[p] - t; re[p] += r; im[p] += t;
      }
      const low = new Float32Array(12), high = new Float32Array(12);
      for (let f = Math.ceil(55 * N / rate); f < 2000 * N / rate; f++) (f * rate / N < 220 ? low : high)[((Math.round(12 * Math.log2(f * rate / N / 440)) % 12) + 12) % 12] += Math.sqrt(Math.hypot(re[f], im[f]));
      notes.push([low, high].map(v => { const l = Math.hypot(...v) || 1; return v.map(z => z / l); }));
    }
    const fresh = which => {
      const d = notes.map((v, k) => k ? 1 - v[which].reduce((s, z, i) => s + z * notes[k - 1][which][i], 0) : 0), mean = d.reduce((p, q) => p + q, 0) / d.length;
      const sd = Math.sqrt(d.reduce((s, v) => s + (v - mean) ** 2, 0) / d.length) || 1;
      return d.map(v => Math.max(-1.5, Math.min(3, (v - mean) / sd)));
    }, bass = fresh(0), above = fresh(1);
    return bass.map((v, k) => (1.2 * v + above[k]) / 2.2);
  }
  // How loud the singing is, 50 times a second, 0..1: the dancers' mouths follow it.
  function voice(buffer) {
    const x = buffer.getChannelData(0), hop = Math.round(buffer.sampleRate / 50), out = new Float32Array(Math.floor(x.length / hop));
    for (let i = 0; i < out.length; i++) { let s = 0; for (let j = i * hop; j < (i + 1) * hop; j += 4) s += x[j] * x[j]; out[i] = Math.sqrt(4 * s / hop); }
    const top = rank(out, .95) || 1;
    return out.map(v => Math.min(1, v / top));
  }
  // The high moments of the singing, in beats: [{ from, to }], the highest notes that are held, a few in a song.
  // The pitch comes from how well the voice repeats itself after one swing (McLeod's normalised difference).
  async function highs(buffer, times) {
    const step = Math.max(1, Math.round(buffer.sampleRate / 11025)), rate = buffer.sampleRate / step, x = buffer.getChannelData(0), N = 512, FAR = Math.ceil(rate / 95), NEAR = Math.floor(rate / 900), hop = rate / 40, n = Math.max(0, Math.floor((x.length / step - N - FAR) / hop));
    const y = new Float32Array(Math.floor(x.length / step)), power = new Float32Array(n), note = new Float32Array(n);
    for (let i = 0; i < y.length; i++) { let v = 0; for (let k = 0; k < step; k++) v += x[i * step + k]; y[i] = v / step; if (i % 400000 === 399999) await breathe(); }
    for (let i = 0; i < n; i++) { const a = Math.floor(i * hop); let s = 0; for (let j = a; j < a + N; j += 2) s += y[j] * y[j]; power[i] = Math.sqrt(2 * s / N); }
    const loud = rank(power, .95) || 1, r = new Float32Array(FAR + 2);
    for (let i = 0; i < n; i++) {
      if (power[i] < .25 * loud) continue;
      if (i % 100 === 99) await breathe();
      const a = Math.floor(i * hop); let top = 0;
      for (let l = NEAR; l <= FAR; l++) { let s = 0, m = 0; for (let j = a; j < a + N; j += 2) { const p = y[j], q = y[j + l]; s += p * q; m += p * p + q * q; } r[l] = m ? 2 * s / m : 0; if (r[l] > top) top = r[l]; }
      if (top < .7) continue;
      for (let l = NEAR + 1; l < FAR; l++) if (r[l] > .92 * top && r[l] >= r[l - 1] && r[l] >= r[l + 1]) { note[i] = 69 + 12 * Math.log2(rate / l / 440); break; }
    }
    const sung = note.filter(v => v); if (sung.length < 200) return [];
    const usual = rank(sung, .5), high = Math.max(2, rank(sung, .93) - usual), held = [];
    for (let i = 0; i < n; i++) {
      if (!note[i]) continue;
      let sum = 0, m = 0, last = i, power1 = 0;
      for (let j = i; j < n && j - last < 4; j++) if (note[j] && (!m || Math.abs(note[j] - sum / m) < 1.4)) { sum += note[j]; power1 += power[j]; m++; last = j; }
      const height = (sum / m - usual) / high, long = (last - i) / 40;
      if (long > .35 && height > .6) held.push({ from: beatAt(times, i / 40), to: beatAt(times, last / 40), worth: height + .5 * Math.min(1.6, long) + .4 * Math.min(1, power1 / m / loud), note: sum / m });
      if (m > 3) i = last;
    }
    const out = [];
    for (const h of held.sort((a, b) => b.worth - a.worth)) if (out.length < times.length / 45 && out.every(o => Math.abs(o.from - h.from) >= 12)) out.push(h);
    return out.sort((a, b) => a.from - b.from);
  }
  // Where the song lifts off, in beats: much fuller in the eight beats after than in the eight before
  const HOOKS = new Set(["ride", "lasso", "disco", "claws"]);  // steps a song is famous for: where it lifts off they are danced, not a jump
  function lifts(loud, one) {
    const mean = (a, b) => { let s = 0; for (let k = a; k < b; k++) s += loud[k]; return s / (b - a); }, found = [], out = [];
    for (let k = 16; k < loud.length - 16; k++) if (one(k) === k) { const up = mean(k, k + 8) - mean(k - 8, k); if (up > .28) found.push({ k, up }); }
    for (const f of found.sort((a, b) => b.up - a.up)) if (out.length < 5 && out.every(k => Math.abs(k - f.k) >= 24)) out.push(f.k);
    return out;
  }
  // Where a time falls, counted in beats: 12.5 is halfway between beats 12 and 13.
  function beatAt(times, t) {
    const last = times.length - 1;
    let lo = 0, hi = last;
    while (lo < hi) { const m = (lo + hi + 1) >> 1; if (times[m] <= t) lo = m; else hi = m - 1; }
    lo = Math.min(lo, last - 1);
    return lo + (t - times[lo]) / (times[lo + 1] - times[lo]);
  }
  // Which count of four each beat is, 0 the "one": where the harmony changes most and lines begin, with as few breaks in
  // the counting as the song needs (a bar of two, an extra beat).
  function counts(times, lines, change = []) {
    const n = times.length, begins = new Float32Array(n), BREAK = 9;
    for (const b of lines) { const k = Math.round(b); if (k >= 0 && k < n && Math.abs(b - k) < .4) begins[k] = .7; }
    let score = [0, -.01, -.02, -.03], from = [];  // of being on count 0, 1, 2 or 3 now
    for (let k = 0; k < n; k++) {
      const top = score.indexOf(Math.max(...score)), was = [], now = [0, 1, 2, 3].map(c => { const on = (c + 3) % 4, jump = score[top] - BREAK; was.push(k && jump > score[on] ? top : on); return k ? Math.max(score[on], jump) : score[c]; });
      now[0] += (change[k] || 0) + begins[k]; from.push(was); score = now;
    }
    const out = new Array(n);
    for (let k = n - 1, c = score.indexOf(Math.max(...score)); k >= 0; k--) { out[k] = c; c = from[k][c]; }
    return out;
  }

  // ---------------------------------------------------------------- the moves

  // What the plan has to know of a move: how many beats of it act a sung word, whether it is a sign (acted for a word,
  // never danced for long) and whether it is a famous routine that stays whole. The movements are in dancers/moves.bin.
  const MOVES = {};
  const moves = (names, cue, more = {}) => { for (const n of names.split(" ")) MOVES[n] = { cue, ...more }; };
  moves("ready clap handsUp roll twist guitar march jump phone hips shimmy punch stack ride kick train bounce", 2);
  moves("step sway robot pump lasso heel claws monster swim cheers heart snap wag left right egypt sprinkler pot wings snake run cross wide cool feet skip whip hero hat dip surf disco hands swing sides drive low reach knees stomp turn glide circle highlow claphigh", 4);
  moves("wave point", 8); moves("ymca", 8); moves("macarena saturday", 8, { whole: true }); moves("ketchup", 12, { whole: true });
  moves("you me love look hear think crazy stop no up down strong sleep wake clock baby kiss bye gimme fire hot fly world hair face crown cry free rain shh jazz come first sing push shake stir ring chop", 2, { sign: true });

  // Words that have a sign in every song, in the languages of the pages and a little Italian. The second list is for words
  // that songs are full of: they only get their turn where a line has nothing better to act.
  const SAY = {
    love: "love loves lover loving liebe lieb verliebt amor amo amore amour aime", heart: "heart hearts herz corazón coeur cuore", look: "look looking see watch watching eyes eye read schau sehen augen mira ver ojos regarde yeux",
    hear: "hear hears listen hör hören escucha écoute", crazy: "crazy mad insane verrückt loco loca fou folle matto", stop: "stop halt basta arrête", up: "up high higher rise roof hoch oben arriba", down: "down fall falls falling low floor ground unten runter abajo",
    strong: "strong power survive muscle stark kraft fuerte forte", punch: "fight fighting hit kampf", sleep: "sleep dream dreams night tonight nacht träume traum schlafen noche sueño nuit rêve", clock: "midnight clock hour mitternacht minuit midi", wake: "wake morning sun shine sonne tag sol soleil",
    kiss: "kiss kisses kissy kuss beso baiser bacio", bye: "goodbye bye leave leaving gone tschüss adiós adieu", fire: "fire burn burns burning feuer fuego feu", hot: "hot heat heiß caliente chaud", fly: "fly flying wings bird wind sky fliegen flieg himmel vola volar voler ciel",
    world: "world everything everybody everyone welt mundo monde mondo", hair: "hair haare pelo cheveux", face: "face beautiful pretty smile schön gesicht cara beautiful belle bella", crown: "queen king crown princess königin könig reina rey reine roi", cry: "cry crying tears weinen tränen llorar pleure",
    free: "free freedom break frei freiheit libre libertad liberté", rain: "rain raining regen lluvia pluie", shh: "shut quiet silence secret", jazz: "party fun show magic fiesta fête spaß", phone: "phone telephone telefon", clap: "clap klatsch", handsUp: "hands hände manos mains",
    jump: "jump jumping spring salta saute", march: "walk walked walking run running march geh laufen marche", swim: "sea seas ocean swim swimming meer schwimm", roll: "dance dancing roll rolling boogie tanz tanzen baila bailar danse danser", shimmy: "shake", hips: "hips",
    twist: "twist", guitar: "guitar music rock gitarre", sing: "sing singing song karaoke lied canta canzone chante", cheers: "drink drinks wine whiskey whisky beer bier trink salud cerveza santé", first: "number eins", baby: "baby babe babies",
  };
  const OFTEN = { you: "you you're your du dich dir tú toi vous", me: "me my i'm mich mir moi", no: "no never can't won't don't nie nein niemals nunca jamais", think: "think know mind remember believe weiß denk pienso", gimme: "want wanna give take need gib nimm quiero", clock: "time now late zeit jetzt tiempo hora", come: "come komm ven viens" };

  // ---------------------------------------------------------------- which moves, when

  // A song's moves as dance-songs.txt has them: "verse moves / chorus moves word=move". A song without any gets those
  // of its kind of music (the song's theme). A name that isn't a move is left out.
  const STYLES = { rock: "bounce step whip / jump punch wide", neon80s: "step cool wide / handsUp run snake", disco: "step bounce skip / point handsUp wide",
                   celtic: "march heel skip / jump wings march", halloween: "robot step snake / claws monster twist", other: "step heel bounce / handsUp march wide" };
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
  function acted(times, lyrics, cues, one) {
    const out = [];
    for (const line of lyrics) {
      const words = line.words || [], keys = words.map(w => plain(w.w)), found = [];
      for (let i = 0; i < words.length; i++) {
        const mine = cues.find(c => c.words.every((w, k) => keys[i + k] === w)), sign = SIGNS.get(keys[i]), move = mine ? mine.move : sign?.move;
        if (!move || move === "none") continue;
        const b = beatAt(times, words[i].t), bar = one(b), from = MOVES[move].sign ? Math.round(2 * b) / 2 : MOVES[move].cue === 8 && Math.abs(bar - b) < .8 ? bar : Math.round(b), n = mine ? mine.words.length : 1;
        found.push({ from, to: from + MOVES[move].cue, move, base: from, cue: true, weight: mine ? 3 : sign.weight, said: words.slice(i, i + n).map(w => w.w).join(" ").replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, "") });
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
      if (c.weight === 1 && out.slice(0, i).some(o => !o.gone && o.move === c.move && c.from - o.from < 24)) c.gone = true;  // "you, you, you": once is enough
      if (c.gone) return false;
      const last = out.slice(0, i).reverse().find(o => !o.gone);
      if (last && c.weight < 3 && c.from - last.from < 16) { c.gone = true; return false; }  // now and then: a dance that stops for every other word has no rhythm
      if (last && c.from < last.to + (c.weight === 3 ? 0 : 1)) { if ((c.weight > last.weight && c.from - last.from >= 1) || (c.move === last.move && c.from - last.from >= 8)) last.to = Math.min(last.to, c.from); else c.gone = true; }
      return !c.gone;
    });
  }
  // The song's plan in beats: [{ from, to, move, base }], base the beat its poses count from. The verse goes through its
  // moves; every chorus has the same routine, so the room learns it. Two or three freezes, best in a verse. A sung word
  // with a move of its own breaks in, and the move before it goes on after. Moves and freezes start on the "one" of a bar.
  // `loud` and `highs` are the song's high moments: where it lifts off everybody jumps, a high note lifts the arms.
  function plan(times, lyrics = [], moves = "", theme = "", change = [], loud = [], highs = []) {
    const count = times.length, { verse, chorus: routine, cues } = read(moves, theme), lines = lyrics.map(l => beatAt(times, l.start));
    const count4 = counts(times, lines, change), one = b => { b = Math.round(b); for (let d = 0; d < 3; d++) for (const k of [b - d, b + d]) if (count4[k] === 0) return k; return b; };  // the nearest "one"
    const START = one(9.5), even = t => Math.max(START, Math.min(count, one(beatAt(times, t))));
    let sung = chorus(lyrics).map(([a, b]) => [even(a), even(b)]).filter(([a, b]) => b - a >= 12);
    if (sung.reduce((n, [a, b]) => n + b - a, 0) < .15 * count) {  // hardly any words, or none that come back: by turns
      sung = [];
      for (let a = START + 32; a < count; a += 64) sung.push([one(a), Math.min(count, one(a + 32))]);
    }
    let parts = [{ from: 0, to: START, move: "ready", base: 0 }], at = START, v = 0;
    const lay = (to, big) => {  // blocks of about 16 beats
      const n = to - at;
      if (n < 8) { if (n > 0) parts[parts.length - 1].to = at = to; return; }
      const blocks = Math.max(1, Math.round(n / 16));
      for (let i = 0; i < blocks; i++) {
        const end = i === blocks - 1 ? to : one(at + 16);
        parts.push({ from: at, to: end, move: big ? routine[i % routine.length] : verse[v++ % verse.length], base: at, big }); at = end;
      }
    };
    for (const [a, b] of sung) { lay(a, false); lay(b, true); }
    lay(count, false);
    const into = (list, c) => list.flatMap(p => p.to <= c.from || p.from >= c.to ? [p] : [...(p.from < c.from ? [{ ...p, to: c.from }] : []), ...(p.to > c.to ? [{ ...p, from: c.to, back: true }] : [])]).concat(c).sort((a, b) => a.from - b.from);
    const acts = acted(times, lyrics, cues, one), own = (a, b) => acts.some(c => c.weight === 3 && c.from < b && c.to > a), ups = lifts(loud, one).filter(k => !own(k, k + 4));  // the song's own words come first
    for (const share of count > 420 ? [.3, .55, .8] : [.36, .7]) {
      // best of all, everybody stands still in the quiet before the song lifts off, and jumps out of it
      const off = k => Math.abs(k - share * count), up = ups.filter(k => k >= 48 && k <= count - 16 && off(k) < .15 * count && !own(k - 8, k) && !parts.some(p => p.move === "freeze" ? Math.abs(p.to - k) < 40 : MOVES[p.move].whole && p.from < k && k - 8 < p.to)).sort((a, b) => off(a) - off(b))[0];
      if (up) { parts = into(parts, { from: up - 8, to: up, move: "freeze", base: up - 8 }).map(p => p.from === up ? { ...p, base: up, back: false } : p); continue; }
      const cost = p => p.move === "freeze" || p.to - p.from < 16 || p.from < 40 || p.to > count - 16 ? Infinity : Math.abs(p.from - share * count) + (p.big ? .08 * count : 0) + (own(p.from, p.from + 8) ? .12 * count : 0);
      const best = parts.reduce((a, b) => cost(b) < cost(a) ? b : a), i = parts.indexOf(best);
      if (cost(best) > count * .2) continue;
      parts.splice(i, 1, { from: best.from, to: best.from + 8, move: "freeze", base: best.from }, { ...best, from: best.from + 8, base: best.from + 8, move: MOVES[best.move].whole ? "clap" : best.move });  // a routine starts again at its beginning
    }
    for (const c of acts) {
      const over = parts.filter(p => p.from < c.to && c.from < p.to);
      if (c.from < START || c.to > count || c.to - c.from < 1 || over.some(p => p.move === "freeze" || (c.weight < 3 && (p.big || MOVES[p.move].whole)))) continue;  // a famous routine stays whole, and a chorus is always the same
      parts = into(parts, c);
    }
    const tops = [...ups.map(k => { const p = parts.find(p => k < p.to), hook = p.big && HOOKS.has(p.move); return { ...(hook ? p : {}), from: k, to: k + 4, move: hook ? p.move : "jump", lift: true }; }), ...highs.map(h => { const from = Math.round(2 * h.from) / 2; return { from, to: Math.max(from + 2, Math.min(from + 6, Math.ceil(2 * h.to) / 2)), move: "reach", high: true }; })];
    for (const c of tops) {
      const gap = c.lift ? 0 : 1, over = parts.filter(p => p.from < c.to + gap && c.from - gap < p.to);
      if (c.from < START || c.to > count || over.some(p => p.move === "freeze" || p.weight === 3 || MOVES[p.move].whole)) continue;
      parts = into(parts, { base: c.from, ...c, cue: c.move === "jump" || c.high, weight: 3 });
    }
    // Less than two beats between two acted words is too short for a move: the word stays until the next one.
    return parts.reduce((out, p) => {
      const last = out[out.length - 1];
      if (last?.cue && !p.cue && p.move !== "freeze" && p.to - p.from < 2.1) last.to = p.to; else out.push({ ...p });
      return out;
    }, []);
  }
  const partAt = (parts, b) => parts.find(p => b < p.to) || parts[parts.length - 1];
  // What the room is told on beat b: the move, and the next one in the last beats before it. A freeze is a surprise, and
  // going on after a sung word is no news. lead: how many beats ahead it is told.
  function now(parts, b) {
    const i = parts.indexOf(partAt(parts, b)), part = parts[i], next = parts.slice(i + 1).find(p => !p.back), lead = next?.cue ? 4 : 8;
    const news = next && next.move !== "freeze" && (next.cue || next.move !== part.move) && next.from - b <= lead;
    return { part, next: news ? next : null, left: news ? next.from - b : 0, lead };
  }
  return { beats, beatAt, voice, highs, lifts, plan, now, partAt, MOVES };
})();
