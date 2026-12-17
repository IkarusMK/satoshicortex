"""Die Suche nach einem Rundweg fuers Umschichten -- mit genug Zeit.

DER BEFUND VOM 17.12.2026, aus dem Betrieb: zwei Umschichtungen nacheinander
endeten mit FAILURE_REASON_TIMEOUT, und in der Oberflaeche stand "Es liess
sich kein Rundweg finden". Das stimmte nicht. TIMEOUT heisst bei LND
woertlich: es gab noch mehr Wege zu probieren, aber die Zeit war um
(lnrpc.PaymentFailureReason). Nachgemessen an LNDs Wegwissen (QueryMissionControl): die
Suche hing NIE zweimal an derselben Stelle, sie kam also voran -- alle zwei
bis vier Sekunden ein Weg -- und wurde nach 60 Sekunden abgebrochen.

Die 60 Sekunden stammen vom Bezahlen einer Rechnung, und dort sind sie
richtig: da wartet jemand an der Kasse. Ein Umschichten wartet auf niemanden.
Werkzeuge, die nichts anderes tun, suchen laenger (LNDg: fuenf Minuten).

DREI DINGE macht diese Datei anders als ein einzelner Zahlversuch:

  ZEIT      Fuenf Minuten insgesamt. Die Suche laeuft deshalb im
            Hintergrund (api.py) -- keine Anfrage bleibt so lange offen.
  MENGE     NUR AUF WUNSCH: traegt kein Weg den ganzen Betrag, geht es mit
            der Haelfte weiter, dann mit einem Viertel. Nie ueber den Betrag
            hinaus, und die Gebuehrengrenze schrumpft mit. Von Haus aus ist
            das aus (Entscheidung des Eigentuemers vom 17.12.2026, vor dem
            Ausliefern): ob weniger als der eingegebene Betrag seine Gebuehr
            wert ist, entscheidet der Mensch, nicht die Anwendung.
  AUSKUNFT  Wie viele Wege probiert wurden und wo es hing. LND loescht die
            gescheiterten Versuche, sobald eine Zahlung zu Ende ist
            (keep-failed-payment-attempts ist aus) -- sie stehen nur in den
            Zwischenmeldungen des Stroms. Wer erst hinterher fragt, bekommt
            eine leere Liste.

WAS NIE PASSIERT: ein zweiter Versuch, solange der Ausgang des ersten offen
ist. Dann kann die erste Zahlung noch ankommen, und es waere doppelt
umgeschichtet.

Diese Datei merkt sich nichts ueber die Suche hinaus. Den Stand haelt api.py,
die Versuche legt store.py ab.
"""
from __future__ import annotations

import logging
import time
from typing import Any, Callable, Dict, List, Optional

from . import lnd

log = logging.getLogger(__name__)

GESAMT_SEKUNDEN = 300
# Ganzer Betrag, Haelfte, Viertel.
SCHRITTE = 3
# Weniger als das lohnt keinen neuen Anlauf: ein Versuch dauert zwei bis vier
# Sekunden, und ein einzelner haengender Knoten frisst schnell zehn.
SCHRITT_MINDESTENS_SEKUNDEN = 20
# Darunter frisst die Grundgebuehr der Knoten unterwegs (oft 1 sat je Schritt)
# den Sinn des Ganzen auf.
KLEINER_MINDESTENS_SAT = 1_000

# Nur diese Gruende haben mit der MENGE zu tun -- da hilft ein kleinerer
# Betrag. Alles andere (Rechnung passt nicht, abgebrochen, interner Fehler)
# scheitert mit der Haelfte genauso.
KLEINER_HILFT = ("FAILURE_REASON_TIMEOUT", "FAILURE_REASON_NO_ROUTE",
                 "FAILURE_REASON_INSUFFICIENT_BALANCE")

# Antworten, aus denen LND den Absender nicht lesen konnte. Die Nummer steht
# dann auf 0 -- und 0 hiesse "es lag an dir" (lnrpc.Failure.FailureCode).
_OHNE_ABSENDER = ("UNKNOWN_FAILURE", "UNREADABLE_FAILURE", "998", "999")


def betraege(betrag_sat: int) -> List[int]:
    """Womit gesucht wird: der ganze Betrag, dann je die Haelfte."""
    liste = [int(betrag_sat)]
    while len(liste) < SCHRITTE and liste[-1] // 2 >= KLEINER_MINDESTENS_SAT:
        liste.append(liste[-1] // 2)
    return liste


def stelle(versuch: Dict[str, Any]) -> Optional[str]:
    """Wo ein gescheiterter Versuch hing -- oder None, wenn es nichts zu
    sagen gibt.

    failure_source_index nennt den Knoten, der den Fehler schickte: 0 sind
    wir selbst, i ist der Knoten am Ende des i-ten Schritts. Er schickt ihn,
    weil er SEINEN naechsten Schritt nicht gehen konnte. Bei n Schritten:

      0        "bei_dir"    der eigene Ausgangskanal trug nicht
      1        "ab_von"     der Partner des Ausgangskanals kam nicht weiter
      n - 2    "vor_nach"   der Knoten vor dem Rueckweg-Partner kam nicht
                            zu ihm hinein
      n - 1    "bei_nach"   der Rueckweg-Partner konnte nicht zurueckgeben
      n        None         der Versuch kam an; gescheitert ist nur der Rest
      sonst    "unterwegs"
    """
    if versuch.get("status") != "FAILED":
        return None
    fehler = versuch.get("failure") or {}
    schritte = len((versuch.get("route") or {}).get("hops") or [])
    nummer = fehler.get("failure_source_index")
    if nummer is None or not schritte \
            or str(fehler.get("code")) in _OHNE_ABSENDER:
        return "unterwegs"
    i = int(nummer)
    if i >= schritte:
        return None
    if i == 0:
        return "bei_dir"
    if i == schritte - 1:
        return "bei_nach"
    if i == 1:
        return "ab_von"
    return "vor_nach" if i == schritte - 2 else "unterwegs"


def sammeln(bisher: Dict[str, Dict[str, Any]], ergebnis: Dict[str, Any],
            kennung: str) -> Dict[str, Dict[str, Any]]:
    """Die Versuche einer Zwischenmeldung zu den bisherigen dazu.

    Jede Meldung traegt ALLE Versuche, die LND gerade kennt; die letzte
    traegt keine mehr. Deshalb wird nach Nummer gemerkt und nie ersetzt.
    """
    neu = {}
    for versuch in ergebnis.get("htlcs") or []:
        zeile = lnd.versuch_lesen(versuch)
        if zeile is None:
            continue
        name = f"{kennung}:{versuch.get('attempt_id')}"
        neu[name] = {**zeile, "versuch": name, "stelle": stelle(versuch)}
    return {**bisher, **neu}


def zaehlen(versuche: Dict[str, Dict[str, Any]]) -> Dict[str, int]:
    """Wie oft es an welcher Stelle hing."""
    stellen: Dict[str, int] = {}
    for v in versuche.values():
        if v["stelle"]:
            stellen[v["stelle"]] = stellen.get(v["stelle"], 0) + 1
    return stellen


def _zum_merken(versuche: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Fuer die Ablage: ohne offenes Ende.

    bis_ms 0 heisst dort "laeuft noch" -- fuer immer gemerkt, zaehlte damit
    jede spaetere Zahlung ueber diese Kanaele als Umschichten.
    """
    jetzt_ms = int(time.time() * 1000)
    return [{k: v[k] for k in ("versuch", "raus_kanal", "rein_kanal",
                               "von_ms", "betrag")}
            | {"bis_ms": v["bis_ms"] or jetzt_ms}
            for v in versuche.values()]


def suchen(knoten: lnd.Knoten, von_nummer: str, nach_kennung: str,
           betrag_sat: int, gebuehrengrenze_sat: int,
           melden: Callable[[Dict[str, Any]], None],
           merken: Callable[[List[Dict[str, Any]]], None],
           weiter: Callable[[], bool] = lambda: True,
           uhr: Callable[[], float] = time.monotonic,
           kleiner: bool = False) -> Dict[str, Any]:
    """Umschichten, bis es klappt, die Zeit um ist oder der Ausgang offen
    bleibt. Gibt den Endstand zurueck:

      {"lage": "fertig", "betrag", "gebuehr"}
      {"lage": "gescheitert", "grund"}
      {"lage": "unklar", "kennung"}       NICHT wiederholen, nachsehen

    dazu immer "schritt", "versuche" und "gehangen".

    melden(teilstand) kommt waehrend der Suche, sooft LND etwas sagt;
    merken(versuche) einmal je Schritt, wenn er zu Ende ist. weiter() wird
    vor jedem neuen Schritt gefragt -- beim Herunterfahren faengt keiner an.
    kleiner sagt, ob nach einem Fehlschlag Haelfte und Viertel an der Reihe
    sind; ohne das bekommt der eine Betrag die ganze Zeit.
    """
    ende = uhr() + GESAMT_SEKUNDEN
    mengen = betraege(betrag_sat) if kleiner else [int(betrag_sat)]
    alle: Dict[str, Dict[str, Any]] = {}
    stand: Dict[str, Any] = {}
    for i, menge in enumerate(mengen):
        # Was frueher gespart wurde, kommt den spaeteren Schritten zugute:
        # "kein Weg" steht oft schon nach Sekunden fest.
        frist = int((ende - uhr()) / (len(mengen) - i))
        if i and (frist < SCHRITT_MINDESTENS_SEKUNDEN or not weiter()):
            break
        # Anteilig: die halbe Menge zur vollen Gebuehr waere der doppelte
        # Preis. Eine ausdrueckliche Null bleibt null.
        grenze = int(gebuehrengrenze_sat) * menge // int(betrag_sat)
        stand = {"schritt": i + 1, "betrag": menge}
        # Die Kennung des vorigen Schritts gilt nicht mehr: wer mit ihr
        # nachsaehe, faende "gescheitert", waehrend dieser hier schon laeuft.
        melden({**stand, "kennung": ""})
        eigene: Dict[str, Dict[str, Any]] = {}

        def zuhoeren(ergebnis: Dict[str, Any]) -> None:
            """Laeuft MITTEN in der Zahlung. Was hier wirft, risse sie mit:
            Geld waere unterwegs, und niemand saehe mehr zu. Deshalb kommt
            erst die Kennung -- und das Zaehlen darf schiefgehen."""
            nonlocal eigene
            kennung = str(ergebnis.get("payment_hash") or "")
            if kennung:
                melden({"kennung": kennung})
            try:
                eigene = sammeln(eigene, ergebnis, kennung or f"schritt{i}")
                zusammen = {**alle, **eigene}
                melden({"versuche": len(zusammen),
                        "gehangen": zaehlen(zusammen)})
            except (KeyError, TypeError, ValueError, AttributeError):
                log.exception("Umschichten: Versuche nicht lesbar")

        try:
            d = lnd.umschichten(knoten, von_nummer, nach_kennung, menge,
                                grenze, zeitlimit_s=frist, zuhoeren=zuhoeren)
            ausgang = {"lage": "fertig", **d}
        except lnd.ZahlungUnterwegs as fehler:
            # Losgeschickt, Ausgang offen. Hier hoert die Suche IMMER auf.
            log.warning("Umschichten ohne Ergebnis: %s", fehler)
            ausgang = {"lage": "unklar", "kennung": fehler.kennung}
        except lnd.NichtErreichbar as fehler:
            # Vor der ersten Meldung (sonst waere es ZahlungUnterwegs): LND
            # hat diese Zahlung nie gesehen.
            log.warning("Umschichten: LND antwortet nicht: %s", fehler)
            ausgang = {"lage": "gescheitert", "grund": "lnd_antwortet_nicht"}
        except lnd.LndFehler as fehler:
            log.info("Umschichten mit %s sat gescheitert: %s", menge, fehler)
            ausgang = {"lage": "gescheitert", "grund": str(fehler)}
        alle = {**alle, **eigene}
        if eigene:
            # Das Ergebnis steht schon fest. Klemmt die Ablage, fehlt spaeter
            # ein Schild in einer Liste -- das Ergebnis selbst bleibt richtig.
            try:
                merken(_zum_merken(eigene))
            except Exception:                                    # nosec B902
                log.exception("Umschichten: Versuche nicht abgelegt")
        stand = {**stand, **ausgang, "versuche": len(alle),
                 "gehangen": zaehlen(alle)}
        if stand["lage"] != "gescheitert" \
                or stand["grund"] not in KLEINER_HILFT:
            break
    return stand
