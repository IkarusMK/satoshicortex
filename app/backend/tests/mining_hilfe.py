"""Werkzeug fuer die Mining-Tests: ein kleiner Miner, der Stratum V2 spricht.

Geschrieben nach der offenen Spezifikation (stratumprotocol.org), ohne Code
aus dem Pool-Projekt: wuerden Pool und Testminer dieselbe Bibliothek benutzen,
faende ein Test deren Fehler nicht.

  * V2Miner: verschluesselt verbinden und den Schluessel des Pools pruefen
    (Noise NX mit ElligatorSwift, Kapitel 4), einen Standardkanal oeffnen,
    Auftraege annehmen, rechnen, einreichen (Kapitel 5). Mehr braucht ein
    NerdMiner auch nicht.
  * coinbase(), fuelle_mempool(): Transaktionen fuer Funde und volle Bloecke.

Die Kurvenrechnung ist langsam und nicht gegen Seitenkanaele geschuetzt. Fuer
einen Test ist das gleichgueltig, fuer alles andere nicht geeignet.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import socket
import struct
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305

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


# ---------------------------------------------------------------- Volle Bloecke

SAT = 100_000_000
# 60 Ausgaenge je Transaktion sind rund 8.000 Gewichtseinheiten. 600 davon
# ergeben mehr, als in einen Block passt (4 Mio.) -- so ist der erste Block
# voll, und fuer den zweiten bleibt auch noch etwas uebrig.
VOLLE_ANZAHL = 600
AUSGAENGE_JE_TX = 60
MUENZE = 120_000
GEBUEHR_JE_TX = 10_000


def regtest_block(vorgaenger: str, hoehe: int, zeit: int,
                  wert: int = 50 * 10 ** 8) -> bytes:
    """Ein vollstaendiger Block mit gueltiger Arbeit fuer regtest."""
    tx = coinbase(hoehe, wert, b"\x00\x14" + b"\x07" * 20)
    for nonce in range(1000):
        kopf = (struct.pack("<I", 0x20000000)
                + bytes.fromhex(vorgaenger)[::-1] + sha256d(tx)
                + struct.pack("<III", zeit, 0x207FFFFF, nonce))
        if int.from_bytes(sha256d(kopf), "little") < 0x7FFFFF << 232:
            return kopf + varint(1) + tx
    raise AssertionError("auf regtest passt jeder zweite Nonce")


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

    Zum Abschicken wird die Wallet entladen, und das bleibt sie: sie schriebe
    sonst jede Transaktion einzeln auf die Platte -- beim Abschicken wie beim
    Laden. Das dauert laenger als der Rest zusammen; auf einem beschaeftigten
    Mac antwortete "loadwallet" nach 30 Sekunden noch nicht (01.01.2027).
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


# ---------------------------------------------------------------- secp256k1

_P = 2 ** 256 - 2 ** 32 - 977
_N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
_G = (0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798,
      0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8)
# Wurzel aus -3, so festgelegt in BIP 324.
_C = 0xA2D2BA93507F1DF233770C2A797962CC61F6D15DA14ECD47D8D27AE1CD5F852
Punkt = Optional[Tuple[int, int]]


def _kehrwert(a: int) -> int:
    return pow(a, -1, _P)


def _wurzel(a: int) -> Optional[int]:
    w = pow(a % _P, (_P + 1) // 4, _P)
    return w if w * w % _P == a % _P else None


def _plus(a: Punkt, b: Punkt) -> Punkt:
    if a is None or b is None:
        return a or b
    if a[0] == b[0]:
        if (a[1] + b[1]) % _P == 0:
            return None
        m = 3 * a[0] * a[0] * _kehrwert(2 * a[1]) % _P
    else:
        m = (b[1] - a[1]) * _kehrwert(b[0] - a[0]) % _P
    x = (m * m - a[0] - b[0]) % _P
    return x, (m * (a[0] - x) - a[1]) % _P


def _mal(k: int, punkt: Punkt) -> Punkt:
    ergebnis: Punkt = None
    while k:
        if k & 1:
            ergebnis = _plus(ergebnis, punkt)
        punkt = _plus(punkt, punkt)
        k >>= 1
    return ergebnis


def _hebe(x: int) -> Punkt:
    """Der Punkt mit diesem x und geradem y (BIP 340)."""
    y = _wurzel(x ** 3 + 7)
    return None if y is None else (x % _P, y if y % 2 == 0 else _P - y)


def _entpacke(b: bytes) -> int:
    """ElligatorSwift, 64 Byte -> x (BIP 324, XSwiftEC)."""
    u = int.from_bytes(b[:32], "big") % _P or 1
    t = int.from_bytes(b[32:], "big") % _P or 1
    if (u ** 3 + t * t + 7) % _P == 0:
        t = 2 * t % _P
    gross_x = (u ** 3 + 7 - t * t) * _kehrwert(2 * t) % _P
    gross_y = (gross_x + t) * _kehrwert(_C * u) % _P
    halb = _kehrwert(2)
    for x in (u + 4 * gross_y * gross_y,
              (-gross_x * _kehrwert(gross_y) - u) * halb,
              (gross_x * _kehrwert(gross_y) - u) * halb):
        if _hebe(x):
            return x % _P
    raise ValueError("kein Punkt")


def _packe(x: int, u: int, fall: int) -> Optional[int]:
    """Zu x und u das passende t, wenn es in diesem Fall eines gibt."""
    if not fall & 2:
        if _hebe(-x - u):
            return None
        v, nenner = x, (u * u + u * x + x * x) % _P
        if nenner == 0:
            return None
        s = -(u ** 3 + 7) * _kehrwert(nenner) % _P
    else:
        s = (x - u) % _P
        r = _wurzel(-s * (4 * (u ** 3 + 7) + 3 * s * u * u)) if s else None
        if r is None or (fall & 1 and r == 0):
            return None
        v = (-u + r * _kehrwert(s)) * _kehrwert(2) % _P
    w = _wurzel(s)
    if w is None:
        return None
    zeichen = 1 if fall & 5 in (1, 4) else -1
    c = _C if fall & 1 else -_C
    return zeichen * w * (u * (1 + c) * _kehrwert(2) + v) % _P


def _einmalschluessel() -> Tuple[int, bytes]:
    geheim = secrets.randbelow(_N - 1) + 1
    x = _mal(geheim, _G)[0]
    while True:
        u = secrets.randbelow(_P - 1) + 1
        t = _packe(x, u, secrets.randbelow(8))
        if t:
            return geheim, u.to_bytes(32, "big") + t.to_bytes(32, "big")


def _marke(name: bytes, daten: bytes) -> bytes:
    kopf = hashlib.sha256(name).digest()
    return hashlib.sha256(kopf + kopf + daten).digest()


def unterschrift_stimmt(schluessel: bytes, nachricht: bytes,
                        unterschrift: bytes) -> bool:
    """BIP 340."""
    punkt = _hebe(int.from_bytes(schluessel, "big"))
    r = int.from_bytes(unterschrift[:32], "big")
    s = int.from_bytes(unterschrift[32:], "big")
    e = int.from_bytes(_marke(b"BIP0340/challenge", unterschrift[:32]
                              + schluessel + nachricht), "big") % _N
    summe = _plus(_mal(s, _G), _mal(_N - e, punkt))
    return summe is not None and summe[1] % 2 == 0 and summe[0] == r


def _base58(text: str) -> bytes:
    zeichen = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    zahl = 0
    for z in text:
        zahl = zahl * 58 + zeichen.index(z)
    daten = zahl.to_bytes((zahl.bit_length() + 7) // 8, "big")
    assert sha256d(daten[:-4])[:4] == daten[-4:], "Pruefsumme"
    return daten[:-4]


# ---------------------------------------------------------------- Stratum V2

class FalscherPool(Exception):
    """Der Pool kann sich nicht mit dem eingetragenen Schluessel ausweisen."""


class _Strom:
    """Eine Richtung der verschluesselten Verbindung."""

    def __init__(self, schluessel: bytes) -> None:
        self.aead = ChaCha20Poly1305(schluessel)
        self.nummer = 0

    def _einmal(self) -> bytes:
        self.nummer += 1
        return b"\0" * 4 + struct.pack("<Q", self.nummer - 1)

    def zu(self, daten: bytes) -> bytes:
        return self.aead.encrypt(self._einmal(), daten, b"")

    def auf(self, daten: bytes, dazu: bytes = b"") -> bytes:
        return self.aead.decrypt(self._einmal(), daten, dazu)


def _ableiten(kette: bytes, neu: bytes) -> Tuple[bytes, bytes]:
    t = hmac.digest(kette, neu, "sha256")
    a = hmac.digest(t, b"\x01", "sha256")
    return a, hmac.digest(t, a + b"\x02", "sha256")


def _text(s: str) -> bytes:
    roh = s.encode()
    return bytes([len(roh)]) + roh


# Die Nachrichten, die ein Standardkanal braucht (Kapitel 8 der
# Spezifikation).
AUFBAU, AUFBAU_GUT = 0x00, 0x01
KANAL_OEFFNEN, KANAL_OFFEN = 0x10, 0x11
AUFTRAG, EINREICHEN, GUT, ABGELEHNT = 0x15, 0x1A, 0x1C, 0x1D
NEUER_KOPF, NEUES_ZIEL = 0x20, 0x21
# Und was ein erweiterter Kanal anders macht.
WEITER_OEFFNEN, WEITER_OFFEN = 0x13, 0x14
WEITER_AUFTRAG, WEITER_EINREICHEN = 0x1F, 0x1B
_KANALNACHRICHT = 0x8000
# Versuche zwischen zwei Blicken in die Leitung: rund 20 ms in Python.
_HAPPEN = 20_000


class V2Miner:
    """Ein Miner wie ein NerdMiner -- nur in Python und ohne Bildschirm."""

    def __init__(self, host: str, port: int, schluessel: str,
                 frist: float = 20.0) -> None:
        self.sock = socket.create_connection((host, port), timeout=frist)
        self.frist = frist
        self.puffer = b""
        self.auftraege: Dict[int, Tuple[int, bytes]] = {}
        self.aktiv: Optional[Tuple[int, int]] = None
        self.folge = 0
        self.angenommen = 0
        self.abgelehnt: List[str] = []
        # Was der Miner selbst gezaehlt hat: Versuche, und die Arbeit hinter
        # jedem Share, den er abgegeben hat.
        self.versuche = 0
        self.arbeit = 0.0
        self._nonce: Dict[Tuple[int, int], int] = {}
        try:
            self._haendedruck(schluessel)
        except BaseException:
            self.sock.close()
            raise

    def schliesse(self) -> None:
        self.sock.close()

    def __enter__(self) -> "V2Miner":
        return self

    def __exit__(self, *_: Any) -> None:
        self.schliesse()

    # ── Die Leitung ──────────────────────────────────────────────────────

    def _haendedruck(self, schluessel: str) -> None:
        """Noise NX: danach ist die Leitung verschluesselt, und der Pool hat
        sich mit dem Schluessel ausgewiesen, der im Miner steht."""
        roh = _base58(schluessel)
        assert roh[:2] == b"\x01\x00" and len(roh) == 34, "kein Pool-Schluessel"
        kette = hashlib.sha256(
            b"Noise_NX_Secp256k1+EllSwift_ChaChaPoly_SHA256").digest()
        lauf = hashlib.sha256(kette).digest()
        geheim, eigen = _einmalschluessel()
        lauf = hashlib.sha256(
            hashlib.sha256(lauf + eigen).digest()).digest()
        self.sock.sendall(eigen)
        antwort = self._lies(234)

        def gemeinsam(fremd: bytes) -> bytes:
            x = _mal(geheim, _hebe(_entpacke(fremd)))[0]
            return _marke(b"bip324_ellswift_xonly_ecdh",
                          eigen + fremd + x.to_bytes(32, "big"))

        lauf = hashlib.sha256(lauf + antwort[:64]).digest()
        kette, k = _ableiten(kette, gemeinsam(antwort[:64]))
        dienst = _Strom(k).auf(antwort[64:144], lauf)
        lauf = hashlib.sha256(lauf + antwort[64:144]).digest()
        kette, k = _ableiten(kette, gemeinsam(dienst))
        zertifikat = _Strom(k).auf(antwort[144:], lauf)
        _, ab, bis = struct.unpack("<HII", zertifikat[:10])
        nachricht = hashlib.sha256(
            zertifikat[:10] + _entpacke(dienst).to_bytes(32, "big")).digest()
        if not (ab <= time.time() <= bis and unterschrift_stimmt(
                roh[2:], nachricht, zertifikat[10:74])):
            raise FalscherPool("das Zertifikat passt nicht zum Schluessel")
        hin, her = _ableiten(kette, b"")
        self.raus, self.rein = _Strom(hin), _Strom(her)

    def _lies(self, n: int) -> bytes:
        while len(self.puffer) < n:
            daten = self.sock.recv(65536)
            if not daten:
                raise ConnectionError("der Pool hat getrennt")
            self.puffer += daten
        teil, self.puffer = self.puffer[:n], self.puffer[n:]
        return teil

    def _sende(self, art: int, inhalt: bytes, kanal: bool = False) -> None:
        kopf = (struct.pack("<HB", _KANALNACHRICHT if kanal else 0, art)
                + len(inhalt).to_bytes(3, "little"))
        self.sock.sendall(self.raus.zu(kopf) + self.raus.zu(inhalt))

    def hole(self, frist: float) -> Optional[Tuple[int, bytes]]:
        """Die naechste Nachricht -- oder None, wenn in der Frist keine
        kommt."""
        self.sock.settimeout(frist)
        try:
            if len(self.puffer) < 22:
                daten = self.sock.recv(65536)
                if not daten:
                    raise ConnectionError("der Pool hat getrennt")
                self.puffer += daten
        except (TimeoutError, BlockingIOError):
            return None
        finally:
            self.sock.settimeout(self.frist)
        kopf = self.rein.auf(self._lies(22))
        laenge, inhalt = int.from_bytes(kopf[3:6], "little"), b""
        while len(inhalt) < laenge:
            # Ein verschluesseltes Stueck hat hoechstens 65.535 Byte, 16
            # davon sind die Pruefsumme.
            stueck = min(laenge - len(inhalt), 65519)
            inhalt += self.rein.auf(self._lies(stueck + 16))
        return kopf[2], inhalt

    # ── Der Kanal ────────────────────────────────────────────────────────

    def _baue_auf(self, wuensche: int) -> None:
        self._sende(AUFBAU, struct.pack("<BHHI", 0, 2, 2, wuensche)
                    + _text("127.0.0.1") + struct.pack("<H", 0)
                    + _text("Testminer") + _text("python") + _text("1")
                    + _text(""))
        art, inhalt = self._erwarte()
        if art != AUFBAU_GUT:
            raise ConnectionError(f"Aufbau abgelehnt: {inhalt!r}")

    def melde_an(self, kennung: str, leistung: float) -> None:
        """Verbindung und Kanal aufbauen. `kennung` ist, was im Miner als
        Benutzer steht, `leistung` das, was er von sich behauptet."""
        self._baue_auf(1)                       # nur fertige Blockkoepfe
        self._sende(KANAL_OEFFNEN, struct.pack("<I", 1) + _text(kennung)
                    + struct.pack("<f", leistung) + b"\xff" * 32)
        art, inhalt = self._erwarte()
        if art != KANAL_OFFEN:
            raise ConnectionError(f"Kanal abgelehnt: {inhalt!r}")
        self.kanal = struct.unpack("<I", inhalt[4:8])[0]
        self.ziel = int.from_bytes(inhalt[8:40], "little")

    def _erwarte(self) -> Tuple[int, bytes]:
        nachricht = self.hole(self.frist)
        if nachricht is None:
            raise TimeoutError("der Pool antwortet nicht")
        return nachricht

    def _verarbeite(self, art: int, d: bytes) -> None:
        if art == AUFTRAG:
            nummer = struct.unpack("<I", d[4:8])[0]
            # Mit Zeitangabe gilt der Auftrag sofort, ohne erst mit dem
            # naechsten Block.
            sofort = d[8] == 1
            o = 13 if sofort else 9
            self.auftraege[nummer] = (
                struct.unpack("<I", d[o:o + 4])[0], d[o + 4:o + 36])
            if sofort:
                self.aktiv = (nummer, struct.unpack("<I", d[9:13])[0])
        elif art == NEUER_KOPF:
            nummer = struct.unpack("<I", d[4:8])[0]
            self.vorgaenger = d[8:40]
            ab, self.bits = struct.unpack("<II", d[40:48])
            self.aktiv = (nummer, ab)
        elif art == NEUES_ZIEL:
            self.ziel = int.from_bytes(d[4:36], "little")
        elif art == GUT:
            self.angenommen += struct.unpack("<I", d[8:12])[0]
        elif art == ABGELEHNT:
            self.abgelehnt.append(d[9:9 + d[8]].decode())

    def hoere_zu(self, sekunden: float) -> None:
        """Alles annehmen, was in dieser Zeit kommt."""
        bis = time.time() + sekunden
        while (rest := bis - time.time()) > 0:
            nachricht = self.hole(rest)
            if nachricht:
                self._verarbeite(*nachricht)

    def warte_auf_arbeit(self, vorgaenger: Optional[str] = None,
                         frist: float = 20.0) -> float:
        """Bis Arbeit da ist -- auf diesem Block, wenn einer genannt ist.
        Gibt zurueck, wie lange es gedauert hat."""
        beginn = time.time()
        while time.time() - beginn < frist:
            if self.aktiv and (vorgaenger is None or self.vorgaenger
                               == bytes.fromhex(vorgaenger)[::-1]):
                return time.time() - beginn
            nachricht = self.hole(0.5)
            if nachricht:
                self._verarbeite(*nachricht)
        raise AssertionError("keine neue Arbeit vom Pool")

    def suche(self, hoechstens: Optional[int] = None
              ) -> Optional[Tuple[int, int, int, int]]:
        """Am aktuellen Auftrag rechnen, bis ein Share gefunden ist oder die
        Versuche verbraucht sind. Setzt dort fort, wo zuletzt aufgehoert
        wurde -- sonst kaeme derselbe Share zweimal."""
        nummer, ab = self.aktiv
        version, wurzel = self.auftraege[nummer]
        zeit = max(ab, int(time.time()))
        kopf = (struct.pack("<I", version) + self.vorgaenger + wurzel
                + struct.pack("<II", zeit, self.bits))
        mitte, rest = hashlib.sha256(kopf[:64]), kopf[64:]
        beginn = self._nonce.get((nummer, zeit), 0)
        nonce, ziel = beginn, self.ziel
        while hoechstens is None or nonce - beginn < hoechstens:
            lauf = mitte.copy()
            lauf.update(rest + struct.pack("<I", nonce))
            nonce += 1
            if int.from_bytes(hashlib.sha256(lauf.digest()).digest(),
                              "little") <= ziel:
                self._merke(nummer, zeit, beginn, nonce)
                return nummer, nonce - 1, zeit, version
        self._merke(nummer, zeit, beginn, nonce)
        return None

    def _merke(self, nummer: int, zeit: int, beginn: int, nonce: int) -> None:
        self._nonce[(nummer, zeit)] = nonce
        self.versuche += nonce - beginn

    def reiche_ein(self, fund: Tuple[int, int, int, int]) -> None:
        self.folge += 1
        self._sende(EINREICHEN, struct.pack("<IIIIII", self.kanal, self.folge,
                                            *fund), True)

    def mine(self, sekunden: float, tempo: Optional[float] = None) -> None:
        """Arbeiten, hoechstens mit `tempo` Versuchen je Sekunde."""
        beginn, vorher = time.time(), self.versuche
        while time.time() - beginn < sekunden:
            while (nachricht := self.hole(0.0005)):
                self._verarbeite(*nachricht)
            ziel = self.ziel
            fund = self.suche(_HAPPEN)
            if fund:
                self.reiche_ein(fund)
                self.arbeit += 2 ** 224 / (ziel + 1)
            if tempo:
                voraus = ((self.versuche - vorher) / tempo
                          - (time.time() - beginn))
                if voraus > 0:
                    time.sleep(voraus)

    def finde(self, frist: float = 60.0) -> Tuple[int, int, int, int]:
        """Ein Share, noch nicht eingereicht."""
        bis = time.time() + frist
        while time.time() < bis:
            while (nachricht := self.hole(0.0005)):
                self._verarbeite(*nachricht)
            fund = self.suche(_HAPPEN)
            if fund:
                return fund
        raise AssertionError("kein Share gefunden")


class V2MinerErweitert(V2Miner):
    """Ein Miner wie SatoshiMiner auf dem Mac: ein erweiterter Kanal. Der Pool
    schickt die Teile der Coinbase, und der Miner baut sie selbst zusammen."""

    def melde_an(self, kennung: str, leistung: float) -> None:
        self._baue_auf(0)
        self._sende(WEITER_OEFFNEN, struct.pack("<I", 1) + _text(kennung)
                    + struct.pack("<f", leistung) + b"\xff" * 32
                    + struct.pack("<H", 8))
        art, d = self._erwarte()
        if art != WEITER_OFFEN:
            raise ConnectionError(f"Kanal abgelehnt: {d!r}")
        self.kanal = struct.unpack("<I", d[4:8])[0]
        self.ziel = int.from_bytes(d[8:40], "little")
        self.eigenes = b"\x01" * struct.unpack("<H", d[40:42])[0]
        self.vorsatz = d[43:43 + d[42]]

    def _verarbeite(self, art: int, d: bytes) -> None:
        if art != WEITER_AUFTRAG:
            super()._verarbeite(art, d)
            return
        nummer, sofort = struct.unpack("<I", d[4:8])[0], d[8] == 1
        o = 13 if sofort else 9
        version, anzahl = struct.unpack("<I", d[o:o + 4])[0], d[o + 5]
        o += 6
        zweig = [d[o + 32 * i:o + 32 * (i + 1)] for i in range(anzahl)]
        o += 32 * anzahl
        teile = []
        for _ in range(2):
            n = struct.unpack("<H", d[o:o + 2])[0]
            teile.append(d[o + 2:o + 2 + n])
            o += 2 + n
        wurzel = sha256d(teile[0] + self.vorsatz + self.eigenes + teile[1])
        for knoten in zweig:
            wurzel = sha256d(wurzel + knoten)
        self.auftraege[nummer] = (version, wurzel)
        if sofort:
            self.aktiv = (nummer, struct.unpack("<I", d[9:13])[0])

    def reiche_ein(self, fund: Tuple[int, int, int, int]) -> None:
        self.folge += 1
        self._sende(WEITER_EINREICHEN, struct.pack(
            "<IIIIII", self.kanal, self.folge, *fund)
            + bytes([len(self.eigenes)]) + self.eigenes, True)
