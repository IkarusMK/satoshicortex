"""Was Bitcoin Core aus dem Mining-Zugang macht -- an einem echten Knoten.

tests/test_mining.py prueft, welche Zeilen in bitcoind.conf stehen. Hier
wird gemessen, was Core damit tut. Die Zeilen kommen aus nodeconfig, nicht
von Hand: geprueft wird genau das, was eine Anlage bekommt.

Drei Behauptungen, jede mit Folgen, wenn sie nicht stimmt:
  * Mit den vier erlaubten Befehlen entsteht ein ECHTER Block: Vorlage
    holen, Block bauen, einreichen -- und Core nimmt ihn an. Sonst fande
    ein Miner einen Block, und er ginge verloren.
  * Alles andere lehnt Core fuer diesen Zugang ab. Sonst waere die
    Whitelist Dekoration.
  * Sparrow, die Anwendung und LND (Cookie) bleiben, was sie waren.

Laeuft nur mit SATCORTEX_BITCOIND (die CI holt Core dafuer,
tools/core_fuer_tests.sh); sonst uebersprungen.
"""
import contextlib
import subprocess
import time
import urllib.error

import pytest

from mining_hilfe import baue_block, p2wpkh_skript
from regtest_kette import BITCOIND, _freier_port, nur_mit_core
from satcortex import nodeconfig, rpcauth
from test_wallet_zugang_core import _anfrage, _ruf

pytestmark = nur_mit_core

# Was public-pool nicht braucht und ein fremder Besitzer des Zugangs gern
# haette. stop fehlt absichtlich -- ein falsch erlaubtes stop risse die
# anderen Tests mit; dass es nicht in der Liste steht, prueft
# test_mining.py.
VERBOTEN = [
    ("invalidateblock", ["00"]),
    ("setban", ["kein-netz", "kein-befehl"]),
    ("addnode", ["", "kein-befehl"]),
    ("getpeerinfo", []),
    ("generatetoaddress", [0, "keine-adresse"]),
    ("sendrawtransaction", ["00"]),
    ("getblock", ["00"]),
    ("createwallet", ["fremd"]),
    ("getbalances", []),
    ("dumptxoutset", [""]),
]


@contextlib.contextmanager
def laufender_knoten(verzeichnis, zusatz=""):
    """Ein regtest-bitcoind mit genau den Zugaengen einer Anlage -- der
    Anwendung, Sparrow und dem Mining-Zugang --, dazu eine Wallet mit einer
    Adresse fuer die Belohnung. zusatz kommt ans Ende der bitcoin.conf
    (test_mining_stapel.py braucht dort ZMQ)."""
    verzeichnis.mkdir(parents=True, exist_ok=True)
    port = _freier_port()
    app = rpcauth.erzeuge()
    sparrow = rpcauth.erzeuge(nodeconfig.WALLET_BENUTZER)
    mining = rpcauth.erzeuge(nodeconfig.MINING_BENUTZER)
    block = nodeconfig.rpc_freigabe_block("", "127.0.0.1", sparrow.rpcauth,
                                          mining.rpcauth)
    conf = verzeichnis / "bitcoin.conf"
    conf.write_text("regtest=1\n[regtest]\n"
                    f"rpcbind=127.0.0.1\nrpcport={port}\n"
                    f"{block}\nrpcauth={app.rpcauth}\n{zusatz}")
    lauf = {}

    def starten():
        """bitcoind starten und warten, bis er antwortet."""
        prozess = lauf["prozess"] = subprocess.Popen([
            BITCOIND, f"-datadir={verzeichnis}", f"-conf={conf}", "-server",
            "-listen=0", "-connect=0", "-dnsseed=0", "-fixedseeds=0",
            "-fallbackfee=0.0002", "-printtoconsole=0",
        ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        frist = time.time() + 60
        while True:
            try:
                status, _ = _anfrage(port, app.benutzer, app.passwort,
                                     _ruf("getblockchaininfo"))
                if status == 200:
                    break
                if status == 403:
                    prozess.kill()
                    pytest.fail("bitcoind weist die Anwendung ab (403) -- "
                                "fehlt rpcwhitelistdefault=0?")
            except (urllib.error.URLError, ConnectionError, OSError):
                pass
            if time.time() > frist or prozess.poll() is not None:
                prozess.kill()
                pytest.fail("bitcoind kam nicht hoch")
            time.sleep(0.3)

    def anhalten():
        """bitcoind geordnet beenden, wie bei einem Update."""
        als(app, "stop")
        lauf["prozess"].wait(timeout=30)

    def als(zugang, methode, *params):
        status, antwort = _anfrage(port, zugang.benutzer, zugang.passwort,
                                   _ruf(methode, params))
        return status, antwort

    starten()

    # Eine Kette, auf der gemined werden kann: ueber Hoehe 16 hinaus (dort
    # wechselt die Schreibweise der Hoehe in der Coinbase) und mit einer
    # Wallet, die eine Adresse fuer die Belohnung hat.
    status, _ = als(app, "createwallet", "belohnung")
    assert status == 200
    _, antwort = _anfrage(port, app.benutzer, app.passwort,
                          _ruf("getnewaddress", ["", "bech32"]),
                          wallet="belohnung")
    adresse = antwort["result"]
    status, _ = als(app, "generatetoaddress", 101, adresse)
    assert status == 200
    try:
        yield {"port": port, "app": app, "sparrow": sparrow, "mining": mining,
               "als": als, "adresse": adresse,
               # Fuer die Frage, was ein Neustart von bitcoind anrichtet
               # (test_mining_stapel.py).
               "anhalten": anhalten, "starten": starten,
               "cookie": verzeichnis / "regtest" / ".cookie"}
    finally:
        try:
            anhalten()
        except Exception:  # noqa: BLE001 -- aufgeraeumt wird trotzdem
            lauf["prozess"].kill()


@pytest.fixture(scope="module")
def knoten(tmp_path_factory):
    with laufender_knoten(tmp_path_factory.mktemp("miningzugang")) as k:
        yield k


@pytest.mark.parametrize("methode", nodeconfig.MINING_BEFEHLE)
def test_der_mining_zugang_kommt_an_jeden_seiner_befehle(knoten, methode):
    """Ohne Parameter scheitern manche -- aber an Core, nicht an der Liste.
    Die Whitelist antwortet mit 403, bevor Core die Parameter ansieht."""
    status, _ = knoten["als"](knoten["mining"], methode)
    assert status != 403, methode


@pytest.mark.parametrize("methode,params", VERBOTEN,
                         ids=[m for m, _ in VERBOTEN])
def test_alles_andere_lehnt_core_fuer_den_mining_zugang_ab(knoten, methode,
                                                          params):
    status, _ = knoten["als"](knoten["mining"], methode, *params)
    assert status == 403, methode


def test_mit_genau_diesen_befehlen_entsteht_ein_echter_block(knoten):
    """Was public-pool tut, in klein: Vorlage holen, Block bauen, einreichen.
    Am Ende steht der Block in der Kette, und seine Belohnung geht an die
    Adresse, die der Miner genannt hat."""
    als, mining, app = knoten["als"], knoten["mining"], knoten["app"]
    # getaddressinfo ist ein Wallet-Befehl -- ueber die Wallet fragen.
    status, info = _anfrage(knoten["port"], app.benutzer, app.passwort,
                            _ruf("getaddressinfo", [knoten["adresse"]]),
                            wallet="belohnung")
    assert status == 200, info
    skript = p2wpkh_skript(info["result"])

    status, vorher = als(mining, "getmininginfo")
    assert status == 200
    status, vorlage = als(mining, "getblocktemplate", {"rules": ["segwit"]})
    assert status == 200, vorlage
    status, ergebnis = als(mining, "submitblock",
                           baue_block(vorlage["result"], skript))
    assert status == 200 and ergebnis["result"] is None, ergebnis

    _, nachher = als(mining, "getmininginfo")
    assert nachher["result"]["blocks"] == vorher["result"]["blocks"] + 1
    _, kopf = als(app, "getbestblockhash")
    _, block = als(app, "getblock", kopf["result"], 2)
    ausgang = block["result"]["tx"][0]["vout"][0]
    assert ausgang["scriptPubKey"]["hex"] == skript.hex()
    assert ausgang["scriptPubKey"]["address"] == knoten["adresse"]


def test_sparrow_bekommt_keine_mining_befehle(knoten):
    status, _ = knoten["als"](knoten["sparrow"], "getblocktemplate",
                              {"rules": ["segwit"]})
    assert status == 403
    status, _ = knoten["als"](knoten["sparrow"], "getblockchaininfo")
    assert status == 200


def test_die_anwendung_und_lnd_bleiben_unbeschraenkt(knoten):
    status, _ = knoten["als"](knoten["app"], "getpeerinfo")
    assert status == 200
    benutzer, passwort = knoten["cookie"].read_text().strip().split(":", 1)
    status, _ = _anfrage(knoten["port"], benutzer, passwort,
                         _ruf("getpeerinfo"))
    assert status == 200


def test_mit_falschem_passwort_kommt_niemand_herein(knoten):
    falsch = rpcauth.RpcZugang(benutzer=nodeconfig.MINING_BENUTZER,
                               passwort="falsch", rpcauth="")
    status, _ = knoten["als"](falsch, "getmininginfo")
    assert status == 401
