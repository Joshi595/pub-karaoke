"""Tonight's line: who sings when, in order of asking, saved so a restart loses nobody."""
import json
import re
import time
import unicodedata
import uuid
from collections import Counter
from datetime import datetime
from pathlib import Path

from config import QueueError, flag, number, sung_list, tonight, write_json

NEW_NIGHT_AFTER = 12 * 3600
UNDO_SECONDS = 60  # staff can take back a remove or a skip for this long
FAILED_SECONDS = 600  # a song that couldn't play keeps its place this long: for "Put back", or for the singer's next pick
WEAK = 0.7  # of a song's lines timed by ear. Under it 30% of the lines after a pause were over 0.5 s off, at 0.9 and more 12% (2026-12-27)
KEYS = 5  # half steps a song can go up or down; further away a voice-free recording sounds wrong
MAX_QUEUE = 60  # the whole queue: anonymous phones can't flood it with made-up names


def visible(s):
    """Words as they show: no control or invisible characters (right-to-left overrides, zero-width spaces), and any
    run of spaces or line breaks as one space."""
    return " ".join("".join(c for c in str(s or "") if c.isspace() or unicodedata.category(c) not in ("Cc", "Cf", "Cs")).split())


def clean_name(s):
    s = visible(s)[:24].strip() if isinstance(s, str) else ""
    if not any(c.isalnum() for c in s):  # "..." or "🎤🎤" can't be called up to the mic
        raise QueueError("bad_name")
    return s


class Party:
    """Tonight's line. `queue` is in order of asking, as staff have left it; upcoming() is the order of singing."""

    def __init__(self, songs, songs_per_singer=2, path=None, now=time.time, max_wait=90, can_make=False):
        self.songs, self.songs_per_singer, self.path, self.now = songs, songs_per_singer, path, now
        self.queue, self.last = [], None  # last: the song sung before this one, so nobody sings twice in a row
        self.now_playing, self.paused, self.volume, self.help_vocals = None, False, 1.0, None
        self.nudge, self.synctest = 0.0, False  # nudge: seconds the current song's lyrics are moved earlier
        # can_make: this laptop has the song maker, so wished songs are waited for. Without it, a wish plays as a
        # karaoke video max_wait seconds after it was picked.
        self.max_wait, self.can_make = max_wait, can_make
        self.video_backup = False  # staff's setting: a video for a weak song and for one that isn't made yet, without waiting
        self.event_date = self.day()
        self.event_open = True
        self.gone = []  # staff's last removes and skips, for undo: in memory only
        self.notes = []  # why a phone's song left the line ({device, id, why, title, at}), for that phone
        self.blocked = []  # phones (device ids and Wi-Fi addresses) staff stopped picking for tonight
        self.failures = []  # songs that couldn't play, {entry, why, at, ahead}: their place is kept (why: only for the TV's)
        self.break_until = 0.0  # staff's "Back in 10 minutes": nobody is called before then
        self.sung = []  # tonight's finished songs ({name, title, artist, start, at, cheers}), for the night's summary; wish, catalog: not in the library

    def day(self):
        return tonight(datetime.fromtimestamp(self.now())).isoformat()  # the PC's own clock and time zone

    def new_event(self, opened=True):
        self.queue, self.last, self.now_playing, self.gone, self.notes, self.blocked = [], None, None, [], [], []
        self.paused, self.synctest, self.nudge, self.failures, self.break_until = False, False, 0.0, [], 0.0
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
        if title := self.songs.get(song_id, {}).get("title"):
            entry["title"] = title
        if wish:
            entry.update(wish=wish, yt=list(yt))
        if catalog:
            entry["catalog"] = catalog
        if video:
            entry["video"] = True
        if address:
            entry["address"] = address
        if staff:
            self._here(entry)  # at the desk: they are back
        elif any(e.get("away") and self.same_singer(e, entry) for e in self.queue):
            entry["away"] = True  # set aside: this song waits for them too
        kept = next((x for x in self.failures if self.same_singer(x["entry"], entry) and self.now() - x["at"] < FAILED_SECONDS), None)
        if kept:  # their song couldn't play: this one takes its place
            self.failures.remove(kept)
            self._put_back(entry, kept["ahead"])
        else:
            self.queue.append(entry)
        self.save()
        return entry

    def check(self, name, song_id, wish=None, device=None, staff=False, address=None):
        """Would this pick be accepted? Raises like add(), so phones hear 'no' before any slow lookup.
        Staff may add a singer past the limits and while requests are closed, but not the same song twice."""
        if not staff and self._blocked_guest(device, address):
            raise QueueError("blocked")
        name = clean_name(name)
        if not self.event_open and not staff:
            raise QueueError("event_closed")
        if len(self.queue) >= MAX_QUEUE:
            raise QueueError("full")
        ticket = self.ticket(device)
        if not staff:
            current = self.guest_name(ticket)
            if current and current.lower() != name.lower():
                raise QueueError("name_changed")
            self.name_free(name, device)
            name = current or name
        mine = [e for e in self.queue if e["name"].lower() == name.lower() or (not staff and ticket and e["device"] == ticket)]
        # the same song twice: same library song, or same wish (a made wish keeps both)
        if any((song_id and e["song_id"] == song_id) or (wish and e.get("wish") == wish) for e in mine):
            raise QueueError("duplicate")
        if len(mine) >= self.songs_per_singer and not staff:
            raise QueueError("limit")
        return name

    @staticmethod
    def ticket(device):
        value = str(device or "")[:64]
        return value if value and not value.startswith("staff-") else None

    def _guest_entries(self, ticket):
        if not ticket:
            return []
        entries = [e for e in self.queue if e["device"] == ticket]
        if self.now_playing and self.now_playing["device"] == ticket:
            entries.append(self.now_playing)
        return entries

    def guest_name(self, ticket):
        entries = self._guest_entries(ticket)
        return max(entries, key=lambda e: e["at"])["name"] if entries else None

    def _blocked_guest(self, device, address):
        return str(device)[:64] in self.blocked or bool(address and address in self.blocked)

    def name_free(self, name, device):
        """Two phones can't both wait as "Sam": the second hears it and adds a letter."""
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
        if staff:
            self._gone(e)
            self._note(e, "removed")
        self.queue.remove(e)
        self.save()
        return [e]

    def set_key(self, e, key):
        """`key` half steps higher or lower than the recording, for this singer's turn. Made songs only: a video has its own."""
        if e["song_id"] not in self.songs:
            raise QueueError("not_ready")
        key = number(-KEYS, KEYS, int)(key)
        if key is None:
            raise QueueError("bad_request")
        e["key"] = key
        self.save()

    def own(self, entry_id, device):
        """An entry in the line, for the guest who added it."""
        e = self._find(entry_id)
        if e["device"] != device:
            raise QueueError("forbidden")
        return e

    def later(self, entry_id, device):
        """A guest lets the next singer go first: one who can sing there, so not whoever sings just before."""
        e = self.own(entry_id, device)
        order = self.upcoming()
        at = order.index(e) if e in order else len(order)
        before = order[at - 1] if at else self.now_playing or self.last
        others = [x for x in order[at + 1:] if not self.same_singer(x, e) and not self.same_singer(x, before)]
        if not others:
            raise QueueError("last")
        other = next((x for x in others if at or self.ready(x)), others[0])
        order.remove(other)
        order.insert(at, other)
        self._set_order(order)
        self.save()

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
        e = self._find(entry_id)
        gone = [x for x in self.queue if self.same_phone(x, e)]
        for x in gone:
            self._gone(x)
            self._note(x, "removed")
        self.queue = [x for x in self.queue if x not in gone]
        self.save()
        return gone

    def _ahead(self, e):
        """The songs ahead of this one, so it can go back to its place however the line moves. None: it was on stage."""
        ids = [x["id"] for x in self.queue]
        return ids[:ids.index(e["id"])] if e["id"] in ids else None

    def _put_back(self, e, ahead):
        self.queue.insert(sum(x["id"] in (ahead or ()) for x in self.queue), e)

    def _gone(self, e):
        fresh = [g for g in self.gone if self.now() - g["at"] <= UNDO_SECONDS]
        self.gone = fresh[-4:] + [{"at": self.now(), "entry": e, "ahead": self._ahead(e)}]

    def _failed(self, e, why=None):
        fresh = [x for x in self.failures if self.now() - x["at"] < FAILED_SECONDS]
        self.failures = fresh[-9:] + [{"at": self.now(), "entry": e, "why": why, "ahead": self._ahead(e)}]
        self._note(e, "failed")

    def _note(self, e, why):
        fresh = [n for n in self.notes if self.now() - n["at"] < 1800 and n["id"] != e["id"]]
        title = self.songs.get(e["song_id"], {}).get("title") or e.get("title") or e.get("wish", "")
        self.notes = fresh[-99:] + [{"device": e["device"], "id": e["id"], "why": why, "title": title, "at": self.now()}]

    def notes_for(self, device):
        return [{k: n[k] for k in ("id", "why", "title")} for n in self.notes if device and n["device"] == device]

    def _entry(self, entry_id):
        """A song in the line, or the one on stage."""
        return self.now_playing if self.now_playing and self.now_playing["id"] == entry_id else self._find(entry_id)

    def rename(self, entry_id, name):
        """Staff fix a name: a typo, or a joke the TV shouldn't show."""
        e, name = self._entry(entry_id), clean_name(name)
        ticket = self.ticket(e["device"])
        self._rename_entries(self._guest_entries(ticket) if ticket else [e], name)

    def rename_guest(self, device, name, address=None):
        if self._blocked_guest(device, address):
            raise QueueError("blocked")
        name = clean_name(name)
        self.name_free(name, device)
        self._rename_entries(self._guest_entries(self.ticket(device)), name)
        return name

    def _rename_entries(self, entries, name):
        for e in entries:
            e["name"] = name
        if entries:
            self.save()

    def block(self, entry_id):
        """Staff stop the phone that picked this song picking more tonight: by its ticket and its Wi-Fi address."""
        e = self._entry(entry_id)
        self.blocked = (self.blocked + [x for x in (e["device"], e.get("address")) if x and x not in self.blocked])[-200:]
        self.save()

    @classmethod
    def same_singer(cls, a, b):
        """One phone is one singer; a singer staff added has only a name."""
        return bool(a and b) and (a["name"].lower() == b["name"].lower() or bool(cls.ticket(a["device"])) and a["device"] == b["device"])

    def away(self):
        """Singers set aside, in the order of the line."""
        return [e for e in self.queue if e.get("away")]

    def defer(self, entry_id):
        """"Come back later" for a singer who isn't there, on stage or in the line: nobody calls them until they are
        back, however long that takes, and their songs keep their places meanwhile."""
        e = self._entry(entry_id)
        if e is self.now_playing:
            self.now_playing = None  # they haven't sung: first in line once they are back
            self.queue.insert(0, e)
        for x in self.queue:
            if self.same_singer(x, e):
                x["away"] = True
        self.save()

    def here(self, entry_id, device=None, staff=False):
        """They are back: "I'm here" on their phone, or staff saw them."""
        e = self._find(entry_id)
        if not staff and e["device"] != device:
            raise QueueError("forbidden")
        self._here(e)
        self.save()

    def _here(self, e):
        for x in self.queue:
            if self.same_singer(x, e):
                x.pop("away", None)

    def restore(self, entry_id):
        """Staff take back a remove or a skip from the last minute, or "Put back" a song the TV couldn't play: it goes
        back where it was. From the stage that is next, even for a singer who has just sung."""
        now = self.now()
        g = next((g for g in self.gone if g["entry"]["id"] == entry_id and now - g["at"] <= UNDO_SECONDS), None)
        g = g or next((x for x in self.failures if x["entry"]["id"] == entry_id and now - x["at"] < FAILED_SECONDS), None)
        if not g:
            raise QueueError("not_found")
        e = g["entry"]
        self.check(e["name"], e["song_id"], e.get("wish"), staff=True)  # not twice, not into a full queue
        self.gone = [x for x in self.gone if x is not g]
        self.failures = [x for x in self.failures if x["entry"] is not e]
        self.notes = [n for n in self.notes if n["id"] != entry_id]
        e["pinned"] = e["pinned"] or g["ahead"] is None
        self._put_back(e, g["ahead"])
        self.save()
        return e

    def pin(self, entry_id):  # "Play next"
        self.move(entry_id, 0)

    def move(self, entry_id, to):
        """Staff move a song in the line (0 plays next)."""
        e = self._find(entry_id)
        self._here(e)
        order = [x for x in self.upcoming() if x is not e]
        order.insert(to, e)
        self._as_staff_want(order)

    def order(self):
        """The line as ids, for put_in_order(): Undo of a move."""
        return [e["id"] for e in self.upcoming()]

    def put_in_order(self, ids):
        """Songs gone meanwhile are left out, new ones stay at the end."""
        place = {x: i for i, x in enumerate(ids) if isinstance(x, str)}
        self._as_staff_want(sorted(self.upcoming(), key=lambda e: place.get(e["id"], len(ids))))

    def _as_staff_want(self, order):
        """The line exactly so. Where that has the same singer twice in a row, their second song is pinned there."""
        self._set_order(order)
        for e in order:
            e["pinned"] = False
        while (up := self.upcoming()) != order:
            next(e for e, x in zip(order, up) if e is not x)["pinned"] = True
        self.save()

    def _set_order(self, order):
        """Those set aside keep their places between the others."""
        order = iter(order)
        self.queue = [e if e.get("away") else next(order) for e in self.queue]

    def _after(self, last, entries):
        """Who sings after `last`: the first in line who isn't the same singer (or whom staff put there), else the first."""
        return next((e for e in entries if e["pinned"] or not self.same_singer(e, last)), entries[0] if entries else None)

    def upcoming(self):
        """The order of singing: whoever asked first, but nobody twice in a row while someone else is waiting."""
        left, order = [e for e in self.queue if not e.get("away")], []
        last = self.now_playing or self.last
        while left:
            last = self._after(last, left)
            left.remove(last)
            order.append(last)
        return order

    def ready(self, e):
        return e["song_id"] in self.songs or bool(e.get("wish") and e.get("yt") and (e.get("video") or self.video_backup))

    def weak(self, slug):
        """A made song whose words run out of time: too many lines are guessed, or staff said so."""
        sync = self.songs.get(slug, {}).get("sync")
        aligned = number(0, 1)(sync.get("aligned")) if isinstance(sync, dict) else None
        return self.words_off(slug) or (aligned is not None and aligned < WEAK)

    def words_off(self, slug):
        """Staff marked this made song "Words are off"."""
        sync = self.songs.get(slug, {}).get("sync")
        return isinstance(sync, dict) and sync.get("off") is True

    def next_pick(self, order):
        """Peek at who is called next: in this order, the first whose song is ready (or a video whose wait is over)."""
        ready = [e for e in order if self.ready(e)]
        if not ready and not self.can_make:
            now = self.now()
            ready = [e for e in order if e.get("wish") and e.get("yt") and now - e["at"] >= self.max_wait]
        return self._after(self.now_playing or self.last, ready)

    def next(self):
        """Call the next singer whose song is ready. Anyone still waiting for theirs keeps their place. A song being
        made is waited for; YouTube only plays songs that can't be made (or, with no song maker on this laptop, a wish
        max_wait seconds after it was picked)."""
        if self.now_playing or self.paused or self.now() < self.break_until:  # paused, or a break: nobody new is called
            return self.now_playing
        # a song deleted from the library that nobody is making can never play
        lost = [e for e in self.queue if e["song_id"] not in self.songs and not e.get("wish")]
        for e in lost:
            self._failed(e)
            self.queue.remove(e)
        pick = self.next_pick(self.upcoming())
        if pick:
            self._call(pick)
        if pick or lost:  # the TV asks every second: an idle lobby writes nothing
            self.save()
        return self.now_playing

    def playable(self, e):
        """Could it play this minute? A song still being made can, when there is a video of it."""
        return self.ready(e) or bool(e.get("wish") and e.get("yt"))

    def play_now(self, entry_id):
        """Staff put a singer on stage at once. Whoever is on stage keeps their turn: they are next."""
        e = self._find(entry_id)
        if not self.playable(e):
            raise QueueError("not_ready")
        self._here(e)
        if not self.ready(e):
            e["video"] = True
        if self.now_playing:
            self.now_playing["pinned"] = True
            self.queue.insert(0, self.now_playing)
        self.paused, self.break_until = False, 0.0
        self._call(e)
        self.save()

    def _call(self, e):
        self.queue.remove(e)
        if e["song_id"] not in self.songs:
            e["song_id"] = ""
        # the TV tries the video first, unless the singer asked for another key: a video only has its own
        e["by_video"] = self.video_backup and bool(e.get("yt")) and not e.get("key") and self.weak(e["song_id"])
        e["called"] = self.now()  # for the wait the next singers see
        self.now_playing = e
        song = self.songs.get(e["song_id"], {})
        sync = song.get("sync")
        help_vocals = number(0, 1)(song.get("help_vocals"))
        self.help_vocals = 0.25 if help_vocals is None else help_vocals
        self.nudge = (number(-5, 5)(sync.get("nudge")) or 0.0) if isinstance(sync, dict) else 0.0

    def made(self, wish, slug):
        """The song maker finished a wish: queued entries waiting for it now play the real song."""
        for e in self.queue:
            if e.get("wish") == wish and e["song_id"] not in self.songs:
                e["song_id"] = slug
                e.pop("video", None)
        for s in self.sung:
            if s.get("wish") == wish:  # sung from a video tonight: next time it is ours
                s.pop("wish"), s.pop("catalog", None)
        self.save()

    def unmakeable(self, wish):
        """The maker gave up on a wish: entries for it play the YouTube video now, or leave if there's none."""
        for e in [e for e in self.queue if e.get("wish") == wish and e["song_id"] not in self.songs]:
            if e.get("yt"):
                e["song_id"], e["video"] = "", True
            else:
                self._failed(e)
                self.queue.remove(e)
        self.save()

    def done(self, entry_id, skipped=False, failed=None):
        """The song on stage is over: sung, skipped by staff, or failed (the TV couldn't play it: why). A failed
        song keeps the singer's place, and their phone hears of it."""
        if not self.now_playing or self.now_playing["id"] != entry_id:
            return False
        if failed:
            self._failed(self.now_playing, str(failed)[:200])
        else:
            self.last = self.now_playing
        if skipped:
            self._gone(self.now_playing)
        if not skipped and not failed:  # sung: kept for the night's summary
            e, song = self.now_playing, self.songs.get(self.now_playing["song_id"], {})
            self.sung = self.sung[-499:] + [{"name": e["name"], "title": song.get("title") or e.get("wish", ""), "artist": song.get("artist", ""),
                                             "start": e.get("called", self.now()), "at": self.now(), "cheers": e.get("cheers", 0),
                                             **({"wish": e["wish"], "catalog": e.get("catalog")} if e.get("wish") and not song else {})}]
        self.now_playing = None
        self.save()
        return True

    @staticmethod
    def sound(e):
        """A queue entry as this app writes it."""
        return (isinstance(e, dict) and all(isinstance(e.get(k), str) for k in ("id", "name", "device", "song_id"))
                and number(0, 10**11)(e.get("at")) is not None and isinstance(e.get("pinned"), bool))

    @classmethod
    def loaded_entry(cls, e):
        """Keep valid parts of an entry written by this or an older version."""
        if not cls.sound(e):
            return None
        str_check = lambda v: v if isinstance(v, str) else None
        checks = {"called": number(0, 10**11), "cheers": number(0, 9999, int), "restarts": number(0, 10**9, int),
                  "wish": str_check, "title": str_check, "catalog": str_check, "address": str_check, "away": flag, "video": flag, "by_video": flag, "key": number(-KEYS, KEYS, int),
                  "yt": lambda v: v if isinstance(v, list) and all(isinstance(s, str) for s in v) else None}
        out = dict(e)
        for key, check in checks.items():
            if key in out and check(out[key]) is None:
                del out[key]
        return out

    SAVED = ("queue", "last", "now_playing", "paused", "volume", "help_vocals", "nudge", "event_date", "event_open", "blocked",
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
        saved = number(0, 10**11)(state.get("saved_at"))
        if saved is not None and now() - saved > NEW_NIGHT_AFTER:
            return p
        # A damaged value (a hand edit, a disk error) falls back alone; a damaged queue entry is dropped and everyone
        # else keeps their place.
        checks = {"paused": flag, "event_open": flag, "volume": number(0, 2), "help_vocals": number(0, 1), "nudge": number(-5, 5),
                  "event_date": lambda v: v if isinstance(v, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", v) else None,
                  "blocked": lambda v: v if isinstance(v, list) and all(isinstance(x, str) for x in v) else None,
                  "break_until": number(0, 1e11), "sung": sung_list}
        for k in cls.SAVED:
            v = state.get(k, getattr(p, k))
            if k in checks and checks[k](v) is None and not (k == "help_vocals" and v is None):  # None: the song's own
                continue
            setattr(p, k, v)
        p.queue = [entry for e in p.queue if (entry := cls.loaded_entry(e))] if isinstance(p.queue, list) else []
        p.now_playing, p.last = cls.loaded_entry(p.now_playing), cls.loaded_entry(p.last)
        if "event_date" not in state and saved is not None:
            p.event_date = tonight(datetime.fromtimestamp(saved)).isoformat()
        p.rollover()
        return p
