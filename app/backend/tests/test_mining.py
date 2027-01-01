"""Solo-Mining an der eigenen Node -- Konfiguration und Auskunft des Pools.

Was hier geprueft wird:
  * die Zeile fuer den Mining-Socket kommt erst mit dem ersten Einschalten in
    die bitcoind.conf, bleibt danach stehen und verdraengt den RPC-Zugang, den
    public-pool bis 1.12.0 hatte,
  * die pool.conf ist gueltiges TOML, traegt nur, was der Pool liest, ohne
    Zeitstempel (jede neue Pruefsumme startet den Dienst neu) -- und ohne
    Adresse steht auch keine darin,
  * die Auskunft des Pools kommt von einem anderen Programm: was nicht passt,
    zaehlt nicht, und es bringt hier nichts um.

Die Schnittstelle der Anwendung prueft test_mining_api.py, das Zaehlwerk
test_mining_buch.py, gefundene Bloecke test_mining_funde.py.
"""
import json
import pathlib
import tomllib

import pytest

from satcortex import mining, miningschluessel, nodeconfig, rpcauth

WURZEL = pathlib.Path(__file__).resolve().parents[3]
HEIMNETZ = "192.168.1.0/24"
NETZ = "10.83.33.0/24"
# Aus BIP 173, Abschnitt "Examples" -- gehoert niemandem hier.
ADRESSE = "bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4"
SCHLUESSEL = miningschluessel.Poolschluessel("A" * 50, "B" * 110, "9" * 51)


def _benutzer(conf):
    return sorted(z.split("=", 1)[1].split(":", 1)[0]
                  for z in nodeconfig.wirksam(conf) if z.startswith("rpcauth="))


def _mit_mining(heimnetz=HEIMNETZ):
    return nodeconfig.baue_bitcoind(nodeconfig.Knoteneinstellungen(
        rpc_heimnetz=heimnetz, mining_ipc=True))


def _wie_1_12(conf):
    """Der Stand, den ein Knoten mit public-pool auf der Platte hat."""
    alt = rpcauth.erzeuge(nodeconfig.FRUEHERER_MINING_BENUTZER)
    zeilen = conf.replace("ipcbind=unix\n", "").split("\n")
    i = zeilen.index("rpcwhitelistdefault=0")
    return "\n".join(zeilen[:i] + [
        "# Der Mining-Dienst holt hier Blockvorlagen.",
        f"rpcauth={alt.rpcauth}",
        "rpcwhitelist=mining:getblocktemplate,submitblock"] + zeilen[i:])


# ── Der Socket in der bitcoind.conf ─────────────────────────────────────────

def test_mit_mining_steht_der_socket_in_der_datei_und_kein_zugang():
    conf = _mit_mining()
    assert nodeconfig.wirksam(conf).count("ipcbind=unix") == 1
    assert nodeconfig.lies_mining_ipc(conf)
    assert _benutzer(conf) == ["satcortex", "sparrow"]


def test_ohne_einschalten_steht_nichts_davon_in_der_datei():
    conf = nodeconfig.baue_bitcoind(nodeconfig.Knoteneinstellungen())
    assert not nodeconfig.lies_mining_ipc(conf)
    assert "ipcbind" not in conf


def test_ohne_mining_bleibt_der_block_zeichen_fuer_zeichen_wie_bisher():
    """Jede Aenderung an der Datei startet bitcoind neu. Wer Mining nie
    einschaltet, darf durch das Update keinen Neustart bekommen."""
    sparrow = rpcauth.erzeuge(nodeconfig.WALLET_BENUTZER).rpcauth
    block = nodeconfig.rpc_freigabe_block(HEIMNETZ, NETZ, sparrow)
    assert nodeconfig.rpc_freigabe_block(
        HEIMNETZ, NETZ, sparrow, False) == block
    # Genau so hat 1.12.0 ihn ohne Mining geschrieben.
    assert block.splitlines()[-4:] == [
        "# Ohne diese Zeile bekaemen alle anderen Zugaenge -- die",
        "# Anwendung, LND ueber das Cookie -- mit der Zeile darueber eine",
        "# LEERE Liste.",
        "rpcwhitelistdefault=0"]


@pytest.mark.parametrize("schritte", [
    [HEIMNETZ], [""], [HEIMNETZ, ""], ["", HEIMNETZ, HEIMNETZ]])
def test_das_umschalten_der_freigabe_behaelt_den_socket(schritte):
    conf = _mit_mining()
    for heimnetz in schritte:
        conf = nodeconfig.setze_rpc_freigabe(conf, heimnetz)
    assert nodeconfig.wirksam(conf).count("ipcbind=unix") == 1
    assert nodeconfig.wirksam(conf).count("rpcwhitelistdefault=0") == 1
    assert nodeconfig.setze_rpc_freigabe(conf, schritte[-1]) == conf


def test_einschalten_traegt_den_socket_in_eine_bestehende_datei_ein():
    alt = nodeconfig.baue_bitcoind(nodeconfig.Knoteneinstellungen())
    neu = nodeconfig.setze_rpc_freigabe(alt, "", mining_ipc=True)
    assert nodeconfig.lies_mining_ipc(neu)
    # Sparrow und die Anwendung stehen unveraendert da.
    assert (nodeconfig.lies_wallet_rpcauth(neu)
            == nodeconfig.lies_wallet_rpcauth(alt))
    assert _benutzer(neu) == ["satcortex", "sparrow"]
    assert nodeconfig.setze_rpc_freigabe(neu, "", mining_ipc=True) == neu


def test_der_fruehere_rpc_zugang_verschwindet():
    """Niemand benutzt ihn mehr. Ein Zugang, den niemand braucht, ist eine
    offene Tuer."""
    alt = _wie_1_12(_mit_mining())
    assert nodeconfig.hat_frueheren_mining_zugang(alt)
    assert _benutzer(alt) == ["mining", "satcortex", "sparrow"]
    neu = nodeconfig.setze_rpc_freigabe(alt, HEIMNETZ, mining_ipc=True)
    assert not nodeconfig.hat_frueheren_mining_zugang(neu)
    assert "mining:" not in neu and _benutzer(neu) == ["satcortex", "sparrow"]
    assert neu == nodeconfig.setze_rpc_freigabe(neu, HEIMNETZ)


def test_die_zeile_der_anwendung_ist_nie_der_fruehere_mining_zugang():
    with pytest.raises(ValueError):
        nodeconfig.setze_app_rpcauth(
            _mit_mining(), rpcauth.erzeuge("mining").rpcauth)


# ── Die Datei fuer den Pool ─────────────────────────────────────────────────

def test_die_pool_datei_traegt_was_der_pool_braucht():
    """Die Namen stehen in pool-apps/pool/src/lib/config.rs (sv2-apps,
    Commit e7f6e52c56c9). Jede Zeile hier ist am 01.01.2027 mit dem echten
    Programm gelaufen."""
    d = tomllib.loads(mining.baue_conf(SCHLUESSEL, ADRESSE))
    assert d == {
        "listen_address": "0.0.0.0:3333",
        "monitoring_address": "0.0.0.0:3334",
        "monitoring_cache_refresh_secs": 5,
        "static_private_key": "A" * 50,
        "certificate": "B" * 110,
        "authority_public_key": "9" * 51,
        "pool_signature": "SatoshiCortex",
        "shares_per_minute": 6.0,
        "share_batch_size": 1,
        "coinbase_reward_script": f"addr({ADRESSE})",
        "template_provider_type": {"BitcoinCoreIpc": {
            "network": "mainnet", "data_dir": "/fast/bitcoind",
            "fee_threshold": 1000, "min_interval": 30}},
    }


def test_ohne_adresse_steht_keine_darin_und_keine_fremde():
    """Mit einer Ersatzadresse ginge ein Fund an jemand anderen. Ohne nimmt
    der Pool keinen Miner an, und die Seite sagt warum."""
    conf = mining.baue_conf(SCHLUESSEL)
    assert "coinbase_reward_script" not in tomllib.loads(conf)
    assert "addr(" not in conf


def test_die_pool_datei_ist_bei_gleichen_werten_gleich():
    assert (mining.baue_conf(SCHLUESSEL, ADRESSE, "Mein Pool")
            == mining.baue_conf(SCHLUESSEL, ADRESSE, "Mein Pool"))


@pytest.mark.parametrize("schlecht", [
    f'{ADRESSE})"\ncoinbase_reward_script = "addr(bc1qfremd',
    f"{ADRESSE} ", "bc1q", "addr(x)", ADRESSE + ")", "bc1q" + "x" * 100])
def test_die_pool_datei_nimmt_keine_fremde_zeile_als_adresse(schlecht):
    with pytest.raises(ValueError):
        mining.baue_conf(SCHLUESSEL, schlecht)


def test_ein_schluessel_mit_folgen_kommt_nicht_hinein():
    schlecht = miningschluessel.Poolschluessel('x"\na = 1', "B", "9")
    with pytest.raises(ValueError):
        mining.baue_conf(schlecht, ADRESSE)
    with pytest.raises(ValueError):
        mining.baue_conf(SCHLUESSEL, ADRESSE, netz="main")
    with pytest.raises(ValueError):
        mining.baue_conf(SCHLUESSEL, ADRESSE, knoten_ordner='/x"\ny')


# ── Der eigene Name des Pools ───────────────────────────────────────────────

def _mit_name(name):
    return tomllib.loads(
        mining.baue_conf(SCHLUESSEL, ADRESSE, name))["pool_signature"]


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
    # Eine zweite Zeile waere eine zweite Einstellung -- hier eine fremde
    # Adresse fuer die Belohnung.
    'Pool"\ncoinbase_reward_script = "addr(bc1qfremd)', "Pool\rX=1",
    "Pool # 1", '"Pool"', "'Pool'", "`Pool`", "Pool=1", "$HOME", "Pool\\n",
    "M\u00fcller", "Pool \u26cf", "Pool\x00", "A" * (mining.POOLNAME_MAX + 1),
    None, 7])
def test_ein_name_mit_folgen_wird_abgelehnt(schlecht):
    with pytest.raises(ValueError):
        mining.pruefe_poolname(schlecht)
    with pytest.raises(ValueError):
        _mit_name(schlecht)


# ── Was im Miner steht ──────────────────────────────────────────────────────

@pytest.mark.parametrize("kennung,name,adresse", [
    ("NerdMiner", "NerdMiner", ""),
    ("bitaxe.keller", "bitaxe.keller", ""),
    (f"{ADRESSE}.NerdMiner", "NerdMiner", ADRESSE),
    (ADRESSE, "", ADRESSE),
    (f"sri/solo/{ADRESSE}/Mac/Buero", "Mac/Buero", ADRESSE),
    (f"sri/solo/{ADRESSE}", "", ADRESSE),
    ("sri/donate/NerdMiner", "NerdMiner", ""),
    ("1BoatSLRHtKNngkdXEeobR76b53LETtpyT.a", "a",
     "1BoatSLRHtKNngkdXEeobR76b53LETtpyT"),
    # Ein O, eine 0, ein l: in einer alten Adresse gibt es sie nicht. Genau
    # das ist der Tippfehler, den die Seite melden soll.
    ("1BoatSLRHtKNngkdXEeobR76b53LETt0Ol.a", "a",
     "1BoatSLRHtKNngkdXEeobR76b53LETt0Ol"),
    # Und ein langer Name ist keine Adresse.
    ("MeinNerdMinerImKellerNebenan", "MeinNerdMinerImKellerNebenan", ""),
    ("NerdMinerInDerGarageHinten.2", "NerdMinerInDerGarageHinten.2", ""),
    ("", "", ""), (None, "", ""), ("x\x00\ny", "xy", ""),
    ("A" * 500, "A" * mining.NAME_MAX, "")])
def test_name_und_adresse_kommen_aus_der_kennung(kennung, name, adresse):
    """Die Adresse gehoert nicht in die Geraeteliste: dort steht, wie das
    Geraet heisst."""
    assert mining.teile_kennung(kennung) == {"name": name, "adresse": adresse}


def test_die_schwierigkeit_kommt_aus_dem_ziel():
    # Ziel 0xffff * 2^208 ist Schwierigkeit 1 ("bdiff").
    eins = f"{0xffff * 2 ** 208:064x}"
    assert mining.schwierigkeit_aus_ziel(eins) == pytest.approx(1, rel=1e-4)
    # Gemessen am echten Pool, 01.01.2027: Geraet mit 50 kH/s.
    assert mining.schwierigkeit_aus_ziel(
        "0000218d" + "f" * 56) == pytest.approx(0.0001164, rel=1e-3)
    for unsinn in (None, "", "xyz", "-1", "f" * 65):
        assert mining.schwierigkeit_aus_ziel(unsinn) == 0.0


# ── Die Auskunft des Pools ──────────────────────────────────────────────────

# So antwortet pool_sv2 0.10.0 (gemessen am 01.01.2027, gekuerzt).
KANAL = {"channel_id": 2, "user_identity": "NerdMiner",
         "nominal_hashrate": 50000.0, "stable_hashrate": False,
         "target_hex": "0000218d" + "f" * 56,
         "expected_shares_per_minute": 6.0, "shares_accepted": 4,
         "shares_rejected": 1,
         "shares_rejected_by_reason": {"stale-share": 1},
         "share_work_sum": 0.0004656551131887454,
         "best_diff": 0.0003287634521836251, "blocks_found": 0}


class Antwort:
    def __init__(self, rumpf):
        self.rumpf = rumpf

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False

    def read(self, n=-1):
        return self.rumpf[:n] if n >= 0 else self.rumpf


def _pool(kanaele, **anders):
    """Ein Pool mit je einer Verbindung je Eintrag."""
    gefragt = []

    def oeffne(url, timeout):
        assert url.startswith("http://10.83.33.14:3334/api/v1/")
        pfad = url.split("/api/v1", 1)[1]
        gefragt.append(pfad)
        nackt, _, frage = pfad.partition("?")
        if nackt in anders:
            inhalt = anders[nackt]
            if isinstance(inhalt, Exception):
                raise inhalt
            return Antwort(inhalt if isinstance(inhalt, bytes)
                           else json.dumps(inhalt).encode())
        if nackt == "/state":
            d = {"ready": True, "reason": None, "message": None, "since": 1}
        elif nackt == "/global":
            d = {"server": None, "sv2_clients": {}, "uptime_secs": 111}
        elif nackt == "/clients":
            ab = int(frage.split("offset=")[1].split("&")[0])
            alle = [{"client_id": i + 1} for i in range(len(kanaele))]
            d = {"items": alle[ab:ab + mining.SEITE], "total": len(alle)}
        else:
            i = int(nackt.split("/")[2]) - 1
            d = {"standard_channels": kanaele[i], "extended_channels": []}
        return Antwort(json.dumps(d).encode())

    oeffne.gefragt = gefragt
    return oeffne


def _stand(kanaele, **anders):
    return mining.lies_stand("10.83.33.14", oeffne=_pool(kanaele, **anders))


def test_der_stand_nennt_jedes_geraet_mit_seinen_zaehlern():
    d = _stand([[KANAL], [{**KANAL, "user_identity": f"{ADRESSE}.Mac"}]])
    assert (d["bereit"], d["grund"], d["laufzeit"]) == (True, "", 111)
    assert [k["name"] for k in d["kanaele"]] == ["NerdMiner", "Mac"]
    k = d["kanaele"][0]
    assert k == {"nummer": "1/2", "name": "NerdMiner", "adresse": "",
                 "arbeit": KANAL["share_work_sum"], "angenommen": 4,
                 "abgelehnt": 1, "gruende": {"stale-share": 1},
                 "beste": KANAL["best_diff"], "bloecke": 0,
                 "schwierigkeit": pytest.approx(0.0001164, rel=1e-3)}


def test_extended_kanaele_zaehlen_genauso():
    d = _stand([[]], **{"/clients/1/channels": {
        "standard_channels": [], "extended_channels": [KANAL]}})
    assert [k["name"] for k in d["kanaele"]] == ["NerdMiner"]


def test_mehr_als_eine_seite_geraete():
    viele = mining.SEITE + 5
    d = _stand([[KANAL]] * viele)
    assert len(d["kanaele"]) == viele
    assert len({k["nummer"] for k in d["kanaele"]}) == viele


def test_ein_pool_der_nicht_bereit_ist_nennt_den_grund():
    d = _stand([], **{"/state": {"ready": False, "reason": "not_configured",
                                 "message": "No payout script\x00"}})
    assert d["bereit"] is False
    assert (d["grund"], d["meldung"]) == ("not_configured", "No payout script")


@pytest.mark.parametrize("pfad", ["/state", "/global", "/clients"])
@pytest.mark.parametrize("kaputt", [
    OSError("weg"), b"", b"kein json", [], None, b"x" * (300 * 1024)])
def test_ein_halber_stand_ist_keiner(pfad, kaputt):
    """Sonst saehe es aus, als waeren gerade alle Geraete gegangen."""
    assert _stand([[KANAL]], **{pfad: kaputt}) is None


def test_ein_geraet_das_gerade_geht_haelt_die_anderen_nicht_auf():
    d = _stand([[KANAL], [KANAL]], **{"/clients/1/channels": OSError("404")})
    assert [k["nummer"] for k in d["kanaele"]] == ["2/2"]


@pytest.mark.parametrize("kaputt", [
    None, 7, {}, {"share_work_sum": "nan", "shares_accepted": -3,
                  "best_diff": True, "shares_rejected_by_reason": [1],
                  "user_identity": 7, "target_hex": []}])
def test_ein_seltsamer_kanal_bringt_die_anzeige_nicht_um(kaputt):
    d = _stand([[kaputt, KANAL]])
    assert d["kanaele"][-1]["name"] == "NerdMiner"
    for k in d["kanaele"]:
        assert k["arbeit"] >= 0 and k["angenommen"] >= 0 and k["beste"] >= 0


def test_gefragt_wird_nur_an_einer_ip_adresse():
    with pytest.raises(ValueError):
        mining.lies_stand("pool.example.com", oeffne=_pool([]))


# ── Die Aussicht ────────────────────────────────────────────────────────────

def test_die_aussicht_rechnet_mit_der_schwierigkeit_dieser_node():
    a = mining.aussicht(1e12, 1.5e14)
    versuche = 1.5e14 * 2 ** 32
    assert a["jahre"] == pytest.approx(versuche / 1e12 / 31_557_600)
    assert a["eins_zu"] == pytest.approx(versuche / (1e12 * 600))


@pytest.mark.parametrize("hashrate,schwierigkeit", [
    (0, 1e14), (1e12, 0), (None, 1e14), (1e12, None), (float("nan"), 1)])
def test_ohne_zahlen_keine_aussicht(hashrate, schwierigkeit):
    assert mining.aussicht(hashrate, schwierigkeit) is None
