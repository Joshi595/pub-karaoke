"""Settings: their defaults, how each is checked before it is kept, and files written so a crash never leaves half of one."""
import calendar
import json
import os
import re
import time
import uuid
from datetime import date, timedelta
from pathlib import Path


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


# ---------------------------------------------------------------- web app

SHELVES = ("ready", "here", "top", "classics", "irish", "german", "schlager", "80s", "rock", "country", "duets")
LOOKS = ("stage", "pub", "neon", "daylight", "halloween")
DEFAULT_SETTINGS = {"pin": "1234", "songs_per_singer": 2, "upnext_seconds": 15, "wifi_name": "", "wifi_password": "",
                    "pub_name": "Karaoke Night", "port": 5000, "guest_port": 5001, "public_url": "", "max_wait_seconds": 90,
                    "maker_timeout_seconds": 3600, "min_free_gb": 5,
                    "hide_explicit": True, "languages": [], "auto_download": True, "library_max_gb": 20,
                    "tv_browser": "",  # "brave": the TV opens in Brave, which blocks the ads in YouTube videos; "": Edge, else Chrome
                    "internet_link": True, "look": "stage", "accent": "", "icon": "🎤", "logos": [], "nights": [],
                    "shelves": ["ready", "here", "top", "classics", "80s", "rock", "country", "duets"],
                    # music between singers: off for a venue updating from before it existed, on in a new settings.json
                    "idle_music": False, "idle_volume": 0.5, "idle_lyrics": True,
                    "video_backup": False,  # a YouTube video for songs whose words are poorly timed and for songs not made yet
                    "gap_music": False,  # music without a voice from the applause until the next singer starts: off and on likewise
                    "dance_along": False,  # about every third of those tracks is a dance song with dancers on the TV: off and on likewise
                    "dancers": ["", "", ""],  # who dances on the left, in the middle and on the right; "": somebody new for every song
                    "interlude_seconds": 10,  # the card between two songs: the join code, who's next; 0 = none
                    "cheers": True,  # phones can cheer the singer: sparks on the TV, the count on the applause card
                    "applause": True,  # an audience claps on the TV's speakers when a singer has finished
                    # the pages' languages; the first two are on the TV and the table cards. A new settings.json: ["en"]
                    "ui_languages": ["en", "de"]}
UI_LANGUAGES = ("en", "de", "es", "fr")  # every one has all its words in static/words.js
DANCERS = ("queenie", "marvin", "dolly", "rocky", "danny", "gent", "brew", "hans", "liesl", "gretl", "monkey", "santa", "furry", "parrot",
           "mirror", "lava", "flower", "xray", "neon", "balloon", "tiger", "lizard", "tvkid", "pumpkin", "pig", "cyclops", "robot", "badbot",
           "pineapple", "yeti", "possum", "dino", "brain", "cat", "shark", "bunny", "streettv")  # static/dancers.js and static/characters/cast.js
THEME_NAMES = ("celtic", "neon80s", "disco", "rock", "ballad", "pop", "cover", "halloween")
DEFAULT_DISPLAY = {"layout": "auto", "highlight": "auto", "size": "L", "position": "middle", "next_line": True,
                   "dots": True, "band": False, "theme": "auto", "one_backdrop": False, "screen_delay_ms": 0, "motion": "full", "variety": "off"}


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
    stamp, cheers = number(0, 10**11), number(0, 9999, int)
    ok = lambda s: (isinstance(s, dict) and all(isinstance(s.get(k), str) for k in ("name", "title", "artist"))
                    and isinstance(s.get("wish", ""), str) and isinstance(s.get("catalog") or "", str)
                    and stamp(s.get("start")) is not None and stamp(s.get("at")) is not None and cheers(s.get("cheers")) is not None)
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


def dancers(v):
    return v if isinstance(v, list) and len(v) == 3 and all(x == "" or isinstance(x, str) and x in DANCERS for x in v) else None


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
                "one_backdrop": flag,  # the TV keeps the look's first backdrop: in the lobby and for every song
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
    "gap_music": flag,
    "video_backup": flag,
    "dance_along": flag,
    "dancers": dancers,
    "cheers": flag,
    "applause": flag,
}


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


def read_json_object(path):
    data = read_json(path, {})
    return data if isinstance(data, dict) else {}
