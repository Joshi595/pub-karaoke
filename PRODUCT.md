# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

- **Staff:** the venue's owner or a bartender, mostly at the karaoke laptop or PC beside the TV (keyboard and
  mouse, 1366x768 or larger), sometimes on a phone away from it. Interrupted constantly, in a dark, loud room.
  Their job: keep the night running fairly without sitting at the computer.
- **Guests:** a phone in one hand, often a first-timer who arrived by scanning a code on the TV or a table card.
  Screens 320 to 430 px wide. Their job: find a song, put their name down, and know when they are on.
- **The room:** reads the TV from close up to about 8 m; at the reference venue guests mostly stand close to a
  50-inch TV. The singer holds a microphone and cannot touch anything.

## Product Purpose

Pub Karaoke lets a venue run a fair karaoke night on its own PC and TV, with nobody needed at the computer to
manage it. Guests pick songs on their phones; the TV calls each singer, plays the song and shows the words in
time; staff fix anything from the staff page. Success: the night runs itself, every singer gets their turn in a
fair order, and the room is never left silent or confused.

## Positioning

Free and self-hosted on the venue's own PC. Songs are made on demand from the whole song list (vocals removed,
words timed one by one by ear), so a guest's song does not need to be in a pre-bought library. The queue is fair
by design: whoever asks first sings first, and nobody sings twice in a row while someone else is ready.

## Operating Context

- One PC runs everything: the app, the song maker and the TV page (on HDMI), or a laptop at the TV linked to it.
- Guests reach it over the venue's Wi-Fi or a free internet link whose address changes at each start; the TV
  and printed table cards carry the join code.
- The reference venue's PC has built-in graphics only (Intel UHD 750) and makes a new song in 4 to 7 minutes on
  the processor. It is switched off after closing.
- Nights can be quiet (about 30 songs) with long gaps between singers.
- Staff print table cards and a staff sheet from the app.

## Capabilities and Constraints

- Plain web pages with classic scripts and no build step. A strict content security policy: no inline script or
  style, no `eval`, no WebAssembly.
- Pages: guest phone (`/`), staff (`/admin`), TV (`/tv`, this PC only), print (`/print`, this PC only).
- Venue settings are edited on the staff page or in `settings.json` on the PC; the PIN only in the file.
- Everything a venue sees is in English and German today; Spanish and French are planned, chosen per venue.
- The venue's own name, logos and special nights live only in its settings, never in the code.

## Brand Commitments

- Five looks: stage (default), pub, neon, daylight, halloween. A venue adds its own name, logos, accent colour
  and icon, and can plan special nights with their own look.
- The song ticket on the guest page is the product's signature.
- Plain, friendly words; a look can have its own voice on the screens.

## Evidence on Hand

- Demo venue with made-up songs: `python tests/demo_venue.py --preset busy`.
- Screenshots in `docs/screenshots/`. No customer quotes, ratings or usage figures exist; none may be invented.

## Product Principles

1. The singer never loses their place: a song that fails, a singer who isn't ready, a phone that is lost all
   keep the turn.
2. The room always knows who is next and how to join.
3. Staff fix anything in two actions, and nothing fails silently.
4. The venue's own look survives on every screen.
5. The room is never left silent while the night is on.

## Accessibility & Inclusion

WCAG 2.2 AA on the guest and staff pages (contrast, keyboard, screen readers, 200% text, reduced motion). The TV
is sized for reading across a room: nothing informative under 3.2% of the screen's height.
