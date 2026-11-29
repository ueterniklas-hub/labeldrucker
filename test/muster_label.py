#!/usr/bin/env python3
"""
Erzeugt ein MUSTER-Versandlabel als A4-PDF zum Testen der Druckstrecke.

Kein echtes Versandlabel: kein Logo, keine gueltige Sendungsnummer, deutlich
als Muster gekennzeichnet. Was hier zaehlt und deshalb massgetreu ist:

  - A4-Seite, Labelfeld exakt 100 x 150 mm, oben links mit 10 mm Rand
  - echter Code128 mit realistischer Modulbreite (0,5 mm)
  - 2D-Code in der ueblichen Groesse
  - Schriftgroessen wie auf einem Paketaufkleber

Damit laesst sich pruefen, was wirklich interessiert: ueberlebt der Barcode
die Skalierung von A4 auf 100 x 150 mm bei 203 dpi?

Aufruf:  muster_label.py [ausgabe.pdf] [dpi]
"""
import io
import sys

import barcode
import qrcode
from barcode.writer import ImageWriter
from PIL import Image, ImageDraw, ImageFont

DPI = int(sys.argv[2]) if len(sys.argv) > 2 else 300
ZIEL = sys.argv[1] if len(sys.argv) > 1 else "muster_label.pdf"

SCHRIFT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
SCHRIFT_FETT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
SCHRIFT_SCHMAL = "/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed.ttf"


def mm(wert):
    return int(round(wert / 25.4 * DPI))


def font(pfad, groesse_mm):
    return ImageFont.truetype(pfad, mm(groesse_mm))


def code128(text, breite_mm, hoehe_mm):
    """Echter Code128 mit definierter Modulbreite - darauf kommt es beim Test an."""
    puffer = io.BytesIO()
    barcode.get(
        "code128",
        text,
        writer=ImageWriter(),
    ).write(
        puffer,
        options={
            "module_width": 0.5,     # mm je schmalem Strich, wie auf Paketaufklebern
            "module_height": hoehe_mm,
            "quiet_zone": 2.0,
            "font_size": 0,          # Klartext setzen wir selbst
            "text_distance": 0,
            "dpi": DPI,
            "write_text": False,
        },
    )
    puffer.seek(0)
    bild = Image.open(puffer).convert("L")
    faktor = mm(breite_mm) / bild.width
    return bild.resize((mm(breite_mm), max(1, int(bild.height * faktor))), Image.LANCZOS)


def zweid_code(text, kante_mm):
    qr = qrcode.QRCode(version=None, error_correction=qrcode.constants.ERROR_CORRECT_M,
                       box_size=10, border=1)
    qr.add_data(text)
    qr.make(fit=True)
    bild = qr.make_image(fill_color="black", back_color="white").convert("L")
    return bild.resize((mm(kante_mm), mm(kante_mm)), Image.NEAREST)


# --- Seite und Labelfeld -------------------------------------------------
seite = Image.new("L", (mm(210), mm(297)), 255)
d = ImageDraw.Draw(seite)

LX, LY = mm(10), mm(10)          # Labelfeld oben links, 10 mm Rand
LB, LH = mm(100), mm(150)

d.rectangle([LX, LY, LX + LB, LY + LH], outline=0, width=max(1, mm(0.4)))

f_klein = font(SCHRIFT_SCHMAL, 2.2)
f_normal = font(SCHRIFT, 3.0)
f_gross = font(SCHRIFT_FETT, 4.2)
f_riesig = font(SCHRIFT_FETT, 7.0)
f_mono = font(SCHRIFT, 2.6)

y = LY + mm(4)

# Produktzeile und Frankierfeld
d.text((LX + mm(4), y), "PAKET NATIONAL", font=f_gross, fill=0)
d.rectangle([LX + LB - mm(30), y - mm(1), LX + LB - mm(4), y + mm(12)],
            outline=0, width=max(1, mm(0.3)))
d.text((LX + LB - mm(28), y + mm(1)), "ENTGELT", font=f_klein, fill=0)
d.text((LX + LB - mm(28), y + mm(4)), "BEZAHLT", font=f_klein, fill=0)
d.text((LX + LB - mm(28), y + mm(8)), "MUSTER", font=f_klein, fill=0)

y += mm(15)
d.line([LX + mm(4), y, LX + LB - mm(4), y], fill=0, width=max(1, mm(0.3)))

# Absender, einzeilig und klein - wie auf dem Original
y += mm(2)
d.text((LX + mm(4), y), "Absender: Max Mustermann, Musterweg 3, 12345 Musterstadt",
       font=f_klein, fill=0)

# Empfaengerblock
y += mm(8)
d.text((LX + mm(4), y), "Empfaenger", font=f_klein, fill=0)
y += mm(4)
for zeile in ["Maxi Musterfrau", "Beispielstrasse 12a", "10115 Berlin"]:
    d.text((LX + mm(4), y), zeile, font=f_gross, fill=0)
    y += mm(6)

# Leitcode-Bereich: grosse Ziffern plus Barcode
y += mm(4)
d.line([LX + mm(4), y, LX + LB - mm(4), y], fill=0, width=max(1, mm(0.3)))
y += mm(3)
d.text((LX + mm(4), y), "10115", font=f_riesig, fill=0)
d.text((LX + mm(30), y + mm(2)), "DE  BERLIN", font=f_normal, fill=0)

y += mm(12)
leit = code128("101150121234", 88, 12)
seite.paste(leit, (LX + mm(6), y))
y += leit.height + mm(1)
d.text((LX + mm(6), y), "Leitcode  10115 012 12 34", font=f_mono, fill=0)

# Sendungsnummer
y += mm(8)
sendung = "00340434161234567890"
sn = code128(sendung, 88, 16)
seite.paste(sn, (LX + mm(6), y))
y += sn.height + mm(1)
lesbar = f"{sendung[0:2]} {sendung[2:8]} {sendung[8:14]} {sendung[14:]}"
d.text((LX + mm(6), y), lesbar, font=f_mono, fill=0)

# 2D-Code unten links, Hinweisblock daneben
y += mm(7)
qr = zweid_code(f"MUSTER|{sendung}|10115|DE", 24)
seite.paste(qr, (LX + mm(6), y))
d.text((LX + mm(34), y + mm(2)), "Sendungsverfolgung", font=f_klein, fill=0)
d.text((LX + mm(34), y + mm(6)), lesbar, font=f_mono, fill=0)
d.text((LX + mm(34), y + mm(12)), "MUSTER - KEIN GUELTIGES", font=f_normal, fill=0)
d.text((LX + mm(34), y + mm(17)), "VERSANDLABEL", font=f_normal, fill=0)

# Kennzeichnung ausserhalb des Labelfeldes, damit sie beim Zuschnitt
# nicht mitgedruckt wird und den Test nicht verfaelscht.
d.text((LX, LY + LH + mm(6)),
       "Testvorlage zur Pruefung der Druckstrecke - keine Beförderungsleistung, "
       "keine gueltige Sendungsnummer.", font=f_normal, fill=0)

seite.save(ZIEL, "PDF", resolution=DPI)
print(f"{ZIEL} erzeugt: A4 bei {DPI} dpi, Labelfeld 100x150 mm")
