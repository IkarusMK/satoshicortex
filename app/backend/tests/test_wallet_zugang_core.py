"""Was Bitcoin Core aus dem Walletzugang macht -- an einem echten Knoten.

tests/test_wallet_zugang.py prueft, welche Zeilen in bitcoind.conf stehen.
Hier wird gemessen, was Core damit tut. Die Zeilen kommen aus nodeconfig,
nicht von Hand: geprueft wird genau das, was eine Anlage bekommt.

Drei Behauptungen, jede mit Folgen, wenn sie nicht stimmt:
  * Sparrow kommt mit seinem Zugang an alle Befehle, die es schickt --
    einzeln und gebuendelt. Sonst geht Sparrow nach dem Update nicht mehr.
  * Alles andere lehnt Core fuer diesen Zugang ab. Sonst waere die
    Whitelist Dekoration.
  * Die Anwendung und das Cookie (LND) bleiben unbeschraenkt. Sonst
    sperrte rpcwhitelistdefault die eigenen Dienste aus.

Laeuft nur mit SATCORTEX_BITCOIND (die CI holt Core dafuer,
tools/core_fuer_tests.sh); sonst uebersprungen.
"""
import base64
import json
import subprocess
import time
import urllib.error
import urllib.request

import pytest

from regtest_kette import BITCOIND, _freier_port, nur_mit_core
from satcortex import nodeconfig, rpcauth

pytestmark = nur_mit_core

# Was Sparrow NICHT braucht und ein fremder Besitzer des Zugangs gern
# haette. Jeder Aufruf mit Parametern, die ohnehin scheitern: liesse Core ihn
# faelschlich durch, waere das ein Fehler im Test, kein angehaltener Knoten.
# stop fehlt absichtlich -- ein falsch erlaubtes stop riss die anderen Tests
# mit; dass es nicht in der Liste steht, prueft test_wallet_zugang.py.
VERBOTEN = [
    ("invalidateblock", ["00"]),
    ("setban", ["kein-netz", "kein-befehl"]),
    ("addnode", ["", "kein-befehl"]),
    ("setnetworkactive", ["kein-bool"]),
    ("dumptxoutset", [""]),
    ("getpeerinfo", []),
    ("generatetoaddress", [0, "keine-adresse"]),
]


def _anfrage(port, benutzer, passwort, rumpf, wallet=None):
    """(HTTP-Status, Antwort) -- ohne rpc.Knoten, weil der 403 nicht von
    anderen Fehlern unterscheidet und keine Sammelanfragen schickt."""
    pfad = f"/wallet/{wallet}" if wallet else "/"
    anfrage = urllib.request.Request(
        f"http://127.0.0.1:{port}{pfad}", method="POST",
        data=json.dumps(rumpf).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "Authorization": "Basic " + base64.b64encode(
                     f"{benutzer}:{passwort}".encode()).decode()})
    try:
        with urllib.request.urlopen(anfrage, timeout=30) as antwort:  # nosec B310
            return antwort.status, json.loads(antwort.read() or b"null")
    except urllib.error.HTTPError as fehler:
        text = fehler.read()
        try:
            return fehler.code, json.loads(text) if text else None
        except ValueError:
            return fehler.code, None


def _ruf(methode, params=(), kennung=1):
    return {"jsonrpc": "2.0", "id": kennung, "method": methode,
            "params": list(params)}


@pytest.fixture(scope="module")
def knoten(tmp_path_factory):
    verzeichnis = tmp_path_factory.mktemp("walletzugang")
    port = _freier_port()
    app = rpcauth.erzeuge()
    sparrow = rpcauth.erzeuge(nodeconfig.WALLET_BENUTZER)
    # Genau der Block, den eine Anlage bekommt, und dahinter die Zeile der
    # Anwendung -- wie in app/templates/bitcoin.conf.tmpl. Unter [regtest],
    # weil Core manche RPC-Zeilen sonst nur fuer mainnet liest.
    block = nodeconfig.rpc_freigabe_block("", "127.0.0.1", sparrow.rpcauth)
    conf = verzeichnis / "bitcoin.conf"
    conf.write_text("regtest=1\n[regtest]\n"
                    f"rpcbind=127.0.0.1\nrpcport={port}\n"
                    f"{block}\nrpcauth={app.rpcauth}\n")
    prozess = subprocess.Popen([
        BITCOIND, f"-datadir={verzeichnis}", f"-conf={conf}", "-server",
        "-listen=0", "-connect=0", "-dnsseed=0", "-fixedseeds=0",
        "-txindex=1", "-fallbackfee=0.0002", "-printtoconsole=0",
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    frist = time.time() + 60
    while True:
        try:
            status, _ = _anfrage(port, app.benutzer, app.passwort,
                                 _ruf("getblockchaininfo"))
            if status == 200:
                break
            if status == 403:
                # Gemessen am 03.12.2026, Core v31.1: genau das passiert
                # ohne rpcwhitelistdefault=0 -- bitcoind laeuft und weist
                # die Anwendung ab.
                prozess.kill()
                pytest.fail("bitcoind weist die Anwendung ab (403) -- "
                            "fehlt rpcwhitelistdefault=0?")
        except (urllib.error.URLError, ConnectionError, OSError):
            pass
        if time.time() > frist or prozess.poll() is not None:
            prozess.kill()
            pytest.fail("bitcoind kam nicht hoch")
        time.sleep(0.3)
    try:
        yield {"port": port, "app": app, "sparrow": sparrow,
               "cookie": verzeichnis / "regtest" / ".cookie"}
    finally:
        try:
            _anfrage(port, app.benutzer, app.passwort, _ruf("stop"))
            prozess.wait(timeout=30)
        except Exception:  # noqa: BLE001 -- aufgeraeumt wird trotzdem
            prozess.kill()


def _als_sparrow(k, rumpf, wallet=None):
    s = k["sparrow"]
    return _anfrage(k["port"], s.benutzer, s.passwort, rumpf, wallet)


@pytest.mark.parametrize("methode", nodeconfig.WALLET_BEFEHLE)
def test_sparrow_kommt_an_jeden_seiner_befehle(knoten, methode):
    """Ohne Parameter scheitern viele -- aber an Core, nicht an der Liste.
    Die Whitelist antwortet mit 403, bevor Core die Parameter ansieht."""
    status, _ = _als_sparrow(knoten, _ruf(methode))
    assert status != 403, methode


@pytest.mark.parametrize("methode,params", VERBOTEN,
                         ids=[m for m, _ in VERBOTEN])
def test_alles_andere_lehnt_core_fuer_sparrow_ab(knoten, methode, params):
    status, _ = _als_sparrow(knoten, _ruf(methode, params))
    assert status == 403, methode


def test_sparrows_sammelanfragen_gehen_durch(knoten):
    """Sparrow buendelt gettransaction ab Core 28 (BitcoindClient.java,
    fetchTransactions). Core prueft jeden Aufruf im Buendel einzeln."""
    erlaubt = [_ruf("getblockchaininfo", (), 1), _ruf("uptime", (), 2)]
    status, antwort = _als_sparrow(knoten, erlaubt)
    assert status == 200 and len(antwort) == 2
    status, _ = _als_sparrow(knoten, [*erlaubt, _ruf("getpeerinfo", (), 3)])
    assert status == 403


def test_sparrows_eigene_wallet_entsteht_wie_bei_sparrow(knoten):
    """Mit genau den Argumenten aus BitcoindClient.initialize(): name,
    disable_private_keys, blank, passphrase, avoid_reuse, descriptors,
    load_on_startup, external_signer."""
    status, antwort = _als_sparrow(knoten, _ruf(
        "createwallet", ["cormorant", True, True, "", True, True, True, False]))
    assert status == 200, antwort
    status, antwort = _als_sparrow(knoten, _ruf("getwalletinfo"),
                                   wallet="cormorant")
    assert status == 200, antwort
    assert antwort["result"]["private_keys_enabled"] is False


def test_die_anwendung_bleibt_unbeschraenkt(knoten):
    a = knoten["app"]
    status, _ = _anfrage(knoten["port"], a.benutzer, a.passwort,
                         _ruf("getpeerinfo"))
    assert status == 200


def test_lnd_ueber_das_cookie_bleibt_unbeschraenkt(knoten):
    """LND meldet sich mit dem Cookie an (lnd.conf.tmpl). Ohne
    rpcwhitelistdefault=0 haette es mit der ersten Whitelist eine leere."""
    benutzer, passwort = knoten["cookie"].read_text().strip().split(":", 1)
    status, _ = _anfrage(knoten["port"], benutzer, passwort,
                         _ruf("getpeerinfo"))
    assert status == 200
