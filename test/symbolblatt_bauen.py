"""
Baut ein Blatt mit allen druckbaren Symbolen plus einen Index dazu.

Warum ein Blatt statt Einzelbilder: Die Oberflaeche soll alle Symbole zum
Durchblaettern zeigen. Einzeln waeren das ueber 1600 Anfragen; so ist es
eine Datei, die einmal geladen wird, und die Seite zeigt Ausschnitte daraus.

Gezeigt wird bewusst das ECHTE Druckbild - nicht das bunte Emoji des Geraets.
Sonst sieht man in der Auswahl etwas anderes, als hinterher aus dem Drucker
kommt, und genau das war vorher verwirrend.
"""
import importlib.util, json, os, sys, time
from PIL import Image

spec = importlib.util.spec_from_file_location(
    "e", os.path.join(os.path.dirname(__file__), "../filter/etikettensatz.py"))
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)

KANTE = 44          # Kantenlaenge je Feld im Blatt
SPALTEN = 40

alltag = json.load(open(os.path.join(os.path.dirname(__file__), "../web/emoji_de.json"), encoding="utf-8"))
voll = json.load(open(os.path.join(os.path.dirname(__file__), "../web/emoji_voll.json"), encoding="utf-8"))

# Reihenfolge: erst die Alltagsbegriffe, dann der Rest alphabetisch
reihen = []
gesehen = set()
for z, w in alltag.items():
    if z not in gesehen:
        reihen.append((z, w)); gesehen.add(z)
for z, w in sorted(voll.items(), key=lambda kv: kv[1]):
    if z not in gesehen:
        reihen.append((z, w)); gesehen.add(z)

start = time.time()
eintraege = []
bilder = []
for zeichen, woerter in reihen:
    bild = m.emoji_einfarbig(zeichen, KANTE)
    if bild is None:
        continue
    b = bild.convert("L")
    dunkel = sum(1 for p in b.tobytes() if p < 128)
    anteil = dunkel / float(KANTE * KANTE)
    if anteil < 0.015 or anteil > 0.80:
        continue                     # als Strichzeichnung unbrauchbar
    eintraege.append({"z": zeichen, "w": woerter, "i": len(bilder)})
    bilder.append(b)

zeilen = (len(bilder) + SPALTEN - 1) // SPALTEN
blatt = Image.new("L", (SPALTEN * KANTE, zeilen * KANTE), 255)
for i, b in enumerate(bilder):
    blatt.paste(b, ((i % SPALTEN) * KANTE, (i // SPALTEN) * KANTE))

blatt.convert("1").save(os.path.join(os.path.dirname(__file__), "../web/symbole.png"), optimize=True)
json.dump({"kante": KANTE, "spalten": SPALTEN, "liste": eintraege},
          open(os.path.join(os.path.dirname(__file__), "../web/symbole.json"), "w", encoding="utf-8"),
          ensure_ascii=False, separators=(",", ":"))

print(f"{len(bilder)} Symbole in {time.time()-start:.0f}s")
print("Blatt:", blatt.size, os.path.getsize(os.path.join(os.path.dirname(__file__), "../web/symbole.png")), "Bytes")
print("Index:", os.path.getsize(os.path.join(os.path.dirname(__file__), "../web/symbole.json")), "Bytes")
