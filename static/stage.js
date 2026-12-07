// The singer's monitor and the phone sing-along (/stage): the words of the song on stage, in time with the TV, on a dark
// screen. It follows the TV's own position (playhead in /api/state) and never runs the queue. ?delay=<ms>: this
// screen's own lag, when its words come a little early or late.
const $ = id => document.getElementById(id);
const PARAMS = new URLSearchParams(location.search);
const DELAY = (Number(PARAMS.get("delay")) || 0) / 1000;
// a phone that came via the guest page: its own songs, so it can say "you're next" over the words
const TOKEN = PARAMS.has("back") ? (() => { try { return localStorage.getItem("guest_token"); } catch { return null; } })() : null;
let lang = "en", state = null, lines = null, linesFor = null, base = null, shown = null;
const t = () => WORDS.for("guest", lang);
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const setText = (node, text) => { if (node.textContent !== text) node.textContent = text; };

// The TV's position: its time when the answer left the PC, run on by this page's clock. A jump only when off by 0.25 s,
// so the words don't stutter on every poll; frozen while the song is paused or the TV hasn't said.
const clock = (at = performance.now()) => base ? base.t + (base.running ? (at - base.at) / 1000 : 0) : null;
function follow(ph, got) {
  if (!ph) { base = null; return; }
  const t = ph.t + (ph.running ? ph.age : 0);
  if (!base || !ph.running || !base.running || Math.abs(clock(got) - t) > 0.25) base = { t, at: got, running: ph.running };
}

async function poll() {
  try {
    const r = await fetch("/api/state", { signal: timeout(5000), headers: TOKEN ? { "X-Guest-Token": TOKEN } : {} });
    if (!r.ok) throw new Error("state");
    state = await r.json();
    const got = performance.now(), np = state.now_playing;
    lang = [PARAMS.get("lang"), (navigator.language || "").slice(0, 2)].find(l => state.ui_languages.includes(l)) || state.ui_languages[0];
    document.documentElement.lang = lang;
    if (PARAMS.has("back")) {  // a phone sent by the guest page: the way back, which calls you when it's your turn
      const up = !!np?.mine, next = !up && !!state.next_up && !!state.queue.find(e => e.id === state.next_up.id)?.mine;
      const call = up ? t().onNow : next ? t().next : "";
      if (call && call !== poll.call) navigator.vibrate?.(up ? [300, 150, 300] : 250);
      poll.call = call;
      $("back").classList.toggle("call", !!call); $("back").hidden = false;
      setText($("back"), call ? `${call} ${t().stageBack}` : t().stageBack);
    }
    if (np && np.phase !== "video" && linesFor !== np.id) {  // a new song: its words, once
      linesFor = np.id; lines = null; shown = null;
      const l = await fetch("/api/lyrics", { signal: timeout(5000) }).catch(() => null);  // lost: asked again next time
      const data = l?.ok ? await l.json().catch(() => null) : null;
      if (data?.id === np.id) lines = data.lines; else linesFor = null;  // asked too early or too late: again next time
    }
    if (!np) { linesFor = null; lines = null; }
    follow(np && state.playhead?.id === np.id ? state.playhead : null, got);
    $("lost").hidden = true;
  } catch { setText($("lost"), t().stageLost); $("lost").hidden = false; }
}

const wordsOf = line => line.words.length ? line.words : [{ w: line.text, t: line.start }];
function frame() {
  requestAnimationFrame(frame);
  if (!state) return;
  const np = state.now_playing, now = clock(), next = state.queue[0];
  setText($("who"), !np ? (next ? t().stageNext(next.name) : t().stageFree) : np.phase === "callup" ? t().stageUp(np.name) : `${np.name}: ${np.title}`);
  setText($("note"), np?.phase === "video" ? t().stageVideo : np?.phase === "paused" ? t().stagePaused : np && lines && !lines.length ? t().stageNoWords : np && np.phase !== "callup" && !state.playhead ? t().stageWaitTv : "");
  const time = now == null ? null : now + (state.nudge || 0) + DELAY;
  if (!np || np.phase === "callup" || !lines || time == null) {
    if (shown !== -1) { $("lines").replaceChildren(); shown = -1; }
    return;
  }
  let i = lines.findIndex(l => l.end > time);
  if (i < 0) i = lines.length;
  if (i !== shown) {  // the line being sung and the three after it; a phone held upright shows two of them (stage.css)
    shown = i;
    $("lines").replaceChildren(...lines.slice(i, i + 4).map((l, k) => {
      const p = el("p", k ? "line" : "line now");
      p.append(...wordsOf(l).flatMap((w, n) => n ? [" ", el("span", "w", w.w)] : [el("span", "w", w.w)]));
      return p;
    }));
  }
  const line = lines[i], p = $("lines").firstChild;
  if (line && p) p.querySelectorAll(".w").forEach((s, k) => s.classList.toggle("done", time >= wordsOf(line)[k].t));
}

poll(); setInterval(() => document.hidden || poll(), 2000);
requestAnimationFrame(frame);
navigator.wakeLock?.request("screen").catch(() => {});  // https only: on the plain venue address a tablet may still sleep
