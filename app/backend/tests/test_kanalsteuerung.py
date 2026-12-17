"""Gebuehr und Hoechstbetrag je Kanal nach Fuellstand -- die Rechenregeln.

Aus dem Betrieb, 30.09.2026: ein Schwall, der einen Kanal fuer ein paar
Minuten leert und gleich zurueckfliesst, darf nichts umstellen. Deshalb:
Durchschnitt statt Augenblick, Hysterese an den Stufengrenzen, hoechstens
eine Aenderung je Abstand -- und ohne Messreihe gar keine.
"""
import pytest

from satcortex import kanalsteuerung as ks


@pytest.mark.parametrize("anteil, stufe", [
    (1.0, 1), (0.80, 1), (0.79, 2), (0.50, 2), (0.49, 3), (0.20, 3),
    (0.19, 4), (0.0, 4), (-0.1, 4), (1.3, 1)])
def test_die_stufe_folgt_dem_anteil_auf_deiner_seite(anteil, stufe):
    assert ks.stufe(anteil) == stufe


@pytest.mark.parametrize("anteil, bisher, erwartet", [
    (0.47, 2, 2),     # knapp unter der Grenze 50 %: bleibt
    (0.44, 2, 3),     # deutlich darunter: wechselt
    (0.83, 2, 2),     # knapp ueber 80 %: bleibt
    (0.86, 2, 1),
    (0.22, 4, 4),     # knapp ueber 20 %, vorher fast leer: bleibt
    (0.26, 4, 3),
    (0.60, 4, 2),     # weit weg: springt direkt
])
def test_an_den_grenzen_wird_nicht_hin_und_her_geschaltet(anteil, bisher, erwartet):
    assert ks.stufe(anteil, bisher) == erwartet


def test_der_satz_richtet_sich_am_netz_mittel_aus():
    assert [ks.satz(100, s) for s in (1, 2, 3, 4)] == [50, 100, 150, 300]
    assert ks.satz(9000, 4) == ks.HOECHSTSATZ_PPM, "gedeckelt"
    assert ks.satz(0, 4) == 0


@pytest.mark.parametrize("verfuegbar, kapazitaet, grenze, erwartet", [
    (3_460_000, 4_000_000, 3_960_000, 1_730_000),   # Haelfte, auf 10.000 gerundet
    (3_469_999, 4_000_000, 3_960_000, 1_730_000),
    (0, 4_000_000, 3_960_000, 40_000),              # nie unter 1 % der Kapazitaet
    (9_000_000, 4_000_000, 3_960_000, 3_960_000),   # nie ueber LNDs Grenze
    (64_000, 100_000, 99_000, 30_000),
])
def test_der_hoechstbetrag_folgt_dem_ausgebbaren(verfuegbar, kapazitaet, grenze, erwartet):
    assert ks.hoechstbetrag(verfuegbar, kapazitaet, grenze) == erwartet


def test_faellig_ist_erst_nach_dem_abstand():
    tag = 86_400
    assert ks.faellig(None, 10 * tag, 1)
    assert not ks.faellig(10 * tag, 10 * tag + 20 * 3600, 1)
    assert ks.faellig(10 * tag, 11 * tag, 1)
    # Der taegliche Lauf kommt nicht auf die Minute -- zehn Minuten Spiel.
    assert ks.faellig(10 * tag, 11 * tag - 300, 1)
    assert not ks.faellig(10 * tag, 12 * tag, 3)
    assert ks.faellig(10 * tag, 13 * tag, 3)


KANAL = {"punkt": "ab:1", "kapazitaet": 4_000_000, "hier": 800_000,
         "verfuegbar": 760_000, "anteil_hier": 0.2, "hinaus_hoechstens": 3_960_000}


def test_geplant_wird_mit_dem_durchschnitt_nicht_mit_dem_augenblick():
    """Gerade ist der Kanal fast leer (20 %), im Tagesschnitt aber
    ausgewogen (60 %). Entschieden wird nach dem Schnitt."""
    plan = ks.planen(KANAL, {"anteil": 0.60, "verfuegbar": 2_360_000},
                     anker_ppm=100, eintrag={}, jetzt_ppm=100,
                     jetzt_hoechstbetrag_sat=1_180_000)
    assert (plan["stufe"], plan["satz_ppm"]) == (2, 100)
    assert plan["hoechstbetrag_sat"] == 1_180_000
    assert plan["gebuehr_handeln"] is False, "gleicher Satz: nichts zu tun"
    assert plan["hoechstbetrag_handeln"] is False


def test_ohne_messreihe_zaehlt_der_augenblick():
    plan = ks.planen(KANAL, None, anker_ppm=100, eintrag={}, jetzt_ppm=100,
                     jetzt_hoechstbetrag_sat=None)
    assert plan["stufe"] == 3 and plan["satz_ppm"] == 150
    assert plan["gebuehr_handeln"] is True
    assert plan["hoechstbetrag_handeln"] is True


def test_kleine_abweichungen_loesen_nichts_aus():
    plan = ks.planen(KANAL, {"anteil": 0.60, "verfuegbar": 2_360_000},
                     anker_ppm=100, eintrag={"stufe": 2}, jetzt_ppm=97,
                     jetzt_hoechstbetrag_sat=1_000_000)
    assert plan["gebuehr_handeln"] is False, "unter 5 ppm Abstand"
    assert plan["hoechstbetrag_handeln"] is False, "unter 25 % Abweichung"


def test_ohne_anker_setzt_die_automatik_keine_gebuehr():
    """Ohne Netzmessung gibt es kein Mittel, an dem sich die Stufe
    ausrichten koennte -- dann bleibt die Gebuehr, wie sie ist."""
    plan = ks.planen(KANAL, None, anker_ppm=None, eintrag={}, jetzt_ppm=100,
                     jetzt_hoechstbetrag_sat=None)
    assert plan["satz_ppm"] is None and plan["gebuehr_handeln"] is False


def test_die_wirksame_wahl_eines_kanals():
    """Ohne eigene Wahl folgt ein Kanal dem Schalter fuer alle. Wer einen
    Kanal auf fest stellt, dem fasst keine Automatik ihn an."""
    assert ks.wahl({}, alle_automatik=False) == ("fest", "fest")
    assert ks.wahl({}, alle_automatik=True) == ("automatik", "fuellstand")
    assert ks.wahl({"gebuehr": "fest"}, alle_automatik=True) == ("fest", "fest")
    assert ks.wahl({"gebuehr": "automatik"}, alle_automatik=False) == (
        "automatik", "fuellstand")
    assert ks.wahl({"gebuehr": "automatik", "hoechstbetrag": "fest"},
                   alle_automatik=False) == ("automatik", "fest")
    assert ks.wahl({"gebuehr": "fest", "hoechstbetrag": "fuellstand"},
                   alle_automatik=False) == ("fest", "fuellstand")


def test_ohne_messreihe_gibt_es_keinen_durchschnitt():
    """Direkt nach dem Update, bei einem neuen Kanal: eine einzelne Messung
    ist der Augenblick, kein Durchschnitt. Erst der halbe Abstand zaehlt --
    stuendlich gemessen 12 Messungen fuer einen Tag, 36 fuer drei."""
    assert ks.messreihe_reicht(None, 1) is False
    assert ks.messreihe_reicht({}, 1) is False
    assert ks.messreihe_reicht({"messungen": 1}, 1) is False
    assert ks.messreihe_reicht({"messungen": 11}, 1) is False
    assert ks.messreihe_reicht({"messungen": 12}, 1) is True
    assert ks.messreihe_reicht({"messungen": 35}, 3) is False
    assert ks.messreihe_reicht({"messungen": 36}, 3) is True


# ── Rabatt fuer den Rueckweg (03.12.2026) ──────────────────────────────────
#
# Aus dem Betrieb: der Knoten soll nicht einfach leergesaugt werden. Ein
# fast leerer Kanal wurde bis hierher nur teurer -- damit nichts mehr
# HINAUS geht. Seit LND 0.18 laesst sich zusaetzlich die Gegenrichtung
# billiger machen: ein negativer eingehender Satz (inbound fee) auf genau
# diesem Kanal lockt Zahlungen HEREIN, und jede fuellt ihn wieder auf --
# ohne Umschichten und ohne PIN.
#
# LND rechnet die Summe nie unter null (htlcswitch/link.go, v0.21.8:
# abgelehnt wird nur, was weniger als erwartet bringt oder weniger ankommt
# als hinaus soll), und alte Knoten, die den Rabatt nicht kennen, zahlen
# einfach den vollen Preis.

def _leer_plan(jetzt_eingang=None, anker=100, anteil=0.05):
    return ks.planen(KANAL, {"anteil": anteil, "verfuegbar": 100_000},
                     anker_ppm=anker, eintrag={}, jetzt_ppm=300,
                     jetzt_hoechstbetrag_sat=None,
                     jetzt_eingang_ppm=jetzt_eingang)


def test_ein_fast_leerer_kanal_bekommt_einen_rabatt_fuer_den_rueckweg():
    plan = _leer_plan()
    assert plan["stufe"] == 4
    assert plan["eingang_ppm"] == -int(100 * ks.EINGANG_RABATT_ANTEIL)
    assert plan["eingang_handeln"] is True


def test_in_den_anderen_stufen_gibt_es_keinen_rabatt():
    for anteil in (0.9, 0.6, 0.3):
        plan = _leer_plan(anteil=anteil)
        assert plan["eingang_ppm"] == 0, anteil
        assert plan["eingang_handeln"] is False, "nichts gesetzt, nichts zu tun"


def test_ein_rabatt_wird_wieder_entfernt_wenn_der_kanal_sich_fuellt():
    plan = _leer_plan(jetzt_eingang=-50, anteil=0.6)
    assert plan["eingang_ppm"] == 0 and plan["eingang_handeln"] is True


def test_ein_gleicher_rabatt_loest_nichts_aus():
    plan = _leer_plan(jetzt_eingang=-48)
    assert plan["eingang_handeln"] is False, "unter 5 ppm Abstand"


def test_ohne_anker_kein_rabatt():
    plan = _leer_plan(anker=None)
    assert plan["eingang_ppm"] is None and plan["eingang_handeln"] is False


def test_der_rabatt_bleibt_in_den_grenzen_die_lnd_annimmt():
    """inbound_fee.fee_rate_ppm ist int32 (lightning.proto v0.21.8) -- und
    ohne accept-positive-inbound-fees nie ueber null."""
    plan = _leer_plan(anker=10_000)
    assert -ks.HOECHSTSATZ_PPM <= plan["eingang_ppm"] <= 0


# ── Mehrere Kanaele zur selben Gegenstelle (17.12.2026) ────────────────────
#
# Aus dem Betrieb: zu einem Partner mit einem vollen Kanal kam ein zweiter,
# leerer dazu. Die Automatik haette den leeren auf Stufe 4 gesetzt. Wer durch
# den Knoten will, rechnet unter mehreren Kanaelen zum selben Nachbarn aber
# mit dem teuersten, der den Betrag traegt -- der volle waere also mit
# verteuert gewesen.

PARTNER = "02" + "ab" * 32
VOLL = {"punkt": "aa:0", "nummer": "1", "kennung": PARTNER,
        "kapazitaet": 800_000, "verfuegbar": 710_000, "anteil_hier": 0.9,
        "hinaus_hoechstens": 792_000}
LEER = {"punkt": "bb:0", "nummer": "2", "kennung": PARTNER,
        "kapazitaet": 4_000_000, "verfuegbar": 0, "anteil_hier": 0.0,
        "hinaus_hoechstens": 3_960_000}
ANDERER = {"punkt": "cc:0", "nummer": "3", "kennung": "03" + "cd" * 32,
           "kapazitaet": 2_000_000, "verfuegbar": 0, "anteil_hier": 0.0,
           "hinaus_hoechstens": 1_980_000}
ALLE = [VOLL, LEER, ANDERER]
REIHEN = {"1": {"anteil": 0.9, "verfuegbar": 710_000, "messungen": 24},
          "2": {"anteil": 0.0, "verfuegbar": 0, "messungen": 24},
          "3": {"anteil": 0.0, "verfuegbar": 0, "messungen": 24}}


def _plan(kanal, eintraege=None, reihen=REIHEN, alle=True):
    eintraege = eintraege or {}
    return ks.planen(kanal, reihen.get(kanal["nummer"]), 100,
                     eintraege.get(kanal["punkt"]) or {}, None, None, None,
                     ks.vorbild(kanal, ALLE, reihen, eintraege, alle, 1))


def test_zwei_kanaele_zum_selben_partner_bekommen_denselben_satz():
    """ROT vorher: 50 ppm fuer den vollen, 300 ppm fuer den leeren."""
    voll, leer = _plan(VOLL), _plan(LEER)
    assert (voll["stufe"], voll["satz_ppm"]) == (1, 50)
    assert (leer["stufe"], leer["satz_ppm"]) == (1, 50)
    assert voll["gemeinsam"] and leer["gemeinsam"]
    # Der Rabatt fuer den Rueckweg gehoert zur Stufe.
    assert leer["eingang_ppm"] == 0


def test_die_summe_der_beiden_waere_die_falsche_frage():
    """0,9 Mio von 6 Mio sind 15 % -- zusammen gerechnet waeren beide "fast
    leer" und teuer, obwohl der eine voll ist."""
    assert ks.stufe(720_000 / 4_800_000) == 4
    assert _plan(LEER)["stufe"] == 1


def test_der_hoechstbetrag_bleibt_der_des_einzelnen_kanals():
    assert _plan(VOLL)["hoechstbetrag_sat"] == 350_000
    assert _plan(LEER)["hoechstbetrag_sat"] == 40_000    # 1 % von 4 Mio


def test_ein_kanal_zu_jemand_anderem_bleibt_fuer_sich():
    plan = _plan(ANDERER)
    assert plan["stufe"] == 4 and plan["gemeinsam"] is False


def test_ein_fester_kanal_gibt_nichts_vor():
    """Sein Preis ist entschieden. Nach ihm richtet sich keine Automatik."""
    plan = _plan(LEER, {"aa:0": {"gebuehr": "fest"}})
    assert plan["stufe"] == 4 and plan["gemeinsam"] is False


def test_ohne_messreihe_gibt_ein_kanal_nichts_vor():
    """Nie nach dem Augenblick -- das gilt auch fuers Vorbild."""
    reihen = {**REIHEN, "1": {**REIHEN["1"], "messungen": 3}}
    assert _plan(LEER, reihen=reihen)["stufe"] == 4


def test_das_spiel_an_der_grenze_ist_fuer_beide_dasselbe():
    """Der volle liegt bei 78 % und war auf Stufe 1: er bleibt dort. Der
    leere darf nicht nach seiner eigenen Stufe 2 anders entscheiden."""
    reihen = {**REIHEN, "1": {**REIHEN["1"], "anteil": 0.78}}
    eintraege = {"aa:0": {"stufe": 1}, "bb:0": {"stufe": 2}}
    assert _plan(VOLL, eintraege, reihen)["stufe"] == 1
    assert _plan(LEER, eintraege, reihen)["stufe"] == 1


def test_ohne_kennung_gehoert_niemand_zusammen():
    ohne = [{**VOLL, "kennung": ""}, {**LEER, "kennung": ""}]
    assert ks.vorbild(ohne[1], ohne, REIHEN, {}, True, 1) is None
