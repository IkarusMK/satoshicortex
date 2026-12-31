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

NACHGETRAGEN AM 31.12.2026. Bis dahin fand der Miner hier einen LEEREN Block,
ohne gedrehte Version, und bitcoind lief immer durch. Beim Durchspielen mit
vollen Bloecken und mit Stoerungen zeigten sich sechs Schwaechen von
public-pool; behoben sind sie in images/pool/patches. Deshalb misst diese
Datei jetzt auch:
  * Volle Bloecke, vom NerdMiner und von einer Bitaxe (mining.configure).
  * Ein Fund ist nicht verloren, wenn der Miner im selben Augenblick weg ist
    oder bitcoind gerade neu startet.
  * Nach einem Neustart von bitcoind kommt die Arbeit von selbst, und ein
    Miner, der sofort wiederkommt, wartet nicht.
  * Als gefunden zaehlt nur, was Core angenommen hat.
  * Die angezeigte Leistung stimmt mit dem ueberein, was der Miner selbst
    gezaehlt hat, und jedes Geraet zaehlt genau einmal.
  * Der eigene Name des Pools steht Zeichen fuer Zeichen im Block, und der
    Verlauf der Hashrate reicht sieben Tage zurueck.

Laeuft nur mit SATCORTEX_BITCOIND und einem von beiden:
  * SATCORTEX_POOL_ABBILD -- das gebaute Abbild. So macht es die CI
    (check.yml). Braucht Docker; der Container laeuft im Netz des Rechners.
  * SATCORTEX_POOL_ORDNER -- ein gebautes public-pool (mit dist/ und
    node_modules/), gestartet mit dem node dieses Rechners. Fuer den Mac ohne
    Docker und fuer die Gegenprobe gegen den Stand ohne unsere Patches.
3333, 3334 und 28332 muessen auf 127.0.0.1 frei sein.
"""
import contextlib
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import time

import pytest

from mining_hilfe import StratumMiner, fuelle_mempool
from regtest_kette import nur_mit_core
from satcortex import mining
from test_mining_core import laufender_knoten

ABBILD = os.environ.get("SATCORTEX_POOL_ABBILD", "")
ORDNER = os.environ.get("SATCORTEX_POOL_ORDNER", "")
DOCKER = shutil.which("docker") or ""
NODE = shutil.which("node") or ""

pytestmark = [
    nur_mit_core,
    pytest.mark.skipif(not ((ABBILD and DOCKER) or (ORDNER and NODE)),
                       reason="weder SATCORTEX_POOL_ABBILD mit docker noch "
                              "SATCORTEX_POOL_ORDNER mit node"),
]

# Klein genug, dass Python einen Share in rund einer Sekunde findet -- und
# riesig gegen die Schwierigkeit von regtest (rund 4,7e-10): jeder Share ist
# dort auch ein Block.
SCHWIERIGKEIT = 0.0001
# Neue Arbeit nach einem Fund kommt in Sekunden, deutlich unter der
# Auffrischung nach 60 s.
ZMQ_FRIST = 20
START_FRIST = 120
# /api/info haelt seine Antwort eine Minute (app.controller.ts).
ANZEIGE_FRIST = 90
# So viel wiegt ein Block hoechstens; "voll" heisst hier: fast das.
BLOCKGEWICHT_VOLL = 3_900_000
# Was ein Miner an der Version drehen darf (ConfigurationMessage.ts) -- und
# ein Muster darin, bei dem mehrere Bits stehen.
VERSIONSMASKE = 0x1FFFE000
VERSIONSBITS = 0x0A5A6000 & VERSIONSMASKE
# Mit allem, was an einem Namen heikel sein koennte (mining.pruefe_poolname):
# die .env liest nicht die Anwendung, sondern dotenv in public-pool.
POOLNAME = "Sam's Pool & Co. +1 (Test)/2_a-b"
# Fuer die Messung der Leistung: ein Share in Bruchteilen einer Sekunde.
LEICHTE_SCHWIERIGKEIT = 0.00002
# So lange muss ein Miner arbeiten, bis seine Leistung in der Datenbank steht:
# public-pool traegt sie dort hoechstens einmal in der Minute ein.
MESSDAUER = 75
# Core lehnt einen Block ab, dessen Zeit mehr als zwei Stunden vorgeht.
ZU_WEIT_VORAUS = 3 * 3600


def _offen(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            return True
    except OSError:
        return False


def _docker(*argumente, pruefen=True):
    return subprocess.run([DOCKER, *argumente], capture_output=True,
                          text=True, check=pruefen, timeout=120)


@contextlib.contextmanager
def _aus_dem_abbild(fast):
    name = f"satcortex-pool-test-{os.getpid()}"
    _docker("run", "-d", "--name", name, "--network", "host",
            "--user", f"{os.getuid()}:{os.getgid()}",
            # Wie in der Compose-Datei: schreibgeschuetzt, ohne Rechte.
            # Absichtlich OHNE Neustart-Regel: stuerzt der Dienst ab, soll
            # der Test das sehen.
            "--read-only", "--tmpfs", "/tmp", "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges:true",
            "-e", "CONFIG_DIR=/fast/config",
            "-v", f"{fast}:/fast", ABBILD)

    def laeuft():
        return _docker("inspect", "-f", "{{.State.Status}}", name,
                       pruefen=False).stdout.strip() == "running"

    def protokoll():
        lauf = _docker("logs", name, pruefen=False)
        return lauf.stdout + lauf.stderr

    def node(quelltext):
        return _docker("exec", name, "node", "-e", quelltext, pruefen=False)

    def neu_starten():
        _docker("restart", "-t", "15", name)

    try:
        yield {"laeuft": laeuft, "protokoll": protokoll, "node": node,
               "neu_starten": neu_starten}
    finally:
        _docker("rm", "-f", name, pruefen=False)


@contextlib.contextmanager
def _aus_dem_ordner(fast):
    # Dieselben zwei Verweise wie im Dockerfile: public-pool liest ./.env und
    # legt seine Datenbank unter ./DB an.
    arbeit = fast / "arbeit"
    arbeit.mkdir()
    (arbeit / ".env").symlink_to(fast / "config" / "pool.conf")
    (arbeit / "DB").symlink_to(fast / "pool")
    datei = fast / "pool.log"

    def starte():
        with open(datei, "ab") as ziel:
            return subprocess.Popen(
                [NODE, os.path.join(ORDNER, "dist", "main")], cwd=arbeit,
                stdout=ziel, stderr=ziel)

    def beende():
        laufend[0].terminate()
        try:
            laufend[0].wait(timeout=15)
        except subprocess.TimeoutExpired:
            laufend[0].kill()
            laufend[0].wait()

    def neu_starten():
        beende()
        laufend[0] = starte()

    laufend = [starte()]

    def node(quelltext):
        return subprocess.run([NODE, "-e", quelltext], cwd=ORDNER,
                              capture_output=True, text=True, timeout=60)

    try:
        yield {"laeuft": lambda: laufend[0].poll() is None,
               "protokoll": lambda: datei.read_text(errors="replace"),
               "node": node, "neu_starten": neu_starten}
    finally:
        beende()


def _warte_auf_den_dienst(dienst):
    frist = time.time() + START_FRIST
    while not _offen(mining.STRATUM_PORT):
        if not dienst["laeuft"]() or time.time() > frist:
            pytest.fail("der Dienst kam nicht hoch:\n"
                        + dienst["protokoll"]()[-20000:])
        time.sleep(1)


@pytest.fixture(scope="module")
def stapel(tmp_path_factory):
    wurzel = tmp_path_factory.mktemp("miningstapel")
    zmq = f"zmqpubrawblock=tcp://127.0.0.1:{mining.ZMQ_BLOCK_PORT}\n"
    # Lauscht dort schon jemand, sprachen die Tests mit einem FREMDEN Dienst.
    # Am 31.12.2026 genau so passiert, mit dem Rest eines Laufs davor.
    for port in (mining.STRATUM_PORT, mining.API_PORT, mining.ZMQ_BLOCK_PORT):
        assert not _offen(port), f"Port {port} ist schon belegt"
    with laufender_knoten(wurzel / "core", zusatz=zmq) as knoten:
        fast = wurzel / "fast"
        (fast / "config").mkdir(parents=True)
        (fast / "pool").mkdir()
        # Genau die Datei, die die Anwendung schreibt -- nur mit regtest und
        # 127.0.0.1 statt der Adresse von bitcoind im Compose-Netz.
        (fast / "config" / "pool.conf").write_text(mining.baue_conf(
            "127.0.0.1", knoten["port"], knoten["mining"], "regtest",
            name=POOLNAME))
        (fast / "config" / "pool.ready").write_text("")
        starte = _aus_dem_abbild if ABBILD and DOCKER else _aus_dem_ordner
        with starte(fast) as dienst:
            try:
                _warte_auf_den_dienst(dienst)
                yield {**knoten, **dienst, "datenbank": fast / "pool"}
            finally:
                # Steht bei einem Fehlschlag unter "Captured stdout teardown".
                # Ganze Bloecke stehen als Hex darin -- die langen Zeilen weg.
                print("\n".join(z[:300] for z in
                                dienst["protokoll"]().splitlines()[-200:]))


def _ruf(stapel, methode, *parameter):
    """Den Knoten als Anwendung fragen."""
    status, antwort = stapel["als"](stapel["app"], methode, *parameter)
    assert status == 200, (methode, antwort)
    return antwort["result"]


@contextlib.contextmanager
def _miner(stapel, versionen=False, schwierigkeit=SCHWIERIGKEIT):
    miner = StratumMiner("127.0.0.1", mining.STRATUM_PORT)
    try:
        if versionen:
            assert miner.rolle_versionen() == VERSIONSMASKE
        miner.anmelden(stapel["adresse"], schwierigkeit)
        yield miner
    finally:
        miner.schliessen()


def _auftrag_auf_der_spitze(stapel, miner, frist=ZMQ_FRIST):
    """Der juengste Auftrag auf dem neuesten Block."""
    return miner.warte_auf_auftrag_auf(_ruf(stapel, "getbestblockhash"),
                                       frist)


def _pruefe_belohnung(stapel, hoehe):
    """Die ganze Belohnung an den Miner. Daneben darf nur die
    Witness-Verpflichtung stehen: OP_RETURN, null Satoshi."""
    kopf = _ruf(stapel, "getblockhash", hoehe)
    block = _ruf(stapel, "getblock", kopf, 1)
    coinbase = _ruf(stapel, "getrawtransaction", block["tx"][0], 1, kopf)
    statistik = _ruf(stapel, "getblockstats", hoehe, ["subsidy", "totalfee"])
    an_den_miner = 0
    for ausgang in coinbase["vout"]:
        sats = round(ausgang["value"] * 100_000_000)
        if ausgang["scriptPubKey"].get("address") == stapel["adresse"]:
            an_den_miner += sats
        else:
            assert ausgang["scriptPubKey"]["type"] == "nulldata", ausgang
            assert sats == 0, ausgang
    assert an_den_miner == statistik["subsidy"] + statistik["totalfee"]
    text = bytes.fromhex(coinbase["vin"][0]["coinbase"])
    assert POOLNAME.encode() in text and mining.KENNUNG.encode() not in text
    return block, statistik


def _warte_auf_hoehe(stapel, hoehe, frist=30, was="der Block"):
    ende = time.time() + frist
    while _ruf(stapel, "getblockcount") < hoehe:
        assert time.time() < ende, f"{was}: Hoehe {hoehe} kam nicht an"
        time.sleep(0.5)


def _warte_auf_protokoll(stapel, text, frist=15):
    ende = time.time() + frist
    while text not in stapel["protokoll"]():
        assert time.time() < ende, f"{text!r} steht nicht im Protokoll"
        time.sleep(0.5)


def _warte_auf_anzeige(passt, frist=ANZEIGE_FRIST):
    """Der Stand, wie ihn die Anwendung liest -- sobald er passt."""
    ende = time.time() + frist
    while True:
        stand = mining.lies_stand("127.0.0.1")
        if stand and passt(stand):
            return stand
        assert time.time() < ende, f"die Anzeige sieht nichts: {stand}"
        time.sleep(2)


def _verstumme(stapel, miner):
    """Als haette dieser Miner sich seit zehn Minuten nicht gemeldet, ohne
    dass die Verbindung zuging: Strom weg oder kein WLAN mehr."""
    datei = next(stapel["datenbank"].glob("*.sqlite"))
    kennung = miner.extranonce1.hex()
    ende = time.time() + 15          # neue Geraete schreibt der Dienst alle 5 s
    with contextlib.closing(sqlite3.connect(datei, timeout=20)) as db:
        while not db.execute(
                "UPDATE client_entity SET updatedAt = "
                "datetime('now', '-10 minutes') WHERE sessionId = ?",
                (kennung,)).rowcount:
            db.commit()
            assert time.time() < ende, "der Miner steht nicht in der Datenbank"
            time.sleep(0.5)
        db.commit()


def _mine(stapel, miner, dauer):
    """Arbeiten und dabei selbst mitzaehlen, wie es ein Miner tut. Gibt die
    Hashes je Sekunde zurueck, ueber die ganze Zeit samt Wartezeit."""
    hashes, beginn = 0, time.time()
    while time.time() < beginn + dauer:
        share = miner.finde_share(_auftrag_auf_der_spitze(stapel, miner))
        hashes += int(share[3], 16) + 1
        # Abgelehnt wird, was waehrend einer neuen Schwierigkeit unterwegs war.
        miner.reiche_ein(share)
    return hashes / (time.time() - beginn)


def _bitcoind_da(stapel):
    try:
        return stapel["als"](stapel["app"], "getblockcount")[0] == 200
    except OSError:
        return False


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
        _pruefe_belohnung(stapel, hoehe)

        # ZMQ: gleich neue Arbeit auf dem neuen Kopf, mit clean_jobs -- das
        # setzt public-pool nur, wenn er die neue Hoehe erfahren hat.
        neu = miner.warte_auf_auftrag_auf(kopf, frist=ZMQ_FRIST)
        assert neu[8] is True, neu
        # Seit dem 31.12.2026 fragt der Dienst auch von sich aus alle zehn
        # Sekunden nach. Dass die Meldung ueber ZMQ ankommt, zeigt deshalb nur
        # noch diese Zeile: public-pool schreibt sie bei jeder Meldung.
        _warte_auf_protokoll(stapel, "New Block")

        # Und die Anzeige der Anwendung sieht Geraet und Block.
        stand = _warte_auf_anzeige(
            lambda s: hoehe in s["bloecke"]
            and any(a["beste"] > 0 for a in s["arten"]))
        assert stand["geraete"] == 1
        # "satcortex-test/1.0" wird bei public-pool zu "satcortex"
        # (SubscriptionMessage.refineUserAgent) -- ein NerdMiner zu
        # "NerdMiner".
        assert [a["name"] for a in stand["arten"]] == ["satcortex"]
    finally:
        miner.schliessen()


def test_volle_bloecke_vom_nerdminer_und_von_der_bitaxe(stapel):
    """Auf der echten Kette ist kein Block leer: Tausende Transaktionen, mit
    Merkle-Zweigen und Witness-Verpflichtung. Der erste Block hier ist voll,
    der zweite nimmt den Rest -- und ihn findet ein Miner, der wie eine
    Bitaxe die Version dreht."""
    fuelle_mempool(lambda *a: _ruf(stapel, *a), stapel["adresse"])
    # Ein leerer Block darueber: jetzt MUSS Core eine neue Vorlage bauen.
    # Sonst reicht er bis zu 5 s lang die alte weiter.
    _ruf(stapel, "generateblock", stapel["adresse"], [])
    gefunden = []
    for versionen in (False, True):
        hoehe = _ruf(stapel, "getblockcount") + 1
        with _miner(stapel, versionen) as miner:
            auftrag = _auftrag_auf_der_spitze(stapel, miner)
            share = miner.finde_share(auftrag,
                                      VERSIONSBITS if versionen else 0)
            antwort = miner.reiche_ein(share)
            assert antwort.get("result") is True, antwort
            _warte_auf_hoehe(stapel, hoehe)
        block, statistik = _pruefe_belohnung(stapel, hoehe)
        assert statistik["totalfee"] > 0
        gedreht = (block["version"] ^ int(auftrag[5], 16)) & 0xFFFFFFFF
        assert gedreht == (VERSIONSBITS if versionen else 0)
        gefunden.append(block)
    assert gefunden[0]["weight"] > BLOCKGEWICHT_VOLL
    assert min(len(b["tx"]) for b in gefunden) > 20


def test_ein_fund_zaehlt_auch_wenn_der_miner_sofort_weg_ist(stapel):
    """BEFUND VOM 31.12.2026: public-pool antwortete erst dem Miner und
    reichte den Block danach ein. Kam die Antwort nicht mehr durch, wurde
    der Block NIE eingereicht -- in zehn von zehn Faellen.

    In jedem zweiten Lauf steht vor dem Fund noch ein anderer Share im selben
    Paket: scheitert die Antwort auf den, darf der Fund dahinter nicht
    liegen bleiben."""
    for lauf in range(6):
        hoehe = _ruf(stapel, "getblockcount") + 1
        with _miner(stapel) as miner:
            auftrag = _auftrag_auf_der_spitze(stapel, miner)
            fund = miner.finde_share(auftrag)
            davor = [("ffffff", *fund[1:])] if lauf % 2 else []
            miner.reiche_ein_und_reisse_ab(*davor, fund)
        _warte_auf_hoehe(stapel, hoehe, was=f"Lauf {lauf}: der Fund")


def test_eine_spaete_meldung_wirft_keine_gueltige_arbeit_weg(stapel):
    """BEFUND VOM 31.12.2026: Core meldet einen neuen Block manchmal erst
    Sekunden spaeter -- hier, als seine Wallet hunderte eigene Transaktionen
    daraus zu verbuchen hatte. Bis dahin rechnete der Miner laengst auf dem
    neuen Block, und public-pool warf bei der Meldung seine Auftraege weg: ein
    Fund darauf war "Job not found".

    Direkt an der gebauten Datei gemessen, denn auf Bestellung kommt die
    Meldung nicht zu spaet."""
    lauf = stapel["node"](
        "const {BehaviorSubject} = require('rxjs');"
        "const {StratumV1JobsService: D} = "
        "require('./dist/services/stratum-v1-jobs.service.js');"
        "const vorlage = {version: 536870912, bits: '207fffff', height: 101,"
        " previousblockhash: 'aa'.repeat(32), coinbasevalue: 1, mintime: 1,"
        " transactions: []};"
        "const meldung = new BehaviorSubject({blocks: 99});"
        "const d = new D({newBlock$: meldung,"
        " getBlockTemplate: async () => ({...vorlage})});"
        "const pause = () => new Promise(r => setTimeout(r, 100));"
        "const da = () => d.getJobById('fund') ? 'da' : 'weg';"
        "(async () => {"
        " d.newMiningJob$.subscribe(() => {}); await pause();"
        " d.addJob({jobId: 'fund', creation: Date.now()});"
        # Dieselbe Arbeit, nur die Meldung kommt nach.
        " meldung.next({blocks: 100}); await pause(); const spaet = da();"
        # Und jetzt wirklich ein neuer Block.
        " vorlage.height = 102; vorlage.previousblockhash = 'bb'.repeat(32);"
        " meldung.next({blocks: 101}); await pause();"
        " console.log('ERGEBNIS', spaet, da()); process.exit(0); })();")
    assert "ERGEBNIS da weg" in lauf.stdout, lauf.stdout + lauf.stderr[-2000:]


def test_wer_sofort_wiederkommt_bekommt_sofort_arbeit(stapel):
    """BEFUND VOM 31.12.2026: verband sich der einzige Miner in derselben
    Sekunde neu, hielt public-pool die Arbeit fuer eine Wiederholung und
    schickte nichts -- 60 s lang."""
    # Mehrmals: nimmt der Dienst den Abschied des ersten zu spaet wahr, bekaeme
    # der zweite dessen Arbeit -- und der eine Lauf bewiese nichts.
    for _ in range(3):
        # Am Anfang einer Sekunde beginnen, damit beide Verbindungen
        # hineinpassen. Vorher eine Pause: der Vergleich soll nicht am Lauf
        # davor haengen.
        time.sleep(2 - time.time() % 1)
        with _miner(stapel) as erster:
            erster.warte_auf_auftrag(frist=5)
        time.sleep(0.05)
        with _miner(stapel) as zweiter:
            _auftrag_auf_der_spitze(stapel, zweiter, frist=5)


def test_nach_einem_neustart_von_bitcoind_kommt_die_arbeit_von_selbst(stapel):
    """BEFUND VOM 31.12.2026: ohne bitcoind stuerzte public-pool ab, und
    danach bekam ein Miner erst mit dem naechsten Block wieder Arbeit -- im
    Mittel zehn Minuten nach jedem Update."""
    stapel["anhalten"]()
    try:
        with _miner(stapel) as miner:
            time.sleep(3)
            assert stapel["laeuft"](), "der Dienst ist abgestuerzt"
            stapel["starten"]()
            # KEIN neuer Block: die Arbeit muss trotzdem kommen.
            _auftrag_auf_der_spitze(stapel, miner, frist=30)
    finally:
        if not _bitcoind_da(stapel):
            stapel["starten"]()


def test_ein_fund_waehrend_bitcoind_neu_startet_geht_nicht_verloren(stapel):
    """Ein Block, der nicht eingereicht werden kann, wird wieder versucht --
    ein Update von bitcoind dauert eine Minute, ein Block ist fuer immer."""
    hoehe = _ruf(stapel, "getblockcount") + 1
    with _miner(stapel) as miner:
        share = miner.finde_share(_auftrag_auf_der_spitze(stapel, miner))
        stapel["anhalten"]()
        try:
            miner.reiche_ein(share)
        finally:
            stapel["starten"]()
        _warte_auf_hoehe(stapel, hoehe)
    _pruefe_belohnung(stapel, hoehe)


def test_eingereicht_wird_bis_core_wirklich_geantwortet_hat(stapel):
    """Ein Neustart, ein voller Dienst, ein innerer Fehler: das alles geht
    vorbei, also wird wieder versucht. Endgueltig ist nur eine Antwort zum
    Block selbst -- oder dass Core ihn gar nicht lesen kann (-22)."""
    lauf = stapel["node"](
        "const {BitcoinRpcService: B} = "
        "require('./dist/services/bitcoin-rpc.service.js');"
        "const rpc = code => ({response: {data: {error: {code}}}});"
        "const warte = setTimeout; global.setTimeout = f => warte(f, 1);"
        "const probe = async (...antworten) => { const b = new B({}, {});"
        " let n = 0; b.callRpc = async () => { const a = antworten[n++];"
        " if (a && typeof a === 'object') throw a; return a; };"
        " await b.SUBMIT_BLOCK('00'); return n; };"
        "(async () => { const n = ["
        "await probe(new Error('timeout'), rpc(-28), rpc(-1), rpc(-32603),"
        " null), await probe('duplicate'), await probe('time-too-new'),"
        " await probe(rpc(-22))]; console.log('VERSUCHE', n.join(' '));"
        " process.exit(0); })();")
    assert "VERSUCHE 5 1 1 1" in lauf.stdout, lauf.stdout + lauf.stderr[-2000:]


def test_ohne_arbeit_bleibt_die_schwierigkeit_wie_sie_ist(stapel):
    """Wer noch keinen Auftrag hat, kann keine Shares liefern. public-pool
    hielt das fuer einen langsamen Miner und teilte die Schwierigkeit jede
    Minute durch sechs. Seit der Dienst auf bitcoind wartet, statt
    abzustuerzen, waere sie nach einem langen Abgleich bei null -- und eine
    Bitaxe haette ihn danach mit Shares ueberschuettet."""
    lauf = stapel["node"](
        "const {NEVER} = require('rxjs');"
        "const {StratumV1Client: C} = "
        "require('./dist/models/StratumV1Client.js');"
        "const c = Object.create(C.prototype); let gesendet = 0;"
        "Object.assign(c, {sessionDifficulty: 64,"
        " lastSentMiningJobTimestamp: null,"
        " statistics: {getSuggestedDifficulty: d => d / 8},"
        " socket: {write: () => { gesendet++; return true; }},"
        " stratumV1JobsService: {newMiningJob$: NEVER}});"
        "c.checkDifficulty(); console.log('OHNE', c.sessionDifficulty,"
        " gesendet); c.lastSentMiningJobTimestamp = 1; c.checkDifficulty();"
        "console.log('MIT', c.sessionDifficulty, gesendet); process.exit(0);")
    assert "OHNE 64 0" in lauf.stdout, lauf.stdout + lauf.stderr[-2000:]
    assert "MIT 8 1" in lauf.stdout, lauf.stdout


def test_als_gefunden_zaehlt_nur_was_core_angenommen_hat(stapel):
    """BEFUND VOM 31.12.2026: public-pool vermerkte jeden Fund, auch einen
    abgelehnten. Die Seite haette einen Block gefeiert, den es nicht gibt."""
    angenommen = _ruf(stapel, "getblockcount") + 1
    with _miner(stapel) as miner:
        miner.reiche_ein(miner.finde_share(
            _auftrag_auf_der_spitze(stapel, miner)))
        _warte_auf_hoehe(stapel, angenommen)
        auftrag = _auftrag_auf_der_spitze(stapel, miner)
        antwort = miner.reiche_ein(miner.finde_share(
            auftrag, zeitversatz=ZU_WEIT_VORAUS))
        assert antwort.get("result") is True, antwort
        _warte_auf_protokoll(stapel, "time-too-new")
        assert _ruf(stapel, "getblockcount") == angenommen
        stand = _warte_auf_anzeige(
            lambda s: angenommen in s["bloecke"])
    assert angenommen + 1 not in stand["bloecke"]


def test_shares_im_selben_augenblick_legen_den_dienst_nicht_lahm(stapel):
    """Der Fehler 181 von public-pool: lagen alle gemerkten Shares in
    derselben Millisekunde, rief sich die Rechnung endlos selbst auf und riss
    den Dienst mit. Hier direkt an der gebauten Datei gemessen -- ueber das
    Netz laesst sich dieselbe Millisekunde nicht zuverlaessig treffen."""
    lauf = stapel["node"](
        "const {StratumV1ClientStatistics: S} = "
        "require('./dist/models/StratumV1ClientStatistics.js');"
        "const s = new S({}), jetzt = new Date();"
        "s.submissionCache = Array.from({length: 6}, "
        "() => ({time: jetzt, difficulty: 0.0014}));"
        "console.log('Vorschlag', s.getSuggestedDifficulty(0.0014));")
    assert lauf.returncode == 0, lauf.stderr[-2000:]
    # null heisst: die Schwierigkeit bleibt, wie sie ist (checkDifficulty).
    assert lauf.stdout.strip() == "Vorschlag null"


def test_die_anzeige_stimmt_mit_dem_miner_ueberein(stapel):
    """BEFUND VOM 31.12.2026: die Seite zeigte fast anderthalbmal so viel
    wie der Miner selbst. Und ein Geraet, das ohne Abschied verschwand, zaehlte
    minutenlang weiter mit -- kam es zurueck, stand es doppelt in der Summe."""
    with _miner(stapel) as stumm:
        assert stumm.reiche_ein(stumm.finde_share(
            _auftrag_auf_der_spitze(stapel, stumm)))["result"] is True
        with _miner(stapel) as fluechtig:
            # Weg, bevor der Dienst das neue Geraet eingetragen hat.
            assert fluechtig.reiche_ein(fluechtig.finde_share(
                _auftrag_auf_der_spitze(stapel, fluechtig)))["result"] is True
        with _miner(stapel, schwierigkeit=LEICHTE_SCHWIERIGKEIT) as miner:
            selbst_gezaehlt = _mine(stapel, miner, MESSDAUER)
            _verstumme(stapel, stumm)
            stand = _warte_auf_anzeige(
                lambda s: s["hashrate"] and not s["ungemessen"])
    assert stand["geraete"] == 1
    # Aus rund 60 Shares geschaetzt: auf ein Drittel genau, nicht besser.
    assert 0.6 < stand["hashrate"] / selbst_gezaehlt < 1.6


# Ein Miner mit bekannter Leistung an der gebauten Rechnung, mit gestellter
# Uhr. Zufall mit festem Anfang, damit jeder Lauf dasselbe misst.
MESSUNG = """
let jetzt = 1.8e12, saat = 1;
const Echt = Date;
global.Date = class extends Echt {
  constructor(...a) { a.length ? super(...a) : super(jetzt); }
  static now() { return jetzt; } };
Object.defineProperty(globalThis, 'performance',
  {value: {now: () => jetzt - 1.7e12}, configurable: true});
const {StratumV1ClientStatistics: S} =
  require('./dist/models/StratumV1ClientStatistics.js');
const still = {insert: async () => {}, update: async () => {}};
const zufall = () => { saat = (saat * 48271) % 2147483647;
  return saat / 2147483647; };
const MINUTE = 60000, JE_MINUTE = 7.5;
const wahr = 2 ** 32 * JE_MINUTE / 60;      // Schwierigkeit 1
const mine = async (s, bis, tempo, abstand) => {
  for (;;) { const t = jetzt + abstand() * MINUTE / JE_MINUTE / tempo;
    if (t > bis) { jetzt = bis; return; }
    jetzt = t; await s.addShares({}, 1); } };
const wuerfel = () => -Math.log(zufall());
(async () => {
  // 1. Gleichmaessige Shares: die groesste Zahl der ersten zehn Minuten.
  let s = new S(still), anfang = jetzt, hoechstens = 0;
  while (jetzt < anfang + 10 * MINUTE) {
    await s.addShares({}, 1);
    hoechstens = Math.max(hoechstens, s.hashRate / wahr);
    jetzt += MINUTE / JE_MINUTE; }
  // 2. Zufaellige Shares, wie im Betrieb: nach zwei Stunden.
  const spaet = [];
  for (let i = 0; i < 300; i++) { s = new S(still);
    await mine(s, jetzt + 120 * MINUTE, 1, wuerfel);
    spaet.push(s.hashRate / wahr); }
  spaet.sort((a, b) => a - b);
  // 3. Viermal so schnell: nach einer Viertelstunde.
  const schneller = [];
  for (let i = 0; i < 100; i++) { s = new S(still);
    await mine(s, jetzt + 120 * MINUTE, 1, wuerfel);
    await mine(s, jetzt + 15 * MINUTE, 4, wuerfel);
    schneller.push(s.hashRate / wahr); }
  console.log(JSON.stringify({hoechstens,
    mittel: spaet.reduce((a, b) => a + b) / spaet.length,
    unten: spaet[15], oben: spaet[284],
    schneller: schneller.reduce((a, b) => a + b) / schneller.length}));
})();
"""


def test_die_leistung_ist_richtig_geschaetzt(stapel):
    """BEFUND VOM 31.12.2026: public-pool zaehlte den ersten Share mit, liess
    die Uhr aber erst bei ihm anlaufen -- nach zwei Shares das Doppelte. Und
    es mittelte nur ueber zehn bis zwanzig Minuten: eine Schwankung von einem
    Fuenftel, dauernd."""
    lauf = stapel["node"](MESSUNG)
    assert lauf.returncode == 0, lauf.stderr[-2000:]
    werte = json.loads(lauf.stdout)
    assert werte["hoechstens"] < 1.001, werte
    assert 0.99 < werte["mittel"] < 1.01, werte
    # 90 von 100 Mal nicht weiter weg als das.
    assert werte["unten"] > 0.88 and werte["oben"] < 1.12, werte
    # Eine andere Stufe am Miner wartet nicht, bis die Stunde herum ist.
    assert 3.6 < werte["schneller"] < 4.2, werte


# Eine Datenbank im Speicher, an den gebauten Dateien: zwei Geraete, von denen
# eines nur den halben Tag lief, eines, das vor einer Stunde ging, und eines
# von vor drei Tagen. Dazu Abschnitte von vor sechs und vor acht Tagen.
GERAETE = """
const {DataSource} = require('typeorm');
const {ClientEntity: C} = require('./dist/ORM/client/client.entity.js');
const {ClientStatisticsEntity: S} =
  require('./dist/ORM/client-statistics/client-statistics.entity.js');
const {ClientService} = require('./dist/ORM/client/client.service.js');
const {ClientStatisticsService} =
  require('./dist/ORM/client-statistics/client-statistics.service.js');
(async () => {
  const db = new DataSource({type: 'sqlite', database: ':memory:',
    synchronize: true, entities: [C, S]});
  await db.initialize();
  const geraete = new ClientService(db.getRepository(C));
  const zahlen = new ClientStatisticsService(db.getRepository(S));
  const MIN = 60000;
  // Nicht ueber den Wechsel zum naechsten Abschnitt hinweg messen.
  const rest = 10 * MIN - Date.now() % (10 * MIN);
  if (rest < 5000) await new Promise(r => setTimeout(r, rest));
  const jetzt = Date.now();
  const slot = Math.floor(jetzt / (10 * MIN)) * 10 * MIN;
  const da = async (userAgent, clientName, sessionId, hashRate) => {
    const fertig = geraete.insert({address: 'bc1x', clientName, sessionId,
      userAgent, startTime: new Date()});
    await geraete.insertClients(); await fertig;
    await geraete.heartbeat('bc1x', clientName, sessionId, hashRate,
      new Date()); };
  // Abschnitte mit einer Leistung, der juengste zuerst; 0 ist der laufende.
  const lief = async (clientName, sessionId, von, bis, leistung) => {
    for (let i = von; i <= bis; i++) await zahlen.insert({address: 'bc1x',
      clientName, sessionId, time: slot - i * 10 * MIN, acceptedCount: 1,
      shares: leistung * (i ? 600 : (jetzt - slot) / 1000) / 2 ** 32}); };
  // So fuehrt der Dienst den laufenden Abschnitt eines Geraets nach.
  const nachgefuehrt = async (clientName, sessionId, leistung) => {
    const zeile = {address: 'bc1x', clientName, sessionId, time: slot};
    await zahlen.insert({...zeile, acceptedCount: 1, shares: 0});
    await db.query("UPDATE client_statistics_entity SET updatedAt = " +
      "datetime('now', '-9 minutes') WHERE sessionId = ?", [sessionId]);
    await zahlen.update({...zeile, acceptedCount: 2,
      shares: leistung * (jetzt - slot) / 1000 / 2 ** 32}); };
  const weg = async (sessionId, minuten) => {
    await db.query("UPDATE client_statistics_entity SET updatedAt = " +
      "datetime('now', '-" + minuten + " minutes') WHERE sessionId = ?",
      [sessionId]);
    await geraete.delete(sessionId); };
  await da('Mac', 'mac', 'aaaaaaaa', 80e6);
  await nachgefuehrt('mac', 'aaaaaaaa', 80e6);
  await lief('mac', 'aaaaaaaa', 1, 71, 80e6);
  await da('Nerd', 'worker', 'bbbbbbbb', 3e5);
  await lief('worker', 'bbbbbbbb', 0, 144, 3e5);
  await da('Gast', 'gast', 'cccccccc', 5e6);
  await lief('gast', 'cccccccc', 6, 8, 5e6); await weg('cccccccc', 60);
  await da('Alt', 'alt', 'dddddddd', 5e6);
  await lief('alt', 'dddddddd', 432, 433, 5e6); await weg('dddddddd', 4320);
  await lief('alt', 'eeeeeeee', 864, 864, 7e6);
  await lief('alt', 'ffffffff', 1152, 1153, 9e6);
  const {affected} = await zahlen.deleteOldStatistics();
  console.log(JSON.stringify({jetzt: jetzt / 1000, geloescht: affected,
    info: {userAgents: await geraete.getUserAgents()},
    verlauf: await zahlen.getChartDataForSite()}));
  process.exit(0);
})();
"""


def test_die_geraeteliste_und_der_verlauf_stimmen(stapel):
    """Der Dienst kannte nur, wer gerade verbunden ist, und vergass alles nach
    einem Tag. Jetzt: der Schnitt ueber 24 Stunden mit den Pausen, wer heute
    schon da war, und sieben Tage Verlauf."""
    lauf = stapel["node"](GERAETE)
    assert lauf.returncode == 0, lauf.stderr[-2000:]
    roh = json.loads(lauf.stdout)
    # Nur was aelter ist als sieben Tage, ist weg.
    assert roh["geloescht"] == 2

    stand = mining.werte_aus(roh["info"])
    mac, nerd, gast = stand["arten"]
    assert [(a["name"], a["platz"], a["anzahl"]) for a in stand["arten"]] == [
        ("Mac", "mac", 1), ("Nerd", "", 1), ("Gast", "gast", 0)]
    assert stand["geraete"] == 2
    assert stand["hashrate"] == pytest.approx(80e6 + 3e5)
    # Der Schnitt beginnt mit einem ganzen Abschnitt: 24 Stunden und das, was
    # vom laufenden schon vergangen ist -- je nach Uhrzeit bis zu 10 Minuten.
    laufend = roh["jetzt"] % 600
    dauer = 144 * 600 + laufend
    assert mac["schnitt"] == pytest.approx(
        80e6 * (71 * 600 + laufend) / dauer, rel=0.001)
    assert nerd["schnitt"] == pytest.approx(3e5, rel=0.001)
    assert gast["schnitt"] == pytest.approx(5e6 * 3 * 600 / dauer, rel=0.001)
    assert abs(mac["zuletzt"] - roh["jetzt"]) < 30
    assert gast["zuletzt"] == pytest.approx(roh["jetzt"] - 3600, abs=30)

    verlauf = mining.werte_verlauf(roh["verlauf"], roh["jetzt"])
    werte = verlauf["werte"]
    # Kein angefangener Abschnitt am Ende: der saehe aus wie ein Einbruch.
    assert werte[-4:] == [80_300_000] * 4, werte[-10:]
    assert sum(w == 85_300_000 for w in werte) == 3      # mit dem Gast
    assert werte[0] == 7_000_000 and sum(w == 5_000_000 for w in werte) == 2
    assert 862 <= len(werte) <= 864


def test_der_verlauf_kommt_bis_zur_anwendung(stapel):
    """Durch den laufenden Dienst: ein Abschnitt von vor drei Tagen in seiner
    Datenbank steht im Verlauf, den die Anwendung liest."""
    ab = int(time.time()) // 600 * 600 - 3 * 86400
    datei = next(stapel["datenbank"].glob("*.sqlite"))
    with contextlib.closing(sqlite3.connect(datei, timeout=20)) as db:
        db.execute(
            "INSERT INTO client_statistics_entity (address, clientName, "
            "sessionId, time, shares, acceptedCount) VALUES (?,?,?,?,?,?)",
            ("bc1x", "alt", "00000000", ab * 1000, 600 * 5e6 / 2 ** 32, 1))
        db.commit()
    ende = time.time() + ANZEIGE_FRIST
    while True:
        verlauf = mining.lies_verlauf("127.0.0.1", time.time())
        if verlauf and verlauf["ab"] == ab:
            break
        assert time.time() < ende, f"der Abschnitt fehlt: {verlauf}"
        time.sleep(2)
    assert verlauf["werte"][0] == 5_000_000
    assert len(verlauf["werte"]) > 3 * 144 - 3


def test_nach_einem_neustart_steht_kein_geraet_doppelt_da(stapel):
    """Ein neuer Name fuer den Pool startet den Dienst neu. public-pool liess
    die Geraete von vorher angemeldet, und mit derselben Hardware daneben, die
    sich neu verband, standen drei Minuten lang doppelt so viele da."""
    with _miner(stapel) as miner:
        assert miner.reiche_ein(miner.finde_share(
            _auftrag_auf_der_spitze(stapel, miner)))["result"] is True
        vorher = _warte_auf_anzeige(lambda s: s["geraete"])
        stapel["neu_starten"]()
        _warte_auf_den_dienst(stapel)
    stand = _warte_auf_anzeige(lambda s: s["arten"])
    # Noch hat sich keiner wieder verbunden. In der Liste steht er trotzdem.
    assert (stand["geraete"], stand["hashrate"]) == (0, 0)
    gemeldet = [a["zuletzt"] for a in stand["arten"]]
    assert max(gemeldet) >= max(a["zuletzt"] for a in vorher["arten"])
    # Und die Shares gehen danach weiter ein.
    with _miner(stapel) as miner:
        assert miner.reiche_ein(miner.finde_share(
            _auftrag_auf_der_spitze(stapel, miner)))["result"] is True
