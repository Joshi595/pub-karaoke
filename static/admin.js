const T = {
  en: { title: "Karaoke staff", pinText: "Enter the staff PIN.", pin: "PIN", unlock: "Unlock", wrongPin: "Wrong PIN.", locked: "Too many wrong PINs. Wait a minute.",
        pinTooEasy: "From the internet, the staff page needs its own PIN. On the laptop, change \"pin\" in settings.json from 1234 and restart the app.",
        nobody: "Nobody is singing", idle: "The TV will start the next song by itself.",
        skip: "Skip", skipSure: "Tap again to skip", restart: "Start again", restartSure: "Tap again to start over", pause: "Pause", resume: "Resume",
        help: "Help vocals", helpNote: "The original singer, quietly underneath. Saved for this song.", volume: "Volume",
        upNext: "Up next", empty: "Nobody is waiting.", playNext: "Play next", remove: "Remove", removeSure: "Tap again", removePhone: n => `All ${n} from this phone`,
        pinnedNote: "Plays next", offline: "Can't reach the karaoke laptop.",
        lyricsTiming: "Lyrics timing", earlier: "Earlier", later: "Later", inTime: "as made",
        nudged: s => `${Math.abs(s).toFixed(1)} s ${s > 0 ? "earlier" : "later"}`,
        nudgeNote: "If the words light up before or after the singing. Saved for this song.",
        venue: "Venue look", venueName: "Name on the screens", lookPick: "Look", accent: "Accent colour", accentReset: "Use the look's own",
        icon: "Icon", iconNote: "One emoji, shown in browser tabs.", shelvesPick: "Song lists on guests' phones",
        logo: "Logos", logoFor: "Add a logo for", everyLook: "Every look", logoFile: "Logo picture",
        logoNote: "JPG, PNG or WebP, up to 1 MB. Give a look logos of its own (Halloween ones, say): on those nights they show instead, and the TV changes between them with each song.",
        bad_image: "That file isn't a JPG, PNG or WebP picture.", too_large: "That picture is too big: 1 MB at most.", logoTooBig: "That picture is over 1 MB. Save it smaller and try again.",
        too_many_logos: "That's 12 logos already. Remove one first.",
        nights: "Special nights", nightsNote: "On these dates every screen switches to that look by itself, from 6 am until 6 am the next morning.",
        addNight: "Add a night", yearly: "Every year", nightDate: "Date of the night",
        themeTitle: "Tonight's theme", everyday: name => `${name} (everyday)`,
        tonightNote: (same, everyday) => same ? "Your everyday look. Change it for good, or plan nights like Halloween, under Venue look."
                                              : `For tonight only: from 6 am it's ${everyday} again.`,
        everywhere: "Use it everywhere: for every song on the TV, on the guests' phones, and in what the screens say",
        looks: { stage: ["Stage", "Velvet and a spotlight"], pub: ["Pub", "Bottle green and brass"], neon: ["Neon", "A late-night sign"], daylight: ["Daylight", "Bright, for daytime"],
                 halloween: ["Halloween", "Pumpkins, bats and a full moon"] },
        shelf: { ready: "Ready now", here: "Popular here", top: "Top hits", classics: "Crowd favourites", irish: "Irish", german: "German",
                 schlager: "Schlager", "80s": "80s", rock: "Rock", country: "Country", duets: "Duets" },
        screen: "TV screen", layout: "Lyrics style", highlight: "Highlight", size: "Text size", position: "Position",
        theme: "Song look", nextLine: "Show the next line", dots: "Countdown dots before each verse", band: "Dark band behind the lyrics",
        delay: "Screen delay", delayNote: "Set once with the sync test: the TV picture and the speakers each add their own delay.",
        syncStart: "Start sync test", syncStop: "Stop sync test", preview: "Preview", rules: "Rules", perSinger: "Songs one person may have waiting",
        bad_setting: "That setting wasn't saved.",
        hideExplicit: "Hide songs marked explicit",
        autoDownload: "Make likely songs while the laptop is idle", diskLimit: "Stop making new songs when they use",
        languages: "Song languages guests can find (none ticked = all)",
        langNames: { English: "English", German: "German", French: "French", Spanish: "Spanish", Italian: "Italian", Dutch: "Dutch", Portuguese: "Portuguese" },
        songCare: "Songs", idleMaker: "The song maker has nothing to do.",
        makingNow: (what, stage, pct) => `Making ${what}: ${stage}, ${pct}%`,
        stages: { starting: "starting", lyrics: "finding the lyrics", search: "finding the recording", download: "downloading",
                  separate: "removing the vocals", timing: "timing the words", finish: "finishing" },
        nextUp: list => `Next: ${list.join(" · ")}`,
        weakTitle: "Timing may be off", weakNote: "Fewer than half of the lines were timed by ear. Re-time them, or delete the song and pick it again.",
        failedTitle: "Couldn't be made", why: { no_lyrics: "No timed lyrics anywhere", failed: "No matching recording found" },
        retime: "Re-time", del: "Delete", delSure: "Tap again", retry: "Try again", none: "None.", timed: p => p == null ? "Made before timing was checked" : `${Math.round(p * 100)}% timed by ear`,
        opts: { layout: { auto: "From the song's look", classic: "Two lines", scroll: "Scrolling", bigline: "One big line", ball: "Bouncing ball" },
                library_max_gb: { 5: "5 GB", 10: "10 GB", 20: "20 GB", 50: "50 GB", 100: "100 GB", 200: "200 GB", 500: "500 GB", 1000: "1000 GB", 2000: "2000 GB" },
                upnext_seconds: { 10: "10 s", 15: "15 s", 20: "20 s", 30: "30 s", 45: "45 s", 60: "60 s" },
                interlude_seconds: { 0: "Off", 5: "5 s", 10: "10 s", 15: "15 s", 20: "20 s", 30: "30 s" },
                max_wait_seconds: { 0: "Play it at once", 30: "30 s", 60: "1 min", 90: "1.5 min", 120: "2 min", 180: "3 min", 300: "5 min" },
                highlight: { auto: "From the song's look", wipe: "Colour wipe", glow: "Glow", pop: "Pop" },
                size: { S: "Small", M: "Medium", L: "Large", XL: "Extra large" }, position: { middle: "Middle", lower: "Lower third" },
                theme: { auto: "Matches each song", venue: "Tonight's theme", celtic: "Irish", neon80s: "80s neon", disco: "Disco", rock: "Rock", ballad: "Ballad", pop: "Pop", cover: "Album colours", halloween: "Halloween" } } },
  de: { title: "Karaoke-Personal", pinText: "Gib die Personal-PIN ein.", pin: "PIN", unlock: "Entsperren", wrongPin: "Falsche PIN.", locked: "Zu viele falsche PINs. Bitte eine Minute warten.",
        pinTooEasy: "Über das Internet braucht die Personal-Seite eine eigene PIN. Auf dem Laptop in settings.json \"pin\" von 1234 ändern und die App neu starten.",
        nobody: "Gerade singt niemand", idle: "Der Fernseher startet den nächsten Song von selbst.",
        skip: "Überspringen", skipSure: "Nochmal tippen zum Überspringen", restart: "Von vorn", restartSure: "Nochmal tippen: von vorn", pause: "Pause", resume: "Weiter",
        help: "Hilfsgesang", helpNote: "Der Originalgesang, leise im Hintergrund. Wird für diesen Song gespeichert.", volume: "Lautstärke",
        upNext: "Als Nächstes", empty: "Niemand wartet.", playNext: "Als Nächstes", remove: "Entfernen", removeSure: "Nochmal tippen", removePhone: n => `Alle ${n} von diesem Handy`,
        pinnedNote: "Kommt als Nächstes", offline: "Keine Verbindung zum Karaoke-Laptop.",
        lyricsTiming: "Text-Timing", earlier: "Früher", later: "Später", inTime: "wie erstellt",
        nudged: s => `${Math.abs(s).toFixed(1).replace(".", ",")} s ${s > 0 ? "früher" : "später"}`,
        nudgeNote: "Wenn die Wörter vor oder nach dem Gesang aufleuchten. Wird für diesen Song gespeichert.",
        venue: "Aussehen", venueName: "Name auf den Bildschirmen", lookPick: "Stil", accent: "Akzentfarbe", accentReset: "Farbe des Stils",
        icon: "Symbol", iconNote: "Ein Emoji, erscheint im Browser-Tab.", shelvesPick: "Songlisten auf den Handys der Gäste",
        logo: "Logos", logoFor: "Logo hinzufügen für", everyLook: "Alle Stile", logoFile: "Logo-Bild",
        logoNote: "JPG, PNG oder WebP, bis 1 MB. Ein Stil kann eigene Logos haben (z. B. für Halloween): an solchen Abenden erscheinen sie stattdessen, und der Fernseher wechselt bei jedem Song.",
        bad_image: "Diese Datei ist kein JPG-, PNG- oder WebP-Bild.", too_large: "Das Bild ist zu groß: höchstens 1 MB.", logoTooBig: "Das Bild ist größer als 1 MB. Bitte kleiner speichern und nochmal versuchen.",
        too_many_logos: "Schon 12 Logos. Bitte erst eins entfernen.",
        nights: "Besondere Abende", nightsNote: "An diesen Tagen wechseln alle Bildschirme von selbst zu diesem Stil, von 6 Uhr bis 6 Uhr am nächsten Morgen.",
        addNight: "Abend hinzufügen", yearly: "Jedes Jahr", nightDate: "Datum des Abends",
        themeTitle: "Thema heute Abend", everyday: name => `${name} (sonst)`,
        tonightNote: (same, everyday) => same ? "Euer gewohnter Stil. Dauerhaft ändern oder Abende wie Halloween planen: unter Aussehen."
                                              : `Nur für heute Abend: ab 6 Uhr wieder ${everyday}.`,
        everywhere: "Überall verwenden: für jeden Song am Fernseher, auf den Handys der Gäste und in den Texten der Bildschirme",
        looks: { stage: ["Bühne", "Samt und Scheinwerfer"], pub: ["Pub", "Flaschengrün und Messing"], neon: ["Neon", "Leuchtreklame bei Nacht"], daylight: ["Tageslicht", "Hell, für tagsüber"],
                 halloween: ["Halloween", "Kürbisse, Fledermäuse und Vollmond"] },
        shelf: { ready: "Sofort singbar", here: "Beliebt hier", top: "Top-Hits", classics: "Publikumslieblinge", irish: "Irisch", german: "Deutsch",
                 schlager: "Schlager", "80s": "80er", rock: "Rock", country: "Country", duets: "Duette" },
        screen: "Fernseher", layout: "Textdarstellung", highlight: "Hervorhebung", size: "Schriftgröße", position: "Position",
        theme: "Song-Stil", nextLine: "Nächste Zeile zeigen", dots: "Countdown-Punkte vor jeder Strophe", band: "Dunkles Band hinter dem Text",
        delay: "Bildverzögerung", delayNote: "Einmal mit dem Synchrontest einstellen: Fernseher und Boxen haben jeweils eine eigene Verzögerung.",
        syncStart: "Synchrontest starten", syncStop: "Synchrontest beenden", preview: "Vorschau", rules: "Regeln", perSinger: "Songs, die eine Person gleichzeitig eintragen darf",
        bad_setting: "Diese Einstellung wurde nicht gespeichert.",
        hideExplicit: "Songs mit anstößigem Text ausblenden",
        autoDownload: "Wahrscheinliche Songs vorbereiten, wenn der Laptop nichts zu tun hat", diskLimit: "Keine neuen Songs mehr, wenn sie belegen",
        languages: "Sprachen, die Gäste finden (nichts angehakt = alle)",
        langNames: { English: "Englisch", German: "Deutsch", French: "Französisch", Spanish: "Spanisch", Italian: "Italienisch", Dutch: "Niederländisch", Portuguese: "Portugiesisch" },
        songCare: "Songs", idleMaker: "Der Song-Macher hat gerade nichts zu tun.",
        makingNow: (what, stage, pct) => `Wird gemacht: ${what}: ${stage}, ${pct} %`,
        stages: { starting: "startet", lyrics: "sucht den Text", search: "sucht die Aufnahme", download: "lädt herunter",
                  separate: "entfernt den Gesang", timing: "timt die Wörter", finish: "schließt ab" },
        nextUp: list => `Danach: ${list.join(" · ")}`,
        weakTitle: "Timing evtl. ungenau", weakNote: "Weniger als die Hälfte der Zeilen wurde nach Gehör getimt. Neu timen, oder den Song löschen und neu wählen.",
        failedTitle: "Konnte nicht gemacht werden", why: { no_lyrics: "Nirgends getimter Text", failed: "Keine passende Aufnahme gefunden" },
        retime: "Neu timen", del: "Löschen", delSure: "Nochmal tippen", retry: "Nochmal versuchen", none: "Keine.", timed: p => p == null ? "Vor der Timing-Prüfung gemacht" : `${Math.round(p * 100)} % nach Gehör getimt`,
        opts: { layout: { auto: "Passend zum Song", classic: "Zwei Zeilen", scroll: "Laufend", bigline: "Eine große Zeile", ball: "Hüpfender Ball" },
                library_max_gb: { 5: "5 GB", 10: "10 GB", 20: "20 GB", 50: "50 GB", 100: "100 GB", 200: "200 GB", 500: "500 GB", 1000: "1000 GB", 2000: "2000 GB" },
                upnext_seconds: { 10: "10 s", 15: "15 s", 20: "20 s", 30: "30 s", 45: "45 s", 60: "60 s" },
                interlude_seconds: { 0: "Aus", 5: "5 s", 10: "10 s", 15: "15 s", 20: "20 s", 30: "30 s" },
                max_wait_seconds: { 0: "Sofort abspielen", 30: "30 s", 60: "1 Min.", 90: "1,5 Min.", 120: "2 Min.", 180: "3 Min.", 300: "5 Min." },
                highlight: { auto: "Passend zum Song", wipe: "Farbverlauf", glow: "Leuchten", pop: "Hüpfen" },
                size: { S: "Klein", M: "Mittel", L: "Groß", XL: "Sehr groß" }, position: { middle: "Mitte", lower: "Unteres Drittel" },
                theme: { auto: "Passend zu jedem Song", venue: "Thema des Abends", celtic: "Irisch", neon80s: "80er-Neon", disco: "Disco", rock: "Rock", ballad: "Ballade", pop: "Pop", cover: "Albumfarben", halloween: "Halloween" } } },
};
Object.assign(T.en, { eventTitle: "Tonight's event", newEvent: "Start a fresh night", newEventSure: "Tap again to clear the queue",
  closeRequests: "Close requests", openRequests: "Reopen requests", requestOpen: "Requests open", requestClosed: "Requests closed",
  healthTitle: "System status", failedAction: "The change did not complete. Check the connection and try again.",
  storageFull: "Storage is full. Free some disk space before preparing more songs.", backupProblem: "Backup needs attention", backupOk: "Last backup",
  noBackup: "No successful backup yet", online: "Internet link connected", localOnly: "Local access only — internet link unavailable", workerUnavailable: "Song maker is not installed",
  tvOn: "TV screen connected", tvOnLaptop: "TV laptop connected", tvOff: "TV screen not connected", tvOffLaptop: "TV laptop not connected: is it on, and on the staff network?", tvSince: "last seen",
  tvLinkStopped: "The TV laptop's link has stopped: close the karaoke window on the PC and start it again",
  tvSilent: "TV screen connected, but silent: click it once, or press a key on its keyboard, so it can play sound" });
Object.assign(T.de, { eventTitle: "Heutiger Abend", newEvent: "Neuen Abend starten", newEventSure: "Nochmal tippen: Warteschlange löschen",
  closeRequests: "Songwünsche schließen", openRequests: "Songwünsche wieder öffnen", requestOpen: "Songwünsche offen", requestClosed: "Songwünsche geschlossen",
  healthTitle: "Systemstatus", failedAction: "Die Änderung wurde nicht abgeschlossen. Verbindung prüfen und erneut versuchen.",
  storageFull: "Speicher voll. Vor weiteren Songs bitte Speicherplatz freigeben.", backupProblem: "Sicherung benötigt Aufmerksamkeit", backupOk: "Letzte Sicherung",
  noBackup: "Noch keine erfolgreiche Sicherung", online: "Internetverbindung aktiv", localOnly: "Nur lokaler Zugriff — Internetlink nicht verfügbar", workerUnavailable: "Song-Macher ist nicht installiert",
  tvOn: "Fernseh-Bildschirm verbunden", tvOnLaptop: "TV-Laptop verbunden", tvOff: "Fernseh-Bildschirm nicht verbunden", tvOffLaptop: "TV-Laptop nicht verbunden: ist er an und im Personal-Netz?", tvSince: "zuletzt gesehen",
  tvLinkStopped: "Die Verbindung zum TV-Laptop ist ausgefallen: das Karaoke-Fenster am PC schließen und neu starten",
  tvSilent: "Fernseh-Bildschirm verbunden, aber stumm: einmal darauf klicken oder eine Taste drücken, damit er Ton abspielen kann" });

const $ = id => document.getElementById(id);
const minutes = secs => Math.max(1, Math.ceil(secs / 60));
Object.assign(T.en, { saved: "Saved.", gbFree: (used, free) => `${used} GB used, ${free} GB free`,
  notSaved: "Changed for tonight, but the PC couldn't save it, so it is lost when the app restarts. Is the disk full?",
  lockedFor: (secs, scope) => `Too many wrong PINs. Try again in ${minutes(secs)} min.${scope === "phone" ? "" : " The karaoke PC itself can still unlock."}`,
  accentHard: "That colour is hard to see on this look, so the look's own colour stays. Pick a lighter or brighter one.",
  in_use: "Another program has that song's files open, so it wasn't deleted. Close it, or restart the PC, and try again.",
  music: "Music between singers", idleMusicOn: "Play made songs while nobody is on stage", idleVolume: "Music volume",
  idleLyrics: "Show its words on the TV", idleNext: "Next track", idlePlaying: (title, artist) => `Playing: ${title}, ${artist}`,
  library: (ready, made, top) => `${ready === 1 ? "1 song" : `${ready} songs`} ready. Of the ${top} most popular songs guests can pick, ${made} are ready.`,
  libraryDisk: (used, limit, free) => `Songs use ${used} of ${limit} GB. ${free} GB free on the disk.`,
  libraryAuto: (on, perHour) => on ? `New songs are made while nobody sings, about ${perHour} an hour, whenever the app is open.`
                                   : "Songs are not made ahead: switch it on under Rules.",
  raiseTo: gb => `Raise the limit to ${gb} GB`, lastSong: (total, parts) => `Last song ${total}: ${parts}`,
  warnAutoOff: "Songs are not made ahead while nobody sings, so guests will wait for most songs. Switch it on under Rules.",
  warnFull: "The songs have reached their disk limit, so guests will wait for most new songs. Raise it under Songs.",
  goodNight: "Good night", nightNote: off => off
    ? "At closing time: closes requests, stops the music and makes popular songs with all of this PC's power, then switches the PC off. You can stop that in its last minute."
    : "At closing time: closes requests, stops the music and makes popular songs with all of this PC's power.",
  nightHours: h => h === 1 ? "1 hour" : `${h} hours`, nightSure: "Tap again to start",
  nightMaking: (made, until) => `Making songs until ${until}: ${made} made so far.`,
  nightOff: secs => `This PC switches off in ${secs} s.`, keepOn: "Stop: keep the PC on",
  queue_busy: "Someone is singing or waiting: finish the queue first.",
  local_only: "Only on the venue's network or at the PC itself, not over the internet link.",
  lastNight: made => `After closing last night, ${made === 1 ? "1 song was" : `${made} songs were`} made.`,
  callUp: "Seconds to get to the mic", interlude: "Card between two songs (join code, who's next)",
  videoWait: "Without the song maker: wait before a karaoke video plays",
  network: "Guest Wi-Fi", wifiName: "Wi-Fi name", wifiPass: "New Wi-Fi password",
  wifiSet: "A password is set. Type a new one to change it.", wifiNone: "No password: an open network.", wifiOpen: "Remove the password",
  wifiNote: "Shown as a QR code on the TV and the table cards. Never sent over the internet link.",
  wifiShort: "Most Wi-Fi passwords have 8 characters or more: check it on the router." });
Object.assign(T.de, { saved: "Gespeichert.", gbFree: (used, free) => `${used} GB belegt, ${free} GB frei`,
  notSaved: "Für heute Abend geändert, aber der PC konnte es nicht speichern. Nach einem Neustart ist es weg. Ist die Festplatte voll?",
  lockedFor: (secs, scope) => `Zu viele falsche PINs. In ${minutes(secs)} Min. nochmal versuchen.${scope === "phone" ? "" : " Am Karaoke-PC selbst geht es weiterhin."}`,
  accentHard: "Diese Farbe ist auf diesem Look schwer zu sehen, daher bleibt die Farbe des Looks. Wähl eine hellere oder kräftigere.",
  in_use: "Ein anderes Programm hat Dateien dieses Songs offen, darum wurde er nicht gelöscht. Programm schließen oder den PC neu starten und nochmal versuchen.",
  music: "Musik zwischen den Auftritten", idleMusicOn: "Fertige Songs spielen, solange niemand auf der Bühne ist", idleVolume: "Lautstärke der Musik",
  idleLyrics: "Text dazu am Fernseher zeigen", idleNext: "Nächster Titel", idlePlaying: (title, artist) => `Läuft: ${title}, ${artist}`,
  library: (ready, made, top) => `${ready === 1 ? "1 Song" : `${ready} Songs`} fertig. Von den ${top} beliebtesten Songs, die Gäste wählen können, sind ${made} fertig.`,
  libraryDisk: (used, limit, free) => `Die Songs belegen ${String(used).replace(".", ",")} von ${limit} GB. ${String(free).replace(".", ",")} GB frei auf der Festplatte.`,
  libraryAuto: (on, perHour) => on ? `Neue Songs entstehen, solange niemand singt und die App offen ist: etwa ${perHour} pro Stunde.`
                                   : "Es werden keine Songs vorbereitet: unter Regeln einschalten.",
  raiseTo: gb => `Grenze auf ${gb} GB erhöhen`, lastSong: (total, parts) => `Letzter Song ${total}: ${parts}`,
  warnAutoOff: "Es werden keine Songs vorbereitet, solange niemand singt, darum warten Gäste bei den meisten Songs. Unter Regeln einschalten.",
  warnFull: "Die Songs haben ihre Speichergrenze erreicht, darum warten Gäste bei den meisten neuen Songs. Unter Songs erhöhen.",
  goodNight: "Gute Nacht", nightNote: off => off
    ? "Zum Feierabend: schließt die Songwünsche, stoppt die Musik und macht beliebte Songs mit der ganzen Kraft dieses PCs, danach schaltet er sich aus. In der letzten Minute lässt sich das noch abbrechen."
    : "Zum Feierabend: schließt die Songwünsche, stoppt die Musik und macht beliebte Songs mit der ganzen Kraft dieses PCs.",
  nightHours: h => h === 1 ? "1 Stunde" : `${h} Stunden`, nightSure: "Nochmal tippen zum Starten",
  nightMaking: (made, until) => `Songs werden bis ${until} Uhr gemacht: ${made} bisher.`,
  nightOff: secs => `Dieser PC schaltet sich in ${secs} s aus.`, keepOn: "Stopp: PC anlassen",
  queue_busy: "Jemand singt oder wartet noch: erst die Warteschlange beenden.",
  local_only: "Nur im Netz des Lokals oder am PC selbst, nicht über die Internetverbindung.",
  lastNight: made => `Nach Feierabend letzte Nacht ${made === 1 ? "wurde 1 Song" : `wurden ${made} Songs`} gemacht.`,
  callUp: "Sekunden bis zum Mikro", interlude: "Karte zwischen zwei Songs (Beitritts-Code, wer als Nächstes dran ist)",
  videoWait: "Ohne Song-Macher: Wartezeit, bevor ein Karaoke-Video läuft",
  network: "Gäste-WLAN", wifiName: "WLAN-Name", wifiPass: "Neues WLAN-Passwort",
  wifiSet: "Ein Passwort ist gesetzt. Zum Ändern ein neues eingeben.", wifiNone: "Kein Passwort: ein offenes Netz.", wifiOpen: "Passwort entfernen",
  wifiNote: "Erscheint als QR-Code am Fernseher und auf den Tischkarten. Nie über die Internetverbindung.",
  wifiShort: "Die meisten WLAN-Passwörter haben 8 Zeichen oder mehr: bitte am Router prüfen." });

const store = (k, v) => { try { return v === undefined ? sessionStorage.getItem(k) : sessionStorage.setItem(k, v); } catch { return null; } };
const local = (k, v) => { try { return v === undefined ? localStorage.getItem(k) : localStorage.setItem(k, v); } catch { return null; } };
let lang = local("lang") || ((navigator.language || "").startsWith("de") ? "de" : "en");
let staff = store("staff") || "", state = null, dragging = { help: false, vol: false, delay: false, idle: false };
const t = () => voiced(T[lang], lang);  // the title in tonight's voice, when the theme is everywhere (look.js)
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };

function toast(msg, ok) {
  const b = $("toast"); b.textContent = msg; b.classList.toggle("ok", !!ok); b.classList.add("show");
  clearTimeout(toast.h); toast.h = setTimeout(() => b.classList.remove("show"), ok ? 2500 : 6000);
}
async function admin(path, body, method = "POST") {
  try {
  const file = body instanceof Blob;  // the logo goes as it is; everything else as JSON
  const r = await fetch(`/api/admin/${path}`, { method, headers: { "Content-Type": file ? body.type : "application/json", "X-Staff": staff },
                                                 signal: timeout(15000), body: file ? body : JSON.stringify(body || {}) });
  if (r.status === 403) { lockUp(); throw "pin"; }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw data.error === "locked" ? data : data.error || "error";
  poll();
  if (data.saved === false) { toast(t().notSaved); return false; }  // done for tonight, but not written to the PC's disk
  return true;
  } catch (code) {
    if (code !== "pin") toast(code.error === "locked" ? t().lockedFor(code.retry_after, code.scope) : t()[code] || t().failedAction);
    return false;
  }
}
function lockUp() { staff = ""; store("staff", ""); $("lock").hidden = false; $("panel").hidden = true; }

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
  $("eventStatus").textContent = state.event?.open === false ? t().requestClosed : t().requestOpen;
  $("eventToggle").textContent = state.event?.open === false ? t().openRequests : t().closeRequests;
  $("newEvent").disabled = !!np;
  $("who").textContent = np ? np.name : t().nobody;
  $("what").textContent = np ? `${np.title}, ${np.artist}` : t().idle;
  for (const [b, id, text] of [[$("skip"), skipId, t().skip], [$("restart"), restartId, t().restart]]) {
    b.disabled = !np;
    if (b.dataset.armed && (!np || np.id !== id)) { delete b.dataset.armed; b.classList.remove("armed"); }
    if (!b.dataset.armed) b.textContent = text;
  }
  $("pause").textContent = state.paused ? t().resume : t().pause;
  $("help").disabled = !np;
  if (!dragging.help) $("help").value = Math.round((state.help_vocals ?? 0.25) * 100);
  if (!dragging.vol) $("vol").value = Math.round(state.volume * 100);
  $("helpOut").textContent = `${$("help").value}%`;
  $("volOut").textContent = `${$("vol").value}%`;
  const timed = !!(np && np.song_id);  // a YouTube video has no lyrics of ours to move
  $("earlier").disabled = $("later").disabled = !timed;
  $("nudgeOut").textContent = !timed ? "" : state.nudge ? t().nudged(state.nudge) : t().inTime;
  const d = state.display;
  $("versionStatus").textContent = `Pub Karaoke ${state.app_version}`;
  if (document.activeElement !== $("wifiName")) $("wifiName").value = state.wifi.name;
  $("wifiPassNote").textContent = state.wifi.has_password ? t().wifiSet : t().wifiNone;
  $("wifiOpen").hidden = !state.wifi.has_password;
  if (!dragging.idle) $("idleVol").value = Math.round(state.idle.volume * 100);
  $("idleVolOut").textContent = `${$("idleVol").value}%`;
  $("idlePlaying").textContent = state.idle.song ? t().idlePlaying(state.idle.song.title, state.idle.song.artist) : "";
  $("idleNext").disabled = !state.idle.song;
  const night = state.night, power = state.power || {};
  $("nightBox").hidden = !power.here;  // never over the internet link: nobody there sees the PC go off
  $("nightNote").textContent = t().nightNote(power.off);
  $("nightHours").hidden = !!night; $("nightCancel").hidden = !night;
  document.querySelectorAll("#nightHours button").forEach(b => { if (!b.dataset.armed) b.textContent = t().nightHours(+b.dataset.hours); });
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
  if (idle($("everywhere"))) $("everywhere").checked = d.theme === "venue";
  themeBanner($("themeBanner"), shown);
  renderNights();
  renderLogos();
  document.querySelectorAll("#shelfBoxes input").forEach(i => { if (idle(i)) i.checked = state.shelves.includes(i.value); });
  if (!dragging.delay) $("delay").value = d.screen_delay_ms;
  $("delayOut").textContent = `${$("delay").value} ms`;
  $("syncTest").textContent = state.synctest ? t().syncStop : t().syncStart;
  const q = new URLSearchParams({ demo: d.theme === "auto" ? "cover" : d.theme === "venue" ? (LOOK_THEMES[shown] || ["cover"])[0] : d.theme, size: d.size });
  if (d.layout !== "auto") q.set("layout", d.layout);
  if (d.highlight !== "auto") q.set("highlight", d.highlight);
  $("preview").href = `/tv?${q}`;
  $("nextTitle").replaceChildren(t().upNext + " ", el("span", "count", `(${state.queue.length})`));
  if (document.querySelector(".queue [data-armed]")) return; // don't redraw under a pending second tap
  const key = JSON.stringify([lang, t().remove, state.queue.map(e => [e.id, e.name, e.pinned, e.song.title, e.song.artist, e.phone_songs])]);
  if ($("queue").dataset.key === key) return;
  $("queue").dataset.key = key;
  $("queue").replaceChildren(...(state.queue.length ? state.queue.map(e => {
    const li = el("li");
    const name = el("span", "name", e.name);
    if (e.pinned) name.append(" ", el("span", "pinned", t().pinnedNote));
    const acts = el("div", "acts");
    const up = el("button", "btn", t().playNext); up.type = "button"; up.disabled = e.pinned;
    up.onclick = () => admin("pin", { id: e.id });
    const rm = el("button", "btn", t().remove); rm.type = "button";
    rm.onclick = () => confirmTap(rm, t().removeSure, () => admin("remove", { id: e.id }));
    acts.append(up, rm);
    if (e.phone_songs > 1) {  // one phone picked several: a prankster's whole batch goes in one go
      const all = el("button", "btn", t().removePhone(e.phone_songs)); all.type = "button";
      all.onclick = () => confirmTap(all, t().removeSure, () => admin("remove", { id: e.id, phone: true }));
      acts.append(all);
    }
    const song = el("span", "song", `${e.song.title}, ${e.song.artist}`); song.translate = false;
    li.append(name, song, acts);
    return li;
  }) : [el("li", "empty", t().empty)]));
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
    state = await response.json(); render();
    $("connection").hidden = true;
    reloadIfUpdated(state.version, !document.activeElement?.matches("input, select") && !document.querySelector("[data-armed]"));
  }
  catch { $("connection").hidden = false; }
  finally { poll.active = false; }
  if (staff && Date.now() - (poll.healthAt || 0) > 10000) {
    poll.healthAt = Date.now(); loadHealth();
  }
  if ($("songCare").open) loadCare();
}

async function loadHealth() {
  try {
    const r = await fetch("/api/admin/health", { headers: { "X-Staff": staff }, signal: timeout(5000) });
    if (r.status === 403) return lockUp();
    if (!r.ok) throw new Error("health");
    const h = await r.json();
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
    const alerts = [h.tv.connected && h.tv.sound === false && t().tvSilent, !h.library.auto && t().warnAutoOff,
                    h.library.auto && h.library.limit_reached && t().warnFull].filter(Boolean);
    if ($("alerts").dataset.key !== lang + alerts.join()) {  // a live region: written only when it changes
      $("alerts").dataset.key = lang + alerts.join();
      $("alerts").replaceChildren(...alerts.map(text => el("li", null, text)));
      $("alerts").hidden = !alerts.length;
    }
    $("backupStatus").textContent = h.backup.error ? `${t().backupProblem}: ${h.backup.error}` : h.backup.last_success
      ? `${t().backupOk}: ${new Intl.DateTimeFormat(lang, { dateStyle: "short", timeStyle: "short" }).format(new Date(h.backup.last_success * 1000))}` : t().noBackup;
  } catch {}  // kept as last shown; the next try is in 10 s
}

// Songs: what the song maker is doing, and the songs that need a hand.
let care = null;
async function loadCare() {
  const r = await fetch("/api/admin/songs", { headers: { "X-Staff": staff }, signal: timeout(10000) }).catch(() => null);
  if (r && r.ok) { care = await r.json(); renderCare(); }
}
function renderCare() {
  if (!care || document.querySelector(".care [data-armed]")) return;  // don't redraw under a pending second tap
  const lib = care.library, raise = lib.suggest_gb > lib.limit_gb ? lib.suggest_gb : 0;
  $("library").textContent = `${t().library(lib.ready, lib.top_ready, lib.top)} ${t().libraryDisk(Math.round(lib.library_gb * 10) / 10, lib.limit_gb, Math.round(lib.free_gb))} ${t().libraryAuto(lib.auto, lib.per_hour)}`;
  $("raiseBox").hidden = !raise;
  $("raiseLimit").textContent = raise ? t().raiseTo(raise) : "";
  $("raiseLimit").onclick = () => saveSetting("library_max_gb", raise, true).then(loadCare);
  const m = care.making;
  const what = m.wish ? (m.wish.startsWith("RETIME ") ? m.wish.slice(7) : m.wish) : "";
  $("makingNow").textContent = m.wish ? t().makingNow(what, t().stages[m.stage] || m.stage, m.pct || 0) : t().idleMaker;
  $("nextUp").textContent = care.next.length ? t().nextUp(care.next.slice(0, 3)) : "";
  const item = (label, note, buttons) => {
    const li = el("li"), info = el("span", null, label), acts = el("div", "acts");
    info.translate = false;
    info.append(el("small", null, note));
    acts.append(...buttons);
    li.append(info, acts);
    return li;
  };
  const button = (text, onclick, song) => {  // the song's name too, for screen readers: every row has the same buttons
    const b = el("button", "btn", text); b.type = "button"; b.onclick = onclick; b.setAttribute("aria-label", `${text}: ${song}`); return b;
  };
  const after = p => p.then(loadCare, () => {});
  $("weakList").replaceChildren(...(care.weak.length ? care.weak.map(s => {
    const del = button(t().del, () => confirmTap(del, t().delSure, () => after(admin("delete_song", { slug: s.slug }))), s.name);
    return item(s.name, t().timed(s.aligned), [button(t().retime, () => after(admin("retime", { slug: s.slug })), s.name), del]);
  }) : [el("li", "empty", t().none)]));
  $("failedList").replaceChildren(...(care.failed.length ? care.failed.map(s =>
    item(`${s.artist} - ${s.title}`, t().why[s.why] || s.why, [button(t().retry, () => after(admin("retry", { id: s.id })), `${s.artist} - ${s.title}`)])
  ) : [el("li", "empty", t().none)]));
}
$("songCare").addEventListener("toggle", () => { if ($("songCare").open) loadCare(); });

$("pinForm").addEventListener("submit", async ev => {
  ev.preventDefault();
  const r = await fetch("/api/admin/check", { method: "POST", headers: { "X-Pin": $("pin").value.trim() },
                                               signal: timeout(15000) }).catch(() => null);
  if (!r) return toast(t().offline);
  $("pin").value = "";
  if (r.status === 429) { const d = await r.json().catch(() => ({})); return toast(t().lockedFor(d.retry_after || 60, d.scope)); }
  if (!r.ok) return toast(r.status === 409 ? t().pinTooEasy : t().wrongPin);
  staff = (await r.json()).token; store("staff", staff); unlock();  // tonight's token: the PIN isn't kept on the phone
  $("eventTitle").tabIndex = -1; $("eventTitle").focus();
});
function unlock() { $("lock").hidden = true; $("panel").hidden = false; poll(); }
// the song is chosen at the first tap: if it changes before the second tap, that tap must not skip the new singer
let skipId = null, restartId = null;
$("skip").onclick = () => {
  if (!$("skip").dataset.armed) skipId = state.now_playing && state.now_playing.id;
  confirmTap($("skip"), t().skipSure, () => admin("skip", { id: skipId }));
};
$("restart").onclick = () => {
  if (!$("restart").dataset.armed) restartId = state.now_playing && state.now_playing.id;
  confirmTap($("restart"), t().restartSure, () => admin("restart", { id: restartId }));
};
$("pause").onclick = () => admin("pause", { paused: !state.paused });
$("help").oninput = e => { dragging.help = true; $("helpOut").textContent = `${e.target.value}%`; sendHelp(+e.target.value); };
$("vol").oninput = e => { dragging.vol = true; $("volOut").textContent = `${e.target.value}%`; sendVol(+e.target.value); };
const saveSetting = (key, value, top) => admin("settings", top ? { [key]: value } : { display: { [key]: value } }).then(ok => { if (ok) toast(t().saved, true); return ok; });
document.querySelectorAll("#screen [data-key], #rules [data-key], .music [data-key]").forEach(el => el.onchange = () => {
  const v = el.type === "checkbox" ? el.checked : el.dataset.top ? +el.value : el.value;
  saveSetting(el.dataset.key, v, el.dataset.top);
});
const sendIdleVol = debounce(v => saveSetting("idle_volume", v / 100, true).finally(() => dragging.idle = false), 300);
$("idleVol").oninput = e => { dragging.idle = true; $("idleVolOut").textContent = `${e.target.value}%`; sendIdleVol(+e.target.value); };
$("idleNext").onclick = () => admin("filler", { action: "next" });
$("wifiName").onchange = e => saveSetting("wifi_name", e.target.value.trim(), true);
$("wifiPass").onchange = e => {  // typed once and saved; the staff page never gets it back
  const v = e.target.value;
  if (!v) return;
  saveSetting("wifi_password", v, true).then(ok => { if (ok) { e.target.value = ""; if (v.length < 8) toast(t().wifiShort); } });
};
$("wifiOpen").onclick = () => confirmTap($("wifiOpen"), t().removeSure, () => saveSetting("wifi_password", "", true));
document.querySelectorAll("#nightHours button").forEach(b => b.onclick = () =>
  confirmTap(b, t().nightSure, () => admin("goodnight", { action: "start", hours: +b.dataset.hours })));
$("nightCancel").onclick = () => admin("goodnight", { action: "cancel" });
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
$("everywhere").onchange = e => saveSetting("theme", e.target.checked ? "venue" : "auto");
// a new night changes nothing tonight: tomorrow, in the everyday look, until staff pick its date and look
$("addNight").onclick = () => saveNights([...state.nights, { date: tomorrow(), look: state.look.look, yearly: true }]);
$("logoFile").onchange = e => {
  const f = e.target.files[0];
  e.target.value = "";  // picking the same file again must still count
  if (f && f.size > 1e6) return toast(t().logoTooBig);
  if (f) admin(`logo?look=${encodeURIComponent($("logoLook").value)}`, f).then(ok => ok && toast(t().saved, true));
};
$("earlier").onclick = () => admin("nudge", { delta: 0.1 });
$("later").onclick = () => admin("nudge", { delta: -0.1 });
$("syncTest").onclick = () => admin("synctest", { on: !state.synctest });
$("eventToggle").onclick = () => admin("event", { action: state.event?.open === false ? "open" : "close" });
$("newEvent").onclick = () => confirmTap($("newEvent"), t().newEventSure, async () => {
  await admin("event", { action: "start" }); $("newEvent").textContent = t().newEvent;
});
document.querySelectorAll(".lang button").forEach(b => b.onclick = () => { lang = b.dataset.lang; local("lang", lang); applyLang(); });

applyLang();
if (staff) unlock();
setInterval(() => { if (staff) poll(); }, 2000);
