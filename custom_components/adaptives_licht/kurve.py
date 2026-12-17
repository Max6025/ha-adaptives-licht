"""Die Rechnung hinter dem adaptiven Licht - ohne Home Assistant, damit sie sich leicht pruefen laesst.

Gedanke: Im Raum soll es immer etwa gleich hell sein. Das Tageslicht durchs Fenster ist der
Aussenhelligkeit proportional, die Lampe liefert den Rest:

    Lampe [%] = Ziel(Uhrzeit) - 100 * Aussen-Lux / lux_100

``Ziel`` ist die Lampenhelligkeit, die bei Dunkelheit gewuenscht ist: tagsueber ``tag``, spaet
abends ``abend`` (gemuetlicher), dazwischen ein weicher Uebergang. Wird gearbeitet (Arbeitslicht),
gelten stattdessen die helleren Werte ``arbeit`` und ``arbeit_abend``. ``lux_100`` ist die
Aussenhelligkeit, die so viel Licht in den Raum bringt wie die Lampe bei 100 %.

Verstellt jemand die Lampe von Hand, wird daraus gelernt: bei Dunkelheit das Ziel der gerade
geltenden Tageszeit, bei Tageslicht der Fensterfaktor ``lux_100``.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import time

LUX_100_MIN = 500.0
LUX_100_MAX = 200000.0
DUNKEL_BEITRAG = 5.0        # unter so vielen Prozentpunkten Tageslicht gilt es als dunkel


@dataclass(frozen=True)
class Werte:
    """Was sich lernen und in Home Assistant einstellen laesst."""

    tag: float = 55.0
    abend: float = 25.0
    lux_100: float = 25000.0
    arbeit: float = 85.0
    arbeit_abend: float = 55.0
    # Vorstufe (Max am 17.12.2026): endet das Arbeitslicht, geht die Lampe erst fuer so viele Minuten auf diesen
    # Anteil der eben geltenden Helligkeit - kommt man in der Zeit zurueck, wird es wieder hell, sonst gemuetlich.
    vorstufe_min: float = 0.0
    vorstufe_anteil: float = 50.0


@dataclass(frozen=True)
class Zeiten:
    """Der Abend: ab ``abend_von`` wird es gemuetlicher, ab ``abend_bis`` ganz, ab ``morgen`` wieder hell."""

    abend_von: time = time(19, 30)
    abend_bis: time = time(22, 0)
    morgen: time = time(4, 0)
    minimum: float = 5.0


@dataclass(frozen=True)
class Ergebnis:
    lampe: float            # was die Lampe haben soll, in Prozent
    ziel: float             # Lampenhelligkeit, die jetzt bei Dunkelheit gelten wuerde
    tageslicht: float       # was das Tageslicht davon uebernimmt, in Prozentpunkten
    abendanteil: float      # 0 = Tag, 1 = spaeter Abend


def _minuten(t: time) -> float:
    return t.hour * 60 + t.minute + t.second / 60


def abendanteil(jetzt: time, z: Zeiten) -> float:
    """0 tagsueber, steigt von ``abend_von`` bis ``abend_bis`` auf 1, bleibt 1 bis ``morgen``."""
    seit = (_minuten(jetzt) - _minuten(z.abend_von)) % 1440
    uebergang = (_minuten(z.abend_bis) - _minuten(z.abend_von)) % 1440
    nacht = (_minuten(z.morgen) - _minuten(z.abend_bis)) % 1440
    if seit < uebergang:
        return seit / uebergang
    if seit < uebergang + nacht:
        return 1.0
    return 0.0


def _begrenzen(wert: float, unten: float, oben: float) -> float:
    return max(unten, min(oben, wert))


def rechnen(w: Werte, z: Zeiten, lux: float, jetzt: time, arbeit: bool = False) -> Ergebnis:
    anteil = abendanteil(jetzt, z)
    tag, abend = (w.arbeit, w.arbeit_abend) if arbeit else (w.tag, w.abend)
    ziel = tag + anteil * (abend - tag)
    tageslicht = 100.0 * max(0.0, lux) / w.lux_100
    lampe = _begrenzen(ziel - tageslicht, z.minimum, 100.0)
    return Ergebnis(lampe=lampe, ziel=ziel, tageslicht=tageslicht, abendanteil=anteil)


def lernen(
    w: Werte, z: Zeiten, lux: float, jetzt: time, gewaehlt: float, arbeit: bool = False
) -> tuple[Werte, str] | None:
    """Jemand hat die Lampe auf ``gewaehlt`` Prozent gestellt: Werte so aendern, dass die Rechnung das trifft.

    Gibt die neuen Werte und den Namen des geaenderten Wertes zurueck, oder None, wenn es nichts zu lernen gibt.
    """
    jetzt_e = rechnen(w, z, lux, jetzt, arbeit)
    gewaehlt = _begrenzen(gewaehlt, 1.0, 100.0)
    n_tag, n_abend = ("arbeit", "arbeit_abend") if arbeit else ("tag", "abend")
    w_tag, w_abend = getattr(w, n_tag), getattr(w, n_abend)
    if abs(gewaehlt - jetzt_e.lampe) < 1.0:
        return None
    anteil = jetzt_e.abendanteil

    def ziel_setzen(neues_ziel: float) -> tuple[Werte, str]:
        neues_ziel = _begrenzen(neues_ziel, 1.0, 100.0)
        if anteil < 0.5:
            tag = (neues_ziel - anteil * w_abend) / (1 - anteil)
            return replace(w, **{n_tag: round(_begrenzen(tag, 1.0, 100.0), 1)}), n_tag
        abend = (neues_ziel - (1 - anteil) * w_tag) / anteil
        return replace(w, **{n_abend: round(_begrenzen(abend, 1.0, 100.0), 1)}), n_abend

    # dunkel draussen: die gewuenschte Helligkeit ist das Ziel dieser Tageszeit
    if jetzt_e.tageslicht < DUNKEL_BEITRAG:
        return ziel_setzen(gewaehlt + jetzt_e.tageslicht)
    # hell draussen und die Lampe soll dunkler sein als das Ziel: das Fenster bringt mehr oder weniger als gedacht
    if gewaehlt < jetzt_e.ziel - 1.0:
        lux_100 = 100.0 * lux / (jetzt_e.ziel - gewaehlt)
        return replace(w, lux_100=round(_begrenzen(lux_100, LUX_100_MIN, LUX_100_MAX))), "lux_100"
    # hell draussen und trotzdem mehr Lampe gewuenscht als das Ziel hergibt: das Ziel war zu niedrig
    return ziel_setzen(gewaehlt + jetzt_e.tageslicht)
