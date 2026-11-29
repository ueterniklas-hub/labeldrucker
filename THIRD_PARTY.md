# Herkunft und Drittbestandteile

Die MIT-Lizenz in LICENSE gilt für den eigenen Projektcode. Externe
Programme, Schriftdateien und Unicode-Daten behalten ihre Bedingungen.

## Unicode-Suchnamen

`web/emoji_voll.json` (deutsche Namen) und `web/emoji_de.json` (Suchwörter)
werden für die Veröffentlichung aus **Unicode CLDR 48**, deutsche
`common/annotations/de.xml` und `common/annotationsDerived/de.xml`, erzeugt.
Die bisherige Auswahl der Unicode-Zeichen bleibt erhalten; sämtliche
Namen und Suchwörter wurden aus diesen nachgewiesenen Quellen neu gewonnen.
Kleinschreibung, entfernte Variationsselektoren beim Nachschlagen und
zusammengefasste Suchwörter sind Anpassungen dieses Projekts.

Quelle: https://github.com/unicode-org/cldr/tree/release-48
Lizenz: Unicode-3.0, vollständiger Text in `LICENSES/Unicode-3.0.txt`.
Reproduktion: `python3 test/unicode_namen_bauen.py` (benötigt Internet).
Die Quelldateien werden vor Verarbeitung über SHA-256 geprüft.

## Symbole und Schriften

`web/symbole.png` wurde mit `test/symbolblatt_bauen.py` neu gerastert;
`web/symbole.json` verbindet dieselben Druckbilder mit den CLDR-Suchwörtern.
Verwendet werden unveränderte Debian-Schriften: Symbola zuerst,
Noto Color Emoji als Rückfall. Die Ausgabe ist eine Schwarzweiß-Rastergrafik;
Schriftdateien werden im Quellrepository nicht mitgeliefert.

- Symbola: George Douros, freie Nutzung, Bearbeitung und Weitergabe laut
  mitgeliefertem Hinweis `LICENSES/Symbola.copyright`.
- Noto Color Emoji: Google Inc. und Arjen Nienhuis, Schrift unter SIL OFL 1.1;
  Paket-/Lizenzhinweise in `LICENSES/Noto-Color-Emoji.copyright`.
- DejaVu: Bitstream-Vera-Lizenz, DejaVu-Änderungen gemeinfrei;
  Hinweise in `LICENSES/DejaVu.copyright`.

Die vollständigen Debian-Hinweise wurden aus der zur Rasterung verwendeten
Laufzeit übernommen. Darin genannte Paketierungs-/Quelllizenzen sind von den
Schriftlizenzen zu unterscheiden. Unterschiedliche Schrift-/Pillow-Versionen
können andere Rasterbilder erzeugen. Die App-Symbole `web/icon*.png` stammen
von den eigenen geometrischen Zeichenbefehlen in `test/icon_bauen.py`.

## Laufzeitabhängigkeiten

Debian Bookworm liefert CUPS, cups-filters, Ghostscript, Poppler, Avahi,
libusb, zbar, Python, Pillow und fontTools. pyzbar kommt von PyPI.
Paketlizenzen und Hinweise stehen im gebauten Image unter
`/usr/share/doc/<paket>/copyright`. Für die Weitergabe eines gebauten Images
sind die Bedingungen sämtlicher darin enthaltener Pakete zu beachten;
dieses Quellrepository veröffentlicht kein Containerimage.
