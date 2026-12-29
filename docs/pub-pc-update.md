# Update the pub PC and make the dance songs

Instructions for Claude Code (or another agent) working on the Windows PC that runs karaoke. The owner starts it with:

> Read docs/pub-pc-update.md in the Pub Karaoke folder and do it.

If the file isn't there yet: `https://github.com/Joshi595/pub-karaoke/blob/main/docs/pub-pc-update.md`.

The code brings the dancers, their moves and the list `dance-songs.txt`. It never brings songs: this PC downloads and makes them
itself in step 5. Run every command in PowerShell, in the karaoke folder (the one with `run_karaoke.py` and `settings.json`).

**Belongs to the venue:** `settings.json`, `history.json`, `state.json`, `guests.json`, `wishes.txt`, `logo-*`, `library/`, `backups/`.
Leave them where they are; the one change to make is in step 4. `settings.json` holds the staff PIN and the Wi-Fi password: read
single keys from it, and keep both out of your output.

## 1. Is it a good moment?

```powershell
$s = Invoke-RestMethod http://127.0.0.1:5000/api/state; "singers waiting: $($s.queue.Count), on stage: $([bool]$s.now_playing)"
```

No answer means the app is off, which is fine. With somebody waiting or on stage, stop here and tell the owner: the update closes
the app, and step 5 keeps it closed for hours.

Done when nobody is waiting or singing, and the owner knows karaoke stays closed until step 6.

## 2. Close the app and back up

```powershell
Get-ScheduledTask 'Pub Karaoke*' -ErrorAction SilentlyContinue | Stop-ScheduledTask
Get-CimInstance Win32_Process -Filter "Name = 'python.exe'" | Where-Object { $_.CommandLine -match 'run_karaoke\.py|make_songs\.py|app\.py' } | Select-Object ProcessId, CommandLine
```

Stop the listed processes that belong to this folder (`Stop-Process -Id …`), then the TV's browser window if it is still open.

```powershell
.venv\Scripts\python run_karaoke.py --backup
```

Done when the list of processes is empty and the backup has printed its folder.

## 3. Get the new version

**The folder has a `.git` folder:**

```powershell
git fetch origin
git cat-file -e origin/main:static/dancers.js 2>$null; "dancers in main: $($LASTEXITCODE -eq 0)"
git status --short
```

- `False`: pull request 16 isn't merged. Tell the owner, start the app again (step 6) and stop.
- `git status` lists changed files: they are the venue's own edits. Show them to the owner and ask before going on.

```powershell
git switch main
git pull --ff-only
.venv\Scripts\python -m pip install --disable-pip-version-check -r requirements.txt
.venv-maker\Scripts\python -m pip install --disable-pip-version-check -r requirements-maker.txt
.venv-maker\Scripts\python -m pip install --disable-pip-version-check -U "yt-dlp[default]"
```

These lines replace `setup.bat`, which asks questions at the keyboard. No `.venv-maker` folder: the song maker isn't installed.
The owner then runs `setup.bat` themselves and answers *Y* to *Install the song maker*.

**No `.git` folder:** it was installed with `Setup-Pub-PC.bat`. The owner downloads that file from the
[latest release](https://github.com/Joshi595/pub-karaoke/releases/latest) and runs it again; it needs an administrator's yes and starts
the app at the end, so repeat step 2 afterwards. If `static\dancers.js` is still missing, that release is older than the dancers:
tell the owner a new release is needed, and stop.

Done when `Test-Path static\dancers.js, static\dancers\moves.bin, dance-songs.txt` says `True` three times.

## 4. Switch the new things on

They are off after an update. With the app closed:

```powershell
.venv\Scripts\python -c "import json, pathlib; p = pathlib.Path('settings.json'); s = json.loads(p.read_text(encoding='utf-8-sig')); s.update(dance_along=True, idle_music=True, gap_music=True); p.write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding='utf-8'); print({k: s.get(k) for k in ('dance_along', 'idle_music', 'gap_music')}, 'motion:', (s.get('display') or {}).get('motion', 'full'))"
```

`gap_music` is the quiet music between two singers. One more switch is the owner's choice: `video_backup` plays a YouTube video for a song
whose words are poorly timed or that isn't made yet. YouTube may show ads, and its terms allow private use only. Ask the owner; on a yes,
set `video_backup=True` the same way.

With `video_backup` on, the TV can open in the Brave browser, which blocks YouTube's ads. That is against YouTube's terms, so ask the owner
too. On a yes: `winget install --id Brave.Brave -e` if it is missing, and set `tv_browser='brave'` the same way. Brave fetches its block
lists after its first start, so open the TV once with the internet on before the evening.

The dancers need `motion: full`. With `calm` or `still` somebody chose that on purpose: ask the owner.

Done when all three print `True` and the owner has answered about `video_backup`.

## 5. Make the missing songs

See what is missing. This only looks:

```powershell
.venv\Scripts\python -X utf8 -c "from pathlib import Path; from app import dance_list; d = dance_list(Path('dance-songs.txt').read_text(encoding='utf-8-sig')); m = [s for s in d if not Path('library', s, 'song.json').exists()]; print(len(d), 'listed,', len(m), 'missing'); print(*m, sep='\n')"
```

Without a graphics card a song takes about 4 to 7 minutes, so 100 songs take 7 to 12 hours. Tell the owner the number and the
time. The PC has to stay on and awake: if it goes to sleep by itself (`powercfg /query SCHEME_CURRENT SUB_SLEEP STANDBYIDLE`), ask
before changing that.

Start it in the background, with its output in a file:

```powershell
New-Item -ItemType Directory -Force logs | Out-Null
Start-Process .venv-maker\Scripts\python.exe -ArgumentList '-X utf8 -u make_songs.py --list dance-songs.txt --overlap 4' -WorkingDirectory (Get-Location) -RedirectStandardOutput logs\dance-songs.log -RedirectStandardError logs\dance-songs.err -WindowStyle Hidden
```

- **Following it:** each finished song prints `SLUG <folder>`. Look every half hour or so.
- **Karaoke starts before it is done:** stop this process and go to step 6. Finished songs are kept, and starting the same command on
  another day makes only what is missing.
- **`PermissionError` at once:** another song maker holds the lock. The app is still running: back to step 2.
- **A song prints `skip: …`:** it goes to `needs-attention.txt` and the next one starts. A few are normal.
- **Several in a row fail with *Sign in to confirm you're not a bot* or *429*:** YouTube wants a pause. Stop the process and start it
  again some hours later. Signing in or passing cookies puts the owner's account at risk, so waiting is the way.

Done when the look above says `0 missing`, or every song still missing is in `needs-attention.txt`, or the owner wants karaoke back.

## 6. Start and look at the TV

```powershell
if (Get-ScheduledTask 'Pub Karaoke server' -ErrorAction SilentlyContinue) { Start-ScheduledTask 'Pub Karaoke server'; Start-ScheduledTask 'Pub Karaoke TV' -ErrorAction SilentlyContinue } else { Start-Process .\start-karaoke.bat }
.venv\Scripts\python run_karaoke.py --wait; "ready: $($LASTEXITCODE -eq 0)"
```

Then ask the owner to press *Start dancing* on the staff page (tab *Tonight*, box *Dance-along*) and to tell you what the TV shows:

- **Three dancers, smooth:** all good.
- **One dancer alone:** the computer at the TV is slow, and the app has switched to simpler pictures by itself. It works; say so.
- **Jerky, or music without dancers:** try a second song, since one with an uneven beat plays as normal music. If it stays, note the
  processor and graphics chip (`Get-CimInstance Win32_VideoController | Select-Object Name`) for a bug report, and offer to switch
  the check box in *Dance-along* off.

Then the sync test, once per TV: *Setup*, *TV screen*, *Start sync test*. The owner stands in the room and moves *Screen delay* until
the flash and the click fall together. Repeat it when the TV or the speakers change.

After closing time this PC now times the words of songs with many guessed lines again. The first time it downloads about 1.5 GB.

Done when the owner has seen a dance on the TV and has done the sync test.

## Report

Tell the owner in a few sentences: the version (`git log -1 --oneline`), how many dance songs are ready and how many are missing,
which ones failed and why, and what the TV showed.
