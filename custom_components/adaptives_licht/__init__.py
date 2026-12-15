"""Adaptives Licht: haelt die Helligkeit im Raum gleich, indem die Lampe das Tageslicht ausgleicht.

Eine Lampe je Eintrag. Der Schalter "Automatik" schaltet die Regelung ein und aus; wie hell es draussen
ist, kommt vom eigenen Lux-Sensor oder ersatzweise kostenlos von Open-Meteo.
"""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from dataclasses import asdict

from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError

from .const import DOMAIN
from .modell import als_daten

from .regler import Regler

PLATFORMS = [Platform.SWITCH, Platform.NUMBER, Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    regler = Regler(hass, entry)
    await regler.starten()
    entry.runtime_data = regler
    entry.async_on_unload(entry.add_update_listener(_neu_laden))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    _aktionen(hass)
    return True


def _aktionen(hass: HomeAssistant) -> None:
    """modell_lesen / modell_vergessen - fuer den Berater am PC und zum Aufraeumen."""
    if hass.services.has_service(DOMAIN, "modell_lesen"):
        return

    def regler() -> Regler:
        geladen = [e.runtime_data for e in hass.config_entries.async_loaded_entries(DOMAIN)]
        if len(geladen) != 1:
            raise HomeAssistantError("Es ist kein (oder mehr als ein) Adaptives Licht eingerichtet")
        return geladen[0]

    async def lesen(call: ServiceCall) -> ServiceResponse:
        r = regler()
        lage, u = r.lage(), r.urteil
        return {
            "licht": r.licht, "automatik": r.aktiv, "modell_an": r.modell_an, "werte": asdict(r.werte),
            "lage": None if lage is None else asdict(lage),
            "urteil": None if u is None else {"prozent": u.prozent, "kurve": u.grund, "korrektur": u.korrektur, "sicherheit": u.sicherheit},
            "beispiele": als_daten(r.beispiele),
        }

    async def vergessen(call: ServiceCall) -> ServiceResponse:
        return {"vergessen": await regler().modell_vergessen()}

    hass.services.async_register(DOMAIN, "modell_lesen", lesen, supports_response=SupportsResponse.ONLY)
    hass.services.async_register(DOMAIN, "modell_vergessen", vergessen, supports_response=SupportsResponse.OPTIONAL)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        await entry.runtime_data.beenden()
    return ok


async def _neu_laden(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
