"""Wer im Netz wohin fuehrt -- je Knoten, aus dem eigenen Graphen.

Aus dem Betrieb, 03.12.2026: die Gegenstellen so waehlen, dass der Knoten
nicht einfach leergesaugt wird, sondern dass wirklich Fluss da ist -- und
dazu die Frage, ob Boersen wie Kraken gute Partner sind. Die Antwort soll
nicht aus einer Liste im Quelltext kommen, sondern aus dem Graphen, den LND
ohnehin jeden Tag einmal liefert (gebuehren.messen).

Geprueft wird hier die Rechnung (satcortex/graphwerte.py). Wie die Kanten
stueckweise aus dem Strom kommen, prueft test_gebuehren.py.
"""
import re
from pathlib import Path

import pytest

from satcortex import gebuehren, graphwerte

ICH = "aa" * 33
A, B, C, D, E, F = ("%02x" % i * 33 for i in range(1, 7))

# Kurze Kanalnummern: Blockhoehe in den oberen 24 Bit (BOLT 7,
# short_channel_id). LND schickt sie als Dezimalzahl in einer Zeichenkette.
HOEHE = 900_000


def _scid(hoehe, tx=1, aus=0):
    return str((hoehe << 40) | (tx << 16) | aus)


def _kante(von, nach, ppm_von=None, ppm_nach=None, kapazitaet=1_000_000,
           hoehe=HOEHE - 144 * 365, aus_von=False, aus_nach=False):
    """Eine Kante, wie LND sie liefert. ppm_von ist von's Linie Richtung
    nach (node1_policy), ppm_nach die Gegenrichtung."""
    kante = {"channel_id": _scid(hoehe), "capacity": str(kapazitaet),
             "node1_pub": von, "node2_pub": nach}
    for feld, ppm, aus in (("node1_policy", ppm_von, aus_von),
                           ("node2_policy", ppm_nach, aus_nach)):
        if ppm is None and not aus:
            continue
        politik = {}
        if ppm:  # 0 ppm fehlt im JSON, wie bei protobuf
            politik["fee_rate_milli_msat"] = str(ppm)
        if aus:
            politik["disabled"] = True
        kante[feld] = politik
    return kante


def _sammle(kanten, gegenstellen=(), eigene=ICH):
    s = graphwerte.Sammler(eigene, gegenstellen)
    for k in kanten:
        s.sehen(k)
    return s


def _je(knoten):
    return {k["kennung"]: k for k in knoten}


# ── Je Knoten ──────────────────────────────────────────────────────────────

def test_kanaele_kapazitaet_und_alter_je_knoten():
    kanten = [_kante(A, B, 10, 10, 2_000_000, HOEHE - 144 * 100),
              _kante(A, C, 10, 10, 4_000_000, HOEHE - 144 * 300),
              _kante(A, D, 10, 10, 9_000_000, HOEHE - 144 * 500)]
    a = _je(_sammle(kanten).knoten(HOEHE))[A]
    assert a["kanaele"] == 3
    assert a["kapazitaet"] == 15_000_000
    assert a["kap_median"] == 4_000_000
    assert a["alter_tage"] == 300


def test_der_kleinste_kanal_je_knoten():
    """Aus dem Betrieb, 04.12.2026: wie gross muss ein Kanal sein, damit ein
    Knoten ihn annimmt? Seine Grenze kuendigt kein Knoten an. Der kleinste
    Kanal, den er HEUTE hat, ist der beste Hinweis aus dem eigenen Graphen --
    ein Hinweis, keine Zusage."""
    kanten = [_kante(A, B, 10, 10, 2_000_000, HOEHE - 144 * 100),
              _kante(A, C, 10, 10, 400_000, HOEHE - 144 * 300),
              _kante(A, D, 10, 10, 9_000_000, HOEHE - 144 * 500)]
    je = _je(_sammle(kanten).knoten(HOEHE))
    assert je[A]["kap_min"] == 400_000
    assert je[D]["kap_min"] == 9_000_000


def test_ein_kanal_ohne_groesse_ist_nicht_der_kleinste():
    """Fehlt "capacity", steht dort 0. Das ist keine Grenze von null sat."""
    kanten = [_kante(A, B, 10, 10, 2_000_000), _kante(A, C, 10, 10, 0)]
    assert _je(_sammle(kanten).knoten(HOEHE))[A]["kap_min"] == 2_000_000
    assert _je(_sammle(kanten).knoten(HOEHE))[C]["kap_min"] is None


def test_ohne_blockhoehe_bleibt_das_alter_offen():
    """Ohne Hoehe ist das Alter unbekannt -- None, nicht 0. Eine 0 hiesse
    "brandneu" und wuerde jeden Kandidaten aussortieren (AGENTS.md:
    Sentinel)."""
    a = _je(_sammle([_kante(A, B, 10, 10)]).knoten(None))[A]
    assert a["alter_tage"] is None


def test_die_linie_von_a_zaehlt_bei_a_hinaus_und_bei_b_hinein():
    a, b = (_je(_sammle([_kante(A, B, ppm_von=700, ppm_nach=20)]).knoten(HOEHE))[x]
            for x in (A, B))
    assert (a["raus_ppm"], a["rein_ppm"]) == (700, 20)
    assert (b["raus_ppm"], b["rein_ppm"]) == (20, 700)


def test_null_ppm_zaehlt_als_null_und_abgeschaltet_gar_nicht():
    kanten = [_kante(A, B, ppm_von=0, ppm_nach=50),
              _kante(A, C, ppm_von=400, aus_nach=True)]
    a = _je(_sammle(kanten).knoten(HOEHE))[A]
    assert a["raus_linien"] == 2 and a["raus_ppm"] == 200   # (0 + 400) / 2
    assert a["rein_linien"] == 1 and a["rein_ppm"] == 50


def test_ein_kanal_ohne_jede_aktive_linie_zaehlt_nicht():
    """Beide Seiten abgeschaltet: durch den Kanal geht nichts. Er wuerde
    sonst einen toten Knoten gross aussehen lassen."""
    kanten = [_kante(A, B, aus_von=True, aus_nach=True), _kante(A, C, 1, 1)]
    assert _je(_sammle(kanten).knoten(HOEHE))[A]["kanaele"] == 1


def test_die_eigene_linie_zaehlt_nicht_in_den_anker_der_gegenstelle():
    """Sonst setzte die Automatik den eigenen Satz nach dem eigenen Satz --
    ein Kreis, der sich selbst bestaetigt."""
    kanten = [_kante(ICH, A, ppm_von=5000, ppm_nach=1),
              _kante(B, A, ppm_von=100, ppm_nach=1),
              _kante(C, A, ppm_von=300, ppm_nach=1)]
    s = _sammle(kanten, gegenstellen=[A])
    assert _je(s.knoten(HOEHE))[A]["rein_ppm"] == 200
    assert s.anker_heute() == {A: {"rein_ppm": 200, "linien": 2}}


def test_der_sammler_haelt_keine_kanten_fest():
    """Der Graph hat zigtausend Kanten, die Anwendung 400 MB. Gemerkt
    werden Zahlen je Knoten, nie die Kante selbst."""
    s = graphwerte.Sammler(ICH, [])
    kante = _kante(A, B, 1, 1)
    s.sehen(kante)
    assert all(v is not kante for v in vars(s).values())
    assert not any(isinstance(v, list) and v and isinstance(v[0], dict)
                   for v in vars(s).values())


# ── Senke oder Quelle ──────────────────────────────────────────────────────

@pytest.mark.parametrize("rein,raus,erwartet", [
    (600, 100, "senke"),        # andere nehmen viel, um hinzukommen
    (100, 600, "quelle"),       # er nimmt viel, um wegzukommen
    (300, 200, "ausgeglichen"),
    (60, 0, "ausgeglichen"),    # doppelt, aber nur 60 ppm Abstand
    (120, 0, "senke"),
])
def test_rolle_aus_den_gebuehren(rein, raus, erwartet):
    assert graphwerte.rolle(rein, graphwerte.ROLLE_MIN_LINIEN,
                            raus, graphwerte.ROLLE_MIN_LINIEN) == erwartet


def test_mit_zu_wenigen_linien_bleibt_die_rolle_unklar():
    n = graphwerte.ROLLE_MIN_LINIEN
    assert graphwerte.rolle(900, n - 1, 10, n) == "unklar"
    assert graphwerte.rolle(900, n, 10, n - 1) == "unklar"
    assert graphwerte.rolle(None, 0, None, 0) == "unklar"


# ── Neue Wege ──────────────────────────────────────────────────────────────

def test_neue_wege_zaehlen_nur_knoten_ausserhalb_der_zwei_spruenge():
    """ICH -- A -- B ist schon da. C kennt B (schon in zwei Spruengen
    erreichbar) und D, E (neu). Ein Kanal zu C bringt also zwei neue
    Nachbarn, nicht drei."""
    kanten = [_kante(ICH, A, 1, 1), _kante(A, B, 1, 1),
              _kante(C, B, 1, 1), _kante(C, D, 1, 1), _kante(C, E, 1, 1)]
    c = _je(_sammle(kanten, gegenstellen=[A]).knoten(HOEHE))[C]
    assert c["neu_erreichbar"] == 2
    assert c["gemeinsame"] == 0
    assert c["ist_gegenstelle"] is False


def test_gemeinsame_gegenstellen_werden_gezaehlt():
    kanten = [_kante(ICH, A, 1, 1), _kante(ICH, B, 1, 1),
              _kante(C, A, 1, 1), _kante(C, B, 1, 1), _kante(C, D, 1, 1)]
    je = _je(_sammle(kanten, gegenstellen=[A, B]).knoten(HOEHE))
    assert je[C]["gemeinsame"] == 2
    assert je[A]["ist_gegenstelle"] is True


def test_je_knoten_steht_mit_welchen_eigenen_gegenstellen_er_verbunden_ist():
    """Fuer "Mein Netz" (04.12.2026): die Linien von einem Vorschlag zu den
    eigenen Gegenstellen, mit denen er schon einen Kanal hat. Die Zahl
    allein ("gemeinsame") sagt nicht, zu WELCHEN."""
    kanten = [_kante(ICH, A, 1, 1), _kante(ICH, B, 1, 1),
              _kante(C, B, 1, 1), _kante(C, A, 1, 1), _kante(D, A, 1, 1),
              _kante(E, F, 1, 1)]
    je = _je(_sammle(kanten, gegenstellen=[A, B]).knoten(HOEHE))
    assert je[C]["verbunden_mit"] == sorted([A, B])
    assert je[D]["verbunden_mit"] == [A]
    assert je[E]["verbunden_mit"] == []
    assert len(je[C]["verbunden_mit"]) == je[C]["gemeinsame"]


# ── Vorschlaege ────────────────────────────────────────────────────────────

def _kandidat(kennung, **werte):
    grund = {"kennung": kennung, "kanaele": 40, "kapazitaet": 200_000_000,
             "kap_median": 3_000_000, "alter_tage": 400, "raus_ppm": 100,
             "raus_linien": 40, "rein_ppm": 100, "rein_linien": 40,
             "rolle": "ausgeglichen", "neu_erreichbar": 10, "gemeinsame": 0,
             "ist_gegenstelle": False}
    return {**grund, **werte}


def test_vorschlaege_lassen_eigene_gegenstellen_und_kleine_weg():
    knoten = [
        _kandidat(A),
        _kandidat(B, ist_gegenstelle=True),
        _kandidat(C, kanaele=graphwerte.VORSCHLAG_MIN_KANAELE - 1),
        _kandidat(D, kap_median=graphwerte.VORSCHLAG_MIN_KAP_MEDIAN - 1),
        _kandidat(E, alter_tage=graphwerte.VORSCHLAG_MIN_ALTER_TAGE - 1),
        _kandidat(F, alter_tage=None),
        _kandidat(ICH),
    ]
    assert [k["kennung"] for k in
            graphwerte.vorschlaege(knoten, ICH)] == [A]


def test_vorschlaege_nach_neuen_wegen():
    knoten = [_kandidat(A, neu_erreichbar=5), _kandidat(B, neu_erreichbar=50),
              _kandidat(C, neu_erreichbar=0)]
    assert [k["kennung"] for k in
            graphwerte.vorschlaege(knoten, ICH, "wege")] == [B, A]


def test_vorschlaege_senken_zuerst():
    """Senke zuerst heisst: die staerksten Senken oben, nur Senken."""
    knoten = [_kandidat(A, rolle="senke", rein_ppm=900, raus_ppm=100),
              _kandidat(B, rolle="senke", rein_ppm=400, raus_ppm=100),
              _kandidat(C, rolle="quelle", rein_ppm=10, raus_ppm=900)]
    assert [k["kennung"] for k in
            graphwerte.vorschlaege(knoten, ICH, "senke")] == [A, B]
    assert [k["kennung"] for k in
            graphwerte.vorschlaege(knoten, ICH, "quelle")] == [C]


def test_vorschlaege_sind_begrenzt():
    knoten = [_kandidat("%064x" % i + "ab", neu_erreichbar=i)
              for i in range(1, 100)]
    assert len(graphwerte.vorschlaege(knoten, ICH, anzahl=7)) == 7


def test_eine_unbekannte_sortierung_ist_ein_fehler():
    with pytest.raises(ValueError):
        graphwerte.vorschlaege([], ICH, "beliebt")


# ── Der Anker je Gegenstelle ───────────────────────────────────────────────

def _tage(*werte, linien=graphwerte.ANKER_MIN_LINIEN):
    return [{"tag": "2026-12-%02d" % (i + 1), "rein_ppm": w, "linien": linien}
            for i, w in enumerate(werte)]


def test_der_anker_ist_der_median_der_letzten_tage():
    assert graphwerte.anker(_tage(300, 500, 400), 100) == 400


def test_ohne_genug_tage_gibt_es_keinen_anker():
    assert graphwerte.anker(_tage(300, 500), 100) is None
    assert graphwerte.anker([], 100) is None


def test_tage_mit_zu_wenig_linien_zaehlen_nicht():
    duenn = _tage(9000, 9000, 9000, linien=graphwerte.ANKER_MIN_LINIEN - 1)
    assert graphwerte.anker(duenn + _tage(200, 200), 100) is None


def test_der_anker_bleibt_in_der_naehe_des_netzes():
    """Eine Gegenstelle mit drei Kanaelen und einem Nachbarn, der 9.000 ppm
    nimmt, soll den eigenen Satz nicht ins Absurde treiben -- und eine, zu
    der alle 0 ppm nehmen, nicht auf null."""
    netz = 100
    assert graphwerte.anker(_tage(9000, 9000, 9000), netz) \
        == netz * graphwerte.ANKER_HOECHSTENS_FAKTOR
    assert graphwerte.anker(_tage(0, 0, 0), netz) \
        == int(netz * graphwerte.ANKER_MINDESTENS_FAKTOR)


def test_nur_die_juengsten_tage_zaehlen():
    """Der Verlauf kommt juengster Tag zuerst (wie aus der Ablage). Was vor
    dem Fenster liegt, zaehlt nicht -- sonst hinge der Satz wochenlang an
    einem Preis, den es nicht mehr gibt."""
    neu = _tage(*[200] * graphwerte.ANKER_TAGE)
    alt = _tage(*[900] * 20)
    assert graphwerte.anker(neu + alt, 100) == 200


# ── Anschluss an das Lesen im Strom ────────────────────────────────────────

def test_auswerten_reicht_jede_kante_an_den_sammler():
    kanten = [_kante(A, B, 10, 20), _kante(B, C, 30, 40)]
    s = graphwerte.Sammler(ICH, [])
    werte = gebuehren.auswerten(iter(kanten), ICH, sammler=s)
    assert werte["kanaele"] == 2
    assert sorted(_je(s.knoten(HOEHE))) == sorted([A, B, C])


def test_jeder_benutzte_feldname_steht_in_LNDs_eigener_tabelle():
    """Wie in test_gebuehren.py: kein Feldname aus der Erinnerung."""
    tabelle = {}
    datei = Path(__file__).with_name("lnd_graph_felder.tsv")
    for zeile in datei.read_text(encoding="utf-8").splitlines():
        if zeile and not zeile.startswith("#"):
            nachricht, feld, _ = zeile.split("\t")
            tabelle.setdefault(nachricht, set()).add(feld)
    quelle = Path(graphwerte.__file__).read_text(encoding="utf-8")
    kante = set(re.findall(
        r'"(channel_id|capacity|node[12]_(?:pub|policy))"', quelle))
    politik = set(re.findall(r'"(fee_rate_milli_msat|disabled)"', quelle))
    assert kante == {"channel_id", "capacity", "node1_pub", "node2_pub",
                     "node1_policy", "node2_policy"}
    assert politik == {"fee_rate_milli_msat", "disabled"}
    assert not kante - tabelle["ChannelEdge"]
    assert not politik - tabelle["RoutingPolicy"]
