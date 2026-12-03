import hashlib
import os
import stat
from pathlib import Path

import pytest

from satcortex import services


# ----------------------------------------------------------------- rendern

def test_platzhalter_werden_ersetzt():
    assert services.rendere("a={{EINS}} b={{ZWEI}}", {"EINS": "1", "ZWEI": "2"}) == "a=1 b=2"


def test_rpcauth_mit_dollarzeichen_ueberlebt():
    # Genau daran waere string.Template gescheitert.
    hash_ = "nutzer:abc123$deadbeefcafe"
    ergebnis = services.rendere("rpcauth={{RPCAUTH}}", {"RPCAUTH": hash_})
    assert ergebnis == f"rpcauth={hash_}"


def test_geschweifte_klammern_im_wert_stoeren_nicht():
    # Daran waere str.format gescheitert.
    ergebnis = services.rendere("x={{W}}", {"W": "{nicht: ersetzen}"})
    assert ergebnis == "x={nicht: ersetzen}"


def test_fehlender_wert_meldet_sich_deutlich():
    with pytest.raises(KeyError) as fehler:
        services.rendere("{{DA}} und {{FEHLT}}", {"DA": "x"})
    assert "FEHLT" in str(fehler.value)
    assert "DA" not in str(fehler.value)      # nur das Fehlende wird genannt


def test_derselbe_platzhalter_mehrfach():
    assert services.rendere("{{A}}-{{A}}", {"A": "z"}) == "z-z"


# ------------------------------------------------------------------ ablage

@pytest.fixture
def ablage(tmp_path):
    return services.Konfigurationsablage(str(tmp_path / "config"))


def test_neuer_dienst_ist_unkonfiguriert(ablage):
    assert ablage.status("bitcoind").zustand is services.Zustand.UNKONFIGURIERT


def test_geschrieben_aber_nicht_freigegeben_heisst_wartet(ablage):
    ablage.schreibe("bitcoind", "inhalt")
    assert ablage.status("bitcoind").zustand is services.Zustand.WARTET


def test_nach_freigabe_laeuft_der_dienst(ablage):
    ablage.schreibe("bitcoind", "inhalt")
    ablage.gib_frei("bitcoind")
    assert ablage.status("bitcoind").zustand is services.Zustand.FREIGEGEBEN


def test_sperren_nimmt_die_freigabe_zurueck(ablage):
    ablage.schreibe("bitcoind", "inhalt")
    ablage.gib_frei("bitcoind")
    ablage.sperre("bitcoind")
    assert ablage.status("bitcoind").zustand is services.Zustand.WARTET
    ablage.sperre("bitcoind")          # zweimal darf nicht scheitern


def test_pruefsumme_entspricht_dem_inhalt(ablage):
    ablage.schreibe("tor", "hallo")
    erwartet = hashlib.sha256(b"hallo").hexdigest()
    assert ablage.pruefsumme("tor") == erwartet


def test_pruefsumme_aendert_sich_mit_dem_inhalt(ablage):
    a = ablage.schreibe("tor", "eins")
    b = ablage.schreibe("tor", "zwei")
    assert a != b


def test_schreiben_hinterlaesst_keine_temporaeren_reste(ablage):
    ablage.schreibe("lnd", "x" * 10000)
    dateien = sorted(p.name for p in Path(ablage.pfad).iterdir())
    assert dateien == ["lnd.conf"]      # kein .tmp uebrig geblieben


@pytest.fixture
def umask():
    """Die umask fuer einen Test setzen -- und danach zuruecknehmen."""
    alte = []

    def setzen(wert):
        alte.append(os.umask(wert))

    yield setzen
    for wert in reversed(alte):
        os.umask(wert)


def test_die_konfiguration_ist_nie_breiter_lesbar_als_0640(ablage, umask,
                                                           monkeypatch):
    """DURCHSICHT VOM 02.12.2026: in bitcoind.conf steht die rpcauth-Zeile.
    Die Zwischendatei entstand mit write_text -- also mit 0666 & ~umask -- und
    trug ihren Inhalt, BEVOR chmod sie auf 0640 brachte. Derselbe Fehler, den
    der 15.11.2026 bei den Geheimnissen behoben hatte; hier war er stehen
    geblieben. Gemessen wird, welche Rechte die Datei hat, waehrend der Inhalt
    schon drinsteht: bei jedem chmod und beim Umbenennen."""
    gesehen = []
    echt_chmod, echt_replace = os.chmod, os.replace

    def chmod(pfad, modus, *a, **k):
        gesehen.append(stat.S_IMODE(os.stat(pfad).st_mode))
        return echt_chmod(pfad, modus, *a, **k)

    def replace(quelle, ziel, *a, **k):
        gesehen.append(stat.S_IMODE(os.stat(quelle).st_mode))
        return echt_replace(quelle, ziel, *a, **k)

    monkeypatch.setattr(os, "chmod", chmod)
    monkeypatch.setattr(os, "replace", replace)
    umask(0)                         # der schlimmste Fall: nichts wird weggenommen
    ablage.schreibe("bitcoind", "rpcauth=nutzer:salz$hash\n")
    assert gesehen, "die Messung hat nichts gesehen"
    assert all(m & ~0o640 == 0 for m in gesehen), [oct(m) for m in gesehen]
    assert stat.S_IMODE(os.stat(Path(ablage.pfad) / "bitcoind.conf")
                        .st_mode) == 0o640


def test_auch_unter_strenger_umask_bleibt_die_konfiguration_0640(ablage, umask):
    """Die Gruppe liest weiter mit -- wie vorher, als chmod sie dazugab."""
    umask(0o077)
    ablage.schreibe("lnd", "inhalt")
    assert stat.S_IMODE(os.stat(Path(ablage.pfad) / "lnd.conf")
                        .st_mode) == 0o640


def test_alle_liefert_jeden_dienst(ablage):
    ablage.schreibe("bitcoind", "a")
    ablage.gib_frei("bitcoind")
    ergebnis = ablage.alle(["bitcoind", "lnd", "tor"])
    zustaende = {d["name"]: d["zustand"] for d in ergebnis}
    assert zustaende == {
        "bitcoind": "freigegeben",
        "lnd": "unkonfiguriert",
        "tor": "unkonfiguriert",
    }
