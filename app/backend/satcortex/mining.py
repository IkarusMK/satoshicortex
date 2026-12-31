"""Solo-Mining an der eigenen Node (seit 1.9.0, 05.12.2026).

Ein Miner im Heimnetz -- ein NerdMiner, eine Bitaxe -- spricht Stratum. Das
kann bitcoind nicht; dazwischen steht der Dienst "pool" (images/pool), ein
public-pool aus einem festgenagelten Commit, seit dem 31.12.2026 mit eigenen
Korrekturen (images/pool/patches). Er holt seine Blockvorlagen bei
DIESER Node, mit einem eigenen, beschraenkten RPC-Zugang
(nodeconfig.MINING_BEFEHLE), und reicht einen gefundenen Block auch dort ein.
Findet ein Miner einen, gehoert die ganze Belohnung der Adresse, die im Miner
steht: kein fremder Pool, keine Gebuehr.

WARUM public-pool UND NICHT ckpool -- gemessen am Quelltext, 05.12.2026:
ckpool rechnet Schwierigkeiten als ganze Zahlen, die kleinste ist 1
(src/ckpool.h, "int64_t mindiff; // Default 1"). Ein NerdMiner schafft rund
78 kH/s; fuer einen Share der Schwierigkeit 1 braucht er im Mittel 2^32
Versuche, also gut 15 Stunden. Die Anzeige bliebe einen halben Tag leer, und
niemand wuesste, ob er ueberhaupt verbunden ist. public-pool nimmt die
Schwierigkeit an, die der Miner vorschlaegt (mining.suggest_difficulty, als
Kommazahl), und regelt danach jede Minute nach.

Die Anwendung steuert den Dienst wie jeden anderen ueber Dateien
(services.py): pool.conf und pool.ready. Die Datei ist eine .env, wie
public-pool sie liest (@nestjs/config); das Abbild verweist von seiner .env
auf /fast/config/pool.conf.
"""
from __future__ import annotations

import ipaddress
import json
import logging
import math
import re
import urllib.request
from typing import Any, Callable, Dict, List, Optional

log = logging.getLogger(__name__)

DIENST = "pool"
# Im Container. Nach aussen steht Stratum auf MINING_PORT (Compose), die
# Schnittstelle von public-pool gar nicht -- sie ist nur im Compose-Netz
# erreichbar, und nur die Anwendung fragt sie.
STRATUM_PORT = 3333
API_PORT = 3334
# rawblock, nicht hashblock: genau das abonniert public-pool
# (sock.subscribe('rawblock')), und genau das sendet bitcoind ohnehin schon
# fuer die Auswertung (bitcoin.conf.tmpl). An der bitcoind.conf aendert sich
# dafuer nichts.
ZMQ_BLOCK_PORT = 28332
# Steht in jedem Block, den ein Miner hier findet, in der Coinbase. public-pool
# laesst den Text weg, wenn er die Coinbase zu gross machen wuerde
# (MiningJob.ts).
KENNUNG = "SatoshiCortex"

ABFRAGE_FRIST = 3.0
# Die Antwort auf /api/info ist bei einer Handvoll Geraete ein paar hundert
# Byte. Die Grenze ist grosszuegig und trotzdem eine: der Container hat
# 400 MB, und ein Dienst, der sich verschluckt, darf ihn nicht fuellen.
ANTWORT_MAX = 256 * 1024
NAME_MAX = 64
ARTEN_MAX = 50
BLOECKE_MAX = 100

_PASSWORT = re.compile(r"^[A-Za-z0-9_-]{16,128}$")
_BENUTZER = re.compile(r"^[a-z]{1,32}$")
_STEUERZEICHEN = re.compile(r"[\x00-\x1f\x7f-\x9f]")


def _pruefe_adresse(wert: str) -> str:
    """Eine IP-Adresse aus dem Compose-Netz -- und nichts, was in einer .env
    eine zweite Zeile, einen Kommentar oder ein anderes Ziel ergaebe."""
    return str(ipaddress.ip_address(str(wert)))


def baue_conf(bitcoind: str, rpc_port: int, zugang: Any,
              netz: str = "mainnet") -> str:
    """Die .env fuer public-pool.

    Ohne Zeitstempel: der Waechter im Container vergleicht Pruefsummen, und
    jeder Stempel startete den Dienst ohne Anlass neu.

    Was absichtlich FEHLT, und warum:
      * DEV_FEE_ADDRESS bleibt leer. Steht dort eine Adresse, gehen
        1,5 % jeder Belohnung an sie (StratumV1Client.ts, sendNewMiningJob).
      * Telegram, Discord, das Melden hoher Shares an web.public-pool.io
        (EXTERNAL_SHARE_SUBMISSION_ENABLED) und Braiins: alles, was Daten
        nach draussen schickt. Ohne die Schluessel tut public-pool das nicht.
      * BITCOIN_RPC_COOKIEFILE: mit dem Cookie haette der Dienst JEDEN
        Befehl. Er bekommt seinen eigenen Zugang.
    """
    adresse = _pruefe_adresse(bitcoind)
    port = int(rpc_port)
    if not 0 < port < 65536:
        raise ValueError("RPC-Port ausserhalb von 1..65535")
    if not _BENUTZER.match(zugang.benutzer or ""):
        raise ValueError("unerwarteter RPC-Benutzer")
    if not _PASSWORT.match(zugang.passwort or ""):
        raise ValueError("unerwartetes RPC-Passwort")
    if netz not in ("mainnet", "testnet", "regtest"):
        raise ValueError("unbekanntes Netz")
    zeilen = [
        "# Von SatoshiCortex erzeugt -- nicht von Hand aendern.",
        "# Ein- und ausschalten unter Mining in der Weboberflaeche.",
        f"BITCOIN_RPC_URL=http://{adresse}",
        f"BITCOIN_RPC_PORT={port}",
        f"BITCOIN_RPC_USER={zugang.benutzer}",
        f"BITCOIN_RPC_PASSWORD={zugang.passwort}",
        "BITCOIN_RPC_TIMEOUT=10000",
        f"BITCOIN_ZMQ_HOST=tcp://{adresse}:{ZMQ_BLOCK_PORT}",
        f"API_PORT={API_PORT}",
        "API_SECURE=false",
        f"STRATUM_PORT={STRATUM_PORT}",
        f"NETWORK={netz}",
        f"POOL_IDENTIFIER={KENNUNG}",
        "DEV_FEE_ADDRESS=",
    ]
    return "\n".join(zeilen) + "\n"


# ---------------------------------------------------------------- Anzeige

def _zahl(wert: Any) -> float:
    """public-pool liefert manche Zahl als Text (COUNT, SUM aus SQLite).
    Alles, was keine endliche, nicht negative Zahl ist, zaehlt als 0."""
    if isinstance(wert, bool):
        return 0.0
    try:
        zahl = float(wert)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(zahl) or zahl < 0:
        return 0.0
    return zahl


def _name(wert: Any) -> str:
    text = _STEUERZEICHEN.sub("", str(wert or "")).strip()
    return text[:NAME_MAX] or "?"


def werte_aus(info: Any) -> Dict[str, Any]:
    """Was die Anzeige aus /api/info nimmt -- und nur das.

    Die Adressen, an die gefundene Bloecke gingen, und die Kennungen der
    Sitzungen bleiben draussen: sie stehen im Miner und in der Kette, und
    die Seite soll keine Liste davon fuehren.
    """
    if not isinstance(info, dict):
        info = {}
    arten: List[Dict[str, Any]] = []
    roh = info.get("userAgents")
    for eintrag in (roh if isinstance(roh, list) else [])[:ARTEN_MAX]:
        if not isinstance(eintrag, dict):
            continue
        arten.append({
            "name": _name(eintrag.get("userAgent")),
            "anzahl": int(_zahl(eintrag.get("count"))),
            "hashrate": _zahl(eintrag.get("totalHashRate")),
            "beste": _zahl(eintrag.get("bestDifficulty")),
        })
    beste_je = 0.0
    roh = info.get("highScores")
    for eintrag in roh if isinstance(roh, list) else []:
        if isinstance(eintrag, dict):
            beste_je = max(beste_je, _zahl(eintrag.get("bestDifficulty")))
    bloecke: List[int] = []
    roh = info.get("blockData")
    for eintrag in (roh if isinstance(roh, list) else [])[:BLOECKE_MAX]:
        hoehe = eintrag.get("height") if isinstance(eintrag, dict) else None
        if isinstance(hoehe, int) and not isinstance(hoehe, bool) and hoehe > 0:
            bloecke.append(hoehe)
    return {
        "geraete": sum(a["anzahl"] for a in arten),
        "hashrate": sum(a["hashrate"] for a in arten),
        "arten": arten,
        # Die beste Schwierigkeit, die je ein Share hier erreicht hat -- die
        # Zahl, die ein NerdMiner auch auf seinem Bildschirm zeigt.
        "beste_je": beste_je,
        "bloecke": sorted(set(bloecke)),
    }


def lies_stand(host: str, port: int = API_PORT,
               oeffne: Callable = urllib.request.urlopen
               ) -> Optional[Dict[str, Any]]:
    """Den Stand von public-pool abfragen. None heisst: keine Auskunft --
    der Dienst startet noch, ist aus oder antwortet Unsinn."""
    url = f"http://{_pruefe_adresse(host)}:{int(port)}/api/info"
    try:
        with oeffne(url, timeout=ABFRAGE_FRIST) as antwort:  # nosec B310
            rumpf = antwort.read(ANTWORT_MAX + 1)
    except (OSError, ValueError) as fehler:
        log.debug("Mining-Dienst gibt keine Auskunft: %s", fehler)
        return None
    if len(rumpf) > ANTWORT_MAX:
        log.warning("Mining-Dienst: Antwort groesser als %d Byte verworfen",
                    ANTWORT_MAX)
        return None
    try:
        return werte_aus(json.loads(rumpf))
    except ValueError:
        return None


def aussicht(hashrate: Any, schwierigkeit: Any) -> Optional[Dict[str, float]]:
    """Wie wahrscheinlich ein Block ist -- aus der Schwierigkeit DIESER Node.

    Im Mittel braucht ein Block Schwierigkeit mal 2^32 Versuche. Daraus folgt
    die erwartete Wartezeit und die Chance je Block (einer alle zehn Minuten
    im Mittel). Fuer einen NerdMiner sind das Hunderte Milliarden Jahre: ein
    Lotterielos, kein Einkommen. Genau das soll die Seite sagen.
    """
    h, d = _zahl(hashrate), _zahl(schwierigkeit)
    if h <= 0 or d <= 0:
        return None
    versuche = d * 2 ** 32
    sekunden = versuche / h
    return {
        "jahre": sekunden / (365.25 * 86400),
        "eins_zu": versuche / (h * 600),
    }
