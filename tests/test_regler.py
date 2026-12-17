"""Die Integration in Home Assistant: Schalter, Nachstellen, Ende beim Ausschalten, Lernen."""
from datetime import datetime, timedelta
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from homeassistant.core import Context, HomeAssistant
from homeassistant.util import dt as dt_util

from custom_components.adaptives_licht.const import DOMAIN

LICHT = "light.zimmer"
LUX = "sensor.aussen_lux"
SCHALTER = "switch.adaptives_licht_zimmer_automatik"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(hass, enable_custom_integrations):
    hass.config.language = "de"
    yield


def _licht(hass, prozent, kontext=None):
    if prozent is None:
        hass.states.async_set(LICHT, "off", {}, context=kontext)
    else:
        hass.states.async_set(LICHT, "on", {"brightness": round(prozent * 2.55)}, context=kontext)


async def _aufbau(hass: HomeAssistant, freezer, uhr="12:00", lux=5000, prozent=80, optionen=None):
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(f"2026-12-08 {uhr}:00+01:00")
    hass.states.async_set(LUX, str(lux), {"device_class": "illuminance"})
    _licht(hass, prozent)
    entry = MockConfigEntry(
        domain=DOMAIN, title="Adaptives Licht Zimmer", data={"licht": LICHT},
        options={"lux_sensor": LUX, "web": False, **(optionen or {})},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    regler = entry.runtime_data
    regler.wert_setzen("tag", 100)
    regler.wert_setzen("abend", 40)
    regler.wert_setzen("lux_100", 10000)
    await hass.async_block_till_done()
    return entry, regler


async def _weiter(hass, freezer, sekunden):
    freezer.tick(timedelta(seconds=sekunden))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def test_entitaeten_und_soll(hass: HomeAssistant, freezer) -> None:
    await _aufbau(hass, freezer)
    assert hass.states.get(SCHALTER).state == "off"
    assert hass.states.get("sensor.adaptives_licht_zimmer_soll_helligkeit").state == "50"
    aussen = hass.states.get("sensor.adaptives_licht_zimmer_aussenhelligkeit")
    assert aussen.state == "5000"
    assert aussen.attributes["quelle"] == "sensor"


async def test_einschalten_stellt_die_lampe(hass: HomeAssistant, freezer) -> None:
    await _aufbau(hass, freezer)
    rufe = async_mock_service(hass, "light", "turn_on")
    await hass.services.async_call("switch", "turn_on", {"entity_id": SCHALTER}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get(SCHALTER).state == "on"
    assert len(rufe) == 1
    assert rufe[0].data["brightness_pct"] == 50
    assert rufe[0].data["entity_id"] == LICHT


async def test_einschalten_bei_dunkler_lampe_macht_sie_an(hass: HomeAssistant, freezer) -> None:
    await _aufbau(hass, freezer, uhr="23:00", lux=0, prozent=None)
    rufe = async_mock_service(hass, "light", "turn_on")
    await hass.services.async_call("switch", "turn_on", {"entity_id": SCHALTER}, blocking=True)
    await hass.async_block_till_done()
    assert rufe[0].data["brightness_pct"] == 40             # spaet abends: gemuetlich


async def test_ohne_automatik_bleibt_die_lampe_in_ruhe(hass: HomeAssistant, freezer) -> None:
    await _aufbau(hass, freezer)
    rufe = async_mock_service(hass, "light", "turn_on")
    hass.states.async_set(LUX, "0")
    await _weiter(hass, freezer, 600)
    assert rufe == []


async def test_nachstellen_in_kleinen_schritten(hass: HomeAssistant, freezer) -> None:
    _, regler = await _aufbau(hass, freezer)
    rufe = async_mock_service(hass, "light", "turn_on")
    await hass.services.async_call("switch", "turn_on", {"entity_id": SCHALTER}, blocking=True)
    _licht(hass, 50, rufe[0].context)
    await hass.async_block_till_done()
    hass.states.async_set(LUX, "0")                         # dicke Wolke: draussen dunkel
    for _ in range(40):
        await _weiter(hass, freezer, 30)
        if len(rufe) > 1:
            _licht(hass, rufe[-1].data["brightness_pct"], rufe[-1].context)
    werte = [r.data["brightness_pct"] for r in rufe]
    assert werte[-1] == 100                                  # am Ende volle Lampe
    assert all(0 < b - a <= 10 for a, b in zip(werte, werte[1:]))   # nie mehr als 10 Punkte auf einmal
    assert regler.gelernt == ""                              # eigene Befehle sind keine Handverstellung


async def test_lampe_aus_beendet_die_automatik(hass: HomeAssistant, freezer) -> None:
    await _aufbau(hass, freezer, optionen={"aus_beendet": True})
    rufe = async_mock_service(hass, "light", "turn_on")
    await hass.services.async_call("switch", "turn_on", {"entity_id": SCHALTER}, blocking=True)
    _licht(hass, None)
    await hass.async_block_till_done()
    assert hass.states.get(SCHALTER).state == "off"
    await _weiter(hass, freezer, 300)
    assert len(rufe) == 1                                    # danach wird nichts mehr gestellt


async def test_von_hand_verstellt_wird_gelernt(hass: HomeAssistant, freezer) -> None:
    _, regler = await _aufbau(hass, freezer, uhr="23:00", lux=0, prozent=60, optionen={"hand_beendet": False})
    rufe = async_mock_service(hass, "light", "turn_on")
    await hass.services.async_call("switch", "turn_on", {"entity_id": SCHALTER}, blocking=True)
    _licht(hass, 40, rufe[0].context)
    await _weiter(hass, freezer, 10)
    _licht(hass, 25)                                         # am Taster dunkler gedimmt (Meldung vom Geraet)
    await hass.async_block_till_done()
    await _weiter(hass, freezer, 4)
    assert regler.werte.abend == 35.5                       # rueckt 30 % auf die Wahl zu (40 → 25)
    assert regler.werte.tag == 100
    assert hass.states.get("number.adaptives_licht_zimmer_helligkeit_gemutlich_spat_abends").state == "35.5"
    assert "abend 40 → 35.5" in hass.states.get(SCHALTER).attributes["zuletzt_gelernt"]
    assert hass.states.get("sensor.adaptives_licht_zimmer_soll_helligkeit").state == "25"   # fuer jetzt gilt die Wahl
    assert hass.states.get(SCHALTER).state == "on"           # die Automatik bleibt an
    await _weiter(hass, freezer, 120)
    assert len(rufe) == 1                                    # und zieht nicht zurueck


async def test_andere_automation_wird_nicht_gelernt(hass: HomeAssistant, freezer) -> None:
    _, regler = await _aufbau(hass, freezer, uhr="23:00", lux=0, prozent=60)
    rufe = async_mock_service(hass, "light", "turn_on")
    await hass.services.async_call("switch", "turn_on", {"entity_id": SCHALTER}, blocking=True)
    _licht(hass, 40, rufe[0].context)
    await _weiter(hass, freezer, 10)
    _licht(hass, 90, Context(parent_id="01JAUTOMATION"))     # eine Automation hat hell gestellt
    await hass.async_block_till_done()
    await _weiter(hass, freezer, 4)
    assert regler.werte.abend == 40                          # nichts gelernt
    for _ in range(8):
        await _weiter(hass, freezer, 30)
        if len(rufe) > 1:
            _licht(hass, rufe[-1].data["brightness_pct"], rufe[-1].context)
    assert rufe[-1].data["brightness_pct"] == 40             # die Regelung zieht zurueck


async def test_werte_und_zustand_ueberleben_das_neuladen(hass: HomeAssistant, freezer) -> None:
    entry, regler = await _aufbau(hass, freezer)
    async_mock_service(hass, "light", "turn_on")
    await hass.services.async_call("switch", "turn_on", {"entity_id": SCHALTER}, blocking=True)
    regler.wert_setzen("abend", 33)
    await _weiter(hass, freezer, 5)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.werte.abend == 33
    assert hass.states.get(SCHALTER).state == "on"


async def test_sensor_ausgefallen_nimmt_den_sonnenstand(hass: HomeAssistant, freezer) -> None:
    await _aufbau(hass, freezer)
    hass.states.async_set(LUX, "unavailable")
    hass.states.async_set("sun.sun", "above_horizon", {"elevation": 20})
    await _weiter(hass, freezer, 30)
    aussen = hass.states.get("sensor.adaptives_licht_zimmer_aussenhelligkeit")
    assert aussen.attributes["quelle"] == "sonnenstand"


async def test_open_meteo_als_ersatz(hass: HomeAssistant, freezer, aioclient_mock) -> None:
    jetzt = datetime.fromisoformat("2026-12-08T12:00:00+01:00").timestamp()
    aioclient_mock.get(
        "https://api.open-meteo.com/v1/forecast",
        json={"minutely_15": {"time": [jetzt - 900, jetzt, jetzt + 900], "shortwave_radiation": [80.0, 100.0, 120.0]}},
    )
    hass.config.latitude = 48.123456
    hass.config.longitude = 11.987654
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to("2026-12-08 12:00:00+01:00")
    _licht(hass, 80)
    entry = MockConfigEntry(domain=DOMAIN, title="Adaptives Licht Zimmer", data={"licht": LICHT}, options={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    aussen = hass.states.get("sensor.adaptives_licht_zimmer_aussenhelligkeit")
    assert aussen.attributes["quelle"] == "open-meteo"
    assert aussen.state == "12000"                           # 100 W/m2 mal 120
    # der Standort geht nur auf zwei Nachkommastellen gerundet hinaus
    url = str(aioclient_mock.mock_calls[0][1])
    assert "latitude=48.12" in url and "48.123" not in url
    assert "longitude=11.99" in url


async def test_einrichtung(hass: HomeAssistant) -> None:
    hass.states.async_set(LICHT, "on", {"friendly_name": "Zimmer", "brightness": 100})
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert r["type"] == "form"
    r = await hass.config_entries.flow.async_configure(
        r["flow_id"],
        {"licht": LICHT, "web": True, "abend_von": "19:30:00", "abend_bis": "22:00:00",
         "morgen": "04:00:00", "minimum": 5, "lernen": True},
    )
    assert r["type"] == "create_entry"
    assert r["title"] == "Adaptives Licht Zimmer"
    assert r["data"] == {"licht": LICHT}
    await hass.async_block_till_done()
    assert hass.states.get(SCHALTER) is not None


async def test_arbeitslicht_ist_heller_und_lernt_getrennt(hass: HomeAssistant, freezer) -> None:
    hass.states.async_set("input_boolean.arbeit", "off")
    _, regler = await _aufbau(hass, freezer, uhr="23:00", lux=0, prozent=40, optionen={"arbeit_entitaet": "input_boolean.arbeit", "hand_beendet": False})
    regler.wert_setzen("arbeit", 90)
    regler.wert_setzen("arbeit_abend", 60)
    rufe = async_mock_service(hass, "light", "turn_on")
    await hass.services.async_call("switch", "turn_on", {"entity_id": SCHALTER}, blocking=True)
    _licht(hass, 40, rufe[0].context)
    await hass.async_block_till_done()
    assert rufe[0].data["brightness_pct"] == 40             # gemuetlich, spaet abends
    soll = "sensor.adaptives_licht_zimmer_soll_helligkeit"
    assert hass.states.get(soll).attributes["stufe"] == "gemütlich"
    hass.states.async_set("input_boolean.arbeit", "on")      # jetzt wird gearbeitet
    await hass.async_block_till_done()
    assert hass.states.get(soll).state == "60"
    assert hass.states.get(soll).attributes["stufe"] == "arbeiten"
    for _ in range(6):
        await _weiter(hass, freezer, 30)
        if len(rufe) > 1:
            _licht(hass, rufe[-1].data["brightness_pct"], rufe[-1].context)
    werte = [r.data["brightness_pct"] for r in rufe]
    assert werte[-1] == 60 and werte[1] == 60                # Stufenwechsel: in einem Zug zur neuen Stufe (1.4.1)
    assert rufe[1].data["transition"] == 25               # heller: langsam (1.5.1)
    await _weiter(hass, freezer, 10)
    _licht(hass, 70)                                         # beim Arbeiten von Hand heller gestellt
    await hass.async_block_till_done()
    await _weiter(hass, freezer, 4)
    assert regler.werte.arbeit_abend == 63                   # gelernt wird die Arbeitsstufe (30 % von 60 → 70) ...
    assert regler.werte.abend == 40                          # ... die gemuetliche bleibt
    assert hass.states.get(soll).state == "70"                # fuer jetzt gilt die Wahl
    hass.states.async_set("input_boolean.arbeit", "off")
    await hass.async_block_till_done()
    assert hass.states.get(soll).state == "40"                # Stufenwechsel: der Versatz ist weg


async def test_bis_zum_anschlag_gedimmt_wirft_den_wert_nicht_um(hass: HomeAssistant, freezer) -> None:
    """Max am 8.12.: einmal ganz hoch, einmal ganz runter gedimmt - danach stand der Tageswert auf 1 %."""
    _, regler = await _aufbau(hass, freezer, uhr="17:00", lux=0, prozent=55, optionen={"hand_beendet": False})
    regler.wert_setzen("tag", 55)
    rufe = async_mock_service(hass, "light", "turn_on")
    await hass.services.async_call("switch", "turn_on", {"entity_id": SCHALTER}, blocking=True)
    _licht(hass, 55, rufe[0].context)
    await _weiter(hass, freezer, 10)
    _licht(hass, 100)
    await hass.async_block_till_done()
    await _weiter(hass, freezer, 4)
    _licht(hass, 1)
    await hass.async_block_till_done()
    await _weiter(hass, freezer, 4)
    assert 40 <= regler.werte.tag <= 60                     # 55 → 68,5 → 48,2: bleibt in der Naehe
    assert hass.states.get("sensor.adaptives_licht_zimmer_soll_helligkeit").state == "5"    # Minimum, wie gewaehlt
    await _weiter(hass, freezer, 300)
    assert rufe[-1].data["brightness_pct"] <= 5             # die Lampe bleibt unten
    # naechstes Einschalten: wieder der gemerkte Wert, nicht der Anschlag
    _licht(hass, None)
    await hass.async_block_till_done()
    await hass.services.async_call("switch", "turn_on", {"entity_id": SCHALTER}, blocking=True)
    # (das lernende Modell hat den einen Griff auf 1 % als Beispiel: er zieht ein Drittel, nicht mehr)
    assert 28 <= rufe[-1].data["brightness_pct"] <= 60
    assert len(regler.beispiele) == 1 and regler.beispiele[0].prozent == 1


async def test_neustart_laesst_die_lampe_wo_sie_ist(hass: HomeAssistant, freezer) -> None:
    entry, regler = await _aufbau(hass, freezer, uhr="17:00", lux=0, prozent=55, optionen={"hand_beendet": False})
    rufe = async_mock_service(hass, "light", "turn_on")
    await hass.services.async_call("switch", "turn_on", {"entity_id": SCHALTER}, blocking=True)
    _licht(hass, 100, rufe[0].context)
    await _weiter(hass, freezer, 10)
    _licht(hass, 20)                                         # von Hand auf 20 %
    await hass.async_block_till_done()
    await _weiter(hass, freezer, 5)
    werte_vorher = regler.werte
    hass.states.async_remove(LICHT)                          # Neustart: die Lampe ist noch nicht geladen
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(SCHALTER).state == "on"           # die Automatik bleibt gemerkt
    anzahl = len(rufe)
    _licht(hass, 20)
    await hass.async_block_till_done()
    for _ in range(6):
        await _weiter(hass, freezer, 30)
    assert len(rufe) == anzahl                               # nichts gestellt: die Lampe bleibt bei 20 %
    assert entry.runtime_data.werte == werte_vorher          # und das Auftauchen der Lampe ist kein Lernen
    assert hass.states.get("sensor.adaptives_licht_zimmer_soll_helligkeit").state == "20"


async def test_von_hand_gedimmt_beendet_die_automatik(hass: HomeAssistant, freezer) -> None:
    """Max am 8.12.: Dimme ich, waehrend die Automatik an ist, geht die Automatik aus."""
    _, regler = await _aufbau(hass, freezer, uhr="17:00", lux=0, prozent=55)
    rufe = async_mock_service(hass, "light", "turn_on")
    await hass.services.async_call("switch", "turn_on", {"entity_id": SCHALTER}, blocking=True)
    _licht(hass, 100, rufe[0].context)
    await _weiter(hass, freezer, 10)
    assert hass.states.get(SCHALTER).state == "on"
    _licht(hass, 30)                                         # am Taster gedimmt (Meldung vom Geraet)
    await hass.async_block_till_done()
    assert hass.states.get(SCHALTER).state == "off"          # sofort aus
    assert regler.werte.tag == 100                           # nichts gelernt
    await _weiter(hass, freezer, 300)
    assert len(rufe) == 1                                    # und die Lampe bleibt, wo sie hingestellt wurde
    # eine andere Automation beendet sie nicht
    await hass.services.async_call("switch", "turn_on", {"entity_id": SCHALTER}, blocking=True)
    _licht(hass, 100, rufe[-1].context)
    await _weiter(hass, freezer, 10)
    _licht(hass, 50, Context(parent_id="01JAUTOMATION"))
    await hass.async_block_till_done()
    assert hass.states.get(SCHALTER).state == "on"


async def test_lampe_aus_und_wieder_an_die_automatik_bleibt(hass: HomeAssistant, freezer) -> None:
    """Max am 8.12.: Wandtaster aus und wieder an - die Automatik bleibt an."""
    await _aufbau(hass, freezer, uhr="17:00", lux=0, prozent=55)
    rufe = async_mock_service(hass, "light", "turn_on")
    await hass.services.async_call("switch", "turn_on", {"entity_id": SCHALTER}, blocking=True)
    _licht(hass, 100, rufe[0].context)
    await _weiter(hass, freezer, 40)
    _licht(hass, None)                                       # am Wandtaster aus
    await hass.async_block_till_done()
    assert hass.states.get(SCHALTER).state == "on"
    await _weiter(hass, freezer, 300)
    assert len(rufe) == 1                                    # aus bleibt aus: die Automatik macht kein Licht an
    _licht(hass, 60)                                         # wieder an (der Dimmer nimmt seine letzte Helligkeit)
    await hass.async_block_till_done()
    assert hass.states.get(SCHALTER).state == "on"           # kein "von Hand gedimmt"
    for _ in range(8):
        await _weiter(hass, freezer, 30)
        if len(rufe) > 1:
            _licht(hass, rufe[-1].data["brightness_pct"], rufe[-1].context)
    assert rufe[-1].data["brightness_pct"] == 100            # und regelt von dort wieder auf den Sollwert


BETT = "light.bett"
MODELL = "sensor.adaptives_licht_zimmer_modell_korrektur"


async def test_modell_lernt_aus_der_wahl_nach_dem_abschalten(hass: HomeAssistant, freezer) -> None:
    """Max dimmt von Hand (die Automatik endet damit) - beim naechsten Einschalten weiss sie es, je Lage."""
    hass.states.async_set(BETT, "on")
    hass.states.async_set("input_boolean.arbeit", "off")
    hass.states.async_set("binary_sensor.wecker", "off")
    _, regler = await _aufbau(hass, freezer, uhr="23:00", lux=0, prozent=40, optionen={
        "arbeit_entitaet": "input_boolean.arbeit", "nebenlicht": BETT, "lernpause": ["binary_sensor.wecker"]})
    rufe = async_mock_service(hass, "light", "turn_on")
    await hass.services.async_call("switch", "turn_on", {"entity_id": SCHALTER}, blocking=True)
    _licht(hass, 40, rufe[0].context)
    await _weiter(hass, freezer, 10)
    # drei Abende: jedes Mal von Hand auf 16 % (die Automatik geht dabei aus), dann wieder ein
    for abend in range(3):
        _licht(hass, 25)
        await hass.async_block_till_done()
        _licht(hass, 16)
        await hass.async_block_till_done()
        assert hass.states.get(SCHALTER).state == "off"
        await _weiter(hass, freezer, 61)
        assert len(regler.beispiele) == abend + 1 and regler.beispiele[-1].prozent == 16
        freezer.tick(timedelta(hours=24) - timedelta(seconds=61))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
        rufe.clear()
        await hass.services.async_call("switch", "turn_on", {"entity_id": SCHALTER}, blocking=True)
        _licht(hass, rufe[-1].data["brightness_pct"], rufe[-1].context)
        await _weiter(hass, freezer, 10)
    assert rufe[-1].data["brightness_pct"] in range(24, 28)   # 40 -> drei Beispiele ziehen 60 % des Weges zu 16
    z = hass.states.get(MODELL)
    assert float(z.state) < -12 and z.attributes["davon_von_hand"] == 3 and z.attributes["gruende"]
    # andere Lage: beim Arbeiten gilt weiter die Kurve
    hass.states.async_set("input_boolean.arbeit", "on")
    await hass.async_block_till_done()
    assert abs(float(hass.states.get(MODELL).state)) < 0.5
    hass.states.async_set("input_boolean.arbeit", "off")
    await hass.async_block_till_done()
    # Bettlampe aus: die Erfahrung gilt dort kaum - und das Hauptlicht geht in einem Zug mit
    rufe.clear()
    hass.states.async_set(BETT, "off")
    await hass.async_block_till_done()
    assert rufe and rufe[-1].data["brightness_pct"] >= 38 and rufe[-1].data["transition"] == 8
    # das Modell abschalten: nur noch die Kurve
    _licht(hass, rufe[-1].data["brightness_pct"], rufe[-1].context)
    hass.states.async_set(BETT, "on")
    await hass.async_block_till_done()
    await hass.services.async_call("switch", "turn_off", {"entity_id": "switch.adaptives_licht_zimmer_lernendes_modell"}, blocking=True)
    assert hass.states.get("sensor.adaptives_licht_zimmer_soll_helligkeit").state == "40"
    antwort = await hass.services.async_call(DOMAIN, "modell_lesen", {}, blocking=True, return_response=True)
    assert sum(b["art"] == "hand" for b in antwort["beispiele"]) == 3 and antwort["lage"]["nebenlicht"] is True


async def test_modell_lernt_nicht_in_der_lernpause_und_nicht_von_der_regelung(hass: HomeAssistant, freezer) -> None:
    hass.states.async_set("binary_sensor.wecker", "on")
    _, regler = await _aufbau(hass, freezer, uhr="23:00", lux=0, prozent=40, optionen={"lernpause": ["binary_sensor.wecker"]})
    _licht(hass, 80)                                         # Automatik aus, jemand stellt - aber der Wecker laeuft
    await hass.async_block_till_done()
    await _weiter(hass, freezer, 61)
    assert regler.beispiele == []
    hass.states.async_set("binary_sensor.wecker", "off")
    rufe = async_mock_service(hass, "light", "turn_on")
    await hass.services.async_call("switch", "turn_on", {"entity_id": SCHALTER}, blocking=True)
    _licht(hass, rufe[-1].data["brightness_pct"], rufe[-1].context)   # die Regelung stellt: kein Beispiel
    await _weiter(hass, freezer, 61)
    assert regler.beispiele == []
    _licht(hass, None)                                       # aus und wieder an: kein Beispiel
    await hass.async_block_till_done()
    _licht(hass, 40)
    await _weiter(hass, freezer, 61)
    assert regler.beispiele == []
    await _weiter(hass, freezer, 1800)                       # eine halbe Stunde unberuehrt: stille Zustimmung
    assert [b.art for b in regler.beispiele] == ["blieb"]


async def test_modell_ueberdauert_das_neuladen(hass: HomeAssistant, freezer) -> None:
    entry, regler = await _aufbau(hass, freezer, uhr="23:00", lux=0, prozent=40)
    _licht(hass, 20)
    await hass.async_block_till_done()
    await _weiter(hass, freezer, 61)
    assert len(regler.beispiele) == 1
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert len(entry.runtime_data.beispiele) == 1 and entry.runtime_data.beispiele[0].prozent == 20


async def test_vorstufe_halbe_helligkeit_dann_gemuetlich(hass: HomeAssistant, freezer) -> None:
    """Max am 17.12.2026: endet das Arbeitslicht, geht die Lampe erst auf die Haelfte; kommt man zurueck,
    wird es wieder hell, sonst nach der Zeit gemuetlich."""
    from datetime import timedelta

    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    hass.states.async_set("input_boolean.arbeit", "on")
    _, regler = await _aufbau(hass, freezer, uhr="23:00", lux=0, prozent=40, optionen={"arbeit_entitaet": "input_boolean.arbeit", "hand_beendet": False})
    regler.wert_setzen("arbeit_abend", 60)
    regler.wert_setzen("abend", 20)
    regler.wert_setzen("vorstufe_min", 2)
    rufe = async_mock_service(hass, "light", "turn_on")
    await hass.services.async_call("switch", "turn_on", {"entity_id": SCHALTER}, blocking=True)
    _licht(hass, 60, rufe[0].context)
    await hass.async_block_till_done()
    assert regler.soll == 60 and not regler.vorstufe
    hass.states.async_set("input_boolean.arbeit", "off")
    await hass.async_block_till_done()
    assert regler.vorstufe and regler.soll == 30
    assert rufe[-1].data["brightness_pct"] == 30
    hass.states.async_set("input_boolean.arbeit", "on")        # wieder da: wieder hell
    await hass.async_block_till_done()
    assert not regler.vorstufe and regler.soll == 60
    hass.states.async_set("input_boolean.arbeit", "off")
    await hass.async_block_till_done()
    assert regler.soll == 30
    regler._vor_bis = 0.0  # noqa: SLF001 - die monotone Uhr laeuft im Test nicht mit
    freezer.tick(timedelta(seconds=121))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert not regler.vorstufe and regler.soll == 20
    assert rufe[-1].data["brightness_pct"] == 20
