"""Solo-Mining an der eigenen Node -- der Pool (Stratum V2, seit 01.01.2027).

Ein Miner im Heimnetz holt seine Arbeit beim Dienst "pool" (images/pool): dem
offiziellen Pool aus dem Stratum-V2-Projekt (stratum-mining/sv2-apps), aus
einem festgenagelten Commit gebaut. Der bekommt seine Blockvorlagen von DIESER
Node und reicht einen gefundenen Block auch dort ein. Die ganze Belohnung
gehoert dem, der ihn findet: kein fremder Pool, keine Gebuehr.

Bis 1.12.0 lief hier public-pool mit Stratum V1. V1 uebertraegt alles im
Klartext; wer im Heimnetz dazwischensitzt, kann die Arbeit eines Miners auf
seine eigene Adresse umlenken. V2 verschluesselt die Verbindung, und der Miner
prueft am Schluessel des Pools (miningschluessel.py), mit wem er spricht. Ein
Miner, der nur V1 kann, bekommt hier keine Arbeit mehr.

WARUM sv2-apps -- gemessen am 01.01.2027 mit Core 32.1:
  * ein Geraet mit 40 kH/s wird richtig gezaehlt. ckpool rechnet
    Schwierigkeiten als ganze Zahlen ab 1; ein NerdMiner braeuchte fuer einen
    einzigen Share Stunden.
  * neue Arbeit ist 2 bis 8 ms nach einem Block beim Miner. Core meldet sie
    ueber seine Mining-Schnittstelle von sich aus.

Die Anwendung steuert den Dienst wie jeden anderen ueber Dateien
(services.py): pool.conf und pool.ready. Was der Dienst NICHT tut: er merkt
sich nichts. Nach einem Neustart zaehlt er von vorn. Mitgeschrieben wird
deshalb hier (miningbuch.py).
"""
from __future__ import annotations

import ipaddress
import json
import logging
import math
import re
import urllib.request
from typing import Any, Callable, Dict, List, Optional

from .miningschluessel import Poolschluessel

log = logging.getLogger(__name__)

DIENST = "pool"
# Im Container. Nach aussen steht Stratum auf MINING_PORT (Compose), die
# Auskunft des Pools gar nicht -- sie ist nur im Compose-Netz erreichbar, und
# nur die Anwendung fragt sie.
STRATUM_PORT = 3333
API_PORT = 3334
# Darin liegt der Socket von Core (nodeconfig.MINING_SOCKET), und darunter legt
# der Pool gefundene Bloecke ab (miningfunde.py).
KNOTEN_ORDNER = "/fast/bitcoind"
# Steht in jedem Block, den ein Miner hier findet, in der Coinbase -- oder der
# eigene Name des Pools, wenn es einen gibt.
KENNUNG = "SatoshiCortex"
POOLNAME_MAX = 32

# Der Pool stellt jedem Geraet die Schwierigkeit so ein, dass im Mittel so
# viele Shares kommen. Alle zehn Sekunden einer: genug, um nach ein, zwei
# Minuten eine brauchbare Messung zu haben, und fuer einen ESP32 kein Aufwand.
SHARES_JE_MINUTE = 6.0
# Jeder Share wird einzeln bestaetigt. Zusammengefasst saehe man am Geraet
# minutenlang nicht, ob er angekommen ist.
BESTAETIGUNG_JE = 1
# Neue Arbeit gibt es bei jedem Block sofort. Zwischendurch lohnt sie nur der
# Gebuehren wegen: hoechstens alle 30 Sekunden, und nur, wenn 1.000 sat
# dazukommen. Der Pool schickte sonst alle fuenf Sekunden etwas Neues.
ARBEIT_ABSTAND_SEKUNDEN = 30
ARBEIT_AB_SAT = 1000
AUSKUNFT_TAKT_SEKUNDEN = 5

ABFRAGE_FRIST = 3.0
# Ein Geraet sind rund 900 Byte. Die Grenze ist grosszuegig und trotzdem
# eine: der Container hat 400 MB, und ein Dienst, der sich verschluckt, darf
# ihn nicht fuellen.
ANTWORT_MAX = 256 * 1024
SEITE = 100
VERBINDUNGEN_MAX = 200
NAME_MAX = 64
MELDUNG_MAX = 300

NETZE = ("mainnet", "testnet4", "signet", "regtest")

_STEUERZEICHEN = re.compile(r"[\x00-\x1f\x7f-\x9f]")
# Nur Zeichen, die in der Datei und im Block dasselbe bleiben: kein Umbruch
# (eine zweite Einstellung), kein Anfuehrungszeichen und kein \ (TOML) und
# keine Umlaute -- im Block stehen Bytes, und Block-Explorer zeigen davon nur
# ASCII richtig an.
_POOLNAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._+&!'()/-]*")
# Ob eine Adresse gilt, entscheidet bitcoind (adresse.pruefe). Hier geht es
# nur darum, dass nichts anderes in die Datei kommt.
_ADRESSE = re.compile(r"[A-Za-z0-9]{14,90}")
# Woran eine Adresse am Anfang einer Kennung zu erkennen ist -- auch eine
# vertippte, deshalb jeder Buchstabe und jede Ziffer. Die alten Adressen nur
# mit 1 und 3: die der Testnetze fangen mit m und n an, und so faengt auch
# "NerdMinerInDerGarageHinten" an.
_WIE_ADRESSE = re.compile(
    r"(?:(?:bc|tb|bcrt)1[a-z0-9]{8,87}|[13][a-z0-9]{25,34})", re.IGNORECASE)
_BASE58 = re.compile(r"[1-9A-HJ-NP-Za-km-z]+")


def pruefe_poolname(name: Any) -> str:
    """Der eigene Name des Pools, ohne Leerzeichen am Rand. Leer heisst: keiner
    -- dann steht KENNUNG im Block."""
    if not isinstance(name, str):
        raise ValueError("der Name ist kein Text")
    name = name.strip(" ")
    if name and not (len(name) <= POOLNAME_MAX and _POOLNAME.fullmatch(name)):
        raise ValueError("der Name passt nicht in die pool.conf")
    return name


def _nur(muster: re.Pattern, wert: Any, was: str) -> str:
    text = str(wert)
    if not muster.fullmatch(text):
        raise ValueError(f"{was} passt nicht in die pool.conf")
    return text


def baue_conf(schluessel: Poolschluessel, adresse: str = "", name: str = "",
              netz: str = "mainnet",
              knoten_ordner: str = KNOTEN_ORDNER) -> str:
    """Die Datei fuer den Pool (TOML).

    Ohne Zeitstempel: der Waechter im Container vergleicht Pruefsummen, und
    jeder Stempel startete den Dienst ohne Anlass neu.

    OHNE ADRESSE STEHT KEINE DARIN, und das ist Absicht. Der Pool laeuft dann,
    nimmt aber keinen Miner an ("No payout script is configured", gemessen am
    01.01.2027). Eine Ersatzadresse waere der teuerste denkbare Fehler: an
    sie ginge jeder Fund eines Miners, in dem keine oder eine vertippte
    Adresse steht.
    """
    if netz not in NETZE:
        raise ValueError("unbekanntes Netz")
    if '"' in knoten_ordner or "\\" in knoten_ordner or "\n" in knoten_ordner:
        raise ValueError("der Ordner passt nicht in die pool.conf")
    zeilen = [
        "# Von SatoshiCortex erzeugt -- nicht von Hand aendern.",
        "# Ein- und ausschalten unter Mining in der Weboberflaeche.",
        f'listen_address = "0.0.0.0:{STRATUM_PORT}"',
        f'monitoring_address = "0.0.0.0:{API_PORT}"',
        f"monitoring_cache_refresh_secs = {AUSKUNFT_TAKT_SEKUNDEN}",
        'static_private_key = "%s"' % _nur(
            _BASE58, schluessel.dienst_geheim, "der Schluessel"),
        'certificate = "%s"' % _nur(
            _BASE58, schluessel.zertifikat, "das Zertifikat"),
        'authority_public_key = "%s"' % _nur(
            _BASE58, schluessel.oeffentlich, "der Schluessel"),
        f'pool_signature = "{pruefe_poolname(name) or KENNUNG}"',
        f"shares_per_minute = {SHARES_JE_MINUTE}",
        f"share_batch_size = {BESTAETIGUNG_JE}",
    ]
    if adresse:
        zeilen.append('coinbase_reward_script = "addr(%s)"'
                      % _nur(_ADRESSE, adresse, "die Adresse"))
    zeilen += [
        "",
        "[template_provider_type.BitcoinCoreIpc]",
        f'network = "{netz}"',
        f'data_dir = "{knoten_ordner}"',
        f"fee_threshold = {ARBEIT_AB_SAT}",
        f"min_interval = {ARBEIT_ABSTAND_SEKUNDEN}",
    ]
    return "\n".join(zeilen) + "\n"


# ---------------------------------------------------------------- Auskunft

def zahl(wert: Any) -> float:
    """Alles, was keine endliche, nicht negative Zahl ist, zaehlt als 0."""
    if isinstance(wert, bool) or not isinstance(wert, (int, float)):
        return 0.0
    if not math.isfinite(wert) or wert < 0:
        return 0.0
    return float(wert)


def _text(wert: Any, hoechstens: int) -> str:
    return _STEUERZEICHEN.sub("", str(wert or "")).strip()[:hoechstens]


def teile_kennung(kennung: Any) -> Dict[str, str]:
    """Aus dem, was im Miner steht, den Namen des Geraets und die Adresse.

    Der Pool kennt drei Formen (stratum-apps/src/payout.rs): "<Name>" -- dann
    geht ein Fund an die Adresse des Pools --, "<Adresse>.<Name>" und
    "sri/solo/<Adresse>/<Name>" -- dann an diese.

    EINE VERTIPPTE ADRESSE haelt er fuer einen Namen: er nimmt den Miner an,
    und ein Fund geht an die Adresse des Pools (gemessen am 01.01.2027). Ob
    sie gilt, prueft pruefe_adressen().
    """
    text = _text(kennung, 255)
    teile = text.split("/")
    if teile[0] == "sri" and len(teile) >= 2:
        if teile[1] == "solo" and len(teile) >= 3:
            return {"name": "/".join(teile[3:])[:NAME_MAX],
                    "adresse": teile[2]}
        return {"name": teile[-1][:NAME_MAX], "adresse": ""}
    vorn, _, rest = text.partition(".")
    if _WIE_ADRESSE.fullmatch(vorn):
        return {"name": rest[:NAME_MAX], "adresse": vorn}
    return {"name": text[:NAME_MAX], "adresse": ""}


def pruefe_adressen(kanaele: List[Dict[str, Any]],
                    bekannt: Dict[str, Optional[str]],
                    pruefe: Callable[[str], Optional[str]]
                    ) -> Dict[str, Optional[str]]:
    """Zu jeder Adresse, die gerade in einem Miner steht: wie Core sie
    schreibt, oder "" -- sie gilt nicht --, oder None: Core war nicht da.

    Gefragt wird nur nach neuen. Was in keinem Miner mehr steht, faellt weg.
    """
    hier = {k["adresse"] for k in kanaele if k["adresse"]}
    return {a: bekannt[a] if bekannt.get(a) is not None else pruefe(a)
            for a in sorted(hier)}


def schwierigkeit_aus_ziel(ziel: Any) -> float:
    """Die Schwierigkeit zu einem Ziel: wie viel mal 2^32 Versuche ein Share
    im Mittel braucht."""
    try:
        wert = int(str(ziel), 16)
    except ValueError:
        return 0.0
    return 2 ** 224 / (wert + 1) if 0 <= wert < 2 ** 256 else 0.0


def _gruende(roh: Any) -> Dict[str, int]:
    if not isinstance(roh, dict):
        return {}
    return {_text(k, NAME_MAX): int(zahl(v)) for k, v in roh.items() if zahl(v)}


def _kanal(verbindung: int, roh: Any) -> Optional[Dict[str, Any]]:
    """Ein Kanal ist ein Geraet: was es bisher geliefert hat."""
    if not isinstance(roh, dict):
        return None
    return {
        "nummer": f"{verbindung}/{int(zahl(roh.get('channel_id')))}",
        **teile_kennung(roh.get("user_identity")),
        # Die Summe der Schwierigkeiten aller angenommenen Shares. Mal 2^32
        # sind das die Versuche, die dahinterstehen -- daraus kommt jede
        # Leistung auf der Seite. Was das Geraet von sich behauptet
        # (nominal_hashrate), steht nirgends.
        "arbeit": zahl(roh.get("share_work_sum")),
        "angenommen": int(zahl(roh.get("shares_accepted"))),
        "abgelehnt": int(zahl(roh.get("shares_rejected"))),
        "gruende": _gruende(roh.get("shares_rejected_by_reason")),
        "beste": zahl(roh.get("best_diff")),
        "bloecke": int(zahl(roh.get("blocks_found"))),
        "schwierigkeit": schwierigkeit_aus_ziel(roh.get("target_hex")),
    }


def _frage(host: str, port: int, pfad: str, oeffne: Callable) -> Any:
    """Eine Antwort des Pools. None heisst: keine Auskunft -- der Dienst
    startet noch, ist aus oder antwortet Unsinn."""
    url = f"http://{ipaddress.ip_address(str(host))}:{int(port)}/api/v1{pfad}"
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
        return json.loads(rumpf)
    except ValueError:
        return None


def _seiten(host: str, port: int, oeffne: Callable) -> Optional[List[int]]:
    """Die Nummern aller Verbindungen."""
    nummern: List[int] = []
    while len(nummern) < VERBINDUNGEN_MAX:
        d = _frage(host, port,
                   f"/clients?offset={len(nummern)}&limit={SEITE}", oeffne)
        if not isinstance(d, dict) or not isinstance(d.get("items"), list):
            return None
        neu = [int(zahl(e.get("client_id"))) for e in d["items"]
               if isinstance(e, dict)]
        nummern += neu
        if len(neu) < SEITE:
            break
    return nummern[:VERBINDUNGEN_MAX]


def lies_stand(host: str, port: int = API_PORT,
               oeffne: Callable = urllib.request.urlopen
               ) -> Optional[Dict[str, Any]]:
    """Ist der Pool bereit, und was hat jedes Geraet bisher geliefert?

    None, wenn auch nur eine Antwort fehlt: ein halber Stand saehe aus wie
    Geraete, die gerade gegangen sind.
    """
    lage = _frage(host, port, "/state", oeffne)
    gesamt = _frage(host, port, "/global", oeffne)
    if not isinstance(lage, dict) or not isinstance(gesamt, dict):
        return None
    nummern = _seiten(host, port, oeffne)
    if nummern is None:
        return None
    kanaele: List[Dict[str, Any]] = []
    for nummer in nummern:
        d = _frage(host, port, f"/clients/{nummer}/channels?limit={SEITE}",
                   oeffne)
        if not isinstance(d, dict):
            # Zwischen den beiden Fragen gegangen. Was das Geraet bis zum
            # letzten Durchgang geliefert hat, ist gezaehlt.
            continue
        for art in ("standard_channels", "extended_channels"):
            roh = d.get(art)
            kanaele += filter(None, (
                _kanal(nummer, k) for k in (roh if isinstance(roh, list)
                                            else [])))
    return {
        "bereit": lage.get("ready") is True,
        "grund": _text(lage.get("reason"), NAME_MAX),
        "meldung": _text(lage.get("message"), MELDUNG_MAX),
        "laufzeit": int(zahl(gesamt.get("uptime_secs"))),
        "kanaele": kanaele,
    }


def aussicht(hashrate: Any, schwierigkeit: Any) -> Optional[Dict[str, float]]:
    """Wie wahrscheinlich ein Block ist -- aus der Schwierigkeit DIESER Node.

    Im Mittel braucht ein Block Schwierigkeit mal 2^32 Versuche. Daraus folgt
    die erwartete Wartezeit und die Chance je Block (einer alle zehn Minuten
    im Mittel). Fuer einen NerdMiner sind das Hunderte Milliarden Jahre: ein
    Lotterielos, kein Einkommen. Genau das soll die Seite sagen.
    """
    h, d = zahl(hashrate), zahl(schwierigkeit)
    if h <= 0 or d <= 0:
        return None
    versuche = d * 2 ** 32
    return {
        "jahre": versuche / h / (365.25 * 86400),
        "eins_zu": versuche / (h * 600),
    }
