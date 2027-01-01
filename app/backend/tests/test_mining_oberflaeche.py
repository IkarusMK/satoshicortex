"""Die Mining-Seite der Oberflaeche.

Was hier steht, liest jemand ab und tippt es in einen Miner -- oder glaubt
es ueber seine Chancen. Beides muss stimmen: die Werte zum Eintragen, die
Zahlen in Einheiten, die man lesen kann, und kein Geraetename als HTML.
"""
import json
import re

import pytest

from satcortex import mining, miningbuch
from test_oberflaeche import (_block, _funktionen_ausfuehren,  # noqa: F401
                              _ohne_js_kommentare, html, js)

HILFEN = ["miOrt", "miStufe", "miStellen", "miLeistung", "miSchwierigkeit",
          "miZahl", "miQuote", "miIstIp", "nachkomma"]
# Die echten Texte aus app.js braucht es hier nicht: geprueft wird, WELCHER
# geholt wird und womit.
TEXTE = """let LANG = "de"; const zahl = String;
const t = (k, w = {}) => [k, ...Object.values(w)].join(" ");
const dauer = (s) => Math.round(s / 60) + "min";
const MI_GRUENDE = {"stale-share": "mi_g_zu_spaet",
  "invalid-job-id": "mi_g_zu_spaet", "duplicate-share": "mi_g_doppelt"};"""


@pytest.mark.parametrize("sprache,erwartet", [
    ("de", ["0 H/s", "999 H/s", "78 kH/s", "512 MH/s", "1,23 TH/s",
            "7,8 PH/s", "1,06 ZH/s"]),
    ("en", ["0 H/s", "999 H/s", "78 kH/s", "512 MH/s", "1.23 TH/s",
            "7.8 PH/s", "1.06 ZH/s"]),
])
def test_die_leistung_steht_in_lesbaren_einheiten(js, sprache, erwartet):
    """Vom NerdMiner bis zum ganzen Netz -- und niemand liest 78000 oder
    1230000000000 auf einen Blick."""
    assert _funktionen_ausfuehren(
        js, HILFEN,
        "[0, 999, 78000, 512e6, 1.234e12, 7.8e15, 1.0621e21].map(miLeistung)",
        vorspann=f"let LANG = {json.dumps(sprache)};") == erwartet


def test_keine_messung_ist_keine_null(js):
    assert _funktionen_ausfuehren(
        js, HILFEN, "[null, undefined, 0].map(miLeistung)",
        vorspann='let LANG = "de";') == ["—", "—", "0 H/s"]


def test_schwierigkeiten_lassen_sich_vergleichen(js):
    """Der beste Share und die des Netzes in derselben Schreibweise: sonst
    sieht niemand, wie weit es noch ist."""
    assert _funktionen_ausfuehren(
        js, HILFEN, "[0, 0.000587, 0.5231, 62.1, 1204.7, 2.31e6]"
                    ".map((d) => miSchwierigkeit(d))"
                    ".concat(miSchwierigkeit(148195124392812, 4))",
        vorspann='let LANG = "de";') == [
            "—", "0,000587", "0,523", "62,1", "1,2 k", "2,31 M", "148,2 T"]


def test_sehr_wenige_ablehnungen_sind_nicht_keine(js):
    assert _funktionen_ausfuehren(
        js, HILFEN, "[[0, 0], [0, 50], [1, 99999], [3, 8900], [1, 9], [5, 0]]"
                    ".map((x) => miQuote(...x))",
        vorspann='let LANG = "de";') == [
            "—", "0 %", "< 0,01 %", "0,03 %", "10 %", "100 %"]


# ── Die Miner ───────────────────────────────────────────────────────────────

GERAET = {"name": "NerdMiner", "zustand": "aktiv", "jetzt": 252e3,
          "tag": 250e3, "angenommen_tag": 8900, "abgelehnt_tag": 3,
          "schwierigkeit": 0.000587, "beste": 0.5231, "zuletzt": 9990}


def _zeilen(js, *geraete):
    return _funktionen_ausfuehren(
        js, HILFEN + ["miVor", "miGeraet"],
        f"{json.dumps(geraete)}.map((g) => miGeraet(g, 10000))",
        vorspann=TEXTE)


def test_eine_zeile_der_minerliste(js):
    zeile = _zeilen(js, GERAET)[0]
    assert [text for text, _ in zeile] == [
        "NerdMiner", "252 kH/s", "250 kH/s", "8900", "0,03 %", "0,000587",
        "0,523", "mi_gerade_eben"]
    assert zeile[0][1] == "text mi-geraet aktiv"


def test_der_zustand_steht_auch_in_worten_da(js):
    """Der Punkt vor dem Namen ist gruen, gelb oder grau. Farbe allein sagt
    nicht jedem etwas."""
    zeilen = _zeilen(
        js, {**GERAET, "zustand": "weg", "jetzt": None, "zuletzt": 2800},
        {**GERAET, "zustand": "still", "jetzt": 0},
        {**GERAET, "name": "", "jetzt": None, "tag": None, "zuletzt": None,
         "schwierigkeit": None, "beste": 0, "angenommen_tag": 0,
         "abgelehnt_tag": 0})
    assert [z[1][0] for z in zeilen] == ["mi_weg", "mi_still",
                                        "mi_wird_gemessen"]
    assert zeilen[0][-1][0] == "kurs_vor 120min"
    assert zeilen[2][0][0] == "mi_ohne_namen"
    assert [x[0] for x in zeilen[2][2:]] == ["—", "0", "—", "—", "—", "—"]


def test_die_gruende_stehen_in_worten_da(js):
    """Zwei Gruende heissen fuer den, der liest, dasselbe: zu spaet. Und ein
    unbekannter verschwindet nicht."""
    assert _funktionen_ausfuehren(
        js, ["miGruende"], """[miGruende({"duplicate-share": 1,
          "stale-share": 2, "invalid-job-id": 3, "ganz-neu": 2}),
          miGruende({}), miGruende(undefined)]""", vorspann=TEXTE) == [
              "mi_g_zu_spaet 5, ganz-neu 2, mi_g_doppelt 1", "", ""]


def test_wohin_ein_fund_geht_steht_da_wenn_es_nicht_die_eigene_ist(js):
    """Steht im Miner eine Adresse, geht sie vor. Ist sie falsch, merkt es
    der Miner nicht. Beides soll niemand erst beim Fund erfahren."""
    def miner(name, *adressen):
        return {**GERAET, "name": name, "adressen": [
            {"adresse": a, "gilt": g} for a, g in adressen]}
    d = {"adresse": "bc1qich", "geraete": [
        miner("Ohne"), miner("Meine", ("bc1qich", True)),
        miner("Fremd", ("bc1qer", True)), miner("Falsch", ("bc1qtpyo", False)),
        miner("Offen", ("bc1qneu", None))]}
    assert _funktionen_ausfuehren(
        js, ["miZiele"], f"miZiele({json.dumps(d)})", vorspann=TEXTE) == [
            ["mi_ziel_falsch Falsch bc1qtpyo", "warn"],
            ["mi_ziel_eigen Fremd bc1qer", ""]]


# ── Was oben steht ──────────────────────────────────────────────────────────

def _lage(js, **d):
    voll = {"zustand": "bereit", "dienst": {"laufzeit": 7200},
            "geraete": [GERAET], **d}
    return _funktionen_ausfuehren(js, ["miLage"], f"miLage({json.dumps(voll)})",
                                  vorspann=TEXTE)


def test_die_erste_zeile_sagt_was_los_ist(js):
    assert _lage(js) == ["an", "mi_l_laeuft 120min", ""]
    assert _lage(js, dienst={"laufzeit": 5})[1] == "mi_l_gestartet"
    weg = {**GERAET, "zustand": "weg"}
    assert _lage(js, geraete=[weg])[1] == "mi_l_leer"
    assert _lage(js, geraete=[])[1] == "mi_l_leer"


@pytest.mark.parametrize("zustand", [
    "ohne_adresse", "keine_auskunft", "erstsync", "core_weg",
    "core_abbild_alt", "nicht_bereit"])
def test_wenn_etwas_fehlt_steht_dabei_was(js, zustand):
    licht, zeile, problem = _lage(js, zustand=zustand, dienst=None)
    assert licht in ("warnt", "wartet") and zeile and problem
    schluessel = problem.split(" ")[0]
    assert js.count(f"{schluessel}: ") == 2, "ein Text je Sprache"


def test_jeder_zustand_des_servers_hat_einen_text(js):
    """Was _mining_zustand nennen kann, kennt die Seite. Sonst stuende dort
    "laeuft", waehrend nichts laeuft."""
    import pathlib
    import satcortex.api
    quelle = pathlib.Path(satcortex.api.__file__).read_text()
    teil = quelle.split("def _mining_zustand(", 1)[1].split("\n    def ", 1)[0]
    moeglich = set(re.findall(r'"([a-z_]+)"',
                              "\n".join(z for z in teil.split("\n")
                                        if "return " in z)))
    assert moeglich >= {"bereit", "ohne_adresse", "core_abbild_alt"}
    lage = _block(js, "function miLage(")
    for zustand in moeglich - {"bereit"}:
        assert f"    {zustand}: [" in lage, zustand


# ── Die Werte fuer den Miner ────────────────────────────────────────────────

def test_alles_in_einer_zeile(js):
    assert _funktionen_ausfuehren(js, ["miAdresszeile"], """[
      miAdresszeile("192.168.1.20", "3335", "9abc"),
      miAdresszeile("fd00::12", "3335", "9abc")]""") == [
          "stratum2+tcp://192.168.1.20:3335/9abc",
          "stratum2+tcp://[fd00::12]:3335/9abc"]


def test_ein_name_statt_einer_ip_wird_erkannt(js):
    """Kleine Miner loesen Namen im Heimnetz nicht immer auf -- steht dort
    ein Name, raet die Seite zur IP."""
    assert _funktionen_ausfuehren(
        js, HILFEN,
        '["192.168.1.20", "fd00::12", "nas.fritz.box", "nas", "nas.local"]'
        ".map(miIstIp)", vorspann='let LANG = "de";') == [
            True, True, False, False, False]


def test_die_adresse_der_nas_ist_dieselbe_wie_bei_electrum(js):
    """Eine Stelle fuer beide Karten -- wer sie bei Electrum eingetragen
    hat, muss es hier nicht noch einmal."""
    werte = _ohne_js_kommentare(_block(js, "function miWerte("))
    assert "elHeimHost(d.heimnetz_host, location.hostname)" in werte
    speichern = _ohne_js_kommentare(
        _block(js, "function miningHostSpeichern("))
    assert 'api("/electrum/heimnetz", "POST"' in speichern


def test_was_jemand_eintippt_ueberlebt_den_naechsten_takt(js):
    """Alle zehn Sekunden kommt ein neuer Stand. Fuellte er die Felder, waere
    die halb getippte Adresse weg."""
    assert _funktionen_ausfuehren(js, ["miFeld"], """(() => {
      miFeld("#a", "alt"); feld.value = "halb getipp";
      miFeld("#a", "alt"); const bleibt = feld.value;
      miFeld("#a", "neu"); return [bleibt, feld.value]; })()""",
                                  vorspann="const MI_FELDER = {}; "
                                           "const feld = {value: \"\"}; "
                                           "const $ = () => feld;") == [
                                               "halb getipp", "neu"]


def test_der_name_steht_als_text_auf_der_seite(js, html):
    kopf = _ohne_js_kommentare(_block(js, "function miKopf("))
    assert '$("#mi-pool-name").textContent = d.pool_name' in kopf
    # Dieselbe Laenge wie im Backend (mining.POOLNAME_MAX).
    feld = re.search(r'<input type="text" id="mi-name" maxlength="(\d+)"', html)
    assert int(feld.group(1)) == mining.POOLNAME_MAX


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
    texte = re.findall(r'mi_aussicht: "([^"]*)"', js)
    assert len(texte) == 2
    assert "Lotterielos, kein Einkommen" in texte[0]
    assert "lottery ticket, not an income" in texte[1]
    for text in texte:
        # miZahl schreibt "13.700 Bio." -- am Satzende stand dort "Bio..".
        assert "}." not in text, text


@pytest.mark.parametrize("sprache,erwartet", [
    # Mit geschuetztem Leerzeichen: "260 Mrd." bricht nicht um.
    ("de", ["0", "523", "260\u00a0Mrd.", "13.700\u00a0Bio."]),
    ("en", ["0", "523", "260B", "13,700T"]),
])
def test_riesige_zahlen_bleiben_kurz(js, sprache, erwartet):
    assert _funktionen_ausfuehren(
        js, HILFEN, "[0, 523.4, 2.6e11, 1.37e16].map(miZahl)",
        vorspann=f"let LANG = {json.dumps(sprache)};") == erwartet


def test_ein_gefundener_block_sagt_was_aus_ihm_wird(js):
    """Ausgeben laesst er sich erst spaet, und bis dahin kann er noch aus der
    Kette fallen. Das gehoert dazu."""
    assert _funktionen_ausfuehren(
        js, ["miFundStand"], """[
          {stand: "angenommen", bestaetigungen: 37}, {stand: "reif"},
          {stand: "verwaist"}, {stand: "abgelehnt", grund: "high-hash"},
          {stand: "offen"}].map(miFundStand)""", vorspann=TEXTE) == [
              ["mi_f_wartet 37", "zahl"], ["mi_f_reif", "zahl ok"],
              ["mi_f_verwaist", "zahl bad"],
              ["mi_f_abgelehnt high-hash", "zahl bad"], ["mi_f_offen", "zahl"]]


# ── Der Verlauf ─────────────────────────────────────────────────────────────

def test_die_knoepfe_nennen_die_zeitraeume_des_servers(html):
    teil = html.split('id="mi-zeitraum"', 1)[1].split("</div>", 1)[0]
    knoepfe = [int(x) for x in re.findall(r'data-stunden="(\d+)"', teil)]
    assert knoepfe == list(miningbuch.ZEITRAEUME)


def test_das_bild_faengt_dort_an_wo_die_aufzeichnung_anfaengt(js):
    d = _funktionen_ausfuehren(js, ["miPunkte"], """miPunkte({ab: 7200,
      schritt: 3600, werte: [5, 0, 7]}, 168)""")
    assert d["ende"] == 7200 + 3 * 3600 and d["ab"] == d["ende"] - 7 * 86400
    assert d["punkte"] == [{"von": 7200, "bis": 10800, "wert": 5},
                           {"von": 10800, "bis": 14400, "wert": 0},
                           {"von": 14400, "bis": 18000, "wert": 7}]


def test_die_zeitachse_zaehlt_volle_stunden_und_tage(js):
    tag, handy, woche, monat, monat_handy = _funktionen_ausfuehren(
        js, ["miOrt", "miZeitmarken"], """[[24, 900], [24, 320], [168, 900],
          [720, 900], [720, 320]].map(
          ([h, b]) => { const ende = new Date(2026, 11, 31, 16, 10) / 1000;
            return miZeitmarken(ende - h * 3600, ende, h, b)
              .map((m) => m.text); })""", vorspann='let LANG = "de";')
    assert tag == ["18:00", "21:00", "00:00", "03:00", "06:00", "09:00",
                   "12:00", "15:00"]
    assert handy == ["18:00", "00:00", "06:00", "12:00"]
    assert woche == ["Fr", "Sa", "So", "Mo", "Di", "Mi", "Do"]
    assert monat == ["4. Dez.", "9. Dez.", "14. Dez.", "19. Dez.", "24. Dez.",
                     "29. Dez."]
    assert monat_handy == ["7. Dez.", "17. Dez.", "27. Dez."]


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
  mi_punkt: "{zeit}: {leistung}", mi_je_punkt_min: "ruhe",
  mi_verlauf_leer: "leer"};
const t = (k, w = {}) => TEXTE[k].replace(/{(\\w+)}/g, (_, n) => w[n]);
let LANG = "de", MI_STUNDEN = 24, MI_BILD = null;
const MI_VERLAEUFE = {}, zahl = String;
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
  MI_VERLAEUFE[24] = {zeit: 0, verlauf: werte && {ab, schritt: 600, werte}};
  zeichneMiVerlauf(); };
"""
BILD = ["miStufe", "miOrt", "miStellen", "miLeistung", "miRuhetext", "miPunkte", "miZeitmarken",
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


def test_solange_nichts_da_ist_steht_da_dass_es_beginnt(js):
    vorher, nachher = _funktionen_ausfuehren(js, BILD, """(() => {
      zeichneMiVerlauf(); const vorher = teile["#mi-verlauf"].kinder.length;
      verlauf(null); return [vorher, teile["#mi-verlauf"].kinder[0].text];
      })()""", vorspann=BROWSER)
    # Noch nicht geholt ist etwas anderes als leer.
    assert (vorher, nachher) == (0, "leer")


# ── Die Seite als Ganzes ────────────────────────────────────────────────────

def test_der_name_eines_geraets_wird_nie_als_html_gesetzt(js):
    """Den Namen sendet das Geraet selbst. Er geht als Text auf die Seite."""
    teil = js.split("/* ── Mining: der eigene Pool", 1)[1].split(
        "/* ── Senden ──", 1)[0]
    teil = _ohne_js_kommentare(teil)
    assert "function miGeraet(" in teil and "function miningSchalten(" in teil
    assert "innerHTML" not in teil and "insertAdjacentHTML" not in teil


def test_die_seite_ist_erreichbar_und_laedt_beim_oeffnen(js, html):
    assert html.count('<section data-ansicht="mining"') == 1
    wechsel = _ohne_js_kommentare(_block(js, "function zeigeAnsicht("))
    assert 'if (name === "mining") miningLaden();' in wechsel


def test_nachgesehen_wird_nur_bei_offenem_reiter(js):
    """Kein Takt im Hintergrund: mitgeschrieben wird auf der NAS, und ein
    verlassener Reiter braucht keine Auskunft."""
    laden = _ohne_js_kommentare(_block(js, "async function miningLaden("))
    assert laden.count("setTimeout(") == 2
    assert 'if (ANSICHT === "mining") MI_TAKT' in laden
    assert 'if (!d.an || ANSICHT !== "mining") return;' in laden
    assert "clearTimeout(MI_TAKT)" in laden
    # Wer den Reiter verlaesst, nimmt den Takt mit -- sonst fragte er noch
    # einmal nach (gefunden im Review am 05.12.2026).
    wechsel = _ohne_js_kommentare(_block(js, "function zeigeAnsicht("))
    assert re.search(r'if \(name === "mining"\) miningLaden\(\);\s*'
                     r'else clearTimeout\(MI_TAKT\);', wechsel)


def test_jede_meldung_des_servers_hat_einen_text(js, html):
    for meldung in ("compose_ohne_mining", "mi_adresse_fehlt",
                    "mi_adresse_ungueltig", "mi_adresse_ungeprueft",
                    "mi_name_ungueltig"):
        assert js.count(f"    {meldung}: ") == 2, meldung
    assert 'data-i18n="compose_ohne_mining"' in html


def test_nichts_erzaehlt_mehr_von_v1(js, html):
    """Wer noch "Passwort x" oder den alten Dienst liest, traegt das Falsche
    ein."""
    texte = " ".join(re.findall(r'    mi_[a-z_0-9]+: "([^"]*)"', js))
    for alt in ("public-pool", "stratum+tcp", "Pool password", "NerdMinerAP",
                "getblocktemplate"):
        assert alt not in texte, alt
    assert texte.count("Stratum V2") >= 6
