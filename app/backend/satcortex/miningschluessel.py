"""Die Schluessel des eigenen Mining-Pools (Stratum V2, seit 01.01.2027).

Stratum V2 verschluesselt die Verbindung zwischen Miner und Pool. Damit ein
Miner weiss, dass er mit DIESEM Pool spricht, traegt man in ihm den
oeffentlichen Schluessel des Pools ein (Spezifikation 4.7). Dahinter stehen
zwei Geheimnisse:

  * der Schluessel der Autoritaet -- sein oeffentlicher Teil steht auf der
    Mining-Seite und in jedem Miner. Aendert er sich, lehnt jeder Miner den
    Pool ab, bis jemand den neuen eintraegt. Er entsteht deshalb genau einmal
    und ueberlebt Neustarts, Updates und das Ausschalten.
  * der Schluessel, mit dem der Dienst die Verbindung aushandelt. Ihn
    beglaubigt die Autoritaet mit einem Zertifikat.

WARUM HIER UND NICHT MIT sv2-certificate: das Werkzeug des Pool-Projekts tut
dasselbe, liegt aber nicht in dessen Paketen und braechte ein zweites Programm
ins Abbild. Gebraucht wird eine einzige Unterschrift nach BIP 340. Die Punkte
auf der Kurve rechnet OpenSSL (cryptography), hier steht nur der Rahmen. Dass
er stimmt, belegen die Vektoren aus BIP 340, und der Pool selbst: er prueft
das Zertifikat beim Start gegen den Schluessel der Autoritaet.

Alles ist aus den beiden Geheimnissen berechnet, ohne Zufall und ohne Uhr.
Die pool.conf bleibt damit Zeichen fuer Zeichen gleich -- der Waechter im
Container vergleicht Pruefsummen und startete den Dienst sonst ohne Anlass
neu.
"""
from __future__ import annotations

import hashlib
import secrets
import struct
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple

from cryptography.hazmat.primitives.asymmetric import ec

GEHEIMNIS = "mining-schluessel"

# Die Ordnung der Kurve secp256k1.
_N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
_BASE58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"

# Wie lange das Zertifikat gilt: fest, 01.01.2026 bis 31.12.2037.
#
# Kurze Laufzeiten helfen, wenn die Autoritaet getrennt vom Dienst liegt. Hier
# liegen beide auf derselben NAS, und ein abgelaufenes Zertifikat hiesse nur:
# eines Nachts bekommt kein Miner mehr Arbeit. Das Ende liegt vor dem
# 19.01.2038, denn manche Firmware zaehlt die Zeit in 32 Bit mit Vorzeichen.
GILT_AB = 1767225600
GILT_BIS = 2145830400
_ZERTIFIKAT_FASSUNG = 0
# So kennzeichnet Spezifikation 4.7 den Schluessel der Autoritaet: 1 als
# u16, kleinstes Byte zuerst.
_SCHLUESSEL_FASSUNG = b"\x01\x00"


@dataclass(frozen=True)
class Poolschluessel:
    """Was der Dienst braucht -- jedes Feld so, wie es in der pool.conf
    steht. Nur `oeffentlich` ist fuer andere Augen bestimmt."""
    dienst_geheim: str
    zertifikat: str
    oeffentlich: str

    def __repr__(self) -> str:
        # Ein Geheimnis gehoert in kein Protokoll, auch nicht ueber den Umweg
        # einer Fehlermeldung.
        return f"Poolschluessel(oeffentlich={self.oeffentlich!r})"


def base58check(daten: bytes) -> str:
    pruefsumme = hashlib.sha256(hashlib.sha256(daten).digest()).digest()[:4]
    alles = daten + pruefsumme
    zahl = int.from_bytes(alles, "big")
    text = ""
    while zahl:
        zahl, rest = divmod(zahl, 58)
        text = _BASE58[rest] + text
    fuehrende_nullen = len(alles) - len(alles.lstrip(b"\0"))
    return "1" * fuehrende_nullen + text


def _punkt(geheim: int) -> Tuple[bytes, bool]:
    """Die x-Koordinate des oeffentlichen Schluessels, und ob y ungerade ist."""
    zahlen = ec.derive_private_key(
        geheim, ec.SECP256K1()).public_key().public_numbers()
    return zahlen.x.to_bytes(32, "big"), bool(zahlen.y & 1)


def _gerade(geheim: int) -> Tuple[int, bytes]:
    """Das Geheimnis, dessen Punkt ein gerades y hat -- BIP 340 kennt nur
    die x-Koordinate und meint immer diesen."""
    x, ungerade = _punkt(geheim)
    return (_N - geheim if ungerade else geheim), x


def _marke(name: str, daten: bytes) -> int:
    kopf = hashlib.sha256(name.encode("ascii")).digest()
    return int.from_bytes(hashlib.sha256(kopf + kopf + daten).digest(), "big")


def unterschreibe(geheim: int, nachricht: bytes,
                  zusatz: bytes = bytes(32)) -> bytes:
    """Eine Unterschrift nach BIP 340. Ohne Zusatzzufall -- das laesst die
    Vorschrift ausdruecklich zu, und die Datei bleibt dadurch gleich."""
    d, x = _gerade(geheim)
    verdeckt = (d ^ _marke("BIP0340/aux", zusatz)).to_bytes(32, "big")
    roh = _marke("BIP0340/nonce", verdeckt + x + nachricht) % _N
    k, r = _gerade(roh)
    e = _marke("BIP0340/challenge", r + x + nachricht) % _N
    return r + ((k + e * d) % _N).to_bytes(32, "big")


def _zertifikat(autoritaet: int, dienst: int) -> bytes:
    """SIGNATURE_NOISE_MESSAGE (Spezifikation 4.5.2): Fassung, Gueltigkeit,
    Unterschrift ueber beides und den Schluessel des Dienstes."""
    kopf = struct.pack("<HII", _ZERTIFIKAT_FASSUNG, GILT_AB, GILT_BIS)
    nachricht = hashlib.sha256(kopf + _punkt(dienst)[0]).digest()
    return kopf + unterschreibe(autoritaet, nachricht)


def _aus_geheimnissen(autoritaet: int, dienst: int) -> Poolschluessel:
    return Poolschluessel(
        dienst_geheim=base58check(dienst.to_bytes(32, "big")),
        zertifikat=base58check(_zertifikat(autoritaet, dienst)),
        oeffentlich=base58check(_SCHLUESSEL_FASSUNG + _punkt(autoritaet)[0]))


def _lies_zahl(wert: Any) -> int:
    zahl = int(str(wert), 16)
    if not 0 < zahl < _N:
        raise ValueError("kein Schluessel auf secp256k1")
    return zahl


def gibt_es(ablage: Any) -> bool:
    """War Mining mit Stratum V2 schon einmal eingeschaltet?"""
    return ablage.lies_geheim(GEHEIMNIS) is not None


def hole(ablage: Any) -> Optional[Poolschluessel]:
    """Die Schluessel, wenn es sie gibt -- legt NICHTS an.

    Fuer alles, was nur nachsieht: solange niemand Mining eingeschaltet hat,
    soll auch nichts entstehen. Ist die Datei da, aber unlesbar, ist das ein
    Fehler und kein "gibt es nicht" -- sonst entstuende still ein neuer
    Schluessel, und jeder Miner lehnte den Pool ab.
    """
    gespeichert: Optional[Dict[str, str]] = ablage.lies_geheim(GEHEIMNIS)
    if gespeichert is None:
        return None
    return _aus_geheimnissen(_lies_zahl(gespeichert["autoritaet"]),
                             _lies_zahl(gespeichert["dienst"]))


def hole_oder_erzeuge(ablage: Any) -> Poolschluessel:
    vorhanden = hole(ablage)
    if vorhanden is not None:
        return vorhanden
    autoritaet, dienst = (secrets.randbelow(_N - 1) + 1 for _ in range(2))
    ablage.schreibe_geheim(GEHEIMNIS, {"autoritaet": f"{autoritaet:064x}",
                                       "dienst": f"{dienst:064x}"})
    return _aus_geheimnissen(autoritaet, dienst)
