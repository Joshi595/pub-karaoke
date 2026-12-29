// The karaoke TV. Scenes: lobby -> upnext -> singing -> applause -> (next singer or lobby).
// The server owns the queue; this page follows /api/state and plays whatever /api/next hands it.
const $ = id => document.getElementById(id);
const sleep = ms => new Promise(r => setTimeout(r, ms));
// This screen, to the server: only one TV runs the queue (a second window waits until this one has gone)
const PLAYER = Math.random().toString(36).slice(2) + Date.now().toString(36);
async function post(url, body) {
  const r = await fetch(url, { method: "POST", signal: timeout(10000),
    headers: { "Content-Type": "application/json", "X-Player": PLAYER }, body: JSON.stringify(body || {}) });
  const data = await r.json();
  if (!r.ok && r.status !== 403) throw new Error(data.error || `HTTP ${r.status}`);
  return data;
}
function timed(promise, ms, message) {
  let timer;
  return Promise.race([promise, new Promise((_, fail) => { timer = setTimeout(() => fail(new Error(message)), ms); })])
    .finally(() => clearTimeout(timer));
}
const DEFAULT_PALETTE = ["rgb(31,107,74)", "rgb(201,160,69)", "rgb(140,59,42)"];

// ---------------------------------------------------------------- audio

const ctx = new (window.AudioContext || window.webkitAudioContext)();
// stems -> pre -> master (the room's volume, up to 200%) -> limiter -> speakers. The beat meter listens to `pre`, so turning the volume down
// does not flatten the backdrops.
const master = ctx.createGain(), vocGain = ctx.createGain(), pre = ctx.createGain(), analyser = ctx.createAnalyser();
analyser.fftSize = 1024;
analyser.smoothingTimeConstant = 0.4;  // the spectrum for bands(): quick enough to catch a kick
vocGain.connect(pre);
pre.connect(master);
pre.connect(analyser);
// Songs already peak at full scale: made louder, their loudest moments would crackle. The limiter holds those down instead.
const limiter = c => new DynamicsCompressorNode(c, { threshold: -4, knee: 0, ratio: 20, attack: 0.001, release: 0.1 });
master.connect(limiter(ctx)).connect(ctx.destination);
let sources = [], startedAt = 0;

// key: half steps higher or lower than the recording (the server has those files ready; if they are gone, the recording plays)
async function loadStems(slug, key) {
  const base = `/library/${encodeURIComponent(slug)}/${key ? `${key}/` : ""}`;
  const audio = async name => { const r = await fetch(base + name, { signal: timeout(30000) }); if (!r.ok) throw new Error(`${slug}/${name} ${r.status}`); return ctx.decodeAudioData(await r.arrayBuffer()); };
  const [inst, voc] = await Promise.all([audio("instrumental.m4a"), audio("vocals.m4a")]);
  return { inst, voc };
}
async function loadSong(slug, key = 0) {
  const base = `/library/${encodeURIComponent(slug)}/`;
  const get = async name => { const r = await fetch(base + name, { signal: timeout(30000) }); if (!r.ok) throw new Error(`${slug}/${name} ${r.status}`); return r; };
  const [stems, lyrics, song] = await timed(Promise.all([
    loadStems(slug, key).catch(e => { if (!key) throw e; return loadStems(slug, 0); }), get("lyrics.json").then(r => r.json()),
    get("song.json").then(r => r.json()).catch(() => null),  // optional timing details for music between singers
  ]), 35000, "Song loading timed out");  // the message marks it as a connection problem: see `offline`
  return { ...stems, lyrics, song };
}

function startSong(bufs, offset = 0) {
  stopAudio(); silenceFiller();
  cue(bufs, ctx.currentTime + 0.2, offset);
}
function cue(bufs, when, offset) {
  const inst = ctx.createBufferSource(), voc = ctx.createBufferSource();
  inst.buffer = bufs.inst; voc.buffer = bufs.voc;
  inst.connect(pre); voc.connect(vocGain);
  inst.start(when, offset); voc.start(when, offset);  // same `when`: the stems stay sample-locked
  sources = [inst, voc];
  startedAt = when - offset;
}
// Staff changed the key while the singer sings: the same moment of the song, higher or lower, without a gap.
async function retune(key) {
  if (key == null || key === current.key || retune.busy) return;  // null: the server is still making it
  retune.busy = true;
  const my = run, playing = song;
  try {
    const stems = await loadStems(current.song_id, key);
    if (my !== run || scene !== "singing" || song !== playing) return;
    const when = Math.max(ctx.currentTime + 0.1, startedAt);
    sources.forEach(s => s.stop(when));
    cue(Object.assign(song, stems), when, when - startedAt);
  } catch (e) { console.error(e); }  // the song goes on as it is
  finally { retune.busy = false; if (my === run) current.key = key; }
}
// A real audience claps for a finished song, at the room's volume, unless staff switched it off. The file can't be loaded: the card stays silent.
const clapping = fetch("/static/vendor/applause.mp3").then(r => r.arrayBuffer()).then(b => ctx.decodeAudioData(b)).catch(() => null);
async function applaud() {
  const buffer = await clapping;
  if (!buffer || ctx.state !== "running" || state?.rules?.applause === false) return;
  const s = ctx.createBufferSource(); s.buffer = buffer; s.connect(master); s.start();
}
function stopAudio() { sources.forEach(s => { try { s.stop(); } catch (e) {} }); sources = []; }
// /tv?demo=<theme>[&layout=..&highlight=..&size=..&t=<seconds>]: preview a look with fake lyrics, no audio.
// t= stops the demo clock at that moment, for tests and screenshots.
// /preview: the demo song in a look, on a phone too (staff's preview); /board: a second TV with the line-up and the code
// that never runs the queue and makes no sound.
const PARAMS = new URLSearchParams(location.search), DEMO = PARAMS.get("demo") || (location.pathname === "/preview" ? "cover" : null),
  BOARD = location.pathname === "/board", DEMO_LENGTH = 60;
const FROZEN = PARAMS.has("t") ? Number(PARAMS.get("t")) || 0 : null;
const METER = PARAMS.has("meter");  // /tv?demo=<scene>&meter=1: what the scene costs on this PC (the owner's check)
const songTime = () => DEMO ? FROZEN ?? (performance.now() / 1000) % DEMO_LENGTH : ctx.currentTime - startedAt;
// Where the singer is in the song as the room hears it: the sound reaches the speakers a little after the audio clock
// (sound card), while the TV shows a frame a little late (screen delay, set once with the sync test), plus the
// staff's per-song nudge. Positive = lyrics earlier.
const lyricTime = () => songTime() + (DEMO ? 0 : (state?.display?.screen_delay_ms || 0) / 1000 + (state?.nudge || 0)
  - (ctx.outputLatency || 0) - (ctx.baseLatency || 0));

const samples = new Uint8Array(analyser.fftSize);
let level = 0;
function measureBeat() {
  analyser.getByteTimeDomainData(samples);
  let sum = 0;
  for (const v of samples) { const x = (v - 128) / 128; sum += x * x; }
  level = Math.max(Math.min(1, Math.sqrt(sum / samples.length) * 3), level * 0.92);
  if (DEMO) level = Math.max(0, Math.sin(songTime() * Math.PI * 2 * 2)) ** 3;  // a fake 120 bpm pulse
}
const beat = () => level;

// The music as four numbers for the backdrops (backdrop.js): bass, mid and high (0..1, smoothed) and a short kick
// pulse. Like the beat, heard before the room's volume.
const spectrum = new Uint8Array(analyser.frequencyBinCount), music = { bass: 0, mid: 0, high: 0, kick: 0 };
let bassAvg = 0, kickAt = -1e9;
function measureBands() {
  if (DEMO) {  // the demo's fake 120 bpm pulse
    const t = songTime();
    return Object.assign(music, { bass: 0.3 + 0.5 * level, mid: 0.5 + 0.2 * Math.sin(t * 0.9), high: 0.35 + 0.15 * Math.sin(t * 2.3), kick: level ** 4 });
  }
  analyser.getByteFrequencyData(spectrum);
  const hz = ctx.sampleRate / analyser.fftSize, now = performance.now() / 1000;
  const band = (lo, hi) => {
    let sum = 0, n = 0;
    for (let i = Math.max(1, Math.round(lo / hz)); i <= Math.round(hi / hz); i++, n++) sum += spectrum[i];
    return sum / n / 255;
  };
  const raw = { bass: band(30, 150), mid: band(150, 2000), high: band(2000, 8000) };
  for (const k in raw) music[k] += (raw[k] - music[k]) * (raw[k] > music[k] ? 0.15 : 0.03);  // quick up, slow down
  if (raw.bass > bassAvg + 0.08 && now - kickAt > 0.25) kickAt = now;  // the bass jumps over its recent level: a kick
  bassAvg += (raw.bass - bassAvg) * 0.05;
  music.kick = Math.exp(-(now - kickAt) / 0.1);
}
const bands = () => music;

// ---------------------------------------------------------------- themes and colours

let theme = null, themeName = null;
const lookShown = () => state?.look && (state.look.night || state.look.look);  // a special night's look beats the everyday one
// The scenes the whole night shares, if any: staff want tonight's theme everywhere ("venue"), or the look is a
// holiday look with a backdrop of its own name (Halloween). Each song gets another one of them (look.js LOOK_THEMES).
function nightScenes() {
  const shown = lookShown();
  return state?.display?.theme === "venue" || Object.prototype.hasOwnProperty.call(THEMES, shown) ? LOOK_THEMES[shown] : null;
}
// Staff can keep the look's first backdrop (the one their page shows): in the lobby and for every song, all night.
const kept = () => state?.display?.one_backdrop ? (LOOK_THEMES[lookShown()] || LOOK_THEMES.stage)[0] : null;
const another = (list, now) => { const rest = list.filter(n => n !== now); return rest.length ? rest[Math.floor(Math.random() * rest.length)] : list[0]; };
// The logo on the TV: when tonight's look has several, another one with each scene.
let logoPick = null;
const logoNow = () => (state.look.logos || []).includes(logoPick) ? logoPick : state.look.logo;
function palette(url) {
  return new Promise(resolve => {
    const img = new Image();
    img.onload = () => { try { resolve(mainColours(img)); } catch (e) { resolve(DEFAULT_PALETTE); } };
    img.onerror = () => resolve(DEFAULT_PALETTE);
    img.src = url;
  });
}
// Three most distinct average colours of the cover: tiny k-means on a 16x16 thumbnail.
function mainColours(img) {
  const c = document.createElement("canvas"); c.width = c.height = 16;
  const g = c.getContext("2d"); g.drawImage(img, 0, 0, 16, 16);
  const d = g.getImageData(0, 0, 16, 16).data, px = [];
  for (let i = 0; i < d.length; i += 4) px.push([d[i], d[i + 1], d[i + 2]]);
  const dist = (a, b) => (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2;
  const centres = [px[0]];
  while (centres.length < 3) centres.push(px.reduce((best, p) => Math.min(...centres.map(c => dist(c, p))) > Math.min(...centres.map(c => dist(c, best))) ? p : best));
  for (let round = 0; round < 6; round++) {
    const sums = centres.map(() => [0, 0, 0, 0]);
    for (const p of px) { const k = centres.reduce((bi, c, i) => dist(c, p) < dist(centres[bi], p) ? i : bi, 0); sums[k][0] += p[0]; sums[k][1] += p[1]; sums[k][2] += p[2]; sums[k][3]++; }
    sums.forEach((s, i) => { if (s[3]) centres[i] = [s[0] / s[3], s[1] / s[3], s[2] / s[3]]; });
  }
  return centres.map(c => `rgb(${c.map(Math.round).join(",")})`);
}

// How the backdrop moves is the staff's choice (full, calm, still), not the PC's "reduce motion": a Windows setting
// must not freeze the TV without anyone knowing.
const motionNow = () => state?.display?.motion || "full";
// Where the backdrop stays dark: behind the lobby's "Scan to sing" and codes. Not behind the lyrics: their outline is enough.
const darkBox = () => { const r = scene === "lobby" && document.querySelector("#lobby .join").getBoundingClientRect(); return r && r.width ? r : null; };
const clock = () => FROZEN ?? performance.now() / 1000;  // the demo's t= stops the backdrop too
let themeMotion = null, restartTheme = null;
let themeRequest = 0;
async function setTheme(name, coverUrl, seed) {
  const request = ++themeRequest;
  const pal = coverUrl ? await palette(coverUrl) : DEFAULT_PALETTE;
  if (request !== themeRequest) return;
  if (state?.look?.logos?.length) logoPick = another(state.look.logos, logoPick);
  const t = Object.prototype.hasOwnProperty.call(THEMES, name) ? THEMES[name] : THEMES.cover;
  themeName = name;
  (restartTheme = () => {
    if (theme) theme.stop();
    $("singing").removeAttribute("style");  // a theme's colours and fonts are the song scene's; around it, the venue's
    $("bg").replaceChildren();
    document.body.className = t.cls;
    themeMotion = motionNow();
    theme = t.start($("bg"), { beat, bands, box: darkBox, time: clock, palette: pal, seed: String(seed), motion: themeMotion, scope: $("singing"), meter: METER });
  })();
}
// For staff health: how fast the backdrop draws ("-" when still: drawn once, no rate to judge) and on which chip.
const drawReport = () => `${theme?.fps && themeMotion !== "still" ? theme.fps : "-"} ${(theme?.chip || "").replace(/[^ -~]/g, "")}`;
if (METER) {  // frames a second, the draw size in use, one frame's cost and the chip, twice a second
  const meter = Object.assign(document.createElement("p"), { id: "meter" });
  document.body.append(meter);
  setInterval(() => {
    if (!theme) return;
    const cost = theme.ms == null ? "measuring" : `${theme.ms.toFixed(1)} ms a frame${theme.repeat > 1 ? ` (drawn ×${theme.repeat})` : ""}`;
    meter.textContent = `${theme.fps} fps · size ${(theme.scale || 0).toFixed(2)} · ${cost} · ${theme.chip}`;
  }, 500);
}
// Staff changed the movement: the same backdrop again, moving their way.
// The words follow it too: tv.css takes the movement out of everything but the backdrop for calm and still.
const followMotion = () => { document.documentElement.dataset.motion = motionNow(); if (theme && themeMotion !== motionNow()) restartTheme(); };

// ---------------------------------------------------------------- QR codes

const qrCache = {};
function qr(target, text) {
  if (!text) return;
  if (!qrCache[text]) {
    const q = qrcode(0, "M"); q.addData(text); q.make();
    qrCache[text] = q.createSvgTag({ cellSize: 1, margin: 4, scalable: true });  // the four-module quiet zone phones expect
  }
  if (target.dataset.text !== text) { target.innerHTML = qrCache[text]; target.dataset.text = text; }
}

// ---------------------------------------------------------------- lyrics

// Four layouts share one timing: each word lights up from when it's sung (t) to when the voice lets go of it (e).
//   classic  two fixed lines; the one just finished is swapped for the line after next, so nothing jumps
//   scroll   the whole song scrolls past, the line being sung big in the middle
//   bigline  one huge line and a small preview of the next
//   ball     classic, with a ball hopping onto each word as it's sung
//   verse    four lines at once, each replaced once it's sung
//   kinetic  one big line at a time, from alternate sides
//   card     classic beside the album cover
let lyrics = null, titleUntil = 0, look = null, slots = [], ball = null, shownLine = -1;
const wordsOf = line => line.words.length ? line.words : [{ w: line.text, t: line.start, e: line.end }];
function wordEnd(line, k) {
  const ws = wordsOf(line), w = ws[k];
  if (w.e != null) return w.e;
  const next = k + 1 < ws.length ? ws[k + 1].t : line.end;  // songs made before word ends were kept
  return Math.min(next, w.t + 0.25 + 0.09 * w.w.length);
}
function fillLine(p, line, idx) {
  p.dataset.i = idx;
  if (line) p.animate([{ opacity: 0, offset: 0 }], 150);  // a new line fades in, quickly, and never slides
  p.replaceChildren(...(line ? wordsOf(line).flatMap((w, k) => {
    const s = document.createElement("span"); s.className = "w"; s.textContent = w.w;
    return k ? [" ", s] : [s];
  }) : []));
}
function paint(p, line, t) {
  if (!line) return;
  p.querySelectorAll(".w").forEach((span, k) => {
    const start = wordsOf(line)[k].t, end = wordEnd(line, k);
    span.style.setProperty("--p", Math.max(0, Math.min(1, (t - start) / Math.max(0.05, end - start))).toFixed(3));
    span.classList.toggle("on", t >= start && t < end);
    span.classList.toggle("done", t >= end);
  });
}

// A TV that changes by itself (display.variety). "song": a lyric screen and highlight that work together, another pair
// than the song before, and never the same backdrop twice running. "during": also the next pair at each instrumental
// break of 8 s or more, and the song's most repeated line gets a lift. Only where staff left the choice on Auto.
const PAIRS = [["classic", "wipe"], ["bigline", "glow"], ["verse", "wipe"], ["kinetic", "pop"], ["card", "glow"], ["ball", "wipe"], ["classic", "spot"]];
let pairAt = null, liftText = null, lastPair = -1, lastSongTheme = null, lyricIndex = 0;
const varietyNow = () => PARAMS.get("variety") || state?.display?.variety || "off";
function planVariety() {  // once a song, never per frame or per poll: lookNow() is compared on every poll
  pairAt = null; liftText = null; lyricIndex = 0;
  $("lines").classList.remove("lift");
  const v = varietyNow();
  if (v === "off" || !lyrics?.length) return;
  const first = lastPair = (lastPair + 1 + Math.floor(Math.random() * (PAIRS.length - 1))) % PAIRS.length;  // not the last one
  const step = [];  // the long breaks before each line: a pure function of the line, so Start again replays the same
  lyrics.forEach((l, i) => { step[i] = (step[i - 1] || 0) + (v === "during" && i > 0 && l.start - lyrics[i - 1].end >= 8 ? 1 : 0); });
  pairAt = i => PAIRS[(first + step[Math.max(0, Math.min(i, step.length - 1))]) % PAIRS.length];
  if (v !== "during") return;
  const counts = {};
  lyrics.forEach(l => { const k = l.text.trim().toLowerCase(); if (k) counts[k] = (counts[k] || 0) + 1; });
  const [text, n] = Object.entries(counts).sort((a, b) => b[1] - a[1])[0] || [];
  liftText = n > 1 ? text : null;  // the one most repeated line, not every line sung twice
}

// The look: a URL preview beats the staff's choice, which beats the TV's own variety, which beats the theme's style.
function lookNow() {
  const d = state?.display || {}, th = THEMES[themeName] || THEMES.cover, pair = pairAt?.(lyricIndex);
  const pick = (k, fallback) => PARAMS.get(k) || (d[k] && d[k] !== "auto" ? d[k] : fallback);
  return { layout: pick("layout", pair?.[0] || th.layout || "classic"), highlight: pick("highlight", pair?.[1] || th.highlight || "wipe"),
           size: PARAMS.get("size") || d.size || "L", position: d.position || "middle", band: !!d.band,
           next_line: d.next_line !== false, dots: d.dots !== false };
}
function applyLook() {
  const l = lookNow();
  if (JSON.stringify(l) === JSON.stringify(look)) return;
  look = l;
  const box = $("lyrics");
  box.className = `layout-${l.layout} hl-${l.highlight} size-${l.size} pos-${l.position}${l.band ? " band" : ""}`;
  $("cardCover").hidden = l.layout !== "card";
  buildLyrics();
}
// The card screen's picture: the song's cover, else the venue's logo, else none.
function coverOf(url) {
  const img = $("cardCover");
  img.onerror = () => { img.onerror = () => img.removeAttribute("src"); const logo = state && logoNow(); if (logo) img.src = logo; else img.removeAttribute("src"); };
  if (url) img.src = url; else img.onerror();
}
function buildLyrics() {
  shownLine = -1;
  const holder = $("lines");
  if (look.layout === "scroll") {  // every line once; the holder slides up as the song goes on
    slots = (lyrics || []).map((line, i) => { const p = document.createElement("p"); p.className = "line"; fillLine(p, line, i); return p; });
  } else {
    const n = look.layout === "verse" ? 4 : look.layout === "kinetic" ? 1 : 2;
    slots = Array.from({ length: n }, () => { const p = document.createElement("p"); p.className = "line"; p.dataset.i = -1; return p; });
  }
  holder.style.transform = "";
  holder.replaceChildren(...slots);
  ball = look.layout === "ball" ? $("ball") : null;
  $("ball").hidden = !ball;
}

function updateLyrics(t) {
  const lines = lyrics;
  let i = lines.findIndex(l => l.end > t);
  if (i < 0) i = lines.length;
  const line = lines[i], showTitle = t < titleUntil;
  if (pairAt && i !== lyricIndex) { lyricIndex = i; if (JSON.stringify(lookNow()) !== JSON.stringify(look)) applyLook(); }  // a long break: the next screen
  $("lines").classList.toggle("lift", !!liftText && line?.text.trim().toLowerCase() === liftText);
  $("title").classList.toggle("gone", !showTitle);
  $("lyrics").style.visibility = $("cardCover").style.visibility = showTitle ? "hidden" : "visible";
  const soon = j => lines[j] && lines[j].start - t < 8;  // lines more than 8 s away wait; the gap bar shows instead
  $("joinCard").classList.toggle("big", showTitle || !soon(i) || state?.show_code > 0);  // nothing to read, or staff asked: a bigger code
  if (look.layout === "scroll") {
    if (i !== shownLine) {
      slots.forEach((p, j) => { p.classList.toggle("now", j === i); p.classList.toggle("past", j < i); });
      const target = slots[Math.min(i, slots.length - 1)];
      if (target) $("lines").style.transform = `translateY(${-(target.offsetTop + target.offsetHeight / 2)}px)`;
      shownLine = i;
    }
    paint(slots[i], line, t);
  } else {
    // bigline: line i big on top, the next one small below; kinetic: line i alone. classic, ball and card: line j
    // always sits in slot j % 2, verse in slot j % 4, so nothing jumps.
    const big = look.layout === "bigline" || look.layout === "kinetic", n = slots.length;
    slots.forEach((_, k) => {
      const j = i + k, p = big ? slots[k] : slots[j % n], show = soon(j) && (j === i || look.next_line), key = show ? j : -1;
      if (+p.dataset.i !== key) fillLine(p, show && lines[j], key);
      p.className = (j === i ? "line now" : "line next") + (look.layout === "kinetic" ? (j % 2 ? " right" : " left") : "");
      if (show) paint(p, lines[j], t);
    });
    if (ball) moveBall(slots[i % 2], line, t);
  }
  const length = DEMO ? DEMO_LENGTH : song?.inst.duration || 0, last = lines[lines.length - 1];
  const outro = !!last && t > last.end + 0.5 && length - last.end >= 8;  // a long play-out: the room claps the singer
  $("outro").hidden = !outro; $("lines").classList.toggle("outro", outro);  // the sung lines make way for it
  if (!line) { $("dots").replaceChildren(); $("gap").hidden = true; $("lyrics").classList.remove("gapping"); return; }
  const prevEnd = i > 0 ? lines[i - 1].end : 0, wait = line.start - t, gapLen = line.start - prevEnd;
  const dots = look.dots && gapLen > 3 && wait > 0 && wait <= 3 ? Math.ceil(wait) : 0;
  if ($("dots").childElementCount !== dots) $("dots").replaceChildren(...Array.from({ length: dots }, () => document.createElement("i")));
  const inGap = gapLen > 5 && wait > 3 && !showTitle;
  $("gap").hidden = !inGap; $("lyrics").classList.toggle("gapping", inGap);
  if (inGap) $("gapBar").style.width = `${Math.min(100, 100 * (t - prevEnd) / (gapLen - 3))}%`;
  const left = inGap && gapLen >= 10 ? `${Math.ceil(wait)} s` : "";  // a long break: the seconds until the words come back
  if ($("gapLeft").textContent !== left) $("gapLeft").textContent = left;
}

// The ball lands on each word as it's sung, in an arc from the word before.
function moveBall(p, line, t) {
  const spans = p.querySelectorAll(".w");
  if (!line || !spans.length) { ball.style.opacity = 0; return; }
  const ws = wordsOf(line), box = $("lyrics").getBoundingClientRect();
  const centre = k => { const r = spans[Math.min(k, spans.length - 1)].getBoundingClientRect(); return [r.left + r.width / 2 - box.left, r.top - box.top]; };
  let k = -1;
  while (k + 1 < ws.length && ws[k + 1].t <= t) k++;
  let x, y, hop = 0;
  if (k < 0) {  // before the first word: wait on it, bouncing in time for the last second
    [x, y] = centre(0); const f = 1 - Math.min(1, ws[0].t - t); hop = f > 0 ? Math.abs(Math.sin(f * Math.PI * 2)) * 0.5 : 0;
  } else if (k + 1 < ws.length) {
    const f = Math.min(1, (t - ws[k].t) / Math.max(0.05, ws[k + 1].t - ws[k].t)), [x0, y0] = centre(k), [x1, y1] = centre(k + 1);
    x = x0 + (x1 - x0) * f; y = y0 + (y1 - y0) * f; hop = 4 * f * (1 - f);
  } else [x, y] = centre(k);
  const moving = motionNow() === "full";
  if (!moving) { [x, y] = centre(Math.max(0, k)); hop = 0; }  // calm, still: the ball sits on the word being sung, no arc
  const size = ball.offsetHeight || 20;
  ball.style.opacity = ws[0].t - t > 1.5 ? 0 : 1;
  const squash = moving && k >= 0 && hop < 0.12 ? " scale(1.18, .82)" : "";  // a little squash as it lands on the word
  ball.style.transform = `translate(${x - size / 2}px, ${y - size * (0.7 + 1.1 * hop)}px)${squash}`;
}

// Sync test, started from the staff page: a click on every second and a flash timed like the lyrics.
// Staff move "Screen delay" until the flash and the click land together; every song then uses that delay.
let clickBuf = null, nextClick = 0, syncStart = 0, clicks = [];
function startSyncTest() {
  if (!clickBuf) {
    clickBuf = ctx.createBuffer(1, Math.round(ctx.sampleRate * 0.03), ctx.sampleRate);
    const d = clickBuf.getChannelData(0);
    for (let i = 0; i < d.length; i++) d[i] = Math.sin(2 * Math.PI * 1500 * i / ctx.sampleRate) * (1 - i / d.length);
  }
  syncStart = ctx.currentTime + 0.5; nextClick = 0;
  fadeOutFiller();
  show("synctest");
}
function stopSyncTest() { clicks.forEach(s => { try { s.stop(); } catch (e) {} }); clicks = []; show("lobby"); }
function drawSyncTest() {
  while (syncStart + nextClick < ctx.currentTime + 1) {  // keep a second of clicks queued on the audio clock
    const s = ctx.createBufferSource(); s.buffer = clickBuf; s.connect(master); s.start(syncStart + nextClick++);
    clicks = [...clicks.slice(-4), s];
  }
  const seen = ctx.currentTime - syncStart + (state?.display?.screen_delay_ms || 0) / 1000 - (ctx.outputLatency || 0) - (ctx.baseLatency || 0);
  const f = ((seen % 1) + 1) % 1;
  $("flash").classList.toggle("on", f < 0.1);
  $("syncDelay").textContent = `${state?.display?.screen_delay_ms || 0} ms`;
}

// ---------------------------------------------------------------- music between singers
// While the lobby shows and nobody is called, a made song plays (the server picks it: /api/filler), faded in over 1 s
// and out over 1.5 s. It has its own sources and gain, and never touches `busy`, `current` or `run`: the next singer
// is called exactly as without it.
let filler = null, fillerFading = null, fillerAsking = false, fillerAskAt = 0, fillerEnded = null, stateAt = 0;
const wantFiller = () => CAN_PLAY && unlocked && scene === "lobby" && !current && !!state?.idle?.music && !state.synctest && !state.paused;

function fadeOutFiller(seconds = 1.5) {
  const f = filler;
  if (!f) return;
  filler = null; fillerFading = f;
  $("singalong").hidden = true; dancing(false);
  const t = ctx.currentTime, g = f.gain.gain;
  g.cancelScheduledValues(t); g.setValueAtTime(g.value, t); g.linearRampToValueAtTime(0, t + seconds);
  f.sources.forEach(s => { try { s.stop(t + seconds); } catch (e) {} });
}
function silenceFiller() {
  fadeOutFiller(0);
  fillerFading?.sources.forEach(s => { try { s.stop(); } catch (e) {} });
  fillerFading = null;
}

async function idleMusic() {
  const idle = state?.idle?.song;
  // the server stopped it (a singer was called, staff skipped it or switched the music off, the night ended); only a
  // state fetched after this track started can say so
  const gone = filler && stateAt > filler.since && (!idle || idle.id !== filler.id || idle.started !== filler.started);
  if (filler && (!wantFiller() || gone)) fadeOutFiller();
  if (filler && ctx.currentTime > filler.at + 1) filler.gain.gain.setTargetAtTime(state.idle.volume, ctx.currentTime, 0.1);
  if (!wantFiller() || filler || fillerAsking || performance.now() < fillerAskAt) return;
  fillerAsking = true;
  let pick = null;
  try {
    pick = (await post("/api/filler", { ended: fillerEnded })).song;
    fillerEnded = null;
    if (!pick) { fillerAskAt = performance.now() + 5000; return; }
    const bufs = await loadSong(pick.id), steps = await danceSteps(pick, bufs);
    if (!wantFiller()) return;  // a singer was called while it loaded
    const at = ctx.currentTime + 0.1, gain = ctx.createGain(), hold = ctx.createGain();
    gain.gain.setValueAtTime(0, at); gain.gain.linearRampToValueAtTime(state.idle.volume, at + 1);
    hold.connect(gain); gain.connect(pre);
    const sources = [bufs.inst, bufs.voc].map(b => { const s = ctx.createBufferSource(); s.buffer = b; s.connect(hold); s.start(at); return s; });
    const me = filler = { ...pick, since: performance.now(), at, bufs, sources, gain, hold, steps };
    sources[0].onended = () => {
      gain.disconnect();
      if (fillerFading === me) fillerFading = null;
      if (filler !== me) return;
      filler = null; fillerEnded = me.id; fillerAskAt = performance.now() + 3000;  // the next track after 3 s
      $("singalong").hidden = true; dancing(false);
    };
    $("nowPlaying").textContent = `♪ ${pick.title} – ${pick.artist}`;
    ["idleNow", "idleNext"].forEach(id => fillLine($(id), null, -1));
    $("singalong").hidden = false; $("free").hidden = true;
    if (steps) dancing(true);
  } catch (e) {  // a track that won't load (a damaged file, just deleted): the next one, not this one again
    if (pick) fillerEnded = pick.id;
    fillerAskAt = performance.now() + 10000;
  }
  finally { fillerAsking = false; }
}

// ---------------------------------------------------------------- music while the next singer is called
// From the applause until the song starts: the music of a made song without its voice (the server picks it: /api/gap), from
// a quarter of the way in, quieter than the lobby's, so that a name called on the microphone is heard over it. It goes on
// while the call-up is paused: the singer isn't there yet. Streamed, not decoded whole: it is gone before the song ends.
const GAP_LEVEL = 0.6;  // of the staff's volume for the music between singers
let gap = null, gapAsking = false, gapAskAt = 0, gapOver = false;  // gapOver: the last second of the call-up
const calledSoon = () => scene === "lobby" && !filler && !!state.next_up && !state.paused && !state.synctest && state.message?.kind !== "break";
const wantGap = () => CAN_PLAY && unlocked && !gapOver && !!state?.rules?.gap_music && (["applause", "interlude", "upnext", "oops"].includes(scene) || calledSoon());

function fadeOutGap(seconds = 0.9) {
  const g = gap;
  if (!g) return;
  gap = null;
  const t = ctx.currentTime, v = g.gain.gain;
  v.cancelScheduledValues(t); v.setValueAtTime(v.value, t); v.linearRampToValueAtTime(0, t + seconds);
  setTimeout(() => { g.el.pause(); g.el.removeAttribute("src"); g.gain.disconnect(); }, seconds * 1000 + 50);
}
async function gapMusic() {
  if (gap && !wantGap()) fadeOutGap();
  if (gap && ctx.currentTime > gap.at + 2) gap.gain.gain.setTargetAtTime(GAP_LEVEL * state.idle.volume, ctx.currentTime, 0.1);
  if (!wantGap() || gap || gapAsking || performance.now() < gapAskAt) return;
  gapAsking = true;
  try {
    const { id } = await post("/api/gap");
    if (!id) { gapAskAt = performance.now() + 5000; return; }
    const el = new Audio(`/library/${encodeURIComponent(id)}/instrumental.m4a`), gain = ctx.createGain();
    el.loop = true; gain.gain.value = 0;
    await timed(new Promise((ok, fail) => { el.onloadedmetadata = ok; el.onerror = () => fail(new Error(`${id}: no music`)); }), 10000, "Music timed out");
    el.currentTime = el.duration / 4;
    ctx.createMediaElementSource(el).connect(gain); gain.connect(pre);
    await el.play();
    gap = { el, gain, at: ctx.currentTime };
    if (!wantGap()) return fadeOutGap(0);  // the song started while this loaded
    gain.gain.linearRampToValueAtTime(GAP_LEVEL * state.idle.volume, gap.at + 2);
  } catch (e) { gapAskAt = performance.now() + 5000; }  // a damaged file: another one, not this one again
  finally { gapAsking = false; }
}

// Where the track between singers is, as the room hears it (see lyricTime)
const fillerTime = () => ctx.currentTime - filler.at + (state.display?.screen_delay_ms || 0) / 1000 - (ctx.outputLatency || 0) - (ctx.baseLatency || 0);
// The words of the track between singers, the line being sung and the next, timed like a singer's lyrics.
function idleLyrics() {
  const f = filler, lines = f?.bufs.lyrics || [], on = !!f && !f.steps && state?.idle?.lyrics !== false && lines.length > 0;
  if ($("idleLines").hidden === on) { $("idleLines").hidden = !on; fitLobby(); }
  if (!on) return;
  const t = fillerTime() + (f.bufs.song?.sync?.nudge || 0);
  let i = lines.findIndex(l => l.end > t);
  if (i < 0) i = lines.length;
  [[$("idleNow"), i], [$("idleNext"), i + 1]].forEach(([p, j]) => {
    if (+p.dataset.i !== j) fillLine(p, lines[j], j);
    paint(p, lines[j], t);
  });
}

// ---------------------------------------------------------------- dance-along
// Some of the tracks between singers are dance songs; the server says which, with their moves (dance-songs.txt). Three
// dancers take the lobby then and the room copies them (dance.js plans, dancers.js draws; it and its 3D library load with
// the first dance). When staff press Freeze!, everybody stands still and the sound stops too: `hold` closes. It is the
// track's own gain: `gain` goes back to the staff's volume at every poll.
const STEADY = 0.88;  // the share of alike gaps between beats a dance needs; below it the song plays as normal music
let stage = null;
async function danceSteps(pick, bufs) {
  if (typeof pick.dance !== "string" || motionNow() !== "full") return null;
  try {
    const beat = await DANCE.beats(bufs.inst), shift = bufs.song?.sync?.nudge || 0, lyrics = bufs.lyrics || [];  // shift: staff's, of its words
    if (beat.steady < STEADY) return null;
    stage ||= await (await import("/static/dancers.js")).openStage($("dancer"));
    await cast();
    return { ...beat, shift, lyrics, voice: DANCE.voice(bufs.voc), parts: DANCE.plan(beat.times.map(t => t + shift), lyrics, pick.dance, bufs.song?.theme, beat.change, beat.loud, await DANCE.highs(bufs.voc, beat.times)) };
  } catch (e) { console.warn("No dance:", e); return null; }  // no 3D on this computer, or a file is missing: the song plays as music
}
// Who dances: staff's pick for a place, or somebody new for every song. The setting counts from the left, the stage from the middle.
let asked = "";
const cast = now => { const [left, middle, right] = state?.rules?.dancers || []; asked = String(state?.rules?.dancers); return stage.cast([middle, left, right], now); };
function dancing(on) {
  $("dance").hidden = !on; $("lobby").classList.toggle("dancing", on);
  if (!on) return fitLobby();
  $("danceSong").textContent = $("nowPlaying").textContent;
}
function freeze(t) {
  const { at, hold, steps: s } = filler, last = s.times.length - 1;
  const from = Math.ceil(DANCE.beatAt(s.times, Math.max(t, ctx.currentTime - at) + 0.15));  // not heard yet, not seen yet
  const parts = DANCE.freeze(s.parts, from), p = parts.find(p => p.move === "freeze" && p.from >= from);
  if (parts === s.parts || !p || p.from > last - 2) return;  // they stand still already, or the song is over
  s.parts = parts;
  hold.gain.setTargetAtTime(0, at + s.times[p.from] - 0.02, 0.012);
  hold.gain.setTargetAtTime(1, at + s.times[Math.min(p.to, last)] - 0.03, 0.01);
}
// What a move is called, in the venue's languages; for a sung word that is acted, the word itself.
const moveNames = p => p.said ? [`${p.said[0].toUpperCase()}${p.said.slice(1)}!`] : [...new Set(both("tvMoves").map(names => names[p.move]))];
const fitMove = () => fitName($("danceMove"), 12, innerWidth < 1.5 * innerHeight ? 6 : 9);  // 4:3: less room beside the dancer
function dance() {
  const s = filler?.steps;
  if (!s) return;
  if (motionNow() !== "full") {  // staff calmed the TV: the song goes on without the dance, and without its silences
    filler.hold.gain.cancelScheduledValues(0); filler.hold.gain.value = 1;
    filler.steps = null; dancing(false); return;
  }
  if (asked !== String(state?.rules?.dancers)) cast(true).catch(e => console.warn("The dancers stay:", e));  // staff picked others just now
  const t = fillerTime(), song = state?.idle?.song;
  if (song?.id === filler.id && song.started === filler.started && song.freeze > filler.freeze) { filler.freeze = song.freeze; freeze(t); }
  const b = DANCE.beatAt(s.times, t), { part, next, left, lead } = DANCE.now(s.parts, b);
  if (s.part !== part) {
    s.part = part;
    $("dance").classList.toggle("frozen", part.move === "freeze");
    if (part.move !== "freeze") { [$("danceMove").textContent, $("danceMove2").textContent = ""] = moveNames(part); fitMove(); }
  }
  if (s.next !== next) { s.next = next; $("danceNext").hidden = !next; if (next) {
    $("nextMove").textContent = moveNames(next)[0];
    $("nextPic").src = `/static/dancers/moves/${next.move === "left" ? "right" : next.move}.webp`; $("nextPic").classList.toggle("flip", next.move === "left"); } }
  stage.draw(s.parts, b, t, s, lookShown());
  if (next) $("nextBar").style.width = `${100 * left / lead}%`;
}

// ---------------------------------------------------------------- scenes

let state = null, scene = "lobby", current = null, song = null, run = 0, busy = false, unlocked = false, polling = false;
function show(name) { document.querySelectorAll(".scene").forEach(s => s.hidden = s.id !== name); scene = document.documentElement.dataset.scene = name; if (name !== "upnext") gapOver = false; gapMusic(); if (name === "lobby") fitLobby(); }
const clockText = s => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;

// Words with more than one blank, in the venue's languages, a line each (speak() takes one).
function writeLines(node, said) {
  if (node.textContent !== said.join("")) node.replaceChildren(...said.flatMap((s, i) => i ? [document.createElement("br"), s] : [s]));
}
function sayAll(node, key, ...args) { writeLines(node, both(key, ...args)); }
// Cheers from phones: a spark for each along the sides, at most 12 a second; the applause card says how many.
function cheered() {
  const np = state.now_playing;
  if (!current || !np || np.id !== current.id) return;
  const now = Math.max(0, Math.floor(Number(np.cheers) || 0)), n = now - (current.cheers ?? now);
  current.cheers = now;
  if (scene !== "singing" || motionNow() !== "full") return;
  for (let i = 0; i < Math.min(n, 12); i++) {
    const s = document.createElement("i"), left = Math.random() < 0.5;
    s.style.left = `${left ? 1 + Math.random() * 8 : 91 + Math.random() * 8}vw`;
    s.style.animationDelay = `${i / 12}s`;  // spread over the second the poll covers
    s.onanimationend = () => s.remove();
    $("sparks").append(s);
  }
}
// Staff's words for the room: in the lobby and between songs, and along the top of one song, once, never over the words.
let msgSung = null, msgTimer = 0;
function renderMessage() {
  const m = state.message;
  const said = !m ? [] : m.kind === "text" ? [m.text] : m.kind === "break" ? both("tvBreak", Math.max(1, Math.ceil((Number(m.left) || 0) / 60))) : both("tvLastCall");
  for (const id of ["lobbyMsg", "interMsg", "songMsg"]) writeLines($(id), said);
  $("lobbyMsg").hidden = $("interMsg").hidden = !m;
  if (!m) { $("songMsg").hidden = true; return; }
  if (scene === "singing" && msgSung !== m.id) {
    msgSung = m.id; $("songMsg").hidden = false;
    clearTimeout(msgTimer); msgTimer = setTimeout(() => { $("songMsg").hidden = true; }, 12000);
  }
}
// "Next: NAME" in the bars: in two languages the label is long, so it gives way and the name stays whole.
function sayNext(node, name) {
  const label = `${both("tvBar").join(" / ")}:`;
  if (node.textContent === (name ? `${label} ${name}` : "")) return;
  const parts = [label, name].map(text => Object.assign(document.createElement("span"), { textContent: text }));
  node.replaceChildren(...(name ? [parts[0], " ", parts[1]] : []));
}
function renderLobby() {
  $("pub").textContent = $("sign").textContent = state.pub_name;  // the sign: the venue's name on the scenes around a song
  const closed = state.event?.open === false;  // requests closed: no code; once the line is empty, the night's end
  document.documentElement.classList.toggle("closed", closed);
  $("lobby").classList.toggle("ended", closed && !state.queue.length && !state.now_playing);
  $("free").dataset.say = !closed ? "tvFree" : state.event.sung > 0 ? "tvByeSung" : "tvClosed";
  $("free").dataset.arg = Math.max(0, Math.floor(Number(state.event?.sung) || 0));  // the night's songs, a real number
  applyVenueLook({ ...state.look, logo: logoNow() });
  useVoice(state); speak();  // tonight's words, when staff want the theme everywhere
  if (lookShown() !== lobbyLook || (kept() && kept() !== themeName)) cycleLobbyTheme();  // staff changed the look, or a special night began
  document.title = state.pub_name;
  qr($("joinQr"), state.join_url); qr($("danceQr"), state.join_url);
  $("danceCard").classList.toggle("big", state.show_code > 0);
  $("danceWho").hidden = !state.next_up; if (state.next_up) $("danceWho").textContent = both("tvThen", state.next_up.name)[0];
  $("joinUrl").textContent = state.join_url.replace(/^https?:\/\//, "").replace(/\/$/, "");
  const w = BOARD ? {} : state.wifi;  // a board can be on the guests' address, where the password is never sent
  $("wifi").hidden = !w.name;
  // a local address works on the venue's Wi-Fi only: the Wi-Fi first, numbered 1 and 2
  document.querySelector("#lobby .join").classList.toggle("steps", !!w.name && /^http:\/\/[\d.]+[:/]/.test(state.join_url));
  if (w.name) { qr($("wifiQr"), wifiCode(w)); $("wifiText").textContent = w.password ? `${w.name}
${both("tvPassword").join(" / ")}:
${w.password}` : w.name; }  // the label on its own line: the column stays narrow
  const rows = lineup(BOARD ? 8 : filler ? 3 : 5);  // music playing: room for its words; a board has room for eight
  const np = BOARD && state.now_playing;  // a board says who is singing: it shows no song of its own
  $("boardNow").hidden = !np;
  if (np) sayAll($("boardNow"), "tvNowSinging", np.name, np.title);
  $("lineup").replaceChildren(...rows);
  $("free").hidden = rows.length > 0 || !!state.now_playing || !!filler;  // the music's own line says it
  // nobody's song is ready yet: say so, so the room knows the screen isn't stuck
  const head = state.queue[0], none = !state.now_playing && head && state.queue.every(e => e.status === "making" || e.status === "waiting");
  $("prep").hidden = !none;
  if (none) {  // the wait is measured on this PC
    sayAll($("prepText"), "tvMaking", head.name, head.make_min || state.making_minutes || 6);  // a sentence: a line per language
    $("prepBar").style.width = `${head.status === "making" ? head.pct || 0 : 0}%`;
  }
  fitLobby();
}
// A full line-up never pushes the venue's name or the join code off the screen: what the room needs least goes first.
// The next singer and their wait always stay. The lobby is centred, so its top tells when it is too tall.
function fitLobby() {
  if (scene !== "lobby" || filler?.steps) return;
  const [, second, ...later] = $("lineup").children;
  const drop = [$("idleHint"), $("idleNext"), ...later.reverse(), $("idleNow"), second].filter(Boolean);
  drop.forEach(e => e.classList.remove("nofit"));
  for (const e of drop) {
    if (document.querySelector("#lobby .brand").getBoundingClientRect().top >= innerHeight * .05) break;  // --safe-y
    e.classList.add("nofit");
  }
}
// A name as big as the screen allows: from 16vh (`most`) down to 9vh (`least`) on one line, then wrapped between its words, and smaller
// still only for one word too long to fit. Never broken inside a word. Measured, so the scene must be showing.
function fitName(node, most = 16, least = 9) {
  node.style.whiteSpace = "nowrap";
  for (let vh = most; vh >= least; vh--) { node.style.fontSize = `${vh}vh`; if (node.scrollWidth <= node.clientWidth) return; }
  node.style.whiteSpace = "normal";
  for (let vh = least; vh > 4 && node.scrollWidth > node.clientWidth; vh--) node.style.fontSize = `${vh}vh`;
}
// The next names in the line, each with their song (the lobby and the card between two songs)
const lineup = n => state.queue.slice(0, n).map(e => {
  const li = document.createElement("li"), title = document.createElement("span");
  title.textContent = `– ${e.song.title}`;
  li.append(e.name, " ", title);
  if (e.status === "making" || e.status === "waiting") {
    const later = document.createElement("span"); later.className = "later"; later.textContent = `· ${both("tvBeingMade").join(" / ")}`; li.append(" ", later);
  }
  return li;
});
function renderBar() {
  if (!current) return;
  $("barSinger").textContent = current.name;
  $("barSong").textContent = [current.title, current.artist].filter(Boolean).join(" – ");  // title first, as on the call-up
  const nxt = state.next_up?.id === current.id ? null : state.next_up;
  sayNext($("barNext"), nxt?.name); sayNext($("vidNext"), nxt?.name);
  qr($("barQr"), state.join_url);
  qr($("upQr"), state.join_url);
  qr($("vidQr"), state.join_url);  // a wished video: the code stays up, bigger while staff ask for it
  $("vidCard").classList.toggle("big", state.show_code > 0);
  $("vidSinger").textContent = current.name; $("vidSong").textContent = $("barSong").textContent;
  $("upThen").hidden = !nxt;
  if (nxt) { sayAll($("upThen"), "tvThen", nxt.name); sayAll($("clapNext"), "tvNextWith", nxt.name, nxt.song.title); } else $("clapNext").replaceChildren();
  $("upPaused").hidden = !state.paused;
}

async function poll() {
  if (polling) return;
  polling = true;
  const asked = performance.now();
  try {
  const headers = BOARD ? {} : { "X-Player": PLAYER, "X-Sound": unlocked ? "on" : "off", "X-Hidden": document.hidden ? "1" : "0", "X-Draw": drawReport() };  // a board is no player
  if (scene === "singing" && current && startedAt) headers["X-Playhead"] = `${Math.max(0, songTime()).toFixed(1)} ${current.id}`;  // staff see how far the song is
  const response = await fetch("/api/state", { headers, signal: timeout(5000) });
  if (!response.ok) throw new Error("State unavailable");
  const shown = current && state?.look;
  state = await response.json(); stateAt = asked;
  if (shown) state.look = shown;  // a new venue look waits until the song is over: what staff try out never changes it
  // staff pressed "Show the join code": the next card between songs is longer. In the lobby its big code is the answer.
  if (state.show_code > shownCode) codeAsked = scene !== "lobby";
  shownCode = state.show_code;
  $("connection").hidden = $("reconnecting").hidden = true; poll.fails = 0; poll.lostAt = 0;
  master.gain.setTargetAtTime(state.volume, ctx.currentTime, 0.05);
  vocGain.gain.setTargetAtTime(state.help_vocals ?? 0.25, ctx.currentTime, 0.05);
  if (unlocked) {
    if (state.paused && scene === "singing" && ctx.state === "running") ctx.suspend();
    if (!state.paused && ctx.state === "suspended") ctx.resume();
  }
  if (videoReady) {
    player.setVolume(videoVolume());
    if (state.paused !== videoPaused) { videoPaused = state.paused; videoPaused ? player.pauseVideo() : player.playVideo(); }
  }
  const np = state.now_playing;
  if (current && np?.id === current.id && current.name !== np.name) {
    current.name = np.name;
    for (const id of ["upWho", "tSinger", "outroWho"]) $(id).textContent = current.name;
    if (scene === "upnext") fitName($("upWho"));
  }
  renderLobby(); renderBar(); renderNight(); renderMessage(); cheered(); followMotion();
  reloadIfUpdated(state.version, scene === "lobby" && !busy && !current);  // updated: the new files, between songs
  if (scene === "singing") applyLook();  // staff changed the look mid-song
  // only a state fetched after this song started can say it was skipped (an older response predates /api/next)
  const skipped = current && asked > current.since && ["upnext", "singing", "video", "recovering"].includes(scene) && (!state.now_playing || state.now_playing.id !== current.id);
  if (skipped) return abort();
  if (current && np && np.id === current.id && np.restarts !== current.restarts) { current.restarts = np.restarts; restartSong(); }
  if (scene === "singing" && song && np?.id === current?.id) retune(np.tuned);
  if (unlocked && state.synctest && scene === "lobby" && !busy) startSyncTest();
  if (!state.synctest && scene === "synctest") stopSyncTest();
  if (scene === "lobby" && !busy && unlocked && !state.idle?.first && (state.queue.length || state.now_playing)) next();  // first: a dance song before the next singer
  idleMusic(); gapMusic();
  } catch (e) {  // a song goes on from what it has: a note; the lobby would show a dead code: say so on the whole screen
    if (++poll.fails >= 2 && ["lobby", "interlude", "applause"].includes(scene)) $("reconnecting").hidden = false;
    poll.lostAt ||= stateAt || performance.now();  // since the last answer: a counting clock, so the screen is not frozen
    sayAll($("lostFor"), "tvTrying", clockText(Math.floor((performance.now() - poll.lostAt) / 1000)));
    $("connection").hidden = !$("reconnecting").hidden;  // said once, not twice
  }
  finally { polling = false; }
}

async function next() {
  if (busy) return;
  busy = true;
  try {
    const { entry, error } = await post("/api/next");
    if (error === "forbidden") {  // only the laptop itself may run the queue, so a guest's phone can't
      notice("tvLocal", `http://localhost:${location.port || 80}/tv`);
    } else if (error === "other_player") {  // e.g. this is the PC's browser while the laptop at the TV is playing
      notice("tvTaken");
    } else if (unlocked) $("start").hidden = true;  // allowed again (e.g. the server was updated): clear the message
    if (entry) perform(entry); else { current = null; show("lobby"); }
  } catch (e) { show("lobby"); }
  finally { busy = false; }
}

function abort() {
  run++; stopAudio(); stopVideo(""); current = null; song = null; show("lobby"); cycleLobbyTheme(); next();
}
// Staff pressed Start again: the same song from the top, title card and all. Still counting in: it starts there anyway.
function restartSong() {
  if (scene === "singing" && song) { startSong(song); look = null; applyLook(); }
  else if (scene === "video" && videoReady) { player.seekTo(0, true); player.playVideo(); }
}

async function perform(entry) {
  const my = ++run, alive = () => my === run;
  try { await performSong(entry, alive); }
  catch (e) {
    console.error(e);
    if (!alive()) return;
    stopAudio(); stopVideo("");
    await finish(entry, alive, String(e));
    if (alive()) { current = null; song = null; show("lobby"); next(); }
  }
}

async function finish(entry, alive, error = "") {
  // Retrying the SAME id is safe even when the server accepted a request whose response was lost.
  let delay = 500;
  while (alive()) {
    try {
      const result = await post("/api/done", { id: entry.id, ...(error ? { error } : {}) });
      if (result.error === "other_player") return;  // another screen has the queue now: it plays this singer
      if (result.error) throw new Error(result.error);
      return;
    } catch {
      show("recovering");
      await sleep(delay); delay = Math.min(5000, delay * 2);
    }
  }
}

async function performSong(entry, alive) {
  current = { ...entry, since: performance.now() };
  fadeOutFiller();
  $("upWho").textContent = entry.name;
  $("upSong").textContent = [entry.title, entry.artist].filter(Boolean).join(" – ");
  $("upCount").style.setProperty("--f", 1);  // a full ring, before the scene shows
  renderBar();
  show("upnext"); fitName($("upWho"));
  let loadError = "", offline = false;
  // no song_id: a guest's wish that isn't made yet, played as a YouTube karaoke video instead. by_video: made, but its words
  // are poorly timed; the video goes first, and the made song is there if it won't play.
  // A song that answers 404 or won't decode is broken; one that couldn't be fetched at all is the link to the PC.
  current.key = entry.tuned || 0;
  const loading = entry.song_id ? loadSong(entry.song_id, current.key).catch(e => {
    console.error(e); loadError = String(e);
    offline = ["TypeError", "AbortError", "TimeoutError"].includes(e.name) || e.message === "Song loading timed out";
    return null;
  }) : null;
  // a video is loaded while the singer is called too: it starts at once, and one that won't play is passed over unseen
  let startVideo;
  const video = loading && !entry.by_video ? null : playVideo(entry.yt || [], alive, new Promise(go => { startVideo = go; })).catch(String);
  const total = state ? state.upnext_seconds : 15;
  for (let s = total; s > 0; s--) {
    $("upCount").textContent = s; $("upCount").style.setProperty("--f", (s - 1) / total);  // the ring empties over this second
    if (s === 1) { gapOver = true; gapMusic(); }  // the song starts out of a silence
    await sleep(1000);
    while (alive() && state && state.paused) await sleep(300);
    if (!alive()) return;
  }
  let played = false;
  if (video) {
    startVideo();
    const error = await video;
    if (!alive()) return;
    played = !error;
    if (!loading) loadError = error;
  }
  const bufs = !played && loading && await loading;
  if (!alive()) return;
  if (offline && !played) {  // the same singer goes again once the link is back: the server still has them on stage
    current = null; show("lobby"); return;
  }
  if (loadError && !played) {  // a broken song folder or video must not block the night: say so, drop it and move on
    await finish(entry, alive, loadError);
    if (!alive()) return;
    $("oopsWho").textContent = current.name;
    show("oops");
    await sleep(8000);  // two languages to read from the back of the room
    if (!alive()) return;
    current = null; show("lobby"); return next();
  }
  if (bufs) await sing(entry, bufs, alive);
  if (!alive()) return;
  await finish(entry, alive);
  if (!alive()) return;
  $("clapWho").textContent = current.name;
  const cheers = current?.cheers || 0;  // the real number from the room, never a score
  $("clapCheers").hidden = !cheers;
  if (cheers) sayAll($("clapCheers"), "tvCheers", cheers);
  renderBar();  // who is next, from the newest state
  show("applause"); fitName($("clapWho")); applaud();
  cycleLobbyTheme();  // the venue's backdrop is back for the applause
  await sleep(4000);
  if (!alive()) return;
  current = null; song = null;
  await interlude(alive);
  if (!alive()) return;
  show("lobby");
  next();
}

// Between two songs, when someone is waiting: the join code at half the screen and who is next (interlude_seconds,
// 0 = none). After staff pressed "Show the join code": 20 s with a bigger code, whatever the setting.
let codeAsked = false, shownCode = 0;
async function interlude(alive) {
  const asked = codeAsked, seconds = asked ? 20 : state?.interlude_seconds || 0;
  codeAsked = false;  // one card per press, shown now or never: not kept for a song much later
  if (!seconds || !state?.queue.length || state.event?.open === false) return;  // requests closed: no code to show
  qr($("interQr"), state.join_url);
  $("interNext").replaceChildren(...lineup(3));
  $("interlude").classList.toggle("big", asked);
  show("interlude");
  for (const end = performance.now() + seconds * 1000; alive() && performance.now() < end;) {  // a line fills up to the call-up
    $("interBar").style.width = `${Math.min(100, 100 - 100 * (end - performance.now()) / (seconds * 1000))}%`;
    await sleep(250);
  }
}

// YouTube's player: loaded only the first time a wish is played, so the TV works without internet otherwise.
let ytApi = null, player = null, videoEnded = null, videoPaused = false, videoReady = false, videoWatch = null;
const loadYt = () => ytApi ||= timed(new Promise((ok, fail) => {
  window.onYouTubeIframeAPIReady = ok;
  const s = document.createElement("script");
  s.src = "https://www.youtube.com/iframe_api";
  s.onerror = () => { ytApi = null; s.remove(); fail(new Error("YouTube not reachable")); };
  document.head.append(s);
}), 20000, "YouTube API timed out").catch(e => { ytApi = null; throw e; });
const videoVolume = () => Math.min(100, Math.round((state?.volume ?? 1) * 100));  // YouTube's player goes no higher
function stopVideo(why) {
  clearInterval(videoWatch); videoWatch = null;
  videoReady = false;
  const old = player; player = null;
  if (old) old.destroy();
  $("ytHolder").replaceChildren();
  if (videoEnded) { videoEnded(why); videoEnded = null; }
}
// Loads the first video that works (some don't allow playing outside YouTube) and plays it once `start` resolves: the call-up
// is over. Resolves "" when it ends, else the error.
async function playVideo(ids, alive, start) {
  let error = "no karaoke video found on YouTube", started = false, begin = () => {};
  start.then(() => { started = true; if (alive() && player) { show("video"); begin(); } });
  for (const id of ids) {
    if (!alive()) return "";
    try { await loadYt(); } catch (e) { return String(e); }
    if (!alive()) return "";
    if (started) show("video");
    $("ytHolder").replaceChildren(document.createElement("div"));
    videoPaused = false;
    videoReady = false;
    error = await new Promise(done => {
      videoEnded = done;
      let advanced = Date.now(), lastTime = -1, loaded = false;
      begin = () => {  // the call-up is over and the video is there, whichever comes last
        if (!started || !loaded || !alive()) return;
        advanced = Date.now(); videoReady = true; videoPaused = !!state?.paused;
        player.setVolume(videoVolume());
        if (!videoPaused) player.playVideo();
      };
      videoWatch = setInterval(() => {
        if (!started && loaded) { advanced = Date.now(); return; }  // it waits for the singer
        const now = videoReady ? player.getCurrentTime() : -1;
        if ((videoReady && state?.paused) || now > lastTime + 0.01) { advanced = Date.now(); lastTime = now; }
        const length = videoReady ? player.getDuration() : 0;
        $("vidProgress").style.width = length > 0 && now > 0 ? `${Math.min(100, 100 * now / length)}%` : "0";
        if (Date.now() - advanced > 30000) stopVideo("YouTube playback stalled");
      }, 1000);
      player = new YT.Player($("ytHolder").firstChild, { videoId: id, playerVars: { controls: 0, rel: 0, playsinline: 1, origin: location.origin }, events: {
        onReady: e => {
          if (alive() && e.target === player) { loaded = true; begin(); }
        },
        onStateChange: e => {
          if (e.target !== player) return;
          if (e.data === YT.PlayerState.PLAYING) player.unloadModule?.("captions");  // YouTube writes "[Music]" over many karaoke videos by itself; cc_load_policy: 0 doesn't stop it
          if (e.data === YT.PlayerState.ENDED) stopVideo("");
        },
        onError: e => { if (e.target === player) stopVideo(`YouTube error ${e.data} on video ${id}`); },
      } });
    });
    if (!error) return "";
  }
  return error;
}

async function sing(entry, bufs, alive) {
  // the song's own theme starts with the song: the call-up before it and the applause after it are the venue's
  const forced = state?.display?.theme, scenes = nightScenes(), keep = kept();  // staff can set one theme for the whole night
  const fixed = forced && forced !== "auto" && forced !== "venue";
  let name = keep || (fixed ? forced : scenes ? another(scenes, themeName) : entry.theme || "cover");
  if (!keep && !fixed && varietyNow() !== "off" && name === lastSongTheme)  // changing by itself: never the same backdrop twice running
    name = another(Object.keys(THEMES).filter(n => !LOOK_THEMES.halloween.includes(n)), lastSongTheme);
  lastSongTheme = name;
  if (name === keep && name === themeName) themeRequest++;  // it just goes on
  else await setTheme(name, keep ? null : `/library/${encodeURIComponent(entry.song_id)}/cover.jpg`, entry.song_id);
  if (!alive()) return;
  song = bufs; lyrics = bufs.lyrics; planVariety(); look = null; applyLook();
  coverOf(`/library/${encodeURIComponent(entry.song_id)}/cover.jpg`);
  $("tTitle").textContent = entry.title; $("tArtist").textContent = entry.artist; $("tSinger").textContent = current.name;
  $("outroWho").textContent = current.name;
  titleUntil = Math.max(0, Math.min(5, (lyrics[0] ? lyrics[0].start : 5) - 0.5));
  $("title").classList.remove("gone");
  show("singing");
  startSong(bufs);
  while (alive() && songTime() < bufs.inst.duration - 0.05) await sleep(200);
  if (alive()) stopAudio();
}

// ---------------------------------------------------------------- main loop

// Around the song (lobby, call-up, applause, good night) the venue's own look: one of its backdrops, another each minute unless staff keep one.
let lobbyTheme = 0, lobbyLook;
function cycleLobbyTheme() {
  if (scene === "singing" || scene === "video") return;  // the song's own theme, until the applause
  lobbyLook = lookShown();
  const next = kept() || another(LOOK_THEMES[lobbyLook] || LOOK_THEMES.stage, themeName);
  if (next === themeName) themeRequest++;  // cancel a song backdrop that was still loading when it was skipped
  return next === themeName || setTheme(next, null, `lobby-${lobbyTheme++}`);
}

function frame() {
  requestAnimationFrame(frame);  // scheduled first: one bad lyrics file must not freeze the screen for the night
  measureBeat(); measureBands();
  if (scene === "singing" && lyrics && look) {
    try { updateLyrics(lyricTime()); } catch (e) { console.error(e); }
    const length = DEMO ? DEMO_LENGTH : song?.inst.duration;
    if (length) {  // progress and the time left, written only when the second changes
      const at = songTime(), left = Math.max(0, Math.ceil(length - at)), said = `\u2212${clockText(left)}`;  // no language: one number
      $("barProgress").style.width = `${Math.min(100, 100 * at / length)}%`;
      if ($("barLeft").textContent !== said) $("barLeft").textContent = said;
    }
  }
  if (scene === "synctest") drawSyncTest();
  if (scene === "lobby") try { idleLyrics(); dance(); } catch (e) { console.error(e); }
}

// A browser without AAC (e.g. VS Code's built-in browser) would take every song off the queue and then drop it.
const CAN_PLAY = !!new Audio().canPlayType('audio/mp4; codecs="mp4a.40.2"');

// The browser decides when sound may start: at once in the kiosk (autoplay flag), otherwise after a click, and the
// sound device can take a second to wake up. So the screen unlocks when the audio actually runs, whenever that is.
// It stays unlocked after that: a staff pause suspends the audio on purpose.
function audioStarted() {
  if (BOARD || ctx.state !== "running" || unlocked) return;  // a board never unlocks, even where sound starts by itself
  unlocked = true;
  $("start").hidden = true;
  navigator.wakeLock?.request("screen").catch(() => {});
  if (!DEMO) poll();  // a demo has no queue to run: its bar and its song are its own
}
ctx.addEventListener("statechange", audioStarted);

// The full-screen notice (#start): what the TV needs, or what is wrong, in the venue's languages.
function notice(key, arg) {
  const n = $("start");
  n.dataset.say = key; n.dataset.arg = arg || "";
  n.hidden = false; speak();
}

function unlock() {
  if (BOARD) return;  // never unlocked, so it never calls a singer, plays music or runs the sync test
  if (!CAN_PLAY) {
    notice("tvBrowser");
    return;
  }
  ctx.resume().then(audioStarted, () => {});  // without a click this never settles: the welcome screen carries on
  audioStarted();
  setTimeout(() => { if (!unlocked) $("start").hidden = false; }, 1500);  // still no sound: ask for a click
}
["click", "keydown"].forEach(ev => addEventListener(ev, () => { if (!unlocked) unlock(); }));

// "Good night" after closing: a thank-you for a minute, then black while songs are made, then a 60 s warning before
// the PC switches off. Any key or click on the TV during the warning keeps it on.
function renderNight() {
  const n = state?.night, warn = n?.off_in != null;
  $("night").hidden = !n;
  if (!n) return;
  $("nightBye").hidden = !(warn || n.since < 60);
  $("nightOff").hidden = !warn;
  if (warn) { $("nightOff").dataset.arg = n.off_in; speak(); }
}
["click", "keydown"].forEach(ev => addEventListener(ev, () => {
  if (state?.night?.off_in != null) post("/api/goodnight/cancel", {}).then(poll, () => {});
}));

function startDemo(name) {
  // each word: when it's sung and for how long; "Nacht" and "again" are held notes. The song has what real ones have:
  // a hook that comes back, an instrumental gap over 10 s, and one line long enough to wrap.
  const line = (start, text, hold = {}) => {
    let t = start;
    const words = text.split(" ").map(w => { const len = hold[w] || 0.4; const word = { w, t, e: t + len }; t += len + 0.12; return word; });
    return { start, end: t, text, words };
  };
  const hook = "Hold on to the night";
  lyrics = [line(2, "Sing it loud for the whole room"), line(5.6, "Every word lights up in time"), line(9.2, "Atemlos durch die Nacht", { Nacht: 2.2 }),
            line(13.6, hook), line(28, "After the gap the dots count in"),
            line(32, "This line is long on purpose so that it has to wrap onto two lines on a narrow screen"),
            line(42.4, hook), line(45.6, "And round we go again", { again: 1.6 })];
  current = { name: "Anna", artist: "Demo Artist", title: `Theme: ${name}` };
  planVariety();
  $("barSinger").textContent = "Anna"; $("barSong").textContent = `Theme: ${name} – Demo Artist`; sayNext($("barNext"), "Ben");
  titleUntil = 0; $("reconnecting").hidden = true; $("outroWho").textContent = "Anna";
  setTheme(name, null, "demo").then(() => { look = null; applyLook(); });
  coverOf(null);
  show("singing");
  requestAnimationFrame(frame);
  const follow = async () => {  // the staff's settings, and the join code as during a real song
    try { state = await (await fetch("/api/state")).json(); applyLook(); followMotion(); qr($("barQr"), state.join_url); } catch (e) {}
  };
  follow(); setInterval(follow, 2000);
}

(async function startTv() {
  speak();  // in English until the first answer says the venue's languages
  if (DEMO) return startDemo(DEMO);
  show("lobby");
  cycleLobbyTheme();
  setInterval(cycleLobbyTheme, 60000);
  unlock();
  requestAnimationFrame(frame);
  if (BOARD) navigator.wakeLock?.request("screen").catch(() => {});
  await poll();
  setInterval(poll, 1000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden && (unlocked || BOARD)) navigator.wakeLock?.request("screen").catch(() => {}); });
})();
