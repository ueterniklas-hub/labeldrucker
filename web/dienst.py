#!/usr/bin/env python3
"""
Kleiner Webdienst fuer den Etikettendrucker.

Liefert die Oberflaeche aus, baut Vorschauen und schickt Boegen an CUPS.
Bewusst nur die Standardbibliothek plus Pillow - laeuft im selben Container
wie CUPS, damit "lp" direkt verfuegbar ist und keine zweite Baustelle entsteht.
"""
import base64
import io
from PIL import Image
import json
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.environ.get("ETIKETTEN_MODUL", "/usr/lib/cups/filter"))

from etikettensatz import bogen_bauen, segmente, emoji_einfarbig, ist_symbol  # noqa: E402
import ausrichtung  # noqa: E402
import versandlabel  # noqa: E402
import zaehler  # noqa: E402

import hashlib
import hmac
import time

PORT = int(os.environ.get("ETIKETTEN_PORT", "8084"))
QUEUE = os.environ.get("DRUCKER_NAME", "Versandetiketten")

# Zugangscode. Leer = offen (nur sinnvoll, solange der Dienst ausschliesslich
# im Heimnetz erreichbar ist). Sobald er von aussen erreichbar gemacht wird,
# MUSS hier etwas stehen - sonst kann jeder Fremde die Rolle leerdrucken.
CODE = os.environ.get("ETIKETTEN_CODE", "").strip()
_GEHEIM = hashlib.sha256((CODE + "|etiketten").encode()).hexdigest()

ICONS = {
    "/symbole.png": "symbole.png",
    "/icon180.png": "icon180.png",
    "/icon512.png": "icon512.png",
    "/icon64.png": "icon64.png",
    "/icon32.png": "icon32.png",
}

ANMELDESEITE = """<!DOCTYPE html><html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Etiketten</title><link rel="icon" href="/icon64.png">
<style>body{margin:0;min-height:100vh;display:flex;align-items:center;
justify-content:center;background:#12141a;color:#e8eaf0;
font:16px -apple-system,BlinkMacSystemFont,system-ui,sans-serif}
form{background:#1b1e26;border:1px solid #333a4a;border-radius:14px;
padding:26px;width:min(340px,90vw);text-align:center}
img{width:64px;height:64px;border-radius:14px;margin-bottom:14px}
h1{font-size:17px;margin:0 0 4px}p{color:#8d94a6;font-size:13px;margin:0 0 18px}
input{width:100%;padding:12px;font-size:16px;border-radius:10px;
border:1px solid #333a4a;background:#232733;color:#e8eaf0;margin-bottom:12px}
button{width:100%;padding:13px;font-size:16px;font-weight:600;border:0;
border-radius:10px;background:#4a9eff;color:#04121f}
.fehler{color:#ff8a5c;font-size:13px;margin-bottom:10px}</style></head>
<body><form method="post" action="/anmelden">
<img src="/icon180.png" alt=""><h1>Etiketten</h1>
<p>Zugangscode eingeben</p>FEHLER
<input type="password" name="code" autofocus autocomplete="current-password">
<button type="submit">Weiter</button></form></body></html>"""

# Zwei Listen: eine handgepflegte mit Alltagsbegriffen ("kabel" -> Stecker,
# "frost" -> Schneeflocke) und die vollstaendige mit den offiziellen deutschen
# Unicode-Namen. Die handgepflegte hat Vorrang, weil ihre Begriffe naeher an
# dem liegen, wonach man tatsaechlich sucht.
with open(os.path.join(HIER, "emoji_de.json"), encoding="utf-8") as f:
    EMOJI_ALLTAG = json.load(f)
try:
    with open(os.path.join(HIER, "emoji_voll.json"), encoding="utf-8") as f:
        EMOJI_VOLL = json.load(f)
except OSError:
    EMOJI_VOLL = {}


def _treffer(quelle, text, rang_versatz):
    """Bewertet Treffer: ganzes Wort vor Wortanfang vor Teilstring."""
    ergebnis = []
    for zeichen, woerter in quelle.items():
        teile = woerter.lower().split()
        if text in teile:
            rang = 0
        elif any(w.startswith(text) for w in teile):
            rang = 1
        elif any(text in w for w in teile):
            rang = 2
        else:
            continue
        ergebnis.append((rang + rang_versatz, len(woerter), zeichen))
    return ergebnis


def emoji_suchen(text, grenze=40):
    """Sucht Emojis nach deutschen Begriffen."""
    text = text.strip().lower()
    if not text:
        return []
    alle = _treffer(EMOJI_ALLTAG, text, 0) + _treffer(EMOJI_VOLL, text, 3)
    gesehen = set()
    ergebnis = []
    for _, _, zeichen in sorted(alle):
        if zeichen not in gesehen:
            gesehen.add(zeichen)
            ergebnis.append(zeichen)
    return ergebnis[:grenze]


def drucken_lassen(pfad, breite=None, hoehe=None, versatz=None):
    """Schickt eine fertige PDF-Datei an die Warteschlange."""
    befehl = ["lp", "-d", QUEUE, "-o", "Skalierung=seite"]
    if breite and hoehe:
        # Papiergroesse mitgeben, damit CUPS und der Filter dieselbe
        # Etikettgroesse verwenden wie die Vorschau.
        befehl += ["-o", f"PageSize=w{round(breite / 25.4 * 72)}h{round(hoehe / 25.4 * 72)}"]
    if versatz is not None:
        befehl += ["-o", f"Versatz={versatz:.1f}"]
    return subprocess.run(befehl + [pfad], capture_output=True, text=True)


# Aufbereitete Versandmarken, bis sie gedruckt oder vergessen werden. Im
# Speicher statt auf der Platte: Adressen fremder Leute haben auf der NAS
# nichts verloren, wenn sie nach dem Druck niemand mehr braucht.
MARKEN = {}
RENDER_DPI = 406                       # doppelte Druckaufloesung


def versandlabel_aufbereiten(pdf_daten, breite_mm, hoehe_mm):
    """
    Schneidet eine Versandmarke aus einem PDF zu.

    Rueckgabe: (bild, codes) oder (None, None), wenn auf keiner Seite eine
    Marke zu erkennen ist. Erkannt wird ueber dekodierte Strichcodes - was
    keinen hat, ist kein Versandlabel, und dann wird auch nichts zugeschnitten.
    """
    verz = tempfile.mkdtemp(prefix="marke_")
    try:
        quelle = os.path.join(verz, "eingang.pdf")
        with open(quelle, "wb") as f:
            f.write(pdf_daten)
        lauf = subprocess.run(
            ["pdftoppm", "-r", str(RENDER_DPI), "-gray", "-png",
             "-f", "1", "-l", "3", quelle, os.path.join(verz, "seite")],
            capture_output=True)
        if lauf.returncode != 0:
            return None, None
        for name in sorted(os.listdir(verz)):
            if not name.startswith("seite"):
                continue
            seite = Image.open(os.path.join(verz, name))
            marke = versandlabel.erkennen(seite, RENDER_DPI)
            if not marke:
                continue
            bild = seite.crop(marke["kasten"])
            if marke["drehung"]:
                bild = bild.rotate(-marke["drehung"], expand=True)
            return _auf_etikett(bild, breite_mm, hoehe_mm), marke["codes"]
        return None, None
    finally:
        shutil.rmtree(verz, ignore_errors=True)


def _auf_etikett(bild, breite_mm, hoehe_mm, rand_mm=1.5):
    """Legt den Ausschnitt seitenrichtig und mittig auf das Etikett."""
    ziel_b = int(round(breite_mm / 25.4 * 203))
    ziel_h = int(round(hoehe_mm / 25.4 * 203))
    rand = int(round(rand_mm / 25.4 * 203))
    innen_b, innen_h = max(8, ziel_b - 2 * rand), max(8, ziel_h - 2 * rand)
    faktor = min(innen_b / float(bild.width), innen_h / float(bild.height))
    neu = bild.convert("L").resize((max(1, int(bild.width * faktor)),
                                    max(1, int(bild.height * faktor))),
                                   Image.LANCZOS)
    blatt = Image.new("L", (ziel_b, ziel_h), 255)
    blatt.paste(neu, ((ziel_b - neu.width) // 2, (ziel_h - neu.height) // 2))
    return blatt


def bogen_erzeugen(zeilen, raster, rahmen, schnitt="marken",
                   breite=None, hoehe=None):
    eintraege = [segmente(z) for z in zeilen if z.strip()]
    if not eintraege:
        return None, None
    bogen, masse = bogen_bauen(eintraege, raster or None, rahmen,
                               schnitt != "keine", schnittart=schnitt,
                               breite_mm=breite, hoehe_mm=hoehe)
    return bogen, masse


class Dienst(BaseHTTPRequestHandler):
    def _senden(self, code, typ, koerper):
        if isinstance(koerper, str):
            koerper = koerper.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(len(koerper)))
        self.end_headers()
        self.wfile.write(koerper)

    def log_message(self, *a):
        pass   # Zugriffe nicht ins Containerlog spammen

    def _angemeldet(self):
        if not CODE:
            return True
        keks = self.headers.get("Cookie", "")
        for teil in keks.split(";"):
            name, _, wert = teil.strip().partition("=")
            if name == "etikettenzugang" and hmac.compare_digest(wert, _GEHEIM):
                return True
        return False

    def _anmeldung_zeigen(self, fehler=""):
        seite = ANMELDESEITE.replace(
            "FEHLER", f'<div class="fehler">{fehler}</div>' if fehler else "")
        self._senden(401, "text/html; charset=utf-8", seite)

    def do_GET(self):
        if self.path in ICONS:
            with open(os.path.join(HIER, ICONS[self.path]), "rb") as f:
                return self._senden(200, "image/png", f.read())
        if self.path.startswith("/ausrichtung"):
            from urllib.parse import urlparse, parse_qs
            try:
                b = float(parse_qs(urlparse(self.path).query).get("b", ["100"])[0])
            except ValueError:
                b = 100.0
            return self._senden(200, "application/json", json.dumps({
                "breite": b, "versatz": ausrichtung.lesen(b),
                "faktor": ausrichtung.faktor(b),
                "gemerkt": ausrichtung.gemerkt(b),
                "standard": ausrichtung.STANDARD,
                "grenze": ausrichtung.GRENZE}))
        if self.path == "/rolle":
            self._senden(200, "application/json",
                         json.dumps(zaehler.stand(QUEUE)))
            return
        if self.path == "/symbole.json":
            # Der Index zum Symbolblatt. Einmal geladen, danach sucht die
            # Oberflaeche ohne Rueckfrage beim Server - das macht die
            # Vorschlaege beim Tippen fluessig.
            with open(os.path.join(HIER, "symbole.json"), "rb") as f:
                return self._senden(200, "application/json; charset=utf-8", f.read())
        if not self._angemeldet():
            return self._anmeldung_zeigen()
        if self.path in ("/", "/index.html"):
            with open(os.path.join(HIER, "etiketten.html"), "rb") as f:
                self._senden(200, "text/html; charset=utf-8", f.read())
        elif self.path.startswith("/pruefen"):
            # Sagt der Oberflaeche, ob ein eingegebenes Symbol gedruckt werden
            # kann - sonst merkt man es erst am leeren Kaestchen auf dem Etikett.
            from urllib.parse import urlparse, parse_qs
            text = parse_qs(urlparse(self.path).query).get("t", [""])[0]
            ergebnis = {}
            for art, wert in segmente(text):
                if art != "symbol" or wert in ergebnis:
                    continue
                bild = emoji_einfarbig(wert, 72)
                if bild is None:
                    ergebnis[wert] = "fehlt"
                else:
                    dunkel = sum(1 for p in bild.convert("L").tobytes() if p < 128)
                    anteil = dunkel / float(72 * 72)
                    # Fast nichts oder fast alles schwarz heisst: als Strich-
                    # zeichnung unbrauchbar.
                    ergebnis[wert] = ("schwach" if anteil < 0.02 or anteil > 0.75
                                      else "gut")
            self._senden(200, "application/json; charset=utf-8",
                         json.dumps(ergebnis))
        elif self.path.startswith("/emoji"):
            from urllib.parse import urlparse, parse_qs
            q = parse_qs(urlparse(self.path).query).get("q", [""])[0]
            self._senden(200, "application/json; charset=utf-8",
                         json.dumps(emoji_suchen(q)))
        else:
            self._senden(404, "text/plain", "nicht gefunden")

    def do_POST(self):
        laenge = int(self.headers.get("Content-Length", "0"))

        if self.path == "/neue-rolle":
            try:
                daten = json.loads(self.rfile.read(laenge) or b"{}")
            except json.JSONDecodeError:
                daten = {}
            if not self._angemeldet():
                return self._senden(401, "application/json",
                                    json.dumps({"fehler": "Nicht angemeldet."}))
            return self._senden(200, "application/json",
                                json.dumps(zaehler.neue_rolle(daten.get("groesse"))))

        if self.path == "/anmelden":
            from urllib.parse import parse_qs
            eingabe = parse_qs(self.rfile.read(laenge).decode("utf-8", "replace")
                               ).get("code", [""])[0]
            # Konstante Laufzeit, damit der Code nicht erraten werden kann,
            # indem man die Antwortzeit misst.
            time.sleep(0.4)
            if CODE and hmac.compare_digest(eingabe, CODE):
                self.send_response(303)
                self.send_header("Location", "/")
                self.send_header(
                    "Set-Cookie",
                    f"etikettenzugang={_GEHEIM}; Path=/; Max-Age=7776000; "
                    "HttpOnly; SameSite=Lax")
                self.end_headers()
                return
            return self._anmeldung_zeigen("Code stimmt nicht.")

        if not self._angemeldet():
            return self._senden(401, "application/json",
                                json.dumps({"fehler": "Nicht angemeldet."}))
        try:
            daten = json.loads(self.rfile.read(laenge) or b"{}")
        except json.JSONDecodeError:
            return self._senden(400, "text/plain", "ungueltige Anfrage")

        # --- Versandmarke ----------------------------------------------------
        if self.path == "/versandlabel":
            try:
                breite = float(daten.get("breite") or 100)
                hoehe = float(daten.get("hoehe") or 150)
                roh = base64.b64decode(daten.get("pdf") or "")
            except (TypeError, ValueError):
                return self._senden(400, "application/json", json.dumps(
                    {"ok": False, "fehler": "Datei nicht lesbar."}))
            if not roh:
                return self._senden(400, "application/json", json.dumps(
                    {"ok": False, "fehler": "Keine Datei angekommen."}))
            try:
                bild, codes = versandlabel_aufbereiten(roh, breite, hoehe)
            except Exception as fehler:
                return self._senden(500, "application/json", json.dumps(
                    {"ok": False, "fehler": f"Fehler beim Lesen: {fehler}"}))
            if bild is None:
                return self._senden(200, "application/json", json.dumps(
                    {"ok": False, "erkannt": False,
                     "fehler": "Auf diesem PDF ist keine Versandmarke zu "
                               "erkennen. Erkannt wird sie am Strichcode - "
                               "ohne den wird nichts zugeschnitten."}))
            merker = uuid.uuid4().hex
            MARKEN[merker] = (bild, breite, hoehe)
            # Nur die letzten paar aufheben, der Rest fliegt raus.
            for alt_schluessel in list(MARKEN)[:-5]:
                MARKEN.pop(alt_schluessel, None)
            puffer = io.BytesIO()
            bild.save(puffer, "PNG")
            return self._senden(200, "application/json", json.dumps({
                "ok": True, "erkannt": True, "merker": merker,
                "codes": codes,
                "bild": "data:image/png;base64," +
                        base64.b64encode(puffer.getvalue()).decode()}))

        if self.path == "/versandlabel/drucken":
            eintrag = MARKEN.get(daten.get("merker"))
            if not eintrag:
                return self._senden(400, "application/json", json.dumps(
                    {"ok": False, "fehler": "Die Marke ist nicht mehr da - "
                                            "bitte noch einmal hochladen."}))
            bild, breite, hoehe = eintrag
            pfad = tempfile.mktemp(suffix=".pdf")
            bild.save(pfad, "PDF", resolution=203)
            lauf = drucken_lassen(pfad, breite, hoehe)
            try:
                os.unlink(pfad)
            except OSError:
                pass
            if lauf.returncode != 0:
                return self._senden(500, "application/json", json.dumps(
                    {"ok": False, "fehler": (lauf.stderr or lauf.stdout).strip()}))
            return self._senden(200, "application/json", json.dumps(
                {"ok": True, "meldung": "Versandmarke gedruckt."}))

        # --- Ausrichtung ---------------------------------------------------
        if self.path in ("/messetikett", "/ausrichtung"):
            try:
                breite = float(daten.get("breite") or 100)
                hoehe = float(daten.get("hoehe") or 150)
            except (TypeError, ValueError):
                breite, hoehe = 100.0, 150.0

            if self.path == "/messetikett":
                # Immer mit den gerade gemerkten Werten drucken: Das Etikett
                # zeigt den Ist-Zustand, und dieselbe Messung taugt danach zur
                # Kontrolle.
                versatz = ausrichtung.lesen(breite)
                faktor = ausrichtung.faktor(breite)
                pfad = tempfile.mktemp(suffix=".pdf")
                ausrichtung.messetikett(breite, hoehe, versatz, faktor).save(
                    pfad, "PDF", resolution=203)
                lauf = drucken_lassen(pfad, breite, hoehe)
                try:
                    os.unlink(pfad)
                except OSError:
                    pass
                if lauf.returncode != 0:
                    return self._senden(500, "application/json", json.dumps(
                        {"ok": False, "fehler": (lauf.stderr or lauf.stdout).strip()}))
                return self._senden(200, "application/json", json.dumps(
                    {"ok": True, "versatz": versatz, "faktor": faktor,
                     "meldung": "Messetikett gedruckt."}))

            # /ausrichtung: Ablesung, ausdruecklicher Wert oder zuruecksetzen.
            if daten.get("zuruecksetzen"):
                stand = ausrichtung.vergessen(breite)
                return self._senden(200, "application/json", json.dumps(
                    {"ok": True, "gemerkt": False, **stand}))
            try:
                if daten.get("versatz") is not None:
                    stand = ausrichtung.speichern(breite, float(daten["versatz"]))
                    stand["gekappt"] = False
                else:
                    stand = ausrichtung.auswerten(breite,
                                                  float(daten.get("links") or 0),
                                                  float(daten.get("rechts") or 0))
            except (TypeError, ValueError):
                return self._senden(400, "application/json", json.dumps(
                    {"ok": False, "fehler": "Bitte Zahlen eingeben."}))
            if stand is None:
                return self._senden(400, "application/json", json.dumps(
                    {"ok": False, "fehler": "Die Zahlen ergeben keine sinnvolle "
                                            "Breite - bitte noch einmal ansehen."}))
            return self._senden(200, "application/json", json.dumps(
                {"ok": True, "gemerkt": True, **stand}))

        zeilen = daten.get("zeilen", [])
        raster = daten.get("raster") or None
        rahmen = bool(daten.get("rahmen"))
        schnitt = daten.get("schnitt") or "marken"
        try:
            breite = float(daten.get("breite") or 0) or None
            hoehe = float(daten.get("hoehe") or 0) or None
        except (TypeError, ValueError):
            breite = hoehe = None

        bogen, masse = bogen_erzeugen(zeilen, raster, rahmen, schnitt,
                                      breite, hoehe)
        if bogen is None:
            return self._senden(400, "application/json", json.dumps(
                {"fehler": "Keine Zeilen eingegeben."}))
        spalten, zeilen_anz, feld_b, feld_h = masse

        if self.path == "/vorschau":
            puffer = io.BytesIO()
            bogen.convert("L").save(puffer, "PNG")
            self._senden(200, "application/json", json.dumps({
                "bild": "data:image/png;base64," +
                        base64.b64encode(puffer.getvalue()).decode(),
                "raster": f"{spalten}x{zeilen_anz}",
                "feld": f"{feld_b / 203 * 25.4:.0f} x {feld_h / 203 * 25.4:.0f} mm",
                "plaetze": spalten * zeilen_anz,
            }))

        elif self.path in ("/pdf", "/png"):
            puffer = io.BytesIO()
            if self.path == "/pdf":
                bogen.convert("L").save(puffer, "PDF", resolution=203)
                typ, name = "application/pdf", "etiketten.pdf"
            else:
                bogen.convert("L").save(puffer, "PNG")
                typ, name = "image/png", "etiketten.png"
            daten = puffer.getvalue()
            self.send_response(200)
            self.send_header("Content-Type", typ)
            self.send_header("Content-Disposition", f'attachment; filename="{name}"')
            self.send_header("Content-Length", str(len(daten)))
            self.end_headers()
            self.wfile.write(daten)

        elif self.path == "/drucken":
            pfad = tempfile.mktemp(suffix=".pdf")
            bogen.convert("L").save(pfad, "PDF", resolution=203)
            # Ohne Versatz-Angabe: der Filter nimmt den eingemessenen Wert
            # fuer diese Rollenbreite - derselbe wie bei AirPrint.
            lauf = drucken_lassen(pfad, breite, hoehe)
            try:
                os.unlink(pfad)
            except OSError:
                pass
            if lauf.returncode == 0:
                self._senden(200, "application/json", json.dumps(
                    {"ok": True, "meldung": lauf.stdout.strip() or "An den Drucker geschickt."}))
            else:
                self._senden(500, "application/json", json.dumps(
                    {"ok": False, "fehler": (lauf.stderr or lauf.stdout).strip()}))
        else:
            self._senden(404, "text/plain", "nicht gefunden")


if __name__ == "__main__":
    print(f"[etiketten] Oberflaeche auf Port {PORT}, Warteschlange '{QUEUE}'"
          + (", mit Zugangscode" if CODE else ", OHNE Zugangscode (nur fuers Heimnetz!)"),
          flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Dienst).serve_forever()
