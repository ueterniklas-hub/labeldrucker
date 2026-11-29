#!/usr/bin/env python3
"""
Ausrichtung des Druckbilds: Messetikett bauen, Versatz speichern und lesen.

Warum es diese Datei gibt: Der Druckkopf ist breiter als das Etikett, und TSPL
setzt die Bitmap ab dem ersten Punkt des KOPFES, nicht ab der Etikettkante.
Ohne Korrektur sitzt alles zu weit links. Wie gross die Korrektur sein muss,
haengt an der Rollen*breite* - die Hoehe spielt keine Rolle, das Papier liegt
laengs unveraendert unter dem Kopf. Deshalb wird je Breite ein Wert gemerkt.

Gespeichert wird in einer Datei im Datenverzeichnis, nicht als CUPS-Vorgabe:
So gilt derselbe Wert fuer Druecke aus dieser Oberflaeche UND fuer AirPrint-
Auftraege vom iPhone, denn beide laufen durch denselben Filter.
"""
import json
import math
import os

from PIL import Image, ImageDraw, ImageFont

DPI = 203
DATEI = os.environ.get("ETIKETTEN_AUSRICHTUNG",
                       "/opt/etiketten-daten/versatz.json")
# Ohne eigene Messung wird nicht verschoben. Frueher standen hier 2 mm, der
# Wert des Entwicklungsgeraets - der war nach dem ersten Rollenwechsel falsch
# und hat das Einmessen nur verwirrt. Eine Messung klaert das in einem Druck.
STANDARD = 0.0
# Verschoben wird innerhalb der Bitmap, also in beide Richtungen. Mehr als
# 8 mm waere kein Ausrichten mehr, sondern ein falsch eingestelltes Format.
# Nur nach rechts: Ein negativer Wert wuerde nichts nach links schieben, er
# wuerde links Inhalt abschneiden - der Kopf faengt nun einmal bei seinem
# ersten Punkt an. Ist links trotzdem ein Streifen, liegt das Papier zu weit
# links, und das ist keine Zahl, sondern eine Handbewegung am Halter.
GRENZE = 8.0
# Die Breitenkorrektur gleicht Fertigungstoleranz aus, nicht ein falsches
# Format. Mehr als zehn Prozent waere Zweiteres.
FAKTOR_MIN, FAKTOR_MAX = 0.9, 1.1


def _runden(wert):
    """Kaufmaennisch runden - Pythons round() macht aus 4.5 eine 4."""
    wert = float(wert)
    return math.floor(abs(wert) + 0.5) * (1 if wert >= 0 else -1)


def _mm(wert):
    return int(round(wert / 25.4 * DPI))


def schluessel(breite_mm):
    """Rollenbreite auf halbe Millimeter gerundet - das ist der Schluessel."""
    return f"{round(float(breite_mm) * 2) / 2:g}"


def alle():
    try:
        with open(DATEI, encoding="utf-8") as f:
            daten = json.load(f)
        return daten if isinstance(daten, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _eintrag(breite_mm):
    """
    Gemerkte Werte einer Rollenbreite.

    Aeltere Dateien enthalten nur eine Zahl (den Versatz). Die wird
    weiterverwendet, statt sie beim Umstieg wegzuwerfen.
    """
    roh = alle().get(schluessel(breite_mm))
    if roh is None:
        return {"versatz": STANDARD, "faktor": 1.0, "gemerkt": False}
    if isinstance(roh, dict):
        versatz, faktor_wert = roh.get("versatz", STANDARD), roh.get("faktor", 1.0)
    else:
        versatz, faktor_wert = roh, 1.0
    try:
        versatz = max(0.0, min(GRENZE, _runden(versatz)))
    except (TypeError, ValueError):
        versatz = STANDARD
    try:
        faktor_wert = max(FAKTOR_MIN, min(FAKTOR_MAX, float(faktor_wert)))
    except (TypeError, ValueError):
        faktor_wert = 1.0
    return {"versatz": versatz, "faktor": faktor_wert, "gemerkt": True}


def lesen(breite_mm):
    """Gemerkter Versatz in mm - ganze Millimeter, so genau wie ablesbar."""
    return _eintrag(breite_mm)["versatz"]


def faktor(breite_mm):
    """
    Breitenkorrektur dieser Rolle.

    Das Geraet legt seine Punkte nicht exakt im Nennabstand ab: Gerechnet wird
    mit 203 dpi, gedruckt wird beim Testgeraet gut zwei Prozent schmaler.
    Dadurch bleibt am Etikett ein weisser Streifen, den kein Verschieben
    wegbekommt - er muss weggedehnt werden. Genau das macht der Faktor.
    """
    return _eintrag(breite_mm)["faktor"]


def gemerkt(breite_mm):
    return _eintrag(breite_mm)["gemerkt"]


def speichern(breite_mm, versatz_mm=None, faktor_wert=None):
    """Schreibt Versatz und/oder Breitenkorrektur einer Rollenbreite."""
    stand = _eintrag(breite_mm)
    if versatz_mm is not None:
        # Ganze Millimeter: feiner laesst sich am Messetikett nichts ablesen.
        stand["versatz"] = max(0.0, min(GRENZE, _runden(versatz_mm)))
    if faktor_wert is not None:
        stand["faktor"] = max(FAKTOR_MIN, min(FAKTOR_MAX,
                                              round(float(faktor_wert), 4)))
    daten = alle()
    daten[schluessel(breite_mm)] = {"versatz": stand["versatz"],
                                    "faktor": stand["faktor"]}
    try:
        os.makedirs(os.path.dirname(DATEI), exist_ok=True)
        with open(DATEI, "w", encoding="utf-8") as f:
            json.dump(daten, f)
    except OSError:
        pass
    return {"versatz": stand["versatz"], "faktor": stand["faktor"]}


def auswerten(breite_mm, links_mm, rechts_mm):
    """
    Rechnet eine Ablesung in neue Werte um.

    Je Kante wird EIN Wert abgelesen: die Breite des weissen Streifens in
    Millimetern - oder, wenn die Leiste angeschnitten ist, die erste sichtbare
    Zahl mit Minus. Damit steckt beides in einer Zahl, und aus den zwei Zahlen
    folgt beides, was schiefstehen kann:

      Summe     -> das Druckbild ist zu schmal (positiv) oder zu breit (negativ)
      Differenz -> es sitzt nicht mittig

    Beides wird in einem Rutsch korrigiert. Der Versatz bekommt die halbe
    Differenz, weil jede Seite die Haelfte des Fehlers traegt.
    """
    stand = _eintrag(breite_mm)
    breite_mm = float(breite_mm)
    links, rechts = float(links_mm), float(rechts_mm)

    gedruckt = breite_mm - links - rechts      # tatsaechlich bedruckte Breite
    if gedruckt <= breite_mm * 0.5:
        return None                            # unsinnige Ablesung

    # Versatz: nur nach rechts sinnvoll (siehe GRENZE). Bleibt danach links
    # ein Streifen uebrig, ist das Papier weiter links als der Kopfanfang -
    # dann hilft nur, die Rolle im Halter zu ruecken. Das wird als "rest"
    # zurueckgemeldet, statt es mit einem Wert zu verdecken, der nichts tut.
    soll_versatz = stand["versatz"] - links
    rest = max(0.0, -soll_versatz)

    # Breite: so dehnen, dass der Druck von seinem Anfang bis an die rechte
    # Kante reicht. Gedehnt wird ab der linken Bitmapkante, also nach rechts.
    ziel_breite = max(breite_mm * 0.5, breite_mm - rest)
    soll_faktor = stand["faktor"] * ziel_breite / gedruckt

    ergebnis = speichern(breite_mm, soll_versatz, soll_faktor)
    ergebnis["rest"] = round(rest, 1)
    ergebnis["gekappt"] = (
        "breite" if abs(ergebnis["faktor"] - soll_faktor) > 0.002 else
        "versatz" if ergebnis["versatz"] > soll_versatz + 0.01 and rest == 0 else
        False)
    return ergebnis


def vergessen(breite_mm):
    daten = alle()
    daten.pop(schluessel(breite_mm), None)
    try:
        with open(DATEI, "w", encoding="utf-8") as f:
            json.dump(daten, f)
    except OSError:
        pass
    return {"versatz": STANDARD, "faktor": 1.0}


def _schrift(groesse_mm, fett=False, schmal=False):
    namen = ["DejaVuSans-Bold.ttf" if fett else "DejaVuSans.ttf"]
    if schmal:
        # Schmale Ziffern sind in der Leiste schoener, stecken aber nicht in
        # jedem Image: fonts-dejavu-core kennt sie nicht, erst -extra. Also
        # versuchen und sonst die normale nehmen, statt den Dienst zu kippen.
        namen.insert(0, "DejaVuSansCondensed.ttf")
    for name in namen:
        try:
            return ImageFont.truetype("/usr/share/fonts/truetype/dejavu/" + name,
                                      max(6, _mm(groesse_mm)))
        except OSError:
            continue
    return ImageFont.load_default()


def _mitte_text(d, x, y, text, schrift):
    kasten = d.textbbox((0, 0), text, font=schrift)
    d.text((x - (kasten[2] - kasten[0]) / 2, y), text, font=schrift, fill=0)


def messetikett(breite_mm, hoehe_mm, versatz_mm=0.0, faktor_wert=1.0):
    """
    Baut das Messetikett.

    Der Kern sind zwei Zahlenleisten, eine an jeder Kante, mit einem Strich je
    Millimeter. Was neben dem Papier landet, wird nicht gedruckt - also sagt
    die erste noch sichtbare Zahl direkt, wie viele Millimeter fehlen. Ein
    Lineal braucht man dafuer nicht, und genau darum geht es: Das Etikett ist
    selbst der Massstab.
    """
    bild = Image.new("L", (_mm(breite_mm), _mm(hoehe_mm)), 255)
    d = ImageDraw.Draw(bild)
    b, h = bild.width, bild.height
    dick = max(1, _mm(0.35))
    skala = max(0.45, min(1.0, breite_mm / 100.0, hoehe_mm / 60.0))

    # Rahmen auf der Etikettkante: zeigt sofort, ob ueberhaupt etwas fehlt.
    d.rectangle([0, 0, b - 1, h - 1], outline=0, width=dick)

    # --- Zahlenleisten ---------------------------------------------------
    # Nur einstellige Zahlen: bei 1 mm Teilung waere eine zweistellige breiter
    # als ihr Platz und die Leiste unlesbar.
    leiste = max(4, min(9, int(breite_mm * 0.22)))
    f_zahl = _schrift(2.1, schmal=True)
    f_text = _schrift(2.4 * skala)
    f_gross = _schrift(4.2 * skala, fett=True)

    kopf_y = _mm(1.6)
    _mitte_text(d, b / 2, kopf_y, "AUSRICHTUNG", f_gross)

    # Feste Hoehe statt skaliert: Ueber der Leiste muss die Null immer
    # Platz haben, sonst faengt die Ablesung auf kleinen Etiketten bei 1 an.
    grund_y = kopf_y + _mm(6.2)
    d.line([0, grund_y, b - 1, grund_y], fill=0, width=dick)

    for seite in (-1, 1):
        for i in range(0, leiste + 1):
            x = _mm(i) if seite < 0 else b - 1 - _mm(i)
            lang = (i % 2 == 0)
            d.line([x, grund_y - _mm(2.4 if lang else 1.4), x, grund_y],
                   fill=0, width=dick)
            # Gerade Zahlen in die obere, ungerade in die untere Reihe -
            # nebeneinander waeren sie bei 1 mm Abstand nicht zu lesen.
            y = grund_y + _mm(0.6 if lang else 2.9)
            if i == 0:
                # Die Null kommt UEBER die Leiste: neben der 2 waere sie zu
                # eng, und angeschnitten am Rand waere sie unbrauchbar.
                kasten = d.textbbox((0, 0), "0", font=f_zahl)
                br, ho = kasten[2] - kasten[0], kasten[3] - kasten[1]
                oben = grund_y - _mm(2.6) - ho
                if oben > kopf_y + _mm(0.5):
                    d.text((_mm(0.4) if seite < 0 else b - _mm(0.4) - br,
                            oben), "0", font=f_zahl, fill=0)
                # Kein Platz darueber: der laengere Randstrich muss reichen.
                d.line([x, grund_y - _mm(3.4), x, grund_y], fill=0,
                       width=max(dick, _mm(0.5)))
            else:
                # Die Zahl steht INNEN neben ihrem Strich, nie mittig darueber:
                # Sonst wird sie halbiert, sobald ihr Strich auf der
                # Papierkante liegt - und man liest eine zu hoch.
                if seite < 0:
                    d.text((x + _mm(0.3), y), str(i), font=f_zahl, fill=0)
                else:
                    br = d.textlength(str(i), font=f_zahl)
                    d.text((x - _mm(0.3) - br, y), str(i), font=f_zahl, fill=0)

    unten = grund_y + _mm(6.6)
    frei = b - 2 * _mm(leiste) - _mm(6)
    hinweis = "die Striche sind 1 mm auseinander"
    if frei > d.textlength(hinweis, font=f_text):
        _mitte_text(d, b / 2, grund_y + _mm(1.0), hinweis, f_text)

    # --- Mittelmarke ------------------------------------------------------
    mitte = b // 2
    rest_mm = (h - unten) / DPI * 25.4
    if rest_mm > 12:
        kasten_b = _mm(breite_mm * 0.5)
        kasten_h = _mm(min(9.0, rest_mm * 0.3) * skala)
        d.rectangle([mitte - kasten_b // 2, unten,
                     mitte + kasten_b // 2, unten + kasten_h],
                    outline=0, width=max(1, _mm(0.5)))
        _mitte_text(d, mitte, unten + kasten_h / 2 - _mm(1.2 * skala),
                    "muss mittig sitzen", f_text)
        unten += kasten_h + _mm(2)

    # --- Fusszeile --------------------------------------------------------
    f_fuss = _schrift(2.4 * skala)
    zeilen = [f"Versatz {versatz_mm:+.0f} mm, Breite "
              f"{(faktor_wert - 1) * 100:+.1f} %",
              f"Etikett {breite_mm:g} x {hoehe_mm:g} mm"]
    fuss_y = h - _mm(2.0) - len(zeilen) * _mm(3.2 * skala)

    # --- Anleitung, wo Platz ist -----------------------------------------
    if (fuss_y - unten) / DPI * 25.4 > 34:
        y = unten + _mm(4)
        for z in ("So wird gelesen - je Kante eine Zahl:",
                  "",
                  "Weisser Streifen zwischen Papierkante",
                  "und Druck? Striche zaehlen, das ist",
                  "die Zahl.",
                  "",
                  "Leiste angeschnitten? Erste ganz",
                  "sichtbare Zahl, aber mit Minus.",
                  "",
                  "Druck genau bis zur Kante: 0.",
                  "",
                  "Beide Zahlen eintragen, uebernehmen,",
                  "noch einmal drucken."):
            if y + _mm(4) > fuss_y:
                break
            d.text((_mm(5 * skala), y), z, font=f_fuss, fill=0)
            y += _mm(4.0 * skala)
        unten = y

    # Senkrechte Mittellinie durch den freien Rest: gestrichelt, damit sie
    # nicht mit Inhalt verwechselt wird.
    for y in range(int(unten), int(fuss_y) - _mm(2), max(4, _mm(3))):
        d.line([mitte, y, mitte, y + _mm(1.5)], fill=0, width=dick)

    y = fuss_y
    for z in zeilen:
        _mitte_text(d, b / 2, y, z, f_fuss)
        y += _mm(3.2 * skala)

    return bild


if __name__ == "__main__":
    import sys
    ziel = sys.argv[1] if len(sys.argv) > 1 else "ausrichtung.pdf"
    bb = float(sys.argv[2]) if len(sys.argv) > 2 else 100.0
    hh = float(sys.argv[3]) if len(sys.argv) > 3 else 150.0
    messetikett(bb, hh, lesen(bb), faktor(bb)).save(ziel, "PDF", resolution=DPI)
    print(f"{ziel} erzeugt fuer {bb:g} x {hh:g} mm (Versatz {lesen(bb):+.0f} mm, "
          f"Breite {(faktor(bb) - 1) * 100:+.1f} %) - mit 'Skalierung=seite' drucken")
