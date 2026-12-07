"""Pub Karaoke live app: guest phones, staff phone and the TV, all on the venue's laptop."""
import hmac
import calendar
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
import unicodedata
import uuid
from collections import Counter
from datetime import date, datetime, timedelta
from functools import wraps
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, abort, jsonify, request, send_from_directory

from catalog import Catalog
from make_songs import KARAFUN_LIST, has_synced_lyrics, library_gb
from operations import SONG_FILES, backup, backup_library, completed_song, from_backups, process_options, stop_process, token_digest

NEW_NIGHT_AFTER = 12 * 3600
UNDO_SECONDS = 60  # staff can take back a remove or a skip for this long
FAILED_SECONDS = 600  # a song the TV couldn't play is shown to staff, with "Put back", for this long
# A browser drawing without the graphics chip names a software renderer; "none": no WebGL at all (a still picture).
SOFTWARE_CHIP = re.compile(r"swiftshader|llvmpipe|softpipe|software|basic render|^none$", re.I)
SONG_SECONDS = 210  # a song of unknown length, for waits
MAX_QUEUE = 60  # the whole queue: anonymous phones can't flood it with made-up names
RATE_TABLE = 4096  # addresses and phones the rate limits remember at once
VERSION = "1.3.0"  # the release: a tag that says otherwise is refused (.github/workflows/release.yml)
MAKER_PY = Path(".venv-maker", "Scripts", "python.exe") if os.name == "nt" else Path(".venv-maker", "bin", "python")


class QueueError(Exception):
    """args[0] is the error code shown to the phone: limit, duplicate, unknown_song, bad_name, forbidden, not_found."""


def write_json(path, data, indent=None):
    return write_text(path, json.dumps(data, ensure_ascii=False, indent=indent))


def write_text(path, text):
    """Write via a temp file so a crash never leaves half a file behind."""
    tmp = Path(str(path) + "." + uuid.uuid4().hex + ".tmp")
    try:
        with tmp.open("w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())  # on disk before the swap: a power cut must not leave an empty settings.json
        for attempt in range(5):
            try:
                tmp.replace(path)
                return True
            except PermissionError:
                time.sleep(0.05 * (attempt + 1))
        return False
    except OSError:
        return False
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


def visible(s):
    """Words as they show: no control or invisible characters (right-to-left overrides, zero-width spaces), and any
    run of spaces or line breaks as one space."""
    return " ".join("".join(c for c in str(s or "") if c.isspace() or unicodedata.category(c) not in ("Cc", "Cf")).split())


def clean_name(s):
    s = visible(s)[:24].strip()
    if not any(c.isalnum() for c in s):  # "..." or "🎤🎤" can't be called up to the mic
        raise QueueError("bad_name")
    return s


class Party:
    """Tonight's queue. Fair order: whoever has sung least goes next; staff can pin one song to the front."""

    def __init__(self, songs, songs_per_singer=2, path=None, now=time.time, max_wait=90, can_make=False):
        self.songs, self.songs_per_singer, self.path, self.now = songs, songs_per_singer, path, now
        self.queue, self.turns = [], {}
        self.now_playing, self.paused, self.volume, self.help_vocals = None, False, 1.0, None
        self.nudge, self.synctest = 0.0, False  # nudge: seconds the current song's lyrics are moved earlier
        # can_make: this laptop has the song maker, so wished songs are waited for. Without it, a wish plays as a
        # karaoke video max_wait seconds after it was picked.
        self.max_wait, self.can_make = max_wait, can_make
        self.event_date = self.day()
        self.event_open = True
        self.gone = []  # staff's last removes and skips, for undo: in memory only
        self.notes = []  # why a phone's song left the line ({device, id, why, title, at}), for that phone
        self.blocked = []  # phones (device ids and Wi-Fi addresses) staff stopped picking for tonight
        self.last_failed = None  # {entry, why, at}: the last song the TV couldn't play, for staff to put back
        self.break_until = 0.0  # staff's "Back in 10 minutes": nobody is called before then
        self.sung = []  # tonight's finished songs ({name, title, artist, start, at, cheers}), for the night's summary

    def day(self):
        return tonight(datetime.fromtimestamp(self.now())).isoformat()  # the PC's own clock and time zone

    def new_event(self, opened=True):
        self.queue, self.turns, self.now_playing, self.gone, self.notes, self.blocked = [], {}, None, [], [], []
        self.paused, self.synctest, self.nudge, self.last_failed, self.break_until = False, False, 0.0, None, 0.0
        self.sung = []
        self.event_date, self.event_open = self.day(), opened
        self.save()

    def rollover(self):
        if self.day() != self.event_date and not self.now_playing:
            self.new_event()

    def add(self, name, device, song_id, wish=None, yt=(), catalog=None, video=False, address=None, staff=False):
        """A wish is a song not in the library yet: it plays from the library once made, else from YouTube (yt ids).
        catalog: its id in the song list. video: it can't be made (no timed lyrics), so it plays from YouTube.
        address: the phone's address on the venue's Wi-Fi, so staff can take off every song a prankster's phone
        picked, whatever guest tickets it used. staff: a singer staff put in, past a phone's limit."""
        if not wish and (not isinstance(song_id, str) or song_id not in self.songs):
            raise QueueError("unknown_song")
        name = self.check(name, song_id, wish, device, staff, address)
        entry = {"id": uuid.uuid4().hex[:8], "name": name, "device": str(device)[:64], "song_id": song_id,
                 "at": self.now(), "pinned": False}
        if wish:
            entry.update(wish=wish, yt=list(yt))
        if catalog:
            entry["catalog"] = catalog
        if video:
            entry["video"] = True
        if address:
            entry["address"] = address
        self.queue.append(entry)
        self.save()
        return entry

    def check(self, name, song_id, wish=None, device=None, staff=False, address=None):
        """Would this pick be accepted? Raises like add(), so phones hear 'no' before any slow lookup.
        Staff may add a singer past the limits and while requests are closed, but not the same song twice."""
        if not staff and (str(device)[:64] in self.blocked or address and address in self.blocked):
            raise QueueError("blocked")
        name = clean_name(name)
        if not self.event_open and not staff:
            raise QueueError("event_closed")
        if len(self.queue) >= MAX_QUEUE:
            raise QueueError("full")
        if not staff:
            self.name_free(name, device)
        mine = [e for e in self.queue if e["name"].lower() == name.lower()]
        # the same song twice: same library song, or same wish (a made wish keeps both)
        if any((song_id and e["song_id"] == song_id) or (wish and e.get("wish") == wish) for e in mine):
            raise QueueError("duplicate")
        if len(mine) >= self.songs_per_singer and not staff:
            raise QueueError("limit")
        # friends share a phone, so a phone may wait for three people's songs, but can't fill the queue alone
        if device and not staff and sum(e["device"] == str(device)[:64] for e in self.queue) >= 3 * self.songs_per_singer:
            raise QueueError("limit")
        return name

    def name_free(self, name, device):
        """Turns are counted by name, so two phones can't both wait as "Sam": the second hears it and adds a letter.
        Friends on one phone may share it, and a name staff typed in at the desk doesn't count."""
        mine = [e for e in self.queue + [self.now_playing or {}] if e and e["name"].lower() == name.lower()]
        if device and any(e["device"] != str(device)[:64] and not e["device"].startswith("staff-") for e in mine):
            raise QueueError("name_taken")

    def _find(self, entry_id):
        for e in self.queue:
            if e["id"] == entry_id:
                return e
        raise QueueError("not_found")

    def remove(self, entry_id, device=None, staff=False):
        e = self._find(entry_id)
        if not staff and e["device"] != device:
            raise QueueError("forbidden")
        before = self.upcoming()
        self.queue.remove(e)
        self._shift(before)
        if staff:
            self._gone(e, before.index(e))
            self._note(e, "removed")
        self.save()
        return [e]

    def later(self, entry_id, device):
        """A guest lets the singer after them go first: their song goes one place back, with no strike."""
        e = self._find(entry_id)
        if e["device"] != device:
            raise QueueError("forbidden")
        order = self.upcoming()
        if order.index(e) + 1 >= len(order):
            raise QueueError("last")
        self.move(entry_id, order.index(e) + 1)

    def summary(self):
        """Tonight in numbers, for staff: songs sung, singers, the most picked songs, the most cheered, how long."""
        top = Counter((s["title"], s["artist"]) for s in self.sung).most_common(3)
        best = max(self.sung, key=lambda s: s["cheers"], default=None)
        return {"songs": len(self.sung), "singers": len({s["name"].lower() for s in self.sung}),
                "top": [{"title": t, "artist": a, "count": n} for (t, a), n in top],
                "cheered": {k: best[k] for k in ("name", "title", "cheers")} if best and best["cheers"] else None,
                "minutes": round((self.sung[-1]["at"] - self.sung[0]["start"]) / 60) if self.sung else 0}

    @staticmethod
    def same_phone(a, b):
        return a["device"] == b["device"] or bool(a.get("address")) and a.get("address") == b.get("address")

    def remove_phone(self, entry_id):
        e, before = self._find(entry_id), self.upcoming()
        self.queue = [x for x in self.queue if not self.same_phone(x, e)]
        self._shift(before)
        gone = [x for x in before if self.same_phone(x, e)]
        for x in gone:
            self._gone(x, before.index(x))
            self._note(x, "removed")
        self.save()
        return gone

    def _gone(self, e, place, skipped=False):
        fresh = [g for g in self.gone if self.now() - g["at"] <= UNDO_SECONDS]
        self.gone = fresh[-4:] + [{"at": self.now(), "entry": e, "place": place, "skipped": skipped}]

    def _note(self, e, why):
        fresh = [n for n in self.notes if self.now() - n["at"] < 1800 and n["id"] != e["id"]]
        title = self.songs.get(e["song_id"], {}).get("title") or e.get("wish", "")
        self.notes = fresh[-99:] + [{"device": e["device"], "id": e["id"], "why": why, "title": title, "at": self.now()}]

    def notes_for(self, device):
        return [{k: n[k] for k in ("id", "why", "title")} for n in self.notes if device and n["device"] == device]

    def _entry(self, entry_id):
        """A song in the line, or the one on stage."""
        return self.now_playing if self.now_playing and self.now_playing["id"] == entry_id else self._find(entry_id)

    def rename(self, entry_id, name):
        """Staff fix a name: a typo, or a joke the TV shouldn't show."""
        self._entry(entry_id)["name"] = clean_name(name)
        self.save()

    def block(self, entry_id):
        """Staff stop the phone that picked this song picking more tonight: by its ticket and its Wi-Fi address."""
        e = self._entry(entry_id)
        self.blocked = (self.blocked + [x for x in (e["device"], e.get("address")) if x and x not in self.blocked])[-200:]
        self.save()

    def _uncount(self, e):
        self.turns[e["name"].lower()] = max(0, self.turns.get(e["name"].lower(), 0) - 1)

    def defer(self, entry_id):
        """"Come back later" for a singer who isn't there, on stage or in the line: they go back two places and
        keep their turn. The second time they are taken off, and their phone says why. Answers whether they were."""
        if self.now_playing and self.now_playing["id"] == entry_id:
            e, self.now_playing = self.now_playing, None
            self._uncount(e)  # they haven't sung
            self.queue.append(e)
            self.move(entry_id, 0)
        e = self._find(entry_id)
        if e.get("deferred"):
            self.remove(entry_id, staff=True)
            self._note(e, "no_show")
            return True
        e["deferred"] = True
        self.move(entry_id, self.upcoming().index(e) + 2)
        return False

    def restore(self, entry_id):
        """Staff take back a remove or a skip from the last minute: the song goes back where it was, and a skipped
        singer's turn no longer counts."""
        g = next((g for g in self.gone if g["entry"]["id"] == entry_id and self.now() - g["at"] <= UNDO_SECONDS), None)
        lf = self.last_failed if self.last_failed and self.last_failed["entry"]["id"] == entry_id else None
        if not g and lf and self.now() - lf["at"] < FAILED_SECONDS:
            g = {"entry": lf["entry"], "place": 0, "skipped": False}  # "Put back": it was a glitch, try it again
        if not g:
            raise QueueError("not_found")
        e = g["entry"]
        self.check(e["name"], e["song_id"], e.get("wish"), staff=True)  # not twice, not into a full queue
        if g in self.gone:
            self.gone.remove(g)
        if lf:
            self.last_failed = None
        self.notes = [n for n in self.notes if n["id"] != entry_id]
        if g["skipped"]:
            self._uncount(e)
        self.queue.append(e)
        self.move(e["id"], g["place"])
        return e

    def pin(self, entry_id):  # "Play next"
        self.move(entry_id, 0)

    def places(self):
        """Every waiting song's place (None: fair order), so Undo can put them all back as they were."""
        return {e["id"]: e.get("place") for e in self.queue}

    def set_places(self, places):
        """Undo of a move: the places as places() gave them. Songs gone meanwhile are left out."""
        for e in self.queue:
            to = places.get(e["id"], e.get("place"))
            if type(to) is int and to >= 0:
                e["place"] = to
            else:
                e.pop("place", None)
            e["pinned"] = "place" in e
        self.save()

    def move(self, entry_id, to):
        """Staff give a song a place in the line (0 plays next). Songs without one stay in fair order around it.
        None takes the place away again: back in fair order."""
        e = self._find(entry_id)
        if to is None:
            e.pop("place", None)
            e["pinned"] = False
            return self.save()
        order = [x for x in self.upcoming() if x is not e]
        order.insert(to, e)
        for i, x in enumerate(order):
            if x is e or "place" in x:
                x["place"], x["pinned"] = i, True  # pinned: what saved files had before places, kept for them
        self.save()

    def _shift(self, before):
        """Songs left the line: a song with a place moves up past each one that was ahead of it in `before`."""
        here, gone = {e["id"] for e in self.queue}, 0
        for i, e in enumerate(before):
            if e["id"] not in here:
                gone += 1
            elif "place" in e:
                e["place"] = i - gone

    def upcoming(self):
        """Fair order: fewest turns first, then who picked first. A song with a place counts as its singer's pick,
        then goes in at its place."""
        placed = sorted((e for e in self.queue if "place" in e), key=lambda e: e["place"])
        picks, order = {}, []
        for e in placed:
            picks[e["name"].lower()] = picks.get(e["name"].lower(), 0) + 1
        left = [e for e in self.queue if "place" not in e]
        while left:
            e = min(left, key=lambda e: (self.turns.get(e["name"].lower(), 0) + picks.get(e["name"].lower(), 0), e["at"]))
            left.remove(e)
            picks[e["name"].lower()] = picks.get(e["name"].lower(), 0) + 1
            order.append(e)
        for e in placed:
            order.insert(e["place"], e)
        return order

    def ready(self, e):
        return e["song_id"] in self.songs or bool(e.get("video") and e.get("yt"))

    def next(self):
        """The first singer in fair order whose song is ready. Anyone still waiting for theirs keeps their place,
        because turns only count once sung. A song being made is waited for; YouTube only plays songs that can't be
        made (or, with no song maker on this laptop, a wish max_wait seconds after it was picked)."""
        if self.now_playing or self.paused or self.now() < self.break_until:  # paused, or a break: nobody new is called
            return self.now_playing
        # a song deleted from the library that nobody is making can never play
        before, up = len(self.queue), self.upcoming()
        self.queue = [e for e in self.queue if e["song_id"] in self.songs or e.get("wish")]
        pick = next((e for e in up if self.ready(e)), None)  # a ready song is never one just dropped
        if pick is None and not self.can_make:
            pick = next((e for e in up if e.get("yt") and self.now() - e["at"] >= self.max_wait), None)
        if pick:
            self.queue.remove(pick)
            pick["called"] = self.now()  # for the wait the next singers see
            key = pick["name"].lower()
            self.turns[key] = self.turns.get(key, 0) + 1
            self.now_playing = pick
            song = self.songs.get(pick["song_id"], {})
            self.help_vocals = song.get("help_vocals", 0.25)
            self.nudge = song.get("sync", {}).get("nudge", 0.0)
        self._shift(up)
        if pick or len(self.queue) != before:  # the TV asks every second: an idle lobby writes nothing
            self.save()
        return self.now_playing

    def made(self, wish, slug):
        """The song maker finished a wish: queued entries waiting for it now play the real song."""
        for e in self.queue:
            if e.get("wish") == wish and not e["song_id"]:
                e["song_id"] = slug
        self.save()

    def unmakeable(self, wish):
        """The maker gave up on a wish: entries for it play the YouTube video now, or leave if there's none."""
        waiting, before = lambda e: e.get("wish") == wish and not e["song_id"], self.upcoming()
        self.queue = [e for e in self.queue if not (waiting(e) and not e.get("yt"))]
        self._shift(before)
        for e in self.queue:
            if waiting(e):
                e["video"] = True
        self.save()

    def done(self, entry_id, skipped=False, failed=None):
        """The song on stage is over: sung, skipped by staff, or failed (the TV couldn't play it: why). A failed
        song costs no turn, and the singer's phone hears of it."""
        if not self.now_playing or self.now_playing["id"] != entry_id:
            return False
        if skipped:
            self._gone(self.now_playing, 0, skipped=True)
        if failed:
            self._uncount(self.now_playing)
            self.last_failed = {"entry": self.now_playing, "why": str(failed)[:200], "at": self.now()}
            self._note(self.now_playing, "failed")
        if not skipped and not failed:  # sung: kept for the night's summary
            e, song = self.now_playing, self.songs.get(self.now_playing["song_id"], {})
            self.sung = self.sung[-499:] + [{"name": e["name"], "title": song.get("title") or e.get("wish", ""), "artist": song.get("artist", ""),
                                             "start": e.get("called", self.now()), "at": self.now(), "cheers": e.get("cheers", 0)}]
        self.now_playing = None
        self.save()
        return True

    @staticmethod
    def sound(e):
        """A queue entry as this app writes it."""
        return (isinstance(e, dict) and all(isinstance(e.get(k), str) for k in ("id", "name", "device", "song_id"))
                and isinstance(e.get("at"), (int, float)) and isinstance(e.get("pinned"), bool))

    SAVED = ("queue", "turns", "now_playing", "paused", "volume", "help_vocals", "nudge", "event_date", "event_open", "blocked",
             "break_until", "sung")

    def save(self):
        if self.path and not write_json(self.path, {**{k: getattr(self, k) for k in self.SAVED}, "saved_at": self.now()}):
            print("warning: could not save state.json; the queue is still in memory")

    @classmethod
    def load(cls, path, songs, songs_per_singer, now=time.time):
        p = cls(songs, songs_per_singer, path, now)
        try:
            state = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return p
        if not isinstance(state, dict):  # valid JSON, but not what this app writes
            return p
        if now() - state.get("saved_at", 0) > NEW_NIGHT_AFTER:
            return p
        # A damaged value (a hand edit, a disk error) falls back alone; a damaged queue entry is dropped and everyone
        # else keeps their place.
        checks = {"paused": flag, "event_open": flag, "volume": number(0, 1), "help_vocals": number(0, 1), "nudge": number(-5, 5),
                  "event_date": lambda v: v if isinstance(v, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", v) else None,
                  "blocked": lambda v: v if isinstance(v, list) and all(isinstance(x, str) for x in v) else None,
                  "break_until": number(0, 1e11), "sung": sung_list}
        for k in cls.SAVED:
            v = state.get(k, getattr(p, k))
            if k in checks and checks[k](v) is None and not (k == "help_vocals" and v is None):  # None: the song's own
                continue
            setattr(p, k, v)
        p.queue = [e for e in p.queue if cls.sound(e)] if isinstance(p.queue, list) else []
        for e in p.queue:
            if type(e.get("place")) is not int or e["place"] < 0:
                e.pop("place", None)
        for i, e in enumerate(sorted((e for e in p.queue if e["pinned"] and "place" not in e), key=lambda e: e["at"])):
            e["place"] = i  # "Play next" in a file saved before places
        for e in p.queue:
            e["pinned"] = "place" in e
        p._shift(p.upcoming())  # places as they really fall: no two the same, none past the end
        p.now_playing = p.now_playing if cls.sound(p.now_playing) else None
        turns = p.turns if isinstance(p.turns, dict) else {}
        p.turns = {k: v for k, v in turns.items() if isinstance(k, str) and isinstance(v, int) and not isinstance(v, bool) and v >= 0}
        if "event_date" not in state:
            p.event_date = tonight(datetime.fromtimestamp(state.get("saved_at", now()))).isoformat()
        p.rollover()
        return p


# ---------------------------------------------------------------- web app

SHELVES = ("ready", "here", "top", "classics", "irish", "german", "schlager", "80s", "rock", "country", "duets")
LOOKS = ("stage", "pub", "neon", "daylight", "halloween")
DEFAULT_SETTINGS = {"pin": "1234", "songs_per_singer": 2, "upnext_seconds": 15, "wifi_name": "", "wifi_password": "",
                    "pub_name": "Karaoke Night", "port": 5000, "guest_port": 5001, "public_url": "", "max_wait_seconds": 90,
                    "maker_timeout_seconds": 3600, "min_free_gb": 5,
                    "hide_explicit": True, "languages": [], "auto_download": True, "library_max_gb": 20,
                    "internet_link": True, "look": "stage", "accent": "", "icon": "🎤", "logos": [], "nights": [],
                    "shelves": ["ready", "here", "top", "classics", "80s", "rock", "country", "duets"],
                    # music between singers: off for a venue updating from before it existed, on in a new settings.json
                    "idle_music": False, "idle_volume": 0.5, "idle_lyrics": True,
                    "interlude_seconds": 10,  # the card between two songs: the join code, who's next; 0 = none
                    "cheers": True,  # phones can cheer the singer: sparks on the TV, the count on the applause card
                    # the pages' languages; the first two are on the TV and the table cards. A new settings.json: ["en"]
                    "ui_languages": ["en", "de"]}
UI_LANGUAGES = ("en", "de", "es", "fr")  # every one has all its words in static/words.js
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
THEME_NAMES = ("celtic", "neon80s", "disco", "rock", "ballad", "pop", "cover", "halloween")
DEFAULT_DISPLAY = {"layout": "auto", "highlight": "auto", "size": "L", "position": "middle", "next_line": True,
                   "dots": True, "band": False, "theme": "auto", "screen_delay_ms": 0, "motion": "full", "variety": "off"}


def one_of(*options):
    return lambda v: v if isinstance(v, str) and v in options else None


def number(lo, hi, kind=float):
    def check(v):
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            return None
        return kind(v) if lo <= v <= hi else None
    return check


def flag(v):
    return v if isinstance(v, bool) else None


def sung_list(v):
    """The night's sung songs as this app writes them, or None."""
    ok = lambda s: (isinstance(s, dict) and all(isinstance(s.get(k), str) for k in ("name", "title", "artist"))
                    and all(isinstance(s.get(k), (int, float)) and not isinstance(s.get(k), bool) for k in ("start", "at", "cheers")))
    return v if isinstance(v, list) and len(v) <= 500 and all(map(ok, v)) else None


def names(v):
    return v if isinstance(v, list) and len(v) < 40 and all(isinstance(x, str) and 0 < len(x) < 30 for x in v) else None


def words(max_len, banned=""):
    """A short line of printable text (no control or invisible characters), none of the banned ones."""
    def check(v):
        if not isinstance(v, str) or not v.isprintable() or any(c in banned for c in v):
            return None
        v = v.strip()
        return v if 0 < len(v) <= max_len else None
    return check


def plain(max_len):
    """Wi-Fi name and password: kept exactly as typed (spaces too), printable, may be empty."""
    return lambda v: v if isinstance(v, str) and v.isprintable() and len(v) <= max_len else None


def ui_languages(v):
    ok = isinstance(v, list) and all(isinstance(x, str) and x in UI_LANGUAGES for x in v) and 0 < len(v) == len(set(v))
    return v if ok else None


def colour(v):
    return v if isinstance(v, str) and re.fullmatch(r"(#[0-9a-fA-F]{6})?", v) else None  # "" = the look's own


def shelves(v):
    ok = isinstance(v, list) and all(isinstance(x, str) and x in SHELVES for x in v) and len(set(v)) == len(v)
    return v if ok else None


def nights(v):
    """Special nights, each with its own look: [{"date": "2026-10-31", "look": "halloween", "yearly": true}]."""
    def ok(n):
        if not isinstance(n, dict) or set(n) != {"date", "look", "yearly"} or not isinstance(n["yearly"], bool):
            return False
        if not isinstance(n["date"], str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", n["date"]) or n["look"] not in LOOKS:
            return False
        try:
            return bool(date.fromisoformat(n["date"]))
        except ValueError:  # 2026-02-30
            return False
    return v if isinstance(v, list) and len(v) <= 50 and all(ok(n) for n in v) else None


def tonight(now):
    """The date of the night that's on: a karaoke night runs past midnight, so 1 am still belongs to the night before."""
    return (now - timedelta(hours=6)).date()  # ponytail: fixed 6 am changeover, make it a setting if a venue opens mornings


def night_look(special, day):
    """The look of a special night on this day, or "". A yearly night comes back on its month and day."""
    for n in special:
        d = date.fromisoformat(n["date"])
        leap_day = (d.month, d.day) == (2, 29) and (day.month, day.day) == (2, 28) and not calendar.isleap(day.year)
        if d == day or (n["yearly"] and ((d.month, d.day) == (day.month, day.day) or leap_day)):
            return n["look"]
    return ""


def logos(v):
    """The venue's logos: [{"file": "logo-123.jpg", "look": "halloween"}]. Look "": for every look without its own."""
    def ok(entry):
        return (isinstance(entry, dict) and set(entry) == {"file", "look"} and isinstance(entry["file"], str)
                and re.fullmatch(r"logo-\d+\.(jpg|png|webp)", entry["file"]) and (entry["look"] == "" or entry["look"] in LOOKS))
    return v if isinstance(v, list) and len(v) <= 12 and all(ok(e) for e in v) else None


def image_kind(data):
    """jpg, png or webp, told by the file's first bytes; anything else is None. Never SVG: it can carry scripts."""
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


# What staff may change from the admin page, and what each value may be. Anything else (the PIN!) stays in Notepad.
EDITABLE = {
    "display": {"layout": one_of("auto", "classic", "scroll", "bigline", "ball", "verse", "kinetic", "card"),
                "highlight": one_of("auto", "wipe", "glow", "pop", "spot"),
                "size": one_of("S", "M", "L", "XL"), "position": one_of("middle", "lower"), "next_line": flag, "dots": flag,
                "band": flag, "theme": one_of("auto", "venue", *THEME_NAMES),  # venue: tonight's theme everywhere
                "screen_delay_ms": number(-1000, 1000, int), "motion": one_of("full", "calm", "still"),  # the TV backdrops' movement
                "variety": one_of("off", "song", "during")},  # the TV changes its lyric screen by itself
    "songs_per_singer": number(1, 5, int),
    "upnext_seconds": number(5, 60, int),
    "max_wait_seconds": number(0, 600, int),
    "interlude_seconds": number(0, 60, int),
    "wifi_name": plain(32),      # the longest a network name can be
    "wifi_password": plain(63),  # WPA's longest; a shorter one than WPA allows is still the venue's own
    "hide_explicit": flag,
    "languages": names,  # song languages guests can find; empty = all
    "ui_languages": ui_languages,
    "auto_download": flag,
    "library_max_gb": number(1, 2000, int),
    "maker_timeout_seconds": number(30, 14400, int),
    "min_free_gb": number(0, 100, int),
    "pub_name": words(40),
    "look": one_of(*LOOKS),
    "accent": colour,
    "icon": words(8, "<>&\"'"),  # it also goes into the pages' SVG favicon
    "shelves": shelves,
    "nights": nights,
    "idle_music": flag,
    "idle_volume": number(0.1, 1),
    "idle_lyrics": flag,
    "cheers": flag,
}


def next_to_make(party, skip=()):
    """The song needed soonest that isn't made yet: the maker works in singing order, not request order."""
    for e in party.upcoming():
        if e.get("wish") and not party.ready(e) and not e.get("video") and e["wish"] not in skip:
            return e
    return None


def merge_settings(current, changes, rules=EDITABLE):
    """Staff changes checked key by key. One bad key refuses the lot, so nothing is half-applied."""
    if not isinstance(changes, dict):
        raise QueueError("bad_setting")
    out = dict(current)
    for k, v in changes.items():
        rule = rules.get(k)
        if isinstance(rule, dict):
            out[k] = merge_settings(current.get(k, {}), v, rule)
            continue
        checked = rule(v) if rule else None
        if checked is None:
            raise QueueError("bad_setting")
        out[k] = checked
    return out


def read_json(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def lyric_lines(folder):
    return [line.get("text", "") for line in read_json(folder / "lyrics.json", [])]


def load_songs(library):
    songs = {}
    for f in sorted(library.glob("*/song.json")):
        if not completed_song(f.parent):
            continue
        try:
            songs[f.parent.name] = {**json.loads(f.read_text(encoding="utf-8")), "id": f.parent.name}
        except (OSError, ValueError):  # half-written, or held by the antivirus for a moment: picked up next time
            pass
    return songs


CAN_SWITCH_OFF = os.name == "nt"


def switch_off(cancel=False):
    """Shut this PC down in 60 s, or call that off. False where it can't (only Windows, for now). Tests replace it."""
    if not CAN_SWITCH_OFF:
        return False
    subprocess.run(["shutdown", "/a"] if cancel else ["shutdown", "/s", "/t", "60"], check=False,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return True


def karaoke_videos(text):
    """YouTube ids of karaoke versions of a song: the TV's fallback while (or if) the maker can't make it.
    None: YouTube couldn't be asked (no internet, YouTube changed), which is not the same as none found."""
    try:
        import yt_dlp
        with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "extract_flat": True, "socket_timeout": 10}) as y:
            found = y.extract_info(f"ytsearch10:{text} karaoke", download=False).get("entries") or []
    except Exception as e:  # the maker may still make the song
        print(f"YouTube search failed for {text!r}: {e}", flush=True)
        return None
    return [v["id"] for v in found if v and "karaoke" in (v.get("title") or "").lower() and (v.get("duration") or 0) < 600][:5]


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


def lan_ip():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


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
        write_json(f, {**DEFAULT_SETTINGS, "pin": pin, "idle_music": True, "ui_languages": ["en"]}, indent=1)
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
                numeric = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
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
    party.max_wait = settings["max_wait_seconds"]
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
    starter_text = starter.read_text(encoding="utf-8") if starter.exists() else ""
    try:
        catalog = Catalog(csv_file if csv_file.exists() else None, starter_text)
    except Exception as e:  # KaraFun changed its columns, or a half download: the night goes on with the starter list
        print(f"The song list {csv_file} could not be read ({type(e).__name__}: {e}); guests get the starter list. "
              f"Save it again from {KARAFUN_LIST}", flush=True)
        catalog = Catalog(None, starter_text)
    if not csv_file.exists():
        print(f"Guests can only find the starter list: for ~90,000 songs, save the CSV from {KARAFUN_LIST} as {csv_file}", flush=True)
    status_file, history_file = root / "catalog-status.json", root / "history.json"
    status = read_json(status_file, {})    # catalog id -> "no_lyrics" | "failed": only the YouTube karaoke video can play
    history = read_json(history_file, {})  # catalog id -> [times picked here, last picked]: "Popular here" and auto-download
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
        return (e.get("catalog") and catalog.get(e["catalog"])) or {"artist": "", "title": e.get("wish", "")}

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
        lf = party.last_failed
        if lf and now - lf["at"] < FAILED_SECONDS:
            e = lf["entry"]
            out.append({"kind": "failed", "id": e["id"], "name": e["name"], "title": info(e).get("title", ""), "why": lf["why"]})
        return out

    def entry_status(e):
        if e["song_id"] in songs:
            return "ready"
        if e.get("video") or (not party.can_make and e.get("yt")):  # no song maker: a wish plays as a karaoke video
            return "video"
        return "making" if making.get("wish") == e.get("wish") else "waiting"

    def view(e, device=None):
        song, st = info(e), entry_status(e)
        out = {"id": e["id"], "name": e["name"], "song_id": e["song_id"], "pinned": e.get("place") == 0, "status": st,
               "mine": bool(device) and e["device"] == device, "deferred": bool(e.get("deferred")),  # one "come back later" so far
               "song": {"artist": song.get("artist", ""), "title": song.get("title", "")}}
        if st == "making":
            out["pct"] = progress()
        return out

    def playing(device=None):
        np = party.now_playing
        if not np:
            return None
        ph = player["playhead"]
        elapsed = ph[1] if ph and ph[0] == np["id"] else None  # how far the TV is into this song
        phase = ("video" if np.get("video") else "paused" if party.paused
                 else "callup" if elapsed is None and party.now() - np.get("called", 0) < settings["upnext_seconds"] else "singing")
        left = max(0, round(settings["upnext_seconds"] - (party.now() - np.get("called", 0)))) if phase == "callup" else 0
        return {**info(np), **view(np, device), "yt": np.get("yt", []), "restarts": np.get("restarts", 0),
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

    def run_job(text):
        """Hand one song to the song maker, started once so its AI models stay loaded. Returns (folder, why not)."""
        p = proc[0]
        threads = (os.cpu_count() or 2) if night and not night.get("off_at") else None  # None: the maker's default, half
        if p is not None and p.poll() is None and getattr(p, "threads", None) != threads:
            stop_process(p)  # between songs: a fresh maker with every thread for the night, or half again after it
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
                                                *([f"--threads={threads}"] if threads else [])], cwd=root,
                                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log, text=True,
                                               encoding="utf-8", errors="replace", **process_options())
                p.threads = threads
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
        this pub's favourites."""
        given_up = gave_up()
        e = next_to_make(party, given_up)
        if storage()["blocked"]:  # measured a moment ago, by make_next
            if retimes:  # timing existing files is still useful; do not download another recording
                slug = retimes.pop(0)
                return {"wish": f"RETIME {slug}", "catalog": None, "retime": slug}
            return None
        if e:
            return {"wish": e["wish"], "catalog": e.get("catalog")}
        orders[:] = [o for o in orders if o["wish"] not in given_up]
        if orders:  # it stays on the list until it is made, so one stopped for a guest is made after theirs
            return {**orders[0], "order": True}
        if retimes:
            slug = retimes.pop(0)
            return {"wish": f"RETIME {slug}", "catalog": None, "retime": slug}
        if not (settings["auto_download"] or night) or night.get("off_at"):
            return None
        # idle: this pub's favourites, made before anyone asks
        skip = set(status) | {cid for cid, w in prefetched.items() if w in given_up}
        row = catalog.prefetch(popular(), skip=skip, **filters())
        if not row:
            return None
        wish = f"{row['artist']} - {row['title']}"
        prefetched[row["id"]] = wish
        return {"wish": wish, "catalog": row["id"], "prefetch": True}

    prefetched = {}  # catalog id -> wish text, for idle-time songs

    def hurry():
        """A guest is waiting for a song: stop an idle-time song half-way (it's made again later) so theirs starts
        now instead of up to 3 minutes later. Call it without holding `lock`: ending a process can take seconds."""
        with lock:
            p = proc[0]
            if not ((making.get("prefetch") or making.get("order")) and p and p.poll() is None):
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
            slug, why = run_job(job["wish"])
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
            interrupted = making.get("interrupted")
            elapsed = round(time.time() - making.get("started", time.time()), 1)
            end_stage()
            stages = making.get("stages", {})
            making.clear()
            if interrupted:
                return print(f"Stopped {wish!r}: {interrupted}", flush=True)
            if job.get("retime"):
                return print(f"Re-timed: {job['retime']}" if slug else f"Couldn't re-time {job['retime']}: {why}", flush=True)
            if slug in songs:
                worker_status.update(last_error="", last_finished=time.time())
                if not job.get("retime") and not night:  # night songs use every thread: not a guest's evening wait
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
            no_video = any(e.get("wish") == wish and not e["song_id"] and not e.get("yt") for e in party.queue)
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

    def find_videos(text):
        """The YouTube karaoke fallback for a song being made, looked up after the guest has their answer."""
        try:
            yt = lookup_videos(text)
            with lock:
                for e in party.queue:
                    if e.get("wish") == text and not e.get("yt"):
                        e["yt"] = yt
                party.save()
        finally:
            video_slots.release()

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
    guests = read_json(guests_file, {})
    guests = guests if isinstance(guests, dict) else {}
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

    def lookup_videos(text, refuse=False):
        """refuse: the pick can only play as a video, so the guest hears now that none was found ("no_video"), that
        YouTube can't be reached ("offline") or that both lookups are busy ("busy", try again), instead of a song that
        never plays."""
        try:
            yt = cached_lookup(("video", text), lambda: karaoke_videos(text))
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
                    failed.clear(); prefetched.clear()
        if public_request() and request.method == "POST" and request.path in ("/api/queue", "/api/wish"):
            owner = guest_device(required=True)
            rate_limit("pick-guest", owner, 5, 60)
            rate_limit("pick-ip", client_ip(), 60, 60)
        if public_request() and request.path in ("/api/search", "/api/browse"):
            rate_limit("search", client_ip(), 600, 60)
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
    idle = {"song": None}  # the made song the TV plays between singers: id, title, artist, started
    idle_played = {}       # slug -> when it last played between singers

    def idle_allowed():
        """Music between singers: switched on, nobody singing, no sync test, and the night is on (requests open, or
        singers still waiting). Closed with nobody waiting is before or after the night: the PC may be left on."""
        return (settings["idle_music"] and not party.now_playing and not party.synctest and not night
                and (party.event_open or bool(party.queue)))

    def filler_order():
        """Made songs that may play between singers, most popular first: this pub's picks, then the song list's order.
        Taken without holding `lock`: a slow search holds `catalog_lock`."""
        with lock:
            picked = popular()
        with catalog_lock:
            ranked = [(i, slug) for slug in catalog.ready if (i := catalog.by_slug.get(slug)) is not None
                      and catalog._allowed(i, **filters())]
            ranked.sort(key=lambda r: (-picked.get(catalog.rows[r[0]]["id"], 0), r[0]))
            return {slug: catalog.rows[i]["id"] for i, slug in ranked}  # in that order, with each one's song-list id

    def filler(change):
        """The track between singers: the one playing, or (change, or none yet) the next one: a random one of the ten
        most popular not played in two hours, else the one played longest ago. Never a song someone has picked."""
        order = filler_order()
        with lock:
            if not idle_allowed():
                idle["song"] = None
            elif change or not idle["song"] or idle["song"]["id"] not in songs:  # deleted since: never handed back
                now, taken = time.time(), {e["song_id"] for e in party.queue}
                current = (idle["song"] or {}).get("id")
                free = [s for s in order if s in songs and s not in taken]
                fresh = [s for s in free if now - idle_played.get(s, 0) > 7200]
                # the clock may not move between two quick picks: the track just played loses a tie
                oldest = lambda s: (idle_played.get(s, 0), s == current)
                pick = secrets.choice(fresh[:10]) if fresh else min(free, key=oldest, default=None)
                if pick:
                    idle_played[pick] = now
                idle["song"] = pick and {"id": pick, "title": songs[pick].get("title", ""), "artist": songs[pick].get("artist", ""),
                                         "started": now, "catalog_id": order[pick]}  # phones pick it by that id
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

    def follow_view():
        """Where the TV is in the song on stage, for screens that follow it: fresh (under 3 s) and for this song only."""
        ph, np = player["playhead"], party.now_playing
        if not ph or not np or ph[0] != np["id"] or time.monotonic() - ph[2] >= 3:
            return None
        return {"id": ph[0], "t": ph[1], "age": round(time.monotonic() - ph[2], 2), "running": not party.paused}

    lyric_cache = {}  # the song on stage's words: {entry id: lines}, read once
    @app.get("/api/lyrics")
    def api_lyrics():
        """The words and their times of the song on stage, for the singer's monitor and phones singing along. The one
        library file a phone may read, and only for the song being sung now."""
        with lock:
            np = party.now_playing
            slug = np and np["song_id"] in songs and not np.get("video") and np["song_id"]
            eid = np and np["id"]
        if not slug:
            raise QueueError("not_found")
        if eid not in lyric_cache:
            raw = read_json(root / "library" / slug / "lyrics.json", [])
            lines = [{"start": l["start"], "end": l["end"], "text": l.get("text", ""),
                      "words": [{k: w[k] for k in ("w", "t", "e") if k in w} for w in l.get("words", []) if isinstance(w, dict)]}
                     for l in (raw if isinstance(raw, list) else []) if isinstance(l, dict) and "start" in l and "end" in l]
            lyric_cache.clear(); lyric_cache[eid] = lines
        return jsonify(id=eid, lines=lyric_cache[eid])

    @app.get("/api/search")
    def api_search():
        q = request.args.get("q", "")[:80]
        refresh_library()
        with catalog_lock:
            rows, artists = catalog.search(q, **filters()), catalog.artists(q)
        with lock:
            return jsonify(songs=[mark(v) for v in rows], artists=artists)

    @app.get("/api/browse")
    def api_browse():
        """A shelf of songs to scroll (?shelf=top&page=0), or every song by one artist (?artist=Queen)."""
        page = request.args.get("page", "0")
        page = int(page) if page.isdigit() and len(page) <= 6 else 0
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
        if "X-Player" in request.headers and not public_request() and from_laptop(request.remote_addr):
            if tv_player():  # the TV's heartbeat: it keeps the queue while it's showing
                player["sound"] = request.headers.get("X-Sound") != "off"  # off: nobody has clicked the TV page yet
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
        with lock:
            if party.synctest and time.monotonic() > synctest_until[0]:
                party.synctest = False
            if night.get("off_at") and time.time() > night["off_at"] + 120:  # it didn't go off (called off outside the app)
                night.clear()
            now = time.time()
            night_view = night and {"made": night["made"], "until_in": max(0, round(night["until"] - now)),
                                    "since": round(now - night["started"]),
                                    "off_in": max(0, round(night["off_at"] - now)) if night.get("off_at") else None}
            waits, upcoming = make_waits(), party.upcoming()
            queue = [view(e, device) for e in upcoming]
            gap, np = settings["upnext_seconds"] + settings["interlude_seconds"], party.now_playing
            ahead = max(0, song_seconds(np) + gap - (now - np.get("called", now))) if np else 0
            for v, e in zip(queue, upcoming):
                if v["status"] in ("making", "waiting"):
                    v["make_min"] = waits.get(e.get("wish"), math.ceil(make_estimate() / 60))
                v["wait"] = max(math.ceil(ahead / 60), v.get("make_min", 0))  # minutes until their turn, about
                ahead += song_seconds(e) + gap
            extra = {"new_wait": math.ceil(ahead / 60)}  # a song picked now, at the back: what the pick sheet says
            if staff_token_ok():  # staff see how many songs each phone has waiting; guests never learn who shares one
                for v in queue:
                    e = party._find(v["id"])
                    v["phone_songs"] = sum(Party.same_phone(x, e) for x in party.queue)
                    v["placed"] = "place" in e  # staff gave it a place: Undo puts it back there, not in fair order
                    v["by_staff"] = e["device"].startswith("staff-")  # added at the desk: there is no phone to block
                extra["alerts"], extra["checklist"], extra["summary"] = alerts(), checklist(), party.summary()
            return jsonify(queue=queue, now_playing=playing(device), notes=party.notes_for(device), **extra,
                           paused=party.paused, volume=party.volume, help_vocals=party.help_vocals,
                           join_url=join_url(),  # the Wi-Fi password is for the TV and table cards, not the internet
                           wifi={"name": settings["wifi_name"], "password": "" if public_request() else settings["wifi_password"],
                                 "has_password": bool(settings["wifi_password"])},
                           event={"date": party.event_date, "open": party.event_open, "sung": sum(party.turns.values()),
                                  "singers": sum(1 for v in party.turns.values() if v > 0)},
                           message=message_view(), playhead=follow_view(),
                           next_up=next((v for v, e in zip(queue, upcoming) if party.ready(e)), None),  # a peek: nobody is called
                           pub_name=settings["pub_name"], look=venue_look(), nights=settings["nights"], logos=settings["logos"], version=version(), app_version=VERSION,
                           shelves=settings["shelves"], upnext_seconds=settings["upnext_seconds"],
                           interlude_seconds=settings["interlude_seconds"], ui_languages=settings["ui_languages"],
                           songs_per_singer=settings["songs_per_singer"], nudge=party.nudge, synctest=party.synctest,
                           display={**DEFAULT_DISPLAY, **settings.get("display", {})}, maker={**making, "pct": progress()} if making else {},
                           making_minutes=math.ceil(make_estimate() / 60),
                           idle={"music": settings["idle_music"], "volume": settings["idle_volume"], "lyrics": settings["idle_lyrics"],
                                 "song": idle["song"] if idle_allowed() else None},
                           night=night_view or None, can_make=party.can_make, cheers=settings["cheers"],
                           show_code=max(0, math.ceil(show_code_until[0] - time.monotonic())),  # seconds left, a whole number
                           power={"here": not via_internet(), "off": CAN_SWITCH_OFF,  # tv: the TV page, for a page open on the PC itself
                                  "tv": f"http://localhost:{settings['port']}/tv" if on_pc else None},
                           rules={k: settings[k] for k in ("max_wait_seconds", "hide_explicit", "languages", "auto_download", "library_max_gb",
                                                    "idle_music", "idle_volume", "idle_lyrics", "cheers")})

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
                return jsonify(view(party.add(name, device, b.get("song_id"), address=address, staff=staff), device))
        clean_name(name)
        refresh_library()
        full = party.can_make and storage()["blocked"]  # before the lock: the first measurement walks the disk
        with lock:
            row = catalog.get(str(cid))
            if not row or not allowed_song(cid=cid):
                raise QueueError("unknown_song")
            if row["status"] == "ready":
                entry = party.add(name, device, row["slug"], catalog=row["id"], address=address, staff=staff)
                remember_pick(row["id"])
                return jsonify(view(entry, device))
            text = f"{row['artist']} - {row['title']}"
            if full:
                raise QueueError("storage_full")
            party.check(name, "", text, device, staff, address)  # over the limit or already queued: say so before the slow checks
            known = status.get(row["id"]) or ("failed" if text in gave_up() else None)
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
        yt = [] if party.can_make else lookup_videos(text, refuse=True)  # no song maker here: it plays from YouTube
        with lock:
            entry = party.add(name, device, "", wish=text, yt=yt, catalog=row["id"], address=address, staff=staff)
            remember_pick(row["id"])
            out = view(entry, device)
        hurry()  # outside the lock: the TV and the other phones don't wait for a process to end
        wake.set()
        if not yt and video_slots.acquire(blocking=False):
            threading.Thread(target=find_videos, args=(text,), daemon=True).start()
        return jsonify(out)

    @app.post("/api/name")
    def api_name():
        """A name checked before the phone keeps it: one it can be called by, and not another phone's."""
        b = body()
        device = guest_device(required=True) or b.get("device", "")
        with lock:
            name = clean_name(b.get("name"))
            party.name_free(name, device)
        return jsonify(ok=True, name=name)

    @app.post("/api/cheer")
    def api_cheer():
        """A cheer from a phone for the singer on stage: sparks on the TV and the count on the applause card."""
        b = body()
        device = guest_device(required=True) or str(b.get("device", ""))[:64]
        with lock:
            if not settings["cheers"]:
                raise QueueError("cheers_off")
            if not party.now_playing:
                raise QueueError("no_song")
        rate_limit("cheer", device or client_ip(), 10, 30)  # one phone: ten in half a minute
        rate_limit("cheer-ip", client_ip(), 60, 30)  # one address, whatever phones are behind it
        with lock:
            if party.now_playing:
                party.now_playing["cheers"] = min(9999, party.now_playing.get("cheers", 0) + 1)
        return jsonify(ok=True)

    @app.post("/api/queue/<entry_id>/later")
    def api_later(entry_id):
        device = guest_device(required=True) or request.args.get("device")
        with lock:
            party.later(entry_id, device)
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

    def wish_song(b, device, address, staff=False):
        """A song typed in ("Artist - Title"), not in the song list: made if it can be, else a karaoke video."""
        text = visible(re.sub("[–—]", "-", str(b.get("text", ""))))[:120]  # "ABBA – Waterloo" -> "ABBA - Waterloo"
        if not text or text.startswith("RETIME "):  # that's a command to the song maker, for staff only
            return jsonify(error="empty"), 400
        full = party.can_make and storage()["blocked"]  # before the lock: the first measurement walks the disk
        with lock:
            if full:
                raise QueueError("storage_full")
            artist, sep, title = text.partition(" - ")
            if sep:
                from make_songs import slugify
                slug = slugify(artist, title)
                if slug in catalog.by_slug and not allowed_song(slug=slug):
                    raise QueueError("unknown_song")
            party.check(b.get("name"), "", text, device, staff, address)  # fail fast, before the slow YouTube search
            hopeless = text in gave_up()  # tried tonight and couldn't be made
        yt = lookup_videos(text, refuse=hopeless or not party.can_make)
        with lock:
            entry = party.add(b.get("name"), device, "", wish=text, yt=yt, video=hopeless, address=address, staff=staff)
            out = view(entry, device)
            wishes = root / "wishes.txt"  # accepted: the nightly maker run picks it up even if tonight's attempt fails
            known = wishes.read_text(encoding="utf-8").splitlines() if wishes.exists() else []
            if not hopeless and text.casefold() not in {k.casefold() for k in known}:
                if not write_text(wishes, "".join(k + "\n" for k in [*known, text][-1000:])):  # full: the oldest goes
                    print("warning: could not save wishes.txt", flush=True)
        if not hopeless:
            hurry()
        wake.set()
        return jsonify(out)

    @app.post("/api/next")
    @tv_only
    def api_next():
        with lock:
            if party.next():
                idle["song"] = None  # a singer is called: the music between singers stops
            return jsonify(entry=playing())

    @app.post("/api/filler")
    @tv_only
    def api_filler():
        """Music between singers: the track the TV is to play. ended: the id of the one that just finished."""
        ended = body().get("ended")
        with lock:
            current = idle["song"]
        return jsonify(song=filler(change=bool(current) and ended == current["id"]))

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
            message.clear()
            failed.clear(); prefetched.clear()
        elif action in ("close", "open"):
            party.event_open = action == "open"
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
        if party.now_playing or party.queue:
            raise QueueError("queue_busy")
        party.event_open = False
        party.save()
        idle["song"] = None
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
                       last_night=last_night[0] if last_night[0] and time.time() - last_night[0]["at"] < 86400 else None,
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
        b = body()
        if isinstance(b.get("undo"), dict):  # Undo of a first "come back later": every place back, no strike
            party._find(b.get("id")).pop("deferred", None)
            party.set_places(b["undo"])
            return jsonify(ok=True)
        before = party.places()
        if party.now_playing and party.now_playing["id"] == b.get("id"):
            before[b["id"]] = 0  # from the stage: Undo makes them next, and the TV calls them again
        return jsonify(ok=True, removed=party.defer(b.get("id")), places=before)

    @app.post("/api/admin/restore")
    @admin
    def admin_restore():
        party.restore(body().get("id"))
        return jsonify(ok=True)

    @app.post("/api/admin/filler")
    @admin
    def admin_filler():
        """Another track between singers: the TV sees none, fades this one out and asks for the next."""
        if body().get("action") != "next":
            raise QueueError("bad_request")
        idle["song"] = None
        return jsonify(ok=True)

    @app.post("/api/admin/restart")
    @admin
    def admin_restart():
        """The playing song again from the top, after a false start. The TV sees the count go up.
        The id is the song staff saw: a late tap must not restart the next singer."""
        np = party.now_playing
        if not np or np["id"] != body().get("id"):
            return jsonify(ok=False)
        np["restarts"] = np.get("restarts", 0) + 1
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
        if isinstance(b.get("places"), dict):  # Undo: every place as it was before the move
            party.set_places(b["places"])
            return jsonify(ok=True)
        to = b.get("to", -1)  # None: back in fair order; left out: a mistake
        if to is not None and (type(to) is not int or to < 0):
            raise QueueError("bad_request")
        before = party.places()
        party.move(b.get("id"), to)
        return jsonify(ok=True, places=before)

    @app.post("/api/admin/remove")
    @admin
    def admin_remove():
        b = body()
        if b.get("phone"):  # every song the phone that picked this one has waiting
            gone = party.remove_phone(b.get("id"))
        else:
            gone = party.remove(b.get("id"), staff=True)
        return jsonify(ok=True, removed=[e["id"] for e in gone])  # for Undo

    def level():
        try:
            return min(1.0, max(0.0, float(body().get("level"))))
        except (TypeError, ValueError):
            raise QueueError("bad_level") from None

    @app.post("/api/admin/volume")
    @admin
    def admin_volume():
        party.volume = level()
        party.save()
        return jsonify(ok=True)

    def update_playing_song(**fields):
        """Staff changes to the playing song are kept in its song.json for next time. A YouTube wish has no song.json."""
        slug = party.now_playing and party.now_playing["song_id"]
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
        saved = update_playing_song(sync={**songs.get(party.now_playing["song_id"], {}).get("sync", {}), "nudge": party.nudge})
        return jsonify(ok=True, nudge=party.nudge, saved=saved)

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
        page = max(1, int(page)) if page.isdigit() else 1
        found = sorted((s.get("artist", "").casefold(), s.get("title", "").casefold(), slug) for slug, s in songs.items()
                       if q in song_name(slug).casefold() and (not request.args.get("weak") or (aligned(s) or 0) < 0.5))
        rows = [{"slug": slug, "artist": songs[slug].get("artist", ""), "title": songs[slug].get("title", ""),
                 "aligned": aligned(songs[slug])} for _, _, slug in found[(page - 1) * 50:page * 50]]
        return jsonify(library=library_stats, making={**making, "pct": progress()} if making else {},
                       next=upcoming + [o["wish"] for o in orders] + [f"Re-time: {song_name(s)}" for s in retimes],
                       orders=[o["wish"] for o in orders],
                       songs={"total": len(found), "page": page, "pages": max(1, math.ceil(len(found) / 50)), "rows": rows},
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
            text = visible(re.sub("[–—]", "-", str(b.get("text", ""))))[:120].strip()
            artist, sep, title = text.partition(" - ")
            if not (artist.strip() and sep and title.strip()) or text.startswith("RETIME "):
                raise QueueError("bad_request")
            from make_songs import slugify
            slug = slugify(artist, title)
            if slug in songs:
                raise QueueError("ready")
            if slug in catalog.by_slug and not allowed_song(slug=slug):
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
        saved = save_settings()
        keep = {e["file"] for e in new}
        for old in root.glob("logo-*"):  # removed ones, and any left behind
            if old.name not in keep:
                try:
                    old.unlink()
                except OSError:  # on Windows, a file still being sent to a phone can't go yet: the next change takes it
                    pass
        return saved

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
    maintenance_status = {"last_success": read_json(backup_marker, {}).get("at"), "error": ""}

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
        stopping.set(); wake.set()
        stop_process(proc[0]); stop_process(tunnel_proc[0])
        for thread in background_threads:
            if thread is not threading.current_thread():
                thread.join(timeout=5)

    app.config.update(settings=settings, party=party, shutdown=shutdown, lock=lock, tv_link=lambda: None, storage=storage,
                      start_maintenance=lambda: threading.Thread(target=maintain, daemon=True).start())
    if maker_py.exists():
        t = threading.Thread(target=maker_loop, daemon=True)
        background_threads.append(t); t.start()
    return app


if __name__ == "__main__":
    from run_karaoke import serve
    serve(Path(__file__).resolve().parent)
