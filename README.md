# Adaptives Licht

Home-Assistant-Integration: Eine dimmbare Lampe gleicht das Tageslicht aus, damit es im Raum immer
etwa gleich hell ist. Abends wird es von selbst etwas gemütlicher, morgens wieder hell.

## So rechnet sie

```
Lampe [%] = Ziel(Uhrzeit) − 100 · Außenhelligkeit [lx] / lux_100
```

- **Ziel** ist die Lampenhelligkeit bei Dunkelheit: tagsüber der Wert „Helligkeit tagsüber“, spät abends
  „Helligkeit spät abends“, dazwischen ein weicher Übergang (Zeiten einstellbar, Standard 19:30–22:00,
  ab 04:00 wieder Tag).
- **lux_100** ist die Außenhelligkeit, die so viel Licht in den Raum bringt wie die Lampe bei 100 %.
- Die Lampe geht nie unter die eingestellte kleinste Helligkeit und nie von selbst aus.

Die Außenhelligkeit kommt vom eigenen Lux-Sensor (z. B. Wetterstation). Fehlt er oder fällt er aus, fragt
die Integration kostenlos und ohne Konto [Open-Meteo](https://open-meteo.com) nach der Globalstrahlung
am Standort (auf rund 1 km gerundet) und rechnet sie in Lux um. Geht auch das nicht, schätzt sie nach dem
Sonnenstand.

## Bedienung

- Schalter **Automatik**: ein = die Lampe wird nachgestellt (alle 30 s geprüft, in kleinen weichen
  Schritten). Ist die Lampe aus, geht sie dabei an.
- **Lampe aus** beendet die Automatik.
- **Von Hand gedimmt**, während die Automatik läuft: Die Integration lernt daraus. Bei Dunkelheit merkt
  sie sich die gewählte Helligkeit als Ziel für diese Tageszeit, bei Tageslicht passt sie `lux_100` an.
  Die Automatik bleibt an. (Abschaltbar in den Einstellungen.)
- Stellt eine andere Automation die Lampe, wird nichts gelernt; die Regelung zieht von dort aus weiter.

## Entitäten

| Entität | Bedeutung |
|---|---|
| Schalter „Automatik“ | Regelung an/aus; Attribut `zuletzt_gelernt` |
| Zahl „Helligkeit tagsüber (bei Dunkelheit draußen)“ | Ziel am Tag in % |
| Zahl „Helligkeit spät abends“ | Ziel am späten Abend in % |
| Zahl „Außenhelligkeit, die die Lampe ganz ersetzt“ | `lux_100` in lx |
| Sensor „Außenhelligkeit“ | geglätteter Wert, Attribut `quelle` (sensor / open-meteo / sonnenstand) |
| Sensor „Soll-Helligkeit“ | was die Lampe jetzt haben soll, auch wenn die Automatik aus ist |

## Tests

```
pip install pytest-homeassistant-custom-component
pytest tests/
```
