"""Mining ein- und ausschalten -- was die Anwendung dabei schreibt.

Der Weg ist derselbe wie bei jedem Dienst (services.py): pool.conf und
pool.ready. Dazu kommt beim ERSTEN Einschalten der eigene RPC-Zugang in die
bitcoind.conf, und der bleibt danach stehen -- jedes Schreiben dort startet
bitcoind neu, und wer Mining aus- und wieder einschaltet, soll das nur ein
einziges Mal erleben.

Jeder Test hier war ROT, bevor es /api/mining gab.
"""
import pytest
from fastapi.testclient import TestClient

from satcortex import mining, nodeconfig, rpc, rpcauth, services
from test_mining import PUBLIC_POOL, _whitelists
from test_onion_umzug import knoten  # noqa: F401 -- knoten ist eine Fixture

MIT_POOL = pytest.mark.parametrize("knoten", [{"mining_port": "3335"}],
                                   indirect=True)


def _conf(knoten, name):
    pfad = knoten.tmp / "config" / f"{name}.conf"
    return pfad.read_text() if pfad.exists() else None


def _bereit(knoten, name):
    return (knoten.tmp / "config" / f"{name}.ready").exists()


def _geheim(knoten):
    return services.Konfigurationsablage(
        str(knoten.tmp / "config")).lies_geheim(nodeconfig.MINING_GEHEIMNIS)


def _werte(conf):
    return dict(z.split("=", 1) for z in conf.split("\n")
                if z and not z.startswith("#"))


@MIT_POOL
def test_vor_dem_einschalten_ist_nichts_da(knoten):
    d = knoten.get("/api/mining").json()
    assert d["eingerichtet"] and d["verfuegbar"]
    assert d["an"] is False and d["port"] == "3335"
    # Das erste Einschalten startet bitcoind einmal neu -- die Oberflaeche
    # soll das sagen koennen, BEVOR jemand den Schalter umlegt.
    assert d["bitcoind_neustart"] is True
    assert _conf(knoten, "pool") is None
    assert nodeconfig.lies_mining_rpcauth(_conf(knoten, "bitcoind")) == ""
    assert _geheim(knoten) is None


@MIT_POOL
def test_einschalten_schreibt_zugang_und_dienst(knoten):
    d = knoten.post("/api/mining", json={"an": True}).json()
    assert d["ok"] and d["an"] and d["bitcoind_neustart"]

    geheim = _geheim(knoten)
    btc = _conf(knoten, "bitcoind")
    zeile = nodeconfig.lies_mining_rpcauth(btc)
    assert rpcauth.pruefe(zeile, "mining", geheim["passwort"])
    assert _whitelists(btc)["mining"] == PUBLIC_POOL

    werte = _werte(_conf(knoten, "pool"))
    assert werte["BITCOIN_RPC_USER"] == "mining"
    assert werte["BITCOIN_RPC_PASSWORD"] == geheim["passwort"]
    # Die feste Adresse von bitcoind im Compose-Netz (netz.py).
    assert werte["BITCOIN_RPC_URL"] == "http://10.83.33.11"
    assert werte["BITCOIN_ZMQ_HOST"] == "tcp://10.83.33.11:28332"
    assert _bereit(knoten, "pool") and _bereit(knoten, "bitcoind")
    # Und die Datenbank des Dienstes hat ihren Ordner.
    assert (knoten.tmp / "fast" / "pool").is_dir()


@MIT_POOL
def test_aus_und_wieder_an_startet_bitcoind_nicht_noch_einmal(knoten):
    knoten.post("/api/mining", json={"an": True})
    btc, pool = _conf(knoten, "bitcoind"), _conf(knoten, "pool")

    d = knoten.post("/api/mining", json={"an": False}).json()
    assert d["ok"] and d["an"] is False and not d["bitcoind_neustart"]
    assert not _bereit(knoten, "pool")
    assert _conf(knoten, "bitcoind") == btc

    d = knoten.post("/api/mining", json={"an": True}).json()
    assert d["an"] and not d["bitcoind_neustart"]
    assert _bereit(knoten, "pool")
    assert _conf(knoten, "bitcoind") == btc and _conf(knoten, "pool") == pool
    assert knoten.get("/api/mining").json()["bitcoind_neustart"] is False


@MIT_POOL
def test_der_waechter_und_die_freigabe_lassen_den_zugang_stehen(knoten):
    knoten.post("/api/mining", json={"an": True})
    btc, pool = _conf(knoten, "bitcoind"), _conf(knoten, "pool")
    knoten.app.state.einmal_nachsehen()
    assert _conf(knoten, "bitcoind") == btc
    assert _conf(knoten, "pool") == pool

    knoten.post("/api/knoten/rpc-freigabe",
                json={"rpc_heimnetz": "192.168.1.0/24"})
    neu = _conf(knoten, "bitcoind")
    assert (nodeconfig.lies_mining_rpcauth(neu)
            == nodeconfig.lies_mining_rpcauth(btc))
    assert _whitelists(neu)["mining"] == PUBLIC_POOL


@MIT_POOL
def test_der_waechter_holt_einen_verlorenen_zugang_zurueck(knoten):
    """Etwa nach einer von Hand geaenderten bitcoind.conf: der Dienst laeuft,
    und bitcoind kennt seinen Zugang nicht mehr. Der Miner bekaeme keine
    Arbeit, und nirgends stuende warum."""
    knoten.post("/api/mining", json={"an": True})
    pfad = knoten.tmp / "config" / "bitcoind.conf"
    pfad.write_text("\n".join(z for z in pfad.read_text().split("\n")
                              if not z.startswith("rpcauth=mining:")))
    knoten.app.state.einmal_nachsehen()
    assert rpcauth.pruefe(nodeconfig.lies_mining_rpcauth(pfad.read_text()),
                          "mining", _geheim(knoten)["passwort"])


@MIT_POOL
def test_der_waechter_zieht_die_pool_datei_nach(knoten):
    """Eine aeltere Fassung der Datei -- etwa von einem frueheren Abbild --
    wird erneuert; der Waechter im Container startet den Dienst dann neu."""
    knoten.post("/api/mining", json={"an": True})
    pfad = knoten.tmp / "config" / "pool.conf"
    soll = pfad.read_text()
    pfad.write_text(soll.replace("DEV_FEE_ADDRESS=", "DEV_FEE_ADDRESS=bc1qx"))
    knoten.app.state.einmal_nachsehen()
    assert pfad.read_text() == soll


@MIT_POOL
def test_ohne_einschalten_legt_der_waechter_nichts_an(knoten):
    knoten.app.state.einmal_nachsehen()
    assert _conf(knoten, "pool") is None and _geheim(knoten) is None
    assert nodeconfig.lies_mining_rpcauth(_conf(knoten, "bitcoind")) == ""


def test_eine_compose_ohne_mining_dienst_wird_benannt(knoten):
    """Ohne MINING_PORT kennt die Compose den Dienst nicht: einschalten
    taete nichts. Die Oberflaeche sagt das, statt einen Schalter zu zeigen,
    der ins Leere geht."""
    d = knoten.get("/api/mining").json()
    assert d["verfuegbar"] is False and d["port"] is None
    antwort = knoten.post("/api/mining", json={"an": True})
    assert antwort.status_code == 409
    assert antwort.json()["detail"]["meldung"] == "compose_ohne_mining"
    assert _conf(knoten, "pool") is None
    assert nodeconfig.lies_mining_rpcauth(_conf(knoten, "bitcoind")) == ""


@MIT_POOL
def test_der_stand_kommt_vom_dienst_und_die_aussicht_von_der_node(
        knoten, monkeypatch):
    gefragt = []

    def stand(host, port=mining.API_PORT, **_kw):
        gefragt.append((host, port))
        return {"geraete": 1, "hashrate": 78_000.0, "beste_je": 0.5,
                "arten": [{"name": "NerdMinerV2", "anzahl": 1,
                           "hashrate": 78_000.0, "beste": 0.5}],
                "bloecke": []}

    monkeypatch.setattr(mining, "lies_stand", stand)
    verlauf = {"ab": 1798727400, "schritt": 600, "werte": [78_000]}
    monkeypatch.setattr(mining, "lies_verlauf", lambda *_a, **_k: verlauf)
    lage = rpc.kettenlage(None)
    monkeypatch.setattr(rpc, "kettenlage",
                        lambda *_a, **_k: {**lage, "difficulty": 1.5e14})
    knoten.app.state.lage_auffrischen()

    assert knoten.get("/api/mining").json()["stand"] is None   # noch aus
    assert gefragt == []
    knoten.post("/api/mining", json={"an": True})
    d = knoten.get("/api/mining").json()
    assert gefragt == [("10.83.33.14", 3334)]
    assert d["stand"]["geraete"] == 1
    assert d["verlauf"] == verlauf
    assert d["aussicht"]["jahre"] == pytest.approx(
        mining.aussicht(78_000, 1.5e14)["jahre"])


@MIT_POOL
def test_ohne_anmeldung_geht_nichts(knoten):
    fremd = TestClient(knoten.app)
    assert fremd.get("/api/mining").status_code == 401
    assert fremd.post("/api/mining", json={"an": True}).status_code == 401
    assert fremd.post("/api/mining/name",
                      json={"name": "Fremd"}).status_code == 401
    assert _conf(knoten, "pool") is None


@MIT_POOL
@pytest.mark.parametrize("rumpf", [{}, {"an": "ja"}, {"an": 1},
                                   {"an": True, "adresse": "bc1qx"}])
def test_nur_ein_klares_an_oder_aus(knoten, rumpf):
    assert knoten.post("/api/mining", json=rumpf).status_code == 422
    assert _conf(knoten, "pool") is None


@MIT_POOL
def test_die_seite_kennt_die_adresse_der_nas_im_heimnetz(knoten):
    """Der Miner braucht die Adresse der NAS im Heimnetz -- dieselbe, die
    die Electrum-Karte schon kennt. Eine Stelle, nicht zwei: wer sie dort
    eingetragen hat, muss es hier nicht noch einmal."""
    assert knoten.get("/api/mining").json()["heimnetz_host"] == ""
    antwort = knoten.post("/api/electrum/heimnetz",
                          json={"host": "192.168.1.20"})
    assert antwort.status_code == 200
    assert knoten.get("/api/mining").json()["heimnetz_host"] == "192.168.1.20"


# ── Der eigene Name des Pools (31.12.2026) ──────────────────────────────────

def _nenne(knoten, name):
    return knoten.post("/api/mining/name", json={"name": name})


@MIT_POOL
def test_der_pool_name_kommt_in_die_datei_und_der_dienst_startet_neu(knoten):
    knoten.post("/api/mining", json={"an": True})
    d = knoten.get("/api/mining").json()
    assert (d["pool_name"], d["pool_name_vorgabe"]) == ("", mining.KENNUNG)

    antwort = _nenne(knoten, " Mein Pool ").json()
    assert antwort == {"ok": True, "pool_name": "Mein Pool", "neustart": True}
    assert _werte(_conf(knoten, "pool"))["POOL_IDENTIFIER"] == "Mein Pool"
    assert _bereit(knoten, "pool")
    assert knoten.get("/api/mining").json()["pool_name"] == "Mein Pool"
    # Derselbe Name noch einmal aendert nichts, also auch kein Neustart.
    assert _nenne(knoten, "Mein Pool").json()["neustart"] is False


@MIT_POOL
def test_der_pool_name_bleibt(knoten):
    """Der Waechter baut die Datei in jedem Durchgang nach. Kennte er den
    Namen nicht, stuende nach einer Minute wieder die Vorgabe darin."""
    knoten.post("/api/mining", json={"an": True})
    _nenne(knoten, "Mein Pool")
    vorher = _conf(knoten, "pool")
    assert _werte(vorher)["POOL_IDENTIFIER"] == "Mein Pool"
    knoten.app.state.einmal_nachsehen()
    assert _conf(knoten, "pool") == vorher
    knoten.post("/api/mining", json={"an": False})
    knoten.post("/api/mining", json={"an": True})
    assert _conf(knoten, "pool") == vorher


@MIT_POOL
def test_leer_heisst_wieder_die_vorgabe(knoten):
    knoten.post("/api/mining", json={"an": True})
    vorher = _conf(knoten, "pool")
    _nenne(knoten, "Mein Pool")
    assert _nenne(knoten, "").json()["pool_name"] == ""
    assert _conf(knoten, "pool") == vorher


@MIT_POOL
def test_der_name_geht_auch_bei_ausgeschaltetem_mining(knoten):
    """Gemerkt, aber nichts eingeschaltet und nichts neu gestartet."""
    antwort = _nenne(knoten, "Mein Pool").json()
    assert antwort["neustart"] is False
    assert _conf(knoten, "pool") is None and not _bereit(knoten, "pool")
    knoten.post("/api/mining", json={"an": True})
    assert _werte(_conf(knoten, "pool"))["POOL_IDENTIFIER"] == "Mein Pool"
    knoten.post("/api/mining", json={"an": False})
    assert _nenne(knoten, "Anders").json()["neustart"] is False
    assert not _bereit(knoten, "pool")


@MIT_POOL
@pytest.mark.parametrize("schlecht", [
    "Pool\nDEV_FEE_ADDRESS=bc1qfremd", "M\u00fcller", "Pool #1", "A" * 33])
def test_ein_unbrauchbarer_name_aendert_nichts(knoten, schlecht):
    knoten.post("/api/mining", json={"an": True})
    vorher = _conf(knoten, "pool")
    antwort = _nenne(knoten, schlecht)
    assert antwort.status_code == 400
    assert antwort.json()["detail"]["meldung"] == "mi_name_ungueltig"
    assert _conf(knoten, "pool") == vorher


@MIT_POOL
def test_ein_unbrauchbarer_name_in_der_ablage_haelt_mining_nicht_an(knoten):
    """Die Ablage ist eine Datei. Steht dort etwas, das nicht in die .env
    darf, gilt die Vorgabe -- und Mining laeuft weiter."""
    with knoten.app.state.electrum.zustand.aendern() as e:
        e.miningwahl = {"name": "x\nDEV_FEE_ADDRESS=bc1qfremd"}
    knoten.post("/api/mining", json={"an": True})
    werte = _werte(_conf(knoten, "pool"))
    assert werte["POOL_IDENTIFIER"] == mining.KENNUNG
    assert werte["DEV_FEE_ADDRESS"] == ""


@MIT_POOL
@pytest.mark.parametrize("rumpf", [{}, {"name": 7}, {"name": None},
                                   {"name": "x", "an": True}])
def test_nur_ein_name_und_sonst_nichts(knoten, rumpf):
    assert knoten.post("/api/mining/name", json=rumpf).status_code == 422
