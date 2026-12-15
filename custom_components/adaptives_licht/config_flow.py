"""Einrichtung: welche Lampe, welcher Lux-Sensor, wann Abend ist."""
from __future__ import annotations

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_ABEND_BIS,
    CONF_ABEND_VON,
    CONF_ARBEIT,
    CONF_AUS_BEENDET,
    CONF_HAND_BEENDET,
    CONF_LERNEN,
    CONF_LERNPAUSE,
    CONF_LICHT,
    CONF_LUX_SENSOR,
    CONF_MINIMUM,
    CONF_MORGEN,
    CONF_NEBENLICHT,
    CONF_WEB,
    DOMAIN,
    STANDARD,
)


def _wahl_schema(wahl: dict) -> dict:
    return {
        vol.Optional(CONF_LUX_SENSOR, description={"suggested_value": wahl.get(CONF_LUX_SENSOR)}): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="sensor", device_class="illuminance")
        ),
        vol.Required(CONF_WEB, default=wahl[CONF_WEB]): selector.BooleanSelector(),
        vol.Optional(CONF_ARBEIT, description={"suggested_value": wahl.get(CONF_ARBEIT)}): selector.EntitySelector(
            selector.EntitySelectorConfig(domain=["input_boolean", "binary_sensor", "switch"])
        ),
        vol.Optional(CONF_NEBENLICHT, description={"suggested_value": wahl.get(CONF_NEBENLICHT)}): selector.EntitySelector(
            selector.EntitySelectorConfig(domain=["light", "switch"])
        ),
        vol.Optional(CONF_LERNPAUSE, description={"suggested_value": wahl.get(CONF_LERNPAUSE)}): selector.EntitySelector(
            selector.EntitySelectorConfig(domain=["input_boolean", "binary_sensor", "switch"], multiple=True)
        ),
        vol.Required(CONF_ABEND_VON, default=wahl[CONF_ABEND_VON]): selector.TimeSelector(),
        vol.Required(CONF_ABEND_BIS, default=wahl[CONF_ABEND_BIS]): selector.TimeSelector(),
        vol.Required(CONF_MORGEN, default=wahl[CONF_MORGEN]): selector.TimeSelector(),
        vol.Required(CONF_MINIMUM, default=wahl[CONF_MINIMUM]): selector.NumberSelector(
            selector.NumberSelectorConfig(min=1, max=50, step=1, unit_of_measurement="%", mode=selector.NumberSelectorMode.BOX)
        ),
        vol.Required(CONF_AUS_BEENDET, default=wahl[CONF_AUS_BEENDET]): selector.BooleanSelector(),
        vol.Required(CONF_HAND_BEENDET, default=wahl[CONF_HAND_BEENDET]): selector.BooleanSelector(),
        vol.Required(CONF_LERNEN, default=wahl[CONF_LERNEN]): selector.BooleanSelector(),
    }


class Einrichtung(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        if user_input is not None:
            licht = user_input.pop(CONF_LICHT)
            await self.async_set_unique_id(licht)
            self._abort_if_unique_id_configured()
            zustand = self.hass.states.get(licht)
            name = (zustand.name if zustand else None) or licht.split(".", 1)[1]
            return self.async_create_entry(
                title=f"Adaptives Licht {name}", data={CONF_LICHT: licht}, options=user_input
            )
        schema = {
            vol.Required(CONF_LICHT): selector.EntitySelector(selector.EntitySelectorConfig(domain="light")),
            **_wahl_schema(dict(STANDARD)),
        }
        return self.async_show_form(step_id="user", data_schema=vol.Schema(schema))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return Einstellungen()


class Einstellungen(OptionsFlow):
    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        wahl = {**STANDARD, **self.config_entry.options}
        return self.async_show_form(step_id="init", data_schema=vol.Schema(_wahl_schema(wahl)))
