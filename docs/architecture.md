# How Pub Karaoke is built

For contributors. The README says what the app does; this says where each part lives and the few rules that keep a
night running.

## The parts

```mermaid
flowchart LR
  phones["Guests' phones (/)"] --> public["Guests' listener (port 5001)"]
  staff["Staff page (/admin)"] --> public
  board["Second TV (/board)"] --> public
  stage["Singer's screen (/stage)"] --> public
  tv["TV (/tv)"] --> local["PC-only listener (127.0.0.1:5000)"]
  public --> app["app.py: routes"]
  local --> app
  app --> party["party.py: tonight's queue"]
  app --> config["config.py: settings"]
  app --> catalog["catalog.py: search"]
  app --> finder["finder.py: songs not in the list"]
  app -- "one song at a time" --> maker["make_songs.py (own process)"]
  app --> library[("library/: made songs")]
```

| File | What it holds |
|---|---|
| `app.py` | `create_app(root)`: every route, the PIN and staff tokens, the TV's heartbeat, the song maker's queue, music between singers and which of it is a dance (`dance-songs.txt`), Good night, the internet link and the backups. |
| `party.py` | `Party`: tonight's line. `queue` is in order of asking, as staff have left it; `upcoming()` is the order of singing (nobody twice in a row while someone else waits, those who are away left out). Undo, notes for phones, the night's record. Saved to `state.json` after every change. |
| `config.py` | `DEFAULT_SETTINGS`, `EDITABLE` (every setting staff may change, each with the check its value must pass), `merge_settings`, and `write_json`, which never leaves half a file. |
| `catalog.py` | The song list guests search: the starter list or KaraFun's CSV. |
| `finder.py` | Songs that aren't in the list: what YouTube and LRCLIB have for what was typed, by name, for the guest to pick (`/api/find`). A phone can only pick a video that was offered for its words. A fallback video nobody looked at must be named like the song. |
| `make_songs.py` | The song maker, run as its own process: lyrics, recording, vocals out, word timing, cover. |
| `operations.py` | Backups, restore, process helpers shared by the app and the setup scripts. |
| `tv_link.py` | The SSH link a TV laptop uses to reach the PC-only listener. |
| `run_karaoke.py` | Starts both listeners with waitress, and the restore command. |

## The pages

Plain HTML, CSS and classic scripts: no build step, no framework, and a strict content policy (no inline script or
style). Every page loads `tokens.css` (sizes), `looks.css` (the five looks' colours), `words.js` (every word in four
languages) and `look.js` (the venue's look, tonight's voice, `timeout()`), then its own files.

| Page | Files | Notes |
|---|---|---|
| Guests `/` | `guest.*` | Polls `/api/state` every few seconds; a phone is known by a server-issued guest ticket. |
| Staff `/admin` | `admin.*` | The laptop desk: Tonight, Songs and Setup tabs. Every action sends the staff token. |
| TV `/tv` | `tv.*`, `backdrop.js`, `themes.js`, `dance.js` | Runs the queue: asks `/api/next`, plays the two stems through Web Audio, reports `/api/done`. Backdrops are WebGL shaders (`backdrop.js` is the engine, `themes.js` the scenes). `dance.js` is the dance-along: it finds a song's beats, plans moves and freezes from its words, and draws the dancer on a 2D canvas, all as a function of the song's time. |
| Board `/board` | `tv.*` | The TV page that never unlocks: line-up, who sings, the join code. No sound, never runs the queue. |
| Singer's screen `/stage` | `stage.*` | Follows the TV's playhead from `/api/state` and the song's words from `/api/lyrics`. |
| Preview `/preview` | `tv.*` | The TV's demo song in a look, for staff on a phone. |
| Print `/print` | `print.*` | Table cards, the staff sheet and the code poster. |

Classic scripts share one global scope: a second top-level `const $` or `let state` in a file loaded by the same page
is a syntax error that stops the page, and `node --check` on one file cannot see it. A shared file exposes one name.

## Two listeners

The guests' listener (5001) is the only one a phone, the tunnel or a reverse proxy may reach. `ingress_policy()`
refuses the TV page, the TV's controls, the print pages and library files there. The PC-only listener (5000)
answers only `localhost` or an IP address. The TV must run there: only the PC itself may call `/api/next` and
`/api/done`. See SECURITY.md.

## Threads and the lock

One `RLock` (`lock` in `create_app`) guards the queue and the settings. Staff routes run under it (the `admin`
wrapper takes it), so a staff route must never touch the network or walk the disk: the TV's once-a-second poll would
wait behind it. Slow work runs in its own thread and takes the lock only to write its result: measuring the disk,
reloading the library (`refresh_library`), looking up karaoke videos, backups, and the maker loop, which hands one
song at a time to `make_songs.py` and reads its progress lines.

## Rules that are easy to break

- A number sent to a page goes through a check (`number(lo, hi)` in `config.py`): a bare `NaN` breaks every page's
  JSON.
- A new page or route goes in: the page routes in `app.py`, `ingress_policy()` if only the PC may use it, the stub
  pages in the `client` fixture of `tests/test_app.py`, the axe list in `tests/test_browser.py`. A new Python file
  goes in `FILES` in `windows/package.py` and the Bandit list in `.github/workflows/security.yml`.
- The updater copies files and never deletes: a removed file stays on venues' PCs, so nothing may still load it.
- Words go in `words.js` in all four languages; a test checks every language has every word.
- Colours come from the look's roles and sizes from `tokens.css` (DESIGN.md); a test refuses raw colours in the
  guest and staff styles.
- Tests replace the shutdown command (`switch_off`); nothing a test or the demo venue runs may switch the PC off.

## Trying it

`python tests/demo_venue.py --preset busy` starts the app in a temp folder with three made songs and prints the
addresses. Presets: `empty`, `busy`, `closed`, `paused`, `failed-song`, `long-names`, `making`.
