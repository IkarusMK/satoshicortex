"""Der ganze Weg eines Shares -- mit dem echten Pool und einem echten Core.

test_mining_core.py misst, dass Core seinen Socket oeffnet. Hier wird
gemessen, was danach kommt: der Pool aus images/pool, mit genau der pool.conf,
die die Anwendung schreibt, an einem echten Core auf regtest. Davor Miner, die
Stratum V2 sprechen wie ein NerdMiner (mining_hilfe.V2Miner), dahinter die
echte Anwendung, und gelesen wird, was sie der Seite gibt (GET /mining).

Gemessen wird, was im Betrieb zaehlt:
  * Ein gefundener Block steht in der Kette. Die GANZE Belohnung geht an die
    Adresse aus den Einstellungen -- oder an die, die im Miner steht --, und
    der Name des Pools steht Zeichen fuer Zeichen darin.
  * Die Seite zaehlt genau das, was der Miner abgegeben hat, und die Leistung
    ist die, mit der er wirklich gerechnet hat. Nicht die, die er von sich
    behauptet.
  * Nach einem fremden Block gibt es sofort neue Arbeit, und nach einem
    Neustart von Core kommt sie von selbst wieder.
  * Ohne Adresse nimmt der Pool keinen Miner an, mit falschem Schluessel
    spricht kein Miner mit ihm, und wer nur V1 kann, bekommt keine Arbeit.

Laeuft nur mit SATCORTEX_BITCOIND und einem von beiden:
  * SATCORTEX_POOL_ABBILD -- das gebaute Abbild. So macht es die CI
    (check.yml). Braucht Docker; der Container laeuft im Netz des Rechners.
  * SATCORTEX_POOL_PROGRAMM -- ein pool_sv2, das auf diesem Rechner laeuft.
    Fuer den Mac ohne Docker und fuer die Gegenprobe gegen ein pool_sv2 ohne
    unsere Patches.
Die beiden Ports sucht sich jeder Lauf selbst. So koennen mehrere zugleich
laufen, und ein Dienst, der hier schon auf 3333 sitzt, stoert nicht.
"""
import contextlib
import functools
import json
import os
import shutil
import socket
import subprocess
import threading
import time

import pytest
from fastapi.testclient import TestClient

from mining_hilfe import (FalscherPool, V2Miner, V2MinerErweitert,
                          fuelle_mempool)
from regtest_kette import nur_mit_core
from satcortex import api, mining, netz, nodeconfig, services, settings
from test_mining_core import kurzer_ordner, laufender_knoten
from test_onion_umzug import ZUGANG, Nutzung

ABBILD = os.environ.get("SATCORTEX_POOL_ABBILD", "")
PROGRAMM = os.environ.get("SATCORTEX_POOL_PROGRAMM", "")
DOCKER = shutil.which("docker") or ""

pytestmark = [
    nur_mit_core,
    pytest.mark.skipif(not ((ABBILD and DOCKER) or PROGRAMM),
                       reason="weder SATCORTEX_POOL_ABBILD mit docker noch "
                              "SATCORTEX_POOL_PROGRAMM"),
]

# Mit allem, was an einem Namen heikel sein koennte (mining.pruefe_poolname).
POOLNAME = "Sam's Pool & Co. +1 (Test)/2_a-b"
# Was ein Testminer von sich behauptet, damit er in Python rund alle halbe
# Sekunde einen Share findet. Auf regtest ist jeder Share auch ein Block.
LANGSAM = 20e3
START_FRIST = 60
# Die Anwendung sieht alle zehn Sekunden beim Pool nach, und der frischt
# seine Auskunft alle fuenf auf.
ANZEIGE_FRIST = 40
BLOCKGEWICHT_VOLL = 3_900_000


def _freie_ports(anzahl):
    with contextlib.ExitStack() as offen:
        buchsen = [offen.enter_context(socket.socket()) for _ in range(anzahl)]
        for buchse in buchsen:
            buchse.bind(("127.0.0.1", 0))
        return [buchse.getsockname()[1] for buchse in buchsen]


MINER_PORT, AUSKUNFT_PORT = _freie_ports(2)


def _offen(port):
    with contextlib.suppress(OSError), socket.create_connection(
            ("127.0.0.1", port), timeout=1):
        return True
    return False


class Dienst:
    """Der Pool: starten, anhalten, und was er dazu sagt."""

    def __init__(self, fast):
        self.fast = fast
        self.name = f"satcortex-pool-test-{os.getpid()}"
        self.conf = fast / "config" / "pool.conf"
        self.protokoll = fast / "pool.log"
        self.prozess = None

    def _docker(self, *argumente, pruefen=True):
        return subprocess.run([DOCKER, *argumente], capture_output=True,
                              text=True, check=pruefen, timeout=120)

    def starte(self, conf, fuer_miner=True):
        """Mit der Datei der Anwendung -- nur das Netz heisst regtest, die
        Ports sind freie, und ohne Container liegt der Ordner woanders."""
        for von, nach in (
                ('network = "mainnet"', 'network = "regtest"'),
                (f'"0.0.0.0:{mining.STRATUM_PORT}"', f'"0.0.0.0:{MINER_PORT}"'),
                (f'"0.0.0.0:{mining.API_PORT}"', f'"0.0.0.0:{AUSKUNFT_PORT}"')):
            assert conf.count(von) == 1, von
            conf = conf.replace(von, nach)
        if not ABBILD:
            conf = conf.replace(mining.KNOTEN_ORDNER,
                                str(self.fast / "bitcoind"))
        # Im Container liest sie der Waechter aus images/common.
        self.conf.parent.mkdir(exist_ok=True)
        self.conf.write_text(conf)
        (self.fast / "config" / "pool.ready").touch()
        if ABBILD:
            self._docker(
                "run", "-d", "--name", self.name, "--network", "host",
                "--user", f"{os.getuid()}:{os.getgid()}",
                # Wie in der Compose-Datei: schreibgeschuetzt, ohne Rechte.
                # Absichtlich OHNE Neustart-Regel: stuerzt der Dienst ab, soll
                # der Test das sehen.
                "--read-only", "--tmpfs", "/tmp", "--cap-drop", "ALL",
                "--security-opt", "no-new-privileges:true",
                "-e", "CONFIG_DIR=/fast/config",
                "-v", f"{self.fast}:/fast", ABBILD)
        else:
            with self.protokoll.open("a") as ziel:
                self.prozess = subprocess.Popen(
                    [PROGRAMM, "-c", str(self.conf)], stdout=ziel,
                    stderr=subprocess.STDOUT)
        frist = time.time() + START_FRIST
        ports = [AUSKUNFT_PORT] + [MINER_PORT] * fuer_miner
        while not all(_offen(port) for port in ports):
            if time.time() > frist or not self.laeuft():
                pytest.fail("der Pool kam nicht hoch:\n" + self.sagt()[-3000:])
            time.sleep(0.2)

    def laeuft(self):
        if ABBILD:
            return self._docker("inspect", "-f", "{{.State.Status}}",
                                self.name, pruefen=False
                                ).stdout.strip() == "running"
        return self.prozess is not None and self.prozess.poll() is None

    def sagt(self):
        if ABBILD:
            lauf = self._docker("logs", self.name, pruefen=False)
            return lauf.stdout + lauf.stderr
        return self.protokoll.read_text(errors="replace")

    def halte_an(self):
        if ABBILD:
            self._docker("rm", "-f", self.name, pruefen=False)
        elif self.prozess:
            self.prozess.terminate()
            try:
                self.prozess.wait(timeout=20)
            except subprocess.TimeoutExpired:
                self.prozess.kill()
        self.prozess = None


class Stapel:
    """Core, der Pool und die Anwendung, zusammen."""

    def __init__(self, knoten, dienst, seite, config):
        self.knoten, self.dienst = knoten, dienst
        self.seite, self.config = seite, config
        self.frage = knoten["frage"]

    @property
    def conf(self):
        return (self.config / "pool.conf").read_text()

    def mining(self):
        antwort = self.seite.get("/api/mining")
        assert antwort.status_code == 200, antwort.text
        return antwort.json()

    def warte(self, passt, frist=ANZEIGE_FRIST):
        """Bis die Seite zeigt, was sie zeigen soll."""
        bis = time.time() + frist
        while True:
            d = self.mining()
            if passt(d):
                return d
            if time.time() > bis:
                pytest.fail("die Seite zeigt es nicht: " + json.dumps(d)
                            + "\n" + self.dienst.sagt()[-2000:])
            time.sleep(1)

    @contextlib.contextmanager
    def miner(self, kennung, leistung=LANGSAM, art=V2Miner):
        with art("127.0.0.1", MINER_PORT, self.mining()["schluessel"]) as m:
            m.melde_an(kennung, leistung)
            m.warte_auf_arbeit(self.frage("getbestblockhash"))
            yield m

    def warte_auf_hoehe(self, hoehe, frist=20):
        bis = time.time() + frist
        while self.frage("getblockcount") < hoehe:
            if time.time() > bis:
                pytest.fail(f"Block {hoehe} steht nicht in der Kette:\n"
                            + self.dienst.sagt()[-2000:])
            time.sleep(0.1)
        return self.frage("getblock", self.frage("getblockhash", hoehe), 2)

    def fund(self, miner):
        """Einen Block finden und einreichen; gibt ihn zurueck, wie er in der
        Kette steht."""
        hoehe = self.frage("getblockcount") + 1
        miner.reiche_ein(miner.finde())
        return self.warte_auf_hoehe(hoehe)


def _geraet(d, name):
    return next((g for g in d["geraete"] if g["name"] == name), None)


def _belohnung(block):
    """Was die Coinbase ausschuettet: {Adresse: BTC}."""
    return {a["scriptPubKey"]["address"]: a["value"]
            for a in block["tx"][0]["vout"] if a["value"]}


@pytest.fixture(scope="module")
def stapel():
    with pytest.MonkeyPatch.context() as m, kurzer_ordner() as w:
        from satcortex import dyndns, onion
        m.setattr(shutil, "disk_usage", lambda _p: Nutzung(
            8000 * 1024 ** 3, 1, 4000 * 1024 ** 3))
        m.setattr(dyndns, "loese_auf", lambda namen: list(namen))
        m.setattr(onion, "abwarten",
                  lambda _p, namen, _f, **_k: {n: None for n in namen})
        m.setattr(netz, "adresse", lambda _p, _d: "127.0.0.1")
        m.setattr(mining, "lies_stand", functools.partial(
            mining.lies_stand, port=AUSKUNFT_PORT))
        for name in ("bulk", "fast", "app"):
            (w / name).mkdir()
        # Die Anwendung schreibt fuer das Mainnet: dort liegen Socket und
        # Fundstuecke direkt im Ordner von bitcoind. Auf regtest liegen sie
        # eine Ebene tiefer.
        daten = w / "fast" / "bitcoind"
        daten.mkdir()
        for name in (nodeconfig.MINING_SOCKET, "solutions"):
            (daten / name).symlink_to(os.path.join("regtest", name))
        config = w / "app"
        zugang = nodeconfig.hole_oder_erzeuge_zugang(
            services.Konfigurationsablage(str(config)))
        with laufender_knoten(daten, app=zugang) as knoten:
            app = api.baue_app(settings.Einstellungen(
                bulk=str(w / "bulk"), fast=str(w / "fast"),
                config_dir=str(config), mining_port="3335",
                bitcoind_host="127.0.0.1", bitcoind_rpc_port=knoten["port"]))
            seite = TestClient(app)
            dienst = Dienst(w / "fast")
            try:
                assert seite.post("/api/konto/anlegen",
                                  json=ZUGANG).status_code == 200
                antwort = seite.post("/api/einrichtung/abschliessen", json={
                    "speichergrenze_mb": 2500, "upload_gb_pro_monat": 300,
                    "verbindungen": 80, "tor_aktiv": True,
                    "externe_adresse": "203.0.113.9",
                    "sichtbarkeit": "hybrid"})
                assert antwort.status_code == 200, antwort.text
                for pfad, daten in (
                        ("adresse", {"adresse": knoten["adresse"]}),
                        ("name", {"name": POOLNAME})):
                    antwort = seite.post(f"/api/mining/{pfad}", json=daten)
                    assert antwort.status_code == 200, antwort.text
                assert seite.post("/api/mining",
                                  json={"an": True}).status_code == 200
                s = Stapel(knoten, dienst, seite, config)
                dienst.starte(s.conf)
                yield s
            finally:
                # Erst ausschalten: dann endet auch der Dauerlaeufer.
                seite.post("/api/mining", json={"an": False})
                app.state.hintergrund_stoppen()
                dienst.halte_an()


def test_ein_miner_findet_hier_einen_block_und_du_bekommst_alles(stapel):
    """Im Miner steht nur sein Name. Die Belohnung geht an die Adresse aus
    den Einstellungen -- ganz, ohne Gebuehr fuer irgendwen."""
    with stapel.miner("NerdMiner") as m:
        block = stapel.fund(m)
        # Wer ihn gefunden hat, sieht die Anwendung am Zaehler des Geraets --
        # dafuer muss es noch da sein, wenn sie das naechste Mal nachsieht.
        d = stapel.warte(lambda d: any(
            f["hash"] == block["hash"] and f["stand"] == "angenommen"
            and f["geraet"] for f in d["funde"]))
    assert _belohnung(block) == {stapel.knoten["adresse"]: 50}
    zeichen = bytes.fromhex(block["tx"][0]["vin"][0]["coinbase"])
    assert POOLNAME.encode() in zeichen
    fund = next(f for f in d["funde"] if f["hash"] == block["hash"])
    assert (fund["hoehe"], fund["geraet"]) == (block["height"], "NerdMiner")
    assert fund["belohnung_sat"] == 50 * 10 ** 8


def test_eine_adresse_im_miner_geht_vor(stapel):
    """Wer ein Geraet fuer jemand anderen laufen laesst, traegt dort dessen
    Adresse ein."""
    andere = stapel.frage("getnewaddress", "", "bech32")
    with stapel.miner(f"{andere}.Kinderzimmer") as m:
        block = stapel.fund(m)
        d = stapel.warte(lambda d: _geraet(d, "Kinderzimmer"))
    assert _belohnung(block) == {andere: 50}
    assert _geraet(d, "Kinderzimmer")["adressen"] == [
        {"adresse": andere, "gilt": True}]


def test_eine_vertippte_adresse_bringt_niemanden_um_den_fund(stapel):
    """Der Pool haelt sie fuer einen Namen und nimmt den Miner an. Der Fund
    geht dann an die Adresse aus den Einstellungen, und die Seite sagt, dass
    im Miner etwas nicht stimmt."""
    vertippt = stapel.knoten["adresse"][:-1]
    with stapel.miner(f"{vertippt}.Vertippt") as m:
        block = stapel.fund(m)
        d = stapel.warte(lambda d: (_geraet(d, "Vertippt") or {}).get(
            "adressen"))
    assert _belohnung(block) == {stapel.knoten["adresse"]: 50}
    assert _geraet(d, "Vertippt")["adressen"] == [
        {"adresse": vertippt, "gilt": False}]


def test_ein_miner_wie_auf_dem_mac_zaehlt_genauso(stapel):
    """SatoshiMiner oeffnet einen erweiterten Kanal und baut die Coinbase
    selbst zusammen; ein NerdMiner bekommt fertige Blockkoepfe."""
    with stapel.miner("Mac", art=V2MinerErweitert) as m:
        for _ in range(3):
            block = stapel.fund(m)
            assert _belohnung(block) == {stapel.knoten["adresse"]: 50}
            m.warte_auf_arbeit(block["hash"])
        d = stapel.warte(
            lambda d: (_geraet(d, "Mac") or {}).get("angenommen") == 3)
    assert m.abgelehnt == []
    assert _geraet(d, "Mac")["abgelehnt"] == 0


def test_die_seite_zaehlt_was_die_miner_gerechnet_haben(stapel):
    """Zwei Geraete, drei zu eins. Auf der Seite stehen dieselben Shares, die
    die Miner gezaehlt haben, und die Leistung, mit der sie rechnen -- nicht
    die, die sie von sich behaupten."""
    dauer, tempo = 45, {"Gross": 180e3, "Klein": 60e3}
    miner = {}

    def arbeite(name):
        # Beide behaupten dasselbe, und zwar weit unter dem, was sie leisten.
        with stapel.miner(name, leistung=4e3) as m:
            miner[name] = m
            m.mine(dauer, tempo[name])
            m.hoere_zu(ANZEIGE_FRIST / 2)

    laeufe = [threading.Thread(target=arbeite, args=(n,)) for n in tempo]
    for lauf in laeufe:
        lauf.start()
    time.sleep(dauer)
    d = stapel.warte(lambda d: all(
        (g := _geraet(d, n)) and g["angenommen"] == miner[n].angenommen > 0
        for n in tempo))
    for lauf in laeufe:
        lauf.join()
    for name, m in miner.items():
        g = _geraet(d, name)
        assert m.angenommen + len(m.abgelehnt) == m.folge, name
        assert g["abgelehnt"] == len(m.abgelehnt), name
        echt = m.versuche / dauer
        assert echt == pytest.approx(tempo[name], rel=0.1), name
        gemessen = m.arbeit * 2 ** 32 / dauer
        # Shares sind Zufall: bei n Stueck schwankt die Summe um 1/Wurzel(n).
        spiel = 4 / m.folge ** 0.5
        assert gemessen == pytest.approx(echt, rel=spiel), name
        # Und die Seite rechnet daraus dasselbe. Sie misst ab dem ersten
        # Durchgang, der das Geraet sieht, darum mit etwas Luft.
        assert g["jetzt"] == pytest.approx(echt, rel=0.6), (name, g)


def test_volle_bloecke(stapel):
    """Ein leerer Block beweist wenig: mit Transaktionen kommen Gebuehren,
    die Merkle-Wurzel und die Witness-Verpflichtung dazu."""
    fuelle_mempool(stapel.frage, stapel.knoten["adresse"])
    with stapel.miner("NerdMiner") as m:
        # Der Auftrag muss die Transaktionen schon enthalten.
        m.hoere_zu(mining.ARBEIT_ABSTAND_SEKUNDEN + 3)
        block = stapel.fund(m)
    assert block["weight"] > BLOCKGEWICHT_VOLL
    (adresse, betrag), = _belohnung(block).items()
    gebuehren = stapel.frage("getblockstats", block["height"],
                             ["totalfee", "subsidy"])
    assert adresse == stapel.knoten["adresse"]
    assert round(betrag * 10 ** 8) == sum(gebuehren.values())
    assert gebuehren["totalfee"] > 0


def test_nach_einem_fremden_block_gibt_es_sofort_neue_arbeit(stapel):
    """Sonst rechnet der Miner an einem Block, den es nicht mehr zu finden
    gibt."""
    with stapel.miner("NerdMiner") as m:
        kopf, = stapel.frage("generatetoaddress", 1, stapel.knoten["adresse"])
        assert m.warte_auf_arbeit(kopf, frist=5) < 2


def test_ein_fund_zaehlt_auch_wenn_der_miner_sofort_weg_ist(stapel):
    with stapel.miner("NerdMiner") as m:
        hoehe = stapel.frage("getblockcount") + 1
        m.reiche_ein(m.finde())
    stapel.warte_auf_hoehe(hoehe)


def test_derselbe_share_zaehlt_nur_einmal(stapel):
    """Und der Grund heisst beim Pool so, wie die Seite ihn kennt."""
    with stapel.miner("Doppelt") as m:
        fund = m.finde()
        # Zweimal hintereinander, bevor der erste einen neuen Block bringt.
        m.reiche_ein(fund)
        m.reiche_ein(fund)
        m.hoere_zu(3)
        assert m.angenommen == 1 and len(m.abgelehnt) == 1
        d = stapel.warte(lambda d: (g := _geraet(d, "Doppelt"))
                         and g["abgelehnt"] == 1)
    grund, = _geraet(d, "Doppelt")["gruende"]
    assert grund == m.abgelehnt[0]
    assert grund in ("duplicate-share", "stale-share", "invalid-job-id")


def test_der_miner_spricht_nur_mit_diesem_pool(stapel):
    """Dafuer steht der Schluessel im Miner. Ein fremder Pool, der sich
    dazwischenschiebt, kann sich damit nicht ausweisen."""
    from satcortex import miningschluessel
    fremd = miningschluessel._aus_geheimnissen(4711, 4712).oeffentlich
    with pytest.raises(FalscherPool):
        V2Miner("127.0.0.1", MINER_PORT, fremd)


def test_wer_nur_v1_kann_bekommt_keine_arbeit(stapel):
    with socket.create_connection(("127.0.0.1", MINER_PORT),
                                  timeout=5) as s:
        s.sendall(b'{"id":1,"method":"mining.subscribe","params":[]}\n')
        try:
            antwort = s.recv(4096)
        except (TimeoutError, ConnectionResetError):
            antwort = b""
    assert b"mining" not in antwort and b"result" not in antwort
    assert stapel.dienst.laeuft()


def test_nach_einem_neustart_von_core_kommt_die_arbeit_von_selbst(stapel):
    """Ein Update von bitcoind darf niemanden zwingen, den Pool oder die
    Miner anzufassen."""
    stapel.knoten["anhalten"]()
    stapel.warte(lambda d: d["zustand"] != "bereit")
    stapel.knoten["starten"]()
    stapel.warte(lambda d: d["zustand"] == "bereit", frist=60)
    with stapel.miner("NerdMiner") as m:
        stapel.fund(m)


def test_ein_fund_geht_nicht_verloren_wenn_core_dabei_abstuerzt(stapel):
    """Der teuerste Augenblick ueberhaupt: der Miner hat einen Block, und Core
    stirbt, bevor es ihn annehmen kann. Das unveraenderte pool_sv2 legt ihn
    erst ab, wenn Core ihn genommen hat -- dann ist er weg, obwohl der Miner
    ein "angenommen" bekommen hat (gemessen am 01.01.2027).

    Core steht hier erst still und stirbt dann. So ist sicher, dass es den
    Block nicht mehr gesehen hat. Und die Bloecke davor liegen auf der Platte:
    auf regtest gibt es niemanden, der sie nach dem Absturz wiederbraechte."""
    stapel.frage("gettxoutsetinfo")
    hoehe = stapel.frage("getblockcount") + 1
    funde = stapel.knoten["ordner"] / "regtest" / "solutions"
    vorher = set(funde.glob("*.dat"))
    with stapel.miner("Pechvogel") as m:
        fund = m.finde()
        stapel.knoten["erstarren"]()
        try:
            m.reiche_ein(fund)
            m.hoere_zu(3)
        finally:
            stapel.knoten["abschiessen"]()
    assert m.angenommen == 1
    stapel.knoten["starten"]()
    block = stapel.warte_auf_hoehe(hoehe, frist=ANZEIGE_FRIST)
    assert {p.stem for p in set(funde.glob("*.dat")) - vorher} == {
        block["hash"]}
    assert _belohnung(block).keys() == {stapel.knoten["adresse"]}
    d = stapel.warte(lambda d: any(f["hash"] == block["hash"]
                                   for f in d["funde"]), frist=60)
    fund, = (f for f in d["funde"] if f["hash"] == block["hash"])
    assert fund["stand"] == "angenommen"
    stapel.warte(lambda d: d["zustand"] == "bereit", frist=60)


def test_nach_einem_neustart_des_pools_bleibt_alles_gezaehlt(stapel):
    """Der Pool faengt bei jedem Start bei null an. Die Seite nicht."""
    davor = stapel.mining()["pool"]["angenommen"]
    with stapel.miner("NerdMiner") as m:
        stapel.fund(m)
        vorher = stapel.warte(
            lambda d: d["pool"]["angenommen"] == davor + 1)["pool"]
    stapel.dienst.halte_an()
    stapel.dienst.starte(stapel.conf)
    with stapel.miner("NerdMiner") as m:
        stapel.fund(m)
        d = stapel.warte(
            lambda d: d["pool"]["angenommen"] == vorher["angenommen"] + 1)
    assert sum(g["name"] == "NerdMiner" for g in d["geraete"]) == 1


def test_ohne_adresse_nimmt_der_pool_keinen_miner_an(stapel):
    """Lieber kein Miner als einer, dessen Fund niemandem gehoert. Der Pool
    macht den Anschluss fuer Miner dann gar nicht erst auf; Auskunft gibt er,
    und die Seite sagt, was fehlt."""
    ohne = "\n".join(z for z in stapel.conf.split("\n")
                     if not z.startswith("coinbase_reward_script"))
    assert ohne != stapel.conf
    stapel.dienst.halte_an()
    try:
        stapel.dienst.starte(ohne, fuer_miner=False)
        time.sleep(3)
        assert stapel.dienst.laeuft()
        assert not _offen(MINER_PORT)
    finally:
        stapel.dienst.halte_an()
        stapel.dienst.starte(stapel.conf)
