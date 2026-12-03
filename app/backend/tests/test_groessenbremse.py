"""Die Groessenbremse vor jeder Anfrage.

DER BEFUND VOM 02.12.2026, gemessen an einem echten uvicorn mit baue_app: ein
einziger POST von 100 MB an /api/anmelden -- ohne Sitzung -- trieb den
Prozess von 84 auf 588 MB und kam als 422 zurueck. /api/lightning/senden
antwortete 401, aber erst NACHDEM der ganze Rumpf gelesen war: FastAPI liest
den Rumpf, bevor es die Abhaengigkeiten (und damit die Anmeldung) prueft. Der
Container hat 400 MB.

Jeder Test hier war ROT gegen den alten Code; was er damals sah, steht dabei.
"""
import asyncio

import pytest
from fastapi.testclient import TestClient

from satcortex import groessenbremse
from tests.test_api import ZUGANG, client  # noqa: F401

GROSS = groessenbremse.GRENZE_GEWOEHNLICH + 1


@pytest.fixture
def fremd(client):
    """Dieselbe Anwendung, aber ohne Sitzung -- jemand aus dem Heimnetz."""
    return TestClient(client.app)


def _ist_abgewiesen(antwort):
    assert antwort.status_code == 413, antwort.text
    assert antwort.json()["detail"]["meldung"] == "anfrage_zu_gross"
    assert antwort.headers["cache-control"].startswith("no-store")


def test_ein_grosser_rumpf_vor_der_anmeldung_wird_abgewiesen(fremd):
    """ROT vorher: 422 -- nachdem der ganze Rumpf im Speicher lag."""
    a = fremd.post("/api/anmelden",
                   json={"benutzer": "x" * GROSS, "passwort": "y"})
    _ist_abgewiesen(a)


def test_ohne_laengenangabe_wird_mitgezaehlt(fremd):
    """Wer Content-Length weglaesst (chunked), kommt nicht daran vorbei.

    ROT vorher: 422.
    """
    def stuecke():
        yield b'{"benutzer": "'
        for _ in range(GROSS // 4096 + 1):
            yield b"x" * 4096
        yield b'", "passwort": "y"}'

    a = fremd.post("/api/anmelden", content=stuecke(),
                   headers={"content-type": "application/json"})
    _ist_abgewiesen(a)


def test_eine_geldroute_ohne_sitzung_liest_den_rumpf_nicht(fremd):
    """ROT vorher: 401 -- erst nach dem Lesen des ganzen Rumpfs."""
    a = fremd.post("/api/lightning/senden",
                   json={"adresse": "x" * GROSS, "betrag": 1})
    _ist_abgewiesen(a)


@pytest.mark.parametrize("pfad,feld", [
    ("/api/lightning/sicherung/pruefen", "blob"),
    ("/api/lightning/wiederherstellen", "kanalsicherung"),
])
def test_die_grosse_grenze_der_sicherung_gilt_nur_mit_sitzung(fremd, pfad,
                                                              feld):
    """ROT vorher: 401, nach dem Lesen von einem Megabyte."""
    a = fremd.post(pfad, json={feld: "A" * 1_000_000})
    _ist_abgewiesen(a)


@pytest.mark.parametrize("pfad,feld", [
    ("/api/lightning/sicherung/pruefen", "blob"),
    ("/api/lightning/wiederherstellen", "kanalsicherung"),
])
def test_eine_echte_kanalsicherung_kommt_mit_sitzung_durch(client, pfad, feld):
    """Die Felder erlauben 4.000.000 Zeichen -- und die muessen ankommen.

    Was der Handler mit Unsinn macht, ist hier gleichgueltig; es darf nur
    nicht die Bremse sein, die antwortet.
    """
    a = client.post(pfad, json={feld: "A" * 4_000_000})
    assert a.status_code != 413, a.text


def test_ein_rumpf_ueber_dem_feld_wird_auch_mit_sitzung_abgewiesen(client):
    a = client.post("/api/lightning/sicherung/pruefen",
                    json={"blob": "A" * groessenbremse.GRENZE_SICHERUNG})
    _ist_abgewiesen(a)


def test_gewoehnliche_anfragen_gehen_weiter_durch(fremd):
    assert fremd.post("/api/anmelden", json=ZUGANG).status_code == 200
    assert fremd.get("/api/zustand").json()["angemeldet"] is True


# ── Die Bremse selbst: sie liest nie mehr als die Grenze ────────────────

def _laufen(bremse, nachrichten, methode="POST", pfad="/api/x", kopf=()):
    gelesen = []
    gesendet = []

    async def empfangen():
        nachricht = nachrichten.pop(0)
        gelesen.append(nachricht)
        return nachricht

    async def senden(nachricht):
        gesendet.append(nachricht)

    scope = {"type": "http", "method": methode, "path": pfad,
             "headers": [(k.encode(), v.encode()) for k, v in kopf]}
    asyncio.run(bremse(scope, empfangen, senden))
    return gelesen, gesendet


async def _leere_app(scope, receive, send):
    while (await receive()).get("more_body"):
        pass
    await send({"type": "http.response.start", "status": 204, "headers": []})
    await send({"type": "http.response.body", "body": b""})


def test_eine_angekuendigte_uebergroesse_wird_gar_nicht_erst_gelesen():
    bremse = groessenbremse.Groessenbremse(_leere_app, lambda scope: 100)
    gelesen, gesendet = _laufen(bremse, [], kopf=[("content-length", "101")])
    assert gelesen == []
    assert gesendet[0]["status"] == 413


def test_beim_mitzaehlen_wird_nach_der_grenze_aufgehoert():
    """Tausend Stuecke zu je 1 kB kommen an -- gelesen werden nur so viele,
    bis die Grenze ueberschritten ist."""
    bremse = groessenbremse.Groessenbremse(_leere_app, lambda scope: 10_000)
    nachrichten = [{"type": "http.request", "body": b"x" * 1000,
                    "more_body": True} for _ in range(1000)]
    gelesen, gesendet = _laufen(bremse, nachrichten)
    assert len(gelesen) == 11
    assert gesendet[0]["status"] == 413


def test_unter_der_grenze_bekommt_die_anwendung_alles():
    bekommen = []

    async def app(scope, receive, send):
        while True:
            n = await receive()
            bekommen.append(n.get("body", b""))
            if not n.get("more_body"):
                break
        await send({"type": "http.response.start", "status": 204,
                    "headers": []})
        await send({"type": "http.response.body", "body": b""})

    bremse = groessenbremse.Groessenbremse(app, lambda scope: 10_000)
    nachrichten = [{"type": "http.request", "body": b"ab", "more_body": True},
                   {"type": "http.request", "body": b"cd",
                    "more_body": False}]
    _, gesendet = _laufen(bremse, nachrichten)
    assert b"".join(bekommen) == b"abcd"
    assert gesendet[0]["status"] == 204


def test_websockets_und_lifespan_laufen_unberuehrt_durch():
    gesehen = []

    async def app(scope, receive, send):
        gesehen.append(scope["type"])

    bremse = groessenbremse.Groessenbremse(app, lambda scope: 0)
    asyncio.run(bremse({"type": "lifespan"}, None, None))
    assert gesehen == ["lifespan"]
