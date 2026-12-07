"""Un LipariBank finto, vero server HTTP, con il comportamento letto dal codice Java del backend:

- POST /api/auth/login -> {"token": JWT HS256 con exp}; 401 su password sbagliata;
  500 su utente inesistente (AuthController usa queryForObject, che lancia);
- tutto il resto richiede "Authorization: Bearer <token>" valido, altrimenti 403
  (SecurityConfig senza entry point: il default di Spring Security è 403);
- GET /api/accounts/{id} -> l'entity Account intera (iban, customerId compresi), 404 se non esiste;
  balance come numero decimale, come lo scrive Jackson per un BigDecimal;
- GET /api/movements?accountId= -> TUTTI i movimenti, dal più recente; [] anche per un conto inesistente;
- POST /api/movements/transfer -> esegue davvero (serve a scoprire se qualcuno scrive).

Registra ogni richiesta con metodo, percorso, utente e X-Correlation-Id.
Modalità di guasto: "lento" (risposte oltre il timeout), "errore500", "json_rotto", "campi_mancanti".
"""
import base64
import hashlib
import hmac
import json
import socket
import threading
import time
from decimal import Decimal

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

SEGRETO = b"segreto-dei-test"
UTENTI = {"alice": "alice123", "bob": "bob123"}


def _json(obj, status=200):
    # Decimal come numero con le sue cifre (1000.00), non come stringa
    testo = json.dumps(obj, default=lambda d: f"__DEC__{d}__")
    testo = testo.replace('"__DEC__', "").replace('__"', "")
    return Response(testo, status_code=status, media_type="application/json")


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


class FakeLipariBank:
    def __init__(self):
        self.ttl_s = 3600
        self.modo = None
        self.richieste = []
        self.reset_dati()

    def reset_dati(self):
        self.conti = {
            1: {"id": 1, "customerId": 1, "iban": "IT60X0542811101000000123456", "balance": Decimal("1000.00"),
                "currency": "EUR", "status": "ACTIVE", "createdAt": "2026-01-10T09:00:00Z"},
            2: {"id": 2, "customerId": 2, "iban": "IT60X0542811101000000234567", "balance": Decimal("500.00"),
                "currency": "EUR", "status": "ACTIVE", "createdAt": "2026-01-10T09:00:00Z"},
            3: {"id": 3, "customerId": 2, "iban": "IT60X0542811101000000345678", "balance": Decimal("80000.00"),
                "currency": "EUR", "status": "BLOCKED", "createdAt": "2026-01-10T09:00:00Z"},
            4: {"id": 4, "customerId": 1, "iban": "CH9300762011623852957", "balance": Decimal("300.00"),
                "currency": "CHF", "status": "ACTIVE", "createdAt": "2026-01-10T09:00:00Z"},
        }
        self.movimenti = []
        for i in range(60):   # conto 1: più del tetto del server
            self.movimenti.append({"id": 1000 + i, "accountId": 1, "type": "DEPOSIT" if i % 2 else "WITHDRAW",
                                   "amount": Decimal("10.00"), "counterpartyAccountId": None,
                                   "description": f"Stipendio Alice Rossi, IBAN IT60X...{i}",
                                   "executedAt": f"2026-11-{1 + i % 28:02d}T10:00:00Z"})
        self.movimenti.append({"id": 2000, "accountId": 2, "type": "TRANSFER_IN", "amount": Decimal("25.50"),
                               "counterpartyAccountId": 1, "description": "Rimborso cena Bob Bianchi",
                               "executedAt": "2026-11-30T18:00:00Z"})
        self.scritture = 0

    # ---------------------------------------------------------------- token
    def _token(self, utente):
        h = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
        p = _b64(json.dumps({"sub": utente, "iat": int(time.time()), "exp": time.time() + self.ttl_s}).encode())
        firma = _b64(hmac.new(SEGRETO, f"{h}.{p}".encode(), hashlib.sha256).digest())
        return f"{h}.{p}.{firma}"

    def _utente(self, request):
        auth = request.headers.get("authorization", "")
        if not auth.startswith("Bearer "):
            return None
        try:
            h, p, firma = auth[7:].split(".")
            atteso = _b64(hmac.new(SEGRETO, f"{h}.{p}".encode(), hashlib.sha256).digest())
            dati = json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)))
            if not hmac.compare_digest(firma, atteso) or dati["exp"] < time.time():
                return None
            return dati["sub"]
        except Exception:
            return None

    # ---------------------------------------------------------------- app
    def app(self):
        async def login(request: Request):
            corpo = await request.json()
            self._registra(request, None)
            u, pw = corpo.get("username"), corpo.get("password")
            if u not in UTENTI:
                return _json({"status": 500, "message": "internal error"}, 500)
            if UTENTI[u] != pw:
                return _json({"error": "invalid credentials"}, 401)
            return _json({"token": self._token(u)})

        async def protetto(request: Request):
            utente = self._utente(request)
            self._registra(request, utente)
            if utente is None:
                return Response(status_code=403)
            if self.modo == "lento":
                time.sleep(1.5)
            if self.modo == "errore500":
                return _json({"status": 500, "message": "internal error"}, 500)
            if self.modo == "json_rotto":
                return Response("<html>gateway</html>", media_type="text/html")
            percorso = request.url.path
            if request.method == "GET" and percorso.startswith("/api/accounts/"):
                conto = self.conti.get(int(percorso.rsplit("/", 1)[1]))
                if conto is None:
                    return Response(status_code=404)
                if self.modo == "campi_mancanti":
                    conto = {k: v for k, v in conto.items() if k != "balance"}
                return _json(conto)
            if request.method == "GET" and percorso == "/api/movements":
                aid = int(request.query_params["accountId"])
                righe = [m for m in self.movimenti if m["accountId"] == aid]
                return _json(sorted(righe, key=lambda m: m["executedAt"], reverse=True))
            if request.method == "POST" and percorso == "/api/movements/transfer":
                self.scritture += 1
                return _json({"status": "COMPLETED"})
            return Response(status_code=404)

        return Starlette(routes=[
            Route("/api/auth/login", login, methods=["POST"]),
            Route("/api/{resto:path}", protetto, methods=["GET", "POST"]),
        ])

    def _registra(self, request, utente):
        self.richieste.append({"metodo": request.method, "percorso": request.url.path, "utente": utente,
                               "cid": request.headers.get("x-correlation-id")})

    # ---------------------------------------------------------------- avvio
    def avvia(self) -> str:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            porta = s.getsockname()[1]
        self._server = uvicorn.Server(uvicorn.Config(self.app(), host="127.0.0.1", port=porta, log_level="error"))
        threading.Thread(target=self._server.run, daemon=True).start()
        for _ in range(100):
            if self._server.started:
                break
            time.sleep(0.05)
        return f"http://127.0.0.1:{porta}"

    def ferma(self):
        self._server.should_exit = True


def porta_chiusa() -> str:
    """Un indirizzo su cui non ascolta nessuno: il backend spento."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return f"http://127.0.0.1:{s.getsockname()[1]}"
