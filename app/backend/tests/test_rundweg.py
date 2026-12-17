"""Die Suche nach einem Rundweg fuers Umschichten -- genug Zeit, kleinere
Betraege, und wo es hing.

DER BEFUND VOM 17.12.2026, aus dem Betrieb: zwei Umschichtungen nacheinander
endeten mit FAILURE_REASON_TIMEOUT. Nachgemessen an LNDs Wegwissen: die Suche
hing NIE zweimal an derselben Stelle, sie kam voran und wurde nach 60 Sekunden
abgebrochen. In der Oberflaeche stand "Es liess sich kein Rundweg finden".

Alle Namen, Kennungen und Betraege hier sind ausgedacht.
"""
import pytest

from satcortex import lnd, rundweg

ZIEL = "02" + "ab" * 32
VON, ZURUECK = "111", "222"


def _htlc(nummer, schritte=5, index=None, code="TEMPORARY_CHANNEL_FAILURE",
          stand="FAILED", von_ms=1_000, bis_ms=3_000):
    """Ein Versuch, wie ihn SendPaymentV2 im Strom mitschickt."""
    hops = [{"chan_id": VON if i == 0 else ZURUECK if i == schritte - 1
             else str(500 + i), "amt_to_forward_msat": "10000000"}
            for i in range(schritte)]
    zeile = {"attempt_id": str(nummer), "status": stand,
             "route": {"hops": hops},
             "attempt_time_ns": str(von_ms * 1_000_000),
             "resolve_time_ns": str(bis_ms * 1_000_000), "failure": None}
    if stand == "FAILED" and index is not None:
        zeile["failure"] = {"code": code, "failure_source_index": index}
    return zeile


class Suchattrappe:
    """Ein LND, das je Zahlung einen vorbereiteten Strom liefert.

    Eine Zeile "ausbleiben" heisst: kein Wort mehr in der Frist.
    """

    def __init__(self, *laeufe):
        self.laeufe = list(laeufe)
        self.rechnungen = []
        self.gesendet = []
        self.fristen = []
        self.uhr = 0.0
        # Wie lange jeder Lauf auf der Uhr der Attrappe dauert.
        self.dauer = None

    def ruf(self, pfad, macaroon="readonly", daten=None, zeitlimit=None):
        import base64
        assert pfad == "/v1/invoices", pfad
        self.rechnungen.append(daten)
        nummer = len(self.rechnungen)
        return {"payment_request": f"lnbc{nummer}",
                "r_hash": base64.b64encode(bytes([nummer]) * 32).decode()}

    def strom(self, pfad, daten, macaroon="readonly", zeitlimit=None):
        self.gesendet.append(daten)
        self.fristen.append(zeitlimit)
        lauf = self.laeufe.pop(0)
        self.uhr += (daten["timeout_seconds"] if self.dauer is None
                     else self.dauer)
        for m in lauf:
            if m == "ausbleiben":
                raise lnd.Beschaeftigt("kein Wort innerhalb der Frist")
            yield {"result": m}


def _gescheitert(grund, *htlcs):
    # LND loescht die gescheiterten Versuche, sobald die Zahlung zu Ende ist:
    # die LETZTE Meldung traegt sie nicht mehr.
    return [{"status": "IN_FLIGHT", "htlcs": list(htlcs)},
            {"status": "FAILED", "failure_reason": "FAILURE_REASON_" + grund,
             "htlcs": []}]


def _angekommen(betrag, gebuehr):
    return [{"status": "IN_FLIGHT", "htlcs": []},
            {"status": "SUCCEEDED", "value_sat": str(betrag),
             "fee_sat": str(gebuehr), "htlcs": []}]


def _suche(a, betrag=20_000, grenze=200, weiter=lambda: True, kleiner=True):
    meldungen, gemerkt = [], []
    ergebnis = rundweg.suchen(
        a, VON, ZIEL, betrag, grenze, melden=meldungen.append,
        merken=gemerkt.append, weiter=weiter, uhr=lambda: a.uhr,
        kleiner=kleiner)
    return ergebnis, meldungen, gemerkt


# ── Genug Zeit ─────────────────────────────────────────────────────────────

def test_die_suche_bekommt_fuenf_minuten_statt_einer():
    """60 Sekunden reichten fuer 15 bis 24 Versuche, dann war Schluss -- und
    es gab noch Wege zu probieren (FAILURE_REASON_TIMEOUT heisst genau das)."""
    a = Suchattrappe(*[_gescheitert("TIMEOUT") for _ in range(3)])
    _suche(a)
    assert sum(d["timeout_seconds"] for d in a.gesendet) == 300
    assert rundweg.GESAMT_SEKUNDEN == 300
    assert rundweg.GESAMT_SEKUNDEN >= 4 * lnd.ZAHLUNG_ZEITLIMIT_SEKUNDEN


def test_unser_warten_endet_nicht_vor_lnds_zeitlimit():
    a = Suchattrappe(*[_gescheitert("TIMEOUT") for _ in range(3)])
    _suche(a)
    for daten, frist in zip(a.gesendet, a.fristen):
        assert frist > daten["timeout_seconds"]


def test_die_eigene_rechnung_lebt_laenger_als_die_suche():
    """Eine Rechnung, die waehrend der Suche ablaeuft, laesst jeden spaeten
    Treffer am eigenen Knoten scheitern."""
    a = Suchattrappe(_gescheitert("TIMEOUT"))
    _suche(a, betrag=1_500)          # zu klein zum Halbieren: ein Schritt
    [daten] = a.gesendet
    assert daten["timeout_seconds"] == 300
    assert int(a.rechnungen[0]["expiry"]) >= 2 * 300


def test_das_bezahlen_fremder_rechnungen_behaelt_seine_minute():
    assert lnd.ZAHLUNG_ZEITLIMIT_SEKUNDEN == 60


# ── Mit kleinerem Betrag weitersuchen ──────────────────────────────────────

def test_traegt_kein_weg_den_ganzen_betrag_geht_es_mit_der_haelfte_weiter():
    a = Suchattrappe(_gescheitert("TIMEOUT"), _angekommen(10_000, 12))
    ergebnis, _, _ = _suche(a)
    assert [int(r["value"]) for r in a.rechnungen] == [20_000, 10_000]
    assert ergebnis["lage"] == "fertig"
    assert ergebnis["betrag"] == 10_000 and ergebnis["gebuehr"] == 12
    assert ergebnis["schritt"] == 2


@pytest.mark.parametrize("grund", ["TIMEOUT", "NO_ROUTE"])
def test_ohne_wunsch_bleibt_es_bei_einem_betrag(grund):
    """Entscheidung vom 17.12.2026, vor dem Ausliefern: ob weniger als der
    eingegebene Betrag den Rundweg wert ist, entscheidet der Mensch. Die
    Vorgabe ist deshalb AUS, auch fuer jeden, der suchen() ohne Angabe
    ruft."""
    a = Suchattrappe(_gescheitert(grund, _htlc(1, index=1)),
                     _angekommen(10_000, 1))
    ergebnis = rundweg.suchen(
        a, VON, ZIEL, 20_000, 200, melden=lambda _t: None,
        merken=lambda _v: None, uhr=lambda: a.uhr)
    assert ergebnis["lage"] == "gescheitert" and ergebnis["betrag"] == 20_000
    [einzige] = a.gesendet
    # Und die ganze Zeit gehoert diesem einen Betrag.
    assert einzige["timeout_seconds"] == rundweg.GESAMT_SEKUNDEN


def test_nach_einem_erfolg_wird_nichts_mehr_losgeschickt():
    a = Suchattrappe(_angekommen(20_000, 29))
    ergebnis, _, _ = _suche(a)
    assert len(a.gesendet) == 1 and ergebnis["lage"] == "fertig"


def test_die_gebuehrengrenze_schrumpft_mit_dem_betrag():
    """Die halbe Menge zur vollen Gebuehr waere der doppelte Preis."""
    a = Suchattrappe(*[_gescheitert("NO_ROUTE") for _ in range(3)])
    _suche(a, betrag=20_000, grenze=200)
    assert [d["fee_limit_sat"] for d in a.gesendet] == ["200", "100", "50"]
    a = Suchattrappe(*[_gescheitert("NO_ROUTE") for _ in range(3)])
    _suche(a, betrag=20_000, grenze=0)
    assert {d["fee_limit_sat"] for d in a.gesendet} == {"0"}, \
        "eine ausdrueckliche Null bleibt null"


@pytest.mark.parametrize("betrag,erwartet", [
    (20_000, [20_000, 10_000, 5_000]),
    (3_000, [3_000, 1_500]),          # unter 1.000 sat lohnt kein Rundweg
    (1_500, [1_500]),
    (1, [1]),
])
def test_halbiert_wird_hoechstens_zweimal(betrag, erwartet):
    assert rundweg.betraege(betrag) == erwartet


def test_gesparte_zeit_kommt_dem_naechsten_schritt_zugute():
    """"Kein Weg" steht oft nach Sekunden fest -- die uebrige Zeit gehoert
    dem kleineren Betrag."""
    a = Suchattrappe(*[_gescheitert("NO_ROUTE") for _ in range(3)])
    a.dauer = 10
    _suche(a)
    erste, zweite, dritte = [d["timeout_seconds"] for d in a.gesendet]
    assert erste == 100 and zweite == 145 and dritte == 280


@pytest.mark.parametrize("grund", ["ERROR", "INCORRECT_PAYMENT_DETAILS",
                                   "CANCELED"])
def test_ein_fehler_der_nichts_mit_der_menge_zu_tun_hat_beendet_die_suche(
        grund):
    a = Suchattrappe(_gescheitert(grund))
    ergebnis, _, _ = _suche(a)
    assert len(a.gesendet) == 1
    assert ergebnis["lage"] == "gescheitert"
    assert ergebnis["grund"] == "FAILURE_REASON_" + grund


def test_bei_offenem_ausgang_wird_nie_ein_zweites_mal_losgeschickt():
    """DIE GEFAHR beim Weitersuchen: bleibt der Ausgang offen, kann die erste
    Zahlung noch ankommen. Eine zweite waere doppelt umgeschichtet."""
    a = Suchattrappe([{"status": "IN_FLIGHT", "htlcs": []}, "ausbleiben"],
                     _angekommen(10_000, 1))
    ergebnis, _, _ = _suche(a)
    assert len(a.gesendet) == 1
    assert ergebnis["lage"] == "unklar"
    assert ergebnis["kennung"] == "01" * 32


def test_beim_herunterfahren_faengt_kein_neuer_schritt_an():
    a = Suchattrappe(_gescheitert("TIMEOUT"), _angekommen(10_000, 1))
    ergebnis, _, _ = _suche(a, weiter=lambda: False)
    assert len(a.gesendet) == 1 and ergebnis["lage"] == "gescheitert"


def test_ist_lnd_schon_bei_der_rechnung_weg_ging_nichts_los():
    class Weg(Suchattrappe):
        def ruf(self, *a, **k):
            raise lnd.Beschaeftigt("keine Antwort")
    ergebnis, _, _ = _suche(Weg())
    assert ergebnis["lage"] == "gescheitert"
    assert ergebnis["grund"] == "lnd_antwortet_nicht"


# ── Wo es hing ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("schritte,index,erwartet", [
    (5, 0, "bei_dir"),        # der eigene Kanal trug nicht
    (5, 1, "ab_von"),         # der Partner des Ausgangskanals kam nicht weiter
    (5, 2, "unterwegs"),
    (5, 3, "vor_nach"),       # der Knoten vor dem Rueckweg-Partner
    (5, 4, "bei_nach"),       # der Rueckweg-Partner konnte nicht zurueckgeben
    (3, 1, "ab_von"),         # nur zwei Partner: ab dem ersten ging nichts
    (3, 2, "bei_nach"),
    (2, 1, "bei_nach"),       # hinaus und zurueck ueber denselben Knoten
])
def test_die_stelle_kommt_aus_der_nummer_des_knotens(schritte, index, erwartet):
    """failure_source_index: 0 sind wir selbst, i ist der i-te Schritt des
    Wegs (lnrpc.Failure, v0.21.8-beta)."""
    assert rundweg.stelle(_htlc(1, schritte, index)) == erwartet


@pytest.mark.parametrize("versuch,erwartet", [
    (_htlc(1, 5, None, stand="IN_FLIGHT"), None),
    (_htlc(1, 5, 5), None),                      # bis zu uns gekommen
    (_htlc(1, 5, 0, code="UNREADABLE_FAILURE"), "unterwegs"),
    (_htlc(1, 5, 0, code="UNKNOWN_FAILURE"), "unterwegs"),
    (_htlc(1, 5, None), "unterwegs"),            # gescheitert, ohne Angabe
    ({"status": "FAILED", "failure": {"failure_source_index": 1}}, "unterwegs"),
])
def test_was_lnd_nicht_sagt_wird_nicht_behauptet(versuch, erwartet):
    """Eine unlesbare Antwort traegt die Nummer 0 -- das hiesse "es lag an
    dir", und das weiss niemand."""
    assert rundweg.stelle(versuch) == erwartet


def test_die_versuche_ueberleben_das_aufraeumen_von_lnd():
    """Die letzte Meldung hat htlcs: [] -- wer nur sie liest, weiss nichts."""
    a = Suchattrappe(
        _gescheitert("TIMEOUT", _htlc(1, index=1), _htlc(2, index=3)),
        _gescheitert("TIMEOUT", _htlc(3, index=3)),
        _gescheitert("NO_ROUTE", _htlc(4, index=2)))
    ergebnis, _, _ = _suche(a)
    assert ergebnis["versuche"] == 4
    assert ergebnis["gehangen"] == {"ab_von": 1, "vor_nach": 2, "unterwegs": 1}
    assert ergebnis["grund"] == "FAILURE_REASON_NO_ROUTE"


def test_ein_versuch_zaehlt_einmal_auch_wenn_er_in_jeder_meldung_steht():
    lauf = [{"status": "IN_FLIGHT",
             "htlcs": [_htlc(1, stand="IN_FLIGHT", bis_ms=0)]},
            {"status": "IN_FLIGHT", "htlcs": [_htlc(1, index=3)]},
            {"status": "IN_FLIGHT",
             "htlcs": [_htlc(1, index=3), _htlc(2, index=1)]},
            {"status": "FAILED", "failure_reason": "FAILURE_REASON_ERROR"}]
    ergebnis, meldungen, _ = _suche(Suchattrappe(lauf))
    assert ergebnis["versuche"] == 2
    assert ergebnis["gehangen"] == {"vor_nach": 1, "ab_von": 1}
    # Waehrend der Suche steht es auch schon da -- dafuer gibt es das Ganze.
    assert [m["versuche"] for m in meldungen if "versuche" in m][-1] == 2


def test_die_kennung_steht_da_bevor_es_ein_ergebnis_gibt():
    """Startet die Anwendung mittendrin neu, ist die Kennung das Einzige,
    womit sich die Zahlung noch verfolgen laesst."""
    lauf = [{"status": "IN_FLIGHT", "payment_hash": "ee" * 32, "htlcs": []},
            {"status": "FAILED", "failure_reason": "FAILURE_REASON_ERROR"}]
    _, meldungen, _ = _suche(Suchattrappe(lauf))
    assert "ee" * 32 in [m.get("kennung") for m in meldungen]


def test_ein_neuer_schritt_vergisst_die_kennung_des_vorigen():
    """Sonst faende ein Nachsehen nach dem Neustart "gescheitert", waehrend
    der zweite Schritt laeuft -- und der Knopf waere frei."""
    lauf = [{"status": "IN_FLIGHT", "payment_hash": "ee" * 32, "htlcs": []},
            {"status": "FAILED", "failure_reason": "FAILURE_REASON_NO_ROUTE"}]
    _, meldungen, _ = _suche(Suchattrappe(lauf, _angekommen(10_000, 1)))
    [zweiter] = [m for m in meldungen if m.get("schritt") == 2]
    assert zweiter["kennung"] == ""


def test_gemerkt_wird_jeder_versuch_mit_kanaelen_und_zeit():
    """Fuer die Liste "Was durch deinen Knoten ging": LND vergisst die
    gescheiterten Versuche, und dann stuende dort "von dir" und "an dich"
    statt "Umschichten"."""
    a = Suchattrappe(_gescheitert("ERROR", _htlc(7, index=1)))
    _, _, [versuche] = _suche(a)
    [v] = versuche
    assert v["raus_kanal"] == VON and v["rein_kanal"] == ZURUECK
    assert (v["von_ms"], v["bis_ms"], v["betrag"]) == (1_000, 3_000, 10_000)
    assert v["versuch"].endswith(":7")


def test_ein_versuch_ohne_ende_wird_mit_einem_gemerkt():
    """bis_ms 0 heisst "laeuft noch" -- fuer immer gemerkt, zaehlte damit
    jede spaetere Zahlung ueber diese Kanaele als Umschichten."""
    a = Suchattrappe(_gescheitert(
        "ERROR", _htlc(7, stand="IN_FLIGHT", bis_ms=0)))
    _, _, [[v]] = _suche(a)
    assert v["bis_ms"] > v["von_ms"]


# ── Das Mitschreiben darf das Geld nicht stoeren ───────────────────────────
#
# Beim Gegenlesen gefunden (17.12.2026), vor dem Ausliefern: warf das
# Mitschreiben, riss es die laufende Zahlung mit. Eine geglueckte Umschichtung
# hiess dann "unklar" und der Knopf blieb zu.

def test_scheitert_das_merken_bleibt_das_ergebnis():
    def kaputt(_versuche):
        raise OSError("database is locked")
    a = Suchattrappe([{"status": "IN_FLIGHT", "htlcs": [_htlc(1, index=2)]},
                      *_angekommen(20_000, 5)])
    ergebnis = rundweg.suchen(a, VON, ZIEL, 20_000, 200, melden=lambda _t: None,
                              merken=kaputt, uhr=lambda: a.uhr)
    assert ergebnis["lage"] == "fertig" and ergebnis["gebuehr"] == 5


def test_ein_unlesbarer_versuch_reisst_die_zahlung_nicht_mit():
    """Und die Kennung steht trotzdem da: ohne sie laesst sich ein offener
    Ausgang nicht mehr verfolgen."""
    krumm = {**_htlc(1), "failure": {"code": "X",
                                     "failure_source_index": "keine Zahl"}}
    lauf = [{"status": "IN_FLIGHT", "payment_hash": "ee" * 32,
             "htlcs": [krumm]}, *_angekommen(20_000, 5)]
    ergebnis, meldungen, _ = _suche(Suchattrappe(lauf))
    assert ergebnis["lage"] == "fertig"
    assert "ee" * 32 in [m.get("kennung") for m in meldungen]
