"""Pub Karaoke live app: guest phones, staff phone and the TV, all on the venue's laptop."""
import hmac
import ipaddress
import json
import math
import os
import re
import secrets
import shutil
import socket
import statistics
import subprocess
import threading
import time
import uuid
from datetime import date
from functools import wraps
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, abort, jsonify, request, send_from_directory

from catalog import Catalog, fold, in_order
from finder import karaoke_videos, offers

# some of these app.py doesn't use itself: the tests and tools read them through app (app.Party, app.LOOKS)
from config import (  # noqa: F401
    DEFAULT_DISPLAY,
    DEFAULT_SETTINGS,
    EDITABLE,
    LOOKS,
    SHELVES,
    THEME_NAMES,
    UI_LANGUAGES,
    QueueError,
    colour,
    flag,
    image_kind,
    logos,
    merge_settings,
    names,
    night_look,
    nights,
    number,
    one_of,
    plain,
    read_json,
    read_json_object,
    shelves,
    sung_list,
    tonight,
    ui_languages,
    words,
    write_json,
    write_text,
)
from make_songs import KARAFUN_LIST, has_synced_lyrics, library_gb, slugify
from operations import (SONG_FILES, backup, backup_library, can_shift_key, completed_song, from_backups, process_options, shift_key,
                        stop_process, token_digest)
from party import FAILED_SECONDS, MAX_QUEUE, NEW_NIGHT_AFTER, UNDO_SECONDS, Party, clean_name, visible  # noqa: F401

# A browser drawing without the graphics chip names a software renderer; "none": no WebGL at all (a still picture).
SOFTWARE_CHIP = re.compile(r"swiftshader|llvmpipe|softpipe|software|basic render|^none$", re.I)
SONG_SECONDS = 210  # a song of unknown length, for waits
RATE_TABLE = 4096  # addresses and phones the rate limits remember at once
VERSION = "1.3.1"  # the release: a tag that says otherwise is refused (.github/workflows/release.yml)
MAKER_PY = Path(".venv-maker", "Scripts", "python.exe") if os.name == "nt" else Path(".venv-maker", "bin", "python")
TUNNEL_ADDRESS = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")


def tunnel_address(line):
    """The web address cloudflared prints once the internet link is up."""
    m = TUNNEL_ADDRESS.search(line)
    return m.group(0) if m else None


def tunnel_online(url, wait=60):
    """True once the internet knows the new address. Asked of Cloudflare's public lookup, never the pub's router:
    a router asked a moment too early remembers 'no such address' for many minutes, and phones on its Wi-Fi with it."""
    import urllib.parse
    import urllib.request
    host = urllib.parse.urlparse(url).hostname
    for _ in range(wait // 3):
        try:
            req = urllib.request.Request(f"https://cloudflare-dns.com/dns-query?name={host}&type=A", headers={"Accept": "application/dns-json"})
            with urllib.request.urlopen(req, timeout=5) as r:  # a fixed https:// address  # nosec B310
                if json.load(r).get("Answer"):
                    return True
        except (OSError, ValueError):
            pass
        time.sleep(3)
    return False
LIBRARY_FILES = {"instrumental.m4a", "vocals.m4a", "lyrics.json", "song.json", "cover.jpg"}


def next_to_make(party, skip=()):
    """The song needed soonest that isn't made yet: the maker works in singing order, singers who are away last."""
    for e in party.upcoming() + party.away():
        if e.get("wish") and not party.ready(e) and not e.get("video") and e["wish"] not in skip:
            return e
    return None


def dance_list(text):
    """dance-songs.txt, "Artist - Title | moves" a line: {library folder: moves}."""
    out = {}
    for line in text.splitlines():
        name, _, moves = line.strip().partition("|")
        artist, sep, title = name.partition(" - ")
        if sep and not name.startswith("#"):
            out[slugify(artist.strip(), title.strip())] = moves.strip()
    return out


def lyric_lines(folder):
    lines = read_json(folder / "lyrics.json", [])
    return [line["text"] for line in lines if isinstance(line, dict) and isinstance(line.get("text"), str)] if isinstance(lines, list) else []


def load_songs(library):
    songs = {}
    for f in sorted(library.glob("*/song.json")):
        if not completed_song(f.parent):
            continue
        song = read_json_object(f)
        if isinstance(song.get("artist"), str) and isinstance(song.get("title"), str):
            songs[f.parent.name] = {**song, "id": f.parent.name}
    return songs


CAN_SWITCH_OFF = os.name == "nt"


def graphics_card():
    """As setup.bat decides it. Tests replace it."""
    return bool(shutil.which("nvidia-smi"))


def switch_off(cancel=False):
    """Shut this PC down in 60 s, or call that off. False where it can't (only Windows, for now). Tests replace it."""
    if not CAN_SWITCH_OFF:
        return False
    subprocess.run(["shutdown", "/a"] if cancel else ["shutdown", "/s", "/t", "60"], check=False,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return True


def local_host(host):
    """The TV is opened as localhost or by an IP address. Any other name is a website pointing its name at this
    laptop (DNS rebinding) to drive the queue from a browser here."""
    name = urlsplit("//" + host).hostname or ""
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        return name == "localhost"


def address_block(key):
    """An IPv6 phone gets a whole /64 network to pick addresses from: the network counts as one address."""
    try:
        ip = ipaddress.ip_address(key)
    except ValueError:
        return key  # a phone's id, not an address
    return str(ipaddress.ip_network(f"{ip}/64", strict=False)) if ip.version == 6 else key


_lan = ["127.0.0.1", -1e9]  # address, when looked up


def lan_ip():
    """This PC's address on the Wi-Fi, looked up at most every 30 s: every poll of the TV and the phones asks for it."""
    if time.monotonic() - _lan[1] > 30:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(("10.255.255.255", 1))
                _lan[0] = s.getsockname()[0]
        except OSError:
            _lan[0] = "127.0.0.1"
        _lan[1] = time.monotonic()
    return _lan[0]


def bind_exclusive(port, host="127.0.0.1"):
    """Listening socket nobody else can share. A second copy of the app (staff double-clicking the icon again)
    must fail loudly instead of silently splitting the queue between two servers on one port."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
        s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    else:  # macOS/Linux: a restart may reuse the port at once; a second live copy is still refused
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind((host, port))
        s.listen(128)
    except OSError:
        s.close()
        raise
    return s


def setup_summary(root):
    """The last lines of setup: where the staff page is, and its PIN, so nobody has to open settings.json."""
    s = {**DEFAULT_SETTINGS, **json.loads((Path(root) / "settings.json").read_text(encoding="utf-8-sig"))}
    port = s["guest_port"]
    return (f"Staff page: http://localhost:{port}/admin on this PC, or http://{lan_ip()}:{port}/admin from a phone on its Wi-Fi.\n"
            f"Staff PIN: {s['pin']}")


def ensure_settings(root):
    """settings.json, written on first start (or by setup) with a random staff PIN, never one everybody knows."""
    f = Path(root) / "settings.json"
    if f.exists():
        try:
            if isinstance(json.loads(f.read_text(encoding="utf-8-sig")), dict):
                return f
        except ValueError:
            pass
        # a typo made in Notepad, or a power cut mid-write: the app must still start, with the last good settings
        broken = f.with_name(f"settings.json.broken-{time.strftime('%Y%m%d-%H%M%S')}")
        f.replace(broken)
        print(f"settings.json could not be read; it is kept as {broken.name}", flush=True)
        good = from_backups(root, "settings.json")
        if good:
            write_json(f, good, indent=1)
            print("Restored settings.json from the newest backup.", flush=True)
            return f
    if not f.exists():
        pin = f"{secrets.randbelow(10 ** 6):06d}"
        write_json(f, {**DEFAULT_SETTINGS, "pin": pin, "idle_music": True, "gap_music": True, "dance_along": True, "ui_languages": ["en"]}, indent=1)
        print("Created settings.json. Read the private staff PIN in that file on this PC.", flush=True)
    return f


class PublicIngress:
    """Listener identity is server-owned, never inferred from a caller-supplied HTTP header."""
    def __init__(self, application):
        self.application = application

    def __call__(self, environ, start_response):
        environ["karaoke.public"] = True
        return self.application(environ, start_response)


def create_app(root):
    root = Path(root)
    settings = {**DEFAULT_SETTINGS, **json.loads(ensure_settings(root).read_text(encoding="utf-8-sig"))}
    # Edited by hand: a value of the wrong kind ("2" instead of 2, a broken night) falls back to its default with a
    # warning, instead of breaking every pick or every page. The staff page's own rules decide what is valid.
    for k in EDITABLE:
        if isinstance(EDITABLE[k], dict) and isinstance(settings.get(k), dict):  # a group: one bad value falls back alone
            for sub, v in list(settings[k].items()):
                try:
                    settings[k][sub] = merge_settings({}, {sub: v}, EDITABLE[k])[sub]
                except QueueError:
                    print(f"warning: '{k}.{sub}' in settings.json is not valid; using the default until it is fixed", flush=True)
                    del settings[k][sub]
        elif k in settings:
            try:
                settings[k] = merge_settings(settings, {k: settings[k]})[k]
            except QueueError:
                numeric = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v < float("inf")
                if numeric(settings[k]) and numeric(DEFAULT_SETTINGS.get(k)):
                    continue  # a number past the staff page's range is the file editor's own choice
                print(f"warning: '{k}' in settings.json is not valid; using the default until it is fixed", flush=True)
                settings[k] = DEFAULT_SETTINGS.get(k, {})
    for k in ("wifi_name", "wifi_password", "public_url"):
        if not isinstance(settings[k], str):
            print(f"warning: '{k}' in settings.json must be text in quotes; ignoring it until it is fixed", flush=True)
            settings[k] = ""
    if settings.get("logo"):  # one logo, as kept before logos per look
        settings["logos"] = [{"file": settings["logo"], "look": ""}]
    settings.pop("logo", None)
    if logos(settings["logos"]) is None:
        print("warning: 'logos' in settings.json is not valid; no logo until it is fixed", flush=True)
        settings["logos"] = []
    library = root / "library"
    library.mkdir(exist_ok=True)
    songs = load_songs(library)
    party = Party.load(root / "state.json", songs, settings["songs_per_singer"])
    party.max_wait, party.video_backup = settings["max_wait_seconds"], settings["video_backup"]
    lock = threading.RLock()
    static = root / "static"
    app = Flask(__name__, static_folder=str(static), static_url_path="/static")
    app.config["MAX_CONTENT_LENGTH"] = 64 * 1024  # every request is a few hundred bytes of JSON
    # the pages' version: after an update, open pages see it change and load the new files (static/look.js), without
    # a restart (which would also change the internet address). Looked at every 10 s at most: phones ask every 2 s.
    stamp = ["", 0.0]

    def version():
        if time.time() - stamp[1] > 10:
            stamp[:] = [str(max((f.stat().st_mtime_ns for f in static.rglob("*") if f.is_file()), default=0)), time.time()]
        return stamp[0]

    @app.after_request
    def security_headers(r):
        """The pages run only their own scripts (and YouTube's player on the TV), and no other site may frame them."""
        tv = request.path == "/tv"
        scripts = "'self' https://www.youtube.com" if tv else "'self'"
        frames = "https://www.youtube.com https://www.youtube-nocookie.com" if tv else "'none'"
        r.headers["Content-Security-Policy"] = (
            f"default-src 'self'; script-src {scripts}; frame-src {frames}; img-src 'self' data:; "
            "style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; "
            "form-action 'self'; object-src 'none'")
        r.headers["X-Content-Type-Options"] = "nosniff"
        r.headers["Referrer-Policy"] = "strict-origin-when-cross-origin" if request.path == "/tv" else "no-referrer"
        r.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=()"
        r.headers["Cross-Origin-Opener-Policy"] = "same-origin"
        r.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        if request.path.startswith("/api/"):  # names in the queue, staff data: never kept by a cache on the way
            r.headers["Cache-Control"] = "no-store"
        return r

    csv_file, starter = library / "karafuncatalog.csv", root / "starter-songs.txt"
    try:
        starter_text = starter.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError):
        starter_text = ""
    try:
        dance_songs = dance_list((root / "dance-songs.txt").read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError):
        dance_songs = {}
    try:
        catalog = Catalog(csv_file if csv_file.exists() else None, starter_text)
    except Exception as e:  # KaraFun changed its columns, or a half download: the night goes on with the starter list
        print(f"The song list {csv_file} could not be read ({type(e).__name__}: {e}); guests get the starter list. "
              f"Save it again from {KARAFUN_LIST}", flush=True)
        catalog = Catalog(None, starter_text)
    if not csv_file.exists():
        print(f"Guests can only find the starter list: for ~90,000 songs, save the CSV from {KARAFUN_LIST} as {csv_file}", flush=True)
    status_file, history_file = root / "catalog-status.json", root / "history.json"
    status = {cid: why for cid, why in read_json_object(status_file).items() if why in ("no_lyrics", "failed")}
    history = {cid: pick for cid, pick in read_json_object(history_file).items()
               if isinstance(pick, list) and len(pick) == 2 and all(number(0, 10**11, int)(v) is not None for v in pick)}
    seen, held = [None], [0.0]  # held: when to look again at a song whose files couldn't be read
    top_ready = [(0, 0)]  # of the song list's 500 most popular, (made, out of): counted when the library changes
    # Searching ~90,000 songs takes a while: it has its own lock, so the TV and the other phones never wait for it.
    # Order: `lock` then `catalog_lock`, never the other way round.
    catalog_lock = threading.Lock()
    refreshing = threading.Lock()  # one library reload at a time; phones asking meanwhile search the songs as they are

    filters = lambda: {"hide_explicit": settings["hide_explicit"], "langs": settings["languages"] or None}

    def refresh_library(force=False):
        """Songs made beside the app (its own maker, the nightly run) show up without a restart; deleted ones go."""
        try:
            # asked on every search keystroke: os.scandir lists each file's size and time with the folder (on Windows
            # without one stat per file), ~10 ms for 400 songs where glob + stat took ~150 ms
            found = tuple(sorted((d.name + "/" + e.name, e.stat().st_mtime_ns, e.stat().st_size)
                                 for d in os.scandir(library) if d.is_dir()
                                 for e in os.scandir(d.path) if e.name in LIBRARY_FILES and e.is_file()))
        except OSError:
            return  # a concurrent atomic replacement will be picked up on the next poll
        stale = lambda: found != seen[0] or 0 < held[0] < time.monotonic()
        if not (force or stale()) or not refreshing.acquire(blocking=force):
            return
        try:
            if not force and not stale():
                return  # another phone's reload finished while this one checked
            # the disk is read outside the queue lock: a slow disk must not hold up the TV and the guests' phones.
            # The two locks are taken one after the other, never together: a slow search holding `catalog_lock`
            # must not keep the queue lock (and with it the TV) waiting.
            fresh = load_songs(library)
            lines = {slug: lyric_lines(library / slug) for slug in fresh}
            # a song with all its files that still didn't load: held by the antivirus, or damaged. Its files may never
            # change again, so it is looked at again in a minute (ponytail: a damaged one costs a reload a minute)
            complete = {}
            for name, _, size in found:
                folder, _, file = name.partition("/")
                complete[folder] = complete.get(folder, 0) + (file in SONG_FILES and size > 0)
            unread = any(n == len(SONG_FILES) and folder not in fresh for folder, n in complete.items())
            with lock:
                seen[0], held[0] = found, time.monotonic() + 60 if unread else 0.0
                songs.clear()
                songs.update(fresh)
            with catalog_lock:
                catalog.set_library(fresh, lines)
                top_ready[0] = catalog.top_ready(500, **filters())  # ponytail: a changed language filter shows at the next change
        finally:
            refreshing.release()

    refresh_library()
    popular = lambda: {cid: n for cid, (n, _) in history.items()}

    def info(e):
        if e["song_id"] in songs:
            return songs[e["song_id"]]
        if row := e.get("catalog") and catalog.get(e["catalog"]):
            return row
        artist, sep, title = e.get("wish", "").partition(" - ")
        if not sep or e.get("video"):  # a video's own name: some put the title first
            artist, title = "", e.get("wish", "")
        return {"artist": artist, "title": title}

    # The song maker: one song at a time on this laptop (the vocal remover needs the whole graphics card).
    maker_py = root / MAKER_PY
    party.can_make = maker_py.exists()
    making, wake, proc = {}, threading.Event(), [None]  # making: wish, catalog, stage, pct
    failed = {}  # wish -> failed tries tonight; GIVE_UP or more: not tried again tonight
    worker_status = {"last_error": "", "last_finished": None}
    retimes = []  # songs staff asked to time again
    # The first-night checklist: what can't be read from settings, once done it stays done
    checklist_file = root / "work" / "checklist.json"
    done_once = read_json(checklist_file, {})
    done_once = {k: v for k, v in (done_once.items() if isinstance(done_once, dict) else ())
                 if k in ("synctest", "printed") and number(0, 10**11, int)(v) is not None}

    def tick(item):
        """Holding `lock`."""
        if item not in done_once:
            done_once[item] = int(time.time())
            checklist_file.parent.mkdir(exist_ok=True)
            write_json(checklist_file, done_once)

    def checklist():
        return {"name": settings["pub_name"] != DEFAULT_SETTINGS["pub_name"], "logo": bool(settings["logos"]),
                "wifi": bool(settings["wifi_name"]), "synctest": "synctest" in done_once, "printed": "printed" in done_once}

    orders = []  # songs staff asked to have made ahead ({wish, catalog}): after guests' songs, before idle-time ones
    GIVE_UP = 2
    gave_up = lambda: {w for w, n in failed.items() if n >= GIVE_UP}

    def progress():
        return int(making.get("pct", 0))  # actual milestones; GPU-based estimates mislead on a CPU

    # How long songs take to make on this PC, newest last: the waits phones and the TV show come from these.
    times_file = root / "work" / "make-times.json"
    make_times = read_json(times_file, [])
    make_times = [t for t in make_times if isinstance(t, dict) and number(0, 86400)(t.get("seconds")) is not None]         if isinstance(make_times, list) else []

    # "Good night": after closing, popular songs are made with every thread, then the PC switches off (it is switched
    # off every night anyway, so it would never fill the library by itself). The count is kept for the next evening.
    night = {}  # until, started, made, and off_at once the 60 s warning runs
    night_file = root / "work" / "good-night.json"
    last_night = read_json(night_file, None)
    last_night = last_night if isinstance(last_night, dict) and number(0, 10**6, int)(last_night.get("made")) is not None \
        and number(0, 10**11, int)(last_night.get("at")) is not None else None
    last_night = [last_night]

    def note_night():
        last_night[0] = {"made": night["made"], "at": int(time.time())}
        night_file.parent.mkdir(exist_ok=True)
        write_json(night_file, last_night[0])

    def night_over():
        """Time is up, the disk is full or nothing is left to make (holding `lock`): the 60 s warning, or just stop."""
        if switch_off():
            night["off_at"] = time.time() + 60
        else:
            night.clear()

    def keep_on():
        """Staff, the TV or reopened requests call the night off (holding `lock`)."""
        if night.get("off_at"):
            switch_off(cancel=True)
        night.clear()

    def last_song():
        """How long the last song took, by stage, for staff health. Only checked numbers reach the page."""
        if not make_times:
            return None
        last, ok = make_times[-1], number(0, 86400)
        stages = last.get("stages") if isinstance(last.get("stages"), dict) else {}
        return {"seconds": round(last["seconds"]), "stages": {s: round(v) for s, v in stages.items() if ok(v) is not None}}

    def make_estimate():
        """Seconds to make one song: the median of the last ten made here, 6 minutes until three have been."""
        recent = [t["seconds"] for t in make_times[-10:]]
        return max(60, statistics.median(recent)) if len(recent) >= 3 else 360  # a song found already made takes 0 s

    def end_stage():
        """The stage the maker was in is over: add its time (holding `lock`)."""
        now, stage = time.time(), making.get("stage", "starting")
        stages = making.setdefault("stages", {})
        stages[stage] = round(stages.get(stage, 0) + now - making.get("stage_at", making.get("started", now)), 1)
        making["stage_at"] = now

    def make_waits():
        """Minutes until each wish is made, by wish: what is left of the guest's song being made now, then one measured
        making time for each song after it, in singing order (the order the maker takes them)."""
        est, by_wish = make_estimate(), {}
        guest_job = making.get("started") and not any(making.get(k) for k in ("prefetch", "retime", "order"))  # those stop for a guest
        left = total = max(60, est - (time.time() - making["started"])) if guest_job else 0
        for e in party.upcoming():
            w = e.get("wish")
            if w and w not in by_wish and not party.ready(e) and not e.get("video"):
                if making.get("wish") == w and guest_job:
                    by_wish[w] = left
                else:
                    total += est
                    by_wish[w] = total
        return {w: max(1, math.ceil(s / 60)) for w, s in by_wish.items()}

    measured, measuring = [0.0, 0.0, 0.0], threading.Lock()  # when, library GB, free GB

    def measure():
        """Called holding `measuring`, which it lets go."""
        try:
            measured[:] = [time.monotonic(), library_gb(library), shutil.disk_usage(root).free / 1e9]
        except OSError:  # a song folder deleted mid-walk: the last figures stand, measured again in 15 s
            measured[0] = time.monotonic()
        finally:
            measuring.release()

    def storage(fresh=False):
        """fresh: measure now (the song maker, before it fills the disk further; never while holding `lock`). Everyone
        else gets the last measurement, renewed in one background thread once it is 15 s old: walking a big library
        is slow and must not hold up the TV or a staff page that holds `lock`."""
        if fresh:
            measuring.acquire()
            measure()
        elif time.monotonic() - measured[0] > 15 and measuring.acquire(blocking=False):
            threading.Thread(target=measure, name="measure-disk", daemon=True).start()
        used, free = measured[1], measured[2]
        return {"library_gb": round(used, 2), "free_gb": round(free, 2),
                "blocked": used >= settings["library_max_gb"] or free < settings["min_free_gb"]}

    storage(fresh=True)  # once at start, before anyone asks: no request ever waits for the walk

    def song_seconds(e):
        return number(10, 3600)(songs.get(e["song_id"], {}).get("duration")) or SONG_SECONDS

    def alerts():
        """What needs staff tonight, as codes the staff page puts in words (holding `lock`)."""
        out, now, st = [], time.time(), storage()
        draw = player.get("draw")
        if now - player["seen"] >= 15:
            out.append({"kind": "tv_off"})
        else:
            if player.get("sound") is False:
                out.append({"kind": "tv_silent"})
            if player.get("hidden"):
                out.append({"kind": "tv_hidden"})
            moving = settings.get("display", {}).get("motion", "full") != "still"  # a still picture is drawn once: the chip hardly matters
            if draw and moving and SOFTWARE_CHIP.search(draw["chip"]):  # the processor draws the backdrop: it stutters, slows the PC
                out.append({"kind": "tv_no_gpu", "chip": draw["chip"]})
            elif draw and draw["fps"] is not None and draw["fps"] < 45:
                out.append({"kind": "tv_slow", "fps": draw["fps"]})
        if worker_status["last_error"]:
            out.append({"kind": "maker_error", "text": worker_status["last_error"][:200]})
        if st["free_gb"] < settings["min_free_gb"]:
            out.append({"kind": "disk_full"})
        if maintenance_status["error"]:
            out.append({"kind": "backup_error", "text": maintenance_status["error"][:200]})
        if not party.can_make:  # no song maker on this PC: nothing to switch on, no library to fill
            pass
        elif not settings["auto_download"]:
            out.append({"kind": "auto_off"})
        elif st["library_gb"] >= settings["library_max_gb"]:
            out.append({"kind": "library_full"})
        for x in party.failures:
            if x["why"] and now - x["at"] < FAILED_SECONDS:
                e = x["entry"]
                out.append({"kind": "failed", "id": e["id"], "name": e["name"], "title": info(e).get("title", ""), "why": x["why"]})
        return out

    def entry_status(e):
        if e["song_id"] in songs:
            return "ready"
        if e.get("video") or party.ready(e) or (not party.can_make and e.get("yt")):  # no song maker: a wish plays as a karaoke video
            return "video"
        return "making" if making.get("wish") == e.get("wish") else "waiting"

    def view(e, device=None):
        song, st = info(e), entry_status(e)
        out = {"id": e["id"], "name": e["name"], "song_id": e["song_id"], "status": st, "key": e.get("key", 0),
               "mine": bool(device) and e["device"] == device,
               "song": {"artist": song.get("artist", ""), "title": song.get("title", "")}}
        if st == "making":
            out["pct"] = progress()
        return out

    def playing(device=None):
        np = party.now_playing
        if not np:
            return None
        ph = follow_view()
        elapsed = ph["t"] if ph else None
        phase = ("paused" if party.paused
                 else "callup" if elapsed is None and party.now() - np.get("called", 0) < settings["upnext_seconds"]
                 else "video" if np.get("yt") and (not np["song_id"] or np.get("by_video") and elapsed is None) else "singing")
        left = max(0, round(settings["upnext_seconds"] - (party.now() - np.get("called", 0)))) if phase == "callup" else 0
        song = info(np)
        return {**view(np, device), "title": song.get("title", ""), "artist": song.get("artist", ""),
                "theme": one_of(*THEME_NAMES)(song.get("theme")), "duration": number(0, 7200)(song.get("duration")),
                "help_vocals": party.help_vocals,
                # the key the TV plays; None while it is still being made: the TV stays in the one it has
                "tuned": np.get("key", 0) if not np.get("key") or (np["song_id"], np["key"]) in keys_ready else None,
                "yt": np.get("yt", []), "by_video": np.get("by_video", False), "restarts": np.get("restarts", 0),
                "phase": phase, "elapsed": elapsed, "callup_left": left,  # the singer's phone counts down with the TV
                "cheers": np.get("cheers", 0)}

    def mark(v):
        """Search results: say which songs can only play as a YouTube video, and which one is being made now."""
        if v["status"] == "make":
            if status.get(v["id"]):
                v["status"] = "video"
            elif making.get("catalog") == v["id"]:
                v["status"] = "making"
        return v

    def deep_time():
        """After closing the song maker may take as long as it needs: Good night, or requests closed and nobody left
        in the line (holding `lock`)."""
        return bool(night and not night.get("off_at")) or not (party.event_open or party.now_playing or party.queue)

    def words_job(blocked=False):
        """A song staff marked "Words are off": its words are timed again by the big model, then another recording is
        tried. The song maker takes the mark off if that helped, else it notes what it tried (holding `lock`)."""
        for slug, s in list(songs.items()) if deep_time() else ():
            sync = s.get("sync")
            if not isinstance(sync, dict) or sync.get("off") is not True or sync.get("tried") == 2:
                continue
            job = f"{'REMAKE' if sync.get('tried') or sync.get('model') == 'medium' else 'RETIME'} {slug}"
            if job not in failed and not (blocked and job.startswith("REMAKE")):
                return {"wish": job, "catalog": None, "retime": slug, "deep": True}
        return None

    def old_words_job():
        """Without a graphics card songs are timed by the small model, which guesses more lines. After closing the big one,
        too slow for the evening, times each such song once, the worst first (holding `lock`)."""
        if graphics_card() or not deep_time():
            return None
        share = lambda sync: number(0, 1)(sync.get("aligned")) if isinstance(sync, dict) and not sync.get("tried") and sync.get("model") != "medium" else None
        found = [(share(s.get("sync")), slug) for slug, s in songs.items() if f"RETIME {slug}" not in failed]
        worst = min((x for x in found if x[0] is not None and x[0] < 0.8), default=None)
        return worst and {"wish": f"RETIME {worst[1]}", "catalog": None, "retime": worst[1], "deep": True}

    def run_job(text, model=None):
        """Hand one song to the song maker, started once so its AI models stay loaded. Returns (folder, why not)."""
        p = proc[0]
        threads = (os.cpu_count() or 2) if night and not night.get("off_at") else None  # None: the maker's default, half
        if p is not None and p.poll() is None and getattr(p, "runs", None) != (threads, model):
            stop_process(p)  # between songs: a fresh maker with every thread or the big model, and back again after it
            p = proc[0] = None
        if p is None or p.poll() is not None:
            (root / "work").mkdir(exist_ok=True)
            log_file = root / "work" / "maker.log"
            if log_file.exists() and log_file.stat().st_size > 5_000_000:  # one old log kept, never an ever-growing one
                log_file.replace(log_file.with_suffix(".log.1"))
            log = open(log_file, "a", encoding="utf-8")
            # overlap 4: ~2.5 min per song on an RTX 3060 instead of ~3.5 at the overnight default of 8, slightly more vocal bleed
            try:
                p = proc[0] = subprocess.Popen([str(maker_py), "-X", "utf8", "-u", "make_songs.py", "--serve", "--overlap=4",
                                                *([f"--threads={threads}"] if threads else []),
                                                *([f"--model={model}"] if model else [])], cwd=root,
                                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log, text=True,
                                               encoding="utf-8", errors="replace", **process_options())
                p.runs = threads, model
            finally:
                log.close()
        expired = threading.Event()
        def expire():
            expired.set()
            stop_process(p)
        deadline = threading.Timer(settings["maker_timeout_seconds"], expire)
        deadline.daemon = True
        deadline.start()
        try:
            return read_job(p, text, expired)
        finally:
            deadline.cancel()
            if expired.is_set() or p.poll() is not None:
                proc[0] = None
                p.stdin.close(); p.stdout.close()

    def read_job(p, text, expired):
        p.stdin.write(text + "\n")
        p.stdin.flush()
        for line in p.stdout:
            kind, _, rest = line.strip().partition(" ")
            if kind == "STAGE":
                stage, _, pct = rest.partition(" ")
                with lock:
                    end_stage()
                    making.update(stage=stage, pct=int(pct) if pct.isdigit() else 0, since=time.time())
            elif kind in ("SLUG", "FAIL"):
                return (rest, "") if kind == "SLUG" else (None, rest)
        return None, "error: song maker timeout" if expired.is_set() else "the song maker stopped"

    def next_job():
        """Guests' songs first (in singing order), then songs staff asked for, then songs staff want re-timed, then
        after closing the ones whose words are off, then the ones sung from a video tonight, then this pub's favourites."""
        given_up = gave_up()
        e = next_to_make(party, given_up)
        if storage()["blocked"]:  # measured a moment ago, by make_next
            if retimes:  # timing existing files is still useful; do not download another recording
                slug = retimes.pop(0)
                return {"wish": f"RETIME {slug}", "catalog": None, "retime": slug}
            return words_job(blocked=True)
        if e:
            return {"wish": e["wish"], "catalog": e.get("catalog")}
        orders[:] = [o for o in orders if o["wish"] not in given_up]
        if orders:  # it stays on the list until it is made, so one stopped for a guest is made after theirs
            return {**orders[0], "order": True}
        if retimes:
            slug = retimes.pop(0)
            return {"wish": f"RETIME {slug}", "catalog": None, "retime": slug}
        job = words_job()
        if job:
            return job
        if not (settings["auto_download"] or night) or night.get("off_at"):
            return None
        s = next((s for s in party.sung if s.get("wish") and s["wish"] not in given_up), None)
        if s:  # sung from a video tonight: from the library next time
            return {"wish": s["wish"], "catalog": s.get("catalog"), "prefetch": True}
        old = old_words_job() if spent["old"] <= spent["new"] else None  # at most half of the time, however slow this PC is
        if old:
            return old
        # idle: this pub's favourites, made before anyone asks
        skip = set(status) | {cid for cid, w in prefetched.items() if w in given_up}
        row = catalog.prefetch(popular(), skip=skip, **filters())
        if not row:
            return old_words_job()
        wish = f"{row['artist']} - {row['title']}"
        prefetched[row["id"]] = wish
        return {"wish": wish, "catalog": row["id"], "prefetch": True}

    prefetched = {}  # catalog id -> wish text, for idle-time songs
    spent = {"old": 0, "new": 0}  # seconds: old songs timed again, and new ones made while idle

    # Songs in another key, made when a singer or staff ask: the one on stage first, then the line. Only for tonight.
    keys_folder = root / "work" / "keys"
    keys_ready, keys_wake, can_key = set(), threading.Event(), [False]  # (song, half steps) that can be played
    old_keys = [True]  # files of another night: keys_loop deletes them, never a route holding `lock`

    def clear_keys():
        keys_ready.clear()
        old_keys[0] = True
        keys_wake.set()

    def keyed():
        """The entries that want another key, in the order they are needed (holding `lock`)."""
        return [e for e in (party.now_playing, *party.upcoming()) if e and e.get("key") and e["song_id"] in songs]

    def make_key():
        if old_keys[0]:
            old_keys[0] = False
            shutil.rmtree(keys_folder, ignore_errors=True)
        with lock:
            job = next(((e["song_id"], e["key"]) for e in keyed() if (e["song_id"], e["key"]) not in keys_ready), None)
        if not job:
            keys_wake.wait(30)
            return keys_wake.clear()
        done = shift_key(library / job[0], keys_folder / job[0] / str(job[1]), job[1])
        with lock:
            if done:
                return keys_ready.add(job)
            for e in keyed():  # it can't be done: the song plays as it was recorded, and the page says so
                if (e["song_id"], e["key"]) == job:
                    party.set_key(e, 0)

    def keys_loop():
        can_key[0] = can_shift_key()
        while can_key[0] and not stopping.is_set():
            make_key()

    def hurry():
        """A guest is waiting for a song: stop an idle-time song half-way (it's made again later) so theirs starts
        now instead of up to 3 minutes later. Call it without holding `lock`: ending a process can take seconds."""
        with lock:
            p = proc[0]
            if not ((making.get("prefetch") or making.get("order") or making.get("deep")) and p and p.poll() is None):
                return
            making["interrupted"] = "a guest's song goes first"
            proc[0] = None  # the guest's song goes to a fresh maker, never to this one while it is being ended
        # the venv's python.exe is a launcher with the real interpreter as its child: end both
        stop_process(p)

    def record_time(seconds, stages=None):
        """A made song's time on this PC, kept for the next estimate (holding `lock`)."""
        make_times.append({"at": int(time.time()), "seconds": seconds, "stages": stages or {}})
        del make_times[:-20]
        times_file.parent.mkdir(exist_ok=True)
        write_json(times_file, make_times)

    def maker_loop():
        while not stopping.is_set():
            try:
                make_next()
            except Exception as err:  # one bad song or locked file must not stop the song maker for the night
                print(f"Song maker problem: {type(err).__name__}: {err}", flush=True)
                with lock:
                    making.clear()
                time.sleep(10)

    def make_next():
        storage(fresh=True)  # measured before taking the lock: walking a big library takes a while
        with lock:
            ending = night and not night.get("off_at") and (time.time() >= night["until"] or storage()["blocked"])
            job = None if ending else next_job()
            if night and not night.get("off_at") and not job:  # the song in progress was finished first
                night_over()
            if job:
                making.clear()
                making.update(job, stage="starting", pct=0, started=time.time())
        if not job:
            wake.wait(30)
            wake.clear()
            return
        print(f"Making: {job['wish']}", flush=True)
        try:
            slug, why = run_job(job["wish"], "medium" if job.get("deep") else None)
        except OSError as err:  # the maker process died between songs
            slug, why = None, f"error {err}"
        wish = job["wish"]
        refresh_library(force=True)
        for _ in range(5):  # made, but its song.json can't be read yet (the antivirus, a slow disk): look again
            if not slug or slug in songs or stopping.is_set():
                break
            stopping.wait(1)
            refresh_library(force=True)
        with lock:
            keys_ready.difference_update({k for k in keys_ready if k[0] == slug})  # a new recording
            interrupted = making.get("interrupted")
            elapsed = round(time.time() - making.get("started", time.time()), 1)
            end_stage()
            stages = making.get("stages", {})
            making.clear()
            if job.get("deep") or job.get("prefetch"):
                spent["old" if job.get("deep") else "new"] += elapsed
            if interrupted:
                return print(f"Stopped {wish!r}: {interrupted}", flush=True)
            if job.get("retime"):
                if job.get("deep"):
                    failed[wish] = GIVE_UP  # once a night, whatever came of it
                    song = songs.get(job["retime"])
                    if why.endswith("timeout") and song:  # too much for this PC: not an hour every night
                        update_song(job["retime"], sync={**song["sync"], "tried": 2 if wish.startswith("REMAKE") else 1})
                return print(f"Re-timed: {job['retime']}" if slug else f"Couldn't re-time {job['retime']}: {why}", flush=True)
            if slug in songs:
                worker_status.update(last_error="", last_finished=time.time())
                if not night:  # night songs use every thread: not a guest's evening wait
                    record_time(elapsed, stages)
                if night:
                    night["made"] += 1
                    note_night()
                print(f"Prepared in {elapsed}s", flush=True)
                orders[:] = [o for o in orders if o["wish"] != wish]
                party.made(wish, slug)
                return print(f"Ready: {slug}", flush=True)
            if slug:  # made, but still unreadable: a passing problem, so it gets another try
                why = f"error: the finished song {slug} could not be read"
            # no lyrics or no recording won't change tonight; a crash or a network blip might: one more try
            lasting = not why.startswith("error") and why != "the song maker stopped"
            failed[wish] = GIVE_UP if lasting else failed.get(wish, 0) + 1
            worker_status.update(last_error=f"{wish}: {why}", last_finished=time.time())
            print(f"Couldn't make {wish!r}: {why}", flush=True)
            if failed[wish] < GIVE_UP:
                return
            no_video = any(e.get("wish") == wish and e["song_id"] not in songs and not e.get("yt") for e in party.queue)
        yt = lookup_videos(wish) if no_video else []
        with lock:
            for e in party.queue:
                if e.get("wish") == wish and not e.get("yt"):
                    e["yt"] = yt
            party.unmakeable(wish)
            if job["catalog"] and lasting:
                status[job["catalog"]] = "failed"
                write_json(status_file, status)

    stopping = threading.Event()
    background_threads = []

    def remember_pick(cid):
        if cid:
            history[cid] = [history.get(cid, [0, 0])[0] + 1, int(time.time())]
            write_json(history_file, history)

    def find_videos(text, slug=None):
        """The YouTube karaoke fallback for a song being made (or, slug: for a made one), looked up after the guest has
        their answer. The caller has taken one of `video_slots`."""
        try:
            yt = lookup_videos(text, known=bool(slug))
            with lock:
                for e in party.queue:
                    if not e.get("yt") and (e["song_id"] == slug if slug else e.get("wish") == text):
                        e["yt"] = yt
                party.save()
        finally:
            video_slots.release()

    def back_up(entry):
        """A made song whose words are poorly timed: its video is looked up, if staff want that (video_backup)."""
        slug = entry["song_id"]
        if party.video_backup and party.weak(slug) and video_slots.acquire(blocking=False):  # both busy: the made song plays
            threading.Thread(target=find_videos, args=(song_name(slug), slug), daemon=True).start()

    # The internet link: many venue Wi-Fis keep phones from reaching the laptop, so phones come in over the internet
    # instead, through a free Cloudflare tunnel (cloudflared, installed by setup or put in tools/). Its address is new
    # each time it starts; the TV's QR code follows it.
    tunnel = [None]
    tunnel_proc = [None]
    tunnel_exe = Path(shutil.which("cloudflared") or root / "tools" / "cloudflared.exe")

    def run_tunnel():
        while not stopping.is_set():
            startup_timeout = None
            try:
                p = tunnel_proc[0] = subprocess.Popen([str(tunnel_exe), "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{settings['guest_port']}"],
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", **process_options())
                startup_timeout = threading.Timer(180, lambda process=p: stop_process(process))
                startup_timeout.daemon = True
                startup_timeout.start()
                for line in p.stdout:
                    url = tunnel_address(line)
                    if url and url != tunnel[0]:
                        if not tunnel_online(url):
                            continue
                        startup_timeout.cancel()
                        tunnel[0] = url
                        print(f"Guests over the internet: {url}/", flush=True)
            except Exception as err:  # anything at all: this thread is the internet link for the whole night
                print(f"Internet link problem: {type(err).__name__}: {err}", flush=True)
            finally:
                if startup_timeout:
                    startup_timeout.cancel()
            tunnel[0] = None
            print("Internet link dropped; trying again in 10 s. Phones on the pub's own network still work.", flush=True)
            stopping.wait(10)

    def start_tunnel():  # called once the server has its port, so a refused second copy leaves no stray tunnel
        if settings["internet_link"] and tunnel_exe.exists():
            t = threading.Thread(target=run_tunnel, daemon=True)
            background_threads.append(t); t.start()

    app.config["start_tunnel"] = start_tunnel
    join_url = lambda: settings["public_url"] or (tunnel[0] and tunnel[0] + "/") or f"http://{lan_ip()}:{settings['guest_port']}/"

    def body():
        value = request.get_json(silent=True)
        if value is None and not request.get_data():
            return {}
        if not isinstance(value, dict):
            raise QueueError("bad_request")
        return value

    wrong_pins = {}  # device address -> (failures, locked_until)
    # A staff phone that unlocked tonight holds a random token instead of the PIN. It works until the night rolls over,
    # however many wrong PINs a prankster with the TV's QR code sends meanwhile: lockouts only slow down PIN guesses.
    staff_tokens = {}  # sha256 digest -> (the night it was issued for, the Wi-Fi address it was issued to, or None: internet)
    internet_fails, wifi_fails = [], []  # when wrong PINs came in over the internet link / the Wi-Fi, last 10 minutes

    # Over the internet link every request arrives from cloudflared on this laptop, and Cloudflare's header names the
    # phone. Only requests from this laptop may carry it: a phone on the Wi-Fi could fake it to dodge the lockout.
    # Requests over the internet are never the TV, however local they look.
    via_internet = lambda: request.remote_addr in ("127.0.0.1", "::1") and ("Cf-Connecting-Ip" in request.headers or "Cf-Ray" in request.headers)
    public_request = lambda: bool(request.environ.get("karaoke.public")) or via_internet()
    client_ip = lambda: (via_internet() and request.headers.get("Cf-Connecting-Ip")) or request.remote_addr
    # Over the internet link many phones can share one address (mobile networks), so only Wi-Fi addresses group picks.
    wifi_address = lambda: None if via_internet() else address_block(request.remote_addr)

    guests_file = root / "guests.json"
    guests = {key: record for key, record in read_json_object(guests_file).items()
              if isinstance(record, dict) and isinstance(record.get("device"), str) and number(0, 10**11)(record.get("at")) is not None}
    limits, lookup_cache = {}, {}
    message = {}  # staff's words on the TV: {id, kind (text, last_call, break), text, until (0: until cleared)}
    lookup_slots, video_slots = threading.BoundedSemaphore(2), threading.BoundedSemaphore(2)

    def rate_limit(bucket, key, count, seconds):
        now = time.monotonic()
        with lock:
            expired = [k for k, (_, until) in limits.items() if until <= now]
            for k in expired:
                limits.pop(k, None)
            k = (bucket, address_block(key))
            used, until = limits.get(k, (0, now + seconds))
            if used >= count:
                raise QueueError("busy")
            if k not in limits and len(limits) >= RATE_TABLE:  # full: forget the one that would be forgotten first
                limits.pop(min(limits, key=lambda old: limits[old][1]))
            limits[k] = (used + 1, until)

    def guest_device(required=False):
        token = request.headers.get("X-Guest-Token", "")
        record = guests.get(token_digest(token)) if 32 <= len(token) <= 128 else None
        if record and record.get("at", 0) >= time.time() - 30 * 86400:
            return record["device"]
        if required and public_request():
            raise QueueError("guest_required")
        return None

    def cached_lookup(key, fn):
        with lock:
            hit = lookup_cache.get(key)
            if hit and hit[0] > time.monotonic():
                return hit[1]
        if not lookup_slots.acquire(blocking=False):
            raise QueueError("busy")
        try:
            value = fn()
            with lock:
                if len(lookup_cache) >= 512:
                    lookup_cache.pop(next(iter(lookup_cache)))
                lookup_cache[key] = (time.monotonic() + (600 if value else 5), value)
            return value
        finally:
            lookup_slots.release()

    def lookup_videos(text, refuse=False, known=False):
        """known: only from well-known karaoke channels, to stand in for a song that is made. refuse: the pick can only play as a video, so the guest hears now that none was found ("no_video"), that
        YouTube can't be reached ("offline") or that both lookups are busy ("busy", try again), instead of a song that
        never plays."""
        try:
            yt = cached_lookup(("known" if known else "video", text), lambda: karaoke_videos(text, known=True) if known else karaoke_videos(text))
        except QueueError:
            if refuse:
                raise
            return []
        if refuse and not yt:
            raise QueueError("no_video" if yt is not None else "offline")
        return yt or []

    def allowed_song(cid=None, slug=None):
        i = catalog.by_id.get(str(cid)) if cid else catalog.by_slug.get(slug)
        return i is not None and catalog._allowed(i, **filters())

    def hidden_song(name):
        """"Artist - Title", or the other way round as some videos have it: a song of the list this venue doesn't show."""
        one, sep, two = name.partition(" - ")
        return bool(sep) and any(slug in catalog.by_slug and not allowed_song(slug=slug) for slug in (slugify(one, two), slugify(two, one)))

    def look_for(text):
        """What else there is for a song typed in, kept ten minutes: a pick is checked against it."""
        found = cached_lookup(("find", text), lambda: offers(text, songs=party.can_make))
        if found is None:
            raise QueueError("offline")
        return found or {"songs": [], "videos": []}

    @app.before_request
    def ingress_policy():
        if not public_request() and not local_host(request.host):  # the PC-only listener: localhost or an address
            return jsonify(error="forbidden"), 403
        if public_request() and (request.path in ("/tv", "/print", "/api/next", "/api/done", "/api/filler", "/api/goodnight/cancel")
                                 or request.path.startswith("/library/")):
            return jsonify(error="forbidden"), 403
        if request.path.startswith("/api/"):
            with lock:
                old = party.event_date
                party.rollover()
                if old != party.event_date:
                    idle.update(dance=False, first=False)
                    clear_keys()
                    failed.clear(); prefetched.clear(); message.clear()  # last night's "Last call" isn't tonight's
        if public_request() and request.method == "POST" and request.path in ("/api/queue", "/api/wish"):
            owner = guest_device(required=True)
            rate_limit("pick-guest", owner, 5, 60)
            rate_limit("pick-ip", client_ip(), 60, 60)
        if public_request() and request.path in ("/api/search", "/api/browse"):
            rate_limit("search", client_ip(), 600, 60)
        if public_request() and request.path == "/api/find":
            rate_limit("find", client_ip(), 30, 60)  # each asks YouTube
        if public_request() and request.path == "/api/lyrics":
            rate_limit("lyrics", client_ip(), 120, 60)  # a phone asks once a song; a table of them, a few times

    @app.post("/api/guest")
    def guest_create():
        with lock:
            owner = guest_device()
            if owner:
                token = request.headers["X-Guest-Token"]
            else:
                rate_limit("guest-create", client_ip(), 240, 3600)
                token, owner = secrets.token_urlsafe(32), uuid.uuid4().hex
                cutoff = time.time() - 30 * 86400
                for key in [key for key, r in guests.items() if r.get("at", 0) < cutoff]:
                    guests.pop(key)
                if len(guests) >= 5000:  # full: the oldest ticket with no song waiting makes room
                    waiting = {e["device"] for e in party.queue} | {(party.now_playing or {}).get("device")}
                    oldest = min((k for k, r in guests.items() if r.get("device") not in waiting),
                                 key=lambda k: guests[k].get("at", 0), default=None)
                    if oldest is None:
                        raise QueueError("busy")
                    guests.pop(oldest)
                guests[token_digest(token)] = {"device": owner, "at": time.time()}
                if not write_json(guests_file, guests):
                    guests.pop(token_digest(token), None)
                    raise QueueError("storage_full")
            return jsonify(token=token, recovery_code=token)

    @app.post("/api/guest/recover")
    def guest_recover():
        rate_limit("recover", client_ip(), 10, 60)
        token = body().get("code")
        if not isinstance(token, str) or not 32 <= len(token) <= 128:
            raise QueueError("bad_recovery")
        with lock:
            record = guests.get(token_digest(token))
            if not record or record.get("at", 0) < time.time() - 30 * 86400:
                raise QueueError("bad_recovery")
        return jsonify(token=token, recovery_code=token)

    # "laptop": the TV is a laptop at the TV, linked to this PC (tv_link.py). Its launcher checks this before showing it.
    player_mode = lambda: "laptop" if (root / ".pub-tv" / "host_key").is_file() else "local"

    @app.get("/api/health")
    def health():
        return jsonify(ok=True, player_mode=player_mode(), version=VERSION)

    player = {"id": None, "seen": 0.0, "playhead": None}  # the one TV screen that runs the queue
    synctest_until = [0.0]
    show_code_until = [0.0]  # staff's "Show the join code": big on the TV until then
    # the made song the TV plays between singers: id, title, artist, started, and its moves if the room dances to it;
    # freeze: how often staff stopped the music in that dance; since: how many tracks since the last dance;
    # dance: staff started dancing: one dance song after another, also while the music between singers is off, until
    # they stop it or a singer is called; pick: the song they want next; first: started while singers wait, so one dance
    # song comes before the next singer and that's it
    idle = {"song": None, "since": 0, "dance": False, "pick": None, "first": False}
    idle_played = {}       # the songs that played between singers, the one played last at the end

    def stage_free():
        """Nobody singing, no sync test, and the night is on (requests open, or singers still waiting).
        Closed with nobody waiting is before or after the night: the PC may be left on."""
        return (not party.now_playing and not party.paused and not party.synctest and not night
                and (party.event_open or bool(party.upcoming())))

    def idle_music():
        """Music between singers: switched on, or staff started dancing."""
        return settings["idle_music"] or idle["dance"]

    def idle_allowed():
        return idle_music() and stage_free()

    def filler_songs():
        """Made songs that may play between singers, each with its song-list id.
        Taken without holding `lock`: a slow search holds `catalog_lock`."""
        with catalog_lock:
            return {slug: catalog.rows[i]["id"] for slug in catalog.ready if (i := catalog.by_slug.get(slug)) is not None
                    and catalog._allowed(i, **filters())}

    def spare_songs(ids):
        """Made songs the room may hear without taking a singer's away: {folder: its words}, those nobody waits for or sings now,
        and of these the ones not sung tonight either (holding `lock`)."""
        # by its words too: a song from YouTube is only known by what the guest typed, "Toto - Africa"
        words = lambda artist, title="": in_order(fold(f"{artist} {title}"))
        named = {s: words(songs[s].get("artist", ""), songs[s].get("title", "")) for s in ids if s in songs}
        theirs = party.queue + [e for e in (party.now_playing,) if e]
        line = {e["song_id"] for e in theirs} | {e.get("catalog") for e in theirs}
        wished = {words(e["wish"]) for e in theirs if e.get("wish")}
        sung = {words(s["artist"], s["title"]) for s in party.sung}
        free = [s for s in named if s not in line and ids[s] not in line and named[s] not in wished]
        return named, free, [s for s in free if named[s] not in sung]

    def not_lately(free):
        """One at random that hasn't played between singers yet, else the one played longest ago (holding `lock`)."""
        fresh = [s for s in free if s not in idle_played]
        pick = secrets.choice(fresh) if fresh else next((s for s in idle_played if s in free), None)
        if pick:
            idle_played.pop(pick, None)
            idle_played[pick] = True
        return pick

    def filler(change):
        """The track between singers: the one playing, or (change, or none yet) the next one: any ready song at random that
        hasn't played here yet, else the one played longest ago. Never a song in the line, nor one sung tonight unless
        nothing else is left: a small library plays on rather than fall silent.
        Every third track, or every one while staff let the room dance, it is one of the dance songs, if one is left that
        wasn't sung tonight."""
        ids = filler_songs()
        with lock:
            if change and idle["first"]:  # the one dance song is over: the karaoke goes on
                idle.update(song=None, first=False, dance=idle["dance"] and not party.upcoming())
            if not idle_allowed():
                idle["song"] = None
            elif change or not idle["song"] or idle["song"]["id"] not in songs:  # deleted since: never handed back
                now = time.time()
                named, free, unsung = spare_songs(ids)
                due = idle["dance"] or (settings["dance_along"] and idle["since"] >= 2)
                dances = [s for s in unsung if s in dance_songs] if due else []
                if idle["dance"]:  # the one staff picked, also when it's in the line; and better one sung tonight than none
                    dances = [idle["pick"]] if idle["pick"] in named else dances or [s for s in free if s in dance_songs]
                pick = not_lately(dances or unsung or free)
                idle.update(since=0 if dances else idle["since"] + 1, pick=None, first=idle["first"] and bool(dances))
                idle["song"] = pick and {"id": pick, "title": songs[pick].get("title", ""), "artist": songs[pick].get("artist", ""),
                                         "started": now, "catalog_id": ids[pick],  # phones pick it by that id
                                         **({"dance": dance_songs[pick], "freeze": 0} if dances else {})}
            return idle["song"]

    def tv_player():
        """A second TV screen (the PC's own browser, a second window) must not take the queue over. It may once the
        first has been gone 15 s: closed, or the laptop rebooted. Then the singer on stage starts again there."""
        pid, now = request.headers.get("X-Player", "")[:64], time.time()
        with lock:
            if player["id"] != pid and now - player["seen"] < 15:
                return False
            player.update(id=pid, seen=now)
            return True

    # A staff token works only the way it was issued: from the same address on the venue's Wi-Fi (copied off one
    # phone it opens nothing on another), or over the internet link, where a phone's address changes as it moves.
    staff_bond = lambda: (party.event_date, None if via_internet() else request.remote_addr)

    def staff_token_ok():
        token = request.headers.get("X-Staff", "")
        return 32 <= len(token) <= 128 and staff_tokens.get(token_digest(token)) == staff_bond()

    def locked(seconds, scope):
        """scope: "phone" (this one, five wrong PINs), "internet" or "wifi" (everyone that way in; the PC never)."""
        seconds = max(1, int(seconds + 0.999))
        r = jsonify(error="locked", retry_after=seconds, scope=scope)
        r.headers["Retry-After"] = str(seconds)
        return r, 429

    def admin(fn):
        @wraps(fn)
        def wrapped(*a, **kw):
            pc = not via_internet() and from_laptop(request.remote_addr)  # before the lock: it may look up names
            with lock:  # the counts in staff_refused are shared by 16 server threads
                refused = staff_refused(pc)
                if refused or not getattr(fn, "outside_lock", False):
                    return refused or staff_action(fn, *a, **kw)
            return staff_action(fn, *a, **kw)  # it looks things up on the internet, so it takes the lock itself
        return wrapped

    def outside_lock(fn):
        """A staff route that waits on the network (a song's lyrics, karaoke videos): run after the PIN check,
        without the lock, so the TV and the phones aren't held up. It takes the lock for what it changes."""
        fn.outside_lock = True
        return fn

    def staff_refused(pc):
        """None for tonight's staff token or the right PIN; else the answer: wrong PIN, or locked for a while."""
        if staff_token_ok():
            return None
        who, now = address_block(client_ip()), time.time()  # an IPv6 phone's whole /64 is one phone
        for address in [address for address, record in wrong_pins.items() if now - record[2] > 600]:
            wrong_pins.pop(address, None)
        fails, until, _ = wrong_pins.get(who, (0, 0, now))
        internet_fails[:] = [t for t in internet_fails if now - t < 600]
        wifi_fails[:] = [t for t in wifi_fails if now - t < 600]
        # many addresses guessing at once (one attacker can have thousands): that way in closes for all for a
        # while, the internet link after 30 wrong PINs in 10 minutes, the Wi-Fi after 60. The PC itself never.
        if now < until:
            return locked(until - now, "phone")
        if via_internet() and len(internet_fails) >= 30:
            return locked(internet_fails[-30] + 600 - now, "internet")
        if not pc and not via_internet() and len(wifi_fails) >= 60:
            return locked(wifi_fails[-60] + 600 - now, "wifi")
        pin = str(settings["pin"]).strip()
        # an empty PIN would let in anyone who sends none; 1234 won't do on the internet
        if len(pin) < 4 or (public_request() and pin == DEFAULT_SETTINGS["pin"]):
            return jsonify(error="pin_too_easy"), 409
        if not hmac.compare_digest(request.headers.get("X-Pin", "").encode(), str(settings["pin"]).encode()):
            fails += 1  # five wrong guesses lock that device out for a minute
            if who not in wrong_pins and len(wrong_pins) >= 4096:
                return locked(60, "phone")
            wrong_pins[who] = (0, now + 60, now) if fails >= 5 else (fails, 0, now)
            if via_internet():
                internet_fails.append(now)
            elif not pc:
                wifi_fails.append(now)
            print(f"Wrong staff PIN from {who}{' (internet link)' if via_internet() else ''}", flush=True)
            return jsonify(error="forbidden"), 403
        wrong_pins.pop(who, None)
        return None

    def staff_action(fn, *a, **kw):
        if request.method != "GET":  # what staff did and from where, in the server window; looking isn't doing
            print(f"Staff action from {client_ip()}: {request.path.removeprefix('/api/admin/')}", flush=True)
        return fn(*a, **kw)

    laptop, looked = {"127.0.0.1", "::1"}, [-1e9]

    def from_laptop(addr):
        """The TV may be opened as localhost or by the address shown under the QR code: both are this laptop.
        Never call it holding `lock`: looking up this PC's own names can take seconds."""
        if addr not in laptop and time.monotonic() - looked[0] > 60:  # the address can change (Wi-Fi, DHCP): look again,
            looked[0] = time.monotonic()                               # once a minute at most, not on every phone's guess
            laptop.add(lan_ip())
            try:
                laptop.update(socket.gethostbyname_ex(socket.gethostname())[2])
            except OSError:
                pass
        return addr in laptop

    def tv_only(fn):  # the TV runs on the laptop itself; a guest's phone must not drive the queue
        @wraps(fn)
        def wrapped(*a, **kw):
            # JSON only: a browser asks first before another website may send that, so no web page open on this
            # laptop can skip singers; and the TV is opened by address, never by a website's name
            if public_request() or not from_laptop(request.remote_addr) or not request.is_json or not local_host(request.host):
                return jsonify(error="forbidden"), 403
            if not tv_player():
                return jsonify(error="other_player"), 403
            return fn(*a, **kw)
        return wrapped

    @app.errorhandler(QueueError)
    def queue_error(e):
        code = e.args[0]
        response = jsonify(error=code)
        if code == "busy":
            response.headers["Retry-After"] = "5"
        status = {"busy": 429, "forbidden": 403, "guest_required": 403, "not_found": 404,
                  "storage_full": 503, "offline": 503}.get(code, 400)
        return response, status

    @app.errorhandler(404)
    @app.errorhandler(405)
    @app.errorhandler(413)
    @app.errorhandler(500)
    def api_http_error(e):
        """Phones and the TV read every /api/ answer as JSON, failures too."""
        if not request.path.startswith("/api/"):
            return e
        status = getattr(e, "code", 500)
        return jsonify(error={404: "not_found", 405: "bad_request", 413: "too_large"}.get(status, "error")), status

    for page in ("admin", "tv", "stage"):
        app.add_url_rule(f"/{page}", page, lambda page=page: send_from_directory(static, f"{page}.html"))
    # The TV page in its two quiet modes: a second screen that never runs the queue, and a look shown on a phone.
    for page in ("board", "preview"):
        app.add_url_rule(f"/{page}", page, lambda: send_from_directory(static, "tv.html"))

    @app.get("/print")
    def print_page():
        with lock:
            tick("printed")  # the table cards: one line of staff's first-night checklist
        return send_from_directory(static, "print.html")
    app.add_url_rule("/", "guest", lambda: send_from_directory(static, "guest.html"))

    @app.get("/library/<slug>/<name>")
    def library_file(slug, name):
        if slug not in songs or name not in LIBRARY_FILES:
            abort(404)
        return send_from_directory(root / "library" / slug, name)

    @app.get("/library/<slug>/<int(signed=True):key>/<name>")
    def library_key(slug, key, name):
        if (slug, key) not in keys_ready or name not in LIBRARY_FILES:
            abort(404)
        return send_from_directory(keys_folder / slug / str(key), name)

    def follow_view():
        """Where the TV is in the song on stage, for screens that follow it: fresh (under 3 s) and for this song only."""
        ph, np = player["playhead"], party.now_playing
        if not ph or not np or ph[0] != np["id"] or time.monotonic() - ph[2] >= 3:
            return None
        return {"id": ph[0], "t": ph[1], "age": round(time.monotonic() - ph[2], 2), "running": not party.paused}

    lyric_cache = None  # (entry id, song id, lines), guarded by the queue lock
    @app.get("/api/lyrics")
    def api_lyrics():
        """The words and their times of the song on stage, for the singer's monitor and phones singing along. The one
        library file a phone may read, and only for the song being sung now."""
        nonlocal lyric_cache
        with lock:
            np = party.now_playing
            if not np or np["song_id"] not in songs:
                raise QueueError("not_found")
            eid, slug = np["id"], np["song_id"]
            if lyric_cache and lyric_cache[:2] == (eid, slug):
                return jsonify(id=eid, lines=lyric_cache[2])
        raw = read_json(root / "library" / slug / "lyrics.json", None)
        if not isinstance(raw, list):
            raise QueueError("not_found")
        lines, seconds = [], number(0, 7200)
        for line in raw:
            if not isinstance(line, dict) or not isinstance(line.get("text"), str):
                continue
            start, end = seconds(line.get("start")), seconds(line.get("end"))
            if start is None or end is None or end < start:
                continue
            timed_words = []
            if isinstance(line.get("words"), list):
                for word in line["words"]:
                    if not isinstance(word, dict) or not isinstance(word.get("w"), str) or seconds(word.get("t")) is None:
                        continue
                    timed = {"w": word["w"], "t": word["t"]}
                    if seconds(word.get("e")) is not None:
                        timed["e"] = word["e"]
                    timed_words.append(timed)
            lines.append({"start": start, "end": end, "text": line["text"], "words": timed_words})
        with lock:
            if party.now_playing is not np:
                raise QueueError("not_found")
            lyric_cache = (eid, slug, lines)
        return jsonify(id=eid, lines=lines)

    @app.get("/api/search")
    def api_search():
        q = request.args.get("q", "")[:80]
        refresh_library()
        with catalog_lock:
            rows, artists = catalog.search(q, **filters()), catalog.artists(q)
        with lock:
            return jsonify(songs=[mark(v) for v in rows], artists=artists)

    @app.get("/api/find")
    def api_find():
        """A song the list doesn't have, looked up outside: songs to make and karaoke videos, by artist and title, for
        the guest to pick the right one."""
        text = typed_song(request.args.get("q"))
        found = look_for(text) if text else {"songs": [], "videos": []}
        with lock:
            songs = [mark(catalog.view(catalog.by_slug[slug])) if slug in catalog.by_slug else {**song, "status": "make"}
                     for song in found["songs"] if not hidden_song(f"{song['artist']} - {song['title']}")
                     for slug in [slugify(song["artist"], song["title"])]]
            videos = [{**v, "yt": v["yt"][0]} for v in found["videos"] if not hidden_song(v["title"])]
        return jsonify(songs=songs, videos=videos)

    @app.get("/api/browse")
    def api_browse():
        """A shelf of songs to scroll (?shelf=top&page=0), or every song by one artist (?artist=Queen)."""
        page = request.args.get("page", "0")
        page = int(page) if page.isdecimal() and len(page) <= 6 else 0
        refresh_library()
        artist = request.args.get("artist")
        with lock:
            picked = popular()
        with catalog_lock:
            rows = (catalog.by_artist(artist, **filters()) if artist else
                    catalog.shelf(request.args.get("shelf", "top"), page=page, popular=picked, **filters()))
        with lock:
            return jsonify(songs=[mark(v) for v in rows])

    def venue_look():
        """The everyday look, and tonight's special-night look when there is one (look.js shows that one instead).
        With the logos of the look that shows: its own, else the ones for every look. The TV changes between several."""
        night = night_look(settings["nights"], date.fromisoformat(party.day()))
        mine = lambda look: [f"/logo/{e['file']}" for e in settings["logos"] if e["look"] == look]
        shown = mine(night or settings["look"]) or mine("")
        return {**{k: settings[k] for k in ("look", "accent", "icon")}, "logo": shown[0] if shown else "", "logos": shown, "night": night}

    @app.get("/logo/<name>")
    def logo(name):
        if name not in {e["file"] for e in settings["logos"]}:
            abort(404)
        return send_from_directory(root, name)

    @app.get("/api/state")
    def api_state():
        device = guest_device() or (None if public_request() else request.args.get("device"))
        on_pc = not via_internet() and from_laptop(request.remote_addr)  # before the lock: it may look up this PC's names
        with lock:
            if "X-Player" in request.headers and not public_request() and on_pc and tv_player():
                player["sound"] = request.headers.get("X-Sound") != "off"  # off: nobody has clicked the TV page yet
                player["hidden"] = request.headers.get("X-Hidden") == "1"  # covered, minimised or behind another tab: no picture
                at, _, eid = request.headers.get("X-Playhead", "").partition(" ")  # "seconds entry-id" while a song plays
                try:
                    at = number(0, 7200)(float(at))  # a checked number: a NaN here would break every page's JSON
                except ValueError:
                    at = None
                player["playhead"] = (eid[:64], round(at, 1), time.monotonic()) if at is not None and eid else None
                fps, _, chip = request.headers.get("X-Draw", "").partition(" ")  # "frames-a-second chip"; "-": still, no rate
                try:
                    fps = number(0, 240)(float(fps))
                except ValueError:
                    fps = None
                if chip:
                    player["draw"] = {"fps": None if fps is None else round(fps), "chip": "".join(c for c in chip if c.isprintable())[:80]}
            if party.synctest and time.monotonic() > synctest_until[0]:
                party.synctest = False
            if night.get("off_at") and time.time() > night["off_at"] + 120:  # it didn't go off (called off outside the app)
                night.clear()
            now = time.time()
            night_view = night and {"made": night["made"], "until_in": max(0, round(night["until"] - now)),
                                    "since": round(now - night["started"]),
                                    "off_in": max(0, round(night["off_at"] - now)) if night.get("off_at") else None}
            waits, upcoming = make_waits(), party.upcoming()
            next_pick = party.next_pick(upcoming)
            queue, staff = [view(e, device) for e in upcoming], staff_token_ok()
            away = {e["id"]: view(e, device) for e in party.away() if staff or device and e["device"] == device}
            gap, np = settings["upnext_seconds"] + settings["interlude_seconds"], party.now_playing
            ahead = max(0, song_seconds(np) + gap - (now - np.get("called", now))) if np else 0
            for v, e in zip(queue, upcoming):
                if v["status"] in ("making", "waiting"):
                    v["make_min"] = waits.get(e.get("wish"), math.ceil(make_estimate() / 60))
                v["wait"] = max(math.ceil(ahead / 60), v.get("make_min", 0))  # minutes until their turn, about
                ahead += song_seconds(e) + gap
            extra = {"new_wait": math.ceil(ahead / 60), "guest_name": party.guest_name(party.ticket(device))}
            if staff:  # staff see how many songs each phone has waiting; guests never learn who shares one
                for v in queue + list(away.values()):
                    e = party._find(v["id"])
                    v["phone_songs"] = sum(Party.same_phone(x, e) for x in party.queue)
                    v["can_play"] = party.playable(e)
                    v["by_staff"] = e["device"].startswith("staff-")  # added at the desk: there is no phone to block
                extra["alerts"], extra["checklist"], extra["summary"] = alerts(), checklist(), party.summary()
                extra["dances"] = sum(slug in songs for slug in dance_songs)  # dance songs that are made
            return jsonify(queue=queue, away=list(away.values()), now_playing=playing(device), notes=party.notes_for(device), **extra,
                           paused=party.paused, volume=party.volume, help_vocals=party.help_vocals,
                           join_url=join_url(),  # the Wi-Fi password is for the TV and table cards, not the internet
                           wifi={"name": settings["wifi_name"], "password": "" if public_request() else settings["wifi_password"],
                                 "has_password": bool(settings["wifi_password"])},
                           event={"date": party.event_date, "open": party.event_open, "sung": len(party.sung)},
                           message=message_view(), playhead=follow_view(),
                           next_up=next((v for v, e in zip(queue, upcoming) if e is next_pick), None),
                           pub_name=settings["pub_name"], look=venue_look(), nights=settings["nights"], logos=settings["logos"], version=version(), app_version=VERSION,
                           shelves=settings["shelves"], upnext_seconds=settings["upnext_seconds"],
                           interlude_seconds=settings["interlude_seconds"], ui_languages=settings["ui_languages"],
                           songs_per_singer=settings["songs_per_singer"], nudge=party.nudge, synctest=party.synctest,
                           words_off=bool(party.now_playing and party.words_off(party.now_playing["song_id"])),
                           display={**DEFAULT_DISPLAY, **settings.get("display", {})}, maker={**making, "pct": progress()} if making else {},
                           making_minutes=math.ceil(make_estimate() / 60),
                           idle={"music": idle_music(), "free": stage_free(), "dance": idle["dance"], "first": idle["first"], "volume": settings["idle_volume"], "lyrics": settings["idle_lyrics"],
                                 "song": idle["song"] if idle_allowed() else None},
                           night=night_view or None, can_make=party.can_make, can_key=can_key[0], cheers=settings["cheers"],
                           show_code=max(0, math.ceil(show_code_until[0] - time.monotonic())),  # seconds left, a whole number
                           power={"here": not via_internet(), "off": CAN_SWITCH_OFF,  # tv: the TV page, for a page open on the PC itself
                                  "tv": f"http://localhost:{settings['port']}/tv" if on_pc else None},
                           rules={k: settings[k] for k in ("max_wait_seconds", "hide_explicit", "languages", "auto_download", "library_max_gb",
                                                    "idle_music", "idle_volume", "idle_lyrics", "gap_music", "video_backup", "dance_along", "dancers", "cheers", "applause")})

    @app.post("/api/queue")
    def api_add():
        """A guest picks a song: from the library (song_id) or from the whole list (catalog_id).
        A song nobody has made yet is checked for timed lyrics first, then made before the guest's turn."""
        b = body()
        return pick_song(b, guest_device(required=True) or b.get("device", ""), wifi_address())

    def pick_song(b, device, address, staff=False):
        """A pick from the library (song_id) or the song list (catalog_id), by a guest or by staff (staff=True)."""
        name, cid = b.get("name"), b.get("catalog_id")
        if not cid:
            with lock:
                if not isinstance(b.get("song_id"), str) or not allowed_song(slug=b["song_id"]):
                    raise QueueError("unknown_song")
                entry = party.add(name, device, b.get("song_id"), address=address, staff=staff)
                back_up(entry)
                return jsonify(view(entry, device))
        clean_name(name)
        refresh_library()
        full = party.can_make and storage()["blocked"]  # before the lock: the first measurement walks the disk
        with lock:
            row = catalog.get(str(cid))
            if not row or not allowed_song(cid=cid):
                raise QueueError("unknown_song")
            if row["status"] == "ready":
                entry = party.add(name, device, row["slug"], catalog=row["id"], address=address, staff=staff)
                back_up(entry)
                remember_pick(row["id"])
                return jsonify(view(entry, device))
            text = f"{row['artist']} - {row['title']}"
            if full:
                raise QueueError("storage_full")
            party.check(name, "", text, device, staff, address)  # over the limit or already queued: say so before the slow checks
            known = status.get(row["id"]) or ("failed" if text in gave_up() else None)
        if not party.can_make:
            yt = lookup_videos(text, refuse=True)
            with lock:
                entry = party.add(name, device, "", wish=text, yt=yt, catalog=row["id"], address=address, staff=staff)
                remember_pick(row["id"])
                return jsonify(view(entry, device))
        if known is None:  # the network checks run outside the lock so other phones aren't held up
            ok = cached_lookup(("lyrics", row["id"]), lambda: has_synced_lyrics(row["artist"], row["title"]))
            if ok is None:
                raise QueueError("offline")
            if not ok:
                known = "no_lyrics"
                with lock:
                    status[row["id"]] = known
                    write_json(status_file, status)
        if known:  # can't be made: the guest may still sing along to a YouTube karaoke video
            if not b.get("video"):
                raise QueueError("no_lyrics")
            yt = lookup_videos(text, refuse=True)
            with lock:
                entry = party.add(name, device, "", wish=text, yt=yt, catalog=row["id"], video=True, address=address, staff=staff)
                remember_pick(row["id"])
                return jsonify(view(entry, device))
        with lock:
            entry = party.add(name, device, "", wish=text, catalog=row["id"], address=address, staff=staff)
            remember_pick(row["id"])
            out = view(entry, device)
        def make():  # outside the lock: the TV and the other phones don't wait for a process to end
            if not party.ready(entry):  # ready: a video of it was found, and staff want that rather than wait (video_backup)
                hurry()
                wake.set()

        def look():
            find_videos(text)
            make()
        looking = video_slots.acquire(blocking=False)
        if not (looking and party.video_backup):  # else the song maker starts only if there is no video: the PC stays quiet
            make()
        if looking:
            threading.Thread(target=look, daemon=True).start()
        return jsonify(out)

    @app.post("/api/name")
    def api_name():
        """Correct the display name for this guest ticket, including its songs in the queue."""
        b = body()
        device = guest_device(required=True) or b.get("device", "")
        with lock:
            name = party.rename_guest(device, b.get("name"), wifi_address())
        return jsonify(ok=True, name=name)

    @app.post("/api/cheer")
    def api_cheer():
        """A cheer from a phone for the singer on stage: sparks on the TV and the count on the applause card."""
        b = body()
        device = guest_device(required=True) or str(b.get("device", ""))[:64]
        with lock:
            if not settings["cheers"]:
                raise QueueError("cheers_off")
            current = party.now_playing
            if not current or ("id" in b and b["id"] != current["id"]):
                raise QueueError("no_song")
            rate_limit("cheer", device or client_ip(), 10, 30)  # one phone: ten in half a minute
            rate_limit("cheer-ip", client_ip(), 60, 30)  # one address, whatever phones are behind it
            current["cheers"] = min(9999, current.get("cheers", 0) + 1)
        return jsonify(ok=True)

    @app.post("/api/queue/<entry_id>/later")
    def api_later(entry_id):
        device = guest_device(required=True) or request.args.get("device")
        with lock:
            party.later(entry_id, device)
        return jsonify(ok=True)

    @app.post("/api/queue/<entry_id>/key")
    def api_key(entry_id):
        """A guest has their own song played higher or lower."""
        device = guest_device(required=True) or request.args.get("device")
        with lock:
            party.set_key(party.own(entry_id, device), body().get("key"))
        keys_wake.set()
        return jsonify(ok=True)

    @app.post("/api/admin/key")
    @admin
    def admin_key():
        """Staff change the key of the song on stage, also while it plays."""
        if not party.now_playing:
            raise QueueError("bad_request")
        party.set_key(party.now_playing, body().get("key"))
        keys_wake.set()
        return jsonify(ok=True)

    @app.post("/api/queue/<entry_id>/here")
    def api_here(entry_id):
        """"I'm here": a singer staff set aside is back."""
        device = guest_device(required=True) or request.args.get("device")
        with lock:
            party.here(entry_id, device)
        return jsonify(ok=True)

    @app.delete("/api/queue/<entry_id>")
    def api_remove(entry_id):
        with lock:
            party.remove(entry_id, device=guest_device(required=True) or request.args.get("device"))
        return jsonify(ok=True)

    @app.post("/api/wish")
    def api_wish():
        b = body()
        return wish_song(b, guest_device(required=True) or b.get("device", ""), wifi_address())

    def typed_song(text):
        text = visible(re.sub("[–—]", "-", str(text or "")))[:120]  # "ABBA – Waterloo" -> "ABBA - Waterloo"
        return "" if text.startswith(("RETIME ", "REMAKE ")) else text  # commands to the song maker, for staff only

    def wish_song(b, device, address, staff=False):
        """A song that isn't in the song list ("Artist - Title"): made if it can be, else a karaoke video. yt: the video
        picked from those found for `text`; a phone can't send any other."""
        text, yt = typed_song(b.get("text")), None
        if text and b.get("yt"):
            video = next((v for v in look_for(text)["videos"] if v["yt"][0] == b["yt"]), None)
            if not video:
                raise QueueError("no_video")
            text, yt = typed_song(video["title"]), video["yt"]
        if not text:
            return jsonify(error="empty"), 400
        full = party.can_make and not yt and storage()["blocked"]  # before the lock: the first measurement walks the disk
        with lock:
            if full:
                raise QueueError("storage_full")
            if hidden_song(text):
                raise QueueError("unknown_song")
            party.check(b.get("name"), "", text, device, staff, address)  # fail fast, before the slow YouTube search
            hopeless = bool(yt) or text in gave_up()  # a video was picked, or tried tonight and couldn't be made
        yt = yt or lookup_videos(text, refuse=hopeless or not party.can_make)
        with lock:
            entry = party.add(b.get("name"), device, "", wish=text, yt=yt, video=hopeless, address=address, staff=staff)
            out = view(entry, device)
            wishes = root / "wishes.txt"  # accepted: the nightly maker run picks it up even if tonight's attempt fails
            if not hopeless:
                try:
                    known = wishes.read_text(encoding="utf-8-sig", errors="replace").splitlines() if wishes.exists() else []
                    if text.casefold() not in {k.casefold() for k in known}:
                        if not write_text(wishes, "".join(k + "\n" for k in [*known, text][-1000:])):
                            print("warning: could not save wishes.txt", flush=True)
                except OSError:
                    print("warning: could not read wishes.txt", flush=True)
        if not party.ready(entry):
            hurry()
        wake.set()
        return jsonify(out)

    @app.post("/api/next")
    @tv_only
    def api_next():
        with lock:
            if idle["first"] and stage_free():
                return jsonify(entry=None)  # staff want a dance song before the next singer
            if not party.now_playing and party.next():  # a singer is called: the music between singers stops, and the dancing
                idle.update(song=None, dance=False, first=False)
                player["playhead"] = None
            return jsonify(entry=playing())

    @app.post("/api/filler")
    @tv_only
    def api_filler():
        """Music between singers: the track the TV is to play. ended: the id of the one that just finished."""
        ended = body().get("ended")
        with lock:
            current = idle["song"]
        return jsonify(song=filler(change=bool(current) and ended == current["id"]))

    @app.post("/api/gap")
    @tv_only
    def api_gap():
        """Music while the next singer is called: the made song whose music the TV plays, without the voice. None: no music."""
        ids = filler_songs()
        with lock:
            _, free, unsung = spare_songs(ids)
            return jsonify(id=not_lately(unsung or free) if settings["gap_music"] else None)

    @app.post("/api/done")
    @tv_only
    def api_done():
        b = body()
        with lock:
            if b.get("error") and party.now_playing:  # the TV skipped a song it couldn't load: say why in the server window
                print(f"Skipped {party.now_playing['song_id'] or party.now_playing.get('wish')}:{str(b['error'])[:200]} ({request.user_agent.string[:120]})", flush=True)
            return jsonify(ok=party.done(b.get("id"), failed=b.get("error")))

    @app.post("/api/admin/check")
    @admin
    def admin_check():
        """The PIN was right: this phone gets tonight's staff token, so it needn't keep the PIN."""
        for digest in [d for d, (night, _) in staff_tokens.items() if night != party.event_date]:  # last night's
            staff_tokens.pop(digest)
        if len(staff_tokens) >= 200:  # staff phones per night: plenty
            staff_tokens.pop(next(iter(staff_tokens)))
        token = secrets.token_urlsafe(32)
        staff_tokens[token_digest(token)] = staff_bond()
        return jsonify(ok=True, token=token)

    def message_view():
        """Staff's words on the TV, or None. A timed one ends by itself, and a break with it; a break outlives a restart."""
        if message and message["until"] and party.now() >= message["until"]:
            message.clear()
        if not message and party.break_until > party.now():
            message.update(id=secrets.token_hex(4), kind="break", text="", until=party.break_until)
        if not message:
            return None
        left = max(0, math.ceil(message["until"] - party.now())) if message["until"] else None
        return {"id": message["id"], "kind": message["kind"], "text": message["text"], "left": left}

    @app.get("/api/admin/summary")
    @admin
    def admin_summary():
        return jsonify(party.summary())

    @app.post("/api/admin/message")
    @admin
    def admin_message():
        """Words for the room on the TV: typed (80 characters, for some minutes or until cleared), or a preset.
        "last_call" also closes requests; "break" calls nobody for its minutes (10 unless said). A new one replaces the
        last, and ends a break."""
        b = body()
        preset, minutes = b.get("preset"), b.get("minutes", 0)
        if b.get("action") == "clear":
            message.clear(); party.break_until = 0.0; party.save()
            return jsonify(ok=True)
        if number(0, 240, int)(minutes) is None:
            raise QueueError("bad_request")
        text, until = "", party.now() + minutes * 60 if minutes else 0
        if preset == "last_call":
            party.event_open = False
        elif preset == "break":
            until = party.now() + (minutes or 10) * 60
        elif preset is None:
            text = words(80)(b.get("text"))
            if text is None:
                raise QueueError("bad_request")
        else:
            raise QueueError("bad_request")
        party.break_until = until if preset == "break" else 0.0
        party.save()
        message.clear()
        message.update(id=secrets.token_hex(4), kind=preset or "text", text=text, until=until)
        return jsonify(ok=True)

    @app.post("/api/admin/event")
    @admin
    def admin_event():
        action = body().get("action")
        if action == "start":
            if party.now_playing:
                raise QueueError("song_playing")
            party.new_event()
            idle.update(dance=False, first=False)
            message.clear()
            failed.clear(); prefetched.clear(); clear_keys()
        elif action in ("close", "open"):
            party.event_open = action == "open"
            idle.update(dance=False, first=False)
            party.save()
            if action == "open":
                keep_on()
                if message.get("kind") == "last_call":  # requests open again: last call is over
                    message.clear()
        else:
            raise QueueError("bad_request")
        wake.set()
        return jsonify(ok=True)

    @app.post("/api/admin/goodnight")
    @admin
    def admin_goodnight():
        """After closing: make songs for 1, 2 or 4 hours, then switch this PC off. From the venue's network or the PC
        only: never through the internet link, where nobody is beside the PC to see it go off."""
        b = body()
        if via_internet():
            raise QueueError("local_only")
        if b.get("action") == "cancel":
            keep_on()
            return jsonify(ok=True)
        if b.get("action") != "start" or type(b.get("hours")) is not int or b["hours"] not in (1, 2, 4):
            raise QueueError("bad_request")
        if party.now_playing or party.upcoming():  # whoever is still away isn't waited for
            raise QueueError("queue_busy")
        party.event_open = False
        party.save()
        idle.update(song=None, dance=False, first=False)
        keep_on()  # started again during the 60 s warning: that shutdown is called off first
        night.update(until=time.time() + b["hours"] * 3600, started=time.time(), made=0)
        note_night()
        if not party.can_make:  # no song maker on this PC: nothing to make
            night_over()
        wake.set()
        return jsonify(ok=True)

    @app.post("/api/goodnight/cancel")
    @tv_only
    def tv_keep_on():
        """A key or a click on the TV during the 60 s warning keeps the PC on."""
        with lock:
            if night.get("off_at"):
                keep_on()
        return jsonify(ok=True)

    @app.get("/api/admin/health")
    @admin
    def admin_health():
        return jsonify(ok=True, storage=storage(), worker={"available": party.can_make,
                       "running": bool(proc[0] and proc[0].poll() is None), "job": dict(making),
                       "timeout_seconds": settings["maker_timeout_seconds"], **worker_status, "last_song": last_song()},
                       last_night=last_night[0] if last_night[0] and not night and time.time() - last_night[0]["at"] < 86400 else None,
                       connection={"internet": bool(tunnel[0] or settings["public_url"]), "join_url": join_url(),
                                   "lan_url": f"http://{lan_ip()}:{settings['guest_port']}/"},
                       tv={"mode": player_mode(), "seen": player["seen"] or None, "connected": time.time() - player["seen"] < 15,
                           "sound": player.get("sound", True), **{k: (player.get("draw") or {}).get(k) for k in ("chip", "fps")},
                           "link": app.config["tv_link"]()},  # None: no laptop at the TV; False: its link stopped
                       backup=maintenance_status,  # guests wait for most songs when nothing is made ahead of them:
                       library={"auto": settings["auto_download"], "limit_reached": storage()["library_gb"] >= settings["library_max_gb"]})

    @app.post("/api/admin/add")
    @admin
    @outside_lock
    def admin_add():
        """Staff put a singer in the queue: someone without a phone, or a song typed in. Past the limit for one
        phone and while requests are closed; the same song checks as a guest's pick."""
        b = body()
        device = "staff-" + secrets.token_hex(4)  # their own "phone": removing all of a phone's songs takes only this
        if b.get("wish"):
            return wish_song({**b, "text": b["wish"]}, device, None, staff=True)
        return pick_song(b, device, None, staff=True)

    @app.post("/api/admin/skip")
    @admin
    def admin_skip():
        return jsonify(ok=party.done(body().get("id"), skipped=True))

    @app.post("/api/admin/rename")
    @admin
    def admin_rename():
        b = body()
        party.rename(b.get("id"), b.get("name"))
        return jsonify(ok=True)

    @app.post("/api/admin/block")
    @admin
    def admin_block():
        party.block(body().get("id"))
        return jsonify(ok=True)

    @app.post("/api/admin/defer")
    @admin
    def admin_defer():
        party.defer(body().get("id"))
        return jsonify(ok=True)

    @app.post("/api/admin/back")
    @admin
    def admin_back():
        """"Is back", and Undo of "Come back later"."""
        party.here(body().get("id"), staff=True)
        return jsonify(ok=True)

    @app.post("/api/admin/playnow")
    @admin
    def admin_play_now():
        """This singer on stage at once. The TV sees another song on stage and changes to it."""
        party.play_now(body().get("id"))
        idle.update(song=None, dance=False, first=False)
        player["playhead"] = None
        return jsonify(ok=True)

    @app.post("/api/admin/restore")
    @admin
    def admin_restore():
        party.restore(body().get("id"))
        return jsonify(ok=True)

    @app.post("/api/admin/filler")
    @admin
    def admin_filler():
        """next: another track between singers. dance: one dance song after another from now on, the first one of them
        `song` if staff picked it, but only one while singers wait; stop: no more of them. The TV sees no track, fades this one out and asks for the
        next. freeze: the music stops for a moment in the dance on the TV."""
        action, song = body().get("action"), body().get("song")
        if action not in ("next", "dance", "stop", "freeze") or (song is not None and str(song) not in dance_songs):
            raise QueueError("bad_request")
        with lock:
            if action == "dance":
                idle.update(song=None, pick=song, dance=True, first=bool(party.now_playing or party.upcoming()))
            elif action == "next":
                idle.update(song=None, pick=None)
            elif action == "stop":
                idle.update(song=None, dance=False, first=False)
            elif idle["song"] and "dance" in idle["song"]:
                idle["song"]["freeze"] += 1
        return jsonify(ok=True)

    @app.get("/api/admin/dances")
    @admin
    def admin_dances():
        """The dance songs staff can start: the made ones, by artist."""
        ready = filler_songs()
        with lock:
            rows = [{"id": s, "title": songs[s].get("title", ""), "artist": songs[s].get("artist", "")} for s in dance_songs if s in ready and s in songs]
        return jsonify(songs=sorted(rows, key=lambda r: (fold(r["artist"]), fold(r["title"]))))

    @app.post("/api/admin/restart")
    @admin
    def admin_restart():
        """The playing song again from the top, after a false start. The TV sees the count go up.
        The id is the song staff saw: a late tap must not restart the next singer."""
        np = party.now_playing
        if not np or np["id"] != body().get("id"):
            return jsonify(ok=False)
        np["restarts"] = np.get("restarts", 0) + 1
        player["playhead"] = None
        party.paused = False  # starting again means playing
        party.save()
        return jsonify(ok=True)

    @app.post("/api/admin/showcode")
    @admin
    def admin_showcode():
        """The join code big on the TV for 30 s, and a longer card with a bigger code between the next two songs."""
        show_code_until[0] = time.monotonic() + 30
        return jsonify(ok=True)

    @app.post("/api/admin/pause")
    @admin
    def admin_pause():
        party.paused = bool(body().get("paused"))
        party.save()
        return jsonify(ok=True)

    @app.post("/api/admin/pin")
    @admin
    def admin_pin():
        party.pin(body().get("id"))
        return jsonify(ok=True)

    @app.post("/api/admin/move")
    @admin
    def admin_move():
        b = body()
        if isinstance(b.get("order"), list):  # Undo: the line as it was before the move
            party.put_in_order(b["order"])
            return jsonify(ok=True)
        to = b.get("to")
        if type(to) is not int or to < 0:
            raise QueueError("bad_request")
        before = party.order()
        party.move(b.get("id"), to)
        return jsonify(ok=True, order=before)

    @app.post("/api/admin/remove")
    @admin
    def admin_remove():
        b = body()
        if b.get("phone"):  # every song the phone that picked this one has waiting
            gone = party.remove_phone(b.get("id"))
        else:
            gone = party.remove(b.get("id"), staff=True)
        return jsonify(ok=True, removed=[e["id"] for e in gone])  # for Undo

    def level(top=1.0):
        try:
            return min(top, max(0.0, float(body().get("level"))))
        except (TypeError, ValueError):
            raise QueueError("bad_level") from None

    @app.post("/api/admin/volume")
    @admin
    def admin_volume():
        party.volume = level(2.0)  # above 1 the TV makes it louder than the song was made, with a limiter
        party.save()
        return jsonify(ok=True)

    def update_playing_song(**fields):
        """Staff changes to the playing song are kept in its song.json for next time. A YouTube wish has no song.json."""
        return update_song(party.now_playing and party.now_playing["song_id"], **fields)

    def update_song(slug, **fields):
        if slug not in songs:
            return True
        songs[slug].update(fields)
        f = root / "library" / slug / "song.json"
        try:
            return write_json(f, {**json.loads(f.read_text(encoding="utf-8")), **fields}, indent=1)
        except (OSError, ValueError):
            return False

    @app.post("/api/admin/help_vocals")
    @admin
    def admin_help_vocals():
        party.help_vocals = level()
        party.save()
        return jsonify(ok=True, saved=update_playing_song(help_vocals=party.help_vocals))

    @app.post("/api/admin/nudge")
    @admin
    def admin_nudge():
        """Lyrics earlier (+) or later (-) for the playing song, by staff ear."""
        delta, reset = body().get("delta"), body().get("reset") is True  # reset: back to the timing as made
        if not party.now_playing or not party.now_playing["song_id"] or (not reset and number(-1, 1)(delta) is None):
            raise QueueError("bad_level")
        party.nudge = 0.0 if reset else round(max(-5.0, min(5.0, party.nudge + delta)), 2)
        party.save()
        sync = songs.get(party.now_playing["song_id"], {}).get("sync")
        saved = update_playing_song(sync={**(sync if isinstance(sync, dict) else {}), "nudge": party.nudge})
        return jsonify(ok=True, nudge=party.nudge, saved=saved)

    @app.post("/api/admin/words_off")
    @admin
    def admin_words_off():
        """Staff say the words of the playing song run out of time, or take that back. See words_job and Party.weak."""
        off = body().get("off")
        song = songs.get(party.now_playing["song_id"]) if party.now_playing else None
        if not song or not isinstance(off, bool):
            raise QueueError("bad_request")
        sync = {k: v for k, v in (song["sync"] if isinstance(song.get("sync"), dict) else {}).items() if k not in ("off", "tried")}
        return jsonify(ok=True, saved=update_playing_song(sync={**sync, "off": True} if off else sync))

    def song_name(slug):
        s = songs.get(slug, {})
        return f"{s.get('artist', '')} - {s.get('title', '')}"

    @app.get("/api/admin/songs")
    @admin
    def admin_songs():
        """For the staff page: what the song maker is doing, songs whose timing may be guessed, songs it couldn't make."""
        aligned = lambda s: number(0, 1)((s.get("sync") if isinstance(s.get("sync"), dict) else {}).get("aligned"))  # None: not checked
        weak = sorted((aligned(s) or 0, slug) for slug, s in songs.items() if (aligned(s) or 0) < 0.5)
        failed_rows = [{**(catalog.get(cid) or {"artist": "", "title": cid}), "id": cid, "why": why} for cid, why in status.items()]
        upcoming = [e["wish"] for e in party.upcoming() if e.get("wish") and not party.ready(e) and not e.get("video")]
        disk, (made, out_of) = storage(), top_ready[0]
        steps = (5, 10, 20, 50, 100, 200, 500)  # the staff page's choices; a tenth of the free disk, 500 GB at most
        library_stats = {"ready": len(songs), "top_ready": made, "top": out_of, "free_gb": disk["free_gb"], "library_gb": disk["library_gb"],
                         "limit_gb": settings["library_max_gb"], "auto": settings["auto_download"],
                         "suggest_gb": max((s for s in steps if s <= disk["free_gb"] / 10), default=None),
                         "per_hour": int(3600 // make_estimate())}
        q, page = str(request.args.get("q", ""))[:80].casefold(), request.args.get("page", "1")
        page = max(1, int(page)) if page.isdecimal() and len(page) <= 6 else 1
        found = sorted((s.get("artist", "").casefold(), s.get("title", "").casefold(), slug) for slug, s in songs.items()
                       if q in song_name(slug).casefold() and (not request.args.get("weak") or (aligned(s) or 0) < 0.5))
        pages = max(1, math.ceil(len(found) / 50))
        rows = [{"slug": slug, "artist": songs[slug].get("artist", ""), "title": songs[slug].get("title", ""),
                 "aligned": aligned(songs[slug])} for _, _, slug in found[(page - 1) * 50:page * 50]]
        return jsonify(library=library_stats, making={**making, "pct": progress()} if making else {},
                       next=upcoming + [o["wish"] for o in orders] + [f"Re-time: {song_name(s)}" for s in retimes],
                       orders=[o["wish"] for o in orders],
                       songs={"total": len(found), "page": page, "pages": pages, "rows": rows},
                       weak=[{"slug": slug, "name": song_name(slug), "aligned": aligned(songs[slug])} for _, slug in weak],
                       failed=failed_rows, disk_gb=round(storage()["library_gb"], 1), storage=storage())

    @app.post("/api/admin/make")
    @admin
    def admin_make():
        """Staff have a song made ahead of time, from the song list (catalog_id) or typed as "Artist - Title". It is
        made after guests' songs and before the ones made while idle."""
        b = body()
        if not party.can_make:
            raise QueueError("no_maker")
        if b.get("catalog_id"):
            row = catalog.get(str(b["catalog_id"]))
            if not row or not allowed_song(cid=row["id"]):
                raise QueueError("unknown_song")
            if row["status"] == "ready":
                raise QueueError("ready")
            if status.get(row["id"]) in ("no_lyrics", "failed"):
                raise QueueError(status[row["id"]])
            job = {"wish": f"{row['artist']} - {row['title']}", "catalog": row["id"]}
        else:
            text = typed_song(b.get("text"))
            artist, sep, title = text.partition(" - ")
            if not (artist.strip() and sep and title.strip()):
                raise QueueError("bad_request")
            if slugify(artist, title) in songs:
                raise QueueError("ready")
            if hidden_song(text):
                raise QueueError("unknown_song")
            job = {"wish": text, "catalog": None}
        if job["wish"] not in (o["wish"] for o in orders):
            if len(orders) >= 100:
                raise QueueError("full")
            orders.append(job)
        failed.pop(job["wish"], None)  # given up on earlier tonight: staff want another try
        wake.set()
        return jsonify(ok=True)

    @app.post("/api/admin/cancel_make")
    @admin
    @outside_lock
    def admin_cancel_make():
        """A song staff asked for is taken off the maker's list, and stopped if it is being made now."""
        wish = body().get("wish")
        with lock:
            if not any(o["wish"] == wish for o in orders):
                raise QueueError("not_found")
            orders[:] = [o for o in orders if o["wish"] != wish]
            p = proc[0] if making.get("order") and making.get("wish") == wish and proc[0] and proc[0].poll() is None else None
            if p:
                making["interrupted"], proc[0] = "staff cancelled it", None
        if p:
            stop_process(p)  # outside the lock: ending a process can take seconds
        return jsonify(ok=True)

    @app.post("/api/admin/retime")
    @admin
    def admin_retime():
        slug = body().get("slug")
        if not isinstance(slug, str) or slug not in songs:
            raise QueueError("not_found")
        if not party.can_make:
            raise QueueError("no_maker")  # queued here, it would never be done
        if slug not in retimes:
            retimes.append(slug)
        wake.set()
        return jsonify(ok=True)

    @app.post("/api/admin/retry")
    @admin
    def admin_retry():
        """A song the maker gave up on may be picked (and made) again, e.g. after a yt-dlp update."""
        cid = str(body().get("id"))
        status.pop(cid, None)
        write_json(status_file, status)
        row = catalog.get(cid)
        if row:  # tonight's tries are forgotten too, so the maker will try it again
            failed.pop(f"{row['artist']} - {row['title']}", None)
        return jsonify(ok=True)

    @app.post("/api/admin/delete_song")
    @admin
    @outside_lock
    def admin_delete_song():
        """A badly made song leaves the library; picking it again makes it afresh."""
        slug = body().get("slug")
        with lock:
            if not isinstance(slug, str) or slug not in songs or (party.now_playing and party.now_playing["song_id"] == slug):
                raise QueueError("not_found")
            folder = library / songs[slug]["id"]  # the folder we loaded, never a path sent to us
        shutil.rmtree(folder, ignore_errors=True)  # the disk work outside the lock: a big folder must not stall the TV
        refresh_library(force=True)
        if folder.exists():  # a file open in another program (a media player, the antivirus) keeps the song
            return jsonify(error="in_use"), 409
        return jsonify(ok=True)

    @app.post("/api/admin/synctest")
    @admin
    def admin_synctest():
        party.synctest = body().get("on") is True
        if party.synctest:
            tick("synctest")
        synctest_until[0] = time.monotonic() + 300  # a forgotten one stops clicking through the speakers after 5 minutes
        return jsonify(ok=True)

    def save_settings():
        """False: the change holds until the app restarts, and the staff page says so."""
        if write_json(root / "settings.json", settings, indent=1):
            return True
        print("warning: could not save settings.json; the change holds until the app restarts")
        return False

    @app.post("/api/admin/settings")
    @admin
    def admin_settings():
        settings.update(merge_settings(settings, body()))
        party.songs_per_singer, party.max_wait = settings["songs_per_singer"], settings["max_wait_seconds"]
        party.video_backup = settings["video_backup"]
        wake.set()  # auto-download may have been switched on
        return jsonify(ok=True, saved=save_settings())

    @app.post("/api/admin/tonight")
    @admin
    def admin_tonight():
        """Tonight's theme, picked on the staff page: a one-off special night for tonight, ahead of any yearly one.
        Picking what tonight would show anyway (the everyday look, or tonight's yearly night) just drops the one-off."""
        look, day = body().get("look"), date.fromisoformat(party.day())
        if look not in LOOKS:
            raise QueueError("bad_setting")
        rest = [n for n in settings["nights"] if n["yearly"] or n["date"] > day.isoformat()]  # past one-offs go
        if look != (night_look(rest, day) or settings["look"]):
            if len(rest) >= 50:
                raise QueueError("bad_setting")
            rest.insert(0, {"date": day.isoformat(), "look": look, "yearly": False})
        settings["nights"] = rest
        return jsonify(ok=True, saved=save_settings())

    def set_logos(new):
        settings["logos"] = new
        if not save_settings():
            return False  # the previous file still refers to these logos
        keep = {e["file"] for e in new}
        for old in root.glob("logo-*"):  # removed ones, and any left behind
            if old.name not in keep:
                try:
                    old.unlink()
                except OSError:  # on Windows, a file still being sent to a phone can't go yet: the next change takes it
                    pass
        return True

    @app.post("/api/admin/logo")
    @admin
    def admin_logo():
        """A logo for every look (?look=), or for one look only (?look=halloween). A new file name each time, so no
        phone keeps showing an old one."""
        look = request.args.get("look", "")
        if look and look not in LOOKS:
            raise QueueError("bad_setting")
        if len(settings["logos"]) >= 12:
            raise QueueError("too_many_logos")
        request.max_content_length = 1_000_000  # the rest of the app takes 64 KB
        data = request.get_data()
        kind = image_kind(data)
        if not kind:
            raise QueueError("bad_image")
        name = f"logo-{uuid.uuid4().int}.{kind}"
        (root / name).write_bytes(data)
        return jsonify(ok=True, saved=set_logos([*settings["logos"], {"file": name, "look": look}]))

    @app.delete("/api/admin/logo")
    @admin
    def admin_logo_remove():
        return jsonify(ok=True, saved=set_logos([e for e in settings["logos"] if e["file"] != body().get("file")]))

    backup_marker = root / "backups" / "last-success.json"
    maintenance_status = {"last_success": number(0, 10**11)(read_json_object(backup_marker).get("at")), "error": ""}

    def maintain():
        snapped = False
        while not stopping.is_set():
            try:
                latest = maintenance_status["last_success"] or 0
                if time.time() - latest >= 86400:
                    # Snapshot metadata under the same lock as mutations. Large immutable audio copies run outside it.
                    # A failed song copy is retried every 5 minutes without a new snapshot each time: seven of those
                    # would push the last seven days' snapshots out of the history.
                    if not snapped:
                        with lock:
                            backup(root)
                        snapped = True
                    backup_library(root)
                    snapped = False
                    maintenance_status.update(last_success=time.time(), error="")
                    write_json(backup_marker, {"at": maintenance_status["last_success"]})
            except Exception as err:  # whatever it was, staff see it on the staff page and the job tries again later
                maintenance_status["error"] = str(err) or type(err).__name__
                print(f"Backup failed: {maintenance_status['error']}", flush=True)
            stopping.wait(300)

    def shutdown():
        stopping.set(); wake.set(); keys_wake.set()
        stop_process(proc[0]); stop_process(tunnel_proc[0])
        for thread in background_threads:
            if thread is not threading.current_thread():
                thread.join(timeout=5)

    app.config.update(settings=settings, party=party, shutdown=shutdown, lock=lock, tv_link=lambda: None, storage=storage,
                      start_maintenance=lambda: threading.Thread(target=maintain, daemon=True).start())
    for loop in [keys_loop] + [maker_loop] * maker_py.exists():
        t = threading.Thread(target=loop, daemon=True)
        background_threads.append(t); t.start()
    return app


if __name__ == "__main__":
    from run_karaoke import serve
    serve(Path(__file__).resolve().parent)
