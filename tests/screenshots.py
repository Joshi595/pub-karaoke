"""Screenshots of every page in the demo venue, for looking at a change before and after.

    python tests/screenshots.py OUT_DIR [--presets busy,empty] [--looks stage,pub] [--pages guest,admin,tv,print]

Each file is named preset-look-page-WIDTHxHEIGHT.png. Needs requirements-test.txt and `playwright install chromium`.
"""
import argparse
from pathlib import Path
import sys
import tempfile
import time

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).parent))
import demo_venue  # noqa: E402

SIZES = {"guest": [(390, 844), (768, 1024)], "admin": [(390, 844), (768, 1024), (1366, 768), (1920, 1080)],
         "tv": [(1920, 1080), (1366, 768)], "print": [(1366, 768)]}


def wait(page, expression, seconds=20):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        if page.evaluate(expression):
            return True
        page.wait_for_timeout(100)
    return False


def shoot(out, presets, looks, pages):
    out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
        for preset in presets:
            with tempfile.TemporaryDirectory(prefix="karaoke-shots-") as tmp:
                web = demo_venue.build(tmp, preset, looks[0])
                web.config["settings"]["upnext_seconds"] = 5
                local, public = demo_venue.serve(web)
                tv_url, guests = f"http://127.0.0.1:{local.server_port}", f"http://127.0.0.1:{public.server_port}"
                staff = web.test_client()
                set_look = lambda look, staff=staff: staff.post("/api/admin/settings", json={"look": look}, headers={"X-Pin": demo_venue.PIN})
                try:
                    for look in looks:
                        set_look(look)
                        for page_name in [n for n in ("guest", "admin", "print") if n in pages]:
                            for w, h in SIZES[page_name]:
                                ctx = browser.new_context(viewport={"width": w, "height": h}, reduced_motion="reduce")
                                pg = ctx.new_page()
                                url = {"guest": guests + "/?lang=en", "admin": guests + "/admin?lang=en", "print": tv_url + "/print"}[page_name]
                                pg.goto(url)
                                if page_name == "admin":
                                    pg.locator("#pin").fill(demo_venue.PIN); pg.locator("#pinForm button").click()
                                    pg.wait_for_timeout(1500)
                                else:
                                    pg.wait_for_timeout(1200)
                                pg.screenshot(path=str(out / f"{preset}-{look}-{page_name}-{w}x{h}.png"), full_page=True)
                                ctx.close()
                    if "tv" in pages:  # one TV page; the look changes under it, the way staff change it
                        (w, h), *rest = SIZES["tv"]
                        ctx = browser.new_context(viewport={"width": w, "height": h})
                        pg = ctx.new_page(); pg.goto(tv_url + "/tv")
                        if web.config["party"].now_playing:
                            wait(pg, "scene === 'singing' && songTime() > 7", 30)
                        else:
                            pg.wait_for_timeout(2500)
                        for look in looks:
                            set_look(look); pg.wait_for_timeout(1500)
                            for size in [(w, h), *rest]:
                                pg.set_viewport_size({"width": size[0], "height": size[1]}); pg.wait_for_timeout(300)
                                pg.screenshot(path=str(out / f"{preset}-{look}-tv-{size[0]}x{size[1]}.png"))
                        ctx.close()
                finally:
                    for server in (local, public):
                        server.shutdown()
                    web.config["shutdown"]()
        browser.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", type=Path)
    ap.add_argument("--presets", default="busy,empty")
    ap.add_argument("--looks", default=",".join(demo_venue.app.LOOKS))
    ap.add_argument("--pages", default="guest,admin,tv,print")
    a = ap.parse_args()
    shoot(a.out, a.presets.split(","), a.looks.split(","), a.pages.split(","))
    print(f"Screenshots in {a.out}")


if __name__ == "__main__":
    main()
