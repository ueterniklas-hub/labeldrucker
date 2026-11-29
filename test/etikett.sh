#!/bin/bash
# Etikett-Werkzeug fuer die NAS.
#
#   ./test/etikett.sh vorschau <datei.pdf> [optionen]   -> PNG, kein Etikett verbraucht
#   ./test/etikett.sh drucken  <datei.pdf> [optionen]   -> druckt wirklich
#   ./test/etikett.sh status                            -> Warteschlange, Auftraege, AirPrint
#
# Optionen sind CUPS-Optionen, z.B.:
#   Skalierung=seite   ganze Seite statt Etikettsuche
#   Drehen=90          erzwungen drehen
#   Density=10         dunkler drucken
set -euo pipefail

CONTAINER=labeldrucker
QUEUE="${DRUCKER_NAME:-Versandetiketten}"

case "${1:-}" in

  vorschau)
    PDF="${2:?Aufruf: $0 vorschau <datei.pdf> [optionen]}"
    OPTS="${3:-}"
    [ -f "$PDF" ] || { echo "Datei nicht gefunden: $PDF" >&2; exit 1; }
    docker cp "$PDF" "$CONTAINER:/tmp/vorschau_ein.pdf" >/dev/null
    docker exec "$CONTAINER" sh -c "
      /usr/lib/cups/filter/pdftotspl 1 test vorschau 1 '$OPTS' /tmp/vorschau_ein.pdf \
        > /tmp/vorschau.tspl 2>/tmp/vorschau.log
      python3 /usr/local/bin/tspl_vorschau.py /tmp/vorschau.tspl /tmp/vorschau.png
      echo '--- Filterprotokoll ---'
      cat /tmp/vorschau.log
    "
    docker cp "$CONTAINER:/tmp/vorschau.png" ./vorschau.png >/dev/null
    echo
    echo "Vorschau liegt hier: $(pwd)/vorschau.png"
    echo "Die Vorschau kann mit einem Bildbetrachter geöffnet werden."
    ;;

  drucken)
    PDF="${2:?Aufruf: $0 drucken <datei.pdf> [optionen]}"
    OPTS="${3:-}"
    [ -f "$PDF" ] || { echo "Datei nicht gefunden: $PDF" >&2; exit 1; }
    ARGS=""
    for o in $OPTS; do ARGS="$ARGS -o $o"; done
    docker cp "$PDF" "$CONTAINER:/tmp/druck_ein.pdf" >/dev/null
    # shellcheck disable=SC2086
    docker exec "$CONTAINER" lp -d "$QUEUE" $ARGS /tmp/druck_ein.pdf
    ;;

  status)
    echo "=== Warteschlangen ==="
    docker exec "$CONTAINER" lpstat -t 2>&1 | head -20
    echo
    echo "=== Offene Auftraege ==="
    docker exec "$CONTAINER" lpstat -o 2>&1 | head -10 || echo "(keine)"
    echo
    echo "=== Als AirPrint sichtbar? ==="
    docker exec "$CONTAINER" avahi-browse -art 2>/dev/null | grep -i -A3 ipp | head -20 \
      || echo "(avahi-browse lieferte nichts - Avahi laeuft moeglicherweise nicht)"
    ;;

  *)
    echo "Aufruf: $0 {vorschau|drucken|status} [datei.pdf] [optionen]"
    exit 2
    ;;
esac
