"""Der echte Mining-Dienst aus dem echten Abbild -- ein Block auf regtest.

test_mining_core.py misst, dass die vier erlaubten Befehle fuer einen Block
reichen. Hier wird gemessen, dass der DIENST daraus einen macht: das Abbild
aus images/pool, mit genau der pool.conf, die die Anwendung schreibt
(mining.baue_conf), an einem echten bitcoind mit genau dem Mining-Zugang aus
nodeconfig. Davor ein Miner, der Stratum spricht wie ein NerdMiner
(mining_hilfe.StratumMiner, dessen Byte-Reihenfolgen am 05.12.2026 gegen
einen echten Core gemessen wurden).

Gemessen wird, was im Betrieb zaehlt:
  * Der Miner bekommt Arbeit, und sein Share wird angenommen.
  * Der Block steht danach in der Kette. Die GANZE Belohnung geht an die
    Adresse des Miners -- keine Gebuehr --, und in der Coinbase steht die
    Kennung.
  * Der Dienst hoert den neuen Block ueber ZMQ und schickt gleich Arbeit auf
    dem neuen Kopf. Ohne ZMQ kaeme sie erst mit der Auffrischung nach einer
    Minute (stratum-v1-jobs.service.ts), und bis dahin minte der Miner auf
    einem Block, den es nicht mehr zu finden gibt.
  * Die Anzeige (mining.lies_stand) sieht das Geraet und den Block.

Laeuft nur mit SATCORTEX_BITCOIND und SATCORTEX_POOL_ABBILD -- die CI baut
das Abbild dafuer (check.yml) --, sonst uebersprungen. Braucht Docker. Der
Container laeuft im Netz des Rechners; 3333, 3334 und 28332 muessen auf
127.0.0.1 frei sein.
"""
import os
import shutil
import socket
import subprocess
import time

import pytest

from mining_hilfe import StratumMiner
from regtest_kette import nur_mit_core
from satcortex import mining
from test_mining_core import laufender_knoten

ABBILD = os.environ.get("SATCORTEX_POOL_ABBILD", "")
DOCKER = shutil.which("docker") or ""

pytestmark = [
    nur_mit_core,
    pytest.mark.skipif(not (ABBILD and DOCKER),
                       reason="SATCORTEX_POOL_ABBILD oder docker fehlt"),
]

# Klein genug, dass Python einen Share in rund einer Sekunde findet -- und
# riesig gegen die Schwierigkeit von regtest (rund 4,7e-10): jeder Share ist
# dort auch ein Block.
SCHWIERIGKEIT = 0.0001
# Neue Arbeit nach einem Fund kommt ueber ZMQ in Sekunden. Die Frist liegt
# deutlich unter der Auffrischung nach 60 s -- sonst bestuende auch ein
# Dienst, bei dem ZMQ nicht ankommt.
ZMQ_FRIST = 20
START_FRIST = 120
# /api/info haelt seine Antwort eine Minute (app.controller.ts).
ANZEIGE_FRIST = 90


def _offen(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            return True
    except OSError:
        return False


def _docker(*argumente, pruefen=True):
    return subprocess.run([DOCKER, *argumente], capture_output=True,
                          text=True, check=pruefen, timeout=120)


def _protokoll(name):
    lauf = _docker("logs", name, pruefen=False)
    return (lauf.stdout + lauf.stderr)[-20000:]


@pytest.fixture(scope="module")
def stapel(tmp_path_factory):
    wurzel = tmp_path_factory.mktemp("miningstapel")
    zmq = f"zmqpubrawblock=tcp://127.0.0.1:{mining.ZMQ_BLOCK_PORT}\n"
    with laufender_knoten(wurzel / "core", zusatz=zmq) as knoten:
        fast = wurzel / "fast"
        (fast / "config").mkdir(parents=True)
        (fast / "pool").mkdir()
        # Genau die Datei, die die Anwendung schreibt -- nur mit regtest und
        # 127.0.0.1 statt der Adresse von bitcoind im Compose-Netz.
        (fast / "config" / "pool.conf").write_text(mining.baue_conf(
            "127.0.0.1", knoten["port"], knoten["mining"], "regtest"))
        (fast / "config" / "pool.ready").write_text("")
        name = f"satcortex-pool-test-{os.getpid()}"
        _docker("run", "-d", "--name", name, "--network", "host",
                "--user", f"{os.getuid()}:{os.getgid()}",
                # Wie in der Compose-Datei: schreibgeschuetzt, ohne Rechte.
                "--read-only", "--tmpfs", "/tmp", "--cap-drop", "ALL",
                "--security-opt", "no-new-privileges:true",
                "-e", "CONFIG_DIR=/fast/config",
                "-v", f"{fast}:/fast", ABBILD)
        try:
            frist = time.time() + START_FRIST
            while not _offen(mining.STRATUM_PORT):
                zustand = _docker("inspect", "-f", "{{.State.Status}}",
                                  name, pruefen=False).stdout.strip()
                if zustand != "running" or time.time() > frist:
                    pytest.fail(f"der Dienst kam nicht hoch ({zustand}):\n"
                                + _protokoll(name))
                time.sleep(1)
            yield {**knoten, "name": name}
        finally:
            # Steht bei einem Fehlschlag unter "Captured stdout teardown".
            print(_protokoll(name))
            _docker("rm", "-f", name, pruefen=False)


def _warte_auf_hoehe(stapel, hoehe, frist=30):
    als, app = stapel["als"], stapel["app"]
    ende = time.time() + frist
    while als(app, "getblockcount")[1]["result"] < hoehe:
        assert time.time() < ende, f"Hoehe {hoehe} kam nicht an"
        time.sleep(0.5)


def test_ein_miner_findet_hier_einen_block_und_bekommt_alles(stapel):
    als, app = stapel["als"], stapel["app"]
    hoehe = als(app, "getblockcount")[1]["result"] + 1
    miner = StratumMiner("127.0.0.1", mining.STRATUM_PORT)
    try:
        miner.anmelden(stapel["adresse"], SCHWIERIGKEIT)
        auftrag = miner.warte_auf_auftrag()
        # public-pool nimmt die Schwierigkeit an, die der Miner vorschlaegt
        # -- der Grund, warum er hier steht und nicht ckpool (mining.py).
        assert miner.schwierigkeit == pytest.approx(SCHWIERIGKEIT)
        antwort = miner.reiche_ein(miner.finde_share(auftrag))
        assert antwort.get("result") is True, antwort
        assert antwort.get("error") is None, antwort

        # Der Block steht in der Kette.
        _warte_auf_hoehe(stapel, hoehe)
        kopf = als(app, "getbestblockhash")[1]["result"]
        coinbase = als(app, "getblock", kopf, 2)[1]["result"]["tx"][0]
        statistik = als(app, "getblockstats", hoehe,
                        ["subsidy", "totalfee"])[1]["result"]

        # Die ganze Belohnung an den Miner. Daneben darf nur die
        # Witness-Verpflichtung stehen: OP_RETURN, null Satoshi.
        an_den_miner = 0
        for ausgang in coinbase["vout"]:
            sats = round(ausgang["value"] * 100_000_000)
            if ausgang["scriptPubKey"].get("address") == stapel["adresse"]:
                an_den_miner += sats
            else:
                assert ausgang["scriptPubKey"]["type"] == "nulldata", ausgang
                assert sats == 0, ausgang
        assert an_den_miner == statistik["subsidy"] + statistik["totalfee"]
        assert (mining.KENNUNG.encode()
                in bytes.fromhex(coinbase["vin"][0]["coinbase"]))

        # ZMQ: gleich neue Arbeit auf dem neuen Kopf, mit clean_jobs -- das
        # setzt public-pool nur, wenn er die neue Hoehe erfahren hat.
        neu = miner.warte_auf_auftrag_auf(kopf, frist=ZMQ_FRIST)
        assert neu[8] is True, neu

        # Und die Anzeige der Anwendung sieht Geraet und Block.
        ende = time.time() + ANZEIGE_FRIST
        while True:
            stand = mining.lies_stand("127.0.0.1")
            if (stand and hoehe in stand["bloecke"]
                    and any(a["beste"] > 0 for a in stand["arten"])):
                break
            assert time.time() < ende, f"die Anzeige sieht nichts: {stand}"
            time.sleep(2)
        assert stand["geraete"] == 1
        # "satcortex-test/1.0" wird bei public-pool zu "satcortex"
        # (SubscriptionMessage.refineUserAgent) -- ein NerdMiner zu
        # "NerdMiner".
        assert [a["name"] for a in stand["arten"]] == ["satcortex"]
    finally:
        miner.schliessen()
