"""Der Regler: rechnet im Takt die Soll-Helligkeit und stellt die Lampe nach, solange die Automatik an ist."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, replace
from datetime import datetime, time, timedelta
import logging
import time as zeit

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_ENTITY_ID, STATE_OFF, STATE_ON
from homeassistant.core import CALLBACK_TYPE, Context, Event, HomeAssistant, callback
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    CONF_ABEND_BIS,
    CONF_ABEND_VON,
    CONF_ARBEIT,
    CONF_AUS_BEENDET,
    CONF_HAND_BEENDET,
    CONF_LERNEN,
    CONF_LICHT,
    CONF_LUX_SENSOR,
    CONF_MINIMUM,
    CONF_MORGEN,
    CONF_WEB,
    DOMAIN,
    GLAETTEN_S,
    LERNANTEIL,
    RUHE_S,
    SCHRITT_MAX,
    STUFE_HOCH_S,
    STUFE_UEBERGANG_S,
    SCHWELLE,
    BLIEB_S,
    CONF_LERNPAUSE,
    CONF_NEBENLICHT,
    HAND_RUHE_S,
    STANDARD,
    TAKT_S,
    UEBERGANG_S,
)
from .kurve import Ergebnis, Werte, Zeiten, lernen, rechnen
from .modell import BLIEB, HAND, Beispiel, Lage, Urteil, als_daten, aufnehmen, aus_daten, urteilen
from .quelle import Aussenlicht

_LOGGER = logging.getLogger(__name__)


def _uhrzeit(text: str) -> time:
    teile = [int(x) for x in str(text).split(":")]
    return time(*(teile + [0, 0])[:3])


def _prozent(zustand) -> int | None:
    """Helligkeit eines Licht-Zustands in Prozent, None wenn aus oder unbekannt."""
    if zustand is None or zustand.state != STATE_ON:
        return None
    hell = zustand.attributes.get("brightness")
    if hell is None:
        return None
    return max(1, round(hell / 255 * 100))


class Regler:
    """Haelt den Zustand einer geregelten Lampe."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        wahl = {**STANDARD, **entry.options}
        self.licht: str = entry.data[CONF_LICHT]
        self.lernen_an: bool = bool(wahl[CONF_LERNEN])
        # Von Hand gedimmt: die Automatik endet (Max' Wunsch) - oder sie lernt daraus und regelt weiter
        self.hand_beendet: bool = bool(wahl[CONF_HAND_BEENDET])
        # Lampe aus: die Automatik bleibt an und regelt weiter, sobald die Lampe wieder brennt (Max' Wunsch) -
        # oder sie endet mit dem Ausschalten
        self.aus_beendet: bool = bool(wahl[CONF_AUS_BEENDET])
        self.zeiten = Zeiten(
            abend_von=_uhrzeit(wahl[CONF_ABEND_VON]),
            abend_bis=_uhrzeit(wahl[CONF_ABEND_BIS]),
            morgen=_uhrzeit(wahl[CONF_MORGEN]),
            minimum=float(wahl[CONF_MINIMUM]),
        )
        self.quelle = Aussenlicht(hass, wahl.get(CONF_LUX_SENSOR) or None, bool(wahl[CONF_WEB]))
        self.arbeit_entitaet: str | None = wahl.get(CONF_ARBEIT) or None
        # Das lernende Modell (modell.py): Nebenlicht = eine zweite Lampe im Raum (Bettlampe), deren An/Aus zur
        # Lage gehoert; Lernpause = solange eine dieser Entitaeten an ist, wird nichts gelernt (Weckablauf).
        self.nebenlicht_entitaet: str | None = wahl.get(CONF_NEBENLICHT) or None
        self.lernpause: list[str] = list(wahl.get(CONF_LERNPAUSE) or [])
        self.modell_an = True
        self.beispiele: list[Beispiel] = []
        self.urteil: Urteil | None = None
        self.modell_notiz = ""                   # was zuletzt dazukam, als Text
        self._beispiel_warten: CALLBACK_TYPE | None = None
        self._ist_seit = 0.0                     # seit wann die Lampe unveraendert steht (Uhrzeit)
        self._blieb_um = 0.0
        self.werte = Werte()
        self.aktiv = False
        self.lux: float | None = None           # geglaettet
        self.lux_quelle = ""
        self.ergebnis: Ergebnis | None = None
        self.gelernt = ""                        # was zuletzt gelernt wurde, als Text
        self._speicher: Store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")
        self._hoerer: list[Callable[[], None]] = []
        self._abbau: list[CALLBACK_TYPE] = []
        self._befehl: int | None = None          # zuletzt gestellte Helligkeit
        self._befehl_um = 0.0
        self._arbeitswechsel = False      # ... und zwar wegen der Arbeitsstufe
        self._stufenwechsel = False       # die Arbeitsstufe hat eben gewechselt: in einem Zug zur neuen
        self._vor_bis = 0.0               # Vorstufe: bis dahin (monotone Uhr) gilt ...
        self._vor_wert = 0.0              # ... diese Helligkeit statt der gemuetlichen Stufe
        self._vor_ende_ab: CALLBACK_TYPE | None = None
        self._eigen_bis = 0.0                    # bis dahin stammen Meldungen der Lampe von uns
        self._eigene: set[str] = set()           # Kontexte unserer eigenen Befehle
        self._hand: CALLBACK_TYPE | None = None  # wartende Handverstellung
        # Von Hand verstellt: der Abstand zur Rechnung gilt, bis die Automatik endet oder die Stufe wechselt.
        self.versatz = 0.0
        self._uebernehmen = False                # nach einem Neustart: die Lampe erst einmal lassen, wie sie ist

    # ---------- Aufbau ----------
    async def starten(self) -> None:
        alt = await self._speicher.async_load() or {}
        try:
            self.werte = Werte(**{k: float(v) for k, v in (alt.get("werte") or {}).items()})
        except (TypeError, ValueError):
            self.werte = Werte()
        self.beispiele = aus_daten(alt.get("beispiele"))
        self.modell_an = bool(alt.get("modell_an", True))
        self._ist_seit = self._uhr()
        zustand = self.hass.states.get(self.licht)
        # Beim Start von Home Assistant ist die Lampe oft noch nicht geladen: dann gilt der gemerkte Stand,
        # und ihr erstes "aus" beendet die Automatik wie gewohnt.
        self.aktiv = bool(alt.get("aktiv")) and (zustand is None or zustand.state != STATE_OFF)
        self._uebernehmen = self.aktiv
        self._befehl = _prozent(zustand)
        self._abbau.append(async_track_state_change_event(self.hass, [self.licht], self._licht_geaendert))
        if self.arbeit_entitaet:
            self._abbau.append(
                async_track_state_change_event(self.hass, [self.arbeit_entitaet], self._arbeit_geaendert)
            )
        if self.nebenlicht_entitaet:
            self._abbau.append(
                async_track_state_change_event(self.hass, [self.nebenlicht_entitaet], self._nebenlicht_geaendert)
            )
        self._abbau.append(async_track_time_interval(self.hass, self._takt, timedelta(seconds=TAKT_S)))
        await self._takt()

    async def beenden(self) -> None:
        self._vor_weg()
        for weg in self._abbau:
            weg()
        self._abbau.clear()
        if self._hand:
            self._hand()
            self._hand = None
        if self._beispiel_warten:
            self._beispiel_warten()
            self._beispiel_warten = None
        # was noch nicht geschrieben ist (das Speichern laeuft verzoegert), jetzt festhalten
        await self._speicher.async_save(self._daten())

    def anmelden(self, hoerer: Callable[[], None]) -> Callable[[], None]:
        self._hoerer.append(hoerer)
        return lambda: self._hoerer.remove(hoerer)

    @callback
    def _melden(self) -> None:
        for hoerer in list(self._hoerer):
            hoerer()

    def _sichern(self) -> None:
        self._speicher.async_delay_save(self._daten, 2)

    def _daten(self) -> dict:
        return {
            "werte": asdict(self.werte), "aktiv": self.aktiv, "modell_an": self.modell_an,
            "beispiele": als_daten(self.beispiele),
        }

    # ---------- Bedienung ----------
    async def einschalten(self) -> None:
        self.aktiv = True
        self.versatz = 0.0
        self._uebernehmen = False
        self.lux = None                          # frisch messen, nicht den geglaetteten Altwert nehmen
        self._sichern()
        await self._takt(sofort=True)
        self._melden()

    async def ausschalten(self) -> None:
        self.aktiv = False
        self.versatz = 0.0
        self._sichern()
        self._melden()

    def wert_setzen(self, name: str, wert: float) -> None:
        self.werte = replace(self.werte, **{name: float(wert)})
        self._sichern()
        self.hass.async_create_task(self._takt())

    # ---------- Regeln ----------
    def _jetzt(self) -> datetime:
        return dt_util.now()

    def _uhr(self) -> float:
        return dt_util.utcnow().timestamp()

    @property
    def grundlage(self) -> float:
        """Die Helligkeit ohne den Versatz dieser Sitzung: was das Modell meint, sonst die Kurve."""
        if self.vorstufe:
            return self._vor_wert
        if self.urteil is not None:
            return self.urteil.prozent
        return 1.0 if self.ergebnis is None else self.ergebnis.lampe

    @property
    def soll(self) -> int:
        """Was die Lampe haben soll: Kurve und Modell plus das, was von Hand verstellt wurde."""
        if self.ergebnis is None:
            return 1
        return int(max(self.zeiten.minimum, 1, min(100, round(self.grundlage + self.versatz))))

    # ---------- das lernende Modell ----------
    @property
    def nebenlicht(self) -> bool:
        if not self.nebenlicht_entitaet:
            return False
        zustand = self.hass.states.get(self.nebenlicht_entitaet)
        return zustand is not None and zustand.state == STATE_ON

    def lage(self) -> Lage | None:
        if self.lux is None:
            return None
        jetzt = self._jetzt()
        return Lage(lux=self.lux, minute=jetzt.hour * 60 + jetzt.minute, arbeit=self.arbeit, nebenlicht=self.nebenlicht)

    def _urteilen(self) -> None:
        lage = self.lage()
        if not self.modell_an or lage is None or self.ergebnis is None:
            self.urteil = None
            return
        def grund_fuer(b: Beispiel) -> float:
            uhr = time(int(b.minute // 60) % 24, int(b.minute % 60))
            return rechnen(self.werte, self.zeiten, b.lux, uhr, b.arbeit).lampe

        self.urteil = urteilen(
            self.beispiele, lage, self.ergebnis.lampe, self._uhr(), max(self.zeiten.minimum, 1), grund_fuer
        )

    def _lernen_erlaubt(self) -> bool:
        return not any(
            (z := self.hass.states.get(e)) is not None and z.state == STATE_ON for e in self.lernpause
        )

    def _beispiel(self, prozent: int, art: str) -> None:
        if self.vorstufe:
            return                               # die Vorstufe ist keine Wahl von Max
        lage = self.lage()
        if lage is None or self.ergebnis is None or not self._lernen_erlaubt():
            return
        neu = Beispiel(
            um=self._uhr(), lux=round(lage.lux, 1), minute=lage.minute, arbeit=lage.arbeit,
            nebenlicht=lage.nebenlicht, prozent=float(prozent), grund=round(self.ergebnis.lampe, 1), art=art,
        )
        self.beispiele = aufnehmen(self.beispiele, neu)
        if art == HAND:
            self.modell_notiz = (
                f"{self._jetzt().strftime('%d.%m. %H:%M')}: von Hand {prozent} % (Kurve {neu.grund:g} %), "
                f"{'arbeiten' if lage.arbeit else 'gemütlich'}, Nebenlicht {'an' if lage.nebenlicht else 'aus'}, "
                f"{round(lage.lux)} lx"
            )
            _LOGGER.info("Adaptives Licht %s merkt sich: %s", self.licht, self.modell_notiz)
        self._urteilen()
        if art == HAND and self.aktiv and self.versatz:
            self.versatz = prozent - self.grundlage      # die Wahl gilt weiter genau, nur steckt sie jetzt im Modell
        self._sichern()
        self._melden()

    @callback
    def _beobachten(self, event: Event) -> None:
        """Jede Aenderung der Lampe ansehen - auch bei ausgeschalteter Automatik: was Max waehlt, ist ein Beispiel."""
        neu = event.data.get("new_state")
        ist = _prozent(neu)
        vorher = _prozent(event.data.get("old_state"))
        if ist is None or vorher is None:
            # aus, unbekannt oder eben erst eingeschaltet: keine Wahl einer Helligkeit
            self._ist_seit = self._uhr()
            if ist is None and self._beispiel_warten:
                self._beispiel_warten()
                self._beispiel_warten = None
            return
        if ist == vorher:
            return
        self._ist_seit = self._uhr()
        eigen = neu.context.id in self._eigene or zeit.monotonic() < self._eigen_bis
        if eigen or neu.context.parent_id is not None:
            return                                       # die Regelung selbst oder eine Automation
        if self._beispiel_warten:
            self._beispiel_warten()
        self._beispiel_warten = async_call_later(self.hass, HAND_RUHE_S, self._beispiel_faellig)

    @callback
    def _beispiel_faellig(self, _jetzt: datetime) -> None:
        self._beispiel_warten = None
        ist = _prozent(self.hass.states.get(self.licht))
        if ist is not None:
            self._beispiel(ist, HAND)

    def _blieb_pruefen(self, ist: int | None) -> None:
        jetzt = self._uhr()
        if ist is None or self._beispiel_warten or jetzt - self._ist_seit < BLIEB_S or jetzt - self._blieb_um < BLIEB_S:
            return
        self._blieb_um = jetzt
        self._beispiel(ist, BLIEB)

    @callback
    def _nebenlicht_geaendert(self, event: Event) -> None:
        alt, neu = event.data.get("old_state"), event.data.get("new_state")
        if neu is None or (alt is not None and (alt.state == STATE_ON) == (neu.state == STATE_ON)):
            return                                       # nur An/Aus zaehlt, nicht Farbe oder Helligkeit
        self.versatz = 0.0
        self._stufenwechsel = True
        self.hass.async_create_task(self._takt())

    async def modell_schalten(self, an: bool) -> None:
        self.modell_an = an
        self.versatz = 0.0
        self._stufenwechsel = True
        self._sichern()
        await self._takt()
        self._melden()

    async def modell_vergessen(self) -> int:
        anzahl = len(self.beispiele)
        self.beispiele = []
        self.modell_notiz = f"{self._jetzt().strftime('%d.%m. %H:%M')}: alle {anzahl} Beispiele vergessen"
        self._stufenwechsel = True
        self._sichern()
        await self._takt()
        self._melden()
        return anzahl

    @property
    def arbeit(self) -> bool:
        """Arbeitslicht: die angegebene Entitaet ist an (es wird am PC gearbeitet, gebastelt ...)."""
        if not self.arbeit_entitaet:
            return False
        zustand = self.hass.states.get(self.arbeit_entitaet)
        return zustand is not None and zustand.state == STATE_ON

    @property
    def vorstufe(self) -> bool:
        """Das Arbeitslicht ist eben ausgegangen: die Lampe steht noch auf halber Hoehe, ehe es gemuetlich wird."""
        return zeit.monotonic() < self._vor_bis and not self.arbeit

    def _vor_weg(self) -> None:
        self._vor_bis = 0.0
        if self._vor_ende_ab:
            self._vor_ende_ab()
            self._vor_ende_ab = None

    @callback
    def _vor_ende(self, _jetzt: datetime) -> None:
        self._vor_ende_ab = None
        self._vor_bis = 0.0
        self.versatz = 0.0
        self._stufenwechsel = True
        self.hass.async_create_task(self._takt())

    @callback
    def _arbeit_geaendert(self, event: Event) -> None:
        alt, neu = event.data.get("old_state"), event.data.get("new_state")
        dauer = self.werte.vorstufe_min * 60
        if (self.aktiv and dauer > 0 and alt is not None and alt.state == STATE_ON
                and neu is not None and neu.state == STATE_OFF and self.ergebnis is not None):
            # die Helligkeit, die eben noch galt (Arbeitsstufe samt Handverstellung), anteilig
            self._vor_wert = max(self.zeiten.minimum, 1.0, self.soll * self.werte.vorstufe_anteil / 100)
            self._vor_weg()
            self._vor_bis = zeit.monotonic() + dauer
            self._vor_ende_ab = async_call_later(self.hass, dauer, self._vor_ende)
        else:
            self._vor_weg()
        # Gleich neu rechnen - und in einem Zug zur neuen Stufe (Max am 15.12.2026: fuenf Minuten nicht am PC,
        # "das Licht ist immer noch hell"). Bis 1.4.0 lief die Lampe in den kleinen Schritten dorthin, von 74 auf
        # 19 % dauerte das noch einmal drei Minuten. Die kleinen Schritte bleiben fuer das Tageslicht.
        # Was von Hand verstellt war, galt fuer die alte Stufe.
        # Seit 1.5.1 faehrt der Weg in die hellere Arbeitsstufe langsamer (STUFE_HOCH_S).
        self.versatz = 0.0
        self._stufenwechsel = True
        self._arbeitswechsel = True
        self.hass.async_create_task(self._takt())

    async def _takt(self, _jetzt: datetime | None = None, sofort: bool = False) -> None:
        lux, self.lux_quelle = await self.quelle.aktuell()
        if self.lux is None or sofort:
            self.lux = lux
        else:
            self.lux += (lux - self.lux) * min(1.0, TAKT_S / GLAETTEN_S)
        self.ergebnis = rechnen(self.werte, self.zeiten, self.lux, self._jetzt().time(), self.arbeit)
        self._urteilen()
        self._blieb_pruefen(_prozent(self.hass.states.get(self.licht)))
        self._melden()
        if not self.aktiv or self._hand is not None:
            return
        zustand = self.hass.states.get(self.licht)
        if zustand is None or zustand.state not in (STATE_ON, STATE_OFF):
            return
        ist = _prozent(zustand)
        if self._uebernehmen and ist is not None and not sofort:
            # nach einem Neustart: die Lampe bleibt, wo sie ist - als waere sie von Hand so gestellt
            self._uebernehmen = False
            self.versatz = ist - self.grundlage
            self._befehl = ist
            self._melden()
            return
        soll = self.soll
        if ist is None:
            if not sofort:
                return                           # Lampe aus: nur beim Einschalten der Automatik anmachen
            await self._stellen(soll, 1)
            return
        basis = self._befehl if self._befehl is not None else ist
        if sofort:
            await self._stellen(soll, 2)
            return
        if self._stufenwechsel:
            self._stufenwechsel = False
            arbeit, self._arbeitswechsel = self._arbeitswechsel, False
            if abs(soll - basis) >= SCHWELLE:
                await self._stellen(soll, STUFE_HOCH_S if arbeit and soll > basis else STUFE_UEBERGANG_S)
            return
        if abs(soll - basis) < SCHWELLE or zeit.monotonic() - self._befehl_um < TAKT_S - 1:
            return
        schritt = max(-SCHRITT_MAX, min(SCHRITT_MAX, soll - basis))
        await self._stellen(basis + schritt, UEBERGANG_S)

    async def _stellen(self, prozent: int, uebergang: float) -> None:
        kontext = Context()
        self._eigene.add(kontext.id)
        if len(self._eigene) > 20:
            self._eigene.pop()
        self._befehl = int(prozent)
        self._befehl_um = zeit.monotonic()
        self._eigen_bis = zeit.monotonic() + uebergang + 4
        await self.hass.services.async_call(
            "light",
            "turn_on",
            {ATTR_ENTITY_ID: self.licht, "brightness_pct": int(prozent), "transition": uebergang},
            blocking=False,
            context=kontext,
        )

    # ---------- die Lampe meldet sich ----------
    @callback
    def _licht_geaendert(self, event: Event) -> None:
        neu = event.data.get("new_state")
        if neu is not None:
            self._beobachten(event)
        if neu is None or not self.aktiv:
            if neu is not None:
                self._befehl = _prozent(neu)
            return
        if neu.state == STATE_OFF:
            if self.aus_beendet:
                self.hass.async_create_task(self.ausschalten())
            else:
                self.versatz = 0.0
                self._melden()
            return
        ist = _prozent(neu)
        if ist is None:
            return
        if neu.context.id in self._eigene or zeit.monotonic() < self._eigen_bis:
            return
        if _prozent(event.data.get("old_state")) is None:
            # die Lampe taucht gerade erst auf (Start von Home Assistant, Geraet wieder erreichbar) oder
            # wurde eben eingeschaltet: das ist kein Verstellen von Hand - von hier aus weiterregeln
            self._befehl = ist if not self._uebernehmen else self._befehl
            self._befehl_um = 0.0
            self.hass.async_create_task(self._takt())
            return
        if self._befehl is not None and abs(ist - self._befehl) < 3:
            return
        if neu.context.parent_id is not None:
            # eine andere Automation hat gestellt: hinnehmen, die Regelung zieht von dort aus weiter
            self._befehl = ist
            return
        # von Hand verstellt (Taster oder Regler im Dashboard)
        if self.hand_beendet:
            # wer selbst dimmt, will selbst bestimmen: die Automatik ist damit beendet, die Lampe bleibt
            self._befehl = ist
            self.hass.async_create_task(self.ausschalten())
            return
        # sonst: warten, bis die Helligkeit steht, und daraus lernen
        if self._hand:
            self._hand()
        self._hand = async_call_later(self.hass, RUHE_S, self._hand_fertig)

    @callback
    def _hand_fertig(self, _jetzt: datetime) -> None:
        self._hand = None
        ist = _prozent(self.hass.states.get(self.licht))
        if ist is None or not self.aktiv:
            return
        self._befehl = ist
        self._befehl_um = zeit.monotonic()
        if self.lux is None or self.ergebnis is None:
            return
        uhr = self._jetzt().time()
        neu = lernen(self.werte, self.zeiten, self.lux, uhr, ist, self.arbeit) if self.lernen_an and not self.vorstufe else None
        if neu is not None:
            # Der gemerkte Wert rueckt nur ein Stueck auf die Wahl zu (gleitender Durchschnitt): ein
            # einzelnes Verstellen - auch bis zum Anschlag - wirft nicht um, was sonst gilt.
            voll, name = neu
            alt = getattr(self.werte, name)
            wert = alt + LERNANTEIL * (getattr(voll, name) - alt)
            wert = round(wert) if name == "lux_100" else round(wert, 1)
            self.werte = replace(self.werte, **{name: wert})
            self.gelernt = (
                f"{self._jetzt().strftime('%d.%m. %H:%M')}: {name} {alt:g} → {wert:g} "
                f"(Lampe von Hand auf {ist} %)"
            )
            _LOGGER.info("Adaptives Licht %s hat gelernt: %s", self.licht, self.gelernt)
            self.ergebnis = rechnen(self.werte, self.zeiten, self.lux, uhr, self.arbeit)
            self._urteilen()
        # Fuer jetzt gilt genau, was gewaehlt wurde: der Rest ist der Versatz dieser Sitzung
        self.versatz = ist - self.grundlage
        self._sichern()
        self._melden()
