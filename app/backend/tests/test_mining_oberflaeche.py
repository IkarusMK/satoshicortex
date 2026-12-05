"""Die Mining-Seite der Oberflaeche (seit 1.9.0).

Was hier steht, liest jemand ab und tippt es in einen Miner -- oder glaubt
es ueber seine Chancen. Beides muss stimmen: die Feldnamen so, wie der
NerdMiner sie zeigt, die Zahlen in Einheiten, die man lesen kann, und kein
Geraetename als HTML.
"""
import json
import re

import pytest

from test_oberflaeche import (_block, _funktionen_ausfuehren,  # noqa: F401
                              _ohne_js_kommentare, html, js)

HILFEN = ["miOrt", "miLeistung", "miZahl", "miIstIp"]


@pytest.mark.parametrize("sprache,erwartet", [
    ("de", ["0 H/s", "999 H/s", "78 kH/s", "512 MH/s", "1,23 TH/s",
            "7,8 PH/s"]),
    ("en", ["0 H/s", "999 H/s", "78 kH/s", "512 MH/s", "1.23 TH/s",
            "7.8 PH/s"]),
])
def test_die_leistung_steht_in_lesbaren_einheiten(js, sprache, erwartet):
    """Ein NerdMiner macht rund 78 kH/s, eine Bitaxe ein TH/s -- und
    niemand liest 78000 oder 1230000000000 auf einen Blick."""
    ergebnis = _funktionen_ausfuehren(
        js, HILFEN,
        "[0, 999, 78000, 512e6, 1.234e12, 7.8e15].map(miLeistung)",
        vorspann=f"let LANG = {json.dumps(sprache)};")
    assert ergebnis == erwartet


@pytest.mark.parametrize("sprache,erwartet", [
    # Mit geschuetztem Leerzeichen: "260 Mrd." bricht nicht um.
    ("de", ["0", "0,000523", "0,523", "260\u00a0Mrd.", "13.700\u00a0Bio."]),
    ("en", ["0", "0.000523", "0.523", "260B", "13,700T"]),
])
def test_kleine_und_riesige_zahlen_bleiben_kurz(js, sprache, erwartet):
    """Der beste Share eines NerdMiners liegt unter 1, die Jahre bis zu
    seinem Block bei Hunderten Milliarden. Beides auf drei Stellen."""
    ergebnis = _funktionen_ausfuehren(
        js, HILFEN, "[0, 0.000523, 0.5234, 2.6e11, 1.37e16].map(miZahl)",
        vorspann=f"let LANG = {json.dumps(sprache)};")
    assert ergebnis == erwartet


def test_ein_name_statt_einer_ip_wird_erkannt(js):
    """Ein NerdMiner loest Namen im Heimnetz nicht immer auf -- steht dort
    ein Name, raet die Seite zur IP."""
    ergebnis = _funktionen_ausfuehren(
        js, HILFEN,
        '["192.168.1.20", "fd00::12", "nas.fritz.box", "nas", "nas.local"]'
        ".map(miIstIp)", vorspann='let LANG = "de";')
    assert ergebnis == [True, True, False, False, False]


def test_die_felder_heissen_wie_im_nerdminer(js):
    """So stehen sie im Einrichtungsportal (src/wManager.cpp, NerdMiner
    v1.8.3) -- englisch, in jeder Sprache. Eine Uebersetzung hier hiesse,
    ein Feld zu suchen, das es so nicht gibt."""
    for konstante, text in [("MI_FELD_POOL", "Pool url"),
                            ("MI_FELD_PORT", "Pool port"),
                            ("MI_FELD_PASSWORT", "Pool password"),
                            ("MI_FELD_ADRESSE", "Your BTC address")]:
        assert f'const {konstante} = "{text}";' in js


def test_der_name_eines_geraets_wird_nie_als_html_gesetzt(js):
    """Den Namen sendet das Geraet selbst (mining.subscribe). Er geht ueber
    zeile() als Text auf die Seite."""
    for name in ("miStand", "miWerte", "zeichneMining"):
        teil = _ohne_js_kommentare(_block(js, f"function {name}("))
        assert "innerHTML" not in teil and "insertAdjacentHTML" not in teil


def test_die_seite_ist_erreichbar_und_laedt_beim_oeffnen(js, html):
    assert 'data-ansicht="mining"' in html
    assert html.count('<section data-ansicht="mining"') == 1
    wechsel = _ohne_js_kommentare(_block(js, "function zeigeAnsicht("))
    assert 'if (name === "mining") miningLaden();' in wechsel


def test_nachgesehen_wird_nur_bei_offenem_reiter(js):
    """Kein Takt im Hintergrund: der Dienst haelt seine Auskunft ohnehin
    eine Minute, und ein verlassener Reiter braucht keine."""
    laden = _ohne_js_kommentare(_block(js, "async function miningLaden("))
    assert 'ANSICHT === "mining"' in laden
    assert "clearTimeout(MI_TAKT)" in laden
    # Wer den Reiter verlaesst, nimmt den Takt mit -- sonst fragte er noch
    # einmal nach (gefunden im Review am 05.12.2026).
    wechsel = _ohne_js_kommentare(_block(js, "function zeigeAnsicht("))
    assert re.search(r'if \(name === "mining"\) miningLaden\(\);\s*'
                     r'else clearTimeout\(MI_TAKT\);', wechsel)


def test_die_adresse_der_nas_ist_dieselbe_wie_bei_electrum(js):
    """Eine Stelle fuer beide Karten -- wer sie bei Electrum eingetragen
    hat, muss es hier nicht noch einmal."""
    werte = _ohne_js_kommentare(_block(js, "function miWerte("))
    assert "elHeimHost(d.heimnetz_host, location.hostname)" in werte
    speichern = _ohne_js_kommentare(
        _block(js, "async function miningHostSpeichern("))
    assert 'api("/electrum/heimnetz", "POST"' in speichern


def test_die_meldung_der_alten_compose_hat_einen_text(js, html):
    """Das Backend schickt compose_ohne_mining als Meldung (409), und die
    Seite zeigt denselben Text als Hinweis."""
    assert js.count("compose_ohne_mining:") == 2
    assert 'data-i18n="compose_ohne_mining"' in html


def test_auf_eine_abgekuerzte_zahl_folgt_kein_punkt(js):
    """miZahl schreibt "13.700 Bio." -- am Satzende stand dort "Bio.."
    (gesehen am 05.12.2026 mit Beispieldaten). Keine Zahl der Aussicht
    steht darum direkt vor einem Punkt."""
    texte = re.findall(r'mi_aussicht: "([^"]*)"', js)
    assert len(texte) == 2
    for text in texte:
        assert "}." not in text, text
