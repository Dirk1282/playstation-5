<div align="center">

[![Version](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2FDirk1282%2Fplaystation-5%2Fmain%2Fcustom_components%2Fps5%2Fmanifest.json&query=%24.version&label=version&style=flat-square&color=0070D1&labelColor=111111)](https://github.com/Dirk1282/playstation-5/releases)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.9%2B-0070D1?style=flat-square&labelColor=111111&logo=homeassistant&logoColor=white)](https://www.home-assistant.io)
[![Marketplace](https://img.shields.io/badge/Marketplace-custom-0070D1?style=flat-square&labelColor=111111)](https://hacs.xyz)

<a href="https://github.com/SH1FT-W/playstation-5"><b>Original project</b></a>&emsp;<a href="#get-started">Get started</a>&emsp;<a href="#entities">Entities</a>&emsp;<a href="#card">Card</a>&emsp;<a href="#examples">Examples</a>&emsp;<a href="CHANGELOG.md">Changelog</a>

</div>

<br/>

> **This is a fork** of [SH1FT-W/playstation-5](https://github.com/SH1FT-W/playstation-5), modified by Dirk1282 since 14.12.2026. It adds an active player sensor, daily limits, a trophy event, sessions and blueprints, and rides out short outages. All changes are in the [changelog](CHANGELOG.md). Both use the domain `ps5`, so install only one of them. Please report problems with this fork here, not to the original project.

Your PS5 in Home Assistant, the way the PS App sees it at home: **on, rest mode or off, wake it up, send it to sleep.** Straight over your network, without cloud, MQTT or an extra app.

The PS5 does not tell the local network which game is running. If you want the game, trophies and online status too, add your PlayStation Network login. Control never goes through it.

## What you get

|  | Local | With PSN login |
|:--|:--:|:--:|
| On, rest mode or off, every 5 seconds | ✓ | ✓ |
| Wake up (about 5 seconds) and rest mode | ✓ | ✓ |
| Play time today, this week and this month, sessions | ✓ | ✓ |
| Daily limit with time left | ✓ | ✓ |
| System software update available | ✓ | ✓ |
| Dashboard card | ✓ | ✓ |
| Current game with cover | | ✓ |
| Who is playing | | ✓ |
| Play time per game, also Sony's total | | ✓ |
| Event for every new trophy, progress in the game | | ✓ |
| Trophies, online status, PS Plus, avatar | | ✓ |
| More PSN profiles (family, friends via Remote Play) | | ✓ |

**New in 26.11:** play time sensors for daily limits, and the PSN login can be switched on right in setup. Every change is in the [changelog](CHANGELOG.md).

<a id="get-started"></a><a id="install"></a><a id="set-up"></a>
## Get started

[![Open in the Marketplace](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Dirk1282&repository=playstation-5&category=integration)

Before you start, check three switches on the PS5: **Enable Remote Play**, and under **Power Saving > Features Available in Rest Mode** both **Stay Connected to the Internet** and **Enable Turning On PS5 from Network**. Without them it cannot be woken.

1. **Install it.** Use the button above, or add `https://github.com/Dirk1282/playstation-5` as a custom repository (type Integration) under **Settings > Marketplace** (called HACS before Home Assistant 2026.11). Download it and restart Home Assistant. If the original is installed, remove its download in the Marketplace first, but keep the PlayStation 5 entry under **Devices & services**: pairing and play time stay.
2. **Add the console.** It usually shows up under **Settings > Devices & services > Discovered**. If not, choose **Add integration > PlayStation 5**. It has to be on or in rest mode.
3. **Pair it.** On the PS5 open **Settings > System > Remote Play > Pair device** and enter the 8-digit PIN in Home Assistant.
4. **Your PSN account.** Enter the account ID if you know it (it is filled in when the PlayStation Network integration is set up). Otherwise paste an NPSSO token: sign in at playstation.com, open https://ca.account.sony.com/api/v1/ssocookie and copy the value after `npsso`. Leave **Also use the NPSSO token for the PSN cloud** ticked to switch on game, trophies and online status right away.

You can add the PSN login later under **three dots > Configure**. A new IP address is picked up by itself; if not, use **three dots > Reconfigure**.

<details>
<summary>Install by hand</summary>

1. Download the [latest release](https://github.com/Dirk1282/playstation-5/releases).
2. Copy `custom_components/ps5` into `/config/custom_components/` and restart Home Assistant.

</details>

<a id="entities"></a>
## Entities

IDs for a console named "PlayStation 5". Names are in English and German.

| Entity | Shows |
|:--|:--|
| `media_player.playstation_5` | Playing (with game and cover), on or off. Switches on and off. |
| `switch.playstation_5_power` | On = running, off = rest mode. The one for automations. |
| `sensor.playstation_5_status` | On, rest mode or off. A console that does not answer three times in a row (about 15 to 20 seconds) counts as off, never as an error. |
| `sensor.playstation_5_play_time_today`<br>`sensor.playstation_5_play_time_this_week`<br>`sensor.playstation_5_play_time_this_month` | Minutes the console was on. Today from midnight, the week from Monday, the month from the 1st. Kept across restarts. |
| `sensor.playstation_5_on_since`<br>`sensor.playstation_5_last_session` | When the console was switched on, and how many minutes it was on the last time (attributes `start`, `end`). A Home Assistant restart of up to 10 minutes does not end a session. |
| `number.playstation_5_daily_play_time_limit` | Daily limit in minutes, 0 = none. Only a value: [a blueprint](#blueprints) or your own automation switches off. |
| `sensor.playstation_5_play_time_left_today`<br>`binary_sensor.playstation_5_daily_limit_reached` | What is left of the limit (unknown without one), and whether it is used up. |
| `update.playstation_5_system_software` | Installed version against Sony's latest, with release notes. |

<details>
<summary>With the PSN login (20 entities)</summary>

| Entity | Shows |
|:--|:--|
| `sensor.playstation_5_active_player` | Who is playing: you or one of [your added profiles](#profiles). Attributes `game` and `players` (everybody PSN shows on a PS5). |
| `sensor.playstation_5_game` | Current game, attribute `title_id`. The game of the active player, so also that of an added profile. |
| `sensor.playstation_5_play_time_in_game_today` | Minutes in a game today, attribute `games` per game |
| `sensor.playstation_5_online_status`, `_last_online`, `_online_id` | Your PSN profile |
| `sensor.playstation_5_trophy_level`, `_trophy_level_progress` | Trophy level |
| `sensor.playstation_5_platinum_trophies`, `_gold_`, `_silver_`, `_bronze_trophies` | Trophy counts |
| `sensor.playstation_5_latest_trophy` | Latest earned trophy, attributes `description`, `grade`, `game`, `icon_url`, `earned_at`, `rarity` (earned rate in %) |
| `event.playstation_5_trophy_earned` | One event per new trophy. Event type is the grade (`platinum`, `gold`, `silver`, `bronze`), attributes `name`, `description`, `game`, `icon_url`, `earned_at`, `rarity`. About a minute after earning it, as soon as the console has synced it with PSN. |
| `sensor.playstation_5_trophy_progress_in_game` | Trophy progress in the current game (else the last played one) in %, attributes `game`, `earned`, `available` |
| `sensor.playstation_5_total_play_time_in_game` | Sony's own total in hours for the current game (else the last played one), attributes `game`, `play_count`, `first_played`, `last_played` and `games` (the ten last played). Read every 15 minutes. |
| `sensor.playstation_5_psn_login_expires` | When the current login token runs out |
| `binary_sensor.playstation_5_playstation_plus` | PS Plus active |
| `image.playstation_5_game_cover`, `image.playstation_5_avatar` | Cover and avatar |

</details>

<a id="card"></a>
## Dashboard card

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/card-dark.webp" />
  <img src="docs/images/card-light.webp" width="400" alt="The PlayStation 5 card: running game with cover, player and power button, play time with the daily limit, trophies and further players (invented data)" />
</picture>

The card comes with the integration, there is nothing else to install. Edit a dashboard, choose **Add card** and search for **PlayStation 5**. It finds the entities of the console by itself, also renamed ones, and follows your theme and language (English and German).

- **Top:** the running game with cover, who plays and since when. The power button wakes the console or puts it into rest mode.
- **Play time:** today, this week, this month. With a daily limit also what is left of it: the bar turns orange from 80 %, red when the limit is reached.
- **Trophies and players** need the PSN login and show your account's trophies and your [added profiles](#profiles). Without the login the card leaves these parts out.

A tap on a value opens its details. In the editor you can choose the console, change the name and hide play time, trophies or profiles. The same in YAML, every line but the first is optional:

```yaml
type: custom:ps5-card
name: Living room
show_play_time: true
show_trophies: true
show_profiles: false
```

If the card does not show up after an update, restart Home Assistant and reload the browser page (in the app: pull down to refresh).

<a id="profiles"></a>
## More PSN profiles

Children with their own accounts or friends who play via Remote Play: add each profile under **Settings > Devices & services > PlayStation 5 > Add PSN profile** with its online ID. It needs the PSN login of the console (see above), and the profile is read with that login, so no second NPSSO.

Each profile gets its own device next to the console with online status, last online, game (with `platform` and cover), trophy level and counts, latest trophy, trophy event, trophy progress and total play time in the game, avatar, and:

| Entity | Shows |
|:--|:--|
| `binary_sensor.<profile>_on_this_ps5` | The profile is online on a PS5 (or plays a game there) while this console is on |
| `sensor.<profile>_play_time_today`<br>`sensor.<profile>_play_time_this_week`<br>`sensor.<profile>_play_time_this_month` | Minutes counted by that same rule, attributes `in_game` and `games` per game. Same reset and restart rules as the console's play time. |
| `number.<profile>_daily_play_time_limit`<br>`sensor.<profile>_play_time_left_today`<br>`binary_sensor.<profile>_daily_limit_reached` | A daily limit of its own for each profile |

What Sony shows decides what you get:

- **The console's account and the profile must be PSN friends,** and the profile's privacy settings must let friends see its online status and trophies (on the PS5: **Settings > Users and Accounts > Privacy**). For a child account, set it in the family settings.
- What Sony hides stays **unavailable** in Home Assistant. The log says once which part is hidden, and again once it is visible. No repair, nothing else stops.
- PSN does not say which PS5 a profile is on. A friend on their own PS5 counts as "on this PS5" while yours happens to be on too. With "appear offline" a profile only counts while it plays a game.
- The console's active player, game and cover follow a profile only while your own account is not on a PS5. With several profiles, one that plays a game comes first. So a friend at home on their own PS5 can show up as active player while your console is on and you are not signed in.
- Each profile adds one request a minute (presence), one more while it plays (trophy counts) and a few every 15 minutes (trophies, profile, played games; the latest trophy and the progress only when something changed).
- Remove a profile with the three dots on its entry. Its device, entities and play time go with it.

<a id="wake-from-fully-off"></a>
## Wake from fully off

Sony's wake-up over the network only reaches a console in rest mode. If something else in Home Assistant can start your PS5 when it is fully off, for example the button of a Bluetooth wake integration such as [wakepsx-on-bt](https://github.com/FreeTHX/wakepsx-on-bt), or a script of your own, set it under **Settings > Devices & services > PlayStation 5 > Configure > Wake entity** (a button or a script).

- Switching the console on (power switch or media player) presses that entity whenever the console does not answer. In rest mode the network wake-up is used as before.
- The switch shows "on" for up to two minutes while the console starts, then the console's real state counts again.
- If the wake entity is unavailable or was deleted, switching on fails with a message that names it.
- This integration does not use Bluetooth itself. Empty the field to go back to rest mode only.

<a id="examples"></a><a id="blueprints"></a>
## Blueprints and examples

Ready-made automations: import one, pick your entities, done.

| Blueprint | Does | |
|:--|:--|:--|
| TV input | Switches the TV on and to the console when the PS5 starts; actions of your choice when it stops, only while the TV still shows it | [Import](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FDirk1282%2Fplaystation-5%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fps5%2Ftv_input.yaml) |
| Daily limit | Warns before the limit is used up, then rest mode after a grace period. For the console or for one profile. | [Import](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FDirk1282%2Fplaystation-5%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fps5%2Fdaily_limit.yaml) |
| Bedtime | Warning, rest mode at bedtime, and it stays off until the morning. Days of your choice. | [Import](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FDirk1282%2Fplaystation-5%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fps5%2Fbedtime.yaml) |

<details>
<summary>Announce a platinum trophy</summary>

```yaml
triggers:
  - trigger: event.received
    target:
      entity_id: event.playstation_5_trophy_earned
    options:
      event_type:
        - platinum
actions:
  - action: notify.persistent_notification
    data:
      title: Platinum!
      message: >-
        {{ trigger.to_state.attributes.name }} in {{ trigger.to_state.attributes.game }}
```

</details>

<details>
<summary>A longer limit at the weekend</summary>

```yaml
triggers:
  - trigger: time
    at: "00:00:00"
actions:
  - action: number.set_value
    target:
      entity_id: number.playstation_5_daily_play_time_limit
    data:
      value: "{{ 180 if now().weekday() >= 5 else 60 }}"
```

</details>

## Your data

- **Control stays at home.** Status, wake-up and rest mode go straight between Home Assistant and the console.
- **Your PSN login stays in Home Assistant** and is only sent to Sony's own servers. Sony's token runs out after 10 days, so Home Assistant fetches a new one 3 days before. You are only asked again when Sony rejects the NPSSO (about every two months).
- **Diagnostics leave out** pairing keys, tokens, account IDs, online IDs, IP and MAC address.

## Good to know

- Wake-up over the network works from rest mode only, not when the console is fully off. If something else in Home Assistant can wake it from fully off, set it as the wake entity, see [Wake from fully off](#wake-from-fully-off). Without one, switching on a console that does not answer fails with an error instead of showing "on".
- If the PS5 refuses rest mode (it does for about a minute after waking up), Home Assistant retries in the background and keeps showing off.
- No game launching or button presses. That would need a full Remote Play session.
- System updates are installed by the PS5 itself in rest mode. The update entity only shows that one is there.

<details>
<summary>Troubleshooting</summary>

- **"The PS5 is not waiting for pairing".** Keep **Pair device** open on the PS5 until Home Assistant is done.
- **Switching off asks for a new PIN.** The device was removed on the PS5 under Remote Play. Pair again.
- **Wake-up does nothing.** Check the three rest mode switches under [Get started](#get-started).
- **Cloud entities unavailable.** Sony has not been reachable for about three minutes or the login was rejected. A repair under **Settings > Repairs** only appears if you have to do something.
- **A profile's values unavailable.** Sony hides them: check friendship and privacy settings under [More PSN profiles](#profiles). The log names the hidden part.
- **Debug log:**

  ```yaml
  logger:
    logs:
      custom_components.ps5: debug
  ```

When you open an [issue](https://github.com/Dirk1282/playstation-5/issues), attach the diagnostics (**Settings > Devices & services > PlayStation 5 > three dots > Download diagnostics**). Never post your NPSSO token.

</details>

<details>
<summary>Remove</summary>

1. **Settings > Devices & services > PlayStation 5 > three dots > Delete**.
2. On the PS5, remove the device under **Settings > System > Remote Play**.
3. Remove the repository in the Marketplace (or delete `/config/custom_components/ps5`) and restart Home Assistant.

</details>

<details>
<summary>How it works</summary>

| Channel | Used for | How often |
|:--|:--|:--|
| DDP, UDP 9302 | Status and wake-up, like the PS App at home | every 5 seconds |
| Remote Play, TCP 9295 | Pairing once, then a short session that only sends rest mode | when switching off |
| PSN (optional) | Presence and game, trophy counts while playing; the rest every 15 minutes. Per account. | every minute |
| Sony's update page | Latest system software | every 6 hours |

The Remote Play handshake is re-implemented after [pyremoteplay](https://github.com/ktnrg45/pyremoteplay) by ktnrg45, and the key tables in `keys.py` are taken from it; pyremoteplay builds on [Chiaki](https://git.sr.ht/~thestr4ng3r/chiaki). The PSN sign-in uses the same public PS App client parameters as [PSNAWP](https://github.com/isFakeAccount/psnawp). Thanks for the groundwork. Details in [`NOTICE`](NOTICE), protocol notes in [`CLAUDE.md`](CLAUDE.md) (German).

</details>

<details>
<summary>Development</summary>

```bash
python -m pytest -q -p no:logging        # fake PS5 on localhost in tests/fake_ps5.py, no console needed
uvx ruff check . && uvx ruff format --check .
uvx mypy@2.3.1 --python-executable <venv>/bin/python
python tools/pruefe-uebersetzungen.py    # strings.json against translations/*.json
```

Test requirements: `pip install -r requirements_test.txt`. GitHub Actions runs the same checks plus HACS validation and hassfest. Quality scale: platinum, [self-assessed](custom_components/ps5/quality_scale.yaml).

</details>

## License

[GPLv3](LICENSE), because the Remote Play protocol and key tables come from pyremoteplay. Copyright 2026 SH1FT-W, changes in this fork by Dirk1282.

<sub>PlayStation 5 is an independent project, not affiliated with, endorsed or sponsored by Sony Interactive Entertainment. PlayStation, PS5 and PlayStation Network are trademarks or registered trademarks of Sony Interactive Entertainment Inc.</sub>

<br/>

<div align="center">
<a href="https://sh1ft-w.github.io"><img src="https://sh1ft-w.github.io/readme/footer.png" width="640" alt="All SH1FT-W projects"></a>
<br/>
<sub>More open source for Home Assistant and the Mac at <a href="https://sh1ft-w.github.io">sh1ft-w.github.io</a></sub>
<br/>
<sub>Like this project? Support its original author: <a href="https://buymeacoffee.com/sh1ft_w">Buy me a coffee</a></sub>
</div>
