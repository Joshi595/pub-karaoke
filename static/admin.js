const $ = id => document.getElementById(id);
const store = (k, v) => { try { return v === undefined ? sessionStorage.getItem(k) : sessionStorage.setItem(k, v); } catch { return null; } };
const local = (k, v) => { try { return v === undefined ? localStorage.getItem(k) : localStorage.setItem(k, v); } catch { return null; } };
let lang = [local("lang"), (navigator.language || "").slice(0, 2)].find(l => l in WORDS.names) || "en";  // staff pick from every language
let offlineSince = 0, health = null, pausedAt = 0;  // offlineSince: when the PC last answered, while it doesn't
let staff = store("staff") || "", state = null, dragging = { help: false, vol: false, delay: false, idle: false };
const t = () => voiced(WORDS.for("staff", lang), lang);  // the title in tonight's voice, when the theme is everywhere (look.js)
const songText = s => [s.title, s.artist].filter(Boolean).join(", ");  // a wish has no artist
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };

// A live region is read out on every write, the same words or not: write only a change.
const setText = (node, text) => { if (node.textContent !== text) node.textContent = text; };
// A done-message goes by itself; a problem stays until it is closed, Esc, or the next change that goes through.
function toast(msg, ok) {
  const b = $("toast"), close = el("button", null, "×");
  close.type = "button"; close.setAttribute("aria-label", t().close); close.onclick = hideToast;
  b.replaceChildren(el("span", null, msg), ...(ok ? [] : [close])); b.classList.toggle("ok", !!ok); b.classList.add("show");
  clearTimeout(toast.h); if (ok) toast.h = setTimeout(hideToast, 2500);
}
function hideToast() { $("toast").classList.remove("show"); }
addEventListener("keydown", e => { if (e.key === "Escape" && !document.querySelector("dialog[open]")) hideToast(); });
// The button just pressed: it shows a spinner while its change is on the way.
let pressed = null;
document.addEventListener("click", e => { pressed = e.target.closest?.("button"); setTimeout(() => { pressed = null; }); }, true);
// say: where a problem is told (a dialog's own line), the toast when left out.
async function admin(path, body, method = "POST", say = null) {
  if (offlineSince) { (say || toast)(t().offlineSince(clock(offlineSince))); return false; }
  const button = pressed; pressed = null;
  const busy = setTimeout(() => button?.setAttribute("aria-busy", "true"), 250);  // a quick answer shows no spinner
  try {
    const file = body instanceof Blob;  // the logo goes as it is; everything else as JSON
    const r = await fetch(`/api/admin/${path}`, { method, headers: { "Content-Type": file ? body.type : "application/json", "X-Staff": staff },
                                                   signal: timeout(15000), body: method === "GET" ? undefined : file ? body : JSON.stringify(body || {}) });
    if (r.status === 403) { lockUp([path, body, method]); throw "pin"; }
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw data.error === "locked" ? data : data.error || "error";
    poll();
    if (!$("toast").classList.contains("ok")) hideToast();  // went through: an older problem no longer stands
    if (data.saved === false) { toast(t().notSaved); return false; }  // done for tonight, but not written to the PC's disk
    return data;
  } catch (code) {
    const text = code.error === "locked" ? t().lockedFor(code.retry_after, code.scope)
      : typeof code !== "string" ? t().failedAction  // no answer: the connection
      : typeof t()[code] === "string" ? t()[code] : t().refused;  // the PC answered no: never blamed on the connection
    if (code !== "pin") say ? say(text, code) : toast(text);
    return false;
  } finally {
    clearTimeout(busy); button?.removeAttribute("aria-busy");
  }
}
// The row menu is a popover. In a browser from before 2024 the selector itself throws, and with it every redraw.
const POPOVERS = CSS.supports("selector(:popover-open)");
const menuOpen = () => POPOVERS && $("rowMenu").matches(":popover-open");
// Signed out (tonight's token is gone): the PIN again, then the change staff tried goes through.
let retry = null;
function lockUp(tried) {
  staff = ""; store("staff", ""); $("lock").hidden = false; $("panel").hidden = $("tabs").hidden = $("chips").hidden = $("keysHint").hidden = true;
  document.querySelectorAll("dialog[open]").forEach(d => d.close());  // the PIN screen, not a dialog over it
  if (menuOpen()) $("rowMenu").hidePopover();
  if (tried) { retry = tried; $("lockMsg").textContent = t().signedOut; }
  showMini(); $("pin").focus();
}
const clock = ms => new Intl.DateTimeFormat(lang, { timeStyle: "short" }).format(new Date(ms));

// Tabs: Tonight, Songs, Setup, switched by the address (#songs), so the back button and a bookmark work.
const TABS = ["tonight", "songs", "setup"];
let tab = "tonight";
function showTab(name, focus) {
  tab = TABS.includes(name) ? name : "tonight";
  for (const n of TABS) {
    const on = n === tab;
    $(`tab-${n}`).setAttribute("aria-selected", on); $(`tab-${n}`).tabIndex = on ? 0 : -1; $(`panel-${n}`).hidden = !on;
  }
  if (location.hash !== `#${tab}`) history.replaceState(null, "", `#${tab}`);  // a shortcut moved here: the tab buttons still answer
  if (focus) $(`tab-${tab}`).focus();
  if (tab === "songs" && staff) loadCare();
  showMini();
}
document.querySelectorAll("[role=tab]").forEach(b => {
  b.onclick = () => {  // at once, not with the hashchange a moment later: a key pressed in between meant the old tab
    if (b.dataset.tab !== tab) { history.pushState(null, "", `#${b.dataset.tab}`); showTab(b.dataset.tab); }
  };
  b.onkeydown = e => {  // the arrows move along the tabs, as in any tab list
    const i = TABS.indexOf(b.dataset.tab), to = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: TABS.length - 1 }[e.key];
    if (to === undefined) return;
    e.preventDefault();
    const name = TABS[(to + TABS.length) % TABS.length];
    history.replaceState(null, "", `#${name}`); showTab(name, true);
  };
});
addEventListener("hashchange", () => showTab(location.hash.slice(1)));

// On a phone, who is on stage stays in sight at the top once the stage has scrolled away (CSS shows it under 700px).
let whoInSight = true;
const bar = document.querySelector(".bar");
new ResizeObserver(() => document.documentElement.style.setProperty("--bar-height", `${bar.offsetHeight}px`)).observe(bar);
new IntersectionObserver(([e]) => { whoInSight = e.isIntersecting; showMini(); }).observe($("who"));  // the mini bar shows only on phones, where the bar scrolls away
function showMini() { $("mini").hidden = whoInSight || tab !== "tonight" || $("panel").hidden; }

function debounce(fn, ms) { let h; return (...a) => { clearTimeout(h); h = setTimeout(() => fn(...a), ms); }; }
const sendHelp = debounce(v => admin("help_vocals", { level: v / 100 }).finally(() => dragging.help = false), 300);
const sendVol = debounce(v => admin("volume", { level: v / 100 }).finally(() => dragging.vol = false), 300);

function applyLang() {
  document.documentElement.lang = lang;
  document.title = t().title;
  document.querySelectorAll("[data-t]").forEach(n => n.textContent = t()[n.dataset.t]);
  document.querySelectorAll("[data-tp]").forEach(n => { n.placeholder = t()[n.dataset.tp]; n.setAttribute("aria-label", t()[n.dataset.tp]); });
  document.querySelectorAll("[data-tl]").forEach(n => n.setAttribute("aria-label", t()[n.dataset.tl]));
  const forLook = $("logoLook").value;
  $("logoLook").replaceChildren(new Option(t().everyLook, ""), ...Object.entries(t().looks).map(([v, [name]]) => new Option(name, v)));
  $("logoLook").value = forLook;
  document.querySelectorAll(".lang button").forEach(b => b.setAttribute("aria-pressed", b.dataset.lang === lang));
  document.querySelectorAll("select[data-key]").forEach(s => {
    const labels = t().opts[s.dataset.key] || Object.fromEntries([1, 2, 3, 4, 5].map(n => [n, String(n)]));
    s.replaceChildren(...Object.entries(labels).map(([v, label]) => new Option(label, v)));
  });
  $("langs").replaceChildren(...Object.entries(t().langNames).map(([value, label]) => {
    const box = el("label", "check"), input = el("input");
    input.type = "checkbox"; input.value = value;
    input.onchange = () => saveSetting("languages", [...document.querySelectorAll("#langs input:checked")].map(i => i.value), true);
    box.append(input, el("span", null, label));
    return box;
  }));
  $("uiMain").replaceChildren(...Object.entries(WORDS.names).map(([value, name]) => new Option(name, value)));
  $("uiAlso").replaceChildren(...Object.entries(WORDS.names).map(([value, name]) => {
    const box = el("label", "check"), input = el("input");
    input.type = "checkbox"; input.value = value; input.onchange = saveLanguages;
    box.append(input, el("span", null, name));
    return box;
  }));
  $("looks").replaceChildren(...Object.entries(t().looks).map(([value, [name, note]]) => {
    const tile = el("label", "look"), input = el("input");
    tile.dataset.look = value;
    input.type = "radio"; input.name = "look"; input.value = value;
    input.onchange = () => saveSetting("look", value, true);
    tile.append(input, el("b", null, name), el("small", null, note), el("i"));
    return tile;
  }));
  $("shelfBoxes").replaceChildren(...Object.entries(t().shelf).map(([value, label]) => {
    const box = el("label", "check"), input = el("input");
    input.type = "checkbox"; input.value = value;
    input.onchange = () => saveSetting("shelves", [...document.querySelectorAll("#shelfBoxes input:checked")].map(i => i.value), true);
    box.append(input, el("span", null, label));
    return box;
  }));
  render(); renderCare();
}

function render() {
  if (!state) return;
  const np = state.now_playing;
  setText($("eventStatus"), state.event?.open === false ? t().requestClosed : t().requestOpen);
  $("eventToggle").textContent = state.event?.open === false ? t().openRequests : t().closeRequests;
  $("newEvent").hidden = !!np;  // not while someone sings: gone, not greyed out with no reason
  setText($("showCode"), state.show_code > 0 ? t().showCodeOn(state.show_code) : t().showCode);  // the TV shows it big for 30 s
  const m = state.message;
  $("msgClear").hidden = !m;
  setText($("msgNow"), m ? t().msgNow(m.kind === "text" ? m.text : m.kind === "break" ? t().msgBreak : t().msgLastCall, m.left) : "");
  const tvOff = (state.alerts || []).some(a => a.kind === "tv_off");  // no TV plays it: nothing on stage is heard
  const idleSong = state.idle?.song, line = (...parts) => parts.filter(Boolean).join(", ");
  setText($("who"), np ? np.name : t().nobody); setText($("miniWho"), $("who").textContent);
  // what the room hears: the singer's song, or between singers the music, or why it is silent
  setText($("what"), np ? line(np.title, np.artist) : tvOff ? t().idleNoTv : state.queue.length && !idleSong?.dance ? t().idle
    : idleSong ? t().idleMusic(line(idleSong.title, idleSong.artist)) : state.idle?.music ? t().idleWaiting : t().idleSilent);
  // nobody on stage: what helps now instead of a wall of dead controls (a pause can still be lifted)
  $("stageIdle").hidden = !!np;
  $("skip").hidden = $("restart").hidden = $("defer").hidden = $("soundBox").hidden = !np;
  $("pause").hidden = !np && !state.paused;
  setText($("stageMusic"), state.idle?.music ? t().idleNext : t().stagePlay);
  $("stageMusic").disabled = !!state.idle?.music && !idleSong;
  const deck = state.next_up;  // on a phone the mini bar says who can be called next
  $("miniWhat").textContent = [np?.title, deck && t().miniNext(deck.name)].filter(Boolean).join(" · ");
  // a pause is a silent room: the whole stage says so, and Resume is the one thing to press
  pausedAt = state.paused ? pausedAt || Date.now() : 0;
  document.querySelector(".col.stage").classList.toggle("paused", !!state.paused);
  $("pausedNote").hidden = !state.paused;
  setText($("pausedNote"), state.paused ? t().pausedNote(clock(pausedAt)) : "");
  $("pause").classList.toggle("main", !!state.paused);  // Resume is the one thing to press; Pause is not the loudest button
  $("defer").classList.toggle("main", !state.paused && np?.phase === "callup");  // at the call-up: is the singer here?
  $("skip").disabled = $("restart").disabled = $("defer").disabled = !np;
  if (asking && asking.id !== np?.id) unask();  // the song changed while staff were asked: the question was about the last one
  $("pause").textContent = state.paused ? t().resume : t().pause;
  $("pause").disabled = !np && !state.paused;  // nothing on stage to pause, but a pause can always be lifted
  // the phase only: the TV is said once, in the bar and in the alert with its fix
  const phase = np && (tvOff ? ["bad", t().phaseNoTv]  // the room hears nothing: never "Singing"
    : { callup: ["call", t().phaseCallup], singing: ["ok", t().phaseSinging], paused: ["warn", t().phasePaused], video: ["ok", t().phaseVideo] }[np.phase]);
  $("phase").hidden = !phase;
  if (phase) { $("phase").dataset.state = phase[0]; setText($("phase"), phase[1]); }
  const length = np?.duration, at = np?.elapsed, sung = typeof length === "number" && typeof at === "number" && !tvOff;
  $("playhead").hidden = !sung;
  if (sung) {
    $("songProgress").max = length; $("songProgress").value = Math.min(at, length);
    const left = Math.ceil(Math.max(0, length - at));
    $("timeLeft").textContent = t().timeLeft(`${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`);
  }
  $("help").disabled = !np;
  if (!dragging.help) $("help").value = Math.round((state.help_vocals ?? 0.25) * 100);
  if (!dragging.vol) $("vol").value = Math.round(state.volume * 100);
  $("helpOut").textContent = `${$("help").value}%`;
  $("volOut").textContent = `${$("vol").value}%`;
  $("volNote").hidden = !(state.volume > 1 && np?.phase === "video");
  setText($("soundSum"), t().soundSum($("help").value, $("vol").value));  // folded, the values still show
  const timed = !!(np && np.song_id && np.phase !== "video");  // a YouTube video has no lyrics of ours to move
  $("earlier").disabled = $("later").disabled = !timed;
  $("asMade").disabled = !timed || !state.nudge;
  const key = np?.key || 0;
  $("keyBox").hidden = !state.can_key;
  $("keyLower").disabled = !timed || key <= -5; $("keyHigher").disabled = !timed || key >= 5;
  $("keyOut").textContent = !timed ? "" : np.tuned === null ? t().keyChanging(t().keyNow(key)) : t().keyNow(key);
  $("wordsOff").disabled = !timed && !state.words_off;  // a mark can also be taken back while the video stands in
  $("wordsOff").setAttribute("aria-pressed", state.words_off);
  $("wordsOffNote").hidden = !state.words_off;
  $("nudgeOut").textContent = !timed ? "" : state.nudge ? t().nudged(state.nudge) : t().inTime;
  const d = state.display;
  $("versionStatus").textContent = `Pub Karaoke ${state.app_version}`;
  if (document.activeElement !== $("wifiName")) $("wifiName").value = state.wifi.name;
  $("wifiPassNote").textContent = state.wifi.has_password ? t().wifiSet : t().wifiNone;
  $("wifiOpen").hidden = !state.wifi.has_password;
  if (!dragging.idle) $("idleVol").value = Math.round(state.idle.volume * 100);
  $("idleVolOut").textContent = `${$("idleVol").value}%`;
  $("idlePlaying").textContent = state.idle.song ? t().idlePlaying(state.idle.song.title, state.idle.song.artist) : "";
  const noDance = !state.dances ? t().danceNone : state.display.motion !== "full" ? t().danceStill : "";
  $("idleNext").disabled = !state.idle.song;
  setText($("danceNow"), state.idle.dance ? t().danceStop : t().danceNow); $("danceNow").disabled = !state.idle.dance && (!(state.idle.free || np) || !!noDance);
  $("danceOpen").disabled = !(state.idle.free || np) || !!noDance; $("danceFreeze").disabled = !!noDance || state.idle.song?.dance === undefined;
  renderCrew();
  $("danceWhy").hidden = !noDance && !state.idle.first; setText($("danceWhy"), noDance || (state.idle.first ? t().danceFirst : ""));  // why not, or what comes
  const night = state.night, power = state.power || {};
  const lineBusy = !!np || state.queue.length > 0, maker = state.can_make !== false;  // the server refuses Good night while anyone waits
  $("nightBox").hidden = !power.here || (!maker && !power.off);  // never over the internet link; nothing to make and nothing to switch off
  setText($("nightNote"), lineBusy && !night ? t().nightLater(power.off) : maker ? t().nightNote(power.off) : t().nightNoMaker);
  $("nightHours").hidden = !!night || lineBusy; $("nightCancel").hidden = !night;
  document.querySelectorAll("#nightHours button").forEach((b, i) => {
    b.hidden = !maker && i > 0;  // no song maker: one button that switches off, no hours of songs it cannot make
    if (b.dataset.armed) return;
    b.textContent = maker ? t().nightShort(+b.dataset.hours) : t().nightOffNow;
    if (maker) b.setAttribute("aria-label", t().nightHours(+b.dataset.hours, power.off)); else b.removeAttribute("aria-label");
  });
  const until = night && new Intl.DateTimeFormat(lang, { timeStyle: "short" }).format(new Date(Date.now() + night.until_in * 1000));
  $("nightStatus").textContent = !night ? "" : night.off_in != null ? t().nightOff(night.off_in) : t().nightMaking(night.made, until);
  document.querySelectorAll("#screen [data-key], #rules [data-key], .music [data-key]").forEach(el => {
    if (el === document.activeElement) return;  // don't fight the staff member mid-change
    const v = el.dataset.top ? (state.rules || {})[el.dataset.key] ?? state[el.dataset.key] : d[el.dataset.key];
    if (el.type === "checkbox") el.checked = !!v; else el.value = String(v);
  });
  document.querySelectorAll("#langs input").forEach(i => { if (i !== document.activeElement) i.checked = (state.rules?.languages || []).includes(i.value); });
  applyVenueLook(state.look);
  const before = voice;
  useVoice(state);
  if (voice !== before) return applyLang();  // tonight's words changed (applyLang comes back here)
  const idle = n => n !== document.activeElement;  // don't fight the staff member mid-change
  if (idle($("venueName"))) $("venueName").value = state.pub_name;
  if (idle($("icon"))) $("icon").value = state.look.icon;
  if (idle($("accent"))) $("accent").value = (state.look.accent || getComputedStyle(document.documentElement).getPropertyValue("--accent").trim()).toLowerCase();
  document.querySelectorAll("#looks input").forEach(i => i.checked = i.value === state.look.look);  // the everyday look
  const everyday = state.look.look, shown = state.look.night || everyday, sel = $("tonightLook");
  if (sel.dataset.key !== lang + everyday) {  // the everyday look is marked as such
    sel.dataset.key = lang + everyday;
    sel.replaceChildren(...Object.entries(t().looks).map(([v, [name]]) => new Option(v === everyday ? t().everyday(name) : name, v)));
  }
  if (idle(sel)) sel.value = shown;
  $("tonightNote").textContent = t().tonightNote(shown === everyday, (t().looks[everyday] || [everyday])[0]);
  $("tonightKeep").hidden = shown === everyday;
  if (idle($("everywhere"))) $("everywhere").checked = d.theme === "venue";
  if (idle($("oneBackdrop"))) $("oneBackdrop").checked = d.one_backdrop;
  themeBanner($("themeBanner"), shown, true);  // still on the desk: the PC by the TV draws the TV's backdrop already
  renderNights();
  renderLogos();
  document.querySelectorAll("#shelfBoxes input").forEach(i => { if (idle(i)) i.checked = state.shelves.includes(i.value); });
  const ui = state.ui_languages;  // the main language first; it is ticked and can't be unticked below
  if (idle($("uiMain"))) $("uiMain").value = ui[0];
  document.querySelectorAll("#uiAlso input").forEach(i => { if (idle(i)) { i.checked = ui.includes(i.value); i.disabled = i.value === ui[0]; } });
  if (!dragging.delay) $("delay").value = d.screen_delay_ms;
  $("delayOut").textContent = `${$("delay").value} ms`;
  $("syncTest").textContent = state.synctest ? t().syncStop : t().syncStart;
  const q = new URLSearchParams({ demo: d.one_backdrop || d.theme === "venue" ? (LOOK_THEMES[shown] || ["cover"])[0] : d.theme === "auto" ? "cover" : d.theme, size: d.size });
  if (d.layout !== "auto") q.set("layout", d.layout);
  if (d.highlight !== "auto") q.set("highlight", d.highlight);
  $("preview").href = `/preview?${q}`;  // opens on a phone too: /tv is the PC's own
  $("nextTitle").replaceChildren(t().upNext + " ", el("span", "count", `(${state.queue.length})`));
  renderAlerts(); renderChips(); renderQueue(); renderChecklist(); renderMaking(); renderSummary(); renderScreens();
}

// Tonight: the song being made, for whom and about how long it has left (measured on this PC). Quiet nights wait on it.
function renderMaking() {
  const m = state.maker || {}, guest = state.queue.find(e => e.status === "making");
  $("makingTonight").hidden = !m.wish;
  if (!m.wish) return;
  setText($("makingWhat"), guest ? t().makingFor(guest.name, guest.song.title || m.wish, guest.make_min || state.making_minutes)
                                 : t().makingAhead(m.wish.replace(/^RE(TIME|MAKE) /, ""), m.pct || 0));
  $("makingBar").value = m.pct || 0;
}

// Setup's first-night list: each item done or to do, and a way straight to where it's done.
// Tonight in numbers: songs, singers, the most picked, the most cheered. Copied as text for the venue's own notes.
const summaryText = s => [t().sumSongs(s.songs, s.singers, s.minutes), s.top[0] && t().sumTop(s.top[0].title, s.top[0].artist, s.top[0].count),
  s.cheered && t().sumCheered(s.cheered.name, s.cheered.title, s.cheered.cheers)].filter(Boolean).join(" ");
function renderSummary() {
  const s = state.summary;
  $("summaryBox").hidden = !s?.songs;
  if (s?.songs) setText($("summaryText"), summaryText(s));
}
$("summaryCopy").onclick = async () => {
  const text = `${state.pub_name}, ${state.event.date}\n${summaryText(state.summary)}`;
  try { await navigator.clipboard.writeText(text); toast(t().summaryCopied, true); }
  catch { getSelection().selectAllChildren($("summaryText")); toast(t().summarySelected, true); }  // plain http: select it instead
};
// Other screens: a second TV and the singer's screen, by the address guests use, with a code to open each on a tablet.
function renderScreens() {
  const key = lang + state.join_url;
  if (renderScreens.key === key) return;
  renderScreens.key = key;
  $("screenList").replaceChildren(...[["board", t().screenBoard], ["stage", t().screenStage]].map(([path, label]) => {
    const url = new URL(`/${path}`, state.join_url).href, q = qrcode(0, "M"), code = el("div", "qr"), link = el("a", null, url);
    q.addData(url); q.make();
    code.innerHTML = q.createSvgTag({ cellSize: 1, margin: 4, scalable: true });
    code.setAttribute("role", "img"); code.setAttribute("aria-label", `${label}: ${url}`);
    link.href = url; link.target = "_blank"; link.rel = "noopener";
    const text = el("div"); text.append(el("p", null, label), link);
    const li = el("li"); li.append(code, text);
    return li;
  }));
}
function renderChecklist() {
  const c = state.checklist, here = ["localhost", "127.0.0.1", "[::1]"].includes(location.hostname);  // /print opens on the PC only
  const key = JSON.stringify([lang, c, here]);
  if (!c || $("checklist").dataset.key === key) return;
  $("checklist").dataset.key = key;
  $("checklist").replaceChildren(...[["name", t().checkName, "venueName"], ["logo", t().checkLogo, "logoFile"], ["wifi", t().checkWifi, "wifiName"],
                                     ["synctest", t().checkSync, "syncTest"], ["printed", t().checkPrinted, null]].map(([k, label, target]) => {
    const li = el("li"), tick = el("span", "tick", c[k] ? t().checkDone : t().checkTodo);
    tick.dataset.done = c[k] ? "1" : "";
    let go;
    if (target) { go = el("button", "linkbtn", label); go.type = "button"; go.onclick = () => $(target).focus(); }
    else if (here) { go = el("a", "linkbtn", label); go.href = "/print"; go.target = "_blank"; go.rel = "noopener"; }
    else go = el("span", null, t().checkPrintedPc);
    li.append(tick, go);
    return li;
  }));
}

// The running order: place, singer, song, its state and the wait; each row's actions in one menu. Below it, who is away.
function renderQueue() {
  const both = [...state.queue, ...state.away];
  if (menuFor && menuOpen() && !both.some(e => e.id === menuFor.id)) {  // someone else took them off: say so
    const gone = $("rowMenuTitle").textContent.split(":")[0]; $("rowMenu").hidePopover(); toast(t().goneFromLine(gone));
  }
  const key = JSON.stringify([lang, state.queue.length, both.map(e => [e.id, e.name, e.song.title, e.song.artist, e.phone_songs, e.status, e.pct, e.wait, e.can_play])]);
  if ($("queue").dataset.key === key) return;
  $("queue").dataset.key = key;
  const row = (e, i) => {  // i: the place in the line, from 0; -1: away
    const li = el("li"), name = el("span", "name", e.name), song = el("span", "song", songText(e.song));
    song.translate = false;
    const st = el("span", "st", { ready: t().stReady, making: t().stMaking(e.pct || 0), video: t().stVideo }[e.status] || t().stWaiting);
    st.dataset.status = e.status;
    const more = el("button", "more", "⋮"); more.type = "button"; more.dataset.id = e.id;
    more.setAttribute("aria-label", t().rowActions(e.name)); more.setAttribute("aria-expanded", "false");
    more.onclick = () => openMenu(e, i, more);
    if (menuFor?.id === e.id) { more.setAttribute("aria-expanded", "true"); menuFor.opener = more; }  // redrawn under its menu
    if (i >= 0) li.append(el("span", "place", String(i + 1)), name, st, more, song, el("span", "wait", t().waitAbout(e.wait || 0)));
    else {
      const back = el("button", "btn back", t().isBack); back.type = "button";
      back.setAttribute("aria-label", `${t().isBack}: ${e.name}`); back.onclick = () => admin("back", { id: e.id });
      li.append(el("span", "place"), name, back, more, song);
    }
    return li;
  };
  $("queue").replaceChildren(...(state.queue.length ? state.queue.map(row) : [el("li", "empty", t().empty)]));
  $("away").replaceChildren(...state.away.map(e => row(e, -1)));
  $("awayBox").hidden = !state.away.length;
}

let menuFor = null;
function openMenu(e, i, opener) {
  const last = state.queue.length - 1, close = () => $("rowMenu").hidePopover();
  const item = (text, act, off, cls = "") => { const b = el("button", `btn ${cls}`, text); b.type = "button"; b.disabled = !!off; b.onclick = act; return b; };
  const np = state.now_playing, playNow = async () => {
    close();
    if (state.now_playing?.id !== np?.id) return;  // somebody else is on stage by now: the question was about the last one
    if (await admin("playnow", { id: e.id })) toast(t().didPlayNow(e.name), true);
  };
  const play = item(!e.can_play ? t().playNowWait : e.status === "ready" || e.status === "video" ? t().playNow : t().playNowVideo,
                    () => np ? confirmTap(play, t().playNowSure(np.name), playNow) : playNow(), !e.can_play);
  const items = i < 0 ? [item(t().isBack, () => { close(); admin("back", { id: e.id }); }), play] : [
    play,
    item(t().playNext, () => { close(); move(e, 0); }, i === 0),  // the first is next already
    item(t().moveUp, () => { close(); move(e, i - 1); }, i === 0),
    item(t().moveDown, () => { close(); move(e, i + 1); }, i === last),
    item(t().comeBack, () => { close(); setAside(e); }),
  ];
  items.push(
    el("hr"),
    item(t().rename, () => renameIn(e)),
    el("hr"),  // what takes a singer off, set apart
    item(t().remove, () => { close(); takeOff(e, false); }, false, "off"),
  );
  if (e.phone_songs > 1 && !e.by_staff) items.push(item(t().removePhone(e.phone_songs), () => { close(); takeOff(e, true); }, false, "off"));  // a prankster's whole batch
  if (!e.by_staff) {  // added at the desk: there is no phone to block
    const block = item(t().blockPhone, () => confirmTap(block, t().blockSure, async () => {
      close(); if (await admin("block", { id: e.id })) toast(t().phoneBlocked, true);
    }), false, "off");
    items.push(block);
  }
  menuFor = { id: e.id, opener };
  $("rowMenuTitle").textContent = `${e.name}: ${e.song.title}`;
  $("rowMenuItems").replaceChildren(...items);
  const menu = $("rowMenu"); menu.showPopover(); opener.setAttribute("aria-expanded", "true");
  const r = opener.getBoundingClientRect(), below = innerHeight - r.bottom > menu.offsetHeight + 8;
  menu.style.top = `${below ? r.bottom + 4 : Math.max(8, r.top - menu.offsetHeight - 4)}px`;
  menu.style.left = `${Math.max(8, r.right - menu.offsetWidth)}px`;
  menu.querySelector("button:not(:disabled)").focus();
}
$("rowMenu").addEventListener("focusout", ev => {  // Tab out of the menu closes it, as a click elsewhere does
  if (ev.relatedTarget && !$("rowMenu").contains(ev.relatedTarget) && menuOpen()) $("rowMenu").hidePopover();
});
$("rowMenu").addEventListener("toggle", ev => {
  if (ev.newState !== "closed" || !menuFor) return;
  const { id, opener } = menuFor, inside = !document.activeElement || document.activeElement === document.body || $("rowMenu").contains(document.activeElement);
  menuFor = null; opener.setAttribute("aria-expanded", "false");
  if (state) renderQueue();
  if (inside) (document.querySelector(`#queue .more[data-id="${CSS.escape(id)}"]`) || opener).focus();  // back to the row it was opened from
});
function renameIn(e) {
  const form = el("form", "renamer"), input = el("input"), save = el("button", "btn main", t().save), cancel = el("button", "btn quiet", t().cancel);
  cancel.type = "button"; cancel.onclick = () => $("rowMenu").hidePopover();
  input.value = e.name; input.maxLength = 24; input.setAttribute("aria-label", t().newName); input.autocomplete = "off";
  form.onsubmit = async ev => { ev.preventDefault(); if (await admin("rename", { id: e.id, name: input.value })) $("rowMenu").hidePopover(); };
  form.append(input, save, cancel);
  $("rowMenuItems").replaceChildren(form); input.select();
}
async function move(e, to) {
  const done = await admin("move", { id: e.id, to });
  if (done) showUndo(t().didMove(e.name), () => admin("move", { order: done.order }));  // the line as it was
}
async function setAside({ id, name }) {  // "Come back later": nobody calls them until they are back
  if (await admin("defer", { id })) showUndo(t().didDefer(name), () => admin("back", { id }));
}
async function takeOff(e, phone) {
  const done = await admin("remove", { id: e.id, phone });
  if (done) showUndo(t().didRemove(e.name), async () => { for (const id of done.removed) await admin("restore", { id }); });
}

// Add a singer: a name and a song from the song list, or one found elsewhere (lookFurther), checked like a guest's pick.
// The first song of the list is picked, so name, song, Enter is enough; one from elsewhere is picked by hand.
let addSeq = 0, addVideo = false;
const sayAt = (input, out, text) => { out.textContent = text; if (text) input.setAttribute("aria-invalid", "true"); else input.removeAttribute("aria-invalid"); };
$("addOpen").onclick = () => {
  $("addForm").reset(); $("addResults").hidden = $("addFurther").hidden = true; $("addResults").replaceChildren(); addSeq++;
  sayAt($("addName"), $("addNameError"), ""); sayAt($("addSearch"), $("addError"), "");
  addVideo = false; $("addGo").textContent = t().add;
  $("addDialog").showModal(); $("addName").focus();
};
$("addCancel").onclick = () => $("addDialog").close();
$("addSearch").addEventListener("keydown", e => { if (e.key === "Escape") { e.preventDefault(); $("addDialog").close(); } });  // not "clear the text" first
$("addName").addEventListener("input", () => sayAt($("addName"), $("addNameError"), ""));
const findSongs = debounce(async q => {
  const my = ++addSeq, text = q.trim();
  const got = text.length < 2 ? null
    : await fetch(`/api/search?q=${encodeURIComponent(text)}`, { signal: timeout(10000) }).then(r => r.ok ? r.json() : null).catch(() => null);
  if (my !== addSeq) return;  // an older search answered late: the newer one wins
  const rows = addOptions((got?.songs || []).slice(0, 8));
  const more = $("addFurther");  // under the list, in sight however many songs it has
  more.hidden = !text; more.disabled = false; more.textContent = t().lookFurther(text);
  more.onclick = () => lookFurther(text.slice(0, 120));
  $("addResults").replaceChildren(el("legend", null, t().songsFound), ...rows);
  $("addResults").hidden = !rows.length;
  sayAt($("addSearch"), $("addError"), "");  // "pick a song" from before the songs came is no longer true
  const first = $("addResults").querySelector("input");
  if (first) first.checked = true;
}, 250);
// Songs to choose from, what plays soonest first: Enter adds a song that plays on their turn. input.song: what is sent.
function addOptions(songs) {
  const word = s => ({ ready: t().stReady, video: t().stVideo, making: t().stMaking(state.maker?.pct || 0) }[s.status]
    || (state.can_make === false ? t().stVideo : t().toMake(state.making_minutes)));  // no song maker: it plays as a video
  const cost = s => ({ ready: 0, video: 1, making: 2 }[s.status] ?? 3);
  return [...songs].sort((a, b) => cost(a) - cost(b)).map(s => {
    const row = el("label", "pick"), input = el("input");
    input.type = "radio"; input.name = "addSong";
    input.song = s.wish ? { wish: s.wish, yt: s.yt } : { catalog_id: s.id, video: s.status === "video" };
    input.onchange = () => { addVideo = false; $("addGo").textContent = t().add; $("addError").textContent = ""; };
    const title = el("span", null, `${s.title}, ${s.artist}`); title.translate = false;
    row.append(input, title, el("small", null, word(s)));
    return row;
  });
}
// A song the list doesn't have, or not the right one: what there is elsewhere, by artist and title, for staff to pick.
async function lookFurther(text) {
  const my = addSeq, button = $("addFurther");
  button.disabled = true; button.textContent = t().looking;
  sayAt($("addSearch"), $("addError"), "");
  const { songs, error } = await findElsewhere(text);
  if (my !== addSeq) return;  // something else was typed, or the dialog opened anew, meanwhile
  const rows = addOptions(songs || []);
  button.disabled = false; button.textContent = t().lookFurther(text);
  if (!rows.length) return sayAt($("addSearch"), $("addError"), error ? t().addErr[error] || t().addErr.offline : t().foundNothing);
  $("addResults").querySelectorAll("input").forEach(i => { i.checked = false; });  // the list's best guess wasn't it
  $("addResults").append(...rows); $("addResults").hidden = false; button.hidden = true;
  rows[0].querySelector("input").focus(); rows[0].scrollIntoView({ block: "nearest" });
}
$("addSearch").oninput = e => findSongs(e.target.value);
$("addForm").onsubmit = async ev => {
  ev.preventDefault();
  const say = text => sayAt($("addSearch"), $("addError"), text), sayName = text => sayAt($("addName"), $("addNameError"), text);
  const name = $("addName").value.trim(), chosen = $("addResults").querySelector("input:checked");
  sayName("");
  if (!name) { sayName(t().addErr.bad_name); return $("addName").focus(); }
  if (!chosen) {  // nothing in the list: Enter looks further; what that finds is picked by hand
    if (!$("addFurther").hidden) return $("addFurther").click();
    say(t().pickSong);
    return ($("addResults").querySelector("input") || $("addSearch")).focus();
  }
  const body = { name, ...chosen.song, ...(addVideo && { video: true }) };
  say("");
  const done = await admin("add", body, "POST", (text, code) => {
    if (code === "bad_name") { sayName(t().addErr[code]); return $("addName").focus(); }
    say(t().addErr[code] || text);
    if (code === "no_lyrics") { addVideo = true; $("addGo").textContent = t().addAsVideo; }  // the same song again, as a video
  });
  if (!done) return;
  $("addDialog").close();
  const place = () => state.queue.findIndex(e => e.id === done.id) + 1;  // not always at the end: say where
  for (let i = 0; i < 20 && done.id && !place(); i++) await new Promise(r => setTimeout(r, 150));
  toast(place() ? t().addedAt(name, place()) : t().added(name), true);
};

// Keyboard, for the laptop by the TV: only while no text field has the focus, and never over a dialog.
const KEYS = [[" ", "space", "pause"], ["s", "S", "skip"], ["r", "R", "restart"], ["d", "D", "defer"], ["u", "U", "undo"], ["n", "N", "add"],
              ["/", "/", "find"], ["[", "[", "earlier"], ["]", "]", "later"], ["?", "?", "help"]];
function showKeys() {
  $("keysList").replaceChildren(...KEYS.flatMap(([, shown, what]) => [el("dt", null, t().keys[shown] || shown), el("dd", null, t().keys[what])]));
  $("keysDialog").showModal();
}
$("keysOpen").onclick = showKeys;
$("keysOn").checked = local("keys") !== "off";
$("keysOn").onchange = e => local("keys", e.target.checked ? "on" : "off");
$("keysClose").onclick = () => $("keysDialog").close();
document.addEventListener("keydown", e => {
  const on = document.activeElement, typing = on?.matches("input:not([type=checkbox]):not([type=radio]):not([type=range]), select, textarea, [contenteditable]");
  const altGr = e.getModifierState?.("AltGraph");  // [ and ] on German, Spanish and French keyboards
  if (local("keys") === "off") return;  // single keys switched off on this computer (they would act on a stray press)
  if ((e.ctrlKey || e.altKey) && !altGr || e.metaKey || typing || !staff || $("panel").hidden || document.querySelector("dialog[open]") || menuOpen()) return;
  const what = KEYS.find(([k]) => k === e.key.toLowerCase())?.[2];
  // Space on a button reached by keyboard presses that button; after a mouse click it pauses, as the list says
  if (!what || (what === "pause" && on?.matches("button, a, input, summary") && focusByKey)) return;
  if (tab !== "tonight" && ["pause", "earlier", "later"].includes(what)) return;  // these act at once: only where the stage is in sight
  e.preventDefault();
  if (offlineSince && what !== "help") return toast(t().offlineSince(clock(offlineSince)));  // the buttons are off: so are their keys
  if (what === "skip" || what === "restart" || what === "defer") { showTab("tonight"); $(what).click(); }
  else if (what === "undo") { if ($("undo").classList.contains("show")) $("undoBtn").click(); }
  else if (what === "pause") { if (!$("pause").disabled) admin("pause", { paused: !state.paused }); }
  else if (what === "add") $("addOpen").click();
  else if (what === "find") { showTab("songs"); $("libraryFind").focus(); }
  else if (what === "earlier" || what === "later") { if (!$(what).disabled) admin("nudge", { delta: what === "earlier" ? 0.1 : -0.1 }); }
  else showKeys();
});

// Undo: 30 s after a change to the line (the PC keeps it 60 s), held while the pointer or the focus is on it. After a
// change made from the keyboard the focus goes to it, so it is one key away, as U is.
let byKey = false, focusByKey = false;  // focusByKey: the focus got where it is from the keyboard, not a click
addEventListener("keydown", () => { byKey = true; }, true);
addEventListener("pointerdown", () => { byKey = false; }, true);
addEventListener("focusin", () => { focusByKey = byKey; }, true);
const UNDO_MS = 30000;
function showUndo(text, undo, label = t().undo) {  // label: what Undo will do, when it is not the exact reverse
  $("undoText").textContent = text; $("undoBtn").textContent = label; $("undoBtn").hidden = false; $("undo").classList.add("show");
  $("undoBtn").onclick = () => { hideUndo(); undo(); };
  clearTimeout(showUndo.h); showUndo.h = setTimeout(hideUndo, UNDO_MS);
  if (byKey) $("undoBtn").focus();
}
function hideUndo() {
  const had = $("undo").contains(document.activeElement);
  $("undo").classList.remove("show"); $("undoBtn").hidden = true; $("undoText").textContent = "";
  if (had) $("addOpen").focus();  // not lost to the page: back to the running order
}
$("undo").addEventListener("pointerenter", () => clearTimeout(showUndo.h));
$("undo").addEventListener("focusin", () => clearTimeout(showUndo.h));
$("undo").addEventListener("pointerleave", () => { if (!$("undo").contains(document.activeElement)) showUndo.h = setTimeout(hideUndo, UNDO_MS); });
$("undo").addEventListener("focusout", () => { showUndo.h = setTimeout(hideUndo, UNDO_MS); });

// What needs someone tonight, from the server: what is wrong, what to do, and a button when one fixes it.
const BAD = new Set(["tv_off", "tv_hidden", "maker_error", "disk_full", "backup_error", "failed"]);  // the night is going wrong: on error paper
function renderAlerts() {
  const say = { tv_off: t().tvOff, tv_hidden: t().tvHidden, tv_silent: t().tvSilent, maker_error: t().makerProblem, disk_full: t().storageFull,
                backup_error: t().backupProblem, auto_off: t().warnAutoOff, library_full: t().warnFull, tv_no_gpu: t().tvNoGpu, tv_slow: t().tvSlow };
  const fix = { tv_off: t().tvOffFix, tv_hidden: t().tvHiddenFix, maker_error: t().makerFix, backup_error: t().backupFix };
  const act = { auto_off: [t().switchOn, () => saveSetting("auto_download", true, true)],
                library_full: [t().openSongs, () => { location.hash = "songs"; }],
                tv_no_gpu: [t().useStill, () => saveSetting("motion", "still")] };
  act.tv_slow = act.tv_no_gpu;
  if (state.power?.tv) act.tv_off = [t().openTv, () => window.open(state.power.tv, "karaoke-tv", "popup,width=1280,height=720")];  // on the PC by the TV; a window, not a tab that other tabs hide
  act.maker_error = act.library_full;
  const list = [...(state.alerts || [])].sort((a, b) => BAD.has(b.kind) - BAD.has(a.kind)), key = JSON.stringify([lang, list, !!state.power?.tv]);  // the worst first
  if ($("alerts").dataset.key === key) return;  // a live region: written only when it changes
  $("alerts").dataset.key = key;
  $("alerts").firstElementChild.replaceChildren(...list.map(a => {
    const failed = a.kind === "failed", li = el("li", `alert ${BAD.has(a.kind) ? "bad" : ""}`);
    const words = typeof say[a.kind] === "function" ? say[a.kind](a.fps) : say[a.kind];  // tv_slow says how slow
    const said = el("div", "said", failed ? t().failedSong(a.name, a.title, /youtube/i.test(a.why || "")) : `${words || a.kind}${a.text ? `: ${a.text}` : ""}`);
    if (fix[a.kind]) said.append(" ", el("span", "fix", fix[a.kind]));
    li.append(said);
    const [label, onclick] = failed ? [t().putBack, () => admin("restore", { id: a.id })] : act[a.kind] || [];
    if (label) { const b = el("button", "btn", label); b.type = "button"; b.onclick = onclick; li.append(b); }
    if (failed) {  // or another song for them: the add dialog with their name in
      const b = el("button", "btn", t().pickAnother(a.name)); b.type = "button";
      b.onclick = () => { $("addOpen").click(); $("addName").value = a.name; $("addSearch").focus(); };
      li.append(b);
    }
    return li;
  }));
  $("alerts").hidden = !list.length;
}

// The bar's status chips: the TV, the song maker and the disk, each in words and colour.
function renderChips() {
  if (!state) return;
  const kinds = new Set((state.alerts || []).map(a => a.kind)), m = state.maker || {}, h = health || {};
  const chips = [
    state.night?.off_in != null ? ["bad", t().chipOffIn(`${Math.floor(state.night.off_in / 60)}:${String(state.night.off_in % 60).padStart(2, "0")}`)] : null,
    state.paused ? ["warn", t().phasePaused] : null,  // seen from any tab
    state.event?.open === false ? ["warn", t().chipClosed] : null,
    kinds.has("tv_off") ? ["bad", t().chipTvOff] : kinds.has("tv_hidden") ? ["bad", t().chipTvHidden] : kinds.has("tv_silent") ? ["warn", t().chipTvSilent] : ["ok", t().chipTvOn],
    h.worker && !h.worker.available ? null : kinds.has("maker_error") ? ["bad", t().makerProblem]  // no maker: said once, on Songs
      : m.wish ? ["ok", t().chipMaking(m.pct || 0)] : ["ok", t().chipMakerIdle],
    kinds.has("disk_full") ? ["bad", t().chipDiskFull] : null,  // the disk only when it is short: the free space is on Songs
  ].filter(Boolean);
  const key = JSON.stringify(chips);
  if ($("chips").dataset.key === key) return;
  $("chips").dataset.key = key;
  $("chips").replaceChildren(...chips.map(([level, text]) => { const li = el("li", null, text); li.dataset.state = level; return li; }));
}

// Logos: a row each, with the look it is for.
function renderLogos() {
  const box = $("logos"), key = JSON.stringify([state.logos, lang]);
  if (box.dataset.key === key || box.querySelector("[data-armed]")) return;  // don't redraw under a pending second tap
  box.dataset.key = key;
  box.replaceChildren(...state.logos.map(e => {
    const li = el("li"), img = el("img", "thumb"), name = e.look ? (t().looks[e.look] || [e.look])[0] : t().everyLook;
    const rm = el("button", "btn", t().remove);
    img.src = `/logo/${encodeURIComponent(e.file)}`; img.alt = "";
    rm.type = "button"; rm.setAttribute("aria-label", `${t().remove}: ${name}`);
    rm.onclick = () => confirmTap(rm, t().removeSure, () => admin("logo", { file: e.file }, "DELETE"));
    li.append(img, el("span", null, name), rm);
    return li;
  }));
}

// Special nights: a row each; every change saves the whole list, like the song lists.
const saveNights = list => saveSetting("nights", list, true);
const tomorrow = () => { const d = new Date(); d.setDate(d.getDate() + 1); return [d.getFullYear(), d.getMonth() + 1, d.getDate()].map(n => String(n).padStart(2, "0")).join("-"); };
function renderNights() {
  const a = document.activeElement, box = $("nights");
  if ((box.contains(a) && a.tagName !== "BUTTON") || box.querySelector("[data-armed]")) return;  // mid-change
  const key = JSON.stringify([state.nights, lang]);
  if (box.dataset.key === key) return;
  box.dataset.key = key;
  box.replaceChildren(...state.nights.map((n, i) => {
    const li = el("li"), day = el("input", "text"), look = el("select"), every = el("label", "check"), yearly = el("input"), rm = el("button", "btn", t().remove);
    day.type = "date"; day.required = true; day.value = n.date; day.setAttribute("aria-label", t().nightDate);
    look.append(...Object.entries(t().looks).map(([v, [name]]) => new Option(name, v))); look.value = n.look; look.setAttribute("aria-label", t().lookPick);
    yearly.type = "checkbox"; yearly.checked = n.yearly;
    every.append(yearly, el("span", null, t().yearly));
    rm.type = "button"; rm.setAttribute("aria-label", `${t().remove}: ${n.date}`);
    const change = edit => saveNights(state.nights.map((m, j) => (j === i ? { ...m, ...edit } : m)));
    day.onchange = () => day.value && change({ date: day.value });
    look.onchange = () => change({ look: look.value });
    yearly.onchange = () => change({ yearly: yearly.checked });
    rm.onclick = () => confirmTap(rm, t().removeSure, () => saveNights(state.nights.filter((_, j) => j !== i)));
    li.append(day, look, every, rm);
    return li;
  }));
}

async function poll() {
  if (poll.active) return;
  poll.active = true;
  try {
    const response = await fetch("/api/state", { headers: { "X-Staff": staff }, signal: timeout(5000) });  // staff also see songs per phone
    if (!response.ok) throw new Error("state");
    poll.lastOk = Date.now();
    state = await response.json(); offlineSince = 0; render();
    if (care && (state.can_make !== false) !== renderCare.maker) renderCare();  // the song maker came or went: Re-time with it
    $("connection").hidden = true; document.body.classList.remove("offline");
    reloadIfUpdated(state.version, !document.activeElement?.matches("input, select") && !document.querySelector("[data-armed]"));
  }
  catch {
    offlineSince = offlineSince || poll.lastOk || Date.now();
    setText($("connection"), t().offlineSince(clock(offlineSince)));
    $("connection").hidden = false; document.body.classList.add("offline");
    // nothing the PC said before still stands: no "TV on", no phase, no time left
    if ($("chips").dataset.key !== "offline") {
      const li = el("li", null, t().chipOffline); li.dataset.state = "off";
      $("chips").dataset.key = "offline"; $("chips").replaceChildren(li);
    }
    $("phase").hidden = $("playhead").hidden = true;
  }
  finally { poll.active = false; }
  if (staff && Date.now() - (poll.healthAt || 0) > 10000) {
    poll.healthAt = Date.now(); loadHealth();
  }
  if (tab === "songs" && !offlineSince) loadCare();
}

async function loadHealth() {
  try {
    const r = await fetch("/api/admin/health", { headers: { "X-Staff": staff }, signal: timeout(5000) });
    if (r.status === 403) return lockUp();  // nothing tried: nothing to send again after the PIN
    if (!r.ok) throw new Error("health");
    const h = health = await r.json();
    renderChips();
    const laptopTv = h.tv.mode === "laptop", when = s => new Intl.DateTimeFormat(lang, { timeStyle: "short" }).format(new Date(s * 1000));
    $("tvStatus").textContent = h.tv.link === false ? t().tvLinkStopped : h.tv.connected ? (h.tv.sound === false ? t().tvSilent : laptopTv ? t().tvOnLaptop : t().tvOn)
      : `${laptopTv ? t().tvOffLaptop : t().tvOff}${h.tv.seen ? ` (${t().tvSince} ${when(h.tv.seen)})` : ""}`;
    $("networkStatus").textContent = `${h.connection.internet ? t().online : t().localOnly}. ${h.connection.lan_url}`;
    $("diskStatus").textContent = h.storage.blocked ? t().storageFull : t().gbFree(h.storage.library_gb, h.storage.free_gb);
    $("workerStatus").textContent = !h.worker.available ? t().workerUnavailable : h.worker.job.wish
      ? t().makingNow(h.worker.job.wish, t().stages[h.worker.job.stage] || h.worker.job.stage, h.worker.job.pct || 0) : t().idleMaker;
    if (h.worker.last_error) $("workerStatus").textContent += ` · ${h.worker.last_error}`;
    if (h.last_night) $("workerStatus").textContent += ` · ${t().lastNight(h.last_night.made)}`;
    const last = h.worker.last_song, clock = s => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
    if (last) $("workerStatus").textContent += ` · ${t().lastSong(clock(last.seconds),
      Object.entries(last.stages).filter(([, v]) => v >= 1).map(([s, v]) => `${t().stages[s] || s} ${clock(v)}`).join(", "))}`;
    $("backupStatus").textContent = h.backup.error ? `${t().backupProblem}: ${h.backup.error}` : h.backup.last_success
      ? `${t().backupOk}: ${new Intl.DateTimeFormat(lang, { dateStyle: "short", timeStyle: "short" }).format(new Date(h.backup.last_success * 1000))}` : t().noBackup;
  } catch {}  // kept as last shown; the next try is in 10 s
}

// Songs: what the song maker is doing, and the songs that need a hand.
let care = null;
let library = { q: "", weak: false, page: 1 }, careRequest = null;
async function loadCare() {
  const { q, weak, page } = library, token = staff;
  const url = `/api/admin/songs?q=${encodeURIComponent(q)}&page=${page}${weak ? "&weak=1" : ""}`;
  if (!token || careRequest?.url === url && careRequest.token === token) return;
  const request = careRequest = { url, token };
  try {
    const r = await fetch(url, { headers: { "X-Staff": token }, signal: timeout(10000) });
    const data = r.ok ? await r.json() : null;
    if (careRequest !== request || staff !== token || q !== library.q || page !== library.page || weak !== library.weak || !data) return;
    if (page > data.songs.pages) {
      library.page = data.songs.pages;
      return loadCare();
    }
    care = data; renderCare();
  } catch {}  // the next poll can retry the same page
  finally { if (careRequest === request) careRequest = null; }
}
// A list redrawn only when what it shows changes: a poll every 2 s mustn't take the focus off a button in it.
function setList(list, key, rows, empty) {
  key = JSON.stringify([lang, key]);
  if (list.dataset.key === key || list.querySelector("[data-armed]")) return;
  list.dataset.key = key;
  list.replaceChildren(...(rows.length ? rows : empty ? [el("li", "empty", empty)] : []));
}
function careRow(label, note, buttons) {
  const li = el("li"), info = el("span", null, label), acts = el("div", "acts");
  info.translate = false;
  if (note) info.append(el("small", null, note));
  acts.append(...buttons);
  li.append(info, acts);
  return li;
}
function careButton(text, onclick, song, label = `${text}: ${song}`) {  // the song's name too, for screen readers
  const b = el("button", "btn", text); b.type = "button"; b.onclick = onclick; b.setAttribute("aria-label", label); return b;
}
function renderCare() {
  if (!care || !state) return;  // not before the state: it says whether this PC can make songs
  const lib = care.library, raise = lib.suggest_gb > lib.limit_gb ? lib.suggest_gb : 0;
  const maker = renderCare.maker = state.can_make !== false;
  $("makeAhead").hidden = !maker;  // no song maker on this PC: nothing to make ahead, and the page says so once
  $("library").textContent = maker ? `${t().library(lib.ready, lib.top_ready, lib.top)} ${t().libraryDisk(Math.round(lib.library_gb * 10) / 10, lib.limit_gb, Math.round(lib.free_gb))} ${t().libraryAuto(lib.auto, lib.per_hour)}`
    : `${t().library(lib.ready, lib.top_ready, lib.top)} ${t().noMakerHere}`;
  $("raiseBox").hidden = !raise;
  $("raiseLimit").textContent = raise ? t().raiseTo(raise) : "";
  $("raiseLimit").onclick = () => saveSetting("library_max_gb", raise, true).then(loadCare);
  const m = care.making;
  const what = m.wish ? m.wish.replace(/^RE(TIME|MAKE) /, "") : "";
  $("makingNow").textContent = m.wish ? t().makingNow(what, t().stages[m.stage] || m.stage, m.pct || 0) : maker ? t().idleMaker : "";
  $("makeProgress").hidden = !m.wish; $("makeProgress").value = m.pct || 0;
  $("nextUp").textContent = care.next.length ? t().nextUp(care.next.slice(0, 3)) : "";
  const after = p => p.then(loadCare, () => {});
  $("ordersTitle").hidden = !care.orders.length;
  setList($("ordersList"), care.orders, care.orders.map(wish => careRow(wish, "", [careButton(t().cancel, () => after(admin("cancel_make", { wish })), wish)])));
  const songs = care.songs;
  setList($("libraryList"), [songs.rows, maker], songs.rows.map(s => {
    const name = `${s.title}, ${s.artist}`;
    const del = careButton(t().del, () => confirmTap(del, t().delSure, () => after(admin("delete_song", { slug: s.slug }))), name);
    del.classList.add("del");  // quieter than Re-time beside it: it throws away minutes of the PC's work
    const retime = maker ? [careButton(t().retime, () => after(admin("retime", { slug: s.slug })), name)] : [];  // no song maker: it would never be done
    return careRow(name, t().timed(s.aligned), [...retime, del]);
  }), t().noneMatch);
  $("libraryPages").textContent = t().pageOf(songs.page, songs.pages, songs.total);
  $("prevPage").disabled = songs.page <= 1; $("nextPage").disabled = songs.page >= songs.pages;
  $("prevPage").hidden = $("nextPage").hidden = songs.pages <= 1;
  setList($("failedList"), care.failed, care.failed.map(s =>
    careRow(`${s.artist} - ${s.title}`, t().why[s.why] || s.why, [careButton(t().retry, () => after(admin("retry", { id: s.id })), `${s.artist} - ${s.title}`)])
  ), t().none);
}
const findLibrary = debounce(() => loadCare(), 250);
$("libraryFind").oninput = e => { library = { ...library, q: e.target.value.trim(), page: 1 }; findLibrary(); };
$("libraryFilter").onchange = e => {
  library = { ...library, weak: e.target.value === "weak", page: 1 }; $("weakNote").hidden = !library.weak; loadCare();
};
$("prevPage").onclick = () => { library.page--; loadCare(); };
$("nextPage").onclick = () => { library.page++; loadCare(); };

// Make songs ahead: search the song list (or type Artist - Title) and put a song on the song maker's list.
let makeSeq = 0;
const makeSay = text => { $("makeMsg").textContent = text; };
async function makeIt(body, name) {
  makeSay("");
  if (await admin("make", body, "POST", (text, code) => makeSay(t().makeErr[code] || text))) { makeSay(t().ordered(name)); loadCare(); }
}
const findToMake = debounce(async text => {
  const my = ++makeSeq;
  const got = text.length < 2 ? null
    : await fetch(`/api/search?q=${encodeURIComponent(text)}`, { signal: timeout(10000) }).then(r => r.ok ? r.json() : null).catch(() => null);
  if (my !== makeSeq) return;
  const rows = (got?.songs || []).slice(0, 8).map(s => {
    const name = `${s.title}, ${s.artist}`, done = s.status === "ready" || s.status === "making";
    const note = { ready: t().stReady, making: t().stMaking(state?.maker?.pct || 0), video: t().stVideo }[s.status] || t().toMake(state?.making_minutes || 6);
    return careRow(name, note, done ? [] : [careButton(t().makeIt, () => makeIt({ catalog_id: s.id }, name), name)]);
  });
  if (/\S\s+-\s+\S/.test(text)) rows.push(careRow(text, "", [careButton(t().makeTyped(text), () => makeIt({ text }, text), text, t().makeTyped(text))]));
  setList($("makeResults"), [text, got], rows);
}, 250);
$("makeSearch").oninput = e => { makeSay(""); findToMake(e.target.value.trim()); };

// The PIN: what went wrong is said under the field; a lock-out counts down, and the button waits with it.
$("showPin").onchange = () => { $("pin").type = $("showPin").checked ? "text" : "password"; };
function lockedOut(secs, scope) {
  const until = Date.now() + secs * 1000, button = $("pinForm").querySelector("button");
  $("pinMsg").textContent = `${t().tooMany}${scope === "phone" ? "" : ` ${t().pcCanUnlock}`}`;
  clearInterval(lockedOut.h);
  const tick = () => {
    const left = Math.ceil((until - Date.now()) / 1000);
    button.disabled = left > 0;
    $("pinWait").textContent = left > 0 ? t().tryAgainIn(`${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`) : "";
    if (left <= 0) { clearInterval(lockedOut.h); $("pinMsg").textContent = ""; }
  };
  tick(); lockedOut.h = setInterval(tick, 1000);
}
$("pinForm").addEventListener("submit", async ev => {
  ev.preventDefault();
  const say = text => { $("pinMsg").textContent = text; $("pin").focus(); };
  const r = await fetch("/api/admin/check", { method: "POST", headers: { "X-Pin": $("pin").value.trim() },
                                               signal: timeout(15000) }).catch(() => null);
  if (!r) return say(t().offline);
  $("pin").value = "";
  if (r.status === 429) { const d = await r.json().catch(() => ({})); return lockedOut(+d.retry_after || 60, d.scope); }
  if (!r.ok) return say(r.status === 409 ? t().pinTooEasy : t().wrongPin);
  staff = (await r.json()).token; store("staff", staff); unlock();  // tonight's token: the PIN isn't kept on the phone
  $("lockMsg").textContent = $("pinMsg").textContent = "";
  if (retry) { const [path, body, method] = retry; retry = null; return admin(path, body, method); }
  $("stageTitle").tabIndex = -1; $("stageTitle").focus({ preventScroll: true }); scrollTo(0, 0);  // who is on stage comes first
});
function unlock() { $("lock").hidden = true; $("panel").hidden = $("tabs").hidden = $("chips").hidden = $("keysHint").hidden = false; showTab(location.hash.slice(1)); poll(); }
$("keysHint").onclick = showKeys;
// the song is chosen at the first tap: if it changes before the second tap, that tap must not skip the new singer
// On stage: a question in line before a skip, a start again or a "come back later", about the singer on stage
// when it was asked. If the song changes meanwhile, the question goes and nothing happens.
let asking = null;
function ask(opener, text, yes, route) {
  const np = state.now_playing;
  if (!np) return;
  asking = { id: np.id, opener, route };
  $("askText").textContent = text(np.name); $("askYes").textContent = yes;
  $("askYes").classList.toggle("main", route !== "skip");  // a skip is never the loud button: "come back later" is kinder
  $("ask").hidden = false; $("askYes").focus({ preventScroll: true }); $("ask").scrollIntoView({ block: "nearest" });
}
function unask(back) {
  if (back && asking) asking.opener.focus();
  asking = null; $("ask").hidden = true;
}
$("askYes").onclick = async () => {
  const a = asking, name = state.now_playing?.name;
  if (!a) return;
  unask();  // first: a second tap must not ask twice
  if (a.route === "defer") return setAside({ id: a.id, name });
  const done = await admin(a.route, { id: a.id });
  if (done?.ok && a.route === "skip") showUndo(t().didSkip(name), () => admin("restore", { id: a.id }), t().putBackNext);  // back as next, not on stage
};
$("askNo").onclick = () => unask(true);
$("ask").onkeydown = e => { if (e.key === "Escape") unask(true); };
$("skip").onclick = () => ask($("skip"), t().askSkip, t().skip, "skip");
$("restart").onclick = () => ask($("restart"), t().askRestart, t().restart, "restart");
$("defer").onclick = () => ask($("defer"), t().askDefer, t().comeBack, "defer");
$("pause").onclick = () => admin("pause", { paused: !state.paused });
$("help").oninput = e => { dragging.help = true; $("helpOut").textContent = `${e.target.value}%`; sendHelp(+e.target.value); };
$("vol").oninput = e => { dragging.vol = true; $("volOut").textContent = `${e.target.value}%`; sendVol(+e.target.value); };
const saveSetting = (key, value, top) => admin("settings", top ? { [key]: value } : { display: { [key]: value } })
  .then(ok => { if (ok) toast(state.now_playing && ["look", "nights", "accent", "icon"].includes(key) ? t().savedLook : t().saved, true); return ok; });
document.querySelectorAll("#screen [data-key], #rules [data-key], .music [data-key]").forEach(el => el.onchange = () => {
  const v = el.type === "checkbox" ? el.checked : el.dataset.top ? +el.value : el.value;
  saveSetting(el.dataset.key, v, el.dataset.top);
});
const sendIdleVol = debounce(v => saveSetting("idle_volume", v / 100, true).finally(() => dragging.idle = false), 300);
$("idleVol").oninput = e => { dragging.idle = true; $("idleVolOut").textContent = `${e.target.value}%`; sendIdleVol(+e.target.value); };
$("idleNext").onclick = () => admin("filler", { action: "next" });
$("danceNow").onclick = () => admin("filler", { action: state.idle.dance ? "stop" : "dance" });
$("danceFreeze").onclick = () => admin("filler", { action: "freeze" });

// The dance songs that are made: a tap starts one, and the dancing goes on after it.
let dances = [];
const plain = s => s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
function renderDances() {
  const words = plain($("danceFind").value).split(/\s+/).filter(Boolean), found = dances.filter(s => words.every(w => plain(`${s.artist} ${s.title}`).includes(w)));
  $("danceList").replaceChildren(...found.map(s => {
    const li = el("li"), b = el("button", "btn quiet", s.title);
    b.type = "button"; b.append(el("small", null, s.artist)); li.append(b);
    b.onclick = async () => { if (await admin("filler", { action: "dance", song: s.id }, "POST", text => { $("danceError").textContent = text; })) $("danceDialog").close(); };
    return li;
  }), ...(found.length ? [] : [el("li", "sub", t().danceNoFind)]));
}
$("danceFind").oninput = renderDances;
$("danceOpen").onclick = async () => {
  const got = await admin("dances", null, "GET");
  if (!got) return;
  dances = got.songs; $("danceFind").value = $("danceError").textContent = ""; renderDances(); $("danceDialog").showModal();
};
$("danceClose").onclick = () => $("danceDialog").close();

// Who dances where: a place, then who stands there. Every tap is saved; the TV changes at once, also in the middle of a dance.
let spot = 1;  // the middle: on a slow computer the only one
const dancerPic = name => { const pic = el(name ? "img" : "b", "pic", name ? null : "?"); if (name) { pic.src = `/static/dancers/cast/${name}.webp`; pic.alt = ""; pic.loading = "lazy"; } else pic.ariaHidden = "true"; return pic; };
function tiles(box, group, list, chosen, pick) {
  const at = box.contains(document.activeElement);
  box.querySelectorAll(".dancer").forEach(n => n.remove());
  box.append(...list.map(([value, name, who, title]) => {
    const tile = el("label", "dancer"), input = el("input"), words = el("span", null, name);
    input.type = "radio"; input.name = group; input.value = value; input.checked = value === chosen; input.onchange = () => pick(value);
    if (title) words.prepend(el("b", null, title));
    tile.append(input, dancerPic(who), words);
    return tile;
  }));
  if (at) box.querySelector("input:checked")?.focus();
}
function renderCrew() {
  if (!$("crewDialog").open || !state) return;
  const now = state.rules.dancers, names = t().dancers, key = JSON.stringify([lang, spot, now]);
  if ($("crewDialog").dataset.key === key) return;
  $("crewDialog").dataset.key = key;
  tiles($("crewPlaces"), "crewPlace", t().crewPlaces.map((title, i) => [String(i), names[now[i]] || t().crewAny, now[i], title]), String(spot), v => { spot = +v; renderCrew(); });
  $("crewFor").textContent = t().crewFor[spot];
  tiles($("crewCast"), "crewWho", [["", t().crewAny, ""], ...Object.entries(names).map(([n, name]) => [n, name, n])], now[spot], who => saveCrew(now.map((n, i) => i === spot ? who : n)));
}
async function saveCrew(who) {
  $("crewError").textContent = "";
  if (!await admin("settings", { dancers: who }, "POST", text => { $("crewError").textContent = text; })) { $("crewDialog").dataset.key = ""; renderCrew(); }  // not saved: back to who really dances
}
$("crewOpen").onclick = () => { $("crewError").textContent = ""; $("crewDialog").showModal(); renderCrew(); };
$("crewClear").onclick = () => saveCrew(["", "", ""]);
$("crewClose").onclick = () => $("crewDialog").close();
$("wifiName").onchange = e => saveSetting("wifi_name", e.target.value.trim(), true);
$("wifiShow").onchange = e => { $("wifiPass").type = e.target.checked ? "text" : "password"; };
$("wifiSave").onclick = () => {  // typed, checked with Show, then saved; the staff page never gets it back
  const v = $("wifiPass").value;
  if (!v) return $("wifiPass").focus();
  saveSetting("wifi_password", v, true).then(ok => { if (ok) { $("wifiPass").value = ""; toast(v.length < 8 ? t().wifiShort : t().wifiSaved, v.length >= 8); } });
};
$("wifiOpen").onclick = () => confirmTap($("wifiOpen"), t().removeSure, () => saveSetting("wifi_password", "", true));
document.querySelectorAll("#nightHours button").forEach(b => b.onclick = () => {
  const ends = state.can_make === false ? 60e3 : b.dataset.hours * 3600e3;  // no song maker: off after the minute's warning
  b.removeAttribute("aria-label");  // the button now says "Press again": read that, not the label from before
  confirmTap(b, t().nightSure(clock(Date.now() + ends), !!state.power?.off), () => admin("goodnight", { action: "start", hours: +b.dataset.hours }));
});
$("nightCancel").onclick = async () => {
  if (await admin("goodnight", { action: "cancel" }) && state.event?.open === false) toast(t().nightStopped, true);
};
const sendDelay = debounce(v => saveSetting("screen_delay_ms", v).finally(() => dragging.delay = false), 300);
$("delay").oninput = e => { dragging.delay = true; $("delayOut").textContent = `${e.target.value} ms`; sendDelay(+e.target.value); };
$("venueName").onchange = e => e.target.value.trim() && saveSetting("pub_name", e.target.value.trim(), true);
$("icon").onchange = e => e.target.value.trim() && saveSetting("icon", e.target.value.trim(), true);
$("accent").onchange = async e => {
  const bg = getComputedStyle(document.documentElement).getPropertyValue("--bg").trim();
  if (await saveSetting("accent", e.target.value, true) && contrast(e.target.value, bg) < 3) toast(t().accentHard);
};
$("accentReset").onclick = () => saveSetting("accent", "", true);
$("tonightLook").onchange = e => admin("tonight", { look: e.target.value }).then(ok => ok && toast(t().saved, true));
$("tonightKeep").onclick = async () => {  // for good: the everyday look, so tonight's own one isn't needed any more
  const look = state.look.night;
  if (await admin("settings", { look }) && await admin("tonight", { look })) toast(t().saved, true);
};
$("oneBackdrop").onchange = e => saveSetting("one_backdrop", e.target.checked);
$("everywhere").onchange = e => saveSetting("theme", e.target.checked ? "venue" : "auto");
// a new night changes nothing tonight: tomorrow, in the everyday look, until staff pick its date and look
$("addNight").onclick = () => saveNights([...state.nights, { date: tomorrow(), look: state.look.look, yearly: true }]);
$("logoFile").onchange = e => {
  const f = e.target.files[0];
  e.target.value = "";  // picking the same file again must still count
  if (f && f.size > 1e6) return toast(t().logoTooBig);
  if (f) admin(`logo?look=${encodeURIComponent($("logoLook").value)}`, f).then(ok => ok && toast(t().saved, true));
};
// Lyrics timing: a tap moves the words a tenth of a second; held down, it keeps going.
function holdRepeat(button, step) {
  let timer = null;
  const stop = () => { clearTimeout(timer); timer = null; };
  button.onpointerdown = e => {
    if (e.button || button.disabled) return;
    step(); stop();
    const again = wait => { timer = setTimeout(() => { if (!button.disabled) { step(); again(200); } }, wait); };
    again(450);
  };
  button.onpointerup = button.onpointerleave = button.onpointercancel = stop;
  button.onclick = e => { if (!e.detail) step(); };  // Enter or Space: the pointer didn't do it already
}
holdRepeat($("earlier"), () => admin("nudge", { delta: 0.1 }));
holdRepeat($("later"), () => admin("nudge", { delta: -0.1 }));
$("asMade").onclick = () => admin("nudge", { reset: true });
$("keyLower").onclick = () => admin("key", { key: (state.now_playing?.key || 0) - 1 });
$("keyHigher").onclick = () => admin("key", { key: (state.now_playing?.key || 0) + 1 });
$("wordsOff").onclick = () => admin("words_off", { off: !state.words_off });
$("syncTest").onclick = () => admin("synctest", { on: !state.synctest });
$("eventToggle").onclick = () => admin("event", { action: state.event?.open === false ? "open" : "close" });
$("stageMusic").onclick = () => state.idle?.music ? admin("filler", { action: "next" }) : saveSetting("idle_music", true, true);
$("showCode").onclick = async () => { if (await admin("showcode", {})) poll(); };
// Words for the room on the TV: typed, or "Last call" (closes requests too) or "Back in 10 minutes" (nobody is called).
$("msgShow").onclick = async () => {
  const text = $("msgText").value.trim();
  if (!text) { toast(t().msgEmpty); return $("msgText").focus(); }
  if (await admin("message", { text })) $("msgText").value = "";
};
$("msgText").addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); $("msgShow").click(); } });
$("msgLastCall").onclick = () => admin("message", { preset: "last_call" });
$("msgBreak").onclick = () => admin("message", { preset: "break" });
$("msgClear").onclick = () => admin("message", { action: "clear" });
$("newEvent").onclick = () => confirmTap($("newEvent"), t().newEventSure(state.queue.length + state.away.length), async () => {
  await admin("event", { action: "start" }); $("newEvent").textContent = t().newEvent;
});
langButtons(Object.keys(WORDS.names), l => { lang = l; local("lang", lang); applyLang(); });
// The venue's languages: the main one, then the others ticked (the TV and the table cards show the first two)
function saveLanguages() {
  const main = $("uiMain").value;
  return saveSetting("ui_languages", [main, ...[...document.querySelectorAll("#uiAlso input:checked")].map(i => i.value).filter(l => l !== main)], true);
}
$("uiMain").onchange = saveLanguages;

applyLang();
if (staff) unlock();
setInterval(() => { if (staff) poll(); }, 2000);
