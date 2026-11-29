#!/bin/bash
# Protokolltest fuer den PL50E.
#
# Umgeht CUPS absichtlich: die Testdaten gehen direkt an das USB-Backend von
# CUPS. Damit faellt die gesamte Filterkette als Fehlerquelle weg - druckt
# hier etwas, kann es nur am Drucker liegen, und umgekehrt.
#
# Aufruf auf der NAS (nicht im Container):
#   ./test/protokolltest.sh suchen
#   ./test/protokolltest.sh tspl
#   ./test/protokolltest.sh zpl
#   ./test/protokolltest.sh escpos
set -euo pipefail

CONTAINER=labeldrucker
URI_DATEI="$(dirname "$0")/.geraete_uri"

im_container() { docker exec -i "$CONTAINER" "$@"; }

uri_holen() {
  if [ -f "$URI_DATEI" ]; then
    cat "$URI_DATEI"
  else
    echo "FEHLER: Geraete-URI unbekannt. Erst './test/protokolltest.sh suchen' laufen lassen." >&2
    exit 1
  fi
}

# Schickt eine Datei roh an den Drucker, vorbei an allen CUPS-Filtern.
roh_senden() {
  local datei="$1" name="$2"
  local uri; uri="$(uri_holen)"
  echo "--> sende '$name' an $uri"
  docker cp "$datei" "$CONTAINER:/tmp/rohtest.bin"
  im_container env DEVICE_URI="$uri" \
    /usr/lib/cups/backend/usb 1 root "$name" 1 "" /tmp/rohtest.bin \
    && echo "--> Backend meldet: gesendet" \
    || echo "--> Backend meldet einen Fehler (Rueckgabewert $?)"
}

case "${1:-}" in

  suchen)
    echo "=== Gefundene Druckeranschluesse ==="
    im_container lpinfo -v || true
    echo
    uri="$(im_container lpinfo -v 2>/dev/null | awk '$1=="direct" && $2 ~ /^usb:/ {print $2; exit}')"
    if [ -z "$uri" ]; then
      echo "FEHLER: kein USB-Drucker gefunden."
      echo "Pruefen: Drucker eingeschaltet? Container mit network_mode host und /dev/bus/usb gestartet?"
      exit 1
    fi
    printf '%s' "$uri" > "$URI_DATEI"
    echo "Gemerkt: $uri"
    ;;

  tspl)
    tmp=$(mktemp)
    # TSPL erwartet CRLF am Zeilenende - mit reinem LF passiert nichts.
    printf 'SIZE 100 mm,150 mm\r\nGAP 2 mm,0 mm\r\nDIRECTION 1\r\nCLS\r\nTEXT 40,60,"4",0,1,1,"TSPL TEST OK"\r\nTEXT 40,140,"3",0,1,1,"PL50E ueber NAS"\r\nPRINT 1,1\r\n' > "$tmp"
    roh_senden "$tmp" "TSPL-Test"
    rm -f "$tmp"
    ;;

  zpl)
    tmp=$(mktemp)
    printf '^XA^FO50,50^A0N,60,60^FDZPL TEST OK^FS^FO50,140^A0N,40,40^FDPL50E^FS^XZ' > "$tmp"
    roh_senden "$tmp" "ZPL-Test"
    rm -f "$tmp"
    ;;

  escpos)
    tmp=$(mktemp)
    printf '\x1b\x40ESCPOS TEST OK\n\n\n\n' > "$tmp"
    roh_senden "$tmp" "ESCPOS-Test"
    rm -f "$tmp"
    ;;

  *)
    echo "Aufruf: $0 {suchen|tspl|zpl|escpos}"
    exit 2
    ;;
esac
