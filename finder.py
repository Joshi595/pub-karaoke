"""Songs that aren't in the song list: what YouTube (karaoke videos) and LRCLIB (timed lyrics, so the song maker can
make it) know about what a guest typed. The guest sees artist and title and picks, so nobody gets another song."""
import json
import re
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from catalog import fold, in_order
from make_songs import UA

SURE, NEAR = 80, 60  # how alike two names are, 0 to 100: played without anyone looking, or offered for a guest to check
MOST_SONGS, MOST_VIDEOS = 6, 4  # a list to choose from on a phone
VOICE = re.compile(r"(?<!no )(?<!without )(?<!ohne )(?<!sin )(?<!sans )\b(with|mit|con|avec|backing|background|guide|lead|original)\W+"
                   r"((lead|backing|guide|original) )?(vocals?|voice|gesang|stimme|voz|voces|voix|ch(œ|oe)urs)\b", re.I)

KNOWN = re.compile(r"zoom karaoke|party tyme|easy karaoke|vocal star|sing king|karafun|stingray|sunfly|mr ?entertainer|singinggreenlight", re.I)
PLAYS = re.compile(r'previewPlayabilityStatus\\*":\{\\*"status\\*":\\*"(\w+)')


def plays(video):
    """Whether YouTube's player shows a video on another page, such as the TV's: its owner may forbid that, or a whole country. Read
    from the page the player itself loads: that agreed with the player on 88 of 88 videos (2026-12-27), YouTube's oEmbed answer on only 59.
    True when it can't be told: the TV tries it, and the next one after it."""
    try:  # YouTube wants to know where the player stands: the TV page's address
        req = urllib.request.Request(f"https://www.youtube.com/embed/{urllib.parse.quote(video)}", headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/140.0", "Referer": "http://127.0.0.1:5000/"})
        with urllib.request.urlopen(req, timeout=5) as r:  # a fixed https:// address  # nosec B310
            status = PLAYS.search(r.read().decode("utf-8", "replace"))
    except (OSError, ValueError):
        return True
    return not status or status[1] == "OK"


def playing(videos):
    """Those the TV can play, asked about all at once."""
    if not videos:
        return []
    with ThreadPoolExecutor(len(videos)) as pool:
        return [v for v, ok in zip(videos, pool.map(plays, [v["id"] for v in videos])) if ok]


def alike(text, title):
    """How surely a video's title is the song in `text`. Of "Artist - Title" only the title has to be there (many
    videos leave the artist out); of words a guest typed, all of them, in any order."""
    from rapidfuzz import fuzz
    _, sep, song = text.partition(" - ")
    song, title = fold(re.sub(r"[(\[].*", "", song if sep else text)), fold(title)
    if not song:  # Cyrillic, Japanese…: nothing to compare, so YouTube's word for it
        return 100
    return fuzz.partial_ratio(song, title) if sep else fuzz.token_set_ratio(song, title)


def video_name(title):
    """"Queen - Don't Stop Me Now (Karaoke Version) | Sing King" -> "Queen - Don't Stop Me Now"."""
    s = re.sub(r"[(\[【][^)\]】]*(karaok|lyric|instrumental|\bhd\b|\bcc\b|video)[^)\]】]*[)\]】]|#\w+", " ", title, flags=re.I)
    parts = []
    for p in re.split(r"\s*[|•·]\s*|\s+[-–—]+\s+|-{3,}", s):
        p = re.sub(r"^\W*karaok[eé]\b|\s*\b(karaok[eé]|with lyrics)\b.*", "", p.strip(), flags=re.I)  # in front: the song follows
        p = re.sub(r"^[^\w(\"'¿¡]+|[\s*\-–—:/]+$", "", " ".join(p.split()))
        if p and not re.fullmatch(r"version|songs?", p, re.I):
            parts.append(p)
    return " - ".join(parts[:2]) or title


def _youtube(text):
    """Karaoke videos YouTube answers with, the well-known karaoke channels first, those that say a voice is on them last. None: it couldn't be asked (no internet, YouTube changed), which is not
    the same as none found."""
    try:
        import yt_dlp
        with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "extract_flat": True, "socket_timeout": 10}) as y:
            found = y.extract_info(f"ytsearch10:{text} karaoke", download=False).get("entries") or []
    except Exception as e:  # the maker may still make the song
        print(f"YouTube search failed for {text!r}: {e}", flush=True)
        return None
    found = [v for v in found if v and "karaoke" in (v.get("title") or "").lower() and (v.get("duration") or 0) < 600]
    return sorted(found, key=lambda v: (bool(VOICE.search(v["title"])), not KNOWN.search(v.get("channel") or "")))


def karaoke_videos(text, known=False):
    """YouTube ids of karaoke versions of a song nobody has looked at: the TV's fallback while (or if) the maker can't
    make it. Only videos named like the song: YouTube fills its answer up with others. known: only from the well-known
    karaoke channels, and without a voice. None: couldn't be asked."""
    found = _youtube(text)
    if found is None:
        return None
    good = lambda v: alike(text, v["title"]) >= SURE and (not known or KNOWN.search(v.get("channel") or "") and not VOICE.search(v["title"]))
    return [v["id"] for v in playing([v for v in found if good(v)])][:5]


def find_songs(text):
    """Songs with timed lyrics, so the song maker can make them: [{artist, title}], the best known first. None: LRCLIB
    couldn't be reached."""
    plain = " ".join(re.sub(r"\b(by|von|par|de)\b", " ", text, flags=re.I).split())  # "Glänzen von Haftbefehl" finds nothing there
    found = {}
    try:
        for q in dict.fromkeys((text, plain)):
            url = "https://lrclib.net/api/search?" + urllib.parse.urlencode({"q": q})
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=5) as r:  # a fixed https:// address  # nosec B310
                rows = json.load(r)
            for row in rows:
                artist, title = " ".join(str(row.get("artistName") or "").split()), " ".join(str(row.get("trackName") or "").split())
                title = re.sub(rf"^{re.escape(artist)}\s+-\s+", "", title, flags=re.I)  # "Tarkan - Simarik" by Tarkan
                if not (artist and title and row.get("syncedLyrics")):
                    continue
                # one line for "Akon" and "Akon feat. Eminem", for "069" and "069 (Frizzo Remix)"
                first = re.split(r"[,;/&]|\b(?:feat|ft|und|and)\b", artist, flags=re.I)[0]
                base = re.split(r"[(\[]|\s-\s", title)[0]
                found.setdefault((fold(first) or first, fold(base) or base), []).append({"artist": artist, "title": title})
            if found:
                break
    except (OSError, ValueError, AttributeError):  # no internet, or an answer that isn't its list of songs
        return None
    groups = sorted(found.values(), key=len, reverse=True)  # many entries: a song many people know
    return [min(g, key=lambda s: len(s["artist"] + s["title"])) for g in groups][:MOST_SONGS]


def offers(text, songs=True):
    """What a guest can choose from: {"songs": [{artist, title}], "videos": [{title, by, yt}]}; yt: its id, then others
    of exactly the same name in case it won't play. Songs only where there is a song maker. {}: nothing found.
    None: nothing found, but not everybody could be asked."""
    made, found = find_songs(text) if songs else [], _youtube(text)
    videos = {}
    for v in playing([v for v in found or [] if alike(text, v["title"]) >= NEAR]):
        name = video_name(v["title"])
        videos.setdefault(in_order(fold(name)) or name, {"title": name, "by": v.get("channel") or "", "yt": []})["yt"].append(v["id"])
    if not made and not videos:
        return None if made is None or found is None else {}
    return {"songs": made or [], "videos": list(videos.values())[:MOST_VIDEOS]}
