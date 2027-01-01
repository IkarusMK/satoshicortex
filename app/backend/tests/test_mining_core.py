"""Was Bitcoin Core aus der Mining-Zeile macht -- an einem echten Knoten.

tests/test_mining.py prueft, welche Zeilen in der bitcoind.conf stehen. Hier
wird gemessen, was Core damit tut. Die Zeilen kommen aus nodeconfig, nicht
von Hand: geprueft wird genau das, was eine Anlage bekommt.

Drei Behauptungen, jede mit Folgen, wenn sie nicht stimmt:
  * Mit "ipcbind=unix" oeffnet Core den Socket, an dem der Pool seine Arbeit
    holt -- dort, wo die Anwendung und die Compose-Datei ihn erwarten, und
    nur fuer denselben Benutzer.
  * Das gewoehnliche bitcoind kennt die Zeile nicht, laeuft damit aber
    weiter. Wer ein aelteres Abbild faehrt, steht sonst ohne Node da.
  * Sparrow, die Anwendung und LND (Cookie) bleiben, was sie waren.

Laeuft nur mit SATCORTEX_BITCOIND (die CI holt Core dafuer,
tools/core_fuer_tests.sh); sonst uebersprungen.
"""
import contextlib
import os
import pathlib
import shutil
import signal
import stat
import subprocess
import tempfile
import time
import urllib.error

import pytest

from mining_hilfe import regtest_block
from regtest_kette import BITCOIND, _freier_port, nur_mit_core
from satcortex import miningfunde, nodeconfig, rpcauth
from test_wallet_zugang_core import _anfrage, _ruf

pytestmark = nur_mit_core

# Dasselbe Programm mit Mehrprozess-Schnittstelle. Core liefert es seit 30.0
# in jedem Paket mit, neben bin/ in libexec/ (am 01.01.2027 an 32.1
# nachgesehen).
BITCOIN_NODE = os.path.join(os.path.dirname(os.path.dirname(BITCOIND)),
                            "libexec", "bitcoin-node")


@contextlib.contextmanager
def kurzer_ordner():
    """Ein Wegwerfordner mit kurzem Namen.

    Der Weg zu einem Socket darf nur rund 100 Zeichen lang sein (sun_path),
    und die Ordner von pytest sind auf dem Mac allein schon so lang: Core kam
    damit am 01.01.2027 nicht hoch. Im Betrieb heisst er
    /fast/bitcoind/node.sock."""
    ordner = tempfile.mkdtemp(prefix="sc-")
    try:
        yield pathlib.Path(ordner)
    finally:
        shutil.rmtree(ordner, ignore_errors=True)


@contextlib.contextmanager
def laufender_knoten(verzeichnis, app=None, programm=BITCOIN_NODE):
    """Ein Core auf regtest mit genau den Zugaengen einer Anlage -- der
    Anwendung und Sparrow -- und dem Socket fuer den Pool. Dazu eine Wallet
    mit einer Adresse fuer die Belohnung."""
    verzeichnis.mkdir(parents=True, exist_ok=True)
    port = _freier_port()
    app = app or rpcauth.erzeuge()
    sparrow = rpcauth.erzeuge(nodeconfig.WALLET_BENUTZER)
    block = nodeconfig.rpc_freigabe_block("", "127.0.0.1", sparrow.rpcauth,
                                          mining_ipc=True)
    conf = verzeichnis / "bitcoin.conf"
    conf.write_text("regtest=1\n[regtest]\n"
                    f"rpcbind=127.0.0.1\nrpcport={port}\n"
                    f"{block}\nrpcauth={app.rpcauth}\n")
    lauf = {}

    def starten():
        """Core starten und warten, bis er antwortet."""
        prozess = lauf["prozess"] = subprocess.Popen([
            programm, f"-datadir={verzeichnis}", f"-conf={conf}", "-server",
            "-listen=0", "-connect=0", "-dnsseed=0", "-fixedseeds=0",
            "-fallbackfee=0.0002", "-printtoconsole=0",
        ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        frist = time.time() + 60
        while True:
            try:
                status, antwort = _anfrage(port, app.benutzer, app.passwort,
                                           _ruf("getblockchaininfo"))
                # Waehrend Core noch laedt, kommt auch 200 -- mit einem
                # Fehler darin ("Loading banlist…", gesehen am 01.01.2027).
                if status == 200 and "result" in antwort:
                    break
                if status == 403:
                    prozess.kill()
                    pytest.fail("Core weist die Anwendung ab (403) -- fehlt "
                                "rpcwhitelistdefault=0?")
            except (urllib.error.URLError, ConnectionError, OSError):
                pass
            if time.time() > frist or prozess.poll() is not None:
                prozess.kill()
                pytest.fail("Core kam nicht hoch")
            time.sleep(0.3)

    def anhalten():
        """Core geordnet beenden, wie bei einem Update."""
        als(app, "stop")
        lauf["prozess"].wait(timeout=30)

    def abschiessen():
        """Core stirbt ohne Abschied -- wie bei einem Stromausfall."""
        lauf["prozess"].kill()
        lauf["prozess"].wait(timeout=30)

    def erstarren():
        """Core steht still und antwortet niemandem mehr, auch dem Pool nicht.
        Die Verbindung bleibt dabei offen."""
        lauf["prozess"].send_signal(signal.SIGSTOP)

    def als(zugang, methode, *params):
        return _anfrage(port, zugang.benutzer, zugang.passwort,
                        _ruf(methode, params))

    def frage(methode, *params):
        """Als Anwendung an die Wallet -- und gleich das Ergebnis."""
        status, antwort = _anfrage(
            port, app.benutzer, app.passwort, _ruf(methode, params),
            wallet="belohnung" if methode in WALLETBEFEHLE else None)
        assert status == 200 and "result" in antwort, (methode, antwort)
        return antwort["result"]

    # Auch der Aufbau steht im try: scheitert er, bliebe Core sonst liegen.
    try:
        starten()
        frage("createwallet", "belohnung")
        adresse = frage("getnewaddress", "", "bech32")
        # Ueber Hoehe 16 hinaus: dort wechselt die Schreibweise der Hoehe in
        # der Coinbase. Und ueber 100, damit die Wallet etwas ausgeben kann.
        frage("generatetoaddress", 101, adresse)
        yield {"port": port, "app": app, "sparrow": sparrow, "als": als,
               "frage": frage, "adresse": adresse, "ordner": verzeichnis,
               "anhalten": anhalten, "starten": starten,
               "abschiessen": abschiessen,
               "erstarren": erstarren,
               "cookie": verzeichnis / "regtest" / ".cookie"}
    finally:
        try:
            anhalten()
        except Exception:  # noqa: BLE001 -- aufgeraeumt wird trotzdem
            lauf["prozess"].kill()


WALLETBEFEHLE = ("getnewaddress", "listunspent",
                 "signrawtransactionwithwallet")


@pytest.fixture(scope="module")
def knoten():
    with kurzer_ordner() as ordner, laufender_knoten(ordner) as k:
        yield k


def test_core_oeffnet_den_socket_fuer_den_pool(knoten):
    """Auf regtest liegt er eine Ebene tiefer als im Betrieb; der Name ist
    derselbe."""
    socket = knoten["ordner"] / "regtest" / nodeconfig.MINING_SOCKET
    lage = socket.stat()
    assert stat.S_ISSOCK(lage.st_mode)
    # Nur fuer denselben Benutzer. In der Compose laufen bitcoind und der
    # Pool unter derselben PUID -- alle anderen auf der NAS bleiben draussen.
    assert stat.S_IMODE(lage.st_mode) & 0o077 == 0


def test_das_gewoehnliche_bitcoind_laeuft_mit_der_zeile_weiter():
    with (kurzer_ordner() as ordner,
          laufender_knoten(ordner, programm=BITCOIND) as k):
        assert k["frage"]("getblockcount") == 101
        assert not (k["ordner"] / "regtest"
                    / nodeconfig.MINING_SOCKET).exists()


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


def test_den_frueheren_mining_zugang_gibt_es_nicht_mehr(knoten):
    """Bis 1.12.0 gab es einen Benutzer "mining" fuer public-pool."""
    frueher = rpcauth.RpcZugang(benutzer=nodeconfig.FRUEHERER_MINING_BENUTZER,
                                passwort="falsch", rpcauth="")
    status, _ = knoten["als"](frueher, "getmininginfo")
    assert status == 401


def test_was_core_zu_einem_block_sagt_den_es_noch_nicht_einordnen_kann():
    """Die zwei Absagen, auf die hin die Anwendung es weiter versucht
    (miningfunde._SPAETER) -- und warum es sie nach einem Absturz gibt: was
    Core noch nicht auf der Platte hatte, ist danach weg."""
    with kurzer_ordner() as w, laufender_knoten(w / "daten") as k:
        frage = k["frage"]
        hoehe, jetzt = frage("getblockcount"), int(time.time())
        fremd = regtest_block("11" * 32, hoehe + 1, jetzt)
        assert frage("submitblock", fremd.hex()) == "prev-blk-not-found"
        vorgehend = regtest_block(frage("getbestblockhash"), hoehe + 1,
                                  jetzt + 3 * 3600)
        assert frage("submitblock", vorgehend.hex()) == "time-too-new"
        for antwort in ("prev-blk-not-found", "time-too-new"):
            assert antwort in miningfunde._SPAETER

        frage("gettxoutsetinfo")                # schreibt alles auf die Platte
        frage("generatetoaddress", 3, k["adresse"])
        k["abschiessen"]()
        k["starten"]()
        assert frage("getblockcount") == hoehe
