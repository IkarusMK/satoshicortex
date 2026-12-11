"""Wer im Netz wohin fuehrt -- je Knoten, aus dem eigenen Graphen.

DER ANLASS. Aus dem Betrieb, 03.12.2026: die Gegenstellen so waehlen, dass
der Knoten nicht einfach leergesaugt wird, sondern dass wirklich Fluss da
ist. Dazu die Frage, ob Boersen wie Kraken gute Partner sind, und der
Wunsch: lieber zwei bis vier grosse Kanaele als viele kleine.

Eine Liste guter Partner im Quelltext waere die bequeme Antwort -- und
dieselbe Fehlerklasse wie der eingefrorene Netz-Median vom 18.09.2026
(gebuehren.py): eine Zahl, die einmal gestimmt hat und still veraltet. Der
eigene Knoten kennt die Antwort selbst. LND liefert jeden Tag einmal den
ganzen Graphen (gebuehren.messen), und dieselben Kanten sagen je Knoten:

  * wie gross und wie alt er ist -- Kanaele, Kapazitaet, Median der
    Kanalgroesse, Median des Kanalalters (aus der Blockhoehe in der
    Kanalnummer, BOLT 7 short_channel_id);
  * was er nimmt, um von ihm WEG zu kommen ("raus") -- und was ANDERE
    nehmen, um zu ihm HIN zu kommen ("rein");
  * wie viele Knoten ein Kanal zu ihm neu in zwei Schritten erreichbar
    machte, und wie viele der eigenen Gegenstellen er schon kennt.

SENKE UND QUELLE -- EINE SCHAETZUNG, KEINE MESSUNG. Der Graph zeigt keine
Zahlungen. Er zeigt Preise, und die verraten den Fluss: Wohin viel bezahlt
wird (eine Senke -- Boersen-Einzahlungen, Zahlungsdienste), dort laufen die
Kanaele der Nachbarn leer, und die meisten Betreiber machen leerlaufende
Kanaele teuer. Andere nehmen also viel, um zu einer Senke zu kommen, und
die Senke selbst nimmt wenig, weil ihre Seite ueberlaeuft. Bei einer Quelle
ist es umgekehrt. Das ist eine Lesart von Preisen, und die Oberflaeche sagt
das auch so.

Verdient wird an Kanaelen ZU Senken. Ein Kanal zu einer Senke leert sich
dafuer -- "leergesaugt" -- und braucht Nachschub ueber Kanaele VON Quellen.
Deshalb gehoeren beide in eine Aufstellung, und deshalb sortiert die Liste
nach beiden.

DER ANKER JE GEGENSTELLE. Die Gebuehren-Automatik (kanalsteuerung.py) setzte
bis hierher jeden Kanal um den Netz-Median. Was ein Kanal zu einer
Gegenstelle wert ist, haengt aber davon ab, was die ANDEREN nehmen, die auch
zu ihr fuehren -- das sind die Mitbewerber auf genau diesem Weg. Das ist
"rein" der Gegenstelle, ohne die eigene Linie (sonst bestaetigte sich der
eigene Satz selbst).

SPEICHER. Gemerkt werden Zahlen je Knoten, nie Kanten. Rund 17.000 Knoten
und 41.000 Kanaele (Mitte 2026) sind einige Megabyte -- die Anwendung hat
400 MB (AGENTS.md).

DIE FELDNAMEN SIND NACHGESCHLAGEN: lnrpc/lightning.proto, dieselbe Tabelle
wie fuer gebuehren.py (tests/lnd_graph_felder.tsv).
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

# Ab so vielen Linien in jede Richtung wird eine Rolle geschaetzt. Mit zwei
# Nachbarn waere "Senke" eine Behauptung ueber zwei Betreiber, nicht ueber
# den Fluss.
ROLLE_MIN_LINIEN = 5
# Senke: andere nehmen mindestens doppelt so viel, um hinzukommen, wie er,
# um wegzukommen -- UND mindestens 100 ppm mehr. Ohne den Abstand waeren
# 2 gegen 1 ppm schon eine Senke; das ist Rauschen.
ROLLE_FAKTOR = 2.0
ROLLE_ABSTAND_PPM = 100

# Vorschlaege: was ein Partner mindestens mitbringen soll. Vorschlaege, keine
# Festlegungen -- die Liste zeigt, was sie weglaesst.
#   10 Kanaele         -- weniger ist kein Routing-Knoten, eher ein Ende.
#   1 Mio sat Median   -- ein Betrag geht nur durch einen Kanal, der groesser
#                         ist: kleinere laesst LND bei der Wegewahl aus
#                         (routing/unified_edges.go, amtInRange). Und LNDs
#                         voreingestellter Schaetzer (apriori) senkt die
#                         Erfolgsaussicht merklich, sobald ein Betrag an 90 %
#                         der Kapazitaet herankommt (probability_apriori.go,
#                         DefaultCapacityFraction). Weit darunter spielt die
#                         Groesse fuer LNDs Schaetzung keine Rolle. Die Grenze
#                         haelt die Vorschlaege fuer grosse Betraege offen,
#                         nicht fuer kleine.
#
#                         BIS ZUM 11.12.2026 stand hier, die Pfadsuche
#                         schaetze den Erfolg nach Betrag zu Kapazitaet (LND,
#                         bimodales Modell), kleine Kanaele wuerden deshalb
#                         selten gewaehlt. Fuer LND stimmt das nicht: das
#                         bimodale Modell ist dort ein Versuchsschalter
#                         (sample-lnd.conf am Tag v0.21.8-beta: "the bimodal
#                         estimator is experimental"), voreingestellt ist
#                         apriori. Nachgelesen am 08.12.2026, als ein Rat
#                         zur Partnerwahl auf genau diesem Satz aufbauen
#                         sollte. Die Grenze bleibt, bis gemessen ist, ob sie
#                         den Vorschlaegen nuetzt.
#   90 Tage Median     -- wer seine Kanaele kurz haelt, schliesst auch deinen.
VORSCHLAG_MIN_KANAELE = 10
VORSCHLAG_MIN_KAP_MEDIAN = 1_000_000
VORSCHLAG_MIN_ALTER_TAGE = 90
VORSCHLAG_ANZAHL = 30
SORTIERUNGEN = ("wege", "senke", "quelle", "kapazitaet")

# Der Anker je Gegenstelle: der Median der letzten sieben Messtage, wenn an
# mindestens drei Tagen mindestens fuenf fremde Linien zur Gegenstelle
# fuehrten. Sonst gilt der Netz-Median wie bisher.
ANKER_TAGE = 7
ANKER_MIN_TAGE = 3
ANKER_MIN_LINIEN = 5
# Und nie weiter als bis zur Haelfte bzw. zum Fuenffachen des Netz-Mittels:
# eine Gegenstelle mit drei Nachbarn, von denen einer 9.000 ppm nimmt, soll
# den eigenen Satz nicht ins Absurde treiben (mal drei in Stufe 4) -- und
# eine, zu der alle 0 ppm nehmen, nicht auf null.
ANKER_MINDESTENS_FAKTOR = 0.5
ANKER_HOECHSTENS_FAKTOR = 5

# Blockhoehe aus der Kanalnummer: die oberen 24 von 64 Bit (BOLT 7).
_HOEHE_SCHIEBEN = 40
BLOECKE_JE_TAG = 144


def _zahl(wert: Any) -> int:
    try:
        return int(wert or 0)
    except (TypeError, ValueError):
        return 0


def _median(werte: List[int]) -> Optional[int]:
    if not werte:
        return None
    werte = sorted(werte)
    mitte = len(werte) // 2
    if len(werte) % 2:
        return werte[mitte]
    return (werte[mitte - 1] + werte[mitte]) // 2


def _satz(politik: Any) -> Optional[int]:
    """Der Satz einer Richtungslinie -- None, wenn es keine aktive gibt.

    Ein fehlendes fee_rate_milli_msat heisst 0 ppm (protobuf laesst
    Vorgabewerte weg), eine fehlende LINIE dagegen nichts. Dieselbe
    Unterscheidung wie in gebuehren._linie.
    """
    if not isinstance(politik, dict) or politik.get("disabled"):
        return None
    return _zahl(politik.get("fee_rate_milli_msat"))


class Sammler:
    """Nimmt Kante fuer Kante und behaelt nur Zahlen je Knoten."""

    def __init__(self, eigene_kennung: str = "",
                 gegenstellen: Iterable[str] = ()) -> None:
        self._eigene = eigene_kennung or ""
        self._gegenstellen = {g for g in gegenstellen if g}
        self._index: Dict[str, int] = {}
        self._kennung: List[str] = []
        self._kapazitaet: List[List[int]] = []
        self._hoehe: List[List[int]] = []
        self._raus: List[List[int]] = []
        self._rein: List[List[int]] = []
        self._nachbarn: List[set] = []

    def _nr(self, kennung: str) -> int:
        nr = self._index.get(kennung)
        if nr is None:
            nr = len(self._kennung)
            self._index[kennung] = nr
            self._kennung.append(kennung)
            for spalte in (self._kapazitaet, self._hoehe, self._raus,
                           self._rein, self._nachbarn):
                spalte.append(set() if spalte is self._nachbarn else [])
        return nr

    def sehen(self, kante: Dict[str, Any]) -> None:
        eins = str(kante.get("node1_pub") or "")
        zwei = str(kante.get("node2_pub") or "")
        if not eins or not zwei:
            return
        von_eins = _satz(kante.get("node1_policy"))
        von_zwei = _satz(kante.get("node2_policy"))
        if von_eins is None and von_zwei is None:
            return
        a, b = self._nr(eins), self._nr(zwei)
        kapazitaet = _zahl(kante.get("capacity"))
        hoehe = _zahl(kante.get("channel_id")) >> _HOEHE_SCHIEBEN
        for nr, nachbar in ((a, b), (b, a)):
            self._kapazitaet[nr].append(kapazitaet)
            if hoehe:
                self._hoehe[nr].append(hoehe)
            self._nachbarn[nr].add(nachbar)
        for satz, von, nach, von_kennung in ((von_eins, a, b, eins),
                                             (von_zwei, b, a, zwei)):
            if satz is None:
                continue
            self._raus[von].append(satz)
            # Die eigene Linie gehoert nicht in "rein" der Gegenstelle --
            # sonst setzte die Automatik den eigenen Satz nach sich selbst.
            if von_kennung != self._eigene:
                self._rein[nach].append(satz)

    def _zwei_spruenge(self) -> set:
        """Wer heute schon in hoechstens zwei Schritten erreichbar ist."""
        erreicht = set()
        ich = self._index.get(self._eigene)
        if ich is not None:
            erreicht.add(ich)
        for kennung in self._gegenstellen:
            nr = self._index.get(kennung)
            if nr is None:
                continue
            erreicht.add(nr)
            erreicht |= self._nachbarn[nr]
        return erreicht

    def knoten(self, hoehe: Optional[int]) -> List[Dict[str, Any]]:
        """Je Knoten die Zahlen. hoehe=None: das Alter bleibt offen."""
        erreicht = self._zwei_spruenge()
        gegen = {self._index[g] for g in self._gegenstellen
                 if g in self._index}
        ergebnis = []
        for nr, kennung in enumerate(self._kennung):
            kap = self._kapazitaet[nr]
            alter = None
            if hoehe and self._hoehe[nr]:
                bloecke = max(0, int(hoehe) - _median(self._hoehe[nr]))
                alter = bloecke // BLOECKE_JE_TAG
            raus, rein = self._raus[nr], self._rein[nr]
            raus_ppm, rein_ppm = _median(raus), _median(rein)
            # Mit WELCHEN eigenen Gegenstellen -- fuer die Linien in "Mein
            # Netz" (04.12.2026). Die Zahl allein sagt das nicht. Bei fast
            # allen Knoten ist die Liste leer; voll wird sie nur bei den
            # Nachbarn der eigenen Gegenstellen.
            verbunden = self._nachbarn[nr] & gegen
            ergebnis.append({
                "kennung": kennung,
                "kanaele": len(kap),
                "kapazitaet": sum(kap),
                "kap_median": _median(kap),
                # Der kleinste Kanal, den er HEUTE hat (04.12.2026): der beste
                # Hinweis darauf, ab welcher Groesse er einen annimmt. Seine
                # Grenze kuendigt kein Knoten an. Ein Kanal ohne Groesse im
                # Graphen ist keine Grenze von null sat.
                "kap_min": min((k for k in kap if k > 0), default=None),
                "alter_tage": alter,
                "raus_ppm": raus_ppm, "raus_linien": len(raus),
                "rein_ppm": rein_ppm, "rein_linien": len(rein),
                "rolle": rolle(rein_ppm, len(rein), raus_ppm, len(raus)),
                "neu_erreichbar": len(self._nachbarn[nr] - erreicht),
                "gemeinsame": len(verbunden),
                "verbunden_mit": sorted(self._kennung[n] for n in verbunden),
                "ist_gegenstelle": kennung in self._gegenstellen,
            })
        return ergebnis

    def anker_heute(self) -> Dict[str, Dict[str, int]]:
        """Fuer jede eigene Gegenstelle: was die ANDEREN heute nehmen, um zu
        ihr zu kommen -- und aus wie vielen Linien."""
        heute = {}
        for kennung in self._gegenstellen:
            nr = self._index.get(kennung)
            if nr is None or not self._rein[nr]:
                continue
            heute[kennung] = {"rein_ppm": _median(self._rein[nr]),
                              "linien": len(self._rein[nr])}
        return heute


def rolle(rein_ppm: Optional[int], rein_linien: int,
          raus_ppm: Optional[int], raus_linien: int) -> str:
    """senke, quelle, ausgeglichen -- oder unklar, wenn zu wenig da ist."""
    if rein_ppm is None or raus_ppm is None \
            or rein_linien < ROLLE_MIN_LINIEN or raus_linien < ROLLE_MIN_LINIEN:
        return "unklar"
    if rein_ppm >= ROLLE_FAKTOR * raus_ppm \
            and rein_ppm - raus_ppm >= ROLLE_ABSTAND_PPM:
        return "senke"
    if raus_ppm >= ROLLE_FAKTOR * rein_ppm \
            and raus_ppm - rein_ppm >= ROLLE_ABSTAND_PPM:
        return "quelle"
    return "ausgeglichen"


def _taugt(k: Dict[str, Any], eigene_kennung: str) -> bool:
    alter = k.get("alter_tage")
    return (k.get("kennung") != eigene_kennung
            and not k.get("ist_gegenstelle")
            and int(k.get("kanaele") or 0) >= VORSCHLAG_MIN_KANAELE
            and int(k.get("kap_median") or 0) >= VORSCHLAG_MIN_KAP_MEDIAN
            and alter is not None and int(alter) >= VORSCHLAG_MIN_ALTER_TAGE)


def vorschlaege(knoten: Iterable[Dict[str, Any]], eigene_kennung: str,
                sortierung: str = "wege",
                anzahl: int = VORSCHLAG_ANZAHL) -> List[Dict[str, Any]]:
    """Die Kandidaten fuer einen neuen Kanal, die besten zuerst.

    wege        -- wer die meisten Knoten neu in Reichweite bringt
    senke       -- nur Senken, die deutlichste zuerst (verdienen)
    quelle      -- nur Quellen, die deutlichste zuerst (Nachschub)
    kapazitaet  -- die groessten zuerst
    """
    if sortierung not in SORTIERUNGEN:
        raise ValueError(f"unbekannte Sortierung: {sortierung}")
    kandidaten = [k for k in knoten if _taugt(k, eigene_kennung)]
    if sortierung == "wege":
        kandidaten = [k for k in kandidaten if k.get("neu_erreichbar")]
        schluessel = lambda k: (-int(k["neu_erreichbar"]),  # noqa: E731
                                -int(k.get("kapazitaet") or 0))
    elif sortierung in ("senke", "quelle"):
        kandidaten = [k for k in kandidaten if k.get("rolle") == sortierung]
        vorzeichen = 1 if sortierung == "senke" else -1
        schluessel = lambda k: -vorzeichen * (  # noqa: E731
            int(k["rein_ppm"]) - int(k["raus_ppm"]))
    else:
        schluessel = lambda k: -int(k.get("kapazitaet") or 0)  # noqa: E731
    return sorted(kandidaten, key=schluessel)[:max(0, int(anzahl))]


def anker(verlauf: List[Dict[str, Any]], netz_anker_ppm: int) -> Optional[int]:
    """Der Anker fuer eine Gegenstelle -- oder None (dann gilt das Netz).

    verlauf: die Messtage dieser Gegenstelle, der juengste zuerst.
    """
    tage = [int(z["rein_ppm"]) for z in verlauf[:ANKER_TAGE]
            if z.get("rein_ppm") is not None
            and int(z.get("linien") or 0) >= ANKER_MIN_LINIEN]
    if len(tage) < ANKER_MIN_TAGE:
        return None
    unten = int(netz_anker_ppm * ANKER_MINDESTENS_FAKTOR)
    oben = int(netz_anker_ppm * ANKER_HOECHSTENS_FAKTOR)
    return max(unten, min(oben, _median(tage)))
