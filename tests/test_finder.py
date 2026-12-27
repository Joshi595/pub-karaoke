"""Songs that aren't in the song list: what is found outside, and what a guest is offered. The names are real ones
YouTube and LRCLIB answered on 2026-12-19."""
import io
import json
import sys
import types
import urllib.request

import pytest

import finder


def youtube(monkeypatch, *titles, duration=200, blocked=()):
    """A YouTube that answers with these titles: "title @ channel", ids v0, v1…; blocked: ids its player refuses on other pages"""
    monkeypatch.setattr(finder, "plays", lambda video: video not in blocked)
    entries = [{"id": f"v{i}", "title": t.rpartition(" @ ")[0] or t, "channel": t.partition(" @ ")[2], "duration": duration} for i, t in enumerate(titles)]
    class Found:
        def __init__(self, *a, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def extract_info(self, *a, **kw): return {"entries": entries}
    module = types.ModuleType("yt_dlp"); module.YoutubeDL = Found
    monkeypatch.setitem(sys.modules, "yt_dlp", module)


def lrclib(monkeypatch, answers):
    """An LRCLIB that answers a search (q) with rows of (artist, title, has timed lyrics)."""
    asked = []
    def urlopen(request, timeout=None):
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(request.full_url).query)["q"][0]
        asked.append(q)
        rows = [{"artistName": a, "trackName": t, "syncedLyrics": "[00:01.00] la" if timed else None} for a, t, timed in answers.get(q, [])]
        return io.BytesIO(json.dumps(rows).encode())
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    return asked


@pytest.mark.parametrize("title, name", [
    ("🇪 Haftbefehl - Glänzen - Karaoke | SGL 301", "Haftbefehl - Glänzen"),
    ("Queen - Don't Stop Me Now (Karaoke Version)", "Queen - Don't Stop Me Now"),
    ("Don't Stop Me Now - Queen | Karaoke Version | KaraFun", "Don't Stop Me Now - Queen"),
    ("Karaoke Schrei nach Liebe - Die Ärzte *", "Schrei nach Liebe - Die Ärzte"),
    ("Peter Fox • Haus am See • Karaoke", "Peter Fox - Haus am See"),
    ("One (KARAOKE) | U2", "One - U2"),
    ("ABBA - Dancing Queen (Karaoke Version) with Lyrics On Screen", "ABBA - Dancing Queen"),
    ("karaoke Baila Casanova------Pauliana Rubio", "Baila Casanova - Pauliana Rubio"),
    ("Naatu Naatu Telugu Karaoke with Lyrics | RRR | S A KARAOKES #NaatuNaatuKaraoke", "Naatu Naatu Telugu - RRR"),
    ("Beyoncé - Halo (Lower Key) Karaoke Piano", "Beyoncé - Halo (Lower Key)"),   # what the guest should know stays
    ("KARAOKE", "KARAOKE"),                                                          # never an empty name
])
def test_a_videos_name_is_the_song_without_the_karaoke_words(title, name):
    assert finder.video_name(title) == name


def test_a_video_of_another_song_never_stands_in(monkeypatch):
    youtube(monkeypatch, "Bibi und Tina 3 - Mädchen gegen Jungs - Karaoke", "Nena - 99 Luftballons (Karaoke Version)",
            "Hanybal - Vanilla Sky mit Nimo INSTRUMENTAL + LYRICS (KARAOKE BEAT REMAKE)")
    assert finder.karaoke_videos("Nimo - Leck Sibbi") == []
    youtube(monkeypatch, "The Pogues And The Dubliners - The Irish Rover (Karaoke Version)", "Irish - The Wild Rover (Karaoke Version)",
            "The Dubliners - The Wild Rover", "The Wild Rover - The Dubliners | Karaoke Version | KaraFun")
    assert finder.karaoke_videos("The Dubliners - The Wild Rover") == ["v1", "v3"]   # not the Irish Rover; v2 isn't karaoke
    youtube(monkeypatch, "Akon, Eminem - Smack That (Karaoke Version)")
    assert finder.karaoke_videos("Akon - Smack That (feat. Eminem)") == ["v0"]       # "(feat. …)" isn't in every title
    youtube(monkeypatch, "Кино - Группа крови (караоке) karaoke")
    assert finder.karaoke_videos("Кино - Группа крови") == ["v0"]                    # no Latin letters to compare: YouTube's word
    youtube(monkeypatch, "Toto - Africa (Karaoke Version)", duration=3600)
    assert finder.karaoke_videos("Toto - Africa") == []                              # an hour-long mix


def test_videos_are_offered_once_each_with_the_same_song_behind_them(monkeypatch):
    youtube(monkeypatch, "Tokio Hotel - Durch den Monsun (Karaoke Version) @ Sing King", "Tokio Hotel - Monsoon (KARAOKE) @ Sysrq",
            "Durch den Monsun - Tokio Hotel | Karaoke Version | KaraFun @ KaraFun Karaoke", "Udo Jürgens • Griechischer Wein • Karaoke @ Lugn")
    assert finder.offers("tokio hotel monsun", songs=False) == {"songs": [], "videos": [
        {"title": "Tokio Hotel - Durch den Monsun", "by": "Sing King", "yt": ["v0", "v2"]},   # v2: the same name, if v0 won't play
        {"title": "Tokio Hotel - Monsoon", "by": "Sysrq", "yt": ["v1"]}]}                     # near: offered, the guest decides
    assert finder.karaoke_videos("Tokio Hotel - Durch den Monsun") == ["v0", "v2"]            # nobody looks: only the song itself


def test_a_video_with_a_voice_on_it_comes_last(monkeypatch):
    youtube(monkeypatch, "Queen - Don't Stop Me Now KARAOKE (backing vocal)", "Don't Stop Me Now - Queen | Karaoke with Original Backing Vocals",
            "Queen - Don't Stop Me Now (Karaoke avec chœurs)", "Queen - Don't Stop Me Now (Karaoke) (No Backing Vocals)",
            "Queen - Don't Stop Me Now karaoke (no lead vocal)", "Queen - Don't Stop Me Now (Karaoke Version)")
    assert finder.karaoke_videos("Queen - Don't Stop Me Now") == ["v3", "v4", "v5", "v0", "v1"]   # five at most
    assert finder.offers("queen dont stop me now", songs=False)["videos"][0]["yt"][0] in ("v3", "v4", "v5")


def test_a_video_the_tv_cannot_play_is_never_offered_and_karaoke_channels_come_first(monkeypatch):
    titles = ("ABBA - Waterloo (Karaoke Version) @ Sing King", "ABBA - Waterloo karaoke @ Somebody", "ABBA - Waterloo (Karaoke with backing vocals) @ Easy Karaoke",
              "ABBA - Waterloo (Karaoke Version) @ Zoom Karaoke Official")
    youtube(monkeypatch, *titles, blocked=("v0",))
    assert finder.karaoke_videos("ABBA - Waterloo") == ["v3", "v1", "v2"]          # v2 has a voice on it: last
    assert "v0" not in str(finder.offers("abba waterloo", songs=False))
    assert finder.karaoke_videos("ABBA - Waterloo", known=True) == ["v3"]         # in place of a made song: karaoke channels only
    youtube(monkeypatch, *titles, blocked=("v0", "v1", "v2", "v3"))
    assert finder.karaoke_videos("ABBA - Waterloo") == [] and finder.offers("abba waterloo", songs=False) == {}


def test_whether_a_video_plays_is_read_from_youtubes_own_player_page(monkeypatch):
    def page(text):
        def urlopen(request, timeout=None):
            assert request.full_url == "https://www.youtube.com/embed/abc" and request.get_header("Referer")  # without one it refuses every video
            if text is None: raise OSError("timed out")
            return io.BytesIO(text.encode())
        monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    status = r'..."embedded_player_response":"{\"previewPlayabilityStatus\":{\"status\":\"%s\",\"reason\"...'
    page(status % "UNPLAYABLE"); assert finder.plays("abc") is False
    page(status % "OK"); assert finder.plays("abc") is True
    page("a page YouTube has changed"); assert finder.plays("abc") is True          # it can't be told: the TV finds out, as before
    page(None); assert finder.plays("abc") is True


def test_songs_are_found_with_their_artist_once_each_the_best_known_first(monkeypatch):
    lrclib(monkeypatch, {"glänzen": [
        ("KARDO; X WAVE", "GLÄNZEN (FÜR ALLE BLOCKS)", True), ("KARDO", "GLÄNZEN (FÜR ALLE BLOCKS) (Paused)", True),
        ("Bushido feat. Shindy", "Glänzen", True), ("Bushido", "Glänzen", True), ("Bushido & Shindy", "Glänzen (Instrumental)", True),
        ("Haftbefehl", "Glänzen", True), ("Ana", "Glänzen", False), ("Tarkan", "Tarkan - Glänzen", True)]})
    assert finder.find_songs("glänzen") == [
        {"artist": "Bushido", "title": "Glänzen"}, {"artist": "KARDO; X WAVE", "title": "GLÄNZEN (FÜR ALLE BLOCKS)"},
        {"artist": "Haftbefehl", "title": "Glänzen"}, {"artist": "Tarkan", "title": "Glänzen"}]   # Ana's has no timed lyrics


def test_by_and_von_between_song_and_singer_are_left_out_when_they_hide_it(monkeypatch):
    asked = lrclib(monkeypatch, {"glänzen haftbefehl": [("Haftbefehl", "Glänzen", True)]})
    assert finder.find_songs("glänzen von haftbefehl") == [{"artist": "Haftbefehl", "title": "Glänzen"}]
    assert asked == ["glänzen von haftbefehl", "glänzen haftbefehl"]
    asked.clear()
    assert finder.find_songs("xqzjv") == [] and asked == ["xqzjv"]


def test_nothing_found_and_nobody_reached_are_different(monkeypatch):
    def down(*a, **kw): raise OSError("network is unreachable")
    youtube(monkeypatch)
    monkeypatch.setattr(urllib.request, "urlopen", down)
    assert finder.find_songs("x") is None
    assert finder.offers("x") is None                                    # YouTube has none, but LRCLIB couldn't be asked
    assert finder.offers("x", songs=False) == {}                         # no song maker: only videos count, and there are none
    lrclib(monkeypatch, {"x": [("A", "X", True)]})
    monkeypatch.setitem(sys.modules, "yt_dlp", None)                     # YouTube can't be asked
    assert finder.offers("x") == {"songs": [{"artist": "A", "title": "X"}], "videos": []}
    assert finder.offers("x", songs=False) is None
