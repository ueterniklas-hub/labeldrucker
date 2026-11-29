#!/usr/bin/env python3
"""
Rechnet einen TSPL-Strom zurueck in ein PNG.

Zweck: sehen, was auf dem Etikett landen wuerde, ohne ein Etikett zu
verbrauchen. Thermopapier ist Verbrauchsmaterial, Probedrucke sind teuer.
"""
import re
import sys

from PIL import Image

if len(sys.argv) < 3:
    sys.exit("Aufruf: tspl_vorschau.py <tspl-datei> <ausgabe.png>")

roh = open(sys.argv[1], "rb").read()
treffer = re.search(rb"BITMAP 0,0,(\d+),(\d+),0,", roh)
if not treffer:
    sys.exit("Kein BITMAP-Befehl im Datenstrom gefunden")

breite_bytes, hoehe = int(treffer.group(1)), int(treffer.group(2))
daten = roh[treffer.end():treffer.end() + breite_bytes * hoehe]
bild = Image.frombytes("1", (breite_bytes * 8, hoehe), daten)
bild.save(sys.argv[2])

schwarz = sum(1 for p in bild.convert("L").tobytes() if p < 128)
gesamt = breite_bytes * 8 * hoehe
print(f"{breite_bytes * 8} x {hoehe} Punkte, Schwarzanteil {schwarz / gesamt:.1%}")
print(f"geschrieben: {sys.argv[2]}")
