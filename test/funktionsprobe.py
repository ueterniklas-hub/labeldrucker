#!/usr/bin/env python3
"""Echte Funktionsprobe für den Etikettendrucker, ohne ein Etikett zu verbrauchen.

Prüft den Weg, den iPhone und Mac nehmen: AirPrint-Anzeige im Heimnetz, Namensauflösung des
angekündigten Hosts, CUPS nimmt diesen Hostnamen an, IPP und IPPS (TLS) antworten zügig,
Validate-Job für ein PDF besteht (legt keinen Auftrag an), Warteschlange aktiv, PL50E per USB sichtbar,
Etiketten-Oberfläche antwortet. Am 05.11.2026 scheiterte das Drucken an TLS-Abbrüchen und
Zeitüberschreitungen, obwohl `lpstat` weiter „enabled“ meldete.

Aufruf auf dem NAS (Host, nicht im Container):  python3 -I funktionsprobe.py
Letzte Zeile bei Erfolg: „PROBE OK“. Exitcode 0 nur, wenn alles bestanden ist.
"""
import http.client
import os
import subprocess
import sys
import time

NAS = os.environ.get("DRUCKER_HOST", "127.0.0.1")
WARTESCHLANGE = os.environ.get("DRUCKER_NAME", "Versandetiketten")
DIENSTNAME = os.environ.get("AIRPRINT_NAME", "Etikettendrucker")
CONTAINER = "labeldrucker"
ALS_GAST = ["docker", "exec", "-u", "nobody", "-e", "HOME=/tmp", "-w", "/tmp", CONTAINER]
ERGEBNISSE = []


def lauf(befehl, timeout):
    try:
        r = subprocess.run(befehl, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout
    except (subprocess.TimeoutExpired, OSError):
        return 1, ""


def pruefen(name, ok, info=""):
    ERGEBNISSE.append(ok)
    print(f"{'ok  ' if ok else 'FEHL'} {name}" + (f" ({info})" if info else ""))


def host_antwort(hostkopf, pfad="/printers/" + WARTESCHLANGE, port=631):
    try:
        c = http.client.HTTPConnection(NAS, port, timeout=8)
        c.putrequest("GET", pfad, skip_host=True)
        c.putheader("Host", hostkopf)
        c.endheaders()
        status = c.getresponse().status
        c.close()
        return status
    except OSError:
        return None


def airprint_host():
    """Hostname aus der Avahi-Ankündigung des Hosts (nach Namenskonflikten z. B. druckserver-2.local)."""
    code, aus = lauf(["avahi-browse", "-rpt", "_ipp._tcp"], 10)
    for zeile in aus.splitlines():
        teile = zeile.split(";")
        if len(teile) > 8 and teile[0] == "=" and teile[2] == "IPv4" and DIENSTNAME in teile[3]:
            return teile[6], teile[7]
    return None, None


def main():
    code, aus = lauf(["docker", "exec", CONTAINER, "lpstat", "-p", WARTESCHLANGE, "-a", WARTESCHLANGE], 10)
    pruefen("Warteschlange freigegeben und nimmt an", code == 0 and "enabled" in aus and "accepting" in aus)

    code, aus = lauf(["docker", "exec", CONTAINER, "lpinfo", "--include-schemes", "usb", "-v"], 20)
    pruefen("PL50E per USB sichtbar", code == 0 and "PL50E" in aus)

    for art in ("ipp", "ipps"):
        start = time.monotonic()
        code, _ = lauf(ALS_GAST + ["ipptool", "-q", "-T", "10", f"{art}://{NAS}:631/printers/{WARTESCHLANGE}",
                                   "get-printer-attributes.test"], 15)
        pruefen(f"{art.upper()} Druckerabfrage", code == 0, f"{time.monotonic() - start:.1f} s")

    code, _ = lauf(ALS_GAST + ["ipptool", "-q", "-T", "10", "-f", "/usr/share/cups/data/default-testpage.pdf",
                               f"ipps://{NAS}:631/printers/{WARTESCHLANGE}", "validate-job.test"], 15)
    pruefen("Validate-Job über IPPS (kein Druck)", code == 0)

    name, adresse = airprint_host()
    pruefen("AirPrint-Anzeige im Heimnetz", name is not None, f"{name} → {adresse}" if name else "nicht gefunden")
    if name:
        code, aus = lauf(["avahi-resolve", "-4", "-n", name], 10)
        pruefen("Angekündigter Hostname auflösbar", code == 0 and NAS in aus)
        status = host_antwort(f"{name}:631")
        pruefen("CUPS nimmt angekündigten Hostnamen an", status == 200, f"HTTP {status}")

    status = host_antwort(f"{NAS}:8084", "/", 8084)
    pruefen("Etiketten-Oberfläche", status in (200, 303), f"HTTP {status}")

    if all(ERGEBNISSE):
        print("PROBE OK")
        return 0
    print("PROBE FEHLGESCHLAGEN")
    return 1


if __name__ == "__main__":
    sys.exit(main())
