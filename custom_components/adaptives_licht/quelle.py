"""Wie hell ist es draussen? Erst der eigene Lux-Sensor, sonst Open-Meteo, sonst der Sonnenstand."""
from __future__ import annotations

import asyncio
import logging
import math
import time as zeit

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt as dt_util

from .const import LUX_JE_WATT, SENSOR_ALT_S, WEB_ABSTAND_S

_LOGGER = logging.getLogger(__name__)

OPEN_METEO = "https://api.open-meteo.com/v1/forecast"


class Aussenlicht:
    """Liefert die Aussenhelligkeit in Lux und sagt dazu, woher der Wert stammt."""

    def __init__(self, hass: HomeAssistant, lux_sensor: str | None, web: bool) -> None:
        self.hass = hass
        self.lux_sensor = lux_sensor
        self.web = web
        self._reihe: list[tuple[float, float]] = []     # (Unixzeit, W/m2) von Open-Meteo
        self._web_gefragt = -1e9

    def _vom_sensor(self) -> float | None:
        if not self.lux_sensor:
            return None
        st = self.hass.states.get(self.lux_sensor)
        if st is None:
            return None
        try:
            lux = float(st.state)
        except (TypeError, ValueError):
            return None
        gemeldet = getattr(st, "last_reported", None) or st.last_updated
        if (dt_util.utcnow() - gemeldet).total_seconds() > SENSOR_ALT_S:
            return None
        return max(0.0, lux)

    async def _web_holen(self) -> None:
        self._web_gefragt = zeit.monotonic()
        # zwei Nachkommastellen (rund 1 km) reichen fuer das Wettermodell und verraten die Adresse nicht
        parameter = {
            "latitude": round(self.hass.config.latitude, 2),
            "longitude": round(self.hass.config.longitude, 2),
            "minutely_15": "shortwave_radiation",
            "past_minutely_15": 2,
            "forecast_minutely_15": 8,
            "timeformat": "unixtime",
        }
        try:
            sitzung = async_get_clientsession(self.hass)
            async with asyncio.timeout(15):
                antwort = await sitzung.get(OPEN_METEO, params=parameter)
                antwort.raise_for_status()
                daten = (await antwort.json())["minutely_15"]
            self._reihe = [
                (float(t), float(w))
                for t, w in zip(daten["time"], daten["shortwave_radiation"], strict=False)
                if w is not None
            ]
        except Exception as fehler:  # noqa: BLE001 - jede Stoerung heisst nur: kein Web-Wert
            _LOGGER.debug("Open-Meteo nicht erreichbar: %s", fehler)

    def _aus_reihe(self) -> float | None:
        """Zwischen den Viertelstundenwerten geradlinig auf jetzt umrechnen."""
        jetzt = dt_util.utcnow().timestamp()
        reihe = self._reihe
        if not reihe or jetzt < reihe[0][0] - 900 or jetzt > reihe[-1][0] + 900:
            return None
        for (t0, w0), (t1, w1) in zip(reihe, reihe[1:], strict=False):
            if t0 <= jetzt <= t1:
                return (w0 + (w1 - w0) * (jetzt - t0) / (t1 - t0)) * LUX_JE_WATT
        return (reihe[0][1] if jetzt < reihe[0][0] else reihe[-1][1]) * LUX_JE_WATT

    def _vom_sonnenstand(self) -> float:
        """Grobe Schaetzung fuer einen bedeckten Himmel, wenn sonst nichts da ist."""
        sonne = self.hass.states.get("sun.sun")
        try:
            hoehe = float(sonne.attributes["elevation"])
        except (AttributeError, KeyError, TypeError, ValueError):
            return 0.0
        if hoehe <= -6:
            return 0.0
        if hoehe < 0:
            return 400.0 * (1 + hoehe / 6)
        return 400.0 + 35000.0 * math.sin(math.radians(hoehe))

    async def aktuell(self) -> tuple[float, str]:
        lux = self._vom_sensor()
        if lux is not None:
            return lux, "sensor"
        if self.web:
            if zeit.monotonic() - self._web_gefragt > WEB_ABSTAND_S or not self._reihe:
                if zeit.monotonic() - self._web_gefragt > 60:
                    await self._web_holen()
            lux = self._aus_reihe()
            if lux is not None:
                return max(0.0, lux), "open-meteo"
        return self._vom_sonnenstand(), "sonnenstand"
