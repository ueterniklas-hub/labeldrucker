# CUPS-Druckserver fuer den Etikettendrucker PL50E (USB, Druckerklasse 07/01/02,
# Sprache TSPL - durch Rohtest bestaetigt).
FROM debian:bookworm-slim

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
      cups \
      cups-client \
      cups-filters \
      cups-ipp-utils \
      libusb-1.0-0 \
      ghostscript \
      poppler-utils \
      python3 \
      python3-pil \
      fonts-noto-color-emoji \
      fonts-symbola \
      fonts-dejavu-core \
      python3-fonttools \
      libzbar0 \
      python3-pip \
      avahi-daemon \
      avahi-utils \
      libnss-mdns \
      dbus \
      procps \
      iproute2 \
      ca-certificates \
 && rm -rf /var/lib/apt/lists/*

# zbar liest die Strichcodes auf Versandmarken. Daran - und nur daran -
# entscheidet der Filter, ob eine Seite eine Marke ist. Schlaegt die
# Installation fehl, faellt die Erkennung sauber aus und alles andere bleibt,
# wie es war; deshalb bricht der Bau hier nicht ab.
RUN pip3 install --no-cache-dir --break-system-packages pyzbar \
 || echo "[bauen] pyzbar nicht installierbar - Versandlabel-Erkennung bleibt aus"

# /etc/cups wird spaeter als Volume gemountet und ist beim ersten Start leer -
# der Entrypoint stellt die Defaults hieraus wieder her.
RUN cp -a /etc/cups /opt/cups-default

# Eigener Filter: PDF -> TSPL, samt Etikettsuche und Skalierung.
COPY filter/pdftotspl /usr/lib/cups/filter/pdftotspl
COPY ppd/pl50e.ppd /usr/share/ppd/pl50e.ppd
COPY filter/etikettensatz.py /usr/lib/cups/filter/etikettensatz.py
COPY filter/ausrichtung.py /usr/lib/cups/filter/ausrichtung.py
COPY filter/versandlabel.py /usr/lib/cups/filter/versandlabel.py
COPY test/tspl_vorschau.py /usr/local/bin/tspl_vorschau.py

# Weboberflaeche fuer Beschriftungen - laeuft im selben Container, damit "lp"
# direkt verfuegbar ist und keine zweite Baustelle entsteht.
COPY web/ /opt/etiketten/
COPY LICENSE THIRD_PARTY.md /opt/labeldrucker-licenses/
COPY LICENSES/ /opt/labeldrucker-licenses/LICENSES/

COPY entrypoint.sh /usr/local/bin/entrypoint.sh

RUN chmod 755 /usr/lib/cups/filter/pdftotspl \
 && chmod 644 /usr/share/ppd/pl50e.ppd \
 && chmod 755 /usr/local/bin/entrypoint.sh \
 && chmod 755 /usr/local/bin/tspl_vorschau.py \
 && chmod 755 /usr/lib/cups/filter/etikettensatz.py \
 && chmod 755 /usr/lib/cups/filter/ausrichtung.py \
 && chmod 755 /usr/lib/cups/filter/versandlabel.py \
 && chmod 755 /opt/etiketten/dienst.py

EXPOSE 631 8084
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
