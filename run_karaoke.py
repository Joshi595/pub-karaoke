"""Supervised local server. No cloud server or paid domain is required."""
import argparse
from contextlib import nullcontext
import atexit
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

from operations import backup, restore, stop_process, process_options, maker_lock


def prepare(root):
    from app import ensure_settings, write_json
    path = ensure_settings(root)
    settings = json.loads(path.read_text(encoding="utf-8-sig"))
    if str(settings.get("pin", "1234")) == "1234" or len(str(settings.get("pin", "")).strip()) < 4:  # default or blank
        backup(root)  # keep the previous configuration private and recoverable
        settings["pin"] = f"{secrets.randbelow(1_000_000):06d}"
        if not write_json(path, settings, indent=1):
            raise OSError("Could not rotate the default staff PIN")
        print("Default staff PIN replaced. Read the new PIN in settings.json on this PC.", flush=True)


def ports(settings):
    """The TV's and the guests' ports from settings.json, checked: a typo there stops with a message, not a crash."""
    out = []
    for key, default in (("port", 5000), ("guest_port", 5001)):
        v = settings.get(key, default)
        if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= 65535:
            raise SystemExit(f"'{key}' in settings.json must be a whole number from 1 to 65535 (without quotes), not {v!r}")
        out.append(v)
    if out[0] == out[1]:
        raise SystemExit("'port' and 'guest_port' in settings.json must be different numbers")
    return tuple(out)


def serve(root):
    from waitress import create_server
    from app import create_app, PublicIngress, bind_exclusive
    prepare(root)
    settings = json.loads((root / "settings.json").read_text(encoding="utf-8-sig"))
    local_port, guest_port = ports(settings)
    sockets, servers = [], []
    application = None
    try:
        sockets.append(bind_exclusive(local_port, "127.0.0.1"))
        sockets.append(bind_exclusive(guest_port, "0.0.0.0"))  # venue Wi-Fi guest ingress only  # nosec B104
        application = create_app(root)
        for wsgi, sock in ((application, sockets[0]), (PublicIngress(application), sockets[1])):
            # bodies over 1.1 MB (the logo, at most 1 MB, is the largest) are refused before waitress buffers them to disk
            servers.append(create_server(wsgi, sockets=[sock], threads=16, connection_limit=500,
                                         channel_timeout=30, ident="", max_request_body_size=1_100_000))
        def cleanup():
            application.config["shutdown"]()
            for server in servers:
                server.close()
        atexit.register(cleanup)
        def quit_signal(*_):
            raise KeyboardInterrupt
        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, quit_signal)
        threading.Thread(target=servers[1].run, daemon=True).start()
        application.config["start_tunnel"]()
        application.config["start_maintenance"]()
        print(f"TV: http://localhost:{local_port}/tv; guest interface: port {guest_port}", flush=True)
        link = nullcontext(lambda: None)
        if (root / ".pub-tv" / "host_key").is_file():
            from tv_link import running_link
            link = running_link(root, local_port)
        with link as alive:
            application.config["tv_link"] = alive  # staff health: is the laptop at the TV still able to link?
            servers[0].run()
    except KeyboardInterrupt:
        pass
    finally:
        if application:
            application.config["shutdown"]()
        for server in servers:
            server.close()
        for sock in sockets:
            sock.close()


def ready(url, timeout=2):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:  # local health endpoint only  # nosec B310
            return r.status == 200 and json.load(r).get("ok") is True
    except (OSError, ValueError):
        return False


def supervise(root):
    with maker_lock(root / "logs", "supervisor.lock"):
        return _supervise(root)


def _supervise(root):
    """Restart a crashed/unresponsive server. The TV is a separate kiosk process following the same queue."""
    logs = root / "logs"; logs.mkdir(exist_ok=True)
    logger = logging.getLogger("karaoke-supervisor"); logger.setLevel(logging.INFO)
    handler = RotatingFileHandler(logs / "supervisor.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s")); logger.addHandler(handler)
    prepare(root)
    settings = json.loads((root / "settings.json").read_text(encoding="utf-8-sig"))
    port, guest_port = ports(settings)
    # Refuse a duplicate supervisor before launching anything.
    from app import bind_exclusive
    guard = bind_exclusive(port, "127.0.0.1"); guard.close()
    child = None
    def exit_signal(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, exit_signal)
    try:
        while True:
            # Rotate before opening the next child log; cap each run's log via a drain thread.
            child = subprocess.Popen([sys.executable, "-u", str(root / "app.py")], cwd=root,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                     encoding="utf-8", errors="replace", **process_options())
            def drain(pipe):
                for line in pipe:
                    logger.info(line.rstrip())
            threading.Thread(target=drain, args=(child.stdout,), daemon=True).start()
            started, failures = time.monotonic(), 0
            logger.info("Server started")
            while child.poll() is None:
                time.sleep(5)
                if time.monotonic() - started < 60:
                    continue
                healthy = (ready(f"http://127.0.0.1:{port}/api/health")
                           and ready(f"http://127.0.0.1:{guest_port}/api/health"))
                failures = 0 if healthy else failures + 1
                if failures >= 6:
                    logger.error("Health check failed for 30 seconds; restarting server")
                    stop_process(child); break
            logger.warning("Server stopped; restarting in 5 seconds")
            time.sleep(5)
    except KeyboardInterrupt:
        pass
    finally:
        stop_process(child); handler.close()


def tv_screen(screens, before, home, on):
    """Which screen the TV window belongs on, and whether to put it there now. screens: {name: (left, top, right,
    bottom, is it the main one)}, now and `before`; home: the answer so far; on: the screen the window is on.
    It is put there at the start and whenever a screen comes or goes (a loose HDMI plug): on the screen it had, else on
    the first that isn't the main one. In between it stays where staff drag it."""
    if screens == before:
        return (on if home in screens else home), False
    others = [name for name, (*_, main) in screens.items() if not main]
    if home not in screens and others:
        home = others[0]
    return home, home in others


def keep_on_tv(child):
    """Windows: until the browser closes, what staff do on the PC's own screen leaves the karaoke screen alone. On a
    second screen its window stays in front, comes back when it is minimised, and returns when the screen does."""
    import ctypes
    from ctypes import wintypes
    user, pointer = ctypes.WinDLL("user32"), ctypes.c_void_p
    user.SetThreadDpiAwarenessContext.argtypes = [pointer]
    user.SetThreadDpiAwarenessContext(-4)  # real pixels, whatever the scale of each screen
    for call, kinds in ((user.SetWindowPos, [pointer, pointer, *[ctypes.c_int] * 4, wintypes.UINT]), (user.ShowWindow, [pointer, ctypes.c_int]),
                        (user.GetWindowLongW, [pointer, ctypes.c_int]), (user.GetWindowRect, [pointer, pointer]), (user.GetWindow, [pointer, wintypes.UINT]),
                        (user.IsIconic, [pointer]), (user.IsWindowVisible, [pointer]), (user.GetMonitorInfoW, [pointer, pointer]),
                        (user.MonitorFromWindow, [pointer, wintypes.DWORD]), (user.GetWindowThreadProcessId, [pointer, pointer])):
        call.argtypes = kinds
    user.GetWindow.restype = user.MonitorFromWindow.restype = pointer

    class Monitor(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("all", wintypes.RECT), ("work", wintypes.RECT), ("flags", wintypes.DWORD), ("name", wintypes.WCHAR * 32)]

    def monitor(handle):
        info = Monitor(ctypes.sizeof(Monitor))
        user.GetMonitorInfoW(handle, ctypes.byref(info))
        return info.name, (info.all.left, info.all.top, info.all.right, info.all.bottom, bool(info.flags & 1))

    def every(function, kinds, *args):
        found = []
        function(*args, ctypes.WINFUNCTYPE(wintypes.BOOL, *kinds)(lambda handle, *_: found.append(handle) or True), 0)
        return found

    def window():
        owner = wintypes.DWORD()
        for handle in every(user.EnumWindows, [pointer, wintypes.LPARAM]):
            user.GetWindowThreadProcessId(handle, ctypes.byref(owner))
            if owner.value == child.pid and user.IsWindowVisible(handle) and not user.GetWindow(handle, 4):  # 4: its owner, for a menu or a tip
                return handle
        return None

    FRONT, NOT_FRONT, STAY, QUIET = -1, -2, 0x0003, 0x0010  # QUIET: the keyboard stays with the window staff are using
    asked, before, home = os.environ.get("TV_X", "").strip(), None, None
    while child.poll() is None:
        tv = window()
        if tv:
            screens = dict(map(monitor, every(user.EnumDisplayMonitors, [pointer, pointer, pointer, wintypes.LPARAM], None, None)))
            if before is None and asked.lstrip("-").isdecimal():
                home = next((name for name, at in screens.items() if at[0] <= int(asked) < at[2]), None)
            away = user.IsIconic(tv)
            home, put = tv_screen(screens, before, home, home if away else monitor(user.MonitorFromWindow(tv, 2))[0])
            before, (left, top, right, bottom, main) = screens, screens.get(home, (0, 0, 0, 0, True))
            if away and not main:
                user.ShowWindow(tv, 4)  # as it was, without taking the keyboard
            if put:
                user.SetWindowPos(tv, FRONT, left, top, right - left, bottom - top, QUIET)
            at = wintypes.RECT()
            user.GetWindowRect(tv, ctypes.byref(at))
            full = abs(at.right - at.left - right + left) < 3 and abs(at.bottom - at.top - bottom + top) < 3  # not the window F11 gives
            front = full and not main  # on the main screen staff need to get at the rest of the PC
            if front != bool(user.GetWindowLongW(tv, -20) & 8):  # 8: in front of every other window
                user.SetWindowPos(tv, FRONT if front else NOT_FRONT, 0, 0, 0, 0, STAY | QUIET)
        time.sleep(1)


def kiosk(root):
    with maker_lock(root / "logs", "kiosk.lock"):
        return _kiosk(root)


def _kiosk(root):
    """Keep the dedicated TV browser open; never use or terminate the user's normal browser profile."""
    settings = json.loads((root / "settings.json").read_text(encoding="utf-8-sig"))
    url = f"http://localhost:{settings.get('port', 5000)}/tv"
    candidates = [shutil.which(n) for n in ("msedge", "google-chrome", "chromium", "chromium-browser")]
    brave = [shutil.which(n) for n in ("brave-browser", "brave")]
    if os.name == "nt":
        for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles")):
            if base:
                candidates.extend(str(Path(base) / rel) for rel in ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe"))
        brave += [Path(base) / "BraveSoftware/Brave-Browser/Application/brave.exe"
                  for base in map(os.environ.get, ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")) if base]
    elif sys.platform == "darwin":
        candidates.append("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
        brave.append("/Applications/Brave Browser.app/Contents/MacOS/Brave Browser")
    installed = lambda paths: next((str(p) for p in paths if p and Path(p).is_file()), None)
    asked = settings.get("tv_browser") == "brave"  # a venue's own choice: it blocks the ads in YouTube videos
    in_brave = asked and installed(brave)
    if asked and not in_brave:
        print("Brave isn't installed: the TV opens in another browser", flush=True)
    browser = in_brave or installed(candidates)
    if not browser:
        raise SystemExit("Install Microsoft Edge, Google Chrome or Chromium for the TV kiosk")
    profile = root / (".tv-profile-brave" if in_brave else ".tv-profile")
    if in_brave and not (profile / "Local State").exists():  # its first start shows a bar about its analytics across the top of the TV: the TV sends none
        profile.mkdir(exist_ok=True)
        (profile / "Local State").write_text(json.dumps({"brave": {"p3a": {"enabled": False, "notice_acknowledged": True}}}))
    child = None
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    try:
        while True:
            if not ready(f"http://127.0.0.1:{settings.get('port', 5000)}/api/health"):
                time.sleep(2); continue
            # full screen, but not the browser's own --kiosk: F11 must give staff a window they can drag to another screen
            # no extensions, no sync: Edge signs this profile in by itself, and an extension it brought along covered the TV
            child = subprocess.Popen([browser, f"--app={url}", "--start-fullscreen", "--no-first-run", "--autoplay-policy=no-user-gesture-required",
                                      "--disable-extensions", "--disable-sync",
                                      f"--user-data-dir={profile}", f"--window-position={os.environ.get('TV_X') or 0},0"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                     **({"start_new_session": True} if os.name != "nt" else {}))
            if os.name == "nt":
                try:
                    keep_on_tv(child)
                except OSError as error:  # the karaoke screen goes on without its guard
                    print("The TV window can't be kept in front:", error, flush=True)
            child.wait()
            time.sleep(5)
    except KeyboardInterrupt:
        pass
    finally:
        stop_process(child)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serve", action="store_true")
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--backup", action="store_true")
    parser.add_argument("--restore", type=Path)
    parser.add_argument("--library", action="store_true", help="include the incremental song backup/restore")
    parser.add_argument("--wait", action="store_true", help="wait up to 90 seconds for server readiness")
    parser.add_argument("--kiosk", action="store_true", help="keep the TV browser open after login")
    parser.add_argument("--status", action="store_true", help="exit successfully if the local server is ready")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    if args.prepare:
        prepare(root)
    elif args.backup:
        print(backup(root, include_library=args.library))
    elif args.restore:
        # Require all server listeners to be stopped before overwriting live state.
        settings = json.loads((root / "settings.json").read_text(encoding="utf-8-sig"))
        from app import bind_exclusive
        local = bind_exclusive(settings.get("port", 5000), "127.0.0.1")
        try:
            restore(root, args.restore, include_library=args.library)
        finally:
            local.close()
    elif args.status:
        settings = json.loads((root / "settings.json").read_text(encoding="utf-8-sig"))
        raise SystemExit(0 if ready(f"http://127.0.0.1:{settings.get('port', 5000)}/api/health") else 1)
    elif args.wait:
        settings = json.loads((root / "settings.json").read_text(encoding="utf-8-sig"))
        for _ in range(90):
            if ready(f"http://127.0.0.1:{settings.get('port', 5000)}/api/health"):
                return
            time.sleep(1)
        raise SystemExit("Server did not become ready; see logs/supervisor.log")
    elif args.kiosk:
        kiosk(root)
    elif args.serve:
        serve(root)
    else:
        supervise(root)


if __name__ == "__main__":
    main()
