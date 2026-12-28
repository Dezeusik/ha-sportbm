from __future__ import annotations
import logging
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from .api import SportBMAuthError, SportBMClient, parse_cookie
from .const import (CONF_COOKIE, CONF_EMAIL, CONF_PASSWORD, CONF_SCAN_MINUTES, DEFAULT_SCAN_MINUTES, DOMAIN,
                    LOGIN_URL, MIN_SCAN_MINUTES)

_LOGGER = logging.getLogger(__name__)
_INTERVAL = vol.All(vol.Coerce(int), vol.Range(min=MIN_SCAN_MINUTES, max=1440))


class SportBMFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return SportBMOptionsFlow()

    async def _check(self, raw: str) -> tuple[dict, list, dict, str | None, str]:
        """Zwraca (ciasteczka, zawodnicy, me, błąd, szczegóły)."""
        cookies = parse_cookie(raw)
        if not cookies:
            return {}, [], {}, "cookie_format", ""
        c = SportBMClient(async_create_clientsession(self.hass), cookies)
        try:
            if "auth_token" in cookies and "auth_scheme" not in cookies:
                for sch in ("Token", "Bearer"):
                    c.set_scheme(sch)
                    try:
                        me = await c.me()
                        break
                    except SportBMAuthError:
                        if sch == "Bearer":
                            raise
            else:
                me = await c.me()
            roles = await c.get_all("api/player/players/")
        except SportBMAuthError as e:
            return {}, [], {}, "auth", str(e)
        except Exception as e:  # noqa: BLE001
            _LOGGER.exception("SportBM: sprawdzenie sesji nie powiodło się")
            return {}, [], {}, "connect", f"{type(e).__name__}: {e}"[:300]
        return c.cookies() or cookies, roles, me, None, ""

    async def async_step_user(self, user_input=None):
        errors, details = {}, ""
        if user_input:
            cookies, roles, me, err, details = await self._check(user_input[CONF_COOKIE])
            if err:
                errors["base"] = err
            else:
                email = (me.get("email") or me.get("username") or str(me.get("id") or "")).strip().lower()
                await self.async_set_unique_id(email)
                self._abort_if_unique_id_configured()
                kids = ", ".join(r.get("first_name") or "?" for r in roles)
                return self.async_create_entry(title=f"SportBM – {kids}", data={
                    CONF_EMAIL: email, CONF_COOKIE: cookies,
                    CONF_SCAN_MINUTES: user_input.get(CONF_SCAN_MINUTES, DEFAULT_SCAN_MINUTES)})
        schema = vol.Schema({vol.Required(CONF_COOKIE): str,
                             vol.Optional(CONF_SCAN_MINUTES, default=DEFAULT_SCAN_MINUTES): _INTERVAL})
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors,
                                    description_placeholders={"details": details, "login_url": LOGIN_URL})

    async def async_step_reauth(self, entry_data):
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None):
        entry = self.hass.config_entries.async_get_entry(self.context["entry_id"])
        errors, details = {}, ""
        if user_input:
            cookies, _r, _me, err, details = await self._check(user_input[CONF_COOKIE])
            if err:
                errors["base"] = err
            else:
                data = {k: v for k, v in entry.data.items() if k != CONF_PASSWORD}
                self.hass.config_entries.async_update_entry(entry, data={**data, CONF_COOKIE: cookies})
                await self.hass.config_entries.async_reload(entry.entry_id)
                return self.async_abort(reason="reauth_successful")
        return self.async_show_form(step_id="reauth_confirm", data_schema=vol.Schema({vol.Required(CONF_COOKIE): str}),
                                    errors=errors, description_placeholders={"details": details, "login_url": LOGIN_URL})


class SportBMOptionsFlow(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        cur = self.config_entry.options.get(CONF_SCAN_MINUTES, self.config_entry.data.get(CONF_SCAN_MINUTES, DEFAULT_SCAN_MINUTES))
        return self.async_show_form(step_id="init", data_schema=vol.Schema({vol.Required(CONF_SCAN_MINUTES, default=int(cur)): _INTERVAL}))
