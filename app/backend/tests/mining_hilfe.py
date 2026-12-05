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
from typing import Any, Dict, List, Optional, Tuple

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

    def _sende(self, methode: str, params: List[Any]) -> int:
        kennung = self.naechste_id
        self.naechste_id += 1
        zeile = json.dumps({"id": kennung, "method": methode,
                            "params": params}) + "\n"
        self.sock.sendall(zeile.encode())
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
        while True:
            for auftrag in reversed(self.auftraege):
                if self.kopf_von(auftrag) == kopf:
                    return auftrag
            rest = ende - time.time()
            if rest <= 0:
                raise TimeoutError(f"kein Auftrag auf {kopf}")
            self.sock.settimeout(rest)
            try:
                self._lies()
            except socket.timeout:
                pass

    def finde_share(self, auftrag: List[Any]) -> Tuple[str, str, str, str]:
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
        vorne = (struct.pack("<I", int(version, 16))
                 + _wortweise(bytes.fromhex(prevhash))
                 + wurzel + struct.pack("<I", int(ntime, 16))
                 + struct.pack("<I", int(nbits, 16)))
        ziel = int(ZIEL_1 / self.schwierigkeit)
        for nonce in range(ZWEI_HOCH_32):
            nonce_roh = struct.pack("<I", nonce)
            if int.from_bytes(sha256d(vorne + nonce_roh), "little") <= ziel:
                return (auftrag_id, extranonce2.hex(), ntime,
                        nonce_roh[::-1].hex())
        raise AssertionError("keine Nonce gefunden")

    def reiche_ein(self, share: Tuple[str, str, str, str]) -> Dict[str, Any]:
        auftrag_id, extranonce2, ntime, nonce = share
        return self._antwort(self._sende("mining.submit", [
            "test", auftrag_id, extranonce2, ntime, nonce]))

    def schliessen(self) -> None:
        self.sock.close()
