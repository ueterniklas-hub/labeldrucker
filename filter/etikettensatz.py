#!/usr/bin/env python3
"""
Baut aus Textzeilen einen Etikettenbogen fuer den PL50E.

Gedanke dahinter: Ein 100x150-mm-Versandetikett ist fuer "Kaffee" oder
"Sicherungen 10A" viel zu gross. Also wird der Bogen in ein Raster geteilt,
zwischen den Feldern liegen Schnittlinien, und aus einem Etikett werden bis zu
30 Beschriftungen.

Eingabe: eine Zeile je Etikett. Ein Emoji am Zeilenanfang wird als Symbol
gesetzt, der Rest als Text:

    🥚 Eier
    🔧 Werkzeug / Kiste 3
    Sicherungen 10A

Aufruf:
    etikettensatz.py --aus bogen.pdf [--raster 2x6] [--rahmen] < zeilen.txt
"""
import argparse
import sys
import unicodedata

from PIL import Image, ImageDraw, ImageFont, ImageFilter

DPI = 203
BOGEN_B_MM = 100.0
BOGEN_H_MM = 150.0
RAND_MM = 3.0
# Waagerechter Versatz in mm, um den Unterschied zwischen Druckkopfbreite und
# Etikettbreite auszugleichen. Wird ueber die Umgebung gesetzt, damit Bogen und
# Versandlabel denselben Wert benutzen.
import os as _os
VERSATZ_MM = float(_os.environ.get("ETIKETT_VERSATZ_MM", "0"))

SCHRIFT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
SCHRIFT_KLEIN = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
EMOJI_SCHRIFT = "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"
# Symbola ist einfarbig gezeichnet und druckt auf Thermopapier deutlich
# sauberer als eine umgerechnete Farbschrift. Sie ist aber aelter und kennt
# neuere Emojis nicht - dort springt die Umrechnung aus Noto ein.
SYMBOLA_SCHRIFT = "/usr/share/fonts/truetype/ancient-scripts/Symbola_hint.ttf"

# Sinnvolle Raster fuer 100x150 mm, von gross nach klein.
RASTER = [
    (1, 1), (1, 2), (1, 3), (2, 2), (1, 4), (2, 3),
    (2, 4), (2, 5), (2, 6), (3, 5), (3, 6), (3, 8), (3, 10),
]


def mm(wert):
    return int(round(wert / 25.4 * DPI))


def ist_symbol(zeichen):
    """Emoji und aehnliche Bildzeichen erkennen."""
    if zeichen in "️‍":
        return True
    nummer = ord(zeichen)
    return (
        0x1F000 <= nummer <= 0x1FAFF
        or 0x2600 <= nummer <= 0x27BF
        or 0x2B00 <= nummer <= 0x2BFF
        or 0xFE00 <= nummer <= 0xFE0F
    )


def segmente(zeile):
    """
    Zerlegt eine Zeile in Text- und Symbolstuecke.

    Frueher wurde nur ein Symbol am Zeilenanfang erkannt; alles weiter hinten
    landete in der Textschrift und kam als leeres Kaestchen heraus. Jetzt wird
    jedes Symbol an seiner Stelle gesetzt - "Kaffee ☕ nachfuellen" geht damit.
    """
    zeile = zeile.strip()
    teile = []
    puffer = ""
    i = 0
    while i < len(zeile):
        if ist_symbol(zeile[i]):
            if puffer.strip():
                teile.append(("text", puffer.strip()))
            puffer = ""
            symbol = zeile[i]
            i += 1
            # Variantenselektoren und Verbinder gehoeren zum selben Zeichen
            while i < len(zeile) and (zeile[i] in "\uFE0F\u200D"
                                      or (symbol.endswith("\u200D") and ist_symbol(zeile[i]))):
                symbol += zeile[i]
                i += 1
            teile.append(("symbol", symbol))
        else:
            puffer += zeile[i]
            i += 1
    if puffer.strip():
        teile.append(("text", puffer.strip()))
    return teile


def zeile_zerlegen(zeile):
    """Alte Schnittstelle: erstes Symbol und restlicher Text."""
    teile = segmente(zeile)
    symbol = next((w for a, w in teile if a == "symbol"), "")
    text = " ".join(w for a, w in teile if a == "text")
    return symbol, text


_emoji_zwischenspeicher = {}
_symbola_zeichen = None

# Zeichen, bei denen Symbola etwas anderes zeigt als erwartet - dort wird
# bewusst die Umrechnung aus der Farbschrift genommen.
SYMBOLA_AUSNAHMEN = {"\U0001F4E6"}   # Paket: Symbola zeichnet ein Geschenk


def _symbola_kennt(zeichen):
    """Prueft einmalig, welche Zeichen Symbola ueberhaupt hat."""
    global _symbola_zeichen
    if _symbola_zeichen is None:
        try:
            from fontTools.ttLib import TTFont
            _symbola_zeichen = set(TTFont(SYMBOLA_SCHRIFT,
                                          fontNumber=0).getBestCmap().keys())
        except Exception:
            _symbola_zeichen = set()
    if not _symbola_zeichen:
        return False
    return all(ord(c) in _symbola_zeichen
               for c in zeichen if c not in "\ufe0f\u200d")


def _symbola_zeichnen(zeichen, kante):
    """Zeichnet ein Symbol direkt aus der einfarbigen Schrift."""
    try:
        schrift = ImageFont.truetype(SYMBOLA_SCHRIFT, int(kante * 1.15))
    except OSError:
        return None
    # Auf Schwarz mit weisser Schrift zeichnen: getbbox() misst die Box der
    # Pixel ungleich Null - auf hellem Grund waere das die ganze Flaeche.
    flaeche = Image.new("L", (kante * 3, kante * 3), 0)
    try:
        ImageDraw.Draw(flaeche).text((kante // 2, kante // 2), zeichen,
                                     font=schrift, fill=255)
    except Exception:
        return None
    kasten = flaeche.getbbox()
    if not kasten:
        return None
    from PIL import ImageOps
    aus = ImageOps.invert(flaeche.crop(kasten))
    if aus.width < 4 or aus.height < 4:
        return None
    faktor = min(kante / aus.width, kante / aus.height)
    aus = aus.resize((max(1, int(aus.width * faktor)),
                      max(1, int(aus.height * faktor))), Image.LANCZOS)
    blatt = Image.new("L", (kante, kante), 255)
    blatt.paste(aus, ((kante - aus.width) // 2, (kante - aus.height) // 2))
    return blatt.point(lambda p: 255 if p >= 150 else 0)


def emoji_einfarbig(zeichen, kante):
    """
    Wandelt ein farbiges Emoji in eine einfarbige Strichzeichnung.

    Warum dieser Aufwand: Reines Schwellen zerlegt die Emojis, weil helle
    Flaechen wegfallen; eine reine Silhouette liefert schwarze Kloetze ohne
    Details. Hier kommt die Aussenkontur aus dem Alphakanal, die
    Binnenzeichnung aus den Farbkanten, und wirklich dunkle Partien bleiben
    gefuellt. Ergebnis sind lesbare Strichzeichnungen bis hinunter zu etwa
    8 mm Kantenlaenge.
    """
    schluessel = (zeichen, kante)
    if schluessel in _emoji_zwischenspeicher:
        return _emoji_zwischenspeicher[schluessel]

    # Erst die einfarbige Schrift - sie liefert klarere Striche.
    if zeichen not in SYMBOLA_AUSNAHMEN and _symbola_kennt(zeichen):
        gezeichnet = _symbola_zeichnen(zeichen, kante)
        if gezeichnet is not None:
            _emoji_zwischenspeicher[schluessel] = gezeichnet
            return gezeichnet

    try:
        schrift = ImageFont.truetype(EMOJI_SCHRIFT, 109)
    except OSError:
        return None

    roh = Image.new("RGBA", (180, 180), (255, 255, 255, 0))
    try:
        ImageDraw.Draw(roh).text((10, 10), zeichen, font=schrift, embedded_color=True)
    except Exception:
        return None
    kasten = roh.getbbox()
    if not kasten:
        return None
    roh = roh.crop(kasten)

    rand = 8
    gross = Image.new("RGBA", (roh.width + 2 * rand, roh.height + 2 * rand), (255, 255, 255, 0))
    gross.paste(roh, (rand, rand))
    arbeits = max(kante * 2, 180)
    gross = gross.resize((arbeits, arbeits), Image.LANCZOS)

    alpha = gross.split()[3]
    auf_weiss = Image.new("RGB", gross.size, (255, 255, 255))
    auf_weiss.paste(gross, mask=alpha)
    grau = auf_weiss.convert("L")

    flaeche = alpha.point(lambda p: 255 if p >= 110 else 0)
    kanten = grau.filter(ImageFilter.FIND_EDGES).point(lambda p: 255 if p > 42 else 0)
    # FIND_EDGES erzeugt am aeussersten Bildrand immer eine Linie - die weg.
    ImageDraw.Draw(kanten).rectangle([0, 0, kanten.width - 1, kanten.height - 1],
                                    outline=0, width=3)
    dunkel = grau.point(lambda p: 255 if p < 95 else 0)

    out = Image.new("L", gross.size, 255)
    out.paste(0, mask=flaeche.filter(ImageFilter.MaxFilter(3)))
    out.paste(255, mask=flaeche.filter(ImageFilter.MinFilter(5)))
    out.paste(0, mask=kanten.convert("1"))
    out.paste(0, mask=dunkel.convert("1"))

    out = out.resize((kante, kante), Image.LANCZOS).point(lambda p: 255 if p >= 150 else 0)
    _emoji_zwischenspeicher[schluessel] = out
    return out


def schrift_passend(text, breite, hoehe, pfad=SCHRIFT, max_pt=200):
    """Groesste Schrift, mit der der Text in das Feld passt."""
    klein, gross = 6, max_pt
    beste = ImageFont.truetype(pfad, klein)
    while klein <= gross:
        mitte = (klein + gross) // 2
        f = ImageFont.truetype(pfad, mitte)
        kasten = f.getbbox(text)
        if (kasten[2] - kasten[0]) <= breite and (kasten[3] - kasten[1]) <= hoehe:
            beste = f
            klein = mitte + 1
        else:
            gross = mitte - 1
    return beste


def schrift_mit_umbruch(teile, innen_b, innen_h, max_pt=220):
    """
    Groesste Schrift, bei der der Inhalt UMGEBROCHEN in das Feld passt.

    Die einfache Variante misst den Text als eine Zeile und begrenzt damit die
    Groesse an der Feldbreite. Auf einem grossen Feld sieht das verloren aus:
    "Werkstatt Regal B" koennte zweizeilig doppelt so gross stehen. Deshalb
    wird hier fuer jede Kandidatengroesse der Umbruch mitgerechnet.
    """
    if not teile:
        return ImageFont.truetype(SCHRIFT, 12)
    klein, gross = 6, max_pt
    beste = ImageFont.truetype(SCHRIFT, klein)
    while klein <= gross:
        mitte = (klein + gross) // 2
        f = ImageFont.truetype(SCHRIFT, mitte)
        abstand = max(3, mitte // 3)
        kante = int(mitte * 1.5)
        zeilen = _umbrechen(teile, f, kante, abstand, innen_b)
        masse = [_segment_masse(z, f, kante, abstand) for z in zeilen]
        passt_breit = all(b <= innen_b for b, _ in masse)
        hoehe = sum(h for _, h in masse) + abstand * (len(zeilen) - 1)
        if passt_breit and hoehe <= innen_h:
            beste = f
            klein = mitte + 1
        else:
            gross = mitte - 1
    return beste


MIN_FELD_B_MM = 18.0     # darunter passt kein lesbarer Text mehr
MIN_FELD_H_MM = 9.0


def moegliche_raster(bogen_b_mm, bogen_h_mm, kanal_mm=3.0, rand_mm=3.0):
    """
    Aufteilungen, die auf diesem Etikett noch sinnvolle Felder ergeben.

    Auf einem 50x30-Etikett ist 3x10 Unsinn - die Felder waeren 14x2 mm. Die
    Liste wird deshalb nicht fest vorgegeben, sondern fuer jede Etikettgroesse
    neu gefiltert.
    """
    nutz_b = bogen_b_mm - 2 * rand_mm
    nutz_h = bogen_h_mm - 2 * rand_mm
    passend = []
    for spalten, zeilen in RASTER:
        feld_b = (nutz_b - kanal_mm * (spalten - 1)) / spalten
        feld_h = (nutz_h - kanal_mm * (zeilen - 1)) / zeilen
        if feld_b >= MIN_FELD_B_MM and feld_h >= MIN_FELD_H_MM:
            passend.append((spalten, zeilen))
    return passend or [(1, 1)]


def raster_waehlen(anzahl, vorgabe=None, bogen_b_mm=None, bogen_h_mm=None):
    if vorgabe:
        sp, ze = vorgabe.lower().split("x")
        return int(sp), int(ze)
    liste = (moegliche_raster(bogen_b_mm, bogen_h_mm)
             if bogen_b_mm and bogen_h_mm else RASTER)
    for spalten, zeilen in liste:
        if spalten * zeilen >= anzahl:
            return spalten, zeilen
    return liste[-1]


def _segment_masse(teile, schrift, symbol_kante, abstand):
    """Breite und Hoehe einer Segmentfolge, wenn sie in einer Zeile stuende."""
    breite = 0
    hoehe = 0
    for art, wert in teile:
        if art == "symbol":
            breite += symbol_kante
            hoehe = max(hoehe, symbol_kante)
        else:
            kasten = schrift.getbbox(wert)
            breite += kasten[2] - kasten[0]
            hoehe = max(hoehe, kasten[3] - kasten[1])
    breite += abstand * max(0, len(teile) - 1)
    return breite, hoehe


def _umbrechen(teile, schrift, symbol_kante, abstand, max_breite):
    """
    Bricht die Segmente in Zeilen um.

    Wortweise, damit lange Beschriftungen nicht mitten im Wort reissen.
    """
    woerter = []
    for art, wert in teile:
        if art == "symbol":
            woerter.append(("symbol", wert))
        else:
            for w in wert.split():
                woerter.append(("text", w))

    zeilen = []
    aktuell = []
    for stueck in woerter:
        versuch = aktuell + [stueck]
        breite, _ = _segment_masse(versuch, schrift, symbol_kante, abstand)
        if breite <= max_breite or not aktuell:
            aktuell = versuch
        else:
            zeilen.append(aktuell)
            aktuell = [stueck]
    if aktuell:
        zeilen.append(aktuell)
    return zeilen


def etikett_zeichnen(feld_b, feld_h, teile, rahmen, feste_schrift=None):
    """
    Zeichnet ein Etikett. Inhalt waagerecht UND senkrecht mittig.

    Symbole stehen an ihrer Stelle im Text, nicht zwangsweise vorn - so laesst
    sich "Kaffee ☕ nachfuellen" genauso setzen wie "☕ Kaffee".
    """
    bild = Image.new("L", (feld_b, feld_h), 255)
    d = ImageDraw.Draw(bild)
    polster = max(3, feld_h // 12)

    if rahmen:
        d.rectangle([1, 1, feld_b - 2, feld_h - 2], outline=0, width=2)
        polster += 4

    if not teile:
        return bild

    innen_b = feld_b - 2 * polster
    innen_h = feld_h - 2 * polster
    if innen_b < 12 or innen_h < 10:
        return bild

    schrift = feste_schrift or schrift_mit_umbruch(teile, innen_b, innen_h)
    abstand = max(3, schrift.size // 3)
    symbol_kante = int(schrift.size * 1.5)

    zeilen = _umbrechen(teile, schrift, symbol_kante, abstand, innen_b)

    # Passt es in der Hoehe nicht, Schrift verkleinern, bis es passt.
    while len(zeilen) > 1 and schrift.size > 7:
        zeilen_h = [_segment_masse(z, schrift, symbol_kante, abstand)[1] for z in zeilen]
        gesamt = sum(zeilen_h) + abstand * (len(zeilen) - 1)
        if gesamt <= innen_h:
            break
        schrift = ImageFont.truetype(SCHRIFT, schrift.size - 1)
        abstand = max(3, schrift.size // 3)
        symbol_kante = int(schrift.size * 1.5)
        zeilen = _umbrechen(teile, schrift, symbol_kante, abstand, innen_b)

    masse = [_segment_masse(z, schrift, symbol_kante, abstand) for z in zeilen]
    gesamt_h = sum(h for _, h in masse) + abstand * (len(zeilen) - 1)

    y = (feld_h - gesamt_h) // 2          # senkrecht mittig
    for stuecke, (zb, zh) in zip(zeilen, masse):
        x = (feld_b - zb) // 2            # waagerecht mittig
        for art, wert in stuecke:
            if art == "symbol":
                sym = emoji_einfarbig(wert, symbol_kante)
                if sym:
                    bild.paste(sym, (x, y + (zh - symbol_kante) // 2))
                x += symbol_kante + abstand
            else:
                kasten = schrift.getbbox(wert)
                d.text((x - kasten[0], y + (zh - (kasten[3] - kasten[1])) // 2 - kasten[1]),
                       wert, font=schrift, fill=0)
                x += (kasten[2] - kasten[0]) + abstand
        y += zh + abstand
    return bild


def bogen_bauen(eintraege, vorgabe=None, rahmen=False, schnittlinien=True,
                kanal_mm=3.0, schnittart="marken",
                breite_mm=None, hoehe_mm=None):
    """
    Setzt die Etiketten auf den Bogen.

    Zwischen den Feldern liegt ein weisser Schnittkanal, die gestrichelte Linie
    genau in seiner Mitte. Grund: Mit der Schere trifft niemand die Linie auf
    den Zehntelmillimeter. Liegen die Felder direkt aneinander, schneidet man
    in den Nachbarn und hat schiefe Raender. Mit Kanal darf man daneben liegen.
    """
    breite_mm = breite_mm or BOGEN_B_MM
    hoehe_mm = hoehe_mm or BOGEN_H_MM
    bogen_b, bogen_h = mm(breite_mm), mm(hoehe_mm)
    # Auf kleinen Etiketten waeren 3 mm Rand und Kanal die halbe Flaeche.
    rand_mm_real = min(RAND_MM, breite_mm * 0.04, hoehe_mm * 0.04)
    kanal_mm = min(kanal_mm, breite_mm * 0.05, hoehe_mm * 0.05)
    rand = mm(rand_mm_real)
    kanal = mm(kanal_mm) if schnittlinien else 0
    bogen = Image.new("L", (bogen_b, bogen_h), 255)
    d = ImageDraw.Draw(bogen)

    # Eintraege duerfen Segmentlisten oder (symbol, text)-Paare sein
    normiert = []
    for e in eintraege:
        if isinstance(e, str):
            normiert.append(segmente(e))
        elif e and isinstance(e[0], tuple):
            normiert.append(list(e))
        else:
            symbol, text = e
            teile = []
            if symbol:
                teile.append(("symbol", symbol))
            if text:
                teile.append(("text", text))
            normiert.append(teile)

    spalten, zeilen = raster_waehlen(len(normiert), vorgabe, breite_mm, hoehe_mm)
    nutz_b = bogen_b - 2 * rand
    nutz_h = bogen_h - 2 * rand
    feld_b = (nutz_b - kanal * (spalten - 1)) // spalten
    feld_h = (nutz_h - kanal * (zeilen - 1)) // zeilen

    # Einheitliche Schriftgroesse: die groesste, mit der noch jeder Text passt.
    polster = max(3, feld_h // 12) + (4 if rahmen else 0)
    innen_b = feld_b - 2 * polster
    innen_h = feld_h - 2 * polster
    kandidaten = []
    for teile in normiert[:spalten * zeilen]:
        if teile and innen_b > 12:
            kandidaten.append(schrift_mit_umbruch(teile, innen_b, innen_h))
    feste = min(kandidaten, key=lambda ff: ff.size) if kandidaten else None
    if feste:
        sys.stderr.write(f"einheitliche Schriftgroesse: {feste.size} pt\n")

    for i, teile in enumerate(normiert[:spalten * zeilen]):
        sp = i % spalten
        ze = i // spalten
        feld = etikett_zeichnen(feld_b, feld_h, teile, rahmen, feste)
        bogen.paste(feld, (rand + sp * (feld_b + kanal),
                           rand + ze * (feld_h + kanal)))

    unten = rand + zeilen * feld_h + (zeilen - 1) * kanal
    rechts = rand + spalten * feld_b + (spalten - 1) * kanal

    if schnittlinien and kanal > 0 and schnittart == "linien":
        # Durchgehend gestrichelt: gut sichtbar, hinterlaesst aber auf beiden
        # Seiten Strichreste. Nur noch auf ausdruecklichen Wunsch.
        strich, luecke = 9, 9
        for sp in range(1, spalten):
            x = rand + sp * feld_b + (sp - 1) * kanal + kanal // 2
            for y in range(rand, unten, strich + luecke):
                d.line([x, y, x, min(y + strich, unten)], fill=0, width=1)
        for ze in range(1, zeilen):
            y = rand + ze * feld_h + (ze - 1) * kanal + kanal // 2
            for x in range(rand, rechts, strich + luecke):
                d.line([x, y, min(x + strich, rechts), y], fill=0, width=1)

    elif schnittlinien and kanal > 0 and schnittart == "marken":
        # Schnittmarken wie in der Druckvorstufe: nur kurze Striche im
        # Randstreifen, nichts zwischen den Etiketten. Schere an zwei
        # gegenueberliegende Marken anlegen, einmal durchschneiden - auf dem
        # Etikett bleibt nichts zurueck.
        laenge = max(4, mm(2.2))
        dicke = max(1, mm(0.3))
        for sp in range(1, spalten):
            x = rand + sp * feld_b + (sp - 1) * kanal + kanal // 2
            d.line([x, max(0, rand - laenge), x, rand - mm(0.6)], fill=0, width=dicke)
            d.line([x, unten + mm(0.6), x, min(bogen_h - 1, unten + laenge)],
                   fill=0, width=dicke)
        for ze in range(1, zeilen):
            y = rand + ze * feld_h + (ze - 1) * kanal + kanal // 2
            d.line([max(0, rand - laenge), y, rand - mm(0.6), y], fill=0, width=dicke)
            d.line([rechts + mm(0.6), y, min(bogen_b - 1, rechts + laenge), y],
                   fill=0, width=dicke)

        # Kreuze an den Kreuzungspunkten der Schnittlinien.
        # Ohne sie hat man auf 150 mm Schnittlaenge nur zwei Anhaltspunkte -
        # Anfang und Ende - und verlaeuft sich mit der Schere. Die Kreuze
        # liegen dort, wo sich senkrechter und waagerechter Kanal treffen,
        # also ringsum im Weissraum, und ragen auf kein Etikett.
        arm = max(2, int(kanal * 0.45))
        for sp in range(1, spalten):
            x = rand + sp * feld_b + (sp - 1) * kanal + kanal // 2
            for ze in range(1, zeilen):
                y = rand + ze * feld_h + (ze - 1) * kanal + kanal // 2
                d.line([x - arm, y, x + arm, y], fill=0, width=dicke)
                d.line([x, y - arm, x, y + arm], fill=0, width=dicke)

        # Bei nur einer Spalte gibt es keine Kreuzungen - dann kurze Striche
        # in der Bogenmitte, damit die waagerechten Schnitte trotzdem eine
        # Orientierung in der Mitte haben.
        if spalten == 1 and zeilen > 1:
            x = bogen_b // 2
            for ze in range(1, zeilen):
                y = rand + ze * feld_h + (ze - 1) * kanal + kanal // 2
                d.line([x - arm, y, x + arm, y], fill=0, width=dicke)

    return bogen, (spalten, zeilen, feld_b, feld_h)


def main():
    p = argparse.ArgumentParser(description="Etikettenbogen fuer den PL50E bauen")
    p.add_argument("--aus", default="bogen.pdf", help="Ausgabedatei (.pdf oder .png)")
    p.add_argument("--raster", help="z.B. 2x6 - sonst automatisch nach Anzahl")
    p.add_argument("--rahmen", action="store_true", help="Kasten um jedes Etikett")
    p.add_argument("--breite", type=float, default=None, help="Etikettbreite in mm")
    p.add_argument("--hoehe", type=float, default=None, help="Etiketthoehe in mm")
    p.add_argument("--ohne-schnittlinien", action="store_true")
    p.add_argument("--schnitt", default="marken",
                   choices=["marken", "linien", "keine"],
                   help="marken = kurze Striche am Rand (Standard), "
                        "linien = durchgehend gestrichelt, keine = nichts")
    p.add_argument("zeilen", nargs="*", help="Etiketttexte; sonst von der Standardeingabe")
    a = p.parse_args()

    roh = a.zeilen if a.zeilen else [z for z in sys.stdin.read().splitlines()]
    eintraege = [segmente(z) for z in roh if z.strip()]
    if not eintraege:
        sys.exit("Keine Zeilen erhalten.")

    bogen, (sp, ze, fb, fh) = bogen_bauen(
        eintraege, a.raster, a.rahmen,
        not a.ohne_schnittlinien and a.schnitt != "keine",
        schnittart=a.schnitt, breite_mm=a.breite, hoehe_mm=a.hoehe
    )
    if a.aus.lower().endswith(".pdf"):
        bogen.convert("L").save(a.aus, "PDF", resolution=DPI)
    else:
        bogen.save(a.aus)

    print(f"{len(eintraege)} Etiketten, Raster {sp}x{ze}, "
          f"Feld {fb/DPI*25.4:.0f}x{fh/DPI*25.4:.0f} mm -> {a.aus}")


if __name__ == "__main__":
    main()
