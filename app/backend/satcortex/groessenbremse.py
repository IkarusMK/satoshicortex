"""Eine Grenze fuer den Rumpf jeder Anfrage -- bevor irgendetwas ihn liest.

DER BEFUND VOM 02.12.2026, gemessen an einem echten uvicorn mit baue_app: ein
einziger POST von 100 MB an /api/anmelden, ohne Sitzung, trieb den Prozess von
84 auf 588 MB. Die Antwort war ein 422 -- NACHDEM der Rumpf gelesen, als JSON
zerlegt und von Pydantic geprueft war. Bei /api/lightning/senden dasselbe mit
401: FastAPI liest den Rumpf, bevor es die Abhaengigkeiten aufloest, und erst
dort sitzt die Anmeldung (fastapi/routing.py, get_request_handler). Der
Container hat 400 MB; jedes Geraet im Heimnetz -- und von aussen jedes, wenn
der Proxy keine Grenze setzt -- haette die Anwendung abschiessen koennen.

Die Feldgrenzen der Modelle (max_length) halfen nicht: sie greifen nach dem
Lesen. Diese Bremse sitzt davor, als reine ASGI-Schicht ganz aussen:

  * Steht eine Laenge im Kopf und ist sie zu gross, wird kein Byte gelesen.
    Ein Client mit "Expect: 100-continue" schickt den Rumpf dann gar nicht.
  * Ohne Laenge (chunked) wird mitgezaehlt, und beim ersten Stueck ueber der
    Grenze ist Schluss. Gelesen wird also hoechstens die Grenze plus ein
    Stueck -- uvicorn liefert die Stuecke so, wie sie ueber die Leitung kommen.
  * Was darunter bleibt, bekommt die Anwendung unveraendert, in einem Stueck.

Fuer den Betreiber aendert sich nichts: keine Abfrage, keine Einstellung.
Die groesste gewoehnliche Anfrage (eigene Nachrichtenquellen, Rechnungen,
Unterschriften) bleibt weit unter 64 kB. Nur die beiden Wege, die eine
Kanalsicherung hochladen, brauchen mehr -- und bekommen es nur mit gueltiger
Sitzung (siehe grenze_fuer in api.py).
"""
from typing import Awaitable, Callable, List, MutableMapping, Optional

Scope = MutableMapping
Nachricht = MutableMapping
Empfang = Callable[[], Awaitable[Nachricht]]
Versand = Callable[[Nachricht], Awaitable[None]]

# Die gewoehnliche Grenze. Das laengste Feld eines gewoehnlichen Modells sind
# 2048 Zeichen (eine Rechnung); 64 kB lassen jedem Formular reichlich Luft.
GRENZE_GEWOEHNLICH = 64 * 1024

# Die Kanalsicherung als base64: die Felder erlauben 4.000.000 Zeichen
# (Wiederherstellung.kanalsicherung, Sicherungsprobe.blob). Dazu die Woerter
# und der JSON-Rahmen -- 5 MiB lassen dafuer gut eine Million Zeichen Luft.
GRENZE_SICHERUNG = 5 * 1024 * 1024

ABWEISUNG = (b'{"detail":{"meldung":"anfrage_zu_gross"}}')


def _angekuendigte_laenge(scope: Scope) -> Optional[int]:
    """Die Laenge aus dem Kopf -- None, wenn keine (brauchbare) dasteht.

    Eine unbrauchbare Angabe ist kein Freibrief: dann wird mitgezaehlt wie
    ohne Angabe. uvicorn weist sie in der Regel ohnehin vorher ab.
    """
    for name, wert in scope.get("headers") or ():
        if name.lower() == b"content-length":
            try:
                laenge = int(wert)
            except ValueError:
                return None
            return laenge if laenge >= 0 else None
    return None


async def _abweisen(senden: Versand) -> None:
    await senden({
        "type": "http.response.start", "status": 413,
        "headers": [(b"content-type", b"application/json"),
                    (b"content-length", str(len(ABWEISUNG)).encode()),
                    (b"cache-control", b"no-store, max-age=0"),
                    # Die Verbindung schliessen: der Rest des Rumpfs liegt
                    # womoeglich noch in der Leitung, und den wollen wir nicht
                    # als naechste Anfrage deuten.
                    (b"connection", b"close")],
    })
    await senden({"type": "http.response.body", "body": ABWEISUNG})


class Groessenbremse:
    """ASGI-Schicht: weist jeden Rumpf ab, der ueber grenze_fuer(scope) liegt."""

    def __init__(self, app, grenze_fuer: Callable[[Scope], int]) -> None:
        self.app = app
        self.grenze_fuer = grenze_fuer

    async def __call__(self, scope: Scope, empfangen: Empfang,
                       senden: Versand) -> None:
        if scope["type"] != "http":
            await self.app(scope, empfangen, senden)
            return

        grenze = self.grenze_fuer(scope)
        laenge = _angekuendigte_laenge(scope)
        if laenge is not None and laenge > grenze:
            await _abweisen(senden)
            return

        stuecke: List[bytes] = []
        gelesen = 0
        while True:
            nachricht = await empfangen()
            if nachricht["type"] != "http.request":
                # Der Client ist weg (http.disconnect). Niemand wartet mehr
                # auf eine Antwort -- und die Anwendung muss nichts davon tun.
                return
            stueck = nachricht.get("body", b"")
            gelesen += len(stueck)
            if gelesen > grenze:
                await _abweisen(senden)
                return
            stuecke.append(stueck)
            if not nachricht.get("more_body", False):
                break

        rumpf = b"".join(stuecke)
        ausgeliefert = False

        async def nachgereicht() -> Nachricht:
            nonlocal ausgeliefert
            if not ausgeliefert:
                ausgeliefert = True
                return {"type": "http.request", "body": rumpf,
                        "more_body": False}
            # Danach nur noch, was die Leitung sagt -- etwa http.disconnect
            # fuer einen Ereignisstrom, der merken will, dass niemand mehr
            # zuhoert.
            return await empfangen()

        await self.app(scope, nachgereicht, senden)
