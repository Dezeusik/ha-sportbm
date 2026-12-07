"""Klient API SportBM (to samo API co app.sportbm.com, sesja Django w ciasteczkach).

Od 12.2026 logowanie na app.sportbm.com wymaga weryfikacji Cloudflare Turnstile,
więc integracja nie loguje się sama. Użytkownik loguje się w przeglądarce
i przekazuje integracji ciasteczko sesji (sessionid). Gdy sesja wygaśnie,
HA prosi o ponowne podanie ciasteczka (reauth).
"""
from __future__ import annotations
import logging
import re
from typing import Any
import aiohttp
from yarl import URL
from .const import BASE_URL

_LOGGER = logging.getLogger(__name__)
HEADERS = {"Accept": "application/json, text/plain, */*", "Accept-Language": "pl,en",
           "Origin": "https://app.sportbm.com", "Referer": "https://app.sportbm.com/",
           "User-Agent": "Mozilla/5.0 (compatible; ha-sportbm/0.2; +https://github.com/Dezeusik/ha-sportbm)"}
_KEEP = ("sessionid", "csrftoken")


class SportBMAuthError(Exception):
    pass


class SportBMError(Exception):
    pass


def parse_cookie(raw: str) -> dict[str, str]:
    """Przyjmuje samą wartość sessionid albo cały nagłówek Cookie (`a=b; sessionid=...`)."""
    raw = (raw or "").strip().strip('"').strip("'")
    if raw.lower().startswith("cookie:"):
        raw = raw[7:].strip()
    if "=" not in raw:
        return {"sessionid": raw} if re.fullmatch(r"[A-Za-z0-9_\-.:]{16,}", raw) else {}
    out = {}
    for part in raw.split(";"):
        k, _, v = part.strip().partition("=")
        if k in _KEEP and v:
            out[k] = v.strip()
    return out if "sessionid" in out else {}


class SportBMClient:
    def __init__(self, session: aiohttp.ClientSession, cookies: dict[str, str]) -> None:
        self._s = session
        self._s.cookie_jar.update_cookies(cookies, URL(BASE_URL))

    def cookies(self) -> dict[str, str]:
        """Aktualne ciasteczka (serwer może odświeżyć sessionid – wtedy zapisujemy nowe)."""
        jar = self._s.cookie_jar.filter_cookies(URL(BASE_URL))
        return {k: jar[k].value for k in _KEEP if k in jar}

    async def me(self) -> dict:
        me = await self.get("api/common/me/")
        if not isinstance(me, dict) or not me:
            raise SportBMAuthError("sesja nieważna")
        return me

    async def get(self, path: str, params: dict | None = None) -> Any:
        async with self._s.get(BASE_URL + path, params=params, headers=HEADERS,
                               timeout=aiohttp.ClientTimeout(total=30)) as r:
            if r.status in (401, 403):
                raise SportBMAuthError(f"{path}: HTTP {r.status} – sesja wygasła, zaloguj się ponownie")
            if r.status >= 400:
                raise SportBMError(f"{path}: HTTP {r.status}")
            return await r.json(content_type=None)

    async def get_all(self, path: str, params: dict | None = None, limit: int = 300) -> list:
        """Paginacja DRF (count/next/results)."""
        out, page = [], 1
        while len(out) < limit:
            data = await self.get(path, {**(params or {}), "page": page, "page_size": 100})
            if isinstance(data, list):
                return data
            out += data.get("results") or []
            if not data.get("next"):
                break
            page += 1
        return out
