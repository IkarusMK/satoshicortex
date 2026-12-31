"""Werkzeug fuer die Mining-Tests: einen Block bauen, wie ein Miner es tut.

Zwei Wege, beide nach Lehrbuch und ohne Abhaengigkeiten:

  * baue_block(vorlage, skript): aus getblocktemplate einen gueltigen Block
    -- so, wie ein Pool ihn aus der Vorlage macht. Damit misst
    test_mining_core.py, dass die vier erlaubten Befehle fuer echtes Mining
    reichen.
  * StratumMiner: ein winziger Stratum-Miner, wie ein NerdMiner ihn spricht
    (subscribe, suggest_difficulty, authorize, notify, submit). Damit misst
    test_mining_stapel.py den echten Dienst im echten Abbild.

Die Byte-Reihenfolgen bei Stratum sind beruechtigt; hier stehen sie so, wie
die verbreiteten Miner sie benutzen: version, nbits und ntime kommen als
Hex-Zahl und gehen in kleiner Reihenfolge in den Kopf, prevhash kommt
mit vertauschten 4-Byte-Woertern, die Merkle-Wurzel geht so in den Kopf,
wie sha256d sie liefert, und die Nonce wird als Hex der Zahl eingereicht.
"""
from __future__ import annotations

import hashlib
import json
import socket
import struct
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

ZWEI_HOCH_32 = 2 ** 32
# Die Ziel-Schwelle bei Schwierigkeit 1 (difficulty-1 target, "bdiff").
ZIEL_1 = 0xFFFF * 2 ** 208


def sha256d(daten: bytes) -> bytes:
    return hashlib.sha256(hashlib.sha256(daten).digest()).digest()


def varint(n: int) -> bytes:
    if n < 0xFD:
        return bytes([n])
    if n <= 0xFFFF:
        return b"\xfd" + struct.pack("<H", n)
    if n <= 0xFFFFFFFF:
        return b"\xfe" + struct.pack("<I", n)
    return b"\xff" + struct.pack("<Q", n)


def push(daten: bytes) -> bytes:
    assert len(daten) < 0x4C
    return bytes([len(daten)]) + daten


def skriptzahl(n: int) -> bytes:
    """Die Hoehe fuer BIP34, so wie Core sie erwartet: CScript() << n."""
    if 1 <= n <= 16:
        return bytes([0x50 + n])
    roh = bytearray()
    while n:
        roh.append(n & 0xFF)
        n >>= 8
    if roh[-1] & 0x80:
        roh.append(0)
    return push(bytes(roh))


def coinbase(hoehe: int, wert: int, skript: bytes,
             zusatz: bytes = b"satcortex-test") -> bytes:
    """Eine Coinbase ohne Witness: Hoehe nach BIP34, ein Ausgang."""
    sig = skriptzahl(hoehe) + push(zusatz)
    return (struct.pack("<i", 1) + varint(1) + b"\x00" * 32
            + b"\xff\xff\xff\xff" + varint(len(sig)) + sig
            + b"\xff\xff\xff\xff" + varint(1) + struct.pack("<q", wert)
            + varint(len(skript)) + skript + struct.pack("<I", 0))


def ziel_aus_bits(bits: int) -> int:
    exponent, mantisse = bits >> 24, bits & 0xFFFFFF
    return mantisse * 2 ** (8 * (exponent - 3))


def baue_block(vorlage: Dict[str, Any], skript: bytes) -> str:
    """Aus getblocktemplate einen gefundenen Block, als Hex fuer
    submitblock. Nur fuer leere Vorlagen -- im Test steht nichts im Mempool,
    und dann braucht der Block auch keine Witness-Verpflichtung."""
    assert vorlage["transactions"] == [], "der Test erwartet einen leeren Mempool"
    tx = coinbase(vorlage["height"], vorlage["coinbasevalue"], skript)
    wurzel = sha256d(tx)
    bits = int(vorlage["bits"], 16)
    ziel = ziel_aus_bits(bits)
    vorne = (struct.pack("<i", vorlage["version"])
             + bytes.fromhex(vorlage["previousblockhash"])[::-1]
             + wurzel + struct.pack("<I", vorlage["curtime"])
             + struct.pack("<I", bits))
    for nonce in range(ZWEI_HOCH_32):
        kopf = vorne + struct.pack("<I", nonce)
        if int.from_bytes(sha256d(kopf), "little") <= ziel:
            return (kopf + varint(1) + tx).hex()
    raise AssertionError("keine Nonce gefunden")


def p2wpkh_skript(adressinfo: Dict[str, Any]) -> bytes:
    return bytes.fromhex(adressinfo["scriptPubKey"])


# ---------------------------------------------------------------- Volle Bloecke

SAT = 100_000_000
# 60 Ausgaenge je Transaktion sind rund 8.000 Gewichtseinheiten. 600 davon
# ergeben mehr, als in einen Block passt (4 Mio.) -- so ist der erste Block
# voll, und fuer den zweiten bleibt auch noch etwas uebrig.
VOLLE_ANZAHL = 600
AUSGAENGE_JE_TX = 60
MUENZE = 120_000
GEBUEHR_JE_TX = 10_000


def rohe_transaktion(eingang: Tuple[str, int],
                     ausgaenge: List[Tuple[int, bytes]]) -> str:
    """Eine noch nicht unterschriebene Transaktion mit einem Eingang."""
    txid, nummer = eingang
    return (struct.pack("<i", 2) + varint(1) + bytes.fromhex(txid)[::-1]
            + struct.pack("<I", nummer) + b"\x00" + b"\xff\xff\xff\xff"
            + varint(len(ausgaenge))
            + b"".join(struct.pack("<q", wert) + varint(len(skript)) + skript
                       for wert, skript in ausgaenge)
            + struct.pack("<I", 0)).hex()


def fuelle_mempool(ruf: Callable[..., Any], adresse: str,
                   anzahl: int = VOLLE_ANZAHL) -> None:
    """Mehr Transaktionen in den Mempool legen, als in einen Block passen.

    `ruf(methode, *parameter)` fragt den Knoten als Anwendung und gibt das
    Ergebnis zurueck. Erst entstehen `anzahl` Muenzen in EINEM Block, dann
    gibt jede Transaktion genau eine davon aus -- keine haengt an einer
    anderen, die Grenzen fuer Ketten im Mempool greifen also nicht.

    Zum Abschicken ist die Wallet entladen: sie schriebe sonst jede
    Transaktion einzeln auf die Platte, und das dauert laenger als der Rest.
    """
    skript = bytes.fromhex(ruf("validateaddress", adresse)["scriptPubKey"])
    fremd = bytes.fromhex("0014") + b"\x11" * 20
    muenze = next(m for m in ruf("listunspent")
                  if round(m["amount"] * SAT) > anzahl * MUENZE + SAT)
    rest = round(muenze["amount"] * SAT) - anzahl * MUENZE - SAT // 1000
    faecher = ruf("signrawtransactionwithwallet", rohe_transaktion(
        (muenze["txid"], muenze["vout"]),
        [(MUENZE, skript)] * anzahl + [(rest, skript)]))
    assert faecher["complete"], faecher
    txid = ruf("sendrawtransaction", faecher["hex"])
    ruf("generatetoaddress", 1, adresse)
    je_ausgang = (MUENZE - GEBUEHR_JE_TX) // AUSGAENGE_JE_TX
    fertig = [ruf("signrawtransactionwithwallet", rohe_transaktion(
        (txid, n), [(je_ausgang, fremd)] * AUSGAENGE_JE_TX))["hex"]
        for n in range(anzahl)]
    ruf("unloadwallet", "belohnung")
    for roh in fertig:
        ruf("sendrawtransaction", roh)
    ruf("loadwallet", "belohnung")


# ---------------------------------------------------------------- Stratum

def _wortweise(daten: bytes) -> bytes:
    return b"".join(daten[i:i + 4][::-1] for i in range(0, len(daten), 4))


class StratumMiner:
    """Ein Miner wie ein NerdMiner -- nur in Python und ohne Bildschirm."""

    def __init__(self, host: str, port: int, frist: float = 30.0) -> None:
        self.sock = socket.create_connection((host, port), timeout=frist)
        self.puffer = b""
        self.naechste_id = 1
        self.extranonce1 = b""
        self.extranonce2_groesse = 4
        self.schwierigkeit: Optional[float] = None
        self.auftraege: List[List[Any]] = []

    def _zeile(self, methode: str, params: List[Any]) -> Tuple[int, bytes]:
        kennung = self.naechste_id
        self.naechste_id += 1
        return kennung, (json.dumps({"id": kennung, "method": methode,
                                     "params": params}) + "\n").encode()

    def _sende(self, methode: str, params: List[Any]) -> int:
        kennung, zeile = self._zeile(methode, params)
        self.sock.sendall(zeile)
        return kennung

    def _lies(self) -> Dict[str, Any]:
        while b"\n" not in self.puffer:
            stueck = self.sock.recv(65536)
            if not stueck:
                raise ConnectionError("der Pool hat die Verbindung beendet")
            self.puffer += stueck
        zeile, self.puffer = self.puffer.split(b"\n", 1)
        nachricht = json.loads(zeile)
        if nachricht.get("method") == "mining.set_difficulty":
            self.schwierigkeit = float(nachricht["params"][0])
        elif nachricht.get("method") == "mining.notify":
            self.auftraege.append(nachricht["params"])
        return nachricht

    def _antwort(self, kennung: int) -> Dict[str, Any]:
        while True:
            nachricht = self._lies()
            if nachricht.get("id") == kennung and "method" not in nachricht:
                return nachricht

    def rolle_versionen(self) -> int:
        """Wie eine Bitaxe: fragen, welche Bits der Version der Miner selbst
        drehen darf (BIP 310). Gibt die erlaubte Maske zurueck."""
        antwort = self._antwort(self._sende("mining.configure", [
            ["version-rolling"], {"version-rolling.mask": "ffffffff"}]))
        assert antwort["result"]["version-rolling"] is True, antwort
        return int(antwort["result"]["version-rolling.mask"], 16)

    def anmelden(self, adresse: str, schwierigkeit: float) -> None:
        antwort = self._antwort(self._sende("mining.subscribe",
                                            ["satcortex-test/1.0"]))
        _abos, extranonce1, groesse = antwort["result"]
        self.extranonce1 = bytes.fromhex(extranonce1)
        self.extranonce2_groesse = int(groesse)
        self._sende("mining.suggest_difficulty", [schwierigkeit])
        antwort = self._antwort(self._sende("mining.authorize",
                                            [f"{adresse}.test", "x"]))
        assert antwort.get("result") is True, antwort

    def warte_auf_auftrag(self, frist: float = 60.0) -> List[Any]:
        ende = time.time() + frist
        while not self.auftraege or self.schwierigkeit is None:
            if time.time() > ende:
                raise TimeoutError("kein Auftrag vom Pool")
            self._lies()
        return self.auftraege[-1]

    @staticmethod
    def kopf_von(auftrag: List[Any]) -> str:
        """Der Block, auf dem ein Auftrag aufbaut -- als Hex, wie Core ihn
        zeigt."""
        return _wortweise(bytes.fromhex(auftrag[1]))[::-1].hex()

    def warte_auf_auftrag_auf(self, kopf: str, frist: float) -> List[Any]:
        """Bis ein Auftrag auf dem Block `kopf` kommt -- etwa nach einem
        Fund, wenn der Pool den neuen Block mitbekommen hat."""
        ende = time.time() + frist
        sonst = self.sock.gettimeout()
        while True:
            for auftrag in reversed(self.auftraege):
                if self.kopf_von(auftrag) == kopf:
                    # Der Rest dieser Frist gilt nur fuer dieses Warten.
                    self.sock.settimeout(sonst)
                    return auftrag
            rest = ende - time.time()
            if rest <= 0:
                raise TimeoutError(f"kein Auftrag auf {kopf}")
            self.sock.settimeout(rest)
            try:
                self._lies()
            except socket.timeout:
                pass

    def finde_share(self, auftrag: List[Any], versionsbits: int = 0,
                    zeitversatz: int = 0) -> Tuple[str, ...]:
        """Einen Share suchen. versionsbits: was der Miner an der Version
        dreht (mining.configure). zeitversatz: Sekunden auf die Zeit im Kopf
        -- damit laesst sich ein Block bauen, den Core ablehnt."""
        (auftrag_id, prevhash, coinb1, coinb2, zweige, version, nbits,
         ntime, _neu) = auftrag[:9]
        extranonce2 = b"\x00" * self.extranonce2_groesse
        tx = (bytes.fromhex(coinb1) + self.extranonce1 + extranonce2
              + bytes.fromhex(coinb2))
        wurzel = sha256d(tx)
        for zweig in zweige:
            wurzel = sha256d(wurzel + bytes.fromhex(zweig))
        # Als Zahl lesen, nicht als Bytes: public-pool schickt die drei mit
        # toString(16), also ohne fuehrende Nullen (MiningJob.response).
        ntime = f"{int(ntime, 16) + zeitversatz:08x}"
        vorne = (struct.pack("<I", int(version, 16) ^ versionsbits)
                 + _wortweise(bytes.fromhex(prevhash))
                 + wurzel + struct.pack("<I", int(ntime, 16))
                 + struct.pack("<I", int(nbits, 16)))
        ziel = int(ZIEL_1 / self.schwierigkeit)
        for nonce in range(ZWEI_HOCH_32):
            nonce_roh = struct.pack("<I", nonce)
            if int.from_bytes(sha256d(vorne + nonce_roh), "little") <= ziel:
                share = (auftrag_id, extranonce2.hex(), ntime,
                         nonce_roh[::-1].hex())
                # Ohne gedrehte Version bleiben es fuenf Angaben, wie beim
                # NerdMiner; eine Bitaxe schickt die Bits als sechste.
                return (share + (f"{versionsbits:08x}",) if versionsbits
                        else share)
        raise AssertionError("keine Nonce gefunden")

    def reiche_ein(self, share: Tuple[str, ...]) -> Dict[str, Any]:
        return self._antwort(self._sende("mining.submit", ["test", *share]))

    def reiche_ein_und_reisse_ab(self, *shares: Tuple[str, ...]) -> None:
        """Abgeben und im selben Augenblick weg sein -- mit RST statt eines
        geordneten Abschieds, wie ein Geraet, das neu startet. Mehrere
        Shares gehen in EINEM Paket hinaus."""
        self.sock.sendall(b"".join(
            self._zeile("mining.submit", ["test", *share])[1]
            for share in shares))
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER,
                             struct.pack("ii", 1, 0))
        self.sock.close()

    def schliessen(self) -> None:
        self.sock.close()
