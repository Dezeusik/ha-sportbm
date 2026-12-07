from __future__ import annotations
from datetime import timedelta
import logging
import re
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util
from . import parser as P
from .api import SportBMAuthError, SportBMClient
from .const import DAYS_AHEAD, DOMAIN, EVENT_MESSAGE, EVENT_NOTIFICATION

_LOGGER = logging.getLogger(__name__)


class SportBMCoordinator(DataUpdateCoordinator):
    def __init__(self, hass: HomeAssistant, client: SportBMClient, entry_id: str, minutes: int) -> None:
        super().__init__(hass, _LOGGER, name=DOMAIN, update_interval=timedelta(minutes=minutes))
        self.client = client
        self._store = Store(hass, 1, f"{DOMAIN}_{entry_id}")
        self._seen: dict | None = None

    async def _async_update_data(self):
        if self._seen is None:
            self._seen = await self._store.async_load() or {}
        c = self.client
        today = dt_util.now().date()
        try:
            players = P.players(await c.get_all("api/player/players/"))
            clubs = await c.get("api/player/projects/all/")
            evs = P.events(await c.get_all("api/player/event-attendances/", {
                "date_from": (today - timedelta(days=7)).isoformat(), "date_to": (today + timedelta(days=DAYS_AHEAD)).isoformat()}))
            pays = P.payments(await c.get_all("api/player/payment-occurrences/"))
            msgs = P.messages((await c.get("api/common/messages/", {"page_size": 20})).get("results"))
            unread = (await c.get("api/common/messages/unread/")).get("count")
            nots = P.notifications((await c.get("api/common/notifications/", {"page_size": 20})).get("results"))
            stats = {}
            for p in players:
                try:
                    stats[p["id"]] = await c.get(f"api/player/players/{p['id']}/attendances/stats/")
                except Exception:  # noqa: BLE001
                    stats[p["id"]] = {}
        except SportBMAuthError as e:
            raise ConfigEntryAuthFailed(str(e)) from e
        except Exception as e:  # noqa: BLE001
            raise UpdateFailed(str(e)) from e
        data = {"klub": (clubs[0].get("display_name") if isinstance(clubs, list) and clubs else None),
                "zawodnicy": {}, "treningi": evs, "platnosci": pays, "wiadomosci": msgs,
                "nieprzeczytane": unread, "powiadomienia": nots}
        for p in players:
            data["zawodnicy"][p["id"]] = {**p, "statystyki": stats.get(p["id"]) or {},
                                          "treningi": [e for e in evs if e["kto"] == p["klucz"]],
                                          "platnosci": [x for x in pays if x["kto"] == p["klucz"]]}
        self._fire(data)
        await self._store.async_save(self._seen)
        return data

    def _fire(self, data: dict) -> None:
        first = "init" not in self._seen
        for key, items, ev in (("nots", data["powiadomienia"], EVENT_NOTIFICATION), ("msgs", data["wiadomosci"], EVENT_MESSAGE)):
            known = set(self._seen.get(key, []))
            if not first:
                for it in reversed(items):
                    if it["id"] not in known and not (ev == EVENT_MESSAGE and it["przeczytana"]):
                        payload = {**it, "klub": data["klub"]}
                        if ev == EVENT_NOTIFICATION:
                            payload = self._enrich_name(payload, data)
                        self.hass.bus.async_fire(ev, payload)
            self._seen[key] = sorted(known | {it["id"] for it in items})[-500:]
        self._seen["init"] = True

    def _enrich_name(self, it: dict, data: dict) -> dict:
        """Dla powiadomień o obecności/nieobecności SportBM bywa pomijane imię zawodnika
        w treści — dokładamy je, dopasowując wydarzenie i termin do rekordu frekwencji."""
        try:
            akcja = it.get("akcja") or ""
            tresc = it.get("tresc") or ""
            if "zawodnik" not in tresc:
                return it
            if "presence" in akcja:
                want = "obecny"
            elif "absence" in akcja:
                want = "nieobecny"
            else:
                return it
            nxt = re.search(r"zawodnik:?\s+(\S+)", tresc)
            if nxt and nxt.group(1)[:1].isupper():
                return it  # imię już jest w treści
            nm = re.search(r"wydarzeni[ua]:\s*(.+?)\s*\(", tresc)
            dm = re.search(r"(\d{2})\.(\d{2})\.(\d{4}).{0,8}?(\d{2}:\d{2})", tresc)
            if not nm or not dm:
                return it
            ev_name = nm.group(1).strip()
            d, mo, y, hm = dm.group(1), dm.group(2), dm.group(3), dm.group(4)
            found: list[str] = []
            for e in data.get("treningi") or []:
                if (e.get("nazwa") or "").strip() != ev_name or e.get("obecnosc") != want:
                    continue
                st = str(e.get("start") or "")
                if f"{y}-{mo}-{d}" in st and hm in st:
                    kto = (e.get("kto") or "").strip()
                    if kto and kto not in found:
                        found.append(kto)
            if found:
                who = " i ".join(found)
                it = {**it, "tresc": re.sub(r"(zawodnik:?)\s*", r"\1 " + who + " ", tresc, count=1)}
        except Exception:  # noqa: BLE001
            pass
        return it
