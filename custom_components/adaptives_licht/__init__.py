"""Adaptives Licht: haelt die Helligkeit im Raum gleich, indem die Lampe das Tageslicht ausgleicht.

Eine Lampe je Eintrag. Der Schalter "Automatik" schaltet die Regelung ein und aus; wie hell es draussen
ist, kommt vom eigenen Lux-Sensor oder ersatzweise kostenlos von Open-Meteo.
"""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .regler import Regler

PLATFORMS = [Platform.SWITCH, Platform.NUMBER, Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    regler = Regler(hass, entry)
    await regler.starten()
    entry.runtime_data = regler
    entry.async_on_unload(entry.add_update_listener(_neu_laden))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        await entry.runtime_data.beenden()
    return ok


async def _neu_laden(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
