"""Mit welcher Kennung (User-Agent) die Anwendung nach aussen fragt.

DIE DURCHSICHT VOM 02.12.2026: jede Abfrage -- Boersen, Nachrichten, GitHub,
die Registry -- ging mit "User-Agent: satcortex" hinaus, auch ueber Tor. Der
Kommentar daneben sagte "kein Kennzeichen, das den Betreiber wiedererkennbar
macht". Es war genau eins: es nennt die Software, und wer sie betreibt, hat
einen Bitcoin-Knoten. Im Protokoll jedes Anbieters bilden diese Abfragen eine
eigene, kleine Gruppe -- im festen Takt, aus wechselnden Ausgangsknoten.

Gemessen am 03.12.2026, je ein GET an jede eingebaute Quelle:

  * OHNE eigene Kennung (Pythons "Python-urllib/3.11") antworteten 15
    Nachrichtenquellen mit 403. Weglassen ging also nicht.
  * "Mozilla/5.0" allein: coingape.com 403.
  * Die Kennung des Tor Browsers (Firefox ESR unter Windows): jede Quelle,
    die "satcortex" annahm, nahm auch sie an.

Jeder Test hier war ROT gegen den alten Code: er sah "satcortex".
"""
import io

import pytest

from satcortex import abweisung, kurs, nachrichten, updates


class _Antwort(io.BytesIO):
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class _Oeffner:
    def __init__(self, inhalt):
        self.inhalt = inhalt
        self.anfragen = []

    def open(self, anfrage, timeout=None):
        self.anfragen.append(anfrage)
        return _Antwort(self.inhalt)


def _kurs(monkeypatch):
    o = _Oeffner(b'{"last": "1"}')
    monkeypatch.setattr(kurs, "_oeffner", lambda proxy: o)
    kurs._hole_json("https://beispiel.test/kurs", "http://tor:9080")
    return o


def _nachrichten(monkeypatch):
    o = _Oeffner(b'<?xml version="1.0"?><rss><channel></channel></rss>')
    monkeypatch.setattr(nachrichten, "_oeffner", lambda proxy: o)
    nachrichten.hole("https://beispiel.test/feed", "http://tor:9080")
    return o


def _versionen(monkeypatch):
    o = _Oeffner(b"<feed></feed>")
    monkeypatch.setattr(updates.urllib.request, "build_opener",
                        lambda *h: o)
    updates.hole_versionen("http://tor:9080")
    return o


def _registry(monkeypatch):
    o = _Oeffner(b'{"token": "abc"}')
    monkeypatch.setattr(updates.urllib.request, "build_opener",
                        lambda *h: o)
    updates.abbild_bereit(updates.LND, (0, 21, 4), proxy="http://tor:9080")
    return o


@pytest.mark.parametrize("abfrage", [_kurs, _nachrichten, _versionen,
                                     _registry],
                         ids=["kurs", "nachrichten", "versionen", "registry"])
def test_keine_abfrage_nennt_die_software(monkeypatch, abfrage):
    o = abfrage(monkeypatch)
    assert o.anfragen
    for anfrage in o.anfragen:
        kennung = anfrage.get_header("User-agent")
        assert kennung == abweisung.BROWSERKENNUNG
        assert "satcortex" not in kennung.lower()
        assert "satoshi" not in kennung.lower()


def test_die_kennung_ist_die_eines_gewoehnlichen_browsers():
    assert abweisung.BROWSERKENNUNG.startswith("Mozilla/5.0 (")
    assert "Firefox/" in abweisung.BROWSERKENNUNG
