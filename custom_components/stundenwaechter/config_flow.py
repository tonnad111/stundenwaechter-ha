"""Einrichtungsassistent: Server-Adresse + Lese-Schlüssel, danach Benachrichtigungs-Optionen."""
from __future__ import annotations

import hashlib
from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector, NumberSelector, NumberSelectorConfig, NumberSelectorMode, SelectSelector,
    SelectSelectorConfig, SelectSelectorMode, TextSelector, TextSelectorConfig, TextSelectorType,
)

from .api import AuthError, StundenwaechterApi, StundenwaechterError
from .const import (
    CONF_KEY, CONF_NOTIFY, CONF_ONLY_CANCEL, CONF_PERSISTENT, CONF_SCAN_MIN, CONF_URL, DEFAULT_SCAN_MIN,
    DEFAULT_URL, DOMAIN, MIN_SCAN_MIN,
)


def _key_id(key: str) -> str:
    """Eindeutige ID je Schlüssel, ohne den Schlüssel selbst zu speichern."""
    return hashlib.sha256(key.strip().encode()).hexdigest()[:16]


class StundenwaechterConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def _validate(self, url: str, key: str) -> tuple[dict | None, dict[str, str]]:
        if not url.startswith(("https://", "http://")) or len(url) < 12:
            return None, {CONF_URL: "invalid_url"}
        if not key.strip().startswith("sw_"):
            return None, {CONF_KEY: "invalid_key_format"}
        api = StundenwaechterApi(async_get_clientsession(self.hass), url, key)
        try:
            return await api.state(), {}
        except AuthError:
            return None, {CONF_KEY: "invalid_auth"}
        except StundenwaechterError:
            return None, {"base": "cannot_connect"}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            url = user_input[CONF_URL].strip().rstrip("/")
            key = user_input[CONF_KEY].strip()
            state, errors = await self._validate(url, key)
            if state is not None:
                await self.async_set_unique_id(_key_id(key))
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=state.get("school") or "Stundenwächter",
                    data={CONF_URL: url, CONF_KEY: key},
                    options={CONF_PERSISTENT: True, CONF_ONLY_CANCEL: False, CONF_NOTIFY: [],
                             CONF_SCAN_MIN: DEFAULT_SCAN_MIN},
                )
        defaults = user_input or {}
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({
                vol.Required(CONF_URL, default=defaults.get(CONF_URL, DEFAULT_URL)):
                    TextSelector(TextSelectorConfig(type=TextSelectorType.URL)),
                vol.Required(CONF_KEY, default=defaults.get(CONF_KEY, "")):
                    TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
            }),
            errors=errors,
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            key = user_input[CONF_KEY].strip()
            state, errors = await self._validate(entry.data[CONF_URL], key)
            if state is not None:
                return self.async_update_reload_and_abort(
                    entry, unique_id=_key_id(key), data_updates={CONF_KEY: key})
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({
                vol.Required(CONF_KEY): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
            }),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return StundenwaechterOptionsFlow()


class StundenwaechterOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            user_input[CONF_SCAN_MIN] = int(user_input[CONF_SCAN_MIN])
            return self.async_create_entry(data=user_input)

        opts = self.config_entry.options
        services = sorted(f"notify.{s}" for s in self.hass.services.async_services_for_domain("notify")
                          if s not in ("send_message", "persistent_notification"))
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema({
                vol.Optional(CONF_NOTIFY, default=opts.get(CONF_NOTIFY, [])): SelectSelector(
                    SelectSelectorConfig(options=services, multiple=True, custom_value=True,
                                         mode=SelectSelectorMode.DROPDOWN)),
                vol.Required(CONF_PERSISTENT, default=opts.get(CONF_PERSISTENT, True)): BooleanSelector(),
                vol.Required(CONF_ONLY_CANCEL, default=opts.get(CONF_ONLY_CANCEL, False)): BooleanSelector(),
                vol.Required(CONF_SCAN_MIN, default=opts.get(CONF_SCAN_MIN, DEFAULT_SCAN_MIN)): NumberSelector(
                    NumberSelectorConfig(min=MIN_SCAN_MIN, max=60, step=1, mode=NumberSelectorMode.BOX,
                                         unit_of_measurement="min")),
            }),
        )
