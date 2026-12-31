"""Solo-Mining an der eigenen Node (seit 1.9.0) -- Konfiguration und Anzeige.

Was hier geprueft wird:
  * der Mining-Dienst bekommt einen EIGENEN RPC-Zugang, und der kann genau
    die vier Befehle, die public-pool an Core schickt -- nicht mehr,
  * dieser Zugang kommt erst mit dem ersten Einschalten in die bitcoind.conf
    und bleibt danach stehen, auch beim Umschalten der Heimnetz-Freigabe,
  * die Datei fuer den Dienst traegt nur, was public-pool liest, ohne
    Zeitstempel (jede neue Pruefsumme startet den Dienst neu) und ohne
    Gebuehrenadresse,
  * die Anzeige nimmt aus der Antwort von public-pool nur, was sie braucht,
    und rechnet die Aussicht auf einen Block ehrlich aus.

Was Core aus dem Zugang macht, misst test_mining_core.py an einem echten
Knoten. Die Schnittstelle der Anwendung prueft test_mining_api.py.
"""
import json
import pathlib
import re

import pytest

from satcortex import mining, nodeconfig, rpcauth

WURZEL = pathlib.Path(__file__).resolve().parents[3]

# Die Aufrufe von callRpc in public-pool, src/services/bitcoin-rpc.service.ts
# (benjamin-wilson/public-pool, Commit 96a9202c11de, gelesen am 05.12.2026).
# Absichtlich hier noch einmal von Hand und nicht aus nodeconfig gelesen --
# sonst pruefte der Test die Liste gegen sich selbst.
PUBLIC_POOL = {"getrpcinfo", "getblocktemplate", "getmininginfo",
               "submitblock"}
HEIMNETZ = "192.168.1.0/24"


def _whitelists(conf):
    return {z.split("=", 1)[1].split(":", 1)[0]:
            set(z.split(":", 1)[1].split(","))
            for z in nodeconfig.wirksam(conf) if z.startswith("rpcwhitelist=")}


def _benutzer(conf):
    return sorted(z.split("=", 1)[1].split(":", 1)[0]
                  for z in nodeconfig.wirksam(conf) if z.startswith("rpcauth="))


def _mit_mining(heimnetz=HEIMNETZ):
    return nodeconfig.baue_bitcoind(nodeconfig.Knoteneinstellungen(
        rpc_heimnetz=heimnetz,
        mining_rpcauth=rpcauth.erzeuge(nodeconfig.MINING_BENUTZER).rpcauth))


# ── Der Zugang in der bitcoind.conf ─────────────────────────────────────────

def test_der_mining_zugang_kann_genau_was_public_pool_schickt():
    assert set(nodeconfig.MINING_BEFEHLE) == PUBLIC_POOL
    conf = _mit_mining()
    assert _whitelists(conf)["mining"] == PUBLIC_POOL
    assert _benutzer(conf) == ["mining", "satcortex", "sparrow"]


def test_ohne_einschalten_steht_kein_mining_zugang_in_der_datei():
    """Wer nie mined, bekommt keinen Zugang, den niemand braucht."""
    conf = nodeconfig.baue_bitcoind(nodeconfig.Knoteneinstellungen())
    assert "mining" not in _benutzer(conf)
    assert "mining" not in _whitelists(conf)
    assert nodeconfig.lies_mining_rpcauth(conf) == ""


def test_rpcwhitelistdefault_steht_auch_mit_zwei_listen_genau_einmal():
    """Ohne die Zeile bekaemen Anwendung und LND (Cookie) eine LEERE Liste.
    Zweimal schadete nicht -- aber jede Zeile mehr ist eine, die beim
    naechsten Umbau vergessen wird."""
    for heimnetz in (HEIMNETZ, ""):
        zeilen = nodeconfig.wirksam(_mit_mining(heimnetz))
        assert zeilen.count("rpcwhitelistdefault=0") == 1, heimnetz
        assert "satcortex" not in _whitelists(_mit_mining(heimnetz))


def test_ohne_mining_bleibt_der_block_zeichen_fuer_zeichen_wie_bisher():
    """Jede Aenderung an der Datei startet bitcoind neu. Wer Mining nie
    einschaltet, darf durch das Update keinen Neustart bekommen."""
    sparrow = rpcauth.erzeuge(nodeconfig.WALLET_BENUTZER).rpcauth
    vorher = nodeconfig.rpc_freigabe_block(HEIMNETZ, "10.83.33.0/24", sparrow)
    nachher = nodeconfig.rpc_freigabe_block(HEIMNETZ, "10.83.33.0/24", sparrow,
                                            "")
    assert nachher == vorher
    assert vorher.splitlines()[-1] == "rpcwhitelistdefault=0"


@pytest.mark.parametrize("schritte", [
    [HEIMNETZ], [""], [HEIMNETZ, ""], ["", HEIMNETZ, HEIMNETZ]])
def test_das_umschalten_der_freigabe_behaelt_den_mining_zugang(schritte):
    vorher = _mit_mining()
    conf = vorher
    for heimnetz in schritte:
        conf = nodeconfig.setze_rpc_freigabe(conf, heimnetz)
    assert (nodeconfig.lies_mining_rpcauth(conf)
            == nodeconfig.lies_mining_rpcauth(vorher) != "")
    assert _whitelists(conf)["mining"] == PUBLIC_POOL
    assert nodeconfig.wirksam(conf).count("rpcwhitelistdefault=0") == 1
    assert nodeconfig.setze_rpc_freigabe(conf, schritte[-1]) == conf


def test_einschalten_traegt_den_zugang_in_eine_bestehende_datei_ein():
    alt = nodeconfig.baue_bitcoind(nodeconfig.Knoteneinstellungen())
    zugang = rpcauth.erzeuge(nodeconfig.MINING_BENUTZER)
    neu = nodeconfig.setze_rpc_freigabe(alt, "", mining_rpcauth=zugang.rpcauth)
    assert nodeconfig.lies_mining_rpcauth(neu) == zugang.rpcauth
    assert _whitelists(neu)["mining"] == PUBLIC_POOL
    # Sparrow und die Anwendung stehen unveraendert da.
    assert (nodeconfig.lies_wallet_rpcauth(neu)
            == nodeconfig.lies_wallet_rpcauth(alt))
    assert _benutzer(neu) == ["mining", "satcortex", "sparrow"]
    # Und noch einmal dasselbe aendert nichts.
    assert nodeconfig.setze_rpc_freigabe(
        neu, "", mining_rpcauth=zugang.rpcauth) == neu


def test_die_zeile_der_anwendung_ist_nie_der_mining_zugang():
    with pytest.raises(ValueError):
        nodeconfig.setze_app_rpcauth(
            _mit_mining(),
            rpcauth.erzeuge(nodeconfig.MINING_BENUTZER).rpcauth)


# ── Die Datei fuer den Dienst ───────────────────────────────────────────────

def _werte(conf):
    werte = {}
    for zeile in conf.split("\n"):
        if zeile and not zeile.startswith("#"):
            schluessel, wert = zeile.split("=", 1)
            assert schluessel not in werte, schluessel
            werte[schluessel] = wert
    return werte


def test_die_pool_datei_traegt_was_public_pool_braucht():
    zugang = rpcauth.erzeuge(nodeconfig.MINING_BENUTZER)
    werte = _werte(mining.baue_conf("10.83.33.11", 8332, zugang))
    assert werte["BITCOIN_RPC_URL"] == "http://10.83.33.11"
    assert werte["BITCOIN_RPC_PORT"] == "8332"
    assert werte["BITCOIN_RPC_USER"] == "mining"
    assert werte["BITCOIN_RPC_PASSWORD"] == zugang.passwort
    # rawblock -- das sendet bitcoind ohnehin schon (bitcoin.conf.tmpl), und
    # genau das abonniert public-pool (sock.subscribe('rawblock')).
    assert werte["BITCOIN_ZMQ_HOST"] == "tcp://10.83.33.11:28332"
    assert werte["STRATUM_PORT"] == "3333"
    assert werte["API_PORT"] == "3334"
    assert werte["NETWORK"] == "mainnet"
    assert werte["API_SECURE"] == "false"


def test_die_pool_datei_kennt_keine_gebuehr_und_keine_fremden_dienste():
    """DEV_FEE_ADDRESS leer heisst bei public-pool: 100 % an den Miner
    (StratumV1Client.ts, sendNewMiningJob). Und nichts von dem, was Daten
    nach draussen schickt -- Telegram, Discord, das Melden hoher Shares an
    web.public-pool.io."""
    werte = _werte(mining.baue_conf(
        "10.83.33.11", 8332, rpcauth.erzeuge(nodeconfig.MINING_BENUTZER)))
    assert werte["DEV_FEE_ADDRESS"] == ""
    for fremd in ("TELEGRAM_BOT_TOKEN", "DISCORD_BOT_CLIENTID",
                  "EXTERNAL_SHARE_SUBMISSION_ENABLED", "BRAIINS_ACCESS_TOKEN",
                  "SHARE_SUBMISSION_URL", "BITCOIN_RPC_COOKIEFILE"):
        assert fremd not in werte, fremd


def test_die_pool_datei_ist_bei_gleichen_werten_gleich():
    """Kein Zeitstempel: der Waechter im Container startet den Dienst bei
    jeder neuen Pruefsumme neu."""
    zugang = rpcauth.erzeuge(nodeconfig.MINING_BENUTZER)
    assert (mining.baue_conf("10.83.33.11", 8332, zugang)
            == mining.baue_conf("10.83.33.11", 8332, zugang))


def test_der_zmq_port_ist_der_aus_der_vorlage():
    vorlage = nodeconfig.lade_vorlage("bitcoin.conf.tmpl")
    assert f"zmqpubrawblock=tcp://0.0.0.0:{mining.ZMQ_BLOCK_PORT}" in vorlage


@pytest.mark.parametrize("schlecht", [
    "10.83.33.11\nDEV_FEE_ADDRESS=bc1qfremd", "10.83.33.11 # x", "",
    "http://10.83.33.11"])
def test_die_pool_datei_nimmt_keine_fremden_zeilen_an(schlecht):
    with pytest.raises(ValueError):
        mining.baue_conf(schlecht, 8332,
                         rpcauth.erzeuge(nodeconfig.MINING_BENUTZER))


# ── Der eigene Name des Pools ───────────────────────────────────────────────

def _mit_name(name):
    return _werte(mining.baue_conf(
        "10.83.33.11", 8332, rpcauth.erzeuge(nodeconfig.MINING_BENUTZER),
        name=name))["POOL_IDENTIFIER"]


@pytest.mark.parametrize("name,steht_da", [
    ("Mein Pool", "Mein Pool"), ("  Mein Pool  ", "Mein Pool"),
    ("Block & Co. (Nr. 1)", "Block & Co. (Nr. 1)"),
    ("Sam's Pool!", "Sam's Pool!"), ("21", "21"),
    ("A" * mining.POOLNAME_MAX, "A" * mining.POOLNAME_MAX),
    # Ohne eigenen Namen bleibt es beim bisherigen Text.
    ("", mining.KENNUNG), ("   ", mining.KENNUNG)])
def test_der_eigene_name_steht_in_der_pool_datei(name, steht_da):
    assert _mit_name(name) == steht_da


@pytest.mark.parametrize("schlecht", [
    # Eine zweite Zeile waere eine zweite Einstellung -- hier 1,5 % Gebuehr.
    "Pool\nDEV_FEE_ADDRESS=bc1qfremd", "Pool\rX=1",
    # In einer .env beginnt mit # ein Kommentar, und Anfuehrungszeichen am
    # Anfang verschwinden: im Block stuende etwas anderes als auf der Seite.
    "Pool # 1", '"Pool"', "'Pool'", "`Pool`", "Pool=1", "$HOME", "Pool\\n",
    "M\u00fcller", "Pool \u26cf", "Pool\x00", "A" * (mining.POOLNAME_MAX + 1),
    None, 7])
def test_ein_name_mit_folgen_wird_abgelehnt(schlecht):
    with pytest.raises(ValueError):
        mining.pruefe_poolname(schlecht)
    with pytest.raises(ValueError):
        _mit_name(schlecht)


# ── Was die Anzeige aus public-pool nimmt ───────────────────────────────────

INFO = {
    "blockData": [{"height": 900001, "minerAddress": "bc1qbeispiel",
                   "worker": "nerd", "sessionId": "abcd1234"}],
    "userAgents": [
        {"userAgent": "NerdMinerV2", "count": "2",
         "bestDifficulty": "0.4321", "totalHashRate": "156000.5"},
        {"userAgent": "bitaxe/BM1370", "count": 1,
         "bestDifficulty": 1234567.0, "totalHashRate": 1.1e12},
    ],
    "highScores": [{"updatedAt": "2026-12-05T10:00:00.000Z",
                    "bestDifficulty": 2345678.9,
                    "bestDifficultyUserAgent": "bitaxe/BM1370"}],
    "uptime": "2026-12-05T09:00:00.000Z",
}


def test_die_anzeige_nimmt_geraete_leistung_und_bestwerte():
    d = mining.werte_aus(INFO)
    assert d["geraete"] == 3
    assert d["hashrate"] == pytest.approx(156000.5 + 1.1e12)
    assert d["arten"][0] == {"name": "NerdMinerV2", "platz": "", "anzahl": 2,
                             "ungemessen": 0,
                             "hashrate": 156000.5, "beste": 0.4321,
                             "schnitt": None, "zuletzt": None}
    assert d["beste_je"] == pytest.approx(2345678.9)
    assert d["bloecke"] == [900001]
    # Die Adresse, an die ein gefundener Block ging, gehoert nicht in die
    # Anzeige -- sie steht im Miner und in der Kette.
    assert "bc1qbeispiel" not in json.dumps(d)


@pytest.mark.parametrize("kaputt", [
    None, [], "x", {"userAgents": "x"}, {"userAgents": [None, 3, "a"]},
    {"userAgents": [{"userAgent": "a" * 5000, "count": "-3",
                     "totalHashRate": "nan", "bestDifficulty": "inf"}]},
    {"blockData": [{"height": "x"}, {"height": -1}, {"height": True}]},
])
def test_eine_seltsame_antwort_bringt_die_anzeige_nicht_um(kaputt):
    d = mining.werte_aus(kaputt)
    assert d["geraete"] >= 0 and d["hashrate"] >= 0
    for art in d["arten"]:
        assert len(art["name"]) <= mining.NAME_MAX
        assert art["anzahl"] >= 0 and art["hashrate"] >= 0
    assert all(isinstance(h, int) and h > 0 for h in d["bloecke"])


def test_die_summe_zaehlt_jede_art_auch_ueber_die_liste_hinaus():
    """Die Seite zeigt hoechstens ARTEN_MAX Zeilen. Zusammengezaehlt wird
    trotzdem alles, was der Dienst meldet."""
    viele = mining.ARTEN_MAX + 7
    d = mining.werte_aus({"userAgents": [
        {"userAgent": f"miner{i}", "count": 1, "totalHashRate": 1000.0}
        for i in range(viele)]})
    assert len(d["arten"]) == mining.ARTEN_MAX
    assert d["geraete"] == viele
    assert d["hashrate"] == pytest.approx(viele * 1000.0)


def test_wer_noch_nicht_gemessen_ist_fehlt_nicht_still_in_der_summe():
    """BEFUND VOM 31.12.2026: ein Geraet ohne Messung zaehlte als 0 H/s, und
    die Summe sah vollstaendig aus. Die Seite soll es sagen koennen."""
    d = mining.werte_aus({"userAgents": [
        {"userAgent": "cpuminer", "count": 1, "totalHashRate": 50e6,
         "unmeasuredCount": 0},
        {"userAgent": "NerdMiner", "count": 3, "totalHashRate": 686e3,
         "unmeasuredCount": "1"},
        {"userAgent": "bitaxe", "count": 1, "totalHashRate": 0,
         "unmeasuredCount": 1}]})
    assert [a["ungemessen"] for a in d["arten"]] == [0, 1, 1]
    assert d["ungemessen"] == 2
    assert d["hashrate"] == pytest.approx(50e6 + 686e3)


def test_ein_aelterer_dienst_meldet_die_messphase_nicht_eigens():
    """Die Abbilder werden einzeln aktualisiert. Bis 1.11.1 schickt der
    Dienst kein unmeasuredCount -- 0 H/s heisst dann: noch keine Messung."""
    d = mining.werte_aus({"userAgents": [
        {"userAgent": "NerdMiner", "count": 2, "totalHashRate": 0},
        {"userAgent": "bitaxe", "count": 1, "totalHashRate": 1e12}]})
    assert [a["ungemessen"] for a in d["arten"]] == [2, 0]
    assert d["ungemessen"] == 2


def test_die_geraeteliste_nennt_schnitt_und_letzten_share():
    d = mining.werte_aus({"userAgents": [
        {"userAgent": "cpuminer", "clientName": "attic", "count": 1,
         "totalHashRate": 50e6, "averageHashRate": 25e6,
         "lastShare": 1798730477},
        {"userAgent": "NerdMiner", "clientName": "worker", "count": 0,
         "totalHashRate": 0, "averageHashRate": 340e3,
         "lastShare": 1798727477},
        {"userAgent": "bitaxe", "clientName": "x\x00y", "count": 1,
         "totalHashRate": 1e12, "averageHashRate": "nan",
         "lastShare": "gestern"}]})
    # "worker" setzt public-pool selbst ein, wenn im Miner kein Name steht.
    assert [a["platz"] for a in d["arten"]] == ["attic", "", "xy"]
    assert [a["zuletzt"] for a in d["arten"]] == [1798730477, 1798727477, None]
    assert [a["schnitt"] for a in d["arten"]] == [25e6, 340e3, 0]
    # Wer gerade weg ist, zaehlt nicht als Geraet -- aber im Tagesschnitt.
    assert d["geraete"] == 2
    assert d["schnitt"] == pytest.approx(25e6 + 340e3)


def test_ohne_schnitt_steht_da_keine_null():
    """In der ersten Stunde und bei einem Dienst bis 1.11.1 gibt es keinen
    Schnitt. Eine Null waere eine Aussage."""
    d = mining.werte_aus({"userAgents": [
        {"userAgent": "a", "count": 1, "totalHashRate": 1e6,
         "averageHashRate": None}, {"userAgent": "b", "count": 1}]})
    assert d["schnitt"] is None
    assert [a["schnitt"] for a in d["arten"]] == [None, None]


# ── Der Verlauf der Hashrate ────────────────────────────────────────────────

JETZT = 1798730477                       # 2026-12-31 15:21:17 UTC


def _verlauf(*punkte):
    return mining.werte_verlauf(
        [{"label": label, "data": wert} for label, wert in punkte], JETZT)


def test_der_verlauf_zeigt_pausen_als_null():
    """public-pool hat fuer eine Pause gar keine Zeile. Verbaende die Linie
    einfach die Nachbarn, liefe der Miner auf dem Bild durch."""
    v = _verlauf(("2026-12-31T14:00:00.000Z", 50e6),
                 ("2026-12-31T14:30:00.000Z", 49e6),
                 ("2026-12-31T15:00:00.000Z", 51e6))
    assert v["ab"] == JETZT - JETZT % 600 - 80 * 60
    assert v["schritt"] == 600
    # Der Abschnitt ab 15:10 ist gerade erst zu Ende. Fehlt er noch, ist das
    # keine Pause.
    assert v["werte"] == [50e6, 0, 0, 49e6, 0, 0, 51e6]


def test_ein_miner_der_aufhoert_faellt_auf_null():
    v = _verlauf(("2026-12-31T14:30:00.000Z", 50e6))
    assert v["werte"] == [50e6, 0, 0, 0]


def test_der_verlauf_reicht_sieben_tage_und_nicht_weiter():
    v = _verlauf(("2026-12-20T00:00:00.000Z", 1e6),
                 ("2026-12-24T15:30:00.000Z", 2e6),
                 ("2026-12-31T15:10:00.000Z", 3e6),
                 ("2027-01-05T00:00:00.000Z", 4e6))
    # 7 * 144 Abschnitte, davon laeuft der juengste noch.
    assert len(v["werte"]) == 7 * 144 - 1
    assert (v["werte"][0], v["werte"][-1]) == (2e6, 3e6)


@pytest.mark.parametrize("kaputt", [
    None, {}, "x", [], [None, 3], [{"label": "x", "data": 1}],
    [{"label": None, "data": 1}], [{"label": 5, "data": 1}],
    [{"label": "2026-12-31T14:00:00", "data": 1}]])
def test_ein_seltsamer_verlauf_ist_keiner(kaputt):
    assert mining.werte_verlauf(kaputt, JETZT) is None


def test_die_aussicht_rechnet_mit_der_schwierigkeit_der_eigenen_node():
    """Erwartete Hashes je Block: Schwierigkeit mal 2^32. Bei 78 kH/s und
    einer Schwierigkeit von 1,5e14 sind das rund 2,6e11 Jahre -- ein
    Lotterielos, kein Einkommen."""
    a = mining.aussicht(78_000, 1.5e14)
    jahre = 1.5e14 * 2 ** 32 / 78_000 / (365.25 * 86400)
    assert a["jahre"] == pytest.approx(jahre)
    # Chance je Block (alle zehn Minuten im Mittel): 1 zu ...
    assert a["eins_zu"] == pytest.approx(1.5e14 * 2 ** 32 / (78_000 * 600))


@pytest.mark.parametrize("hashrate,schwierigkeit",
                         [(0, 1.5e14), (78_000, 0), (-1, 1), (None, 1)])
def test_ohne_leistung_gibt_es_keine_aussicht(hashrate, schwierigkeit):
    assert mining.aussicht(hashrate, schwierigkeit) is None


class _Antwort:
    def __init__(self, rumpf):
        self.rumpf = rumpf

    def read(self, _n=-1):
        return self.rumpf

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False


def test_lies_stand_fragt_public_pool_im_compose_netz():
    gefragt = []

    def oeffne(url, timeout):
        gefragt.append((url, timeout))
        return _Antwort(json.dumps(INFO).encode())

    d = mining.lies_stand("10.83.33.14", oeffne=oeffne)
    assert gefragt == [("http://10.83.33.14:3334/api/info",
                        mining.ABFRAGE_FRIST)]
    assert d["geraete"] == 3


def test_lies_verlauf_fragt_den_verlauf_ab():
    gefragt = []

    def oeffne(url, timeout):
        gefragt.append(url)
        return _Antwort(b'[{"label": "2026-12-31T15:10:00.000Z", "data": 5}]')

    v = mining.lies_verlauf("10.83.33.14", JETZT, oeffne=oeffne)
    assert gefragt == ["http://10.83.33.14:3334/api/info/chart"]
    assert v["werte"] == [5]
    assert mining.lies_verlauf(
        "10.83.33.14", JETZT,
        oeffne=lambda u, timeout: _Antwort(b"<html>")) is None


def test_lies_stand_meldet_none_wenn_der_dienst_nicht_antwortet():
    def kaputt(url, timeout):
        raise OSError("Connection refused")

    assert mining.lies_stand("10.83.33.14", oeffne=kaputt) is None
    assert mining.lies_stand(
        "10.83.33.14", oeffne=lambda u, timeout: _Antwort(b"<html>")) is None


def test_lies_stand_liest_nicht_endlos():
    """Die Antwort kommt aus dem Compose-Netz -- trotzdem keine Datei ohne
    Grenze in einen Container mit 400 MB."""
    gelesen = []

    class Gross(_Antwort):
        def read(self, n=-1):
            gelesen.append(n)
            return b"{" + b" " * (n - 1)

    assert mining.lies_stand(
        "10.83.33.14", oeffne=lambda u, timeout: Gross(b"")) is None
    assert gelesen == [mining.ANTWORT_MAX + 1]


def test_unsere_korrekturen_an_public_pool_sind_kenntlich_gemacht():
    """public-pool steht unter der GPL-3.0. Wer etwas daran aendert und
    weitergibt, macht das kenntlich, mit Datum, und legt es bei (Abschnitt 5).
    Und jede Datei gehoert zu genau dem Commit, der im Dockerfile steht."""
    pool = WURZEL / "images" / "pool"
    bauplan = "\n".join(z for z in (pool / "Dockerfile").read_text().split("\n")
                        if not z.lstrip().startswith("#"))
    commit = re.search(r"ARG PUBLIC_POOL_COMMIT=([0-9a-f]{40})",
                       bauplan).group(1)
    korrekturen = sorted((pool / "patches").glob("*.patch"))
    assert korrekturen
    for datei in korrekturen:
        kopf = datei.read_text().split("\ndiff --git ", 1)[0]
        assert "SatoshiCortex changes public-pool here." in kopf, datei.name
        assert re.search(r"Date of the change: \d{4}-\d{2}-\d{2}\.", kopf), (
            datei.name)
        assert commit in kopf, datei.name
        assert "GPL-3.0" in kopf, datei.name
    assert "/usr/share/licenses/public-pool/patches" in bauplan
    assert "apply" in bauplan
