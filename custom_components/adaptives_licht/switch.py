"""Der Schalter "Automatik"."""
from __future__ import annotations

from homeassistant.components.switch import SwitchEntity

from .entity import ReglerEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_add_entities([Automatik(entry, "automatik"), Modell(entry, "modell")])


class Automatik(ReglerEntity, SwitchEntity):
    _attr_icon = "mdi:brightness-auto"

    @property
    def is_on(self) -> bool:
        return self.regler.aktiv

    @property
    def extra_state_attributes(self):
        return {"zuletzt_gelernt": self.regler.gelernt or None}

    async def async_turn_on(self, **kwargs) -> None:
        await self.regler.einschalten()

    async def async_turn_off(self, **kwargs) -> None:
        await self.regler.ausschalten()


class Modell(ReglerEntity, SwitchEntity):
    """Das lernende Modell: an = die Erfahrung aus den Beispielen gilt, aus = nur die Kurve (gesammelt wird weiter)."""

    _attr_icon = "mdi:brain"

    @property
    def is_on(self) -> bool:
        return self.regler.modell_an

    async def async_turn_on(self, **kwargs) -> None:
        await self.regler.modell_schalten(True)

    async def async_turn_off(self, **kwargs) -> None:
        await self.regler.modell_schalten(False)
