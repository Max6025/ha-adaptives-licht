# Adaptives Licht

Home-Assistant-Integration: Eine dimmbare Lampe gleicht das Tageslicht aus, damit es im Raum immer
etwa gleich hell ist. Abends wird es von selbst etwas gemütlicher, morgens wieder hell.

## So rechnet sie

```
Lampe [%] = Ziel(Uhrzeit) − 100 · Außenhelligkeit [lx] / lux_100
```

- **Ziel** ist die Lampenhelligkeit bei Dunkelheit: tagsüber der Wert „Helligkeit tagsüber“, spät abends
  „spät abends“, dazwischen ein weicher Übergang (Zeiten einstellbar, Standard 19:30–22:00,
  ab 04:00 wieder Tag).
- **lux_100** ist die Außenhelligkeit, die so viel Licht in den Raum bringt wie die Lampe bei 100 %.
- Die Lampe geht nie unter die eingestellte kleinste Helligkeit und nie von selbst aus.

**Arbeitslicht:** In den Einstellungen lässt sich eine Entität angeben (Helfer, Binärsensor oder
Schalter). Solange sie an ist, gelten statt der gemütlichen Werte die helleren „Helligkeit beim
Arbeiten“ (tagsüber / spät abends). Beim Wechsel läuft die Lampe in den gewohnten kleinen Schritten
zur anderen Stufe. Gelernt wird jeweils die Stufe, die gerade gilt.

Die Außenhelligkeit kommt vom eigenen Lux-Sensor (z. B. Wetterstation). Fehlt er oder fällt er aus, fragt
die Integration kostenlos und ohne Konto [Open-Meteo](https://open-meteo.com) nach der Globalstrahlung
am Standort (auf rund 1 km gerundet) und rechnet sie in Lux um. Geht auch das nicht, schätzt sie nach dem
Sonnenstand.

## Bedienung

- Schalter **Automatik**: ein = die Lampe wird nachgestellt (alle 30 s geprüft, in kleinen weichen
  Schritten). Ist die Lampe aus, geht sie dabei an.
- **Lampe aus** beendet die Automatik.
- **Von Hand gedimmt**, während die Automatik läuft: Für jetzt gilt genau die gewählte Helligkeit (als
  Abstand zur Rechnung, bis die Automatik endet oder die Stufe wechselt). Der gemerkte Wert rückt dabei
  nur 30 % auf die Wahl zu – ein gleitender Durchschnitt, den ein einzelnes Verstellen (auch bis zum
  Anschlag) nicht umwirft. Bei Dunkelheit lernt das Ziel der Tageszeit, bei Tageslicht `lux_100`.
  Die Automatik bleibt an. (Lernen abschaltbar in den Einstellungen.)
- Nach einem Neustart von Home Assistant bleibt die Lampe, wo sie ist.
- Stellt eine andere Automation die Lampe, wird nichts gelernt; die Regelung zieht von dort aus weiter.

## Entitäten

| Entität | Bedeutung |
|---|---|
| Schalter „Automatik“ | Regelung an/aus; Attribut `zuletzt_gelernt` |
| Zahlen „Helligkeit gemütlich, tagsüber / spät abends“ | Ziel in %, wenn nicht gearbeitet wird |
| Zahlen „Helligkeit beim Arbeiten, tagsüber / spät abends“ | Ziel in % bei Arbeitslicht |
| Zahl „Außenhelligkeit, die die Lampe ganz ersetzt“ | `lux_100` in lx |
| Sensor „Außenhelligkeit“ | geglätteter Wert, Attribut `quelle` (sensor / open-meteo / sonnenstand) |
| Sensor „Soll-Helligkeit“ | was die Lampe jetzt haben soll, auch wenn die Automatik aus ist; Attribut `stufe` (gemütlich / arbeiten) |

## Tests

```
pip install pytest-homeassistant-custom-component
pytest tests/
```
