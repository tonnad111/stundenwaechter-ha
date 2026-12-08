"""Binäre Sensoren: Entfall heute / morgen / nächster Schultag / 7 Tage, Login-Problem."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass, BinarySensorEntity, BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import StundenwaechterConfigEntry
from .entity import StundenwaechterEntity


@dataclass(frozen=True, kw_only=True)
class SWBinary(BinarySensorEntityDescription):
    is_on: Callable[[dict], bool]


BINARIES: tuple[SWBinary, ...] = (
    SWBinary(key="cancellation_today", icon="mdi:calendar-remove", is_on=lambda s: s["cancelled_today"] > 0),
    SWBinary(key="cancellation_next_day", icon="mdi:calendar-arrow-right", is_on=lambda s: s["cancelled_next_day"] > 0),
    SWBinary(key="cancellation_tomorrow", icon="mdi:calendar-arrow-right",
             is_on=lambda s: len(s.get("days") or []) > 1 and s["days"][1]["cancelled"] > 0),
    SWBinary(key="cancellation_week", icon="mdi:calendar-alert",
             is_on=lambda s: any(d["cancelled"] for d in s.get("days") or [])),
    SWBinary(key="login_problem", device_class=BinarySensorDeviceClass.PROBLEM,
             entity_category=EntityCategory.DIAGNOSTIC, is_on=lambda s: s["status"] != "ok"),
)


async def async_setup_entry(hass: HomeAssistant, entry: StundenwaechterConfigEntry,
                            async_add_entities: AddEntitiesCallback) -> None:
    async_add_entities(StundenwaechterBinary(entry.runtime_data, d) for d in BINARIES)


class StundenwaechterBinary(StundenwaechterEntity, BinarySensorEntity):
    entity_description: SWBinary

    def __init__(self, coordinator, description: SWBinary) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool:
        return self.entity_description.is_on(self.state_data)
