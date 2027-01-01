"""Was die Miner geleistet haben -- mitgeschrieben, denn der Pool vergisst es.

Der Pool (mining.py) nennt zu jedem Geraet Zaehler: wie viel Arbeit, wie viele
Shares, der beste. Sie beginnen bei null, sobald das Geraet sich neu verbindet
oder der Dienst neu startet. Hier wird alle paar Sekunden nachgesehen und der
ZUWACHS gebucht -- je Geraet und Abschnitt von zehn Minuten.

Was dabei stimmen muss:
  * nichts doppelt. Der zuletzt gelesene Stand der Zaehler liegt in derselben
    Transaktion wie die Buchung (store.mining_buchen). Startet die Anwendung
    neu, waehrend der Pool weiterlaeuft, rechnet sie genau dort weiter.
  * nichts verloren. War die Anwendung eine Stunde weg, steckt diese Stunde
    im naechsten Zuwachs. Er wird auf die Abschnitte dazwischen verteilt und
    nicht als Spitze in den letzten geschrieben.

Alle Leistungen auf der Seite kommen aus angenommenen Shares: Summe der
Schwierigkeiten mal 2^32, geteilt durch die Zeit. Das ist eine Schaetzung --
ein Share ist Zufall --, und sie wird mit der Zahl der Shares genauer: bei
sechs in der Minute nach zehn Minuten auf gut ein Zehntel.
"""
from __future__ import annotations

import logging
import threading
from collections import deque
from typing import Any, Deque, Dict, List, Optional, Tuple

log = logging.getLogger(__name__)

ABSCHNITT = 600
VERSUCHE = 2 ** 32
# So lange schaut "jetzt" zurueck.
FENSTER = 600
# Vorher ist es keine Messung, sondern ein Wuerfelwurf.
SHARES_MINDESTENS = 5
MESSUNG_SPAETESTENS = 300
# Sechs Shares in der Minute sind der Plan. Fuenf Minuten ganz ohne: entweder
# ist das Geraet weg, ohne sich abzumelden -- der Pool bemerkt das von sich aus
# nicht --, oder es rechnet nicht.
STILL_NACH = 300
# Zwischen zwei Durchgaengen liegen sonst Sekunden. War es mehr, wird verteilt.
LUECKE = 60
SICHERN_ALLE = 60
# Bleibt EINE Antwort aus, gilt noch die vorige -- sonst verschwaenden bei
# jedem Aussetzer alle Geraete kurz von der Seite.
STAND_GILT = 30
# Welche Zeitraeume die Seite zeigt, und in welchen Schritten.
ZEITRAEUME = {24: 600, 168: 3600, 720: 21600}
AUFBEWAHRUNG_TAGE = 400
# Ein Geraet, das so lange weg ist, steht nicht mehr in der Liste. In den
# Summen des Pools bleibt, was es geleistet hat.
LISTE_TAGE = 30

Zuwachs = Dict[str, Any]


def zuwachs(alt: Optional[Dict[str, Any]], neu: Dict[str, Any]) -> Zuwachs:
    """Was ein Kanal seit dem letzten Mal geliefert hat.

    Ein Zaehler, der kleiner geworden ist, gehoert zu einem neuen Kanal mit
    alter Nummer: dann zaehlt alles.
    """
    if (alt is None or alt["name"] != neu["name"]
            or neu["angenommen"] < alt["angenommen"]
            or neu["abgelehnt"] < alt["abgelehnt"]
            or neu["arbeit"] < alt["arbeit"]):
        alt = {"arbeit": 0.0, "angenommen": 0, "abgelehnt": 0, "gruende": {},
               "bloecke": 0}
    gruende = {g: n - alt["gruende"].get(g, 0)
               for g, n in neu["gruende"].items()}
    return {
        "arbeit": neu["arbeit"] - alt["arbeit"],
        "angenommen": neu["angenommen"] - alt["angenommen"],
        "abgelehnt": neu["abgelehnt"] - alt["abgelehnt"],
        "gruende": {g: n for g, n in gruende.items() if n > 0},
        "bloecke": max(0, neu["bloecke"] - alt["bloecke"]),
        "beste": neu["beste"],
    }


def verteile(von: float, bis: float, arbeit: float, angenommen: int,
             abgelehnt: int) -> List[Tuple[int, float, int, int]]:
    """Einen Zuwachs auf die Abschnitte legen, ueber die er entstanden ist.

    Die Summen bleiben genau: was beim Teilen der ganzen Zahlen uebrig ist,
    kommt in den letzten Abschnitt.
    """
    letzter = int(bis) // ABSCHNITT * ABSCHNITT
    if bis - von <= LUECKE:
        return [(letzter, arbeit, angenommen, abgelehnt)]
    teile: List[Tuple[int, float, int, int]] = []
    rest_an, rest_ab = angenommen, abgelehnt
    ab = int(von) // ABSCHNITT * ABSCHNITT
    while ab < letzter:
        anteil = (min(bis, ab + ABSCHNITT) - max(von, ab)) / (bis - von)
        an, weg = int(angenommen * anteil), int(abgelehnt * anteil)
        rest_an, rest_ab = rest_an - an, rest_ab - weg
        teile.append((ab, arbeit * anteil, an, weg))
        ab += ABSCHNITT
    anteil = (bis - max(von, letzter)) / (bis - von)
    return teile + [(letzter, arbeit * anteil, rest_an, rest_ab)]


def _leer(jetzt: float) -> Dict[str, Any]:
    return {"erst_s": int(jetzt), "zuletzt_s": None, "beste": 0.0,
            "beste_s": None, "angenommen": 0, "abgelehnt": 0, "arbeit": 0.0,
            "bloecke": 0, "gruende": {}}


class Miningbuch:
    """Der laufende Stand. Ein Faden schreibt, die Anfragen der Seite lesen."""

    def __init__(self, ablage: Any) -> None:
        self._ablage = ablage
        self._sperre = threading.RLock()
        merker = ablage.mining_merker() or {}
        # Wann zuletzt gelesen wurde, und was die Zaehler da sagten.
        self._zeit: Optional[float] = merker.get("zeit")
        self._kanaele: Dict[str, Dict[str, Any]] = merker.get("kanaele") or {}
        self._geraete: Dict[str, Dict[str, Any]] = ablage.mining_geraete()
        self._offen: Dict[Tuple[int, str], List[float]] = {}
        self._gesichert = 0.0
        # Seit wann ein Geraet ohne Unterbrechung da ist, und was es in den
        # letzten Minuten geliefert hat -- nur fuer "jetzt".
        self._seit: Dict[str, float] = {}
        self._fenster: Deque[Tuple[float, str, float, int]] = deque()
        self._stand: Optional[Dict[str, Any]] = None
        self._stand_zeit: Optional[float] = None

    # ── Schreiben ──────────────────────────────────────────────────────────

    def nimm(self, stand: Optional[Dict[str, Any]],
             jetzt: float) -> List[Dict[str, Any]]:
        """Ein Durchgang. Gibt zurueck, wer seit dem letzten einen Block
        gefunden hat."""
        with self._sperre:
            if stand is None:
                if jetzt - (self._stand_zeit or 0.0) > STAND_GILT:
                    self._stand = None
                return []
            self._stand, self._stand_zeit = stand, jetzt
            gestartet = jetzt - stand["laufzeit"]
            vorher = self._kanaele
            von = gestartet if self._zeit is None else self._zeit
            if self._zeit is None or gestartet > self._zeit:
                # Der Pool ist seither neu gestartet und zaehlt von vorn.
                vorher, von = {}, gestartet
            # Eine zurueckgestellte Uhr darf keine negative Zeit ergeben.
            von = min(von, jetzt)
            waren_da = {k["name"] for k in vorher.values()}
            funde = self._buche(stand["kanaele"], vorher, waren_da, von, jetzt)
            self._zeit = jetzt
            self._kanaele = {k["nummer"]: k for k in stand["kanaele"]}
            while self._fenster and self._fenster[0][0] <= jetzt - FENSTER:
                self._fenster.popleft()
            if funde or jetzt - self._gesichert >= SICHERN_ALLE:
                self.sichere(jetzt)
            return funde

    def _buche(self, kanaele: List[Dict[str, Any]],
               vorher: Dict[str, Dict[str, Any]], waren_da: set, von: float,
               jetzt: float) -> List[Dict[str, Any]]:
        funde: List[Dict[str, Any]] = []
        luecke = jetzt - von > LUECKE
        da = {k["name"] for k in kanaele}
        for weg in set(self._seit) - da:
            del self._seit[weg]
        for name in da:
            if name not in self._seit or name not in waren_da or luecke:
                self._seit[name] = jetzt if luecke else von
                self._fenster = deque(
                    e for e in self._fenster if e[1] != name)
        for kanal in kanaele:
            name = kanal["name"]
            neu = zuwachs(vorher.get(kanal["nummer"]), kanal)
            alt = self._geraete.get(name) or _leer(von)
            gruende = dict(alt["gruende"])
            for grund, anzahl in neu["gruende"].items():
                gruende[grund] = gruende.get(grund, 0) + anzahl
            besser = neu["beste"] > alt["beste"]
            self._geraete[name] = {
                **alt,
                "zuletzt_s": (int(jetzt) if neu["angenommen"]
                              else alt["zuletzt_s"]),
                "beste": neu["beste"] if besser else alt["beste"],
                "beste_s": int(jetzt) if besser else alt["beste_s"],
                "angenommen": alt["angenommen"] + neu["angenommen"],
                "abgelehnt": alt["abgelehnt"] + neu["abgelehnt"],
                "arbeit": alt["arbeit"] + neu["arbeit"],
                "bloecke": alt["bloecke"] + neu["bloecke"],
                "gruende": gruende,
            }
            if neu["bloecke"]:
                funde.append({"name": name, "anzahl": neu["bloecke"]})
            if not (neu["angenommen"] or neu["abgelehnt"]):
                continue
            if not luecke:
                self._fenster.append((jetzt, name, neu["arbeit"],
                                      neu["angenommen"]))
            for ab, arbeit, an, weg in verteile(
                    von, jetzt, neu["arbeit"], neu["angenommen"],
                    neu["abgelehnt"]):
                bisher = self._offen.get((ab, name), [0.0, 0, 0])
                self._offen[(ab, name)] = [bisher[0] + arbeit,
                                           bisher[1] + an, bisher[2] + weg]
        return funde

    def halte_an(self, jetzt: float) -> None:
        """Mining ist aus: sichern, und niemand ist mehr verbunden."""
        with self._sperre:
            self._stand = None
            self._seit = {}
            self.sichere(jetzt)

    def sichere(self, jetzt: float) -> None:
        """Alles Offene in die Datenbank, zusammen mit dem Zaehlerstand, zu
        dem es gehoert. Schlaegt das fehl, bleibt es offen."""
        with self._sperre:
            if self._zeit is None:
                return
            self._ablage.mining_buchen(
                [(ab, name, *w) for (ab, name), w in self._offen.items()],
                self._geraete, {"zeit": self._zeit, "kanaele": self._kanaele})
            self._gesichert = jetzt
            if self._ablage.verfuegbar:
                self._offen = {}
                return
            # Ohne Datenbank bleibt es im Speicher, so weit die Seite
            # zurueckschaut -- nach einem Neustart ist es weg.
            grenze = jetzt - max(ZEITRAEUME) * 3600
            self._offen = {k: w for k, w in self._offen.items()
                           if k[0] >= grenze}

    # ── Lesen ──────────────────────────────────────────────────────────────

    def _zeilen(self, seit: int) -> List[Tuple[int, str, float, int, int]]:
        """Gebuchtes und noch Offenes ab diesem Abschnitt."""
        return (self._ablage.mining_zeiten(seit)
                + [(ab, name, w[0], int(w[1]), int(w[2]))
                   for (ab, name), w in self._offen.items() if ab >= seit])

    def _jetzt(self, name: str, jetzt: float) -> Optional[float]:
        """Die Leistung der letzten Minuten -- oder None: noch keine Messung."""
        seit = self._seit.get(name)
        if seit is None:
            return None
        spanne = min(FENSTER, jetzt - seit)
        teile = [e for e in self._fenster
                 if e[1] == name and e[0] > jetzt - FENSTER]
        if spanne <= 0 or (sum(e[3] for e in teile) < SHARES_MINDESTENS
                           and spanne < MESSUNG_SPAETESTENS):
            return None
        return sum(e[2] for e in teile) * VERSUCHE / spanne

    @staticmethod
    def _schnitt(arbeit: float, jetzt: float, ab: float,
                 erst: float) -> Optional[float]:
        """Der Schnitt seit `ab` -- oder seit es das Geraet gibt."""
        spanne = jetzt - max(ab, erst)
        return arbeit * VERSUCHE / spanne if spanne >= ABSCHNITT else None

    def uebersicht(self, jetzt: float) -> Dict[str, Any]:
        """Der Pool und jedes Geraet, so wie die Seite sie zeigt."""
        with self._sperre:
            stunde = int(jetzt - 3600) // ABSCHNITT * ABSCHNITT
            tag = int(jetzt - 86400) // ABSCHNITT * ABSCHNITT
            je: Dict[str, List[float]] = {}
            for ab, name, arbeit, an, weg in self._zeilen(tag):
                s = je.setdefault(name, [0.0, 0.0, 0, 0])
                s[0] += arbeit if ab >= stunde else 0.0
                s[1] += arbeit
                s[2] += an
                s[3] += weg
            kanaele: Dict[str, List[Dict[str, Any]]] = {}
            for k in (self._stand or {}).get("kanaele", []):
                kanaele.setdefault(k["name"], []).append(k)
            geraete = [self._geraet(name, g, kanaele.get(name, []),
                                    je.get(name, [0.0, 0.0, 0, 0]), jetzt,
                                    stunde, tag)
                       for name, g in self._geraete.items()]
        # Nach dem Tagesschnitt und nicht nach dem letzten Share: danach
        # tauschten zwei Miner alle paar Sekunden den Platz.
        geraete.sort(key=lambda g: (
            {"aktiv": 0, "still": 1}.get(g["zustand"], 2),
            -(g["tag"] or 0.0), g["name"]))
        grenze = jetzt - LISTE_TAGE * 86400
        sichtbar = [g for g in geraete if g["zustand"] != "weg"
                    or (g["zuletzt"] or 0) >= grenze]
        return {"pool": {**self._summe(geraete), "geraete": len(sichtbar)},
                "geraete": sichtbar}

    def _geraet(self, name: str, g: Dict[str, Any],
                kanaele: List[Dict[str, Any]], summen: List[float],
                jetzt: float, stunde: int, tag: int) -> Dict[str, Any]:
        seit = self._seit.get(name)
        ruhe = jetzt - max(g["zuletzt_s"] or 0, seit or 0)
        zustand = ("weg" if not kanaele
                   else "still" if ruhe >= STILL_NACH else "aktiv")
        return {
            "name": name,
            "zustand": zustand,
            "verbindungen": len(kanaele),
            "jetzt": self._jetzt(name, jetzt) if kanaele else None,
            "stunde": self._schnitt(summen[0], jetzt, stunde, g["erst_s"]),
            "tag": self._schnitt(summen[1], jetzt, tag, g["erst_s"]),
            "angenommen_tag": int(summen[2]),
            "abgelehnt_tag": int(summen[3]),
            "angenommen": g["angenommen"],
            "abgelehnt": g["abgelehnt"],
            "gruende": g["gruende"],
            "beste": g["beste"],
            "beste_zeit": g["beste_s"],
            "zuletzt": g["zuletzt_s"],
            "seit": int(seit) if seit is not None and kanaele else None,
            "bloecke": g["bloecke"],
            "schwierigkeit": max((k["schwierigkeit"] for k in kanaele),
                                 default=None),
            # Meist keine oder eine. Mehrere, wenn zwei Miner denselben Namen
            # tragen -- dann zaehlt jede.
            "adressen": sorted({k["adresse"] for k in kanaele
                                if k["adresse"]}),
        }

    @staticmethod
    def _summe(geraete: List[Dict[str, Any]]) -> Dict[str, Any]:
        def addiere(feld: str) -> Optional[float]:
            werte = [g[feld] for g in geraete if g[feld] is not None]
            return sum(werte) if werte else None

        gruende: Dict[str, int] = {}
        for g in geraete:
            for grund, anzahl in g["gruende"].items():
                gruende[grund] = gruende.get(grund, 0) + anzahl
        beste = max(geraete, key=lambda g: g["beste"], default=None)
        da = [g for g in geraete if g["zustand"] != "weg"]
        return {
            "jetzt": addiere("jetzt"),
            "stunde": addiere("stunde"),
            "tag": addiere("tag"),
            # Wie viele verbundene Geraete in "jetzt" noch fehlen.
            "ungemessen": sum(g["jetzt"] is None for g in da),
            "aktiv": sum(g["zustand"] == "aktiv" for g in geraete),
            "angenommen_tag": sum(g["angenommen_tag"] for g in geraete),
            "abgelehnt_tag": sum(g["abgelehnt_tag"] for g in geraete),
            "angenommen": sum(g["angenommen"] for g in geraete),
            "abgelehnt": sum(g["abgelehnt"] for g in geraete),
            "gruende": gruende,
            "beste": beste["beste"] if beste else 0.0,
            "beste_zeit": beste["beste_zeit"] if beste else None,
            "beste_von": beste["name"] if beste and beste["beste"] else None,
        }

    def dienst(self) -> Optional[Dict[str, Any]]:
        """Was der Pool zuletzt ueber sich selbst sagte -- oder None."""
        with self._sperre:
            if self._stand is None:
                return None
            return {k: self._stand[k]
                    for k in ("bereit", "grund", "meldung", "laufzeit")}

    def seit(self) -> Optional[int]:
        """Wann der erste Miner kam -- oder None: noch nie einer."""
        with self._sperre:
            return min((g["erst_s"] for g in self._geraete.values()),
                       default=None)

    def verlauf(self, jetzt: float, stunden: int) -> Optional[Dict[str, Any]]:
        """Die Leistung ueber die Zeit, lueckenlos: wo nichts ankam, steht 0.
        Der laufende Abschnitt fehlt, er ist noch nicht voll."""
        schritt = ZEITRAEUME[stunden]
        ende = int(jetzt) // ABSCHNITT * ABSCHNITT
        beginn = ende - stunden * 3600
        with self._sperre:
            zeilen = [z for z in self._zeilen(beginn) if z[0] < ende]
        if not zeilen:
            return None
        erster = min(z[0] for z in zeilen)
        # Der allererste Miner kommt selten genau auf einem Abschnitt. Durch
        # volle zehn Minuten geteilt, begaenne die Kurve mit einem Anlauf, den
        # es nicht gab (gesehen am 01.01.2027).
        seit = self.seit()
        if seit is not None and erster < seit < erster + ABSCHNITT:
            if erster + ABSCHNITT - seit >= MESSUNG_SPAETESTENS:
                erster = seit
            else:
                # Ein paar Shares sind noch keine Messung.
                zeilen = [z for z in zeilen if z[0] != erster]
                erster += ABSCHNITT
        if erster >= ende:
            return None
        # Von hinten gezaehlt: so ist der juengste Schritt immer ein ganzer.
        anzahl = -(-(ende - erster) // schritt)
        arbeit = [0.0] * anzahl
        for ab, _, a, _, _ in zeilen:
            arbeit[anzahl - 1 - (ende - 1 - ab) // schritt] += a
        # Der aelteste Schritt ist womoeglich nur ein Teil -- und wird auch
        # nur durch diesen geteilt.
        dauer = [schritt] * anzahl
        dauer[0] = (ende - erster) - (anzahl - 1) * schritt
        return {"ab": ende - anzahl * schritt, "schritt": schritt,
                "werte": [round(a * VERSUCHE / d)
                          for a, d in zip(arbeit, dauer)]}
