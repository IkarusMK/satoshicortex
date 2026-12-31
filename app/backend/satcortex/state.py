"""Zustand der Ersteinrichtung.

Der Assistent darf jederzeit unterbrochen werden -- Browser zu, Geraet neu
gestartet, egal. Deshalb liegt der Fortschritt auf der Platte und nicht im
Speicher.
"""
from __future__ import annotations

import json
import os
import threading
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from . import storage
from typing import Dict, Iterator, List, Optional


class Schritt(str, Enum):
    WILLKOMMEN = "willkommen"
    SPEICHER = "speicher"
    LEISTUNG = "leistung"
    NETZ = "netz"
    KONTO = "konto"
    FERTIG = "fertig"


REIHENFOLGE: List[Schritt] = [
    Schritt.WILLKOMMEN,
    Schritt.SPEICHER,
    Schritt.LEISTUNG,
    Schritt.NETZ,
    Schritt.KONTO,
    Schritt.FERTIG,
]

TITEL: Dict[Schritt, str] = {
    Schritt.WILLKOMMEN: "Willkommen",
    Schritt.SPEICHER: "Speicherplatz",
    Schritt.LEISTUNG: "Leistung",
    Schritt.NETZ: "Netz und Teilnahme",
    Schritt.KONTO: "Dein Konto",
    Schritt.FERTIG: "Fertig",
}


@dataclass
class Einrichtung:
    schritt: Schritt = Schritt.WILLKOMMEN
    antworten: Dict = field(default_factory=dict)
    abgeschlossen_am: Optional[str] = None
    # Was beim Abschliessen gewaehlt wurde. Vorher ging das nur in die
    # Konfigurationsdatei -- wer die spaeter erneuern wollte, hatte die Werte
    # nicht mehr und musste die ganze Einrichtung wiederholen.
    knotenwahl: Dict = field(default_factory=dict)
    # Wohin die Kanalsicherung geht -- URL und Benutzer. Das Passwort steht
    # NICHT hier: diese Datei ist fuer die Gruppe lesbar, weil die Dienste
    # sie brauchen. Es liegt in sicherung.pass mit 0600.
    sicherungsziel: Dict = field(default_factory=dict)
    # Ob der Nachrichten-Feed laeuft, welche Quellen und wie eng gefiltert
    # wird. AUS, solange hier nichts steht: eine frische Installation, die
    # von sich aus dreissig Verlage anruft, ist ein Uebergriff -- auch ueber
    # Tor. Der Nutzer schaltet ihn ein, nicht wir.
    nachrichtenwahl: Dict = field(default_factory=dict)
    # Wie die Wallet nach einem Neustart wieder aufgeht -- "aus", "merken"
    # oder "datei". Hier steht die WAHL, nie ein Geheimnis: bei "datei" liegt
    # das Passwort in LNDs eigener Entsperrdatei, bei "merken" nur im
    # Arbeitsspeicher dieser Anwendung, bei "aus" nirgends. Dass jemand die
    # Bequemlichkeit gewaehlt hat, ist selbst kein Geheimnis.
    walletwahl: Dict = field(default_factory=dict)
    # Die Kennung dieses Knotens -- sein oeffentlicher Schluessel, 66
    # Zeichen. KEIN Geheimnis: er steht im Lightning-Netz, jeder Knoten
    # kennt ihn. Er steht hier, damit die Anwendung nach einer
    # Wiederherstellung selbst sagen kann, ob es derselbe Knoten ist.
    #
    # Aus dem Betrieb, 11.09.2026, nach der Probe: die Kennung war vorher nicht
    # notiert worden. Dass man sie sich von Hand notieren sollte, war unser
    # Versaeumnis -- die Anwendung kennt sie ohnehin.
    knotenausweis: Dict = field(default_factory=dict)
    # Ob die Gebuehren dem Netz folgen sollen, und was dabei zuletzt gesetzt
    # wurde. AUS, solange hier nichts steht -- eine Automatik, die ungefragt
    # an den Gebuehren eines Knotens dreht, auf dem fremdes Geld unterwegs
    # ist, waere genau die Art Ueberraschung, die hier nichts zu suchen hat.
    # Der Nutzer schaltet sie ein, nicht wir.
    gebuehrenwahl: Dict = field(default_factory=dict)
    # Externe Wallets (Zeus): welche Geraete verbunden sind, mit Name, Stufe,
    # Weg und Wurzelkennung -- und ob der Onion-Dienst dafuer stehen soll.
    # NIE der Schluessel selbst: der wird einmal angezeigt und dann
    # vergessen. Diese Datei ist fuer die Gruppe lesbar.
    fernzugang: Dict = field(default_factory=dict)
    # Electrum fuer BitBoxApp und Trezor Suite (seit dem 28.09.2026): ob der
    # Server laufen soll, und welche Konten angemeldet sind -- mit dem Namen
    # ihrer Nur-Lese-Wallet in Core. NIE der Kontoschluessel: der verraet
    # jede Adresse des Kontos, und diese Datei ist fuer die Gruppe lesbar.
    # Er liegt in Cores Wallet, und nur dort.
    electrumwahl: Dict = field(default_factory=dict)
    # Der eigene Name des Mining-Pools (seit dem 31.12.2026). Ob Mining laeuft,
    # steht nicht hier, sondern in der Freigabe des Dienstes (services.py).
    miningwahl: Dict = field(default_factory=dict)

    # ------------------------------------------------------------ Ablauf
    @property
    def index(self) -> int:
        return REIHENFOLGE.index(self.schritt)

    @property
    def fertig(self) -> bool:
        """Steht der Nutzer auf dem letzten Schritt?

        NICHT zu verwechseln mit "eingerichtet". Der letzte Schritt ist die
        Zusammenfassung MIT dem Knopf, der die Einrichtung ausloest -- man ist
        also zwangslaeufig hier, BEVOR etwas passiert ist. Genau diese
        Verwechslung hat den Assistenten unbenutzbar gemacht: die Sperre gegen
        doppelte Einrichtung prueft auf "fertig" und griff damit, sobald man
        die Seite mit dem Knopf ueberhaupt erreichte.
        """
        return self.schritt is Schritt.FERTIG

    @property
    def eingerichtet(self) -> bool:
        """Wurde die Einrichtung tatsaechlich durchgefuehrt?"""
        return self.abgeschlossen_am is not None

    def naechster(self) -> Schritt:
        if self.fertig:
            return Schritt.FERTIG
        return REIHENFOLGE[self.index + 1]

    def weiter(self, antworten: Optional[Dict] = None) -> Schritt:
        if antworten:
            self.antworten[self.schritt.value] = antworten
        self.schritt = self.naechster()
        return self.schritt

    def als_eingerichtet_markieren(self) -> None:
        """Setzt den Zeitstempel -- ausschliesslich, wenn wirklich
        eingerichtet wurde. Blaettern allein reicht dafuer nicht."""
        if not self.abgeschlossen_am:
            self.abgeschlossen_am = datetime.now(timezone.utc).isoformat()

    def zurueck(self) -> Schritt:
        """Zurueckblaettern -- solange nicht eingerichtet wurde.

        Auf der Zusammenfassung muss Zurueckblaettern moeglich bleiben: dort
        korrigiert man seine Wahl, bevor man ausloest.
        """
        if self.index > 0 and not self.eingerichtet:
            self.schritt = REIHENFOLGE[self.index - 1]
        return self.schritt

    def to_dict(self) -> Dict:
        return {
            "schritt": self.schritt.value,
            "titel": TITEL[self.schritt],
            "nummer": self.index + 1,
            "von": len(REIHENFOLGE),
            "fertig": self.fertig,
            "antworten": self.antworten,
            "abgeschlossen_am": self.abgeschlossen_am,
            "knotenwahl": self.knotenwahl,
            "sicherungsziel": self.sicherungsziel,
            "schritte": [
                {"name": s.value, "titel": TITEL[s], "erledigt": i < self.index}
                for i, s in enumerate(REIHENFOLGE)
            ],
        }


# Ein Schloss je DATEI, nicht je Ablage-Objekt: wer zwei Ablagen auf dieselbe
# Datei oeffnet, soll trotzdem nacheinander schreiben. RLock, weil ein
# merke_* innerhalb von aendern() keinen Faden gegen sich selbst sperren darf.
_SCHLOESSER: Dict[str, threading.RLock] = {}
_SCHLOESSER_SPERRE = threading.Lock()


def _schloss_fuer(datei: Path) -> threading.RLock:
    schluessel = str(Path(datei).resolve())
    with _SCHLOESSER_SPERRE:
        return _SCHLOESSER.setdefault(schluessel, threading.RLock())


class Ablage:
    """Liest und schreibt den Fortschritt -- atomar, damit ein Absturz
    mitten im Schreiben keinen halben Zustand hinterlaesst.

    DURCHSICHT VOM 02.12.2026: atomar war das Schreiben, nicht der Weg dahin.
    Jedes merke_* las die ganze Datei, aenderte EIN Feld und schrieb die
    ganze Datei zurueck. Liefen zwei davon zugleich -- die Electrum-Suche,
    die Gebuehrenautomatik und die Oberflaeche schreiben aus verschiedenen
    Faeden --, schrieb der spaetere seine alte Abschrift zurueck, und die
    Wahl des frueheren war weg. Seitdem geht jedes Aendern durch aendern():
    lesen, aendern, schreiben unter einem Schloss.
    """

    def __init__(self, verzeichnis: str) -> None:
        self.pfad = Path(verzeichnis)
        storage.lege_ablage_an(str(self.pfad))
        self.datei = self.pfad / "einrichtung.json"
        self._schloss = _schloss_fuer(self.datei)

    @contextmanager
    def aendern(self) -> Iterator[Einrichtung]:
        """Lesen, aendern, schreiben -- als EIN Schritt.

        Wirft der Block, wird nichts geschrieben: ein abgewiesener Wunsch
        hinterlaesst die Datei, wie sie war.
        """
        with self._schloss:
            e = self.laden()
            yield e
            self.speichern(e)

    def laden(self) -> Einrichtung:
        if not self.datei.exists():
            return Einrichtung()
        try:
            roh = json.loads(self.datei.read_text(encoding="utf-8"))
            # Gueltiges JSON ist noch kein Objekt: "null", "42" und "[]"
            # kommen hier unbeschadet durch und lassen dann roh.get() mit
            # einem AttributeError durchschlagen -- der unten NICHT gefangen
            # wird. Befund vom 22.09.2026. Eine kaputte Zustandsdatei soll
            # zum Neuanfang fuehren, nicht zum Absturz beim Start.
            if not isinstance(roh, dict):
                raise ValueError("Zustandsdatei ist kein Objekt")
            return Einrichtung(
                schritt=Schritt(roh.get("schritt", Schritt.WILLKOMMEN.value)),
                antworten=roh.get("antworten", {}),
                abgeschlossen_am=roh.get("abgeschlossen_am"),
                knotenwahl=roh.get("knotenwahl", {}),
                sicherungsziel=roh.get("sicherungsziel", {}),
                nachrichtenwahl=roh.get("nachrichtenwahl", {}),
                walletwahl=roh.get("walletwahl", {}),
                knotenausweis=roh.get("knotenausweis", {}),
                gebuehrenwahl=roh.get("gebuehrenwahl", {}),
                fernzugang=roh.get("fernzugang", {}),
                electrumwahl=roh.get("electrumwahl", {}),
                miningwahl=roh.get("miningwahl", {}),
            )
        except (json.JSONDecodeError, ValueError):
            # Lieber von vorn anfangen als mit kaputtem Zustand weitermachen.
            return Einrichtung()

    def merke_knotenwahl(self, wahl: Dict) -> None:
        """Haelt fest, was der Nutzer gewaehlt hat.

        Ohne das liesse sich die Konfiguration spaeter nicht erneuern: die
        Werte standen nur in der geschriebenen conf, und die wieder
        einzulesen waere Raterei.
        """
        with self.aendern() as e:
            e.knotenwahl = dict(wahl)

    def merke_knotenausweis(self, kennung: str) -> None:
        """Die Kennung festhalten -- einmal, und dann nur auf Ansage.

        Sie darf sich NICHT still aendern: genau der Wechsel ist die
        Auskunft, um die es geht. Wer eine neue Wallet anlegt, bekommt zu
        Recht eine andere -- und soll das sehen, nicht ueberschrieben
        bekommen.
        """
        with self.aendern() as e:
            e.knotenausweis = {
                "kennung": kennung,
                "seit": datetime.now(timezone.utc).isoformat(),
            }

    def merke_walletwahl(self, wahl: Dict) -> None:
        """Den Entsperrweg festhalten.

        Ohne das waere "merken" von "aus" nicht zu unterscheiden: beide
        hinterlassen nichts auf der Platte, und die Oberflaeche wuesste nach
        einem Neustart nicht mehr, was der Nutzer gewaehlt hat.
        """
        with self.aendern() as e:
            e.walletwahl = dict(wahl)

    def merke_gebuehrenwahl(self, wahl: Dict) -> None:
        """Die Wahl zur Gebuehrenautomatik festhalten.

        Hier steht nur, WAS gewollt ist -- ob die Automatik laeuft, und was
        sie zuletzt gesetzt hat. Die Messreihe selbst gehoert nicht hierher,
        sondern in die Auswertungsdatenbank: das sind Zeitreihen, und die
        haben in einer Einstellungsdatei nichts verloren.
        """
        with self.aendern() as e:
            e.gebuehrenwahl = dict(wahl)

    # Was von einem Geraet festgehalten wird -- und nichts sonst. Eine
    # Liste statt "alles ausser dem Macaroon": kommt spaeter ein Feld dazu,
    # das nicht hierher gehoert, faellt es heraus, statt still mitzureisen.
    GERAETEFELDER = ("kennung", "name", "stufe", "weg", "angelegt")

    def merke_fernzugang(self, wahl: Dict) -> None:
        """Die verbundenen Geraete festhalten -- ohne ihre Schluessel."""
        with self.aendern() as e:
            e.fernzugang = {
                "tor": bool(wahl.get("tor")),
                "geraete": [{k: g[k] for k in self.GERAETEFELDER if k in g}
                            for g in wahl.get("geraete") or []],
            }

    # Was von einem angemeldeten Konto festgehalten wird -- und nichts sonst.
    # gesucht_ab: ab wann eine Suche nachweislich fertig wurde; suche_offen:
    # eine Suche lief, als zuletzt gespeichert wurde (02.12.2026).
    KONTOFELDER = ("wallet", "name", "art", "angelegt", "gesucht_ab",
                   "suche_offen")

    def merke_electrumwahl(self, wahl: Dict) -> None:
        """Den Electrum-Schalter und die Konten festhalten -- ohne Schluessel."""
        with self.aendern() as e:
            e.electrumwahl = {
                "an": bool(wahl.get("an")),
                "konten": [{k: konto[k] for k in self.KONTOFELDER if k in konto}
                           for konto in wahl.get("konten") or []],
            }
            # Die Adresse der NAS im Heimnetz, falls jemand sie eingetragen hat
            # -- nur dann, damit eine Wahl ohne sie gleich bleibt.
            if wahl.get("heimnetz_host"):
                e.electrumwahl["heimnetz_host"] = str(wahl["heimnetz_host"])

    def merke_nachrichtenwahl(self, wahl: Dict) -> None:
        with self.aendern() as e:
            e.nachrichtenwahl = dict(wahl)

    def merke_sicherungsziel(self, ziel: Dict) -> None:
        with self.aendern() as e:
            e.sicherungsziel = dict(ziel)

    def speichern(self, e: Einrichtung) -> None:
        # DER BEFUND VOM 15.11.2026: diese Datei trug keine eigenen Rechte
        # (0644 unter der ueblichen umask). Sie haelt Wahlen und Ausweisdaten
        # des Knotens, nichts fuer fremde Augen -- also wie die Geheimnisse:
        # 0600 von der Anlage an.
        #
        # Unter dem Schloss, auch fuer wen speichern() direkt ruft: so kommt
        # kein ganzes Schreiben mitten in ein aendern() eines anderen Fadens.
        with self._schloss:
            self._schreiben(e)

    def _schreiben(self, e: Einrichtung) -> None:
        storage.schreibe_privat(
            self.datei,
            json.dumps(
                {
                    "schritt": e.schritt.value,
                    "antworten": e.antworten,
                    "abgeschlossen_am": e.abgeschlossen_am,
                    "knotenwahl": e.knotenwahl,
                    "sicherungsziel": e.sicherungsziel,
                    "nachrichtenwahl": e.nachrichtenwahl,
                    "walletwahl": e.walletwahl,
                    "knotenausweis": e.knotenausweis,
                    "gebuehrenwahl": e.gebuehrenwahl,
                    "fernzugang": e.fernzugang,
                    "electrumwahl": e.electrumwahl,
                    "miningwahl": e.miningwahl,
                },
                indent=2, ensure_ascii=False,
            ))
