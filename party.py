"""Tonight's queue: who sings when, kept fair, saved so a restart loses nobody."""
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
FAILED_SECONDS = 600  # a song the TV couldn't play is shown to staff, with "Put back", for this long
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
    """Tonight's queue. Fair order: whoever has sung least goes next; staff can pin one song to the front."""

    def __init__(self, songs, songs_per_singer=2, path=None, now=time.time, max_wait=90, can_make=False):
        self.songs, self.songs_per_singer, self.path, self.now = songs, songs_per_singer, path, now
        self.queue, self.turns, self.ticket_turns = [], {}, {}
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
        self.ticket_turns = {}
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
            old, new = e["name"].lower(), name.lower()
            if e is self.now_playing and old != new:
                self.turns[old] = max(0, self.turns.get(old, 0) - 1)
                self.turns[new] = self.turns.get(new, 0) + 1
            e["name"] = name
        if entries:
            self.save()

    def block(self, entry_id):
        """Staff stop the phone that picked this song picking more tonight: by its ticket and its Wi-Fi address."""
        e = self._entry(entry_id)
        self.blocked = (self.blocked + [x for x in (e["device"], e.get("address")) if x and x not in self.blocked])[-200:]
        self.save()

    def _adjust_turn(self, e, delta):
        name, ticket = e["name"].lower(), self.ticket(e["device"])
        self.turns[name] = max(0, self.turns.get(name, 0) + delta)
        if ticket:
            self.ticket_turns[ticket] = max(0, self.ticket_turns.get(ticket, 0) + delta)

    def defer(self, entry_id):
        """"Come back later" for a singer who isn't there, on stage or in the line: they go back two places and
        keep their turn. The second time they are taken off, and their phone says why. Answers whether they were."""
        if self.now_playing and self.now_playing["id"] == entry_id:
            e, self.now_playing = self.now_playing, None
            self._adjust_turn(e, -1)  # they haven't sung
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
            self._adjust_turn(e, -1)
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
        """Fewest turns first, then first pick. Each guest ticket keeps its turns under every display name."""
        placed = sorted((e for e in self.queue if "place" in e), key=lambda e: e["place"])
        by_name, by_ticket = Counter(self.turns), Counter(self.ticket_turns)
        order = []

        def count_pick(e):
            by_name[e["name"].lower()] += 1
            if ticket := self.ticket(e["device"]):
                by_ticket[ticket] += 1

        for e in placed:
            count_pick(e)
        left = [e for e in self.queue if "place" not in e]
        while left:
            e = min(left, key=lambda e: (max(by_name[e["name"].lower()], by_ticket[self.ticket(e["device"])]), e["at"]))
            left.remove(e)
            count_pick(e)
            order.append(e)
        for e in placed:
            order.insert(e["place"], e)
        return order

    def ready(self, e):
        return e["song_id"] in self.songs or bool(e.get("wish") and e.get("video") and e.get("yt"))

    def next_pick(self, order):
        """Peek at the next playable entry in fair order, including a video whose wait has expired."""
        pick = next((e for e in order if self.ready(e)), None)
        if pick is None and not self.can_make:
            now = self.now()
            pick = next((e for e in order if e.get("wish") and e.get("yt") and now - e["at"] >= self.max_wait), None)
        return pick

    def next(self):
        """The first singer in fair order whose song is ready. Anyone still waiting for theirs keeps their place,
        because turns only count once sung. A song being made is waited for; YouTube only plays songs that can't be
        made (or, with no song maker on this laptop, a wish max_wait seconds after it was picked)."""
        if self.now_playing or self.paused or self.now() < self.break_until:  # paused, or a break: nobody new is called
            return self.now_playing
        # a song deleted from the library that nobody is making can never play
        before, up = len(self.queue), self.upcoming()
        self.queue = [e for e in self.queue if e["song_id"] in self.songs or e.get("wish")]
        for e in up:
            if e not in self.queue:
                self._note(e, "failed")
        pick = self.next_pick(up)
        if pick:
            self.queue.remove(pick)
            if pick["song_id"] not in self.songs:
                pick["song_id"] = ""
            pick["called"] = self.now()  # for the wait the next singers see
            self._adjust_turn(pick, 1)
            self.now_playing = pick
            song = self.songs.get(pick["song_id"], {})
            sync = song.get("sync")
            help_vocals = number(0, 1)(song.get("help_vocals"))
            self.help_vocals = 0.25 if help_vocals is None else help_vocals
            self.nudge = (number(-5, 5)(sync.get("nudge")) or 0.0) if isinstance(sync, dict) else 0.0
        self._shift(up)
        if pick or len(self.queue) != before:  # the TV asks every second: an idle lobby writes nothing
            self.save()
        return self.now_playing

    def made(self, wish, slug):
        """The song maker finished a wish: queued entries waiting for it now play the real song."""
        for e in self.queue:
            if e.get("wish") == wish and e["song_id"] not in self.songs:
                e["song_id"] = slug
                e.pop("video", None)
        self.save()

    def unmakeable(self, wish):
        """The maker gave up on a wish: entries for it play the YouTube video now, or leave if there's none."""
        waiting, before = lambda e: e.get("wish") == wish and e["song_id"] not in self.songs, self.upcoming()
        for e in before:
            if not waiting(e):
                continue
            if e.get("yt"):
                e["song_id"], e["video"] = "", True
            else:
                self.queue.remove(e)
                self._note(e, "failed")
        self._shift(before)
        self.save()

    def done(self, entry_id, skipped=False, failed=None):
        """The song on stage is over: sung, skipped by staff, or failed (the TV couldn't play it: why). A failed
        song costs no turn, and the singer's phone hears of it."""
        if not self.now_playing or self.now_playing["id"] != entry_id:
            return False
        if skipped:
            self._gone(self.now_playing, 0, skipped=True)
        if failed:
            self._adjust_turn(self.now_playing, -1)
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
                and number(0, 10**11)(e.get("at")) is not None and isinstance(e.get("pinned"), bool))

    @classmethod
    def loaded_entry(cls, e):
        """Keep valid parts of an entry written by this or an older version."""
        if not cls.sound(e):
            return None
        str_check = lambda v: v if isinstance(v, str) else None
        checks = {"called": number(0, 10**11), "cheers": number(0, 9999, int), "restarts": number(0, 10**9, int),
                  "wish": str_check, "title": str_check, "catalog": str_check, "address": str_check, "deferred": flag, "video": flag,
                  "yt": lambda v: v if isinstance(v, list) and all(isinstance(s, str) for s in v) else None}
        out = dict(e)
        for key, check in checks.items():
            if key in out and check(out[key]) is None:
                del out[key]
        return out

    SAVED = ("queue", "turns", "ticket_turns", "now_playing", "paused", "volume", "help_vocals", "nudge", "event_date", "event_open", "blocked",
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
        checks = {"paused": flag, "event_open": flag, "volume": number(0, 1), "help_vocals": number(0, 1), "nudge": number(-5, 5),
                  "event_date": lambda v: v if isinstance(v, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", v) else None,
                  "blocked": lambda v: v if isinstance(v, list) and all(isinstance(x, str) for x in v) else None,
                  "break_until": number(0, 1e11), "sung": sung_list}
        for k in cls.SAVED:
            v = state.get(k, getattr(p, k))
            if k in checks and checks[k](v) is None and not (k == "help_vocals" and v is None):  # None: the song's own
                continue
            setattr(p, k, v)
        p.queue = [entry for e in p.queue if (entry := cls.loaded_entry(e))] if isinstance(p.queue, list) else []
        for e in p.queue:
            if type(e.get("place")) is not int or e["place"] < 0:
                e.pop("place", None)
        for i, e in enumerate(sorted((e for e in p.queue if e["pinned"] and "place" not in e), key=lambda e: e["at"])):
            e["place"] = i  # "Play next" in a file saved before places
        for e in p.queue:
            e["pinned"] = "place" in e
        p.now_playing = cls.loaded_entry(p.now_playing)
        for key in ("turns", "ticket_turns"):
            counts = getattr(p, key)
            setattr(p, key, {k: v for k, v in counts.items() if type(v) is int and v >= 0} if isinstance(counts, dict) else {})
        if "ticket_turns" not in state:
            tickets_by_name = {}
            for e in p.queue + ([p.now_playing] if p.now_playing else []):
                if ticket := cls.ticket(e["device"]):
                    tickets_by_name.setdefault(e["name"].lower(), set()).add(ticket)
            for name, tickets in tickets_by_name.items():
                if len(tickets) == 1 and p.turns.get(name):
                    ticket = tickets.pop()
                    p.ticket_turns[ticket] = p.ticket_turns.get(ticket, 0) + p.turns[name]
        p._shift(p.upcoming())  # places as they really fall: no two the same, none past the end
        if "event_date" not in state and saved is not None:
            p.event_date = tonight(datetime.fromtimestamp(saved)).isoformat()
        p.rollover()
        return p
