# Security

## Reporting a problem

Please report security problems privately, through
[GitHub's private vulnerability reporting](https://github.com/Joshi595/pub-karaoke/security/advisories/new),
not in a public issue. Say what an attacker could do, and how to reproduce it. You'll get an answer within a week.
Fixes go into the latest version on `main`; older versions aren't patched.

## What Pub Karaoke protects, and how

Pub Karaoke runs on one laptop at a venue. Guests' phones reach it over the venue's Wi-Fi or, with the internet
link on, over a Cloudflare quick tunnel.

Use `app.py` or `run_karaoke.py` to start the server. The deployment has two listeners: **127.0.0.1:5000** for the
local TV and private data, and **port 5001** for public/LAN guest and staff traffic. The tunnel targets 5001. The
public WSGI boundary is server-owned and cannot be changed by proxy headers. It blocks the TV page and its controls,
library downloads and the print pages, and always removes the Wi-Fi password. A reverse proxy must never target 5000.
One exception to "the library is the TV's": `GET /api/lyrics` gives any phone the words and their times of the song
on stage now (for singing along and the singer's screen), never a file, limited to 120 a minute per address. The
second-TV board, the singer's screen and the look preview (`/board`, `/stage`, `/preview`) only read.
The local listener answers only requests addressed to `localhost` or an IP address, never a website's name (DNS
rebinding).

- **Staff page:** every staff action needs the staff PIN, or the staff token a correct PIN earns. Setup creates a
  random 6-digit PIN.
  - Startup backs up and replaces an existing default PIN. The replacement is read locally from `settings.json`.
  - After a correct PIN the phone gets a random staff token for that night instead of keeping the PIN. The app keeps
    only its SHA-256 digest, in memory; it expires at the 6 am changeover (by the laptop's clock) or when the app
    restarts. A token works only the way it was issued: one issued on the Wi-Fi only from that same address (copied
    to another phone it opens nothing), one issued over the internet link only over the internet link.
  - Five wrong PINs lock that device out for a minute. An IPv6 phone's whole /64 network counts as one device.
  - 30 wrong PINs over the internet link within 10 minutes close PIN entry over the internet link; 60 from the
    venue's Wi-Fi close it on the Wi-Fi. Each closes only its own way in, for up to 10 minutes. Staff
    phones unlocked tonight and the laptop itself still get in.
  - A lockout answers `429` with `retry_after` (seconds) and `scope` (`phone`, `internet` or `wifi`), so the staff
    page can say how long it lasts and who it covers.
  - The default PIN `1234` is accepted only through the local listener (port 5000 on the laptop), never through the
    guest listener (the Wi-Fi or the internet link). A blank or shorter-than-4 PIN is refused everywhere. Both are
    replaced at startup.
  - Every staff change and every wrong PIN is logged with the address it came from.
- **The TV:** only the laptop itself can drive the TV: call the next singer, finish a song, choose the music between
  singers and call off a *Good night* shutdown (`/api/next`, `/api/done`, `/api/filler`, `/api/goodnight/cancel`). Those requests must come from the laptop's own address, carry JSON (which other websites can't send without asking), and name the laptop by address. That last check blocks DNS rebinding. Requests that arrive through the tunnel never count as the laptop. A TV on a separate laptop reaches the local TV port only through an SSH port forward whose key is limited to that port (`restrict,port-forwarding,permitopen`, a forced command, no passwords; see `install-autostart.ps1 -TvLaptopKey`), so the app's address checks are unchanged. With `Setup-Pub-PC.bat` the forward is served by the app itself (`tv_link.py`, port 5022, private networks only): no Windows login, shell or passwords; one Ed25519 key, paired by a single-use ticket that expires after 24 hours (stored only as a hash), may open a channel to the local TV port and nothing else. The laptop pins the PC's host key from the pairing file, and the PC's private host key is readable by its own account only. Only one TV screen at a time may run the queue.
- **Good night:** after closing, staff can have the laptop make songs for 1, 2 or 4 hours and then switch itself off.
  - It needs the staff PIN or token, and it is refused over the internet link: only a phone on the venue's network
    or the laptop itself can start it. It is also refused while anyone is singing or waiting.
  - On Windows the app runs `shutdown /s /t 60`, and `shutdown /a` to call it off: a key or click on the TV, *Stop*
    on the staff page, or reopening requests. Both are fixed argument lists, run without a shell; nothing from the
    request reaches them. On macOS and Linux it never switches the computer off.
- **Guests:**
  - Public queue changes require a cryptographically random server-issued guest token. Only its SHA-256 digest is
    stored in `guests.json`. The token is also the private recovery code for a new tunnel hostname; it expires
    after 30 days. It is not included in public queue state or URLs.
  - Tokens identify a browser, not a verified person. Submission/IP limits bound abuse; clearing browser storage
    can still create a new identity. Name-based singer fairness is not identity verification.
  - Expensive lookups have bounded concurrency and caching. Submission and credential recovery endpoints are rate-limited.
  - Guests can only remove their own songs.
  - Names lose control and invisible characters.
  - The queue holds at most 60 songs. Each guest ticket shares one request limit across display-name changes.
  - Request bodies over 64 KB are refused (a staff logo upload may be 1 MB), and the server drops any body over
    1.1 MB before reading it.
  - Song wishes can't carry commands to the song maker.
  - A phone can't put any YouTube video on the TV: only one the app itself found and offered for the words typed.
- **Pages:** a strict Content Security Policy lets the pages run only their own scripts (and YouTube's player on the TV), and no other site may put them in a frame. Guests' text is always inserted as text, never as HTML.
- **Secrets:** `settings.json` (PIN, Wi-Fi password) is never committed: it's in `.gitignore`. The Wi-Fi password is only sent through the local TV listener, never through the guest listener or internet link.
- **Song maker:** no shell command is ever built from a guest's text. yt-dlp is called through its Python API with a search prefix, so a wish can't turn into a command-line option. Song folders get names from a fixed alphabet (`a-z`, `0-9`, `-`), so a wish can't point outside `library/`.
  - It does fetch other code at run time: the vocal-removal models (on first use), and YouTube's player JavaScript, which yt-dlp runs under Node.js.

## Known limits

- On the venue's Wi-Fi the pages use plain `http://`, so someone listening on an open Wi-Fi can read the staff PIN when staff type it. Use a Wi-Fi with a password, or the internet link (`https://`), for the staff page.
- Over the internet link, every guest on the venue's Wi-Fi shares one public address. Five wrong PINs from one prankster lock that address out for a minute for anyone who isn't unlocked yet; staff phones unlocked earlier that night are not affected.
- A prankster with many addresses can close PIN entry for up to 10 minutes at a time: over the internet link after 30 wrong PINs, on the Wi-Fi after 60 from there. Staff phones unlocked earlier that night and the laptop itself still get in.
- A staff token issued on the Wi-Fi stops working when the phone's address changes; that phone enters the PIN again.
- Guest/staff phones now use 5001. Local 5000 is loopback-only. Keep LAN 5001 limited to private networks.
- The free internet tunnel has no availability guarantee and changes hostname on recreation. Prepared audio stays
  local. Guests must rescan after an address change and can recover tickets using their private recovery code.
- Backups contain secrets (including older PINs); logs can contain names, song requests and phones' addresses. They
  are ignored by git and must be kept private. Local backups do not protect against loss of the whole disk.

## How the code is checked

Every push is checked by:

- **Tests:** on Windows, macOS and Linux (on Linux with Python 3.11, 3.12 and 3.13), and browser tests with axe-core
  accessibility checks.
- **Lint:** ruff (Python), a syntax check of every page script, ShellCheck (the shell scripts) and PSScriptAnalyzer
  (the PowerShell installers).
- **Bandit:** Python security lint.
- **pip-audit:** known vulnerabilities in the pinned packages.
- **Dependency review:** a pull request that adds a package with a known vulnerability (moderate or worse) fails.
- **gitleaks:** secrets in the history.
- **OWASP ZAP:** a baseline scan of the running app.
- **CodeQL:** code scanning.
- **OpenSSF Scorecard:** how the repository itself is set up.

Dependabot proposes updates every week.

Releases are built by GitHub Actions only from a tag on `main` that names the app's version and passes the tests.
Each release lists the SHA-256 of its files in `SHA256SUMS.txt`, and carries signed build provenance you can check with
`gh attestation verify Setup-Pub-PC.bat -R Joshi595/pub-karaoke`.
