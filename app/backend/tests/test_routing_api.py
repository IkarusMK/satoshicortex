"""Routing-Betrieb, zweiter Teil (03.12.2026): Partner nach Daten waehlen.

Aus dem Betrieb: die Gegenstellen so waehlen, dass der Knoten nicht einfach
leergesaugt wird, sondern dass wirklich Fluss da ist. Vier Teile, alle aus
dem eigenen Knoten:

  F1  Vorschlaege fuer neue Kanaele aus dem eigenen Graphen
      (/lightning/kandidaten, und die Werte bei "Knoten ansehen")
  F2  der Anker der Gebuehren-Automatik je Gegenstelle statt Netz-Median
  F3  ein Rabatt fuer den Rueckweg auf fast leeren Kanaelen (inbound fee)
  F4  verpasste Weiterleitungen je Kanal (/lightning/verpasst)

Die Rechnung pruefen test_graphwerte.py und test_kanalsteuerung.py; hier
geht es darum, dass die Teile an der Anwendung haengen.
"""
import json
import time

import pytest

from satcortex import lnd
from test_api import (  # noqa: F401 -- client ist eine Fixture
    LndMitNetzgraph, ROUTING_KANAL, ROUTING_LINIE, _fuellstaende, _messen,
    _messreihe, _richte_ein, client)

ICH = "03ab"                                   # identity_pubkey der Attrappe
PARTNER = ROUTING_KANAL["remote_pubkey"]
KANDIDAT = "02" + "ee" * 32
KLEIN = "02" + "ff" * 32
HOEHE = 900_000
NETZ = [120, 130, 125, 140, 135, 128, 132, 138]    # Median 125 (Band)


def _scid(hoehe):
    return str((hoehe << 40) | (1 << 16))


def _kante(von, nach, ppm_von, ppm_nach, kapazitaet=2_000_000,
           alter_tage=200):
    return {"channel_id": _scid(HOEHE - 144 * alter_tage),
            "capacity": str(kapazitaet), "node1_pub": von, "node2_pub": nach,
            "node1_policy": {"fee_rate_milli_msat": str(ppm_von)},
            "node2_policy": {"fee_rate_milli_msat": str(ppm_nach)}}


def _netz():
    """Der Graph: das Netz fuer den Median, der eigene Kanal, sechs fremde
    Wege zum Partner (400 ppm), ein Kandidat mit zwoelf Kanaelen, zu dem
    alle viel nehmen (eine Senke), und ein kleiner."""
    kanten = [_kante("aa" * 33, "bb" * 33, s, s) for s in (50, 100, 125, 150, 900)]
    kanten.append(_kante(ICH, PARTNER, 125, 10))
    kanten += [_kante("%02x" % i * 33, PARTNER, 400, 20) for i in range(10, 16)]
    kanten += [_kante("%02x" % i * 33, KANDIDAT, 500, 100) for i in range(20, 32)]
    kanten += [_kante("%02x" % i * 33, KLEIN, 500, 100) for i in range(40, 43)]
    return kanten


class LndRouting(LndMitNetzgraph):
    """Ein Knoten, der sich merkt, was gesetzt wurde, und es im
    Gebuehrenbericht wieder nennt -- wie ein echter.

    Seit der Durchsicht vom 03.12.2026 fasst die Anwendung den eingehenden
    Satz nur an, wenn LND ihn nennt und er leer oder ihr eigener ist. Ein
    Bericht, der nichts nennt (wie diese Attrappe bis dahin), heisst seitdem
    "unbekannt" -- genau wie bei einem LND vor 0.18.
    """

    def __init__(self):
        super().__init__()
        self.kanten = _netz()
        # Kanalpunkt -> Felder des Gebuehrenberichts, die gerade gelten.
        self.geltend = {}
        self.vor_018 = False             # kennt keine eingehenden Gebuehren
        self.bericht_kaputt = False
        self.abgelehnt = set()           # Kanalpunkte, die LND ablehnt
        self.knoteninfo_gefragt = []
        self.kanaele_kaputt = False
        self.knoteninfo_kaputt = False
        # Jede Aenderung, nicht nur die letzte: hinter "fest" mit Hoechstbetrag
        # nach Fuellstand laeuft gleich die Automatik ein zweites Mal.
        self.politiken = []

    def _zeile(self, punkt):
        """Eine Zeile von /v1/fees -- zuerst mit den Werten der Linie."""
        zeile = {"channel_point": punkt, "base_fee_msat": "0",
                 "fee_per_mil": "150", "inbound_base_fee_msat": 0,
                 "inbound_fee_per_mil": 0, **self.geltend.get(punkt, {})}
        if self.vor_018:
            zeile.pop("inbound_base_fee_msat")
            zeile.pop("inbound_fee_per_mil")
        return zeile

    def _setzen(self, daten):
        """UpdateChannelPolicy: ablehnen wie LND, oder sich merken."""
        self.politiken.append(daten)
        punkt = "{funding_txid_str}:{output_index}".format(**daten["chan_point"])
        if self.vor_018 and "inbound_fee" in daten:
            # RESTJsonUnmarshalOpts ohne DiscardUnknown (lnrpc/rpc_utils.go).
            raise lnd.LndFehler('proto: unknown field "inbound_fee"')
        if punkt in self.abgelehnt:
            raise lnd.LndFehler("edge not found")
        neu = {"base_fee_msat": daten["base_fee_msat"],
               "fee_per_mil": str(daten["fee_rate_ppm"])}
        if "inbound_fee" in daten:
            neu.update(inbound_base_fee_msat=daten["inbound_fee"]["base_fee_msat"],
                       inbound_fee_per_mil=daten["inbound_fee"]["fee_rate_ppm"])
        self.geltend[punkt] = {**self.geltend.get(punkt, {}), **neu}

    def brocken(self, pfad, macaroon="readonly", zeitlimit=None,
                haeppchen=256 * 1024):
        self.graph_gelesen += 1
        roh = json.dumps({"nodes": [], "edges": self.kanten}).encode()
        for i in range(0, len(roh), 200):
            yield roh[i:i + 200]

    def ruf(self, pfad, macaroon="readonly", daten=None, zeitlimit=None):
        nackt = pfad.split("?")[0]
        if nackt == "/v1/getinfo":
            return {**super().ruf(pfad, macaroon, daten, zeitlimit),
                    "block_height": HOEHE}
        if nackt == "/v1/fees":
            if self.bericht_kaputt:
                raise lnd.LndFehler("feereport kaputt")
            return {"channel_fees": [self._zeile(k["channel_point"])
                                     for k in self.kanaele_roh]}
        if nackt == "/v1/chanpolicy":
            self._setzen(daten)
        if nackt == "/v1/channels" and daten is None and self.kanaele_kaputt:
            raise lnd.LndFehler("listchannels kaputt")
        if nackt.startswith("/v1/graph/node/"):
            self.knoteninfo_gefragt.append(nackt)
            if self.knoteninfo_kaputt:
                raise lnd.LndFehler("unable to find node")
            return {"node": {"alias": "Kandidat", "last_update": int(time.time()),
                             "addresses": [{"addr": "198.51.100.4:9735"}]},
                    "num_channels": 12, "total_capacity": "24000000"}
        return super().ruf(pfad, macaroon, daten, zeitlimit)


@pytest.fixture
def lnd_routing(monkeypatch, tmp_path):
    from satcortex import api as api_modul
    knoten = LndRouting()
    knoten.macaroons = tmp_path / "mac"
    knoten.macaroons.mkdir(parents=True, exist_ok=True)
    knoten.linie = ROUTING_LINIE
    knoten.kanaele_roh = [ROUTING_KANAL]
    monkeypatch.setattr(api_modul.lnd, "Knoten", lambda **kw: knoten)
    return knoten


def _ablage(client):
    from satcortex import store
    return store.Ablage(str(client.tmp / "fast" / "app" / "auswertung.db"))


# ── F1: Vorschlaege ────────────────────────────────────────────────────────

def test_vor_der_ersten_messung_gibt_es_keine_vorschlaege(client, lnd_routing):
    _richte_ein(client)
    d = client.get("/api/lightning/kandidaten").json()
    assert d["tag"] is None and d["kandidaten"] == []


def test_die_vorschlaege_kommen_aus_der_tagesmessung(client, lnd_routing):
    _richte_ein(client)
    assert _messen(client).status_code == 200
    d = client.get("/api/lightning/kandidaten").json()
    assert d["tag"]
    kennungen = [k["kennung"] for k in d["kandidaten"]]
    assert kennungen[0] == KANDIDAT
    assert KLEIN not in kennungen, "drei Kanaele sind kein Routing-Knoten"
    assert PARTNER not in kennungen, "schon eine Gegenstelle"
    k = d["kandidaten"][0]
    assert (k["rolle"], k["neu_erreichbar"], k["kanaele"]) == ("senke", 12, 12)
    # Name und Adressart kommen aus dem eigenen Graphen (GetNodeInfo).
    assert k["alias"] == "Kandidat" and k["clearnet"] is True
    assert k["nur_tor"] is False


def test_jeder_vorschlag_nennt_seinen_kleinsten_kanal(client, lnd_routing):
    """Der Hinweis auf die Mindestgroesse (04.12.2026): in der Liste und in
    "Mein Netz" derselbe Wert aus derselben Tagesmessung."""
    lnd_routing.kanten.append(
        _kante("%02x" % 33 * 33, KANDIDAT, 500, 100, kapazitaet=300_000))
    _richte_ein(client)
    assert _messen(client).status_code == 200
    [k] = [k for k in client.get("/api/lightning/kandidaten").json()[
        "kandidaten"] if k["kennung"] == KANDIDAT]
    assert k["kap_min"] == 300_000
    [v] = [v for v in _mein_netz(client).json()["vorschlaege"]
           if v["kennung"] == KANDIDAT]
    assert v["kap_min"] == 300_000


def test_die_vorschlaege_lassen_sich_nach_rolle_sortieren(client, lnd_routing):
    _richte_ein(client)
    _messen(client)
    senke = client.get("/api/lightning/kandidaten?sortierung=senke").json()
    assert [k["kennung"] for k in senke["kandidaten"]] == [KANDIDAT]
    quelle = client.get("/api/lightning/kandidaten?sortierung=quelle").json()
    assert quelle["kandidaten"] == []
    assert client.get("/api/lightning/kandidaten?sortierung=beliebt"
                      ).status_code == 422


def test_name_und_adressen_werden_nicht_bei_jedem_aufruf_neu_gefragt(
        client, lnd_routing):
    _richte_ein(client)
    _messen(client)
    client.get("/api/lightning/kandidaten")
    vorher = len(lnd_routing.knoteninfo_gefragt)
    assert vorher, "beim ersten Mal wird gefragt"
    client.get("/api/lightning/kandidaten")
    assert len(lnd_routing.knoteninfo_gefragt) == vorher


def test_ein_fehlender_name_wird_beim_naechsten_mal_wieder_gefragt(
        client, lnd_routing):
    """Antwortet LND gerade nicht, steht der Vorschlag ohne Namen da --
    aber "unbekannt" wird nicht fuer Stunden festgehalten."""
    _richte_ein(client)
    _messen(client)
    lnd_routing.knoteninfo_kaputt = True
    k = client.get("/api/lightning/kandidaten").json()["kandidaten"][0]
    assert (k["alias"], k["clearnet"]) == ("", None)
    lnd_routing.knoteninfo_kaputt = False
    k = client.get("/api/lightning/kandidaten").json()["kandidaten"][0]
    assert k["alias"] == "Kandidat"


def test_die_messung_gelingt_auch_ohne_kanalliste(client, lnd_routing):
    """Die Werte je Knoten sind eine Zugabe. Faellt die Kanalliste aus,
    wird der Netz-Median trotzdem gemessen -- an ihm haengt die Automatik."""
    _richte_ein(client)
    lnd_routing.kanaele_kaputt = True
    assert _messen(client).status_code == 200
    assert client.get("/api/lightning/netzgebuehren").json()["heute"]
    assert client.get("/api/lightning/kandidaten").json()["tag"] is None


def test_knoten_ansehen_zeigt_die_werte_aus_dem_graphen(client, lnd_routing):
    """Fuer die Frage "ist Kraken ein guter Partner?": jede Kennung laesst
    sich ansehen, und dazu kommt, was die Tagesmessung ueber sie weiss."""
    _richte_ein(client)
    _messen(client)
    d = client.post("/api/lightning/gegenstelle/ansehen",
                    json={"gegenstelle": KANDIDAT}).json()
    assert d["graphwerte"]["rolle"] == "senke"
    assert d["graphwerte"]["rein_ppm"] == 500
    assert d["graph_tag"]


# ── F2: der Anker je Gegenstelle ───────────────────────────────────────────

def test_die_messung_merkt_sich_was_andere_zum_partner_nehmen(client, lnd_routing):
    _richte_ein(client)
    _messen(client)
    a = _ablage(client)
    [heute] = a.anker_verlauf(PARTNER)
    a.schliesse()
    # Sechs fremde Linien zu 400 ppm -- die eigene (125) zaehlt nicht mit.
    assert (heute["rein_ppm"], heute["linien"]) == (400, 6)


def _ankertage(client, ppm, tage=3):
    a = _ablage(client)
    for i in range(tage):
        a.anker_merken(f"2026-11-{20 + i:02d}", {PARTNER: {"rein_ppm": ppm,
                                                          "linien": 6}})
    a.schliesse()


def test_die_automatik_setzt_um_den_anker_der_gegenstelle(client, lnd_routing):
    _richte_ein(client)
    _messreihe(client, NETZ)
    _ankertage(client, 400)
    _fuellstaende(client, anteil=0.6, verfuegbar=3_000_000)     # Stufe 2
    _messen(client)
    r = client.post("/api/lightning/gebuehrenautomatik", json={"automatik": True})
    assert r.json()["getan"] is True
    assert lnd_routing.gebuehren["fee_rate_ppm"] == 400
    [kanal] = client.get("/api/lightning/kanaele").json()["kanaele"]
    assert kanal["steuerung"]["anker_ppm"] == 400
    assert kanal["steuerung"]["anker_quelle"] == "gegenstelle"


def test_ohne_ankerverlauf_bleibt_es_beim_netz(client, lnd_routing):
    """Heute ist erst ein Messtag da -- zu wenig fuer einen Median."""
    _richte_ein(client)
    _messreihe(client, NETZ)
    _fuellstaende(client, anteil=0.6, verfuegbar=3_000_000)
    _messen(client)
    client.post("/api/lightning/gebuehrenautomatik", json={"automatik": True})
    assert lnd_routing.gebuehren["fee_rate_ppm"] == 125
    [kanal] = client.get("/api/lightning/kanaele").json()["kanaele"]
    assert kanal["steuerung"]["anker_quelle"] == "netz"


# ── F3: der Rabatt fuer den Rueckweg ───────────────────────────────────────

def test_ein_fast_leerer_kanal_bekommt_den_rabatt(client, lnd_routing):
    _richte_ein(client)
    _messreihe(client, NETZ)
    _fuellstaende(client, anteil=0.1, verfuegbar=500_000)       # Stufe 4
    _messen(client)
    client.post("/api/lightning/gebuehrenautomatik", json={"automatik": True})
    assert lnd_routing.gebuehren["fee_rate_ppm"] == 375          # 125 x 3
    assert lnd_routing.gebuehren["inbound_fee"] == {"base_fee_msat": 0,
                                                    "fee_rate_ppm": -62}
    [kanal] = client.get("/api/lightning/kanaele").json()["kanaele"]
    assert kanal["steuerung"]["wuerde_eingang_ppm"] == -62


def test_der_rabatt_geht_wieder_wenn_der_kanal_sich_fuellt(client, lnd_routing):
    _rabatt_der_automatik(client, lnd_routing)
    _fuellstaende(client, anteil=0.6, verfuegbar=3_000_000)     # Stufe 2 oder 3
    client.post("/api/lightning/gebuehrenautomatik", json={"automatik": True})
    assert lnd_routing.gebuehren["inbound_fee"] == {"base_fee_msat": 0,
                                                    "fee_rate_ppm": 0}
    [kanal] = client.get("/api/lightning/kanaele").json()["kanaele"]
    assert kanal["eingang_ppm"] == 0


def test_ohne_rabatt_wird_auch_keiner_geschickt(client, lnd_routing):
    """Stufe 2 und kein Rabatt gesetzt: die Anfrage bleibt, wie sie war --
    LND laesst den eingehenden Satz dann stehen."""
    _richte_ein(client)
    _messreihe(client, NETZ)
    _fuellstaende(client, anteil=0.6, verfuegbar=3_000_000)
    _messen(client)
    client.post("/api/lightning/gebuehrenautomatik", json={"automatik": True})
    assert "inbound_fee" not in lnd_routing.gebuehren


def test_ein_kanal_auf_fest_bekommt_keinen_rabatt(client, lnd_routing):
    """Wer den Satz von Hand festlegt, will ihn so. Der Hoechstbetrag nach
    Fuellstand darf weiter laufen -- der Rabatt gehoert zur Gebuehr."""
    _richte_ein(client)
    _messreihe(client, NETZ)
    _fuellstaende(client, anteil=0.1, verfuegbar=500_000)
    _messen(client)
    r = client.post("/api/lightning/kanal/steuerung", json={
        "punkt": ROUTING_KANAL["channel_point"], "gebuehr": "fest",
        "satz_ppm": 200, "hoechstbetrag": "fuellstand"})
    assert r.status_code == 200, r.text
    assert lnd_routing.politiken, "gesetzt wurde"
    assert all("inbound_fee" not in p for p in lnd_routing.politiken)


def _gesetzt(lnd_routing, punkt):
    """Was fuer diesen Kanal bei LND ankam, in der Reihenfolge."""
    return [p for p in lnd_routing.politiken
            if "{funding_txid_str}:{output_index}".format(**p["chan_point"])
            == punkt]


def _rabatt_der_automatik(client, lnd_routing):
    """Stufe 4: die Automatik setzt den Rabatt -- und merkt ihn sich."""
    _richte_ein(client)
    _messreihe(client, NETZ)
    _fuellstaende(client, anteil=0.1, verfuegbar=500_000)
    _messen(client)
    client.post("/api/lightning/gebuehrenautomatik", json={"automatik": True})
    assert lnd_routing.gebuehren["inbound_fee"]["fee_rate_ppm"] == -62
    lnd_routing.gebuehren = None
    lnd_routing.politiken.clear()


def test_wer_auf_fest_umstellt_bekommt_den_rabatt_nicht_weiter(
        client, lnd_routing):
    _rabatt_der_automatik(client, lnd_routing)
    punkt = ROUTING_KANAL["channel_point"]
    client.post("/api/lightning/kanal/steuerung", json={
        "punkt": punkt, "gebuehr": "fest", "satz_ppm": 200,
        "hoechstbetrag": "fuellstand"})
    von_hand = lnd_routing.politiken[0]
    assert von_hand["fee_rate_ppm"] == 200
    assert von_hand["inbound_fee"] == {"base_fee_msat": 0, "fee_rate_ppm": 0}
    # Die Automatik, die danach den Hoechstbetrag nachzieht, setzt keinen neuen.
    assert all("inbound_fee" not in p for p in lnd_routing.politiken[1:])
    # Einmal zurueckgenommen ist zurueckgenommen.
    lnd_routing.politiken.clear()
    client.post("/api/lightning/kanal/steuerung", json={
        "punkt": punkt, "gebuehr": "fest", "satz_ppm": 210,
        "hoechstbetrag": "fuellstand"})
    assert lnd_routing.politiken
    assert all("inbound_fee" not in p for p in lnd_routing.politiken)


def test_von_hand_gesetzt_nimmt_den_rabatt_der_automatik_mit(
        client, lnd_routing):
    _rabatt_der_automatik(client, lnd_routing)
    r = client.post("/api/lightning/gebuehren", json={
        "basis_msat": 0, "satz_ppm": 200, "zeitsperre": 80,
        "kanalpunkt": ROUTING_KANAL["channel_point"]})
    assert r.status_code == 200, r.text
    assert lnd_routing.gebuehren["inbound_fee"]["fee_rate_ppm"] == 0


def test_ausschalten_nimmt_den_rabatt_der_automatik_mit(client, lnd_routing):
    _rabatt_der_automatik(client, lnd_routing)
    r = client.post("/api/lightning/gebuehrenautomatik", json={"automatik": False})
    assert r.status_code == 200
    assert lnd_routing.gebuehren["inbound_fee"] == {"base_fee_msat": 0,
                                                    "fee_rate_ppm": 0}
    # Der Satz bleibt, was gilt -- hier der der Automatik (Stufe 4).
    assert lnd_routing.gebuehren["fee_rate_ppm"] == 375


def test_ein_selbst_gesetzter_rabatt_bleibt_beim_umstellen(client, lnd_routing):
    """Nur was die Anwendung selbst gesetzt hat, nimmt sie zurueck."""
    _richte_ein(client)
    lnd_routing.geltend[ROUTING_KANAL["channel_point"]] = {
        "inbound_fee_per_mil": -40}
    client.post("/api/lightning/kanal/steuerung", json={
        "punkt": ROUTING_KANAL["channel_point"], "gebuehr": "fest",
        "satz_ppm": 200, "hoechstbetrag": "fest", "hoechstbetrag_sat": 100_000})
    assert lnd_routing.politiken
    assert all("inbound_fee" not in p for p in lnd_routing.politiken)
    lnd_routing.politiken.clear()
    client.post("/api/lightning/gebuehrenautomatik", json={"automatik": False})
    assert lnd_routing.politiken == []


# ── Durchsicht vom 03.12.2026: wem der eingehende Satz gehoert ──────────────

# Ein zweiter Kanal zur selben Gegenstelle -- so passt die Linie der Attrappe.
ZWEITER = {**ROUTING_KANAL, "chan_id": "1002", "channel_point": "ee" * 32 + ":0"}


def _stufe_vier(client, *nummern):
    _richte_ein(client)
    _messreihe(client, NETZ)
    for nummer in nummern:
        _fuellstaende(client, anteil=0.1, verfuegbar=500_000, nummer=nummer)
    _messen(client)


def test_ein_fremder_rabatt_bleibt_auf_einem_kanal_der_automatik(
        client, lnd_routing):
    """Stufe 2: die Automatik fuehrt den Satz -- einen Rabatt, den jemand
    selbst gesetzt hat (lncli), laesst sie stehen. Bis zur Durchsicht setzte
    sie ihn auf 0."""
    lnd_routing.geltend[ROUTING_KANAL["channel_point"]] = {
        "inbound_fee_per_mil": -40}
    _richte_ein(client)
    _messreihe(client, NETZ)
    _fuellstaende(client, anteil=0.6, verfuegbar=3_000_000)
    _messen(client)
    client.post("/api/lightning/gebuehrenautomatik", json={"automatik": True})
    assert lnd_routing.gebuehren["fee_rate_ppm"] == 125
    assert all("inbound_fee" not in p for p in lnd_routing.politiken)


def test_ein_fremder_rabatt_wird_auch_in_stufe_vier_nicht_ersetzt(
        client, lnd_routing):
    """Auch eine eingehende Grundgebuehr allein ist ein fremder Rabatt."""
    lnd_routing.geltend[ROUTING_KANAL["channel_point"]] = {
        "inbound_base_fee_msat": -1000}
    _stufe_vier(client, "1001")
    client.post("/api/lightning/gebuehrenautomatik", json={"automatik": True})
    assert lnd_routing.gebuehren["fee_rate_ppm"] == 375
    assert all("inbound_fee" not in p for p in lnd_routing.politiken)
    [kanal] = client.get("/api/lightning/kanaele").json()["kanaele"]
    assert kanal["steuerung"]["wuerde_eingang_ppm"] is None


def test_ein_lnd_vor_0_18_bekommt_den_satz_ohne_rabatt(client, lnd_routing):
    """Ein LND vor 0.18 kennt keine eingehenden Gebuehren und lehnt das Feld
    ab. Bis zur Durchsicht scheiterte die Automatik dort in Stufe 4 an jedem
    Lauf -- und mit ihr jeder Kanal danach."""
    lnd_routing.vor_018 = True
    _stufe_vier(client, "1001")
    r = client.post("/api/lightning/gebuehrenautomatik", json={"automatik": True})
    assert r.json()["getan"] is True
    assert lnd_routing.gebuehren["fee_rate_ppm"] == 375
    assert all("inbound_fee" not in p for p in lnd_routing.politiken)
    [kanal] = client.get("/api/lightning/kanaele").json()["kanaele"]
    assert kanal["eingang_ppm"] is None
    assert kanal["steuerung"]["wuerde_eingang_ppm"] is None


def test_ein_abgelehnter_kanal_haelt_die_anderen_nicht_auf(client, lnd_routing):
    lnd_routing.kanaele_roh = [ZWEITER, ROUTING_KANAL]
    lnd_routing.abgelehnt = {ZWEITER["channel_point"]}
    _stufe_vier(client, "1001", "1002")
    client.post("/api/lightning/gebuehrenautomatik", json={"automatik": True})
    [gesetzt] = _gesetzt(lnd_routing, ROUTING_KANAL["channel_point"])
    assert gesetzt["fee_rate_ppm"] == 375
    assert gesetzt["inbound_fee"]["fee_rate_ppm"] == -62


def test_ein_abgelehnter_kanal_laesst_den_rabatt_davor_nicht_verwaisen(
        client, lnd_routing):
    """Der erste Kanal bekommt den Rabatt, der zweite wird abgelehnt. Bis zur
    Durchsicht war die Wahl dann nicht gesichert: der Rabatt stand bei LND,
    und die Automatik wusste nichts mehr davon -- zuruecknehmen konnte sie
    ihn nie."""
    lnd_routing.kanaele_roh = [ROUTING_KANAL, ZWEITER]
    lnd_routing.abgelehnt = {ZWEITER["channel_point"]}
    _stufe_vier(client, "1001", "1002")
    client.post("/api/lightning/gebuehrenautomatik", json={"automatik": True})
    lnd_routing.abgelehnt = set()
    lnd_routing.politiken.clear()
    client.post("/api/lightning/gebuehrenautomatik", json={"automatik": False})
    [zurueck] = _gesetzt(lnd_routing, ROUTING_KANAL["channel_point"])
    assert zurueck["inbound_fee"] == {"base_fee_msat": 0, "fee_rate_ppm": 0}


def test_ein_unlesbarer_bericht_laesst_den_rabatt_stehen_bis_zum_naechsten_lauf(
        client, lnd_routing):
    """Auf "fest" umgestellt, waehrend LND den Gebuehrenbericht nicht liefert:
    bis zur Durchsicht ging dann blind ein eingehender Satz 0 mit -- und
    klappte das Zuruecknehmen nicht, blieb der Rabatt fuer immer. Jetzt
    bleibt er gemerkt, und der naechste Lauf der Automatik holt es nach --
    hier angestossen ueber den Schalter, der denselben Weg nimmt wie der
    Tageslauf (ein zweiter Hintergrundlauf ist nach _messen nicht mehr
    moeglich)."""
    _rabatt_der_automatik(client, lnd_routing)
    punkt = ROUTING_KANAL["channel_point"]
    lnd_routing.bericht_kaputt = True
    r = client.post("/api/lightning/kanal/steuerung", json={
        "punkt": punkt, "gebuehr": "fest", "satz_ppm": 200,
        "hoechstbetrag": "fest", "hoechstbetrag_sat": 100_000})
    assert r.status_code == 200, r.text
    assert lnd_routing.politiken
    assert all("inbound_fee" not in p for p in lnd_routing.politiken)
    lnd_routing.bericht_kaputt = False
    lnd_routing.politiken.clear()
    client.post("/api/lightning/gebuehrenautomatik", json={"automatik": True})
    [zurueck] = _gesetzt(lnd_routing, punkt)
    assert zurueck["inbound_fee"] == {"base_fee_msat": 0, "fee_rate_ppm": 0}
    assert zurueck["fee_rate_ppm"] == 200, "der Satz von Hand bleibt"


def test_die_automatik_laeuft_auch_wenn_die_werte_je_knoten_nicht_passen(
        client, lnd_routing, monkeypatch):
    """Die Werte je Knoten sind eine Zugabe zur Tagesmessung. Bis zur
    Durchsicht riss ein Schreibfehler dort den ganzen Lauf mit -- und die
    Automatik, die danach kommt, lief an dem Tag nicht."""
    import sqlite3
    from satcortex import store

    def gesperrt(*_a, **_k):
        raise sqlite3.OperationalError("database is locked")

    _richte_ein(client)
    # Noch kein Band: Einschalten tut nichts, erst der Tageslauf.
    client.post("/api/lightning/gebuehrenautomatik", json={"automatik": True})
    assert lnd_routing.politiken == []
    _messreihe(client, NETZ)
    _fuellstaende(client, anteil=0.6, verfuegbar=3_000_000)
    monkeypatch.setattr(store.Ablage, "graphknoten_ersetzen", gesperrt)
    _messen(client)
    assert lnd_routing.gebuehren["fee_rate_ppm"] == 125
    assert client.get("/api/lightning/netzgebuehren").json()["fehler"] == ""


# ── Der Rabatt fuer den Rueckweg von Hand (06.12.2026) ──────────────────────
#
# Aus dem Betrieb: den Rabatt fuer den Rueckweg je Kanal selbst festlegen,
# nicht nur die Automatik (Stufe 4, halbe Mitte) machen lassen. "fest" setzt
# ihn sofort; die Automatik laesst ihn danach stehen, beim Ausschalten auch.
# Zurueck auf Automatik uebernimmt sie ihn -- sonst stuende er fuer immer als
# fremder Rabatt da, den sie nie anfasst.

def _rueckweg(client, rueckweg, rabatt=None, gebuehr="automatik", satz=None,
              hoechstbetrag="fuellstand", **weiter):
    wunsch = {"punkt": ROUTING_KANAL["channel_point"], "gebuehr": gebuehr,
              "hoechstbetrag": hoechstbetrag, "rueckweg": rueckweg, **weiter}
    if satz is not None:
        wunsch["satz_ppm"] = satz
    if rabatt is not None:
        wunsch["rueckweg_rabatt_ppm"] = rabatt
    return client.post("/api/lightning/kanal/steuerung", json=wunsch)


def test_ein_fester_rabatt_wird_sofort_gesetzt(client, lnd_routing):
    """Auch ohne Netzmessung: wer eine Zahl eintraegt, sieht sie bei LND."""
    _richte_ein(client)
    r = _rueckweg(client, "fest", 80)
    assert r.status_code == 200, r.text
    [gesetzt] = _gesetzt(lnd_routing, ROUTING_KANAL["channel_point"])
    assert gesetzt["inbound_fee"] == {"base_fee_msat": 0, "fee_rate_ppm": -80}
    # Satz und Grundgebuehr gehen mit dem, was gilt -- die Gebuehr bleibt
    # bei der Automatik.
    assert gesetzt["fee_rate_ppm"] == 150
    [kanal] = client.get("/api/lightning/kanaele").json()["kanaele"]
    assert kanal["eingang_ppm"] == -80
    assert kanal["steuerung"]["rueckweg"] == "fest"
    assert kanal["steuerung"]["rueckweg_ppm"] == -80


def test_ohne_wahl_bleibt_der_rueckweg_bei_der_automatik(client, lnd_routing):
    _richte_ein(client)
    [kanal] = client.get("/api/lightning/kanaele").json()["kanaele"]
    assert kanal["steuerung"]["rueckweg"] == "automatik"
    assert kanal["steuerung"]["rueckweg_ppm"] is None


def test_die_automatik_laesst_einen_festen_rabatt_stehen(client, lnd_routing):
    """Stufe 4: die Automatik setzte -62. Mit festem Rueckweg setzt sie nur
    den Satz, und der feste Rabatt bleibt, auch bei jedem Lauf danach."""
    _stufe_vier(client, "1001")
    r = _rueckweg(client, "fest", 30)
    assert r.status_code == 200, r.text
    von_hand, *automatik = _gesetzt(lnd_routing, ROUTING_KANAL["channel_point"])
    assert von_hand["inbound_fee"] == {"base_fee_msat": 0, "fee_rate_ppm": -30}
    assert automatik and automatik[-1]["fee_rate_ppm"] == 375
    assert all("inbound_fee" not in p for p in automatik)
    lnd_routing.politiken.clear()
    client.post("/api/lightning/gebuehrenautomatik", json={"automatik": True})
    assert all("inbound_fee" not in p for p in lnd_routing.politiken)
    [kanal] = client.get("/api/lightning/kanaele").json()["kanaele"]
    assert kanal["eingang_ppm"] == -30


def test_ein_fester_rabatt_von_null_haelt_die_automatik_heraus(
        client, lnd_routing):
    """0 heisst: kein Rabatt -- auch keiner der Automatik in Stufe 4."""
    _rabatt_der_automatik(client, lnd_routing)
    r = _rueckweg(client, "fest", 0)
    assert r.status_code == 200, r.text
    von_hand, *automatik = _gesetzt(lnd_routing, ROUTING_KANAL["channel_point"])
    assert von_hand["inbound_fee"] == {"base_fee_msat": 0, "fee_rate_ppm": 0}
    assert all("inbound_fee" not in p for p in automatik)
    lnd_routing.politiken.clear()
    client.post("/api/lightning/gebuehrenautomatik", json={"automatik": True})
    assert all("inbound_fee" not in p for p in lnd_routing.politiken)


def test_ausschalten_laesst_einen_festen_rabatt_stehen(client, lnd_routing):
    """Die Automatik nimmt beim Ausschalten nur ihren eigenen Rabatt mit.
    Einer, den jemand fest eingetragen hat, gehoert ihr nicht mehr."""
    _rabatt_der_automatik(client, lnd_routing)
    r = _rueckweg(client, "fest", 40, gebuehr="fest", satz=200)
    assert r.status_code == 200, r.text
    [von_hand, *_rest] = _gesetzt(lnd_routing, ROUTING_KANAL["channel_point"])
    assert von_hand["fee_rate_ppm"] == 200
    assert von_hand["inbound_fee"] == {"base_fee_msat": 0, "fee_rate_ppm": -40}
    lnd_routing.politiken.clear()
    client.post("/api/lightning/gebuehrenautomatik", json={"automatik": False})
    assert all("inbound_fee" not in p for p in lnd_routing.politiken)


def test_ein_fester_rabatt_ersetzt_auch_einen_fremden(client, lnd_routing):
    """Einen fremden Rabatt laesst die Automatik stehen. Wer hier selbst eine
    Zahl eintraegt, will genau diese -- auch die eingehende Grundgebuehr
    geht dann auf 0."""
    lnd_routing.geltend[ROUTING_KANAL["channel_point"]] = {
        "inbound_fee_per_mil": -40, "inbound_base_fee_msat": -1000}
    _richte_ein(client)
    r = _rueckweg(client, "fest", 25)
    assert r.status_code == 200, r.text
    [gesetzt] = _gesetzt(lnd_routing, ROUTING_KANAL["channel_point"])
    assert gesetzt["inbound_fee"] == {"base_fee_msat": 0, "fee_rate_ppm": -25}


def test_zurueck_auf_automatik_uebernimmt_sie_den_rabatt(client, lnd_routing):
    """Stufe 2: die Automatik gibt keinen Rabatt. Wer von "fest" zurueck auf
    Automatik stellt, bekommt den festen nicht fuer immer -- sie nimmt ihn
    als ihren eigenen und nimmt ihn weg."""
    _richte_ein(client)
    _messreihe(client, NETZ)
    _fuellstaende(client, anteil=0.6, verfuegbar=3_000_000)
    _messen(client)
    _rueckweg(client, "fest", 40)
    lnd_routing.politiken.clear()
    r = _rueckweg(client, "automatik")
    assert r.status_code == 200, r.text
    gesetzt = _gesetzt(lnd_routing, ROUTING_KANAL["channel_point"])
    assert gesetzt and gesetzt[-1]["inbound_fee"] == {"base_fee_msat": 0,
                                                      "fee_rate_ppm": 0}
    [kanal] = client.get("/api/lightning/kanaele").json()["kanaele"]
    assert kanal["steuerung"]["rueckweg"] == "automatik"
    assert kanal["steuerung"]["rueckweg_ppm"] is None


def test_zurueck_auf_automatik_bei_fester_gebuehr_nimmt_ihn_weg(
        client, lnd_routing):
    """Der Rabatt der Automatik gehoert zu ihrer Gebuehr. Steht die Gebuehr
    auf fest, gibt sie keinen -- auch keinen uebernommenen."""
    _richte_ein(client)
    _rueckweg(client, "fest", 40, gebuehr="fest", satz=200)
    lnd_routing.politiken.clear()
    r = _rueckweg(client, "automatik", gebuehr="fest", satz=200)
    assert r.status_code == 200, r.text
    [gesetzt] = _gesetzt(lnd_routing, ROUTING_KANAL["channel_point"])
    assert gesetzt["fee_rate_ppm"] == 200
    assert gesetzt["inbound_fee"] == {"base_fee_msat": 0, "fee_rate_ppm": 0}


def test_zurueck_auf_automatik_laesst_einen_inzwischen_fremden_stehen(
        client, lnd_routing):
    """Hat jemand den Rabatt seither anders gesetzt (lncli), gehoert er
    niemandem hier -- und bleibt."""
    _richte_ein(client)
    _rueckweg(client, "fest", 40, gebuehr="fest", satz=200)
    lnd_routing.geltend[ROUTING_KANAL["channel_point"]].update(
        inbound_fee_per_mil=-55)
    lnd_routing.politiken.clear()
    r = _rueckweg(client, "automatik", gebuehr="fest", satz=200)
    assert r.status_code == 200, r.text
    assert lnd_routing.politiken
    assert all("inbound_fee" not in p for p in lnd_routing.politiken)


def test_die_gebuehr_von_hand_laesst_einen_festen_rabatt_stehen(
        client, lnd_routing):
    """Das Gebuehrenfeld fuer einen Kanal setzt den Satz -- den festen
    Rueckweg nimmt es nicht mit, und die Wahl bleibt."""
    _richte_ein(client)
    _rueckweg(client, "fest", 40)
    lnd_routing.politiken.clear()
    r = client.post("/api/lightning/gebuehren", json={
        "basis_msat": 0, "satz_ppm": 200, "zeitsperre": 80,
        "kanalpunkt": ROUTING_KANAL["channel_point"]})
    assert r.status_code == 200, r.text
    assert all("inbound_fee" not in p for p in lnd_routing.politiken)
    [kanal] = client.get("/api/lightning/kanaele").json()["kanaele"]
    assert kanal["steuerung"]["rueckweg"] == "fest"
    assert kanal["eingang_ppm"] == -40


def test_die_vorschau_zeigt_beim_festen_rabatt_was_die_automatik_taete(
        client, lnd_routing):
    """Wie bei der Gebuehr: man soll sehen, was die Automatik taete, bevor
    man zurueckstellt."""
    _stufe_vier(client, "1001")
    _rueckweg(client, "fest", 30)
    [kanal] = client.get("/api/lightning/kanaele").json()["kanaele"]
    assert kanal["steuerung"]["wuerde_eingang_ppm"] == -62


def test_ein_fester_rabatt_braucht_eine_zahl(client, lnd_routing):
    _richte_ein(client)
    r = _rueckweg(client, "fest")
    assert r.status_code == 400
    assert r.json()["detail"]["meldung"] == "kz_rabatt_fehlt"
    assert lnd_routing.politiken == []


@pytest.mark.parametrize("abweichung", [
    {"rueckweg": "weg"},
    {"rueckweg": "fest", "rueckweg_rabatt_ppm": -5},
    {"rueckweg": "fest", "rueckweg_rabatt_ppm": 10_001},
])
def test_ein_unsinniger_rueckweg_wird_abgelehnt(client, lnd_routing, abweichung):
    """Ein Rabatt ist eine Zahl ab 0 -- ein Aufschlag ist hier nicht
    vorgesehen (lnd.setze_gebuehren)."""
    _richte_ein(client)
    r = client.post("/api/lightning/kanal/steuerung", json={
        "punkt": ROUTING_KANAL["channel_point"], "gebuehr": "automatik",
        "hoechstbetrag": "fuellstand", **abweichung})
    assert r.status_code == 422
    assert lnd_routing.politiken == []


# Aus dem Review vom 06.12.2026: "fest" galt schon, bevor LND es hatte.

def test_lehnt_lnd_den_festen_rabatt_ab_bleibt_alles_wie_es_war(
        client, lnd_routing):
    """Die Automatik hatte -62 gesetzt und sich gemerkt. Scheitert der feste
    Rabatt bei LND, darf sie das nicht vergessen haben -- sonst stuende ihr
    Rabatt fuer immer als fremder da. Hier zeigt es das Ausschalten: es
    nimmt ihn wie vorher mit."""
    _rabatt_der_automatik(client, lnd_routing)
    punkt = ROUTING_KANAL["channel_point"]
    lnd_routing.abgelehnt = {punkt}
    r = _rueckweg(client, "fest", 30, gebuehr="fest", satz=200)
    assert r.status_code == 400
    assert r.json()["detail"]["meldung"] == "gebuehren_abgelehnt"
    lnd_routing.abgelehnt = set()
    [kanal] = client.get("/api/lightning/kanaele").json()["kanaele"]
    assert kanal["steuerung"]["rueckweg"] == "automatik"
    lnd_routing.politiken.clear()
    client.post("/api/lightning/gebuehrenautomatik", json={"automatik": False})
    [zurueck] = _gesetzt(lnd_routing, punkt)
    assert zurueck["inbound_fee"] == {"base_fee_msat": 0, "fee_rate_ppm": 0}


def test_ein_lnd_vor_0_18_bekommt_keinen_festen_rabatt(client, lnd_routing):
    """Er kennt keine eingehenden Gebuehren. Statt einer Absage von LND, nach
    der "fest" trotzdem dastuende, sagt die Anwendung es vorher."""
    lnd_routing.vor_018 = True
    _richte_ein(client)
    r = _rueckweg(client, "fest", 40)
    assert r.status_code == 409
    assert r.json()["detail"]["meldung"] == "kz_rueckweg_alt"
    assert lnd_routing.politiken == []
    [kanal] = client.get("/api/lightning/kanaele").json()["kanaele"]
    assert kanal["steuerung"]["rueckweg"] == "automatik"


def test_ohne_rueckweg_in_der_anfrage_bleibt_ein_fester_rabatt(
        client, lnd_routing):
    """Eine Seite von vor dieser Fassung (aus dem Zwischenspeicher des
    Browsers) schickt das Feld nicht. Das heisst: unveraendert -- nicht
    zurueck auf Automatik."""
    _richte_ein(client)
    _rueckweg(client, "fest", 40)
    lnd_routing.politiken.clear()
    r = client.post("/api/lightning/kanal/steuerung", json={
        "punkt": ROUTING_KANAL["channel_point"], "gebuehr": "fest",
        "satz_ppm": 200, "hoechstbetrag": "fuellstand"})
    assert r.status_code == 200, r.text
    assert lnd_routing.politiken
    assert all("inbound_fee" not in p for p in lnd_routing.politiken)
    [kanal] = client.get("/api/lightning/kanaele").json()["kanaele"]
    assert kanal["steuerung"]["rueckweg"] == "fest"
    assert kanal["steuerung"]["rueckweg_ppm"] == -40
    assert kanal["eingang_ppm"] == -40


# ── F4: verpasste Weiterleitungen ──────────────────────────────────────────

def _htlc(**zeile):
    jetzt = int(time.time() * 1000)
    return {"zeit_ms": jetzt - 3600_000, "art": "link_fehl",
            "rein_kanal": "2002", "raus_kanal": "1001", "betrag": 80_000,
            "gebuehr": 30, "grund": "INSUFFICIENT_BALANCE", **zeile}


def test_verpasst_zeigt_je_kanal_was_an_deiner_seite_scheiterte(client, lnd_routing):
    _richte_ein(client)
    a = _ablage(client)
    for z in (_htlc(), _htlc(betrag=120_000, gebuehr=50),
              _htlc(grund="HTLC_EXCEEDS_MAX", betrag=900_000, gebuehr=300),
              _htlc(grund="UNKNOWN_INVOICE"),                 # keine Weiterleitung-Panne
              _htlc(rein_kanal=None)):                       # eigene Zahlung
        a.htlc_merken(z)
    a.schliesse()
    d = client.get("/api/lightning/verpasst?tage=30").json()
    assert d["tage"] == 30
    [kanal] = d["kanaele"]
    assert (kanal["nummer"], kanal["name"]) == ("1001", "Alpha")
    assert (kanal["anzahl"], kanal["betrag"], kanal["gebuehr"]) == (3, 1_100_000, 380)
    gruende = {g["grund"]: g for g in kanal["gruende"]}
    assert gruende["INSUFFICIENT_BALANCE"]["anzahl"] == 2
    assert gruende["HTLC_EXCEEDS_MAX"]["betrag"] == 900_000
    assert d["gesamt"]["gebuehr"] == 380


def test_verpasst_kennt_nur_die_angebotenen_zeitraeume(client, lnd_routing):
    _richte_ein(client)
    assert client.get("/api/lightning/verpasst?tage=7").json()["tage"] == 7
    assert client.get("/api/lightning/verpasst?tage=365").status_code == 422


# ── Mein Netz (04.12.2026) ─────────────────────────────────────────────────
#
# Aus dem Betrieb: "waere fuer unser Projekt ne eigene Graphen-Uebersicht mit
# LND-Verbindungen moeglich oder wird das zu gross?" Der ganze Graph waere
# ein Knaeuel aus 17.000 Punkten (gemessen am 04.12.2026: das Zeichnen geht,
# das Anordnen dauert Minuten). Gezeigt wird das eigene Umfeld: der eigene
# Knoten, die Gegenstellen, die Vorschlaege -- alles, was die Anwendung
# ohnehin schon hat, in EINER Antwort.

def _mein_netz(client, **abfrage):
    teil = "&".join(f"{k}={v}" for k, v in abfrage.items())
    return client.get("/api/lightning/meinnetz" + ("?" + teil if teil else ""))


def test_mein_netz_gibt_es_erst_mit_laufendem_lnd(client, lnd_routing):
    _richte_ein(client)
    lnd_routing.stand = "LOCKED"
    r = _mein_netz(client)
    assert r.status_code == 409
    assert r.json()["detail"]["meldung"] == "lightning_nicht_bereit"


def test_mein_netz_zeigt_gegenstellen_und_vorschlaege(client, lnd_routing):
    lnd_routing.kanten.append(_kante(KANDIDAT, PARTNER, 300, 50))
    _richte_ein(client)
    assert _messen(client).status_code == 200
    d = _mein_netz(client).json()
    assert d["tag"] and d["ich"]["kennung"] == ICH
    [g] = d["gegenstellen"]
    assert (g["kennung"], g["name"]) == (PARTNER, "Alpha")
    assert (g["kanaele"], g["kapazitaet"], g["hier"], g["drueben"]) == (
        1, 5_000_000, 3_000_000, 2_000_000)
    # Was der Graph ueber die Gegenstelle selbst weiss: der eigene Kanal,
    # sechs fremde, der Kandidat.
    assert g["netz"]["kanaele"] == 8
    k = d["vorschlaege"][0]
    assert (k["kennung"], k["rolle"], k["alias"]) == (KANDIDAT, "senke", "Kandidat")
    assert k["verbunden_mit"] == [PARTNER]


def test_mein_netz_fasst_kanaele_je_gegenstelle_zusammen(client, lnd_routing):
    """Zwei Kanaele zur selben Gegenstelle sind EIN Punkt im Bild -- mit
    beiden Kanaelen in den Zahlen. Dazu, was sie in 30 Tagen eingebracht
    und was sie verpasst haben."""
    jetzt_ns = int(time.time()) * 10**9
    lnd_routing.kanaele_roh = [ROUTING_KANAL, {
        **ROUTING_KANAL, "chan_id": "1002", "channel_point": "ee" * 32 + ":1",
        "local_balance": "500000", "remote_balance": "4500000",
        "active": False}]
    lnd_routing.weiter_roh = [
        {"timestamp_ns": str(jetzt_ns - 3600 * 10**9), "chan_id_in": "1002",
         "chan_id_out": "1001", "amt_in": "100025", "amt_out": "100000",
         "fee_msat": "25000"}]
    _richte_ein(client)
    a = _ablage(client)
    a.htlc_merken(_htlc(raus_kanal="1002", gebuehr=40))
    a.schliesse()
    d = _mein_netz(client).json()
    [g] = d["gegenstellen"]
    assert (g["kanaele"], g["kapazitaet"], g["hier"], g["drueben"]) == (
        2, 10_000_000, 3_500_000, 6_500_000)
    assert g["aktiv"] is True, "einer der beiden laeuft"
    assert g["ertrag"] == {"weiterleitungen": 1, "eingenommen_sat": 25}
    assert g["verpasst"] == {"anzahl": 1, "gebuehr": 40}
    # Ohne Tagesmessung: die Gegenstellen trotzdem, nur ohne Graphwerte.
    assert d["tag"] is None and d["vorschlaege"] == []
    assert g["netz"] is None


def test_ein_neuer_partner_steht_nicht_mehr_unter_den_vorschlaegen(
        client, lnd_routing):
    """Gemessen wird einmal am Tag. Wer seit der Messung einen Kanal hat,
    ist kein Vorschlag mehr -- sonst stuende er zweimal im Bild."""
    _richte_ein(client)
    _messen(client)
    lnd_routing.kanaele_roh = [ROUTING_KANAL, {
        **ROUTING_KANAL, "chan_id": "1003", "remote_pubkey": KANDIDAT,
        "peer_alias": "Kandidat", "channel_point": "ff" * 32 + ":0"}]
    d = _mein_netz(client).json()
    assert KANDIDAT in [g["kennung"] for g in d["gegenstellen"]]
    assert KANDIDAT not in [k["kennung"] for k in d["vorschlaege"]]


def test_linien_fuehren_nur_zu_gegenstellen_die_es_noch_gibt(client, lnd_routing):
    lnd_routing.kanten.append(_kante(KANDIDAT, PARTNER, 300, 50))
    _richte_ein(client)
    _messen(client)
    lnd_routing.kanaele_roh = []
    d = _mein_netz(client).json()
    assert d["gegenstellen"] == []
    assert d["vorschlaege"][0]["verbunden_mit"] == []


def test_ohne_lesbaren_ertrag_steht_der_rest_trotzdem_da(
        client, lnd_routing, monkeypatch):
    """Faellt ein Teil aus, fehlt genau der -- wie bei der Kanalliste."""
    from satcortex import api as api_modul

    def kaputt(*_a, **_k):
        raise lnd.LndFehler("forwardinghistory kaputt")
    monkeypatch.setattr(api_modul.lnd, "weiterleitungen_seit", kaputt)
    _richte_ein(client)
    [g] = _mein_netz(client).json()["gegenstellen"]
    assert g["ertrag"] is None
    assert g["kapazitaet"] == 5_000_000


def test_mein_netz_sortiert_die_vorschlaege_wie_die_liste(client, lnd_routing):
    _richte_ein(client)
    _messen(client)
    assert _mein_netz(client, sortierung="quelle").json()["vorschlaege"] == []
    assert _mein_netz(client, sortierung="beliebt").status_code == 422
    d = _mein_netz(client, sortierung="senke").json()
    assert [k["kennung"] for k in d["vorschlaege"]] == [KANDIDAT]
