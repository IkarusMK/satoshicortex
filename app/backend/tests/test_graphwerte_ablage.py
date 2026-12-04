"""Was von der Tagesmessung des Graphen aufgehoben wird -- und die
verpassten Weiterleitungen aus dem HTLC-Strom.

Zwei neue Dinge in der Ablage (03.12.2026):
  * die Werte je Knoten (graphwerte.Sammler) -- fuer die Vorschlaege und fuer
    "Knoten ansehen". Nur der juengste Tag, ersetzt im Ganzen.
  * je eigener Gegenstelle, was die anderen nehmen, um zu ihr zu kommen --
    als Verlauf, weil der Anker ein Median ueber Tage ist.
Und eine neue Frage an die bestehende HTLC-Tabelle: welche Weiterleitungen
an unserer Seite gescheitert sind, je ausgehendem Kanal.
"""
import pytest

from satcortex import store

A, B, C = ("%02x" % i * 33 for i in range(1, 4))


@pytest.fixture
def ablage(tmp_path):
    a = store.Ablage(str(tmp_path / "auswertung.db"))
    yield a
    a.schliesse()


def _knoten(kennung, **werte):
    return {"kennung": kennung, "kanaele": 12, "kapazitaet": 50_000_000,
            "kap_median": 2_000_000, "kap_min": 500_000,
            "alter_tage": 400, "raus_ppm": 100,
            "raus_linien": 12, "rein_ppm": 300, "rein_linien": 12,
            "rolle": "senke", "neu_erreichbar": 7, "gemeinsame": 1,
            "ist_gegenstelle": False, **werte}


# ── Werte je Knoten ────────────────────────────────────────────────────────

def test_die_werte_je_knoten_kommen_zurueck_wie_gemerkt(ablage):
    ablage.graphknoten_ersetzen("2026-12-03", [_knoten(A), _knoten(B, alter_tage=None)])
    a = ablage.graphknoten(A)
    assert a == {**_knoten(A), "tag": "2026-12-03"}
    assert ablage.graphknoten(B)["alter_tage"] is None
    assert ablage.graphknoten(C) is None


def test_eine_bestehende_ablage_bekommt_den_kleinsten_kanal_nachgereicht(
        tmp_path):
    """Seit 1.8.0 (04.12.2026). Die Tabelle steht als CREATE TABLE IF NOT
    EXISTS da -- auf einer Ablage, die es schon gibt, kaeme die Spalte nie
    an, und die naechste Tagesmessung scheiterte beim Schreiben."""
    pfad = str(tmp_path / "alt.db")
    alt = store.Ablage(pfad)
    alt.v.execute("DROP TABLE graphknoten")
    alt.v.execute(
        "CREATE TABLE graphknoten (kennung TEXT PRIMARY KEY, tag TEXT NOT "
        "NULL, kanaele INTEGER NOT NULL, kapazitaet INTEGER NOT NULL, "
        "kap_median INTEGER, alter_tage INTEGER, raus_ppm INTEGER, "
        "raus_linien INTEGER NOT NULL, rein_ppm INTEGER, rein_linien INTEGER "
        "NOT NULL, rolle TEXT NOT NULL, neu_erreichbar INTEGER NOT NULL, "
        "gemeinsame INTEGER NOT NULL, ist_gegenstelle INTEGER NOT NULL)")
    alt.v.execute(
        "INSERT INTO graphknoten VALUES (?, '2026-12-03', 12, 50000000, "
        "2000000, 400, 100, 12, 300, 12, 'senke', 7, 1, 0)", (A,))
    alt.v.commit()
    alt.schliesse()

    neu = store.Ablage(pfad)
    try:
        # Die Zeile von vorher bleibt lesbar -- ohne Wert, nicht mit 0.
        assert neu.graphknoten(A)["kap_min"] is None
        neu.graphknoten_ersetzen("2026-12-04", [_knoten(B)])
        assert neu.graphknoten(B)["kap_min"] == 500_000
    finally:
        neu.schliesse()


def test_eine_neue_messung_ersetzt_die_alte_ganz(ablage):
    """Ein Knoten, der heute nicht mehr im Graphen steht, darf nicht mit
    den Zahlen von gestern weiter vorgeschlagen werden."""
    ablage.graphknoten_ersetzen("2026-12-02", [_knoten(A), _knoten(B)])
    ablage.graphknoten_ersetzen("2026-12-03", [_knoten(B, kanaele=99)])
    assert ablage.graphknoten(A) is None
    assert [k["kennung"] for k in ablage.graphknoten_alle()] == [B]
    assert ablage.graphknoten(B)["kanaele"] == 99
    assert ablage.graphknoten_tag() == "2026-12-03"


def test_ohne_messung_gibt_es_keinen_tag(ablage):
    assert ablage.graphknoten_tag() is None
    assert ablage.graphknoten_alle() == []


def test_ist_gegenstelle_kommt_als_wahrheitswert_zurueck(ablage):
    ablage.graphknoten_ersetzen("2026-12-03", [_knoten(A, ist_gegenstelle=True)])
    assert ablage.graphknoten(A)["ist_gegenstelle"] is True


# ── Mit welchen eigenen Gegenstellen ein Knoten verbunden ist (04.12.2026) ──

def test_die_verbindungen_zu_eigenen_gegenstellen_werden_mit_gemerkt(ablage):
    """Fuer die Linien in "Mein Netz". Sie gehoeren nicht in die Werte je
    Knoten -- "Knoten ansehen" zeigt weiter genau die."""
    ablage.graphknoten_ersetzen("2026-12-04", [
        _knoten(A, verbunden_mit=[C, B]), _knoten(B, verbunden_mit=[]),
        _knoten(C)])
    assert ablage.graphnachbarn([A, B, C]) == {A: [B, C]}
    assert ablage.graphnachbarn([B]) == {}
    assert "verbunden_mit" not in ablage.graphknoten(A)


def test_mit_der_neuen_messung_gehen_auch_die_alten_verbindungen(ablage):
    """Eine Linie von gestern zu einem Kanal, den es heute nicht mehr gibt,
    waere eine erfundene Verbindung."""
    ablage.graphknoten_ersetzen("2026-12-03", [_knoten(A, verbunden_mit=[B])])
    ablage.graphknoten_ersetzen("2026-12-04", [_knoten(A, verbunden_mit=[C])])
    assert ablage.graphnachbarn([A]) == {A: [C]}


def test_ohne_kennungen_wird_nichts_gefragt(ablage):
    assert ablage.graphnachbarn([]) == {}


# ── Der Anker je Gegenstelle ───────────────────────────────────────────────

def test_der_ankerverlauf_kommt_juengster_tag_zuerst(ablage):
    for tag, ppm in (("2026-12-01", 100), ("2026-12-03", 300),
                     ("2026-12-02", 200)):
        ablage.anker_merken(tag, {A: {"rein_ppm": ppm, "linien": 8}})
    assert [z["rein_ppm"] for z in ablage.anker_verlauf(A)] == [300, 200, 100]
    assert ablage.anker_verlauf(B) == []


def test_derselbe_tag_ersetzt_sich_selbst(ablage):
    ablage.anker_merken("2026-12-03", {A: {"rein_ppm": 100, "linien": 8}})
    ablage.anker_merken("2026-12-03", {A: {"rein_ppm": 150, "linien": 9}})
    assert ablage.anker_verlauf(A) == [
        {"tag": "2026-12-03", "rein_ppm": 150, "linien": 9}]


def test_der_ankerverlauf_wird_aufgeraeumt(ablage):
    for tag in range(1, 31):
        ablage.anker_merken(f"2026-11-{tag:02d}", {A: {"rein_ppm": tag, "linien": 8}})
    ablage.anker_aufraeumen(behalten=5)
    assert [z["tag"] for z in ablage.anker_verlauf(A, tage=50)] == [
        "2026-11-30", "2026-11-29", "2026-11-28", "2026-11-27", "2026-11-26"]


# ── Verpasste Weiterleitungen ──────────────────────────────────────────────

GRUENDE = ("INSUFFICIENT_BALANCE", "HTLC_EXCEEDS_MAX", "LINK_NOT_ELIGIBLE")


def _fehl(zeit_ms, rein, raus, grund, betrag=10_000, gebuehr=3,
          art="link_fehl"):
    return {"zeit_ms": zeit_ms, "art": art, "rein_kanal": rein,
            "raus_kanal": raus, "betrag": betrag, "gebuehr": gebuehr,
            "grund": grund}


def test_verpasst_zaehlt_je_ausgehendem_kanal_und_grund(ablage):
    for e in (_fehl(1000, "11", "22", "INSUFFICIENT_BALANCE", 50_000, 10),
              _fehl(2000, "33", "22", "INSUFFICIENT_BALANCE", 70_000, 14),
              _fehl(3000, "11", "22", "HTLC_EXCEEDS_MAX", 400_000, 80),
              _fehl(4000, "22", "11", "LINK_NOT_ELIGIBLE", 5_000, 1)):
        ablage.htlc_merken(e)
    zeilen = {(z["raus_kanal"], z["grund"]): z
              for z in ablage.htlc_verpasst(0, GRUENDE)}
    assert zeilen[("22", "INSUFFICIENT_BALANCE")] == {
        "raus_kanal": "22", "grund": "INSUFFICIENT_BALANCE", "anzahl": 2,
        "betrag": 120_000, "gebuehr": 24, "zuletzt_ms": 2000}
    assert zeilen[("22", "HTLC_EXCEEDS_MAX")]["betrag"] == 400_000
    assert zeilen[("11", "LINK_NOT_ELIGIBLE")]["anzahl"] == 1


def test_verpasst_kennt_nur_weiterleitungen_und_nur_diese_gruende(ablage):
    """Eigene Zahlungen (kein Eingangskanal), Eingaenge (kein Ausgang), ein
    Grund ausserhalb der Liste, eine gelungene Zeile und eine zu alte: alles
    nicht verpasst."""
    for e in (_fehl(5000, None, "22", "INSUFFICIENT_BALANCE"),
              _fehl(5000, "0", "22", "INSUFFICIENT_BALANCE"),
              _fehl(5000, "11", "0", "INSUFFICIENT_BALANCE"),
              _fehl(5000, "11", "22", "UNKNOWN_INVOICE"),
              _fehl(5000, "11", "22", None, art="erledigt"),
              _fehl(10, "11", "22", "INSUFFICIENT_BALANCE")):
        ablage.htlc_merken(e)
    assert ablage.htlc_verpasst(1000, GRUENDE) == []


def test_ohne_gruende_wird_nichts_gefragt(ablage):
    ablage.htlc_merken(_fehl(5000, "11", "22", "INSUFFICIENT_BALANCE"))
    assert ablage.htlc_verpasst(0, ()) == []


# ── Ohne Datenbank ─────────────────────────────────────────────────────────

def test_die_leere_ablage_kennt_alles_und_gibt_leeres():
    leer = store.LeereAblage("kein Schreibrecht")
    leer.graphknoten_ersetzen("2026-12-03", [_knoten(A)])
    leer.anker_merken("2026-12-03", {A: {"rein_ppm": 1, "linien": 9}})
    assert leer.graphknoten(A) is None
    assert leer.graphknoten_alle() == []
    assert leer.graphknoten_tag() is None
    assert leer.anker_verlauf(A) == []
    assert leer.anker_aufraeumen() == 0
    assert leer.htlc_verpasst(0, GRUENDE) == []
