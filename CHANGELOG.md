# Changelog

## Unreleased

- **Changed:** The PSN cloud is only asked every minute while the console is on. In rest mode or off it is asked every
  15 minutes, starting 5 minutes after switching off, which also means far fewer DNS queries for `m.np.playstation.com`.
  Switching on asks at once. While this console is not on, the online status and playing on another device show up to
  15 minutes later.

## 26.12.5 – 14.12.2026

- **New:** Dashboard card "PlayStation 5", included in the integration: running game with cover, player and power
  button, play time with the daily limit, trophies and the added profiles. Choose it with "Add card"; it finds the
  console's entities by itself and needs no other cards. English and German, light and dark.
- Tests for the card: served and loaded with the frontend, its entity keys and texts are complete.

## 26.12.4 – 14.12.2026

- **New:** Sensor "Active player": who is on the console, your own account or an added PSN profile. Game, cover, media
  player and the play time per game of the console now follow that player. Before, they stayed empty when somebody
  else than the console's account was playing.
- **New:** Daily limit for the console and for each added profile: a number to set it (0 = none), the sensor "Play time
  left today" and the binary sensor "Daily limit reached". Nothing is switched off by itself, see the blueprints.
- **New:** Blueprints: TV input, daily limit (warning, grace period, rest mode) and bedtime.
- **New:** Event "Trophy earned" for each new trophy, with the grade as event type. While a game runs, the trophy counts
  are read every minute instead of every 15 minutes, so the event and "Latest trophy" follow quickly.
- **New:** Sensor "Total play time in game": Sony's own hours in the running or last played game, with the ten last
  played games as attribute.
- **New:** Sensor "Trophy progress in game" in percent.
- **New:** Sensors "Play time this month", "On since" and "Last session".
- **Changed:** If Sony's trophy or profile service is down for longer, it is only asked every 15 minutes.
- **Fix:** A problem at Sony no longer looks like a rejected NPSSO token. Outages, blocks and rate limits (HTTP 403,
  429, 5xx) are retried every 15 minutes with the stored token; a repair asks for a new one when Sony really rejects
  it, or on the last day before the login expires if Sony could not be reached until then.
- **Fix:** A short outage of the PSN cloud no longer interrupts the running game, the media player state and the play
  time of the profiles. The last values stay until three rounds (about three minutes) in a row failed.
- **Fix:** If only Sony's trophy or profile service is down, the game and the online status keep working, for the
  console's account and for added profiles.
- **Fix:** A short network dropout no longer switches the console to "off" and back to "on", which triggered
  automations. It counts as off after three unanswered status queries in a row (about 15 to 20 seconds). Rest mode is
  still shown right away.
- **Changed:** Switching on a console that does not answer, without a wake entity, is now an error that says why.
  Before, the switch showed "on" for 45 seconds although nothing started. The network wake-up is still sent.
- **Fix:** The PS5 refusing the rest mode session because Remote Play is busy is retried instead of asking for a new
  pairing.
- **Fix:** Pairing could fail with the right PIN when the PS5's answer arrived in several pieces or its encrypted part
  happened to contain a line break.
- **Fix:** The installed system software stays known when Home Assistant starts while the console is fully off, and the
  device shows a new version without a reload.
- **Fix:** Game titles are requested in the language and country of Home Assistant instead of always in German.
- Tests for all of the above.

## 26.12.3 – 10.12.2026

- **New:** Wake entity for a console that is fully off. Wake-up over the network only works from rest mode. Under
  **Configure** you can now choose a button or a script that can start the console when it is fully off, for example
  the button of a Bluetooth wake integration. Switching the console on (power switch or media player) presses it
  whenever the console does not answer the status query; from rest mode the network wake-up is used as before. The
  switch then shows "on" for up to two minutes while the console starts. A wake entity that is unavailable or
  deleted gives an error that names it. Refs #4
- Tests: wake entity from fully off (button, script), not used from rest mode, unavailable or wrong kind, longer
  transition, option stored, emptied and kept when the PSN cloud is switched on or off. Refs #4

## 26.12.2 – 03.12.2026

- **Fix:** A new address for the console (found via DHCP, entered during setup or in "Reconfigure") now reloads the
  entry through its update listener instead of from the config flow. Home Assistant reports a flow that reloads an
  entry with an update listener itself ("has an update listener and should use it for scheduling a reload").
- Home Assistant 2026.12: device infos are built in one go instead of setting or unpacking them like a dict, which
  Home Assistant now reports as deprecated (it stops working in 2027.12).
- Tests: a new address from DHCP on a loaded entry and a new address via "Reconfigure" reload the entry without a
  report; no deprecation reports while setting up a console with a profile; the tests also run against Home
  Assistant 2026.12.

## 26.12.1 – 02.12.2026

- **New:** More PSN profiles per console, for families sharing a console and friends who play via Remote Play.
  "Add PSN profile" on the console's entry takes an online ID; the profile is read with the console's PSN login, so
  no second NPSSO is needed. Each profile gets its own device (connected via the console) with online status, last
  online, game with cover and platform, trophy level and counts, latest trophy, avatar, "On this PS5" and play time
  today and this week (counted while the console is on and the profile is on a PS5, per game while it plays one).
  The two accounts must be PSN friends and the profile's privacy settings must allow it; what Sony hides stays
  unavailable and is logged once, without a repair. Each profile costs one request a minute plus the trophy round
  every 15 minutes. Removing a profile also removes its device and play time. Refs #3
- Tests: adding, changing and removing profiles, hidden and failing profiles, request counts, play time per profile,
  diagnostics. Refs #3

## 26.11.5 – 28.11.2026

- **New:** Sensor "Latest trophy" with the name of the most recently earned trophy. Attributes: `description`,
  `grade` (platinum, gold, silver, bronze), `game`, `icon_url`, `earned_at` and `rarity` (share of players who
  earned it, in %); the trophy icon is the sensor's picture. It is fetched only when one of the trophy counts
  changed, so it costs no extra requests while nothing new is earned. Name and description come in the Home
  Assistant language. Refs #2

## 26.11.4 – 26.11.2026

- **Fix:** The current game and its cover also show while the PSN profile is set to "appear offline". Sony still
  lists the running game then, but reports the platform as offline, and the integration only took the game while
  it said online. Whether the console is on now comes from the local status alone, as it already did for the game
  sensor; the game cover follows it too, so it no longer stays up in rest mode. Refs #1
- **Fix:** The PSN cloud talks to Sony on a session of its own without a cookie store. Before, Sony's login cookies
  stayed in Home Assistant's shared web session and won over the NPSSO token sent with the next exchange: a new
  NPSSO pasted into the repair, or a second console with another PSN account, could quietly reach Sony as the old
  login.
- Tests: two NPSSO exchanges in a row against a local stand-in for Sony that sets the login cookie.

## 26.11.3 – 05.11.2026

- README and project page: new layout, shorter and easier to scan, with one table at the core. New title picture.

## 26.11.2 – 04.11.2026

- **Fix:** Turning the console on while rest mode is still being retried in the background (after the PS5 refused
  it) now stops those retries. Before, the next retry put the console back to sleep within up to 210 seconds
  (HACS review hacs/default#13227).
- Tests: turning on during the rest mode retries.

## 26.11.1 – 02.11.2026

- **New:** An NPSSO token pasted during setup also switches on the PSN cloud (game, trophies, online status) right
  away, so it no longer has to be entered a second time in the options. A box (ticked by default) decides; untick it
  and the token is only used to look up the account ID, as before. Existing entries and re-pairing stay unchanged.
- **New:** Play time sensors for parental limits: "Play time today" and "Play time this week" (from Monday) in
  minutes, counted locally from the time the console is on, so they also work without the cloud. With the PSN
  cloud there is also "Play time in game today", and the attribute `games` lists the minutes per game. A session
  that runs over midnight is split at midnight (Home Assistant's time zone), the counters survive restarts, and the
  time Home Assistant itself is down is not counted.
- **Fix:** If the PS5 no longer knows the link while rest mode is being retried in the background, Home Assistant
  now shows the console's real state right away (besides starting the re-pairing); before, "off" stayed for up to
  45 seconds and a wrong warning followed.
- README: "New" cards include 26.10.3 and play time, example automation for a daily limit; the project page shows
  the current version and news.
- Tests: play time (only while on, real state during a rest mode command, midnight split, midnight without a poll,
  new week on Monday, long gaps, restart on the same and a later day, clock behind at boot, in game with the PSN
  cloud), link deleted during the rest mode retries, cloud from setup (also across a PIN retry), re-pairing leaves the
  cloud alone.

## 26.10.3 – 25.10.2026

- **Fix:** The PSN cloud asked for a new NPSSO token every 3 days. Sony's refresh token runs out a fixed 10 days
  after it was issued (renewals do not extend it), and the repair showed up 7 days before. Home Assistant now keeps
  the NPSSO token and fetches a new refresh token by itself 3 days before expiry, also right after a long downtime.
  A repair only appears when Sony rejects the NPSSO (about every two months). Existing setups get the repair one
  last time, after that it renews itself.
- The diagnostics also redact the stored NPSSO token.
- Tests: renewal via NPSSO, rescue of an expired token, rejected and unreachable NPSSO, no early warning.

## 26.10.2 – 19.10.2026

- **Fix:** If the PS5 is switched off completely while the rest mode command is being retried (no answer on the
  network any more), Home Assistant stops sending right away; before, all attempts kept running and a wrong warning
  showed up at the end.
- Errors of Sony's update page (not reachable, no version number) are translated.
- Tests: error paths of the update page and "fully off" during the retries; fictitious online name in the test data.
- **Security:** The diagnostics now also redact the PSN account ID and the cloud's refresh token.
- **Fix:** "Re-pair" dropped the PSN cloud fields from the entry; the cloud had to be set up again afterwards.
- **Fix:** After a rest mode command the console did not accept, "off" stays while Home Assistant retries in the
  background (up to 210 s); before, the entity jumped back to "on" after 45 s and the log warned too early. A second
  "off" no longer starts a second retry chain.
- **Fix:** Unreadable answers from the PS5 (no HTTP, endless header) are a clean error instead of a crash.
- Setup no longer waits for Sony: the first cloud request and the update page run in the background (cloud entities
  are unavailable until the first answer).
- The device only reports its network connection with a real MAC address.
- README: entities are never "unavailable" (console off = off), background retries explained.
- Tooling: GitHub checks (ruff, mypy, translations, pytest with a coverage threshold, hassfest, weekly against the
  latest Home Assistant), `tools/pruefe-uebersetzungen.py`, `tools/next-version` from the shared template.

## 26.10.1 – 16.10.2026

- **New version numbers:** From now on the version counts **year.month.number of the release in that month**: `26.10.1` is the first release in October 2026, next month starts again at `.1` (for example `26.11.1`). The jump from `1.2.3` to `26.10.1` is intentional: Home Assistant recognises `26.10.1` as newer, and the update shows up as usual.

## 1.2.3 – 13.10.2026

- Avatar and game cover show a picture right after startup (instead of "unknown" until the first change).

## 1.2.2 – 13.10.2026

- Sturdier rest mode (found live): shortly after waking up the PS5 drops the session and then reports "Remote Play
  busy" (0x80108B10) for about a minute. Now: no error, Home Assistant retries in the background after 20/40/60/90 s.
- "Busy" no longer triggers re-pairing; only real pairing errors do (0x80108B02/0x80108B09).

## 1.2.1 – 13.10.2026

- Media player: rest mode counts as "off" (Home Assistant deprecated "standby"); rest mode and off are still told
  apart in the status sensor.

## 1.2.0 – 13.10.2026

- Optional PSN cloud (Configure → NPSSO): current game with cover (game sensor, media player, image), online status,
  last online, trophy level and progress, platinum/gold/silver/bronze, PS Plus, avatar, online ID. Only the refresh
  token is stored (replaced on every renewal); its expiry is a sensor, and a repair with an input field shows up
  7 days before and when it expires. Control stays local.
- Update entity "System software": installed (local) against the latest version on Sony's update page, with release
  notes. Home Assistant cannot install it; the PS5 does that itself in rest mode.
- Important: the PS5 does not report the current game locally (only the PS4 did); without the cloud the game sensor
  stays empty.

## 1.1.0 – 13.10.2026

- Look up the account ID with an NPSSO token (for everyone who does not know their PSN account ID); the token is not
  stored.
- Discovery also by MAC address (Sony prefix) and for known devices (IP change).

## 1.0.0 – 13.10.2026

First version: status, current game, wake-up, rest mode, locally over DDP/Remote Play; pairing with a PIN, DHCP
discovery, re-pair, reconfigure, diagnostics.
