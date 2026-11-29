"""
Baut das App-Symbol der Oberflaeche in allen gebrauchten Groessen.

Gezeichnet wird bei vierfacher Groesse und dann verkleinert - das ergibt
weiche Kanten ohne Kantenglaettung von Hand. Motiv: ein leicht gedrehtes
Etikett mit Strichcode auf dunklem Grund, damit es auf dem iPhone-Home-
Bildschirm zwischen den anderen Symbolen nicht untergeht.

Aufruf im Ordner web/:   python3 ../test/icon_bauen.py
"""
from PIL import Image, ImageDraw

def icon(groesse):
    # Bei vierfacher Groesse zeichnen, dann verkleinern - ergibt weiche Kanten
    S = groesse * 4
    img = Image.new("RGB", (S, S), (0, 0, 0))
    d = ImageDraw.Draw(img)

    oben, unten = (32, 38, 52), (17, 20, 27)
    for y in range(S):
        t = y / S
        d.line([(0, y), (S, y)],
               fill=tuple(int(oben[i] + (unten[i] - oben[i]) * t) for i in range(3)))

    lb, lh = int(S * 0.60), int(S * 0.72)
    etikett = Image.new("RGBA", (lb, lh), (0, 0, 0, 0))
    e = ImageDraw.Draw(etikett)
    e.rounded_rectangle([0, 0, lb - 1, lh - 1], radius=int(S * 0.045),
                        fill=(248, 250, 253, 255))

    x0, x1 = int(lb * 0.14), int(lb * 0.86)
    y = int(lh * 0.14)
    for breite, dicke in ((0.72, 0.055), (0.52, 0.038), (0.62, 0.038)):
        h = int(lh * dicke)
        e.rounded_rectangle([x0, y, x0 + int((x1 - x0) * breite), y + h],
                            radius=h // 2, fill=(38, 44, 58, 255))
        y += h + int(lh * 0.035)

    y += int(lh * 0.02)
    e.line([x0, y, x1, y], fill=(205, 212, 224, 255), width=max(2, S // 200))

    y += int(lh * 0.06)
    bh = int(lh * 0.30)
    x = x0
    muster = [3, 1, 2, 1, 1, 4, 1, 2, 3, 1, 1, 2, 4, 1, 2, 1, 3, 1, 1, 2]
    einheit = max(2, (x1 - x0) // sum(m + 1 for m in muster))
    for i, m in enumerate(muster):
        w = m * einheit
        if x + w > x1:
            break
        if i % 2 == 0:
            e.rectangle([x, y, x + w, y + bh], fill=(24, 28, 38, 255))
        x += w + einheit

    etikett = etikett.rotate(-7, expand=True, resample=Image.BICUBIC)
    img.paste(etikett, ((S - etikett.width) // 2, (S - etikett.height) // 2), etikett)

    rr = int(S * 0.055)
    cx, cy = int(S * 0.79), int(S * 0.21)
    d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=(74, 158, 255))

    return img.resize((groesse, groesse), Image.LANCZOS)

for g in (180, 512, 64, 32):
    icon(g).save(f"icon{g}.png")
print("Icons gebaut: 180, 512, 64, 32")
