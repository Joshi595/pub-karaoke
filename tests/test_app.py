from app import Party, QueueError, clean_name
import pytest

SONGS = {s: {"help_vocals": 0.25} for s in ["s1", "s2", "s3", "s4"]}

def mk(**kw):
    t = iter(range(1000))
    return Party(dict(SONGS), now=lambda: next(t), **kw)

def names(p):
    return [e["name"] for e in p.upcoming()]

def sing(p):
    e = p.next(); p.done(e["id"])
    return e["name"]

def test_whoever_asks_first_sings_first_however_often_they_have_sung():
    p = mk()
    p.add("Anna", "d1", "s1"); p.add("Anna", "d1", "s2"); p.add("Ben", "d2", "s3")
    assert [e["song_id"] for e in p.upcoming()] == ["s1", "s3", "s2"]
    assert [sing(p) for _ in range(3)] == ["Anna", "Ben", "Anna"]
    p.add("Ben", "d2", "s1"); p.add("Cara", "d3", "s1"); p.add("Dan", "d4", "s1"); p.add("Anna", "d1", "s3")
    assert names(p) == ["Ben", "Cara", "Dan", "Anna"]            # Cara is new tonight, but Ben asked before her

def test_nobody_sings_twice_in_a_row_while_someone_else_is_ready():
    p = mk(songs_per_singer=3)
    p.add("Anna", "d1", "s1"); p.add("Anna", "d1", "s2"); p.add("anna ", "staff-1", "s3", staff=True)
    assert names(p) == ["Anna", "Anna", "anna"]                  # nobody else yet
    assert sing(p) == "Anna"
    p.add("Ben", "d2", "", wish="X - Y", yt=["v"])               # still being made
    p.add("Cara", "d3", "s1")
    assert names(p) == ["Ben", "Anna", "Cara", "anna"]
    assert sing(p) == "Cara"                                     # not Anna again: Cara is ready
    assert sing(p) == "Anna"                                     # nor is Cara's turn lost to Ben's unready song
    assert sing(p) == "anna"                                     # only Ben is left and isn't ready: no empty stage
    assert names(p) == ["Ben"] and p.next() is None

def test_the_last_singer_is_remembered_past_a_restart(tmp_path):
    f = tmp_path / "state.json"
    p = Party(dict(SONGS), path=f, now=lambda: 1000.0)
    p.add("Anna", "d1", "s1"); p.add("Anna", "d1", "s2"); sing(p); p.add("Ben", "d2", "s3")
    assert names(Party.load(f, dict(SONGS), 2, now=lambda: 1060.0)) == ["Ben", "Anna"]


def test_limit_counts_queued_only_and_names_case_insensitive():
    p = mk()
    p.add("Anna", "d1", "s1"); p.add("anna ", "d1", "s2")
    with pytest.raises(QueueError, match="limit"):
        p.add("ANNA", "d1", "s3")
    p.done(p.next()["id"])
    p.add("Anna", "d1", "s3")

def test_same_song_twice_rejected():
    p = mk(); p.add("Anna", "d1", "s1")
    with pytest.raises(QueueError, match="duplicate"):
        p.add("Anna", "d1", "s1")

def test_unknown_song_and_bad_name():
    p = mk()
    with pytest.raises(QueueError, match="unknown_song"): p.add("Anna", "d1", "nope")
    with pytest.raises(QueueError, match="bad_name"): p.add("  \x07 ", "d1", "s1")
    assert clean_name("  <b>" + "x" * 40) == ("<b>" + "x" * 40)[:24]

def test_remove_own_only():
    p = mk(); e = p.add("Anna", "d1", "s1")
    with pytest.raises(QueueError, match="forbidden"): p.remove(e["id"], device="d2")
    p.remove(e["id"], device="d1"); assert p.queue == []
    e = p.add("Anna", "d1", "s1"); p.remove(e["id"], staff=True); assert p.queue == []

def test_next_returns_current_until_done():
    p = mk(); p.add("Anna", "d1", "s1"); p.add("Ben", "d2", "s2")
    a = p.next(); assert p.next()["id"] == a["id"]

def test_done_is_idempotent_by_id():
    p = mk(); p.add("Anna", "d1", "s1"); p.add("Ben", "d2", "s2")
    a = p.next()
    assert p.done(a["id"]) is True
    b = p.next()
    assert p.done(a["id"]) is False and p.now_playing["id"] == b["id"]

def test_next_skips_missing_songs():
    p = mk(); p.add("Anna", "d1", "s1"); p.add("Ben", "d2", "s2")
    del p.songs["s1"]
    assert p.next()["song_id"] == "s2" and p.queue == []

def test_wish_plays_from_youtube_until_made():
    p = mk()
    a = p.add("Anna", "d1", "", wish="X - Y", yt=["v1"])
    p.add("Ben", "d2", "", wish="X - Y")
    p.add("Cara", "d3", "", wish="Gone - Song")
    with pytest.raises(QueueError, match="duplicate"): p.add("Anna", "d1", "", wish="X - Y")
    p.unmakeable("Gone - Song")  # no video, can't be made: dropped
    assert [e["name"] for e in p.queue] == ["Anna", "Ben"]
    p.songs["x-y"] = {}
    p.made("X - Y", "x-y")
    assert {e["song_id"] for e in p.queue} == {"x-y"}
    p.unmakeable("X - Y")  # made entries are never dropped
    assert p.next()["id"] == a["id"] and len(p.queue) == 1

def test_next_ready_singer_goes_first_and_the_waiting_one_keeps_their_place():
    p = mk()
    anna = p.add("Anna", "d1", "", wish="X - Y", catalog="k1")   # being made
    p.add("Ben", "d2", "s2")
    assert p.next()["name"] == "Ben"
    p.done(p.now_playing["id"])
    p.add("Ben", "d2", "s3"); p.add("Cara", "d3", "s3")
    assert names(p) == ["Anna", "Ben", "Cara"]                   # Anna asked first: still first in line
    p.songs["x-y"] = {}
    p.made("X - Y", "x-y")
    assert p.next()["id"] == anna["id"]


def test_songs_being_made_are_waited_for_never_swapped_for_youtube():
    clock = [0.0]
    p = Party(dict(SONGS), now=lambda: clock[0], can_make=True)
    p.add("Anna", "d1", "", wish="X - Y", yt=["v1"])
    clock[0] = 3600.0
    assert p.next() is None                                       # however long it takes: the real song, not YouTube
    p.unmakeable("X - Y")                                         # only when it can't be made does the video play
    assert p.next()["name"] == "Anna"


def test_without_a_song_maker_a_wish_plays_as_video_after_its_own_wait():
    clock = [0.0]
    p = Party(dict(SONGS), now=lambda: clock[0])                  # no song maker on this laptop
    p.add("Anna", "d1", "", wish="X - Y", yt=["v1"])
    clock[0] = 60.0
    p.add("Ben", "d2", "", wish="Z - W", yt=["v2"])
    assert p.next() is None
    clock[0] = 91.0
    assert p.next()["name"] == "Anna"                             # 90 s since Anna picked it
    p.done(p.now_playing["id"])
    clock[0] = 100.0
    assert p.next() is None                                       # Ben picked his 40 s ago: the earlier wait doesn't count
    clock[0] = 151.0
    assert p.next()["name"] == "Ben"


def test_video_only_pick_is_ready_at_once():
    p = mk()
    p.add("Anna", "d1", "", wish="No - Lyrics", yt=["v1"], video=True)
    assert p.next()["name"] == "Anna"


def test_pin_goes_first():
    p = mk(); p.add("Anna", "d1", "s1"); e = p.add("Ben", "d2", "s2")
    p.pin(e["id"]); assert p.upcoming()[0]["id"] == e["id"]


def test_staff_move_a_song_and_the_line_stays_as_they_left_it():
    p = mk()
    anna, ben, cara, dan = (p.add(n, "d" + n, "s1") for n in ("Anna", "Ben", "Cara", "Dan"))
    p.move(dan["id"], 1)
    assert names(p) == ["Anna", "Dan", "Ben", "Cara"]
    eve = p.add("Eve", "dEve", "s2")
    assert names(p) == ["Anna", "Dan", "Ben", "Cara", "Eve"]     # a new pick goes to the end
    sing(p)
    assert names(p) == ["Dan", "Ben", "Cara", "Eve"]
    p.move(eve["id"], 0); p.move(cara["id"], 0)                  # "Play next" twice: the last one goes first
    assert names(p) == ["Cara", "Eve", "Dan", "Ben"]
    p.remove(eve["id"], staff=True)
    assert names(p) == ["Cara", "Dan", "Ben"]
    p.move(cara["id"], 99)                                       # past the end: last
    assert names(p) == ["Dan", "Ben", "Cara"] and all(Party.sound(e) for e in p.queue)
    with pytest.raises(QueueError, match="not_found"): p.move("nobody", 0)


def test_staff_may_put_the_same_singer_twice_in_a_row_on_purpose():
    p = mk()
    p.add("Anna", "d1", "s1"); second = p.add("Anna", "d1", "s2"); ben = p.add("Ben", "d2", "s3"); p.add("Cara", "d3", "s4")
    assert names(p) == ["Anna", "Ben", "Anna", "Cara"]
    before = p.order()
    p.move(ben["id"], 2)                                         # Ben one place down
    assert names(p) == ["Anna", "Anna", "Ben", "Cara"]
    p.put_in_order(before)                                       # Undo
    assert names(p) == ["Anna", "Ben", "Anna", "Cara"]
    p.next(); p.pin(second["id"])                                # "Play next" for the one on stage
    assert names(p) == ["Anna", "Ben", "Cara"]
    p.put_in_order([{}, 5, "nobody"])                            # nonsense: nothing moves, no crash
    assert names(p) == ["Anna", "Ben", "Cara"]


def test_a_guest_lets_the_next_singer_go_first():
    p = mk()
    anna = p.add("Anna", "d1", "s1"); p.add("Ben", "d2", "s1"); p.add("Cara", "d3", "", wish="X - Y"); p.add("Dan", "d4", "s1")
    with pytest.raises(QueueError, match="forbidden"): p.later(anna["id"], "d2")
    p.later(anna["id"], "d1")
    assert names(p) == ["Ben", "Anna", "Cara", "Dan"] and not any(e["pinned"] for e in p.queue)
    sing(p); p.add("Ben", "d2", "s2"); p.move(p.queue[-1]["id"], 1)
    assert names(p) == ["Anna", "Ben", "Cara", "Dan"]
    p.later(anna["id"], "d1")                                    # Ben just sang and Cara's song isn't ready
    assert names(p) == ["Dan", "Anna", "Ben", "Cara"] and p.next()["name"] == "Dan"
    p.later(anna["id"], "d1"); p.later(anna["id"], "d1")
    with pytest.raises(QueueError, match="last"): p.later(anna["id"], "d1")


def test_staff_undo_a_remove_or_a_skip_within_a_minute():
    clock = [0.0]
    p = Party(dict(SONGS), now=lambda: clock[0])
    anna, ben, cara = (p.add(n, "d" + n, s) for n, s in (("Anna", "s1"), ("Ben", "s2"), ("Cara", "s3")))
    assert [e["id"] for e in p.remove(ben["id"], staff=True)] == [ben["id"]]
    p.restore(ben["id"])
    assert names(p) == ["Anna", "Ben", "Cara"]                   # back where it was
    with pytest.raises(QueueError, match="not_found"): p.restore(ben["id"])  # once
    p.remove(cara["id"], staff=True); sing(p); p.add("Dan", "dDan", "s1"); p.restore(cara["id"])
    assert names(p) == ["Ben", "Cara", "Dan"]                    # still behind Ben, though the line moved up
    assert p.next()["name"] == "Ben"
    p.done(ben["id"], skipped=True)
    p.restore(ben["id"])
    assert names(p) == ["Ben", "Cara", "Dan"]                    # a wrong skip: on again at once
    p.next(); p.done(ben["id"])                                  # sung to the end: nothing to undo
    with pytest.raises(QueueError, match="not_found"): p.restore(ben["id"])
    p.remove(cara["id"], device="dCara")                         # a guest taking their own song off isn't staff's
    with pytest.raises(QueueError, match="not_found"): p.restore(cara["id"])
    dan = p.queue[0]; p.remove(dan["id"], staff=True)
    p.add("Dan", "dDan", "s1")
    with pytest.raises(QueueError, match="duplicate"): p.restore(dan["id"])  # they picked it again meanwhile
    many = [p.add(f"Guest {i}", f"g{i}", "s1") for i in range(6)]
    for e in many:
        p.remove(e["id"], staff=True)
    with pytest.raises(QueueError, match="not_found"): p.restore(many[0]["id"])  # the last five only
    clock[0] += 61
    with pytest.raises(QueueError, match="not_found"): p.restore(many[-1]["id"])  # and for a minute


def test_undo_of_a_remove_gives_nobody_two_songs_in_a_row():
    p = mk()
    p.add("Anna", "d1", "s1"); again = p.add("Anna", "d1", "s2"); p.add("Ben", "d2", "s3"); sing(p)
    assert names(p) == ["Ben", "Anna"]
    p.remove(again["id"], staff=True); p.restore(again["id"])
    assert names(p) == ["Ben", "Anna"]


def test_a_singer_who_is_not_there_is_set_aside_and_keeps_their_turn(tmp_path):
    f = tmp_path / "state.json"
    p = Party(dict(SONGS), path=f, now=lambda: 1000.0)
    anna, ben, cara, dan = (p.add(n, "d" + n, "s1") for n in ("Anna", "Ben", "Cara", "Dan"))
    p.add("Anna", "dAnna", "s2")
    assert p.next()["name"] == "Anna"
    p.defer(anna["id"])                                          # called up, but not there
    assert p.now_playing is None and names(p) == ["Ben", "Cara", "Dan"]
    assert [e["name"] for e in p.away()] == ["Anna", "Anna"]     # both songs: the TV calls none of them
    p.defer(cara["id"])                                          # in the line it works the same
    assert names(p) == ["Ben", "Dan"]
    p.move(dan["id"], 0); p.move(dan["id"], 1)                   # moving others leaves those set aside where they were
    with pytest.raises(QueueError, match="forbidden"): p.here(cara["id"], "dBen")
    p.here(cara["id"], "dCara")                                  # "I'm here" on her phone
    assert names(p) == ["Ben", "Cara", "Dan"]                    # back before her turn: the same place
    p = Party.load(f, dict(SONGS), 2, now=lambda: 1060.0)
    assert sing(p) == "Ben" and len(p.away()) == 2               # a restart forgets nobody
    p.here(anna["id"], staff=True)                               # staff: "Is back"
    assert names(p) == ["Anna", "Cara", "Dan", "Anna"]           # she missed her turn, so she is next
    p.defer(anna["id"]); p.defer(anna["id"])                     # however often: nobody is thrown out
    p.here(anna["id"], staff=True)
    assert names(p) == ["Anna", "Cara", "Dan", "Anna"]
    with pytest.raises(QueueError, match="not_found"): p.defer("nobody")


def test_a_song_picked_while_set_aside_waits_too_unless_staff_add_it():
    p = mk(songs_per_singer=4)
    anna = p.add("Anna", "d1", "s1"); p.add("Ben", "d2", "s1"); p.defer(anna["id"])
    p.add("Anna", "d1", "s2")
    assert names(p) == ["Ben"]
    p.add("Anna", "staff-1", "s3", staff=True)                   # at the desk: she is back
    assert names(p) == ["Anna", "Ben", "Anna", "Anna"] and not p.away()


def test_play_now_puts_a_singer_on_stage_and_the_one_before_goes_next():
    p = mk(can_make=True)
    anna, ben = p.add("Anna", "d1", "s1"), p.add("Ben", "d2", "s2")
    p.add("Anna", "d1", "s3"); dan = p.add("Dan", "d4", "", wish="X - Y"); eve = p.add("Eve", "d5", "", wish="Z - W", yt=["v"])
    p.play_now(ben["id"])                                        # nobody on stage yet
    assert p.now_playing is ben and names(p) == ["Anna", "Dan", "Anna", "Eve"]
    p.done(ben["id"]); p.next()
    with pytest.raises(QueueError, match="not_ready"): p.play_now(dan["id"])
    assert p.now_playing is anna                                 # refused: nothing changed
    p.paused, p.break_until = True, 1e9
    p.play_now(eve["id"])                                        # still being made, but there is a video of it
    assert p.now_playing is eve and p.ready(eve) and not p.paused and not p.break_until
    assert names(p)[0] == "Anna" and p.upcoming()[0] is anna     # she was interrupted: her turn is next
    again = p.upcoming()[2]
    p.done(eve["id"]); p.next(); p.play_now(again["id"])         # her other song instead
    assert p.now_playing is again and p.upcoming()[0] is anna
    with pytest.raises(QueueError, match="not_found"): p.play_now(again["id"])  # already on stage


def test_staff_rename_a_singer_and_block_a_phone_for_the_night(tmp_path):
    f = tmp_path / "state.json"
    p = Party(dict(SONGS), path=f, now=lambda: 1000.0)
    anna = p.add("Anna", "d1", "s1", address="10.0.0.5")
    p.rename(anna["id"], "  Anna B ")
    assert p.queue[0]["name"] == "Anna B"
    with pytest.raises(QueueError, match="bad_name"): p.rename(anna["id"], "!!")
    p.next(); p.rename(anna["id"], "Anna C")                      # on stage too: the TV shows the new name
    assert p.now_playing["name"] == "Anna C"
    p.block(anna["id"])
    with pytest.raises(QueueError, match="blocked"): p.add("Zed", "d1", "s2")
    with pytest.raises(QueueError, match="blocked"): p.add("Zed", "d9", "s2", address="10.0.0.5")  # a new ticket, same phone
    p.add("Ben", "d2", "s2", address="10.0.0.6")                 # everyone else picks as before
    q = Party.load(f, dict(SONGS), 2, now=lambda: 1060.0)
    with pytest.raises(QueueError, match="blocked"): q.add("Zed", "d1", "s3")  # all night, past a restart
    q.new_event()
    q.add("Zed", "d1", "s3")                                     # a new night starts clean
    with pytest.raises(QueueError, match="not_found"): q.block("nobody")


def test_songs_the_tv_could_not_play_can_each_be_put_back():
    p = mk()
    anna = p.add("Anna", "d1", "s1"); ben = p.add("Ben", "d2", "s2"); p.add("Cara", "d3", "s3")
    p.next(); p.done(anna["id"], failed="MEDIA_ERR_DECODE")
    p.next(); p.done(ben["id"], failed="403")
    assert [x["entry"]["name"] for x in p.failures] == ["Anna", "Ben"]
    assert [n["why"] for n in p.notes_for("d1")] == ["failed"]   # her phone: pick another, you keep your place
    p.restore(anna["id"])                                        # staff: "Put back", it was a glitch
    assert names(p) == ["Anna", "Cara"] and [x["entry"]["name"] for x in p.failures] == ["Ben"]
    p.restore(ben["id"])
    assert names(p) == ["Ben", "Anna", "Cara"] and not p.failures


def test_a_singer_whose_song_failed_keeps_their_place():
    clock = [0.0]
    p = Party(dict(SONGS), now=lambda: clock[0], can_make=True)
    anna = p.add("Anna", "d1", "s1"); p.add("Ben", "d2", "s2"); p.add("Cara", "d3", "", wish="X - Y"); p.add("Dan", "d4", "s3")
    p.next(); p.done(anna["id"], failed="403")
    p.add("Anna", "d1", "s4")
    assert names(p) == ["Anna", "Ben", "Cara", "Dan"] and not p.failures
    p.unmakeable("X - Y")                                        # it can't be made and has no video
    assert sing(p) == "Anna"
    p.add("Cara", "d3", "s1")
    assert names(p) == ["Ben", "Cara", "Dan"]                    # between the ones she stood between
    p.add("Cara", "d3", "s2")
    assert names(p) == ["Ben", "Cara", "Dan", "Cara"]            # for one song, not for every next one
    ben = p.next(); p.done(ben["id"], failed="403")
    clock[0] += 601
    p.add("Ben", "d2", "s4")
    assert names(p) == ["Cara", "Dan", "Cara", "Ben"]            # ten minutes later it's a new request


def test_a_queue_saved_by_an_older_version_still_loads(tmp_path):
    f = tmp_path / "state.json"
    p = Party(dict(SONGS), path=f, now=lambda: 1000.0); p.add("Anna", "d1", "s1"); p.add("Ben", "d2", "s2")
    saved = json.loads(f.read_text(encoding="utf-8"))
    del saved["last"]
    saved.update(turns={"anna": 3, "cara": "x"}, ticket_turns={"d1": 3})
    saved["queue"][1].update(pinned=True, place=0, deferred=True)
    saved["queue"][0]["away"] = "maybe"                          # a damaged mark falls off, the singer stays
    f.write_text(json.dumps(saved), encoding="utf-8")
    q = Party.load(f, dict(SONGS), 2, now=lambda: 1060.0)
    assert names(q) == ["Anna", "Ben"] and all(Party.sound(e) for e in q.queue)


def test_a_damaged_queue_entry_is_dropped_and_the_rest_kept(tmp_path):
    f = tmp_path / "state.json"
    p = Party(dict(SONGS), path=f, now=lambda: 1000.0); p.add("Anna", "d1", "s1"); p.add("Ben", "d2", "s2")
    saved = json.loads(f.read_text(encoding="utf-8"))
    saved["queue"] += [{"name": 5}, "junk", {**saved["queue"][0], "id": None}, {**saved["queue"][0], "at": "soon"}]
    saved["now_playing"] = {"name": "half"}
    f.write_text(json.dumps(saved), encoding="utf-8")
    q = Party.load(f, dict(SONGS), 2, now=lambda: 1060.0)
    assert [e["name"] for e in q.queue] == ["Anna", "Ben"] and q.now_playing is None
    assert [e["name"] for e in q.upcoming()] == ["Anna", "Ben"] and q.next()["name"] == "Anna"


def test_save_load_and_new_night(tmp_path):
    f = tmp_path / "state.json"; clock = [1000.0]
    p = Party(dict(SONGS), path=f, now=lambda: clock[0]); p.add("Anna", "d1", "s1"); sing(p); p.add("Ben", "d2", "s1"); p.next()
    q = Party.load(f, dict(SONGS), 2, now=lambda: clock[0] + 60)
    assert q.now_playing["name"] == "Ben" and q.last["name"] == "Anna" and len(q.sung) == 1
    r = Party.load(f, dict(SONGS), 2, now=lambda: clock[0] + 13 * 3600)
    assert r.queue == [] and r.sung == [] and r.last is None and r.now_playing is None


# ---------------------------------------------------------------- API

import json
import secrets
import math
import subprocess
import time
from app import create_app


def complete_fixture(folder):
    """API fixtures represent a published song, including both audio stems and lyrics."""
    (folder / "instrumental.m4a").write_bytes(b"fixture audio")
    (folder / "vocals.m4a").write_bytes(b"fixture audio")
    (folder / "lyrics.json").write_text("[]")


@pytest.fixture
def client(tmp_path):
    (tmp_path / "settings.json").write_text(json.dumps({"pin": "9999", "port": 5000, "min_free_gb": 0}))
    (tmp_path / "static").mkdir()
    for page in ("guest", "admin", "tv", "print", "stage"):
        (tmp_path / "static" / f"{page}.html").write_text(page)
    song = tmp_path / "library" / "a-b"
    song.mkdir(parents=True)
    (song / "song.json").write_text(json.dumps({"artist": "A", "title": "B", "year": 1990, "theme": "pop", "help_vocals": 0.25}))
    complete_fixture(song)
    application = create_app(tmp_path)
    yield application.test_client()
    application.config["shutdown"]()


def ready_shelf(client):
    return [s["slug"] for s in client.get("/api/browse?shelf=ready").json["songs"]]


def test_api_flow(client):
    assert ready_shelf(client) == ["a-b"]
    r = client.post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "a-b"})
    assert r.status_code == 200
    st = client.get("/api/state?device=d1").json
    assert st["queue"][0]["mine"] is True and "device" not in st["queue"][0]
    e = client.post("/api/next", json={}).json["entry"]
    assert client.get("/api/state").json["now_playing"]["title"] == "B"
    assert client.post("/api/admin/skip", json={"id": e["id"]}, headers={"X-Pin": "0000"}).status_code == 403
    assert client.post("/api/admin/skip", json={"id": e["id"]}, headers={"X-Pin": "9999"}).status_code == 200
    assert client.get("/api/state").json["now_playing"] is None


def test_wish_and_library_file_whitelist(client, tmp_path, monkeypatch):
    import app
    monkeypatch.setattr(app, "karaoke_videos", lambda text: ["vid1", "vid2"])
    r = client.post("/api/wish", json={"text": "Abba – Waterloo\nhack", "name": "Anna", "device": "d1"})
    assert r.status_code == 200 and r.json["song"] == {"artist": "Abba", "title": "Waterloo hack"} and r.json["mine"]
    assert client.post("/api/wish", json={"text": "  ", "name": "Anna"}).status_code == 400
    assert client.post("/api/wish", json={"text": "x", "name": " "}).json["error"] == "bad_name"
    assert (tmp_path / "wishes.txt").read_text(encoding="utf-8") == "Abba - Waterloo hack\n"
    assert client.post("/api/next", json={}).json["entry"] is None           # not made yet: the stage waits a little first
    client.post("/api/admin/settings", json={"max_wait_seconds": 0}, headers={"X-Pin": "9999"})
    e = client.post("/api/next", json={}).json["entry"]
    assert e["song_id"] == "" and e["yt"] == ["vid1", "vid2"] and (e["artist"], e["title"]) == ("Abba", "Waterloo hack")
    assert client.get("/library/a-b/song.json").status_code == 200
    assert client.get("/library/a-b/../../settings.json").status_code == 404


def test_the_disk_is_measured_once_in_a_while_not_on_every_pick(client, monkeypatch):
    import app
    walks = []
    monkeypatch.setattr(app, "library_gb", lambda library: walks.append(1) or 1.0)
    client.application.config["storage"](fresh=True)  # the song maker measures, before a song
    for _ in range(3):
        assert client.get("/api/admin/health", headers={"X-Pin": "9999"}).json["storage"]["library_gb"] == 1.0
    assert len(walks) == 1


def test_a_body_too_large_answers_in_json(client):
    r = client.post("/api/queue", data=json.dumps({"name": "x" * 70_000}), content_type="application/json")
    assert r.status_code == 413 and r.json["error"] == "too_large"


def test_only_the_tv_may_load_youtube(client):
    assert "youtube" in client.get("/tv").headers["Content-Security-Policy"]
    for page in ("/", "/admin", "/print", "/api/state"):
        assert "youtube" not in client.get(page).headers["Content-Security-Policy"], page


def test_each_staff_action_leaves_one_log_line(client, capsys):
    pin = {"X-Pin": "9999"}
    client.post("/api/admin/pause", json={"paused": True}, headers={**pin}, environ_base={"REMOTE_ADDR": "10.0.0.9"})
    client.get("/api/admin/health", headers=pin)  # looking is not an action
    assert capsys.readouterr().out.splitlines() == ["Staff action from 10.0.0.9: pause"]


def test_staff_remove_every_song_from_one_phone_at_once(client):
    def pick(name, device, address):
        return client.post("/api/queue", json={"name": name, "device": device, "song_id": "a-b"}, environ_base={"REMOTE_ADDR": address}).json["id"]
    first = pick("P1", "d1", "10.0.0.5")
    for i in range(2, 5):
        pick(f"P{i}", f"d{i}", "10.0.0.5")  # further tickets seen at the same Wi-Fi address
    pick("Real", "d5", "10.0.0.6")
    token = client.post("/api/admin/check", headers={"X-Pin": "9999"}).json["token"]
    staff_view = {e["name"]: e["phone_songs"] for e in client.get("/api/state", headers={"X-Staff": token}).json["queue"]}
    assert staff_view == {"P1": 4, "P2": 4, "P3": 4, "P4": 4, "Real": 1}
    assert "phone_songs" not in client.get("/api/state").json["queue"][0]  # guests don't learn who shares a phone
    assert client.post("/api/admin/remove", json={"id": first, "phone": True}, headers={"X-Staff": token}).status_code == 200
    assert [e["name"] for e in client.get("/api/state").json["queue"]] == ["Real"]


def test_a_song_not_in_the_list_is_chosen_by_artist_and_title(pub, client, monkeypatch):
    import app
    party, asked = client.application.config["party"], []
    found = {"songs": [{"artist": "Nimo", "title": "Leck Sibbi"}, {"artist": "A", "title": "B"}, {"artist": "The Cranberries", "title": "Zombie"}],
             "videos": [{"title": "Haftbefehl - Glänzen", "by": "Sing King", "yt": ["v7", "v8"]}]}
    monkeypatch.setattr(app, "offers", lambda text, songs: asked.append((text, songs)) or found)
    party.can_make = True
    got = client.get("/api/find?q=leck – sibbi").json
    assert asked == [("leck - sibbi", True)]                                 # with a song maker: songs it can make too
    assert [(s["artist"], s["title"], s["status"], s.get("id")) for s in got["songs"]] == [
        ("Nimo", "Leck Sibbi", "make", None), ("A", "B", "ready", "k1"), ("The Cranberries", "Zombie", "make", "k2")]  # ours: as in the list
    assert got["videos"] == [{"title": "Haftbefehl - Glänzen", "by": "Sing King", "yt": "v7"}]
    wish = lambda name, **kw: client.post("/api/wish", json={"name": name, "device": name, **kw}).json
    e = wish("Anna", text="leck - sibbi", yt="v7")                          # the video she chose: it and its twins, nothing else
    assert e["status"] == "video" and e["song"] == {"artist": "", "title": "Haftbefehl - Glänzen"}
    assert party.queue[-1]["yt"] == ["v7", "v8"] and asked == asked[:1]      # answered from the first look
    assert wish("Anna", text="leck - sibbi", yt="v7")["error"] == "duplicate"
    for yt in ("v8", "dQw4w9WgXcQ", ["v7"], {"a": 1}):                       # a phone can't put just any video on the TV
        assert wish("Ben", text="leck - sibbi", yt=yt)["error"] == "no_video"
    e = wish("Ben", text="Nimo - Leck Sibbi")                               # a song he chose: the maker's, artist and title apart
    assert e["status"] == "waiting" and e["song"] == {"artist": "Nimo", "title": "Leck Sibbi"}
    assert (pub / "wishes.txt").read_text(encoding="utf-8") == "Nimo - Leck Sibbi\n"  # the maker never hears of the video
    assert client.post("/api/admin/add", json={"name": "Cara", "wish": "leck - sibbi", "yt": "v7"}, headers=PIN).json["status"] == "video"


def test_looking_for_a_song_says_when_there_is_none_or_nobody_could_be_asked(pub, client, monkeypatch):
    import app
    monkeypatch.setattr(app, "offers", lambda text, songs: {} if text == "none" else None)
    client.application.config["party"].can_make = False
    assert client.get("/api/find?q=none").json == {"songs": [], "videos": []}
    r = client.get("/api/find?q=down")
    assert r.status_code == 503 and r.json["error"] == "offline"
    assert client.get("/api/find?q=+").json == {"songs": [], "videos": []}   # nothing typed: nobody is asked


def test_looking_for_a_song_keeps_what_the_venue_hides(pub, client, monkeypatch):
    import app
    (pub / "library" / "karafuncatalog.csv").write_text(
        "Id;Title;Artist;Year;Duo;Explicit;Date Added;Styles;Languages\n1;B;A;1990;0;0;x;Pop;English\n"
        "2;069;Haftbefehl;2014;0;1;x;Rap;German\n", encoding="utf-8")
    web = app.create_app(pub)
    try:
        c = web.test_client()
        monkeypatch.setattr(app, "offers", lambda text, songs: {
            "songs": [{"artist": "Haftbefehl", "title": "069"}],
            "videos": [{"title": "Haftbefehl - 069", "by": "x", "yt": ["v1"]}, {"title": "069 - Haftbefehl", "by": "x", "yt": ["v2"]}]})
        c.post("/api/admin/settings", json={"hide_explicit": True}, headers=PIN)
        assert c.get("/api/find?q=069").json == {"songs": [], "videos": []}
        assert c.post("/api/wish", json={"name": "Dan", "device": "d", "text": "069", "yt": "v2"}).json["error"] == "unknown_song"
        c.post("/api/admin/settings", json={"hide_explicit": False}, headers=PIN)
        assert [len(v) for v in c.get("/api/find?q=069").json.values()] == [1, 2]
    finally:
        web.config["shutdown"]()


def test_names_need_a_letter_or_digit_and_wishes_lose_invisible_characters(client, tmp_path, monkeypatch):
    import app
    monkeypatch.setattr(app, "karaoke_videos", lambda text: ["vid1"])
    for name in ("...", "🎤🎤", "- -", "​​"):
        assert client.post("/api/queue", json={"name": name, "device": "d1", "song_id": "a-b"}).json["error"] == "bad_name"
    assert client.post("/api/queue", json={"name": "Zoë 🎤", "device": "d1", "song_id": "a-b"}).status_code == 200
    r = client.post("/api/wish", json={"text": "Ab​ba - Water‮loo", "name": "Ben", "device": "d2"})
    assert r.json["song"] == {"artist": "Abba", "title": "Waterloo"}
    assert (tmp_path / "wishes.txt").read_text(encoding="utf-8") == "Abba - Waterloo\n"


def test_wishes_txt_keeps_accepted_wishes_once_whatever_the_case(client, tmp_path, monkeypatch):
    import app
    monkeypatch.setattr(app, "karaoke_videos", lambda text: [] if "Nowhere" in text else ["v1"])
    assert client.post("/api/wish", json={"text": "Nowhere - Song", "name": "Anna", "device": "d1"}).json["error"] == "no_video"
    assert client.post("/api/wish", json={"text": "Abba - Waterloo", "name": "Anna", "device": "d1"}).status_code == 200
    assert client.post("/api/wish", json={"text": "ABBA - WATERLOO", "name": "Ben", "device": "d2"}).status_code == 200
    assert (tmp_path / "wishes.txt").read_text(encoding="utf-8") == "Abba - Waterloo\n"


def test_songs_made_while_running_show_up(client, tmp_path):
    assert ready_shelf(client) == ["a-b"]
    (tmp_path / "library" / "c-d").mkdir()
    (tmp_path / "library" / "c-d" / "song.json").write_text(json.dumps({"artist": "C", "title": "D"}))
    complete_fixture(tmp_path / "library" / "c-d")
    assert ready_shelf(client) == ["a-b", "c-d"]
    assert client.get("/api/search?q=d").json["songs"][0]["status"] == "ready"
    assert client.post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "c-d"}).status_code == 200


@pytest.fixture
def pub(tmp_path, monkeypatch):
    """The client with a song list: A - B is made, the others aren't."""
    (tmp_path / "library").mkdir(exist_ok=True)
    (tmp_path / "library" / "karafuncatalog.csv").write_text(
        "Id;Title;Artist;Year;Duo;Explicit;Date Added;Styles;Languages\n1;B;A;1990;0;0;x;Pop;English\n"
        "2;Zombie;The Cranberries;1994;0;0;x;Rock;English\n3;No Lyrics;Nobody;2000;0;0;x;Pop;English\n", encoding="utf-8")
    import app
    lyrics = {"Zombie": True, "No Lyrics": False}
    monkeypatch.setattr(app, "has_synced_lyrics", lambda artist, title: lyrics.get(title))
    monkeypatch.setattr(app, "karaoke_videos", lambda text: ["v1"])
    return tmp_path


def test_guests_pick_from_the_whole_list(pub, client):
    pick = lambda name, cid, **kw: client.post("/api/queue", json={"name": name, "device": name, "catalog_id": cid, **kw})
    client.application.config["party"].can_make = True                      # a PC with the song maker
    assert pick("Anna", "k1").json["song_id"] == "a-b"                      # made already: plays from the library
    r = pick("Ben", "k2")                                                   # not made: checked, queued, made in time
    assert r.status_code == 200 and r.json["status"] == "waiting" and r.json["song"]["title"] == "Zombie"
    assert pick("Cara", "k3").json["error"] == "no_lyrics"                  # no timed lyrics anywhere
    assert pick("Cara", "k3", video=True).json["status"] == "video"         # ...but the karaoke video will do
    assert client.get("/api/search?q=no lyrics").json["songs"][0]["status"] == "video"
    assert pick("Dan", "nope").json["error"] == "unknown_song"
    import app
    app.has_synced_lyrics = lambda artist, title: None                      # monkeypatch undoes this after the test
    assert pick("Dan", "k2").status_code == 200  # the successful lyric check is cached for ten minutes
    st = client.get("/api/state").json
    assert [(e["name"], e["status"]) for e in st["queue"]] == [("Anna", "ready"), ("Ben", "waiting"), ("Cara", "video"), ("Dan", "waiting")]
    assert json.loads((pub / "history.json").read_text(encoding="utf-8")).keys() == {"k1", "k2", "k3"}
    assert [s["title"] for s in client.get("/api/browse?shelf=here").json["songs"]] == ["Zombie", "B", "No Lyrics"]


def test_staff_add_a_singer_without_a_phone(pub, client):
    client.application.config["party"].can_make = True
    add = lambda **kw: client.post("/api/admin/add", json=kw, headers=PIN)
    assert client.post("/api/admin/add", json={"name": "Anna", "song_id": "a-b"}).status_code == 403  # staff only
    for _ in range(2):  # Anna's phone has picked her two songs
        client.post("/api/queue", json={"name": "Anna", "device": "d1", "catalog_id": "k2" if _ else "k1"})
    assert add(name="Anna", catalog_id="k3", video=True).json["status"] == "video"  # staff go past a phone's limit
    assert add(name="Anna", song_id="a-b").json["error"] == "duplicate"           # but not the same song twice
    assert add(name="Ben", catalog_id="k3").json["error"] == "no_lyrics"          # the same checks as a guest's pick
    assert add(name="Ben", wish="Queen - Somebody to Love").json["song"] == {"artist": "Queen", "title": "Somebody to Love"}
    assert add(name="Cara", song_id="nope").json["error"] == "unknown_song"
    client.post("/api/admin/event", json={"action": "close"}, headers=PIN)
    assert add(name="Cara", song_id="a-b").status_code == 200  # requests closed for phones, not for staff
    token = client.post("/api/admin/check", headers=PIN).json["token"]
    queue = client.get("/api/state", headers={"X-Staff": token}).json["queue"]
    assert sorted((e["name"], e["phone_songs"]) for e in queue) == [("Anna", 1), ("Anna", 2), ("Anna", 2), ("Ben", 1), ("Cara", 1)]
    assert sum(e["mine"] for e in client.get("/api/state?device=d1").json["queue"]) == 2  # each added singer is their own "phone"
    import app
    lock, held = client.application.config["lock"], []
    app.karaoke_videos = lambda text: held.append(lock._is_owned()) or ["v2"]  # the pub fixture puts it back
    assert add(name="Dan", wish="Nobody - New Song").status_code == 200 and held == [False]  # the TV isn't held up


def test_without_a_song_maker_a_pick_needs_a_video_first(pub, client, monkeypatch):
    import app
    monkeypatch.setattr(app, "karaoke_videos", lambda text: [])  # it would never play: say so now, not never
    assert client.post("/api/queue", json={"name": "Ben", "device": "d2", "catalog_id": "k2"}).json["error"] == "no_video"
    assert client.post("/api/wish", json={"text": "X - Y", "name": "Cara", "device": "d3"}).json["error"] == "no_video"
    assert client.get("/api/state").json["queue"] == []


def test_staff_song_care(pub, client):
    client.application.config["party"].can_make = True
    lib = pub / "library"
    (lib / "c-d").mkdir()
    (lib / "c-d" / "song.json").write_text(json.dumps({"artist": "C", "title": "D", "sync": {"v": 2, "aligned": 0.9}}))
    complete_fixture(lib / "c-d")
    client.post("/api/queue", json={"name": "Cara", "device": "d3", "catalog_id": "k3", "video": True})
    get = lambda: client.get("/api/admin/songs", headers=PIN).json
    assert client.get("/api/admin/songs").status_code == 403
    songs = get()
    assert [s["slug"] for s in songs["weak"]] == ["a-b"]                   # never re-timed: the timing may be guessed
    assert [(s["id"], s["why"]) for s in songs["failed"]] == [("k3", "no_lyrics")]
    assert songs["disk_gb"] >= 0 and songs["next"] == []
    client.application.config["party"].can_make = True                   # a PC with a song maker
    assert client.post("/api/admin/retime", json={"slug": "a-b"}, headers=PIN).status_code == 200
    assert get()["next"] == ["Re-time: A - B"]
    assert client.post("/api/admin/retime", json={"slug": "../x"}, headers=PIN).json["error"] == "not_found"
    assert client.post("/api/admin/retry", json={"id": "k3"}, headers=PIN).status_code == 200
    assert get()["failed"] == []
    assert client.post("/api/admin/delete_song", json={"slug": "c-d"}, headers=PIN).status_code == 200
    assert not (lib / "c-d").exists() and ready_shelf(client) == ["a-b"]
    assert client.post("/api/admin/delete_song", json={"slug": "karafuncatalog.csv"}, headers=PIN).json["error"] == "not_found"
    for bad in ("../a-b", "..", ["c-d"], {"x": 1}):  # a path or not a string: never a folder to delete
        assert client.post("/api/admin/delete_song", json={"slug": bad}, headers=PIN).json["error"] == "not_found"


def test_same_song_twice_even_after_it_was_made():
    p = mk()
    p.add("Anna", "d1", "", wish="X - Y")
    p.songs["x-y"] = {}
    p.made("X - Y", "x-y")
    with pytest.raises(QueueError, match="duplicate"):
        p.add("Anna", "d1", "x-y")


def test_refused_wishes_answer_before_the_slow_search(client, tmp_path, monkeypatch):
    import app
    def no_search(text):
        raise AssertionError("searched YouTube for a wish that was refused anyway")
    client.post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "a-b"})
    client.post("/api/admin/settings", json={"songs_per_singer": 1}, headers=PIN)
    monkeypatch.setattr(app, "karaoke_videos", no_search)
    assert client.post("/api/wish", json={"text": "X - Y", "name": "Anna", "device": "d1"}).json["error"] == "limit"
    assert not (tmp_path / "wishes.txt").exists()


FAKE_MAKER = r'''
import json, pathlib, re, sys
for line in sys.stdin:
    t = line.strip()
    with open("received.txt", "a") as f:
        f.write(t + "\n")
    if t.startswith("Good"):
        slug = re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")
        (pathlib.Path("library") / slug).mkdir(parents=True, exist_ok=True)
        (pathlib.Path("library") / slug / "song.json").write_text(json.dumps({"artist": "Good", "title": "Song"}))
        (pathlib.Path("library") / slug / "lyrics.json").write_text("[]")
        for stem in ("instrumental.m4a", "vocals.m4a"):
            (pathlib.Path("library") / slug / stem).write_bytes(b"fixture audio")
        print("STAGE separate 40", flush=True)
        print("SLUG " + slug, flush=True)
    elif t.startswith("Flaky"):
        print("FAIL error ConnectionError: LRCLIB not answering", flush=True)
    elif t.startswith("Slow"):  # a long background song
        import time
        time.sleep(20)
        print("FAIL no synced lyrics on LRCLIB", flush=True)
    else:
        print("FAIL no synced lyrics on LRCLIB", flush=True)
'''


def test_song_maker_retries_blips_and_gives_up_on_hopeless_songs(tmp_path, monkeypatch):
    import subprocess, sys, time as clock
    import app
    (tmp_path / "settings.json").write_text(json.dumps({"pin": "9999", "auto_download": False}))
    (tmp_path / "make_songs.py").write_text(FAKE_MAKER)
    maker = tmp_path / app.MAKER_PY  # where this OS's song maker lives; it stands in, the real interpreter runs it
    maker.parent.mkdir(parents=True)
    maker.write_text("")
    real = subprocess.Popen
    monkeypatch.setattr(app.subprocess, "Popen", lambda args, **kw: real(  # only the song maker's launch is redirected
        [sys.executable, *args[1:]] if str(args[0]) == str(maker) else args, **kw))
    monkeypatch.setattr(app, "karaoke_videos", lambda text: [])
    c = app.create_app(tmp_path).test_client()
    for name, wish in (("Anna", "Good - Song"), ("Ben", "Flaky - Song"), ("Cara", "NoLyrics - Song")):
        assert c.post("/api/wish", json={"text": wish, "name": name, "device": name}).status_code == 200
    deadline = clock.time() + 20
    while clock.time() < deadline:
        q = c.get("/api/state").json["queue"]
        if [e["name"] for e in q] == ["Anna"] and q[0]["status"] == "ready":
            break
        clock.sleep(0.2)
    assert [(e["name"], e["status"]) for e in q] == [("Anna", "ready")]   # Ben and Cara had no video to fall back on
    sent = (tmp_path / "received.txt").read_text().split("\n")
    assert sent.count("Flaky - Song") == 2                                 # a network blip gets one more try
    assert sent.count("NoLyrics - Song") == 1                              # no lyrics won't change tonight
    assert c.post("/api/wish", json={"text": "NoLyrics - Song", "name": "Cara", "device": "Cara"}).json["error"] == "no_video"


def test_a_guest_pick_interrupts_a_background_song(tmp_path, monkeypatch):
    import subprocess, sys, time as clock
    import app
    (tmp_path / "settings.json").write_text(json.dumps({"pin": "9999", "auto_download": True}))
    (tmp_path / "library").mkdir()
    (tmp_path / "library" / "karafuncatalog.csv").write_text(
        "Id;Title;Artist;Year;Duo;Explicit;Date Added;Styles;Languages\n1;Song;Slow;2000;0;0;x;Pop;English\n", encoding="utf-8")
    (tmp_path / "make_songs.py").write_text(FAKE_MAKER)
    maker = tmp_path / app.MAKER_PY  # where this OS's song maker lives; it stands in, the real interpreter runs it
    maker.parent.mkdir(parents=True)
    maker.write_text("")
    real = subprocess.Popen
    monkeypatch.setattr(app.subprocess, "Popen", lambda args, **kw: real(  # only the song maker's launch is redirected
        [sys.executable, *args[1:]] if str(args[0]) == str(maker) else args, **kw))
    monkeypatch.setattr(app, "karaoke_videos", lambda text: [])
    c = app.create_app(tmp_path).test_client()
    wait = lambda done, secs: next((True for _ in range(int(secs * 5)) if done() or clock.sleep(0.2)), done())
    assert wait(lambda: c.get("/api/state").json["maker"].get("wish") == "Slow - Song", 10)  # idle: a background song
    clock.sleep(0.5)
    t0 = clock.time()
    c.post("/api/wish", json={"text": "Good - Song", "name": "Anna", "device": "a"})
    assert wait(lambda: c.get("/api/state").json["queue"][0]["status"] == "ready", 15)
    assert clock.time() - t0 < 10                                           # not 20 s behind the background song


def test_the_maker_works_in_singing_order(pub):
    from app import next_to_make
    p = mk()
    anna = p.add("Anna", "d1", "", wish="X - Y")
    ben = p.add("Ben", "d2", "", wish="Z - W")
    p.add("Cara", "d3", "", wish="V - V", yt=["v"], video=True)             # videos aren't made
    p.pin(ben["id"])                                                        # staff put Ben first
    assert next_to_make(p)["wish"] == "Z - W"
    assert next_to_make(p, skip={"Z - W"})["wish"] == "X - Y"
    p.defer(ben["id"])                                                      # away: after everyone who is here
    assert next_to_make(p) is anna and next_to_make(p, skip={"X - Y"}) is ben


def test_queue_errors_have_codes(client):
    ok = {"name": "Anna", "device": "d1", "song_id": "a-b"}
    e = client.post("/api/queue", json=ok).json
    r = client.post("/api/queue", json=ok)
    assert r.status_code == 400 and r.json["error"] == "duplicate"
    assert client.delete(f"/api/queue/{e['id']}?device=d2").status_code == 403
    assert client.delete(f"/api/queue/{e['id']}?device=d1").status_code == 200


def test_help_vocals_saved_to_playing_song(client, tmp_path):
    client.post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "a-b"})
    client.post("/api/next", json={})
    assert client.post("/api/admin/help_vocals", json={"level": 0.6}, headers={"X-Pin": "9999"}).status_code == 200
    assert client.get("/api/state").json["help_vocals"] == 0.6
    assert json.loads((tmp_path / "library" / "a-b" / "song.json").read_text())["help_vocals"] == 0.6


PIN = {"X-Pin": "9999"}


def test_staff_screen_settings_are_checked_saved_and_shown(client, tmp_path):
    assert client.get("/api/state").json["display"]["layout"] == "auto"
    ok = {"display": {"layout": "scroll", "size": "XL", "screen_delay_ms": 120}, "songs_per_singer": 3}
    assert client.post("/api/admin/settings", json=ok).status_code == 403          # no PIN
    assert client.post("/api/admin/settings", json=ok, headers=PIN).status_code == 200
    st = client.get("/api/state").json
    assert st["display"]["layout"] == "scroll" and st["display"]["highlight"] == "auto" and st["songs_per_singer"] == 3
    saved = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))
    assert saved["display"]["screen_delay_ms"] == 120 and saved["pin"] == "9999"
    for bad in ({"display": {"layout": "sideways"}}, {"pin": "0000"}, {"display": {"screen_delay_ms": True}},
                {"songs_per_singer": 99}, {"display": {"evil": 1}}, ["not", "a", "dict"]):
        assert client.post("/api/admin/settings", json=bad, headers=PIN).json["error"] == ("bad_request" if isinstance(bad, list) else "bad_setting")
    assert client.get("/api/state").json["display"]["layout"] == "scroll"       # a refused change leaves everything as it was


def test_the_tv_movement_is_full_calm_or_still(client):
    assert client.get("/api/state").json["display"]["motion"] == "full"
    for value in ("calm", "still", "full"):
        assert client.post("/api/admin/settings", json={"display": {"motion": value}}, headers=PIN).status_code == 200
        assert client.get("/api/state").json["display"]["motion"] == value
    for bad in ("fast", "", None, 1, True):
        assert client.post("/api/admin/settings", json={"display": {"motion": bad}}, headers=PIN).json["error"] == "bad_setting"
    assert client.get("/api/state").json["display"]["motion"] == "full"


def test_lyrics_nudge_is_kept_for_the_song(client, tmp_path):
    assert client.post("/api/admin/nudge", json={"delta": 0.1}, headers=PIN).status_code == 400  # nothing playing
    client.post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "a-b"})
    client.post("/api/next", json={})
    client.post("/api/admin/nudge", json={"delta": 0.1}, headers=PIN)
    assert client.post("/api/admin/nudge", json={"delta": 0.1}, headers=PIN).json["nudge"] == 0.2
    assert client.get("/api/state").json["nudge"] == 0.2
    assert json.loads((tmp_path / "library" / "a-b" / "song.json").read_text(encoding="utf-8"))["sync"] == {"nudge": 0.2}
    assert client.post("/api/admin/nudge", json={"reset": True}, headers=PIN).json["nudge"] == 0  # "as made" in one tap
    client.post("/api/admin/synctest", json={"on": True}, headers=PIN)
    assert client.get("/api/state").json["synctest"] is True


def test_a_forgotten_sync_test_switches_itself_off(client, monkeypatch):
    import app
    client.post("/api/admin/synctest", json={"on": True}, headers=PIN)
    real = app.time.monotonic
    monkeypatch.setattr(app.time, "monotonic", lambda: real() + 299)
    assert client.get("/api/state").json["synctest"] is True
    monkeypatch.setattr(app.time, "monotonic", lambda: real() + 301)  # five minutes of clicks: staff walked away
    assert client.get("/api/state").json["synctest"] is False


def test_staff_sliders_on_a_youtube_wish_dont_crash(client, monkeypatch):
    import app
    monkeypatch.setattr(app, "karaoke_videos", lambda text: ["vid1"])
    client.post("/api/wish", json={"text": "Abba - Waterloo", "name": "Anna", "device": "d1"})
    client.post("/api/next", json={})
    assert client.post("/api/admin/help_vocals", json={"level": 0.5}, headers=PIN).status_code == 200


def test_now_playing_marks_my_song(client):
    client.post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "a-b"})
    client.post("/api/next", json={})
    assert client.get("/api/state?device=d1").json["now_playing"]["mine"] is True
    assert client.get("/api/state?device=d2").json["now_playing"]["mine"] is False


def test_settings_with_byte_order_mark_load(tmp_path):
    # Notepad and PowerShell may save settings.json with a UTF-8 BOM
    (tmp_path / "settings.json").write_bytes(b'\xef\xbb\xbf{"pin": "4321"}')
    (tmp_path / "static").mkdir()
    assert create_app(tmp_path).config["settings"]["pin"] == "4321"


# ---------------------------------------------------------------- final review fixes

from app import bind_exclusive


def test_second_server_on_same_port_is_refused():
    import socket
    first = bind_exclusive(0)  # 0 = any free port
    port = first.getsockname()[1]
    second = socket.socket()
    second.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)  # what waitress does on its own bind
    try:
        with pytest.raises(OSError):
            second.bind(("127.0.0.1", port))  # same private listener address as the first server
    finally:
        second.close(); first.close()


def test_tv_endpoints_only_from_the_laptop(client):
    client.post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "a-b"})
    guest = {"REMOTE_ADDR": "10.0.0.5"}
    assert client.post("/api/next", json={}, environ_base=guest).status_code == 403
    e = client.post("/api/next", json={}).json["entry"]
    assert client.post("/api/done", json={"id": e["id"]}, environ_base=guest).status_code == 403
    assert client.get("/api/state").json["now_playing"]["id"] == e["id"]


def test_a_second_tv_screen_cannot_take_the_queue_over(client, monkeypatch):
    import time
    client.post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "a-b"})
    laptop, pc = {"X-Player": "laptop"}, {"X-Player": "pc"}
    e = client.post("/api/next", json={}, headers=laptop).json["entry"]
    r = client.post("/api/next", json={}, headers=pc)
    assert r.status_code == 403 and r.json["error"] == "other_player"
    assert client.get("/api/admin/health", headers={"X-Pin": "9999"}).json["tv"]["connected"] is True
    later = time.time() + 16  # the laptop rebooted: gone 15 s, then the other screen plays the same singer
    monkeypatch.setattr(time, "time", lambda: later)
    assert client.get("/api/admin/health", headers={"X-Pin": "9999"}).json["tv"]["connected"] is False
    assert client.post("/api/next", json={}, headers=pc).json["entry"]["id"] == e["id"]
    assert client.post("/api/done", json={"id": e["id"]}, headers=laptop).json["error"] == "other_player"


def test_failed_backup_leaves_no_half_zip(tmp_path, monkeypatch):
    import zipfile
    from operations import backup
    (tmp_path / "settings.json").write_text("{}")
    monkeypatch.setattr(zipfile.ZipFile, "write", lambda *a, **k: (_ for _ in ()).throw(OSError("disk full")))
    with pytest.raises(OSError):
        backup(tmp_path)
    assert list((tmp_path / "backups").iterdir()) == []


def test_tv_opened_at_the_laptops_own_network_address_works(client, monkeypatch):
    import app
    monkeypatch.setattr(app, "lan_ip", lambda: "192.168.178.40")    # the address printed under the QR code on the TV
    client.post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "a-b"})
    assert client.post("/api/next", json={}, environ_base={"REMOTE_ADDR": "192.168.178.77"}).status_code == 403  # a phone
    assert client.post("/api/next", json={}, environ_base={"REMOTE_ADDR": "192.168.178.40"}).json["entry"]["name"] == "Anna"


def test_pin_locks_out_after_five_wrong_guesses(client):
    guest = {"REMOTE_ADDR": "10.0.0.9"}
    for _ in range(5):
        assert client.post("/api/admin/check", headers={"X-Pin": "0000"}, environ_base=guest).status_code == 403
    r = client.post("/api/admin/check", headers={"X-Pin": "9999"}, environ_base=guest)
    assert r.status_code == 429  # even the right PIN waits out the lockout
    assert client.post("/api/admin/check", headers={"X-Pin": "9999"}).status_code == 200  # other devices unaffected


def test_internet_link_address_is_read_from_cloudflared():
    from app import tunnel_address
    assert tunnel_address("2026-10-28T19:50:01Z INF |  https://bold-river-tests-1234.trycloudflare.com  |") == \
        "https://bold-river-tests-1234.trycloudflare.com"
    assert tunnel_address("2026-10-28T19:50:01Z INF Starting tunnel") is None


def internet(phone):
    """How a phone's request looks after Cloudflare's tunnel: it arrives from this laptop, Cloudflare names the phone."""
    return {"environ_base": {"REMOTE_ADDR": "127.0.0.1"}, "headers": {"Cf-Connecting-Ip": phone, "Cf-Ray": "8f00-FRA"}}


def test_phones_on_the_internet_link_cant_act_as_the_tv(client):
    client.post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "a-b"})
    assert client.post("/api/next", json={}, **internet("203.0.113.5")).status_code == 403
    assert client.get("/api/state", **internet("203.0.113.5")).status_code == 200   # guests still see everything
    assert client.post("/api/next", json={}).json["entry"]["name"] == "Anna"                 # the TV on the laptop itself


def test_wrong_pins_over_the_internet_lock_out_that_phone_only(client):
    for _ in range(5):
        r = client.post("/api/admin/check", **{**internet("203.0.113.5"), "headers": {**internet("203.0.113.5")["headers"], "X-Pin": "0000"}})
        assert r.status_code == 403
    staff = internet("198.51.100.7")
    assert client.post("/api/admin/check", environ_base=staff["environ_base"], headers={**staff["headers"], "X-Pin": "9999"}).status_code == 200


def test_the_default_pin_is_refused_over_the_internet(tmp_path):
    (tmp_path / "settings.json").write_text(json.dumps({"port": 5000}))           # PIN still 1234
    c = create_app(tmp_path).test_client()
    phone = internet("203.0.113.5")
    r = c.post("/api/admin/check", environ_base=phone["environ_base"], headers={**phone["headers"], "X-Pin": "1234"})
    assert r.status_code == 409 and r.json["error"] == "pin_too_easy"
    assert c.post("/api/admin/check", headers={"X-Pin": "1234"}).status_code == 200  # on the pub's own network: fine


def test_save_survives_a_briefly_locked_state_file(tmp_path, monkeypatch):
    from pathlib import Path as P
    real, calls = P.replace, []
    def flaky(self, target):
        calls.append(1)
        if len(calls) < 3:
            raise PermissionError("locked by antivirus")
        return real(self, target)
    monkeypatch.setattr(P, "replace", flaky)
    p = Party(dict(SONGS), path=tmp_path / "state.json", now=lambda: 1.0)
    p.add("Anna", "d1", "s1")
    assert (tmp_path / "state.json").exists() and len(p.queue) == 1


# ---------------------------------------------------------------- public release hardening

def test_a_faked_cloudflare_header_on_the_wifi_doesnt_dodge_the_lockout(client):
    phone = {"REMOTE_ADDR": "10.0.0.9"}  # on the venue's Wi-Fi, claiming a new internet address with every guess
    for i in range(5):
        client.post("/api/admin/check", headers={"X-Pin": "0000", "Cf-Connecting-Ip": f"203.0.113.{i}"}, environ_base=phone)
    r = client.post("/api/admin/check", headers={"X-Pin": "9999", "Cf-Connecting-Ip": "203.0.113.99"}, environ_base=phone)
    assert r.status_code == 429


def test_many_wrong_pins_over_the_internet_close_it_for_everyone(client):
    for i in range(30):  # one attacker with many addresses, one guess each
        phone = internet(f"203.0.113.{i}")
        client.post("/api/admin/check", environ_base=phone["environ_base"], headers={**phone["headers"], "X-Pin": "0000"})
    staff = internet("198.51.100.7")
    assert client.post("/api/admin/check", environ_base=staff["environ_base"], headers={**staff["headers"], "X-Pin": "9999"}).status_code == 429
    assert client.post("/api/admin/check", headers={"X-Pin": "9999"}).status_code == 200  # the laptop still gets in


def test_a_staff_phone_unlocked_tonight_rides_out_a_lockout(client):
    staff = internet("198.51.100.7")
    token = client.post("/api/admin/check", environ_base=staff["environ_base"], headers={**staff["headers"], "X-Pin": "9999"}).json["token"]
    for i in range(30):  # a prankster with the TV's QR code guesses PINs
        phone = internet(f"203.0.113.{i}")
        client.post("/api/admin/check", environ_base=phone["environ_base"], headers={**phone["headers"], "X-Pin": "0000"})
    as_staff = {"environ_base": staff["environ_base"], "headers": {**staff["headers"], "X-Staff": token}}
    assert client.post("/api/admin/pause", json={"paused": True}, **as_staff).status_code == 200
    assert client.post("/api/admin/pause", json={"paused": False}, headers={"X-Staff": "x" * 43}).status_code == 403


def test_the_pc_only_listener_answers_only_to_local_names(client):
    rebound = {"Host": "evil.example:5000"}  # a website pointing its name at this PC (DNS rebinding)
    assert client.get("/api/state", headers=rebound).status_code == 403
    assert client.get("/admin", headers=rebound).status_code == 403
    assert client.get("/api/state", headers={"Host": "192.168.1.20:5000"}).status_code == 200
    assert client.get("/api/state", headers=rebound, environ_base={"karaoke.public": True}).status_code == 200  # guests: any name
    phone = internet("203.0.113.5")  # cloudflared passes the internet address's name along
    assert client.get("/api/state", environ_base=phone["environ_base"], headers={**phone["headers"], **rebound}).status_code == 200


def test_many_wrong_pins_on_the_wifi_close_pin_entry_for_phones_but_not_the_pc(client, capsys):
    for i in range(60):  # one guess each from many addresses on the venue's Wi-Fi
        client.post("/api/admin/check", headers={"X-Pin": "0000"}, environ_base={"REMOTE_ADDR": f"10.0.1.{i}"})
    assert capsys.readouterr().out.count("Wrong staff PIN") == 60
    assert client.post("/api/admin/check", headers={"X-Pin": "9999"}, environ_base={"REMOTE_ADDR": "10.0.0.7"}).status_code == 429
    assert client.post("/api/admin/check", headers={"X-Pin": "9999"}).status_code == 200  # the PC itself
    phone = internet("203.0.113.5")  # the owner at home: the Wi-Fi's lockout closes only the Wi-Fi
    assert client.post("/api/admin/check", environ_base=phone["environ_base"], headers={**phone["headers"], "X-Pin": "9999"}).status_code == 200


def test_a_staff_token_only_works_the_way_it_was_issued(client):
    wifi = {"REMOTE_ADDR": "10.0.0.9"}
    token = client.post("/api/admin/check", headers={"X-Pin": "9999"}, environ_base=wifi).json["token"]
    pause = lambda **kw: client.post("/api/admin/pause", json={"paused": False}, **kw).status_code
    assert pause(headers={"X-Staff": token}, environ_base=wifi) == 200
    assert pause(headers={"X-Staff": token}, environ_base={"REMOTE_ADDR": "10.0.0.66"}) == 403  # copied off the Wi-Fi
    phone = internet("203.0.113.5")
    assert pause(environ_base=phone["environ_base"], headers={**phone["headers"], "X-Staff": token}) == 403
    online = client.post("/api/admin/check", environ_base=phone["environ_base"], headers={**phone["headers"], "X-Pin": "9999"}).json["token"]
    other = internet("198.51.100.7")  # a phone moving between mobile masts keeps its token
    assert pause(environ_base=other["environ_base"], headers={**other["headers"], "X-Staff": online}) == 200
    assert pause(headers={"X-Staff": online}, environ_base=wifi) == 403


def test_a_pin_with_odd_characters_is_just_wrong(client):
    assert client.post("/api/admin/check", headers={"X-Pin": "ü"}).status_code == 403


def test_guests_cant_send_commands_to_the_song_maker(client):
    assert client.post("/api/wish", json={"name": "Anna", "device": "d1", "text": "RETIME a-b"}).status_code == 400


def test_a_wish_is_remembered_once(client, tmp_path, monkeypatch):
    import app
    monkeypatch.setattr(app, "karaoke_videos", lambda text: ["v1"])
    for name in ("Anna", "Ben"):
        client.post("/api/wish", json={"name": name, "device": name, "text": "Nobody - Unknown Song"})
    assert (tmp_path / "wishes.txt").read_text(encoding="utf-8").splitlines() == ["Nobody - Unknown Song"]


def test_the_wifi_password_stays_off_the_internet(tmp_path):
    (tmp_path / "settings.json").write_text(json.dumps({"pin": "9999", "wifi_name": "Bar", "wifi_password": "secret"}))
    c = create_app(tmp_path).test_client()
    assert c.get("/api/state").json["wifi"] == {"name": "Bar", "password": "secret", "has_password": True}  # the TV and cards
    assert c.get("/api/state", **internet("203.0.113.5")).json["wifi"]["password"] == ""


def test_tv_endpoints_need_json_and_the_laptops_address(client):
    client.post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "a-b"})
    assert client.post("/api/next").status_code == 403  # a plain form post, which any website can send
    assert client.post("/api/next", json={}, base_url="http://evil.example:5000").status_code == 403  # DNS rebinding
    assert client.post("/api/next", json={}, base_url="http://127.0.0.1:5000").json["entry"]["name"] == "Anna"


def test_the_tv_is_only_opened_by_address():
    from app import local_host
    assert all(map(local_host, ["localhost:5000", "localhost", "127.0.0.1:5000", "192.168.1.20:5000", "[::1]:5000"]))
    assert not any(map(local_host, ["evil.example:5000", "localhost.evil.example", ""]))


def test_first_start_writes_settings_with_a_random_pin(tmp_path):
    import re
    s = create_app(tmp_path).config["settings"]
    assert re.fullmatch(r"\d{6}", s["pin"])
    assert json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))["pin"] == s["pin"]


def test_the_queue_has_a_ceiling():
    from app import MAX_QUEUE
    p = Party(dict(SONGS), songs_per_singer=1)
    for i in range(MAX_QUEUE):
        p.add(f"Singer {i}", f"phone {i}", "s1")
    with pytest.raises(QueueError, match="full"):
        p.add("One more", "another phone", "s1")


def test_names_lose_invisible_characters():
    assert clean_name("An\u202ena\u200b") == "Anna"


def test_pages_get_security_headers(client):
    h = client.get("/").headers
    assert "frame-ancestors 'none'" in h["Content-Security-Policy"] and "unsafe" not in h["Content-Security-Policy"]
    assert h["X-Content-Type-Options"] == "nosniff" and h["Referrer-Policy"] == "no-referrer"
    assert client.get("/api/state").headers["Cache-Control"] == "no-store"


def test_staff_set_the_venue_look_but_nothing_unsafe(client):
    pin = {"X-Pin": "9999"}
    ok = {"look": "neon", "accent": "#ff3366", "icon": "🎸", "pub_name": "Bar & Grill", "shelves": ["ready", "irish"]}
    assert client.post("/api/admin/settings", json=ok, headers=pin).status_code == 200
    st = client.get("/api/state").json
    assert st["look"] == {"look": "neon", "accent": "#ff3366", "icon": "🎸", "logo": "", "logos": [], "night": ""} and st["shelves"] == ["ready", "irish"]
    assert client.post("/api/admin/settings", json={"look": "halloween", "display": {"theme": "halloween"}}, headers=pin).status_code == 200
    for bad in ({"accent": "red;background:url(x)"}, {"icon": "<svg>"}, {"shelves": ["nope"]}, {"shelves": [["ready"]]},
                {"look": "matrix"}, {"pub_name": " "}, {"pin": "0000"}, {"logo": "../settings.json"}):
        assert client.post("/api/admin/settings", json=bad, headers=pin).status_code == 400, bad


def test_staff_start_the_song_again(client):
    pin = {"X-Pin": "9999"}
    restart = lambda entry_id, headers=pin: client.post("/api/admin/restart", json={"id": entry_id}, headers=headers)
    assert restart("x").json["ok"] is False  # nothing playing
    client.post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "a-b"})
    e = client.post("/api/next", json={}).json["entry"]
    assert e["restarts"] == 0
    client.post("/api/admin/pause", json={"paused": True}, headers=pin)
    assert restart(e["id"], {"X-Pin": "0000"}).status_code == 403
    assert restart("the-song-before").json["ok"] is False  # a late second tap must not restart the next singer
    assert restart(e["id"]).json["ok"] is True
    st = client.get("/api/state").json
    assert st["now_playing"]["restarts"] == 1 and st["paused"] is False  # starting again means playing


PNG = b"\x89PNG\r\n\x1a\n" + bytes(64)


def test_staff_upload_logos_for_every_look_or_one(client, tmp_path):
    pin = {"X-Pin": "9999"}
    up = lambda data, look="", headers=pin: client.post(f"/api/admin/logo?look={look}", data=data, headers={**headers, "Content-Type": "image/png"})
    look = lambda: client.get("/api/state").json["look"]
    assert up(PNG, headers={"X-Pin": "0000"}).status_code == 403
    assert up(b'<svg onload="alert(1)"/>').status_code == 400 and up(b"hello").status_code == 400
    assert up(PNG + bytes(1_000_000)).status_code == 413 and up(PNG, "matrix").status_code == 400
    assert up(PNG).status_code == 200  # for every look
    every = look()["logo"]
    r = client.get(every)
    assert r.data == PNG and r.mimetype == "image/png"
    r.close()  # the download is over, as it is for a phone
    jpg = b"\xff\xd8\xff" + bytes(64)
    assert up(jpg, "halloween").status_code == 200 and up(jpg, "halloween").status_code == 200  # two of Halloween's own
    assert look()["logos"] == [every]  # tonight isn't Halloween: the logo for every look
    client.post("/api/admin/tonight", json={"look": "halloween"}, headers=pin)
    spooky = look()["logos"]
    assert len(spooky) == 2 and every not in spooky and look()["logo"] == spooky[0]
    files = [e["file"] for e in client.get("/api/state").json["logos"]]
    assert len(set(files)) == 3 and len(list(tmp_path.glob("logo-*"))) == 3
    assert client.delete("/api/admin/logo", json={"file": files[1]}, headers=pin).status_code == 200
    assert look()["logos"] == [spooky[1]] and client.get(spooky[0]).status_code == 404 and len(list(tmp_path.glob("logo-*"))) == 2
    assert client.get("/logo/settings.json").status_code == 404 and client.get("/logo/..%2Fsettings.json").status_code == 404
    for _ in range(10):
        up(PNG)
    assert up(PNG).status_code == 400  # 12 at most


def test_one_logo_from_before_becomes_the_logo_for_every_look(tmp_path):
    (tmp_path / "settings.json").write_text(json.dumps({"pin": "9999", "logo": "logo-1.jpg"}))
    (tmp_path / "static").mkdir()
    (tmp_path / "logo-1.jpg").write_bytes(b"\xff\xd8\xff")
    c = create_app(tmp_path).test_client()
    assert c.get("/api/state").json["logos"] == [{"file": "logo-1.jpg", "look": ""}]
    r = c.get("/logo/logo-1.jpg")
    assert r.status_code == 200
    r.close()


from datetime import date, datetime

from app import night_look, nights, tonight


def test_special_nights_switch_the_look_by_date():
    special = [{"date": "2026-10-31", "look": "halloween", "yearly": True}, {"date": "2026-11-14", "look": "neon", "yearly": False}]
    assert night_look(special, date(2027, 10, 31)) == "halloween"  # every year
    assert night_look(special, date(2026, 11, 14)) == "neon" and night_look(special, date(2027, 11, 14)) == ""  # just the once
    assert night_look(special, date(2026, 11, 1)) == ""
    assert tonight(datetime(2026, 11, 1, 1, 30)) == date(2026, 10, 31)  # half past one is still Halloween night
    assert tonight(datetime(2026, 11, 1, 7)) == date(2026, 11, 1)
    assert nights(special) == special and nights([]) == []
    for bad in ([{"date": "2026-02-30", "look": "halloween", "yearly": True}], [{"date": "20261031", "look": "halloween", "yearly": True}],
                [{"date": "2026-10-31", "look": "matrix", "yearly": True}], [{"date": "2026-10-31", "look": "halloween", "yearly": "yes"}],
                [{"date": "2026-10-31", "look": "halloween", "yearly": True, "x": 1}], [{"date": "2026-10-31", "look": ["pub"], "yearly": True}],
                special * 26, "halloween", [None]):
        assert nights(bad) is None, bad


def test_tonights_special_night_reaches_every_page(client):
    pin = {"X-Pin": "9999"}
    client.post("/api/admin/settings", json={"look": "pub", "accent": "#d4af37"}, headers=pin)
    assert client.get("/api/state").json["look"]["night"] == ""
    day = client.get("/api/state").json["event"]["date"]
    assert client.post("/api/admin/settings", json={"nights": [{"date": day, "look": "halloween", "yearly": False}]}, headers=pin).status_code == 200
    look = client.get("/api/state").json["look"]
    assert look["night"] == "halloween" and look["look"] == "pub" and look["accent"] == "#d4af37"  # the staff page still sees its own
    assert client.post("/api/admin/settings", json={"nights": [{"date": day, "look": "matrix", "yearly": False}]}, headers=pin).status_code == 400


def test_staff_pick_tonights_theme(client):
    pin = {"X-Pin": "9999"}
    pick = lambda look, headers=pin: client.post("/api/admin/tonight", json={"look": look}, headers=headers)
    state = lambda: client.get("/api/state").json
    day = date.fromisoformat(state()["event"]["date"])
    client.post("/api/admin/settings", json={"look": "pub"}, headers=pin)
    assert pick("halloween").status_code == 200
    assert state()["look"]["night"] == "halloween" and state()["nights"] == [{"date": day.isoformat(), "look": "halloween", "yearly": False}]
    assert pick("pub").status_code == 200 and state()["nights"] == [] and state()["look"]["night"] == ""  # the everyday look again
    yearly = {"date": day.isoformat(), "look": "halloween", "yearly": True}  # e.g. Halloween, every year
    client.post("/api/admin/settings", json={"nights": [yearly]}, headers=pin)
    assert pick("pub").status_code == 200 and state()["look"]["night"] == "pub"  # tonight only, ahead of the yearly night
    assert pick("halloween").status_code == 200 and state()["nights"] == [yearly]
    assert pick("matrix").status_code == 400 and pick(["pub"]).status_code == 400 and pick("pub", {"X-Pin": "0000"}).status_code == 403
    client.post("/api/admin/settings", json={"nights": [yearly] * 50}, headers=pin)
    assert pick("neon").status_code == 400  # the calendar is full


def test_tonights_theme_everywhere_and_pages_see_updates(client):
    pin = {"X-Pin": "9999"}
    assert client.post("/api/admin/settings", json={"display": {"theme": "venue"}}, headers=pin).status_code == 200
    st = client.get("/api/state").json
    assert st["display"]["theme"] == "venue" and st["version"] and client.get("/api/state").json["version"] == st["version"]


def test_broken_special_nights_in_the_file_dont_break_the_pages(tmp_path):
    (tmp_path / "settings.json").write_text(json.dumps({"pin": "9999", "nights": [{"date": "31.10."}]}))
    (tmp_path / "static").mkdir()
    assert create_app(tmp_path).test_client().get("/api/state").json["look"]["night"] == ""


def test_values_of_the_wrong_type_get_a_clean_no(client):
    assert client.post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": ["a-b"]}).json["error"] == "unknown_song"
    assert client.post("/api/admin/retime", json={"slug": {"a": 1}}, headers={"X-Pin": "9999"}).json["error"] == "not_found"


def test_every_look_reads_in_a_dark_room():
    """WCAG AA in every look: text 4.5:1 on the background and on panels; control borders and the focus ring 3:1.
    Each look sets every colour and font role itself; roles shared by all looks may point at another (var(--accent))."""
    import re
    from pathlib import Path
    css = Path("static/looks.css").read_text(encoding="utf-8")
    def lum(hex_):
        c = [int(hex_[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    def ratio(a, b):
        hi, lo = sorted((lum(a), lum(b)), reverse=True)
        return (hi + 0.05) / (lo + 0.05)
    shared = dict(re.findall(r"--([\w-]+):\s*([^;]+);", re.search(r":root, \[data-look\] \{([^}]*)\}", css).group(1)))
    looks = dict(re.findall(r'\[data-look="(\w+)"\]\s*\{([^}]*)\}', css))
    assert set(looks) == {"stage", "pub", "neon", "daylight", "halloween"}
    for look, block in looks.items():
        v = {**shared, **dict(re.findall(r"--([\w-]+):\s*([^;]+);", block))}
        assert {"display-font", "body-font", "headline-font", "quote-style"} <= set(v), f"{look} misses a font role"
        hexes = {k: v[x[6:-1]] if (x := v[k]).startswith("var(") else x for k in v}
        text = [(fg, bg) for fg in ("fg", "muted", "accent-text", "ok", "warn", "bad") for bg in ("bg", "surface")]
        for fg, bg in text + [("on-accent", "accent"), ("on-paper", "paper"), ("danger", "paper"), ("on-paper", "paper-bad"),
                              ("on-danger", "danger")]:
            assert ratio(hexes[fg], hexes[bg]) >= 4.5, f"{look}: --{fg} on --{bg} is {ratio(hexes[fg], hexes[bg]):.2f}:1"
        for edge, bg in [(e, b) for e in ("edge", "focus", "accent") for b in ("bg", "surface")]:
            assert ratio(hexes[edge], hexes[bg]) >= 3, f"{look}: --{edge} on --{bg} is {ratio(hexes[edge], hexes[bg]):.2f}:1"
    assert "color-mix" in shared["scrim"]  # the TV's soft dark layer behind words, in each look's own dark


# ---------------------------------------------------------------- server fixes (plan R0.3)

def test_wrong_pins_never_look_up_names_while_holding_the_queue(client, monkeypatch):
    import app
    lock, looked = client.application.config["lock"], []
    def lookup(name):
        looked.append(lock._is_owned())
        return (name, [], ["192.168.1.5"])
    monkeypatch.setattr(app.socket, "gethostbyname_ex", lookup)
    for i in range(5):
        client.post("/api/admin/check", headers={"X-Pin": "0000"}, environ_base={"REMOTE_ADDR": f"10.0.0.{i}"})
    assert looked == [False]  # once, not once per guess, and never while the TV and the phones wait for the lock


def test_the_staff_view_looks_up_no_names_under_the_lock_and_opens_the_tv_only_on_the_pc(client, monkeypatch):
    import app
    lock, looked = client.application.config["lock"], []
    def lookup(name):
        looked.append(lock._is_owned())
        return (name, [], ["192.168.1.5"])
    monkeypatch.setattr(app.socket, "gethostbyname_ex", lookup)
    token = client.post("/api/admin/check", headers=PIN).json["token"]
    staff = {"X-Staff": token}
    assert client.get("/api/state", headers=staff, environ_base={"REMOTE_ADDR": "10.0.0.5"}).json["power"]["tv"] is None
    assert looked == [False]  # a staff phone's poll: this PC's names are looked up before the TV's lock is taken
    over = internet("203.0.113.5"); over["headers"].update(staff)
    assert client.get("/api/state", **over).json["power"]["tv"] is None  # a phone over the internet link: not this PC
    assert client.get("/api/state", headers=staff).json["power"]["tv"].endswith("/tv")  # the PC itself opens the TV


def test_a_lockout_says_how_long_and_who_it_covers(client):
    phone = {"REMOTE_ADDR": "10.0.0.9"}
    for _ in range(5):
        client.post("/api/admin/check", headers={"X-Pin": "0000"}, environ_base=phone)
    r = client.post("/api/admin/check", headers={"X-Pin": "9999"}, environ_base=phone)
    assert r.status_code == 429 and r.json["scope"] == "phone" and 55 <= r.json["retry_after"] <= 60
    assert r.headers["Retry-After"] == str(r.json["retry_after"])
    for i in range(60):
        client.post("/api/admin/check", headers={"X-Pin": "0000"}, environ_base={"REMOTE_ADDR": f"10.0.1.{i}"})
    r = client.post("/api/admin/check", headers={"X-Pin": "9999"}, environ_base={"REMOTE_ADDR": "10.0.0.7"})
    assert r.status_code == 429 and r.json["scope"] == "wifi" and 590 <= r.json["retry_after"] <= 600


def test_wrong_pins_from_one_ipv6_network_count_as_one_phone(client):
    for i in range(5):
        client.post("/api/admin/check", headers={"X-Pin": "0000"}, environ_base={"REMOTE_ADDR": f"2001:db8::{i + 1}"})
    r = client.post("/api/admin/check", headers={"X-Pin": "9999"}, environ_base={"REMOTE_ADDR": "2001:db8::99"})
    assert r.status_code == 429  # a phone picks a new address from its /64 for every guess


def test_a_change_that_could_not_be_written_says_so(client, monkeypatch, tmp_path):
    import app
    client.post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "a-b"})
    client.post("/api/next", json={})
    import party
    for module in (app, party):  # the settings, and tonight's queue
        monkeypatch.setattr(module, "write_json", lambda *a, **kw: False)  # a full disk, a file held by the antivirus
    assert client.post("/api/admin/settings", json={"upnext_seconds": 20}, headers=PIN).json == {"ok": True, "saved": False}
    assert client.post("/api/admin/tonight", json={"look": "neon"}, headers=PIN).json["saved"] is False
    assert client.post("/api/admin/help_vocals", json={"level": 0.5}, headers=PIN).json["saved"] is False
    assert client.post("/api/admin/nudge", json={"delta": 0.1}, headers=PIN).json["saved"] is False
    monkeypatch.undo()
    assert client.post("/api/admin/settings", json={"upnext_seconds": 20}, headers=PIN).json == {"ok": True, "saved": True}


def test_a_song_that_could_not_be_deleted_says_so(client, monkeypatch, tmp_path):
    import app
    monkeypatch.setattr(app.shutil, "rmtree", lambda *a, **kw: None)  # a file still open in another program
    r = client.post("/api/admin/delete_song", json={"slug": "a-b"}, headers=PIN)
    assert r.status_code == 409 and r.json["error"] == "in_use"  # not "is the disk full?": something has its files open
    assert (tmp_path / "library" / "a-b").exists()


def test_deleting_a_song_never_holds_the_queue_while_the_disk_works(client, monkeypatch, tmp_path):
    import app
    lock, held, rmtree = client.application.config["lock"], [], app.shutil.rmtree
    monkeypatch.setattr(app.shutil, "rmtree", lambda *a, **kw: (held.append(lock._is_owned()), rmtree(*a, **kw)))
    assert client.post("/api/admin/delete_song", json={"slug": "a-b"}, headers=PIN).json == {"ok": True}
    assert held == [False] and not (tmp_path / "library" / "a-b").exists()  # a big folder on a slow disk: the TV goes on
    assert client.post("/api/admin/delete_song", json={"slug": "a-b"}, headers=PIN).status_code == 404  # gone: not found


def test_staff_status_never_waits_for_a_slow_disk(client, monkeypatch):
    import app, threading, time as clock
    slow = threading.Event()
    monkeypatch.setattr(app, "library_gb", lambda library: slow.wait(5) and 0.0)  # a big library on a slow disk
    real = clock.monotonic
    monkeypatch.setattr(clock, "monotonic", lambda: real() + 100)                # and the last measurement is old
    start = real()
    for _ in range(3):
        assert client.get("/api/admin/health", headers=PIN).json["ok"]
        assert client.get("/api/admin/songs", headers=PIN).status_code == 200
    slow.set()
    assert real() - start < 2
    assert sum(t.name.startswith("measure") for t in threading.enumerate()) <= 1  # one measurement at a time


def test_a_song_the_antivirus_held_for_a_moment_shows_up_later(client, tmp_path, monkeypatch):
    import app, time as clock
    song = tmp_path / "library" / "c-d"
    song.mkdir()
    (song / "song.json").write_text(json.dumps({"artist": "C", "title": "D"}))
    complete_fixture(song)
    real_load = app.load_songs
    monkeypatch.setattr(app, "load_songs", lambda library: {k: v for k, v in real_load(library).items() if k != "c-d"})
    assert ready_shelf(client) == ["a-b"]                       # its song.json couldn't be read just then
    monkeypatch.setattr(app, "load_songs", real_load)           # released, but no file has changed
    real = clock.monotonic
    monkeypatch.setattr(clock, "monotonic", lambda: real() + 100)
    assert sorted(ready_shelf(client)) == ["a-b", "c-d"]


def test_a_state_file_that_is_not_an_object_starts_an_empty_night(tmp_path):
    for junk in ("[]", "null", "5"):
        (tmp_path / "state.json").write_text(junk)
        assert Party.load(tmp_path / "state.json", {}, 2).queue == []


def test_damaged_saved_values_fall_back_one_by_one(tmp_path):
    import time as clock
    (tmp_path / "state.json").write_text(json.dumps({
        "queue": [], "last": {"name": 5}, "volume": "loud", "paused": "yes", "help_vocals": 7,
        "nudge": None, "event_date": 5, "event_open": "no", "saved_at": clock.time()}))
    p = Party.load(tmp_path / "state.json", {}, 2)
    assert p.last is None and p.volume == 1.0 and p.paused is False and p.help_vocals is None
    assert p.nudge == 0.0 and p.event_open is True and p.event_date == p.day()


def test_damaged_timestamp_and_optional_fields_keep_an_active_queue(tmp_path):
    p = Party(dict(SONGS), path=tmp_path / "state.json")
    entry = p.add("Anna", "phone", "s1")
    p.next()
    state = json.loads(p.path.read_text(encoding="utf-8"))
    state["saved_at"] = "damaged"
    state["now_playing"].update(called="damaged", cheers=None, yt="damaged")
    p.path.write_text(json.dumps(state), encoding="utf-8")

    loaded = Party.load(p.path, p.songs, 2)
    assert loaded.now_playing["id"] == entry["id"]
    assert "called" not in loaded.now_playing and "cheers" not in loaded.now_playing and "yt" not in loaded.now_playing
    assert loaded.done(entry["id"]) and loaded.summary()["songs"] == 1


def test_a_missing_singer_is_set_aside_until_their_phone_or_staff_say_they_are_back(client):
    for name, device in (("Anna", "d1"), ("Ben", "d2"), ("Cara", "d3")):
        client.post("/api/queue", json={"name": name, "device": device, "song_id": "a-b"})
    anna = client.post("/api/next", json={}).json["entry"]
    line = lambda: [e["name"] for e in client.get("/api/state").json["queue"]]
    away = lambda device, **kw: [e["name"] for e in client.get(f"/api/state?device={device}", **kw).json["away"]]
    assert client.post("/api/admin/defer", json={"id": anna["id"]}).status_code == 403
    assert client.post("/api/admin/defer", json={"id": anna["id"]}, headers=PIN).json["ok"]
    st = client.get("/api/state?device=d1").json
    assert st["now_playing"] is None and st["away"][0]["mine"] and line() == ["Ben", "Cara"]
    staff = {"X-Staff": client.post("/api/admin/check", headers=PIN).json["token"]}
    assert away("d2") == [] and away("", headers=staff) == ["Anna"]           # only their own phone and staff see who is away
    assert client.post(f"/api/queue/{anna['id']}/here?device=d2").json["error"] == "forbidden"
    assert client.post(f"/api/queue/{anna['id']}/here?device=d1").json["ok"] and line() == ["Anna", "Ben", "Cara"]
    client.post("/api/admin/defer", json={"id": anna["id"]}, headers=PIN)
    assert client.post("/api/admin/back", json={"id": anna["id"]}).status_code == 403
    assert client.post("/api/admin/back", json={"id": anna["id"]}, headers=PIN).json["ok"]
    assert client.post("/api/next", json={}).json["entry"]["id"] == anna["id"]  # she missed her turn: she is next


def test_play_now_changes_the_singer_on_stage(client):
    web = client.application
    for name, device in (("Anna", "d1"), ("Ben", "d2"), ("Cara", "d3")):
        client.post("/api/queue", json={"name": name, "device": device, "song_id": "a-b"})
    anna = client.post("/api/next", json={}).json["entry"]
    staff = {"X-Staff": client.post("/api/admin/check", headers=PIN).json["token"]}
    cara = client.get("/api/state", headers=staff).json["queue"][1]
    assert cara["can_play"] and client.post("/api/admin/playnow", json={"id": cara["id"]}).status_code == 403
    assert client.post("/api/admin/playnow", json={"id": cara["id"]}, headers=PIN).json["ok"]
    assert client.post("/api/next", json={}).json["entry"]["id"] == cara["id"]  # what the TV asks when its singer has changed
    assert client.post("/api/done", json={"id": anna["id"]}).json["ok"] is False  # the stopped song ending late changes nothing
    assert [e["name"] for e in client.get("/api/state").json["queue"]] == ["Anna", "Ben"]
    web.config["party"].can_make = True
    web.config["party"].add("Dan", "d4", "", wish="X - Y")
    dan = client.get("/api/state", headers=staff).json["queue"][2]
    assert not dan["can_play"] and client.post("/api/admin/playnow", json={"id": dan["id"]}, headers=PIN).json["error"] == "not_ready"


def test_staff_hear_when_the_room_cannot_see_the_tv(client):
    staff = {"X-Staff": client.post("/api/admin/check", headers=PIN).json["token"]}
    def kinds(hidden):
        client.get("/api/state", headers={"X-Player": "tv-1", "X-Hidden": hidden})
        return [a["kind"] for a in client.get("/api/state", headers=staff).json["alerts"] if a["kind"].startswith("tv_")]
    assert kinds("1") == ["tv_hidden"] and kinds("0") == []


def test_staff_hear_when_the_tv_draws_without_its_graphics_chip_or_too_slowly(client):
    staff = {"X-Staff": client.post("/api/admin/check", headers=PIN).json["token"]}
    tv = lambda draw: client.get("/api/state", headers={"X-Player": "tv-1", "X-Draw": draw})
    kinds = lambda: [a["kind"] for a in client.get("/api/state", headers=staff).json["alerts"] if a["kind"].startswith("tv_")]
    intel = "ANGLE (Intel, Intel(R) UHD Graphics 750 Direct3D11 vs_5_0 ps_5_0, D3D11)"
    tv(f"60 {intel}")
    assert kinds() == []
    tv(f"- {intel}")                                   # still, or not drawing right now: no rate to judge
    assert kinds() == []
    tv(f"31 {intel}")
    assert [a for a in client.get("/api/state", headers=staff).json["alerts"] if a["kind"] == "tv_slow"] == [{"kind": "tv_slow", "fps": 31}]
    tv("60 ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (Subzero) (0x0000C0DE)), SwiftShader driver)")
    assert kinds() == ["tv_no_gpu"]                    # drawn by the processor: the chip is off or missing
    tv("- none")                                       # no WebGL at all: a still picture
    assert kinds() == ["tv_no_gpu"]
    client.post("/api/admin/settings", json={"display": {"motion": "still"}}, headers=PIN)
    assert kinds() == []                               # staff chose a still picture: drawn once, nothing to warn about
    tv("NaN " + "x" * 500)                             # nonsense is dropped or cut, never trusted
    health = client.get("/api/admin/health", headers=PIN).json["tv"]
    assert health["fps"] is None and health["chip"] == "x" * 80


def test_staff_rename_and_block_from_the_staff_page(client):
    client.post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "a-b"})
    anna = client.get("/api/state").json["queue"][0]
    for route, extra in (("rename", {"name": "Ann"}), ("block", {})):
        assert client.post(f"/api/admin/{route}", json={"id": anna["id"], **extra}).status_code == 403
        assert client.post(f"/api/admin/{route}", json={"id": anna["id"], **extra}, headers=PIN).status_code == 200
    assert client.get("/api/state").json["queue"][0]["name"] == "Ann"
    assert client.post("/api/queue", json={"name": "Zed", "device": "d1", "song_id": "a-b"}).json["error"] == "blocked"
    assert client.post("/api/wish", json={"name": "Zed", "device": "d1", "text": "X - Y"}).json["error"] == "blocked"


def test_staff_hear_what_needs_them_and_a_failed_song_can_go_back(client):
    staff = {"X-Staff": client.post("/api/admin/check", headers=PIN).json["token"]}
    kinds = lambda: [a["kind"] for a in client.get("/api/state", headers=staff).json["alerts"]]
    assert "tv_off" in kinds()                                   # no TV page has asked yet
    client.get("/api/state", headers={"X-Player": "tv-1", "X-Sound": "off"})
    assert "tv_silent" in kinds() and "tv_off" not in kinds()
    client.post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "a-b"})
    tv = {"X-Player": "tv-1"}                                    # the TV that asked above runs the queue
    anna = client.post("/api/next", json={}, headers=tv).json["entry"]
    client.post("/api/done", json={"id": anna["id"], "error": "MEDIA_ERR_DECODE"}, headers=tv)
    failed = [a for a in client.get("/api/state", headers=staff).json["alerts"] if a["kind"] == "failed"]
    assert failed == [{"kind": "failed", "id": anna["id"], "name": "Anna", "title": "B", "why": "MEDIA_ERR_DECODE"}]
    assert "alerts" not in client.get("/api/state").json         # guests never see them
    assert client.get("/api/state?device=d1").json["notes"][0]["why"] == "failed"
    assert client.post("/api/admin/restore", json={"id": anna["id"]}, headers=PIN).status_code == 200
    assert client.get("/api/state").json["queue"][0]["id"] == anna["id"] and "failed" not in kinds()


def test_a_guest_can_let_the_next_singer_go_first_and_hears_how_long_the_call_up_lasts(client):
    for name, device in (("Anna", "d1"), ("Ben", "d2"), ("Cara", "d3")):
        client.post("/api/queue", json={"name": name, "device": device, "song_id": "a-b"})
    names = lambda: [e["name"] for e in client.get("/api/state").json["queue"]]
    anna, _, cara = client.get("/api/state").json["queue"]
    assert client.post(f"/api/queue/{anna['id']}/later?device=d2").status_code == 403   # only her own song
    assert client.post(f"/api/queue/{anna['id']}/later?device=d1").json["ok"]
    assert names() == ["Ben", "Anna", "Cara"]                                            # one place back, no strike
    assert client.post(f"/api/queue/{cara['id']}/later?device=d3").json["error"] == "last"
    client.post("/api/admin/settings", json={"upnext_seconds": 30}, headers=PIN)
    client.post("/api/next", json={})
    np = client.get("/api/state?device=d2").json["now_playing"]
    assert np["mine"] and np["phase"] == "callup" and 25 <= np["callup_left"] <= 30      # the phone counts down with the TV


def test_two_phones_cannot_both_be_sam_and_a_name_is_checked_before_it_is_kept(client):
    client.post("/api/queue", json={"name": "Sam", "device": "d1", "song_id": "a-b"})
    assert client.post("/api/queue", json={"name": "sam ", "device": "d2", "song_id": "a-b"}).json["error"] == "name_taken"
    assert client.post("/api/wish", json={"name": "SAM", "device": "d2", "text": "X - Y"}).json["error"] == "name_taken"
    assert client.post("/api/name", json={"name": "Sam", "device": "d1"}).json == {"ok": True, "name": "Sam"}  # their own
    assert client.post("/api/name", json={"name": "Sam", "device": "d2"}).json["error"] == "name_taken"
    assert client.post("/api/name", json={"name": " ...", "device": "d2"}).json["error"] == "bad_name"
    assert client.post("/api/name", json={"name": " Sam B ", "device": "d2"}).json == {"ok": True, "name": "Sam B"}


def test_everyone_sees_about_how_long_until_their_turn(client):
    for name in ("Anna", "Ben", "Cara"):
        client.post("/api/queue", json={"name": name, "device": "d" + name, "song_id": "a-b"})
    st = client.get("/api/state").json
    per = 210 + st["upnext_seconds"] + st["interlude_seconds"]  # a song of unknown length counts 3.5 minutes
    assert [e["wait"] for e in st["queue"]] == [0, math.ceil(per / 60), math.ceil(2 * per / 60)]
    assert st["new_wait"] == math.ceil(3 * per / 60)            # a song picked now, at the back: what the pick sheet says
    client.post("/api/next", json={})                            # Anna is on: Ben waits for her song
    assert [e["wait"] for e in client.get("/api/state").json["queue"]] == [math.ceil(per / 60), math.ceil(2 * per / 60)]


def test_staff_see_what_is_left_to_set_up(client, tmp_path):
    staff = {"X-Staff": client.post("/api/admin/check", headers=PIN).json["token"]}
    check = lambda c=client: c.get("/api/state", headers=staff).json["checklist"]
    assert check() == {"name": False, "logo": False, "wifi": False, "synctest": False, "printed": False}
    client.post("/api/admin/settings", json={"pub_name": "The Local", "wifi_name": "Guests"}, headers=PIN)
    client.post("/api/admin/synctest", json={"on": True}, headers=PIN)
    client.get("/print")                                         # the table cards were opened to print
    assert check() == {"name": True, "logo": False, "wifi": True, "synctest": True, "printed": True}
    assert "checklist" not in client.get("/api/state").json      # guests never see it
    again = create_app(tmp_path)                                 # kept past a restart
    c = again.test_client()
    staff["X-Staff"] = c.post("/api/admin/check", headers=PIN).json["token"]
    assert check(c)["synctest"] and check(c)["printed"]
    again.config["shutdown"]()


def test_staff_put_a_song_first_and_set_the_volume(client):
    client.post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "a-b"})
    client.post("/api/queue", json={"name": "Ben", "device": "d2", "song_id": "a-b"})
    ben = next(e for e in client.get("/api/state").json["queue"] if e["name"] == "Ben")
    assert client.post("/api/admin/pin", json={"id": ben["id"]}).status_code == 403
    assert client.post("/api/admin/pin", json={"id": ben["id"]}, headers=PIN).status_code == 200
    assert client.get("/api/state").json["queue"][0]["name"] == "Ben"
    assert client.post("/api/admin/pin", json={"id": "nobody"}, headers=PIN).status_code == 404
    assert client.post("/api/admin/move", json={"id": ben["id"], "to": 1}).status_code == 403
    assert client.post("/api/admin/move", json={"id": ben["id"], "to": 1}, headers=PIN).status_code == 200
    assert [e["name"] for e in client.get("/api/state").json["queue"]] == ["Anna", "Ben"]
    for bad in ("1", -1, 1.5, True, None):
        assert client.post("/api/admin/move", json={"id": ben["id"], "to": bad}, headers=PIN).json["error"] == "bad_request"
    removed = client.post("/api/admin/remove", json={"id": ben["id"]}, headers=PIN).json["removed"]
    assert client.post("/api/admin/restore", json={"id": ben["id"]}).status_code == 403
    assert client.post("/api/admin/restore", json={"id": removed[0]}, headers=PIN).status_code == 200
    assert [e["name"] for e in client.get("/api/state").json["queue"]] == ["Anna", "Ben"]
    assert client.post("/api/admin/restore", json={"id": ben["id"]}, headers=PIN).status_code == 404
    assert client.post("/api/admin/volume", json={"level": 0.4}, headers=PIN).status_code == 200
    assert client.get("/api/state").json["volume"] == 0.4
    assert client.post("/api/admin/volume", json={"level": 7}, headers=PIN).status_code == 200  # held to the range
    assert client.get("/api/state").json["volume"] == 2.0
    for bad in ("loud", None, [1]):
        assert client.post("/api/admin/volume", json={"level": bad}, headers=PIN).json["error"] == "bad_level"


def test_wishes_txt_forgets_its_oldest_wish_when_full(client, tmp_path, monkeypatch):
    import app
    monkeypatch.setattr(app, "karaoke_videos", lambda text: ["v1"])
    (tmp_path / "wishes.txt").write_text("".join(f"Old - Wish {i}\n" for i in range(1000)), encoding="utf-8")
    assert client.post("/api/wish", json={"name": "Anna", "device": "d1", "text": "New - Wish"}).status_code == 200
    lines = (tmp_path / "wishes.txt").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1000 and lines[0] == "Old - Wish 1" and lines[-1] == "New - Wish"


def test_a_youtube_outage_is_not_reported_as_no_video(client, monkeypatch):
    import sys, types
    import app
    broken = types.ModuleType("yt_dlp")
    class Down:
        def __init__(self, *a, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def extract_info(self, *a, **kw): raise OSError("network is unreachable")
    broken.YoutubeDL = Down
    monkeypatch.setitem(sys.modules, "yt_dlp", broken)
    assert app.karaoke_videos("A - B") is None  # couldn't ask: not the same as "none found"
    client.application.config["party"].can_make = False  # no song maker here: a wish needs a video
    r = client.post("/api/wish", json={"name": "Anna", "device": "d1", "text": "X - Y"})
    assert r.status_code == 503 and r.json["error"] == "offline"


def test_the_staff_song_list_uses_the_measured_disk(client, monkeypatch):
    import app
    walks = []
    monkeypatch.setattr(app, "library_gb", lambda library: walks.append(1) or 1.0)
    client.application.config["storage"](fresh=True)  # the song maker measures, before a song
    for _ in range(3):
        assert client.get("/api/admin/songs", headers=PIN).json["disk_gb"] == 1.0
    assert len(walks) == 1


def test_a_finished_song_that_cant_be_read_yet_is_looked_at_again(tmp_path, monkeypatch):
    import subprocess, sys, time as clock
    import app
    (tmp_path / "settings.json").write_text(json.dumps({"pin": "9999", "auto_download": False}))
    (tmp_path / "make_songs.py").write_text(FAKE_MAKER)
    maker = tmp_path / app.MAKER_PY
    maker.parent.mkdir(parents=True)
    maker.write_text("")
    real = subprocess.Popen
    monkeypatch.setattr(app.subprocess, "Popen", lambda args, **kw: real(
        [sys.executable, *args[1:]] if str(args[0]) == str(maker) else args, **kw))
    monkeypatch.setattr(app, "karaoke_videos", lambda text: [])
    real_load, hidden = app.load_songs, []
    def antivirus(library):  # holds the new song.json for a moment, twice
        songs = real_load(library)
        if "good-song" in songs and len(hidden) < 2:
            hidden.append(1); songs.pop("good-song")
        return songs
    monkeypatch.setattr(app, "load_songs", antivirus)
    web = app.create_app(tmp_path)
    lock, measured = web.config["lock"], []
    monkeypatch.setattr(app, "library_gb", lambda library: measured.append(lock._is_owned()) or 0.0)
    c = web.test_client()
    assert c.post("/api/wish", json={"text": "Good - Song", "name": "Anna", "device": "a"}).status_code == 200
    deadline = clock.time() + 20
    status = lambda: [e["status"] for e in c.get("/api/state").json["queue"]]
    while clock.time() < deadline and status() in (["waiting"], ["making"]):
        clock.sleep(0.2)
    assert status() == ["ready"]  # not dropped as a song that couldn't be made
    assert (tmp_path / "received.txt").read_text().split().count("Good") == 1  # read again, not made again
    assert measured and not any(measured)  # the song maker measures the disk without holding up the TV
    web.config["shutdown"]()


# ---------------------------------------------------------------- music between singers (R1.1)

def music_venue(tmp_path, n=4, explicit=(), **settings):
    """n made songs in song-list order (a0-t0 is the most popular), and music between singers switched on."""
    (tmp_path / "library").mkdir()
    (tmp_path / "static").mkdir()
    rows = "".join(f"{i + 1};T{i};A{i};2000;0;{int(i in explicit)};x;Pop;English\n" for i in range(n))
    (tmp_path / "library" / "karafuncatalog.csv").write_text(
        "Id;Title;Artist;Year;Duo;Explicit;Date Added;Styles;Languages\n" + rows, encoding="utf-8")
    for i in range(n):
        folder = tmp_path / "library" / f"a{i}-t{i}"
        folder.mkdir()
        (folder / "song.json").write_text(json.dumps({"artist": f"A{i}", "title": f"T{i}"}))
        complete_fixture(folder)
    (tmp_path / "settings.json").write_text(json.dumps({"pin": "9999", "idle_music": True, **settings}))
    return create_app(tmp_path)


def until(done, seconds=5):
    """Wait for what a thread of the app does."""
    def happened():
        try: return done()
        except json.JSONDecodeError: return False  # a file caught while a test's stand-in writes it
    end = time.monotonic() + seconds
    while not happened():
        assert time.monotonic() < end, "it never happened"
        time.sleep(0.02)


def play_fillers(c, count):
    """The TV playing `count` tracks between singers, each to its end."""
    out, ended = [], None
    for _ in range(count):
        song = c.post("/api/filler", json={"ended": ended}).json["song"]
        out.append(song and song["id"])
        ended = song and song["id"]
    return out


def test_a_song_deleted_while_it_plays_between_singers_is_never_handed_back(tmp_path):
    web = music_venue(tmp_path, n=3)
    c = web.test_client()
    first = c.post("/api/filler", json={"ended": None}).json["song"]["id"]
    assert c.post("/api/admin/delete_song", json={"slug": first}, headers=PIN).json["ok"]
    again = c.post("/api/filler", json={"ended": None}).json["song"]  # the TV couldn't load it: it asks again
    assert again and again["id"] != first


def test_music_between_singers_plays_made_songs_nobody_has_picked(tmp_path):
    web = music_venue(tmp_path, n=4, explicit=(3,))
    c = web.test_client()
    c.post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "a0-t0"})
    played = play_fillers(c, 6)
    assert set(played) == {"a1-t1", "a2-t2"}                       # a0 is Anna's, a3 is explicit
    assert all(a != b for a, b in zip(played, played[1:]))       # never the same one twice in a row while others wait
    idle = c.get("/api/state").json["idle"]
    assert idle == {"music": True, "free": True, "dance": False, "first": False, "volume": 0.5, "lyrics": True,
                    "song": {"id": played[-1], "title": idle["song"]["title"], "artist": idle["song"]["artist"],
                             "started": idle["song"]["started"], "catalog_id": "k" + str(int(played[-1][1]) + 1)}}
    assert c.post("/api/filler", json={}).json["song"] == idle["song"]   # a TV that reloads carries on with the same track
    web.config["shutdown"]()


def test_music_between_singers_is_any_ready_song_and_does_not_repeat(tmp_path, monkeypatch):
    web = music_venue(tmp_path, n=40)
    c, choices, choice = web.test_client(), [], secrets.choice
    monkeypatch.setattr("app.secrets.choice", lambda left: choices.append(len(left)) or choice(left))
    played = play_fillers(c, 41)
    assert len(set(played[:40])) == 40 and choices == list(range(40, 0, -1))  # at random from every ready song not played yet
    assert played[40] in played[:39]                               # all of them heard: one from earlier, not the last one again
    web.config["shutdown"]()


def test_music_between_singers_leaves_out_what_was_sung_tonight_or_is_in_the_line(tmp_path):
    web = music_venue(tmp_path, n=6)
    c, party = web.test_client(), web.config["party"]
    c.post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "a0-t0"})
    c.post("/api/next", json={})
    assert c.post("/api/done", json={"id": party.now_playing["id"]}).json["ok"]     # Anna sang a0
    c.post("/api/queue", json={"name": "Ben", "device": "d2", "song_id": "a1-t1"})  # Ben waits with a1
    party.sung.append({**party.sung[0], "title": "A2 - T2", "artist": ""})          # a2 was sung from YouTube: a guest's own words
    party.queue.append({**party.queue[0], "id": "w1", "song_id": "", "wish": "a3 t3"})  # a3 is waited for the same way
    assert set(play_fillers(c, 6)) == {"a4-t4", "a5-t5"}
    party.sung += [{**party.sung[0], "title": f"T{i}", "artist": f"A{i}"} for i in (4, 5)]
    assert set(play_fillers(c, 6)) <= {"a0-t0", "a2-t2", "a4-t4", "a5-t5"}  # everything sung: music rather than silence, never the line's
    party.new_event()
    assert "a1-t1" in play_fillers(c, 6)                           # a new night: every song again
    web.config["shutdown"]()


def test_music_between_singers_stops_for_a_singer_and_after_the_night(tmp_path):
    web = music_venue(tmp_path, n=3)
    c = web.test_client()
    assert c.post("/api/filler", json={}).json["song"]
    c.post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "a0-t0"})
    c.post("/api/next", json={})
    assert c.get("/api/state").json["idle"]["song"] is None        # a singer is called: the music goes
    assert c.post("/api/filler", json={}).json["song"] is None     # and none while they sing
    c.post("/api/admin/skip", json={"id": web.config["party"].now_playing["id"]}, headers=PIN)
    assert c.post("/api/filler", json={}).json["song"]             # between singers again
    assert c.post("/api/admin/event", json={"action": "close"}, headers=PIN).status_code == 200
    assert c.post("/api/filler", json={}).json["song"] is None     # closed and nobody waiting: before or after the night
    assert c.get("/api/state").json["idle"]["song"] is None
    assert c.post("/api/filler", json={}, environ_base={"REMOTE_ADDR": "192.168.178.77"}).status_code == 403  # a phone
    web.config["shutdown"]()


def test_staff_can_skip_the_track_between_singers(tmp_path):
    web = music_venue(tmp_path, n=3)
    c = web.test_client()
    first = c.post("/api/filler", json={}).json["song"]["id"]
    assert c.post("/api/admin/filler", json={"action": "next"}).status_code == 403
    assert c.post("/api/admin/filler", json={"action": "next"}, headers=PIN).json["ok"]
    assert c.get("/api/state").json["idle"]["song"] is None        # the TV fades it out and asks for the next
    assert c.post("/api/filler", json={}).json["song"]["id"] != first
    assert c.post("/api/admin/filler", json={"action": "boo"}, headers=PIN).status_code == 400
    web.config["shutdown"]()


def dance_venue(tmp_path, dances, n=6, **settings):
    (tmp_path / "dance-songs.txt").write_text("# a comment - not a song\n" + "".join(f"A{i} - T{i} | clap / jump t{i}=point\n" for i in dances)
                                              + "Nobody - Not Made | clap\nnot a song\n", encoding="utf-8")
    return music_venue(tmp_path, n=n, **settings)


def fillers(c, count):
    """The next `count` tracks between singers: (id, its moves or None)."""
    out = []
    for _ in range(count):
        c.post("/api/filler", json={"ended": out[-1][0] if out else None})
        song = c.get("/api/state").json["idle"]["song"]
        out.append((song["id"], song.get("dance")))
    return out


def test_every_third_track_between_singers_is_a_dance_song(tmp_path):
    web = dance_venue(tmp_path, dances=(1, 2), dance_along=True)
    tracks = fillers(web.test_client(), 12)
    assert [i for i, (_, moves) in enumerate(tracks) if moves is not None] == [2, 5, 8, 11]
    last = {"a1-t1": -1, "a2-t2": -1}                               # when each last played, as a dance or as music
    for i, (slug, moves) in enumerate(tracks):
        if moves is not None:
            assert moves == f"clap / jump {slug[3:]}=point" and last[slug] == min(last.values())  # the one heard longest ago
        if slug in last:
            last[slug] = i
    web.config["shutdown"]()


def test_a_dance_is_never_a_song_in_the_line_or_sung_tonight(tmp_path):
    web = dance_venue(tmp_path, dances=(0, 1), dance_along=True)
    c, party = web.test_client(), web.config["party"]
    c.post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "a0-t0"})
    c.post("/api/next", json={})
    assert c.post("/api/done", json={"id": party.now_playing["id"]}).json["ok"]     # Anna sang a0
    c.post("/api/queue", json={"name": "Ben", "device": "d2", "song_id": "a1-t1"})  # Ben waits with a1
    tracks = fillers(c, 6)
    assert all(moves is None for _, moves in tracks)                # no dance song left: the music goes on as without them
    web.config["shutdown"]()


def test_staff_can_start_a_dance_also_with_the_switch_off(tmp_path):
    web = dance_venue(tmp_path, dances=(3,))
    c = web.test_client()
    ask = lambda **k: c.post("/api/admin/filler", json={"action": "dance"}, **k)
    assert all(moves is None for _, moves in fillers(c, 7))         # switched off: none by itself
    assert ask().status_code == 403
    assert ask(headers=PIN).json["ok"]
    assert c.get("/api/state").json["idle"]["song"] is None         # the TV fades the track out and asks for the next
    assert fillers(c, 3) == [("a3-t3", "clap / jump t3=point")] * 3  # one dance after another
    c.post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "a0-t0"})
    c.post("/api/next", json={})                                    # until a singer is called
    c.post("/api/admin/skip", json={"id": web.config["party"].now_playing["id"]}, headers=PIN)
    assert fillers(c, 1)[0][1] is None
    staff = {"X-Staff": c.post("/api/admin/check", headers=PIN).json["token"]}
    assert c.get("/api/state", headers=staff).json["dances"] == 1 and "dances" not in c.get("/api/state").json  # made ones, for the button
    web.config["shutdown"]()


def test_staff_pick_the_dance_song_and_the_dancing_goes_on_until_they_stop_it(tmp_path):
    web = dance_venue(tmp_path, dances=(1, 3, 5), idle_music=False)
    c = web.test_client()
    ask = lambda **b: c.post("/api/admin/filler", json=b, headers=PIN)
    idle = lambda: c.get("/api/state").json["idle"]
    ended = lambda slug=None: (c.post("/api/filler", json={"ended": slug}).json["song"] or {}).get("id")
    assert c.get("/api/admin/dances").status_code == 403
    made = c.get("/api/admin/dances", headers=PIN).json["songs"]
    assert [s["id"] for s in made] == ["a1-t1", "a3-t3", "a5-t5"] and made[0] == {"id": "a1-t1", "title": "T1", "artist": "A1"}
    for wrong in ("a0-t0", "", ["a3-t3"], 3):                       # no dance song, or not even a name
        assert ask(action="dance", song=wrong).status_code == 400, wrong
    assert ended() is None and not idle()["music"]                  # the music between singers is off
    assert ask(action="dance", song="a3-t3").json["ok"] and idle()["music"] and idle()["dance"]
    played = [ended()]
    for _ in range(5):
        played.append(ended(played[-1]))
    assert played[0] == played[3] == "a3-t3" and set(played[:3]) == set(played[3:]) == {"a1-t1", "a3-t3", "a5-t5"}
    ask(action="next"); assert idle()["song"] is None and ended() != played[-1] and idle()["dance"]  # another one: they dance on
    ask(action="stop"); assert ended() is None and not idle()["music"] and not idle()["dance"]       # and it is quiet again
    ask(action="dance"); c.post("/api/admin/event", json={"action": "close"}, headers=PIN)
    c.post("/api/admin/event", json={"action": "open"}, headers=PIN)
    assert ended() is None                                          # nor does it come back with the next night
    web.config["shutdown"]()


def test_with_singers_waiting_it_is_one_dance_song_and_then_the_next_singer(tmp_path):
    web = dance_venue(tmp_path, dances=(3, 4), idle_music=False)
    c, party = web.test_client(), web.config["party"]
    ask = lambda **b: c.post("/api/admin/filler", json=b, headers=PIN)
    call = lambda: (c.post("/api/next", json={}).json["entry"] or {}).get("name")
    idle = lambda: c.get("/api/state").json["idle"]
    ended = lambda slug=None: (c.post("/api/filler", json={"ended": slug}).json["song"] or {}).get("id")
    for i, name in enumerate(("Anna", "Ben", "Cleo")):
        c.post("/api/queue", json={"name": name, "device": f"d{i}", "song_id": f"a{i}-t{i}"})
    assert call() == "Anna"
    ask(action="dance", song="a4-t4")                               # while Anna sings: it comes after her
    assert call() == "Anna" and idle()["first"] and idle()["song"] is None
    c.post("/api/done", json={"id": party.now_playing["id"]})
    assert call() is None and ended() == "a4-t4" and call() is None  # Ben waits for the end of it
    assert ended("a4-t4") is None and not idle()["dance"]
    assert call() == "Ben"
    c.post("/api/done", json={"id": party.now_playing["id"]})
    ask(action="dance"); assert ended() and call() is None
    ask(action="stop"); assert call() == "Cleo"                     # staff change their mind
    c.post("/api/done", json={"id": party.now_playing["id"]})
    ask(action="dance"); first = ended()                            # nobody waits: dancing on
    assert not idle()["first"] and ended(first) not in (None, first)
    c.post("/api/queue", json={"name": "Dora", "device": "d9", "song_id": "a5-t5"})
    assert call() == "Dora" and not idle()["dance"]                 # until somebody sings
    web.config["shutdown"]()


def test_a_dance_without_a_dance_song_never_holds_the_singers_up(tmp_path):
    web = dance_venue(tmp_path, dances=())
    c = web.test_client()
    c.post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "a0-t0"})
    c.post("/api/admin/filler", json={"action": "dance"}, headers=PIN); c.post("/api/filler", json={})
    assert c.post("/api/next", json={}).json["entry"]["name"] == "Anna"
    web.config["shutdown"]()


def test_staff_stop_the_music_in_a_dance_and_only_there(tmp_path):
    web = dance_venue(tmp_path, dances=(3,))
    c = web.test_client()
    freeze = lambda **k: c.post("/api/admin/filler", json={"action": "freeze"}, **k)
    song = lambda: c.get("/api/state").json["idle"]["song"]
    c.post("/api/filler", json={}); track = song()
    assert freeze().status_code == 403 and freeze(headers=PIN).json["ok"] and song() == track  # ordinary music plays on
    c.post("/api/admin/filler", json={"action": "dance"}, headers=PIN); c.post("/api/filler", json={})
    assert song()["freeze"] == 0
    freeze(headers=PIN); freeze(headers=PIN)
    assert song()["freeze"] == 2
    web.config["shutdown"]()


def test_the_dance_along_is_off_after_an_update_and_on_for_new_installs(client, tmp_path):
    rule = lambda: client.get("/api/state").json["rules"]["dance_along"]
    assert rule() is False
    assert client.post("/api/admin/settings", json={"dance_along": "yes"}, headers=PIN).status_code == 400
    assert client.post("/api/admin/settings", json={"dance_along": True}, headers=PIN).status_code == 200
    assert rule() is True
    new = tmp_path / "new"
    new.mkdir()
    web = create_app(new)
    assert web.config["settings"]["dance_along"] is True
    web.config["shutdown"]()


def test_the_gap_between_two_singers_has_music_of_a_song_nobody_sings_tonight(tmp_path):
    web = music_venue(tmp_path, n=6, idle_music=False, gap_music=True)
    c, party = web.test_client(), web.config["party"]
    gap = lambda **k: c.post("/api/gap", json={}, **k)
    for name, i in (("Anna", 0), ("Ben", 1), ("Cara", 2)):
        c.post("/api/queue", json={"name": name, "device": name, "song_id": f"a{i}-t{i}"})
    c.post("/api/next", json={}); c.post("/api/done", json={"id": party.now_playing["id"]})   # Anna sang a0
    c.post("/api/next", json={})                                                              # Ben is called up with a1
    assert {gap().json["id"] for _ in range(6)} == {"a3-t3", "a4-t4", "a5-t5"}
    assert gap(environ_base={"REMOTE_ADDR": "192.168.178.77"}).status_code == 403             # a phone
    web.config["settings"]["gap_music"] = False
    assert gap().json["id"] is None and c.get("/api/state").json["rules"]["gap_music"] is False
    assert c.post("/api/admin/settings", json={"gap_music": "yes"}, headers=PIN).status_code == 400
    assert c.post("/api/admin/settings", json={"gap_music": True}, headers=PIN).json["ok"]
    web.config["shutdown"]()


def test_the_volume_goes_to_200_percent_and_is_kept(tmp_path):
    web = music_venue(tmp_path, n=1)
    c = web.test_client()
    loud = lambda path, v: c.post(f"/api/admin/{path}", json={"level": v}, headers=PIN).status_code and c.get("/api/state").json
    assert loud("volume", 1.6)["volume"] == 1.6 and loud("volume", 9)["volume"] == 2 and loud("help_vocals", 9)["help_vocals"] == 1
    web.config["shutdown"]()
    again = create_app(tmp_path)                                    # the app restarted
    assert again.config["party"].volume == 2
    again.config["shutdown"]()


def test_a_singer_and_staff_have_a_song_played_lower_or_higher(tmp_path, monkeypatch):
    import app
    made, works = [], [True]
    def shift(song, out, key):
        made.append((song.name, key))
        if works[0]:
            out.mkdir(parents=True, exist_ok=True)
            (out / "vocals.m4a").write_bytes(f"key {key}".encode())
        return works[0]
    monkeypatch.setattr(app, "shift_key", shift)
    monkeypatch.setattr(app, "can_shift_key", lambda: True)
    web = music_venue(tmp_path, n=2, upnext_seconds=0)
    c = web.test_client()
    until(lambda: c.get("/api/state").json["can_key"])
    anna = c.post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "a0-t0"}).json["id"]
    key = lambda v, device="d1": c.post(f"/api/queue/{anna}/key?device={device}", json={"key": v})
    assert key(-2, "d2").json["error"] == "forbidden"                          # nobody else's song
    assert {key(v).json["error"] for v in (6, -6, "2", True, None)} == {"bad_request"}
    assert key(-2).json["ok"] and c.get("/api/state").json["queue"][0]["key"] == -2
    until(lambda: made == [("a0-t0", -2)])                                     # made while they wait
    until(lambda: c.get("/library/a0-t0/-2/vocals.m4a").status_code == 200)
    assert c.get("/library/a0-t0/-2/vocals.m4a").data == b"key -2" and c.get("/library/a0-t0/3/vocals.m4a").status_code == 404
    assert c.post("/api/next", json={}).json["entry"]["tuned"] == -2           # the TV plays it from the first note
    staff = lambda v: c.post("/api/admin/key", json={"key": v}, headers=PIN)
    now = lambda: c.get("/api/state").json["now_playing"]
    assert c.post("/api/admin/key", json={"key": 1}).status_code == 403 and staff(9).status_code == 400
    assert staff(0).json["ok"] and now()["tuned"] == 0                         # as recorded: nothing to make
    works[0] = False
    assert staff(4).json["ok"]
    until(lambda: now()["key"] == 0)                                           # it can't be made: as recorded, and the page says so
    assert made[-1] == ("a0-t0", 4) and now()["tuned"] == 0
    with web.config["lock"]:
        web.config["party"].now_playing["song_id"] = ""
    assert staff(1).json["error"] == "not_ready"                               # a video has the key it has
    c.post("/api/done", json={"id": now()["id"]})
    c.post("/api/admin/event", json={"action": "start"}, headers=PIN)
    assert c.get("/library/a0-t0/-2/vocals.m4a").status_code == 404            # a new night
    until(lambda: not (tmp_path / "work" / "keys").exists())
    web.config["shutdown"]()


def test_another_key_moves_the_pitch_and_nothing_else(tmp_path):
    import math, wave
    from operations import can_shift_key, shift_key
    if not can_shift_key():
        pytest.skip("this ffmpeg can't change the key")
    song = tmp_path / "a-b"
    song.mkdir()
    for name in ("instrumental.m4a", "vocals.m4a"):
        with wave.open(str(song / name), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
            w.writeframes(b"".join(int(9000 * math.sin(2 * math.pi * 440 * i / 16000)).to_bytes(2, "little", signed=True) for i in range(48000)))
    assert shift_key(song, tmp_path / "keys" / "-3", -3)
    for name in ("instrumental.m4a", "vocals.m4a"):
        raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(tmp_path / "keys" / "-3" / name), "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                             capture_output=True, check=True).stdout
        x = [int.from_bytes(raw[i:i + 2], "little", signed=True) for i in range(0, len(raw), 2)]
        assert abs(len(x) / 16000 - 3) < 0.07                                  # as long as before (an AAC frame or two at most)
        rises = sum(a < 0 <= b for a, b in zip(x[16000:32000], x[16001:32001]))
        assert abs(rises - 440 * 2 ** (-3 / 12)) < 4
    assert not shift_key(tmp_path / "gone", tmp_path / "keys" / "1", 1)


def test_a_song_with_poorly_timed_words_is_sung_from_a_video(tmp_path, monkeypatch):
    import app
    asked = []
    monkeypatch.setattr(app, "karaoke_videos", lambda text, known=False: asked.append((text, known)) or ["v1"])
    web = music_venue(tmp_path, n=4, video_backup=True)
    c, party = web.test_client(), web.config["party"]
    for i, aligned in enumerate((0.4, 0.9, None, 0.95)):          # a2: made before this was measured. a3: staff said its words are off
        f = tmp_path / "library" / f"a{i}-t{i}" / "song.json"
        f.write_text(json.dumps({**json.loads(f.read_text()), "sync": {"aligned": aligned, "off": i == 3}}))
    c.get("/api/search?q=t")                                       # a search looks at the library again
    for i in range(4):
        assert c.post("/api/queue", json={"name": f"N{i}", "device": f"d{i}", "song_id": f"a{i}-t{i}"}).json["status"] == "ready"
    until(lambda: sum(bool(e.get("yt")) for e in party.queue) == 2)
    assert sorted(asked) == [("A0 - T0", True), ("A3 - T3", True)]  # well-known channels only, and only where it helps
    def sing():
        np = c.post("/api/next", json={}).json["entry"]
        party.now_playing["called"] -= 60                          # the call-up is over
        phase = c.get("/api/state").json["now_playing"]["phase"]
        c.post("/api/done", json={"id": np["id"]})
        return np["song_id"], np["by_video"], np["yt"], phase
    assert [sing() for _ in range(2)] == [("a0-t0", True, ["v1"], "video"), ("a1-t1", False, [], "singing")]
    lower = party.add("Low", "d9", "a0-t0")                        # whoever asked for another key gets it: a video can't change its own
    lower.update(yt=["v1"], key=-2)
    party.play_now(lower["id"])
    assert sing()[:2] == ("a0-t0", False)
    assert c.post("/api/admin/settings", json={"video_backup": False}, headers=PIN).json["ok"]
    assert [sing()[:2] for _ in range(2)] == [("a2-t2", False), ("a3-t3", False)]    # switched off: the made song
    web.config["shutdown"]()


def test_a_song_that_isnt_made_yet_is_sung_from_a_video_without_the_song_maker(pub, client, monkeypatch):
    import app
    videos = {"The Cranberries - Zombie": ["v1"]}
    monkeypatch.setattr(app, "karaoke_videos", lambda text: videos.get(text, []))
    monkeypatch.setattr(app, "has_synced_lyrics", lambda artist, title: True)
    party = client.application.config["party"]
    party.can_make = True
    assert client.post("/api/admin/settings", json={"video_backup": True}, headers=PIN).json["ok"]
    for name, cid in (("Ben", "k2"), ("Cara", "k3")):
        client.post("/api/queue", json={"name": name, "device": name, "catalog_id": cid})
    until(lambda: party.queue[0].get("yt") and "yt" in party.queue[1])
    assert [e["status"] for e in client.get("/api/state").json["queue"]] == ["video", "waiting"]
    assert app.next_to_make(party)["wish"] == "Nobody - No Lyrics"    # there is no video of Cara's song: that one is made
    assert client.post("/api/next", json={}).json["entry"]["name"] == "Ben"
    client.post("/api/admin/settings", json={"video_backup": False}, headers=PIN)
    assert client.get("/api/state").json["rules"]["video_backup"] is False


def test_music_between_singers_is_off_after_an_update_and_on_for_new_installs(client, tmp_path):
    assert client.get("/api/state").json["idle"]["music"] is False   # settings.json from before: no music it didn't ask for
    assert client.post("/api/filler", json={}).json["song"] is None
    new = tmp_path / "new"
    new.mkdir()
    web = create_app(new)
    assert web.config["settings"]["idle_music"] is web.config["settings"]["gap_music"] is True
    assert client.get("/api/state").json["rules"]["gap_music"] is False
    assert json.loads((new / "settings.json").read_text(encoding="utf-8"))["idle_music"] is True
    web.config["shutdown"]()
    r = client.post("/api/admin/settings", json={"idle_music": True, "idle_volume": 0.3, "idle_lyrics": False}, headers=PIN)
    assert r.json["ok"] and client.get("/api/state").json["idle"] == {"music": True, "free": True, "dance": False, "first": False, "volume": 0.3, "lyrics": False,
                                                                      "song": client.get("/api/state").json["idle"]["song"]}
    for bad in ({"idle_volume": 0}, {"idle_volume": 1.5}, {"idle_music": "yes"}):
        assert client.post("/api/admin/settings", json=bad, headers=PIN).status_code == 400


def test_the_venue_picks_its_languages(client, tmp_path):
    assert client.get("/api/state").json["ui_languages"] == ["en", "de"]  # settings.json from before: as it was
    new = tmp_path / "new"
    new.mkdir()
    web = create_app(new)
    assert web.config["settings"]["ui_languages"] == ["en"]  # a new venue starts in English and adds its own
    web.config["shutdown"]()
    assert client.post("/api/admin/settings", json={"ui_languages": ["es", "en", "fr"]}, headers=PIN).json["ok"]
    assert client.get("/api/state").json["ui_languages"] == ["es", "en", "fr"]  # the first two are on the TV and cards
    for bad in ([], ["xx"], ["en", "en"], ["en", "de", "es", "fr", "en"], "en", [1], [["en"]], [{}]):
        assert client.post("/api/admin/settings", json={"ui_languages": bad}, headers=PIN).status_code == 400
    odd = tmp_path / "odd"
    odd.mkdir()
    (odd / "settings.json").write_text('{"ui_languages": [["en"]]}', encoding="utf-8")
    web = create_app(odd)  # a hand-edited list of lists: the default, not a crash at start
    assert web.config["settings"]["ui_languages"] == ["en", "de"]
    web.config["shutdown"]()


def test_staff_see_the_phase_and_how_far_the_song_is(client):
    tv = {"X-Player": "tv-1"}
    client.get("/api/state", headers=tv)
    client.post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "a-b"})
    anna = client.post("/api/next", json={}, headers=tv).json["entry"]
    on = lambda head=None: client.get("/api/state", headers={**tv, **({"X-Playhead": head} if head else {})}).json["now_playing"]
    assert (on()["phase"], on()["elapsed"]) == ("callup", None)                      # the TV counts down to the song
    for bad in ("nan " + anna["id"], "inf " + anna["id"], "-3 " + anna["id"], "1e9 " + anna["id"], "abc", "12 someone-else"):
        assert on(bad)["elapsed"] is None, bad                                        # never a NaN in every page's JSON
    sung = on(f"42.5 {anna['id']}")
    assert (sung["phase"], sung["elapsed"]) == ("singing", 42.5)
    client.post("/api/admin/pause", json={"paused": True}, headers=PIN)
    staff = client.get("/api/state").json["now_playing"]                             # the staff page, not the TV
    assert (staff["phase"], staff["elapsed"]) == ("paused", 42.5)


def test_staff_see_when_the_tv_cannot_make_a_sound_yet(client):
    tv = {"X-Player": "tv-1"}
    client.get("/api/state", headers={**tv, "X-Sound": "off"})         # the TV page is open, but nobody has clicked it
    assert client.get("/api/admin/health", headers=PIN).json["tv"]["sound"] is False
    client.get("/api/state", headers={**tv, "X-Sound": "on"})
    assert client.get("/api/admin/health", headers=PIN).json["tv"]["sound"] is True


# ---------------------------------------------------------------- an honest wait while a song is made (R1.5)

TIMED_MAKER = r'''
import json, pathlib, re, sys, time
for line in sys.stdin:
    slug = re.sub(r"[^a-z0-9]+", "-", line.strip().lower()).strip("-")
    for stage, pct in (("download", 10), ("separate", 40), ("timing", 80)):
        print(f"STAGE {stage} {pct}", flush=True)
        time.sleep(0.3)
    folder = pathlib.Path("library") / slug
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "song.json").write_text(json.dumps({"artist": "Good", "title": "Song"}))
    (folder / "lyrics.json").write_text("[]")
    for stem in ("instrumental.m4a", "vocals.m4a"):
        (folder / stem).write_bytes(b"fixture audio")
    print("SLUG " + slug, flush=True)
'''


def test_each_made_song_records_how_long_each_stage_took(tmp_path, monkeypatch):
    import subprocess, sys, time as clock
    import app
    (tmp_path / "settings.json").write_text(json.dumps({"pin": "9999", "auto_download": False}))
    (tmp_path / "make_songs.py").write_text(TIMED_MAKER)
    maker = tmp_path / app.MAKER_PY
    maker.parent.mkdir(parents=True)
    maker.write_text("")
    real = subprocess.Popen
    monkeypatch.setattr(app.subprocess, "Popen", lambda args, **kw: real(
        [sys.executable, *args[1:]] if str(args[0]) == str(maker) else args, **kw))
    monkeypatch.setattr(app, "karaoke_videos", lambda text: [])
    web = app.create_app(tmp_path)
    c = web.test_client()
    assert c.get("/api/state").json["making_minutes"] == 6                   # nothing measured yet on this PC
    assert c.post("/api/wish", json={"text": "Good - Song", "name": "Anna", "device": "a"}).status_code == 200
    deadline = clock.time() + 20
    while clock.time() < deadline and c.get("/api/state").json["queue"][0]["status"] != "ready":
        clock.sleep(0.2)
    times = json.loads((tmp_path / "work" / "make-times.json").read_text(encoding="utf-8"))
    assert len(times) == 1 and 0.8 <= times[0]["seconds"] < 10
    assert {k: v >= 0.25 for k, v in times[0]["stages"].items() if k != "starting"} == {"download": True, "separate": True, "timing": True}
    last = c.get("/api/admin/health", headers=PIN).json["worker"]["last_song"]  # staff see it: "last song 7:10: download 0:20, ..."
    assert last["seconds"] == round(times[0]["seconds"]) and set(last["stages"]) >= {"download", "separate", "timing"}
    assert all(isinstance(v, int) for v in last["stages"].values())
    web.config["shutdown"]()


def test_staff_have_songs_made_ahead_after_guests_songs(tmp_path, monkeypatch):
    import subprocess, sys, time as clock
    import app
    (tmp_path / "settings.json").write_text(json.dumps({"pin": "9999", "auto_download": False}))
    (tmp_path / "make_songs.py").write_text(TIMED_MAKER.replace("for line in sys.stdin:\n",
        "for line in sys.stdin:\n    open('made.txt', 'a').write(line)\n"))  # which songs it was given, in order
    maker = tmp_path / app.MAKER_PY
    maker.parent.mkdir(parents=True)
    maker.write_text("")
    real = subprocess.Popen
    monkeypatch.setattr(app.subprocess, "Popen", lambda args, **kw: real(
        [sys.executable, *args[1:]] if str(args[0]) == str(maker) else args, **kw))
    monkeypatch.setattr(app, "karaoke_videos", lambda text: [])
    web = app.create_app(tmp_path)
    c = web.test_client()
    make = lambda **kw: c.post("/api/admin/make", json=kw, headers=PIN)
    songs = lambda: c.get("/api/admin/songs", headers=PIN).json
    assert c.post("/api/admin/make", json={"text": "Staff - One"}).status_code == 403
    for bad in ("Staff One", " - Title", "RETIME a-b", 5):
        assert make(text=bad).json["error"] == "bad_request"
    assert make(catalog_id="nope").json["error"] == "unknown_song"
    assert make(text="Staff – One").json["ok"]                    # a long dash, as phones type it
    def wait(check):
        deadline = clock.time() + 20
        while clock.time() < deadline and not check():
            clock.sleep(0.1)
        return check()
    assert wait(lambda: songs()["making"].get("wish") == "Staff - One")
    make(text="Staff - Two"); make(text="Staff - Two")             # asked twice: on the list once
    assert songs()["orders"] == ["Staff - One", "Staff - Two"]
    assert c.post("/api/admin/cancel_make", json={"wish": "Staff - Two"}, headers=PIN).json["ok"]
    assert c.post("/api/admin/cancel_make", json={"wish": "Staff - Two"}, headers=PIN).json["error"] == "not_found"
    made = lambda: (tmp_path / "made.txt").read_text().splitlines() if (tmp_path / "made.txt").exists() else []
    assert wait(lambda: made() == ["Staff - One"])                  # the maker has it: "making" is said before it has started
    c.post("/api/wish", json={"text": "Guest - Song", "name": "Anna", "device": "a"})  # a guest goes first
    assert wait(lambda: {"staff-one", "guest-song"} <= {r["slug"] for r in songs()["songs"]["rows"]})
    assert made() == ["Staff - One", "Guest - Song", "Staff - One"]
    assert wait(lambda: songs()["orders"] == [])                    # the files show a moment before the list is cleared
    assert make(text="Staff - One").json["error"] == "ready"
    web.config["shutdown"]()


def test_staff_search_the_library_a_page_at_a_time(client):
    rows = lambda **q: client.get("/api/admin/songs", query_string=q, headers=PIN).json["songs"]
    assert rows() == {"total": 1, "page": 1, "pages": 1, "rows": [{"slug": "a-b", "artist": "A", "title": "B", "aligned": None}]}
    assert rows(q="a - b")["total"] == 1 and rows(q="zombie")["rows"] == []
    assert rows(page=2)["rows"] == [] and rows(page="x")["page"] == 1
    assert rows(page="²")["page"] == 1
    assert client.get("/api/browse", query_string={"page": "²"}).status_code == 200
    assert rows(weak=1)["total"] == 1                              # made before timing was checked: may be off
    assert client.post("/api/admin/make", json={"text": "X - Y"}, headers=PIN).json["error"] == "no_maker"


def test_staff_health_shows_the_last_song_made_and_leaves_out_a_broken_time(tmp_path):
    import app
    (tmp_path / "settings.json").write_text(json.dumps({"pin": "9999", "auto_download": False}))
    last = lambda web: web.test_client().get("/api/admin/health", headers=PIN).json["worker"]["last_song"]
    web = app.create_app(tmp_path)
    assert last(web) is None                                                  # nothing made on this PC yet
    web.config["shutdown"]()
    (tmp_path / "work").mkdir(exist_ok=True)
    (tmp_path / "work" / "make-times.json").write_text(json.dumps(
        [{"at": 1, "seconds": 430.4, "stages": {"download": 20.2, "separate": "x", "timing": 1e999}}]))
    web = app.create_app(tmp_path)
    assert last(web) == {"seconds": 430, "stages": {"download": 20}}         # a page never gets "x" or Infinity
    web.config["shutdown"]()


def test_the_wait_for_a_song_follows_the_measured_making_times(tmp_path, monkeypatch):
    import app
    (tmp_path / "settings.json").write_text(json.dumps({"pin": "9999", "auto_download": False}))
    (tmp_path / "work").mkdir()
    seconds = [600, 600, 240, 300, 180, 200]
    (tmp_path / "work" / "make-times.json").write_text(json.dumps([{"at": 1, "seconds": s, "stages": {}} for s in seconds] + ["junk"]))
    monkeypatch.setattr(app, "karaoke_videos", lambda text: [])
    web = app.create_app(tmp_path)
    web.config["party"].can_make = True                                      # a song maker, idle for the test
    c = web.test_client()
    st = c.get("/api/state").json
    assert st["making_minutes"] == 5                                         # median of 600 600 240 300 180 200 = 270 s
    for name, wish in (("Anna", "Some - Song"), ("Ben", "Other - Song"), ("Cara", "Some - Song")):
        assert c.post("/api/wish", json={"text": wish, "name": name, "device": name}).status_code == 200
    queue = c.get("/api/state").json["queue"]
    assert [(e["name"], e["status"], e["make_min"]) for e in queue] == [("Anna", "waiting", 5), ("Ben", "waiting", 9), ("Cara", "waiting", 5)]
    assert all(isinstance(e["make_min"], int) for e in queue)
    web.config["shutdown"]()


def test_two_measured_songs_are_not_enough_for_an_estimate(tmp_path):
    (tmp_path / "settings.json").write_text(json.dumps({"pin": "9999"}))
    (tmp_path / "work").mkdir()
    (tmp_path / "work" / "make-times.json").write_text(json.dumps([{"seconds": 60}, {"seconds": 60}]))
    web = create_app(tmp_path)
    assert web.test_client().get("/api/state").json["making_minutes"] == 6
    web.config["shutdown"]()


# ---------------------------------------------------------------- more songs ready before anyone asks (R1.6)

def test_staff_see_how_much_of_the_song_list_is_ready(pub, client, monkeypatch):
    import app, shutil as sh
    lib = client.get("/api/admin/songs", headers=PIN).json["library"]
    assert (lib["ready"], lib["top_ready"], lib["top"], lib["auto"], lib["limit_gb"]) == (1, 1, 3, True, 20)
    assert lib["per_hour"] == 10                                               # 6 minutes a song until measured
    for free_gb, suggest in ((6000, 500), (2000, 200), (300, 20), (30, None)):  # a tenth of the free disk, 500 at most
        monkeypatch.setattr(app.shutil, "disk_usage", lambda root, f=free_gb: sh._ntuple_diskusage(0, 0, f * 1e9))
        client.application.config["storage"](fresh=True)
        assert client.get("/api/admin/songs", headers=PIN).json["library"]["suggest_gb"] == suggest, free_gb
    assert client.post("/api/admin/settings", json={"library_max_gb": 500}, headers=PIN).json["ok"]


def test_staff_are_warned_when_guests_will_wait_for_most_songs(client, monkeypatch):
    import app
    health = lambda: client.get("/api/admin/health", headers=PIN).json["library"]
    assert health() == {"auto": True, "limit_reached": False}
    client.post("/api/admin/settings", json={"auto_download": False}, headers=PIN)
    assert health()["auto"] is False                                            # songs are made only when picked
    monkeypatch.setattr(app, "library_gb", lambda library: 25.0)
    client.application.config["storage"](fresh=True)
    assert health()["limit_reached"] is True                                    # 25 GB of 20


def night_venue(tmp_path, monkeypatch, rows=2):
    """The fake song maker, a song list of `rows` songs it can make, and this PC's off switch replaced."""
    import subprocess, sys
    import app
    (tmp_path / "settings.json").write_text(json.dumps({"pin": "9999", "auto_download": False}))
    (tmp_path / "library").mkdir()
    (tmp_path / "library" / "karafuncatalog.csv").write_text("Id;Title;Artist;Year;Duo;Explicit;Date Added;Styles;Languages\n" + "".join(
        f"{n};Song {n};Good;2000;0;0;x;Pop;English\n" for n in range(1, rows + 1)), encoding="utf-8")
    (tmp_path / "make_songs.py").write_text(FAKE_MAKER)
    maker = tmp_path / app.MAKER_PY
    maker.parent.mkdir(parents=True)
    maker.write_text("")
    real, launched, switched = subprocess.Popen, [], []
    def popen(args, **kw):
        if str(args[0]) == str(maker):
            launched.append(args)
            args = [sys.executable, *args[1:]]
        return real(args, **kw)
    monkeypatch.setattr(app.subprocess, "Popen", popen)
    monkeypatch.setattr(app, "karaoke_videos", lambda text: [])
    monkeypatch.setattr(app, "switch_off", lambda cancel=False: switched.append("cancel" if cancel else "off") or True)
    return app.create_app(tmp_path), launched, switched


def test_good_night_makes_songs_with_every_thread_then_switches_the_pc_off(tmp_path, monkeypatch):
    import os, time as clock
    import app
    web, launched, switched = night_venue(tmp_path, monkeypatch)
    c = web.test_client()
    assert c.get("/api/state").json["night"] is None
    assert c.post("/api/admin/goodnight", json={"action": "start", "hours": 2}, headers=PIN).json["ok"]
    s = c.get("/api/state").json
    assert s["event"]["open"] is False and s["night"]["made"] == 0 and 7100 < s["night"]["until_in"] <= 7200
    deadline = clock.time() + 20
    while clock.time() < deadline and not switched:
        clock.sleep(0.2)
    assert switched == ["off"]                                         # both songs made, nothing left: off in 60 s
    night = c.get("/api/state").json["night"]
    assert night["made"] == 2 and 50 <= night["off_in"] <= 60
    assert f"--threads={os.cpu_count()}" in launched[0]                 # made with every processor thread
    assert not (tmp_path / "work" / "make-times.json").exists()         # not how long a guest waits in the evening
    web.config["shutdown"]()
    web = app.create_app(tmp_path)                                      # the next evening, after the PC was off
    assert web.test_client().get("/api/admin/health", headers=PIN).json["last_night"]["made"] == 2
    web.config["shutdown"]()


def test_good_night_first_makes_the_songs_sung_from_a_video(tmp_path, monkeypatch):
    import app
    monkeypatch.setattr(app, "graphics_card", lambda: False)           # as on a pub PC: old songs are timed again too
    web, _, switched = night_venue(tmp_path, monkeypatch)
    c, party = web.test_client(), web.config["party"]
    folder = tmp_path / "library" / "a-b"
    folder.mkdir()
    (folder / "song.json").write_text(json.dumps({"artist": "A", "title": "B", "sync": {"aligned": 0.4}}))
    complete_fixture(folder)
    c.get("/api/search?q=B")                                           # a search looks at the library again
    received = lambda: (tmp_path / "received.txt").read_text().splitlines() if (tmp_path / "received.txt").exists() else []
    def sing(name, wish, path="/api/done", song_id="", **kw):
        party.add(name, name, song_id, wish=wish, yt=["v1"], video=not song_id, **kw)
        entry = c.post("/api/next", json={}).json["entry"]
        assert entry["name"] == name and c.post(path, json={"id": entry["id"]}, headers=PIN).json["ok"]
    sing("Anna", "Good - Typed")                                       # not in the song list
    sing("Ben", "Good - Song 2", catalog="k2")
    sing("Cara", "Good - Typed")
    sing("Dan", "Good - Skipped", path="/api/admin/skip")
    sing("Eve", None, song_id="a-b")                                   # made: a video only because its words are poorly timed
    saved = json.loads((tmp_path / "state.json").read_text(encoding="utf-8"))["sung"]
    assert [s.get("wish") for s in saved] == ["Good - Typed", "Good - Song 2", "Good - Typed", None]
    c.post("/api/admin/retry", json={"id": "x"}, headers=PIN)
    time.sleep(0.5)
    assert not received()                                              # the evening goes on: the PC stays quiet
    assert c.post("/api/admin/goodnight", json={"action": "start", "hours": 1}, headers=PIN).json["ok"]
    until(lambda: switched, 20)
    assert received() == ["Good - Typed", "Good - Song 2", "RETIME a-b", "Good - Song 1"]  # tonight's first and once each, then as always
    assert len(party.sung) == 4 and not any("wish" in s for s in party.sung)
    web.config["shutdown"]()


def test_a_damaged_wish_in_the_nights_list_is_noticed():
    from config import sung_list
    song = {"name": "Anna", "title": "A - B", "artist": "", "start": 1, "at": 2, "cheers": 0}
    assert sung_list([song]) and sung_list([{**song, "wish": "A - B", "catalog": None}]) and sung_list([{**song, "wish": "A - B", "catalog": "k1"}])
    assert sung_list([{**song, "wish": 5}]) is None and sung_list([{**song, "wish": "A - B", "catalog": 7}]) is None


def test_words_that_are_off_are_timed_again_after_closing(tmp_path, monkeypatch):
    web, launched, _ = night_venue(tmp_path, monkeypatch, rows=0)
    (tmp_path / "make_songs.py").write_text(r"""
import json, pathlib, sys
for line in sys.stdin:
    open("received.txt", "a").write(line)
    job, slug = line.split()
    f = pathlib.Path("library") / slug / "song.json"
    song = json.loads(f.read_text())
    song["sync"] = {**song["sync"], "tried": 1} if job == "RETIME" else {"aligned": 0.9}  # only another recording helps
    f.write_text(json.dumps(song))
    print("SLUG " + slug, flush=True)
""")
    folder = tmp_path / "library" / "a-b"
    folder.mkdir()
    (folder / "song.json").write_text(json.dumps({"artist": "A", "title": "B", "sync": {"aligned": 0.8, "nudge": 0.2}}))
    complete_fixture(folder)
    c = web.test_client()
    c.get("/api/search?q=B")
    mark = lambda off, **kw: c.post("/api/admin/words_off", json={"off": off}, headers=PIN, **kw)
    sync = lambda: json.loads((folder / "song.json").read_text(encoding="utf-8"))["sync"]
    received = lambda: (tmp_path / "received.txt").read_text().splitlines() if (tmp_path / "received.txt").exists() else []
    assert c.post("/api/admin/words_off", json={"off": True}).status_code == 403
    assert mark(True).status_code == 400                                       # nothing playing
    c.post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "a-b"})
    entry = c.post("/api/next", json={}).json["entry"]
    assert mark("yes").status_code == 400 and c.get("/api/state").json["words_off"] is False
    assert mark(True).json["saved"] and sync() == {"aligned": 0.8, "nudge": 0.2, "off": True} and c.get("/api/state").json["words_off"] is True
    assert mark(False).json["saved"] and sync() == {"aligned": 0.8, "nudge": 0.2}  # a second tap takes it back
    mark(True)
    c.post("/api/done", json={"id": entry["id"]})
    c.post("/api/admin/retry", json={"id": "x"}, headers=PIN)
    time.sleep(0.5)
    assert not received()                                                      # the evening goes on: the PC isn't slowed down
    c.post("/api/admin/event", json={"action": "close"}, headers=PIN)
    until(lambda: "off" not in sync(), 15)
    assert received() == ["RETIME a-b", "REMAKE a-b"] and "--model=medium" in launched[0]
    time.sleep(0.3)
    assert len(received()) == 2
    web.config["shutdown"]()


def test_without_a_graphics_card_old_songs_are_timed_again_after_closing(tmp_path, monkeypatch):
    import app
    card = [True]
    monkeypatch.setattr(app, "graphics_card", lambda: card[0])
    web, launched, _ = night_venue(tmp_path, monkeypatch, rows=2)
    (tmp_path / "make_songs.py").write_text(FAKE_MAKER.replace('    if t.startswith("Good"):', """    if t.startswith("RETIME "):
        f = pathlib.Path("library") / t[7:] / "song.json"
        f.write_text(json.dumps({**json.loads(f.read_text()), "sync": {"aligned": 0.6, "tried": 1}}))
        print("SLUG " + t[7:], flush=True)
    elif t.startswith("Good"):"""))
    for slug, sync in (("a-worst", {"aligned": 0.3}), ("b-weak", {"aligned": 0.7}), ("c-good", {"aligned": 0.9}), ("d-had-its-turn", {"aligned": 0.2, "tried": 1}),
                       ("e-big-model", {"aligned": 0.4, "model": "medium"}), ("f-unknown", None)):
        folder = tmp_path / "library" / slug
        folder.mkdir()
        (folder / "song.json").write_text(json.dumps({"artist": slug[0], "title": slug[2:], "sync": sync}))
        complete_fixture(folder)
    c = web.test_client()
    c.get("/api/search?q=x")
    received = lambda: (tmp_path / "received.txt").read_text().splitlines() if (tmp_path / "received.txt").exists() else []
    close = lambda: c.post("/api/admin/event", json={"action": "close"}, headers=PIN)
    close(); time.sleep(0.4)
    assert received() == []                                                    # songs aren't made while idle here (auto_download)
    web.config["settings"]["auto_download"] = True
    close()
    until(lambda: len(received()) == 2, 15); time.sleep(0.4)
    assert received() == ["Good - Song 1", "Good - Song 2"]                    # a graphics card: the big model timed them already
    card[0] = False
    close()
    until(lambda: len(received()) == 4, 15); time.sleep(0.4)
    assert received()[2:] == ["RETIME a-worst", "RETIME b-weak"]               # once each, the worst first
    assert ["--model=medium" in args for args in launched] == [False, True]     # new songs as fast as ever
    web.config["shutdown"]()


def test_a_song_the_pc_cannot_time_in_an_hour_is_not_tried_every_night(tmp_path, monkeypatch):
    web, _, _ = night_venue(tmp_path, monkeypatch, rows=0)
    (tmp_path / "make_songs.py").write_text("import time\ntime.sleep(60)\n")
    folder = tmp_path / "library" / "a-b"
    folder.mkdir()
    (folder / "song.json").write_text(json.dumps({"artist": "A", "title": "B", "sync": {"aligned": 0.8, "off": True, "tried": 1}}))
    complete_fixture(folder)
    web.config["settings"]["maker_timeout_seconds"] = 1
    c = web.test_client()
    c.get("/api/search?q=B")
    c.post("/api/admin/event", json={"action": "close"}, headers=PIN)
    until(lambda: json.loads((folder / "song.json").read_text())["sync"] == {"aligned": 0.8, "off": True, "tried": 2}, 15)
    web.config["shutdown"]()


def test_good_night_is_for_the_venue_after_the_last_singer(client, monkeypatch):
    import app
    switched = []
    monkeypatch.setattr(app, "switch_off", lambda cancel=False: switched.append("cancel" if cancel else "off") or True)
    night = lambda hours=1, **headers: client.post("/api/admin/goodnight", json={"action": "start", "hours": hours}, headers={**PIN, **headers})
    assert night(**{"Cf-Ray": "x", "Cf-Connecting-Ip": "203.0.113.9"}).json["error"] == "local_only"  # never over the internet link
    assert night(hours=3).status_code == 400 and night(hours=True).status_code == 400
    client.post("/api/queue", json={"name": "Anna", "song_id": "a-b"})
    assert night().json["error"] == "queue_busy" and client.get("/api/state").json["event"]["open"]  # the last singer first
    client.application.config["party"].queue.clear()
    assert night().json["ok"] and switched == ["off"]   # no song maker on this PC: nothing to make, so the warning at once
    assert client.get("/api/state").json["night"]["off_in"] > 0
    assert client.post("/api/admin/event", json={"action": "open"}, headers=PIN).json["ok"]
    assert switched == ["off", "cancel"] and client.get("/api/state").json["night"] is None  # requests open again: PC stays on
    assert night().json["ok"] and client.post("/api/admin/goodnight", json={"action": "cancel"}, headers=PIN).json["ok"]
    assert switched == ["off", "cancel", "off", "cancel"]
    assert night().json["ok"] and night().json["ok"]  # started again during the warning: the pending shutdown goes first
    assert switched[-3:] == ["off", "cancel", "off"]


def test_good_night_makes_songs_and_leaves_the_pc_on_where_it_cannot_switch_it_off(client, monkeypatch):
    import app
    monkeypatch.setattr(app, "switch_off", lambda cancel=False: False)
    assert client.post("/api/admin/goodnight", json={"action": "start", "hours": 4}, headers=PIN).json["ok"]
    s = client.get("/api/state").json
    assert s["night"] is None and s["event"]["open"] is False


def test_songs_found_already_made_do_not_make_the_estimate_zero(tmp_path):
    import app
    (tmp_path / "settings.json").write_text(json.dumps({"pin": "9999", "auto_download": False}))
    (tmp_path / "work").mkdir()
    (tmp_path / "work" / "make-times.json").write_text(json.dumps([{"at": 1, "seconds": 0.0, "stages": {}}] * 3))
    web = app.create_app(tmp_path)
    c = web.test_client()
    r = c.get("/api/admin/songs", headers=PIN)
    assert r.status_code == 200 and 0 < r.json["library"]["per_hour"] <= 60   # a minute a song at the very least
    assert c.get("/api/state").json["making_minutes"] >= 1
    web.config["shutdown"]()


# ---------------------------------------------------------------- the TV: who's next, songs sung, paused (R4.6)

def test_a_paused_night_calls_nobody_new():
    p = mk(); p.add("Anna", "d1", "s1"); p.add("Ben", "d2", "s2")
    a = p.next()
    p.paused = True
    assert p.next()["id"] == a["id"]           # the song on stage stays on stage
    p.done(a["id"])
    assert p.next() is None and len(p.queue) == 1  # paused between songs: Ben waits, his turn uncounted
    p.paused = False
    assert p.next()["name"] == "Ben"


def test_the_tv_learns_who_is_next_and_how_many_have_sung(client):
    for name, device in (("Anna", "d1"), ("Ben", "d2")):
        client.post("/api/queue", json={"name": name, "device": device, "song_id": "a-b"})
    st = client.get("/api/state").json
    assert st["next_up"]["name"] == "Anna" and st["event"]["sung"] == 0
    assert client.get("/api/state").json["queue"][0]["name"] == "Anna"  # a peek: nobody was called
    anna = client.post("/api/next", json={}).json["entry"]
    client.post("/api/done", json={"id": anna["id"]})
    st = client.get("/api/state").json
    assert st["next_up"]["name"] == "Ben" and st["event"]["sung"] == 1
    ben = client.post("/api/next", json={}).json["entry"]
    client.post("/api/done", json={"id": ben["id"]})
    st = client.get("/api/state").json
    assert st["next_up"] is None and st["event"]["sung"] == 2


# ---------------------------------------------------------------- P3 review

def test_undo_of_a_move_puts_every_place_back(client):
    for i, name in enumerate(("Ben", "Cara", "Dan", "Eve")):
        client.post("/api/queue", json={"name": name, "device": f"d{i}", "song_id": "a-b"})
    ids = {e["name"]: e["id"] for e in client.get("/api/state").json["queue"]}
    names = lambda: [e["name"] for e in client.get("/api/state").json["queue"]]
    client.post("/api/admin/move", json={"id": ids["Eve"], "to": 0}, headers=PIN)     # Eve plays next
    assert names() == ["Eve", "Ben", "Cara", "Dan"]
    moved = client.post("/api/admin/move", json={"id": ids["Cara"], "to": 0}, headers=PIN).json  # then Cara, by mistake
    assert names() == ["Cara", "Eve", "Ben", "Dan"]
    client.post("/api/admin/move", json={"order": moved["order"]}, headers=PIN)      # Undo
    assert names() == ["Eve", "Ben", "Cara", "Dan"]                                  # Eve next again, not second
    client.post("/api/admin/move", json={"order": [{}, None, "nobody", ids["Dan"]]}, headers=PIN)
    assert names() == ["Dan", "Eve", "Ben", "Cara"]                                  # nonsense in it: no crash, nobody lost


def test_a_fresh_night_forgets_last_nights_failed_song():
    p = mk(); p.add("Anna", "d1", "s1")
    p.done(p.next()["id"], failed="broken file")
    assert p.failures
    p.new_event()
    assert p.failures == []


def test_a_hand_edited_timing_score_never_breaks_the_songs_tab(client, tmp_path):
    song = tmp_path / "library" / "c-d"
    song.mkdir()
    (song / "song.json").write_text('{"artist": "C", "title": "D", "sync": {"aligned": NaN}}')
    complete_fixture(song)
    odd = tmp_path / "library" / "e-f"
    odd.mkdir()
    (odd / "song.json").write_text('{"artist": "E", "title": "F", "sync": "yes"}')
    complete_fixture(odd)
    assert {"c-d", "e-f"} <= set(ready_shelf(client))   # the library is read again on a search
    r = client.get("/api/admin/songs", headers=PIN)
    assert r.status_code == 200 and b"NaN" not in r.data


def test_without_a_song_maker_nothing_promises_a_song_will_be_made(client):
    web = client.application
    party, settings = web.config["party"], web.config["settings"]
    settings["auto_download"] = False
    staff = {"X-Staff": client.post("/api/admin/check", headers=PIN).json["token"]}
    st = client.get("/api/state", headers=staff).json
    assert st["can_make"] is False and not {"auto_off", "library_full"} & {a["kind"] for a in st["alerts"]}
    party.add("Anna", "d1", "", wish="Some - Song", yt=["abc"])
    assert client.get("/api/state").json["queue"][0]["status"] == "video"  # it plays as a karaoke video, it's never made
    party.can_make = True
    assert "auto_off" in {a["kind"] for a in client.get("/api/state", headers=staff).json["alerts"]}  # with one: switch it on


def test_catalog_video_without_maker_needs_no_lyric_service_and_is_shown_next(pub, client, monkeypatch):
    import app
    monkeypatch.setattr(app, "has_synced_lyrics", lambda *_: pytest.fail("A video-only request should skip the lyric service"))
    pick = client.post("/api/queue", json={"name": "Anna", "catalog_id": "k2"}).json
    assert pick["status"] == "video"
    assert client.get("/api/state").json["next_up"] is None
    client.post("/api/admin/settings", json={"max_wait_seconds": 0}, headers=PIN)
    assert client.get("/api/state").json["next_up"]["id"] == pick["id"]
    client.application.config["settings"]["upnext_seconds"] = 0
    entry = client.post("/api/next", json={}).json["entry"]
    assert entry["id"] == pick["id"] and entry["phase"] == "video"
    assert client.get("/api/lyrics").status_code == 404


def test_a_song_without_a_video_notifies_the_singer_if_the_maker_gives_up():
    p = mk(can_make=True)
    entry = p.add("Anna", "phone", "", wish="Artist - Song")
    p.unmakeable("Artist - Song")
    assert not p.queue
    assert p.notes_for("phone") == [{"id": entry["id"], "title": "Artist - Song", "why": "failed"}]


def test_nothing_is_re_timed_on_a_pc_with_no_song_maker(client):
    client.application.config["party"].can_make = False
    r = client.post("/api/admin/retime", json={"slug": "a-b"}, headers=PIN)
    assert r.status_code == 400 and r.json["error"] == "no_maker"         # queued, it would never be done


def test_staff_can_put_the_join_code_up_big_for_half_a_minute(client):
    assert client.get("/api/state").json["show_code"] == 0
    assert client.post("/api/admin/showcode").status_code == 403
    assert client.post("/api/admin/showcode", headers=PIN).json["ok"]
    assert 29 <= client.get("/api/state").json["show_code"] <= 30              # seconds left, a whole number


def test_staff_put_a_message_on_the_tv_and_its_presets_close_requests_or_take_a_break(client):
    msg = lambda: client.get("/api/state").json["message"]
    assert msg() is None                                                         # nothing until staff say something
    assert client.post("/api/admin/message", json={"text": "  Happy birthday Anna!  ", "minutes": 5}, headers=PIN).json["ok"]
    m = msg()
    assert m["text"] == "Happy birthday Anna!" and m["kind"] == "text" and 295 <= m["left"] <= 300 and m["id"]
    assert client.post("/api/admin/message", json={"text": "x" * 81}, headers=PIN).json["error"] == "bad_request"
    assert client.post("/api/admin/message", json={"text": "bad​line"}, headers=PIN).json["error"] == "bad_request"
    assert client.post("/api/admin/message", json={"text": "Hi", "minutes": 900}, headers=PIN).json["error"] == "bad_request"
    assert client.post("/api/admin/message", json={"action": "clear"}, headers=PIN).json["ok"] and msg() is None
    client.post("/api/admin/message", json={"preset": "last_call"}, headers=PIN)  # last call: requests close with it
    st = client.get("/api/state").json
    assert st["message"]["kind"] == "last_call" and st["message"]["left"] is None and st["event"]["open"] is False
    client.post("/api/admin/event", json={"action": "open"}, headers=PIN)       # opening again takes it down
    assert msg() is None
    client.post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "a-b"})
    client.post("/api/admin/message", json={"preset": "break"}, headers=PIN)    # back in 10 minutes: nobody is called
    assert msg()["kind"] == "break" and 595 <= msg()["left"] <= 600
    assert client.post("/api/next", json={}).json["entry"] is None
    client.post("/api/admin/message", json={"action": "clear"}, headers=PIN)    # back early
    assert client.post("/api/next", json={}).json["entry"]["name"] == "Anna"


def test_a_break_ends_by_itself_and_survives_a_restart(tmp_path):
    clock = [1000.0]
    p = Party({"a": {}}, 2, tmp_path / "state.json", now=lambda: clock[0])
    p.add("Anna", "d1", "a")
    p.break_until = clock[0] + 600; p.save()
    q = Party.load(tmp_path / "state.json", {"a": {}}, 2, now=lambda: clock[0])
    assert q.next() is None                                                      # still on the break after a restart
    clock[0] += 601
    assert q.next()["name"] == "Anna"


def test_staff_can_switch_the_applause_off(client):
    applause = lambda: client.get("/api/state").json["rules"]["applause"]
    assert applause() is True                                      # on, also for a venue updating from before it existed
    assert client.post("/api/admin/settings", json={"applause": "no"}, headers=PIN).status_code == 400
    assert client.post("/api/admin/settings", json={"applause": False}).status_code == 403
    assert client.post("/api/admin/settings", json={"applause": False}, headers=PIN).status_code == 200
    assert applause() is False


def test_phones_cheer_the_singer_within_limits_and_staff_can_switch_cheers_off(client):
    client.post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "a-b"})
    assert client.post("/api/cheer", json={"device": "d2"}).json["error"] == "no_song"  # nobody on stage
    client.post("/api/next", json={})
    assert all(client.post("/api/cheer", json={"device": "d2"}).json["ok"] for _ in range(10))
    assert client.post("/api/cheer", json={"device": "d2"}).status_code == 429          # one phone can't flood it
    st = client.get("/api/state").json
    assert st["now_playing"]["cheers"] == 10 and st["cheers"] is True
    client.post("/api/admin/settings", json={"cheers": False}, headers=PIN)
    assert client.post("/api/cheer", json={"device": "d3"}).json["error"] == "cheers_off"
    assert client.get("/api/state").json["cheers"] is False


def test_staff_see_a_summary_of_the_night_and_the_tv_says_the_totals(client):
    for name, device in (("Anna", "d1"), ("Ben", "d2"), ("Cara", "d3")):
        client.post("/api/queue", json={"name": name, "device": device, "song_id": "a-b"})
    for i in range(3):
        np = client.post("/api/next", json={}).json["entry"]
        if i == 0:
            client.post("/api/cheer", json={"device": "d9"}); client.post("/api/cheer", json={"device": "d8"})
        client.post("/api/done", json={"id": np["id"], **({"error": "MEDIA_ERR"} if i == 2 else {})})  # the last one failed
    s = client.get("/api/admin/summary", headers=PIN).json
    assert s["songs"] == 2 and s["singers"] == 2                                 # a failed song isn't counted
    assert s["cheered"]["cheers"] == 2 and s["top"][0] == {"title": "B", "artist": "A", "count": 2}
    assert client.get("/api/admin/summary").status_code in (401, 403)            # staff only
    assert client.get("/api/state").json["event"]["sung"] == 2


def test_screens_that_follow_get_the_songs_words_and_where_the_tv_is(client, tmp_path):
    words = [{"start": 1, "end": 2, "text": "Hi there", "extra": "x", "words": [{"w": "Hi", "t": 1, "e": 1.4, "x": 0}]}]
    (tmp_path / "library" / "a-b" / "lyrics.json").write_text(json.dumps(words))
    assert client.get("/api/lyrics").status_code == 404                              # nobody on stage
    client.post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "a-b"})
    tv = {"X-Player": "tv-1"}
    np = client.post("/api/next", json={}, headers=tv).json["entry"]
    assert client.get("/api/lyrics").json == {"id": np["id"], "lines": [
        {"start": 1, "end": 2, "text": "Hi there", "words": [{"w": "Hi", "t": 1, "e": 1.4}]}]}  # the words and their times only
    assert client.get("/api/state").json["playhead"] is None                        # the TV hasn't said where it is
    client.get("/api/state", headers={**tv, "X-Playhead": f"12.5 {np['id']}"})
    ph = client.get("/api/state").json["playhead"]
    assert ph["id"] == np["id"] and ph["t"] == 12.5 and 0 <= ph["age"] < 1 and ph["running"] is True
    client.post("/api/admin/pause", json={"paused": True}, headers=PIN)
    assert client.get("/api/state").json["playhead"]["running"] is False
    client.get("/api/state", headers={**tv, "X-Playhead": f"nan {np['id']}"})       # a bad number is never passed on
    assert client.get("/api/state").json["playhead"] is None
    for page in ("/board", "/stage", "/preview"):
        assert client.get(page).status_code == 200


def test_a_new_night_takes_down_last_nights_message(client):
    client.post("/api/admin/message", json={"preset": "last_call"}, headers=PIN)   # no timer: up until cleared
    client.application.config["party"].event_date = "2000-01-01"                   # the PC stayed on overnight
    st = client.get("/api/state").json
    assert st["message"] is None and st["event"]["open"] is True


def test_last_nights_count_waits_until_the_night_is_over(tmp_path, monkeypatch):
    web, _, switched = night_venue(tmp_path, monkeypatch)
    c = web.test_client()
    assert c.post("/api/admin/goodnight", json={"action": "start", "hours": 2}, headers=PIN).json["ok"]
    assert c.get("/api/admin/health", headers=PIN).json["last_night"] is None         # not "0 songs" while it runs
    c.post("/api/admin/goodnight", json={"action": "cancel"}, headers=PIN)
    web.config["shutdown"]()


def test_staff_pick_who_dances_on_the_left_in_the_middle_and_on_the_right(client):
    save = lambda who: client.post("/api/admin/settings", json={"dancers": who}, headers=PIN).status_code
    now = lambda: client.get("/api/state").json["rules"]["dancers"]
    assert now() == ["", "", ""]  # somebody new for every song
    assert save(["monkey", "", "brew"]) == 200 and now() == ["monkey", "", "brew"]
    assert save(["monkey", "monkey", "monkey"]) == 200
    for wrong in (["monkey"], ["monkey", "", "nobody"], "monkey", [None, "", ""], ["", "", "", ""]):
        assert save(wrong) == 400 and now() == ["monkey"] * 3
