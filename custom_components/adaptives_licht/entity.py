"""Gemeinsame Basis der Entitaeten."""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN
from .regler import Regler


class ReglerEntity(Entity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry: ConfigEntry, schluessel: str) -> None:
        self.regler: Regler = entry.runtime_data
        self._attr_translation_key = schluessel
        self._attr_unique_id = f"{entry.entry_id}_{schluessel}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="Max6025",
            model="Adaptives Licht",
            entry_type=DeviceEntryType.SERVICE,
        )

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self.regler.anmelden(self.async_write_ha_state))
