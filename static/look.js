// The venue's look on every page: looks.css holds the palettes; this picks one, applies the staff's accent, icon and
// logo, and remembers them so the next visit starts in the venue's look instead of flashing the default first.
// On a special night (look.night) that night's look shows instead, in its own colours: the pub's accent would clash.
function applyVenueLook(look) {
  if (!look) return;
  const key = JSON.stringify(look);
  if (applyVenueLook.key === key) return;  // every poll brings the same look: nothing to redo
  applyVenueLook.key = key;
  const root = document.documentElement, night = look.night !== look.look && look.night;
  root.dataset.look = night || look.look;
  root.toggleAttribute("data-logo", !!look.logo);  // looks.css shows img.logo only then
  document.querySelectorAll("img.logo").forEach(img => { if (look.logo && img.getAttribute("src") !== look.logo) img.src = look.logo; });
  ["--accent", "--on-accent", "--accent-text"].forEach(p => root.style.removeProperty(p));
  // the staff's own colour, if it stands out on this look's background (buttons, chips, the ticket), with text on it
  // that stays readable whatever the colour. As text (links, "Show more") only when it reads: else the text colour.
  const role = name => getComputedStyle(root).getPropertyValue(name).trim();
  if (look.accent && !night && contrast(look.accent, role("--bg")) >= 3) {
    root.style.setProperty("--accent", look.accent);
    root.style.setProperty("--on-accent", contrast(look.accent, "#111111") >= contrast(look.accent, "#FFFFFF") ? "#111111" : "#FFFFFF");
    if (Math.min(contrast(look.accent, role("--bg")), contrast(look.accent, role("--surface"))) < 4.5) root.style.setProperty("--accent-text", "var(--fg)");
  }
  let icon = document.querySelector("link[rel=icon]");
  if (!icon) { icon = document.createElement("link"); icon.rel = "icon"; document.head.append(icon); }
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><text y=".9em" font-size="90">${look.icon}</text></svg>`;
  icon.href = `data:image/svg+xml,${encodeURIComponent(svg)}`;
  const theme = document.querySelector("meta[name=theme-color]");
  if (theme) theme.content = getComputedStyle(root).getPropertyValue("--bg").trim();
  try { localStorage.setItem("look", JSON.stringify(look)); } catch (e) {}
}
// ---------------------------------------------------------------- shared by every page

// WCAG contrast of two #rrggbb colours: 1 (none) up to 21.
function contrast(a, b) {
  const lum = hex => [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map(c => c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4)
    .reduce((sum, c, i) => sum + c * [0.2126, 0.7152, 0.0722][i], 0);
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}
// A request timeout that also works on older iPhones (AbortSignal.timeout came with iOS 16): there, none.
const timeout = ms => AbortSignal.timeout ? AbortSignal.timeout(ms) : undefined;

// A song the list doesn't have: what there is elsewhere, what plays soonest first: made already, then karaoke videos
// (on their turn), then what has to be made. Each is ready to be picked: wish and yt are what /api/wish takes.
async function findElsewhere(text) {
  let got;
  for (let tries = 0; tries < 5; tries++) {  // the PC looks two up at a time: who has to wait asks again by itself
    if (tries) await new Promise(r => setTimeout(r, 1500));
    got = await fetch(`/api/find?q=${encodeURIComponent(text)}`, { signal: timeout(25000) }).then(r => r.json()).catch(() => ({ error: "offline" }));
    if (got.error !== "busy") break;
  }
  if (got.error) return got;
  const made = got.songs.map(s => s.id ? s : { ...s, wish: `${s.artist} - ${s.title}` });
  const videos = got.videos.map(v => ({ wish: text, yt: v.yt, title: v.title, artist: v.by ? `YouTube: ${v.by}` : "YouTube", status: "video" }));
  return { songs: [...made.filter(s => s.status === "ready"), ...videos, ...made.filter(s => s.status !== "ready")] };
}
// Two taps for anything that can't be undone: the first arms the button and says what the second one does.
function confirmTap(button, sureText, action) {
  const disarm = () => {  // the button says its own name again, also after the action ran
    clearTimeout(button.disarm); delete button.dataset.armed; button.classList.remove("armed"); button.textContent = button.dataset.label;
    if (button.dataset.aria) button.setAttribute("aria-label", button.dataset.aria);
  };
  if (button.dataset.armed) {
    if (Date.now() - button.dataset.armed < 600) return;  // the second click of a double-click is not a second thought
    disarm(); return action();
  }
  button.dataset.label = button.textContent; button.dataset.armed = Date.now(); button.classList.add("armed"); button.textContent = sureText;
  if (button.hasAttribute("aria-label")) { button.dataset.aria = button.getAttribute("aria-label"); button.setAttribute("aria-label", sureText); }
  button.disarm = setTimeout(disarm, 3000);
}
// The guest Wi-Fi as a QR code that phones join by scanning (TV and table cards). An open network has no password type.
function wifiCode(w) {
  const esc = s => s.replace(/([\\;,:"])/g, "\\$1");
  return w.password ? `WIFI:T:WPA;S:${esc(w.name)};P:${esc(w.password)};;` : `WIFI:T:nopass;S:${esc(w.name)};;`;
}

try { applyVenueLook(JSON.parse(localStorage.getItem("look"))); } catch (e) {}

// The TV scenes (themes.js) that go with each look, when staff want tonight's theme everywhere: the TV shows another
// one for each song; phones and the staff page keep the first.
const LOOK_THEMES = {
  stage: ["curtain", "spotlight", "ballad", "rock", "cover"], pub: ["brass", "celtic", "knot", "hills", "harp"],
  neon: ["tubes", "neon80s", "disco"], daylight: ["sky", "pop", "cover"], halloween: ["halloween", "graveyard", "webs", "cauldron"],
};

// Tonight's theme in a strip (guests' phones, the staff page): the TV's own backdrop, gentler and without the music.
// The backdrops load the first time a strip is shown, so pages without one stay light. No look: no strip.
let themesLoaded = null;
const banners = new Map();
const loadScript = src => new Promise((ok, fail) => document.head.append(Object.assign(document.createElement("script"), { src, onload: ok, onerror: fail })));
function themeBanner(el, look, still = false) {  // still: one frame, for a page on the PC that draws the TV
  const name = LOOK_THEMES[look]?.[0] || "";
  if ((el.dataset.theme || "") === name) return;
  el.dataset.theme = name;
  banners.get(el)?.stop();
  banners.delete(el);
  el.classList.toggle("live", !!name);
  if (!name) return;
  themesLoaded ||= loadScript("/static/backdrop.js").then(() => loadScript("/static/themes.js"));
  themesLoaded.then(() => {
    if (el.dataset.theme !== name || banners.has(el)) return;  // the look changed again while loading
    const calm = still || matchMedia("(prefers-reduced-motion: reduce)").matches ? "still" : "calm";  // a strip moves slowly, or not at all
    banners.set(el, THEMES[name].start(el, { palette: ["rgb(31,107,74)", "rgb(201,160,69)", "rgb(140,59,42)"], seed: "banner", banner: true, motion: calm }));
    if (!el.dataset.watched) {  // scrolled away: no drawing, for the phone's battery
      el.dataset.watched = "1";
      new IntersectionObserver(([e]) => banners.get(el)?.pause(!e.isIntersecting)).observe(el);
    }
  }, () => { themesLoaded = null; });
}

// Tonight's theme in words too, when staff want it everywhere: what the TV, the table cards, the guests' phones and
// the staff page say in a look's own voice (WORDS.voices). A word a voice leaves out keeps the page's usual one.
let voice = null;  // tonight's: WORDS.voices[look], or null for the usual words
let venueLangs = ["en"];  // the venue's languages (ui_languages); the TV and the table cards say the first two
function useVoice(state) {
  voice = state?.display?.theme === "venue" ? WORDS.voices[state.look.night || state.look.look] || null : null;
  if (state?.ui_languages) venueLangs = state.ui_languages;
}
// A page's words in one language with tonight's voice laid over them.
const voicedWords = new WeakMap();
function voiced(words, lang) {
  const own = voice?.[lang];
  if (!own) return words;
  if (!voicedWords.has(words)) voicedWords.set(words, new Map());
  const mine = voicedWords.get(words);
  if (!mine.has(own)) mine.set(own, { ...words, ...own });
  return mine.get(own);
}
// One of the TV's and table cards' words (WORDS.tv) in the venue's first two languages, in tonight's voice.
function both(key, ...args) {
  return venueLangs.slice(0, 2).map(l => { const w = voiced(WORDS.for("tv", l), l)[key]; return typeof w === "function" ? w(...args) : w; });
}
// [data-say] elements say both languages: on two lines (data-join="br") or with " / " between. data-arg goes to a
// word that needs a number or an address.
function speak() {
  document.querySelectorAll("[data-say]").forEach(n => {
    const arg = n.dataset.arg, said = both(n.dataset.say, /^\d+$/.test(arg) ? +arg : arg), br = n.dataset.join === "br";  // a count is a number
    if (n.textContent === said.join(br ? "" : " / ")) return;
    n.replaceChildren(...(br ? said.flatMap((s, i) => i ? [document.createElement("br"), s] : [s]) : [said.join(" / ")]));
  });
}

// The language buttons: one per language offered, none when there is only one; choose(lang) when one is tapped.
function langButtons(langs, choose) {
  const box = document.querySelector(".lang");
  if (box.dataset.langs === String(langs)) return;
  box.dataset.langs = String(langs);
  box.hidden = langs.length < 2;
  box.replaceChildren(...langs.map(l => {
    const b = Object.assign(document.createElement("button"), { type: "button", lang: l, title: WORDS.names[l], textContent: l.toUpperCase() });
    b.dataset.lang = l; b.onclick = () => choose(l); b.setAttribute("aria-label", `${l.toUpperCase()} ${WORDS.names[l]}`);  // "DE Deutsch": the name, after what is seen
    b.setAttribute("aria-pressed", l === document.documentElement.lang);  // the page's language is on at the start
    return b;
  }));
}

// After an update, open pages load the new version by themselves, but only when that interrupts nobody (safe).
let pageVersion = null;
function reloadIfUpdated(version, safe) {
  if (pageVersion === null) pageVersion = version;
  else if (version !== pageVersion && safe) location.reload();
}
