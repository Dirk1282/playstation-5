"""Optionaler PSN-Cloud-Teil: Präsenz (laufendes Spiel, Online-Status) jede Minute, Trophäen/Profil alle 15 Minuten.

The latest trophy (three more requests) is only fetched when the trophy counts changed since the last fetch.
Additional PSN profiles (#3, config subentries) are read the same way with the owner's token, in the same round:
presence every minute, trophies and profile every 15th round. What Sony does not show for a profile (not friends,
privacy settings) only makes that profile's matching entities unavailable and is logged once per change.

A failed request does not count right away: the last values stay until FAILED_ROUNDS rounds in a row failed. Trophies
and profile fail on their own, so the game and the online status keep working while only Sony's trophy service is down.

Fällt die Cloud aus, bleiben nur diese Entitäten unbekannt – Steuerung und An/Aus laufen lokal weiter.
Das Erneuerungs-Token läuft fest ~10 Tage nach dem NPSSO-Tausch ab (die stündliche Erneuerung verlängert nicht, live
13.–25.10.2026). Darum bleibt das NPSSO gespeichert und liefert kurz vor Ablauf selbst ein neues. Erst wenn Sony das
NPSSO ablehnt (oder keins gespeichert ist), meldet eine Reparatur mit Einfügefeld das neue NPSSO an.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from datetime import timedelta
import logging
import time
from typing import TYPE_CHECKING, Any

import aiohttp
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    CONF_ACCOUNT_ID,
    CONF_PSN_ACCOUNT_ID,
    CONF_PSN_EXPIRES,
    CONF_PSN_NPSSO,
    CONF_PSN_TOKEN,
    DOMAIN,
    SUBENTRY_PROFILE,
)
from .psn import (
    PSNClient,
    PSNError,
    PSNNotVisibleError,
    PSNTokenError,
    async_account_id_for_token,
    async_token_from_npsso,
    clean_npsso,
)

if TYPE_CHECKING:
    from .coordinator import PS5ConfigEntry

_LOGGER = logging.getLogger(__name__)

CLOUD_INTERVAL = timedelta(seconds=60)
# Trophäen und Profil ändern sich selten: jede 15. Runde
SLOW_EVERY = 15
# So früh vor Ablauf des Erneuerungs-Tokens erscheint die Reparatur (ohne gespeichertes NPSSO)
WARN_BEFORE = 7 * 24 * 3600
# So früh holt das gespeicherte NPSSO ein neues Erneuerungs-Token; lehnt Sony es ab, erscheint die Reparatur
RENEW_BEFORE = 3 * 24 * 3600
# With a stored NPSSO the repair only appears this late when Sony cannot be reached (it may still work by then)
WARN_BEFORE_RETRYING = 24 * 3600
# Pause after a failed NPSSO exchange, so a block or rate limit at Sony is not answered with a request every minute
RENEW_RETRY = 15 * 60
# So many failed rounds in a row (one a minute) until the last values no longer count
FAILED_ROUNDS = 3
SSO_URL = "https://ca.account.sony.com/api/v1/ssocookie"


def psn_session(hass: HomeAssistant, *, auto_cleanup: bool = True) -> aiohttp.ClientSession:
    """Own session without a cookie jar for everything that talks to Sony.

    Sony sets cookies when an NPSSO is exchanged. In HA's shared session they would stay, and aiohttp lets a stored
    cookie win over the `Cookie` header we send: a later exchange (new NPSSO from the repair, a second console with
    another account) would quietly use the old login. With auto_cleanup HA detaches the session when the entry is
    unloaded (created during setup) or HA stops; without it the caller has to call `detach()`.
    """
    return async_create_clientsession(hass, auto_cleanup=auto_cleanup, cookie_jar=aiohttp.DummyCookieJar())


async def async_exchange_npsso(hass: HomeAssistant, npsso: str) -> tuple[str, dict[str, Any]]:
    """NPSSO → (account ID, token answer), on a session of its own (setup, options, repair)."""
    session = psn_session(hass, auto_cleanup=False)
    try:
        token = await async_token_from_npsso(session, npsso)
        account_id = await async_account_id_for_token(session, str(token["access_token"]))
    finally:
        session.detach()
    return account_id, token


def issue_id(entry_id: str) -> str:
    return f"psn_token_{entry_id}"


# Parts of Sony's data, so a profile can hide one of them without the others (#3)
PART_PRESENCE = "presence"
PART_TROPHIES = "trophies"
PART_PROFILE = "profile"


@dataclass(frozen=True, slots=True)
class PSNProfile:
    """An additional PSN profile of the console (config subentry, #3)."""

    subentry_id: str
    account_id: str
    title: str


def profiles_of(entry: PS5ConfigEntry) -> list[PSNProfile]:
    return [
        PSNProfile(sub.subentry_id, str(sub.data[CONF_ACCOUNT_ID]), sub.title)
        for sub in entry.subentries.values()
        if sub.subentry_type == SUBENTRY_PROFILE
    ]


def live_profiles(entry: PS5ConfigEntry, profiles: list[PSNProfile]) -> list[PSNProfile]:
    """Profiles whose subentry still exists: one removed while the setup runs gets no entities (a reload follows)."""
    return [profile for profile in profiles if profile.subentry_id in entry.subentries]


@dataclass(slots=True)
class PSNData:
    presence: dict[str, Any] = field(default_factory=dict)
    trophies: dict[str, Any] = field(default_factory=dict)
    profile: dict[str, Any] = field(default_factory=dict)
    # Most recently earned trophy and the trophy counts it was fetched for (only fetched again when they change)
    latest_trophy: dict[str, Any] = field(default_factory=dict)
    latest_for: dict[str, Any] | None = None
    # Owner's data only: the additional profiles by account ID, each in the same shape (#3)
    profiles: dict[str, PSNData] = field(default_factory=dict)
    # Additional profile only: parts Sony refuses to show
    hidden: set[str] = field(default_factory=set)
    # Trophies and profile: failed rounds in a row by part (old values kept)
    part_failures: dict[str, int] = field(default_factory=dict)
    # Additional profile only: failed rounds in a row of the whole profile (old values kept)
    failures: int = 0

    @property
    def failed(self) -> bool:
        return self.failures >= FAILED_ROUNDS

    def shows(self, part: str) -> bool:
        """Whether the values of this part count: not hidden, and not failing for too long or from the start."""
        failures = self.part_failures.get(part, 0)
        return part not in self.hidden and failures < FAILED_ROUNDS and (not failures or bool(getattr(self, part)))

    @property
    def game(self) -> dict[str, Any]:
        titles = self.presence.get("gameTitleInfoList") or []
        return dict(titles[0]) if titles else {}

    @property
    def platform(self) -> str | None:
        return (self.presence.get("primaryPlatformInfo") or {}).get("platform")

    @property
    def playing_on_ps5(self) -> bool:
        """A game on the PS5. Not tied to onlineStatus: with "appear offline" Sony still lists the running game but
        reports "offline" (#1), so whether the console is on comes from the local status (callers check it)."""
        info = self.presence.get("primaryPlatformInfo") or {}
        return bool(self.game) and str(info.get("platform", "")).upper() == "PS5"

    @property
    def on_ps5(self) -> bool:
        """Online on a PS5, or a game on a PS5 while "appear offline" hides the status (additional profiles)."""
        info = self.presence.get("primaryPlatformInfo") or {}
        online = str(info.get("onlineStatus", "")).lower() == "online"
        return str(info.get("platform", "")).upper() == "PS5" and (online or self.playing_on_ps5)

    @property
    def cover_url(self) -> str | None:
        game = self.game
        return game.get("conceptIconUrl") or game.get("npTitleIconUrl") or None

    @property
    def avatar_url(self) -> str | None:
        avatars = self.profile.get("avatars") or []
        order = {"xl": 0, "l": 1, "m": 2, "s": 3}
        best = min(avatars, key=lambda a: order.get(str(a.get("size", "")).lower(), 9), default=None)
        return best.get("url") if best else None


class PSNCoordinator(DataUpdateCoordinator[PSNData]):
    def __init__(self, hass: HomeAssistant, entry: PS5ConfigEntry, profiles: list[PSNProfile] | None = None) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=f"{DOMAIN}_psn", update_interval=CLOUD_INTERVAL)
        self._entry = entry
        # Created during setup, so HA detaches it again when the entry is unloaded
        self._session = psn_session(hass)
        self.client = PSNClient(
            self._session,
            str(entry.data[CONF_PSN_ACCOUNT_ID]),
            str(entry.data[CONF_PSN_TOKEN]),
            self._save_token,
            hass.config.language,
            hass.config.country or ("DE" if hass.config.language.startswith("de") else None),
        )
        self.client.refresh_expires_at = entry.data.get(CONF_PSN_EXPIRES)
        # Additional profiles (#3), fixed while the entry is loaded: a changed subentry reloads it
        self.profiles = profiles_of(entry) if profiles is None else profiles
        self._round = 0
        # Sony hat das gespeicherte NPSSO abgelehnt: bis zum nächsten Laden nicht erneut versuchen
        self._npsso_rejected = False
        # No new NPSSO exchange before this time (monotonic), after one that did not get through
        self._renew_not_before: float | None = None
        # Failed rounds in a row
        self._failures = 0

    @callback
    def _save_token(self, token: dict[str, Any]) -> None:
        """Neuestes Erneuerungs-Token im Eintrag ablegen (ohne Neuladen)."""
        data = dict(self._entry.data)
        if (
            data.get(CONF_PSN_TOKEN) == token["refresh_token"]
            and data.get(CONF_PSN_EXPIRES) == token["refresh_expires_at"]
        ):
            return
        data[CONF_PSN_TOKEN] = token["refresh_token"]
        data[CONF_PSN_EXPIRES] = token["refresh_expires_at"]
        self.hass.config_entries.async_update_entry(self._entry, data=data)

    def _issue(self, *, expired: bool) -> None:
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            issue_id(self._entry.entry_id),
            is_fixable=True,
            severity=ir.IssueSeverity.ERROR if expired else ir.IssueSeverity.WARNING,
            translation_key="psn_token_expired" if expired else "psn_token_expiring",
            translation_placeholders={"name": self._entry.title, "sso_url": SSO_URL},
            data={"entry_id": self._entry.entry_id},
        )

    @property
    def _can_renew(self) -> bool:
        return bool(self._entry.data.get(CONF_PSN_NPSSO)) and not self._npsso_rejected

    async def _async_renew(self, *, force: bool = False) -> bool:
        """Mit dem gespeicherten NPSSO ein neues Erneuerungs-Token holen, wenn das alte bald (oder schon) abläuft.

        With force (the old token is already dead) an unreachable Sony is raised as PSNError: the NPSSO may well be
        fine, so this must not end in a repair that asks for a new one.
        """
        if not self._can_renew:
            return False
        expires = self.client.refresh_expires_at
        if not force and (expires is None or expires - time.time() > RENEW_BEFORE):
            return False
        if self._renew_not_before is not None and time.monotonic() < self._renew_not_before:
            if force:
                raise PSNError("NPSSO exchange failed, next attempt in a few minutes")
            return False
        try:
            token = await async_token_from_npsso(self._session, str(self._entry.data[CONF_PSN_NPSSO]))
        except PSNTokenError:
            _LOGGER.warning("%s: Sony rejected the stored NPSSO token, a repair asks for a new one", self._entry.title)
            self._npsso_rejected = True
            return False
        except PSNError as err:
            _LOGGER.debug("PSN renewal via NPSSO failed, retrying in %s s: %s", RENEW_RETRY, err)
            self._renew_not_before = time.monotonic() + RENEW_RETRY
            if force:
                raise
            return False
        self._renew_not_before = None
        self.client.store(token)
        return True

    async def _async_fetch(self, old: PSNData | None) -> PSNData:
        slow = old is None or self._round % SLOW_EVERY == 0
        data = await self._async_fetch_account(None, old, slow=slow)
        for profile in self.profiles:
            previous = old.profiles.get(profile.account_id) if old else None
            data.profiles[profile.account_id] = await self._async_fetch_profile(profile, previous, slow=slow)
        return data

    async def _async_fetch_account(self, account_id: str | None, old: PSNData | None, *, slow: bool) -> PSNData:
        """One account's data: the owner's (None) or an additional profile's, with the same requests."""
        data = PSNData()
        try:
            data.presence = await self.client.presence(account_id)
        except PSNNotVisibleError:
            if account_id is None:
                raise  # the owner's own data: a real error as before
            data.hidden.add(PART_PRESENCE)
        data.trophies = await self._slow_part(data, old, PART_TROPHIES, self.client.trophies, account_id, slow=slow)
        data.profile = await self._slow_part(data, old, PART_PROFILE, self.client.profile, account_id, slow=slow)
        if PART_TROPHIES in data.part_failures:
            if old is not None:
                data.latest_trophy, data.latest_for = old.latest_trophy, old.latest_for
        elif PART_TROPHIES not in data.hidden:
            fetched = old is None or slow or PART_TROPHIES in old.part_failures
            await self._async_latest_trophy(data, old, slow=fetched, account_id=account_id)
        return data

    async def _slow_part(
        self,
        data: PSNData,
        old: PSNData | None,
        part: str,
        request: Callable[[str | None], Awaitable[dict[str, Any]]],
        account_id: str | None,
        *,
        slow: bool,
    ) -> dict[str, Any]:
        """Trophies or profile: fetched in a slow round or after a failure, otherwise the old values stay.

        A failure only counts for this part. Sony refusing it hides the part of an additional profile.
        """
        before: dict[str, Any] = getattr(old, part) if old is not None else {}
        failures = old.part_failures.get(part, 0) if old is not None else 0
        if old is not None and not slow and not failures:
            data.hidden |= old.hidden & {part}
            return before
        try:
            result = await request(account_id)
        except PSNTokenError:
            raise
        except PSNError as err:
            if account_id is not None and isinstance(err, PSNNotVisibleError):
                data.hidden.add(part)
                return {}
            data.part_failures[part] = failures + 1
            if old is not None:
                data.hidden |= old.hidden & {part}
            if failures + 1 == FAILED_ROUNDS:
                _LOGGER.warning("%s: PSN %s not available: %s", self._entry.title, part, err)
            else:
                _LOGGER.debug("PSN %s not available, retrying next round: %s", part, err)
            return before
        if failures >= FAILED_ROUNDS:
            _LOGGER.info("%s: PSN %s available again", self._entry.title, part)
        return result

    async def _async_fetch_profile(self, profile: PSNProfile, old: PSNData | None, *, slow: bool) -> PSNData:
        """An additional profile; its failure never fails the owner's data or the other profiles."""
        try:
            # After a failed round the trophy part is fetched again right away instead of waiting for the next slow one
            data = await self._async_fetch_account(
                profile.account_id, old, slow=slow or (old is not None and old.failures > 0)
            )
        except PSNTokenError:
            raise  # the owner's login, handled like the owner's own requests
        except PSNError as err:
            _LOGGER.debug("PSN profile %s not available, retrying next round: %s", profile.title, err)
            # Keep the last values; the entities show unavailable once too many rounds in a row failed
            return replace(old, failures=old.failures + 1) if old is not None else PSNData(failures=FAILED_ROUNDS)
        self._log_hidden(profile, old.hidden if old is not None else set(), data.hidden)
        return data

    def _log_hidden(self, profile: PSNProfile, before: set[str], now: set[str]) -> None:
        """Log once when Sony starts or stops showing a part of a profile, not every round."""
        if newly := now - before:
            _LOGGER.warning(
                "%s: Sony does not show the %s of the PSN profile %s to this console's account. The two accounts "
                "must be PSN friends, and the profile's privacy settings must let friends see it",
                self._entry.title,
                ", ".join(sorted(newly)),
                profile.title,
            )
        if again := before - now:
            _LOGGER.info(
                "%s: Sony shows the %s of the PSN profile %s again",
                self._entry.title,
                ", ".join(sorted(again)),
                profile.title,
            )

    async def _async_latest_trophy(
        self, data: PSNData, old: PSNData | None, *, slow: bool, account_id: str | None = None
    ) -> None:
        """Fetch the latest trophy (three requests) only in a trophy round and only when the counts changed since
        the last successful fetch, or nothing is known yet. A failed fetch is retried in the next trophy round."""
        counts = dict(data.trophies.get("earnedTrophies") or {})
        if old is not None and (not slow or old.latest_for == counts):
            data.latest_trophy, data.latest_for = old.latest_trophy, old.latest_for
            return
        try:
            data.latest_trophy = await self.client.latest_trophy(account_id)
        except PSNTokenError:
            raise
        except PSNError as err:
            # Keep the last known one; latest_for stays None, so the next trophy round tries again
            _LOGGER.debug("Latest trophy not available, retrying next round: %s", err)
            if old is not None:
                data.latest_trophy = old.latest_trophy
            return
        data.latest_for = counts

    async def _async_update_data(self) -> PSNData:
        await self._async_renew()
        try:
            try:
                data = await self._async_fetch(self.data)
            except PSNTokenError:
                # Schon abgelaufen (z. B. HA lange aus): einmal über das NPSSO retten
                if not await self._async_renew(force=True):
                    raise
                data = await self._async_fetch(self.data)
        except PSNTokenError as err:
            self._failures = 0
            self._issue(expired=True)
            raise UpdateFailed(translation_domain=DOMAIN, translation_key="psn_expired") from err
        except PSNError as err:
            self._failures += 1
            if self.data is not None and self.last_update_success and self._failures < FAILED_ROUNDS:
                _LOGGER.debug("PSN not reachable, keeping the last values: %s", err)
                return self.data
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="psn_unreachable",
                translation_placeholders={"error": str(err)},
            ) from err
        self._failures = 0
        expires = self.client.refresh_expires_at
        # With a usable NPSSO the renewal keeps trying while Sony is not reachable: no repair before the last day.
        # A rejected NPSSO is asked for at once (the renewal only starts RENEW_BEFORE the expiry).
        warn_before = WARN_BEFORE_RETRYING if self._can_renew else WARN_BEFORE
        if expires is not None and expires - time.time() < warn_before:
            self._issue(expired=False)
        else:
            ir.async_delete_issue(self.hass, DOMAIN, issue_id(self._entry.entry_id))
        self._round += 1
        return data


def cloud_data(account_id: str, token: dict[str, Any], npsso: str) -> dict[str, Any]:
    """Entry fields of the PSN cloud from a fresh NPSSO exchange (options, repair and initial setup)."""
    expires_in = token.get("refresh_token_expires_in")
    return {
        CONF_PSN_ACCOUNT_ID: account_id,
        CONF_PSN_TOKEN: token["refresh_token"],
        CONF_PSN_EXPIRES: time.time() + float(expires_in) if expires_in else None,
        CONF_PSN_NPSSO: clean_npsso(npsso),
    }


async def async_activate(hass: HomeAssistant, entry: PS5ConfigEntry, npsso: str) -> None:
    """NPSSO → Erneuerungs-Token + Konto-ID im Eintrag speichern und neu laden (Optionen und Reparatur).

    Das NPSSO bleibt mit im Eintrag, damit die Integration später selbst neue Erneuerungs-Tokens holen kann.
    """
    account_id, token = await async_exchange_npsso(hass, npsso)
    data = {**entry.data, **cloud_data(account_id, token, npsso)}
    hass.config_entries.async_update_entry(entry, data=data)
    ir.async_delete_issue(hass, DOMAIN, issue_id(entry.entry_id))
    hass.config_entries.async_schedule_reload(entry.entry_id)


def deactivate(hass: HomeAssistant, entry: PS5ConfigEntry) -> None:
    data = {
        k: v
        for k, v in entry.data.items()
        if k not in (CONF_PSN_ACCOUNT_ID, CONF_PSN_TOKEN, CONF_PSN_EXPIRES, CONF_PSN_NPSSO)
    }
    hass.config_entries.async_update_entry(entry, data=data)
    ir.async_delete_issue(hass, DOMAIN, issue_id(entry.entry_id))
    hass.config_entries.async_schedule_reload(entry.entry_id)
