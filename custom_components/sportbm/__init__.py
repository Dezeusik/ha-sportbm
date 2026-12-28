from __future__ import annotations
from datetime import timedelta
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from .api import SportBMClient
from .const import CONF_COOKIE, CONF_PASSWORD, CONF_SCAN_MINUTES, DEFAULT_SCAN_MINUTES, DOMAIN
from .coordinator import SportBMCoordinator

PLATFORMS = ["sensor", "binary_sensor", "calendar"]


def _minutes(entry: ConfigEntry) -> int:
    return int(entry.options.get(CONF_SCAN_MINUTES, entry.data.get(CONF_SCAN_MINUTES, DEFAULT_SCAN_MINUTES)))


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    if CONF_PASSWORD in entry.data:  # stara wersja trzymała hasło – już niepotrzebne
        hass.config_entries.async_update_entry(entry, data={k: v for k, v in entry.data.items() if k != CONF_PASSWORD})
    cookies = entry.data.get(CONF_COOKIE)
    if not cookies:
        raise ConfigEntryAuthFailed("SportBM wymaga teraz ręcznego logowania – podaj ciasteczko sesji")
    client = SportBMClient(async_create_clientsession(hass), dict(cookies))
    coord = SportBMCoordinator(hass, client, entry.entry_id, _minutes(entry))

    @callback
    def _persist_cookies() -> None:
        cur = client.cookies()
        if (cur.get("sessionid") or cur.get("auth_token")) and cur != entry.data.get(CONF_COOKIE):
            hass.config_entries.async_update_entry(entry, data={**entry.data, CONF_COOKIE: cur})

    entry.async_on_unload(coord.async_add_listener(_persist_cookies))
    await coord.async_config_entry_first_refresh()
    _persist_cookies()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coord
    entry.async_on_unload(entry.add_update_listener(_options_updated))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return ok


async def _options_updated(hass: HomeAssistant, entry: ConfigEntry) -> None:
    coord = hass.data[DOMAIN].get(entry.entry_id)
    new = timedelta(minutes=_minutes(entry))
    if coord is None or coord.update_interval == new:  # zapis odświeżonego ciasteczka – nic nie rób
        return
    coord.update_interval = new
    await coord.async_request_refresh()
