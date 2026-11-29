#!/usr/bin/env python3
"""
Erkennt auf einer Seite ein Versandetikett und sagt, wie es zurechtzuschneiden
und zu drehen ist.

Warum die allgemeine Etikettsuche hier nicht reicht: Versandlabel-PDFs sind
A4-Seiten mit zwei Haelften - die Marke und darunter der Einlieferungsbeleg,
getrennt von einer Schnittlinie. Beide sind voller Text, beide tragen einen
2D-Code, und die Marke liegt oft um 90 Grad gedreht auf der Seite. Nach
Flaeche und Seitenverhaeltnis ist da nichts zu entscheiden: Es gewinnt
zuverlaessig die ganze Seite, und gedruckt wird eine unlesbare Briefmarke.

Entschieden wird deshalb an dem, was eine Versandmarke ausmacht und sonst
nichts auf dem Blatt hat: dem langen Strichcode. Der wird nicht geschaetzt,
sondern DEKODIERT (zbar). Was sich nicht als Code128, Interleaved 2/5 oder
Code39 mit genug Zeichen lesen laesst, ist fuer diese Datei kein Versandlabel -
dann passiert gar nichts und der normale Weg bleibt, wie er war. Lieber nicht
erkennen als falsch zuschneiden.

Aus den dekodierten Codes folgt alles Weitere:
  * dass es ueberhaupt eine Marke ist  (Code lesbar, lang genug)
  * wie gedreht werden muss            (Balken stehen quer zur Leserichtung)
  * wo oben ist                        (die Strichcodes sitzen unten)
  * wo die Marke aufhoert              (vom Code aus wachsen, bis breite
                                        Weissflaeche kommt - die Schnittlinie)
"""
from PIL import Image

# Strichcodearten, die auf Versandmarken vorkommen. QR und DataMatrix zaehlen
# NICHT als Beleg - die stehen auch auf dem Beleg und auf Kassenzetteln.
STRICHARTEN = ("CODE128", "I25", "ITF", "CODE39", "CODE93")
MIN_ZEICHEN = 8             # kuerzere Codes sind keine Sendungsnummern
GRENZE_WEISS_MM = 7.0       # so viel Weiss trennt Marke und Beleg
RAND_MM = 1.5               # Sicherheitsrand um die gefundene Marke
# Kopf-/Fusszeilen des iPhones (Link, Datum, "Seite 3 von 4"): Das iPhone
# verkleinert die A4-Seite auf 4x6 Zoll, dann trennen sie nur gut 1 mm von der
# Marke - die 7 mm oben greifen nicht. Abgeschnitten wird nur ein schmaler
# Streifen ohne Strichcode ganz am Seitenrand.
KOPFZEILE_LUECKE_MM = 1.0
KOPFZEILE_ANTEIL = 0.10     # hoechstens so viel der Marke wird abgeschnitten
KOPFZEILE_RANDZONE = 0.15   # Streifen muss in diesem aeusseren Seitenanteil liegen


def _dekodieren(bild):
    """Alle lesbaren Strichcodes der Seite, oder None wenn zbar fehlt."""
    try:
        from pyzbar.pyzbar import decode
    except Exception:
        return None
    klein = bild
    # zbar arbeitet auf Graustufen am schnellsten; sehr grosse Seiten werden
    # verkleinert, das aendert an der Lesbarkeit der Balken nichts.
    if klein.width > 2000:
        faktor = 2000.0 / klein.width
        klein = klein.resize((int(klein.width * faktor),
                              int(klein.height * faktor)), Image.LANCZOS)
    else:
        faktor = 1.0
    gefunden = []
    for treffer in decode(klein.convert("L")):
        art = treffer.type.upper()
        text = treffer.data.decode("ascii", "replace")
        r = treffer.rect
        gefunden.append({
            "art": art,
            "text": text,
            "kasten": (int(r.left / faktor), int(r.top / faktor),
                       int((r.left + r.width) / faktor),
                       int((r.top + r.height) / faktor)),
        })
    return gefunden


def _strichcodes(codes):
    return [c for c in codes
            if c["art"] in STRICHARTEN and len(c["text"]) >= MIN_ZEICHEN]


def _profil(bild, schwelle=245):
    """Je Zeile und je Spalte: enthaelt sie ueberhaupt Inhalt?"""
    grau = bild.convert("L")
    b, h = grau.size
    px = grau.load()
    zeilen = [False] * h
    spalten = [False] * b
    for y in range(h):
        for x in range(b):
            if px[x, y] < schwelle:
                zeilen[y] = True
                spalten[x] = True
    return zeilen, spalten


def _wachsen(belegt, von, bis, grenze):
    """
    Von einem Bereich aus nach beiden Seiten wachsen.

    Gewachsen wird ueber kleine Luecken hinweg; erst eine Weissflaeche von
    'grenze' Punkten beendet den Bereich. Genau die trennt Marke und Beleg.
    """
    n = len(belegt)
    a = von
    while a > 0:
        luecke = 0
        i = a - 1
        while i >= 0 and not belegt[i]:
            luecke += 1
            i -= 1
        if luecke > grenze or i < 0:
            a = max(0, a - min(luecke, grenze))
            break
        a = i
    e = bis
    while e < n:
        luecke = 0
        i = e
        while i < n and not belegt[i]:
            luecke += 1
            i += 1
        if luecke > grenze or i >= n:
            e = min(n, e + min(luecke, grenze))
            break
        e = i + 1
    return a, e


def _kappen(belegt, von, bis, innen, luecke, aussen_ab):
    """
    Schneidet am Ende 'bis' Streifen ab, die durch mindestens 'luecke' Weiss
    abgetrennt sind, zusammen hoechstens KOPFZEILE_ANTEIL der Marke ausmachen
    und ganz ab 'aussen_ab' liegen. 'innen' ist die Strichcodekante, die nie
    ueberschritten wird. Arbeitet in einer Richtung, Indizes aufsteigend.
    """
    grenze = bis
    i = bis - 1
    while i > innen and not belegt[i]:      # Weiss hinter dem letzten Inhalt zaehlt nicht mit
        i -= 1
    bis = i + 1
    while i > innen:
        if belegt[i]:
            i -= 1
            continue
        ende = i
        while i > innen and not belegt[i]:
            i -= 1
        if ende - i >= luecke:
            if bis - (ende + 1) > KOPFZEILE_ANTEIL * (bis - von) or ende + 1 < aussen_ab:
                break
            grenze = i + 1
    return grenze


def _kopfzeilen_kappen(bild, kasten, striche, luecke):
    l, o, r, u = kasten
    zeilen, spalten = _profil(bild.crop(kasten))
    co = min(c["kasten"][1] for c in striche) - o
    cu = max(c["kasten"][3] for c in striche) - o
    cl = min(c["kasten"][0] for c in striche) - l
    cr = max(c["kasten"][2] for c in striche) - l
    hoehe, breite = u - o, r - l
    zone_h, zone_b = KOPFZEILE_RANDZONE * bild.height, KOPFZEILE_RANDZONE * bild.width
    # Unten/rechts direkt, oben/links ueber die gespiegelte Liste.
    neu_u = _kappen(zeilen, 0, hoehe, cu, luecke, bild.height - zone_h - o)
    neu_o = hoehe - _kappen(zeilen[::-1], 0, hoehe, hoehe - co, luecke, hoehe - (zone_h - o))
    neu_r = _kappen(spalten, 0, breite, cr, luecke, bild.width - zone_b - l)
    neu_l = breite - _kappen(spalten[::-1], 0, breite, breite - cl, luecke, breite - (zone_b - l))
    return l + neu_l, o + neu_o, l + neu_r, o + neu_u


def erkennen(bild, dpi):
    """
    Sucht die Versandmarke.

    Rueckgabe: dict mit 'kasten' (l, o, r, u), 'drehung' (0/90/180/270, im
    Uhrzeigersinn anzuwenden) und 'codes', oder None - dann ist es kein
    Versandlabel oder zbar fehlt, und der Aufrufer macht weiter wie bisher.
    """
    codes = _dekodieren(bild)
    if codes is None:
        return None
    striche = _strichcodes(codes)
    if not striche:
        return None

    l = min(c["kasten"][0] for c in striche)
    o = min(c["kasten"][1] for c in striche)
    r = max(c["kasten"][2] for c in striche)
    u = max(c["kasten"][3] for c in striche)

    grenze = int(GRENZE_WEISS_MM / 25.4 * dpi)
    zeilen, spalten = _profil(bild)
    o, u = _wachsen(zeilen, o, u, grenze)
    l, r = _wachsen(spalten, l, r, grenze)
    l, o, r, u = _kopfzeilen_kappen(bild, (l, o, r, u), striche, int(KOPFZEILE_LUECKE_MM / 25.4 * dpi))

    rand = int(RAND_MM / 25.4 * dpi)
    l = max(0, l - rand)
    o = max(0, o - rand)
    r = min(bild.width, r + rand)
    u = min(bild.height, u + rand)

    # Drehung: Die Balken stehen quer zur Leserichtung, also ist ein Strichcode
    # in der richtigen Lage breiter als hoch. Und auf einer Versandmarke sitzt
    # er in der unteren Haelfte - damit ist auch geklaert, wo oben ist.
    breite, hoehe = r - l, u - o
    bester, beste_note = 0, None
    for drehung in (0, 90, 180, 270):
        note = 0.0
        for c in striche:
            cl, co, cr, cu = c["kasten"]
            mx, my = (cl + cr) / 2.0 - l, (co + cu) / 2.0 - o
            cb, ch = cr - cl, cu - co
            if drehung in (90, 270):
                cb, ch = ch, cb
            if cb <= ch:
                continue                      # Balken stuenden laengs - falsch
            note += 1.0
            if drehung == 0:
                y = my / max(1, hoehe)
            elif drehung == 90:
                y = mx / max(1, breite)
            elif drehung == 180:
                y = 1.0 - my / max(1, hoehe)
            else:
                y = 1.0 - mx / max(1, breite)
            note += y                          # je weiter unten, desto besser
        if beste_note is None or note > beste_note:
            bester, beste_note = drehung, note

    return {"kasten": (l, o, r, u), "drehung": bester,
            "codes": [(c["art"], c["text"]) for c in striche]}
