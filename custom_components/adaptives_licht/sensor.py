"""Was die Regelung gerade sieht und will."""
from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import LIGHT_LUX, PERCENTAGE

from .entity import ReglerEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_add_entities([Aussen(entry, "aussen"), Soll(entry, "soll")])


class Aussen(ReglerEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.ILLUMINANCE
    _attr_native_unit_of_measurement = LIGHT_LUX
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 0

    @property
    def native_value(self):
        return None if self.regler.lux is None else round(self.regler.lux)

    @property
    def extra_state_attributes(self):
        return {"quelle": self.regler.lux_quelle}


class Soll(ReglerEntity, SensorEntity):
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:lightbulb-auto"
    _attr_suggested_display_precision = 0

    @property
    def native_value(self):
        e = self.regler.ergebnis
        return None if e is None else self.regler.soll

    @property
    def extra_state_attributes(self):
        e = self.regler.ergebnis
        if e is None:
            return None
        return {
            "ziel_bei_dunkelheit": round(e.ziel, 1),
            "tageslicht_uebernimmt": round(e.tageslicht, 1),
            "abendanteil": round(e.abendanteil, 2),
            "stufe": "arbeiten" if self.regler.arbeit else "gemütlich",
            "von_hand_versatz": round(self.regler.versatz, 1),
        }
