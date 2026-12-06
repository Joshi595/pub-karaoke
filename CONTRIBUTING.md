# Contributing

Thanks for helping. Pub Karaoke runs real nights in real venues, with strangers' phones on the network and nobody
at the PC, so every change has to keep a night going. This page is what you need to know before you send one.

By taking part you agree to the [code of conduct](CODE_OF_CONDUCT.md). Security problems go through private
reporting, never a public issue: see [SECURITY.md](SECURITY.md).

## Set up

You need Python 3.11, 3.12 or 3.13 (3.12 is best) and Git. Node.js is needed for the script check below.

- **Windows:** double-click `setup.bat`, or run `setup.bat /nomaker` to skip the song maker.
- **macOS and Linux:** `./setup.sh`, or `./setup.sh --no-maker` to skip the song maker.

Both make `.venv` for the live app. The song maker (`.venv-maker`, about 5 GB) is only needed if you work on
`make_songs.py`.

To look at the pages, start a demo venue. It runs in a temp folder with three made-up songs, no song maker and no
internet, and prints the addresses:

```
.venv/bin/python tests/demo_venue.py --preset busy      # on Windows: .venv\Scripts\python
```

Presets: `empty`, `busy`, `closed`, `paused`, `failed-song`, `long-names`, `making`. Add `--look neon` for another
look. Don't run the app in a folder that holds a real venue's `settings.json`, queue or songs.

## Run the checks

The commands below use `python` for the one in `.venv` (`.venv/bin/python`, or `.venv\Scripts\python` on Windows).

```
python -m pip install -r requirements-test.txt
python -m pytest -q --ignore=tests/test_browser.py     # the unit tests: no graphics card, songs or network
python -m playwright install chromium                  # once, for the browser tests
python -m pytest -q                                    # everything, the browser tests too
```

The browser tests play synthetic audio and run axe-core accessibility checks on every page.

Lint:

```
pipx run ruff==0.17.6 check .                          # ruff check . with CI's version; settings in pyproject.toml
for f in static/*.js; do node --check "$f"; done      # node --check on every page script
```

In PowerShell, the script check is `Get-ChildItem static\*.js | ForEach-Object { node --check $_.FullName }`.

CI also runs ShellCheck on the shell scripts and PSScriptAnalyzer on the PowerShell ones, plus the tests on Windows,
macOS and Linux and the security scans listed in [SECURITY.md](SECURITY.md).

## House rules

- **A test that fails before the change.** Every fix and every feature comes with a test that fails without it and
  passes with it. Server and setup behaviour go in `tests/test_app.py` or `tests/test_reliability.py`, page
  behaviour in `tests/test_browser.py`.
- **Nothing venue-specific.** No real venue's name, logo, Wi-Fi, dates or song picks in code, defaults, tests or
  docs. A venue's own choices live in its `settings.json`, which is never committed. Code ships general options.
- **Classic scripts, one global scope.** The pages load plain `<script>` files, with no modules and no build step.
  The scripts on one page share one global scope: a second `const $` or `let state` in another file is a syntax
  error that stops the whole page, and `node --check` on one file can't see it. A new file shared between pages
  (like `static/look.js`) adds one global name only. Don't switch to modules: the browser tests read top-level names.
- **No inline code or styles.** No `<script>` or `<style>` blocks, `style=` or `on…=` attributes in the pages: the
  content security policy blocks them. Code goes in `static/*.js`, styles in `static/*.css`. Setting a style from a
  script is fine.
- **Phone code uses `timeout()`** from `static/look.js` for request timeouts, not `AbortSignal.timeout` (older
  iPhones lack it). Don't use `Object.hasOwn` in phone code either.
- **Lists kept by hand.** When you add a page, a route or a module, update these too:
  - a page: the page routes in `app.py` (next to `send_from_directory(static, ...)`) and the stub pages in the
    `client` fixture of `tests/test_app.py`;
  - a page or route that only the PC may use: the public-listener rules in `ingress_policy()` in `app.py`, and
    `test_public_listener_cannot_become_local` in `tests/test_reliability.py`;
  - a Python module: `FILES` in `windows/package.py` (or venues that update lose it) and the Bandit list in
    `.github/workflows/security.yml`.
- **Plain words.** Staff, guests and the people who set it up read the pages and the docs. Short sentences, no
  jargon.

## Pull requests

- One change per pull request. The template asks what changes for venues, which test failed before, and which
  checks you ran.
- Changes to a page come with a screenshot, from the demo venue, at phone width and on a laptop screen.
- Something venues will notice gets a line in [CHANGELOG.md](CHANGELOG.md), under the version not released yet.

Your contribution is published under the [MIT license](LICENSE), like the rest of the project.
