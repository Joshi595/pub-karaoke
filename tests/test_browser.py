"""Real-browser fault tests. Install requirements-test.txt and `playwright install chromium`."""
import array
import base64
import io
import json
import logging
import math
from pathlib import Path
import re
import shutil
import threading
import time
import wave

import pytest
from werkzeug.serving import make_server

import app

playwright = pytest.importorskip("playwright.sync_api")


def wait_js(page, expression, timeout=60000):
    """Poll through CDP without enabling unsafe-eval in the application's CSP."""
    until = time.monotonic() + timeout / 1000
    while time.monotonic() < until:
        if page.evaluate(expression):
            return
        page.wait_for_timeout(100)
    raise AssertionError("Browser condition timed out: " + expression)


@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as p:
        b = p.chromium.launch(headless=True, args=["--autoplay-policy=no-user-gesture-required"])
        yield b
        b.close()


@pytest.fixture
def stage(tmp_path):
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    (tmp_path / "settings.json").write_text(json.dumps({"pin": "999999", "internet_link": False,
        "auto_download": False, "upnext_seconds": 0, "display": {"theme": "venue", "motion": "still"}}))  # still: light on the test PC
    (tmp_path / "static").mkdir()
    for html in Path("static").glob("*.html"): shutil.copy2(html, tmp_path / "static" / html.name)
    folder = tmp_path / "library" / "test-track"; folder.mkdir(parents=True)
    (folder / "song.json").write_text(json.dumps({"artist": "Test", "title": "Track", "duration": 1.5, "theme": "cover"}))
    (folder / "lyrics.json").write_text(json.dumps([{"start": 0.2, "end": 1.2, "text": "Test words", "words": [
        {"w": "Test", "t": 0.2, "e": 0.6}, {"w": "words", "t": 0.7, "e": 1.1}]}]))
    # Audio decoding is content-based: synthetic WAV stems exercise the Web Audio lifecycle without shipped music.
    # A quiet 440 Hz tone, so the beat meter has something to hear.
    tone = b"".join(int(8000 * math.sin(2 * math.pi * 440 * i / 8000)).to_bytes(2, "little", signed=True) for i in range(12000))
    for name in ("instrumental.m4a", "vocals.m4a"):
        with wave.open(str(folder / name), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(tone)
    (tmp_path / "dance-songs.txt").write_text("Test - Track | sway / clap\n")  # danced to only when staff ask
    web = app.create_app(tmp_path); web.static_folder = str(Path("static").resolve())
    local = make_server("127.0.0.1", 0, web, threaded=True)
    public = make_server("127.0.0.1", 0, app.PublicIngress(web), threaded=True)
    web.config["settings"]["guest_port"] = public.server_port
    for server in (local, public): threading.Thread(target=server.serve_forever, daemon=True).start()
    yield web, f"http://127.0.0.1:{local.server_port}", f"http://127.0.0.1:{public.server_port}"
    for server in (local, public): server.shutdown(); server.server_close()
    web.config["shutdown"]()


@pytest.mark.parametrize("lost_after_delivery", [False, True])
def test_tv_recovers_from_lost_completion(browser, stage, lost_after_delivery):
    web, local, _ = stage
    p = browser.new_page(reduced_motion="reduce"); errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    c = web.test_client()
    for name in ("First", "Second"):
        c.post("/api/queue", json={"name": name, "song_id": "test-track"})
    dropped = []
    def done(route):
        if not dropped:
            dropped.append(True)
            if lost_after_delivery: route.fetch()
            route.abort()
        else: route.continue_()
    p.route("**/api/done", done)
    try:
        p.goto(local + "/tv")
        wait_js(p, "state?.now_playing?.name === 'Second' || document.querySelector('#clapWho').textContent === 'Second'")
        wait_js(p, "!state?.now_playing && state?.queue.length === 0")
        assert dropped and not errors
        assert [s["name"] for s in web.config["party"].sung] == ["First", "Second"]
    finally: p.close()


def test_the_room_applauds_a_finished_singer_not_a_skipped_one_or_the_music_between(browser, stage):
    web, local, _ = stage
    p = browser.new_page(reduced_motion="reduce"); errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.add_init_script("""window.claps = []; const start = AudioBufferSourceNode.prototype.start;
      AudioBufferSourceNode.prototype.start = function (...a) {  // the applause lasts 6 s, the songs here 1.5 s and 20 s
        if (this.buffer.duration > 4 && this.buffer.duration < 10) claps.push(document.getElementById('clapWho').textContent); return start.apply(this, a); };""")
    c, long = web.test_client(), io.BytesIO()
    with wave.open(long, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(bytes(2 * 8000 * 20))
    audio = "**/library/**/*.m4a"
    p.route(audio, lambda route: route.fulfill(body=long.getvalue(), content_type="audio/wav"))  # time to skip it halfway
    try:
        p.goto(local + "/tv"); wait_js(p, "state !== null && ctx.state === 'running'")
        c.post("/api/queue", json={"name": "Skipped", "song_id": "test-track"})
        wait_js(p, "current?.name === 'Skipped' && scene === 'singing'")
        singing = web.config["party"].now_playing["id"]
        assert c.post("/api/admin/skip", headers={"X-Pin": "999999"}, json={"id": singing}).json["ok"]
        wait_js(p, "current === null && !state.now_playing")
        p.unroute(audio)
        c.post("/api/queue", json={"name": "Finished", "song_id": "test-track"})
        wait_js(p, "scene === 'applause'"); wait_js(p, "claps.length > 0", 5000)
        web.config["settings"]["applause"] = False                 # staff switched it off
        wait_js(p, "scene === 'lobby' && state.rules.applause === false")
        c.post("/api/queue", json={"name": "Quiet", "song_id": "test-track"})
        wait_js(p, "scene === 'applause' && document.getElementById('clapWho').textContent === 'Quiet'")
        web.config["settings"].update(applause=True, idle_music=True)
        wait_js(p, "scene === 'lobby' && filler !== null"); wait_js(p, "fillerEnded !== null")  # a song between singers, to its end
        assert p.evaluate("claps") == ["Finished"] and not errors
    finally: p.close()


def test_link_down_while_loading_keeps_the_singer(browser, stage):
    web, local, _ = stage
    p = browser.new_page(reduced_motion="reduce")
    web.test_client().post("/api/queue", json={"name": "First", "song_id": "test-track"})
    aborted = []
    def library(route):  # the laptop's link to the PC drops just as the song loads
        if len(aborted) < 2:
            aborted.append(True); route.abort()
        else: route.continue_()
    p.route("**/library/**", library)
    try:
        p.goto(local + "/tv")
        wait_js(p, "document.querySelector('#clapWho').textContent === 'First'")
        assert aborted and [s["name"] for s in web.config["party"].sung] == ["First"]  # sung once it was back, not dropped
    finally: p.close()


def test_damaged_optional_metadata_does_not_stop_a_playable_track(browser, stage):
    web, local, _ = stage
    c = web.test_client()
    c.post("/api/queue", json={"name": "Singer", "song_id": "test-track"})
    p = browser.new_page(reduced_motion="reduce")
    p.route("**/library/test-track/song.json", lambda r: r.fulfill(
        content_type="application/json", body='{"sync":{"aligned":NaN}}'))
    try:
        p.goto(local + "/tv")
        wait_js(p, "document.getElementById('clapWho').textContent === 'Singer'")
        assert web.config["party"].summary()["songs"] == 1
    finally: p.close()


def test_skipping_while_youtube_loads_never_starts_the_skipped_video(browser, stage):
    web, local, _ = stage
    c = web.test_client()
    entry = web.config["party"].add("Video singer", "phone", "", wish="Artist - Song", yt=["video"], video=True)
    p = browser.new_page(reduced_motion="reduce")
    pending = []
    p.route("https://www.youtube.com/iframe_api", lambda route: pending.append(route))
    try:
        with p.expect_request("https://www.youtube.com/iframe_api", timeout=20000):
            p.goto(local + "/tv", wait_until="domcontentloaded")
        wait_js(p, "!!ytApi")
        assert len(pending) == 1
        c.post("/api/queue", json={"name": "Next singer", "song_id": "test-track"})
        assert c.post("/api/admin/skip", headers={"X-Pin": "999999"}, json={"id": entry["id"]}).json["ok"]
        wait_js(p, "current?.name === 'Next singer' || document.getElementById('clapWho').textContent === 'Next singer'")
        pending[0].fulfill(content_type="text/javascript",
                           body="window.YT = {Player: class {constructor() { window.videoStarted = true; }}}; onYouTubeIframeAPIReady();")
        wait_js(p, "!!window.YT")
        assert not p.evaluate("!!window.videoStarted")
        wait_js(p, "document.getElementById('clapWho').textContent === 'Next singer'")
    finally: p.close()


def test_a_video_loads_during_the_call_up_and_starts_when_it_is_over(browser, stage):
    web, local, _ = stage
    web.config["settings"].update(upnext_seconds=4)
    entry = web.config["party"].add("Video singer", "phone", "", wish="Artist - Song", yt=["blocked", "good"], video=True)
    p = browser.new_page(reduced_motion="reduce"); errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    fake = """window.log = []; const say = what => log.push([what, scene]);
      window.YT = { PlayerState: { ENDED: 0, PLAYING: 1 }, Player: class { constructor(at, { videoId, events }) { this.id = videoId; this.t = 0; say("load " + videoId);
        const frame = document.createElement("iframe"); at.replaceWith(frame); this.destroy = () => { this.gone = true; frame.remove(); };
        setTimeout(() => { events.onReady({ target: this }); if (videoId === "blocked") events.onError({ target: this, data: 150 }); }, 300); this.end = () => events.onStateChange({ target: this, data: 0 }); this.begun = () => events.onStateChange({ target: this, data: 1 }); }
        unloadModule(name) { say("without " + name); }
        playVideo() { say("play " + this.id); this.begun(); this.on = setInterval(() => this.t += 0.1, 100); setTimeout(this.end, 2500); } pauseVideo() { say("pause"); }
        setVolume() {} getCurrentTime() { return this.t; } getDuration() { return 3; } } }; onYouTubeIframeAPIReady();"""
    p.route("https://www.youtube.com/iframe_api", lambda route: route.fulfill(content_type="text/javascript", body=fake))
    try:
        p.goto(local + "/tv"); wait_js(p, "window.log?.length >= 2 && scene === 'upnext'")
        web.test_client().post("/api/admin/pause", json={"paused": True}, headers={"X-Pin": "999999"})   # held, and on again: still no start
        wait_js(p, "state.paused"); web.test_client().post("/api/admin/pause", json={"paused": False}, headers={"X-Pin": "999999"})
        wait_js(p, "scene === 'applause'", 20000)
        assert p.evaluate("log") == [["load blocked", "upnext"], ["load good", "upnext"], ["play good", "video"], ["without captions", "video"]]   # the refused one is never seen, nor YouTube's own "[Music]"
        assert web.config["party"].now_playing is None and web.config["party"].summary()["songs"] == 1 and entry and not errors
    finally: p.close()


def test_a_song_goes_lower_in_the_middle_and_keeps_its_place(browser, stage):
    from operations import can_shift_key
    if not can_shift_key():
        pytest.skip("this ffmpeg can't change the key")
    web, local, public = stage
    tone = b"".join(int(8000 * math.sin(2 * math.pi * 440 * i / 8000)).to_bytes(2, "little", signed=True) for i in range(8000 * 40))
    for name in ("instrumental.m4a", "vocals.m4a"):
        with wave.open(str(web.config["party"].path.parent / "library" / "test-track" / name), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(tone)
    guest = browser.new_context(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
    phone, staff, tv = guest.new_page(), browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce"), browser.new_page(reduced_motion="reduce")
    errors = []
    for p in (phone, staff, tv): p.on("pageerror", lambda e: errors.append(str(e)))
    # what the room hears: the tone's pitch in the buffer that plays, and how far the song and its words are from the clock they started with
    heard = """(() => { const b = sources[0].buffer, d = b.getChannelData(0), r = b.sampleRate; let n = 0;
      for (let i = r; i < 2 * r; i++) if (d[i] < 0 && d[i + 1] >= 0) n++; return [n, b.duration, startedAt, songTime()]; })()"""
    try:
        phone.goto(public + "/?lang=en"); wait_js(phone, "guestToken && state?.can_key")
        assert guest.request.post(public + "/api/queue", headers={"X-Guest-Token": phone.evaluate("guestToken")},
                                  data={"name": "Mia", "song_id": "test-track"}).ok
        lower = phone.get_by_role("button", name="Lower", exact=True)
        lower.click(); wait_js(phone, "state.queue[0]?.key === -1 && document.querySelector('.ticket .key output').textContent === '\u22121'")
        lower.click(); wait_js(phone, "document.querySelector('.ticket .key output').textContent === '\u22122'")
        until = time.monotonic() + 20
        while web.test_client().get("/library/test-track/-2/vocals.m4a").status_code != 200:
            assert time.monotonic() < until
            time.sleep(0.1)
        staff.goto(public + "/admin?lang=en"); staff.locator("#pin").fill("999999"); staff.locator("#pinForm button").click()
        tv.goto(local + "/tv"); wait_js(tv, "scene === 'singing' && songTime() > 0.5")
        pitch, length, began, _ = tv.evaluate(heard)
        assert abs(pitch - 392) < 5 and abs(length - 40) < 0.2 and tv.evaluate("current.key") == -2  # two half steps lower from the first note (the filter works in blocks: 0.1 s at 8 kHz, nothing at 44.1)
        staff.locator("#soundBox summary").click()
        wait_js(staff, "document.getElementById('keyOut').textContent === '\u22122'")
        staff.locator("#keyHigher").click(); wait_js(tv, "current.key === -1")
        pitch, _, moved, at = tv.evaluate(heard)
        assert abs(pitch - 415) < 5 and abs(moved - began) < 0.002 and at > 0.5  # the same moment of the song: the words stay in time
        staff.locator("#keyHigher").click()
        wait_js(tv, "current.key === 0"); wait_js(staff, "document.getElementById('keyOut').textContent === 'as recorded'")
        assert abs(tv.evaluate(heard)[0] - 440) < 5 and abs(tv.evaluate(heard)[2] - began) < 0.002
        staff.locator("#wordsOff").click()
        wait_js(staff, "document.getElementById('wordsOff').getAttribute('aria-pressed') === 'true' && !document.getElementById('wordsOffNote').hidden")
        assert not errors
    finally: guest.close(); staff.close(); tv.close()


def test_twice_as_loud_never_crackles(browser, stage):
    _, local, _ = stage
    p = browser.new_page(reduced_motion="reduce")
    try:
        p.goto(local + "/tv")
        # a loud song: a tone with a full-scale hit every half second, through the TV's limiter at 100% and 200%
        out = p.evaluate("""async () => { const play = async volume => {
          const c = new OfflineAudioContext(1, 48000 * 3, 48000), b = c.createBuffer(1, 48000 * 3, 48000), d = b.getChannelData(0);
          for (let i = 0; i < d.length; i++) { const hit = Math.exp(-(i % 24000) / 2400); d[i] = Math.sin(i * 0.0576) * 0.25 + Math.sin(i * 0.0105) * 0.75 * hit; }
          const s = c.createBufferSource(), g = c.createGain(); s.buffer = b; g.gain.value = volume;
          s.connect(g).connect(limiter(c)).connect(c.destination); s.start();
          const r = (await c.startRendering()).getChannelData(0).subarray(4800);
          return [r.reduce((m, x) => Math.max(m, Math.abs(x)), 0), Math.sqrt(r.reduce((m, x) => m + x * x, 0) / r.length)]; };
          return [await play(1), await play(2)]; }""")
        (_, usual), (peak, loud) = out
        assert peak <= 1 and loud > 1.4 * usual, out
    finally: p.close()


def test_when_the_video_of_a_made_song_fails_the_made_song_is_sung(browser, stage):
    web, local, _ = stage
    party, songs = web.config["party"], web.config["party"].songs
    party.video_backup, songs["test-track"]["sync"] = True, {"aligned": 0.3}
    p = browser.new_page(reduced_motion="reduce"); errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    fake = """window.YT = { PlayerState: { ENDED: 0 }, Player: class { constructor(at, { videoId, events }) { const frame = document.createElement("iframe"); at.replaceWith(frame);
        this.destroy = () => frame.remove(); setTimeout(() => events[videoId === "good" ? "onReady" : "onError"]({ target: this, data: 150 }), 100);
        this.end = () => events.onStateChange({ target: this, data: 0 }); }
        playVideo() { setTimeout(this.end, 1500); } setVolume() {} getCurrentTime() { return 1; } getDuration() { return 3; } } }; onYouTubeIframeAPIReady();"""
    p.route("https://www.youtube.com/iframe_api", lambda route: route.fulfill(content_type="text/javascript", body=fake))
    try:
        p.goto(local + "/tv")
        p.evaluate("window.seen = []; setInterval(() => { const s = `${current?.name} ${scene}`; if (seen.at(-1) !== s) seen.push(s); }, 50); 0")
        for name, yt in (("Anna", ["good"]), ("Ben", ["blocked"])):
            with web.config["lock"]: party.add(name, name, "test-track")["yt"] = yt
        wait_js(p, "document.getElementById('clapWho').textContent === 'Ben'", 30000)
        seen = p.evaluate("seen")
        assert "Anna video" in seen and "Anna singing" not in seen                  # the video only
        assert "Ben singing" in seen and "Ben oops" not in seen and not errors      # refused: Ben sings the made song
        assert party.summary()["songs"] == 2
    finally: p.close()


def test_guest_recovery_on_a_new_browser(browser, stage):
    web, _, public = stage
    first = browser.new_context(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
    second = browser.new_context(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
    try:
        p = first.new_page(); p.goto(public + "/?lang=en")
        wait_js(p, "document.getElementById('recoveryCode').value.length > 30")
        token = p.locator("#recoveryCode").input_value()
        response = first.request.post(public + "/api/queue", headers={"X-Guest-Token": token}, data={"name": "Singer", "catalog_id": "test-track"})
        assert response.ok
        q = second.new_page(); errors = []; q.on("pageerror", lambda e: errors.append(str(e)))
        q.goto(public + "/?lang=de"); q.locator("details.recovery summary").click()
        q.locator("#recoverInput").fill(token); q.locator("#recoverForm button").click()
        q.locator("#tickets").wait_for(state="visible")
        assert "Track" in q.locator("#ticketList").inner_text()
        assert not q.evaluate("document.documentElement.scrollWidth > innerWidth") and not errors
        assert web.test_client().get("/api/state").json["queue"][0]["name"] == "Singer"
    finally: first.close(); second.close()


def test_unreachable_youtube_does_not_block_ready_song(browser, stage):
    web, local, _ = stage
    party = web.config["party"]
    party.add("Video", "v", "", wish="Unavailable video", yt=["unavailable"], video=True)
    party.add("Ready", "r", "test-track")
    p = browser.new_page(reduced_motion="reduce"); refs = []
    def youtube(route):
        refs.append(route.request.headers.get("referer")); route.abort()
    p.route("https://www.youtube.com/**", youtube)
    try:
        response = p.goto(local + "/tv")
        assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"
        wait_js(p, "state?.now_playing?.name === 'Ready' || document.querySelector('#clapWho').textContent === 'Ready'")
        assert refs and refs[0] == local + "/"
    finally: p.close()


def test_staff_controls_and_pause_restart(browser, stage):
    web, local, public = stage
    tv, staff = browser.new_page(reduced_motion="reduce"), browser.new_page(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
    errors = []; tv.on("pageerror", lambda e: errors.append(str(e))); staff.on("pageerror", lambda e: errors.append(str(e)))
    try:
        staff.goto(public + "/admin"); staff.locator("#pin").fill("999999"); staff.locator("#pinForm button").click()
        staff.locator("#panel").wait_for(state="visible")
        staff.locator("#eventToggle").click()
        wait_js(staff, "state?.event?.open === false")
        staff.locator("#eventToggle").click()
        wait_js(staff, "state?.event?.open === true")
        web.test_client().post("/api/queue", json={"name": "Singer", "song_id": "test-track"})
        tv.goto(local + "/tv"); wait_js(tv, "scene === 'singing'")
        web.test_client().post("/api/admin/pause", json={"paused": True}, headers={"X-Pin": "999999"})
        wait_js(tv, "ctx.state === 'suspended'")
        entry = web.config["party"].now_playing
        web.test_client().post("/api/admin/restart", json={"id": entry["id"]}, headers={"X-Pin": "999999"})
        wait_js(tv, "ctx.state === 'running' && current.restarts === 1")
        assert not errors
        assert not staff.evaluate("document.documentElement.scrollWidth > innerWidth")
    finally: tv.close(); staff.close()


def test_the_staff_desk_fits_a_laptop_a_tablet_and_a_phone(browser, stage):
    web, _, public = stage
    for i in range(14):  # a busy night: the running order scrolls in its own column, the page doesn't
        web.test_client().post("/api/queue", json={"name": f"Singer {i}", "device": f"d{i}", "song_id": "test-track"})
    for (w, h), columns in (((1366, 768), 3), ((900, 1000), 2), ((390, 844), 1)):
        staff = browser.new_page(viewport={"width": w, "height": h}, reduced_motion="reduce"); errors = []
        staff.on("pageerror", lambda e, errors=errors: errors.append(str(e)))
        try:
            staff.goto(public + "/admin?lang=en"); staff.locator("#pin").fill("999999"); staff.locator("#pinForm button").click()
            wait_js(staff, "state?.queue?.length === 14")
            grid = staff.evaluate("getComputedStyle(document.querySelector('.tonight')).gridTemplateColumns.split(' ').length")
            assert grid == columns, (w, grid)
            assert not staff.evaluate("document.documentElement.scrollWidth > innerWidth"), w
            if w == 1366:  # everything for the night in sight, nothing below the fold
                assert staff.evaluate("document.documentElement.scrollHeight <= innerHeight")
                assert staff.evaluate("document.querySelector('.order').scrollHeight > document.querySelector('.order').clientHeight")
            if w == 390:  # the tabs are a bar at the bottom
                assert staff.evaluate("Math.round(document.getElementById('tabs').getBoundingClientRect().bottom) === innerHeight")
            assert not errors
        finally: staff.close()
    staff = browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce")
    try:
        staff.goto(public + "/admin?lang=en#setup"); staff.locator("#pin").fill("999999"); staff.locator("#pinForm button").click()
        staff.locator("#panel-setup").wait_for(state="visible")  # the address picks the tab
        assert staff.get_by_role("tab", name="Setup").get_attribute("aria-selected") == "true"
        staff.get_by_role("tab", name="Songs").click()
        staff.locator("#panel-setup").wait_for(state="hidden")
        assert staff.evaluate("location.hash") == "#songs" and staff.locator("#panel-songs").is_visible()
        staff.keyboard.press("ArrowLeft")  # along the tab list with the arrows
        assert staff.evaluate("document.activeElement.id") == "tab-tonight" and staff.locator("#panel-tonight").is_visible()
        staff.go_back(); staff.locator("#panel-setup").wait_for(state="visible")  # the back button goes back a tab
    finally: staff.close()


def test_staff_run_the_stage_with_a_phase_time_left_and_questions_in_line(browser, stage):
    web, _, public = stage
    tv, head = web.test_client(), {"X-Player": "tv-1"}
    tv.get("/api/state", headers=head); web.config["settings"]["upnext_seconds"] = 15
    for name, device in (("Anna", "d1"), ("Ben", "d2"), ("Cara", "d3")):
        tv.post("/api/queue", json={"name": name, "device": device, "song_id": "test-track"})
    staff = browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce"); errors = []
    staff.on("pageerror", lambda e: errors.append(str(e)))
    try:
        staff.goto(public + "/admin?lang=en"); staff.locator("#pin").fill("999999"); staff.locator("#pinForm button").click()
        wait_js(staff, "state !== null")
        assert staff.locator("#pause").is_disabled()                    # nothing on stage to pause
        anna = tv.post("/api/next", json={}, headers=head).json["entry"]
        wait_js(staff, "state.now_playing?.name === 'Anna'")
        assert staff.locator("#phase").inner_text() == "Being called up"
        tv.get("/api/state", headers={**head, "X-Playhead": f"0.5 {anna['id']}"})  # the TV is half a second in
        wait_js(staff, "state.now_playing.phase === 'singing'")
        assert staff.locator("#phase").inner_text() == "Singing" and staff.locator("#timeLeft").inner_text() == "0:01 left"
        staff.locator("#soundBox summary").click()                              # the fine controls fold away until wanted
        staff.locator("#earlier").hover(); staff.mouse.down(); staff.wait_for_timeout(1200); staff.mouse.up()
        wait_js(staff, "state.nudge >= 0.3")                             # held down, it keeps going
        staff.get_by_role("button", name="As made").click()
        wait_js(staff, "state.nudge === 0")
        staff.get_by_role("button", name="Skip").click()
        assert staff.locator("#askText").inner_text().startswith("Skip Anna?")    # a question in line, not a second tap
        staff.get_by_role("button", name="Cancel").click()
        assert staff.locator("#ask").is_hidden() and web.config["party"].now_playing["name"] == "Anna"
        staff.get_by_role("button", name="Come back later").click()
        staff.locator("#askYes").click()
        wait_js(staff, "state.now_playing === null")
        assert [e["name"] for e in web.config["party"].upcoming()] == ["Ben", "Cara"]
        ben = tv.post("/api/next", json={}, headers=head).json["entry"]
        wait_js(staff, "state.now_playing?.name === 'Ben'")
        staff.get_by_role("button", name="Start again").click()
        tv.post("/api/done", json={"id": ben["id"]}, headers=head)       # the song ended while staff were asked
        staff.locator("#ask").wait_for(state="hidden")                   # so the question goes, and nothing restarts
        assert not errors
    finally: staff.close()


def test_staff_add_a_singer_from_a_song_search_in_a_dialog(browser, stage):
    web, _, public = stage
    staff = browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce"); errors = []
    staff.on("pageerror", lambda e: errors.append(str(e)))
    dialog = staff.get_by_role("dialog", name="Add a singer")
    def fill(name):
        staff.get_by_role("button", name="Add a singer").click()
        assert staff.evaluate("document.activeElement.id") == "addName"   # straight to the name
        staff.locator("#addName").fill(name); staff.locator("#addSearch").fill("Track")
        staff.locator("#addResults input[type=radio]").first.wait_for()
        assert "Track, Test" in staff.locator("#addResults").inner_text() and staff.locator("#addResults input").first.is_checked()
    try:
        staff.goto(public + "/admin?lang=en"); staff.locator("#pin").fill("999999"); staff.locator("#pinForm button").click()
        wait_js(staff, "state !== null")
        fill("")
        staff.locator("#addGo").click()
        assert staff.locator("#addNameError").inner_text() == "Type the singer's name."
        staff.locator("#addName").fill("Dora"); staff.keyboard.press("Enter")  # the first song found is picked: Enter adds it
        wait_js(staff, "state.queue.some(e => e.name === 'Dora')")
        assert dialog.is_hidden()
        fill("Dora"); staff.locator("#addGo").click()
        staff.get_by_text("This singer already has that song waiting.").wait_for()  # said in the dialog, which stays open
        assert dialog.is_visible()
        staff.keyboard.press("Escape")
        assert dialog.is_hidden() and staff.evaluate("document.activeElement.id") == "addOpen"
        assert len(web.config["party"].queue) == 1 and not errors
    finally: staff.close()


def test_the_pin_screen_says_what_is_wrong_beside_the_field_and_counts_down(browser, stage):
    _, _, public = stage
    staff = browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce")
    try:
        staff.goto(public + "/admin?lang=en")
        assert staff.evaluate("document.activeElement.id") == "pin"        # type straight away
        staff.locator("#pin").fill("12345")
        staff.get_by_label("Show PIN").check()
        assert staff.locator("#pin").get_attribute("type") == "text"
        staff.locator("#pinForm button").click()
        staff.get_by_text("Wrong PIN.").wait_for()
        assert staff.evaluate("document.getElementById('pin').getAttribute('aria-describedby')") == "pinMsg pinWait"
        staff.route("**/api/admin/check", lambda r: r.fulfill(status=429, content_type="application/json",
                                                               body=json.dumps({"retry_after": 125, "scope": "phone"})))
        staff.locator("#pin").fill("54321"); staff.keyboard.press("Enter")
        wait_js(staff, "/Try again in 2:0[45]/.test(document.getElementById('pinWait').textContent)")
        assert staff.locator("#pinMsg").inner_text() == "Too many wrong PINs."
        assert staff.locator("#pinForm button").is_disabled()               # nothing to try until the wait is over
        staff.wait_for_timeout(1300)
        assert any(f"2:0{n}" in staff.locator("#pinWait").inner_text() for n in (2, 3, 4))
    finally: staff.close()


def test_setup_lists_what_the_first_night_still_needs(browser, stage):
    web, _, public = stage
    staff = browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce")
    try:
        staff.goto(public + "/admin?lang=en#setup"); staff.locator("#pin").fill("999999"); staff.keyboard.press("Enter")
        checklist = staff.get_by_role("list", name="First night")
        checklist.wait_for()
        assert checklist.locator("li").count() == 5 and "To do" in checklist.locator("li").first.inner_text()
        staff.get_by_role("button", name="Set the guest Wi-Fi").click()   # straight to the field
        assert staff.evaluate("document.activeElement.id") == "wifiName"
        web.config["settings"]["wifi_name"] = "Guests"
        wait_js(staff, "state.checklist.wifi === true")
        assert "Done" in staff.locator("#checklist li", has_text="Wi-Fi").inner_text()
    finally: staff.close()


def test_staff_make_songs_ahead_and_look_through_the_library(browser, stage):
    web, _, public = stage
    web.config["party"].can_make = True  # a PC with the song maker
    staff = browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce"); errors = []
    staff.on("pageerror", lambda e: errors.append(str(e)))
    def with_an_order(route):  # the song maker's list as it is while staff wait for a song they asked for
        response = route.fetch(); data = response.json(); data["orders"] = ["Abba - Waterloo"]
        route.fulfill(response=response, json=data)
    try:
        staff.goto(public + "/admin?lang=en#songs"); staff.locator("#pin").fill("999999"); staff.keyboard.press("Enter")
        library = staff.locator("#libraryList")
        library.get_by_text("Track, Test").wait_for()
        assert "Page 1 of 1 · 1 song" in staff.locator("#libraryPages").inner_text()
        assert staff.locator("#prevPage").is_hidden() and staff.locator("#nextPage").is_hidden()  # one page: no paging
        staff.locator("#libraryFind").fill("zzz")
        library.get_by_text("No songs match.").wait_for()
        staff.locator("#libraryFind").fill("")
        library.get_by_text("Track, Test").wait_for()
        staff.locator("#libraryFilter").select_option("weak")          # songs whose timing may be off
        library.get_by_text("Made before timing was checked").wait_for()
        staff.route("**/api/admin/make", lambda r: r.fulfill(status=409, content_type="application/json", body='{"error": "no_maker"}'))
        staff.locator("#makeSearch").fill("Abba - Waterloo")              # the song maker went missing since the page loaded
        staff.get_by_role("button", name="Make “Abba - Waterloo”").click()
        staff.get_by_text("There's no song maker on this PC.").wait_for()   # said beside the search, not lost in a toast
        staff.route("**/api/admin/songs*", with_an_order)
        cancel = staff.get_by_role("button", name="Cancel: Abba - Waterloo")
        cancel.wait_for()
        with staff.expect_request("**/api/admin/cancel_make") as asked:
            cancel.click()
        assert asked.value.post_data_json == {"wish": "Abba - Waterloo"} and not errors
    finally: staff.close()


def test_staff_run_the_night_from_the_keyboard(browser, stage):
    web, _, public = stage
    tv, head = web.test_client(), {"X-Player": "tv-1"}
    tv.get("/api/state", headers=head)
    tv.post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "test-track"}); tv.post("/api/next", json={}, headers=head)
    staff = browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce"); errors = []
    staff.on("pageerror", lambda e: errors.append(str(e)))
    key = staff.keyboard.press
    try:
        staff.goto(public + "/admin?lang=en"); staff.locator("#pin").fill("999999"); key("Enter")
        wait_js(staff, "state?.now_playing?.name === 'Anna'")
        key(" "); wait_js(staff, "state.paused === true")                  # Space: pause
        key("]"); key("["); key("["); wait_js(staff, "state.nudge === 0.1")  # lyrics later, earlier, earlier
        staff.get_by_role("tab", name="Setup").click(); key(" "); key("[")   # away from the stage they touch nothing
        staff.wait_for_timeout(500); assert web.config["party"].paused and web.config["party"].nudge == 0.1
        staff.get_by_role("tab", name="Tonight").click()
        key("s")
        assert staff.locator("#askText").inner_text().startswith("Skip Anna?")       # S asks first, like the button
        key("Escape"); staff.locator("#ask").wait_for(state="hidden")
        key("n"); staff.locator("#addDialog").wait_for()
        assert staff.evaluate("document.activeElement.id") == "addName"
        key("s")                                                          # typing in a field is typing, not a shortcut
        assert staff.locator("#addName").input_value() == "s" and staff.locator("#ask").is_hidden()
        key("Escape"); staff.locator("#addDialog").wait_for(state="hidden")
        key("?"); staff.get_by_role("dialog", name="Keyboard shortcuts").get_by_text("Pause or resume").wait_for()
        key("Escape")
        key("/"); staff.locator("#panel-songs").wait_for()
        assert staff.evaluate("document.activeElement.id") == "libraryFind" and not errors
    finally: staff.close()


def test_tonight_shows_the_song_being_made_and_how_long_it_has_left(browser, stage):
    web, _, public = stage
    web.test_client().post("/api/queue", json={"name": "Mia", "device": "d1", "song_id": "test-track"})
    staff = browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce")
    def busy(route):  # the song maker four minutes from finishing Mia's song
        response = route.fetch(); data = response.json()
        data["maker"] = {"wish": "Dolly Parton - Jolene", "stage": "separate", "pct": 40}
        data["queue"][0].update(status="making", pct=40, make_min=4, song={"artist": "Dolly Parton", "title": "Jolene"})
        route.fulfill(response=response, json=data)
    try:
        staff.goto(public + "/admin?lang=en"); staff.locator("#pin").fill("999999"); staff.keyboard.press("Enter")
        wait_js(staff, "state !== null")
        assert staff.locator("#makingTonight").is_hidden()                 # nothing being made: nothing to say
        staff.route("**/api/state*", busy)
        staff.locator("#makingTonight").wait_for()
        assert staff.locator("#makingWhat").inner_text() == "Making Jolene for Mia: about 4 min left"
        assert staff.evaluate("document.getElementById('makingBar').value") == 40
    finally: staff.close()


def test_staff_take_a_whole_phones_songs_off_with_two_taps(browser, stage):
    web, _, public = stage
    for i, name in enumerate(("Prank", "Prank Two", "Prank Three")):  # one singer per ticket: fresh tickets, one Wi-Fi address
        web.test_client().post("/api/queue", json={"name": name, "device": f"ticket-{i}", "song_id": "test-track"},
                               environ_base={"REMOTE_ADDR": "10.0.0.5"})
    staff = browser.new_page(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
    try:
        staff.goto(public + "/admin?lang=en"); staff.locator("#pin").fill("999999"); staff.locator("#pinForm button").click()
        staff.get_by_role("button", name="Actions for Prank", exact=True).click()
        staff.get_by_role("button", name="All 3 from this phone").click()
        wait_js(staff, "state?.queue.length === 0")
        staff.get_by_role("button", name="Undo").click()  # a slip of the finger is taken back
        wait_js(staff, "state?.queue.length === 3")
        assert not staff.evaluate("document.documentElement.scrollWidth > innerWidth")
    finally: staff.close()


def test_staff_run_the_line_from_a_menu_on_each_row_and_undo(browser, stage):
    web, _, public = stage
    for name, device in (("Anna", "d1"), ("Ben", "d2"), ("Cara", "d3"), ("Cara Two", "d4")):
        web.test_client().post("/api/queue", json={"name": name, "device": device, "song_id": "test-track"})
    staff = browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce"); errors = []
    staff.on("pageerror", lambda e: errors.append(str(e)))
    names = lambda: [e["name"] for e in web.config["party"].upcoming()]
    menu = lambda who: staff.get_by_role("button", name=f"Actions for {who}", exact=True).click()
    try:
        staff.goto(public + "/admin?lang=en"); staff.locator("#pin").fill("999999"); staff.locator("#pinForm button").click()
        wait_js(staff, "state?.queue?.length === 4")
        assert "Ready" in staff.locator("#queue li").nth(1).inner_text()
        menu("Ben")
        assert staff.evaluate("document.activeElement.textContent") == "Play now"  # the menu takes the focus
        staff.keyboard.press("Escape")                                   # and gives it back
        assert staff.evaluate("document.activeElement.getAttribute('aria-label')") == "Actions for Ben"
        menu("Ben"); staff.get_by_role("button", name="Move up").click()
        wait_js(staff, "state.queue[0].name === 'Ben'")
        assert staff.locator("#undoText").inner_text() == "Ben moved."
        staff.get_by_role("button", name="Undo").click()
        wait_js(staff, "state.queue[0].name === 'Anna'")
        menu("Anna"); staff.get_by_role("button", name="Remove", exact=True).click()  # no second tap: Undo instead
        wait_js(staff, "state.queue.length === 3")
        staff.get_by_role("button", name="Undo").click()
        wait_js(staff, "state.queue.length === 4")
        assert names() == ["Anna", "Ben", "Cara", "Cara Two"]
        menu("Ben"); staff.get_by_role("button", name="Rename").click()
        staff.get_by_label("New name").fill("Benny"); staff.keyboard.press("Enter")
        wait_js(staff, "state.queue[1].name === 'Benny'")
        menu("Cara Two"); block = staff.get_by_role("button", name="Block this phone tonight").element_handle()
        block.click(); staff.wait_for_timeout(700); block.click()         # nothing to undo here: a second tap
        staff.get_by_text("That phone can't pick songs tonight.").wait_for()
        assert web.config["party"].blocked and not errors
    finally: staff.close()


def test_staff_switch_on_the_music_and_see_how_many_songs_are_ready(browser, stage, monkeypatch):
    web, _, public = stage  # an updated venue: no idle_music in settings.json, so the room is silent until staff say
    web.config["party"].can_make = True  # with the song maker: the library fills while nobody sings
    monkeypatch.setattr(app.shutil, "disk_usage", lambda root: shutil._ntuple_diskusage(0, 0, 2000e9))
    web.config["storage"](fresh=True)
    staff = browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce"); errors = []
    staff.on("pageerror", lambda e: errors.append(str(e)))
    try:
        staff.goto(public + "/admin?lang=en"); staff.locator("#pin").fill("999999"); staff.locator("#pinForm button").click()
        staff.locator("#panel").wait_for(state="visible")
        wait_js(staff, "!document.getElementById('alerts').hidden")  # the fixture makes no songs ahead
        assert "guests will wait for most songs" in staff.locator("#alerts").inner_text()
        staff.get_by_label("Play made songs while nobody is on stage").check()
        wait_js(staff, "state?.idle?.music === true")
        assert web.config["settings"]["idle_music"] is True
        staff.get_by_role("tab", name="Songs").click()
        wait_js(staff, "/1 song ready/.test(document.getElementById('library').textContent)")
        staff.get_by_role("button", name="Raise the limit to 200 GB").click()  # a tenth of the free disk
        wait_js(staff, "state?.rules?.library_max_gb === 200")
        assert not errors and not staff.evaluate("document.documentElement.scrollWidth > innerWidth")
    finally: staff.close()


def test_good_night_shows_on_the_tv_and_a_key_there_keeps_the_pc_on(browser, stage, monkeypatch):
    web, local, public = stage  # no song maker here: nothing to make, so the 60 s warning comes at once
    switched = []
    monkeypatch.setattr(app, "switch_off", lambda cancel=False: switched.append("cancel" if cancel else "off") or True)
    monkeypatch.setattr(app, "CAN_SWITCH_OFF", True)  # Windows only: on Linux and macOS the button wouldn't show
    tv = browser.new_page(reduced_motion="reduce")
    staff = browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce"); errors = []
    for page in (tv, staff): page.on("pageerror", lambda e: errors.append(str(e)))
    try:
        tv.goto(local + "/tv"); wait_js(tv, "state !== null")
        staff.goto(public + "/admin?lang=en"); staff.locator("#pin").fill("999999"); staff.locator("#pinForm button").click()
        wait_js(staff, "document.querySelectorAll('#nightHours button:not([hidden])').length === 1")
        button = staff.locator("#nightHours button:not([hidden])").element_handle()
        assert button.inner_text() == "Switch this PC off"  # no song maker here: nothing to make first
        button.click(); staff.wait_for_timeout(700); button.click()  # the second tap starts it (not a double-click)
        wait_js(tv, "!document.getElementById('night').hidden && !document.getElementById('nightOff').hidden")
        assert "switches off in" in tv.locator("#nightOff").inner_text() and switched == ["off"]
        wait_js(staff, "/switches off in/.test(document.getElementById('nightStatus').textContent)")
        tv.keyboard.press("Space")
        wait_js(tv, "document.getElementById('night').hidden")
        assert switched == ["off", "cancel"] and not errors
    finally: tv.close(); staff.close()


def test_staff_set_the_guest_wifi_and_the_call_up_time(browser, stage):
    web, _, public = stage
    staff = browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce"); errors = []
    staff.on("pageerror", lambda e: errors.append(str(e)))
    try:
        staff.goto(public + "/admin?lang=en"); staff.locator("#pin").fill("999999"); staff.locator("#pinForm button").click()
        staff.locator("#panel").wait_for(state="visible")
        staff.locator("#tab-setup").click()
        staff.get_by_label("Wi-Fi name").fill("Pub Guests"); staff.get_by_label("Wi-Fi name").press("Tab")
        wait_js(staff, "state?.wifi?.name === 'Pub Guests'")
        staff.get_by_label("New Wi-Fi password").fill("sing it loud"); staff.get_by_role("button", name="Save password").click()
        wait_js(staff, "state?.wifi?.has_password === true")
        assert web.config["settings"]["wifi_password"] == "sing it loud"
        assert staff.get_by_label("New Wi-Fi password").input_value() == ""  # typed once, never shown again
        staff.get_by_label("Seconds to get to the mic").select_option("20")
        wait_js(staff, "state?.upnext_seconds === 20")
        assert not errors
    finally: staff.close()


def test_every_language_has_every_word(browser, stage):
    _, local, _ = stage
    p = browser.new_page()
    try:
        p.goto(local + "/print")
        problems = p.evaluate("""() => {
          const out = [], kind = v => Array.isArray(v) ? "array" : typeof v;
          const walk = (en, own, at) => {
            for (const k of Object.keys(en)) {
              if (!(k in own)) out.push(`missing ${at}.${k}`);
              else if (kind(en[k]) !== kind(own[k])) out.push(`${at}.${k} is a ${kind(own[k])}, not a ${kind(en[k])}`);
              else if (kind(en[k]) === "object") walk(en[k], own[k], `${at}.${k}`);
              else if (typeof en[k] === "function" && en[k].length !== own[k].length) out.push(`${at}.${k} takes other arguments`);
              else if (own[k] === "") out.push(`blank ${at}.${k}`);
            }
            for (const k of Object.keys(own)) if (!(k in en)) out.push(`${at}.${k} is not in English`);
          };
          for (const lang of Object.keys(WORDS.names)) {
            for (const page of ["guest", "staff", "tv"]) walk(WORDS[page].en, WORDS[page][lang] || {}, `${page}.${lang}`);
            for (const [look, voice] of Object.entries(WORDS.voices)) walk(voice.en, voice[lang] || {}, `voices.${look}.${lang}`);
          }
          return out;
        }""")
        assert not problems, "\n".join(problems)
    finally: p.close()


def test_staff_see_a_song_the_tv_could_not_play_and_put_it_back(browser, stage):
    web, _, public = stage
    tv = web.test_client()
    tv.post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "test-track"})
    anna = tv.post("/api/next", json={}).json["entry"]
    tv.post("/api/done", json={"id": anna["id"], "error": "MEDIA_ERR_DECODE"})
    staff = browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce"); errors = []
    staff.on("pageerror", lambda e: errors.append(str(e)))
    try:
        staff.goto(public + "/admin?lang=en"); staff.locator("#pin").fill("999999"); staff.locator("#pinForm button").click()
        wait_js(staff, "state?.alerts?.some(a => a.kind === 'failed')")
        assert "Track wouldn't play on the TV (its files couldn't be read). Anna keeps their turn." in staff.locator("#alerts").inner_text()
        staff.get_by_role("button", name="Pick another song for Anna").click()     # or another song: her name is in already
        assert staff.locator("#addName").input_value() == "Anna" and staff.evaluate("document.activeElement.id") == "addSearch"
        staff.keyboard.press("Escape")
        staff.get_by_role("button", name="Try it again, next").click()
        wait_js(staff, "state.queue.length === 1 && !state.alerts.some(a => a.kind === 'failed')")
        assert "Try it again" not in staff.locator("#alerts").inner_text() and not errors
    finally: staff.close()


def test_staff_see_the_tv_maker_and_disk_and_what_to_do(browser, stage):
    web, _, public = stage
    staff = browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce"); errors = []
    staff.on("pageerror", lambda e: errors.append(str(e)))
    try:
        staff.goto(public + "/admin?lang=en"); staff.locator("#pin").fill("999999"); staff.locator("#pinForm button").click()
        wait_js(staff, "document.querySelectorAll('#chips li').length === 1")
        chips = staff.locator("#chips").inner_text()
        assert "No TV" in chips and "No song maker" not in chips and "GB" not in chips, chips  # the disk only when it's short; no maker: said on Songs
        assert staff.locator("#chips li").first.get_attribute("data-state") == "bad"
        alerts = staff.locator("#alerts").inner_text()
        assert "Open the TV page on the karaoke PC." in alerts, alerts
        assert staff.get_by_role("button", name="Open the TV page").is_visible()  # this page is on the PC: one click
        assert "Switch it on" not in alerts  # no song maker here: nothing to switch on
        web.test_client().post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "test-track"})
        with web.config["lock"]: web.config["party"].next()          # on stage, with no TV page showing it
        wait_js(staff, "state.now_playing?.name === 'Anna'")
        assert staff.locator("#phase").inner_text() != "No TV"   # the TV is said once, in the bar and the alert
        assert staff.locator("#playhead").is_hidden()                  # and no time left frozen where no TV plays it
        staff.get_by_role("tab", name="Songs").click()
        staff.get_by_text("This PC has no song maker: only Ready songs and karaoke videos play.").wait_for()
        assert staff.locator("#makeAhead").is_hidden() and not errors
    finally: staff.close()


def test_staff_see_when_the_pc_stopped_answering_and_cannot_tap_meanwhile(browser, stage):
    _, _, public = stage
    staff = browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce")
    try:
        staff.goto(public + "/admin?lang=en"); staff.locator("#pin").fill("999999"); staff.locator("#pinForm button").click()
        wait_js(staff, "state !== null")
        staff.route("**/api/state*", lambda r: r.abort())
        staff.locator("#connection").wait_for(state="visible")
        assert "Can't reach the karaoke PC since" in staff.locator("#connection").inner_text()
        assert staff.evaluate("getComputedStyle(document.getElementById('pause')).pointerEvents") == "none"
        staff.unroute("**/api/state*")
        staff.locator("#connection").wait_for(state="hidden")
        assert staff.evaluate("getComputedStyle(document.getElementById('pause')).pointerEvents") != "none"
    finally: staff.close()


def test_a_waiting_button_spins_and_a_sign_out_keeps_the_change(browser, stage):
    web, _, public = stage
    staff = browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce")
    try:
        staff.goto(public + "/admin?lang=en"); staff.locator("#pin").fill("999999"); staff.locator("#pinForm button").click()
        wait_js(staff, "state !== null")
        held = []
        staff.route("**/api/admin/event", lambda r: held.append(r))  # the answer is slow to come
        staff.locator("#eventToggle").click()
        wait_js(staff, "document.getElementById('eventToggle').getAttribute('aria-busy') === 'true'")
        held[0].continue_(); staff.unroute("**/api/admin/event")
        wait_js(staff, "state.event.open === false && !document.getElementById('eventToggle').hasAttribute('aria-busy')")
        web.config["party"].event_open = True; wait_js(staff, "state.event.open === true")
        staff.evaluate("staff = 'gone'")  # tonight's token no longer works
        staff.locator("#eventToggle").click()
        staff.locator("#lock").wait_for(state="visible")
        assert "Enter the PIN again and your last change goes through" in staff.locator("#lockMsg").inner_text()
        staff.locator("#pin").fill("999999"); staff.locator("#pinForm button").click()
        wait_js(staff, "state?.event?.open === false")  # closing requests, as staff tried, went through after the PIN
        assert web.config["party"].event_open is False
    finally: staff.close()


# One name per thing in each language: the PC the app runs on, the TV, the venue's look and a song's backdrop.
# (A separate TV laptop is its own thing and keeps its name.)
SAME_NAMES = {
    "en": [r"(?<!TV )\blaptop\b", r"TV screen", r"\btheme\b", r"song'?s? look"],
    "de": [r"Fernseh", r"(?<!TV-)Laptop", r"\bThema\b", r"\bLooks?\b", r"(auf dem|am) Bildschirm\b"],
    "es": [r"portátil(?! de la tele)", r"[Pp]antalla de la tele|en la pantalla|[Mm]ira la pantalla", r"\b[Tt]ema\b",
           r"[Ee]stilo de la (letra|canción)", r"Aspecto del local"],
    "fr": [r"PC portable(?! de la télé)", r"l'écran\b|[ÉE]cran de la télé", r"thème", r"Apparence", r"[Ss]tyle (des paroles|de la chanson)"],
}


def test_the_staff_pages_live_regions_are_written_only_when_their_text_changes(browser, stage):
    web, _, public = stage
    tv, head = web.test_client(), {"X-Player": "tv-1"}
    tv.get("/api/state", headers=head)
    tv.post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "test-track"}); tv.post("/api/next", json={}, headers=head)
    staff = browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce")
    try:
        staff.goto(public + "/admin?lang=en"); staff.locator("#pin").fill("999999"); staff.keyboard.press("Enter")
        wait_js(staff, "state?.now_playing?.name === 'Anna'"); staff.wait_for_timeout(500)
        staff.evaluate("""() => { window.liveWrites = [];
          for (const n of document.querySelectorAll('[aria-live], [role=status], [role=alert]'))
            new MutationObserver(() => liveWrites.push(n.id || n.className)).observe(n, { childList: true, characterData: true, subtree: true }); }""")
        staff.wait_for_timeout(5000)                                      # two or three polls with nothing new
        assert staff.evaluate("liveWrites") == []                          # a screen reader hears nothing again
    finally: staff.close()


def test_each_language_calls_one_thing_by_one_name(browser, stage):
    import re
    _, local, _ = stage
    page = browser.new_page()
    try:
        page.goto(local + "/admin")
        words = page.evaluate("""() => {
          const out = {}, walk = (v, lang) => typeof v === "string" ? out[lang].push(v)
            : typeof v === "function" ? out[lang].push(v.toString().replace(/^[^=]*=>/, ""))
            : v && typeof v === "object" ? Object.values(v).forEach(x => walk(x, lang)) : 0;
          for (const lang of ["en", "de", "es", "fr"]) {
            out[lang] = [];
            for (const table of ["guest", "staff", "tv"]) walk(WORDS[table][lang], lang);
            for (const look of Object.values(WORDS.voices)) walk(look[lang], lang);
          }
          return out;
        }""")
        wrong = [(lang, rule, text) for lang, rules in SAME_NAMES.items() for rule in rules for text in words[lang] if re.search(rule, text)]
        assert not wrong, "\n".join(f"{lang} {rule!r}: {text}" for lang, rule, text in wrong)
    finally: page.close()


def test_every_page_speaks_each_of_the_venues_languages(browser, stage):
    web, local, public = stage
    staff_pin = {"X-Pin": "999999"}
    assert web.test_client().post("/api/admin/settings", json={"ui_languages": ["es", "fr", "en", "de"]}, headers=staff_pin).json["ok"]
    p = browser.new_page(viewport={"width": 390, "height": 844}, reduced_motion="reduce"); errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    blank = """() => [...document.querySelectorAll("[data-t], [data-say]")].filter(n => !n.textContent.trim()).map(n => n.outerHTML.slice(0, 80))
                 .concat([...document.querySelectorAll("[data-tp]")].filter(n => !n.placeholder).map(n => n.outerHTML.slice(0, 80)))"""
    try:
        for lang in ("en", "de", "es", "fr"):
            p.goto(f"{public}/?lang={lang}")
            wait_js(p, f"state && document.documentElement.lang === '{lang}'")
            assert p.locator(".lang button").count() == 4 and not p.evaluate(blank), lang
            assert p.locator(".lang button[aria-pressed='true']").get_attribute("data-lang") == lang  # shows which is on
        p.goto(public + "/"); wait_js(p, "state && document.documentElement.lang === 'en'")  # the phone's own language is offered
        p.evaluate("localStorage.clear()")
        web.test_client().post("/api/admin/settings", json={"ui_languages": ["fr"]}, headers=staff_pin)
        p.goto(public + "/"); wait_js(p, "state && document.documentElement.lang === 'fr'")  # English isn't offered: French
        assert p.locator(".lang").is_hidden()  # one language: nothing to switch
        for lang in ("de", "es", "fr", "en"):  # staff pick from every language
            p.goto(public + "/admin"); p.locator(f".lang button[data-lang='{lang}']").click()
            wait_js(p, f"document.documentElement.lang === '{lang}'")
            assert not [n for n in p.evaluate(blank) if "panel" not in n], lang
        web.test_client().post("/api/admin/settings", json={"ui_languages": ["es", "fr"]}, headers=staff_pin)
        p.goto(local + "/tv")
        wait_js(p, "document.getElementById('free').textContent.includes('escenario')")
        assert p.locator("#free").inner_text().splitlines() == ["El escenario está libre. ¡Escanea el código y elige una canción!",
                                                               "La scène est libre. Scanne le code et choisis une chanson\u00a0!"]
        web.test_client().post("/api/admin/settings", json={"songs_per_singer": 1}, headers=staff_pin)
        p.goto(local + "/print"); wait_js(p, "document.querySelector('.ruleLimit')?.textContent.includes('Hasta')")
        assert p.locator(".ruleLimit").first.inner_text().startswith("Hasta 1 canción en espera")  # one, not "1 canciones"
        assert "Escanea el código del karaoke." in p.locator(".steps").first.inner_text() and not p.evaluate(blank)
        assert not errors
    finally: p.close()


def test_a_venue_colour_too_dim_to_read_fills_but_never_writes(browser, stage):
    web, _, public = stage
    pin = {"X-Pin": "999999"}
    p = browser.new_page(reduced_motion="reduce")
    role = lambda name: p.evaluate(f"getComputedStyle(document.documentElement).getPropertyValue('{name}').trim()")
    try:
        web.test_client().post("/api/admin/settings", json={"look": "stage", "accent": "#c0503a"}, headers=pin)  # 3.9:1 on stage
        p.goto(public + "/"); wait_js(p, "state && getComputedStyle(document.documentElement).getPropertyValue('--accent').trim() === '#c0503a'")
        assert role("--accent-text") == role("--fg") and p.evaluate("getComputedStyle(document.querySelector('.ghost, .link')).color") == "rgb(247, 239, 230)"
        web.test_client().post("/api/admin/settings", json={"accent": "#4a8fcf"}, headers=pin)  # 4.6:1 on the panels too: it may write
        p.goto(public + "/"); wait_js(p, "state && getComputedStyle(document.documentElement).getPropertyValue('--accent').trim() === '#4a8fcf'")
        assert role("--accent-text") == "#4a8fcf"
    finally: p.close()


def test_adding_a_night_changes_nothing_tonight(browser, stage):
    from datetime import date, timedelta
    web, _, public = stage
    staff = browser.new_page(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
    try:
        staff.goto(public + "/admin?lang=en"); staff.locator("#pin").fill("999999"); staff.locator("#pinForm button").click()
        staff.locator("#panel").wait_for(state="visible")
        everyday = staff.evaluate("state.look.look")
        staff.locator("#tab-setup").click()
        staff.locator("#addNight").click()
        wait_js(staff, "state?.nights?.length === 1")
        assert staff.evaluate("state.nights[0]") == {"date": (date.today() + timedelta(days=1)).isoformat(), "look": everyday, "yearly": True}
        assert staff.evaluate("state.look.night") == ""
    finally: staff.close()


def test_skip_during_audio_loading_keeps_next_singer(browser, stage):
    web, local, _ = stage
    c = web.test_client()
    for name in ("Skipped", "Next"):
        c.post("/api/queue", json={"name": name, "song_id": "test-track"})
    p = browser.new_page(reduced_motion="reduce"); skipped = []
    def load(route):
        if not skipped:
            skipped.append(True)
            entry = web.config["party"].now_playing
            c.post("/api/admin/skip", json={"id": entry["id"]}, headers={"X-Pin": "999999"})
            route.abort()
        else: route.continue_()
    p.route("**/instrumental.m4a", load)
    try:
        p.goto(local + "/tv")
        wait_js(p, "state?.now_playing?.name === 'Next' || document.querySelector('#clapWho').textContent === 'Next'")
        assert skipped and not web.config["party"].queue and not web.config["party"].failures  # Next was not dropped
    finally: p.close()


def test_the_backdrops_hear_the_music_at_any_volume(browser, stage):
    web, local, _ = stage
    web.test_client().post("/api/admin/volume", json={"level": 0.05}, headers={"X-Pin": "999999"})
    web.test_client().post("/api/queue", json={"name": "Quiet", "song_id": "test-track"})
    p = browser.new_page(reduced_motion="reduce")
    try:
        p.goto(local + "/tv")
        wait_js(p, "scene === 'singing' && state.volume === 0.05")
        wait_js(p, "level > 0.3", timeout=3000)  # the room's volume must not flatten the backdrops' beat
        wait_js(p, "music.mid > 0.1 && music.mid > 10 * music.high", timeout=3000)  # the 440 Hz tone, heard in the mid band
    finally: p.close()


def set_display(web, **values):
    assert web.test_client().post("/api/admin/settings", json={"display": values}, headers={"X-Pin": "999999"}).status_code == 200


def test_staff_not_the_pc_decide_how_the_tv_backdrop_moves(browser, stage):
    web, local, _ = stage
    set_display(web, motion="full")
    p = browser.new_page(reduced_motion="reduce")  # a Windows setting must not freeze the TV without anyone knowing
    frames = lambda: p.evaluate("theme.frames")  # a canvas on the graphics chip reads back blank: count what it draws
    try:
        p.goto(local + "/tv?demo=rock")
        wait_js(p, "themeMotion === 'full' && document.querySelector('#bg canvas') && theme.frames > 3")
        first = frames(); p.wait_for_timeout(300)
        assert frames() > first
        set_display(web, motion="still")
        wait_js(p, "themeMotion === 'still'", timeout=5000)
        p.wait_for_timeout(300); first = frames(); p.wait_for_timeout(500)
        assert frames() == first
    finally: p.close()


def mean_luminance(browser, png):
    """A screenshot's mean relative luminance, 0 (black) to 1 (white), decoded by the browser: no image library needed."""
    page = browser.new_page()
    try:
        return page.evaluate("""async png => {
            const img = await createImageBitmap(await (await fetch('data:image/png;base64,' + png)).blob());
            const g = new OffscreenCanvas(img.width, img.height).getContext('2d'); g.drawImage(img, 0, 0);
            const d = g.getImageData(0, 0, img.width, img.height).data, lin = v => (v /= 255) <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
            let sum = 0;
            for (let i = 0; i < d.length; i += 4) sum += 0.2126 * lin(d[i]) + 0.7152 * lin(d[i + 1]) + 0.0722 * lin(d[i + 2]);
            return sum / (d.length / 4); }""", base64.b64encode(png).decode())
    finally: page.close()


def backdrop_only(p):
    """Hide the words and panels but keep their places, so a screenshot shows the backdrop alone."""
    p.evaluate("document.querySelectorAll('.scene').forEach(s => { s.style.opacity = 0; })")
    p.wait_for_timeout(200)


@pytest.mark.parametrize("moment", [5, 20])
def test_the_album_aurora_draws(browser, stage, moment):
    web, local, _ = stage
    set_display(web, motion="full")
    p = browser.new_page(viewport={"width": 1280, "height": 720}); errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    try:
        p.goto(local + f"/tv?demo=cover&t={moment}")
        wait_js(p, "look && state && themeMotion === 'full' && theme.frames > 3")
        backdrop_only(p)
        sky = mean_luminance(browser, p.screenshot(clip={"x": 0, "y": 0, "width": 1280, "height": 160}))
        assert sky > 0.02, sky  # the aurora is there, above the words
        assert not errors
    finally: p.close()


SCENES = ("cover", "celtic", "neon80s", "disco", "rock", "ballad", "pop", "halloween", "graveyard", "webs", "cauldron",
          "knot", "hills", "harp", "curtain", "spotlight", "brass", "tubes", "sky")


@pytest.mark.parametrize("name", SCENES)
def test_every_scene_is_drawn_by_the_graphics_chip_with_no_dark_box_behind_the_words(browser, stage, name):
    web, local, _ = stage
    set_display(web, motion="full")
    p = browser.new_page(viewport={"width": 1280, "height": 720}); errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.on("console", lambda m: errors.append(m.text) if m.type == "error" and "ERROR" in m.text else None)  # a shader that won't compile
    try:
        p.goto(local + f"/tv?demo={name}&t=5")
        wait_js(p, "look && state && themeMotion === 'full' && theme.frames > 3")
        assert p.evaluate("n => Object.hasOwn(THEMES, n) && document.body.className === THEMES[n].cls", name)  # this scene, not the aurora
        assert p.locator("#bg canvas").count() == 1 and not p.evaluate("document.getElementById('bg').style.background")  # not the still fallback
        assert p.evaluate("darkBox()") is None  # the backdrop isn't dimmed behind the words
        backdrop_only(p)
        whole = mean_luminance(browser, p.screenshot())
        assert whole > 0.003, whole  # a picture there
        assert not errors, errors
    finally: p.close()


def test_a_kick_lifts_the_backdrop_12_percent_at_most_3_times_a_second(browser, stage):
    web, local, _ = stage
    set_display(web, motion="full")
    p = browser.new_page(viewport={"width": 640, "height": 360})
    try:
        p.goto(local + "/tv?demo=cover&t=5")
        wait_js(p, "state && themeMotion === 'full' && theme.frames > 1")
        flashes = p.evaluate("""[i => i % 2, () => Math.random(), () => 1].map(kick => {
            const limit = BACKDROP.limiter(), at = [];
            let before = 0;
            for (let i = 0; i < 300; i++) { const v = limit(kick(i), i / 60); if (v > before + 1e-9) at.push(i / 60); if (v > 1) return null; before = v; }
            return at; })""")
        for at in flashes:  # a kick on every other frame, random ones, one held kick: five seconds of them
            assert at and all(b - a > 1 / 3 for a, b in zip(at, at[1:])), at  # so no second holds more than three
        p.evaluate("""() => { theme.stop(); document.getElementById('bg').replaceChildren(); window.fakeMusic = { bass: 0, mid: 0, high: 0, kick: 0 };
            window.probe = THEMES.cover.start(document.getElementById('bg'),
                { palette: DEFAULT_PALETTE, seed: 'kick', motion: 'full', time: () => 5, bands: () => fakeMusic, box: () => null }); }""")
        backdrop_only(p)
        wait_js(p, "probe.frames > 2")
        calm = mean_luminance(browser, p.screenshot())
        p.evaluate("fakeMusic.kick = 1")
        frames = p.evaluate("probe.frames"); wait_js(p, f"probe.frames > {frames + 2}")
        lifted = mean_luminance(browser, p.screenshot())
        assert 1.05 < lifted / calm <= 1.125, (calm, lifted)
    finally: p.close()


def test_lite_mode_draws_at_half_size_and_30_frames_a_second(browser, stage):
    web, local, _ = stage
    set_display(web, motion="full")
    p = browser.new_page(viewport={"width": 2560, "height": 1440})
    try:
        p.goto(local + "/tv?demo=cover&t=5&lite=1")
        wait_js(p, "state && themeMotion === 'full' && theme.frames > 3")
        assert p.evaluate("[document.querySelector('#bg canvas').width, document.querySelector('#bg canvas').height]") == [960, 540]  # 1920x1080 at most, halved
        before = p.evaluate("theme.frames"); p.wait_for_timeout(1000)
        assert 2 <= p.evaluate("theme.frames") - before <= 32  # moving, not frozen (a busy test PC drawing in software manages a few), and capped at 30
    finally: p.close()


def test_calm_and_still_take_the_movement_out_of_the_words_but_keep_every_word(browser, stage):
    web, local, _ = stage
    set_display(web, motion="full")
    p = browser.new_page(viewport={"width": 1280, "height": 720}, reduced_motion="reduce")  # the staff decide, not Windows
    styles = """[getComputedStyle(document.querySelector('#lines .w')).transitionDuration,
                  getComputedStyle(document.querySelector('#upnext .who')).animationName,
                  getComputedStyle(document.querySelector('#upnext .qrcorner .qr')).width]"""
    try:
        p.goto(local + "/tv?demo=pop&t=8")  # pop: words that jump as they are sung, one being sung at 8 s
        wait_js(p, "look && state && document.documentElement.dataset.motion === 'full' && document.querySelectorAll('#lines .w').length > 3")
        assert p.evaluate(styles)[:2] == ["0.14s", "sweep"]
        fade = p.evaluate("""(s => { fillLine(s, lyrics[0], 0); return s.getAnimations().map(a => [a.effect.getTiming().duration,
            Object.keys(a.effect.getKeyframes()[0]).filter(k => !['offset', 'computedOffset', 'easing', 'composite'].includes(k))]); })(slots[0])""")
        assert fade and all(f == [150, ["opacity"]] for f in fade), fade  # a new line fades in quickly and never slides
        assert p.evaluate("document.querySelector('#title p').id") == "tSinger"  # the title card brings the singer's name first
        for motion in ("calm", "still"):
            set_display(web, motion=motion)
            wait_js(p, f"document.documentElement.dataset.motion === '{motion}'", timeout=5000)
            duration, sweep, code = p.evaluate(styles)
            assert (duration, sweep, code) == ("0s", "none", "172.8px"), (motion, duration, sweep, code)  # the code is big at once
            assert p.evaluate("document.querySelectorAll('#lines .w').length") > 3
    finally: p.close()


def test_the_tv_tells_staff_which_chip_draws_it_and_how_fast_and_meters_itself(browser, stage):
    web, local, _ = stage
    set_display(web, motion="full")
    p = browser.new_page(viewport={"width": 1280, "height": 720}); sent = []
    p.on("request", lambda r: sent.append(r.headers.get("x-draw", "")) if "/api/state" in r.url else None)
    try:
        p.goto(local + "/tv")  # the lobby has a backdrop too
        wait_js(p, "theme && theme.frames > 30 && theme.fps > 0 && theme.chip")
        sent.clear(); p.wait_for_timeout(2500)
        fps, _, chip = next(s for s in reversed(sent) if s[:1].isdigit()).partition(" ")
        assert 0 < int(fps) <= 240 and chip == p.evaluate("theme.chip")
        assert web.test_client().get("/api/admin/health", headers={"X-Pin": "999999"}).json["tv"]["chip"] == chip[:80]
        p.goto(local + "/tv?demo=cover&meter=1")  # the meter, for checking a scene's cost on a PC
        wait_js(p, "/ ms/.test(document.getElementById('meter')?.textContent || '')", timeout=20000)
        text = p.locator("#meter").inner_text()
        assert all(part in text for part in (" fps", "size ", " ms", p.evaluate("theme.chip"))), text
    finally: p.close()


def test_a_still_backdrop_is_drawn_once_and_keeps_the_words(browser, stage):
    _, local, _ = stage  # the test stage's TV is set to still
    p = browser.new_page(viewport={"width": 1280, "height": 720})
    try:
        p.goto(local + "/tv?demo=cover&t=5")
        wait_js(p, "look && state && themeMotion === 'still' && theme.frames >= 1")
        p.wait_for_timeout(700)  # drawn again only when the lyric block moves
        before = p.evaluate("theme.frames"); p.wait_for_timeout(1000)
        assert p.evaluate("theme.frames") == before <= 3
        assert p.evaluate("document.querySelectorAll('#lines .w').length") > 3
        backdrop_only(p)
        assert mean_luminance(browser, p.screenshot(clip={"x": 0, "y": 0, "width": 1280, "height": 160})) > 0.02
    finally: p.close()


def test_without_webgl_the_backdrop_is_a_still_gradient_in_the_album_colours(browser, stage):
    _, local, _ = stage
    p = browser.new_page(); errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.add_init_script("""HTMLCanvasElement.prototype.getContext = (get => function (kind, ...rest) {
        return /webgl/.test(kind) ? null : get.call(this, kind, ...rest); })(HTMLCanvasElement.prototype.getContext)""")
    try:
        p.goto(local + "/tv?demo=cover&t=5")
        wait_js(p, "theme && look")
        background = p.evaluate("getComputedStyle(document.getElementById('bg')).backgroundImage")
        assert "gradient" in background and "31, 107, 74" in background, background
        assert not p.locator("#bg canvas").count() and not errors
    finally: p.close()


def test_demo_clock_can_be_frozen_inside_a_long_gap(browser, stage):
    _, local, _ = stage
    p = browser.new_page(reduced_motion="reduce")
    try:
        p.goto(local + "/tv?demo=cover&t=20")
        wait_js(p, "look && !document.getElementById('gap').hidden")
        p.wait_for_timeout(300)
        assert p.evaluate("songTime()") == 20
        assert p.evaluate("Math.max(...lyrics.slice(1).map((l, i) => l.start - lyrics[i].end))") > 10
        texts = p.evaluate("lyrics.map(l => l.text)")
        assert len(texts) > len(set(texts))  # a hook line that comes back
        assert p.evaluate("Math.max(...lyrics.map(l => l.words.length))") >= 15  # one line long enough to wrap
        assert p.evaluate("DEMO_LENGTH > lyrics.at(-1).end")
    finally: p.close()


@pytest.mark.parametrize("layout", ["classic", "scroll", "bigline", "ball"])
def test_each_lyric_screen_stays_on_screen_and_marks_sung_words(browser, stage, layout):
    _, local, _ = stage
    p = browser.new_page(viewport={"width": 1280, "height": 720}, reduced_motion="reduce"); errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    try:
        p.goto(local + f"/tv?demo=cover&layout={layout}&t=36")  # halfway through the long line, the next one shown
        wait_js(p, "document.querySelector('#lines .line.now .w.done')")
        p.wait_for_timeout(300)  # the scroll screen's slide
        shown = ".line.now" if layout == "scroll" else ".line.now, .line.next:not(:empty)"
        boxes = p.evaluate(f"""[...document.querySelectorAll('#lines :is({shown})')].map(l => {{
            const r = l.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; }})""")
        bar = p.evaluate("document.querySelector('#singing .bottom').getBoundingClientRect().top")
        assert len(boxes) == (1 if layout == "scroll" else 2)
        for left, top, right, bottom in boxes:
            assert left >= 0 and top >= 0 and right <= 1280 and bottom <= bar, (layout, (left, top, right, bottom), bar)
        assert p.evaluate("document.querySelectorAll('#lines .line.now .w.on').length") == 1
        assert not errors
    finally: p.close()


def test_pages_pass_automated_accessibility_checks(browser, stage):
    """axe-core, the open-source engine behind most accessibility audits: no serious or critical problems."""
    from axe_playwright_python.sync_playwright import Axe
    web, local, public = stage
    web.test_client().post("/api/queue", json={"name": "Ana", "song_id": "test-track"})
    p = browser.new_page(reduced_motion="reduce")
    problems = []
    p.on("pageerror", lambda e: problems.append(f"{p.url} script error: {e}"))
    def check(url):
        for v in Axe().run(p).response["violations"]:
            if v["impact"] in ("serious", "critical"):
                problems.append(f"{url} {v['id']}: {v['help']} ({len(v['nodes'])}x, e.g. {v['nodes'][0]['target']})")
    for url in (public + "/", public + "/admin", local + "/tv", local + "/print", public + "/board", public + "/stage"):
        p.goto(url); p.wait_for_timeout(1500)
        check(url)
    p.goto(public + "/admin"); p.locator("#pin").fill("999999"); p.locator("#pinForm button").click()  # the staff desk: each tab, each look
    p.locator("#panel").wait_for(state="visible")
    for look in ("stage", "pub", "neon", "daylight", "halloween"):
        web.config["settings"]["look"] = look
        for tab in ("songs", "setup", "tonight"):
            p.goto(f"{public}/admin#{tab}"); p.wait_for_timeout(900)
            check(f"{public}/admin#{tab} in {look}")
    p.close()
    assert not problems, "\n".join(problems)


def test_music_fills_the_room_between_singers_and_stops_for_the_singer(browser, stage):
    web, local, _ = stage
    web.config["settings"]["idle_music"] = True
    p = browser.new_page(reduced_motion="reduce"); errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    try:
        p.goto(local + "/tv")
        start = time.monotonic()
        wait_js(p, "filler !== null && level > 0.3", 5000)                 # an open night, nobody waiting: music within 5 s
        assert time.monotonic() - start < 5
        assert "Track" in p.locator("#nowPlaying").inner_text() and p.locator("#singalong").is_visible() and not p.locator("#free").is_visible()
        web.test_client().post("/api/queue", json={"name": "Anna", "song_id": "test-track"})
        wait_js(p, "scene === 'singing'")
        assert p.evaluate("filler === null && fillerFading === null")       # the singer starts in silence
        assert not p.locator("#singalong").is_visible()
        wait_js(p, "scene === 'lobby' && filler !== null", 15000)          # after the applause, music again
        web.config["settings"]["idle_music"] = False                       # staff switch it off
        wait_js(p, "filler === null", 5000)
        assert not errors
    finally: p.close()


def test_music_plays_from_the_applause_until_the_next_singer_starts(browser, stage, tmp_path):
    web, local, _ = stage
    library = tmp_path / "library"
    shutil.copytree(library / "test-track", library / "test-tune")  # the one song nobody sings
    (library / "test-tune" / "song.json").write_text(json.dumps({"artist": "Test", "title": "Tune", "duration": 1.5, "theme": "cover"}))
    web.config["settings"].update(gap_music=True, interlude_seconds=1, upnext_seconds=4, applause=False)
    c = web.test_client(); c.get("/api/search?q=tune")  # a search looks for new songs
    p = browser.new_page(reduced_motion="reduce"); errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    try:
        p.goto(local + "/tv"); wait_js(p, "state !== null && ctx.state === 'running'")
        # what the room hears, ten times a second: the scene, whether music plays, and which
        p.evaluate("window.heard = []; setInterval(() => heard.push([scene, !!gap && !gap.el.paused && level > 0.02, gap?.el.src.split('/').at(-2) || '']), 100); 0")
        for name in ("Anna", "Ben"): c.post("/api/queue", json={"name": name, "device": name, "song_id": "test-track"})
        wait_js(p, "scene === 'singing' && current.name === 'Ben'", 30000)
        heard = p.evaluate("heard")
        first = next(i for i, h in enumerate(heard) if h[0] == "applause")
        between = [h for h in heard[first:] if h[0] != "singing"]
        assert {"applause", "interlude", "upnext"} <= {h[0] for h in between}
        assert sum(h[1] for h in between) > 0.6 * len(between)                     # silent only while it loads and in the last second
        assert {h[2] for h in between} - {""} == {"test-tune"}                      # never the song of the line
        assert p.evaluate("gap") is None                                           # the singer has the stage
        wait_js(p, "scene === 'applause' && gap !== null", 15000)
        wait_js(p, "scene === 'lobby' && gap === null", 15000)                     # nobody left: that is the lobby's own music
        c.post("/api/queue", json={"name": "Cara", "device": "Cara", "song_id": "test-track"})
        wait_js(p, "scene === 'upnext' && gap !== null")
        c.post("/api/admin/pause", json={"paused": True}, headers={"X-Pin": "999999"})
        wait_js(p, "state.paused"); p.wait_for_timeout(1500)
        assert p.evaluate("scene === 'upnext' && !gap.el.paused")                  # the singer isn't there yet: music goes on
        web.config["settings"]["gap_music"] = False
        wait_js(p, "gap === null", 5000)
        assert not errors
    finally: p.close()


def drums(seconds=60, gap=0.5, wobble=0.0, faster=0.0):
    """A song with a beat every `gap` seconds over a steady tone: something to dance to, and to hear stop."""
    rate, at, hits = 8000, 0.25, []
    while at < seconds:
        hits.append(int(at * rate)); at += gap * (1 + wobble * math.sin(7 * at)) * (1 - faster * at / seconds)
    sound = [int(5000 * math.sin(2 * math.pi * 440 * i / rate)) for i in range(rate)] * seconds
    for hit in hits:
        for i in range(min(400, len(sound) - hit)):
            sound[hit + i] += int(20000 * math.exp(-i / 80) * math.sin(2 * math.pi * 80 * i / rate))
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes(array.array("h", (max(-32768, min(32767, v)) for v in sound)).tobytes())
    return out.getvalue()


@pytest.fixture
def dance_floor(browser, stage, tmp_path):
    """The TV with music between singers, a song with a beat, and staff who can start a dance."""
    web, local, public = stage
    for stem in ("instrumental.m4a", "vocals.m4a"): (tmp_path / "library" / "test-track" / stem).write_bytes(drums())
    web.config["settings"].update(idle_music=True, display={"theme": "venue", "motion": "full"})
    p = browser.new_page(reduced_motion="reduce", viewport={"width": 1366, "height": 768}); errors = []
    p.on("pageerror", lambda e: errors.append(str(e))); p.on("console", lambda m: m.type == "error" and "Failed to load" not in m.text and errors.append(m.text))  # the song has no cover
    p.goto(local + "/tv"); wait_js(p, "filler !== null")
    yield web, p, lambda: web.test_client().post("/api/admin/filler", json={"action": "dance"}, headers={"X-Pin": "999999"})
    p.close()
    assert not errors


def test_the_beat_is_found_and_a_song_without_a_steady_one_is_not_danced_to(dance_floor):
    web, p, dance = dance_floor
    find = """async wav => { const r = await DANCE.beats(await ctx.decodeAudioData(Uint8Array.from(atob(wav), c => c.charCodeAt(0)).buffer));
      return [r.bpm, r.steady, Math.max(...r.times.slice(4, -4).map(t => Math.abs(((t - 0.25) / 0.5 + 0.5) % 1 - 0.5) * 0.5))]; }"""
    bpm, steady, off = p.evaluate(find, base64.b64encode(drums(30)).decode())
    assert abs(bpm - 120) < 1 and steady > 0.95 and off < 0.03
    assert p.evaluate(find, base64.b64encode(drums(30, wobble=0.35)).decode())[1] < p.evaluate("STEADY")
    assert p.evaluate(find, base64.b64encode(drums(60, faster=0.2)).decode())[1] > 0.95   # one that speeds up is still easy to follow


def test_the_room_dances_freezes_in_silence_and_a_singer_ends_it(dance_floor):
    web, p, dance = dance_floor
    assert p.locator("#singalong").is_visible() and not p.locator("#dance").is_visible()
    dance(); wait_js(p, "!!filler?.steps")
    p.wait_for_timeout(300)
    assert p.locator("#dancer").is_visible() and p.locator("#danceQr svg").is_visible() and "Track" in p.locator("#danceSong").inner_text()
    assert p.evaluate("[filler.steps.parts[0].move, moveNames(filler.steps.parts[0])[0]]") == ["ready", "Get ready!"]   # a slow computer is past it by now
    assert p.locator("#danceMove").inner_text()
    assert not any(p.locator(s).is_visible() for s in ("#singalong", "#free", "#pub", "#joinQr", "#dance .freeze"))
    assert p.evaluate("stage.r.info.render.triangles > 9000 && stage.team().length === 3")   # somebody is on the stage
    assert not p.evaluate("filler.steps.parts.some(x => x.move === 'freeze')")   # never by itself
    p.evaluate("""() => { window.held = []; const ear = new Uint8Array(analyser.fftSize);
      setInterval(() => { const x = filler?.steps?.parts.find(x => x.move === "freeze"), at = x && DANCE.beatAt(filler.steps.times, fillerTime()); if (x && at > x.from + 1 && at < x.to - .5) { analyser.getByteTimeDomainData(ear); held.push(Math.max(...ear.map(v => Math.abs(v - 128)))); } }, 20); }""")
    p.evaluate("stage.r.render = () => {}")   # without a graphics chip drawing leaves no time to listen
    web.test_client().post("/api/admin/filler", json={"action": "freeze"}, headers={"X-Pin": "999999"})  # staff press Freeze!
    wait_js(p, "$('dance').classList.contains('frozen')")
    assert p.locator("#dance .freeze").is_visible() and not p.locator("#danceMove").is_visible() and p.locator("#danceQr").is_visible()
    wait_js(p, "!$('dance').classList.contains('frozen')")
    count, loudest = p.evaluate("[held.length, Math.max(...held)]")
    assert count > 3 and loudest <= 1   # silent through it, with polls coming in that set the volume
    wait_js(p, "level > 0.3", 3000)                                     # and the music is back
    assert p.locator("#danceMove").inner_text() and p.evaluate("filler.steps.parts.filter(x => x.move === 'freeze').map(x => x.to - x.from).join()") == "8"   # once
    web.test_client().post("/api/queue", json={"name": "Anna", "song_id": "test-track"})
    wait_js(p, "scene === 'singing'")
    assert p.evaluate("filler === null && fillerFading === null && !$('lobby').classList.contains('dancing')") and not p.locator("#dance").is_visible()


def test_a_calm_tv_plays_the_dance_songs_as_music(dance_floor):
    web, p, dance = dance_floor
    dance(); wait_js(p, "!!filler?.steps")
    web.config["settings"]["display"] = {"theme": "venue", "motion": "calm"}  # staff calm the TV during a dance
    wait_js(p, "filler && !filler.steps")
    assert p.locator("#singalong").is_visible() and not p.locator("#dance").is_visible()
    wait_js(p, "level > 0.3 && filler.hold.gain.value === 1", 3000)            # the song goes on, without the silences
    dance(); wait_js(p, "filler === null", 5000); wait_js(p, "filler !== null")
    assert p.evaluate("typeof filler.dance === 'string' && filler.steps === null") and p.locator("#singalong").is_visible()


def test_the_dance_fits_the_screen_in_every_language(dance_floor):
    web, p, dance = dance_floor
    web.config["settings"]["look"] = "halloween"  # the widest letters
    dance(); wait_js(p, "!!filler?.steps")
    p.evaluate("filler.sources.forEach(s => { s.loop = true; })")  # on a slow computer the song would be over first, and nothing left to measure
    check = """langs => { venueLangs = langs; speak(); const out = [], box = s => document.querySelector(s).getBoundingClientRect(), X = innerWidth * .05 - 1, Y = innerHeight * .05 - 1;
      const inside = (n, r) => { if (r.width && (r.left < X || r.top < Y || r.right > innerWidth - X || r.bottom > innerHeight - Y)) out.push(`${langs} ${n} is off the screen`); };
      const apart = (n, a, b) => { if (a.width && b.width && a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom) out.push(`${langs} ${n}: one over the other`); };
      const wide = s => { const r = document.createRange(); r.selectNodeContents(document.querySelector(s)); return r.getBoundingClientRect(); };
      $("dance").classList.remove("frozen"); $("danceNext").hidden = false; $("danceSong").textContent = "♪ A Song With Quite a Long Name (Remix) – An Artist and Some Friends"; $("danceWho").hidden = false; $("danceWho").textContent = both("tvThen", "Annabella Montgomery")[0];
      $("lobbyMsg").hidden = false; $("lobbyMsg").textContent = "The kitchen closes at ten"; $("prep").hidden = false; sayAll($("prepText"), "tvMaking", "Annabella", 5);
      for (const move of Object.keys(both("tvMoves")[0])) {
        [$("danceMove").textContent, $("danceMove2").textContent = ""] = moveNames({ move }); fitMove(); $("nextMove").textContent = moveNames({ move })[0];
        const m = $("danceMove"); if (m.scrollWidth > m.clientWidth + 1) out.push(`${langs} ${move} is cut off`);
        inside(move, box("#dance .move")); inside("next " + move, box("#danceNext")); apart(move, wide("#dance .move"), box("#lobby .lineup")); apart("next " + move, box("#danceNext"), box("#danceCard")); }
      inside("the song", box("#dance .top")); apart("the song and the code", box("#dance .top"), box("#danceCard")); apart("the song and the message", box("#dance .top"), box("#lobby .lineup"));
      $("dance").classList.add("frozen"); apart("freeze and the code", wide("#dance .freeze"), box("#danceCard")); const f = wide("#dance .freeze"); if (f.left < X || box("#dance .freeze").top < Y) out.push(`${langs} freeze is off the screen`);
      if (!box("#dance").width) out.push("the dance is over");
      return out; }"""
    for size in ((1366, 768), (1920, 1080), (1024, 768)):
        p.set_viewport_size({"width": size[0], "height": size[1]})
        for langs in (["en", "de"], ["de", "en"], ["fr", "es"], ["es", "fr"]):
            problems = p.evaluate(check, langs)
            assert not problems, f"{size}: " + "\n".join(problems)


MOVES_BIN = """const file = await (await fetch("/static/dancers/moves.bin")).arrayBuffer(), size = new Uint32Array(file, 0, 1)[0];
      const head = JSON.parse(new TextDecoder().decode(new Uint8Array(file, 4, size))), signs = new Set(head.signs), ground = Object.keys(head.moves).find(n => !signs.has(n) && n !== "ready");"""


def named_moves():
    """Every move that dance-songs.txt or dance.js asks for: { move: where }."""
    used = {}
    for line in Path("dance-songs.txt").read_text(encoding="utf-8").splitlines():
        if "|" in line and not line.startswith("#"):
            for w in line.split("|")[1].split(): used.setdefault(w.split("=")[-1], line.split("|")[0].strip())
    code = Path("static/dance.js").read_text(encoding="utf-8")
    for name in ("SAY", "OFTEN"):
        moves = re.findall(r"(\w+): \"", re.search(rf"const {name} = \{{(.*?)\}};", code, re.S)[1])
        assert len(moves) > 3
        used.update({m: name for m in moves if m not in used})
    styles = re.findall(r'"([^"]+)"', re.search(r"const STYLES = \{(.*?)\};", code, re.S)[1])
    assert len(styles) > 3
    used.update({m: "STYLES" for text in styles for m in text.split() if m not in used})
    return {m: where for m, where in used.items() if m not in ("/", "none")}


def test_every_dance_move_has_a_movement_a_picture_and_a_name(dance_floor):
    _, p, _ = dance_floor
    problems = p.evaluate("""async used => { const out = []; %s
      if (!signs.size) out.push("moves.bin names no signs");
      for (const [move, where] of Object.entries(used)) if (!Object.hasOwn(DANCE.MOVES, move)) out.push(`${where}: dance.js knows no move ${move}`);
      for (const [move, m] of Object.entries(DANCE.MOVES)) {
        const name = move === "left" ? "right" : move, takes = (head.moves[name] || []).flat();  // to the left: the mirror picture
        if (!m.sign) for (const lang of ["en", "de", "es", "fr"]) if (!WORDS.tv[lang].tvMoves[move]) out.push(`${move}: no name in ${lang}`);  // a sign shows the word that is sung
        if (!takes.length) out.push(`${move}: no movement`);
        if (move !== "ready" && (await fetch(`/static/dancers/moves/${name}.webp`)).status !== 200) out.push(`${move}: no picture`);
        for (const t of takes) if (!(t.b >= 2 && t.n >= 8 * t.b && 4 + size + 2 * head.wide * (t.o + t.n) <= file.byteLength) || head.wide !== 3 * head.joints.length + 9) out.push(`${move}: the file is cut off`);
      }
      const parts = DANCE.plan(Array.from({ length: 400 }, (_, i) => .3 + i * .5), [], Object.keys(DANCE.MOVES).join(" "));
      const holes = parts => parts.some((x, i) => i && x.from !== parts[i - 1].to);
      if (parts.some(x => x.move === "freeze") || holes(parts)) out.push("the plan has holes, or a freeze nobody asked for");
      for (let b = 1; b < 380; b++) {  // staff may press Freeze! at any moment
        const now = DANCE.freeze(parts, b), x = now.find(x => x.move === "freeze"), to = now[now.indexOf(x) + 1]?.to;
        if (!x || holes(now) || x.to - x.from !== 8 || x.from < b || x.from > b + 8 || now.length > parts.length + 2) out.push(`a freeze at beat ${b} went wrong`);
        if (DANCE.freeze(now, x?.from + 2) !== now) out.push(`a second freeze at beat ${b}`);
      }
      return out; }""" % MOVES_BIN, named_moves())
    assert not problems, "\n".join(problems)


def test_the_dancers_stay_on_the_floor_and_move_like_people(dance_floor):
    """Every move by the five people and a character: nobody sinks into the floor, comes apart or lets a hand jump."""
    _, p, dance = dance_floor
    dance(); wait_js(p, "!!filler?.steps")
    problems = p.evaluate("""async () => { const out = [], times = Array.from({ length: 1400 }, (_, i) => i * .5), names = Object.keys(DANCE.MOVES), drums = times.flatMap(() => [1, 0, .5, 0]); %s
      const parts = names.flatMap((move, i) => { const a = 16 * i, big = i %% 3 === 0; return signs.has(move) ? [{ from: a, to: a + 4, move: ground, base: a, big }, { from: a + 4, to: a + 8, move, base: a + 4, cue: true }, { from: a + 8, to: a + 16, move: ground, base: a, big, back: true }] : [{ from: a, to: a + 16, move, base: a, big }]; }), song = { times, bpm: 120, kick: drums, snap: drums, loud: times.map(() => 1), voice: new Float32Array(9999).fill(.6), lyrics: [{ start: 0, end: 700, words: [{ w: "bonanzaüi", t: 0, e: 700 }] }], shift: 0 };
      const render = stage.r.render; stage.r.render = () => {}; filler.steps = null;
      try { for (const three of [["queenie", "marvin", "dolly"], ["rocky", "danny", "pig"]]) { await stage.cast(three); const team = stage.team(), last = [];
        for (let b = 0, k = 0; b < parts[parts.length - 1].to - 1; b += 1 / 15, k++) {
          stage.draw(parts, b, b / 2, song, "pub");
          team.forEach((d, i) => { d.root.updateMatrixWorld(true); const at = n => d.by[n].getWorldPosition(stage.cam.position.clone()), hands = [at("L_Hand"), at("R_Hand")], where = `${names[Math.floor(b / 16)]}, beat ${(b %% 16).toFixed(1)}`;
            const foot = Math.min(at("L_Foot").y, at("R_Foot").y), head = at("Head").y;
            if (!(foot > .03 && foot < .5 && head > .8 && head < 2.2)) out.push(`${where}: foot ${foot}, head ${head}`);
            if (last[i]) hands.forEach((h, j) => { const v = h.distanceTo(last[i][j]) * 30; if (!(v < 14)) out.push(`${where}: a hand at ${v.toFixed(1)} m/s`); });
            last[i] = hands; }); } } } finally { stage.r.render = render; }
      return out.slice(0, 40); }""" % MOVES_BIN)
    assert not problems, "\n".join(problems)


def test_every_character_comes_once_before_one_comes_again(dance_floor):
    """The dancers change with every song: each is built, dances in its own place and leaves nothing behind."""
    web, p, dance = dance_floor
    p.set_viewport_size({"width": 480, "height": 270})
    dance(); wait_js(p, "!!filler?.steps"); p.evaluate("window.steps = filler.steps; window.invite = stage.cast; stage.cast = async () => {}")  # or the TV's next dance takes some of them
    web.config["settings"]["idle_music"] = False
    web.test_client().post("/api/admin/filler", json={"action": "stop"}, headers={"X-Pin": "999999"})  # or the dance goes on to the end of the song
    wait_js(p, "filler === null")
    came, problems, summer = p.evaluate("""async () => { const out = [], came = [], all = (await import("/static/characters/cast.js")).CHARACTERS, X = [0, -1.12, 1.12], now = Date.prototype.getMonth, render = stage.r.render;
      stage.r.render = () => {};  // drawing without a graphics card takes too long: the shaders are only checked
      const check = who => { stage.r.info.programs.forEach(x => x.getUniforms()); for (const b of [0, 40, 41]) stage.draw(steps.parts, b, b / 2, steps, "pub");
        stage.team().forEach((d, i) => { d.root.updateMatrixWorld(true); const at = n => d.by[n].getWorldPosition(stage.cam.position.clone()), head = at("Head"), foot = Math.min(at("L_Foot").y, at("R_Foot").y);
          if (!(Math.abs(at("Pelvis").x - X[i]) < .6 && foot > .01 && foot < .5 && head.y > .6 && head.y < 2.2)) out.push(`${who[i]}: at ${at("Pelvis").x}, foot ${foot}, head ${head.y}`); });
        if (stage.r.info.memory.geometries > 260 || stage.r.info.memory.textures > 90) out.push(`${who}: ${stage.r.info.memory.geometries} shapes and ${stage.r.info.memory.textures} pictures are kept`); };
      try { Date.prototype.getMonth = () => 11; for (let i = 0; i < 40 && all.some(n => !came.includes(n)); i++) { const who = await invite(); came.push(...who.filter(n => all.includes(n))); check(who); }
        Date.prototype.getMonth = () => 6; return [came, out, all.filter(n => n !== "santa").length]; } finally { Date.prototype.getMonth = now; stage.r.render = render; } }""")
    assert not problems, "\n".join(problems)
    assert len(came) >= summer + 1 and len(set(came[:summer + 1])) == summer + 1, came


def test_a_sign_moves_the_arms_and_the_dance_goes_on(dance_floor):
    """The word a singer sings is shown with the arms: feet, legs and hips are those of the dance without it."""
    _, p, dance = dance_floor
    dance(); wait_js(p, "!!filler?.steps")
    problems = p.evaluate("""async () => { const out = []; %s
      const times = Array.from({ length: 64 }, (_, i) => i * .5), drums = times.flatMap(() => [1, 0, .5, 0]), song = { times, bpm: 120, kick: drums, snap: drums, loud: times.map(() => 1), voice: new Float32Array(9), lyrics: [], shift: 0 };
      const render = stage.r.render; stage.r.render = () => {}; filler.steps = null;
      const at = (parts, b) => { stage.draw(parts, b, b / 2, song, "pub"); return stage.team().map(d => { d.root.updateMatrixWorld(true); return n => d.by[n].getWorldPosition(stage.cam.position.clone()); }).map(g => ({ still: ["Pelvis", "L_Thigh", "R_Thigh", "L_Calf", "R_Calf", "L_Foot", "R_Foot", "Spine2"].map(g), hands: ["L_Hand", "R_Hand"].map(g) })); };
      try {
        if (!signs.size) out.push("moves.bin names no signs");
        for (const move of signs) {
          const plain = [{ from: 0, to: 32, move: ground, base: 0 }], signed = [{ from: 0, to: 8, move: ground, base: 0 }, { from: 8, to: 10, move, base: 8, cue: true }, { from: 10, to: 32, move: ground, base: 0, back: true }]; let most = 0;
          for (const b of [6, 7.5, 8, 8.5, 9, 9.5, 10, 10.6, 12]) { const A = at(plain, b), B = at(signed, b);
            A.forEach((x, i) => { const off = Math.max(...x.still.map((v, k) => v.distanceTo(B[i].still[k]))), hands = Math.max(...x.hands.map((v, k) => v.distanceTo(B[i].hands[k])));
              if (off > 1e-6) out.push(`${move}, beat ${b}: the body is ${off.toFixed(3)} m off its dance`);
              if ((b === 6 || b === 12) && hands > 1e-6) out.push(`${move}, beat ${b}: the hands are not back`);
              if (b >= 8 && b <= 9.5) most = Math.max(most, hands); }); }
          if (!(most > .12)) out.push(`${move}: nobody sees it, the hands move ${most.toFixed(2)} m`);
        }
      } finally { stage.r.render = render; }
      return out.slice(0, 40); }""" % MOVES_BIN)
    assert not problems, "\n".join(problems)


def test_sung_words_are_acted_and_the_chorus_has_one_routine(dance_floor):
    _, p, _ = dance_floor
    plan = p.evaluate("""() => { const times = Array.from({ length: 300 }, (_, i) => i * .5), line = (at, text) => { const words = text.split(" ").map((w, i) => ({ w, t: at + i * .5, e: at + i * .5 + .4 })); return { start: at, end: words.at(-1).e, text, words }; };
      const [one, two, three] = Object.keys(DANCE.MOVES).filter(m => m !== "ready" && !DANCE.MOVES[m].sign && !DANCE.MOVES[m].whole);
      const chorus = at => [line(at, "Everything goes round and round"), line(at + 5, "up in the bar with you")], lyrics = [line(8, "I love a lot and on alone, hush"), ...chorus(24), line(48, "another verse im Bus I'm here"), ...chorus(72)];
      return DANCE.plan(times, lyrics, `${one} / ${two} ${three} hush=claps_is_no_move round_and=ring alone=none hush=shh`).map(x => ({ ...x })); }""")
    said = {(x["said"], x["move"], x["from"]) for x in plan if x.get("said")}
    assert ("round and", "ring", 50) in said and ("round and", "ring", 146) in said          # the song's own words, on their beat, in each chorus
    assert ("hush", "shh", 23) in said and not any(word == "alone" for word, *_ in said)     # an unknown move is left out, "none" switches one off
    assert ("love", "love", 17) in said                                                      # words every song may have
    assert not {"up", "Everything", "you"} & {word for word, *_ in said}                     # but not in a chorus
    assert ("I'm", "me", 100) in said and not any(word == "im" for word, *_ in said)         # the German "im" isn't "I'm"
    blocks = list({x["base"]: x["move"] for x in plan if x.get("big")}.values())
    assert blocks and blocks[:len(blocks) // 2] == blocks[len(blocks) // 2:]                 # what the room learns comes back


def test_signs_for_common_words_come_now_and_then(dance_floor):
    """A dance that stops for every other word has no rhythm: at least 16 beats between them, none in a chorus. A song's own words always."""
    _, p, _ = dance_floor
    plan = p.evaluate("""() => { const times = Array.from({ length: 400 }, (_, i) => i * .5), line = (at, text) => { const words = text.split(" ").map((w, i) => ({ w, t: at + i * .5, e: at + i * .5 + .4 })); return { start: at, end: words.at(-1).e, text, words }; };
      const verse = at => [0, 4, 8, 12, 16, 20].map(d => line(at + d, `${"night heart fire world crazy stop".split(" ")[d / 4]} you love ${"abcde".split("").map(c => c + (at + d)).join(" ")}`)), chorus = at => [0, 4, 8, 12].map((d, i) => line(at + d, `love my heart tonight${i === 1 ? " tada" : ""} number${i}`));
      const steps = Object.keys(DANCE.MOVES).filter(m => m !== "ready" && !DANCE.MOVES[m].sign && !DANCE.MOVES[m].whole);
      return DANCE.plan(times, [...verse(8), ...chorus(36), ...verse(60), ...chorus(88), ...verse(112), ...chorus(140)], `${steps[0]} / ${steps[1]} ${steps[2]} tada=jazz`).map(x => ({ ...x })); }""")
    common = [(i, x) for i, x in enumerate(plan) if x.get("cue") and x["weight"] < 3]
    assert len(common) >= 6                                                                  # the verses have some
    starts = [x["from"] for _, x in common]
    assert all(b - a >= 16 for a, b in zip(starts, starts[1:])), starts
    after = [next(y for y in plan[i + 1:] if not y.get("cue")) for i, _ in common]
    assert not any(y.get("big") and y.get("back") for y in after)                            # none breaks into a chorus
    assert [x["said"] for x in plan if x.get("cue") and x["weight"] == 3] == ["tada"] * 3    # the song's own, in every chorus


def test_staff_start_a_dance_from_the_staff_page(dance_floor, stage, browser):
    web, tv, _ = dance_floor
    p = browser.new_page(viewport={"width": 1366, "height": 768}); errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    try:
        p.goto(stage[1] + "/admin"); p.fill("#pin", "999999"); p.press("#pin", "Enter"); wait_js(p, "state?.dances === 1")
        assert p.locator("#danceNow").is_enabled() and not p.locator("#danceWhy").is_visible()
        assert p.locator("#danceNow").inner_text() == "Start dancing" and p.locator("#danceFreeze").is_disabled()
        web.config["settings"]["idle_music"] = False; wait_js(p, "!state.idle.music"); wait_js(tv, "!filler")
        p.click("#danceNow"); wait_js(tv, "!!filler?.steps")                          # also while the music between singers is off
        wait_js(p, "!$('danceFreeze').disabled"); p.click("#danceFreeze"); wait_js(tv, "$('dance').classList.contains('frozen')")
        assert p.locator("#danceNow").inner_text() == "Stop dancing"
        p.click("#danceNow"); wait_js(tv, "!filler"); wait_js(p, "!state.idle.dance && $('danceFreeze').disabled")
        p.click("#danceOpen"); wait_js(p, "$('danceDialog').open")
        assert p.evaluate("(r => r.top >= 0 && r.bottom <= innerHeight)($('danceClose').getBoundingClientRect())")
        p.fill("#danceFind", "nothing like it"); assert "No dance song" in p.locator("#danceList").inner_text() and not p.locator("#danceList button").count()
        p.fill("#danceFind", "TRÁCK"); p.click("#danceList button"); wait_js(tv, "!!filler?.steps"); wait_js(p, "!$('danceDialog').open && state.idle.dance")
        p.check("[data-key=dance_along]"); wait_js(p, "state.rules.dance_along === true")
        web.config["settings"]["display"] = {"theme": "venue", "motion": "calm"}
        wait_js(p, "$('danceOpen').disabled")
        assert "full movement" in p.locator("#danceWhy").inner_text() and not errors   # it says why
    finally: p.close()


def test_a_dance_asked_for_during_a_song_comes_after_it_and_before_the_next_singer(dance_floor):
    web, tv, _ = dance_floor
    c = web.test_client(); web.config["settings"]["upnext_seconds"] = 1
    for name in ("Anna", "Ben"): c.post("/api/queue", json={"name": name, "device": name, "song_id": "test-track"})
    wait_js(tv, "scene === 'singing' && current.name === 'Anna'")
    c.post("/api/admin/filler", json={"action": "dance", "song": "test-track"}, headers={"X-Pin": "999999"})
    tv.wait_for_timeout(1500); assert tv.evaluate("scene === 'singing' && !filler")            # Anna sings on
    tv.evaluate("Object.defineProperty(song.inst, 'duration', { value: 1 })")                  # to the end of her song
    wait_js(tv, "!!filler?.steps", 40000)
    assert "then: Ben" in tv.locator("#danceWho").inner_text()
    tv.wait_for_timeout(2500); assert tv.evaluate("!!filler?.steps && scene === 'lobby'")      # Ben waits for the end of it
    tv.evaluate("filler.sources.forEach(s => s.stop())")
    wait_js(tv, "current?.name === 'Ben' && scene === 'singing'"); assert not tv.evaluate("state.idle.dance")


def test_the_room_can_sing_along_to_the_music_between_singers(browser, stage):
    web, local, _ = stage
    web.config["settings"]["idle_music"] = True
    p = browser.new_page(reduced_motion="reduce"); errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    try:
        p.goto(local + "/tv")
        wait_js(p, "document.getElementById('idleNow').textContent === 'Test words'", 10000)
        assert p.locator("#idleLines").is_visible() and "scan" in p.locator("#idleHint").inner_text().lower()
        size = p.evaluate("parseFloat(getComputedStyle(document.getElementById('idleNow')).fontSize) / innerHeight")
        assert 0.044 <= size <= 0.046                                      # 4.5% of the screen's height
        web.config["settings"]["idle_lyrics"] = False                      # staff want the music without the words
        wait_js(p, "document.getElementById('idleLines').hidden")
        assert p.locator("#nowPlaying").is_visible() and not errors
    finally: p.close()


def test_a_full_welcome_screen_keeps_the_venues_name_and_the_join_code_in_view(browser, stage):
    web, local, _ = stage
    web.config["settings"].update(idle_music=True, pub_name="The Corner Pub", ui_languages=["en", "de"])
    p = browser.new_page(reduced_motion="reduce"); errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    full = """([waiting, making]) => {
      const song = ["Songs about Liam", "Total Eclipse of the Heart", "Dancing Queen", "Neon Nights", "Hold On"];
      state.queue = ["Joshi", "Anna-Maria", "Sam", "Mia", "Ben"].slice(0, waiting).map((name, i) =>
        ({ id: "q" + i, name, song: { title: song[i], artist: "Test" }, status: making ? "making" : "ready", make_min: 5, pct: 15, wait: 5 }));
      for (const id of ["idleNow", "idleNext"]) document.getElementById(id).textContent = "Hiding somewhere in the long dark night";
      renderLobby();
      const at = s => document.querySelector(s).getBoundingClientRect(), shown = s => at(s).height > 0;
      return { top: at("#lobby .brand").top / innerHeight, code: at("#joinQr").bottom / innerHeight, box: at("#lobby .lineup").bottom / innerHeight,
               first: shown("#lineup li"), wait: shown("#prepText"), music: shown("#nowPlaying") };
    }"""
    try:
        p.goto(local + "/tv")
        for size in ((1920, 1080), (1920, 1200), (1366, 768), (1024, 768)):
            p.set_viewport_size({"width": size[0], "height": size[1]})
            for waiting, making in ((1, True), (3, True), (3, False), (5, False)):
                wait_js(p, "filler !== null && !document.getElementById('idleLines').hidden", 15000)
                seen = p.evaluate(full, [waiting, making])
                assert seen["top"] >= 0.049 and seen["code"] <= 0.951 and seen["box"] <= 0.951, (size, waiting, making, seen)
                assert seen["first"] and seen["wait"] == making and seen["music"], (size, waiting, making, seen)
        assert not errors
    finally: p.close()


def test_a_guest_can_sing_the_song_that_is_playing_between_singers(browser, stage):
    web, _, public = stage
    web.config["settings"]["idle_music"] = True
    assert web.test_client().post("/api/filler", json={}).json["song"]["id"] == "test-track"   # the TV asked for music
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
    try:
        p = ctx.new_page(); errors = []; p.on("pageerror", lambda e: errors.append(str(e)))
        p.goto(public + "/?lang=en")
        p.locator("#singThis").wait_for(state="visible")
        assert "Track" in p.locator("#playing").inner_text()
        p.locator("#singThis").click()
        p.locator("#sheetName").fill("Mia"); p.locator("#sheetAdd").click()
        wait_js(p, "state?.queue.some(e => e.mine && e.song.title === 'Track')")
        assert [(e["name"], e["song_id"]) for e in web.config["party"].queue] == [("Mia", "test-track")]
        assert not errors
    finally: ctx.close()


def test_a_pick_opens_a_sheet_that_says_adding_until_the_answer_and_never_adds_twice(browser, stage):
    web, _, public = stage
    web.test_client().post("/api/queue", json={"name": "Ben", "device": "d2", "song_id": "test-track"})  # someone ahead
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
    held = []
    try:
        p = ctx.new_page(); errors = []; p.on("pageerror", lambda e: errors.append(str(e)))
        p.route("**/api/queue", lambda r: held.append(r) if r.request.method == "POST" else r.continue_())  # a slow answer
        p.goto(public + "/?lang=en")
        wait_js(p, "state && rows.length")
        p.locator("#songs .row").first.click()
        sheet = p.locator("#sheet")
        assert sheet.evaluate("d => d.open") and p.locator("#sheetTitle").inner_text() == "Track"
        assert "min" in p.locator("#sheetWait").inner_text()            # how long until it's their turn, about
        p.locator("#sheetName").fill("Mia")                              # a first pick asks the name in the same sheet
        p.locator("#sheetAdd").dblclick()                                # an impatient double tap
        p.wait_for_timeout(300)
        assert p.locator("#sheetAdd").inner_text() == "Adding…" and p.locator("#sheetAdd").is_disabled()
        assert "Adding" in p.locator("#songs .row").first.inner_text()
        assert len(held) == 1
        held[0].continue_()
        wait_js(p, "state.queue.some(e => e.mine) && !document.getElementById('sheet').open")
        assert [e["name"] for e in web.config["party"].queue] == ["Ben", "Mia"] and len(held) == 1
        assert not errors
    finally: ctx.close()


def test_tickets_say_truthfully_when_you_are_next_and_your_place_stays_in_sight(browser, stage, monkeypatch):
    web, _, public = stage
    monkeypatch.setattr(app, "karaoke_videos", lambda text: [])
    web.config["party"].can_make = True                                   # a wish waits to be made
    tv = web.test_client()
    tv.post("/api/queue", json={"name": "Ben", "device": "d2", "song_id": "test-track"})
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
    try:
        p = ctx.new_page(); errors = []; p.on("pageerror", lambda e: errors.append(str(e)))
        p.goto(public + "/?lang=en")
        wait_js(p, "guestToken && state")
        head = {"X-Guest-Token": p.evaluate("guestToken")}
        assert ctx.request.post(public + "/api/queue", headers=head, data={"name": "Mia", "catalog_id": "test-track"}).ok
        assert ctx.request.post(public + "/api/wish", headers=head, data={"name": "Mia", "text": "Some - Song"}).ok
        wait_js(p, "document.querySelectorAll('#ticketList .ticket').length === 2")
        first, second = p.locator("#ticketList .ticket").all()
        assert "compact" not in first.get_attribute("class") and "compact" in second.get_attribute("class")  # first in full
        wait = p.evaluate("state.queue.find(e => e.mine).wait")                # the server's figure, never a guess
        assert "1 song before this one" in first.inner_text() and f"about {wait} min" in first.inner_text()
        tv.post("/api/next", json={})                                     # Ben sings: Mia's ready song is next
        wait_js(p, "document.querySelector('#ticketList .ticket')?.classList.contains('next')")
        assert "You're next!" in p.locator("#ticketList .ticket").first.inner_text()
        mine = [e for e in web.config["party"].queue if e["name"] == "Mia" and e["song_id"] == "test-track"][0]
        assert ctx.request.delete(public + f"/api/queue/{mine['id']}", headers=head).ok
        wait_js(p, "document.querySelectorAll('#ticketList .ticket').length === 1")
        ticket = p.locator("#ticketList .ticket").first                    # first in line, but not made yet
        assert "Next once your song is ready" in ticket.inner_text() and "next" not in ticket.get_attribute("class").split()
        assert not p.locator("#placePill").is_visible()                   # the ticket is in sight
        p.set_viewport_size({"width": 390, "height": 420})                  # three test songs: a short page, a short phone
        p.evaluate("scrollTo(0, document.body.scrollHeight)")
        wait_js(p, "!document.getElementById('placePill').hidden")
        assert "no. 1" in p.locator("#placePill").inner_text() and p.locator("#placePill").is_visible()
        assert not errors
    finally: ctx.close()


def test_your_turn_takes_the_whole_phone_and_you_can_let_the_next_singer_go_first(browser, stage):
    web, _, public = stage
    web.config["settings"]["upnext_seconds"] = 30                          # a call-up to count down
    tv, th = web.test_client(), {"X-Player": "tv-1"}
    tv.get("/api/state", headers=th)                                      # the TV that runs the queue
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
    try:
        p = ctx.new_page(); errors = []; p.on("pageerror", lambda e: errors.append(str(e)))
        p.add_init_script("navigator.vibrate = pattern => { window.buzzed = pattern; return true; }")
        p.goto(public + "/?lang=en")
        wait_js(p, "guestToken && state")
        head = {"X-Guest-Token": p.evaluate("guestToken")}
        assert ctx.request.post(public + "/api/queue", headers=head, data={"name": "Mia", "catalog_id": "test-track"}).ok
        tv.post("/api/queue", json={"name": "Ben", "device": "d2", "song_id": "test-track"})
        wait_js(p, "document.querySelector('#ticketList .later')")
        p.locator("#ticketList .later").click(); p.wait_for_timeout(700)   # Mia needs a minute: Ben goes first (two taps)
        p.locator("#ticketList .later").click()
        wait_js(p, "state.queue[0]?.name === 'Ben'")
        assert not p.locator("#ticketList .later").count()                 # now last: nobody to let go first
        tv.post("/api/next", json={}, headers=th); tv.post("/api/done", json={"id": web.config["party"].now_playing["id"]}, headers=th)
        tv.post("/api/next", json={}, headers=th)                         # Mia is called
        wait_js(p, "document.getElementById('upNow').open")
        text = p.locator("#upNow").inner_text()
        assert "Mia" in text and "Track" in text and " s" in text and p.evaluate("window.buzzed")
        box = p.locator("#upNow").bounding_box()
        assert box["width"] >= 390 and box["height"] >= 844                 # the whole screen
        p.locator("#upNowOk").click()
        assert p.locator("#upNow").is_hidden()
        assert not errors
    finally: ctx.close()


def test_a_name_another_phone_waits_under_is_refused_and_never_kept(browser, stage):
    web, _, public = stage
    web.test_client().post("/api/queue", json={"name": "Sam", "device": "d2", "song_id": "test-track"})
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
    try:
        p = ctx.new_page(); errors = []; p.on("pageerror", lambda e: errors.append(str(e)))
        p.goto(public + "/?lang=en")
        wait_js(p, "state && rows.length")
        p.locator("#songs .row").first.click()
        p.locator("#sheetName").fill("sam"); p.locator("#sheetAdd").click()
        wait_js(p, "!document.getElementById('sheetErr').hidden")
        assert "Another sam is already waiting" in p.locator("#sheetErr").inner_text()
        assert p.evaluate("localStorage.getItem('name')") is None and p.locator("#sheetName").input_value() == "sam"
        p.locator("#sheetName").fill("Sam B"); p.locator("#sheetAdd").click()
        wait_js(p, "state.queue.some(e => e.mine) && !document.getElementById('sheet').open")
        assert p.evaluate("localStorage.getItem('name')") == "Sam B"
        p.locator("#rename").click()
        assert p.locator("#nameForm button.sing").inner_text() == "Save name"
        p.locator("#nameInput").fill("Sam"); p.locator("#nameForm button.sing").click()
        wait_js(p, "!document.getElementById('nameErr').hidden")
        assert p.locator("#nameDialog").evaluate("d => d.open") and p.evaluate("name") == "Sam B"   # still the old one
        p.locator("#nameInput").fill("Sammy"); p.locator("#nameForm button.sing").click()
        wait_js(p, "!document.getElementById('nameDialog').open && name === 'Sammy'")
        assert not errors
    finally: ctx.close()


OFFERS = {"songs": [{"artist": "Bushido", "title": "Glänzen"}, {"artist": "Haftbefehl", "title": "Glänzen"}],
          "videos": [{"title": "Haftbefehl - Glänzen", "by": "Sing King", "yt": ["v7", "v8"]}]}


def test_a_guest_picks_a_song_the_list_doesnt_have_by_its_artist(browser, stage, monkeypatch):
    import app
    web, _, public = stage
    party, answer = web.config["party"], threading.Event()
    monkeypatch.setattr(app, "offers", lambda text, songs: answer.wait(10) and ({} if text == "qqqq" else OFFERS))
    monkeypatch.setattr(app, "karaoke_videos", lambda text: [])
    monkeypatch.setattr(party, "can_make", True)                              # with a song maker: songs to make and videos
    ctx = browser.new_context(viewport={"width": 390, "height": 780}, reduced_motion="reduce")
    try:
        p = ctx.new_page(); errors = []; p.on("pageerror", lambda e: errors.append(str(e)))
        p.goto(public + "/?lang=en"); wait_js(p, "state && rows.length")
        p.locator("#wishInput").fill("glänzen"); p.locator("#wishForm button").click()
        assert p.locator("#sheetWait").inner_text() == "Looking for it…" and p.locator("#sheetAdd").is_hidden()
        answer.set()
        p.locator("#sheetFound .row").first.wait_for()
        assert [r.inner_text().split("\n")[:2] for r in p.locator("#sheetFound .row").all()] == [
            ["Haftbefehl - Glänzen", "YouTube: Sing King"], ["Glänzen", "Bushido"], ["Glänzen", "Haftbefehl"]]  # plays soonest first
        assert p.locator("#sheetAdd").is_hidden() and party.queue == []       # nothing goes into the line unseen
        p.locator("#sheetFound .row", has_text="Bushido").click()
        assert (p.locator("#sheetTitle").inner_text(), p.locator("#sheetBy").inner_text()) == ("Glänzen", "Bushido")
        p.locator("#sheetCancel").click()                                     # not that one: asked again, the list is back
        p.locator("#wishForm button").click(); p.locator("#sheetFound .row").first.click()
        assert p.locator("#sheetAdd").inner_text() == "Add the video" and p.locator("#sheetVideo").is_hidden()
        p.locator("#sheetName").fill("Zoe"); p.locator("#sheetAdd").click()
        wait_js(p, "document.querySelectorAll('#ticketList .ticket').length === 1")
        assert "Haftbefehl - Glänzen" in p.locator("#ticketList .ticket").inner_text()
        assert [(e["name"], e["yt"], e["video"]) for e in party.queue] == [("Zoe", ["v7", "v8"], True)]
        p.locator("#wishInput").fill("qqqq"); p.locator("#wishForm button").click()
        p.locator("#sheetErr").wait_for()
        assert "no karaoke version" in p.locator("#sheetErr").inner_text() and p.locator("#sheetAdd").is_hidden()
        p.locator("#sheetCancel").click()
        p.locator("#q").fill("track"); wait_js(p, "view.kind === 'search' && rows.length > 0")
        assert p.locator("#askFor").is_visible()                              # songs found, but maybe not the right one
        assert not errors
    finally: ctx.close()


def test_staff_pick_a_song_the_list_doesnt_have_by_its_artist(browser, stage, monkeypatch):
    import app
    web, _, public = stage
    party = web.config["party"]
    monkeypatch.setattr(app, "offers", lambda text, songs: {} if text == "qqqq" else OFFERS)
    monkeypatch.setattr(app, "karaoke_videos", lambda text: [])
    monkeypatch.setattr(party, "can_make", True)
    staff = browser.new_page(viewport={"width": 1366, "height": 768}); errors = []
    staff.on("pageerror", lambda e: errors.append(str(e)))
    try:
        staff.goto(public + "/admin?lang=en"); staff.locator("#pin").fill("999999"); staff.keyboard.press("Enter")
        wait_js(staff, "state !== null")
        staff.locator("#addOpen").click(); staff.locator("#addName").fill("Dora"); staff.locator("#addSearch").fill("qqqq")
        staff.locator("#addFurther").wait_for()
        staff.keyboard.press("Enter")                                         # nothing in the list: Enter looks further
        wait_js(staff, "document.getElementById('addError').textContent.startsWith('No karaoke version found')")
        staff.locator("#addSearch").fill("glänzen")
        wait_js(staff, "document.getElementById('addFurther')?.textContent.includes('glänzen')")
        staff.keyboard.press("Enter")
        staff.locator("#addResults .pick").nth(2).wait_for()
        assert [r.inner_text().split("\n")[0] for r in staff.locator("#addResults .pick").all()] == [
            "Haftbefehl - Glänzen, YouTube: Sing King", "Glänzen, Bushido", "Glänzen, Haftbefehl"]
        assert staff.locator("#addResults input:checked").count() == 0        # staff say which one: Enter alone adds nothing
        staff.keyboard.press("Enter")
        assert staff.locator("#addError").inner_text() == "Pick a song." and party.queue == []
        staff.keyboard.press("ArrowDown"); staff.keyboard.press("ArrowDown"); staff.keyboard.press("Enter")
        wait_js(staff, "state.queue.length === 1")
        assert [(e["name"], e["wish"]) for e in party.queue] == [("Dora", "Haftbefehl - Glänzen")] and "video" not in party.queue[0]
        assert "Glänzen, Haftbefehl" in staff.locator("#queue li .song").first.inner_text()
        assert not errors
    finally: staff.close()


def test_every_guest_state_says_what_happened_and_offers_a_way_on(browser, stage, monkeypatch):
    web, _, public = stage
    monkeypatch.setattr("app.offers", lambda text, songs: {})
    party, tv, staff = web.config["party"], web.test_client(), {"X-Pin": "999999"}
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
    try:
        p = ctx.new_page(); errors = []; p.on("pageerror", lambda e: errors.append(str(e)))
        p.route("**/api/browse*", lambda r: r.abort())                       # the first load fails
        p.goto(public + "/?lang=en")
        wait_js(p, "state && !document.getElementById('retry').hidden")
        assert "Couldn't load the songs" in p.locator("#hint").inner_text()   # never "no songs yet"
        p.unroute("**/api/browse*")
        wait_js(p, "rows.length > 0", timeout=8000)                           # back by itself with the next good poll
        assert p.locator("#retry").is_hidden()

        p.locator("#q").fill("zzqx nothing")                                  # no results: what was typed, straight to the sheet
        wait_js(p, "!document.getElementById('askFor').hidden")
        p.locator("#askFor").click()
        p.locator("#sheetErr").wait_for()                                     # none elsewhere either: what to try next
        assert "Check the spelling" in p.locator("#sheetErr").inner_text() and p.locator("#sheetBy").inner_text() == "zzqx nothing"
        p.locator("#sheetCancel").click()

        head = {"X-Guest-Token": p.evaluate("guestToken")}
        add = lambda: ctx.request.post(public + "/api/queue", headers=head, data={"name": "Mia", "catalog_id": "test-track"}).ok
        assert add()
        tv.post("/api/admin/remove", json={"id": party.queue[-1]["id"]}, headers=staff)
        wait_js(p, "document.querySelectorAll('#notes .note').length === 1")   # why it left the line, until read
        assert "Staff took “Track” off the list" in p.locator("#notes").inner_text()
        p.locator("#notes .note button").click()
        wait_js(p, "!document.querySelector('#notes .note')")
        p.reload(); wait_js(p, "state"); p.wait_for_timeout(500)
        assert p.locator("#notes .note").count() == 0                        # read once is enough

        assert add()
        tv.post("/api/next", json={})
        tv.post("/api/done", json={"id": party.now_playing["id"], "error": "MEDIA_ERR_DECODE"})
        wait_js(p, "document.querySelectorAll('#notes .note.failed').length === 1")
        assert "wouldn't play" in p.locator("#notes").inner_text() and "keep your place" in p.locator("#notes").inner_text()

        tv.post("/api/admin/event", json={"action": "close"}, headers=staff)  # closed: in sight beside the search box
        wait_js(p, "!document.getElementById('eventClosed').hidden")
        assert p.evaluate("!!document.getElementById('eventClosed').closest('.search')")
        assert p.locator("#songs .row").first.is_disabled()
        tv.post("/api/admin/event", json={"action": "open"}, headers=staff)

        assert add()
        wait_js(p, "document.querySelectorAll('#ticketList .ticket').length === 1")
        p.route("**/api/state*", lambda r: r.abort())                        # the Wi-Fi drops
        wait_js(p, "!document.getElementById('connection').hidden", timeout=8000)
        assert "As of" in p.locator("#tickets").inner_text()                 # the tickets say how old they are
        p.unroute("**/api/state*")
        wait_js(p, "document.getElementById('connection').hidden && document.getElementById('asOf').hidden", timeout=8000)
        assert not errors
    finally: ctx.close()


def test_the_recovery_code_is_offered_after_the_first_pick_and_when_the_limit_blocks_a_pick(browser, stage, tmp_path):
    web, _, public = stage
    web.test_client().post("/api/admin/settings", json={"songs_per_singer": 1}, headers={"X-Pin": "999999"})
    second = tmp_path / "library" / "test-second"  # a second ready song: the limit, not the duplicate rule, stops the next pick
    shutil.copytree(tmp_path / "library" / "test-track", second)
    (second / "song.json").write_text(json.dumps({"artist": "Test", "title": "Second", "duration": 1.5, "theme": "cover"}))
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
    try:
        p = ctx.new_page(); errors = []; p.on("pageerror", lambda e: errors.append(str(e)))
        p.goto(public + "/?lang=en")
        wait_js(p, "state && rows.length === 2")
        assert p.locator("#keep").is_hidden()                                 # nothing to keep yet
        p.locator("#songs .row").first.click(); p.locator("#sheetName").fill("Mia"); p.locator("#sheetAdd").click()
        wait_js(p, "!document.getElementById('keep').hidden")
        assert "Changed phones or lost your songs?" in p.locator("#keep").inner_text()
        p.locator("#keepOk").click()
        p.reload(); wait_js(p, "state && document.querySelectorAll('#ticketList .ticket').length === 1")
        assert p.locator("#keep").is_hidden()                                 # offered once
        p.locator("#songs .row:not([disabled])").first.click()
        wait_js(p, "!document.getElementById('sheetErr').hidden")             # the limit, on a phone that shows its song: before Add
        assert p.locator("#sheetAdd").is_disabled()
        assert p.locator("#sheetLost").is_hidden()
        p.locator("#sheetCancel").click()
        p.evaluate("localStorage.removeItem('guest_token'); localStorage.removeItem('device')")
        p.reload(); wait_js(p, "state && rows.length")                       # a lost ticket: no songs show, Mia still waits
        p.locator("#songs .row:not([disabled])").first.click(); p.locator("#sheetAdd").click()  # the phone still says Mia
        wait_js(p, "!document.getElementById('sheetLost').hidden")
        p.locator("#sheetLost").click()
        assert p.evaluate("document.getElementById('recovery').open && document.activeElement.id === 'recoverInput'")
        assert not errors
    finally: ctx.close()


def test_a_guest_sees_tonights_line_up_and_can_bring_a_friend_with_the_join_code(browser, stage):
    web, _, public = stage
    tv = web.test_client()
    for name, device in (("Ben", "d2"), ("Cara", "d3")):
        tv.post("/api/queue", json={"name": name, "device": device, "song_id": "test-track"})
    ctx = browser.new_context(viewport={"width": 320, "height": 640}, reduced_motion="reduce")
    try:
        p = ctx.new_page(); errors = []; p.on("pageerror", lambda e: errors.append(str(e)))
        p.goto(public + "/?lang=en")
        wait_js(p, "state && !document.getElementById('lineup').hidden")
        assert p.locator("#lineupTitle").inner_text() == "Tonight's line-up (2)"
        p.locator("#lineupTitle").click()
        assert p.locator("#lineupList li").all_inner_texts() == ["Ben", "Cara"]   # as on the TV
        p.locator("#friendOpen").click()
        assert p.evaluate("document.getElementById('friend').open")
        assert p.locator("#friendQr svg").count() == 1 and p.locator("#friendUrl").inner_text() == p.evaluate("state.join_url")
        assert p.locator("#friendQr").bounding_box()["width"] >= 260           # the code fills the phone's width
        p.keyboard.press("Escape")
        assert not p.evaluate("document.getElementById('friend').open")
        assert not errors
    finally: ctx.close()


def test_guest_page_details_toasts_long_names_top_hits_and_the_back_button(browser, stage):
    web, _, public = stage
    web.test_client().post("/api/admin/settings", json={"pub_name": "Thelongestpubnameinthewholecountryyes"}, headers={"X-Pin": "999999"})
    ctx = browser.new_context(viewport={"width": 320, "height": 640}, reduced_motion="reduce")
    try:
        p = ctx.new_page(); errors = []; p.on("pageerror", lambda e: errors.append(str(e)))
        p.route(lambda url: "shelf=ready" in url, lambda r: r.fulfill(status=200, content_type="application/json", body='{"songs": []}'))
        p.goto(public + "/?lang=en")
        wait_js(p, "state && view.shelf === 'top' && rows.length")           # nothing made yet: Top hits, not an empty list
        assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")  # a long venue name wraps
        p.evaluate("toast(errorText('busy'), true)")
        p.wait_for_timeout(4000)
        assert p.locator("#toast.show").count() == 1                         # a problem stays until it's closed
        p.locator("#toast button").click()
        assert p.locator("#toast.show").count() == 0
        p.evaluate("toast('Copied.')")
        p.wait_for_timeout(3500)
        assert p.locator("#toast.show").count() == 0                         # a short word goes by itself
        p.evaluate("localStorage.setItem('name', 'Mia')"); p.reload(); wait_js(p, "state && rows.length")
        assert p.locator("#meText bdi").inner_text() == "Mia"                # a name can't reorder the words around it
        p.evaluate("openArtist('Test')"); wait_js(p, "view.kind === 'artist'")
        p.go_back()
        wait_js(p, "view.kind === 'shelf'")                                  # back leaves the artist, not the page
        assert p.url.startswith(public)
        assert not errors
    finally: ctx.close()


def long_stems(folder, seconds):
    """The test song's stems made longer, so a test can look at the TV while it sings."""
    tone = b"".join(int(8000 * math.sin(2 * math.pi * 440 * i / 8000)).to_bytes(2, "little", signed=True) for i in range(8000 * seconds))
    for name in ("instrumental.m4a", "vocals.m4a"):
        with wave.open(str(folder / name), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(tone)


def test_staff_words_show_in_the_lobby_and_once_along_the_top_of_a_song_never_over_the_words(browser, stage, tmp_path):
    web, local, _ = stage
    long_stems(tmp_path / "library" / "test-track", 8)
    web.config["settings"]["interlude_seconds"] = 0
    c = web.test_client()
    staff = browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce")
    tv = browser.new_page(viewport={"width": 1920, "height": 1080}, reduced_motion="reduce")
    try:
        staff.goto(local + "/admin?lang=en"); staff.locator("#pin").fill("999999"); staff.keyboard.press("Enter")
        wait_js(staff, "state")
        staff.locator("#msgText").fill("Happy birthday Anna!"); staff.locator("#msgShow").click()
        wait_js(staff, "document.getElementById('msgNow').textContent === 'On the TV: Happy birthday Anna!'")
        tv.goto(local + "/tv")
        wait_js(tv, "document.getElementById('lobbyMsg').textContent === 'Happy birthday Anna!' && !document.getElementById('lobbyMsg').hidden")
        c.post("/api/queue", json={"name": "Anna", "song_id": "test-track"})
        wait_js(tv, "scene === 'singing' && !document.getElementById('songMsg').hidden", timeout=15000)  # once along the top
        msg, words = tv.locator("#songMsg").bounding_box(), tv.locator("#lines").bounding_box()
        assert msg["y"] + msg["height"] <= words["y"]                                            # never over the words
        staff.locator("#msgBreak").click()                                                         # back in 10 minutes
        wait_js(staff, "state.message?.kind === 'break' && !document.getElementById('msgClear').hidden")
        c.post("/api/queue", json={"name": "Ben", "song_id": "test-track"})
        wait_js(tv, "scene === 'lobby' && /back in 10 min/.test(document.getElementById('lobbyMsg').textContent)", timeout=25000)
        tv.wait_for_timeout(1500)
        assert web.config["party"].now_playing is None and [e["name"] for e in web.config["party"].queue] == ["Ben"]  # nobody called
        staff.locator("#msgClear").click()
        wait_js(tv, "document.getElementById('lobbyMsg').hidden")
    finally: staff.close(); tv.close()


def test_phones_cheer_the_singer_sparks_rise_on_the_tv_and_the_applause_says_how_many(browser, stage, tmp_path):
    web, local, public = stage
    web.config["settings"]["display"]["motion"] = "full"                                          # sparks are motion
    long_stems(tmp_path / "library" / "test-track", 8)
    c = web.test_client()
    c.post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "test-track"})
    tv = browser.new_page(viewport={"width": 1280, "height": 720}, reduced_motion="reduce")
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
    try:
        tv.goto(local + "/tv")
        p = ctx.new_page(); errors = []; p.on("pageerror", lambda e: errors.append(str(e)))
        p.goto(public + "/?lang=en")
        wait_js(p, "state?.now_playing?.phase === 'singing' && !document.getElementById('cheer').hidden", timeout=15000)
        assert p.locator("#cheer").get_attribute("aria-label") == "Cheer for Anna"
        for _ in range(3): p.locator("#cheer").click()
        wait_js(tv, "document.querySelectorAll('#sparks i').length > 0")
        xs = tv.evaluate("[...document.querySelectorAll('#sparks i')].map(s => s.getBoundingClientRect().left / innerWidth)")
        assert all(x < 0.1 or x > 0.9 for x in xs)                                               # along the sides
        wait_js(tv, "scene === 'applause'", timeout=15000)
        assert tv.locator("#clapCheers").inner_text().startswith("3 cheers from the room")
        assert not errors
    finally: tv.close(); ctx.close()


def test_staff_see_tonights_summary_and_can_copy_it(browser, stage):
    web, local, _ = stage
    c, tv = web.test_client(), {"X-Player": "tv-1"}
    c.get("/api/state", headers=tv)
    for name in ("Anna", "Ben"):
        c.post("/api/queue", json={"name": name, "device": "d" + name, "song_id": "test-track"})
        np = c.post("/api/next", json={}, headers=tv).json["entry"]
        c.post("/api/done", json={"id": np["id"]}, headers=tv)
    staff = browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce")
    try:
        staff.goto(local + "/admin?lang=en"); staff.locator("#pin").fill("999999"); staff.keyboard.press("Enter")
        wait_js(staff, "state && !document.getElementById('summaryBox').hidden")
        text = staff.locator("#summaryText").inner_text()
        assert text.startswith("2 songs from 2 singers") and "Most picked: Track, Test (2×)" in text
        staff.locator("#summaryCopy").click()
        staff.get_by_text("Selected: copy it now.").or_(staff.get_by_text("Copied.")).first.wait_for()
    finally: staff.close()


def test_a_second_tv_shows_the_line_up_and_who_sings_and_never_runs_the_queue(browser, stage, tmp_path):
    web, local, public = stage
    web.config["settings"]["wifi_name"] = "PubNet"
    long_stems(tmp_path / "library" / "test-track", 8)
    c = web.test_client()
    for name in ("Anna", "Ben"): c.post("/api/queue", json={"name": name, "song_id": "test-track"})
    board = browser.new_page(viewport={"width": 1920, "height": 1080}, reduced_motion="reduce")
    tv = browser.new_page(viewport={"width": 1280, "height": 720}, reduced_motion="reduce")
    try:
        errors = []; board.on("pageerror", lambda e: errors.append(str(e)))
        board.goto(public + "/board")                                              # on the guests' address, like a tablet
        wait_js(board, "state && document.querySelectorAll('#lineup li').length === 2")
        board.wait_for_timeout(2500)
        assert web.config["party"].now_playing is None                              # it never calls a singer
        assert board.locator("#wifi").is_hidden() and board.locator("#start").is_hidden()
        assert board.evaluate("!unlocked")                                           # even where sound may start by itself
        tv.goto(local + "/tv")
        wait_js(board, "document.getElementById('boardNow').textContent.startsWith('Now singing: Anna, Track')", timeout=15000)
        assert board.locator("#lineup li").count() == 1                             # Ben is next
        assert not errors
    finally: board.close(); tv.close()


def test_the_singers_screen_follows_the_tv_and_phones_get_a_sing_along_link(browser, stage, tmp_path):
    web, local, public = stage
    song = tmp_path / "library" / "test-track"
    long_stems(song, 9)
    line = lambda start, end, text: {"start": start, "end": end, "text": text, "words": [
        {"w": w, "t": start + i * 0.5, "e": start + i * 0.5 + 0.4} for i, w in enumerate(text.split())]}
    (song / "lyrics.json").write_text(json.dumps([line(0.5, 3.5, "First line here"), line(3.6, 6, "Second line now"),
                                                  line(6.1, 8, "Third and last")]))
    c = web.test_client()
    c.post("/api/queue", json={"name": "Anna", "song_id": "test-track"})
    tv = browser.new_page(viewport={"width": 1280, "height": 720}, reduced_motion="reduce")
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
    try:
        g = ctx.new_page(); g.goto(public + "/?lang=en")
        s = ctx.new_page(); errors = []; s.on("pageerror", lambda e: errors.append(str(e)))
        lost = [1]                                                                 # the first ask for the words is lost on the Wi-Fi
        s.route("**/api/lyrics", lambda r: (lost.pop(), r.abort()) if lost else r.continue_())
        s.goto(public + "/stage?lang=en")
        wait_js(s, "document.getElementById('who').textContent === 'Next up: Anna'")
        tv.goto(local + "/tv")
        wait_js(g, "!document.getElementById('singAlong').hidden", timeout=15000)
        assert g.locator("#singAlong").get_attribute("href") == "/stage?back=1" and g.locator("#singAlong").inner_text() == "Sing along on your phone"
        wait_js(s, "document.querySelector('#lines .line.now')?.textContent === 'Second line now'", timeout=15000)
        assert s.locator("#who").inner_text() == "Anna: Track"
        assert "second line now" in tv.locator("#lines").inner_text().lower()        # in time with the TV (some looks set it in capitals)
        assert s.locator("#lines .line:visible").count() == 2                       # a phone held upright: two lines
        assert not errors
    finally: tv.close(); ctx.close()


def test_staff_list_the_other_screens_and_preview_a_look_on_any_phone(browser, stage):
    web, local, public = stage
    staff = browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce")
    phone = browser.new_page(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
    try:
        staff.goto(local + "/admin?lang=en"); staff.locator("#pin").fill("999999"); staff.keyboard.press("Enter")
        wait_js(staff, "state && document.querySelectorAll('#screenList li').length === 2")
        links = staff.locator("#screenList a").evaluate_all("as => as.map(a => new URL(a.href).pathname)")
        assert links == ["/board", "/stage"] and staff.locator("#screenList .qr svg").count() == 2
        assert staff.locator("#preview").get_attribute("href").startswith("/preview?demo=")
        phone.goto(public + "/preview?t=5")                                         # the guests' address: /tv is the PC's own
        wait_js(phone, "scene === 'singing' && current.title === 'Theme: cover'")
    finally: staff.close(); phone.close()


@pytest.mark.parametrize("layout, lines", [("verse", 4), ("kinetic", 1), ("card", 2)])
def test_the_new_lyric_screens_show_their_lines_and_keep_the_words_in_time(browser, stage, layout, lines):
    web, local, _ = stage
    p = browser.new_page(viewport={"width": 1920, "height": 1080}, reduced_motion="reduce"); errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    try:
        p.goto(local + f"/tv?demo=cover&layout={layout}&highlight=spot&t=6.3")  # the second line is being sung
        wait_js(p, "document.querySelector('#lines .line.now .w')")
        assert p.locator("#lines .line").count() == lines
        assert p.locator("#lines .line.now").inner_text() == "Every word lights up in time"
        assert p.evaluate("document.getElementById('lyrics').classList.contains('hl-spot')")
        assert p.locator("#lines .line.now .w.on").count() == 1                  # one word in the spot
        if layout == "kinetic":
            assert "right" in p.locator("#lines .line.now").get_attribute("class")  # line 1: the other side from line 0
        if layout == "verse":
            assert p.evaluate("[...document.querySelectorAll('#lines .line.next')].filter(l => l.textContent).length") == 2  # due within 8 s
        assert p.locator("#cardCover").is_visible() == (layout == "card")
        if layout == "card":
            cover, words = p.locator("#cardCover").bounding_box(), p.locator("#lines").bounding_box()
            assert cover["x"] + cover["width"] <= words["x"]                       # beside the words, never under them
        assert not errors
    finally: p.close()
    assert web.test_client().post("/api/admin/settings", json={"display": {"layout": layout, "highlight": "spot"}},
                                  headers={"X-Pin": "999999"}).json["ok"]


def test_the_tv_changes_its_lyric_screen_by_itself_each_song_and_at_long_breaks(browser, stage):
    web, local, _ = stage
    p = browser.new_page(viewport={"width": 1920, "height": 1080}, reduced_motion="reduce"); errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    try:
        p.goto(local + "/tv?demo=cover&variety=during&t=14")              # the hook, sung twice in the demo song
        wait_js(p, "document.querySelector('#lines .line.now .w')")
        assert p.evaluate("JSON.stringify(pairAt(0)) === JSON.stringify(pairAt(3))")   # no long break between them
        assert p.evaluate("JSON.stringify(pairAt(3)) !== JSON.stringify(pairAt(4))")   # 12 s of music before line 4
        layout = p.evaluate("pairAt(3)[0]")
        assert p.evaluate(f"document.getElementById('lyrics').classList.contains('layout-{layout}')")
        assert p.evaluate("document.getElementById('lines').classList.contains('lift')")  # the most repeated line
        assert p.evaluate("planVariety(); const a = pairAt(0); planVariety(); JSON.stringify(a) !== JSON.stringify(pairAt(0))")
        assert not errors
    finally: p.close()
    pin = {"X-Pin": "999999"}
    assert web.test_client().post("/api/admin/settings", json={"display": {"variety": "song"}}, headers=pin).json["ok"]
    assert web.test_client().post("/api/admin/settings", json={"display": {"variety": "always"}}, headers=pin).status_code == 400


def test_print_cards_in_one_language_each_a_glance_sheet_and_a_poster_and_long_text_shrinks(browser, stage):
    web, local, _ = stage
    s = web.config["settings"]
    s.update(ui_languages=["en", "de"], wifi_name="The Long Network Name Of This Pub", pub_name="Thelongestpubnameinthewholecountryyes",
             wifi_password="a-very-long-wifi-password-that-goes-on-and-on-and-on-1234567890")
    p = browser.new_page(viewport={"width": 1200, "height": 900})
    try:
        errors = []; p.on("pageerror", lambda e: errors.append(str(e)))
        p.goto(local + "/print")
        wait_js(p, "document.body.classList.contains('ready') && !document.getElementById('printBtn').disabled")
        assert p.evaluate("[...document.querySelectorAll('.card')].map(c => c.lang)") == ["en", "de", "en", "de"]
        cards = p.locator(".card")
        assert "Scan the karaoke code." in cards.nth(0).inner_text() and "Scanne" not in cards.nth(0).inner_text()
        assert "Scanne den Karaoke-Code." in cards.nth(1).inner_text()
        assert "A new song takes about 6 minutes to make." in cards.nth(0).inner_text()
        assert p.evaluate("[...document.querySelectorAll('.card')].every(c => c.scrollHeight <= c.clientHeight + 1)")  # shrunk, not cut
        assert p.locator("#sheetTitle").inner_text() == "Staff sheet" and p.locator("#adminQr svg").count() == 1
        assert p.locator("#fixSound").inner_text().startswith("On the staff page")
        assert round(p.locator("#posterQr svg").bounding_box()["width"] / 96 * 25.4) == 160              # 160 mm
        assert p.evaluate("(n => n.scrollWidth <= n.clientWidth + 1)(document.getElementById('posterName'))")
        assert p.locator("#posterWhen").inner_text().startswith("Join the Wi-Fi “The Long Network Name Of This Pub” first")
        assert not errors
        p.route("**/api/state", lambda r: r.fulfill(status=500, body="{}"))
        p.goto(local + "/print"); wait_js(p, "!!document.querySelector('.failed')")
        assert p.evaluate("[...document.querySelectorAll('.page')].every(n => !n.offsetHeight)")             # nothing to print
        assert p.locator("#printBtn").is_hidden()
    finally: p.close()


def test_a_guest_with_large_text_on_a_small_phone_gets_whole_words(browser, stage):
    web, _, public = stage
    web.test_client().post("/api/admin/settings", json={"ui_languages": ["en", "de", "es", "fr"]}, headers={"X-Pin": "999999"})
    ctx = browser.new_context(viewport={"width": 320, "height": 640}, reduced_motion="reduce", bypass_csp=True)
    try:
        p = ctx.new_page(); errors = []; p.on("pageerror", lambda e: errors.append(str(e)))
        p.goto(public + "/?lang=en")
        p.add_style_tag(content="html { font-size: 200% !important } body { font-size: 34px !important }")  # the phone's largest text
        wait_js(p, "state && rows.length")
        p.locator("#songs .row:not([disabled])").first.click()              # a first pick: the song, a name, Add
        p.locator("#sheetName").fill("Zoe"); p.locator("#sheetAdd").click()
        wait_js(p, "document.querySelectorAll('#ticketList .ticket').length === 1")
        p.evaluate("document.getElementById('toast').classList.remove('show')")
        p.wait_for_timeout(300)
        width = lambda sel: p.locator(sel).first.bounding_box()["width"]
        assert width("h1") > 160                                   # four languages beside it once squeezed it to a letter a line
        assert width("#songs .row .info") > 200                    # the badge goes under the title, not beside it
        clear = """(() => { const r = document.createRange(); r.selectNodeContents(document.querySelector('.ticket .song'));
            const x = document.querySelector('.ticket .remove').getBoundingClientRect();
            return [...r.getClientRects()].every(l => l.right <= x.left + 1 || l.left >= x.right - 1 || l.top >= x.bottom - 1 || l.bottom <= x.top + 1); })()"""
        assert p.evaluate(clear)                                   # the song's words never run under Remove
        assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not errors
    finally: ctx.close()


def test_a_guest_page_that_tells_the_truth_and_asks_twice_before_a_place_is_given_away(browser, stage, monkeypatch):
    web, _, public = stage
    monkeypatch.setattr("app.offers", lambda text, songs: {"songs": [], "videos": [{"title": "Zzz Top - La Grange", "by": "Sing King", "yt": ["v1"]}]})
    assert web.config["party"].can_make is False                              # this test PC has no song maker
    found = lambda songs: lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps({"songs": songs, "artists": []}))
    ctx = browser.new_context(viewport={"width": 390, "height": 780}, reduced_motion="reduce")
    try:
        p = ctx.new_page(); errors = []; p.on("pageerror", lambda e: errors.append(str(e)))
        p.route("**/api/search?q=valerie*", found([{"id": "cat-1", "title": "Valerie", "artist": "Amy", "status": "make"}]))
        p.route("**/api/search?q=zzz*", found([]))
        p.goto(public + "/?lang=en"); wait_js(p, "state && rows.length")
        p.locator("#q").fill("valerie"); wait_js(p, "view.kind === 'search' && rows.length === 1")
        assert p.locator("#songs .row .badge").first.inner_text() == "Karaoke video"      # not "About 6 min to make": nothing makes it here
        p.locator("#songs .row").first.click()
        assert p.locator("#sheetAdd").inner_text() == "Add the video" and "make" not in p.locator("#sheetWait").inner_text()
        p.locator("#sheetCancel").click()
        p.locator("#q").fill("zzz"); wait_js(p, "!document.getElementById('askFor').hidden")
        p.locator("#askFor").click()                                              # one tap from nothing found to the sheet
        p.locator("#sheetFound .row").click()                                     # what was found, by name
        assert p.locator("#sheetTitle").inner_text() == "Zzz Top - La Grange" and p.locator("#sheetAdd").inner_text() == "Add the video"
        p.locator("#sheetCancel").click(); p.locator("#q").fill("")
        wait_js(p, "view.kind === 'shelf' && rows.length")
        p.locator("#songs .row:not([disabled])").first.click(); p.locator("#sheetName").fill("Zoe"); p.locator("#sheetAdd").click()
        wait_js(p, "document.querySelectorAll('#ticketList .ticket').length === 1")
        web.test_client().post("/api/queue", json={"name": "Ben", "device": "d2", "song_id": "test-track"})
        wait_js(p, "!!document.querySelector('.ticket .later')", 10000)
        p.locator(".ticket .later").click()
        assert p.locator(".ticket .later").inner_text() == "Tap again to swap places"   # one tap gives nothing away
        assert [e["name"] for e in web.test_client().get("/api/state").json["queue"]] == ["Zoe", "Ben"]
        rm = p.locator(".ticket .remove"); rm.click()
        assert rm.get_attribute("aria-label") == rm.inner_text()                  # a screen reader hears it armed too
        web.test_client().post("/api/admin/event", json={"action": "close"}, headers={"X-Pin": "999999"})
        wait_js(p, "!document.getElementById('eventClosed').hidden", 10000)
        assert p.locator("#wishInput").is_disabled() and p.locator("#wishForm button").is_disabled()
        assert not errors
    finally: ctx.close()


def test_a_guest_hears_the_limit_before_add_and_a_wrong_code_at_its_field(browser, stage):
    web, _, public = stage
    staff = web.test_client()
    staff.post("/api/admin/settings", json={"songs_per_singer": 1, "wifi_name": "Pub Guests"}, headers={"X-Pin": "999999"})
    other = lambda r: r.fulfill(status=200, content_type="application/json",
                                body=json.dumps({"songs": [{"id": "cat-2", "title": "Other", "artist": "Band", "status": "ready"}], "artists": []}))
    ctx = browser.new_context(viewport={"width": 390, "height": 780}, reduced_motion="reduce")
    try:
        p = ctx.new_page(); errors = []; p.on("pageerror", lambda e: errors.append(str(e)))
        p.route("**/api/search?q=other*", other)
        p.goto(public + "/?lang=en"); wait_js(p, "state && rows.length && state.songs_per_singer === 1")
        p.locator("#songs .row:not([disabled])").first.click(); p.locator("#sheetName").fill("Zoe"); p.locator("#sheetAdd").click()
        wait_js(p, "document.querySelectorAll('#ticketList .ticket').length === 1")
        p.locator("#q").fill("other"); wait_js(p, "view.kind === 'search' && rows.length === 1")
        p.locator("#songs .row").first.click()
        assert p.locator("#sheetAdd").is_disabled() and p.locator("#sheetErr").is_visible()   # before Add, not after it
        p.locator("#sheetCancel").click()
        p.locator("#friendOpen").click()
        assert p.locator("#friendWifi").inner_text() == "Wi-Fi here: Pub Guests"               # a friend on mobile data needs it
        p.keyboard.press("Escape")
        p.locator("#recovery summary").click(); p.locator("#recoverInput").fill("not-a-code"); p.locator("#recoverForm button").click()
        wait_js(p, "!document.getElementById('recoverErr').hidden")
        assert p.locator("#recoverInput").get_attribute("aria-invalid") == "true"               # said at its field
        party = web.config["party"]; mine = party.queue[0]["id"]
        party.defer(mine)                                                                        # called, not there
        wait_js(p, "document.getElementById('turn').textContent === \"You weren't there: your turn is kept.\"", 10000)
        p.locator("#ticketList .here").click()
        wait_js(p, "!document.querySelector('#ticketList .here')", 10000)
        assert not party.away() and party.upcoming()[0]["id"] == mine
        assert not errors
    finally: ctx.close()


def test_renaming_a_singer_keeps_the_same_ticket_and_request_limit(browser, stage, tmp_path):
    web, _, public = stage
    c = web.test_client()
    c.post("/api/admin/settings", json={"songs_per_singer": 1}, headers={"X-Pin": "999999"})
    second = tmp_path / "library" / "test-second"
    shutil.copytree(tmp_path / "library" / "test-track", second)
    (second / "song.json").write_text(json.dumps({"artist": "Test", "title": "Another Song", "duration": 1.5}))
    p = browser.new_page(viewport={"width": 390, "height": 780}, reduced_motion="reduce")
    try:
        p.goto(public + "/?lang=en")
        row = p.locator("#songs .row", has_text="Track")
        row.click()
        p.locator("#sheetName").fill("Zoe")
        p.locator("#sheetAdd").click()
        wait_js(p, "state?.queue.length === 1")
        entry_id = p.evaluate("state.queue[0].id")
        p.locator("#rename").click()
        p.locator("#nameInput").fill("Kai")
        p.locator("#nameForm button.sing").click()
        wait_js(p, "state?.guest_name === 'Kai'")
        assert row.is_disabled()
        assert p.evaluate("state.queue[0].id") == entry_id
        p.locator("#songs .row", has_text="Another Song").click()
        assert p.locator("#sheetAdd").is_disabled()
        assert "This phone can have one song waiting" in p.locator("#sheetErr").inner_text()
    finally: p.close()


def test_singalong_stops_advancing_when_its_connection_drops(browser, stage):
    web, _, public = stage
    c = web.test_client()
    c.post("/api/queue", json={"name": "Singer", "song_id": "test-track"})
    tv = {"X-Player": "test-tv"}
    entry = c.post("/api/next", json={}, headers=tv).json["entry"]
    c.get("/api/state", headers={**tv, "X-Playhead": f"0.3 {entry['id']}"})
    p = browser.new_page()
    try:
        p.goto(public + "/stage?lang=en")
        wait_js(p, "base && clock() > 0.3")
        p.route("**/api/state", lambda r: r.abort())
        wait_js(p, "!document.getElementById('lost').hidden && performance.now() >= base.freshUntil")
        at = p.evaluate("clock()")
        p.wait_for_timeout(300)
        assert p.evaluate("clock()") == at
    finally: p.close()


def test_a_guest_is_told_next_only_when_true_and_called_on_the_sing_along_page(browser, stage):
    web, _, public = stage
    ctx = browser.new_context(viewport={"width": 320, "height": 640}, reduced_motion="reduce")
    try:
        p = ctx.new_page(); errors = []; p.on("pageerror", lambda e: errors.append(str(e)))
        def not_made(r):                                                          # first in line, but its song isn't made yet
            resp = r.fetch(); body = resp.json(); body["next_up"] = None; r.fulfill(response=resp, json=body)
        p.goto(public + "/?lang=de"); wait_js(p, "state && rows.length")
        p.locator("#songs .row:not([disabled])").first.click(); p.locator("#sheetName").fill("Zoe"); p.locator("#sheetAdd").click()
        wait_js(p, "document.querySelectorAll('#ticketList .ticket').length === 1")
        p.route("**/api/state?*", not_made); p.wait_for_timeout(2500)
        assert p.locator("#turn").inner_text() == "Als Nächstes dran, sobald dein Song fertig ist" and not p.title().startswith("🎤")
        p.unroute("**/api/state?*")
        wait_js(p, "document.getElementById('turn').textContent === 'Du bist als Nächstes dran!'", 5000)
        p.evaluate("Object.defineProperty(navigator, 'clipboard', { value: { writeText: () => Promise.reject(new Error('http')) } })")
        p.locator("#keepCopy").click()                                            # plain http: nothing was copied
        assert p.evaluate("localStorage.getItem('code_kept')") is None and p.evaluate("document.getElementById('recovery').open")
        party = web.config["party"]; mine = party.queue[0]["id"]
        party.next(); party.done(mine, failed="403")                              # a failed song, in German, on 320 px
        wait_js(p, "!!document.querySelector('#notes .note.failed')", 10000)
        assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")   # the note's buttons wrap under its words
        p.locator("#notes .note button").last.click()
        p.route("**/api/search?*", lambda r: r.fulfill(status=503, content_type="application/json", body='{"error": "busy"}'))
        p.locator("#q").fill("abba"); wait_js(p, "view.kind === 'search' && listFailed")
        assert p.locator("#songs .row").count() == 0 and p.locator("#retry").is_visible()   # not the old results under a new search
        p.unroute("**/api/search?*")
        assert ctx.request.post(public + "/api/queue", headers={"X-Guest-Token": p.evaluate("guestToken")},
                                data={"name": "Zoe", "catalog_id": "test-track"}).ok                # Zoe picks again
        s = ctx.new_page(); s.goto(public + "/stage?back=1&lang=en")           # the same phone, following the words
        wait_js(s, "document.getElementById('back').classList.contains('call')", 10000)
        assert s.locator("#back").inner_text().startswith("You're next!")
        assert not errors
    finally: ctx.close()


def test_a_first_time_guest_sees_a_song_on_the_first_screen_of_a_small_phone(browser, stage):
    web, _, public = stage
    for name, device in (("Ben", "d2"), ("Cara", "d3")):
        web.test_client().post("/api/queue", json={"name": name, "device": device, "song_id": "test-track"})
    ctx = browser.new_context(viewport={"width": 320, "height": 640}, reduced_motion="reduce")
    try:
        p = ctx.new_page(); errors = []; p.on("pageerror", lambda e: errors.append(str(e)))
        p.goto(public + "/?lang=de"); wait_js(p, "state && rows.length && !document.getElementById('lineup').hidden")
        assert p.evaluate("document.querySelector('#songs .row').getBoundingClientRect().bottom <= innerHeight")  # no scrolling first
        assert p.evaluate("!!(document.getElementById('q').compareDocumentPosition(document.getElementById('lineup')) & Node.DOCUMENT_POSITION_FOLLOWING)")
        assert not errors
    finally: ctx.close()


def test_a_refused_add_keeps_the_name_and_a_failed_search_never_says_no_match(browser, stage):
    web, _, public = stage
    ctx = browser.new_context(viewport={"width": 390, "height": 780}, reduced_motion="reduce")
    try:
        p = ctx.new_page(); errors = []; p.on("pageerror", lambda e: errors.append(str(e)))
        p.goto(public + "/?lang=en"); wait_js(p, "state && rows.length")
        p.route("**/api/queue", lambda r: r.fulfill(status=503, content_type="application/json", body='{"error": "busy"}'))
        p.locator("#songs .row:not([disabled])").first.click(); p.locator("#sheetName").fill("Zoe"); p.locator("#sheetAdd").click()
        wait_js(p, "!document.getElementById('sheetErr').hidden")
        assert p.locator("#sheetName").input_value() == "Zoe"                     # not typed again after a busy PC
        p.locator("#sheetCancel").click(); p.unroute("**/api/queue")
        p.route("**/api/search?*", lambda r: r.abort())
        p.locator("#q").fill("queen"); wait_js(p, "view.kind === 'search' && listFailed")
        assert "No match" not in p.locator("#hint").inner_text() and p.locator("#askFor").is_hidden()
        def singing(r):                                                           # on stage, but the TV hasn't said where it is
            resp = r.fetch(); body = resp.json()
            body["now_playing"] = {"id": "x1", "name": "Cara", "title": "Track", "phase": "singing", "mine": False}
            body["playhead"] = None
            r.fulfill(response=resp, json=body)
        s = ctx.new_page(); s.route("**/api/state", singing); s.goto(public + "/stage?lang=en")
        wait_js(s, "document.getElementById('note').textContent === 'Waiting for the TV…'", 10000)
        assert not errors
    finally: ctx.close()


def test_a_song_being_made_shows_its_wait_and_a_way_to_sing_meanwhile(browser, stage, monkeypatch):
    web, local, public = stage
    monkeypatch.setattr(app, "karaoke_videos", lambda text: [])
    party = web.config["party"]
    party.can_make = True                                                # a song maker, idle for the test
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
    tv = browser.new_page(viewport={"width": 1366, "height": 768})
    try:
        p = ctx.new_page(); errors = []; p.on("pageerror", lambda e: errors.append(str(e)))
        p.goto(public + "/?lang=en")
        wait_js(p, "guestToken && state")
        token = p.evaluate("guestToken")
        r = ctx.request.post(public + "/api/wish", headers={"X-Guest-Token": token}, data={"name": "Mia", "text": "Some - Song"})
        assert r.ok
        wait_js(p, "document.querySelector('#ticketList .ready')?.textContent.includes('about 6 min')")
        p.locator("#ticketList .singReady").click()
        wait_js(p, "view.kind === 'shelf' && view.shelf === 'ready'")
        tv.goto(local + "/tv")
        wait_js(tv, "document.getElementById('prep').textContent.includes(\"Mia's song is being made: about 6 minutes\")")
        assert not errors
    finally: ctx.close(); tv.close()


def test_a_double_tap_or_a_late_tap_on_stage_does_no_harm(browser, stage):
    web, _, public = stage
    tv, head = web.test_client(), {"X-Player": "tv-1"}
    tv.get("/api/state", headers=head)
    for name, device in (("Anna", "d1"), ("Ben", "d2"), ("Cara", "d3")):
        tv.post("/api/queue", json={"name": name, "device": device, "song_id": "test-track"})
    tv.post("/api/next", json={}, headers=head)
    staff = browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce"); errors = []
    staff.on("pageerror", lambda e: errors.append(str(e)))
    try:
        staff.goto(public + "/admin?lang=en"); staff.locator("#pin").fill("999999"); staff.keyboard.press("Enter")
        wait_js(staff, "state?.now_playing?.name === 'Anna'")
        staff.get_by_role("button", name="Come back later").click()
        staff.locator("#askYes").dblclick()                               # two taps ask once
        wait_js(staff, "state.now_playing === null")
        staff.wait_for_timeout(500)
        assert [e["name"] for e in web.config["party"].upcoming()] == ["Ben", "Cara"] and staff.locator("#away li").count() == 1
        tv.post("/api/next", json={}, headers=head)
        wait_js(staff, "state.now_playing?.name === 'Ben'")
        staff.route("**/api/admin/skip", lambda r: r.fulfill(content_type="application/json", body='{"ok": false}'))
        staff.get_by_role("button", name="Skip").click(); staff.locator("#askYes").click()  # the song had already ended
        staff.wait_for_timeout(500)
        assert "skipped" not in staff.locator("#undoText").inner_text() and not errors  # no Undo for a skip that never happened
    finally: staff.close()


def test_signing_in_again_after_the_pc_restarts_sends_nothing_by_mistake(browser, stage):
    _, _, public = stage
    staff = browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce")
    sent = []
    staff.on("request", lambda r: sent.append(r.url))
    try:
        staff.goto(public + "/admin?lang=en"); staff.locator("#pin").fill("999999"); staff.keyboard.press("Enter")
        wait_js(staff, "state !== null && health !== null")
        staff.route("**/api/admin/health", lambda r: r.fulfill(status=403, content_type="application/json", body="{}"))
        staff.evaluate("loadHealth()")                                    # tonight's token is gone (the PC restarted)
        staff.locator("#lock").wait_for(state="visible")
        staff.unroute("**/api/admin/health")
        staff.locator("#pin").fill("999999"); staff.keyboard.press("Enter")
        staff.locator("#panel").wait_for(state="visible"); staff.wait_for_timeout(800)
        assert not [u for u in sent if "undefined" in u] and not staff.evaluate("document.getElementById('toast').classList.contains('show')")
    finally: staff.close()


def test_shortcuts_keep_the_tabs_working_on_any_keyboard(browser, stage):
    web, _, public = stage
    tv, head = web.test_client(), {"X-Player": "tv-1"}
    tv.get("/api/state", headers=head)
    tv.post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "test-track"}); tv.post("/api/next", json={}, headers=head)
    staff = browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce")
    try:
        staff.goto(public + "/admin?lang=en#tonight"); staff.locator("#pin").fill("999999"); staff.keyboard.press("Enter")
        wait_js(staff, "state?.now_playing?.name === 'Anna'")
        staff.locator("body").click(position={"x": 5, "y": 400})
        staff.keyboard.press("/"); staff.locator("#panel-songs").wait_for()
        staff.get_by_role("tab", name="Tonight").click()                  # the tab still answers after a shortcut moved away
        staff.locator("#panel-tonight").wait_for()
        staff.locator("body").click(position={"x": 5, "y": 400})
        staff.evaluate("""document.dispatchEvent(new KeyboardEvent('keydown', { key: ']', bubbles: true,
            ctrlKey: true, altKey: true, modifierAltGraph: true }))""")  # ] typed with AltGr on a German keyboard
        wait_js(staff, "state.nudge === -0.1", timeout=5000)
    finally: staff.close()


def test_the_staff_desk_runs_where_the_browser_has_no_popovers(browser, stage):
    web, _, public = stage
    web.test_client().post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "test-track"})
    staff = browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce"); errors = []
    staff.on("pageerror", lambda e: errors.append(str(e)))
    staff.add_init_script("""(() => {  // a browser from before 2024: the selector itself is a syntax error
        const bad = s => String(s).includes(':popover-open');
        for (const [proto, name] of [[Element.prototype, 'matches'], [Element.prototype, 'querySelector'], [Document.prototype, 'querySelector']]) {
            const real = proto[name];
            proto[name] = function (s) { if (bad(s)) throw new DOMException('not a valid selector', 'SyntaxError'); return real.call(this, s); };
        }
        const supports = CSS.supports.bind(CSS);
        CSS.supports = (...a) => bad(a.join(' ')) ? false : supports(...a);
    })()""")
    try:
        staff.goto(public + "/admin?lang=en"); staff.locator("#pin").fill("999999"); staff.keyboard.press("Enter")
        wait_js(staff, "state?.queue?.length === 1")
        staff.wait_for_timeout(2500)                                      # a few polls
        assert "Anna" in staff.locator("#queue").inner_text() and not staff.evaluate("offlineSince") and not errors
    finally: staff.close()


def test_come_back_later_says_what_happened_and_space_pauses_after_a_click(browser, stage):
    web, _, public = stage
    tv, head = web.test_client(), {"X-Player": "tv-1"}
    tv.get("/api/state", headers=head)
    for name, device in (("Anna", "d1"), ("Ben", "d2"), ("Cara", "d3")):
        tv.post("/api/queue", json={"name": name, "device": device, "song_id": "test-track"})
    tv.post("/api/next", json={}, headers=head)
    staff = browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce"); errors = []
    staff.on("pageerror", lambda e: errors.append(str(e)))
    names = lambda: [e["name"] for e in web.config["party"].upcoming()]
    try:
        staff.goto(public + "/admin?lang=en"); staff.locator("#pin").fill("999999"); staff.keyboard.press("Enter")
        wait_js(staff, "state?.now_playing?.name === 'Anna'")
        assert staff.evaluate("document.activeElement.id") == "stageTitle"     # who is on stage comes first
        assert staff.get_by_role("button", name="Keys (?)").is_visible()        # the shortcuts are in sight at the laptop
        staff.get_by_role("button", name="Close requests").click()
        wait_js(staff, "state.event.open === false")
        staff.keyboard.press(" ")                                              # after a click Space pauses, as the list says
        wait_js(staff, "state.paused === true")
        assert web.config["party"].event_open is False                         # and the clicked button isn't pressed again
        staff.keyboard.press(" "); wait_js(staff, "state.paused === false")
        staff.keyboard.press("d")
        assert staff.locator("#askText").inner_text() == "Anna not here? Their turn is kept: press “Is back” when they come."
        staff.keyboard.press("Enter")
        staff.get_by_text("Anna is away. Their turn is kept.").wait_for()
        assert names() == ["Ben", "Cara"] and staff.evaluate("document.activeElement.id") == "undoBtn"
        wait_js(staff, "document.querySelectorAll('#away li').length === 1")
        staff.keyboard.press("u")                                               # U: undo, one key away
        wait_js(staff, "state.queue[0]?.name === 'Anna'")
        assert names()[0] == "Anna" and staff.locator("#awayBox").is_hidden() and not errors  # next again
    finally: staff.close()


def test_a_new_venue_look_waits_until_the_song_is_over(browser, stage):
    web, local, _ = stage
    web.test_client().post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "test-track"})
    tv = browser.new_page(reduced_motion="reduce"); errors = []
    tv.on("pageerror", lambda e: errors.append(str(e)))
    try:
        tv.goto(local + "/tv"); wait_js(tv, "!!current")
        before = tv.evaluate("state.look.look"); new = next(look for look in app.LOOKS if look != before)
        web.test_client().post("/api/admin/settings", json={"look": new}, headers={"X-Pin": "999999"})
        assert tv.evaluate("(async () => { const was = current; await new Promise(r => setTimeout(r, 1200)); return !current || current !== was || state.look.look; })()") in (before, True)
        wait_js(tv, f"!current && state.look.look === '{new}'")
        assert not errors
    finally: tv.close()


def test_staff_play_a_singer_now_and_see_who_is_away(browser, stage):
    web, _, public = stage
    tv, head, party = web.test_client(), {"X-Player": "tv-1"}, web.config["party"]
    tv.get("/api/state", headers=head); web.config["settings"]["upnext_seconds"] = 15
    for name, device in (("Anna", "d1"), ("Ben", "d2"), ("Cara", "d3")):
        tv.post("/api/queue", json={"name": name, "device": device, "song_id": "test-track"})
    tv.post("/api/next", json={}, headers=head)
    staff = browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce"); errors = []
    staff.on("pageerror", lambda e: errors.append(str(e)))
    menu = lambda who: staff.get_by_role("button", name=f"Actions for {who}", exact=True).click()
    try:
        staff.goto(public + "/admin?lang=en"); staff.locator("#pin").fill("999999"); staff.keyboard.press("Enter")
        wait_js(staff, "state?.now_playing?.name === 'Anna'")
        menu("Cara"); play = staff.get_by_role("button", name="Play now").element_handle()
        play.click()
        assert play.inner_text() == "Press again: Anna stops and sings next" and party.now_playing["name"] == "Anna"  # what it costs
        staff.wait_for_timeout(700); play.click()
        wait_js(staff, "state.now_playing?.name === 'Cara'")
        assert [e["name"] for e in party.upcoming()] == ["Anna", "Ben"]
        menu("Ben"); staff.locator("#rowMenu").get_by_role("button", name="Come back later").click()
        wait_js(staff, "document.querySelectorAll('#away li').length === 1")
        assert staff.locator("#awayBox h3").inner_text() == "Away, turn kept" and staff.locator("#queue li").count() == 1
        staff.get_by_role("button", name="Is back: Ben").click()
        wait_js(staff, "state.queue.length === 2 && document.getElementById('awayBox').hidden")
        with web.config["lock"]: party.can_make = True; party.add("Dan", "d4", "", wish="Some - Song")
        wait_js(staff, "state.queue.length === 3"); menu("Dan")
        assert staff.get_by_role("button", name="Play now: not ready yet").is_disabled() and not errors
    finally: staff.close()


def test_many_warnings_never_push_the_nights_controls_off_the_staff_page(browser, stage):
    _, _, public = stage
    failed = [{"kind": "failed", "id": f"x{i}", "name": "Maximilian", "title": "Skandal im Sperrbezirk", "why": "files"} for i in range(5)]
    alerts = [{"kind": "tv_off"}, *failed, {"kind": "maker_error", "text": "ERROR: " + "x" * 190}, {"kind": "library_full"}]

    def state(route):
        answer = route.fetch(); route.fulfill(response=answer, json={**answer.json(), "alerts": alerts})
    for width, height in ((1366, 650), (820, 1100)):               # a laptop with the browser's own bars, and a tablet
        staff = browser.new_page(viewport={"width": width, "height": height}, reduced_motion="reduce")
        staff.route("**/api/state*", state)
        try:
            staff.goto(public + "/admin?lang=en"); staff.locator("#pin").fill("999999"); staff.keyboard.press("Enter")
            wait_js(staff, "document.querySelectorAll('#alerts li').length === 8")
            seen = staff.evaluate("""['#alerts', '.stage', '.order', '.night'].map(s => { const r = document.querySelector(s).getBoundingClientRect();
              return Math.min(r.bottom, innerHeight) - Math.max(r.top, 0); })""")
            assert seen[0] <= height * .34 and min(seen[1:]) > 100, (width, seen)
            if width > 1000: assert min(seen[1:]) > height * .3, seen  # the night's had 0 px: the TV message and the music out of reach
            last = staff.locator("#alerts li").last; last.scroll_into_view_if_needed()
            assert last.locator(".btn").is_visible() and staff.evaluate("document.documentElement.scrollWidth <= innerWidth")
        finally: staff.close()


def test_the_worst_news_is_the_loudest_and_the_desk_keeps_to_the_night(browser, stage):
    web, _, public = stage
    web.config["settings"]["auto_download"] = False; web.config["party"].can_make = True  # a quiet warning beside a bad one
    for name, device in (("Anna", "d1"), ("Ben", "d2")):
        web.test_client().post("/api/queue", json={"name": name, "device": device, "song_id": "test-track"})
    staff = browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce"); errors = []
    staff.on("pageerror", lambda e: errors.append(str(e)))
    try:
        staff.goto(public + "/admin?lang=en"); staff.locator("#pin").fill("999999"); staff.keyboard.press("Enter")
        wait_js(staff, "document.querySelectorAll('#alerts li').length === 2")
        kinds = staff.evaluate("[...document.querySelectorAll('#alerts li')].map(li => li.className.trim())")
        assert kinds == ["alert bad", "alert"], kinds                           # no TV first, on error paper; the warning after
        paper, plain = staff.evaluate("""[...document.querySelectorAll('#alerts li')].map(li => getComputedStyle(li).backgroundColor)""")
        assert paper != plain
        assert staff.locator("#skip").evaluate("b => !b.classList.contains('main')")  # skipping isn't the button the eye goes to
        assert not staff.locator("#panel-tonight #tonightLook").count()          # a monthly choice lives on Setup now
        staff.locator("#queue .more").first.click()
        assert staff.locator("#rowMenuItems hr").count() == 2
        off = staff.locator("#rowMenuItems .btn.off").all_inner_texts()        # what takes singers off, set apart
        assert off[0] == "Remove" and off[-1] == "Block this phone tonight", off
        staff.keyboard.press("Escape")
        staff.get_by_role("tab", name="Setup").click()
        wait_js(staff, "document.querySelector('#themeBanner canvas')?.width > 16")  # no size on a hidden tab: its own a few frames after
        shape = staff.evaluate("(c => [c.width, c.height, c.parentElement.clientWidth / c.parentElement.clientHeight])(document.querySelector('#themeBanner canvas'))")
        assert shape[0] <= 640 and abs(shape[0] / shape[1] - shape[2]) < 0.05, shape  # the strip's own shape, drawn small
        assert staff.locator("#themeBanner").bounding_box()["height"] <= 0.3 * 768 + 1  # a strip, not half the laptop's screen
        drawn = "banners.get(document.getElementById('themeBanner')).frames"
        staff.wait_for_timeout(300); first = staff.evaluate(drawn); staff.wait_for_timeout(600)
        assert first >= 1 and staff.evaluate(drawn) == first  # drawn once, then still: the TV's PC is busy enough
        assert not errors
    finally: staff.close()
    phone = browser.new_page(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
    try:
        phone.goto(public + "/admin?lang=en"); phone.locator("#pin").fill("999999"); phone.keyboard.press("Enter")
        wait_js(phone, "state !== null")
        assert phone.evaluate("getComputedStyle(document.querySelector('.bar')).position") == "static"  # only the mini bar sticks
    finally: phone.close()


def test_staff_forms_say_what_they_do_before_they_do_it(browser, stage):
    web, _, public = stage
    web.config["party"].can_make = True  # a PC with a song maker: Good night offers hours
    staff = browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce"); errors = []
    staff.on("pageerror", lambda e: errors.append(str(e)))
    found = {"songs": [{"id": "k9", "title": "Holding Out", "artist": "Somebody", "status": "make"},
                       {"id": "k1", "title": "Hold On", "artist": "Test", "status": "ready"}]}
    staff.route("**/api/search*", lambda r: r.fulfill(content_type="application/json", body=json.dumps(found)))
    try:
        staff.goto(public + "/admin?lang=en"); staff.locator("#pin").fill("999999"); staff.keyboard.press("Enter")
        wait_js(staff, "state !== null")
        staff.get_by_role("button", name="Add a singer").click()
        staff.locator("#addGo").click()                                        # nothing yet: it says so, by the name
        assert staff.locator("#addNameError").inner_text()
        staff.locator("#addName").fill("Dora")
        assert staff.locator("#addNameError").inner_text() == ""              # typing a name takes it away
        staff.locator("#addGo").click(); assert staff.locator("#addError").inner_text()  # now the song is missing
        staff.locator("#addSearch").fill("hold")
        staff.locator("#addResults input").first.wait_for()
        assert staff.locator("#addError").inner_text() == ""                  # an old error goes once songs are there
        first = staff.locator("#addResults .pick").first
        assert "Hold On" in first.inner_text() and first.locator("input").is_checked()  # Ready first: Enter adds what plays on time
        staff.locator("#addCancel").click()
        assert staff.locator("#nightHours button").first.get_attribute("aria-label").startswith("Make songs for 1 h")
        staff.get_by_role("tab", name="Setup").click()
        staff.locator("#wifiPass").fill("pub-wifi-2026")
        staff.get_by_label("Show password").check()
        assert staff.locator("#wifiPass").get_attribute("type") == "text"     # seen before it goes on the TV and the cards
        staff.locator("#wifiPass").blur()
        assert web.config["settings"]["wifi_password"] == ""                   # leaving the field saves nothing by itself
        staff.get_by_role("button", name="Save password").click()
        staff.get_by_text("Saved: the TV's Wi-Fi code and the table cards use it now.").wait_for()
        assert web.config["settings"]["wifi_password"] == "pub-wifi-2026" and not errors
    finally: staff.close()


TV_TEXT_CHECK = """() => {  // every text in sight: at least 3.2% of the screen height, inside the 5% margins
  const W = innerWidth, H = innerHeight, bad = [];
  const seen = el => { for (let n = el; n; n = n.parentElement) { const s = getComputedStyle(n);
    if (s.display === "none" || s.visibility === "hidden" || +s.opacity < 0.05) return false; } return true; };
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let t; (t = walk.nextNode()); ) {
    if (!t.textContent.trim() || !seen(t.parentElement)) continue;
    const r = document.createRange(); r.selectNodeContents(t);
    const box = r.getBoundingClientRect(), what = t.textContent.trim().slice(0, 24);
    if (!box.width) continue;
    const vh = parseFloat(getComputedStyle(t.parentElement).fontSize) / H * 100;
    if (vh < 3.15) bad.push(`${what}: ${vh.toFixed(2)}vh`);
    if (box.left < 0.05 * W - 1 || box.right > 0.95 * W + 1 || box.top < 0.05 * H - 1 || box.bottom > 0.95 * H + 1)
      bad.push(`${what}: outside the safe area`);
  }
  return bad;
}"""


def test_the_tv_reads_from_the_back_of_the_room(browser, stage):
    web, local, _ = stage
    party, settings = web.config["party"], web.config["settings"]
    settings["wifi_name"], settings["wifi_password"] = "Pub Guests", "sing it loud"
    with web.config["lock"]: party.paused = True                               # the line-up waits in the lobby
    for name, device in (("Anna", "d1"), ("Ben", "d2"), ("Cara", "d3")):
        web.test_client().post("/api/queue", json={"name": name, "device": device, "song_id": "test-track"})
    sizes = ((1920, 1080), (1366, 768), (1024, 768))
    tv = browser.new_page(viewport={"width": 1920, "height": 1080}, reduced_motion="reduce"); errors = []
    tv.on("pageerror", lambda e: errors.append(str(e)))
    try:
        tv.goto(local + "/tv")
        wait_js(tv, "scene === 'lobby' && document.querySelectorAll('#lineup li').length === 3 && !document.getElementById('wifi').hidden")
        tv.evaluate("document.getElementById('start').hidden = true")           # the click-to-start notice is the PC's, not the room's
        for w, h in sizes:
            tv.set_viewport_size({"width": w, "height": h}); tv.wait_for_timeout(150)
            assert tv.evaluate(TV_TEXT_CHECK) == [], ("lobby", w, h)
        settings["upnext_seconds"] = 30
        with web.config["lock"]: party.paused = False
        wait_js(tv, "scene === 'upnext' && document.getElementById('upCount').textContent !== ''")
        for w, h in sizes:
            tv.set_viewport_size({"width": w, "height": h}); tv.wait_for_timeout(150)
            assert tv.evaluate(TV_TEXT_CHECK) == [], ("call-up", w, h)
    finally: tv.close()
    song = browser.new_page(viewport={"width": 1920, "height": 1080}, reduced_motion="reduce")
    song.on("pageerror", lambda e: errors.append(str(e)))
    try:
        song.goto(local + "/tv?demo=cover&t=5")
        wait_js(song, "scene === 'singing' && document.getElementById('barLeft').textContent !== ''")
        assert song.locator("#barLeft").inner_text() == "−0:55"                 # time left, in no language: one number           # the song's time left, beside its progress
        for w, h in sizes:
            song.set_viewport_size({"width": w, "height": h}); song.wait_for_timeout(150)
            assert song.evaluate(TV_TEXT_CHECK) == [], ("singing", w, h)
        assert not errors
    finally: song.close()


TV_PANEL_CHECK = """look => {  // the line-up panel over the blackest and the whitest backdrop: its text at 7:1 or more
  document.documentElement.dataset.look = look;
  const paint = (...layers) => {  // [colour, alpha] layers on one pixel, read back as sRGB
    const c = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
    for (const [colour, alpha] of layers) { c.globalAlpha = alpha; c.fillStyle = colour; c.fillRect(0, 0, 1, 1); }
    return [...c.getImageData(0, 0, 1, 1).data].slice(0, 3);
  };
  const lum = rgb => rgb.map(v => (v /= 255) <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)
                        .reduce((s, v, i) => s + v * [0.2126, 0.7152, 0.0722][i], 0);
  const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((m, n) => n - m); return (x + 0.05) / (y + 0.05); };
  const box = document.querySelector(".lineup"), panel = getComputedStyle(box).backgroundColor, out = {};
  for (const sel of [".lineup h2", "#lineup li", "#lineup li span"]) {
    const node = document.querySelector(sel);
    let alpha = 1; for (let n = node; n !== box; n = n.parentElement) alpha *= +getComputedStyle(n).opacity;
    out[sel] = Math.min(...["#000", "#fff"].map(backdrop => {
      const under = paint([backdrop, 1], [panel, 1]);
      return ratio(paint([`rgb(${under})`, 1], [getComputedStyle(node).color, alpha]), under);
    }));
  }
  const badge = getComputedStyle(document.getElementById("upPaused"));  // the call-up's "Paused" badge: accent fill
  out.badge = ratio(paint([badge.backgroundColor, 1]), paint([badge.color, 1]));
  return out;
}"""


def test_the_tv_is_a_dark_stage_in_every_look(browser, stage):
    web, local, _ = stage
    with web.config["lock"]: web.config["party"].paused = True
    web.test_client().post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "test-track"})
    tv = browser.new_page(viewport={"width": 1920, "height": 1080}, reduced_motion="reduce")
    try:
        tv.goto(local + "/tv")
        wait_js(tv, "scene === 'lobby' && document.querySelectorAll('#lineup li').length === 1")
        for look in ("stage", "pub", "neon", "daylight", "halloween"):
            got = tv.evaluate(TV_PANEL_CHECK, look)
            assert got.pop("badge") >= 4.5, look                              # words on the accent, as on the phones
            assert min(got.values()) >= 7, (look, got)                       # Daylight too: the room is dark
    finally: tv.close()


LYRIC_COLOURS = """() => {  // the colours the words are drawn in, as sRGB
  const probe = (css) => { const i = document.createElement("i"); i.className = "w"; i.style.color = css; document.getElementById("lines").append(i);
    const c = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
    c.fillStyle = "#000"; c.fillRect(0, 0, 1, 1); c.fillStyle = getComputedStyle(i).color; c.fillRect(0, 0, 1, 1); i.remove();
    return [...c.getImageData(0, 0, 1, 1).data].slice(0, 3); };
  return { sung: probe("var(--sung-lit)"), unsung: probe("var(--unsung)"), ink: probe("var(--ink)") };
}"""
BRIGHT_95 = """async png => {  // the 95th-percentile luminance of a screenshot
  const img = new Image(); img.src = "data:image/png;base64," + png; await img.decode();
  const c = document.createElement("canvas"); c.width = img.width; c.height = img.height;
  const x = c.getContext("2d"); x.drawImage(img, 0, 0);
  const d = x.getImageData(0, 0, c.width, c.height).data, lin = v => (v /= 255) <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4, y = [];
  for (let i = 0; i < d.length; i += 16) y.push(0.2126 * lin(d[i]) + 0.7152 * lin(d[i + 1]) + 0.0722 * lin(d[i + 2]));
  y.sort((a, b) => a - b); return y[Math.floor(y.length * 0.95)];
}"""


def luminance(rgb):
    lin = [(v / 255) / 12.92 if v / 255 <= 0.04045 else ((v / 255 + 0.055) / 1.055) ** 2.4 for v in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def ratio(a, b):
    a, b = sorted((a, b), reverse=True)
    return (a + 0.05) / (b + 0.05)


def test_sung_words_are_the_brightest_and_read_against_their_own_outline(browser, stage):
    """No dark box behind the lyrics (the owner's choice, 2026-12-23): the ink around each letter is what they read against."""
    _, local, _ = stage
    tv = browser.new_page(viewport={"width": 1920, "height": 1080}, reduced_motion="reduce")
    errors, problems = [], []
    tv.on("pageerror", lambda e: errors.append(str(e)))
    try:
        for name in SCENES:
            tv.goto(local + f"/tv?demo={name}&t=5")                              # frozen clock, fixed seed: the same frame each run
            wait_js(tv, "scene === 'singing' && themeName !== null && document.querySelector('#lines .line') !== null")
            assert tv.evaluate("getComputedStyle(document.getElementById('lyrics'), '::before').content") == "none"
            assert tv.evaluate("getComputedStyle(document.getElementById('lines')).filter").count("drop-shadow") == 3
            y = {k: luminance(rgb) for k, rgb in tv.evaluate(LYRIC_COLOURS).items()}
            got = {"sung/unsung": ratio(y["sung"], y["unsung"]), "sung/ink": ratio(y["sung"], y["ink"]), "unsung/ink": ratio(y["unsung"], y["ink"])}
            if got["sung/unsung"] < 2.5 or min(got["sung/ink"], got["unsung/ink"]) < 4.5:
                problems.append((name, {k: round(v, 2) for k, v in got.items()}))
        assert problems == [] and not errors, problems
    finally: tv.close()


WHITE_STAGE = """() => {  // the whitest backdrop there could be: the words outside the lyrics must still read over it
  const bg = document.getElementById("bg"); bg.style.background = "#fff";
  for (const c of bg.children) c.style.visibility = "hidden";
  document.getElementById("start").hidden = true;
}"""
TEXT_UNDER = """sel => {  // a text's colour as sRGB, then the scene's words hidden so a screenshot shows only what is behind them
  const n = document.querySelector(sel), c = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
  c.fillStyle = getComputedStyle(n).color; c.fillRect(0, 0, 1, 1);
  const scene = n.closest(".scene") || n;  // the words made transparent: their pools (drawn on ::before) must stay
  for (const m of [n, ...scene.querySelectorAll("*")]) { m.style.color = "transparent"; m.style.textShadow = "none"; if (m.matches(".qr, img")) m.style.visibility = "hidden"; }
  const range = document.createRange(); range.selectNodeContents(n); const r = range.getBoundingClientRect(), line = n.getBoundingClientRect();
  const top = Math.max(r.top, line.top), bottom = Math.min(r.bottom, line.bottom);  // the glyphs, within their lines: not the font's whole ascent
  return { rgb: [...c.getImageData(0, 0, 1, 1).data].slice(0, 3), box: { x: r.x, y: top, width: r.width, height: bottom - top } };
}"""


def test_words_outside_the_lyrics_read_over_the_brightest_backdrop(browser, stage):
    web, local, _ = stage
    web.test_client().post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "test-track"})
    with web.config["lock"]: web.config["party"].paused = True              # a line-up in the lobby, not sung while this looks
    tv, blank = browser.new_page(viewport={"width": 1920, "height": 1080}, reduced_motion="reduce"), browser.new_page()
    problems = []
    try:
        tv.goto(local + "/tv"); wait_js(tv, "scene === 'lobby' && state !== null")
        tv.evaluate(WHITE_STAGE)
        checks = {"lobby": ["#pub", "#lobby .join .big"], "upnext": ["#upWho", "#upnext .call", "#upSong", "#sign"],
                  "applause": ["#clapWho", "#applause p"], "oops": ["#oopsWho", "#oops p:last-child"],
                  "interlude": [".interjoin p"]}
        for scene, sels in checks.items():
            for sel in sels:
                tv.evaluate(f"""() => {{ current = {{id: 'x', name: 'Anna', title: 'Africa', artist: 'Toto'}};
                  for (const id of ['upWho', 'clapWho', 'oopsWho']) document.getElementById(id).textContent = 'Anna';
                  document.getElementById('upSong').textContent = 'Africa – Toto';
                  document.querySelectorAll('.scene *, #sign').forEach(m => {{ m.style.visibility = m.style.color = m.style.textShadow = ''; }});
                  qr(document.getElementById('interQr'), state.join_url); show('{scene}'); }}""")
                tv.wait_for_timeout(400)
                tv.evaluate("document.getAnimations().filter(a => a.effect.getTiming().iterations !== Infinity).forEach(a => a.finish())")
                got = tv.evaluate(TEXT_UNDER, sel)                                # the scene at rest: the applause rings are a 2 s burst
                behind = blank.evaluate(BRIGHT_95, base64.b64encode(tv.screenshot(clip=got["box"])).decode())
                if ratio(luminance(got["rgb"]), behind) < 4.5:
                    problems.append((scene, sel, round(ratio(luminance(got["rgb"]), behind), 2)))
        assert problems == [], problems   # a moon, an orb or an aurora behind a name: a dark pool keeps it readable
    finally: tv.close(); blank.close()


def test_the_tv_says_who_what_and_why_in_plain_view(browser, stage):
    web, local, _ = stage
    web.config["settings"]["wifi_name"], web.config["settings"]["wifi_password"] = "Pub Guests", "sing it loud"
    tv = browser.new_page(viewport={"width": 1920, "height": 1080}, reduced_motion="reduce"); errors = []
    tv.on("pageerror", lambda e: errors.append(str(e)))
    vh = "sel => parseFloat(getComputedStyle(document.querySelector(sel)).fontSize) / innerHeight * 100"
    try:
        tv.goto(local + "/tv"); wait_js(tv, "scene === 'lobby' && !document.getElementById('wifi').hidden")
        assert "Password / Passwort:\nsing it loud" in tv.locator("#wifiText").inner_text()    # the second line says what it is
        assert tv.locator(".lineup h2").is_hidden()                               # nobody waits: no "Next up" over "the stage is free"
        tv.evaluate("""() => { current = {id: 'x', name: 'Anna', title: 'Africa', artist: 'Toto'}; renderBar(); show('upnext'); }""")
        assert "Not ready? Tell the bar: you keep your turn." in tv.locator("#upnext").inner_text()
        tv.evaluate("document.getElementById('oopsWho').textContent = 'Anna'; show('oops')")
        accent = tv.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--accent').trim()")
        assert tv.evaluate("getComputedStyle(document.getElementById('oopsWho')).color") != tv.evaluate(
            f"(() => {{ const i = document.createElement('i'); i.style.color = '{accent}'; document.body.append(i); return getComputedStyle(i).color; }})()")
        assert tv.evaluate(vh, "#oops p:last-child") >= 6 > tv.evaluate(vh, "#oopsWho") - 4  # the news is the headline, not a call-up
        tv.evaluate("show('singing')")
        assert tv.evaluate(vh, "#tSinger") >= 6                                     # the singer's own name on the title card
        tv.evaluate("document.getElementById('connection').hidden = false")
        assert tv.locator("#connection").bounding_box()["y"] < 200                  # never over the singer and the next name
        de = tv.evaluate("[WORDS.for('tv', 'de').tvGiveItUpFor, WORDS.for('tv', 'de').tvRecovering]")
        assert de[0].startswith("Ein Riesenapplaus") and "Dein Platz" in de[1]   # not "Applaus für" twice; your place is kept
        assert not errors
    finally: tv.close()
    song = browser.new_page(viewport={"width": 1920, "height": 1080}, reduced_motion="reduce")
    try:
        song.goto(local + "/tv?demo=cover&t=5"); wait_js(song, "document.getElementById('barSong').textContent !== ''")
        assert song.locator("#barSong").inner_text().startswith("Theme: cover")   # title first, as on the call-up
        song.goto(local + "/tv?demo=ballad&t=20"); wait_js(song, "!document.getElementById('gap').hidden")
        song.wait_for_timeout(700)
        past = song.evaluate("[...document.querySelectorAll('#lines .line.past')].map(l => getComputedStyle(l).opacity)")
        assert past and set(past) == {"0"}                                          # the gap note is not drawn over sung lines
    finally: song.close()


def test_the_tv_names_the_venue_and_the_singer_in_their_own_faces(browser, stage):
    web, local, _ = stage
    settings, party = web.config["settings"], web.config["party"]
    settings["wifi_name"], settings["wifi_password"] = "Pub Guests", "sing it loud"
    tv = browser.new_page(viewport={"width": 1920, "height": 1080}, reduced_motion="reduce"); errors = []
    tv.on("pageerror", lambda e: errors.append(str(e)))
    faces = """look => { document.documentElement.dataset.look = look;  // set and read at once: a poll puts the venue's look back
      const f = sel => getComputedStyle(document.querySelector(sel)).fontFamily; return [f('#pub'), f('.lineup h2'), f('#upWho')]; }"""
    size = "sel => parseFloat(getComputedStyle(document.querySelector(sel)).fontSize) / innerHeight * 100"
    try:
        tv.goto(local + "/tv"); wait_js(tv, "scene === 'lobby' && !document.getElementById('wifi').hidden")
        assert "steps" in tv.locator("#lobby .join").get_attribute("class")       # a local address: the Wi-Fi first, numbered
        assert tv.evaluate("getComputedStyle(document.querySelector('#wifi .big'), '::before').content") == '"1"'
        assert tv.locator("#sign").is_hidden()                                     # the lobby says the venue's name big already
        name, heading, marquee = tv.evaluate(faces, "halloween")
        assert "Creepster" in name and "Creepster" not in heading and "Oswald" in marquee  # Creepster for the name only
        assert "Fell" in tv.evaluate(faces, "pub")[2]                              # the marquee name: the look's display face
        tv.evaluate("() => { current = {id: 'x', name: 'Anna', title: 'Africa', artist: 'Toto'}; renderBar(); show('upnext'); }")
        assert tv.locator("#sign").is_visible() and tv.locator("#sign").inner_text() == tv.evaluate("state.pub_name")
        tv.evaluate("document.getElementById('clapWho').textContent = 'Anna'; show('applause')")
        assert 5.5 < tv.evaluate(size, "#applause p") < 7                           # the label smaller than the name it heads
        tv.evaluate("renderBar(); show('video')")
        seen = """() => { const r = document.getElementById('vidQr').getBoundingClientRect();
          return !!document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2)?.closest('#vidQr'); }"""
        assert tv.evaluate(seen) and tv.locator("#vidCard .lastsongs").is_hidden()  # a wished video: the code stays up, beside the player
        clear = """() => { const box = s => document.querySelector(s).getBoundingClientRect(), v = box('#ytHolder');  // YouTube: nothing in front of its player
          const over = b => b.width && b.x < v.right && b.right > v.x && b.y < v.bottom && b.bottom > v.y;
          return v.width >= 1400 && Math.abs(v.width / v.height - 16 / 9) < 0.01 && getComputedStyle(document.getElementById('video')).backgroundColor === 'rgba(0, 0, 0, 0)'
            && !['#vidQr', '#vidCard p:not(.lastsongs)', '#vidCard .lastsongs', '.videobar'].some(s => over(box(s))); }"""
        assert tv.evaluate(clear)                                                   # our backdrop around the video, which nothing covers
        small = tv.locator("#vidQr").bounding_box()["width"]
        web.test_client().post("/api/admin/showcode", headers={"X-Pin": "999999"})
        wait_js(tv, f"document.getElementById('vidQr').getBoundingClientRect().width > {small * 1.5}")  # staff asked: bigger, as during a song
        tv.wait_for_timeout(700)                                                    # it has finished growing
        assert tv.evaluate(clear)
        party.event_open = False
        wait_js(tv, "document.documentElement.classList.contains('closed')")
        assert tv.locator("#vidQr").is_hidden() and tv.locator("#vidCard .lastsongs").is_visible()  # requests closed: the room reads why
        for lang in ("en", "de", "es", "fr"):
            tv.evaluate("lang => document.querySelector('#vidCard .lastsongs').textContent = WORDS.for('tv', lang).tvLastSongs", lang)
            assert tv.evaluate(clear), lang
        party.event_open = True
        tv.evaluate("show('lobby')"); tv.route("**/api/state", lambda r: r.abort())
        wait_js(tv, "!document.getElementById('reconnecting').hidden")
        wait_js(tv, "/[0-9]:[0-9][0-9]/.test(document.getElementById('lostFor').textContent)")  # how long the PC has been away
        tv.unroute("**/api/state")
        with web.config["lock"]:
            party.event_open = False; party.queue.clear(); party.sung = [{"name": "A"}] * 2; party.save()
        wait_js(tv, "document.getElementById('free').textContent.includes('2 songs tonight')")  # the night in a real number
        assert not errors
    finally: tv.close()
    song = browser.new_page(viewport={"width": 1024, "height": 768}, reduced_motion="reduce")
    try:
        song.goto(local + "/tv?demo=cover&t=18"); wait_js(song, "document.getElementById('joinCard').classList.contains('big')")
        song.wait_for_timeout(1500)
        assert song.evaluate("document.getElementById('barQr').getBoundingClientRect().width / innerHeight * 100") <= 23  # 4:3: off the words
        song.set_viewport_size({"width": 1920, "height": 1080}); song.goto(local + "/tv?demo=pop&t=5"); wait_js(song, "document.querySelectorAll('#lines .line.next .w').length > 2")
        tops = song.evaluate("[...document.querySelectorAll('#lines .line.next .w')].map(w => Math.round(w.getBoundingClientRect().top))")
        assert len(set(tops)) == 1, tops                                            # the waiting line on one baseline
        with web.config["lock"]: party.event_open = True; party.save()              # requests open: the codes are up
        song.set_viewport_size({"width": 1024, "height": 768}); song.goto(local + "/tv"); wait_js(song, "state !== null && scene === 'lobby'")
        url = song.evaluate("(() => { const n = document.getElementById('joinUrl'); return [n.getBoundingClientRect().height, parseFloat(getComputedStyle(n).fontSize)]; })()")
        assert url[0] < 1.8 * url[1], url                                           # 4:3: the address on one line
        song.evaluate("() => { current = {id: 'x', name: 'Anna', title: 'Africa', artist: 'Toto'}; renderBar(); show('upnext'); }")
        apart = """() => { const a = document.querySelector('#upnext .notready').getBoundingClientRect(), b = document.querySelector('#upnext .qrcorner').getBoundingClientRect();
          return [a.right, b.left, a.bottom, b.top].map(Math.round); }"""
        right, left, bottom, top = song.evaluate(apart)
        assert right <= left or bottom <= top, (right, left, bottom, top)          # 4:3: "Not ready?" clear of the code
    finally: song.close()


def test_the_desk_shows_a_pause_the_next_singer_and_one_thing_to_press(browser, stage):
    web, _, public = stage
    tv, head = web.test_client(), {"X-Player": "tv-1"}
    tv.get("/api/state", headers=head); web.config["settings"]["upnext_seconds"] = 15
    for name, device in (("Anna", "d1"), ("Ben", "d2"), ("Cara", "d3")):
        tv.post("/api/queue", json={"name": name, "device": device, "song_id": "test-track"})
    staff = browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce"); errors = []
    staff.on("pageerror", lambda e: errors.append(str(e)))
    try:
        staff.goto(public + "/admin?lang=en"); staff.locator("#pin").fill("999999"); staff.keyboard.press("Enter")
        anna = tv.post("/api/next", json={}, headers=head).json["entry"]
        wait_js(staff, "state?.now_playing?.phase === 'callup'")
        assert staff.locator("#defer").evaluate("b => b.classList.contains('main')")   # at the call-up: is she here?
        tv.get("/api/state", headers={**head, "X-Playhead": f"0.5 {anna['id']}"})
        wait_js(staff, "state.now_playing.phase === 'singing'")
        assert not staff.locator("#pause").evaluate("b => b.classList.contains('main')") and not staff.locator("#defer").evaluate("b => b.classList.contains('main')")  # singing: nothing shouts
        assert staff.locator("#skip").evaluate("b => b.classList.contains('quiet')")    # skipping is never the loudest
        first, second = staff.evaluate("[...document.querySelectorAll('#queue li')].slice(0, 2).map(li => getComputedStyle(li).boxShadow)")
        assert first != second                                                          # Ben, on deck, stands out
        staff.get_by_role("button", name="Pause").click()
        wait_js(staff, "state.paused === true")
        assert staff.locator("#pausedNote").inner_text().startswith("Paused since")     # a forgotten pause is a silent room
        assert staff.locator("#pause").inner_text() == "Resume" and staff.locator("#pause").evaluate("b => b.classList.contains('main')")
        assert "Paused" in staff.locator("#chips").inner_text()                         # in the bar too, from any tab
        staff.get_by_role("button", name="Resume").click()
        wait_js(staff, "state.paused === false")
        assert staff.locator("#pausedNote").is_hidden()
        staff.locator("#queue .more").last.click(); staff.get_by_role("button", name="Move up").click()
        staff.get_by_text("Cara moved.").wait_for()
        assert staff.locator("#undo").evaluate("u => !!u.closest('.col.order')")           # the Undo bar in the line, not over it
        staff.route("**/api/state*", lambda r: r.abort())
        wait_js(staff, "document.body.classList.contains('offline')", 15000)
        assert "PC not answering" in staff.locator("#chips").inner_text() and "TV on" not in staff.locator("#chips").inner_text()
        assert not errors
    finally: staff.close()


def test_the_desk_says_where_a_new_singer_landed_and_keeps_the_line_in_sight_on_a_phone(browser, stage):
    web, _, public = stage
    for name, device in (("Anna", "d1"), ("Ben", "d2")):
        web.test_client().post("/api/queue", json={"name": name, "device": device, "song_id": "test-track"})
    staff = browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce")
    try:
        staff.goto(public + "/admin?lang=en"); staff.locator("#pin").fill("999999"); staff.keyboard.press("Enter")
        wait_js(staff, "state !== null")
        staff.get_by_role("button", name="Add a singer").click()
        staff.locator("#addName").fill("Dora"); staff.locator("#addSearch").fill("track")
        staff.locator("#addResults input").first.wait_for(); staff.locator("#addGo").click()
        staff.get_by_text("Dora is number 3 in the line.").wait_for()                     # where she landed, for her answer
    finally: staff.close()
    phone = browser.new_page(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
    try:
        phone.goto(public + "/admin?lang=en"); phone.locator("#pin").fill("999999"); phone.keyboard.press("Enter")
        wait_js(phone, "state !== null")
        assert phone.evaluate("document.getElementById('soundBox').open") is False        # sound and lyrics folded away
        assert phone.locator("#nextTitle").bounding_box()["y"] < 844                     # the line starts on the first screen
    finally: phone.close()


def test_staff_errors_sit_by_their_cause_and_good_night_waits_for_an_empty_line(browser, stage, monkeypatch):
    web, _, public = stage
    monkeypatch.setattr(app, "CAN_SWITCH_OFF", True)                               # as on the venue's Windows PC
    party = web.config["party"]
    web.test_client().post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "test-track"})
    web.test_client().post("/api/admin/add", json={"name": "Dora", "song_id": "test-track"}, headers={"X-Pin": "999999"})
    staff = browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce"); errors = []
    staff.on("pageerror", lambda e: errors.append(str(e)))
    try:
        staff.goto(public + "/admin?lang=en")
        assert staff.evaluate("document.getElementById('pinMsg').previousElementSibling.id") == "pinForm"  # the message by the field
        staff.locator("#pin").fill("999999"); staff.keyboard.press("Enter")
        wait_js(staff, "state?.queue?.length === 2")
        staff.get_by_role("button", name="Add a singer").click(); staff.locator("#addGo").click()
        assert staff.locator("#addNameError").inner_text() and staff.locator("#addName").get_attribute("aria-invalid") == "true"
        staff.locator("#addName").fill("Eve"); staff.locator("#addSearch").fill("zzqx")
        staff.locator("#addFurther").wait_for()
        assert staff.locator("#addResults input").count() == 0                    # a typo is never added by Enter alone
        staff.locator("#addSearch").press("Escape")
        assert not staff.locator("#addDialog").evaluate("d => d.open")              # one Esc leaves
        assert staff.locator("#nightHours").is_hidden() and "Once the line is empty" in staff.locator("#nightNote").inner_text()
        dora = staff.get_by_role("button", name="Actions for Dora"); dora.click()
        assert staff.get_by_role("button", name="Block this phone tonight").count() == 0  # added here: there is no phone
        staff.keyboard.press("Escape")
        staff.route("**/api/admin/move", lambda r: r.fulfill(status=404, content_type="application/json", body='{"error": "not_found"}'))
        dora.click(); staff.get_by_role("button", name="Move up").click()
        staff.get_by_text("That singer is no longer in the line").wait_for()     # not "check the connection"
        with web.config["lock"]: party.queue.clear(); party.save()
        wait_js(staff, "state.queue.length === 0")
        lines = "(() => { const r = document.createRange(); r.selectNodeContents(document.querySelector('#queue li.empty')); return r.getClientRects().length; })()"
        assert staff.evaluate(lines) == 1                                         # "Nobody is waiting." on one line, not a word a line
        wait_js(staff, "document.querySelectorAll('#nightHours button:not([hidden])').length === 1")
        assert staff.locator("#nightHours button:not([hidden])").inner_text() == "Switch this PC off"  # no song maker: no hours to promise
        with web.config["lock"]: party.can_make = True
        wait_js(staff, "document.querySelectorAll('#nightHours button:not([hidden])').length === 3")
        assert staff.locator("#nightHours button").all_inner_texts() == ["1 h", "2 h", "4 h"]
        with web.config["lock"]: party.can_make = False
        wait_js(staff, "state.can_make === false"); staff.get_by_role("tab", name="Songs").click()
        staff.wait_for_timeout(500)
        assert staff.get_by_role("button", name="Re-time").count() == 0 and not errors
    finally: staff.close()


def test_the_venue_keeps_its_look_around_the_song_and_the_song_has_its_own(browser, stage):
    web, local, _ = stage
    settings = web.config["settings"]
    settings.update(look="stage", accent="#FF5A36", upnext_seconds=2, display={"theme": "neon80s", "motion": "still"})  # staff chose one song theme
    tv = browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce"); errors = []
    tv.on("pageerror", lambda e: errors.append(str(e)))
    venue = "LOOK_THEMES.stage.includes(themeName)"
    accent = "id => getComputedStyle(document.getElementById(id)).getPropertyValue('--accent').trim()"
    font = "sel => getComputedStyle(document.querySelector(sel)).fontFamily"
    try:
        tv.goto(local + "/tv")
        wait_js(tv, f"scene === 'lobby' && state !== null && {venue}")             # the lobby: one of the venue look's backdrops
        assert tv.evaluate(accent, "lobby") == "#FF5A36"
        web.test_client().post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "test-track"})
        wait_js(tv, "scene === 'upnext'")
        assert tv.evaluate(venue) and tv.evaluate(accent, "upnext") == "#FF5A36"   # the call-up is the venue's too
        wait_js(tv, "scene === 'singing' && themeName === 'neon80s'")
        assert tv.evaluate(accent, "singing") == "#3FF0FF"                          # the song scene in its theme's colours
        assert "Orbitron" in tv.evaluate(font, "#title .t")
        assert tv.evaluate(accent, "lobby") == "#FF5A36" and "Orbitron" not in tv.evaluate(font, "#lobby h1")
        wait_js(tv, "scene === 'applause'")
        wait_js(tv, venue)                                                          # and back to the venue for the applause
        assert tv.evaluate(accent, "applause") == "#FF5A36" and not errors
    finally: tv.close()


def test_staff_can_keep_one_backdrop_and_a_look_for_good(browser, stage):
    web, local, public = stage
    settings = web.config["settings"]
    settings.update(look="pub", upnext_seconds=1, display={"theme": "auto", "motion": "still", "variety": "song"})
    tv = browser.new_page(reduced_motion="reduce"); p = browser.new_page(viewport={"width": 1366, "height": 768}); errors = []
    for page in (tv, p): page.on("pageerror", lambda e: errors.append(str(e)))
    try:
        tv.goto(local + "/tv"); wait_js(tv, "state !== null && LOOK_THEMES.pub.includes(themeName)")
        p.goto(public + "/admin#setup"); p.fill("#pin", "999999"); p.press("#pin", "Enter"); p.click("#tab-setup")
        assert not p.locator("#tonightKeep").is_visible()
        p.select_option("#tonightLook", "neon"); p.check("#oneBackdrop")
        wait_js(tv, "themeName === 'tubes'")                                        # the one the staff page shows
        seen = tv.evaluate("() => { window.seen = []; const start = THEMES.tubes.start; for (const n in THEMES) { const s = THEMES[n].start; THEMES[n].start = (...a) => { seen.push(n); return s(...a); }; } for (let i = 0; i < 20; i++) cycleLobbyTheme(); return seen; }")
        web.test_client().post("/api/queue", json={"name": "Anna", "device": "d1", "song_id": "test-track"})
        wait_js(tv, "scene === 'singing'"); wait_js(tv, "scene === 'lobby'", 40000)
        assert seen == [] == tv.evaluate("seen") and tv.evaluate("themeName") == "tubes"  # not even started again
        p.click("#tonightKeep"); wait_js(p, "state.look.look === 'neon' && !state.look.night && $('tonightKeep').hidden")
        assert settings["look"] == "neon" and settings["nights"] == [] and not errors
    finally: tv.close(); p.close()


def test_the_join_code_is_big_when_nobody_sings_and_staff_can_put_it_up(browser, stage):
    web, local, _ = stage
    settings = web.config["settings"]
    settings["interlude_seconds"] = 2
    vh = lambda page, sel: page.evaluate(f"Math.round(document.querySelector('{sel}').getBoundingClientRect().width / innerHeight * 100)")
    song = browser.new_page(viewport={"width": 1920, "height": 1080}, reduced_motion="reduce")
    try:
        song.goto(local + "/tv?demo=cover&t=5")                                   # a line is being sung: the corner card
        wait_js(song, "document.querySelector('#barQr svg') !== null")
        size = "q => { const c = qrcode(0, 'M'); c.addData(q.dataset.text); c.make(); return [c.getModuleCount(), q.querySelector('svg').viewBox.baseVal.width]; }"
        modules, width = song.locator("#barQr").evaluate(size)
        assert width == modules + 8                                                 # a quiet zone of four modules each side
        assert "Scan to sing" in song.locator("#joinCard").inner_text()
        song.wait_for_timeout(600); assert 17 <= vh(song, "#barQr") <= 19
        assert song.locator("#barNext").text_content() == "Next: Ben"               # the demo's bar stays the demo's when the sound starts
        song.goto(local + "/tv?demo=cover&t=18")                                   # the long break: nothing to read, a bigger code
        wait_js(song, "document.getElementById('joinCard').classList.contains('big')")
        song.wait_for_timeout(600); assert 29 <= vh(song, "#barQr") <= 31
    finally: song.close()
    for name, device in (("Anna", "d1"), ("Ben", "d2"), ("Cara", "d3")):
        web.test_client().post("/api/queue", json={"name": name, "device": device, "song_id": "test-track"})
    tv = browser.new_page(viewport={"width": 1920, "height": 1080}, reduced_motion="reduce"); errors = []
    tv.on("pageerror", lambda e: errors.append(str(e)))
    try:
        tv.goto(local + "/tv")
        assert "Scan to sing" in tv.locator("#upnext .qrcorner").text_content()    # the call-up's code says what it is for
        wait_js(tv, "scene === 'interlude'", 20000)                                # Anna sang: the card between two songs
        assert 49 <= vh(tv, "#interQr") <= 51
        assert tv.locator("#interNext li").all_inner_texts()[:2] == ["Ben – Track", "Cara – Track"]
        wait_js(tv, "scene === 'singing'", 20000)
        web.test_client().post("/api/admin/showcode", headers={"X-Pin": "999999"})  # staff: "Show the join code"
        wait_js(tv, "document.getElementById('joinCard').classList.contains('big')")
        wait_js(tv, "scene === 'interlude'", 20000)                                # after Ben: a longer card, a bigger code
        tv.wait_for_timeout(300); assert 59 <= vh(tv, "#interQr") <= 61
        assert tv.locator("#interNext li").all_inner_texts() == ["Cara – Track"] and not errors
    finally: tv.close()


def test_a_confirmed_button_gets_its_name_back_and_an_unseen_code_press_is_not_kept(browser, stage):
    web, local, _ = stage
    tv = browser.new_page(viewport={"width": 1920, "height": 1080}, reduced_motion="reduce")
    try:
        tv.goto(local + "/tv"); wait_js(tv, "scene === 'lobby' && state !== null")
        web.test_client().post("/api/admin/showcode", headers={"X-Pin": "999999"})  # pressed while the lobby's big code is up
        wait_js(tv, "shownCode > 0")
        assert tv.evaluate("codeAsked") is False                                     # no 20 s card ten minutes later
        assert tv.evaluate("async () => { codeAsked = true; await interlude(() => true); return codeAsked; }") is False
        two = """async () => {  // two presses, 0.7 s apart: the action runs once and the button says its own name again
          const b = document.body.appendChild(document.createElement("button")); b.textContent = "Remove"; let done = 0;
          confirmTap(b, "Press again", () => done++); await new Promise(r => setTimeout(r, 700));
          confirmTap(b, "Press again", () => done++); const after = b.textContent; await new Promise(r => setTimeout(r, 1000));
          confirmTap(b, "Press again", () => done++); await new Promise(r => setTimeout(r, 2300));
          return [done, after, b.textContent, b.classList.contains("armed")];  // armed again 1.7 s ago: the first timer must not end it
        }"""
        assert tv.evaluate(two) == [1, "Remove", "Press again", True]
    finally: tv.close()


def test_staff_put_the_join_code_up_on_the_tv_with_one_press(browser, stage):
    _, _, public = stage
    staff = browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce")
    try:
        staff.goto(public + "/admin?lang=en"); staff.locator("#pin").fill("999999"); staff.keyboard.press("Enter")
        wait_js(staff, "state !== null")
        staff.get_by_role("button", name="Show the join code").click()            # one press on the desk
        wait_js(staff, "document.getElementById('showCode').textContent.startsWith('Join code big on the TV')")
    finally: staff.close()



def test_the_desk_says_what_the_room_hears_and_guards_the_line(browser, stage, monkeypatch):
    web, _, public = stage
    monkeypatch.setattr(app, "switch_off", lambda cancel=False: True)
    party = web.config["party"]
    staff = browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce"); errors = []
    staff.on("pageerror", lambda e: errors.append(str(e)))
    what = lambda: staff.locator("#what").inner_text()
    try:
        staff.goto(public + "/admin?lang=en"); staff.locator("#pin").fill("999999"); staff.keyboard.press("Enter")
        wait_js(staff, "state !== null && (state.alerts || []).some(a => a.kind === 'tv_off')")
        assert "Nothing plays until the TV page is open" in what()                # not "the TV will start the next song"
        assert staff.locator("#skip").is_hidden() and staff.locator("#soundBox").is_hidden()  # no wall of dead controls
        assert staff.locator("#stageMusic").is_visible()                         # what helps now: music between singers
        for name, device in (("Anna", "d1"), ("Ben", "d2")):
            web.test_client().post("/api/queue", json={"name": name, "device": device, "song_id": "test-track"})
        wait_js(staff, "state.queue.length === 2")
        fresh = staff.locator("#newEvent"); fresh.click()
        assert fresh.inner_text() == "Press again: clear 2 singers"              # the cost, said before the second press
        staff.wait_for_timeout(3200)
        with web.config["lock"]: party.next(); party.save()                       # on stage, and still no TV seen
        wait_js(staff, "state.now_playing?.name === 'Anna'")
        assert staff.locator("#phase").inner_text() == "Not playing: no TV" and staff.locator("#phase").get_attribute("data-state") == "bad"
        assert "main" not in staff.locator("#pause").get_attribute("class")        # the room's silence is not the loudest button
        assert staff.locator("#soundBox").evaluate("d => !d.open")                 # fine controls folded, values in the summary
        assert "100%" in staff.locator("#soundBox summary").inner_text()
        staff.get_by_role("button", name="Actions for Ben").click()
        with web.config["lock"]: party.queue = [e for e in party.queue if e["name"] != "Ben"]; party.save()
        wait_js(staff, "!document.getElementById('rowMenu').matches(':popover-open')")  # his row is gone: so is the menu
        staff.get_by_text("Ben is no longer in the line").wait_for()
        with web.config["lock"]: party.event_open = False; party.save()
        wait_js(staff, "[...document.querySelectorAll('#chips li')].some(li => li.textContent === 'Requests closed')")
        staff.evaluate("state.night = { off_in: 59 }; renderChips()")
        assert "PC off in 0:59" in staff.locator("#chips").inner_text()           # seen from every tab
        staff.route("**/api/admin/goodnight", lambda r: r.fulfill(content_type="application/json", body='{"ok": true}'))
        staff.evaluate("document.getElementById('nightCancel').click()")          # Stop: the PC stays on, and staff hear the rest
        staff.get_by_text("Requests are still closed").wait_for()
        assert not errors
    finally: staff.close()


def test_the_desk_says_why_a_change_failed_and_what_undo_will_do(browser, stage, monkeypatch):
    monkeypatch.setattr("app.offers", lambda text, songs: {})
    web, _, public = stage
    party = web.config["party"]
    staff = browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce"); errors = []
    staff.on("pageerror", lambda e: errors.append(str(e)))
    toast = lambda: staff.locator("#toast").inner_text()
    held = []
    try:
        staff.route("**/api/state", lambda r: held.append(r))                   # the list of songs answers before the state
        staff.goto(public + "/admin?lang=en#songs"); staff.locator("#pin").fill("999999"); staff.keyboard.press("Enter")
        wait_js(staff, "care !== null && care.songs.rows.length > 0"); staff.wait_for_timeout(300)
        assert staff.locator("#libraryList button", has_text="Re-time").count() == 0  # no song maker here: not even for a moment
        staff.unroute("**/api/state")
        for r in held:
            try: r.continue_()
            except Exception: pass                                               # the page gave up on it already
        wait_js(staff, "state !== null && state.can_make === false")
        assert staff.locator("#libraryList button", has_text="Re-time").count() == 0
        assert "quiet" in staff.locator("#wifiOpen").get_attribute("class")      # removing is quieter than saving
        assert staff.locator(".lang button[lang=de]").get_attribute("aria-label") == "DE Deutsch"
        assert staff.evaluate("WORDS.for('staff', 'de').playNext") == "Vorziehen"  # not "Als Nächstes", which says who is next
        staff.goto(public + "/admin?lang=en"); wait_js(staff, "state !== null")
        staff.route("**/api/admin/showcode", lambda r: r.fulfill(status=400, content_type="application/json", body='{"error": "odd"}'))
        staff.locator("#showCode").click()
        wait_js(staff, "document.getElementById('toast').classList.contains('show')")
        assert "connection" not in toast() and "didn't make that change" in toast()  # a refusal is not a lost connection
        staff.unroute("**/api/admin/showcode"); staff.route("**/api/admin/showcode", lambda r: r.abort())
        staff.locator("#showCode").click()
        wait_js(staff, "document.getElementById('toast').textContent.includes('connection')")
        staff.unroute("**/api/admin/showcode")
        for name, device in (("Anna", "d1"), ("Ben", "d2")):
            web.test_client().post("/api/queue", json={"name": name, "device": device, "song_id": "test-track"})
        wait_js(staff, "state.queue.length === 2")
        deck = staff.locator("#queue li").first
        assert deck.evaluate("li => getComputedStyle(li).backgroundColor") == "rgba(0, 0, 0, 0)"  # a ring, not a tint under the text
        staff.evaluate("state.queue[1].song.artist = ''; document.getElementById('queue').dataset.key = ''; renderQueue()")
        assert staff.locator("#queue li .song").nth(1).inner_text() == "Track"   # a wish with no artist: no trailing comma
        with web.config["lock"]: party.next(); party.save()
        wait_js(staff, "state.now_playing?.name === 'Anna'")
        staff.locator("#skip").click(); staff.locator("#askYes").click()
        staff.locator("#undoBtn").wait_for()
        assert staff.locator("#undoBtn").inner_text() == "Put back next"          # it does not put her back on stage
        staff.locator("#addOpen").click(); staff.locator("#addSearch").fill("zzqx nothing like it")
        staff.locator("#addName").fill("Eve"); staff.locator("#addFurther").wait_for()
        staff.locator("#addGo").click()                                          # nothing in the list: looked for elsewhere
        wait_js(staff, "document.getElementById('addError').textContent !== ''")
        assert staff.locator("#addError").inner_text() == "No karaoke version found. Check the spelling, or type the artist's name too."
        staff.keyboard.press("Escape")
        staff.route("**/api/state", lambda r: r.abort())
        wait_js(staff, "document.body.classList.contains('offline')")
        staff.locator("body").click(position={"x": 5, "y": 5}); staff.keyboard.press("n")
        assert staff.locator("#addDialog").evaluate("d => !d.open")              # a shortcut can't act while the PC is away
        assert "Can't reach the karaoke PC" in toast()
        assert not errors
    finally: staff.close()


def test_the_tv_says_what_happens_around_the_song(browser, stage):
    web, local, _ = stage
    party, settings = web.config["party"], web.config["settings"]
    settings.update(upnext_seconds=4, interlude_seconds=0)
    for name, device in (("Anna", "d1"), ("Ben", "d2")):
        web.test_client().post("/api/queue", json={"name": name, "device": device, "song_id": "test-track"})
    tv = browser.new_page(viewport={"width": 1920, "height": 1080}, reduced_motion="reduce"); errors = []
    tv.on("pageerror", lambda e: errors.append(str(e)))
    has = lambda sel, words: f"document.querySelector('{sel}').textContent.includes('{words}')"
    try:
        tv.goto(local + "/tv")
        wait_js(tv, f"scene === 'upnext' && {has('#upThen', 'then: Ben')}")       # at the call-up, who follows
        assert "conic-gradient" in tv.locator("#upCount").evaluate("c => getComputedStyle(c).backgroundImage")  # a ring that empties
        with web.config["lock"]: party.paused = True
        wait_js(tv, "!document.getElementById('upPaused').hidden")                 # staff paused: the room sees why it waits
        assert "Paused" in tv.locator("#upPaused").inner_text() and tv.locator("#vidSinger").text_content() == "Anna"
        with web.config["lock"]: party.paused = False
        wait_js(tv, f"scene === 'applause' && {has('#clapNext', 'Next: Ben with Track')}", 30000)
        wait_js(tv, "scene === 'lobby' && state.queue.length === 0 && !state.now_playing && state.event.sung === 2", 30000)
        with web.config["lock"]: party.event_open = False; party.save()
        wait_js(tv, "document.documentElement.classList.contains('closed')")
        assert "2 songs tonight. Thank you for singing, good night!" in tv.locator("#free").inner_text()  # the night is over: its count
        assert tv.locator("#lobby .join").is_hidden() and tv.locator("#lobby .lastsongs").is_hidden()  # no code, no "last songs" left
        tv.route("**/api/state", lambda r: r.abort())
        wait_js(tv, "!document.getElementById('reconnecting').hidden")            # the PC is away: never a blank lobby
        tv.unroute("**/api/state")
        wait_js(tv, "document.getElementById('reconnecting').hidden")
        assert not errors
    finally: tv.close()
    song = browser.new_page(viewport={"width": 1920, "height": 1080}, reduced_motion="reduce")
    try:
        song.goto(local + "/tv?demo=cover&t=20")                                  # a long break: when the words come back
        wait_js(song, "document.getElementById('gapLeft').textContent === '8 s'")        # seconds, said as seconds
        assert song.locator("#reconnecting").is_hidden()
        song.goto(local + "/tv?demo=cover&t=56")                                  # the song plays out: the room claps
        wait_js(song, "!document.getElementById('outro').hidden")
        assert "Give it up for" in song.locator("#outro").inner_text() and song.locator("#outro .who").inner_text() == "Anna"
        assert song.evaluate("document.elementFromPoint(innerWidth / 2, innerHeight / 2).closest('#outro') !== null")  # not under the scrim
        song.goto(local + "/tv?demo=ballad&t=56"); wait_js(song, "!document.getElementById('outro').hidden")
        assert song.locator("#lines").evaluate("n => getComputedStyle(n).visibility") == "hidden"  # the sung lines make way
    finally: song.close()


def test_the_desk_takes_a_double_click_as_one_press_and_keeps_its_errors(browser, stage):
    web, _, public = stage
    party = web.config["party"]
    for name, device in (("Anna", "d1"), ("Ben", "d2")):
        web.test_client().post("/api/queue", json={"name": name, "device": device, "song_id": "test-track"})
    staff = browser.new_page(viewport={"width": 1366, "height": 768}, reduced_motion="reduce"); errors = []
    staff.on("pageerror", lambda e: errors.append(str(e)))
    shown = "document.getElementById('toast').classList.contains('show')"
    try:
        staff.goto(public + "/admin?lang=en"); staff.locator("#pin").fill("999999"); staff.keyboard.press("Enter")
        wait_js(staff, "state !== null && state.queue.length === 2")
        fresh = staff.locator("#newEvent")
        assert fresh.inner_text() == "Clear the line: new night"                   # what it does, before it is armed
        fresh.dblclick(); staff.wait_for_timeout(800)
        assert len(party.queue) == 2 and fresh.get_attribute("data-armed")         # a double-click is one press, not two
        staff.route("**/api/admin/showcode", lambda r: r.fulfill(status=400, content_type="application/json", body='{"error": "odd"}'))
        staff.locator("#showCode").click(); wait_js(staff, shown)
        staff.wait_for_timeout(6500); assert staff.evaluate(shown)                 # an error stays until it is closed
        staff.locator("#toast button").click(); assert not staff.evaluate(shown)
        staff.get_by_role("button", name="Actions for Anna").click()
        assert staff.get_by_role("button", name="Play next").is_disabled()         # she is next already
        staff.get_by_role("button", name="Rename").click()
        staff.locator("#rowMenuItems").get_by_role("button", name="Cancel").click()  # out of renaming without Esc
        wait_js(staff, "!document.getElementById('rowMenu').matches(':popover-open')")
        with web.config["lock"]: party.next(); party.save()
        wait_js(staff, "state.now_playing?.name === 'Anna'")
        assert fresh.is_hidden()                                                   # not while someone sings: gone, not greyed
        staff.locator("#skip").click()
        assert "They lose this turn" in staff.locator("#askText").inner_text()     # what a skip costs, and the kinder way
        assert "main" not in staff.locator("#askYes").get_attribute("class")
        staff.locator("#askNo").click()
        staff.locator("#keysHint").click(); staff.locator("#keysOn").uncheck(); staff.locator("#keysClose").click()
        staff.locator("body").click(position={"x": 5, "y": 5}); staff.keyboard.press("n")
        assert staff.locator("#addDialog").evaluate("d => !d.open")                # single keys switched off on this computer
        staff.route("**/api/state", lambda r: r.abort())
        wait_js(staff, "document.body.classList.contains('offline')")
        assert staff.locator("#alerts").is_hidden()                                # what the PC said before no longer stands
        assert not errors
    finally: staff.close()


def test_long_names_and_words_fit_the_tv(browser, stage):
    web, local, _ = stage
    web.config["settings"].update(upnext_seconds=8, interlude_seconds=0)
    long = "Bartholomew-Maximilianus"                                               # 24 characters, the longest name
    for name, device in ((long, "d1"), ("Anna", "d2")):
        web.test_client().post("/api/queue", json={"name": name, "device": device, "song_id": "test-track"})
    lines = "n => { const r = document.createRange(); r.selectNodeContents(n); return r.getClientRects().length; }"
    size = "n => Math.round(parseFloat(getComputedStyle(n).fontSize) / innerHeight * 100)"
    tv = browser.new_page(viewport={"width": 1024, "height": 768}, reduced_motion="reduce"); errors = []
    tv.on("pageerror", lambda e: errors.append(str(e)))
    try:
        tv.goto(local + "/tv")
        wait_js(tv, f"scene === 'upnext' && document.getElementById('upWho').textContent === '{long}'")
        who = tv.locator("#upWho"); tv.wait_for_timeout(300)
        assert 9 <= who.evaluate(size) < 16 and who.evaluate(lines) == 1           # smaller, on one line, never split
        assert who.evaluate("n => n.scrollWidth <= n.clientWidth")
        nxt = tv.evaluate("""() => {  // the label wraps above the name when both languages need more room
          state.next_up = {id: 'next', name: 'Maximilianus', song: {title: 'Track'}}; renderBar(); show('video');
          const label = document.querySelector('#vidNext > :first-child');
          const who = document.querySelector('#vidNext > :last-child');
          return who && [document.getElementById('vidNext').textContent, who.textContent,
            who.scrollWidth <= who.clientWidth, label.getBoundingClientRect().bottom <= who.getBoundingClientRect().top]; }""")
        assert nxt == ["Next / Als Nächstes: Maximilianus", "Maximilianus", True, True]
        made = tv.evaluate("state.queue[0].status = 'making'; lineup(1)[0].textContent")
        assert "being made" in made and "⏳" not in made                           # in words, not a sign to decode
        assert not errors
    finally: tv.close()
    song = browser.new_page(viewport={"width": 1024, "height": 768}, reduced_motion="reduce")
    try:
        song.goto(local + "/tv?demo=cover&t=5"); wait_js(song, "document.querySelector('#lines .line .w') !== null")
        assert "balance" in song.evaluate("(s => s.textWrapStyle || s.textWrap)(getComputedStyle(document.querySelector('#lines .line')))")
        song.evaluate(f"document.getElementById('barSinger').textContent = '{long}'; document.getElementById('barNext').textContent = 'Next: {long}'")
        bar = song.locator(".bottom")
        assert bar.evaluate("b => b.scrollWidth <= b.clientWidth")                 # the bar keeps its shape
        assert song.locator("#barSinger").evaluate("n => getComputedStyle(n).textOverflow") == "ellipsis"
    finally: song.close()


def test_staff_pick_who_dances_and_in_which_place(dance_floor, stage, browser):
    web, tv, dance = dance_floor
    p = browser.new_page(viewport={"width": 1366, "height": 768}); errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    who = lambda: tv.evaluate("stage.who()")  # the middle, left, right
    try:
        dance(); wait_js(tv, "!!filler?.steps"); tv.evaluate("filler.sources.forEach(s => { s.loop = true; })"); before = who()  # a slow computer needs longer than the song lasts
        p.goto(stage[1] + "/admin"); p.fill("#pin", "999999"); p.press("#pin", "Enter"); p.click("#crewOpen")
        assert p.locator("#crewPlaces .dancer").count() == 3 and p.locator("#crewCast .dancer").count() == 38  # everybody, and a surprise
        assert p.evaluate("(r => r.top >= 0 && r.bottom <= innerHeight)($('crewClose').getBoundingClientRect())")  # the way out needs no scrolling
        p.click("#crewPlaces .dancer:has-text('Left')"); p.click("#crewCast .dancer:has-text('Pineapple')")
        wait_js(p, "state.rules.dancers[0] === 'pineapple'"); assert "Pineapple" in p.locator("#crewPlaces .dancer").first.inner_text()
        wait_js(tv, "stage.who()[1] === 'pineapple'"); now = who()  # at once, also in the middle of a dance
        assert "pineapple" in before or (now[0], now[2]) == (before[0], before[2])  # nobody else had to leave
        assert tv.evaluate("stage.team().map(d => Math.sign(d.root.position.x))") == [0, -1, 1]
        p.click("#crewPlaces .dancer:has-text('Middle')"); p.click("#crewCast .dancer:has-text('Pineapple')")
        wait_js(tv, "stage.who().filter(n => n === 'pineapple').length === 2")  # twins
        web.config["settings"]["dancers"] = ["", "", ""]; wait_js(p, "state.rules.dancers.join('') === ''")
        web.config["settings"]["dancers"] = ["nobody", "", ""]; wait_js(tv, "asked === 'nobody,,' && stage.who().every(Boolean)")  # a name this version doesn't know
        assert not errors
    finally: p.close()


def test_every_dancer_can_be_picked(dance_floor):
    """The setting, the stage, the pictures and the names in every language know the same dancers."""
    from config import DANCERS
    _, p, _ = dance_floor
    on_stage = p.evaluate("(async () => [...(await import('/static/dancers.js')).PEOPLE, ...(await import('/static/characters/cast.js')).CHARACTERS])()")
    assert sorted(on_stage) == sorted(DANCERS) == sorted(f.stem for f in Path("static/dancers/cast").glob("*.webp"))
    assert p.evaluate("Object.values(WORDS.staff).map(w => Object.keys(w.dancers))") == [list(DANCERS)] * 4
