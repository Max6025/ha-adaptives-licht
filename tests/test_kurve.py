"""Die Rechnung: Tageslicht ausgleichen, abends gemuetlicher, aus Handverstellung lernen."""
from datetime import time

import pytest

from custom_components.adaptives_licht.kurve import Werte, Zeiten, abendanteil, lernen, rechnen

Z = Zeiten()                    # Abend 19:30-22:00, Morgen 04:00, Minimum 5 %
W = Werte(tag=100, abend=40, lux_100=10000)


@pytest.mark.parametrize(
    ("uhr", "anteil"),
    [(time(12), 0), (time(19, 29), 0), (time(19, 30), 0), (time(20, 45), 0.5), (time(22), 1),
     (time(23, 59), 1), (time(0, 30), 1), (time(3, 59), 1), (time(4), 0), (time(6), 0)],
)
def test_abendanteil(uhr, anteil):
    assert abendanteil(uhr, Z) == pytest.approx(anteil)


def test_abend_ueber_mitternacht():
    z = Zeiten(abend_von=time(23), abend_bis=time(1), morgen=time(5))
    assert abendanteil(time(0), z) == pytest.approx(0.5)
    assert abendanteil(time(2), z) == 1
    assert abendanteil(time(5), z) == 0
    assert abendanteil(time(22, 59), z) == 0


def test_tageslicht_wird_ausgeglichen():
    assert rechnen(W, Z, 0, time(12)).lampe == 100          # dunkel (Gewitter): volle Lampe
    assert rechnen(W, Z, 5000, time(12)).lampe == 50        # halbes Tageslicht: halbe Lampe
    assert rechnen(W, Z, 10000, time(12)).lampe == 5        # Tageslicht reicht: Lampe am Minimum, bleibt an
    assert rechnen(W, Z, 80000, time(12)).lampe == 5


def test_abends_gemuetlicher_morgens_nicht():
    assert rechnen(W, Z, 0, time(19)).lampe == 100
    assert rechnen(W, Z, 0, time(20, 45)).lampe == 70
    assert rechnen(W, Z, 0, time(23)).lampe == 40
    assert rechnen(W, Z, 0, time(3)).lampe == 40
    assert rechnen(W, Z, 0, time(5)).lampe == 100           # in der Frueh wieder hell


def test_lernen_bei_dunkelheit_tag_und_abend():
    neu, name = lernen(W, Z, 0, time(18), 80)
    assert (name, neu.tag, neu.abend) == ("tag", 80, 40)
    assert rechnen(neu, Z, 0, time(18)).lampe == pytest.approx(80)
    neu, name = lernen(W, Z, 0, time(23), 25)
    assert (name, neu.tag, neu.abend) == ("abend", 100, 25)
    # mitten im Uebergang: der naehere Wert wird angepasst, und die Rechnung trifft die Wahl
    neu, name = lernen(W, Z, 0, time(21, 30), 50)
    assert name == "abend"
    assert rechnen(neu, Z, 0, time(21, 30)).lampe == pytest.approx(50, abs=0.2)
    neu, name = lernen(W, Z, 0, time(20), 70)
    assert name == "tag"
    assert rechnen(neu, Z, 0, time(20)).lampe == pytest.approx(70, abs=0.2)


def test_lernen_bei_tageslicht_aendert_das_fenster():
    # 5000 lx, Rechnung sagt 50 %, gewaehlt 20 %: das Fenster bringt mehr als gedacht
    neu, name = lernen(W, Z, 5000, time(12), 20)
    assert name == "lux_100"
    assert neu.lux_100 == 6250
    assert rechnen(neu, Z, 5000, time(12)).lampe == pytest.approx(20)
    # gewaehlt 80 %: das Fenster bringt weniger
    neu, name = lernen(W, Z, 5000, time(12), 80)
    assert name == "lux_100"
    assert rechnen(neu, Z, 5000, time(12)).lampe == pytest.approx(80)


def test_lernen_bei_tageslicht_mehr_als_das_ziel():
    w = Werte(tag=60, abend=40, lux_100=10000)
    neu, name = lernen(w, Z, 2000, time(12), 70)            # Rechnung: 40 %, gewuenscht mehr als das Ziel 60
    assert name == "tag"
    assert rechnen(neu, Z, 2000, time(12)).lampe == pytest.approx(70)


def test_nichts_zu_lernen():
    assert lernen(W, Z, 5000, time(12), 50) is None
    assert lernen(W, Z, 5000, time(12), 50.6) is None


def test_grenzen():
    neu, _ = lernen(W, Z, 100, time(12), 1)                  # fast dunkel und Lampe ganz runter
    assert neu.tag >= 1
    neu, _ = lernen(W, Z, 50000, time(12), 99)               # sehr hell und Lampe fast voll
    assert neu.lux_100 <= 200000


def test_arbeitslicht():
    w = Werte(tag=55, abend=25, lux_100=25000, arbeit=85, arbeit_abend=55)
    assert rechnen(w, Z, 0, time(17)).lampe == 55
    assert rechnen(w, Z, 0, time(17), arbeit=True).lampe == 85
    assert rechnen(w, Z, 0, time(23), arbeit=True).lampe == 55
    assert rechnen(w, Z, 5000, time(12), arbeit=True).lampe == 65      # Tageslicht zieht auch hier ab
    neu, name = lernen(w, Z, 0, time(17), 70, arbeit=True)
    assert (name, neu.arbeit, neu.tag) == ("arbeit", 70, 55)
    neu, name = lernen(w, Z, 0, time(23), 40, arbeit=True)
    assert (name, neu.arbeit_abend, neu.abend) == ("arbeit_abend", 40, 25)
