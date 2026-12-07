// The printables: four table cards (each in one of the venue's languages), the staff sheet and a poster with the code.
// Nothing shows, so nothing prints, until the venue's details have loaded: a half-blank card is worse than none.
const $ = id => document.getElementById(id);
const qr = (node, text) => { const q = qrcode(0, "M"); q.addData(text); q.make(); node.innerHTML = q.createSvgTag({ cellSize: 1, margin: 4, scalable: true }); };
const word = (page, l, key, ...args) => { const w = voiced(WORDS.for(page, l), l)[key]; return typeof w === "function" ? w(...args) : w; };
// Long text (a venue's name, a Wi-Fi password) gets smaller until it fits: never cut off.
function fit(node, oneLine = false, min = 5) {  // one line: only its width counts (a tall face pokes out of its line box)
  let size = parseFloat(getComputedStyle(node).fontSize);
  while (((!oneLine && node.scrollHeight > node.clientHeight + 1) || node.scrollWidth > node.clientWidth + 1) && size > min) {
    size -= 0.5; node.style.fontSize = `${size}px`;
  }
}
$("printBtn").onclick = () => print();

fetch("/api/state").then(r => { if (!r.ok) throw new Error(r.status); return r.json(); }).then(s => {
  useVoice(s);  // tonight's words when staff want the theme everywhere
  const staffLang = s.ui_languages[0], cardLangs = venueLangs.slice(0, 2), sw = key => word("staff", staffLang, key);
  document.documentElement.lang = staffLang;
  document.title = `${s.pub_name}: ${sw("printTitle")}`;
  $("printBtn").textContent = sw("printNow"); $("pagesText").textContent = sw("printPages");
  const address = s.join_url.replace(/^https?:\/\//, "").replace(/\/$/, "");
  const wifi = s.wifi.name ? (s.wifi.password ? `${s.wifi.name} / ${s.wifi.password}` : s.wifi.name) : "";

  // the table cards: card 1 and 3 in the venue's first language, 2 and 4 in its second
  const pattern = $("cardPattern");
  for (let i = 0; i < 4; i++) {
    const l = cardLangs[i % cardLangs.length], card = pattern.content.firstElementChild.cloneNode(true);
    card.lang = l;
    const args = { cardLimit: [s.songs_per_singer], cardCallUp: [s.upnext_seconds], cardReady: [s.making_minutes] };
    card.querySelectorAll("[data-word]").forEach(n => { n.textContent = word("tv", l, n.dataset.word, ...(args[n.dataset.word] || [])); });
    card.querySelector(".pub").textContent = s.pub_name;
    qr(card.querySelector(".joinQr"), s.join_url);
    card.querySelector(".joinCap").textContent = address;
    if (wifi) { qr(card.querySelector(".wifiQr"), wifiCode(s.wifi)); card.querySelector(".wifiCap").textContent = wifi; }
    else { card.querySelector(".wifiFig").remove(); card.querySelector(".wifiStep").remove(); card.querySelector(".joinNum").remove(); }
    $("cards").append(card);
  }

  // the staff sheet, in the venue's main language
  const admin = s.join_url.replace(/\/?$/, "/admin");
  for (const id of ["sheetTitle", "sheetPhone", "sheetPin", "sheetProblems", "probStart", "fixStart", "probSound", "fixSound",
                    "probPhones", "fixPhones", "sheetMore"]) $(id).textContent = sw(id);
  qr($("adminQr"), admin);
  $("adminUrl").textContent = admin.replace(/^https?:\/\//, "");
  $("sheetVersion").textContent = `Pub Karaoke ${s.app_version}`;

  // the poster: the code at 160 mm, and how long it works
  $("posterName").textContent = s.pub_name;
  $("posterScan").textContent = both("tvScan").join(" / ");
  qr($("posterQr"), s.join_url);
  $("posterUrl").textContent = address;
  const when = /\.trycloudflare\.com/.test(s.join_url) ? both("posterTonight")  // the free internet link changes at each start
    : /^http:\/\/[\d.]+[:/]/.test(s.join_url) && s.wifi.name ? both("posterWifi", s.wifi.name) : [];  // the venue's Wi-Fi only
  $("posterWhen").textContent = when.join(" / ");

  applyVenueLook(s.look);  // after the cards exist: it sets every logo
  document.body.classList.add("ready");
  return document.fonts.ready.then(() => {  // measured in the real faces: a font that arrives late makes text longer
    document.querySelectorAll(".card").forEach(card => fit(card));
    fit($("posterName"), true); fit($("posterUrl"), true);
    $("printBtn").disabled = false;
  });
}).catch(() => {  // nothing to print: say what to do instead, in English and the browser's language
  venueLangs = [...new Set(["en", (navigator.language || "").slice(0, 2)])].filter(l => l in WORDS.names);
  $("printBtn").hidden = true; $("pagesText").hidden = true;
  document.body.prepend(Object.assign(document.createElement("p"), { className: "noprint failed", role: "alert", textContent: both("cardFailed").join(" / ") }));
});
