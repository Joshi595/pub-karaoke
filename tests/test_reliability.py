"""Regression coverage for unattended operation and the public listener boundary."""
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from werkzeug.test import Client
from werkzeug.wrappers import Response

import app
from operations import backup, completed_song, restore, token_digest


def song(folder, title="Ready"):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "song.json").write_text(json.dumps({"artist": "Test", "title": title, "duration": 1}))
    (folder / "lyrics.json").write_text("[]")
    for stem in ("instrumental.m4a", "vocals.m4a"):
        (folder / stem).write_bytes(b"audio fixture")


@pytest.fixture
def venue(tmp_path):
    (tmp_path / "settings.json").write_text(json.dumps({"pin": "999999", "wifi_name": "Pub", "wifi_password": "private-wifi",
                                                        "internet_link": False, "auto_download": False}))
    song(tmp_path / "library" / "test-ready")
    (tmp_path / "library" / "karafuncatalog.csv").write_text(
        "Id;Artist;Title;Year;Styles;Languages;Duo;Explicit\n"
        "1;Test;Ready;2000;Pop;English;0;0\n2;Test;Hidden;2000;Pop;German;0;1\n"
        "3;Test;New;2000;Pop;English;0;0\n")
    web = app.create_app(tmp_path)
    yield web, web.test_client(), Client(app.PublicIngress(web), Response)
    web.config["shutdown"]()


def guest(client):
    r = client.post("/api/guest")
    assert r.status_code == 200
    return {"X-Guest-Token": r.json["token"]}


@pytest.mark.parametrize("payload", [[1], "oops", 3, True, None])
@pytest.mark.parametrize("route", ["/api/queue", "/api/wish", "/api/admin/settings"])
def test_malformed_bodies_are_client_errors(venue, payload, route):
    _, local, _ = venue
    r = local.post(route, data=json.dumps(payload), content_type="application/json", headers={"X-Pin": "999999"})
    assert r.status_code == 400 and r.json["error"] == "bad_request"


@pytest.mark.parametrize("headers", [{}, {"Cf-Connecting-Ip": "127.0.0.1"}, {"X-Forwarded-For": "127.0.0.1", "X-Forwarded-Host": "localhost"}])
def test_public_listener_cannot_become_local(venue, headers):
    _, local, public = venue
    for route in ("/tv", "/print", "/library/test-ready/instrumental.m4a", "/library/test-ready/song.json"):
        assert public.get(route, headers=headers).status_code == 403
    for route in ("/api/next", "/api/done", "/api/filler", "/api/goodnight/cancel"):
        assert public.post(route, json={}, headers=headers).status_code == 403
    assert public.get("/api/state", headers=headers).json["wifi"]["password"] == ""
    assert local.get("/api/state").json["wifi"]["password"] == "private-wifi"
    assert local.get("/library/test-ready/instrumental.m4a").status_code == 200


def test_public_ownership_is_server_issued_and_recoverable(venue, tmp_path):
    _, _, public = venue
    assert public.post("/api/queue", json={"name": "A", "song_id": "test-ready", "device": "fake"}).status_code == 403
    owner = guest(public)
    entry = public.post("/api/queue", json={"name": "A", "song_id": "test-ready", "device": "fake"}, headers=owner).json
    assert entry["mine"]
    other = guest(public)
    assert not public.get("/api/state?device=fake", headers=other).json["queue"][0]["mine"]
    assert public.delete("/api/queue/" + entry["id"] + "?device=fake", headers=other).status_code == 403
    # A new hostname/browser recovers the same identity; the token is never in public state or persisted plaintext.
    result = public.post("/api/guest/recover", json={"code": owner["X-Guest-Token"]}, base_url="https://new-address.example")
    assert result.json["token"] == owner["X-Guest-Token"]
    saved = (tmp_path / "guests.json").read_text()
    assert owner["X-Guest-Token"] not in saved
    assert token_digest(owner["X-Guest-Token"]) in saved
    assert public.get("/api/state", headers=owner).json["queue"][0]["mine"]
    assert public.delete("/api/queue/" + entry["id"], headers=owner).status_code == 200


def test_credentials_survive_server_restart(venue, tmp_path):
    _, _, public = venue
    owner = guest(public)
    public.post("/api/queue", json={"name": "A", "song_id": "test-ready"}, headers=owner)
    restarted = app.create_app(tmp_path)
    try:
        c = Client(app.PublicIngress(restarted), Response)
        assert c.get("/api/state", headers=owner).json["queue"][0]["mine"]
    finally:
        restarted.config["shutdown"]()


def test_one_singer_per_ticket_keeps_their_limit_and_turn_when_renamed(venue, tmp_path, monkeypatch):
    _, local, public = venue
    local.post("/api/admin/settings", json={"songs_per_singer": 1}, headers={"X-Pin": "999999"})
    first, second = guest(public), guest(public)
    pick = lambda client, ticket, name: client.post("/api/queue", json={"name": name, "song_id": "test-ready"}, headers=ticket)

    entry = pick(public, first, "Anna").json
    assert pick(public, first, "Alias").json["error"] == "name_changed"
    assert public.post("/api/name", json={"name": "Anna B"}, headers=first).json["name"] == "Anna B"
    state = public.get("/api/state", headers=first).json
    assert state["guest_name"] == "Anna B" and state["queue"][0]["id"] == entry["id"]
    assert state["queue"][0]["name"] == "Anna B"
    assert public.get("/api/state", headers=second).json["guest_name"] is None
    monkeypatch.setattr(app, "karaoke_videos", lambda _: pytest.fail("A full ticket should be refused before lookup"))
    assert public.post("/api/wish", json={"text": "Test - Another", "name": "Anna B"}, headers=first).json["error"] == "limit"

    assert local.post("/api/next", json={}).json["entry"]["id"] == entry["id"]
    assert local.post("/api/done", json={"id": entry["id"]}).json["ok"]
    restarted = app.create_app(tmp_path)
    try:
        public_again = Client(app.PublicIngress(restarted), Response)
        assert pick(public_again, first, "New name").status_code == 200
        ben = pick(public_again, second, "Ben").json
        assert public_again.get("/api/state").json["next_up"]["id"] == ben["id"]
    finally:
        restarted.config["shutdown"]()


def test_filter_cannot_be_bypassed_at_submission(venue, tmp_path, monkeypatch):
    _, local, _ = venue
    monkeypatch.setattr(app, "has_synced_lyrics", lambda *_: pytest.fail("hidden song reached external lookup"))
    assert local.get("/api/search?q=Hidden").json["songs"] == []
    assert local.post("/api/queue", json={"name": "A", "catalog_id": "k2"}).json["error"] == "unknown_song"
    song(tmp_path / "library" / "test-hidden", "Hidden")
    local.get("/api/search?q=Ready")
    assert local.post("/api/queue", json={"name": "A", "song_id": "test-hidden"}).json["error"] == "unknown_song"
    assert local.post("/api/wish", json={"name": "A", "text": "Test - Hidden"}).json["error"] == "unknown_song"


def test_metadata_changes_and_incomplete_publication(venue, tmp_path):
    _, local, _ = venue
    path = tmp_path / "library" / "test-ready" / "song.json"
    data = json.loads(path.read_text()); data["help_vocals"] = 0.8; path.write_text(json.dumps(data))
    local.get("/api/browse?shelf=ready")
    local.post("/api/queue", json={"name": "A", "song_id": "test-ready"})
    assert local.post("/api/next", json={}).json["entry"]["help_vocals"] == 0.8
    broken = tmp_path / "library" / "broken"; broken.mkdir(); (broken / "song.json").write_text('{"artist":"Broken","title":"Song"}')
    assert not completed_song(broken)
    assert len(local.get("/api/browse?shelf=ready").json["songs"]) == 1
    song(broken, "Recovered")
    assert len(local.get("/api/browse?shelf=ready").json["songs"]) == 2


def test_event_close_reopen_and_reset(venue):
    web, local, public = venue
    pin = {"X-Pin": "999999"}; owner = guest(public)
    add = lambda: public.post("/api/queue", json={"name": "A", "song_id": "test-ready"}, headers=owner)
    local.post("/api/admin/event", json={"action": "close"}, headers=pin)
    assert add().json["error"] == "event_closed"
    local.post("/api/admin/event", json={"action": "open"}, headers=pin)
    assert add().status_code == 200
    entry = local.post("/api/next", json={}).json["entry"]
    assert local.post("/api/admin/event", json={"action": "start"}, headers=pin).json["error"] == "song_playing"
    local.post("/api/done", json={"id": entry["id"]})
    local.post("/api/admin/event", json={"action": "start"}, headers=pin)
    assert web.config["party"].sung == [] and web.config["party"].queue == []


def test_the_night_changes_over_at_6_am_by_the_pcs_clock_once_the_song_ends(venue):
    web, local, _ = venue  # the PC's own clock and time zone: a venue anywhere, no time zone list to install
    party = web.config["party"]
    before = datetime(2026, 11, 5, 5, 59).timestamp()
    assert not any(line.startswith("tzdata") for line in Path("requirements.txt").read_text(encoding="utf-8").splitlines())
    party.now = lambda: before; party.new_event()
    local.post("/api/queue", json={"name": "A", "song_id": "test-ready"})
    entry = local.post("/api/next", json={}).json["entry"]
    party.now = lambda: before + 120
    assert local.get("/api/state").json["event"]["date"] == "2026-11-04"
    local.post("/api/done", json={"id": entry["id"]})
    assert local.get("/api/state").json["event"]["date"] == "2026-11-05"
    assert party.sung == []


def test_storage_limit_blocks_requested_jobs(venue, monkeypatch):
    web, local, _ = venue
    web.config["party"].can_make = True
    monkeypatch.setattr(app, "library_gb", lambda _: 1000)
    web.config["storage"](fresh=True)  # the disk filled up since the start, and was measured since
    assert local.post("/api/queue", json={"name": "A", "catalog_id": "k3"}).json["error"] == "storage_full"
    assert local.post("/api/wish", json={"name": "A", "text": "New - Song"}).json["error"] == "storage_full"
    assert local.post("/api/queue", json={"name": "A", "song_id": "test-ready"}).status_code == 200


def test_completion_retries_cannot_finish_a_different_singer(venue):
    _, local, _ = venue
    for name in ("A", "B"):
        local.post("/api/queue", json={"name": name, "song_id": "test-ready"})
    first = local.post("/api/next", json={}).json["entry"]
    assert local.post("/api/done", json={"id": first["id"]}).json["ok"]
    second = local.post("/api/next", json={}).json["entry"]
    assert not local.post("/api/done", json={"id": first["id"]}).json["ok"]
    assert local.get("/api/state").json["now_playing"]["id"] == second["id"]


def test_backup_restore_and_retention(tmp_path, monkeypatch):
    monkeypatch.setattr(app.shutil, "disk_usage", lambda _: SimpleNamespace(free=20 * 10**9))
    (tmp_path / "settings.json").write_text('{"pin":"private"}')
    song(tmp_path / "library" / "test-ready")
    archive = backup(tmp_path, include_library=True)
    (tmp_path / "settings.json").write_text("{}")
    restore(tmp_path, archive, include_library=True)
    assert json.loads((tmp_path / "settings.json").read_text())["pin"] == "private"
    assert completed_song(tmp_path / "backups" / "library" / "test-ready")
    for _ in range(10): backup(tmp_path)
    assert len(list((tmp_path / "backups").glob("*.zip"))) == 7


def test_backup_rejects_path_traversal(tmp_path):
    import zipfile
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad, "w") as z: z.writestr("../settings.json", "{}")
    with pytest.raises(ValueError): restore(tmp_path, bad)


def test_default_pin_rotation_is_backed_up(tmp_path):
    from run_karaoke import prepare
    (tmp_path / "settings.json").write_text('{"pin":"1234","pub_name":"Pub"}')
    prepare(tmp_path)
    new = json.loads((tmp_path / "settings.json").read_text())
    assert new["pin"] != "1234" and len(new["pin"]) == 6 and new["pub_name"] == "Pub"
    assert list((tmp_path / "backups").glob("*.zip"))
    prepare(tmp_path)
    assert json.loads((tmp_path / "settings.json").read_text())["pin"] == new["pin"]


def test_sixty_phones_remain_responsive_during_slow_search(venue, monkeypatch):
    web, local, public = venue
    web.config["party"].can_make = True
    web.config["settings"]["min_free_gb"] = 0
    release, started = threading.Event(), threading.Event()
    def slow(*_):
        started.set(); release.wait(5); return True
    monkeypatch.setattr(app, "has_synced_lyrics", slow)
    # these phones have no address, so the app looks up this PC's own name: GitHub's Macs take about 35 s for that
    monkeypatch.setattr(app.socket, "gethostbyname_ex", lambda name: (name, [], ["127.0.0.1"]))
    owner = guest(public)
    with ThreadPoolExecutor(max_workers=16) as pool:
        pending = pool.submit(lambda: public.post("/api/queue", json={"name": "New", "catalog_id": "k3"}, headers=owner))
        assert started.wait(2)
        t0 = time.monotonic()
        statuses = list(pool.map(lambda _: Client(public.application, Response).get("/api/state").status_code, range(60)))
        assert statuses == [200] * 60 and time.monotonic() - t0 < 3
        assert local.get("/api/health").json["ok"]
        assert local.post("/api/admin/check", headers={"X-Pin": "999999"}).status_code == 200
        release.set(); assert pending.result().status_code == 200


def test_submission_rate_limit(venue):
    _, _, public = venue
    owner = guest(public)
    for _ in range(5):
        response = public.post("/api/queue", json={"name": "Singer", "song_id": "test-ready"}, headers=owner)
        assert response.status_code == 200
        assert public.delete("/api/queue/" + response.json["id"], headers=owner).status_code == 200
    response = public.post("/api/queue", json={"name": "Singer", "song_id": "test-ready"}, headers=owner)
    assert response.status_code == 429


@pytest.mark.parametrize("csv_text", ["Id;Song;Singer\n1;Ready;Test\n", "Id;Title;Artist;Year;Styles;Languages;Duo;Explicit\n1;Only;Three\n",
                                      b"\xff\xfe\x00broken"])
def test_a_song_list_in_another_shape_does_not_stop_the_app(tmp_path, capsys, csv_text):
    song(tmp_path / "library" / "test-ready")
    path = tmp_path / "library" / "karafuncatalog.csv"
    path.write_bytes(csv_text) if isinstance(csv_text, bytes) else path.write_text(csv_text)
    web = app.create_app(tmp_path)
    try:
        assert "song list" in capsys.readouterr().out
        assert [s["slug"] for s in web.test_client().get("/api/browse?shelf=ready").json["songs"]] == ["test-ready"]
    finally: web.config["shutdown"]()


def test_a_new_song_waiting_for_a_slow_search_does_not_hold_up_the_tv(venue, monkeypatch, tmp_path):
    import catalog
    web, local, public = venue
    searching, release = threading.Event(), threading.Event()
    real = catalog.Catalog.search
    def slow(self, *a, **kw):
        searching.set(); release.wait(10)
        return real(self, *a, **kw)
    monkeypatch.setattr(catalog.Catalog, "search", slow)
    with ThreadPoolExecutor(3) as pool:
        first = pool.submit(public.get, "/api/search?q=ready")
        assert searching.wait(5)
        song(tmp_path / "library" / "test-new", "New")  # made meanwhile: the next search loads the library again
        second = pool.submit(public.get, "/api/search?q=new")
        time.sleep(0.3)
        state = pool.submit(local.get, "/api/state")
        try:
            assert state.result(timeout=2).status_code == 200
        finally:
            release.set()
        assert first.result().status_code == second.result().status_code == 200


def test_the_library_is_read_once_however_many_phones_search(venue, monkeypatch, tmp_path):
    web, _, public = venue
    reads, real = [], app.load_songs
    def counted(library):
        reads.append(1); time.sleep(0.3)
        return real(library)
    monkeypatch.setattr(app, "load_songs", counted)
    song(tmp_path / "library" / "test-new", "New")
    with ThreadPoolExecutor(4) as pool:
        assert {r.status_code for r in pool.map(lambda q: public.get(f"/api/search?q={q}"), "abcd")} == {200}
    assert len(reads) == 1


def test_the_backup_job_reports_any_error_and_carries_on(venue, monkeypatch):
    web, local, _ = venue
    def broken(root):
        raise RuntimeError("something nobody expected")
    monkeypatch.setattr(app, "backup_library", broken)
    web.config["start_maintenance"]()
    until = time.monotonic() + 5
    while time.monotonic() < until and not local.get("/api/admin/health", headers={"X-Pin": "999999"}).json["backup"]["error"]:
        time.sleep(0.05)
    assert "something nobody expected" in local.get("/api/admin/health", headers={"X-Pin": "999999"}).json["backup"]["error"]


def test_a_library_backup_with_a_mistyped_free_space_setting_still_runs(tmp_path, monkeypatch):
    from operations import backup_library
    monkeypatch.setattr(app.shutil, "disk_usage", lambda _: SimpleNamespace(free=20 * 10**9))
    song(tmp_path / "library" / "test-ready")
    (tmp_path / "settings.json").write_text(json.dumps({"min_free_gb": "lots"}))
    backup_library(tmp_path)
    assert (tmp_path / "backups" / "library" / "test-ready" / "song.json").exists()


def test_one_bad_display_value_falls_back_alone(tmp_path, capsys):
    (tmp_path / "settings.json").write_text(json.dumps({"pin": "999999", "display": {"layout": "scroll", "size": "XXL", "dots": False}}))
    web = app.create_app(tmp_path)
    try:
        display = web.test_client().get("/api/state").json["display"]
        assert (display["layout"], display["size"], display["dots"]) == ("scroll", "L", False)
        assert "display.size" in capsys.readouterr().out
    finally: web.config["shutdown"]()


def recover_from(public, address):
    return public.post("/api/guest/recover", json={"code": "x"}, environ_base={"REMOTE_ADDR": address}).json["error"]


def test_a_full_rate_table_makes_room_instead_of_refusing_everyone(venue, monkeypatch):
    monkeypatch.setattr(app, "RATE_TABLE", 3)
    _, _, public = venue
    assert [recover_from(public, f"10.0.0.{i}") for i in range(5)] == ["bad_recovery"] * 5


def test_ipv6_addresses_are_limited_by_their_network(venue):
    _, _, public = venue  # one phone network hands out a whole /64: ten recovery tries per minute for all of it
    tries = [recover_from(public, f"2001:db8:0:1::{i:x}") for i in range(11)]
    assert tries == ["bad_recovery"] * 10 + ["busy"]
    assert recover_from(public, "2001:db8:0:2::1") == "bad_recovery"


def test_worker_timeout_restarts_and_allows_the_next_song(tmp_path, monkeypatch):
    import subprocess
    from test_app import FAKE_MAKER
    (tmp_path / "settings.json").write_text(json.dumps({"pin": "999999", "auto_download": False,
        "internet_link": False, "maker_timeout_seconds": 0.5, "min_free_gb": 0}))
    (tmp_path / "make_songs.py").write_text(FAKE_MAKER)
    maker = tmp_path / app.MAKER_PY; maker.parent.mkdir(parents=True); maker.write_text("")
    launch = subprocess.Popen
    monkeypatch.setattr(app.subprocess, "Popen", lambda args, **kw: launch(
        [sys.executable, *args[1:]] if str(args[0]) == str(maker) else args, **kw))
    monkeypatch.setattr(app, "karaoke_videos", lambda _: [])
    web = app.create_app(tmp_path); c = web.test_client()
    try:
        c.post("/api/wish", json={"name": "Slow", "text": "Slow - Song"})
        until = time.monotonic() + 10
        while time.monotonic() < until and c.get("/api/state").json["queue"]:
            time.sleep(0.1)
        assert not c.get("/api/state").json["queue"]
        health = c.get("/api/admin/health", headers={"X-Pin": "999999"}).json
        assert "timeout" in health["worker"]["last_error"]
        c.post("/api/wish", json={"name": "Fast", "text": "Good - Song"})
        until = time.monotonic() + 10
        while time.monotonic() < until:
            rows = c.get("/api/state").json["queue"]
            if rows and rows[0]["status"] == "ready": break
            time.sleep(0.1)
        assert rows[0]["status"] == "ready"
        assert (tmp_path / "received.txt").read_text().splitlines().count("Slow - Song") == 2
    finally: web.config["shutdown"]()


def test_incomplete_song_is_rebuilt_instead_of_skipped(tmp_path, monkeypatch):
    import make_songs
    broken = tmp_path / "library" / "test-broken"; broken.mkdir(parents=True)
    (broken / "song.json").write_text('{"artist":"Test","title":"Broken"}')
    def reached_lookup(*_): raise RuntimeError("rebuild reached lyric lookup")
    monkeypatch.setattr(make_songs, "fetch_lrclib", reached_lookup)
    with pytest.raises(RuntimeError, match="rebuild reached"):
        make_songs.make_song({"artist": "Test", "title": "Broken"}, tmp_path / "library", tmp_path / "work", None)


def test_guest_preparation_cannot_ignore_a_full_library(tmp_path, monkeypatch):
    import subprocess
    from test_app import FAKE_MAKER
    (tmp_path / "settings.json").write_text(json.dumps({"pin": "999999", "auto_download": False, "internet_link": False, "min_free_gb": 0}))
    (tmp_path / "make_songs.py").write_text(FAKE_MAKER.replace("time.sleep(20)", "time.sleep(0.7)"))
    maker = tmp_path / app.MAKER_PY; maker.parent.mkdir(parents=True); maker.write_text("")
    launch = subprocess.Popen
    monkeypatch.setattr(app.subprocess, "Popen", lambda args, **kw: launch(
        [sys.executable, *args[1:]] if str(args[0]) == str(maker) else args, **kw))
    monkeypatch.setattr(app, "karaoke_videos", lambda _: [])
    used = [0]
    monkeypatch.setattr(app, "library_gb", lambda _: used[0])
    web = app.create_app(tmp_path); c = web.test_client()
    try:
        c.post("/api/wish", json={"name": "Slow", "text": "Slow - Song"})
        received = tmp_path / "received.txt"
        until = time.monotonic() + 5
        while not received.exists() and time.monotonic() < until: time.sleep(0.02)
        assert received.exists()
        assert c.post("/api/wish", json={"name": "Good", "text": "Good - Song"}).status_code == 200
        used[0] = 1000
        time.sleep(1)
        assert "Good - Song" not in received.read_text()
        used[0] = 0
        c.post("/api/admin/settings", json={"auto_download": False}, headers={"X-Pin": "999999"})
        until = time.monotonic() + 5
        while "Good - Song" not in received.read_text() and time.monotonic() < until: time.sleep(0.05)
        assert "Good - Song" in received.read_text()
    finally: web.config["shutdown"]()


def test_real_server_keeps_public_and_private_listeners_separate(tmp_path):
    import socket
    import subprocess
    import urllib.request
    import urllib.error
    from operations import process_options, stop_process
    held = []
    for _ in range(2):
        s = socket.socket(); s.bind(("127.0.0.1", 0)); held.append(s)
    ports = [s.getsockname()[1] for s in held]
    for s in held: s.close()
    (tmp_path / "settings.json").write_text(json.dumps({"pin": "999999", "port": ports[0], "guest_port": ports[1],
        "internet_link": False, "auto_download": False, "wifi_password": "private"}))
    code = "import sys; from pathlib import Path; from run_karaoke import serve; serve(Path(sys.argv[1]))"
    p = subprocess.Popen([sys.executable, "-c", code, str(tmp_path)], cwd=Path(__file__).parents[1],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **process_options())
    local, public = [f"http://127.0.0.1:{port}" for port in ports]
    def read(base, path):
        with urllib.request.urlopen(base + path, timeout=1) as r: return json.load(r)
    try:
        until = time.monotonic() + 10
        while time.monotonic() < until:
            try:
                if read(public, "/api/health")["ok"]: break
            except OSError: time.sleep(0.1)
        assert read(local, "/api/state")["wifi"]["password"] == "private"
        assert read(public, "/api/state")["wifi"]["password"] == ""
        request = urllib.request.Request(public + "/api/next", data=b"{}", headers={"Content-Type": "application/json"})
        with pytest.raises(urllib.error.HTTPError) as e: urllib.request.urlopen(request, timeout=1)
        assert e.value.code == 403
    finally: stop_process(p)


def test_unreadable_settings_come_back_from_the_newest_backup(tmp_path):
    (tmp_path / "settings.json").write_text(json.dumps({"pin": "482915", "pub_name": "Backed Up"}))
    backup(tmp_path)
    (tmp_path / "settings.json").write_text('{"pin": "482915", "pub_name": "Typo",}')  # a trailing comma in Notepad
    path = app.ensure_settings(tmp_path)
    assert json.loads(path.read_text(encoding="utf-8")) == {"pin": "482915", "pub_name": "Backed Up"}
    assert len(list(tmp_path.glob("settings.json.broken-*"))) == 1  # the staff's edit is kept, not thrown away


def test_unreadable_settings_without_a_backup_start_fresh_with_a_private_pin(tmp_path):
    (tmp_path / "settings.json").write_bytes(b"")  # a power cut in the middle of a write
    settings = json.loads(app.ensure_settings(tmp_path).read_text(encoding="utf-8"))
    assert len(settings["pin"]) == 6 and settings["pin"] != "1234"


def test_wrong_kinds_of_values_fall_back_to_defaults(tmp_path):
    (tmp_path / "settings.json").write_text(json.dumps({
        "pin": "999999", "internet_link": False, "auto_download": False,
        "songs_per_singer": "2", "nights": "every friday", "wifi_name": 5, "look": "disco"}))
    song(tmp_path / "library" / "test-ready")
    web = app.create_app(tmp_path)
    try:
        c = web.test_client()
        assert c.post("/api/queue", json={"name": "Ana", "device": "d", "song_id": "test-ready"}).status_code == 200
        state = c.get("/api/state").json
        assert state["songs_per_singer"] == 2 and state["nights"] == [] and state["look"]["look"] == "stage"
        assert state["wifi"]["name"] == ""
    finally:
        web.config["shutdown"]()


def test_damaged_support_files_do_not_break_startup_or_the_stage(tmp_path):
    (tmp_path / "work").mkdir()
    (tmp_path / "backups").mkdir()
    files = {"settings.json": {"pin": "999999", "internet_link": False, "auto_download": False, "upnext_seconds": float("nan")},
             "history.json": {"bad": 4}, "catalog-status.json": ["bad"], "guests.json": {"bad": 1},
             "backups/last-success.json": []}
    for path, data in files.items():
        (tmp_path / path).write_text(json.dumps(data), encoding="utf-8")
    folder = tmp_path / "library" / "test-ready"
    song(folder)
    meta = json.loads((folder / "song.json").read_text(encoding="utf-8"))
    meta.update(duration=float("inf"), sync="damaged")
    (folder / "song.json").write_text(json.dumps(meta), encoding="utf-8")
    web = app.create_app(tmp_path)
    try:
        c = web.test_client()
        assert c.post("/api/guest").status_code == 200 and c.get("/api/browse?shelf=here").status_code == 200
        assert c.post("/api/queue", json={"name": "Anna", "song_id": "test-ready"}).status_code == 200
        assert c.post("/api/next", json={}).json["entry"]["duration"] is None
        state = c.get("/api/state")
        assert state.json["upnext_seconds"] == 15 and b"NaN" not in state.data and b"Infinity" not in state.data
        assert c.post("/api/admin/nudge", json={"delta": 0.1}, headers={"X-Pin": "999999"}).status_code == 200
    finally:
        web.config["shutdown"]()


def test_a_blank_pin_never_opens_the_staff_page(tmp_path):
    (tmp_path / "settings.json").write_text(json.dumps({"pin": "", "internet_link": False, "auto_download": False}))
    web = app.create_app(tmp_path)
    try:
        assert web.test_client().post("/api/admin/check", headers={"X-Pin": ""}).status_code == 409
    finally:
        web.config["shutdown"]()


def test_an_idle_lobby_writes_nothing(tmp_path):
    party = app.Party({}, path=tmp_path / "state.json")
    party.next()  # the TV asks about once a second all night
    assert not (tmp_path / "state.json").exists()


def test_a_taken_tv_link_port_does_not_stop_the_app(tmp_path, monkeypatch, capsys):
    import tv_link
    async def taken(*a, **kw):
        raise OSError("address already in use")
    monkeypatch.setattr(tv_link, "listen", taken)
    with tv_link.running_link(tmp_path, 5000):
        pass  # guests and a local TV carry on
    assert "TV link not started" in capsys.readouterr().out


def test_one_phone_cannot_fill_the_queue_with_invented_names(venue):
    _, local, _ = venue
    names = [f"Singer {i}" for i in range(8)]
    results = [local.post("/api/queue", json={"name": n, "device": "one-phone", "song_id": "test-ready"}) for n in names]
    assert results[0].status_code == 200
    assert all(r.status_code == 400 and r.json["error"] == "name_changed" for r in results[1:])


def test_a_full_guest_book_makes_room_instead_of_refusing_everyone(tmp_path):
    now = time.time()
    book = {token_digest(f"guest-{i:040d}"): {"device": f"d{i}", "at": now - 3600 + i} for i in range(5000)}
    (tmp_path / "guests.json").write_text(json.dumps(book))
    (tmp_path / "settings.json").write_text(json.dumps({"pin": "999999", "internet_link": False, "auto_download": False}))
    web = app.create_app(tmp_path)
    try:
        assert Client(app.PublicIngress(web), Response).post("/api/guest").status_code == 200
        kept = json.loads((tmp_path / "guests.json").read_text())
        assert len(kept) == 5000 and token_digest(f"guest-{0:040d}") not in kept  # the oldest made room
    finally:
        web.config["shutdown"]()


def test_api_failures_answer_in_json(venue):
    _, local, _ = venue
    assert local.get("/api/nope").json == {"error": "not_found"}
    assert local.get("/api/queue").status_code == 405 and local.get("/api/queue").json["error"] == "bad_request"
    assert local.delete("/api/queue/nobody?device=x").status_code == 404


def test_special_nights_make_room_and_leap_days_come_back():
    feb29 = [{"date": "2028-02-29", "look": "halloween", "yearly": True}]
    assert app.night_look(feb29, app.date(2029, 2, 28)) == "halloween"
    assert app.night_look(feb29, app.date(2032, 2, 28)) == ""  # a leap year has its own 29th


def test_the_windows_package_carries_the_whole_app(tmp_path):
    import importlib.util
    import hashlib
    import zipfile
    spec = importlib.util.spec_from_file_location("package", Path("windows/package.py"))
    package = importlib.util.module_from_spec(spec); spec.loader.exec_module(package)
    modules = {p.name for p in Path(".").glob("*.py")}
    assert modules <= set(package.FILES)  # a new module left out would break every venue that updates
    package.build(Path(".").resolve(), tmp_path)
    zipped = (tmp_path / "pub-karaoke-windows.zip").read_bytes()
    names = zipfile.ZipFile(tmp_path / "pub-karaoke-windows.zip").namelist()
    assert {"app.py", "static/look.js", "static/backdrop.js", "static/themes.js", "windows/pub-pc.ps1"} <= set(names)
    assert not any("p5" in n for n in names)  # the scenes draw on the graphics chip: the old sketch library is gone
    assert not any(n.startswith(("tests/", "library/", "backups/")) or n == "settings.json" for n in names)
    marker = (tmp_path / "Setup-Pub-PC.bat").read_text(encoding="ascii").splitlines()[-1].split()
    assert marker[:2] == ["#", "PUBPACKAGE"] and marker[2] == hashlib.sha256(zipped).hexdigest()


@pytest.mark.parametrize("bad", [{"port": "5000"}, {"port": 70000}, {"guest_port": True}, {"guest_port": 5000}, {"port": 0}])
def test_a_mistyped_port_stops_with_a_clear_message(bad):
    from run_karaoke import ports
    with pytest.raises(SystemExit, match="settings.json"):
        ports(bad)
    assert ports({}) == (5000, 5001) and ports({"port": 8000, "guest_port": 8001}) == (8000, 8001)


def test_the_song_backup_lets_deleted_songs_go_but_never_empties_itself(tmp_path):
    import shutil
    from operations import backup_library
    for name in ("a", "b", "c"):
        song(tmp_path / "library" / name)
    (tmp_path / "settings.json").write_text(json.dumps({"min_free_gb": 0}))
    mirrored = lambda: sorted(p.name for p in (tmp_path / "backups" / "library").iterdir() if p.is_dir())
    backup_library(tmp_path)
    shutil.rmtree(tmp_path / "library" / "c")  # staff deleted a badly made song
    backup_library(tmp_path)
    assert mirrored() == ["a", "b"]
    for name in ("a", "b"):  # the library is lost: the backup is all there is
        shutil.rmtree(tmp_path / "library" / name)
    backup_library(tmp_path)
    assert mirrored() == ["a", "b"]


def test_the_setup_scripts_and_ci_install_the_same_versions():
    import re
    root = Path(__file__).parents[1]
    text = {name: (root / name).read_text(encoding="utf-8") for name in ("setup.sh", "setup.bat", ".github/workflows/security.yml")}
    torch = {name: set(re.findall(r"torch(?:audio)?==[\d.]+", t)) for name, t in text.items()}
    assert torch["setup.sh"] == torch["setup.bat"] == torch[".github/workflows/security.yml"] and len(torch["setup.sh"]) == 2
    separator = {name: set(re.findall(r'SEPARATOR=([\d.]+)|audio-separator==([\d.]+)', t)) for name, t in text.items()}
    versions = {name: {v for pair in found for v in pair if v} for name, found in separator.items()}
    assert versions["setup.sh"] == versions["setup.bat"] == versions[".github/workflows/security.yml"]
    ceiling = {name: re.findall(r'onnxruntime-gpu<([\d.]+)', t) for name, t in text.items() if name != ".github/workflows/security.yml"}
    audited = re.findall(r"onnxruntime-gpu==(\d+)\.(\d+)", text[".github/workflows/security.yml"])
    assert ceiling["setup.sh"] == ceiling["setup.bat"] == ["1.27"] and audited == [("1", "26")]  # audited = what installs
    assert "3, 11" in text["setup.sh"] and "3, 14" in text["setup.sh"]  # one Python range: 3.11 to 3.13
    assert "(3.12 3.13 3.11)" in text["setup.bat"]
    assert 'target-version = "py311"' in (root / "pyproject.toml").read_text(encoding="utf-8")


@pytest.mark.skipif(sys.platform == "win32", reason="Windows keeps it private by its folder (LOCALAPPDATA), not file modes")
def test_an_older_tv_link_key_is_made_private_on_start(tmp_path, monkeypatch):
    import tv_link
    (tmp_path / ".pub-tv").mkdir()
    key = tmp_path / ".pub-tv" / "host_key"
    key.write_text("an older key"); key.chmod(0o644)
    async def taken(*a, **kw):
        raise OSError("address already in use")
    monkeypatch.setattr(tv_link, "listen", taken)
    with tv_link.running_link(tmp_path, 5000):
        pass
    assert key.stat().st_mode & 0o077 == 0


def test_staff_see_when_the_tv_link_has_stopped(tmp_path, monkeypatch):
    import tv_link
    async def taken(*a, **kw):
        raise OSError("address already in use")
    monkeypatch.setattr(tv_link, "listen", taken)
    with tv_link.running_link(tmp_path, 5000) as alive:
        assert alive() is False
    (tmp_path / "settings.json").write_text(json.dumps({"pin": "999999", "internet_link": False, "auto_download": False}))
    web = app.create_app(tmp_path)
    health = lambda: web.test_client().get("/api/admin/health", headers={"X-Pin": "999999"}).json["tv"]["link"]
    assert health() is None  # no laptop at the TV: nothing to report
    web.config["tv_link"] = lambda: False
    assert health() is False
    web.config["shutdown"]()


@pytest.mark.parametrize("preset", ["empty", "busy", "closed", "paused", "failed-song", "long-names", "making"])
def test_the_demo_venue_builds_every_preset(tmp_path, monkeypatch, preset):
    sys.path.insert(0, str(Path(__file__).parent))
    import demo_venue
    monkeypatch.setattr(demo_venue, "tone", lambda path, seconds: path.write_bytes(b"audio fixture"))
    monkeypatch.setattr(app.subprocess, "Popen", app.subprocess.Popen)  # the "making" preset swaps it; undone after
    web = demo_venue.build(tmp_path, preset)
    try:
        st = web.test_client().get("/api/state").json
        assert st["event"]["open"] is (preset != "closed") and st["paused"] is (preset == "paused")
        assert bool(st["now_playing"]) is (preset in ("busy", "paused", "failed-song", "long-names"))
        assert (len(st["queue"]) > 0) is (preset not in ("empty", "closed"))
        assert web.test_client().get("/api/admin/health", headers={"X-Pin": demo_venue.PIN}).status_code == 200
    finally:
        web.config["shutdown"]()


def test_setup_ends_by_showing_the_staff_page_and_its_pin(tmp_path, monkeypatch):
    import app
    app.ensure_settings(tmp_path)
    monkeypatch.setattr(app, "lan_ip", lambda: "192.168.1.20")
    pin = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))["pin"]
    text = app.setup_summary(tmp_path)
    assert f"Staff PIN: {pin}" in text and "http://localhost:5001/admin" in text and "http://192.168.1.20:5001/admin" in text
    root = Path(__file__).resolve().parents[1]
    scripts = {name: (root / name).read_text(encoding="utf-8") for name in ("setup.bat", "setup.sh")}
    assert all("app.setup_summary('.')" in text for text in scripts.values())
    assert "Python 3.12 is installed." not in scripts["setup.bat"]  # said even when installing it had failed


def test_one_version_number_everywhere(venue):
    import importlib.util, re
    import app
    _, local, _ = venue
    root = Path(__file__).resolve().parents[1]
    assert re.fullmatch(r"\d+\.\d+\.\d+", app.VERSION)
    assert local.get("/api/health").json["version"] == app.VERSION == local.get("/api/state").json["app_version"]
    assert f"## {app.VERSION} " in (root / "CHANGELOG.md").read_text(encoding="utf-8")  # what changed, for venues
    release = (root / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "VERSION = " in release and "GITHUB_REF_NAME#v" in release  # a tag that differs from app.VERSION is refused
    spec = importlib.util.spec_from_file_location("package", root / "windows" / "package.py")
    package = importlib.util.module_from_spec(spec); spec.loader.exec_module(package)
    assert "CHANGELOG.md" in package.FILES
    for page, script in (("admin.html", "admin.js"), ("print.html", "print.js")):
        assert "app_version" in (root / "static" / script).read_text(encoding="utf-8"), page


def test_staff_set_the_guest_wifi_and_the_nights_timings(venue):
    web, local, public = venue
    staff = {"X-Pin": "999999"}
    save = lambda **kw: public.post("/api/admin/settings", json=kw, headers=staff)
    assert public.get("/api/state").json["wifi"] == {"name": "Pub", "password": "", "has_password": True}  # never to a phone
    assert save(wifi_name="Pub Guests", wifi_password="sing it loud 2").json["ok"]  # spaces are part of a password
    assert local.get("/api/state").json["wifi"]["password"] == "sing it loud 2"  # the TV and the table cards get it
    assert save(wifi_password="").json["ok"] and public.get("/api/state").json["wifi"]["has_password"] is False  # open
    for bad in ({"wifi_name": "x" * 33}, {"wifi_password": "x" * 64}, {"wifi_name": "tab\there"}, {"interlude_seconds": 61},
                {"upnext_seconds": 4}, {"max_wait_seconds": 601}):
        assert save(**bad).status_code == 400, bad
    assert save(upnext_seconds=20, max_wait_seconds=120, interlude_seconds=0).json["ok"]  # 0: no interlude card
    s = public.get("/api/state").json
    assert (s["upnext_seconds"], s["interlude_seconds"], s["rules"]["max_wait_seconds"]) == (20, 0, 120)


def test_a_short_wifi_password_in_settings_json_survives_an_update(tmp_path):
    (tmp_path / "settings.json").write_text(json.dumps({"pin": "999999", "wifi_name": "Pub", "wifi_password": "1234"}))
    web = app.create_app(tmp_path)  # WPA wants 8 or more, but it is the venue's network: kept as it is
    assert web.test_client().get("/api/state").json["wifi"]["password"] == "1234"
    web.config["shutdown"]()


def test_every_page_shares_the_design_tokens():
    import re
    static = Path(__file__).resolve().parents[1] / "static"
    for page in ("guest", "admin", "tv", "print"):
        html = (static / f"{page}.html").read_text(encoding="utf-8")
        assert html.index("tokens.css") < html.index("looks.css") < html.index(f"/{page}.css"), page
    for sheet in ("guest.css", "admin.css"):
        css = (static / sheet).read_text(encoding="utf-8")
        raw = [c for c in re.findall(r"#[0-9A-Fa-f]{3,8}\b", css) if c != "#000"]  # #000 only shapes the ticket's mask
        assert not raw and "999px" not in css and "var(--radius)" not in css, f"{sheet}: use the roles and tokens, not {raw}"


def test_pages_phones_open_run_on_older_iphones():
    """CONTRIBUTING: phone code uses look.js's timeout(), not AbortSignal.timeout (iOS 16), and no Object.hasOwn
    (iOS 15.4). The TV's script counts: guests' phones and tablets open it as /board and /preview."""
    static = Path(__file__).resolve().parents[1] / "static"
    wrong = [f"{name}:{n}" for name in ("guest.js", "stage.js", "tv.js", "themes.js", "backdrop.js", "words.js")
             for n, line in enumerate((static / name).read_text(encoding="utf-8").splitlines(), 1)
             if "AbortSignal.timeout(" in line or "Object.hasOwn(" in line]
    assert not wrong, wrong


def test_the_tv_window_belongs_on_the_tv_and_returns_when_the_plug_is_back():
    from run_karaoke import tv_screen
    desk, tv, other = (0, 0, 1536, 864, True), (1920, 0, 3840, 1080, False), (-1920, 0, 0, 1080, False)
    both, alone = {"D1": desk, "D2": tv}, {"D1": desk}
    assert tv_screen(both, None, None, "D1") == ("D2", True)             # it opens on the laptop: to the TV
    assert tv_screen(both, None, "D1", "D1") == ("D1", False)            # the TV is the main screen (TV_X=0): left alone
    assert tv_screen(both, both, "D2", "D2") == ("D2", False)
    assert tv_screen(both, both, "D2", "D1") == ("D1", False)            # staff dragged it over: it stays there
    assert tv_screen(alone, both, "D2", "D1") == ("D2", False)           # the plug came loose: Windows moved it
    assert tv_screen(alone, alone, "D2", "D1") == ("D2", False)          # its place is remembered
    assert tv_screen(both, alone, "D2", "D1") == ("D2", True)            # back: to the TV again
    assert tv_screen({"D1": desk, "D7": other}, alone, "D2", "D1") == ("D7", True)  # under a new name, on the other side
    assert tv_screen(alone, None, None, "D1") == (None, False) == tv_screen(alone, alone, None, "D1")  # one screen
    assert tv_screen(both, alone, None, "D1") == ("D2", True)            # a TV plugged in during the night


@pytest.mark.parametrize("asked, installed, opens, profile", [
    ("brave", ("msedge", "brave-browser"), "brave-browser", ".tv-profile-brave"),
    ("", ("msedge", "brave-browser"), "msedge", ".tv-profile"),         # nobody asked for it: Edge, as always
    ("brave", ("msedge",), "msedge", ".tv-profile"),                    # asked for but not installed: the night goes on
])
def test_a_venue_can_have_the_tv_in_brave(tmp_path, monkeypatch, asked, installed, opens, profile):
    import run_karaoke
    opened = []
    def popen(args, **_):
        opened.extend(args); raise KeyboardInterrupt
    for name in installed: (tmp_path / name).write_text("")
    (tmp_path / "settings.json").write_text(json.dumps({"tv_browser": asked}))
    for base in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"): monkeypatch.setenv(base, str(tmp_path / "none"))
    monkeypatch.setattr(run_karaoke.sys, "platform", "linux")
    monkeypatch.setattr(run_karaoke.shutil, "which", lambda name: str(tmp_path / name))
    monkeypatch.setattr(run_karaoke.signal, "signal", lambda *_: None)
    monkeypatch.setattr(run_karaoke, "ready", lambda url: True)
    monkeypatch.setattr(run_karaoke.subprocess, "Popen", popen)
    run_karaoke._kiosk(tmp_path)
    assert Path(opened[0]).name == opens and f"--user-data-dir={tmp_path / profile}" in opened
    state = tmp_path / ".tv-profile-brave" / "Local State"
    assert state.exists() == (profile == ".tv-profile-brave")
    if state.exists():                                                  # no notice bar over the first evening, no analytics from the TV
        assert json.loads(state.read_text())["brave"]["p3a"] == {"enabled": False, "notice_acknowledged": True}
        state.write_text("{}"); run_karaoke._kiosk(tmp_path)
        assert state.read_text() == "{}"                                # Brave's own from then on


def test_the_tv_browser_can_be_moved_and_runs_without_extensions(tmp_path, monkeypatch):
    import run_karaoke
    opened = []
    def popen(args, **_):
        opened.extend(args); raise KeyboardInterrupt  # the first window is enough
    (tmp_path / "settings.json").write_text("{}")
    monkeypatch.setattr(run_karaoke.shutil, "which", lambda name: sys.executable)  # any file that exists
    monkeypatch.setattr(run_karaoke.signal, "signal", lambda *_: None)
    monkeypatch.setattr(run_karaoke, "ready", lambda url: True)
    monkeypatch.setattr(run_karaoke.subprocess, "Popen", popen)
    run_karaoke._kiosk(tmp_path)
    assert "--start-fullscreen" in opened and "--kiosk" not in opened  # in --kiosk, F11 does nothing
    root = Path(run_karaoke.__file__).parent  # a synced extension's welcome page once covered the TV
    for start in (" ".join(opened), (root / "tv-laptop.bat").read_text("utf-8"), (root / "windows" / "laptop.ps1").read_text("utf-8-sig")):
        assert "--disable-extensions" in start and "--disable-sync" in start
