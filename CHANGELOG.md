# Changelog

What changed for venues in each release. Updating keeps your `settings.json`, songs, logos and backups.

## Unreleased

**The room dances**
- Dance-along between singers: three dancers on the TV, and the room copies them. Their steps come from real dancers. Every
  song brings other ones: five people and 32 characters, among them a beer man, a pint of stout, two ladies in dirndls, a
  monkey, a skeleton and a mirror ball. Father Christmas only comes in December. The moves follow the song's bars and drums, include the famous steps of songs such as
  Macarena, Gangnam Style and Y.M.C.A., and act out words as they are sung. The dancers sing along, and the next move is
  shown early. On a high note or when the song takes off, the dancers show it.
- Staff pick who dances: *Choose the dancers* on the staff page has a picture of all 37, and a place for each: left, middle or
  right. The TV changes at once. A place left on *Surprise* gets somebody new with every song.
- It needs no graphics card: a slow computer gets simpler pictures by itself, down to one dancer. The download is about
  17 MB bigger.
- The staff page has a box for it, *Dance-along*. *Start dancing* plays one dance song after another until a singer is called or
  staff stop it, also while the music between singers is off. *Choose the song* starts one from the list of those that are made.
- While somebody sings or waits, it is one dance song: after the singer on stage and before the next one, whose name stands on the TV.
- *Freeze!* When staff press it, the music stops for about four seconds and everybody holds still. It never happens by itself.
- The join code stays on the screen while the room dances.
- About every third track between singers is a dance too, from the new list `dance-songs.txt`: 186 songs, 47 of them German, each
  with its own moves. You can edit it. A song plays once it is made, and *Updating* in the README says how. New installs
  have it on; after this update, switch it on in that box.

**Sound and words**
- Music between two singers: from the applause until the next song starts, a made song plays quietly without its voice, so the
  room is never silent. New installs have it on; after this update, switch it on under *Tonight's event*.
- A song can be played lower or higher, by up to five half steps: guests on their ticket, staff also while it plays.
- *Volume* on the staff page goes to 200%, and loud moments don't crackle. At the same setting everything is a little louder than
  before (about 2 dB), so turn it down a touch if it was just right.
- *Words are off* on the staff page marks a song whose words run out of time. After closing, the PC times them again or looks for
  a better recording. Without a graphics card, songs with many guessed lines are timed again after closing too.
- YouTube videos that can't play on the TV are no longer offered, and a video starts at once when the countdown ends.
  YouTube's automatic captions ("[Music]") no longer cover them.
- New switch, off: a YouTube video plays instead of a song whose words are poorly timed or that isn't made yet. Read the
  README's *Legal* section first: YouTube's terms don't allow showing videos in public, and ads can appear.
- While a YouTube video plays, the TV's moving backdrop goes on around it, and the join code stands beside the video instead of on it.
- The TV can open in the Brave browser, which blocks the ads in YouTube videos: `"tv_browser": "brave"` in `settings.json`.
- *Good night* first makes the songs that were sung from a YouTube video that evening, so next time they come from the library.

**Also new**
- The TV can keep one backdrop: *Always this one backdrop*, under *Tonight's look*, stops it from changing with every song and every
  minute. *Keep it for good* makes tonight's look the everyday one, so it is still there after 6 am.
- When a song is finished, an audience claps on the TV's speakers, at the volume staff set. A skipped song gets no applause.
  Switch it off on the staff page under *On the TV for the room*.
- Warnings on the staff page no longer push the night's controls away: on a laptop they are side by side at the top, at most a
  third of the screen, and the rest stays in reach however many there are.
- Music between singers is any ready song at random, not one of the ten most popular, so the same songs no longer come
  back. It leaves out songs in the line and songs already sung tonight.
- The dark box behind the lyrics is gone: the words stand on the picture itself, with a stronger outline around each letter.
  *Dark band behind the lyrics* on the staff page brings a dark box back if a screen is hard to read.
- The song maker no longer takes some Spanish songs for French ones, which put their words out of time.

## 1.3.1 (2026-12-19)

- While a YouTube video plays, *Show the join code* makes the code on the TV bigger, as during other songs. Once requests
  are closed, the TV says "Last songs of the night" where the code was; before, the code was gone without a word.

## 1.3.0 (2026-12-19)

**No more silence between singers**
- Music between singers: while nobody is on stage, songs that are already made play quietly, with their words on the TV so the room can sing along. A guest can take the song that is playing with one tap. New installs have it on; after this update, switch it on on the staff page under *Tonight's event*.
- Waits for a song that is being made are measured on your PC: the TV, the guest's ticket and the song list say "about 5 minutes", and a guest who is waiting can sing a ready song meanwhile.
- The staff page's *Songs* section says how many songs are ready, how many of the 500 most popular are, and how many songs an hour your PC makes. It offers to raise the disk limit in one tap. A warning says when guests will wait for most songs.
- *Good night*: at closing time, make songs for 1, 2 or 4 hours, then switch the PC off (Windows). A key on the TV or *Stop* on the staff page keeps it on.
- The staff page says how long each stage of the last song took, and warns when the TV is connected but can't play sound until someone clicks it.
- Setup ends by showing the staff page's address and PIN.

**The line**
- Whoever asks first sings first. Before, guests with fewer turns went first, so a new guest jumped past everyone who
  had already sung. Nobody sings twice in a row while someone else's song is ready; if nobody else is, the same singer
  may go again, so the stage isn't empty.
- *Come back later* sets a singer who isn't there aside: the TV doesn't call them, and they keep their turn until they
  tap *I'm here* on their phone or staff tap *Is back*. Nobody is taken off for being away twice.
- *Play now* puts any singer on stage at once. The one who was singing keeps their turn and is next.
- A singer whose song fails keeps their place: their next pick goes there. Staff can put back each song that failed,
  not only the last one.

**Making songs**
- Far fewer recordings fail to download ("403 Forbidden", "Got error"): a newer downloader with its solver for YouTube's
  checks, and when YouTube names a server that doesn't exist, the next one it lists is used. On ten songs, 4 downloads
  worked before and all 10 do now. Run `setup.bat` (or `./setup.sh`) once after this update to install it.

**Languages**
- Spanish and French, besides English and German. On the staff page under *Venue look*, pick your main language and which others phones offer; the TV and the table cards show the first two. After this update a venue keeps English and German.

**Staff desk**
- The staff page is a desk for the laptop by the TV: *Tonight*, *Songs* and *Setup* tabs. From 1024 px wide the stage,
  the running order and tonight's controls sit side by side; on a phone they stack, with the tabs at the bottom.
- Add a singer with the song search, move a song in the line, rename a singer, block a phone for the night. A remove or
  a skip can be undone for a minute.
- A song the TV can't play is shown to staff with *Put back*. Status chips and alerts say what
  to do; an offline bar says when the page last heard from the PC.
- *Songs*: have songs made ahead, see the song maker's queue and cancel from it, search the library.
- Keyboard shortcuts on the laptop: Space pauses, S skips, R starts again, N adds a singer, / searches, [ and ] move
  the lyrics, ? lists them all.
- A message on the TV, with *Last call* (also closes requests) and *Back in 10 minutes* (holds the next singer).
- Tonight's summary (songs, singers, the most picked, the most cheered), copied as text.
- *Setup* has a first-night checklist, the guest Wi-Fi, the call-up time, the video wait, the card between songs, and
  the other screens with their codes.
- Take every song one phone picked off the queue with two taps.
- "Saved." only shows when the setting was written to disk. A lockout after wrong PINs says how long it lasts, and that the PC itself can still unlock.
- A forgotten sync test switches itself off after five minutes. "Add a night" no longer changes tonight's look.

**TV**
- Readable from the room: one type scale inside safe margins, a dark stage in every look, a soft shade behind the
  words, and the word being sung is the brightest thing on screen.
- The join code reads from further back: a labelled card in the corner during songs, a card with a big code between
  songs, and *Show the join code* for staff.
- The venue keeps its own look around the song; a song's theme colours only the song. The scenes say who is next,
  why the TV is waiting and when the night is over. Long names fit without breaking inside a word.
- Every song's backdrop is redrawn to run on the PC's graphics chip, and stays dark behind the words. Each venue look has scenes of its own: a stage curtain and follow-spots, brass light for a pub, neon tubes, an evening sky.
- Staff choose how the backdrop moves (full, calm or still) and hear when the TV draws without its graphics chip or
  under 45 frames a second. `/tv?demo=cover&meter=1` shows what a scene costs on your PC.
- New lyric screens: *verse*, *kinetic* and *card* (the album cover beside the words), and the *spot* highlight. The TV
  can change screen and backdrop by itself, each song or also at long breaks (*Setup*, *Variety*).
- Cheers from phones rise as sparks at the sides, and the applause card counts them.
- The welcome screen always keeps the venue's name and the join code in view, also with several singers waiting, a song
  being made and music playing at once.
- On Windows the karaoke screen finds the second screen by itself, stays in front there, and comes back when it is
  minimised or when the TV's plug was loose. What staff do on the laptop's own screen leaves it alone. Staff are warned
  when the TV's window is covered.
- A new venue look waits until the song is over. Space and the lyric keys work on the *Tonight* tab only, so a stray
  press under *Songs* or *Setup* no longer pauses the singer.
- The browser no longer offers to translate the TV page, lyrics and all.
- F11 turns the full-screen TV into a window you can drag to another screen; F11 again fills that screen.
- The TV's browser runs without extensions or account sync, so a page opened by one can't cover the karaoke screen.

**Guests**
- A pick opens a sheet that says "Adding…" until the answer. Tickets say truthfully when you're next, and your place
  stays in sight as you scroll. "You're up" takes the whole phone with the countdown, and you can let the next singer
  go first.
- A name is checked before it is kept, and two phones can't both wait as Sam. Every problem says what happened and
  what to do next; the recovery code is offered after your first song.
- The search finds a song although the title or the artist is spelled wrong ("umbrella rihana"), and with "by" or "von"
  between them.
- A song that isn't in the list is looked up first, and the guest picks the right one by title and artist: karaoke
  videos with the channel they come from, and, with the song maker, songs it can make. Before, the typed words went
  into the line and nobody knew which song would play. If there is nothing, the phone says so. *Look for … elsewhere*
  also stands under the songs found, in case the right one isn't among them. Staff get the same choice in *Add a singer*.
- A karaoke video that plays because a song couldn't be made has to be named like that song. Before, YouTube's first
  answer played, even if it was another song. Videos that say a singer's voice is on them come last.
- Tonight's line-up, *Bring a friend* (the join code across the whole phone), *Cheer* while someone sings, and *Sing
  along on your phone*.

**More screens and print**
- `/board` is a second TV with the line-up and the join code; `/stage` is a screen for the singer (or any phone) with
  the words in time with the TV; `/preview` shows a look on a phone.
- Table cards in one language each, a staff sheet you can read at a glance, and an A4 poster with a 160 mm code.

**Safer nights**
- The TV and phones no longer wait behind a slow search, a library reload or a disk measurement.
- A damaged entry in the saved queue, one bad screen setting, or a song list in another shape no longer stops the app: the rest is kept.
- A finished song the antivirus holds for a moment is looked at again instead of being marked failed. When the internet is down, guests are told so instead of "no karaoke version".
- The backup job survives any error and says what went wrong; old song backups are pruned. `wishes.txt` drops its oldest line instead of filling up.
- Without the song maker, a pick is checked for a karaoke video before it is accepted. Names need a letter or a digit.
- The backdrops follow the music at any volume.

**Security**
- Wrong PINs: 60 from the Wi-Fi in 10 minutes close PIN entry on the Wi-Fi, 30 over the internet link close it there; IPv6 addresses count by network. A staff token works only the way it was issued.
- The PC-only listener answers only to localhost or an address. Smaller request size limit; YouTube is allowed on the TV page only; every staff action is logged. The TV link's key is readable by its owner only.

## 1.2.0 (2026-11-27)

**Safer nights**
- A guest's wish for a song whose artist and title have no Latin letters (Russian, Japanese, …) could delete the whole song library while it was being made. Such songs now get a safe folder name of their own.
- A `settings.json` that can't be read (a typo in Notepad, a power cut) no longer stops the app: it is kept aside and the newest backup is used. Values of the wrong kind fall back to their defaults with a warning; a blank PIN never opens the staff page.
- Saved files are flushed to disk before they replace the old ones, and the TV no longer rewrites the queue file every second.
- When a guest picks an unmade song while the laptop is making one in the background, the TV and the phones no longer freeze for up to half a minute.
- The internet link restarts after any error; a taken TV-link port no longer stops the app.
- Song maker: a full graphics card stops the batch instead of failing every song after it, a passing network problem no longer marks a song "video only", and a cover that won't download keeps the song.

**Staff**
- After one correct PIN, a staff phone stays unlocked for the night without keeping the PIN. Someone guessing PINs through the TV's QR address can no longer lock out staff who are already in.
- "Saved." after every change; the queue no longer redraws under your finger; removing a special night takes two taps; an unreadable accent colour is refused with a warning. Fixed the page scrolling sideways on phones.

**Guests**
- The search box and other fields are clearly outlined in every look; "Loading songs…" while the list arrives; no more double-added songs; Remove takes two taps.
- The phone buzzes and the tab title changes when it's your turn; screen readers announce it once. Polling pauses while the phone is locked.
- Clearer messages, a Copy button for the recovery code, and fixes for older iPhones.
- One phone can hold songs for three people, but can no longer fill the queue alone.

**TV and table cards**
- A song that won't play says so to the singer instead of silently calling the next name.
- The Wi-Fi QR code works for open networks; German possessives read "Hans' Song"; a tidier lobby.

**Checks**
- Every push runs a Python linter, a JavaScript syntax check, a PowerShell analyzer and axe-core accessibility checks of every page. Every look is tested for readable contrast.
- Releases are built only from tested tags on `main`, with `SHA256SUMS.txt` and signed build provenance: `gh attestation verify Setup-Pub-PC.bat -R Joshi595/pub-karaoke`.

## 1.1.0 (2026-11-26)

- The TV can be a laptop at the TV, linked to the pub PC: `Setup-Pub-PC.bat` on the PC, then the file it makes on the laptop.
- A separate guest listener, server-issued guest tickets with a private recovery code, daily backups and autostart on the pub PC.
- Tonight's theme, the Halloween look, logos per look, special nights and *Start again*.

## 1.0.0 (2026-10-30)

First public release: guests pick songs on their phones, songs are made on demand with lyrics timed to the singing, five looks, English and German.
