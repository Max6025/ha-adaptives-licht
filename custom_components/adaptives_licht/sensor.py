"""Was die Regelung gerade sieht und will."""
from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import LIGHT_LUX, PERCENTAGE

from .entity import ReglerEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_add_entities([Aussen(entry, "aussen"), Soll(entry, "soll"), ModellSensor(entry, "modell")])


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
            "stufe": "arbeiten" if self.regler.arbeit else ("vorstufe" if self.regler.vorstufe else "gemütlich"),
            "von_hand_versatz": round(self.regler.versatz, 1),
            "kurve": round(e.lampe, 1),
            "modell": None if self.regler.urteil is None else round(self.regler.urteil.korrektur, 1),
        }


def _text(b) -> str:
    from datetime import datetime

    wann = datetime.fromtimestamp(b.um).strftime("%d.%m. %H:%M")
    return (
        f"{wann}: {b.prozent:g} % (Kurve {b.grund:g} %), {'arbeiten' if b.arbeit else 'gemütlich'}, "
        f"Nebenlicht {'an' if b.nebenlicht else 'aus'}, {round(b.lux)} lx"
        f"{'' if b.art == 'hand' else ', blieb so'}"
    )


class ModellSensor(ReglerEntity, SensorEntity):
    """Was das lernende Modell gerade an der Kurve aendert, und warum."""

    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:brain"
    _attr_suggested_display_precision = 1

    @property
    def native_value(self):
        u = self.regler.urteil
        return None if u is None else round(u.korrektur, 1)

    @property
    def extra_state_attributes(self):
        r = self.regler
        u = r.urteil
        hand = [b for b in r.beispiele if b.art == "hand"]
        return {
            "kurve": None if u is None else round(u.grund, 1),
            "ergebnis": None if u is None else round(u.prozent, 1),
            "sicherheit": None if u is None else round(u.sicherheit * 100),
            "beispiele": len(r.beispiele),
            "davon_von_hand": len(hand),
            "nebenlicht": r.nebenlicht,
            "zuletzt": r.modell_notiz or None,
            "gruende": [] if u is None else [f"{round(a * 100)} %: {_text(b)}" for a, b in u.nachbarn],
            "letzte_von_hand": [_text(b) for b in hand[-6:]][::-1],
        }
