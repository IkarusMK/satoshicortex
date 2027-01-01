"""Das Zaehlwerk fuers Mining: nichts doppelt, nichts verloren.

Der Pool nennt je Verbindung Zaehler, die mit ihr sterben. Die Seite soll
trotzdem stimmen -- ueber Neuverbinden, Neustart des Pools und Neustart der
Anwendung hinweg. Jeder Test hier spielt so einen Ablauf durch und zaehlt am
Ende nach.
"""
import pytest

from satcortex import miningbuch, store
from satcortex.miningbuch import ABSCHNITT, VERSUCHE, Miningbuch

# 2027-01-01 12:00:00 UTC -- genau auf einem Abschnitt.
START = 1_798_804_800
# 252 kH/s sind bei sechs Shares in der Minute diese Schwierigkeit je Share.
NERD = 252e3 * 10 / VERSUCHE


def kanal(name="NerdMiner", nummer="1/2", shares=0, je=NERD, abgelehnt=0,
          beste=0.0, bloecke=0, adresse="", gruende=None):
    return {"nummer": nummer, "name": name, "adresse": adresse,
            "arbeit": shares * je, "angenommen": shares,
            "abgelehnt": abgelehnt,
            "gruende": gruende or ({"stale-share": abgelehnt}
                                   if abgelehnt else {}),
            "beste": beste, "bloecke": bloecke, "schwierigkeit": je}


def stand(laufzeit, *kanaele):
    return {"bereit": True, "grund": "", "meldung": "",
            "laufzeit": laufzeit, "kanaele": list(kanaele)}


@pytest.fixture
def ablage(tmp_path):
    a = store.oeffne(str(tmp_path / "auswertung.db"))
    yield a
    a.schliesse()


def laufe(buch, von, sekunden, geraete, pool_seit=START, schritt=10):
    """`sekunden` lang alle zehn Sekunden nachsehen; jedes Geraet liefert
    dabei einen Share. `geraete`: Name -> (Nummer, Schwierigkeit, Zaehler)."""
    t = von
    while t < von + sekunden:
        t += schritt
        for g in geraete.values():
            g["shares"] += 1
        buch.nimm(stand(t - pool_seit, *[
            kanal(n, g["nummer"], g["shares"], g["je"])
            for n, g in geraete.items()]), t)
    return t


def geraet(nummer="1/2", je=NERD, shares=0):
    return {"nummer": nummer, "je": je, "shares": shares}


def finde(buch, jetzt, name="NerdMiner"):
    return next(g for g in buch.uebersicht(jetzt)["geraete"]
                if g["name"] == name)


# ── Die Leistung ────────────────────────────────────────────────────────────

def test_die_leistung_kommt_aus_den_shares(ablage):
    """Und die Summe der Zeilen ist die Zahl oben."""
    buch = Miningbuch(ablage)
    buch.nimm(stand(0), START)
    ende = laufe(buch, START, 1800, {
        "NerdMiner": geraet(),
        "Mac": geraet("2/2", 75e6 * 10 / VERSUCHE)})
    d = buch.uebersicht(ende)
    werte = {g["name"]: g for g in d["geraete"]}
    assert werte["NerdMiner"]["jetzt"] == pytest.approx(252e3, rel=0.02)
    assert werte["Mac"]["jetzt"] == pytest.approx(75e6, rel=0.02)
    assert werte["Mac"]["stunde"] == pytest.approx(75e6, rel=0.02)
    assert d["pool"]["jetzt"] == sum(g["jetzt"] for g in d["geraete"])
    assert d["pool"]["stunde"] == sum(g["stunde"] for g in d["geraete"])
    assert (d["pool"]["aktiv"], d["pool"]["ungemessen"]) == (2, 0)


def test_vor_fuenf_shares_gibt_es_keine_zahl(ablage):
    """Ein Share nach zwei Sekunden hiesse sonst: fuenffache Leistung."""
    buch = Miningbuch(ablage)
    buch.nimm(stand(0), START)
    g = {"NerdMiner": geraet()}
    t = laufe(buch, START, 40, g)
    assert finde(buch, t)["jetzt"] is None
    assert buch.uebersicht(t)["pool"]["ungemessen"] == 1
    t = laufe(buch, t, 10, g)
    assert finde(buch, t)["jetzt"] == pytest.approx(252e3, rel=0.02)


def test_in_den_ersten_zehn_minuten_gibt_es_keinen_schnitt(ablage):
    buch = Miningbuch(ablage)
    buch.nimm(stand(0), START)
    g = {"NerdMiner": geraet()}
    t = laufe(buch, START, 300, g)
    assert finde(buch, t)["stunde"] is None and finde(buch, t)["tag"] is None
    t = laufe(buch, t, 400, g)
    # Und danach teilt er durch die Zeit, seit der es das Geraet gibt.
    assert finde(buch, t)["tag"] == pytest.approx(252e3, rel=0.03)


def test_wer_nichts_mehr_liefert_wird_still_und_faellt_auf_null(ablage):
    """Der Pool merkt nicht, wenn ein Geraet ohne Abschied verschwindet: es
    steht weiter in seiner Liste. Auf der Seite darf es nicht weiterrechnen."""
    buch = Miningbuch(ablage)
    buch.nimm(stand(0), START)
    g = {"NerdMiner": geraet()}
    t = laufe(buch, START, 900, g)
    assert finde(buch, t)["zustand"] == "aktiv"
    for _ in range(61):
        t += 10
        buch.nimm(stand(t - START, kanal(shares=g["NerdMiner"]["shares"])), t)
        if t == START + 900 + 290:
            assert finde(buch, t)["zustand"] == "aktiv"
    assert finde(buch, t)["zustand"] == "still"
    assert finde(buch, t)["jetzt"] == 0
    buch.nimm(stand(t + 10 - START), t + 10)
    d = finde(buch, t + 10)
    assert (d["zustand"], d["jetzt"]) == ("weg", None)
    assert d["angenommen"] == 90


def test_die_reihenfolge_der_miner_springt_nicht(ablage):
    """Wer gerade den letzten Share geliefert hat, wechselt alle paar
    Sekunden. Die Liste nicht."""
    buch = Miningbuch(ablage)
    buch.nimm(stand(0), START)
    gross = 75e6 * 10 / VERSUCHE
    t = laufe(buch, START, 900, {"A-klein": geraet(),
                                 "Gross": geraet("2/2", gross)})
    for zuletzt in ("A-klein", "Gross"):
        t += 10
        buch.nimm(stand(t - START,
                        kanal("A-klein", shares=90 + (t - START - 900) // 10
                              if zuletzt == "A-klein" else 91),
                        kanal("Gross", "2/2", je=gross,
                              shares=90 if zuletzt == "A-klein" else 91)), t)
        assert [g["name"] for g in buch.uebersicht(t)["geraete"]] == [
            "Gross", "A-klein"]


def test_ein_altes_geraet_verlaesst_die_liste_aber_nicht_die_summe(ablage):
    buch = Miningbuch(ablage)
    buch.nimm(stand(0), START)
    t = laufe(buch, START, 100, {"Alt": geraet()})
    buch.nimm(stand(110), t + 10)
    bald, spaet = t + 29 * 86400, t + 31 * 86400
    assert [g["name"] for g in buch.uebersicht(bald)["geraete"]] == ["Alt"]
    d = buch.uebersicht(spaet)
    assert (d["geraete"], d["pool"]["geraete"]) == ([], 0)
    assert d["pool"]["angenommen"] == 10


# ── Nichts doppelt, nichts verloren ─────────────────────────────────────────

def test_neu_verbunden_zaehlt_weiter(ablage):
    buch = Miningbuch(ablage)
    buch.nimm(stand(0), START)
    t = laufe(buch, START, 600, {"NerdMiner": geraet()})
    t = laufe(buch, t, 600, {"NerdMiner": geraet("7/2")})
    d = finde(buch, t)
    assert d["angenommen"] == 120
    assert d["tag"] == pytest.approx(252e3, rel=0.02)


def test_ein_neustart_des_pools_zaehlt_weiter(ablage):
    """Dieselbe Nummer, Zaehler wieder bei null -- und einmal schon ueber dem
    alten Stand, wenn das Nachsehen spaet kam."""
    buch = Miningbuch(ablage)
    buch.nimm(stand(0), START)
    t = laufe(buch, START, 100, {"NerdMiner": geraet()})
    assert finde(buch, t)["angenommen"] == 10
    neu = t + 20
    buch.nimm(stand(300, kanal(shares=30)), neu + 300)
    assert finde(buch, neu + 300)["angenommen"] == 40


def test_ein_neustart_der_anwendung_zaehlt_nichts_doppelt(ablage):
    buch = Miningbuch(ablage)
    buch.nimm(stand(0), START)
    g = {"NerdMiner": geraet()}
    t = laufe(buch, START, 1200, g)
    buch.sichere(t)
    neu = Miningbuch(ablage)
    assert finde(neu, t)["angenommen"] == 120
    t = laufe(neu, t, 600, g)
    assert finde(neu, t)["angenommen"] == 180
    neu.sichere(t)
    zeilen = ablage.mining_zeiten(0)
    assert sum(z[3] for z in zeilen) == 180
    assert sum(z[2] for z in zeilen) == pytest.approx(180 * NERD)


def test_ein_absturz_vor_dem_sichern_kostet_nichts(ablage):
    """Was noch nicht in der Datenbank steht, steht auch nicht im gemerkten
    Zaehlerstand: nach dem Neustart kommt es als Zuwachs noch einmal."""
    buch = Miningbuch(ablage)
    buch.nimm(stand(0), START)
    g = {"NerdMiner": geraet()}
    t = laufe(buch, START, 85, g)
    del buch
    neu = Miningbuch(ablage)
    t = laufe(neu, t, 600, g)
    neu.sichere(t)
    assert finde(neu, t)["angenommen"] == g["NerdMiner"]["shares"]
    assert (sum(z[3] for z in ablage.mining_zeiten(0))
            == g["NerdMiner"]["shares"])


def test_eine_stunde_ohne_anwendung_ist_keine_spitze(ablage):
    """Die Anwendung war eine Stunde weg, der Pool lief weiter. Sonst stuende
    diese Stunde als siebenfache Leistung im letzten Abschnitt."""
    buch = Miningbuch(ablage)
    buch.nimm(stand(0), START)
    g = {"NerdMiner": geraet()}
    t = laufe(buch, START, 1200, g)
    buch.sichere(t)
    neu = Miningbuch(ablage)
    t += 3600
    g["NerdMiner"]["shares"] += 360
    neu.nimm(stand(t - START, kanal(shares=g["NerdMiner"]["shares"])), t)
    # Kein "jetzt" aus einer Stunde, in der niemand nachgesehen hat.
    assert finde(neu, t)["jetzt"] is None
    t = laufe(neu, t, 600, g)
    werte = neu.verlauf(t, 24)["werte"]
    assert len(werte) == 9
    assert all(w == pytest.approx(252e3, rel=0.05) for w in werte)
    assert finde(neu, t)["angenommen"] == g["NerdMiner"]["shares"]


@pytest.mark.parametrize("von,bis", [
    (START + 590, START + 600), (START + 100, START + 7000),
    (START, START + ABSCHNITT), (START + 1, START + 86400)])
def test_beim_verteilen_geht_nichts_verloren(von, bis):
    teile = miningbuch.verteile(von, bis, 12.5, 1001, 7)
    assert sum(t[1] for t in teile) == pytest.approx(12.5)
    assert sum(t[2] for t in teile) == 1001
    assert sum(t[3] for t in teile) == 7
    assert all(t[0] % ABSCHNITT == 0 and t[1] >= 0 for t in teile)
    assert len({t[0] for t in teile}) == len(teile)


def test_eine_zurueckgestellte_uhr_zaehlt_nichts_falsch(ablage):
    buch = Miningbuch(ablage)
    buch.nimm(stand(0), START)
    g = {"NerdMiner": geraet()}
    t = laufe(buch, START, 300, g)
    buch.nimm(stand(310, kanal(shares=31)), t - 120)
    assert finde(buch, t - 120)["angenommen"] == 31


def test_zwei_verbindungen_mit_gleichem_namen_sind_eine_zeile(ablage):
    buch = Miningbuch(ablage)
    buch.nimm(stand(0), START)
    buch.nimm(stand(10, kanal(nummer="1/2", shares=3),
                    kanal(nummer="2/2", shares=4)), START + 10)
    d = buch.uebersicht(START + 10)
    assert len(d["geraete"]) == 1
    assert d["geraete"][0]["angenommen"] == 7


def test_eine_ausgefallene_antwort_laesst_niemanden_verschwinden(ablage):
    buch = Miningbuch(ablage)
    buch.nimm(stand(0), START)
    g = {"NerdMiner": geraet()}
    t = laufe(buch, START, 600, g)
    buch.nimm(None, t + 10)
    assert finde(buch, t + 10)["zustand"] == "aktiv" and buch.dienst()
    buch.nimm(None, t + 40)
    assert finde(buch, t + 40)["zustand"] == "weg" and buch.dienst() is None
    # Und danach geht es weiter, ohne etwas zweimal zu zaehlen.
    buch.nimm(stand(660, kanal(shares=66)), t + 60)
    assert finde(buch, t + 60)["angenommen"] == 66


def test_ausgeschaltet_ist_niemand_mehr_verbunden(ablage):
    buch = Miningbuch(ablage)
    buch.nimm(stand(0), START)
    t = laufe(buch, START, 30, {"NerdMiner": geraet()})
    buch.halte_an(t)
    assert finde(buch, t)["zustand"] == "weg" and buch.dienst() is None
    assert sum(z[3] for z in ablage.mining_zeiten(0)) == 3


# ── Bestwert, Ablehnungen, Funde ────────────────────────────────────────────

def test_der_beste_share_bleibt_ueber_alles_hinweg(ablage):
    buch = Miningbuch(ablage)
    buch.nimm(stand(0), START)
    buch.nimm(stand(10, kanal(shares=1, beste=5.5)), START + 10)
    buch.nimm(stand(20, kanal(nummer="2/2", shares=1, beste=0.3)), START + 20)
    buch.sichere(START + 20)
    d = Miningbuch(ablage).uebersicht(START + 30)["pool"]
    assert (d["beste"], d["beste_zeit"], d["beste_von"]) == (
        5.5, START + 10, "NerdMiner")


def test_ablehnungen_zaehlen_mit_grund(ablage):
    buch = Miningbuch(ablage)
    buch.nimm(stand(0), START)
    buch.nimm(stand(10, kanal(shares=9, abgelehnt=1)), START + 10)
    buch.nimm(stand(20, kanal(shares=18, abgelehnt=3, gruende={
        "stale-share": 2, "duplicate-share": 1})), START + 20)
    d = buch.uebersicht(START + 20)["pool"]
    assert (d["angenommen"], d["abgelehnt"]) == (18, 3)
    assert (d["angenommen_tag"], d["abgelehnt_tag"]) == (18, 3)
    assert d["gruende"] == {"stale-share": 2, "duplicate-share": 1}


def test_ein_fund_wird_genau_einmal_gemeldet(ablage):
    buch = Miningbuch(ablage)
    buch.nimm(stand(0), START)
    assert buch.nimm(stand(10, kanal(shares=1, bloecke=1)), START + 10) == [
        {"name": "NerdMiner", "anzahl": 1}]
    assert buch.nimm(stand(20, kanal(shares=2, bloecke=1)), START + 20) == []
    neu = Miningbuch(ablage)
    assert neu.nimm(stand(30, kanal(shares=3, bloecke=1)), START + 30) == []
    assert finde(neu, START + 30)["bloecke"] == 1


# ── Der Verlauf ─────────────────────────────────────────────────────────────

def _buche(ablage, *zeilen):
    ablage.mining_buchen(
        [(ab, "a", hs * ABSCHNITT / VERSUCHE, 60, 0) for ab, hs in zeilen],
        {}, {"zeit": START, "kanaele": {}})
    return Miningbuch(ablage)


def test_eine_pause_ist_eine_null(ablage):
    buch = _buche(ablage, (START, 5e6), (START + 1800, 5e6))
    v = buch.verlauf(START + 2400 + 5, 24)
    assert v == {"ab": START, "schritt": 600,
                 "werte": [5_000_000, 0, 0, 5_000_000]}


def test_der_laufende_abschnitt_fehlt(ablage):
    """Nach einer Minute stuende dort ein Zehntel der Leistung."""
    buch = _buche(ablage, (START, 5e6), (START + 600, 5e5))
    assert buch.verlauf(START + 660, 24)["werte"] == [5_000_000]
    assert _buche(ablage).verlauf(START + 30, 24) is None


@pytest.mark.parametrize("stunden,schritt,anzahl", [
    (24, 600, 144), (168, 3600, 168), (720, 21600, 120)])
def test_tag_woche_und_monat_sind_ein_schnitt(ablage, stunden, schritt,
                                               anzahl):
    """Gleichmaessige Leistung ist in jeder Ansicht dieselbe gerade Linie --
    auch am linken Rand, wo der aelteste Schritt nur halb voll ist."""
    buch = _buche(ablage, *[(START + i * 600, 3e6) for i in range(31 * 144)])
    jetzt = START + 31 * 86400 - 1200
    v = buch.verlauf(jetzt, stunden)
    assert (v["schritt"], len(v["werte"])) == (schritt, anzahl)
    assert v["ab"] + anzahl * schritt == jetzt
    assert set(v["werte"]) == {3_000_000}
    kurz = _buche(ablage).verlauf(START + 5400, stunden)
    assert set(kurz["werte"]) == {3_000_000}


@pytest.mark.parametrize("stunden", [24, 168, 720])
def test_der_erste_wert_ist_nicht_zu_niedrig(ablage, stunden):
    """Gesehen am 01.01.2027: Der Miner kam mitten im Abschnitt, geteilt
    wurde durch volle zehn Minuten -- die Kurve begann mit einem Anlauf, den
    es nicht gab."""
    buch = Miningbuch(ablage)
    buch.nimm(stand(0), START + 110)
    t = laufe(buch, START + 110, 1100, {"NerdMiner": geraet()})
    werte = buch.verlauf(t, stunden)["werte"]
    assert len(werte) == (2 if stunden == 24 else 1)
    assert werte == [pytest.approx(252e3, rel=0.03)] * len(werte)


@pytest.mark.parametrize("stunden", [24, 168, 720])
def test_ein_kurzer_rest_ist_keine_messung(ablage, stunden):
    """Zwei Minuten bis zum naechsten Abschnitt sind ein paar Shares: das
    schwankt zu stark fuer einen Punkt."""
    buch = Miningbuch(ablage)
    buch.nimm(stand(0), START + 470)
    t = laufe(buch, START + 470, 150, {"NerdMiner": geraet()})
    assert buch.verlauf(t, stunden) is None
    t = laufe(buch, t, 600, {"NerdMiner": geraet(shares=15)})
    v = buch.verlauf(t, stunden)
    assert v["werte"] == [pytest.approx(252e3, rel=0.03)]
    assert v["ab"] + v["schritt"] == START + 1200


def test_seit_wann_aufgezeichnet_wird(ablage):
    buch = Miningbuch(ablage)
    assert buch.seit() is None
    buch.nimm(stand(0), START)
    t = laufe(buch, START, 600, {"NerdMiner": geraet()})
    laufe(buch, t, 60, {"NerdMiner": geraet(shares=60),
                        "Mac": geraet("2/2")})
    assert buch.seit() == START
    buch.sichere(t + 60)
    assert Miningbuch(ablage).seit() == START


def test_ohne_datenbank_geht_es_ohne_gedaechtnis(tmp_path):
    """Volle oder kaputte Platte: die Seite zeigt, was gerade laeuft."""
    buch = Miningbuch(store.LeereAblage("voll"))
    buch.nimm(stand(0), START)
    t = laufe(buch, START, 700, {"NerdMiner": geraet()})
    assert finde(buch, t)["jetzt"] == pytest.approx(252e3, rel=0.02)
    assert finde(buch, t)["angenommen"] == 70
    assert buch.verlauf(t, 24)["werte"] == [pytest.approx(252e3, rel=0.02)]


def test_alte_abschnitte_gehen_die_summen_bleiben(ablage):
    buch = Miningbuch(ablage)
    buch.nimm(stand(0), START)
    t = laufe(buch, START, 600, {"NerdMiner": geraet()})
    buch.sichere(t)
    ablage.mining_buchen([(1_600_000_200, "NerdMiner", 1.0, 1, 0)], {},
                         {"zeit": t, "kanaele": {}})
    assert ablage.mining_aufraeumen(miningbuch.AUFBEWAHRUNG_TAGE) == 1
    assert ablage.mining_geraete()["NerdMiner"]["angenommen"] == 60
