import json

import pytest

from satcortex.state import Ablage, Einrichtung, Schritt, REIHENFOLGE


def test_start_ist_willkommen():
    e = Einrichtung()
    assert e.schritt is Schritt.WILLKOMMEN
    assert not e.fertig


def test_weiter_geht_die_reihenfolge_durch():
    e = Einrichtung()
    gesehen = [e.schritt]
    while not e.fertig:
        gesehen.append(e.weiter())
    assert gesehen == REIHENFOLGE


def test_antworten_werden_dem_richtigen_schritt_zugeordnet():
    e = Einrichtung()
    e.weiter({"gelesen": True})                 # willkommen
    e.weiter({"bulk": "/bulk"})                 # speicher
    assert e.antworten["willkommen"] == {"gelesen": True}
    assert e.antworten["speicher"] == {"bulk": "/bulk"}


def test_blaettern_allein_richtet_nichts_ein():
    """Bis ans Ende zu blaettern ist noch keine Einrichtung.

    Vorher setzte weiter() den Zeitstempel selbst, sobald der letzte Schritt
    erreicht war. Damit galt die Einrichtung als erledigt, bevor irgendetwas
    geschrieben wurde -- und die Sperre gegen doppeltes Einrichten schlug zu,
    noch bevor man den Knopf druecken konnte.
    """
    e = Einrichtung()
    while not e.fertig:
        e.weiter()
    assert e.fertig is True              # auf dem letzten Schritt
    assert e.eingerichtet is False       # aber nichts getan
    assert e.abgeschlossen_am is None


def test_erst_das_markieren_macht_eingerichtet():
    e = Einrichtung()
    while not e.fertig:
        e.weiter()
    e.als_eingerichtet_markieren()
    assert e.eingerichtet is True
    assert e.abgeschlossen_am is not None


def test_weiter_nach_dem_ende_bleibt_am_ende():
    e = Einrichtung()
    while not e.fertig:
        e.weiter()
    zeitpunkt = e.abgeschlossen_am
    e.weiter()
    assert e.schritt is Schritt.FERTIG
    assert e.abgeschlossen_am == zeitpunkt      # wird nicht ueberschrieben


def test_zurueckblaettern():
    e = Einrichtung()
    e.weiter(); e.weiter()
    assert e.schritt is Schritt.LEISTUNG
    assert e.zurueck() is Schritt.SPEICHER


def test_vor_dem_ersten_schritt_gibt_es_kein_zurueck():
    e = Einrichtung()
    assert e.zurueck() is Schritt.WILLKOMMEN


def test_auf_der_zusammenfassung_darf_man_zurueck():
    """Dort korrigiert man seine Wahl, bevor man ausloest."""
    e = Einrichtung()
    while not e.fertig:
        e.weiter()
    assert e.zurueck() is not Schritt.FERTIG


def test_nach_der_einrichtung_bleibt_es_dabei():
    e = Einrichtung()
    while not e.fertig:
        e.weiter()
    e.als_eingerichtet_markieren()
    assert e.zurueck() is Schritt.FERTIG


def test_darstellung_zeigt_fortschritt():
    e = Einrichtung(); e.weiter(); e.weiter()
    d = e.to_dict()
    assert d["nummer"] == 3
    assert d["von"] == len(REIHENFOLGE)
    erledigt = [s["name"] for s in d["schritte"] if s["erledigt"]]
    assert erledigt == ["willkommen", "speicher"]


# ------------------------------------------------------------------ Ablage

def test_zustand_ueberlebt_einen_neustart(tmp_path):
    a = Ablage(str(tmp_path))
    e = a.laden()
    e.weiter({"gelesen": True})
    a.speichern(e)

    wieder = Ablage(str(tmp_path)).laden()
    assert wieder.schritt is Schritt.SPEICHER
    assert wieder.antworten["willkommen"] == {"gelesen": True}


def test_ohne_datei_faengt_es_von_vorn_an(tmp_path):
    assert Ablage(str(tmp_path)).laden().schritt is Schritt.WILLKOMMEN


def test_kaputte_datei_fuehrt_nicht_zum_absturz(tmp_path):
    a = Ablage(str(tmp_path))
    a.datei.write_text("{das ist kein json", encoding="utf-8")
    assert a.laden().schritt is Schritt.WILLKOMMEN


def test_unbekannter_schritt_fuehrt_nicht_zum_absturz(tmp_path):
    a = Ablage(str(tmp_path))
    a.datei.write_text(json.dumps({"schritt": "gibtsnicht"}), encoding="utf-8")
    assert a.laden().schritt is Schritt.WILLKOMMEN


def test_speichern_hinterlaesst_keine_reste(tmp_path):
    a = Ablage(str(tmp_path))
    a.speichern(a.laden())
    assert sorted(p.name for p in tmp_path.iterdir()) == ["einrichtung.json"]



# ── Externe Wallets ─────────────────────────────────────────────────────────

def test_die_geraeteliste_ueberlebt_speichern_und_laden(tmp_path):
    ablage = Ablage(str(tmp_path))
    wahl = {"tor": True, "geraete": [{
        "kennung": 1_000_000, "name": "Telefon", "stufe": "voll",
        "weg": "tor", "angelegt": "2026-09-26T10:00:00+00:00"}]}
    ablage.merke_fernzugang(wahl)
    assert ablage.laden().fernzugang == wahl


def test_eine_alte_datei_ohne_geraete_laedt_leer(tmp_path):
    ablage = Ablage(str(tmp_path))
    ablage.datei.write_text(json.dumps({"schritt": "willkommen"}))
    assert ablage.laden().fernzugang == {}


def test_die_geraeteliste_enthaelt_nie_einen_schluessel(tmp_path):
    """Hier steht, WER verbunden ist -- nie das Macaroon. Die Datei ist fuer
    die Gruppe lesbar."""
    ablage = Ablage(str(tmp_path))
    ablage.merke_fernzugang({"geraete": [{"kennung": 1_000_000,
                                          "macaroon": "0201ab"}]})
    assert "0201ab" not in ablage.datei.read_text()


# ── Electrum fuer Hardware-Wallets (28.09.2026) ────────────────────────────

def test_die_electrum_wahl_ueberlebt_speichern_und_laden(tmp_path):
    ablage = Ablage(str(tmp_path))
    wahl = {"an": True, "konten": [{
        "wallet": "satcortex-lesen-0123456789abcdef", "name": "BitBox",
        "art": "wpkh", "angelegt": "2026-09-28T10:00:00+00:00"}]}
    ablage.merke_electrumwahl(wahl)
    assert ablage.laden().electrumwahl == wahl


def test_eine_alte_datei_ohne_electrum_laedt_aus(tmp_path):
    ablage = Ablage(str(tmp_path))
    ablage.datei.write_text(json.dumps({"schritt": "willkommen"}))
    assert ablage.laden().electrumwahl == {}


def test_der_kontoschluessel_steht_nie_in_der_einstellungsdatei(tmp_path):
    """Der oeffentliche Kontoschluessel verraet jede Adresse des Kontos --
    und diese Datei ist fuer die Gruppe lesbar. Er liegt in Cores
    Nur-Lese-Wallet; hier steht nur deren Name."""
    ablage = Ablage(str(tmp_path))
    ablage.merke_electrumwahl({"an": True, "konten": [{
        "wallet": "satcortex-lesen-0123456789abcdef", "name": "BitBox",
        "art": "wpkh", "schluessel": "zpub6rFR7y4Q2AijBEqTUquhVz398htDFrtymD9x"}]})
    assert "zpub" not in ablage.datei.read_text()
    assert ablage.laden().electrumwahl["an"] is True


def test_die_heimnetz_adresse_fuer_electrum_bleibt_stehen(tmp_path):
    """Die Adresse der NAS im Heimnetz -- gemerkt, weil die Seite sie nicht
    kennen kann, wenn sie ueber einen Namen geoeffnet wird (29.09.2026)."""
    ablage = Ablage(str(tmp_path))
    ablage.merke_electrumwahl({"an": True, "konten": [],
                               "heimnetz_host": "192.0.2.20"})
    assert ablage.laden().electrumwahl["heimnetz_host"] == "192.0.2.20"
    ablage.merke_electrumwahl({"an": True, "konten": []})
    assert "heimnetz_host" not in ablage.laden().electrumwahl


# ── Zwei Wahlen zugleich (Durchsicht 02.12.2026) ───────────────────────────
#
# Jedes merke_* las die ganze Datei, aenderte EIN Feld und schrieb die ganze
# Datei zurueck -- ohne Schloss. Laufen zwei davon zugleich (die Electrum-
# Suche schreibt ihr Konto aus einem Hintergrundfaden, die Gebuehrenautomatik
# aus einem anderen, die Oberflaeche aus einem dritten), schreibt der
# spaetere die Abschrift zurueck, die er VOR dem frueheren gelesen hat: die
# Wahl des frueheren ist weg, ohne dass es irgendwer merkt.

import threading


def _angehalten_beim_lesen(monkeypatch, faden):
    """Laesst den genannten Faden nach seinem ersten Lesen warten."""
    echt = Ablage.laden
    gelesen, weiter = threading.Event(), threading.Event()
    offen = [True]

    def laden(self):
        e = echt(self)
        if threading.current_thread().name == faden and offen[0]:
            offen[0] = False
            gelesen.set()
            weiter.wait(5)
        return e

    monkeypatch.setattr(Ablage, "laden", laden)
    return gelesen, weiter, echt


def test_zwei_wahlen_zugleich_ueberschreiben_einander_nicht(tmp_path,
                                                            monkeypatch):
    ablage = Ablage(str(tmp_path))
    gelesen, weiter, echt = _angehalten_beim_lesen(monkeypatch, "gebuehren")
    a = threading.Thread(target=ablage.merke_gebuehrenwahl,
                         args=({"an": True},), name="gebuehren")
    a.start()
    assert gelesen.wait(5)
    b = threading.Thread(target=ablage.merke_electrumwahl,
                         args=({"an": True, "konten": []},), name="electrum")
    b.start()
    b.join(0.5)          # ohne Schloss ist der zweite hier laengst fertig
    weiter.set()
    a.join(5)
    b.join(5)
    e = echt(ablage)
    assert e.gebuehrenwahl == {"an": True}
    assert e.electrumwahl.get("an") is True


def test_ein_schritt_des_assistenten_verliert_keine_wahl(tmp_path,
                                                         monkeypatch):
    """Dasselbe fuer die Stellen ausserhalb: lesen, aendern, schreiben."""
    ablage = Ablage(str(tmp_path))
    gelesen, weiter, echt = _angehalten_beim_lesen(monkeypatch, "assistent")

    def schritt():
        with ablage.aendern() as e:
            e.weiter({"name": "x"})

    a = threading.Thread(target=schritt, name="assistent")
    a.start()
    assert gelesen.wait(5)
    b = threading.Thread(target=ablage.merke_nachrichtenwahl,
                         args=({"an": False},), name="nachrichten")
    b.start()
    b.join(0.5)
    weiter.set()
    a.join(5)
    b.join(5)
    e = echt(ablage)
    assert e.nachrichtenwahl == {"an": False}
    assert e.schritt != Schritt.WILLKOMMEN
