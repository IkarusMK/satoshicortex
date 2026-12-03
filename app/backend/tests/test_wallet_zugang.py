"""Sparrow bekommt einen eigenen Zugang -- und der kann nur, was Sparrow braucht.

DURCHSICHT VOM 02.12.2026 (Befund G): /knoten/rpc-zugang zeigte die
Zugangsdaten der Anwendung selbst. Wer sie in Sparrow eintrug, hatte damit
JEDEN RPC-Befehl -- stop, invalidateblock, setban, addnode -- und die
Oberflaeche behauptete daneben, die Freigabe erlaube nur, die Kette zu
befragen und Transaktionen einzureichen.

Jetzt:
  * ein eigener Benutzer fuer Wallet-Software, mit rpcwhitelist auf genau
    die 22 Befehle, die Sparrow an Core schickt,
  * rpcwhitelistdefault=0, damit die Anwendung und LND (ueber das Cookie)
    bleiben, was sie waren: unbeschraenkt,
  * die Zugangsdaten der Anwendung werden beim Umstieg EINMAL erneuert --
    die alten kannte womoeglich ein Sparrow im Heimnetz, und solange sie
    gelten, waere die Whitelist eine Tuer neben einer offenen Tuer.

Was Core aus diesen Zeilen macht, misst test_wallet_zugang_core.py an einem
echten Knoten. Jeder Test hier war ROT gegen den alten Stand.
"""
import pytest

from satcortex import nodeconfig, rpcauth, services
from test_onion_umzug import knoten  # noqa: F401 -- knoten ist eine Fixture

# Die @JsonRpcMethod-Namen aus Sparrows BitcoindClientService.java
# (sparrowwallet/sparrow, master, gelesen am 03.12.2026): 25 Anmerkungen,
# 22 verschiedene Namen. Absichtlich hier noch einmal von Hand und nicht aus
# nodeconfig gelesen -- sonst pruefte der Test die Liste gegen sich selbst.
SPARROW = {
    "createwallet", "estimatesmartfee", "getblockchaininfo", "getblockhash",
    "getblockheader", "getblockstats", "getmempoolentry", "getmempoolinfo",
    "getnetworkinfo", "getrawmempool", "getrawtransaction", "gettransaction",
    "getwalletinfo", "importdescriptors", "listdescriptors", "listsinceblock",
    "listwalletdir", "listwallets", "loadwallet", "sendrawtransaction",
    "unloadwallet", "uptime",
}
HEIMNETZ = "192.168.1.0/24"


def _rpcauth(conf):
    """Jede rpcauth-Zeile ohne "rpcauth=" -- auch doppelte."""
    return [z.split("=", 1)[1] for z in nodeconfig.wirksam(conf)
            if z.startswith("rpcauth=")]


def _benutzer(zeile):
    return zeile.split(":", 1)[0]


def _whitelists(conf):
    return {z.split("=", 1)[1].split(":", 1)[0]:
            set(z.split(":", 1)[1].split(","))
            for z in nodeconfig.wirksam(conf) if z.startswith("rpcwhitelist=")}


def _gilt(conf, benutzer, passwort):
    return any(rpcauth.pruefe(z, benutzer, passwort) for z in _rpcauth(conf))


# ── Die Konfiguration ───────────────────────────────────────────────────────

def _neu():
    return nodeconfig.baue_bitcoind(
        nodeconfig.Knoteneinstellungen(rpc_heimnetz=HEIMNETZ))


def test_die_konfiguration_hat_einen_eigenen_zugang_fuer_wallets():
    conf = _neu()
    benutzer = [_benutzer(z) for z in _rpcauth(conf)]
    assert sorted(benutzer) == sorted(["satcortex", "sparrow"]), benutzer
    assert _whitelists(conf) == {"sparrow": SPARROW}


def test_die_anwendung_selbst_bleibt_unbeschraenkt():
    """Mit der ersten rpcwhitelist bekaeme JEDER andere Zugang eine leere
    Liste -- die Anwendung ebenso wie LND, das ueber das Cookie kommt. Nur
    rpcwhitelistdefault=0 verhindert das. Gemessen am 03.12.2026 an Core
    v31.1: ohne die Zeile bekamen Anwendung und Cookie auf jeden Befehl 403
    (test_wallet_zugang_core.py, Gegenprobe)."""
    for heimnetz in (HEIMNETZ, ""):
        conf = nodeconfig.baue_bitcoind(
            nodeconfig.Knoteneinstellungen(rpc_heimnetz=heimnetz))
        zeilen = nodeconfig.wirksam(conf)
        assert zeilen.count("rpcwhitelistdefault=0") == 1, heimnetz
        assert "satcortex" not in _whitelists(conf)


@pytest.mark.parametrize("schritte", [
    [HEIMNETZ], [""], [HEIMNETZ, ""], ["", HEIMNETZ, HEIMNETZ]])
def test_das_umschalten_der_freigabe_behaelt_beide_zugaenge(schritte):
    """Die Freigabe fuers Heimnetz wird im Ganzen entfernt und neu gesetzt.
    Dabei darf weder Sparrows Zugang verschwinden noch die Zeile der
    Anwendung -- und keine doppelt stehen."""
    vorher = _neu()
    conf = vorher
    for heimnetz in schritte:
        conf = nodeconfig.setze_rpc_freigabe(conf, heimnetz)
    assert sorted(_rpcauth(conf)) == sorted(_rpcauth(vorher))
    assert _whitelists(conf) == {"sparrow": SPARROW}
    assert nodeconfig.wirksam(conf).count("rpcwhitelistdefault=0") == 1
    # Und ein zweites Mal dasselbe aendert nichts mehr -- jedes Schreiben
    # startet bitcoind neu.
    assert nodeconfig.setze_rpc_freigabe(conf, schritte[-1]) == conf


# ── Was die Oberflaeche zeigt ───────────────────────────────────────────────

def _geheim(knoten, name):
    return services.Konfigurationsablage(
        str(knoten.tmp / "config")).lies_geheim(name)


def _conf(knoten):
    return (knoten.tmp / "config" / "bitcoind.conf").read_text()


def test_sparrow_bekommt_seinen_eigenen_zugang(knoten):
    d = knoten.get("/api/knoten/rpc-zugang").json()
    assert d["benutzer"] == "sparrow"
    conf = _conf(knoten)
    assert _gilt(conf, d["benutzer"], d["passwort"])
    assert _whitelists(conf)["sparrow"] == SPARROW
    # NICHT die Zugangsdaten der Anwendung.
    assert d["passwort"] != _geheim(knoten, "bitcoind-rpc")["passwort"]


# ── Der Umstieg einer bestehenden Anlage ────────────────────────────────────

def _wie_vor_dem_update(knoten):
    """Den Stand von 1.6.1 herstellen: kein Walletzugang, keine Whitelist.

    Bewusst als Zeilenfilter und nicht ueber nodeconfig: so laeuft der Test
    auch gegen den alten Code -- die Gegenprobe."""
    pfad = knoten.tmp / "config" / "bitcoind.conf"
    alt = "\n".join(z for z in pfad.read_text().split("\n")
                    if not z.startswith(("rpcauth=sparrow:", "rpcwhitelist")))
    pfad.write_text(alt)
    return _geheim(knoten, "bitcoind-rpc")


def test_ein_knoten_von_1_6_bekommt_den_walletzugang_in_einem_durchgang(knoten):
    alt = _wie_vor_dem_update(knoten)
    knoten.app.state.einmal_nachsehen()
    conf = _conf(knoten)
    assert _whitelists(conf) == {"sparrow": SPARROW}
    assert nodeconfig.wirksam(conf).count("rpcwhitelistdefault=0") == 1

    # Die Anwendung hat neue Zugangsdaten, und genau die stehen in der Datei.
    neu = _geheim(knoten, "bitcoind-rpc")
    assert neu["passwort"] != alt["passwort"]
    assert _gilt(conf, neu["benutzer"], neu["passwort"])
    assert [_benutzer(z) for z in _rpcauth(conf)].count(neu["benutzer"]) == 1
    # Die alten gelten nirgends mehr -- sonst haette ein Sparrow, das sie
    # noch kennt, weiter jeden Befehl.
    assert not _gilt(conf, alt["benutzer"], alt["passwort"])


def test_ein_zweiter_durchgang_erneuert_nichts_mehr(knoten):
    """Jedes Schreiben startet bitcoind neu, und eine zweite Erneuerung
    sperrte Sparrow ein zweites Mal aus."""
    _wie_vor_dem_update(knoten)
    knoten.app.state.einmal_nachsehen()
    conf, geheim = _conf(knoten), _geheim(knoten, "bitcoind-rpc")
    sparrow = knoten.get("/api/knoten/rpc-zugang").json()
    knoten.app.state.einmal_nachsehen()
    assert _conf(knoten) == conf
    assert _geheim(knoten, "bitcoind-rpc") == geheim
    assert knoten.get("/api/knoten/rpc-zugang").json() == sparrow


def test_ein_abbruch_mitten_im_umstieg_sperrt_die_anwendung_nicht_aus(
        knoten, monkeypatch):
    """Zwei Dateien, kein gemeinsamer Schreibvorgang: erst das neue
    Geheimnis, dann bitcoind.conf. Bricht das zweite ab, holt der naechste
    Durchgang es nach -- und am Ende passen Datei und Geheimnis zusammen."""
    _wie_vor_dem_update(knoten)
    echt = services.Konfigurationsablage.schreibe
    versuche = {"bitcoind": 0}

    def einmal_kaputt(self, name, inhalt):
        if name == "bitcoind" and not versuche["bitcoind"]:
            versuche["bitcoind"] += 1
            raise OSError("Platte voll")
        return echt(self, name, inhalt)

    monkeypatch.setattr(services.Konfigurationsablage, "schreibe",
                        einmal_kaputt)
    knoten.app.state.einmal_nachsehen()
    assert versuche["bitcoind"] == 1
    knoten.app.state.einmal_nachsehen()

    conf, neu = _conf(knoten), _geheim(knoten, "bitcoind-rpc")
    assert _gilt(conf, neu["benutzer"], neu["passwort"])
    assert _whitelists(conf) == {"sparrow": SPARROW}
