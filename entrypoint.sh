#!/bin/bash
# Startet CUPS im Container, richtet die Druckerwarteschlange ein und meldet
# den Drucker per Avahi als AirPrint-Geraet im Heimnetz an.
set -uo pipefail

CUPS_ADMIN_USER="${CUPS_ADMIN_USER:-admin}"
CUPS_ADMIN_PASSWORD="${CUPS_ADMIN_PASSWORD:-}"
AVAHI_MODE="${AVAHI_MODE:-ein}"
DRUCKER_NAME="${DRUCKER_NAME:-Versandetiketten}"

# --- /etc/cups befuellen, falls das Volume leer ist -----------------------
if [ ! -f /etc/cups/cupsd.conf ]; then
  echo "[start] /etc/cups ist leer - stelle Grundkonfiguration her"
  cp -a /opt/cups-default/. /etc/cups/
fi

# --- cupsd.conf jedes Mal neu schreiben ----------------------------------
# Bewusst nicht "nur beim ersten Mal": so gilt nach einem Neustart garantiert
# die Konfiguration aus diesem Projekt und nicht irgendein Stand, den die
# Weboberflaeche zwischendurch hineingeschrieben hat.
cat > /etc/cups/cupsd.conf <<'CONF'
LogLevel warn
MaxLogSize 1m
ErrorPolicy retry-job

Listen 0.0.0.0:631
Listen /run/cups/cups.sock

Browsing On
BrowseLocalProtocols dnssd
DefaultAuthType Basic
WebInterface Yes
IdleExitTimeout 0

<Location />
  Order allow,deny
  Allow @LOCAL
</Location>

<Location /admin>
  Order allow,deny
  Allow @LOCAL
</Location>

<Location /admin/conf>
  AuthType Default
  Require user @SYSTEM
  Order allow,deny
  Allow @LOCAL
</Location>

<Policy default>
  JobPrivateAccess default
  JobPrivateValues default
  SubscriptionPrivateAccess default
  SubscriptionPrivateValues default

  <Limit Create-Job Print-Job Print-URI Validate-Job>
    Order deny,allow
  </Limit>

  <Limit Send-Document Send-URI Hold-Job Release-Job Restart-Job Purge-Jobs Set-Job-Attributes Create-Job-Subscription Renew-Subscription Cancel-Subscription Get-Notifications Reprocess-Job Cancel-Current-Job Suspend-Current-Job Resume-Job Cancel-My-Jobs Close-Job CUPS-Move-Job CUPS-Get-Document>
    Require user @OWNER @SYSTEM
    Order deny,allow
  </Limit>

  <Limit CUPS-Add-Modify-Printer CUPS-Delete-Printer CUPS-Add-Modify-Class CUPS-Delete-Class CUPS-Set-Default>
    AuthType Default
    Require user @SYSTEM
    Order deny,allow
  </Limit>

  <Limit Cancel-Job CUPS-Authenticate-Job>
    Require user @OWNER @SYSTEM
    Order deny,allow
  </Limit>

  <Limit All>
    Order deny,allow
  </Limit>
</Policy>
CONF

# --- Adminbenutzer --------------------------------------------------------
if [ -n "$CUPS_ADMIN_PASSWORD" ]; then
  if ! id "$CUPS_ADMIN_USER" >/dev/null 2>&1; then
    useradd -r -G lpadmin -M -s /usr/sbin/nologin "$CUPS_ADMIN_USER"
  fi
  echo "${CUPS_ADMIN_USER}:${CUPS_ADMIN_PASSWORD}" | chpasswd
  echo "[start] Adminbenutzer '${CUPS_ADMIN_USER}' gesetzt"
else
  echo "[start] WARNUNG: kein CUPS_ADMIN_PASSWORD gesetzt"
fi

# --- Avahi ----------------------------------------------------------------
# Ohne Avahi taucht der Drucker im iPhone nicht auf. Laeuft auf der NAS schon
# einer, kann hier keiner starten - das wird gemeldet statt still ignoriert.
if [ "$AVAHI_MODE" = "ein" ]; then
  if ss -uln 2>/dev/null | grep -q ':5353 '; then
    echo "[start] WARNUNG: Port 5353 ist auf dem Host belegt - eigener Avahi startet nicht."
    echo "[start] AirPrint wird dadurch NICHT bekanntgegeben. Siehe README.md, Abschnitt AirPrint."
  else
    mkdir -p /run/dbus && rm -f /run/dbus/pid
    dbus-daemon --system --fork 2>/dev/null
    avahi-daemon --daemonize --no-drop-root 2>/dev/null \
      && echo "[start] Avahi laeuft - Drucker wird per AirPrint bekanntgegeben" \
      || echo "[start] WARNUNG: Avahi konnte nicht starten"
  fi
else
  echo "[start] Avahi aus (AVAHI_MODE=${AVAHI_MODE})"
fi

# --- cupsd im Hintergrund, damit danach die Queue gesetzt werden kann -----
mkdir -p /run/cups
echo "[start] cupsd startet - Weboberflaeche: http://<server>:631"
/usr/sbin/cupsd -f &
CUPSPID=$!
trap 'kill -TERM "$CUPSPID" 2>/dev/null' TERM INT

for _ in $(seq 1 30); do
  lpstat -r >/dev/null 2>&1 && break
  sleep 1
done

# --- Warteschlange einrichten --------------------------------------------
if lpstat -p "$DRUCKER_NAME" >/dev/null 2>&1; then
  echo "[start] Warteschlange '${DRUCKER_NAME}' besteht bereits"
  # Frueher wurde der Versatz als Warteschlangen-Vorgabe gesetzt. Der wuerde
  # die eingemessene Ausrichtung ueberstimmen, also weg damit - der Wert steht
  # jetzt in versatz.json und gilt je Rollenbreite.
  lpadmin -p "$DRUCKER_NAME" -R Versatz-default >/dev/null 2>&1 || true
else
  URI="$(lpinfo -v 2>/dev/null | awk '$1=="direct" && $2 ~ /^usb:/ {print $2; exit}')"
  if [ -z "$URI" ]; then
    echo "[start] WARNUNG: kein USB-Drucker gefunden - Warteschlange nicht angelegt."
    echo "[start] Drucker einschalten, dann: docker restart labeldrucker"
  else
    echo "[start] lege Warteschlange '${DRUCKER_NAME}' an: ${URI}"
    lpadmin -p "$DRUCKER_NAME" \
            -v "$URI" \
            -P /usr/share/ppd/pl50e.ppd \
            -D "Versandetiketten 100x150 mm" \
            -L "NAS" \
            -o printer-is-shared=true \
            -o print-color-mode-default=monochrome \
            -E
    cupsaccept "$DRUCKER_NAME" 2>/dev/null
    cupsenable "$DRUCKER_NAME" 2>/dev/null
    lpadmin -d "$DRUCKER_NAME" 2>/dev/null
    echo "[start] Warteschlange bereit"
  fi
fi

# --- Weboberflaeche fuer Beschriftungen ---
if [ "${ETIKETTEN_WEB:-ein}" = "ein" ]; then
  ETIKETTEN_PORT="${ETIKETTEN_PORT:-8084}" DRUCKER_NAME="$DRUCKER_NAME" \
    python3 /opt/etiketten/dienst.py &
  echo "[start] Etiketten-Oberflaeche: http://<server>:${ETIKETTEN_PORT:-8084}"
fi

wait "$CUPSPID"
