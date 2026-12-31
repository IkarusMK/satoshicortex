"""Die Mining-Seite der Oberflaeche (seit 1.9.0).

Was hier steht, liest jemand ab und tippt es in einen Miner -- oder glaubt
es ueber seine Chancen. Beides muss stimmen: die Feldnamen so, wie der
NerdMiner sie zeigt, die Zahlen in Einheiten, die man lesen kann, und kein
Geraetename als HTML.
"""
import json
import re

import pytest

from satcortex import mining
from test_oberflaeche import (_block, _funktionen_ausfuehren,  # noqa: F401
                              _ohne_js_kommentare, html, js)

HILFEN = ["miStufe", "miOrt", "miLeistung", "miZahl", "miIstIp"]
MESSUNG = """const TEXTE = {mi_wird_gemessen: "wird gemessen",
  mi_noch_ungemessen: "{leistung}, {anzahl} offen"};
const t = (k, w = {}) => TEXTE[k].replace(/{(\\w+)}/g, (_, n) => w[n]);
const zahl = String; let LANG = "de";"""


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


def test_ohne_messung_steht_da_keine_leistung(js):
    """BEFUND VOM 31.12.2026: in den ersten Minuten stand dort eine Zahl, die
    fast um die Haelfte zu hoch war. Jetzt steht dort, dass gemessen wird --
    auch in der Summe, wenn ein Geraet darin noch fehlt."""
    ergebnis = _funktionen_ausfuehren(
        js, HILFEN + ["miMessung"],
        "[[0, 1], [50.3e6, 0], [50e6, 2]].map((x) => miMessung(...x))",
        vorspann=MESSUNG)
    assert ergebnis == ["wird gemessen", "50,3 MH/s", "50 MH/s, 2 offen"]


def test_die_zeilen_ergeben_zusammen_die_angezeigte_summe(js):
    """Wer die Zeilen im Kopf addiert, kommt auf die Summe darueber."""
    teile, summe = _funktionen_ausfuehren(
        js, HILFEN, "[[52.2e6, 310e3].map(miLeistung), "
                    "miLeistung(52.2e6 + 310e3)]",
        vorspann='let LANG = "de";')
    assert teile == ["52,2 MH/s", "310 kH/s"]
    assert summe == "52,5 MH/s"


def test_die_seite_sagt_dass_die_leistung_geschaetzt_ist(js, html):
    """SatoshiCortex sieht nur Shares. Der Miner zaehlt selbst mit und weiss
    es genauer -- das gehoert neben eine Zahl, die davon abweicht."""
    assert 'id="mi-geschaetzt" data-i18n="mi_geschaetzt"' in html
    assert js.count("mi_geschaetzt:") == 2
    stand = _ohne_js_kommentare(_block(js, "function miStand("))
    assert '$("#mi-geschaetzt").classList.toggle("hidden"' in stand


# ── Der eigene Pool: Name, Verlauf, Geraete (31.12.2026) ────────────────────

LISTE = """const TEXTE = {mi_wird_gemessen: "wird gemessen",
  mi_noch_ungemessen: "{leistung}, {anzahl} offen", mi_weg: "weg",
  mi_gerade_eben: "gerade eben", dauer_min: "{n} Minuten",
  dauer_std: "{n} Stunden", kurs_vor: "vor {spanne}"};
const t = (k, w = {}) => TEXTE[k].replace(/{(\\w+)}/g, (_, n) => w[n]);
const zahl = String; let LANG = "de";"""
ZEILE = ["miMessung", "miSchnitt", "miZuletzt", "miGeraet"]


def test_eine_zeile_der_geraeteliste(js):
    zeilen = _funktionen_ausfuehren(js, HILFEN + ZEILE, """[
      {name: "cpuminer", platz: "attic", anzahl: 1, ungemessen: 0,
       hashrate: 50.1e6, schnitt: 31.8e6, beste: 62.1, zuletzt: 9960},
      {name: "NerdMiner", platz: "", anzahl: 2, ungemessen: 1,
       hashrate: 310e3, schnitt: null, beste: 0, zuletzt: null},
      {name: "bitaxe", platz: "", anzahl: 0, ungemessen: 0, hashrate: 0,
       schnitt: 0, beste: 5, zuletzt: 10000 - 3 * 3600}
    ].map((a) => miGeraet(a, 10000).map(([text]) => text))""", vorspann=LISTE)
    assert zeilen == [
        ["cpuminer · attic", "50,1 MH/s", "31,8 MH/s", "62,1", "gerade eben"],
        # Kein Schnitt und kein Share ist etwas anderes als eine Null.
        ["NerdMiner (2×)", "310 kH/s, 1 offen", "—", "—", "—"],
        ["bitaxe", "weg", "0 H/s", "5", "vor 3 Stunden"]]


def test_der_letzte_share_taeuscht_keine_sekunden_vor(js):
    """Der Dienst schreibt hoechstens einmal in der Minute mit. Auf die
    Sekunde genau waere erfunden -- und mit einer Uhr, die nachgeht, stuende
    dort eine Zeit in der Zukunft."""
    texte = _funktionen_ausfuehren(
        js, ZEILE[2:3], "[-90, 5, 130, 200, 3600, 7199, 7200, 86000]"
                        ".map((s) => miZuletzt(1e6 - s, 1e6))", vorspann=LISTE)
    assert texte == ["gerade eben"] * 3 + [
        "vor 3 Minuten", "vor 60 Minuten", "vor 2 Stunden", "vor 2 Stunden",
        "vor 24 Stunden"]


def test_der_tag_hat_zehn_minuten_je_punkt_die_woche_eine_stunde(js):
    # Vier Tage zu je 144 Abschnitten; der Wert ist die Nummer des Abschnitts.
    tag, woche = _funktionen_ausfuehren(js, ["miPunkte"], """[24, 168].map(
      (h) => miPunkte({ab: 600000, schritt: 600,
        werte: Array.from({length: 4 * 144}, (_, i) => i)}, h))""")
    ende = 600000 + 4 * 144 * 600
    assert (tag["ab"], tag["ende"]) == (ende - 86400, ende)
    assert [p["wert"] for p in tag["punkte"]] == list(range(3 * 144, 4 * 144))
    # Die Woche ist erst halb voll: links bleibt Platz, die Linie faengt dort
    # an, wo die Aufzeichnung anfaengt.
    assert woche["ab"] == ende - 7 * 86400
    assert len(woche["punkte"]) == 4 * 24
    assert woche["punkte"][0] == {"von": 600000, "bis": 603600, "wert": 2.5}
    assert woche["punkte"][-1]["bis"] == ende


def test_eine_pause_zieht_das_bild_auf_null(js):
    punkte = _funktionen_ausfuehren(js, ["miPunkte"], """miPunkte({ab: 0,
      schritt: 600, werte: [5, 5, 0, 0, 5]}, 24).punkte.map((p) => p.wert)""")
    assert punkte == [5, 5, 0, 0, 5]


def test_die_zeitachse_zaehlt_volle_stunden_und_tage(js):
    tag, handy, woche = _funktionen_ausfuehren(
        js, ["miOrt", "miZeitmarken"], """[[24, 900], [24, 320], [168, 900]].map(
          ([h, b]) => { const ende = new Date(2026, 11, 31, 16, 10) / 1000;
            return miZeitmarken(ende - h * 3600, ende, h, b)
              .map((m) => m.text); })""", vorspann='let LANG = "de";')
    assert tag == ["18:00", "21:00", "00:00", "03:00", "06:00", "09:00",
                   "12:00", "15:00"]
    assert handy == ["18:00", "00:00", "06:00", "12:00"]
    assert woche == ["Fr", "Sa", "So", "Mo", "Di", "Mi", "Do"]


def test_auf_englisch_ist_die_uhrzeit_kurz(js):
    """Am 31.12.2026 auf 320 Punkten Breite angesehen: "12:00 AM", "06:00 AM"
    und "12:00 PM" liefen ineinander."""
    texte = _funktionen_ausfuehren(
        js, ["miOrt", "miZeitmarken"], """((ende) =>
          miZeitmarken(ende - 86400, ende, 24, 320).map((m) => m.text)
        )(new Date(2026, 11, 31, 16, 10) / 1000)""", vorspann='let LANG = "en";')
    # ICU setzt vor AM/PM ein schmales, geschuetztes Leerzeichen.
    assert [re.sub(r"\s", " ", x) for x in texte] == [
        "6 PM", "12 AM", "6 AM", "12 PM"]


# Gerade so viel Browser, wie das Zeichnen braucht.
BROWSER = """
const TEXTE = {mi_verlauf_bild: "zuletzt {zuletzt}, hoch {hoch}, tief {tief}",
  mi_punkt: "{zeit}: {leistung}", mi_verlauf_stunden: "ruhe",
  mi_verlauf_leer: "leer"};
const t = (k, w = {}) => TEXTE[k].replace(/{(\\w+)}/g, (_, n) => w[n]);
let LANG = "de", MI_STUNDEN = 24, MI_BILD = null, MI_DATEN = null;
const MI_HOEHE = 220, MI_RAND = {oben: 24, unten: 26, links: 44, rechts: 10};
const document = {activeElement: null};
const neu = (merkmale = {}) => ({merkmale, kinder: [], text: "",
  clientWidth: 900,
  append(...k) { this.kinder.push(...k); },
  setAttribute(k, v) { this.merkmale[k] = v; },
  querySelector() { return this.kinder[1]; },
  focus() { document.activeElement = this; },
  get textContent() { return this.text; },
  set textContent(x) { this.text = x;
    // Wer aus der Seite faellt, verliert auch den Tastaturfokus.
    if (this.kinder.includes(document.activeElement))
      document.activeElement = null;
    this.kinder = []; }});
const teile = {"#mi-verlauf": neu(), "#mi-ablesen": neu()};
const $ = (s) => teile[s], $$ = () => [];
const kursEl = (_, m) => neu({...m}), kursStufe = (h) => h / 4;
const hinweis = (x) => ({...neu(), text: x});
const verlauf = (werte, ab = 1.7e9) => {
  MI_DATEN = {verlauf: {ab, schritt: 600, werte}}; zeichneMiVerlauf(); };
"""
BILD = ["miStufe", "miOrt", "miLeistung", "miPunkte", "miZeitmarken",
        "miPunktText", "miAblesenAus", "miAblesen", "zeichneMiVerlauf"]


def test_ein_neuer_punkt_wirft_niemanden_aus_dem_bild(js):
    """Durchsicht vom 31.12.2026: alle zehn Minuten entstand das Bild neu. Wer
    mit den Pfeiltasten ablas, stand danach am Anfang der Seite."""
    vorher, nachher, fokus = _funktionen_ausfuehren(js, BILD, """(() => {
      verlauf([1e6, 2e6, 3e6]); MI_BILD.svg.focus(); miAblesen(1);
      const vorher = teile["#mi-ablesen"].text;
      verlauf([1e6, 2e6, 3e6, 4e6]);
      return [vorher, teile["#mi-ablesen"].text,
        document.activeElement === MI_BILD.svg]; })()""", vorspann=BROWSER)
    assert vorher.endswith(": 2 MH/s")
    assert (nachher, fokus) == (vorher, True)


def test_das_neue_bild_nimmt_den_fokus_nicht_von_woanders(js):
    ruhe, fokus = _funktionen_ausfuehren(js, BILD, """(() => {
      verlauf([1e6, 2e6]); verlauf([1e6, 2e6, 3e6]);
      return [teile["#mi-ablesen"].text, document.activeElement]; })()""",
                                         vorspann=BROWSER)
    assert (ruhe, fokus) == ("ruhe", None)


def test_steht_alles_still_wird_kein_hoechstwert_erfunden(js):
    text = _funktionen_ausfuehren(js, BILD, """(() => { verlauf([0, 0, 0]);
      return MI_BILD.svg.merkmale["aria-label"]; })()""", vorspann=BROWSER)
    assert text == "zuletzt 0 H/s, hoch 0 H/s, tief 0 H/s"


def test_der_name_steht_als_text_auf_der_seite(js, html):
    stand = _ohne_js_kommentare(_block(js, "function miStand("))
    assert '$("#mi-pool-name").textContent = name;' in stand
    # Dieselbe Laenge wie im Backend (mining.POOLNAME_MAX).
    feld = re.search(r'<input type="text" id="mi-name" maxlength="(\d+)"', html)
    assert int(feld.group(1)) == mining.POOLNAME_MAX
    speichern = _ohne_js_kommentare(
        _block(js, "async function miNameSpeichern("))
    assert 'api("/mining/name", "POST"' in speichern


def test_vor_dem_speichern_steht_da_was_der_name_bedeutet(js):
    """Im Block ist er fuer immer und fuer jeden zu lesen. Das gehoert vor
    den Knopf, nicht in die Anleitung."""
    texte = re.findall(r'mi_name_d: "([^"]*)"', js)
    assert len(texte) == 2
    assert "für immer und für jeden sichtbar" in texte[0]
    assert "for good, and visible to everyone" in texte[1]
    for text in texte:
        assert str(mining.POOLNAME_MAX) in text and mining.KENNUNG in text


def test_die_seite_verspricht_kein_einkommen(js):
    """Auszahlungen, Einnahmen und Ranglisten gibt es bei grossen Pools. Hier
    gibt es nichts zu verteilen -- die Chance steht da, sonst nichts."""
    for text in re.findall(r'mi_aussicht: "([^"]*)"', js):
        assert "Lotterielos, kein Einkommen" in text or (
            "lottery ticket, not an income" in text)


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
    for name in ("miStand", "miWerte", "zeichneMining", "miGeraet",
                 "zeichneMiVerlauf", "miNameZeigen"):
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
