# Pub Karaoke

**Dedicated pub PC:** [Laptop-free setup, automatic startup, backups and rehearsal](docs/pub-pc-setup.md).
The TV and music stay local; phones can connect through the free internet link. Hosting needs no subscription,
but the free tunnel has a changing address and no uptime guarantee. Hardware, power and internet are separate.
PC too far from the TV? A laptop at the TV shows the screen and plays the sound: [two double-clicks, `Setup-Pub-PC.bat` on the PC and the file it makes on the laptop](docs/pub-pc-setup.md#tv-on-a-laptop-at-the-tv).

[![Tests](https://github.com/Joshi595/pub-karaoke/actions/workflows/tests.yml/badge.svg)](https://github.com/Joshi595/pub-karaoke/actions/workflows/tests.yml)
[![Security](https://github.com/Joshi595/pub-karaoke/actions/workflows/security.yml/badge.svg)](https://github.com/Joshi595/pub-karaoke/actions/workflows/security.yml)
[![CodeQL](https://github.com/Joshi595/pub-karaoke/actions/workflows/github-code-scanning/codeql/badge.svg)](https://github.com/Joshi595/pub-karaoke/security/code-scanning)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/Joshi595/pub-karaoke/badge)](https://scorecard.dev/viewer/?uri=github.com/Joshi595/pub-karaoke)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Free, self-hosted karaoke for bars, cafés, clubs and parties. Guests scan a QR code, pick a song on their phone and join a fair queue. The TV calls each singer up, then plays a proper karaoke screen:

- a backing track made by AI from the original recording
- lyrics that light up word by word, in time with the singing
- quiet help vocals underneath
- a look that matches the song

Nobody has to sit at the laptop.

| The TV | A guest's phone | The staff page |
|---|---|---|
| ![The TV during a song: the words light up in time, the singer and who is next at the bottom](docs/screenshots/tv.png) | ![A guest's phone with their song ticket](docs/screenshots/guest.png) | ![The staff desk on a laptop: who is on stage, the line-up and tonight's event](docs/screenshots/staff.png) |

## Features

- **Self-service queue.** Guests pick from about 90,000 songs, and the search forgives typos ("bohemain rapsody"), missing accents and word order. Whoever asks first sings first, but nobody sings twice in a row while someone else is ready. Guests can correct their display name without losing their place. Staff can put a singer on stage at once, skip, reorder and remove from their phone; a singer who isn't there is set aside and keeps their turn.
- **Songs made on demand.** A song nobody has picked before is made in 2–3 minutes (with an NVIDIA graphics card), before that guest's turn. While the laptop is idle, it makes the songs your venue is likely to want.
- **Lyrics in time.** The song maker listens to the separated vocals and times every word against the singing. Staff can move a song's lyrics earlier or later, and one sync test sets the TV's delay.
- **Applause and no silence.** When a singer finishes, an audience claps on the TV's speakers. While nobody is on stage, songs that are already made play with their words on the TV: any of them at random, but none that is in the line or was already sung that night.
- **Dance-along.** Now and then three dancers come on the TV between singers and the room copies their moves. They dance like people, because their steps come from real dancers, and other ones come with every song: people, a beer man, a monkey, ladies in dirndls, a mirror ball, a shark and some thirty more. Father Christmas joins in December. They follow the song's bars and drums, show the famous steps where a song has them (Macarena, Gangnam Style, Y.M.C.A.), act out words as they are sung and sing along. Staff pick the song, who dances and where, and stop the music when they like: *Freeze!* Once started, the dancing goes on until a singer is called; while singers wait, it is one song between two of them.
- **Your venue's look.** Five looks to choose from (stage, pub, neon, daylight, Halloween), plus your own name, logo, accent colour, icon and the song lists phones show. Special nights switch the look by date, by themselves. Each song also gets its own animated background on the TV.
- **Works on any Wi-Fi.** Phones connect straight to the laptop, or through a free internet link when the Wi-Fi keeps devices apart.
- **Offline once made.** Songs already made play without internet.
- **English, German, Spanish and French:** the venue picks which; phones offer each one and start in the phone's own language, and the TV and table cards show the first two. The Spanish and French were translated for the app: corrections from native speakers are welcome (`static/words.js`).

## How it works

```mermaid
flowchart LR
  guests["Guests' phones"] -- "pick songs" --> app["Live app (app.py)"]
  staff["Staff phone + PIN"] -- "skip, reorder, settings" --> app
  app -- "queue, lyrics, audio" --> tv["TV screen (/tv)"]
  app -- "songs to make" --> maker["Song maker (make_songs.py)"]
  maker -- "timed lyrics (LRCLIB), recording (YouTube), cover and genre (iTunes, MusicBrainz)" --> internet(("internet"))
```

There are two parts:

- **The live app** serves the guests' page at `/`, the staff page at `/admin` and the TV at `/tv`, plus a second
  TV at `/board`, a screen for the singer at `/stage` and the printables at `/print`.
- **The song maker** turns `Artist - Title` into a karaoke song:
  1. It fetches timed lyrics and downloads the song.
  2. It removes the vocals with AI.
  3. It times every word against the singing.
  4. It picks a look.

## What you need

- A laptop or PC (Windows 10/11, macOS or Linux) connected to the TV over HDMI and to the sound system.
- Disk space: about 5 GB for the song maker, plus about 10 MB per song.
- An NVIDIA graphics card (optional) makes songs in 2–3 minutes. Without one, songs are made on the processor, in about 4 to 7 minutes each.
- Internet, for new songs.

## Quick start

**Windows:**
1. [Download the code](https://github.com/Joshi595/pub-karaoke/archive/refs/heads/main.zip) and unzip it, or `git clone https://github.com/Joshi595/pub-karaoke.git`.
2. Double-click **`setup.bat`**. It installs anything missing with `winget`: Python 3.12, ffmpeg, Node.js and cloudflared. It then sets up the app, asks whether to install the song maker, puts a **Pub Karaoke** icon on the desktop, and asks whether karaoke should start by itself when the PC is switched on. Git is not needed. If Windows says it "protected your PC", choose **More info > Run anyway**.
3. Double-click **Pub Karaoke** on the desktop. The TV shows the welcome screen with the QR code.

**macOS and Linux:**
```
git clone https://github.com/Joshi595/pub-karaoke.git
cd pub-karaoke
./setup.sh      # never uses sudo: it tells you what to install, e.g. brew install ffmpeg node cloudflared
./start.sh      # opens the TV screen full-screen in Chrome or Chromium
```

**First start:** setup creates `settings.json` with a random **staff PIN**. Open that file locally in a text editor to read or change it. Staff open `/admin` using the guest/internet address and enter it there. An existing default PIN is backed up and replaced automatically on startup.

**The full song list:** at first, guests can only find the songs in `starter-songs.txt`. To let them search about 90,000 songs, download the CSV song list from [KaraFun's song list page](https://www.karafun.com/karaoke-song-list.html) and save it as `library/karafuncatalog.csv`, then restart. Download it again now and then for new songs.

## Updating

Updating keeps your `settings.json`, your songs (`library/`), logos and backups. Each version's changes, and anything
to switch on afterwards, are in [CHANGELOG.md](CHANGELOG.md).

- **A pub PC set up with `Setup-Pub-PC.bat`:** download `Setup-Pub-PC.bat` from the
  [latest release](https://github.com/Joshi595/pub-karaoke/releases/latest) and run it again. It checks the package
  and replaces the app's files.
- **Installed with `setup.bat` or `setup.sh`:** close the TV screen and the server window (with autostart, end the
  tasks **Pub Karaoke server** and **Pub Karaoke TV** in Task Scheduler), then `git pull`, or unzip the new code over
  the folder, and run the setup script again.

Pages that are open load the new version by themselves; the TV waits until no song is playing.

Songs are not part of the code. To take them from one PC to another, copy the song's folders in `library/`. To make all
songs of a list that are still missing, for example the dance songs, run
`.venv-maker\Scripts\python make_songs.py --list dance-songs.txt` in the app's folder on a day without karaoke, with the
app closed.

Claude Code or another agent on the pub PC can do all of this, the songs included:
[docs/pub-pc-update.md](docs/pub-pc-update.md).

## Uninstalling

1. Stop it: close the server window. With autostart on Windows, delete the tasks **Pub Karaoke server** and **Pub
   Karaoke TV** in Task Scheduler; on Linux run `systemctl --user disable --now pub-karaoke.service` and delete
   `~/.config/autostart/pub-karaoke.desktop`.
2. With `Setup-Pub-PC.bat`, also remove its firewall rule in an administrator PowerShell:
   `Remove-NetFirewallRule -Name PubKaraoke-In`.
3. Delete the **Pub Karaoke** desktop icon and the app's folder (`%LOCALAPPDATA%\PubKaraoke\App` with
   `Setup-Pub-PC.bat`). To come back later, keep `settings.json`, `library/` and `backups/`: put them in a new install.

## Make it yours

**Tonight's theme** is the card near the top of the staff page. It shows tonight's theme as a moving preview, and changes it for tonight only: from 6 am the everyday look is back. Tick *Use it for every song on the TV and on the guests' phones too* for one theme all night: every song on the TV gets one of that theme's scenes (instead of one matching the song), a different one each time, and guests' phones show the theme's first scene at the top, with your logo in it. The words follow the theme too, on the TV, the phones, the table cards and the staff page: on Halloween the TV says "Scan if you dare" and calls singers with "Rise up and grab the mic!"; the Pub look talks like an Irish pub ("Next round", "Sláinte! A big hand for…"). The other looks keep the usual words. The scenes of each look:

| Look | Scenes |
|---|---|
| Stage | night sky, embers, album colours |
| Pub | gold swirl with shamrocks, Celtic knot, green hills under a rainbow, harp strings |
| Neon | 80s sunset grid, disco ball |
| Daylight | candy blobs, album colours |
| Halloween | moonlit hills with pumpkins, graveyard ghosts, spider webs, witch's cauldron |

Everything else is on the staff page under **Venue look**, and saved in `settings.json`:

- **Name on the screens:** shown on the TV, the phones and the table cards.
- **Look:**
  - *Stage* (the default): velvet and a spotlight.
  - *Pub*: bottle green and brass.
  - *Neon*: a late-night sign.
  - *Daylight*: bright, for daytime.
  - *Halloween*: pumpkins, bats and a full moon. On the TV it brings its own animated backdrop for every song.
- **Special nights:** pick a date and a look, once or every year. On that date every screen (TV, phones, table cards) switches to that look by itself, from 6 am until 6 am the next morning, then goes back to your everyday look. Your accent colour is left out on those nights so it doesn't clash.
- **Accent colour:** your own colour, over any look. Text on it switches between dark and light to stay readable.
- **Icon:** one emoji, shown in browser tabs.
- **Logos:** JPG, PNG or WebP pictures up to 1 MB, shown with your name on the TV (also beside the singer's name during songs), the phones and the table cards. Each is framed like a lit sign in the look's accent colour, so any logo fits any look. A look can have logos of its own, such as Halloween versions of yours: on those nights they show instead, and with several, the TV changes to another one with each song.
- **Song lists on guests' phones:** choose from Ready now, Popular here, Top hits, Crowd favourites, Irish, German, Schlager, 80s, Rock, Country and Duets.

![A guest's phone in the four looks: stage, pub, neon and daylight](docs/screenshots/looks.png)

**`starter-songs.txt`** is the hand-picked list: one `Artist - Title` per line, under `# Crowd favourites`, `# Irish` and `# German`. It fills those three lists and gives the song maker its first batch. The Irish and German sections are examples: edit them for your venue.

**`dance-songs.txt`** is the list of songs the room can dance to: `Artist - Title | verse moves / chorus moves`, for example `ABBA - Waterloo | march drive skip / swing march claphigh waterloo=swim`. `word=move` acts out a sung word. The names of the moves are at the top of the file; without any, a song gets moves for its kind of music. A song counts once it is made, and needs a steady beat: if the TV can't follow the beat, it plays as normal music. Restart after a change.

To force a look for a song, add it after the title: `Nena - 99 Luftballons | neon80s`. The song looks are `celtic`, `neon80s`, `disco`, `rock`, `ballad`, `pop`, `halloween` and `cover` (colours from the album cover).

## Settings

`settings.json` is created on first start. Staff can change most settings on the staff page; the ones marked *file only* are edited in the file, followed by a restart.

| Setting | Meaning |
|---|---|
| `pin` | Staff PIN for `/admin`, at least 4 characters. Staff enter it once per night on each phone. *File only.* |
| `pub_name`, `look`, `accent`, `icon`, `shelves` | Your venue's name and look (see above). |
| `logos` | The logos next to `settings.json`, each for every look or for one look: `[{"file": "logo-….jpg", "look": "halloween"}]`. Added and removed on the staff page. |
| `nights` | Special nights: `[{"date": "2026-12-31", "look": "neon", "yearly": true}]`. Set on the staff page under *Venue look*. |
| `wifi_name`, `wifi_password` | Guest Wi-Fi, shown as a QR code on the TV and table cards. Set on the staff page under *Guest Wi-Fi*; the password is never sent back to a phone or over the internet link. |
| `songs_per_singer` | How many songs each guest phone may have waiting (2). |
| `upnext_seconds` | How long the "get to the mic" countdown runs (15). |
| `interlude_seconds` | The card between two songs, with the join code and who's next (10; 0 switches it off). |
| `max_wait_seconds` | Without the song maker: how long a picked song waits before playing as a YouTube karaoke video (90). |
| `ui_languages` | The pages' languages, main one first: `en`, `de`, `es`, `fr`. The TV and table cards show the first two (`["en", "de"]` after an update, `["en"]` for new installs). Set on the staff page under *Venue look*. |
| `hide_explicit`, `languages` | Hide explicit songs; only show songs in these languages (empty = all). |
| `auto_download`, `library_max_gb` | Make likely songs while idle, up to this much disk (20 GB, about 2,000 songs). |
| `idle_music`, `idle_volume`, `idle_lyrics` | Music between singers: made songs play while nobody is on stage, with their words on the TV. Chosen at random, never one that is in the line, nor one sung that night unless nothing else is left. *Next track* on the staff page skips one. On for new installs; after an update, switch it on under *Tonight's event*. |
| `gap_music` | Music between two singers: from the applause until the next song starts, a random made song plays quietly without its voice, never one that is in the line or was sung that night. It is as loud as 60% of the music between singers. On for new installs; after an update, switch it on under *Tonight's event*. |
| `video_backup` | A YouTube karaoke video instead of a song whose words are poorly timed or that isn't made yet (off). See [Songs](#songs) and [Legal](#legal) first. |
| `dance_along` | Dance-along: about every third track between singers is a song from `dance-songs.txt`, with dancers on the TV. Needs music between singers, and the TV's movement on full. A slow computer shows simpler pictures by itself; without WebGL the songs play as normal music. *Start dancing* on the staff page starts it at any time, also with this or the music between singers off, and goes on until a singer is called or staff stop it; while singers wait it is one song. On for new installs; after an update, switch it on in the box *Dance-along*. |
| `dancers` | Who dances on the left, in the middle and on the right. `["", "", ""]`: somebody new for every song. *Choose the dancers* on the staff page sets it, with pictures. |
| `applause` | An audience claps on the TV's speakers when a singer has finished (on). Switched on the staff page under *On the TV for the room*. |
| `internet_link` | Open the internet link when cloudflared is installed (on). *File only.* |
| `tv_browser` | `"brave"`: the TV opens in the Brave browser, if it is installed, which blocks the ads in YouTube videos. That is against YouTube's terms, so it is your choice. Empty (as shipped): Edge, else Chrome. A TV on its own laptop always uses Edge. *File only.* |
| `port` | Local TV port (5000), bound only to loopback. *File only.* |
| `guest_port` | Public/LAN guest and staff interface (5001). The tunnel and reverse proxies must target this port. *File only.* |
| `maker_timeout_seconds`, `min_free_gb` | Maximum preparation time per attempt (3600 seconds) and free disk reserve (5 GB). Requests and background jobs respect the library limit. |
| `public_url` | A fixed address for the QR code, if you run your own reverse proxy. Leave empty otherwise. *File only.* |
| `display` | TV options: lyrics style, highlight, size, position, screen delay, the song look (`"theme": "venue"` is tonight's theme everywhere), one backdrop that never changes (`"one_backdrop"`, off), a dark band behind the lyrics for a screen that is hard to read (`"band"`, off), and how the backdrop moves (`"motion"`: `full` with the music, `calm`, or `still`; the PC's own "reduce motion" setting does not change the TV). Set on the staff page under *TV screen*. |

## Networks

Phones must reach the laptop. There are two ways.

**The internet link (on by default).** Many venue Wi-Fis keep guests' devices apart, which also keeps phones away from the laptop ("client isolation"). So the app opens a free Cloudflare quick tunnel, and the TV's QR code points to an address like `https://some-words.trycloudflare.com`. That address works from any phone, on the Wi-Fi or on mobile data.
- The address is new every time the app starts, so don't print it: the TV always shows the current one.
- The staff page needs its own PIN over the internet; the default `1234` is refused.
- To switch the internet link off, set `"internet_link": false`.

**The same Wi-Fi.** Phones can also talk to the laptop directly, without the internet:
1. The laptop joins the same Wi-Fi as the guests.
2. Devices on that Wi-Fi must be allowed to reach each other. Routers call this setting "client isolation" or "AP isolation": switch it off for the guest network. (On a FRITZ!Box: *WLAN → Guest Access*, allow the guest devices to communicate with each other.)
3. Give the laptop a fixed address in the router (a DHCP reservation), so printed QR codes keep working.
4. On Windows, allow the app through the firewall, for private networks only, in an administrator terminal:
   ```
   netsh advfirewall firewall add rule name="Pub Karaoke guests" dir=in action=allow protocol=TCP localport=5001 profile=private
   ```
   If the Wi-Fi shows as *Public* in Windows, switch it to *Private* under *Settings → Network → Wi-Fi*.

## Songs

**Songs are made when someone picks them**, so only the songs your venue wants get downloaded:

1. A guest picks a song that isn't made yet. Within about a second the laptop checks that timed lyrics exist, and puts the guest in the queue.
2. The song maker makes it, always the song that will be sung soonest first. A guest's pick interrupts a song being made in the background.
3. If it isn't ready when that guest's turn comes, the next singer whose song *is* ready goes first, and the guest keeps their place. Their phone and the TV show "Getting your song ready… 60%".
4. A YouTube karaoke video plays for a song that can't be made: no timed lyrics anywhere (the phone asks the guest first), or no matching recording.

A song that isn't in the list is looked up on YouTube (karaoke videos) and LRCLIB (timed lyrics, so it can be made). The guest sees title and artist of what there is and picks the right one. A video plays on their turn without being made.

Guests are only offered videos the TV can really play: many karaoke channels, KaraFun and Sing King among them, don't allow their videos outside YouTube.

**YouTube as a backup** (`video_backup`, off). Switched on under *Rules* on the staff page, a video also plays for a song that isn't made yet, so the guest doesn't wait and the PC stays quiet, and for a made song whose words are poorly timed (fewer than 70% of the lines timed by ear, or marked by staff). If the video fails or the internet is gone, the made song plays. The backdrop goes on around the video, but not to its beat: the app can't hear YouTube. YouTube may show ads (see `tv_browser` in the [settings](#settings)), and its terms allow private use only.

**While the laptop is idle**, it makes songs your venue is likely to want:
- songs picked here before
- more songs by the artists picked here
- the most popular songs in the languages sung here

It stops at the disk limit. Staff can switch this off on the staff page under *Rules*.

**Start the app when the venue opens, not when karaoke starts.** Songs are made ahead only while the app is open and nobody is singing. A PC without an NVIDIA graphics card makes about 10 songs an hour (4 to 7 minutes each); with one, about 20 to 30. The staff page's *Songs* section shows the rate measured on your PC, how many of the 500 most popular songs are ready, and offers to raise the disk limit to a tenth of the free disk. Every made song guests can pick is one they never wait for.

**Good night.** At closing time, *Good night* on the staff page makes songs for 1, 2 or 4 hours (first the ones sung from a YouTube video that evening, then popular ones) with all of the PC's power, then switches the PC off (on Windows; elsewhere the PC stays on). Requests close and the music stops; the TV says good night and then goes black. In the last minute, any key or click on the TV, or *Stop* on the staff page, keeps the PC on, and so does reopening requests. It works only from the venue's network or the PC itself, never over the internet link. The next evening the staff page says how many songs were made.

**Lyrics in time with the singing.** For every song, the maker listens to the separated vocals, finds where each line is sung, and times each word in it.
- Of several uploads of a song's lyrics, it keeps the one whose lines are heard where they're written.
- A recording that doesn't match the lyrics (a live version, another language) is swapped for another one.
- Each song's `song.json` records how many lines were timed by ear (`"sync": {"aligned": 0.9}`), and by which model.
- *Earlier* and *Later* on the staff page move the words of the song on stage, and it is remembered.
- *Words are off*, beside them, marks a song. Once requests are closed and nobody waits, or during *Good night*, the PC times its words again with the bigger model; if that doesn't help, it tries another recording. Worse timing never replaces better.
- Without a graphics card, songs are timed by the small model while guests wait, which guesses more lines. After closing, the bigger one times each song under 80% again, once, the worst first and in at most half of the time; it is much slower. It is a download of about 1.5 GB the first time.

If the words are off by the same amount in **every** song, it is the TV or the speakers, not the songs: run *Setup*, *TV screen*, *Start sync test*, and move *Screen delay* until the flash and the click fall together.

**Higher or lower.** A guest whose song is made can have it played up to five half steps lower or higher, on their ticket; staff can do it for the song on stage, also while it plays. The tempo and the words stay as they are. It takes the PC some seconds, and it is for that one turn. (Needs an ffmpeg with the `rubberband` filter, as `setup.bat` installs it; without it the buttons don't show.)

**Louder.** *Volume* on the staff page goes to 200%. Loud moments are held back so they don't crackle. A YouTube video plays at 100% at most.
- The staff page lists songs whose timing may be off, with *Re-time* and *Delete* buttons.

The song maker from the command line (on macOS/Linux, use `.venv-maker/bin/python`):

```
.venv-maker\Scripts\python make_songs.py                         # the starter list and guests' wishes not made yet
.venv-maker\Scripts\python make_songs.py --prefetch 30           # 30 songs this venue is likely to want
.venv-maker\Scripts\python make_songs.py --only "Queen - Bohemian Rhapsody"
.venv-maker\Scripts\python make_songs.py --retime                # time every song again (about a minute each)
.venv-maker\Scripts\python make_songs.py --remake bonnie-tyler-total-eclipse-of-the-heart   # try other recordings
```

While the app runs, it makes songs by itself. For days it isn't running, schedule a nightly run:
- **Windows** (in a terminal opened in this folder):
  ```
  schtasks /Create /SC DAILY /ST 03:00 /TN PubKaraokeSongMaker /TR "\"%CD%\.venv-maker\Scripts\python.exe\" \"%CD%\make_songs.py\" --prefetch 30"
  ```
- **macOS/Linux:** add a cron line:
  ```
  0 3 * * * cd /path/to/pub-karaoke && .venv-maker/bin/python make_songs.py --prefetch 30
  ```

**Files the app keeps** (all ignored by git):

| File | Contents |
|---|---|
| `library/` | The songs. |
| `history.json` | How often each song was picked here. |
| `catalog-status.json` | Songs that can only play as a karaoke video. |
| `wishes.txt` | Songs guests asked for under *Can't find your song?*, to be made. |
| `needs-attention.txt` | Songs the maker couldn't make, and why. |

## On the night

1. Switch on the TV and the sound. If the TV is a *second* screen, the karaoke screen opens there by itself (Windows), stays in front of other windows and comes back when the plug was loose. If the TV is the main screen of a PC with two, set `TV_X=0` in `start-karaoke.bat`. To move it by hand, press F11 on the karaoke screen, drag the window to the other screen and press F11 again.
2. Start **Pub Karaoke**. The TV shows the welcome screen with the QR codes.
3. Staff open `/admin` on their phone and enter the PIN. There they can skip singers who don't turn up, start a song again after a false start, let someone go next, turn the help vocals up or down, move a song's lyrics earlier or later, or change tonight's theme.

After an update, open pages (the TV, phones, the staff page) load the new version by themselves; the TV waits until no song is playing.
4. Print table cards and a staff sheet from `http://localhost:5000/print`.
5. Staff can close requests or start a fresh night on the staff page. Sessions roll over at 6 am by the PC's clock,
   after any playing song finishes. A restart during the same night keeps the queue. The dedicated kiosk reopens
   its browser if closed; stop its task/supervisor when intentionally shutting down.

**Before the first real night:**
- Do the sync test once: staff page → *TV screen* → *Start sync test*, then move *Screen delay* until the flash lands on the click.
- Try a whole round with three phones.
- On Windows, set *Active hours* so updates don't restart the laptop mid-evening, and set sleep to *Never* when plugged in.

## Troubleshooting

| Problem | Fix |
|---|---|
| The TV says "Click to start" | Click the TV screen once with the laptop's mouse, so the browser may play sound. |
| Phones can't open the page | Use the internet link (the default), or see *Networks* for the same Wi-Fi. |
| "Port 5000 is taken" | Pub Karaoke is already running, or another program uses the port (on macOS, AirPlay Receiver). Close it, or set another `port`. |
| New songs fail to download | YouTube changed. Update the downloader: `.venv-maker\Scripts\pip install -U "yt-dlp[default]"` (and `.venv\Scripts\pip install -U yt-dlp`). |
| Words light up early or late | On the staff page, press *Earlier* or *Later* while the song plays; it's saved for that song. If every song is off, redo the sync test. |
| A song came out badly | Staff page → *Songs* → *Delete*. The next guest who picks it gets it made afresh. |

## Security

Pub Karaoke is built to run on a venue's network with strangers' phones on it. The staff PIN is random and has lockouts, only the laptop can drive the TV, and strict browser security headers are set. Every change is scanned for vulnerabilities. See [SECURITY.md](SECURITY.md) for what's protected, the known limits, and how to report a problem privately.

## Legal

Pub Karaoke is software: it ships no songs, recordings or lyrics. What you do with it is your responsibility, so check before using it in a business:

- **Playing music in public** usually needs a licence from your country's music rights society. Examples: GEMA in Germany (which has a karaoke tariff), PRS for Music / PPL in the UK, ASCAP and BMI in the US.
- **YouTube:** the song maker downloads recordings from YouTube, whose terms allow personal use only. The same goes for playing its videos: the terms don't allow showing them in public.
- **Lyrics:** lyrics from LRCLIB are copyrighted by their authors.
- **The KaraFun song list** is used only as an index of song titles for guests to search. You download it from KaraFun yourself.

This isn't legal advice.

## Development

```
python -m venv .venv
.venv/bin/pip install -r requirements.txt pytest        # on Windows: .venv\Scripts\pip
.venv/bin/python -m pytest -q
```

The tests need no graphics card, songs or network.

For tests without browser tooling use `python -m pytest -q --ignore=tests/test_browser.py`. Browser regressions use
synthetic audio: install `requirements-test.txt`, run `python -m playwright install chromium`, then
`python -m pytest -q tests/test_browser.py`; it includes axe-core accessibility checks of every page. Both suites run in CI,
as do `pipx run ruff check .` (settings in `pyproject.toml`), `node --check` on every page script and PSScriptAnalyzer
on the PowerShell installers. See the dedicated-PC guide for actual TV/audio and CPU/GPU checks that still need a
rehearsal at the venue.

| Path | What it is |
|---|---|
| `app.py` | The live app: routes, PIN, the TV, the song maker, internet link. |
| `party.py` | Tonight's line: the order of singing, who is away, staff moves, undo, the night's record. |
| `config.py` | Settings: defaults, how each one is checked, safe file writes. |
| `catalog.py` | Search and song lists. |
| `finder.py` | Songs that aren't in the list: karaoke videos on YouTube, songs with timed lyrics. |
| `make_songs.py` | The song maker. |
| `static/` | The pages. `looks.css` holds the looks; `backdrop.js` and `themes.js` draw the TV's song backgrounds. A look with a backdrop of the same name (`halloween`) shows it for every song: a new holiday look is one palette, one backdrop and its name in `LOOKS` and `THEME_NAMES`. |
| `tests/` | The tests. |

How the parts fit together, and the rules that keep a night running: [docs/architecture.md](docs/architecture.md).
Pull requests are welcome: [CONTRIBUTING.md](CONTRIBUTING.md) has the setup, the checks and the house rules.

## Credits

- **Libraries:** [Flask](https://flask.palletsprojects.com), [waitress](https://docs.pylonsproject.org/projects/waitress), [RapidFuzz](https://github.com/rapidfuzz/RapidFuzz), [yt-dlp](https://github.com/yt-dlp/yt-dlp), [python-audio-separator](https://github.com/nomadkaraoke/python-audio-separator) (UVR / Roformer models), [stable-ts](https://github.com/jianfch/stable-ts) (Whisper), [three.js](https://github.com/mrdoob/three.js) and [qrcode-generator](https://github.com/kazuhikoarase/qrcode-generator).
- **Data:** lyrics from [LRCLIB](https://lrclib.net); metadata from the iTunes Search API and [MusicBrainz](https://musicbrainz.org).
- **Dancers:** the people are avatars from [Microsoft Rocketbox](https://github.com/microsoft/Microsoft-Rocketbox) (MIT), 17 characters come from [100Avatars](https://github.com/ToxSam/open-source-avatars) (CC0), the bodies of the others from [MakeHuman](https://github.com/makehumancommunity/makehuman) (CC0). The steps were read from lessons by Gibson Moraes, Alejandro Jiguer, Supagenki, TheBoomFitness and Tu Michael (CC BY): [the list](static/vendor/LICENSES.md#the-dancers-movements).
- **Fonts:** Atkinson Hyperlegible, Oswald, IM FELL English, Orbitron and Fredoka, all under the SIL Open Font License. See [static/vendor/LICENSES.md](static/vendor/LICENSES.md).

## License

[MIT](LICENSE). The bundled third-party files keep their own licenses, listed in [static/vendor/LICENSES.md](static/vendor/LICENSES.md).

## Also by the author

[JobGambit](https://github.com/Joshi595/JobGambit): finds jobs and writes a CV and cover letter for each one with the AI plan you already pay for. Runs on your own computer, MIT.
