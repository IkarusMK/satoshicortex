"""Gefundene Bloecke: dass jeder ankommt, und was aus ihm geworden ist.

Der Pool legt jeden Block, den ein Miner hier findet, als Datei ab --
<datadir>/solutions/<Blockhash>.dat, der vollstaendige Block -- und reicht ihn
bei Core ein. DER BEFUND VOM 01.01.2027, gemessen mit sv2-apps 0.10.0: stuerzt
Core in genau diesem Augenblick ab oder startet neu, versucht der Pool es kein
zweites Mal. Zweimal nachgestellt, zweimal war der Block weg, obwohl der Miner
ein "angenommen" bekommen hatte.

Zwei Dinge schliessen das. Der Pool schreibt die Datei, sobald er den Fund
hat, und fragt Core dafuer nichts (images/pool/patches). Und hier wird
nachgesehen: kennt Core den Block nicht, reicht die Anwendung ihn selbst ein,
in jedem Durchgang wieder, bis Core ihn einordnen konnte. Schaden kann das
nicht: einen Block, den er schon hat, beantwortet Core mit "duplicate".

Danach steht hier, was aus dem Fund geworden ist. Erst nach 100 Bestaetigungen
laesst sich die Belohnung ausgeben, und bis dahin kann ein Block noch aus der
Kette fallen.
"""
from __future__ import annotations

import hashlib
import logging
import re
from collections import deque
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional

from . import rpc

log = logging.getLogger(__name__)

UNTERORDNER = "solutions"
REIF_NACH = 100
# Groesser kann ein Block nicht sein (4.000.000 Gewicht), plus etwas Luft.
BLOCK_MAX = 4_100_000
DATEIEN_MAX = 500
# So lange nach dem Fund kann ihm noch zugeordnet werden, wer es war: der Pool
# erneuert seine Auskunft nur alle paar Sekunden.
ZUORDNEN_SEKUNDEN = 300
EINREICHEN_FRIST = 60.0
_NAME = re.compile(r"([0-9a-f]{64})\.dat")
# So antwortet Core auf einen Block, den es schon kennt oder der gueltig ist,
# aber nicht auf der laengsten Kette liegt (src/rpc/mining.cpp, BIP 22).
_ANGEKOMMEN = (None, "duplicate", "inconclusive", "duplicate-inconclusive")
# Und so, wenn es ihn NOCH nicht einordnen kann. Nach einem Absturz fehlen Core
# auch die letzten Bloecke davor, bis es sie neu geladen hat (gemessen am
# 01.01.2027: drei Bloecke weg, und auf den Fund "prev-blk-not-found"). Und
# eine Uhr, die nachgeht, laesst jeden frischen Block aus der Zukunft kommen.
_SPAETER = ("prev-blk-not-found", "time-too-new")
_UNBEKANNT = -5


def blockhash(block: bytes) -> str:
    return hashlib.sha256(
        hashlib.sha256(block[:80]).digest()).digest()[::-1].hex()


def _laenge(daten: bytes, stelle: int) -> tuple:
    """Eine Anzahl im Bitcoin-Format, und wo es danach weitergeht."""
    erstes = daten[stelle]
    if erstes < 0xFD:
        return erstes, stelle + 1
    breite = {0xFD: 2, 0xFE: 4, 0xFF: 8}[erstes]
    ende = stelle + 1 + breite
    return int.from_bytes(daten[stelle + 1:ende], "little"), ende


def belohnung_sat(block: bytes) -> Optional[int]:
    """Was die erste Transaktion des Blocks auszahlt. None, wenn die Datei
    nicht so aussieht, wie sie soll."""
    try:
        _, i = _laenge(block, 80)
        i += 4                                     # Fassung der Transaktion
        if block[i] == 0:
            i += 2                                 # SegWit: Marke und Flagge
        eingaenge, i = _laenge(block, i)
        if eingaenge != 1:
            return None
        skript, i = _laenge(block, i + 36)
        ausgaenge, i = _laenge(block, i + skript + 4)
        summe = 0
        for _ in range(ausgaenge):
            if i + 8 > len(block):
                return None
            summe += int.from_bytes(block[i:i + 8], "little")
            skript, i = _laenge(block, i + 8)
            i += skript
        return summe
    except IndexError:
        return None


class Fundbuch:
    """Sieht in jedem Durchgang nach, ob es neue Funde gibt."""

    def __init__(self, ablage: Any, ordner: str) -> None:
        self._ablage = ablage
        self._ordner = Path(ordner) / UNTERORDNER
        self._finder: Deque[str] = deque(maxlen=DATEIEN_MAX)

    def merke_finder(self, funde: List[Dict[str, Any]]) -> None:
        """Wer laut Pool gerade etwas gefunden hat (Miningbuch.nimm)."""
        for fund in funde:
            self._finder.extend([fund["name"]] * fund["anzahl"])

    def _dateien(self) -> Dict[str, Path]:
        try:
            namen = sorted(self._ordner.iterdir(), reverse=True)
        except OSError:
            return {}            # noch nie etwas gefunden
        treffer = ((_NAME.fullmatch(p.name), p) for p in namen)
        return {m[1]: p for m, p in treffer if m}

    def sieh_nach(self, knoten: Any, jetzt: float) -> None:
        """Jeden Fund, der noch nicht endgueltig ist, bei Core nachschlagen --
        und einreichen, was Core nicht kennt."""
        bekannt = {f["hash"]: f for f in self._ablage.mining_funde()}
        dateien = self._dateien()
        offen = [h for h in {**dateien, **bekannt}
                 if not bekannt.get(h, {}).get("endgueltig")]
        for hash_ in offen[:DATEIEN_MAX]:
            try:
                neu = self._lage(knoten, hash_, dateien.get(hash_),
                                 bekannt.get(hash_))
            except rpc.NichtErreichbar as fehler:
                # Core ist gerade nicht da. Im naechsten Durchgang wieder.
                log.warning("Fund %s: Bitcoin Core antwortet nicht (%s) -- es "
                            "wird weiter versucht.", hash_, fehler)
                return
            if neu is None:
                continue
            zeit = bekannt.get(hash_, {}).get("zeit", int(jetzt))
            if (not neu["geraet"] and self._finder
                    and jetzt - zeit <= ZUORDNEN_SEKUNDEN):
                neu = {**neu, "geraet": self._finder.popleft()}
            alt = bekannt.get(hash_)
            if alt is None or any(alt.get(k) != v for k, v in neu.items()):
                self._ablage.mining_fund_merken(hash_, zeit, neu)

    def _lage(self, knoten: Any, hash_: str, datei: Optional[Path],
              alt: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        fund = {"stand": "offen", "grund": "", "hoehe": None, "geraet": "",
                "belohnung_sat": None, "bestaetigungen": 0,
                "endgueltig": False,
                **{k: v for k, v in (alt or {}).items()
                   if k not in ("hash", "zeit")}}
        kopf = self._kopf(knoten, hash_)
        if datei is not None and (kopf is None
                                  or fund["belohnung_sat"] is None):
            block = self._lies(datei, hash_)
            if block is None:
                return None
            fund["belohnung_sat"] = belohnung_sat(block)
            if kopf is None:
                grund = self._reiche_ein(knoten, hash_, block, fund["grund"])
                if grund in _SPAETER:
                    return {**fund, "grund": str(grund)}
                if grund not in _ANGEKOMMEN:
                    return {**fund, "stand": "abgelehnt", "grund": str(grund),
                            "endgueltig": True}
                kopf = self._kopf(knoten, hash_)
        if kopf is None:
            return fund
        tief = int(kopf.get("confirmations") or 0)
        return {**fund, "grund": "", "hoehe": kopf.get("height"),
                "bestaetigungen": tief,
                "stand": ("verwaist" if tief < 0
                          else "reif" if tief > REIF_NACH else "angenommen"),
                "endgueltig": tief > REIF_NACH}

    @staticmethod
    def _kopf(knoten: Any, hash_: str) -> Optional[Dict[str, Any]]:
        try:
            return knoten.ruf("getblockheader", hash_)
        except rpc.RpcFehler as fehler:
            if fehler.code == _UNBEKANNT:
                return None
            raise rpc.NichtErreichbar(str(fehler)) from fehler

    @staticmethod
    def _lies(datei: Path, hash_: str) -> Optional[bytes]:
        """Der Block aus der Datei -- nur, wenn er wirklich der ist, nach dem
        sie heisst. Waehrend der Pool noch schreibt, ist er es nicht."""
        try:
            if datei.stat().st_size > BLOCK_MAX:
                return None
            block = datei.read_bytes()
        except OSError as fehler:
            log.warning("Fund %s ist nicht lesbar: %s", hash_, fehler)
            return None
        return block if blockhash(block) == hash_ else None

    @staticmethod
    def _reiche_ein(knoten: Any, hash_: str, block: bytes,
                    zuvor: str) -> Optional[str]:
        """Was Core dazu sagt. "zuvor" ist seine letzte Antwort: dieselbe
        steht nicht alle zehn Sekunden noch einmal im Protokoll."""
        if not zuvor:
            log.warning("Bitcoin Core kennt den gefundenen Block %s nicht -- "
                        "er wird jetzt eingereicht.", hash_)
        try:
            antwort = knoten.ruf("submitblock", block.hex(),
                                 zeitlimit=EINREICHEN_FRIST)
        except rpc.RpcFehler as fehler:
            if fehler.code == -22:          # "Block decode failed"
                return str(fehler)
            raise rpc.NichtErreichbar(str(fehler)) from fehler
        if antwort != zuvor:
            log.warning("Block %s eingereicht, Antwort von Core: %s%s", hash_,
                        antwort or "angenommen",
                        " -- es wird weiter versucht" * (antwort in _SPAETER))
        return antwort
