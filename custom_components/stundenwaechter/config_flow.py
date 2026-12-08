"""Einrichtungsassistent: Schule wählen, mit IServ anmelden, danach Benachrichtigungs-Optionen.

Die Zugangsdaten werden gegen IServ + WebUntis geprüft, bevor der Eintrag angelegt wird.
"""
from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    BooleanSelector, NumberSelector, NumberSelectorConfig, NumberSelectorMode, SelectOptionDict,
    SelectSelector, SelectSelectorConfig, SelectSelectorMode, TextSelector, TextSelectorConfig,
    TextSelectorType,
)

from .api import AuthError, DirectClient, School, StundenwaechterError, UnsupportedError, load_schools
from .const import (
    CONF_NOTIFY, CONF_ONLY_CANCEL, CONF_PASSWORD, CONF_PERSISTENT, CONF_SCAN_MIN, CONF_SCHOOL,
    CONF_USERNAME, CONF_WEEKS, DEFAULT_SCAN_MIN, DEFAULT_WEEKS, DOMAIN, MIN_SCAN_MIN, MIN_WEEKS,
)

_LOGGER = logging.getLogger(__name__)


def _unique_id(school: str, username: str) -> str:
    return f"{school}:{username.strip().lower()}"


class StundenwaechterConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 2

    def __init__(self) -> None:
        self._error_detail = ""

    async def _validate(self, school: School, username: str, password: str) -> dict[str, str]:
        client = DirectClient(school, username, password)
        try:
            await self.hass.async_add_executor_job(client.login)
        except AuthError as err:
            self._error_detail = f" (IServ sperrt {err.wait_seconds} s)" if err.wait_seconds else ""
            return {"base": "invalid_auth"}
        except UnsupportedError as err:
            return {"base": "two_factor" if "2FA" in str(err) else "unsupported_consent"}
        except StundenwaechterError as err:
            _LOGGER.warning("Anmeldung bei %s fehlgeschlagen: %s", school.name, err)
            return {"base": "cannot_connect"}
        return {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        schools = await self.hass.async_add_executor_job(load_schools)
        errors: dict[str, str] = {}
        self._error_detail = ""
        if user_input is not None:
            school = schools.get(user_input[CONF_SCHOOL])
            username = user_input[CONF_USERNAME].strip().lower()
            if school is None:
                errors[CONF_SCHOOL] = "unknown_school"
            else:
                await self.async_set_unique_id(_unique_id(school.id, username))
                self._abort_if_unique_id_configured()
                errors = await self._validate(school, username, user_input[CONF_PASSWORD])
                if not errors:
                    return self.async_create_entry(
                        title=school.name,
                        data={CONF_SCHOOL: school.id, CONF_USERNAME: username,
                              CONF_PASSWORD: user_input[CONF_PASSWORD]},
                        options={CONF_PERSISTENT: True, CONF_ONLY_CANCEL: False, CONF_NOTIFY: [],
                                 CONF_SCAN_MIN: DEFAULT_SCAN_MIN, CONF_WEEKS: DEFAULT_WEEKS},
                    )
        defaults = user_input or {}
        options = [SelectOptionDict(value=s.id, label=s.label)
                   for s in sorted(schools.values(), key=lambda s: (s.city, s.name))]
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({
                vol.Required(CONF_SCHOOL, default=defaults.get(CONF_SCHOOL, vol.UNDEFINED)): SelectSelector(
                    SelectSelectorConfig(options=options, mode=SelectSelectorMode.DROPDOWN, sort=False)),
                vol.Required(CONF_USERNAME, default=defaults.get(CONF_USERNAME, "")): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.TEXT, autocomplete="username")),
                vol.Required(CONF_PASSWORD): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD, autocomplete="current-password")),
            }),
            errors=errors,
            description_placeholders={"detail": self._error_detail, "count": str(len(schools))},
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        self._error_detail = ""
        schools = await self.hass.async_add_executor_job(load_schools)
        school = schools.get(entry.data.get(CONF_SCHOOL, ""))
        if school is None:
            return self.async_abort(reason="unknown_school")
        if user_input is not None:
            errors = await self._validate(school, entry.data[CONF_USERNAME], user_input[CONF_PASSWORD])
            if not errors:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_PASSWORD: user_input[CONF_PASSWORD]})
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({
                vol.Required(CONF_PASSWORD): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD, autocomplete="current-password")),
            }),
            errors=errors,
            description_placeholders={"username": entry.data[CONF_USERNAME], "school": school.name,
                                      "detail": self._error_detail},
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return StundenwaechterOptionsFlow()


class StundenwaechterOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            user_input[CONF_SCAN_MIN] = int(user_input[CONF_SCAN_MIN])
            user_input[CONF_WEEKS] = int(user_input[CONF_WEEKS])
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
                vol.Required(CONF_WEEKS, default=max(MIN_WEEKS, opts.get(CONF_WEEKS, DEFAULT_WEEKS))): NumberSelector(
                    NumberSelectorConfig(min=MIN_WEEKS, max=4, step=1, mode=NumberSelectorMode.BOX)),
            }),
        )
