"""Ziffern, die keine ASCII-Ziffern sind.

DIE DURCHSICHT VOM 02.12.2026: str.isdigit() sagt Ja zu weit mehr als 0-9 --
zu "²" und "³", zu arabisch-indischen Ziffern "١٢٣", zu Ziffern aus gut
fuenfzig anderen Schriften. Danach geschah an fuenf Stellen zweierlei:

  * int() kennt "²" NICHT -- es wirft ValueError. Beim Schliessen eines
    Kanals (hinter der PIN) wurde daraus ein 500, bei der PIN ein Satz
    aus Pythons Innereien als Meldung, beim Zerlegen einer Turmadresse ein
    Absturz der Pruefung.
  * int() kennt "١" sehr wohl -- als 1. Dann ging ein Kanalpunkt mit
    fremder Ziffer an LND, und eine PIN aus arabisch-indischen Ziffern
    wurde angelegt, die auf einer gewoehnlichen Tastatur niemand mehr
    eintippen kann.

Jeder Test hier war ROT gegen den alten Code.
"""
import pytest

from satcortex import auth, erreichbar, lnd, netz

PUNKT_TXID = "ab" * 32
KENNUNG = "02" + "ab" * 32


class _Niemand:
    """Ein Knoten, den nichts erreichen darf."""

    def __init__(self):
        self.gefragt = []

    def strom(self, pfad, *a, **k):
        self.gefragt.append(pfad)
        return iter(())

    def frage(self, pfad, *a, **k):
        self.gefragt.append(pfad)
        return {}

    def __getattr__(self, name):
        raise AssertionError(f"LND darf nicht gefragt werden ({name})")


@pytest.mark.parametrize("ausgang", ["²", "١", "0²", "٣"])
def test_ein_kanalpunkt_mit_fremder_ziffer_erreicht_lnd_nicht(ausgang):
    knoten = _Niemand()
    with pytest.raises(lnd.LndFehler):
        lnd.kanal_schliessen(knoten, f"{PUNKT_TXID}:{ausgang}", 5)
    assert knoten.gefragt == []


@pytest.mark.parametrize("nummer", ["²", "١٢٣", "12³"])
def test_ein_ausgangskanal_mit_fremder_ziffer_erzeugt_keine_rechnung(nummer):
    knoten = _Niemand()
    with pytest.raises(lnd.LndFehler):
        lnd.umschichten(knoten, nummer, KENNUNG, 50_000, 100)
    assert knoten.gefragt == []


@pytest.mark.parametrize("pin", ["²²²²²1", "٣٨٢٩١٧", "38291٧"])
def test_eine_pin_besteht_nur_aus_ziffern_von_0_bis_9(pin):
    with pytest.raises(ValueError, match="^pin_nur_ziffern$"):
        auth.pruefe_pin(pin)


def test_eine_gewoehnliche_pin_geht_weiter_durch():
    assert auth.pruefe_pin(" 382917 ") == "382917"


@pytest.mark.parametrize("eintrag", ["abc.onion:²", "203.0.113.7:١٢",
                                     "[2001:db8::1]:²"])
def test_eine_adresse_mit_fremder_ziffer_im_port_nimmt_den_standardport(
        eintrag):
    _wirt, port = erreichbar.zerlege(eintrag, 9911)
    assert port == 9911


@pytest.mark.parametrize("wert", ["10.²1.0", "10.21.٣"])
def test_ein_netz_praefix_mit_fremder_ziffer_wird_klar_abgewiesen(wert):
    with pytest.raises(ValueError, match="Ungueltige Stelle"):
        netz.pruefe_praefix(wert)
