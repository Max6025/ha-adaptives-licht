"""Das lernende Modell fuer sich."""
from custom_components.adaptives_licht.modell import (
    BLIEB, HOECHSTENS, Beispiel, Lage, aufnehmen, aus_daten, als_daten, urteilen,
)

T = 1_800_000_000.0
TAG = 86400


def _b(prozent, grund=20, minute=21 * 60, lux=0, arbeit=False, neben=True, um=T, art="hand"):
    return Beispiel(um=um, lux=lux, minute=minute, arbeit=arbeit, nebenlicht=neben, prozent=prozent, grund=grund, art=art)


ABEND = Lage(lux=0, minute=21 * 60, arbeit=False, nebenlicht=True)


def test_ohne_beispiele_gilt_die_kurve():
    u = urteilen([], ABEND, 20, T)
    assert u.prozent == 20 and u.korrektur == 0 and u.sicherheit == 0


def test_ein_beispiel_zieht_ein_drittel_mehrere_setzen_sich_durch():
    eins = urteilen([_b(8)], ABEND, 20, T)
    assert 15.5 < eins.prozent < 16.5
    vier = urteilen([_b(8, um=T - i * TAG) for i in range(4)], ABEND, 20, T)
    assert 11.5 < vier.prozent < 12.5 and vier.sicherheit > 0.6
    acht = urteilen([_b(8, um=T - i * TAG) for i in range(8)], ABEND, 20, T)
    assert acht.prozent < 11


def test_andere_lage_bleibt_unberuehrt():
    b = [_b(8, um=T - i * TAG) for i in range(4)]            # abends, gemuetlich, Bettlampe an: dunkler gewollt
    assert abs(urteilen(b, Lage(0, 21 * 60, True, True), 55, T).korrektur) < 0.5       # beim Arbeiten: nichts
    assert abs(urteilen(b, Lage(0, 9 * 60, False, True), 25, T).korrektur) < 0.1       # morgens: nichts
    assert abs(urteilen(b, Lage(20000, 21 * 60, False, True), 5, T).korrektur) < 0.1   # heller Tag: nichts
    ohne = urteilen(b, Lage(0, 21 * 60, False, False), 20, T)                           # Bettlampe aus: nur wenig
    assert -4 < ohne.korrektur < -0.5


def test_nebenlicht_wird_getrennt_gelernt():
    b = [_b(8, neben=True, um=T - i * TAG) for i in range(3)] + [_b(30, neben=False, um=T - i * TAG) for i in range(3)]
    assert urteilen(b, Lage(0, 21 * 60, False, True), 20, T).prozent < 14
    assert urteilen(b, Lage(0, 21 * 60, False, False), 20, T).prozent > 25


def test_alte_beispiele_verblassen_und_neue_gewinnen():
    alt = [_b(60, um=T - 200 * TAG - i * TAG) for i in range(4)]
    assert urteilen(alt, ABEND, 20, T).prozent < 30         # gewollt waren einmal 60
    assert urteilen(alt + [_b(10), _b(10, um=T - TAG)], ABEND, 20, T).prozent < 18


def test_stille_zustimmung_wiegt_wenig():
    still = urteilen([_b(40, art=BLIEB)], ABEND, 20, T)
    assert 20 < still.prozent < 24.5


def test_mitternacht_liegt_neben_kurz_davor():
    b = [_b(5, minute=23 * 60 + 50, um=T - i * TAG) for i in range(3)]
    assert urteilen(b, Lage(0, 10, False, True), 20, T).prozent < 12


def test_grenzen_und_erklaerung():
    u = urteilen([_b(1, grund=60, um=T - i * TAG) for i in range(5)], ABEND, 10, T, unten=5)
    assert u.prozent == 5 and u.korrektur == -5
    assert u.nachbarn and abs(sum(a for a, _ in u.nachbarn) - u.sicherheit) < 1e-6


def test_aufnehmen_fasst_griffe_zusammen_und_begrenzt():
    liste = aufnehmen([_b(30, um=T - 100)], _b(12, um=T))
    assert [b.prozent for b in liste] == [12]                # zweimal nachgedimmt: der letzte Griff gilt
    liste = aufnehmen([_b(30, um=T - 100, arbeit=True)], _b(12, um=T))
    assert len(liste) == 2                                   # andere Lage: beide bleiben
    viele = []
    for i in range(HOECHSTENS + 50):
        viele = aufnehmen(viele, _b(20, um=T + i * 3600, minute=(i * 60) % 1440))
    assert len(viele) == HOECHSTENS and viele == sorted(viele, key=lambda b: b.um)
    assert aus_daten(als_daten(viele)) == viele and aus_daten([{"um": 1}]) == []


def test_handgriff_verdraengt_stille_zustimmung_und_zustimmung_haeuft_sich_nicht():
    still = []
    for i in range(10):                                      # fuenf Stunden unberuehrt, alle 30 min
        still = aufnehmen(still, _b(20, um=T + i * 1800, minute=21 * 60 + i * 30, art=BLIEB))
    assert len(still) == 10
    for i in range(10):                                      # am naechsten Abend dasselbe: ersetzt, nicht verdoppelt
        still = aufnehmen(still, _b(20, um=T + 18 * 3600 + i * 1800, minute=21 * 60 + i * 30, art=BLIEB))
    assert len(still) == 10
    mit = aufnehmen(still, _b(8, um=T + 90000, minute=21 * 60 + 30))
    assert sum(b.art == BLIEB for b in mit) < len(still)     # die Zustimmungen um halb zehn sind weg
    assert urteilen(mit, Lage(0, 21 * 60 + 30, False, True), 20, T + 90000).prozent < 17


def test_nachgestellte_kurve_nimmt_dem_modell_die_arbeit_ab():
    b = [_b(8, grund=20, um=T - i * TAG) for i in range(4)]
    alt = urteilen(b, ABEND, 20, T, grund_fuer=lambda x: 20)
    neu = urteilen(b, ABEND, 10, T, grund_fuer=lambda x: 10)  # die Stufe steht jetzt auf 10 statt 20
    assert alt.prozent == urteilen(b, ABEND, 20, T).prozent
    assert 8 < neu.prozent < 10 and abs(neu.korrektur) < 2    # nicht 10 - 8 = 2 %, sondern nahe an den gewaehlten 8
