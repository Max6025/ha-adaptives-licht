"""Feste Werte der Integration."""
DOMAIN = "adaptives_licht"

CONF_LICHT = "licht"
CONF_LUX_SENSOR = "lux_sensor"
CONF_WEB = "web"
CONF_ABEND_VON = "abend_von"
CONF_ABEND_BIS = "abend_bis"
CONF_MORGEN = "morgen"
CONF_MINIMUM = "minimum"
CONF_LERNEN = "lernen"
CONF_ARBEIT = "arbeit_entitaet"
CONF_HAND_BEENDET = "hand_beendet"
CONF_AUS_BEENDET = "aus_beendet"
CONF_NEBENLICHT = "nebenlicht"
CONF_LERNPAUSE = "lernpause"

STANDARD = {
    CONF_WEB: True,
    CONF_ABEND_VON: "19:30:00",
    CONF_ABEND_BIS: "22:00:00",
    CONF_MORGEN: "04:00:00",
    CONF_MINIMUM: 5,
    CONF_LERNEN: True,
    CONF_HAND_BEENDET: True,
    CONF_AUS_BEENDET: False,
}

TAKT_S = 30                 # so oft wird neu gerechnet
GLAETTEN_S = 180            # Zeitkonstante fuer die Aussenhelligkeit (Wolken sollen nicht flackern)
SCHWELLE = 2                # erst ab so vielen Prozentpunkten wird die Lampe nachgestellt
SCHRITT_MAX = 10            # hoechstens so viele Prozentpunkte je Takt
UEBERGANG_S = 4             # so weich stellt die Lampe nach
STUFE_HOCH_S = 25           # ... und so lange, wenn es dabei heller wird (Max am 16.12.2026: nicht „volle Kanne hoch“)
STUFE_UEBERGANG_S = 8       # Wechsel zwischen Arbeits- und gemuetlicher Stufe: in einem Zug, so lange dauert er
LERNANTEIL = 0.3            # so weit rueckt ein gemerkter Wert je Handverstellung auf die Wahl zu (gleitender Durchschnitt)
HAND_RUHE_S = 60            # so lange muss eine von Hand gewaehlte Helligkeit stehen, bevor sie ein Beispiel wird
BLIEB_S = 1800              # so lange unberuehrt: stille Zustimmung
RUHE_S = 3                  # so lange muss eine Handverstellung stehen, bevor sie gelernt wird
SENSOR_ALT_S = 6 * 3600     # aelter als das: der Lux-Sensor gilt als ausgefallen (nachts meldet er stundenlang 0)
WEB_ABSTAND_S = 600         # hoechstens so oft wird Open-Meteo gefragt
LUX_JE_WATT = 120           # Tageslicht: rund 120 Lux je W/m2 Globalstrahlung
