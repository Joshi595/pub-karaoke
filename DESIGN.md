---
name: Pub Karaoke
description: A fair karaoke night on the venue's own PC, TV and the guests' phones.
colors:
  stage-bg: "#1B1222"
  stage-surface: "#2A1D33"
  stage-line: "#3E2D4A"
  stage-fg: "#F7EFE6"
  stage-muted: "#BBA9C6"
  primary: "#FFB13B"
  stage-on-accent: "#1B1222"
  ticket-paper: "#F7EFE6"
  ticket-ink: "#1B1222"
  stage-danger: "#9E2A2B"
  stage-edge: "#7E6A8C"
  stage-ok: "#7FD68B"
  stage-warn: "#FF8A7A"
  stage-bad: "#FF6159"
  error-paper: "#F2C7BC"
  pub-bg: "#0F2A20"
  pub-accent: "#C9A045"
  neon-bg: "#15102C"
  neon-accent: "#FF4FB8"
  daylight-bg: "#E7EDF6"
  daylight-accent: "#2347D6"
  halloween-bg: "#120A18"
  halloween-accent: "#FF7A1A"
  lyric-unsung: "#FFF8E7"
  lyric-sung: "#F4C54A"
  lyric-ink: "#0B1A13"
  qr-light: "#FFFFFF"
typography:
  display:
    fontFamily: "Oswald, Arial Narrow, sans-serif"
    fontSize: "2.8rem"
    fontWeight: 700
    lineHeight: 1.05
  headline:
    fontFamily: "Oswald, Arial Narrow, sans-serif"
    fontSize: "2.1rem"
    fontWeight: 700
    lineHeight: 1.05
  title:
    fontFamily: "Oswald, Arial Narrow, sans-serif"
    fontSize: "1.6rem"
    fontWeight: 700
    lineHeight: 1.2
  body:
    fontFamily: "Atkinson, system-ui, sans-serif"
    fontSize: "1rem"
    fontWeight: 400
    lineHeight: 1.5
  body-large:
    fontFamily: "Atkinson, system-ui, sans-serif"
    fontSize: "1.25rem"
    fontWeight: 400
    lineHeight: 1.4
  label:
    fontFamily: "Atkinson, system-ui, sans-serif"
    fontSize: "0.9375rem"
    fontWeight: 700
    lineHeight: 1.3
  caption:
    fontFamily: "Atkinson, system-ui, sans-serif"
    fontSize: "0.8125rem"
    fontWeight: 400
    lineHeight: 1.35
  display-pub:
    fontFamily: "Fell, Georgia, serif"
    fontSize: "2.8rem"
    fontWeight: 400
    lineHeight: 1.05
  display-neon:
    fontFamily: "Orbitron, sans-serif"
    fontSize: "2.8rem"
    fontWeight: 700
    lineHeight: 1.05
  display-daylight:
    fontFamily: "Fredoka, system-ui, sans-serif"
    fontSize: "2.8rem"
    fontWeight: 600
    lineHeight: 1.05
  headline-halloween:
    fontFamily: "Creepster, Oswald, sans-serif"
    fontSize: "2.8rem"
    fontWeight: 400
    lineHeight: 1.05
rounded:
  ticket: "8px"
  control: "14px"
  pill: "999px"
  sheet: "18px"
spacing:
  xxs: "4px"
  xs: "8px"
  sm: "12px"
  md: "16px"
  lg: "24px"
  xl: "32px"
  xxl: "48px"
components:
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.stage-on-accent}"
    typography: "{typography.label}"
    rounded: "{rounded.pill}"
    padding: "0 18px"
    height: "52px"
  button-ghost:
    backgroundColor: "{colors.stage-bg}"
    textColor: "{colors.primary}"
    typography: "{typography.label}"
    rounded: "{rounded.pill}"
    padding: "0 16px"
    height: "52px"
  button-danger-armed:
    backgroundColor: "{colors.stage-danger}"
    textColor: "{colors.stage-fg}"
    rounded: "{rounded.pill}"
    height: "52px"
  chip:
    backgroundColor: "{colors.stage-bg}"
    textColor: "{colors.stage-fg}"
    typography: "{typography.label}"
    rounded: "{rounded.pill}"
    padding: "0 16px"
    height: "44px"
  chip-selected:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.stage-on-accent}"
  input:
    backgroundColor: "{colors.stage-surface}"
    textColor: "{colors.stage-fg}"
    typography: "{typography.body-large}"
    rounded: "{rounded.control}"
    padding: "12px 16px"
    height: "52px"
  ticket:
    backgroundColor: "{colors.ticket-paper}"
    textColor: "{colors.ticket-ink}"
    rounded: "{rounded.ticket}"
    padding: "14px 18px 14px 96px"
  ticket-next:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.stage-on-accent}"
  panel:
    backgroundColor: "{colors.stage-surface}"
    textColor: "{colors.stage-fg}"
    rounded: "{rounded.control}"
    padding: "16px"
  toast:
    backgroundColor: "{colors.ticket-paper}"
    textColor: "{colors.ticket-ink}"
    typography: "{typography.label}"
    rounded: "{rounded.control}"
    padding: "14px 16px"
  toast-error:
    backgroundColor: "{colors.error-paper}"
    textColor: "{colors.ticket-ink}"
  hint:
    backgroundColor: "{colors.stage-bg}"
    textColor: "{colors.stage-muted}"
    typography: "{typography.caption}"
  divider:
    backgroundColor: "{colors.stage-line}"
    height: "1px"
  look-tile-pub:
    backgroundColor: "{colors.pub-bg}"
    textColor: "{colors.pub-accent}"
    rounded: "{rounded.control}"
  look-tile-neon:
    backgroundColor: "{colors.neon-bg}"
    textColor: "{colors.neon-accent}"
    rounded: "{rounded.control}"
  look-tile-daylight:
    backgroundColor: "{colors.daylight-bg}"
    textColor: "{colors.daylight-accent}"
    rounded: "{rounded.control}"
  look-tile-halloween:
    backgroundColor: "{colors.halloween-bg}"
    textColor: "{colors.halloween-accent}"
    rounded: "{rounded.control}"
  lyric-word-unsung:
    backgroundColor: "{colors.lyric-ink}"
    textColor: "{colors.lyric-unsung}"
  lyric-word-sung:
    backgroundColor: "{colors.lyric-ink}"
    textColor: "{colors.lyric-sung}"
---

# Design System: Pub Karaoke

## Overview

**Creative North Star: "The room is the stage"**

Pub Karaoke is three screens for one night in one room: the guest's phone, the staff desk and the TV. Each
borrows one object from a real karaoke night and spends its boldness there and nowhere else: the **ticket**
on the guest's phone (your song, your place, your wait), the **running order** a stage manager keeps on the
staff desk, and the **marquee name** on the TV that calls the next singer. Everything around those three
stays quiet, dark and plain so it reads in a dim, loud pub.

The colour comes from the venue, not the screen: five looks (stage, pub, neon, daylight, halloween) each set
the whole palette and the display face, and a venue adds its own name, logo, accent and icon on top. A song's
own backdrop may colour the song scene on the TV, but the venue's name, accent and title face survive on
every other screen. The phone and staff pages are Operate surfaces: familiar controls, large targets, words
before icons. The TV is read across a room: few things, very large, high contrast, slow movement.

The TV is drawn by whatever graphics the venue's PC has, often a small built-in chip. Quality comes from
colour, composition and slow movement drawn cheaply, never from effects the chip cannot hold at 60 fps.

**Key Characteristics:**
- Dark stage by default; one warm accent per look; status in words and colour together.
- Atkinson Hyperlegible for everything read; the look's display face only for names and headings.
- Three signature objects (ticket, running order, marquee name); every other element is plain.
- Sizes on the TV in screen height, nothing informative under 3.2vh; sizes on phones and the desk in rem.
- Motion answers an action or marks a change in the night; it never decorates.

## Colors

Each look is a complete palette set on `<html data-look>` in `static/looks.css`; the frontmatter records the
default **stage** look in full and the background and accent of the other four.

### Primary
- **Footlight Amber** (#FFB13B): the stage look's accent. Primary buttons, the selected chip, the "you're
  next" ticket, the singer's name on the TV, progress bars and the focus ring. Text on it is the stage
  background (#1B1222).

### Neutral
- **Backstage Plum** (#1B1222): page background on every screen in the stage look.
- **Curtain Plum** (#2A1D33): raised panels, inputs, dialogs and the staff "on stage" card.
- **Rigging Line** (#3E2D4A): dividers and resting chip borders. Not a control border (it is under 3:1).
- **Spotlight Cream** (#F7EFE6): body text; also the ticket's paper.
- **Dimmed Lilac** (#BBA9C6): secondary text, input borders, hints.
- **Stage Red** (#9E2A2B): destructive actions once armed, and the remove link on a ticket.
- **Error Paper** (#F2C7BC): the toast for a failed action, with dark ink.

### The other looks
- **Pub:** green felt (#0F2A20) with brass (#C9A045), IM Fell English for names, quotes in italic.
- **Neon:** night violet (#15102C) with hot pink (#FF4FB8), Orbitron for names.
- **Daylight:** the only light look, pale sky (#E7EDF6) with cobalt (#2347D6), Fredoka for names. The TV
  still renders on a dark stage in this look: a night-blue stage (#101B33) with a sky-blue accent (#8FB0FF).
- **Halloween:** near-black violet (#120A18) with pumpkin (#FF7A1A), Creepster for the venue name only.

### Lyrics on the TV
- The **sung word is the brightest thing on screen**: words sung take a light tint of the theme's sung colour
  (`--sung-lit`: `oklch(from var(--sung) 0.97 min(c, 0.09) h)`, Sung Gold #F4C54A by default), words still to
  sing a dimmer warm grey (`--unsung`: `oklch(0.66 0.012 85)`), with an ink outline (#0B1A13). The glow keeps
  the saturated `--sung`. Sung and unsung differ in brightness by 2.5:1 or more, not only in colour.
  Everything else the room reads (names, the bar, the line-up) stays **TV Cream** (`--tv-text`, #FFF8E7).
- **Nothing dark sits behind the lyrics**: no scrim, and the backdrop isn't dimmed there. An ink outline and a black shadow
  hug each letter, and both sung and unsung words read at 4.5:1 or more against that outline. Staff can switch on a dark
  band (*Dark band behind the lyrics*) for a hard-to-read screen.

### Named Rules
**The Venue's Accent Rule.** A venue's own accent replaces the look's accent only when it reaches 3:1 on
the look's background, and is used as text only at 4.5:1; otherwise it fills and never writes.

**The Semantic Token Rule.** Components use role names, never raw colours. Every look sets `--edge` (control
borders, 3:1 on background and surface), `--ok`, `--warn` and `--bad` (status text, 4.5:1; `--bad` is the worst state, a
bright red that is never quieter than a warning) and all four font roles
(`--display-font`, `--headline-font`, `--body-font`, `--quote-style`). Shared by all looks: `--accent-text` (the
accent as text; the text colour when a venue's accent is under 4.5:1), `--focus` (the focus ring), `--scrim`
(behind words on the TV), `--paper-bad` (the failed-action toast) and `--on-danger`. A test computes every text,
edge and accent pair in all five looks (`test_every_look_reads_in_a_dark_room`).
The one colour no look sets is `--qr-light` (tokens.css): a join code is dark squares on white in every look, so
phones scan it.

## Typography

**Display Font:** the look's display face (Oswald, IM Fell English, Orbitron or Fredoka; Creepster for the
Halloween venue name).
**Body Font:** Atkinson Hyperlegible (`"Atkinson"`), with system-ui as fallback.

**Character:** a legible workhorse for everything read, and a theatrical face that changes with the venue
for names and headings only.

### Hierarchy (phones and the staff desk, rem)
- **Display** (2.8rem): the singer on stage on the staff desk; "You're up" on a phone.
- **Headline** (2.1rem): the venue name at the top of the guest page.
- **Title** (1.6rem): section and dialog headings, the on-stage name on phones.
- **Body large** (1.25rem): song titles in lists and on tickets, search input.
- **Body** (1rem, 17px root on phones): running text, list rows. Line length at most 65 characters.
- **Label** (0.9375rem, bold): buttons, chips, badges, field labels.
- **Caption** (0.8125rem): hints and small print. Nothing is set below 13px.

### Scale on the TV (screen height)
3.2vh (the floor for anything informative), 4.5vh (next singer, join label, idle lyrics), 6.2vh (lyrics),
9.6vh (the big lyric line, call-up words), 12vh (song title card), 16vh (the marquee name). Safe margins
are 5vw and 5vh. Long names shrink to fit between 16vh and 9vh and never break mid-word.

### Named Rules
**The Display Face Rule.** The look's display face sets names and headings only. Lists, buttons, numbers,
lyrics and anything read in a hurry are Atkinson.

## Layout

The sizes below are CSS custom properties in `static/tokens.css` (`--space-md`, `--text-title`, `--control`,
`--radius-pill`, `--medium`, `--shadow-overlay`, …), loaded by every page before its own styles; the colours are in
`static/looks.css`, one set per look.

- **Spacing:** a 4px base: 4, 8, 12, 16, 24, 32, 48. Space inside a group is smaller than the space
  between groups.
- **Control heights:** 44px (the minimum, chips and small actions), 52px (standard buttons and inputs),
  60px (primary actions on the staff desk and phone sheets).
- **Guest phone:** one column, 560px at most, 16px side padding, sticky search, the first ticket full size
  and the rest compact.
- **Staff desk (laptop first):** from 1024px three columns (on stage | running order | tonight) with no page
  scroll on the Tonight tab; 700 to 1023px two columns; under 700px one column with the tabs as a bottom bar.
  Tabs: Tonight, Songs, Setup. Settings never sit above the night's work.
- **TV:** a 16:9 stage inside 5% safe margins. The lyric block owns the centre; room information (singer,
  song, next, join code) lives in the bottom bar and the top-right corner and never covers the words.

## Elevation & Depth

Flat and tonal. Two levels only: **panel** (the surface colour, no shadow) and **overlay** (dialogs, sheets
and toasts: `0 10px 30px #0008` with a `#000a` backdrop). On the TV, depth comes from the outline around
the lyrics and the line-up panel (`color-mix(in srgb, var(--bg) 88%, transparent)` with a 6px blur).
Text on the panel reads at 7:1 or more over the blackest and the whitest backdrop, in every look.

## Shapes

- **Radii:** 8px for the ticket and thumbnails, 14px for panels, inputs and toasts, a full pill for buttons,
  chips and badges. Dialogs on phones are bottom sheets with 18px top corners.
- **The ticket stub:** paper colour, 8px radius, a semicircle notch cut from each side with a mask, and a
  dashed tear line 80px from the left edge that separates the place number from the song.
- **QR codes:** white tile, a four-module quiet zone, a label above them on the TV.

## Components

Motion everywhere: 120ms (state change of a control), 200ms (toast, sheet, chip), 400ms (scene changes on
the TV) on one ease, `cubic-bezier(.2, .7, .2, 1)`. Phones and the staff desk honour reduced motion; the
TV follows its own staff setting (full, calm, still) instead of the PC's.

### Buttons
- **Primary:** accent fill, dark text, pill, 52px (60px for the main action of a sheet or the desk).
- **Ghost:** 2px accent border, accent text, transparent fill.
- **Destructive:** two taps. The first arms it (Stage Red fill, white text, the label names who or what),
  the second acts; it disarms after a few seconds. On the desk the confirm is an inline row with Cancel.
- **Hover / focus:** brightness 1.15 on hover; a 3px focus ring in the accent with a 2px offset (inset on
  segmented controls).

### Chips (song shelves, language switch)
Pill, 44px, 2px resting border; selected chips fill with the accent. On phones the shelf scrolls sideways
with a fade at the right edge; with a mouse it wraps.

### Ticket (the signature)
See Shapes. Place number in 2.2rem bold Atkinson on the stub; song in the display face; wait and readiness
in bold body text; a 6px progress bar while the song is being made. "Next" fills the whole ticket with the
accent and says the truth about readiness.

### Inputs
52px or taller, 14px radius, 2px border in the muted colour, surface fill; the border turns accent on focus
and a 3px outline is drawn for keyboard focus. The search box is sticky at the top of the guest page.

### Toasts
Bottom of the screen, 528px at most, paper colour (Error Paper for failures), bold text. Success messages
fade after a time based on their length; errors stay until dismissed.

### TV scenes
Lobby (venue name, join code, line-up), call-up (the marquee name, a countdown ring), singing (title card,
lyrics, bottom bar, corner code), applause, and the interlude between songs. Each is a full-screen layer.
A dance-along takes over the lobby, not a scene of its own: three dancers over the whole screen, one in front, the move's name big at the bottom left,
the next move at the bottom right, the join code at the top right. The room mirrors the one in front, whose two hands leave
light trails in two colours. People and characters stand together; no character is made of plain balls and tubes, and none has a real
person's face. The venue's look colours the lights, not the dancers. In a freeze the camera goes around them, the
edges turn cold and the screen says one word.
Song backdrops sit under all of them, at full brightness behind the lyrics too.
The title card names the singer first, then the song. A new lyric line fades in within 150ms and never
slides. Calm and still take out everything that slides, jumps, bursts or grows; fades stay, and every
word, name and code is still shown (codes at their larger size at once).

## Do's and Don'ts

### Do:
- **Do** give each screen one dominant thing: the ticket, the running order or the marquee name.
- **Do** show status in words and colour together ("being made, about 4 minutes", not a coloured dot).
- **Do** show real numbers: measured waits, real counts of cheers and songs. Nothing invented.
- **Do** keep the venue's name, accent and title face on every screen in every look.
- **Do** use tokens from this file; add a token here first when a screen needs something new.
- **Do** keep every TV scene readable from the back of the room: nothing informative under 3.2vh.

### Don't:
- **Don't** use identical cards for unlike things, or nest cards in cards.
- **Don't** put settings above the night's work on the staff page.
- **Don't** set text below 13px on a phone or the desk, or below 3.2vh on the TV.
- **Don't** let a song theme override the venue's accent or name font outside the song scene.
- **Don't** flash: brightness may rise at most 12% on a beat, never more than three flashes a second.
- **Don't** put a raw colour, size or radius inside a component, or inline styles and scripts in a page.
