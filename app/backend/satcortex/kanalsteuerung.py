"""Gebuehr und Hoechstbetrag je Kanal nach Fuellstand -- rechnen, nicht handeln.

DER ANLASS. Aus dem Betrieb, 30.09.2026: fuer einen Routing-Betrieb fehlten
Gebuehren je Kanal nach Fuellstand und ein Hoechstbetrag pro Zahlung. Die
bisherige Automatik setzte EINEN Satz fuer alle Kanaele -- den Netz-Median.

DIE REGEL. Wo viel auf deiner Seite liegt, darf es billig abfliessen; wo es
knapp wird, wird es teurer, damit der Kanal nicht ganz leerlaeuft. Die Mitte
ist der gemessene Netz-Median im Vier-Wochen-Band (gebuehren.vorschlag) --
dieselbe Zahl, die die Automatik bisher fuer alle Kanaele setzte.

    eigener Anteil   Stufe   Satz
    ab 80 %            1     Mittel x 0,5
    50 bis 80 %        2     Mittel
    20 bis 50 %        3     Mittel x 1,5
    unter 20 %         4     Mittel x 3

KEINE MOMENTAUFNAHMEN. Aus dem Betrieb: ein Schwall, der einen Kanal am Abend
fuer ein paar Minuten leert und gleich darauf zurueckfliesst, darf nichts
umstellen -- entschieden wird einmal am Tag oder alle drei Tage. Deshalb wird
der Fuellstand stuendlich gemessen und ueber 24 (bzw. 72) Stunden gemittelt; an
den Stufengrenzen gibt es fuenf Prozentpunkte Spiel; und je Kanal wird
hoechstens einmal pro Abstand geaendert. Andere Knoten nehmen zu haeufige
Kanal-Updates ohnehin nicht an.

ZWEI KANAELE ZUM SELBEN PARTNER, EIN PREIS. Aus dem Betrieb, 17.12.2026: zu
einem Partner mit einem vollen Kanal kam ein zweiter, leerer dazu. Die
Automatik haette den leeren auf Stufe 4 gesetzt, den vollen gelassen -- und
damit beide teuer gemacht: wer bei uns durch will, rechnet unter mehreren
Kanaelen zum selben Nachbarn mit dem TEUERSTEN, der den Betrag traegt
(LND v0.21.8-beta, routing/unified_edges.go, getEdgeNetwork). Ueber welchen
es dann laeuft, entscheiden wir selbst: BOLT 4 laesst die Wahl frei
("Non-strict Forwarding"), und LND nimmt einen, der passt. Fuer das Netz ist es also EIN
Weg, und er kann so viel, wie der vollste der Kanaele kann. Deshalb richtet
sich die Stufe aller nach dem vollsten (vorbild). Die Summe waere falsch: ein
voller kleiner und ein leerer grosser Kanal ergaeben zusammen "fast leer".

Diese Datei fasst nichts an. Sie liefert Zahlen und ob gehandelt werden soll;
das Setzen macht api.py ueber lnd.setze_gebuehren.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

# Untergrenze je Stufe und Faktor auf das Netz-Mittel. Stufe = Stelle + 1.
STUFEN = ((0.80, 0.5), (0.50, 1.0), (0.20, 1.5), (0.0, 3.0))
HYSTERESE = 0.05
HOECHSTSATZ_PPM = 10_000
# Unter so vielen ppm Abstand zum geltenden Satz wird nichts neu gesetzt --
# derselbe Wert wie bei der bisherigen Automatik (gebuehren.ABSTAND_PPM).
ABSTAND_PPM = 5

# Der Hoechstbetrag pro Zahlung: die Haelfte dessen, was auf deiner Seite
# ausgebbar ist, auf 10.000 sat abgerundet. So leert keine einzelne Zahlung
# den Kanal, und Absender versuchen keine Betraege, die ohnehin scheitern.
HB_ANTEIL = 0.5
HB_RASTER = 10_000
# Nie weniger als 1 % der Kapazitaet (mindestens 1.000 sat) -- ein
# Hoechstbetrag nahe null legte das Weiterleiten still.
HB_UNTERGRENZE_ANTEIL = 0.01
HB_UNTERGRENZE_SAT = 1_000
# Erst ab einem Viertel Abweichung neu setzen.
HB_ABWEICHUNG = 0.25

# Der Rabatt fuer den Rueckweg (03.12.2026): in Stufe 4 -- fast leer auf
# deiner Seite -- wird zusaetzlich die Gegenrichtung billiger. Ein negativer
# eingehender Satz auf genau diesem Kanal lockt Zahlungen HEREIN, und jede
# fuellt ihn wieder auf. Die Haelfte des Ankers: gross genug, dass der Weg
# ueber diesen Kanal sichtbar guenstiger wird, und so, dass eine
# Weiterleitung hinaus ueber einen Kanal der Stufe 2 (Anker x 1) noch die
# Haelfte einbringt. Ueber einen Kanal der Stufe 1 (Anker x 0,5) geht sie
# dann zum Nulltarif durch -- das ist der Preis fuers Auffuellen, und er ist
# kleiner als jedes Umschichten. Unter null rechnet LND nie (link.go).
EINGANG_RABATT_ANTEIL = 0.5
EINGANG_STUFE = 4

ABSTAENDE_TAGE = (1, 3)
# Ohne Messreihe kein Durchschnitt: erst wenn mindestens der halbe Abstand
# gemessen ist (stuendlich, also 12 Messungen fuer einen Tag, 36 fuer drei),
# fasst die Automatik einen Kanal an. Direkt nach dem Update oder bei einem
# neuen Kanal gaebe es sonst nur den Augenblick.
MESSUNGEN_JE_TAG = 24
MESSREIHE_ANTEIL = 0.5
# Der taegliche Lauf kommt nicht auf die Minute.
SPIEL_SEKUNDEN = 600


def stufe(anteil: float, bisher: Optional[int] = None) -> int:
    """Die Stufe fuer einen Anteil -- mit Spiel an den Grenzen der bisherigen."""
    roh = next((i + 1 for i, (ab, _) in enumerate(STUFEN) if anteil >= ab),
               len(STUFEN))
    if bisher is None or roh == bisher or not 1 <= bisher <= len(STUFEN):
        return roh
    unten = STUFEN[bisher - 1][0]
    oben = 1.0 if bisher == 1 else STUFEN[bisher - 2][0]
    if unten - HYSTERESE <= anteil < oben + HYSTERESE:
        return bisher
    return roh


def satz(anker_ppm: int, stufe_: int) -> int:
    """Der Satz einer Stufe, ausgerichtet am Netz-Mittel."""
    faktor = STUFEN[max(1, min(len(STUFEN), stufe_)) - 1][1]
    return max(0, min(HOECHSTSATZ_PPM, round(int(anker_ppm) * faktor)))


def hoechstbetrag(verfuegbar_sat: int, kapazitaet_sat: int,
                  grenze_sat: Optional[int]) -> int:
    """Der Hoechstbetrag pro Zahlung fuer diesen Fuellstand.

    Nie ueber LNDs Grenze -- max_htlc darf weder die Kapazitaet noch den
    ausgehandelten Hoechstwert in Bewegung uebersteigen
    (routing/localchans/manager.go, v0.21.3), sonst lehnt LND ab.
    """
    wert = int(max(0, verfuegbar_sat) * HB_ANTEIL) // HB_RASTER * HB_RASTER
    unten = max(HB_UNTERGRENZE_SAT, int(kapazitaet_sat * HB_UNTERGRENZE_ANTEIL))
    wert = max(unten, wert)
    if grenze_sat:
        wert = min(wert, int(grenze_sat))
    return wert


def faellig(zuletzt_s: Optional[int], jetzt_s: int, abstand_tage: int) -> bool:
    """Ob fuer diesen Kanal wieder entschieden werden darf."""
    if not zuletzt_s:
        return True
    return jetzt_s - int(zuletzt_s) >= int(abstand_tage) * 86_400 - SPIEL_SEKUNDEN


def messreihe_reicht(mittel: Optional[Dict[str, Any]], abstand_tage: int) -> bool:
    """Ob der Durchschnitt aus genug Messungen stammt, um danach zu handeln."""
    if not mittel:
        return False
    noetig = math.ceil(max(1, int(abstand_tage)) * MESSUNGEN_JE_TAG * MESSREIHE_ANTEIL)
    return int(mittel.get("messungen") or 0) >= noetig


def wahl(eintrag: Dict[str, Any], alle_automatik: bool) -> Tuple[str, str]:
    """Was fuer diesen Kanal gilt: (Gebuehr, Hoechstbetrag).

    Ohne eigene Wahl folgt ein Kanal dem Schalter fuer alle. Der
    Hoechstbetrag folgt dem Fuellstand, sobald die Gebuehr es tut -- es sei
    denn, er wurde ausdruecklich festgelegt.
    """
    gebuehr = eintrag.get("gebuehr") or ("automatik" if alle_automatik else "fest")
    hoechst = eintrag.get("hoechstbetrag") or (
        "fuellstand" if gebuehr == "automatik" else "fest")
    return gebuehr, hoechst


def geschwister(kanal: Dict[str, Any], kanaele: List[Dict[str, Any]],
                eintraege: Dict[str, Dict[str, Any]],
                alle_automatik: bool) -> List[Dict[str, Any]]:
    """Die ANDEREN Kanaele zur selben Gegenstelle, deren Gebuehr die
    Automatik fuehrt. Ein Kanal auf "fest" gehoert nicht dazu: sein Preis ist
    entschieden, und niemand anders richtet sich nach ihm."""
    kennung = kanal.get("kennung")
    if not kennung:
        return []
    return [k for k in kanaele
            if k.get("kennung") == kennung and k.get("punkt") != kanal.get("punkt")
            and wahl(eintraege.get(k.get("punkt") or "") or {},
                     alle_automatik)[0] == "automatik"]


def vorbild(kanal: Dict[str, Any], kanaele: List[Dict[str, Any]],
            mittel: Dict[str, Dict[str, Any]],
            eintraege: Dict[str, Dict[str, Any]], alle_automatik: bool,
            abstand_tage: int) -> Optional[Dict[str, Any]]:
    """Wonach sich die Stufe richtet, wenn es mehrere Kanaele zur selben
    Gegenstelle gibt: {anteil, stufe} des vollsten -- oder None, wenn dieser
    Kanal fuer sich steht.

    "stufe" ist dessen bisherige: das Spiel an den Grenzen muss fuer alle
    dasselbe sein, sonst laegen sie knapp an der Grenze wieder auseinander.
    Wer noch keine Messreihe hat, gibt nichts vor.

    Die Eintraege muessen die von VOR dem Lauf sein. Sonst richtete sich der
    zweite Kanal nach einer Stufe, die der erste eben erst bekommen hat.
    """
    andere = geschwister(kanal, kanaele, eintraege, alle_automatik)
    if not andere:
        return None
    gemessen = [(float(mittel[n]["anteil"]), k.get("punkt") or "")
                for k in [kanal, *andere]
                for n in [k.get("nummer") or ""]
                if messreihe_reicht(mittel.get(n), abstand_tage)]
    if not gemessen:
        return None
    anteil, punkt = max(gemessen)
    return {"anteil": anteil,
            "stufe": (eintraege.get(punkt) or {}).get("stufe")}


def eingang(anker_ppm: Optional[int], stufe_: int) -> Optional[int]:
    """Der eingehende Satz fuer diese Stufe: negativ in Stufe 4, sonst 0.

    Nie ueber null: positive eingehende Saetze nimmt LND nur mit
    accept-positive-inbound-fees an, und aeltere Knoten scheitern an ihnen.
    """
    if anker_ppm is None:
        return None
    if stufe_ != EINGANG_STUFE:
        return 0
    return -min(HOECHSTSATZ_PPM, int(int(anker_ppm) * EINGANG_RABATT_ANTEIL))


def planen(kanal: Dict[str, Any], mittel: Optional[Dict[str, Any]],
           anker_ppm: Optional[int], eintrag: Dict[str, Any],
           jetzt_ppm: Optional[int],
           jetzt_hoechstbetrag_sat: Optional[int],
           jetzt_eingang_ppm: Optional[int] = None,
           vorbild_: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Was die Automatik fuer diesen Kanal setzen wuerde -- und ob.

    mittel ist der Durchschnitt ueber den Abstand ({anteil, verfuegbar});
    fehlt er (noch keine Messreihe), zaehlt der Augenblick -- das taugt fuer
    die Vorschau, gehandelt wird so nie (messreihe_reicht).

    jetzt_eingang_ppm ist der geltende eingehende Satz (Gebuehrenbericht);
    None heisst unbekannt und wird wie "kein Rabatt" behandelt -- einen
    Rabatt von null muss man nicht setzen, einen fehlenden schon.

    vorbild_ ist der vollste Kanal zur selben Gegenstelle (siehe vorbild):
    Stufe, Satz und Rabatt richten sich dann nach ihm. Der Hoechstbetrag
    nicht -- der sagt, was GENAU DIESER Kanal tragen kann.
    """
    anteil = float(mittel["anteil"]) if mittel else float(kanal.get("anteil_hier") or 0)
    verfuegbar = int(mittel["verfuegbar"]) if mittel else int(kanal.get("verfuegbar") or 0)
    st = (stufe(anteil, eintrag.get("stufe")) if vorbild_ is None
          else stufe(vorbild_["anteil"], vorbild_["stufe"]))
    ppm = satz(anker_ppm, st) if anker_ppm is not None else None
    hb = hoechstbetrag(verfuegbar, int(kanal.get("kapazitaet") or 0),
                       kanal.get("hinaus_hoechstens"))
    gebuehr_handeln = ppm is not None and (
        jetzt_ppm is None or abs(ppm - int(jetzt_ppm)) >= ABSTAND_PPM)
    hb_handeln = (not jetzt_hoechstbetrag_sat
                  or abs(hb - int(jetzt_hoechstbetrag_sat))
                  > HB_ABWEICHUNG * int(jetzt_hoechstbetrag_sat))
    rein = eingang(anker_ppm, st)
    rein_jetzt = int(jetzt_eingang_ppm or 0)
    eingang_handeln = rein is not None and abs(rein - rein_jetzt) >= ABSTAND_PPM
    return {"stufe": st, "satz_ppm": ppm, "hoechstbetrag_sat": hb,
            "anteil": round(anteil, 3), "gemeinsam": vorbild_ is not None,
            "gebuehr_handeln": gebuehr_handeln,
            "hoechstbetrag_handeln": hb_handeln,
            "eingang_ppm": rein, "eingang_handeln": eingang_handeln}
