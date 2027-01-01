"""Die Schluessel des Pools: einmal erzeugt, nachpruefbar, nie im Protokoll."""
import hashlib
import json

import pytest

from satcortex import miningschluessel as ms
from satcortex import services

# BIP 340, test-vectors.csv, Zeilen 0 bis 3.
VEKTOREN = [
    ("3", "00" * 32, "00" * 32,
     "E907831F80848D1069A5371B402410364BDF1C5F8307B0084C55F1CE2DCA8215"
     "25F66A4A85EA8B71E482A74F382D2CE5EBEEE8FDB2172F477DF4900D310536C0"),
    ("B7E151628AED2A6ABF7158809CF4F3C762E7160F38B4DA56A784D9045190CFEF",
     "00" * 31 + "01",
     "243F6A8885A308D313198A2E03707344A4093822299F31D0082EFA98EC4E6C89",
     "6896BD60EEAE296DB48A229FF71DFE071BDE413E6D43F917DC8DCF8C78DE3341"
     "8906D11AC976ABCCB20B091292BFF4EA897EFCB639EA871CFA95F6DE339E4B0A"),
    ("C90FDAA22168C234C4C6628B80DC1CD129024E088A67CC74020BBEA63B14E5C9",
     "C87AA53824B4D7AE2EB035A2B5BBBCCC080E76CDC6D1692C4B0B62D798E6D906",
     "7E2D58D8B3BCDF1ABADEC7829054F90DDA9805AAB56C77333024B9D0A508B75C",
     "5831AAEED7B44BB74E5EAB94BA9D4294C49BCF2A60728D8B4C200F50DD313C1B"
     "AB745879A5AD954A72C45A91C3A51D3C7ADEA98D82F8481E0E1E03674A6F3FB7"),
    ("0B432B2677937381AEF05BB02A66ECD012773062CF3FA2549E44F58ED2401710",
     "FF" * 32, "FF" * 32,
     "7EB0509757E246F19449885651611CB965ECC1A187DD51B64FDA1EDC9637D5EC"
     "97582B9CB13DB3933705B32BA982AF5AF25FD78881EBB32771FC5922EFC66EA3"),
]


@pytest.fixture
def ablage(tmp_path):
    return services.Konfigurationsablage(str(tmp_path))


@pytest.mark.parametrize("geheim, zusatz, nachricht, erwartet", VEKTOREN)
def test_die_unterschrift_stimmt_mit_bip_340_ueberein(geheim, zusatz,
                                                      nachricht, erwartet):
    assert ms.unterschreibe(
        int(geheim, 16), bytes.fromhex(nachricht),
        bytes.fromhex(zusatz)).hex().upper() == erwartet


def _base58(text):
    """Unabhaengig vom Code darunter: die Gegenrichtung."""
    zahl = 0
    for z in text:
        zahl = zahl * 58 + ms._BASE58.index(z)
    roh = zahl.to_bytes((zahl.bit_length() + 7) // 8, "big")
    roh = b"\0" * (len(text) - len(text.lstrip("1"))) + roh
    daten, summe = roh[:-4], roh[-4:]
    assert hashlib.sha256(hashlib.sha256(daten).digest()).digest()[:4] == summe
    return daten


def test_die_formen_sind_die_der_spezifikation(ablage):
    s = ms.hole_oder_erzeuge(ablage)
    oeffentlich = _base58(s.oeffentlich)
    assert len(oeffentlich) == 34 and oeffentlich[:2] == b"\x01\x00"
    assert len(_base58(s.dienst_geheim)) == 32
    zertifikat = _base58(s.zertifikat)
    assert len(zertifikat) == 74 and zertifikat[:2] == b"\0\0"
    assert int.from_bytes(zertifikat[2:6], "little") == 1767225600
    # Vor dem Ueberlauf von 32 Bit mit Vorzeichen: manche Firmware zaehlt so.
    assert int.from_bytes(zertifikat[6:10], "little") < 2 ** 31


def test_der_schluessel_bleibt_ueber_neustart_und_update_derselbe(tmp_path):
    """Aendert er sich, lehnt jeder Miner den Pool ab."""
    erster = ms.hole_oder_erzeuge(services.Konfigurationsablage(str(tmp_path)))
    spaeter = services.Konfigurationsablage(str(tmp_path))
    assert ms.hole_oder_erzeuge(spaeter) == erster
    assert ms.hole(spaeter) == erster


def test_nachsehen_legt_nichts_an(ablage, tmp_path):
    assert ms.hole(ablage) is None
    assert list(tmp_path.iterdir()) == []


def test_zwei_anlagen_haben_zwei_schluessel(tmp_path):
    a, b = (ms.hole_oder_erzeuge(services.Konfigurationsablage(
        str(tmp_path / name))) for name in ("a", "b"))
    assert a.oeffentlich != b.oeffentlich
    assert a.dienst_geheim != b.dienst_geheim


@pytest.mark.parametrize("kaputt", [
    {"autoritaet": "0", "dienst": "1"}, {"autoritaet": "xyz", "dienst": "1"},
    {"autoritaet": f"{ms._N:x}", "dienst": "1"}, {}])
def test_eine_kaputte_datei_bringt_keinen_neuen_schluessel(ablage, kaputt):
    """Still einen neuen zu machen hiesse: jeder Miner lehnt den Pool ab, und
    niemand weiss, warum."""
    ablage.schreibe_geheim(ms.GEHEIMNIS, kaputt)
    with pytest.raises((ValueError, KeyError)):
        ms.hole_oder_erzeuge(ablage)
    assert ablage.lies_geheim(ms.GEHEIMNIS) == kaputt


def test_die_geheimnisse_stehen_nur_in_der_privaten_datei(ablage, tmp_path):
    s = ms.hole_oder_erzeuge(ablage)
    datei = tmp_path / f"{ms.GEHEIMNIS}.geheim.json"
    assert datei.stat().st_mode & 0o777 == 0o600
    geheim = json.loads(datei.read_text())
    sichtbar = f"{s!r} {s}"
    assert s.oeffentlich in sichtbar
    for wert in (s.dienst_geheim, geheim["autoritaet"], geheim["dienst"]):
        assert wert not in sichtbar
