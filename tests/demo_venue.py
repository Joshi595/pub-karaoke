"""A demo venue for looking at the pages: the app in a temp folder, three made-up songs, no song maker, no internet.

    python tests/demo_venue.py --preset busy [--look neon] [--port 5100]

Presets: empty, busy, closed, paused, failed-song, long-names, making. It prints the addresses and runs until Ctrl+C.
Nothing here touches the real venue's settings, queue or library.
"""
import argparse
import json
import logging
import math
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import wave

from werkzeug.serving import make_server

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
import app  # noqa: E402

# "Good night" in the demo never shuts this PC down: it says what the venue's PC would do instead
app.switch_off = lambda cancel=False: print("Demo: the PC would " + ("stay on." if cancel else "switch off in 60 s."), flush=True) or True

PIN = "999999"
PRESETS = ("empty", "busy", "closed", "paused", "failed-song", "long-names", "making")
SONGS = [  # slug, artist, title, theme, seconds
    ("demo-neon-nights", "The Demo Band", "Neon Nights", "neon80s", 96),
    ("demo-hold-on-tonight", "Anna and the Lights", "Hold On Tonight", "cover", 84),
    ("demo-long-road-home", "Country Demo", "Long Road Home", "rock", 90),
]
LINES = ["Sing it loud for the whole room", "Every word lights up in time", "Hold on to the night",
         "Turn the lights down low", "We sing until the morning", "One more chorus for the road"]
FAKE_MAKER = r'''
import sys, time
for line in sys.stdin:
    for pct in (5, 15, 25, 40, 55, 75):
        print(f"STAGE separate {pct}", flush=True)
        time.sleep(20)
    time.sleep(3600)
'''


def tone(path, seconds, rate=8000):
    """A quiet chord with a soft kick twice a second, so the TV's beat meter has something to follow."""
    frames = bytearray()
    for i in range(int(seconds * rate)):
        t = i / rate
        kick = math.exp(-12 * (t % 0.5)) * math.sin(2 * math.pi * 60 * t)
        chord = sum(math.sin(2 * math.pi * f * t) for f in (220, 277.2, 329.6)) / 3
        frames += struct.pack("<h", int(6000 * (0.6 * chord + 0.8 * kick)))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(bytes(frames))


def lyrics(seconds):
    out, start = [], 6.0
    while start + 4 < seconds - 4:
        text = LINES[len(out) % len(LINES)]
        t, words = start, []
        for w in text.split():
            words.append({"w": w, "t": round(t, 2), "e": round(t + 0.38, 2)})
            t += 0.5
        out.append({"start": start, "end": round(t, 2), "text": text, "words": words})
        start += 14 if len(out) % 4 == 0 else 4.2  # an instrumental gap now and then
    return out


def build(root, preset="busy", look="stage"):
    """Write the demo venue into `root` and return the app, set up as the preset says."""
    root = Path(root)
    (root / "settings.json").write_text(json.dumps({
        "pin": PIN, "internet_link": False, "auto_download": False, "pub_name": "Karaoke Night", "look": look,
        "wifi_name": "Karaoke Guests", "wifi_password": "sing-along-2026", "upnext_seconds": 15}), encoding="utf-8")
    (root / "static").mkdir(exist_ok=True)
    for html in (REPO / "static").glob("*.html"):
        shutil.copy2(html, root / "static" / html.name)
    shutil.copy2(REPO / "starter-songs.txt", root / "starter-songs.txt")
    for slug, artist, title, theme, seconds in SONGS:
        folder = root / "library" / slug
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "song.json").write_text(json.dumps({"artist": artist, "title": title, "theme": theme, "duration": seconds,
                                                      "year": 2026, "help_vocals": 0.25, "sync": {"aligned": 0.9}}))
        (folder / "lyrics.json").write_text(json.dumps(lyrics(seconds)))
        if not (folder / "instrumental.m4a").exists():
            tone(folder / "instrumental.m4a", seconds)
            shutil.copy2(folder / "instrumental.m4a", folder / "vocals.m4a")
    if preset == "failed-song":  # a song folder the TV can't play: its audio is not audio
        broken = root / "library" / "demo-broken-song"
        broken.mkdir(exist_ok=True)
        (broken / "song.json").write_text(json.dumps({"artist": "Broken", "title": "Won't Play", "duration": 60}))
        (broken / "lyrics.json").write_text("[]")
        for stem in ("instrumental.m4a", "vocals.m4a"):
            (broken / stem).write_bytes(b"not audio")
    if preset == "making":  # a song maker that is always half-way through
        (root / "make_songs.py").write_text(FAKE_MAKER)
        maker = root / app.MAKER_PY
        maker.parent.mkdir(parents=True, exist_ok=True)
        maker.write_text("")
        real = subprocess.Popen
        app.subprocess.Popen = lambda args, **kw: real([sys.executable, *args[1:]] if str(args[0]) == str(maker) else args, **kw)
    web = app.create_app(root)
    web.static_folder = str(REPO / "static")
    party = web.config["party"]
    add = lambda name, slug, **kw: party.add(name, f"phone-{name}", slug, **kw)
    neon, hold, road = (s[0] for s in SONGS)
    if preset in ("busy", "paused", "failed-song"):
        for name, slug in (("Anna", neon), ("Ben", hold), ("Cara", road), ("Dev", neon), ("Ema", hold),
                           ("Finn", road), ("Gita", neon), ("Hugo", hold)):
            add(name, slug)
        if preset == "failed-song":
            add("Ivy", "demo-broken-song")
            party.pin(party.queue[-1]["id"])  # first in line, so the TV tries it at once
        party.next()  # someone is on stage
    elif preset == "long-names":
        for name, slug in (("Maximiliane-Josephine", neon), ("Bartholomew Jr. III", hold), ("Ana", road),
                           ("Oluwaseun Adeyemi-Okafor", neon)):
            add(name, slug)
        party.next()
    elif preset == "making":
        add("Anna", neon)
        party.add("Ben", "phone-Ben", "", wish="Some Artist - A Song Nobody Has Made Yet")
        party.add("Cara", "phone-Cara", "", wish="Another Artist - Not Ready Either")
        party.can_make = True
    elif preset == "closed":
        for name, slug in (("Anna", neon), ("Ben", hold), ("Cara", road), ("Anna", hold)):  # tonight's four songs
            add(name, slug); party.done(party.next()["id"])
        party.event_open = False
    if preset == "paused":
        party.paused = True
    party.save()
    return web


def serve(web, port=0):
    """Run the TV listener (this PC) and the guests' listener on free ports, or `port` and `port + 1`."""
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    local = make_server("127.0.0.1", port, web, threaded=True)
    public = make_server("127.0.0.1", port + 1 if port else 0, app.PublicIngress(web), threaded=True)
    web.config["settings"]["guest_port"] = public.server_port
    for server in (local, public):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    return local, public


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--preset", choices=PRESETS, default="busy")
    ap.add_argument("--look", choices=app.LOOKS, default="stage")
    ap.add_argument("--port", type=int, default=0, help="the TV's port; guests get the next one (default: free ports)")
    args = ap.parse_args()
    with tempfile.TemporaryDirectory(prefix="karaoke-demo-") as tmp:
        web = build(tmp, args.preset, args.look)
        local, public = serve(web, args.port)
        tv, guests = f"http://127.0.0.1:{local.server_port}", f"http://127.0.0.1:{public.server_port}"
        print(f"Demo venue ({args.preset}, {args.look}) in {tmp}\n  TV:     {tv}/tv\n  Guests: {guests}/\n"
              f"  Staff:  {guests}/admin   PIN {PIN}\n  Print:  {tv}/print\nCtrl+C stops it.", flush=True)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            pass
        finally:
            for server in (local, public):
                server.shutdown()
            web.config["shutdown"]()


if __name__ == "__main__":
    main()
