"""Mining ein- und ausschalten -- was die Anwendung dabei schreibt.

Der Weg ist derselbe wie bei jedem Dienst (services.py): pool.conf und
pool.ready. Dazu kommt beim ERSTEN Einschalten der Mining-Socket in die
bitcoind.conf, und der bleibt danach stehen -- jedes Schreiben dort startet
bitcoind neu, und wer Mining aus- und wieder einschaltet, soll das nur ein
einziges Mal erleben.

Dasselbe gilt fuer den Umzug von public-pool (bis 1.12.0) auf Stratum V2: ein
Neustart, nicht zwei.
"""
import time
import tomllib

import pytest
from fastapi.testclient import TestClient

from satcortex import (miningbuch, miningschluessel, mining, nodeconfig, rpc,
                       rpcauth, services)
from test_mining import ADRESSE, _wie_1_12
from test_mining_buch import NERD, kanal, stand
from test_onion_umzug import knoten  # noqa: F401 -- knoten ist eine Fixture

MIT_POOL = pytest.mark.parametrize("knoten", [{"mining_port": "3335"}],
                                   indirect=True)


@pytest.fixture(autouse=True)
def core_prueft_adressen(monkeypatch):
    """Ein Core, der genau eine Adresse fuer gueltig haelt."""
    def ruf(_self, methode, *params, **_kw):
        if methode == "validateaddress":
            return {"isvalid": params[0].lower() == ADRESSE,
                    "address": ADRESSE}
        raise rpc.NichtErreichbar("im Test nicht da")
    monkeypatch.setattr(rpc.Knoten, "ruf", ruf)
    # Und kein Dauerlaeufer: die Tests machen ihre Durchgaenge selbst.
    monkeypatch.setattr(mining, "lies_stand", lambda *_a, **_k: None)


def _conf(knoten, name):
    pfad = knoten.tmp / "config" / f"{name}.conf"
    return pfad.read_text() if pfad.exists() else None


def _bereit(knoten, name):
    return (knoten.tmp / "config" / f"{name}.ready").exists()


def _ablage(knoten):
    return services.Konfigurationsablage(str(knoten.tmp / "config"))


def _pool(knoten):
    return tomllib.loads(_conf(knoten, "pool"))


def _schalte(knoten, an=True):
    return knoten.post("/api/mining", json={"an": an})


def _zahle_an(knoten, adresse=ADRESSE):
    return knoten.post("/api/mining/adresse", json={"adresse": adresse})


def _an(knoten):
    assert _zahle_an(knoten).status_code == 200
    antwort = _schalte(knoten)
    assert antwort.status_code == 200, antwort.text
    return antwort.json()


# ── Ein und aus ─────────────────────────────────────────────────────────────

@MIT_POOL
def test_vor_dem_einschalten_ist_nichts_da(knoten):
    d = knoten.get("/api/mining").json()
    assert d["eingerichtet"] and d["verfuegbar"]
    assert d["an"] is False and d["port"] == "3335"
    assert (d["schluessel"], d["adresse"]) == (None, "")
    # Das erste Einschalten startet bitcoind einmal neu -- die Oberflaeche
    # soll das sagen koennen, BEVOR jemand den Schalter umlegt.
    assert d["bitcoind_neustart"] is True
    assert _conf(knoten, "pool") is None
    assert not nodeconfig.lies_mining_ipc(_conf(knoten, "bitcoind"))
    assert not miningschluessel.gibt_es(_ablage(knoten))


@MIT_POOL
def test_einschalten_schreibt_schluessel_socket_und_dienst(knoten):
    d = _an(knoten)
    assert d["ok"] and d["an"] and d["bitcoind_neustart"]
    assert nodeconfig.lies_mining_ipc(_conf(knoten, "bitcoind"))
    schluessel = miningschluessel.hole(_ablage(knoten))
    conf = _pool(knoten)
    assert conf["authority_public_key"] == schluessel.oeffentlich
    assert conf["static_private_key"] == schluessel.dienst_geheim
    assert conf["coinbase_reward_script"] == f"addr({ADRESSE})"
    assert _bereit(knoten, "pool") and _bereit(knoten, "bitcoind")
    seite = knoten.get("/api/mining")
    # Was im Miner steht, steht auf der Seite. Das Geheimnis nicht.
    assert seite.json()["schluessel"] == schluessel.oeffentlich
    assert schluessel.dienst_geheim not in seite.text


@MIT_POOL
def test_ohne_adresse_laesst_es_sich_nicht_einschalten(knoten):
    """Der Pool naehme keinen Miner an. Und mit einer Ersatzadresse ginge ein
    Fund an jemand anderen."""
    antwort = _schalte(knoten)
    assert antwort.status_code == 409
    assert antwort.json()["detail"]["meldung"] == "mi_adresse_fehlt"
    assert _conf(knoten, "pool") is None
    assert not nodeconfig.lies_mining_ipc(_conf(knoten, "bitcoind"))


@MIT_POOL
def test_aus_und_wieder_an_startet_bitcoind_nicht_noch_einmal(knoten):
    _an(knoten)
    btc, pool = _conf(knoten, "bitcoind"), _conf(knoten, "pool")
    d = _schalte(knoten, False).json()
    assert d["ok"] and d["an"] is False and not d["bitcoind_neustart"]
    assert not _bereit(knoten, "pool")
    assert _conf(knoten, "bitcoind") == btc

    d = _schalte(knoten).json()
    assert d["an"] and not d["bitcoind_neustart"]
    assert _bereit(knoten, "pool")
    assert _conf(knoten, "bitcoind") == btc and _conf(knoten, "pool") == pool
    assert knoten.get("/api/mining").json()["bitcoind_neustart"] is False


@MIT_POOL
def test_der_waechter_und_die_freigabe_lassen_den_socket_stehen(knoten):
    _an(knoten)
    btc, pool = _conf(knoten, "bitcoind"), _conf(knoten, "pool")
    knoten.app.state.einmal_nachsehen()
    assert _conf(knoten, "bitcoind") == btc
    assert _conf(knoten, "pool") == pool
    knoten.post("/api/knoten/rpc-freigabe",
                json={"rpc_heimnetz": "192.168.1.0/24"})
    assert nodeconfig.lies_mining_ipc(_conf(knoten, "bitcoind"))


@MIT_POOL
def test_der_waechter_holt_eine_verlorene_zeile_zurueck(knoten):
    """Etwa nach einer von Hand geaenderten bitcoind.conf: der Pool laeuft,
    und Core macht den Socket nicht mehr auf. Der Miner bekaeme keine Arbeit,
    und nirgends stuende warum."""
    _an(knoten)
    pfad = knoten.tmp / "config" / "bitcoind.conf"
    soll = pfad.read_text()
    pfad.write_text(soll.replace("ipcbind=unix\n", ""))
    knoten.app.state.einmal_nachsehen()
    assert pfad.read_text() == soll


@MIT_POOL
def test_der_waechter_zieht_die_pool_datei_nach(knoten):
    _an(knoten)
    pfad = knoten.tmp / "config" / "pool.conf"
    soll = pfad.read_text()
    pfad.write_text(soll.replace(ADRESSE, "bc1qfremd"))
    knoten.app.state.einmal_nachsehen()
    assert pfad.read_text() == soll


@MIT_POOL
def test_ohne_einschalten_legt_der_waechter_nichts_an(knoten):
    vorher = _conf(knoten, "bitcoind")
    knoten.app.state.einmal_nachsehen()
    assert _conf(knoten, "pool") is None
    assert not miningschluessel.gibt_es(_ablage(knoten))
    assert _conf(knoten, "bitcoind") == vorher


def test_eine_compose_ohne_mining_dienst_wird_benannt(knoten):
    """Ohne MINING_PORT kennt die Compose den Dienst nicht: einschalten
    taete nichts. Die Oberflaeche sagt das, statt einen Schalter zu zeigen,
    der ins Leere geht."""
    d = knoten.get("/api/mining").json()
    assert d["verfuegbar"] is False and d["port"] is None
    _zahle_an(knoten)
    antwort = _schalte(knoten)
    assert antwort.status_code == 409
    assert antwort.json()["detail"]["meldung"] == "compose_ohne_mining"
    assert _conf(knoten, "pool") is None


# ── Der Umzug von public-pool ───────────────────────────────────────────────

def _stand_1_12(knoten, an=True):
    """So liegt es nach dem Update auf der Platte, bevor der Waechter zum
    ersten Mal nachsieht."""
    ablage = _ablage(knoten)
    zugang = rpcauth.erzeuge("mining")
    ablage.schreibe_geheim(nodeconfig.FRUEHERES_MINING_GEHEIMNIS,
                           {"benutzer": "mining", "passwort": zugang.passwort,
                            "rpcauth": zugang.rpcauth})
    ablage.schreibe("bitcoind", _wie_1_12(_conf(knoten, "bitcoind")))
    ablage.schreibe("pool", "BITCOIN_RPC_USER=mining\nDEV_FEE_ADDRESS=\n")
    if an:
        ablage.gib_frei("pool")
    return ablage


@MIT_POOL
def test_der_umzug_kostet_genau_einen_neustart(knoten, monkeypatch):
    ablage = _stand_1_12(knoten)
    geschrieben = []
    echt = services.Konfigurationsablage.schreibe
    monkeypatch.setattr(services.Konfigurationsablage, "schreibe",
                        lambda self, name, *a, **k: (
                            geschrieben.append(name), echt(self, name, *a,
                                                           **k))[1])
    for _ in range(3):
        knoten.app.state.einmal_nachsehen()
    assert geschrieben.count("bitcoind") == 1
    assert geschrieben.count("pool") == 1
    btc = _conf(knoten, "bitcoind")
    assert nodeconfig.lies_mining_ipc(btc)
    assert not nodeconfig.hat_frueheren_mining_zugang(btc)
    assert ablage.lies_geheim(nodeconfig.FRUEHERES_MINING_GEHEIMNIS) is None


@MIT_POOL
def test_nach_dem_umzug_sagt_die_seite_dass_die_adresse_fehlt(knoten):
    """Bis 1.12.0 stand sie nur im Miner. Jetzt braucht sie der Pool."""
    _stand_1_12(knoten)
    knoten.app.state.einmal_nachsehen()
    d = knoten.get("/api/mining").json()
    assert d["an"] is True and d["zustand"] == "ohne_adresse"
    assert d["schluessel"]
    assert "coinbase_reward_script" not in _pool(knoten)
    assert _zahle_an(knoten).json() == {"ok": True, "adresse": ADRESSE,
                                        "neustart": True}
    assert _pool(knoten)["coinbase_reward_script"] == f"addr({ADRESSE})"
    assert knoten.get("/api/mining").json()["zustand"] == "keine_auskunft"


@MIT_POOL
def test_der_umzug_schaltet_nichts_ein(knoten):
    _stand_1_12(knoten, an=False)
    knoten.app.state.einmal_nachsehen()
    assert not _bereit(knoten, "pool")
    assert knoten.get("/api/mining").json()["an"] is False
    assert not nodeconfig.hat_frueheren_mining_zugang(
        _conf(knoten, "bitcoind"))


# ── Die Adresse fuer die Belohnung ──────────────────────────────────────────

@MIT_POOL
@pytest.mark.parametrize("schlecht", [
    ADRESSE[:-1] + "5", "", "abc", f'{ADRESSE}"\nx = 1', "x" * 200,
    f"{ADRESSE}.NerdMiner"])
def test_eine_falsche_adresse_aendert_nichts(knoten, schlecht):
    """Ein Tippfehler hiesse: der Fund gehoert niemandem."""
    _an(knoten)
    vorher = _conf(knoten, "pool")
    antwort = _zahle_an(knoten, schlecht)
    assert antwort.status_code == 400
    assert antwort.json()["detail"]["meldung"] == "mi_adresse_ungueltig"
    assert _conf(knoten, "pool") == vorher
    assert knoten.get("/api/mining").json()["adresse"] == ADRESSE


@MIT_POOL
def test_ungeprueft_wird_keine_adresse_uebernommen(knoten, monkeypatch):
    def weg(*_a, **_k):
        raise rpc.NichtErreichbar("startet neu")
    monkeypatch.setattr(rpc.Knoten, "ruf", weg)
    antwort = _zahle_an(knoten)
    assert antwort.status_code == 503
    assert antwort.json()["detail"]["meldung"] == "mi_adresse_ungeprueft"
    assert knoten.get("/api/mining").json()["adresse"] == ""


@MIT_POOL
def test_dieselbe_adresse_startet_den_dienst_nicht_neu(knoten):
    _an(knoten)
    assert _zahle_an(knoten, f" {ADRESSE} ").json()["neustart"] is False


# ── Was auf der Seite steht ─────────────────────────────────────────────────

@pytest.fixture
def minen(knoten, monkeypatch):
    """Zehn Minuten Betrieb mit einem NerdMiner."""
    lage = rpc.kettenlage(None)
    monkeypatch.setattr(rpc, "kettenlage",
                        lambda *_a, **_k: {**lage, "difficulty": 1.5e14})
    knoten.app.state.lage_auffrischen()
    _an(knoten)
    jetzt = time.time()
    for i in range(61):
        t = jetzt - 600 + 10 * i
        monkeypatch.setattr(mining, "lies_stand", lambda host, i=i, **_k: (
            stand(10 * i, kanal(shares=i, beste=0.5))
            if host == "10.83.33.14" else None))
        knoten.app.state.mining_durchgang(t)
    return knoten


@MIT_POOL
def test_die_seite_zeigt_pool_geraete_und_netz(minen):
    d = minen.get("/api/mining").json()
    assert d["zustand"] == "bereit"
    assert d["pool"]["jetzt"] == pytest.approx(252e3, rel=0.03)
    assert d["pool"]["angenommen"] == 60
    g = d["geraete"][0]
    assert (g["name"], g["zustand"], g["angenommen"]) == (
        "NerdMiner", "aktiv", 60)
    assert g["schwierigkeit"] == pytest.approx(NERD)
    assert d["netz"]["schwierigkeit"] == 1.5e14
    assert d["netz"]["hoehe"] == 966_370
    assert d["funde"] == []
    assert d["aussicht"]["jahre"] == pytest.approx(
        mining.aussicht(d["pool"]["stunde"] or d["pool"]["jetzt"],
                        1.5e14)["jahre"])


def _sieh_nach(knoten, monkeypatch, *kanaele):
    monkeypatch.setattr(mining, "lies_stand", lambda *_a, **_k: (
        stand(700, *kanaele) if kanaele else None))
    knoten.app.state.mining_durchgang(time.time())
    return {g["name"]: g["adressen"]
            for g in knoten.get("/api/mining").json()["geraete"]}


@MIT_POOL
def test_eine_vertippte_adresse_im_miner_faellt_auf(minen, monkeypatch):
    """Der Pool nimmt einen solchen Miner an und zahlt an die Adresse aus den
    Einstellungen (gemessen am 01.01.2027). Der Miner merkt davon nichts --
    also muss es auf der Seite stehen."""
    vertippt = ADRESSE[:-1] + "q"
    kanaele = (kanal("Gut", "1/2", adresse=ADRESSE.upper()),
               kanal("Falsch", "2/2", adresse=vertippt),
               kanal("Ohne", "3/2"),
               # Zwei Geraete mit demselben Namen stehen in einer Zeile. Der
               # Fehler des zweiten darf darin nicht untergehen.
               kanal("Gut", "4/2", adresse=vertippt))
    soll = {"Gut": [{"adresse": ADRESSE, "gilt": True},
                    {"adresse": vertippt, "gilt": False}],
            "Falsch": [{"adresse": vertippt, "gilt": False}], "Ohne": []}
    d = _sieh_nach(minen, monkeypatch, *kanaele)
    assert {n: d[n] for n in soll} == soll

    # Ist Core gerade nicht da, gilt, was schon geprueft ist. Zu einer neuen
    # Adresse sagt die Seite dann nichts, statt etwas zu behaupten.
    def weg(*_a, **_k):
        raise rpc.NichtErreichbar("startet neu")
    monkeypatch.setattr(rpc.Knoten, "ruf", weg)
    d = _sieh_nach(minen, monkeypatch, *kanaele,
                   kanal("Neu", "5/2", adresse=ADRESSE[:-1] + "p"))
    assert d["Falsch"] == soll["Falsch"]
    assert d["Neu"] == [{"adresse": ADRESSE[:-1] + "p", "gilt": None}]


@MIT_POOL
def test_die_uebersicht_zeigt_dieselben_zahlen_wie_die_mining_seite(
        minen, monkeypatch):
    """Wunsch vom 01.01.2027: ein schmales Feld auf der ersten Seite."""
    _sieh_nach(minen, monkeypatch, kanal(shares=70), kanal("Mac", "5/2"))
    pool = minen.get("/api/mining").json()["pool"]
    kurz = minen.get("/api/status").json()["mining"]
    assert kurz == {"zustand": "bereit", "aktiv": 2, "geraete": 2,
                    "jetzt": pytest.approx(pool["jetzt"], rel=0.05)}
    assert kurz["jetzt"] > 0


@MIT_POOL
def test_ohne_mining_steht_auf_der_uebersicht_nichts_davon(minen):
    minen.post("/api/mining", json={"an": False})
    assert minen.get("/api/status").json()["mining"] is None


@MIT_POOL
def test_ein_fehler_beim_mining_reisst_die_uebersicht_nicht_mit(
        minen, monkeypatch):
    def kaputt(*_a):
        raise ValueError("Zaehler")

    monkeypatch.setattr(miningbuch.Miningbuch, "uebersicht", kaputt)
    r = minen.get("/api/status")
    assert r.status_code == 200 and r.json()["mining"] is None


@MIT_POOL
def test_der_verlauf_kennt_nur_drei_zeitraeume(minen):
    for stunden in (24, 168, 720):
        d = minen.get(f"/api/mining/verlauf?stunden={stunden}").json()
        assert d["stunden"] == stunden
        assert d["verlauf"] is None or d["verlauf"]["werte"]
        # Danach sagt die Seite, ob etwas anfaengt oder nichts kam.
        assert 0 < d["seit"] <= time.time()
    assert minen.get("/api/mining/verlauf?stunden=5").status_code == 400


@MIT_POOL
@pytest.mark.parametrize("grund,lage,socket,erwartet", [
    ("template_provider_unreachable", {}, False, "core_abbild_alt"),
    ("template_provider_unreachable", {}, True, "core_weg"),
    ("template_provider_unreachable", {"im_erstsync": True}, True,
     "erstsync"),
    ("starting", {}, True, "nicht_bereit")])
def test_die_seite_sagt_woran_es_liegt(knoten, monkeypatch, grund, lage,
                                       socket, erwartet):
    _an(knoten)
    alt = rpc.kettenlage(None)
    monkeypatch.setattr(rpc, "kettenlage", lambda *_a, **_k: {**alt, **lage})
    knoten.app.state.lage_auffrischen()
    if socket:
        (knoten.tmp / "fast" / "bitcoind" / "node.sock").touch()
    monkeypatch.setattr(mining, "lies_stand", lambda *_a, **_k: {
        **stand(5), "bereit": False, "grund": grund})
    knoten.app.state.mining_durchgang(1_798_804_800.0)
    assert knoten.get("/api/mining").json()["zustand"] == erwartet


@MIT_POOL
def test_ohne_anmeldung_geht_nichts(knoten):
    fremd = TestClient(knoten.app)
    assert fremd.get("/api/mining").status_code == 401
    assert fremd.get("/api/mining/verlauf").status_code == 401
    for pfad, rumpf in (("", {"an": True}), ("/name", {"name": "Fremd"}),
                        ("/adresse", {"adresse": ADRESSE})):
        assert fremd.post(f"/api/mining{pfad}",
                          json=rumpf).status_code == 401
    assert _conf(knoten, "pool") is None


@MIT_POOL
@pytest.mark.parametrize("pfad,rumpf", [
    ("", {}), ("", {"an": "ja"}), ("", {"an": 1}),
    ("", {"an": True, "adresse": "bc1qx"}),
    ("/name", {}), ("/name", {"name": 7}), ("/name", {"name": "x", "an": True}),
    ("/adresse", {}), ("/adresse", {"adresse": None}),
    ("/adresse", {"adresse": ADRESSE, "name": "x"})])
def test_nur_was_gefragt_ist(knoten, pfad, rumpf):
    assert knoten.post(f"/api/mining{pfad}", json=rumpf).status_code == 422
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


# ── Der eigene Name des Pools ───────────────────────────────────────────────

def _nenne(knoten, name):
    return knoten.post("/api/mining/name", json={"name": name})


@MIT_POOL
def test_der_pool_name_kommt_in_die_datei_und_bleibt(knoten):
    """Der Waechter baut die Datei in jedem Durchgang nach. Kennte er den
    Namen nicht, stuende nach einer Minute wieder die Vorgabe darin."""
    _an(knoten)
    d = knoten.get("/api/mining").json()
    assert (d["pool_name"], d["pool_name_vorgabe"]) == ("", mining.KENNUNG)
    assert _nenne(knoten, " Mein Pool ").json() == {
        "ok": True, "pool_name": "Mein Pool", "neustart": True}
    vorher = _conf(knoten, "pool")
    assert _pool(knoten)["pool_signature"] == "Mein Pool"
    assert _nenne(knoten, "Mein Pool").json()["neustart"] is False
    knoten.app.state.einmal_nachsehen()
    _schalte(knoten, False)
    _schalte(knoten)
    assert _conf(knoten, "pool") == vorher
    # Und die Adresse hat der neue Name nicht verdraengt.
    assert _pool(knoten)["coinbase_reward_script"] == f"addr({ADRESSE})"


@MIT_POOL
def test_leer_heisst_wieder_die_vorgabe(knoten):
    _an(knoten)
    vorher = _conf(knoten, "pool")
    _nenne(knoten, "Mein Pool")
    assert _nenne(knoten, "").json()["pool_name"] == ""
    assert _conf(knoten, "pool") == vorher


@MIT_POOL
def test_der_name_geht_auch_bei_ausgeschaltetem_mining(knoten):
    """Gemerkt, aber nichts eingeschaltet und nichts neu gestartet."""
    assert _nenne(knoten, "Mein Pool").json()["neustart"] is False
    assert _conf(knoten, "pool") is None and not _bereit(knoten, "pool")
    _an(knoten)
    assert _pool(knoten)["pool_signature"] == "Mein Pool"
    _schalte(knoten, False)
    assert _nenne(knoten, "Anders").json()["neustart"] is False
    assert not _bereit(knoten, "pool")


@MIT_POOL
@pytest.mark.parametrize("schlecht", [
    'Pool"\nx = 1', "M\u00fcller", "Pool #1", "A" * 33])
def test_ein_unbrauchbarer_name_aendert_nichts(knoten, schlecht):
    _an(knoten)
    vorher = _conf(knoten, "pool")
    antwort = _nenne(knoten, schlecht)
    assert antwort.status_code == 400
    assert antwort.json()["detail"]["meldung"] == "mi_name_ungueltig"
    assert _conf(knoten, "pool") == vorher


@MIT_POOL
def test_ein_unbrauchbarer_name_in_der_ablage_haelt_mining_nicht_an(knoten):
    """Die Ablage ist eine Datei. Steht dort etwas, das nicht in die pool.conf
    darf, gilt die Vorgabe -- und Mining laeuft weiter."""
    with knoten.app.state.electrum.zustand.aendern() as e:
        e.miningwahl = {"name": 'x"\nlisten_address = "0.0.0.0:1',
                        "adresse": ADRESSE}
    assert _schalte(knoten).status_code == 200
    conf = _pool(knoten)
    assert conf["pool_signature"] == mining.KENNUNG
    assert conf["listen_address"] == "0.0.0.0:3333"
