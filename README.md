# Labeldrucker: PL50E per USB, CUPS und AirPrint

Ein Linux-Druckserver für TSPL-Thermodrucker: Versandetiketten aus PDFs
zuschneiden und ausrichten oder eigene Beschriftungen mit Symbolen erstellen.
Entstanden für einen PL50E mit 203 dpi und 100 × 150 mm Etiketten.

## Funktionen

- PDF → Schwarzweiß-Bitmap → TSPL, ohne proprietären Druckertreiber.
- Versandlabel-Erkennung anhand dekodierter Strichcodes mit zbar.
- Weboberfläche mit Vorschau, Symbolsuche und Etikettenrastern.
- Kalibrierung von Versatz und Druckbreite pro Rollenbreite.
- Gemeinsame Filterstrecke für CUPS/AirPrint und die Weboberfläche.
- TSPL als PNG ansehen, ohne zu drucken.

```text
iPhone / Mac ── AirPrint ── CUPS ── PDF-Filter ── TSPL ── USB-Drucker
Browser ── Etiketten-Weboberfläche ──────┘
```

## Voraussetzungen und Grenzen

Linux mit Docker Engine und Compose, USB-Zugriff und ein kompatibler
TSPL-Drucker. Entwickelt und im ursprünglichen Betrieb auf ARM64 mit einem
PL50E verwendet; andere Geräte und Architekturen sind nicht abgenommen.
Docker Desktop auf macOS/Windows ist wegen USB und mDNS kein gleichwertiger
Betriebsweg. Die hier neutralisierte Compose-Konfiguration wurde noch nicht
mit einem frisch gebauten Container oder einem neuen Endgerät abgenommen.

Der USB-Treiber `usblp` darf das Gerät nicht exklusiv belegen; CUPS verwendet
libusb. Das Startskript wählt bei neuer Warteschlange den ersten gefundenen
USB-Drucker. Vor der Einrichtung andere USB-Drucker trennen bzw. die Auswahl
im Startskript passend einschränken.

## Start

1. `git clone https://github.com/ueterniklas-hub/labeldrucker.git` und
   `cd labeldrucker`.
2. `cp .env.example .env`; in `.env` zwei eigene lange Zufallswerte für
   `CUPS_ADMIN_PASSWORD` und `ETIKETTEN_CODE` setzen. `.env` bleibt lokal.
3. Prüfen, dass TCP 631 und 8084 auf dem Host frei sind.
4. Drucker einschalten und per USB verbinden.
5. `docker compose up -d --build` ausführen.

Weboberfläche: `http://SERVER:8084`, CUPS: `http://SERVER:631`.
`SERVER` durch die eigene Serveradresse ersetzen. Für das Heimnetz gedacht;
keine direkte Portfreigabe ins Internet. Der Webcode schützt nicht den
separaten CUPS-Druckport. Für entfernten Zugriff einen passenden privaten
Netzweg und Zugriffsschutz verwenden. HTTP schützt den Zugangscode nicht
vor Mitlesen im Netz; HTTPS über einen eigenen Proxy ist gesondert einzurichten.

Die Compose-Datei nutzt Hostnetz, USB-Gerätezugriff und lokale `config/`-
Verzeichnisse. Dort liegen unter anderem CUPS-Zustand, Spool und Kalibrierung;
diese Daten nicht veröffentlichen. Das Startskript schreibt `cupsd.conf` bei
jedem Start neu; Änderungen daran im Skript vornehmen.

## AirPrint

mDNS muss das Clientnetz erreichen. Läuft Avahi bereits auf dem Linux-Host,
`AVAHI_MODE=aus` beibehalten und `examples/airprint.service` nach
`/etc/avahi/services/labeldrucker.service` kopieren. Queue im TXT-Feld `rp`
anpassen, falls `DRUCKER_NAME` geändert wurde. Der Host benötigt Avahi und
muss denselben Druckport wie der Container erreichen. Dienst anschließend
mit `avahi-browse -rt _ipp._tcp` kontrollieren.

Ohne Host-Avahi kann `AVAHI_MODE=ein` den mitgelieferten Avahi starten;
Port 5353 darf dann nicht bereits belegt sein. Die vollständige automatische
AirPrint-Ankündigung dieses Betriebswegs ist noch separat zu prüfen.
Wird der Drucker angezeigt, aber Drucken scheitert, auch IPPS/TLS,
angekündigten Hostnamen und CUPS-Hostannahme prüfen.

## Benutzen und kalibrieren

In der Weboberfläche eine Zeile je Beschriftung eingeben, Raster und Format
wählen und die Vorschau ansehen. Drucken verbraucht echte Etiketten.
Für die Ausrichtung ein Messetikett über die Oberfläche ausgeben, beide
Randwerte ablesen und eintragen. Korrektur gilt für Web und AirPrint.
Versand-PDFs können über den normalen Druckdialog an die CUPS-Queue gehen.
Ohne lesbaren passenden Strichcode greift die allgemeine Inhaltserkennung.

## Prüfen ohne Druck

```bash
# Auf einem Linux-System mit Python, Pillow, DejaVu und poppler-utils:
python3 test/smoke.py
# Im laufenden Container dieselbe Filterstrecke als PNG prüfen:
bash test/etikett.sh vorschau beispiel.pdf
```

`test/funktionsprobe.py` ist eine optionale Prüfung auf dem Docker-Host
mit `avahi-utils`. `DRUCKER_HOST` auf die IPv4-Adresse im Heimnetz setzen;
`AIRPRINT_NAME` und `DRUCKER_NAME` sind optional. Sie verwendet ausschließlich
Statusabfragen und IPP Validate-Job. Der Webzugang kann bei aktiviertem
Zugangscode HTTP 303 statt 200 liefern; die Probe akzeptiert diese Umleitung.

`test/etikett.sh drucken` und die Protokolltests `tspl`, `zpl`, `escpos`
in `test/protokolltest.sh` **drucken wirklich**; sie gehören nicht zu CI.
Das optionale Muster-PDF-Skript benötigt zusätzlich `python-barcode` und
`qrcode`; es erzeugt ausdrücklich keine gültige Versandmarke.

## Projektstruktur

- `filter/`: PDF-Filter, Versandlabel-Erkennung, Beschriftungen, Kalibrierung.
- `web/`: Oberfläche, Webdienst und Symbolindex.
- `ppd/`: CUPS-Gerätebeschreibung.
- `test/`: Vorschau, synthetische Testdaten und getrennte Geräteprüfungen.
- `examples/`: neutrale AirPrint-Konfiguration.

## Lizenz und Herkunft

Eigener Projektcode: MIT, siehe `LICENSE`. Mit KI-Unterstützung entstanden.
Drittprogramme, Schriften und abgeleitete Daten behalten ihre eigenen
Bedingungen, siehe `THIRD_PARTY.md`. Gerätemarken bezeichnen nur die
Kompatibilität; es besteht keine Herstellerverbindung.

## Symboldaten neu erzeugen

```bash
python3 test/unicode_namen_bauen.py
python3 test/symbolblatt_bauen.py
(cd web && python3 ../test/icon_bauen.py)
```

Der erste Schritt lädt geprüfte deutsche Unicode-CLDR-48-Daten;
die Rasterung benötigt Pillow, fontTools, Symbola und Noto Color Emoji.
Herkunft und vollständige Hinweise stehen in `THIRD_PARTY.md` und `LICENSES/`.
