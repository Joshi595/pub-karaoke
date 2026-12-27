const SHELVES = ["ready", "here", "top", "classics", "irish", "german", "schlager", "80s", "rock", "country", "duets"];
const $ = id => document.getElementById(id);
const store = {
  get(k) { try { return localStorage.getItem(k); } catch { return null; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch {} },
};
const param = new URLSearchParams(location.search).get("lang");
// The language asked for (?lang=, the last one picked, the phone's own) when the venue offers it, else the venue's first.
const pickLang = offered => [param, store.get("lang"), (navigator.language || "").slice(0, 2)].find(l => offered.includes(l)) || offered[0];
let lang = pickLang(Object.keys(WORDS.names));
let device = store.get("device");
if (!device) { device = Math.random().toString(36).slice(2) + Date.now().toString(36); store.set("device", device); }
let name = store.get("name") || "", nameRevision = 0;
function rememberName(value) {
  if (name === value) return;
  name = value; nameRevision++;
  store.set("name", name);
}
let guestToken = store.get("guest_token") || "", guestPending = null;
async function ensureGuest() {
  if (!guestPending) guestPending = (async () => {
    const r = await fetch("/api/guest", { method: "POST", headers: { "X-Guest-Token": guestToken }, signal: timeout(10000) });
    if (!r.ok) throw "busy";
    const data = await r.json();
    guestToken = data.token; store.set("guest_token", guestToken);
    $("recoveryCode").value = guestToken;
  })().finally(() => { guestPending = null; });
  return guestPending;
}
let state = null, pendingSong = null, adding = null;  // adding: the song on its way to the PC; its row says so
// What the list shows: a shelf, an artist's songs, or search results for what's typed.
let view = { kind: "shelf", shelf: "ready", page: 0 }, rows = [], artists = [], hasMore = false, seq = 0, loaded = false;
let listFailed = false, failedPolls = 0, lastGood = null;  // a list that didn't load; polls missed in a row; the last answer
let seenNotes = [];  // notes already read on this phone: each is said once
try { const s = JSON.parse(store.get("seen_notes")); if (Array.isArray(s)) seenNotes = s; } catch {}

const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const t = () => voiced(WORDS.for("guest", lang), lang);  // in tonight's voice, when staff want the theme everywhere (look.js)

function toast(msg, bad) {
  const box = $("toast");
  box.replaceChildren(el("span", null, msg)); box.classList.toggle("bad", !!bad); box.classList.add("show");
  clearTimeout(toast.timer);
  if (bad) {  // a problem stays until it's been read and closed
    const x = el("button", null, "✕");
    x.type = "button"; x.setAttribute("aria-label", t().close); x.onclick = () => box.classList.remove("show");
    box.append(x);
  } else toast.timer = setTimeout(() => box.classList.remove("show"), Math.min(9000, 2500 + 60 * msg.length));  // longer words, longer
}
// A name inside a sentence goes in <bdi>, so a name in another script can't reorder the words around it.
function withName(say, name) { const [a, b] = say("\u0001").split("\u0001"); return [a, el("bdi", null, name), b]; }
function errorText(code) {
  const e = t().err[code] || (typeof code === "string" && code !== "network" ? t().err.generic : t().err.network);
  return typeof e === "function" ? e(state ? state.songs_per_singer : 2) : e;
}
async function api(method, url, body, ms = 20000, renew = true) {
  const needsGuest = method === "POST" && /^\/api\/(queue|wish|name|cheer)$/.test(url);
  if (needsGuest && !guestToken) await ensureGuest();
  let r;
  try { r = await fetch(url, { method, headers: { "Content-Type": "application/json", "X-Guest-Token": guestToken },
    signal: timeout(ms), body: body ? JSON.stringify(body) : undefined }); }
  catch { throw "network"; }
  const data = await r.json().catch(() => ({}));
  if (needsGuest && renew && data.error === "guest_required") {
    await ensureGuest();
    return api(method, url, body, ms, false);
  }
  if (!r.ok) throw data.error || (r.status >= 500 ? "busy" : "network");
  return data;
}

function applyLang() {
  document.documentElement.lang = lang;
  document.querySelectorAll("[data-t]").forEach(n => { n.textContent = t()[n.dataset.t]; });
  document.querySelectorAll("[data-tp]").forEach(n => { n.placeholder = t()[n.dataset.tp]; n.setAttribute("aria-label", t()[n.dataset.tp]); });
  document.querySelectorAll("[data-tl]").forEach(n => n.setAttribute("aria-label", t()[n.dataset.tl]));
  document.querySelectorAll(".lang button").forEach(b => b.setAttribute("aria-pressed", b.dataset.lang === lang));
  renderChips(); renderList(); renderState();
}

// ---------------------------------------------------------------- finding a song

// Bold the letters that match what was typed. Folding keeps one character per character, so positions line up.
const fold1 = s => Array.from(s, c => c.normalize("NFD")[0].toLowerCase());
function marked(text, q) {
  const chars = Array.from(text), f = fold1(text).join(""), hit = chars.map(() => false);
  fold1(q || "").join("").split(/[^\p{L}\p{N}]+/u).filter(Boolean).forEach(tk => {
    for (let i = f.indexOf(tk); i >= 0; i = f.indexOf(tk, i + tk.length)) for (let k = i; k < i + tk.length; k++) hit[k] = true;
  });
  const out = [];
  chars.forEach((c, i) => {
    if (hit[i] && !hit[i - 1]) out.push(el("mark"));
    if (hit[i]) out[out.length - 1].textContent += c;
    else if (typeof out[out.length - 1] === "string") out[out.length - 1] += c;
    else out.push(c);
  });
  return out;
}

function renderChips() {
  const box = $("chips");
  box.hidden = view.kind === "search";
  const shown = SHELVES.filter(s => !state || state.shelves.includes(s));  // the lists staff chose for this venue
  const chips = view.kind === "artist" ? [el("button", "chip", `‹ ${t().back}`)] : shown.map(s => el("button", "chip", t().shelf[s]));
  chips.forEach((b, i) => {
    b.type = "button";
    if (view.kind === "artist") { b.onclick = () => history.state?.artist ? history.back() : leaveArtist(); return; }
    b.setAttribute("aria-pressed", view.kind === "shelf" && view.shelf === shown[i]);
    b.onclick = () => openShelf(shown[i]);
  });
  box.replaceChildren(...chips);
}

function songRow(s, q) {
  const mine = state?.queue.some(e => e.mine && e.song.title === s.title && e.song.artist === s.artist);
  const b = el("button", "row");
  b.type = "button"; b.disabled = mine || state?.event?.open === false; b.translate = false;
  const info = el("span", "info"), title = el("span", "t"), by = el("span", "a");
  title.append(...marked(s.title, q));
  by.append(...marked(s.artist, q), s.year ? `, ${s.year}` : "");
  info.append(title, by);
  if (s.lyric) info.append(el("span", "lyr", `♪ “${s.lyric}”`));
  const busy = !!adding && !adding.wish && adding.id === s.id;
  if (busy) b.disabled = true;
  const badges = el("span", "badges"), status = busy ? "adding" : mine ? "mine" : asVideo(s) ? "video" : s.status;
  badges.append(el("span", `badge ${status}`, status === "make" ? t().badgeMake(state?.making_minutes || 6) : t().badge[status]));
  if (s.duo) badges.append(el("span", "badge duet", t().badge.duet));
  b.append(info, badges);
  b.onclick = () => pick(s);
  const li = el("li"); li.append(b);
  return li;
}

function artistRow(a) {
  const b = el("button", "row artist");
  b.type = "button"; b.translate = false;
  const info = el("span", "info");
  info.append(el("span", "t"), el("span", "a", t().songCount(a.count)));
  info.firstChild.append(...marked(a.artist, view.q));
  b.append(info, el("span", "chev", "›"));
  b.onclick = () => openArtist(a.artist);
  const li = el("li"); li.append(b);
  return li;
}

function renderList() {
  const q = view.kind === "search" ? view.q : "";
  // the best songs first, then up to two artists ("Queen · 91 songs"), then the rest of the songs
  $("songs").replaceChildren(...rows.slice(0, 3).map(s => songRow(s, q)), ...artists.slice(0, 2).map(artistRow), ...rows.slice(3).map(s => songRow(s, q)));
  $("more").hidden = !hasMore;
  const hint = $("hint");
  hint.classList.toggle("heading", view.kind === "artist");
  if (view.kind === "search") hint.textContent = listFailed ? t().listFailed : rows.length || artists.length ? t().found(rows.length) : t().none;
  else if (view.kind === "artist") hint.textContent = view.artist;
  else hint.textContent = rows.length ? "" : listFailed ? t().listFailed : !loaded ? t().loading : (t().shelfEmpty[view.shelf] || t().shelfNone);
  $("retry").hidden = !(listFailed && view.kind !== "artist");  // a list that didn't load says so, never "no songs"
  const ask = view.kind === "search" && !listFailed;  // under the songs found too: the right one may not be among them
  $("askFor").hidden = !ask;
  if (ask) $("askFor").textContent = t().askFor(view.q);
}

function loading(on) {
  if (on) $("songs").setAttribute("aria-busy", "true"); else $("songs").removeAttribute("aria-busy");
  $("more").disabled = on;
}
async function openShelf(shelf, page = 0) {
  const my = ++seq;
  view = { kind: "shelf", shelf, page };
  loading(true);
  try {
    const got = (await api("GET", `/api/browse?shelf=${encodeURIComponent(shelf)}&page=${page}`)).songs;
    if (my !== seq) return;
    rows = page ? rows.concat(got) : got; artists = []; hasMore = got.length === 30; listFailed = false;
  } catch (code) {
    if (my !== seq) return;
    if (page) toast(errorText(code), true); else { rows = []; artists = []; hasMore = false; listFailed = true; }
  }
  loading(false); loaded = true;
  renderChips(); renderList();
}
let artistFrom = null;  // the list that opened an artist's songs: the back button and "‹ Back" return to it
function leaveArtist() {
  const from = artistFrom || { kind: "shelf", shelf: "ready" };
  if (from.kind === "search") { $("q").value = from.q; search(); } else openShelf(from.shelf || "ready");
}
// ponytail: leaving an artist by a chip or a search leaves its history entry, so one back press then does nothing
addEventListener("popstate", () => { if (view.kind === "artist") leaveArtist(); });
async function openArtist(artist) {
  if (view.kind !== "artist") { artistFrom = view; history.pushState({ artist }, ""); }
  const my = ++seq;
  view = { kind: "artist", artist };
  $("q").value = "";
  loading(true);
  try {
    const got = (await api("GET", `/api/browse?artist=${encodeURIComponent(artist)}`)).songs;
    if (my !== seq) return;
    rows = got; artists = []; hasMore = false;
  } catch (code) { if (my !== seq) return; toast(errorText(code), true); }
  loading(false);
  renderChips(); renderList();
  window.scrollTo({ top: $("q").getBoundingClientRect().top + scrollY - 8 });
}
async function search() {
  const q = $("q").value.trim();
  if (!q) return openShelf(view.kind === "shelf" ? view.shelf : "ready");
  const my = ++seq;
  loading(false);  // a search answers fast: no dimming on every keystroke
  try {
    const got = await api("GET", `/api/search?q=${encodeURIComponent(q)}`);
    if (my !== seq) return;  // an older search answered late: the newer one wins
    view = { kind: "search", q }; rows = got.songs; artists = got.artists; hasMore = false; listFailed = false;
  } catch {
    if (my !== seq) return;
    view = { kind: "search", q }; rows = []; artists = []; hasMore = false; listFailed = true;  // never the old results
  }
  renderChips(); renderList();
}
let typing;
$("q").addEventListener("input", () => { clearTimeout(typing); typing = setTimeout(search, 150); });
// a phone's keyboard covers half the screen: the box goes to the top so its results show above the keyboard
$("q").addEventListener("focus", () => { if (matchMedia("(max-width: 599px)").matches) $("q").scrollIntoView({ block: "start" }); });
$("q").addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); $("q").blur(); } });
$("more").onclick = () => openShelf(view.shelf, view.page + 1);
const retryList = () => { if (listFailed && !$("songs").hasAttribute("aria-busy")) view.kind === "search" ? search() : openShelf(view.shelf); };
$("retry").onclick = retryList;
addEventListener("online", retryList);  // and with the next good poll
$("askFor").onclick = () => lookFor(view.q.slice(0, 120));

// ---------------------------------------------------------------- your songs and the stage

function renderState() {
  if (!state) return;
  document.title = state.pub_name;
  $("pub").textContent = state.pub_name;
  applyVenueLook(state.look);
  const before = voice;
  useVoice(state);
  langButtons(state.ui_languages, chooseLang);
  if (!state.ui_languages.includes(lang)) lang = pickLang(state.ui_languages);  // staff changed the venue's languages
  if (voice !== before || document.documentElement.lang !== lang) return applyLang();  // every text again (applyLang comes back here)
  themeBanner($("banner"), state.display.theme === "venue" && (state.look.night || state.look.look));  // tonight's theme, as on the TV
  if (String(state.shelves) !== renderState.shelves) { renderState.shelves = String(state.shelves); renderChips(); }
  const stage = $("stage");
  const np = state.now_playing;
  if (np) {
    const [a, who, b] = t().stageOn(np.name, np.title);
    const strong = el("strong"); strong.append(el("bdi", null, who));
    stage.replaceChildren(a, strong, b + t().waiting(state.queue.length));
  } else {
    stage.textContent = state.queue.length ? t().waiting(state.queue.length).trim() : t().stageFree;
  }
  // a cheer for someone else's song, once they're singing, when staff allow it
  const cheer = !!(np && !np.mine && state.cheers && np.phase !== "callup");
  $("cheer").hidden = !cheer;
  if (cheer) $("cheer").setAttribute("aria-label", t().cheerFor(np.name));
  $("singAlong").hidden = !np || np.status === "video" || np.phase === "video";
  // the music between singers: it's made, so it can be sung at once
  const idle = !np && state.event?.open !== false && state.idle?.song;
  $("playing").hidden = !idle;
  if (idle) {
    $("playingText").textContent = t().playingNow(idle.title);
    $("singThis").setAttribute("aria-label", `${t().singThis}: ${idle.title}`);
    $("singThis").onclick = () => pick({ id: idle.catalog_id, title: idle.title, artist: idle.artist, status: "ready" });
  }
  $("me").hidden = !name;
  $("meText").replaceChildren(...(name ? withName(t().singingAs, name) : []));
  const closed = state.event?.open === false;
  $("eventClosed").hidden = !closed;
  document.body.classList.toggle("closed", closed);
  const wishText = document.querySelector("#wishText"); wishText.textContent = noMaker() ? t().wishTextVideo : t().wishText;
  for (const n of [$("askFor"), ...$("wishForm").elements]) n.disabled = closed;

  // Why a song of yours left the line, until it's read: staff took it off, or the TV couldn't play it.
  const notes = (state.notes || []).filter(n => !seenNotes.includes(n.id) && t().note[n.why]);
  const noteKey = lang + notes.map(n => n.id).join();
  if (noteKey !== renderState.notes) {
    renderState.notes = noteKey;
    $("notes").replaceChildren(...notes.map(n => {
      const p = el("p", `note ${n.why}`), ok = el("button", "ghost", t().noteOk);
      p.append(el("span", "text", t().note[n.why](n.title)));
      ok.type = "button"; ok.setAttribute("aria-label", `${t().noteOk}: ${n.title}`);
      ok.onclick = () => { seenNotes = seenNotes.concat(n.id).slice(-50); store.set("seen_notes", JSON.stringify(seenNotes)); renderState(); };
      if (n.why === "failed") {  // you keep your place: straight to another song
        const other = el("button", "ghost", t().pickOther); other.type = "button";
        other.onclick = () => { ok.onclick(); $("q").focus(); $("q").scrollIntoView({ block: "start" }); };
        p.append(other);
      }
      p.append(ok);
      return p;
    }));
  }

  // "You're next" only when it's true: the next song that can play is this one (state.next_up skips songs not made yet).
  const isNext = e => state.next_up?.id === e.id;
  const away = state.away.filter(e => e.mine);  // set aside by staff: not called until a tap on "I'm here"
  const key = JSON.stringify([lang, t().next, np?.mine && [np.id, np.name, np.title, np.artist], state.next_up?.id, away,
    state.queue.map((e, i) => e.mine && [e.id, e.name, i, e.status, e.pct, e.make_min, e.wait, e.song, e.key]), state.can_key]);
  if (key !== renderState.tickets && !$("ticketList").querySelector("[data-armed]")) {
    renderState.tickets = key;
    const tickets = [];
    if (np && np.mine) tickets.push(ticket(np, t().now, t().onNow, true));
    state.queue.forEach((e, i) => {
      if (!e.mine) return;
      const unmade = e.status === "making" || e.status === "waiting";
      const when = isNext(e) ? t().next : i === 0 && unmade ? t().nextOnceReady : `${t().before(i)} · ${t().aboutMin(e.wait ?? 0)}`;
      tickets.push(ticket(e, String(i + 1), when, false, isNext(e), tickets.length > 0));
    });
    away.forEach(e => tickets.push(ticket(e, "–", t().away, false, false, tickets.length > 0, true)));
    $("tickets").hidden = !tickets.length;
    $("keep").hidden = !tickets.length || !!store.get("code_kept");  // after the first pick, until it's been taken
    $("ticketList").replaceChildren(...tickets);
  }
  // the pill by the search box: your place, once the tickets are out of sight
  const mineNext = state.next_up?.mine && state.next_up;
  const at = state.queue.findIndex(e => e.mine), mine = mineNext || state.queue[at];
  const pill = np && np.mine ? [t().onNow, true] : mine ? [isNext(mine) ? t().next : t().pill(at + 1, mine.wait ?? 0), isNext(mine)] : away.length ? [t().away, true] : null;
  $("placePill").textContent = pill ? pill[0] : "";
  $("placePill").classList.toggle("next", !!pill?.[1]);
  $("placePill").hidden = !pill || ticketsInSight;

  // The one thing a guest waits for, said once when it changes (screen readers), with a buzz and in the tab's title.
  const first = np && np.mine ? "on" : state.queue.findIndex(e => e.mine);
  const called = first === "on" ? `on-${np.id}` : mineNext ? `next-${mineNext.id}` : away.length ? `away-${away[0].id}` : null;
  const turn = first === "on" ? t().onNow : mineNext ? t().next : first === 0 ? t().nextOnceReady : first > 0 ? t().before(first) : away.length ? t().away : "";
  if (renderState.called !== undefined && called && called !== renderState.called) navigator.vibrate?.(first === "on" ? [300, 150, 300] : 250);
  renderState.called = called;
  if ($("turn").textContent !== turn) $("turn").textContent = turn;
  if (called) document.title = `🎤 ${turn}`;

  // You're up: the whole phone says so, once a turn, with a tone if the phone lets the page play one.
  if (np && np.mine && upNow.id !== np.id) {
    Object.assign(upNow, { id: np.id, left: np.callup_left || 0, at: performance.now() });
    $("upNowTitle").replaceChildren(...withName(t().upNow, np.name));
    $("upNowSong").textContent = `${np.title}, ${np.artist}`;
    countUp();
    if (!$("upNow").open) $("upNow").showModal();
    $("upNowOk").focus();
    chime();
  }
  if (!(np && np.mine) && $("upNow").open) $("upNow").close();
  renderLineup();
}
const upNow = { id: null, left: 0, at: 0 };
$("cheer").onclick = async () => {
  const b = $("cheer");
  b.classList.remove("pop"); void b.offsetWidth; b.classList.add("pop");  // again on every tap
  try {
    await api("POST", "/api/cheer", { device, id: state?.now_playing?.id });
    clearTimeout(b.said); b.textContent = t().cheered; b.said = setTimeout(() => { b.textContent = t().cheer; }, 1500);
  }
  catch (code) { if (code !== "busy" && code !== "no_song") toast(errorText(code), true); }  // too many: the button just rests
};

// Tonight's line-up: the next names, as on the TV, with your own in the accent.
function renderLineup() {
  const next = state.queue.slice(0, 8);
  $("lineup").hidden = !next.length;
  const key = lang + JSON.stringify([state.queue.length, next.map(e => [e.name, !!e.mine])]);
  if (key === renderLineup.key) return;
  renderLineup.key = key;
  $("lineupTitle").textContent = t().lineupTitle(state.queue.length);
  $("lineupList").replaceChildren(...next.map(e => { const li = el("li", e.mine ? "mine" : null); li.append(el("bdi", null, e.name)); return li; }));
}
// Bring a friend: the TV's join code on this phone, as big as it goes, and the phone's share menu if it has one.
$("friendOpen").onclick = () => {
  const url = state?.join_url || location.origin + "/";
  const q = qrcode(0, "M"); q.addData(url); q.make();
  $("friendQr").innerHTML = q.createSvgTag({ cellSize: 1, margin: 4, scalable: true });  // the four-module quiet zone
  $("friendUrl").textContent = url;
  $("friendWifi").hidden = !state?.wifi?.name; $("friendWifi").textContent = !state?.wifi?.name ? "" : state.wifi.has_password ? t().wifiAsk(state.wifi.name) : t().friendWifi(state.wifi.name);
  $("friendShare").hidden = !navigator.share;  // plain http has no share menu: the address shows under the code
  $("friend").showModal();
};
$("friendShare").onclick = () => navigator.share({ title: state?.pub_name, url: $("friendUrl").textContent }).catch(() => {});
$("friendClose").onclick = () => $("friend").close();
function countUp() {  // the call-up's seconds, as on the TV; then "Grab the mic"
  const left = Math.ceil(upNow.left - (performance.now() - upNow.at) / 1000);
  $("upNowCount").textContent = left > 0 ? t().upNowCount(left) : t().onNow;
}
setInterval(() => $("upNow").open && countUp(), 1000);
$("upNowOk").onclick = () => $("upNow").close();
function chime() {  // two short notes; a phone that hasn't been tapped yet stays silent, and that is fine
  try {
    const a = new AudioContext(), o = a.createOscillator(), g = a.createGain(), now = a.currentTime;
    o.frequency.setValueAtTime(660, now); o.frequency.setValueAtTime(880, now + 0.18);
    g.gain.setValueAtTime(0.0001, now); g.gain.exponentialRampToValueAtTime(0.3, now + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, now + 0.45);
    o.connect(g).connect(a.destination); o.start(); o.stop(now + 0.5); o.onended = () => a.close();
  } catch {}
}

const mySongs = () => [...state.queue, ...state.away].filter(e => e.mine);
let ticketsInSight = true;
new IntersectionObserver(([seen]) => { ticketsInSight = seen.isIntersecting; renderState(); }).observe($("tickets"));
function ticket(e, count, when, on, next = false, compact = false, away = false) {
  const card = el("article", "ticket" + (on ? " on" : "") + (next || away ? " next" : "") + (compact ? " compact" : ""));
  const c = el("div", "count", count);
  if (!on && !away) c.append(el("small", null, t().place));
  card.append(c);
  if (!on) {
    const rm = el("button", "remove", t().remove);
    rm.type = "button";
    rm.setAttribute("aria-label", `${t().remove}: ${e.song.title}`);
    rm.onclick = () => confirmTap(rm, t().removeSure, async () => {  // your place in line is lost: two taps
      rm.disabled = true;
      try { await api("DELETE", `/api/queue/${encodeURIComponent(e.id)}?device=${encodeURIComponent(device)}`); toast(t().removed); poll(); }
      catch (code) { rm.disabled = false; toast(errorText(code), true); }
    });
    card.append(rm);
  }
  const song = el("p", "song", e.song.title), by = el("p", "by", e.song.artist);
  song.translate = by.translate = false;
  card.append(song, by, el("p", "when", when));
  if (away && !compact) {  // one tap brings all their songs back
    const here = el("button", "here", t().imHere);
    here.type = "button";
    here.onclick = async () => {
      here.disabled = true;
      try { await api("POST", `/api/queue/${encodeURIComponent(e.id)}/here?device=${encodeURIComponent(device)}`); toast(t().hereDone); poll(); }
      catch (code) { here.disabled = false; toast(errorText(code), true); }
    };
    card.append(here);
  }
  const after = state.queue.indexOf(e);
  if (!on && !compact && after >= 0 && after < state.queue.length - 1) {  // your top ticket, someone after it: let them go first
    const go = el("button", "link later", t().letNextFirst);
    go.type = "button";
    go.onclick = () => confirmTap(go, t().laterSure, async () => {
      go.disabled = true;
      try { await api("POST", `/api/queue/${encodeURIComponent(e.id)}/later?device=${encodeURIComponent(device)}`); toast(t().laterDone); poll(); }
      catch (code) { go.disabled = false; toast(errorText(code), true); }
    });
    card.append(go);
  }
  if (!on && !away && (e.status === "making" || e.status === "waiting")) {
    const n = e.make_min || state?.making_minutes || 6;  // measured on this PC
    card.append(el("p", "ready", `${e.status === "making" ? t().makingMin(n) : t().waitingMin(n)} ${t().whenReady}`));
    if (e.status === "making") { const bar = el("div", "bar"), fill = el("i"); fill.style.width = `${e.pct || 0}%`; bar.append(fill); card.append(bar); }
    const go = el("button", "link singReady", t().singReady);
    go.type = "button";
    go.onclick = () => { $("q").value = ""; openShelf("ready"); $("songs").scrollIntoView({ block: "start" }); };
    card.append(go);
  }
  if (!on && !away && !compact && e.status === "ready" && state.can_key) {  // too high or too low to sing: half a step a tap
    const row = el("div", "key");
    row.setAttribute("role", "group"); row.setAttribute("aria-label", t().key);
    const step = (text, by) => {
      const b = el("button", null, text), to = (e.key || 0) + by;
      b.type = "button"; b.disabled = Math.abs(to) > 5;
      b.onclick = async () => {
        row.querySelectorAll("button").forEach(x => { x.disabled = true; });
        try { await api("POST", `/api/queue/${encodeURIComponent(e.id)}/key?device=${encodeURIComponent(device)}`, { key: to }); poll(); }
        catch (code) { b.disabled = false; toast(errorText(code), true); }
      };
      return b;
    };
    row.append(step(t().keyLower, -1), el("output", null, t().keyNow(e.key || 0)), step(t().keyHigher, 1));
    card.append(row);
  }
  if (!on && e.status === "video") card.append(el("p", "ready", t().videoTicket));
  return card;
}

// ---------------------------------------------------------------- adding a song: the pick sheet

// Tapping a song opens a sheet: the song, about how long until your turn, and "Add my song" (a first pick asks the name
// there too). The button says "Adding…" until the PC answers, which can take 20 s for a song still to be made; a second
// tap adds nothing. A problem stays in the sheet until it's closed. A song the list doesn't have is looked up first
// (lookFor): the guest sees artist and title of what there is and picks the right one.
const noMaker = () => state?.can_make === false;
const asVideo = song => song.status === "video" || !!song.video || (noMaker() && song.status === "make");
const atLimit = () => !!state && mySongs().length >= state.songs_per_singer;
let lookSeq = 0;
async function lookFor(text) {
  if (adding) return;
  if (atLimit()) return pick({ wish: text });  // says so before anything is looked up
  const my = ++lookSeq;
  pendingSong = null;
  $("sheetTitle").textContent = t().whichSong; $("sheetBy").textContent = text; $("sheetBy").hidden = false;
  $("sheetWait").textContent = t().looking; $("sheetWait").hidden = false;
  for (const id of ["sheetFound", "sheetVideo", "sheetNameRow", "sheetErr", "sheetLost", "sheetAdd"]) $(id).hidden = true;
  if (!$("sheet").open) $("sheet").showModal();
  const { songs, error } = await findElsewhere(text);
  if (my !== lookSeq) return;  // closed, or something else was picked meanwhile
  $("sheetWait").hidden = !songs?.length;
  if (!songs?.length) return sheetError(error ? errorText(error) : t().noneFound);
  $("sheetWait").textContent = t().pickRight;
  $("sheetFound").replaceChildren(...songs.map(s => songRow(s, text))); $("sheetFound").hidden = false;
  $("sheetFound").querySelector("button:not([disabled])")?.focus();
}
function pick(song) {
  if (adding) return;
  pendingSong = song; lookSeq++;  // an answer still on its way is for nobody
  $("sheetFound").hidden = true; $("sheetWait").hidden = $("sheetAdd").hidden = false;
  const made = song.wish && !song.yt && !noMaker(), make = !song.wish && !asVideo(song) && song.status !== "ready";
  const wait = Math.max(state?.new_wait ?? 0, make || made ? state?.making_minutes || 6 : 0);
  $("sheetTitle").textContent = song.title || song.wish;
  $("sheetBy").textContent = song.artist || ""; $("sheetBy").hidden = !song.artist;
  $("sheetWait").textContent = !song.wish || song.yt ? t().sheetWait(wait, make) : made ? t().sheetWish(wait) : t().sheetWishVideo(wait);
  $("sheetVideo").hidden = !asVideo(song) || !!song.yt || noMaker();  // its reason is about making: not here
  $("sheetNameRow").hidden = !!name; $("sheetName").value = name;
  $("sheetErr").hidden = true; $("sheetLost").hidden = true;
  $("sheetAdd").textContent = asVideo(song) ? t().videoAdd : t().addMine; $("sheetAdd").disabled = false; $("sheetAdd").classList.remove("blocked");
  if (atLimit()) {
    sheetError(errorText("limit"), "limit"); $("sheetAdd").disabled = true; $("sheetAdd").classList.add("blocked"); $("sheetWait").textContent = "";
  }
  if (!$("sheet").open) $("sheet").showModal();
  (name ? $("sheetAdd") : $("sheetName")).focus();
}
function sheetError(text, code) {
  $("sheetErr").textContent = text; $("sheetErr").hidden = false;
  // "another Mia is waiting" or "you have songs waiting" on a phone that shows none: maybe they're on the old phone
  $("sheetLost").hidden = !(code === "name_taken" || code === "limit" && state && !mySongs().length);
}
$("sheetLost").onclick = () => {
  pendingSong = null; $("sheet").close();
  $("recovery").open = true; $("recoverInput").focus();
};
$("sheetForm").addEventListener("submit", async ev => {
  ev.preventDefault();
  const song = pendingSong, who = ($("sheetNameRow").hidden ? name : $("sheetName").value.trim()).slice(0, 24);
  if (!song || adding) return;
  if (!who) { sheetError(errorText("bad_name")); return $("sheetName").focus(); }
  adding = song; $("sheetAdd").disabled = $("sheetCancel").disabled = true; $("sheetAdd").textContent = t().adding; $("sheetErr").hidden = true;
  const toMake = !noMaker() && song.status !== "ready" && !asVideo(song);  // a wish has no status: it's to be made
  if (toMake) $("sheetWait").textContent = t().finding;
  renderList();
  try {
    const entry = song.wish
      ? await api("POST", "/api/wish", { text: song.wish, yt: song.yt, name: who, device })
      : await api("POST", "/api/queue", { name: who, device, catalog_id: song.id, video: asVideo(song) });
    rememberName(entry.name || who);
    pendingSong = null; adding = null; $("sheet").close();
    toast(toMake ? t().wished : t().added);
    if (song.wish) $("wishInput").value = "";
    $("q").value = "";
    renderState(); poll();
    if (view.kind === "search") openShelf("ready");
    window.scrollTo({ top: 0, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  } catch (code) {
    adding = null;
    if (code === "no_lyrics") return pick({ ...song, video: true });  // no timed lyrics: the karaoke video instead
    if (code === "name_changed") await poll();
    pick(song); if (!name) $("sheetName").value = who; sheetError(nameError(code, who), code);
    if (code === "bad_name" || code === "name_taken") { $("sheetNameRow").hidden = false; $("sheetName").value = who; $("sheetName").focus(); }
  } finally { adding = null; $("sheetCancel").disabled = false; renderList(); }
});
$("sheetCancel").onclick = () => { if (!adding) { pendingSong = null; $("sheet").close(); } };
$("sheet").addEventListener("cancel", e => { if (adding) e.preventDefault(); else pendingSong = null; });  // Esc waits for the answer
$("sheet").addEventListener("close", () => lookSeq++);

// "another Sam is waiting": the name the guest typed, so they can see which one and add a letter
const nameError = (code, who) => code === "name_taken" ? t().err.name_taken(who) : errorText(code);
$("nameForm").addEventListener("submit", async ev => {  // checked by the PC first: a name it refuses is never kept
  ev.preventDefault();
  const v = $("nameInput").value.trim();
  try {
    rememberName((await api("POST", "/api/name", { name: v, device })).name);
    $("nameDialog").close(); renderState(); renderList();
  } catch (code) { $("nameErr").textContent = nameError(code, v); $("nameErr").hidden = false; $("nameInput").focus(); }
});
$("nameCancel").onclick = () => $("nameDialog").close();
$("rename").onclick = () => { $("nameInput").value = name; $("nameErr").hidden = true; $("nameDialog").showModal(); };
function chooseLang(l) { lang = l; store.set("lang", lang); applyLang(); }
$("wishForm").addEventListener("submit", async ev => {
  ev.preventDefault();
  const wish = $("wishInput").value.trim();
  if (!wish) return toast(errorText("empty"), true);
  lookFor(wish);
});

async function poll() {
  if (poll.active) return;
  poll.active = true;
  const token = guestToken, revision = nameRevision;
  try {
    const current = await api("GET", `/api/state?device=${encodeURIComponent(device)}`, null, 8000);
    if (token !== guestToken) return;
    state = current;
    if (revision === nameRevision && state.guest_name) rememberName(state.guest_name);
    renderState();
    failedPolls = 0; lastGood = new Date();
    $("connection").hidden = true; $("asOf").hidden = true;
    retryList();
    reloadIfUpdated(state.version, !adding && !document.querySelector("dialog[open]") && !document.activeElement?.matches("input, textarea"));
    const badges = JSON.stringify([state.event?.open, state.can_make, mySongs().map(e => [e.name, e.song])]);
    if (badges !== poll.badges) { poll.badges = badges; renderList(); }  // redraw only when row states change
  } catch {
    if (++failedPolls >= 2) {  // one slow answer isn't news; two in a row are, and the tickets say how old they are
      $("connection").hidden = false;
      if (lastGood) { $("asOf").textContent = t().asOf(lastGood.toLocaleTimeString(lang, { hour: "2-digit", minute: "2-digit" })); $("asOf").hidden = false; }
    }
  }
  finally { poll.active = false; }
}
$("recoverForm").addEventListener("submit", async ev => {
  ev.preventDefault();
  try {
    const data = await api("POST", "/api/guest/recover", { code: $("recoverInput").value.trim() });
    guestToken = data.token; store.set("guest_token", guestToken); $("recoveryCode").value = guestToken;
    $("recoverInput").value = ""; $("recoverErr").hidden = true; $("recoverInput").removeAttribute("aria-invalid"); poll(); toast(t().recovered);
  } catch (code) {
    $("recoverErr").textContent = `${errorText(code)} ${t().recoverAsk}`; $("recoverErr").hidden = false;
    $("recoverInput").setAttribute("aria-invalid", "true"); $("recoverInput").focus();
  }
});
(async function start() {
  applyLang();
  try { await ensureGuest(); } catch { $("connection").hidden = false; }
  await poll();
  await openShelf("ready");
  if (!rows.length && !listFailed && state?.shelves.includes("top")) openShelf("top");  // nothing made yet: the songs people love
  setInterval(() => document.hidden || poll(), 2000);  // a phone in a pocket doesn't ask, for its battery and the laptop
  document.addEventListener("visibilitychange", () => document.hidden || poll());
})();
async function copyCode() {
  try { await navigator.clipboard.writeText(guestToken); store.set("code_kept", "1"); $("keep").hidden = true; toast(t().copied); }
  catch {  // plain http has no clipboard: the code, in view and selected, to copy with the phone's menu
    $("recovery").open = true; $("recoveryCode").scrollIntoView({ block: "center" }); $("recoveryCode").select(); toast(t().copyManual);
  }
}
$("copyCode").onclick = $("keepCopy").onclick = copyCode;
$("keepOk").onclick = () => { store.set("code_kept", "1"); $("keep").hidden = true; };
