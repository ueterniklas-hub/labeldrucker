#!/usr/bin/env python3
"""
Zaehlt verbrauchte Etiketten anhand des CUPS-Protokolls.

Warum das ueberhaupt geht: Jeder Druck laeuft ueber die Warteschlange - auch
die Versandlabels vom iPhone. CUPS schreibt fuer jeden Auftrag eine Zeile mit
Seitenzahl ins page_log. Damit ist der Verbrauch vollstaendig erfasst, nicht
nur das, was ueber diese Oberflaeche geht.

Robust gegen Protokollrotation: Gezaehlt wird nicht die Datei, sondern es
werden nur Auftraege mit hoeherer Nummer als der zuletzt gezaehlten addiert.
Auftragsnummern steigen monoton und ueberleben eine Rotation.
"""
import json
import os
import re

PROTOKOLL = "/var/log/cups/page_log"
STAND = os.environ.get("ETIKETTEN_STAND", "/opt/etiketten-daten/rolle.json")

LEER = {"verbraucht": 0, "letzter_auftrag": 0, "rollengroesse": 500}
ZEILE = re.compile(r"^(\S+)\s+(\S+)\s+(\d+)\s+\[[^\]]+\]\s+total\s+(\d+)")


def _laden():
    try:
        with open(STAND, encoding="utf-8") as f:
            d = json.load(f)
        return {**LEER, **d}
    except (OSError, json.JSONDecodeError):
        return dict(LEER)


def _sichern(d):
    try:
        os.makedirs(os.path.dirname(STAND), exist_ok=True)
        with open(STAND, "w", encoding="utf-8") as f:
            json.dump(d, f)
    except OSError:
        pass


def stand(queue=None):
    """Liest neue Auftraege nach und gibt den aktuellen Stand zurueck."""
    d = _laden()
    hoechster = d["letzter_auftrag"]
    neu = 0
    try:
        with open(PROTOKOLL, encoding="utf-8", errors="replace") as f:
            for zeile in f:
                treffer = ZEILE.match(zeile)
                if not treffer:
                    continue
                drucker, _, auftrag, seiten = treffer.groups()
                if queue and drucker != queue:
                    continue
                auftrag = int(auftrag)
                if auftrag > d["letzter_auftrag"]:
                    neu += int(seiten)
                    hoechster = max(hoechster, auftrag)
    except OSError:
        pass

    # Wurde die Auftragszaehlung von CUPS zurueckgesetzt (Protokoll leer und
    # alle Nummern deutlich kleiner als der gemerkte Stand), wieder aufsetzen -
    # sonst zaehlt nie wieder etwas dazu.
    if hoechster == d["letzter_auftrag"] and d["letzter_auftrag"] > 0:
        try:
            with open(PROTOKOLL, encoding="utf-8", errors="replace") as f:
                nummern = [int(t.group(3)) for t in
                           (ZEILE.match(z) for z in f) if t]
            if nummern and max(nummern) < d["letzter_auftrag"] / 2:
                d["letzter_auftrag"] = 0
                hoechster = 0
        except OSError:
            pass

    if neu or hoechster != d["letzter_auftrag"]:
        d["verbraucht"] += neu
        d["letzter_auftrag"] = hoechster
        _sichern(d)

    d["rest"] = max(0, d["rollengroesse"] - d["verbraucht"])
    return d


def neue_rolle(groesse=None):
    """Setzt den Zaehler zurueck - beim Rollenwechsel."""
    d = _laden()
    if groesse:
        d["rollengroesse"] = int(groesse)
    d["verbraucht"] = 0
    # Der aktuelle Protokollstand wird uebernommen, damit alte Auftraege nicht
    # nachtraeglich als Verbrauch der neuen Rolle gezaehlt werden.
    aktuell = stand()
    d["letzter_auftrag"] = aktuell["letzter_auftrag"]
    d["verbraucht"] = 0
    _sichern(d)
    d["rest"] = d["rollengroesse"]
    return d
