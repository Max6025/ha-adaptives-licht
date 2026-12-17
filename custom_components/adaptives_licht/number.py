"""Die drei Werte der Rechnung - einstellbar, und von der Integration selbst gelernt."""
from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import LIGHT_LUX, PERCENTAGE, EntityCategory, UnitOfTime

from .entity import ReglerEntity
from .kurve import LUX_100_MAX, LUX_100_MIN

#        Schluessel  min          max          Schritt Einheit     Symbol
ZAHLEN = [
    ("tag", 1, 100, 1, PERCENTAGE, "mdi:white-balance-sunny"),
    ("abend", 1, 100, 1, PERCENTAGE, "mdi:weather-night"),
    ("arbeit", 1, 100, 1, PERCENTAGE, "mdi:desk-lamp"),
    ("arbeit_abend", 1, 100, 1, PERCENTAGE, "mdi:desk-lamp-on"),
    ("vorstufe_min", 0, 15, 1, UnitOfTime.MINUTES, "mdi:timer-sand"),
    ("vorstufe_anteil", 10, 100, 5, PERCENTAGE, "mdi:brightness-percent"),
    ("lux_100", LUX_100_MIN, LUX_100_MAX, 100, LIGHT_LUX, "mdi:window-open-variant"),
]


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_add_entities([Wert(entry, *zeile) for zeile in ZAHLEN])


class Wert(ReglerEntity, NumberEntity):
    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.BOX

    def __init__(self, entry, schluessel, unten, oben, schritt, einheit, symbol) -> None:
        super().__init__(entry, schluessel)
        self._schluessel = schluessel
        self._attr_native_min_value = unten
        self._attr_native_max_value = oben
        self._attr_native_step = schritt
        self._attr_native_unit_of_measurement = einheit
        self._attr_icon = symbol

    @property
    def native_value(self) -> float:
        return getattr(self.regler.werte, self._schluessel)

    async def async_set_native_value(self, value: float) -> None:
        self.regler.wert_setzen(self._schluessel, value)
