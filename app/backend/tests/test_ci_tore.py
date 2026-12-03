"""Was die Pruefungen der CI wirklich pruefen.

Zwei Befunde der Durchsicht vom 02.12.2026, beide in den Workflows:

  * hadolint und dclint liefen als "latest" -- ein fremdes Abbild, das sich
    jederzeit unter demselben Namen aendern kann, entschied ueber Gruen und
    Rot. Jetzt mit Fassung UND Pruefsumme, und Renovate kennt beide Stellen.
  * Das Release-Tor in images.yml liess die Tests gegen einen echten Knoten
    still aus: dort fehlte Bitcoin Core, also wurden sie uebersprungen. Ein
    Release entstand so aus einem Lauf, der die halbe Wallet-Pruefung nie
    gesehen hatte.

Jeder Test hier war ROT gegen den alten Stand.
"""
import json
import re
from pathlib import Path

import pytest
import yaml

WURZEL = Path(__file__).resolve().parents[3]
CHECK = WURZEL / ".github" / "workflows" / "check.yml"
IMAGES = WURZEL / ".github" / "workflows" / "images.yml"
PRUEFEN = WURZEL / "tools" / "pruefen.sh"
RENOVATE = WURZEL / "renovate.json"

WERKZEUGE = ("hadolint/hadolint", "zavoloklom/dclint")
FEST = re.compile(r"(?P<name>[a-z0-9./-]+):(?P<fassung>[^\s@\"]+)"
                  r"@(?P<summe>sha256:[0-9a-f]{64})")


def _zeilen_mit_werkzeug(pfad):
    return [z for z in pfad.read_text(encoding="utf-8").splitlines()
            if any(w in z for w in WERKZEUGE)
            and not z.lstrip().startswith("#")]


@pytest.mark.parametrize("pfad", [CHECK, PRUEFEN], ids=["check.yml",
                                                        "pruefen.sh"])
def test_die_pruefwerkzeuge_sind_festgenagelt(pfad):
    zeilen = _zeilen_mit_werkzeug(pfad)
    gefunden = {m.group("name") for z in zeilen for m in FEST.finditer(z)}
    assert gefunden == set(WERKZEUGE), zeilen
    for zeile in zeilen:
        assert FEST.search(zeile), f"ohne Fassung und Pruefsumme: {zeile}"


def _renovate_findet(pfad):
    """Die Muster aus renovate.json auf eine Datei angewandt -- wie Renovate.

    Renovate schreibt benannte Gruppen als (?<name>...), Python als
    (?P<name>...). Sonst ist es dasselbe Muster.
    """
    konf = json.loads(RENOVATE.read_text(encoding="utf-8"))
    rel = "/" + str(pfad.relative_to(WURZEL))
    funde = []
    for m in konf.get("customManagers") or []:
        dateien = [re.compile(p.strip("/")) for p in m["managerFilePatterns"]]
        if not any(d.search(rel.lstrip("/")) for d in dateien):
            continue
        for muster in m["matchStrings"]:
            muster = muster.replace("(?<", "(?P<")
            text = pfad.read_text(encoding="utf-8")
            funde += [t.groupdict() for t in re.finditer(muster, text)]
    return funde


@pytest.mark.parametrize("pfad", [CHECK, PRUEFEN], ids=["check.yml",
                                                        "pruefen.sh"])
def test_renovate_sieht_beide_werkzeuge(pfad):
    """Ein festgenageltes Werkzeug, das niemand nachzieht, veraltet still."""
    funde = _renovate_findet(pfad)
    assert {f.get("depName") for f in funde} == set(WERKZEUGE), funde
    for f in funde:
        assert f.get("datasource") == "docker"
        assert f.get("currentValue") and f.get("currentDigest", "").startswith(
            "sha256:")


def test_beide_stellen_nennen_dieselbe_fassung():
    def fassungen(pfad):
        return {m.group("name"): m.group(0) for z in _zeilen_mit_werkzeug(pfad)
                for m in FEST.finditer(z)}
    assert fassungen(CHECK) == fassungen(PRUEFEN)


def _schritte(pfad, auftrag):
    return yaml.safe_load(pfad.read_text(encoding="utf-8"))["jobs"][auftrag][
        "steps"]


def _core_schritt(schritte):
    for nr, s in enumerate(schritte):
        if "tools/core_fuer_tests.sh" in (s.get("run") or ""):
            return nr, s
    return None, None


def _pytest_schritt(schritte):
    for nr, s in enumerate(schritte):
        if (s.get("run") or "").lstrip().startswith("pytest"):
            return nr
    return None


def test_das_release_tor_prueft_gegen_einen_echten_knoten():
    schritte = _schritte(IMAGES, "test")
    core, schritt = _core_schritt(schritte)
    assert schritt is not None, "images.yml holt Bitcoin Core nicht"
    pytest_nr = _pytest_schritt(schritte)
    assert pytest_nr is not None and core < pytest_nr
    assert "SATCORTEX_BITCOIND" in schritt["run"]


def test_das_release_tor_holt_core_genau_wie_die_pruefung():
    """Zwei Stellen, ein Schritt: laufen sie auseinander, prueft das
    Release-Tor gegen einen anderen Knoten als jede Pull-Anfrage."""
    _, im_tor = _core_schritt(_schritte(IMAGES, "test"))
    _, in_check = _core_schritt(_schritte(CHECK, "code"))
    assert im_tor == in_check
