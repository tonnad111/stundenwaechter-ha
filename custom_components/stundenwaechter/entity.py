"""Gemeinsame Basis: alle Entitäten hängen an einem Gerät je Schüler-Zugang."""
from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_URL, DOMAIN
from .coordinator import StundenwaechterCoordinator


class StundenwaechterEntity(CoordinatorEntity[StundenwaechterCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: StundenwaechterCoordinator, key: str) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.unique_id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.unique_id or entry.entry_id)},
            name=f"Stundenwächter {entry.title}",
            manufacturer="Stundenwächter",
            model="WebUntis über IServ",
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=entry.data[CONF_URL],
        )

    @property
    def state_data(self) -> dict:
        return self.coordinator.data.state
