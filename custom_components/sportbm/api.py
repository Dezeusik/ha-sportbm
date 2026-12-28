"""Klient API SportBM (to samo API co app.sportbm.com, sesja Django w ciasteczkach).

Od 12.2026 logowanie na app.sportbm.com wymaga weryfikacji Cloudflare Turnstile,
więc integracja nie loguje się sama. Użytkownik loguje się w przeglądarce
i przekazuje integracji ciasteczko sesji (sessionid). Gdy sesja wygaśnie,
HA prosi o ponowne podanie ciasteczka (reauth).
"""
from __future__ import annotations
import json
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
    """Przyjmuje token z logowania (auth_token / "Token ..." / "Bearer ..." / JSON z logowania)
    albo samą wartość sessionid, albo cały nagłówek Cookie."""
    raw = (raw or "").strip()
    if raw.startswith("{"):
        try:
            j = json.loads(raw)
            raw = str(j.get("auth_token") or j.get("token") or j.get("key") or j.get("access") or "")
        except ValueError:
            m = re.search(r'"(?:auth_token|token|key|access)"\s*:\s*"([^"\s]+)', raw)
            raw = m.group(1) if m else ""
    raw = raw.strip().strip('"').strip("'")
    if raw.lower().startswith("authorization:"):
        raw = raw[14:].strip()
    m = re.fullmatch(r"(Token|Bearer|JWT)\s+(\S+)", raw, re.I)
    if m:
        return {"auth_token": m.group(2), "auth_scheme": m.group(1).capitalize() if m.group(1).lower() != "jwt" else "JWT"}
    if re.fullmatch(r"eyJ[\w-]+\.[\w-]+\.[\w-]+", raw):
        return {"auth_token": raw, "auth_scheme": "Bearer"}
    if re.fullmatch(r"[0-9a-fA-F]{40,64}", raw):
        return {"auth_token": raw}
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
        self._token = cookies.get("auth_token")
        self._scheme = cookies.get("auth_scheme") or "Token"
        if self._token:
            self._headers = {**HEADERS, "Authorization": f"{self._scheme} {self._token}"}
        else:
            self._headers = HEADERS
            self._s.cookie_jar.update_cookies({k: v for k, v in cookies.items() if k in _KEEP}, URL(BASE_URL))

    def set_scheme(self, scheme: str) -> None:
        self._scheme = scheme
        self._headers = {**HEADERS, "Authorization": f"{scheme} {self._token}"}

    def cookies(self) -> dict[str, str]:
        """Aktualne ciasteczka (serwer może odświeżyć sessionid – wtedy zapisujemy nowe)."""
        if self._token:
            return {"auth_token": self._token, "auth_scheme": self._scheme}
        jar = self._s.cookie_jar.filter_cookies(URL(BASE_URL))
        return {k: jar[k].value for k in _KEEP if k in jar}

    async def me(self) -> dict:
        me = await self.get("api/common/me/")
        if not isinstance(me, dict) or not me:
            raise SportBMAuthError("sesja nieważna")
        return me

    async def get(self, path: str, params: dict | None = None) -> Any:
        async with self._s.get(BASE_URL + path, params=params, headers=self._headers,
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
