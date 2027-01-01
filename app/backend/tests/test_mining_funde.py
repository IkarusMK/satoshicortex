"""Gefundene Bloecke: keiner geht verloren.

Der teuerste Fehler, den diese Anwendung machen kann. Gespielt wird hier mit
einem nachgebauten Core, der antwortet wie der echte; der Ablauf mit dem
echten Pool und dem echten Core steht in test_mining_stapel.py.
"""
import hashlib
import struct

import pytest

from mining_hilfe import coinbase, varint
from satcortex import miningfunde, rpc, store
from satcortex.miningfunde import Fundbuch

START = 1_798_804_800
LOHN = 312_512_345


def block(nummer=1, wert=LOHN, segwit=False):
    tx = coinbase(900_000 + nummer, wert, b"\x00\x14" + b"\x07" * 20)
    if segwit:
        tx = tx[:4] + b"\x00\x01" + tx[4:-4] + b"\x01\x20" + b"\0" * 32 + tx[-4:]
    return struct.pack("<I", nummer) * 20 + varint(1) + tx


def hash_von(daten):
    return hashlib.sha256(
        hashlib.sha256(daten[:80]).digest()).digest()[::-1].hex()


class Core:
    """Kennt Bloecke, nimmt welche an -- oder ist gerade nicht da."""

    def __init__(self, antwort=None):
        self.da, self.antwort = True, antwort
        self.koepfe, self.eingereicht = {}, []

    def ruf(self, methode, *params, **_kw):
        if not self.da:
            raise rpc.NichtErreichbar("weg")
        if methode == "getblockheader":
            if params[0] not in self.koepfe:
                raise rpc.RpcFehler("Block not found", -5)
            return self.koepfe[params[0]]
        assert methode == "submitblock"
        daten = bytes.fromhex(params[0])
        self.eingereicht.append(hash_von(daten))
        if self.antwort is None:
            self.koepfe[hash_von(daten)] = {"height": 900_001,
                                            "confirmations": 1}
        return self.antwort


@pytest.fixture
def ablage(tmp_path):
    a = store.oeffne(str(tmp_path / "auswertung.db"))
    yield a
    a.schliesse()


@pytest.fixture
def ordner(tmp_path):
    (tmp_path / "solutions").mkdir()
    return tmp_path


def lege_ab(ordner, daten, name=None):
    (ordner / "solutions" / f"{name or hash_von(daten)}.dat").write_bytes(daten)
    return hash_von(daten)


def test_ein_block_den_core_nicht_kennt_wird_eingereicht(ablage, ordner):
    h, core = lege_ab(ordner, block()), Core()
    buch = Fundbuch(ablage, str(ordner))
    buch.merke_finder([{"name": "NerdMiner", "anzahl": 1}])
    buch.sieh_nach(core, START)
    assert core.eingereicht == [h]
    fund = ablage.mining_funde()[0]
    assert fund == {"hash": h, "zeit": START, "stand": "angenommen",
                    "grund": "", "hoehe": 900_001, "geraet": "NerdMiner",
                    "belohnung_sat": LOHN, "bestaetigungen": 1,
                    "endgueltig": False}


def test_ist_core_weg_wird_es_weiter_versucht(ablage, ordner):
    """Der Fall, in dem der Pool allein den Block verliert: Core startet
    genau im Augenblick des Fundes neu."""
    h, core = lege_ab(ordner, block()), Core()
    core.da = False
    buch = Fundbuch(ablage, str(ordner))
    for i in range(5):
        buch.sieh_nach(core, START + 10 * i)
    assert core.eingereicht == []
    core.da = True
    buch.sieh_nach(core, START + 60)
    buch.sieh_nach(core, START + 70)
    assert core.eingereicht == [h]
    assert ablage.mining_funde()[0]["stand"] == "angenommen"


def test_waehrend_core_hochfaehrt_gilt_eine_absage_nicht(ablage, ordner):
    """-28 heisst: ich lade noch. Das ist keine Antwort auf den Block."""
    h, core = lege_ab(ordner, block()), Core()
    echt = core.ruf

    def laedt(methode, *params, **kw):
        raise rpc.RpcFehler("Loading block index", -28)

    core.ruf = laedt
    buch = Fundbuch(ablage, str(ordner))
    buch.sieh_nach(core, START)
    assert ablage.mining_funde() == []
    core.ruf = echt
    buch.sieh_nach(core, START + 10)
    assert core.eingereicht == [h]


def test_was_core_schon_hat_wird_nicht_noch_einmal_geschickt(ablage, ordner):
    h, core = lege_ab(ordner, block()), Core()
    core.koepfe[h] = {"height": 900_001, "confirmations": 3}
    Fundbuch(ablage, str(ordner)).sieh_nach(core, START)
    assert core.eingereicht == []
    assert ablage.mining_funde()[0]["bestaetigungen"] == 3
    assert ablage.mining_funde()[0]["belohnung_sat"] == LOHN


def test_ein_abgelehnter_block_steht_mit_grund_da(ablage, ordner):
    lege_ab(ordner, block())
    core = Core("bad-cb-amount")
    buch = Fundbuch(ablage, str(ordner))
    buch.sieh_nach(core, START)
    buch.sieh_nach(core, START + 10)
    assert len(core.eingereicht) == 1          # das aendert sich nicht mehr
    fund = ablage.mining_funde()[0]
    assert (fund["stand"], fund["grund"]) == ("abgelehnt", "bad-cb-amount")


@pytest.mark.parametrize("absage", ["prev-blk-not-found", "time-too-new"])
def test_eine_absage_auf_zeit_ist_nicht_das_letzte_wort(ablage, ordner,
                                                        absage):
    """Nach einem Absturz fehlen Core auch die letzten Bloecke davor: es kennt
    den Vorgaenger des Funds erst wieder, wenn es ihn neu geladen hat. Und wer
    seine Uhr stellt, bekommt den Block danach auch los. Beide Antworten sind
    am echten Core gemessen (01.01.2027, test_mining_core.py)."""
    h, core = lege_ab(ordner, block()), Core(absage)
    buch = Fundbuch(ablage, str(ordner))
    buch.sieh_nach(core, START)
    fund = ablage.mining_funde()[0]
    assert (fund["stand"], fund["endgueltig"]) == ("offen", False)
    core.antwort = None
    buch.sieh_nach(core, START + 10)
    assert core.eingereicht == [h, h]
    fund = ablage.mining_funde()[0]
    assert (fund["stand"], fund["grund"]) == ("angenommen", "")


def test_warten_fuellt_das_protokoll_nicht(ablage, ordner, caplog):
    """Bis Core wieder auf Stand ist, koennen Stunden vergehen, und
    nachgesehen wird alle zehn Sekunden."""
    lege_ab(ordner, block())
    buch = Fundbuch(ablage, str(ordner))
    for i in range(20):
        buch.sieh_nach(Core("prev-blk-not-found"), START + 10 * i)
    assert 1 <= len(caplog.records) <= 2


def test_ein_fund_wird_verfolgt_bis_er_ausgegeben_werden_kann(ablage, ordner):
    h, core = lege_ab(ordner, block()), Core()
    buch = Fundbuch(ablage, str(ordner))
    buch.sieh_nach(core, START)
    (ordner / "solutions" / f"{h}.dat").unlink()       # aufgeraeumt
    for tief, stand in ((-1, "verwaist"), (100, "angenommen"), (101, "reif")):
        core.koepfe[h]["confirmations"] = tief
        buch.sieh_nach(core, START + 1000)
        assert ablage.mining_funde()[0]["stand"] == stand
    assert ablage.mining_funde()[0]["zeit"] == START
    core.koepfe.clear()
    buch.sieh_nach(core, START + 2000)                 # fragt nicht mehr
    assert ablage.mining_funde()[0]["stand"] == "reif"


@pytest.mark.parametrize("rumpf,name", [
    (block()[:60], "a" * 64),             # noch nicht fertig geschrieben
    (block(), "b" * 64),                  # heisst anders, als er ist
    (b"", "c" * 64)])
def test_eine_unfertige_datei_wird_nicht_eingereicht(ablage, ordner, rumpf,
                                                     name):
    lege_ab(ordner, rumpf, name)
    core = Core()
    Fundbuch(ablage, str(ordner)).sieh_nach(core, START)
    assert core.eingereicht == [] and ablage.mining_funde() == []


def test_fremde_dateien_und_ein_fehlender_ordner_stoeren_nicht(ablage,
                                                               tmp_path):
    buch = Fundbuch(ablage, str(tmp_path))
    buch.sieh_nach(Core(), START)
    (tmp_path / "solutions").mkdir()
    (tmp_path / "solutions" / "x.dat.tmp").write_bytes(block())
    buch.sieh_nach(Core(), START)
    assert ablage.mining_funde() == []


def test_zwei_funde_zugleich(ablage, ordner):
    hashes = {lege_ab(ordner, block(i)) for i in (1, 2)}
    core, buch = Core(), Fundbuch(ablage, str(ordner))
    buch.merke_finder([{"name": "Mac", "anzahl": 2}])
    buch.sieh_nach(core, START)
    assert set(core.eingereicht) == hashes
    assert [f["geraet"] for f in ablage.mining_funde()] == ["Mac", "Mac"]


def test_der_finder_wird_nachgetragen_aber_nicht_erfunden(ablage, ordner):
    lege_ab(ordner, block())
    core, buch = Core(), Fundbuch(ablage, str(ordner))
    buch.sieh_nach(core, START)
    assert ablage.mining_funde()[0]["geraet"] == ""
    buch.merke_finder([{"name": "Mac", "anzahl": 1}])
    buch.sieh_nach(core, START + 10)
    assert ablage.mining_funde()[0]["geraet"] == "Mac"


@pytest.mark.parametrize("daten,erwartet", [
    (block(), LOHN), (block(segwit=True), LOHN), (block(wert=0), 0),
    (b"", None), (block()[:100], None), (b"\0" * 300, None)])
def test_die_belohnung_kommt_aus_dem_block(daten, erwartet):
    assert miningfunde.belohnung_sat(daten) == erwartet
