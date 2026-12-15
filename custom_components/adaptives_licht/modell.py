"""Das lernende Modell: merkt sich, was in welcher Lage gewuenscht war, und rechnet daraus die Helligkeit.

Ohne Home Assistant, damit es sich leicht pruefen laesst.

Gedanke (Max am 15.12.2026: die Automatik soll "nicht stumpf" festen Stufen folgen, sondern aus dem lernen,
was er tut): Die Kurve (kurve.py) bleibt der Grundwert - sie weiss, wie Tageslicht und Uhrzeit wirken, auch in
Lagen, die noch nie vorkamen. Das Modell lernt nur die **Abweichung** davon, und zwar je Lage:

    Lage = Aussenhelligkeit, Uhrzeit, wird gearbeitet?, ist das Nebenlicht (Bettlampe) an?

Jedes Beispiel haelt fest: in dieser Lage stand die Lampe auf x %, die Kurve haette y % gewollt. Fuer eine neue
Lage zaehlen die Beispiele um so mehr, je aehnlicher ihre Lage ist und je juenger sie sind:

    Helligkeit = Grundwert + Summe(k_i * (x_i - y_i)) / (Summe(k_i) + ZURUECKHALTUNG)

Ohne passende Beispiele ist die Summe null und es gilt die Kurve. Ein einzelnes, genau passendes Beispiel zieht
ein Drittel des Weges, zwei die Haelfte, vier zwei Drittel, acht vier Fuenftel - ein einzelner Griff bis zum
Anschlag wirft also nichts um (Max am 8.12.2026), wiederholte Wahl setzt sich durch. Es gibt kein Training und keine verborgenen Gewichte: jede
Entscheidung laesst sich an ihren Beispielen erklaeren (``Urteil.nachbarn``).
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass

HAND = "hand"                   # von Hand so eingestellt
BLIEB = "blieb"                 # stand lange unveraendert: stille Zustimmung
GEWICHT = {HAND: 1.0, BLIEB: 0.15}
ZURUECKHALTUNG = 2.0            # so viel "Gewicht" hat die Kurve selbst
HALBWERT_TAGE = 45.0            # so schnell verblasst ein Beispiel
BREITE_LUX = 0.35               # Aehnlichkeit: Zehnerpotenzen der Aussenhelligkeit
BREITE_MINUTEN = 75.0           # ... und Minuten der Uhrzeit
STRAFE_ARBEIT = 12.0            # arbeiten/gemuetlich sind fast getrennte Welten
STRAFE_NEBENLICHT = 7.0         # Nebenlicht an/aus ebenfalls deutlich
HOECHSTENS = 600                # so viele Beispiele werden behalten
BLIEB_ABSTAND_S = 20 * 3600     # stille Zustimmung: je Lage hoechstens eine in dieser Zeit
NAH = 1.0                       # ein Handgriff raeumt stille Zustimmung in diesem Umkreis ab (Abstand im Quadrat)
NAH_BLIEB = 0.1                 # stille Zustimmung ersetzt nur eine aus fast derselben Lage
ZUSAMMEN_S = 600                # ein neues Hand-Beispiel ersetzt ein eigenes aus derselben Lage, das juenger ist


@dataclass(frozen=True)
class Lage:
    lux: float
    minute: float               # Minute des Tages, 0..1440
    arbeit: bool
    nebenlicht: bool


@dataclass(frozen=True)
class Beispiel:
    um: float                   # Zeitpunkt (Sekunden seit 1970)
    lux: float
    minute: float
    arbeit: bool
    nebenlicht: bool
    prozent: float              # so stand die Lampe
    grund: float                # das haette die Kurve gewollt
    art: str = HAND

    @property
    def lage(self) -> Lage:
        return Lage(self.lux, self.minute, self.arbeit, self.nebenlicht)


@dataclass(frozen=True)
class Urteil:
    prozent: float              # was die Lampe haben soll
    grund: float                # Grundwert der Kurve
    korrektur: float            # was das Modell daran aendert
    sicherheit: float           # 0..1: wie viel passende Erfahrung dahintersteht
    nachbarn: tuple             # die wichtigsten Beispiele: (Anteil, Beispiel)


def _abstand2(a: Lage, b: Lage) -> float:
    d_lux = (math.log10(max(a.lux, 0) + 10) - math.log10(max(b.lux, 0) + 10)) / BREITE_LUX
    d_min = abs(a.minute - b.minute) % 1440
    d_min = min(d_min, 1440 - d_min) / BREITE_MINUTEN
    return d_lux * d_lux + d_min * d_min + (STRAFE_ARBEIT if a.arbeit != b.arbeit else 0.0) + (
        STRAFE_NEBENLICHT if a.nebenlicht != b.nebenlicht else 0.0
    )


def gewicht(b: Beispiel, lage: Lage, jetzt: float) -> float:
    alter = max(0.0, jetzt - b.um) / 86400
    return GEWICHT.get(b.art, 0.0) * math.exp(-_abstand2(b.lage, lage) / 2) * 0.5 ** (alter / HALBWERT_TAGE)


def urteilen(
    beispiele: list[Beispiel], lage: Lage, grund: float, jetzt: float, unten: float = 1.0, grund_fuer=None
) -> Urteil:
    """``grund_fuer(beispiel)`` rechnet, was die Kurve **heute** in der Lage des Beispiels wollte. Damit zaehlt die
    Abweichung von der jetzigen Kurve: wer die Stufen nachstellt (von Hand oder der Berater), nimmt dem Modell
    die Arbeit ab, statt dass beides sich addiert. Ohne die Funktion gilt der beim Beispiel gemerkte Grundwert."""
    gewogen = [(gewicht(b, lage, jetzt), b) for b in beispiele]
    summe = sum(k for k, _ in gewogen)
    korrektur = sum(
        k * (b.prozent - (grund_fuer(b) if grund_fuer else b.grund)) for k, b in gewogen if k > 1e-6
    ) / (summe + ZURUECKHALTUNG)
    prozent = max(unten, min(100.0, grund + korrektur))
    beste = sorted((x for x in gewogen if x[0] > 0.02), key=lambda x: -x[0])[:5]
    return Urteil(
        prozent=prozent, grund=grund, korrektur=prozent - grund, sicherheit=summe / (summe + ZURUECKHALTUNG),
        nachbarn=tuple((k / (summe + ZURUECKHALTUNG), b) for k, b in beste),
    )


def aufnehmen(beispiele: list[Beispiel], neu: Beispiel) -> list[Beispiel]:
    """Ein Beispiel dazu. Mehrere Handgriffe kurz nacheinander in derselben Lage sind ein Griff: der letzte gilt."""
    def weicht(b: Beispiel) -> bool:
        nah = _abstand2(b.lage, neu.lage) < NAH
        if neu.art == HAND:
            if b.art == HAND:
                return 0 <= neu.um - b.um < ZUSAMMEN_S and b.arbeit == neu.arbeit and b.nebenlicht == neu.nebenlicht
            return nah                               # ein Handgriff widerspricht der stillen Zustimmung dort
        return b.art == BLIEB and _abstand2(b.lage, neu.lage) < NAH_BLIEB and 0 <= neu.um - b.um < BLIEB_ABSTAND_S

    liste = [b for b in beispiele if not weicht(b)]
    liste.append(neu)
    if len(liste) > HOECHSTENS:
        # die schwaechsten gehen: alte stille Zustimmungen zuerst
        liste.sort(key=lambda b: GEWICHT.get(b.art, 0.0) * 0.5 ** ((neu.um - b.um) / 86400 / HALBWERT_TAGE))
        liste = sorted(liste[len(liste) - HOECHSTENS:], key=lambda b: b.um)
    return liste


def als_daten(beispiele: list[Beispiel]) -> list[dict]:
    return [asdict(b) for b in beispiele]


def aus_daten(daten) -> list[Beispiel]:
    liste = []
    for d in daten or []:
        try:
            liste.append(Beispiel(
                um=float(d["um"]), lux=float(d["lux"]), minute=float(d["minute"]), arbeit=bool(d["arbeit"]),
                nebenlicht=bool(d["nebenlicht"]), prozent=float(d["prozent"]), grund=float(d["grund"]),
                art=str(d.get("art", HAND)),
            ))
        except (KeyError, TypeError, ValueError):
            continue
    return liste
