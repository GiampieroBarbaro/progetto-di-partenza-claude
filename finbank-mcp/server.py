"""finbank-mcp — il LipariBank esposto agli agenti, in sola lettura.

Tre tool, due resource, un prompt. Nessun tool muove denaro: verso il backend
partono solo GET, più il login.

    python finbank-mcp/server.py        # stdio: resta in attesa, è il comportamento giusto

Variabili d'ambiente:
    FINBANK_BACKEND_URL   default http://localhost:8080
    FINBANK_USERNAME      utenza con cui il server si autentica al backend (obbligatoria)
    FINBANK_PASSWORD      relativa password (obbligatoria; mai nel codice, mai nel repository)
    FINBANK_TIMEOUT_S     timeout di ogni chiamata al backend, default 5

Sui flussi standard stdout è il canale del protocollo: qui non si stampa niente.
Il log va su stderr e in .claude/logs/finbank-mcp.log.
"""

import base64
import json
import logging
import os
import re
import threading
import time
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal

import httpx
from fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field, model_validator

try:  # fastmcp
    from fastmcp.exceptions import ToolError
except ImportError:  # SDK MCP ufficiale v2, usato nei test di questo repository
    from mcp.server.mcpserver.exceptions import ToolError

# --------------------------------------------------------------------------- configurazione

QUI = Path(__file__).resolve().parent
REPO = QUI.parent                       # mai Path("."): il risultato non deve dipendere da dove parte il client
POLICY_AML = REPO / ".claude" / "skills" / "policy-aml-importi" / "SKILL.md"
REGOLE_BONIFICO = QUI / "resources" / "regole-bonifico.md"

BACKEND = os.environ.get("FINBANK_BACKEND_URL", "http://localhost:8080").rstrip("/")
TIMEOUT_S = float(os.environ.get("FINBANK_TIMEOUT_S", "5"))
MAX_MOVIMENTI = 50                      # il tetto lo decide il server, non chi chiama (anche nelle docstring)
DEFAULT_MOVIMENTI = 10
RINNOVO_ANTICIPO_S = 60                 # il token si rinnova un minuto prima che scada

SOLA_LETTURA = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True,
                               openWorldHint=False)

log = logging.getLogger("finbank-mcp")


def _configura_log() -> None:
    if log.handlers:
        return
    log.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    handlers: list[logging.Handler] = [logging.StreamHandler()]   # stderr, mai stdout
    try:
        cartella = REPO / ".claude" / "logs"
        cartella.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(cartella / "finbank-mcp.log", encoding="utf-8"))
    except OSError:
        pass
    for h in handlers:
        h.setFormatter(fmt)
        log.addHandler(h)


_configura_log()
mcp = FastMCP("finbank-mcp")


# --------------------------------------------------------------------------- client del backend

def _errore_temporaneo(cosa: str, cid: str) -> ToolError:
    return ToolError(
        f"ERRORE TEMPORANEO: il backend LipariBank {cosa}, per 2 volte: il server ha già riprovato. "
        f"Nessun dato è stato letto: questo NON significa che il dato non esista o valga zero. "
        f"Non riprovare in questa risposta e non trarre conclusioni su questo dato: riporta che "
        f"non è verificabile ora. [correlation-id {cid}]")


class Backend:
    """Il server è un client del LipariBank come un altro: si procura le proprie credenziali.

    Login alla prima chiamata (non all'avvio: un backend spento non deve impedire al server
    di partire e di dichiarare i suoi tool), token in memoria, rinnovo prima della scadenza
    e un nuovo login se il backend risponde 401/403. Ogni richiesta porta un X-Correlation-Id
    che il backend scrive nei suoi log: è il filo che lega una chiamata del modello a una
    riga del backend in audit."""

    def __init__(self) -> None:
        self._token: str | None = None
        self._scadenza = 0.0
        self._lock = threading.Lock()

    def _login(self, cid: str) -> None:
        utente, password = os.environ.get("FINBANK_USERNAME"), os.environ.get("FINBANK_PASSWORD")
        if not utente or not password:
            raise ToolError(
                "CONFIGURAZIONE: il server non ha credenziali per il backend (mancano FINBANK_USERNAME "
                "e/o FINBANK_PASSWORD). Nessun dato è stato letto. Non riprovare: va sistemata la "
                "configurazione del server, dillo all'utente.")
        try:
            r = httpx.post(f"{BACKEND}/api/auth/login", json={"username": utente, "password": password},
                           headers={"X-Correlation-Id": cid}, timeout=TIMEOUT_S)
        except (httpx.ConnectError, httpx.TimeoutException):
            raise _errore_temporaneo("non risponde al login", cid) from None
        if r.status_code == 401:
            log.warning("LOGIN rifiutato utente=%s cid=%s", utente, cid)
            raise ToolError(
                "CREDENZIALI RIFIUTATE: il backend non accetta le credenziali del server. Nessun dato è "
                "stato letto. Non riprovare: va sistemata la configurazione, dillo all'utente. "
                f"[correlation-id {cid}]")
        if r.status_code != 200:
            raise ToolError(f"LOGIN FALLITO: il backend ha risposto HTTP {r.status_code} al login del server. "
                            f"Nessun dato è stato letto. Non riprovare. [correlation-id {cid}]")
        token = (r.json() or {}).get("token")
        if not token:
            raise ToolError(f"LOGIN FALLITO: risposta senza token. Nessun dato è stato letto. [correlation-id {cid}]")
        self._token, self._scadenza = token, _scadenza_jwt(token)
        log.info("LOGIN ok utente=%s scade=%s cid=%s", utente,
                 datetime.fromtimestamp(self._scadenza, timezone.utc).isoformat(timespec="seconds"), cid)

    def _token_valido(self, cid: str) -> str:
        with self._lock:
            if not self._token or time.time() > self._scadenza - RINNOVO_ANTICIPO_S:
                self._login(cid)
            return self._token

    def _invalida(self) -> None:
        with self._lock:
            self._token = None

    def get(self, percorso: str, strumento: str, params: dict | None = None) -> tuple[object | None, str]:
        """GET con un solo nuovo tentativo sui guasti di rete (le letture si possono ripetere)
        e un nuovo login sui 401/403. Restituisce (dati, correlation_id); dati è None su 404.
        Ogni altro guasto diventa un ToolError esplicito: mai un vuoto, mai un valore di comodo."""
        cid = f"finbank-mcp-{uuid.uuid4().hex[:12]}"
        relogin_fatto = False
        for tentativo in (1, 2, 3):
            token = self._token_valido(cid)
            inizio = time.monotonic()
            try:
                r = httpx.get(f"{BACKEND}{percorso}", params=params, timeout=TIMEOUT_S,
                              headers={"Authorization": f"Bearer {token}", "X-Correlation-Id": cid})
            except (httpx.ConnectError, httpx.TimeoutException) as exc:
                log.warning("GET %s tool=%s guasto=%s tentativo=%d cid=%s", percorso, strumento,
                            type(exc).__name__, tentativo, cid)
                if tentativo == 1:
                    time.sleep(0.5)
                    continue
                cosa = (f"non ha risposto entro {TIMEOUT_S:g} s" if isinstance(exc, httpx.TimeoutException)
                        else "non è raggiungibile")
                raise _errore_temporaneo(cosa, cid) from None
            ms = (time.monotonic() - inizio) * 1000
            log.info("GET %s tool=%s status=%d %.0fms cid=%s", percorso, strumento, r.status_code, ms, cid)
            if r.status_code in (401, 403):
                if not relogin_fatto:          # token scaduto o revocato: un nuovo login, una volta
                    relogin_fatto = True
                    self._invalida()
                    continue
                raise ToolError(f"ACCESSO NEGATO: il backend rifiuta l'utenza del server (HTTP {r.status_code}) "
                                f"anche dopo un nuovo login. Nessun dato è stato letto. Non riprovare: dillo "
                                f"all'utente. [correlation-id {cid}]")
            if r.status_code == 404:
                return None, cid
            if r.status_code >= 500:
                if tentativo == 1:
                    time.sleep(0.5)
                    continue
                raise _errore_temporaneo(f"è in errore (HTTP {r.status_code})", cid)
            if r.status_code != 200:
                raise ToolError(f"RICHIESTA RIFIUTATA dal backend (HTTP {r.status_code}). Nessun dato è stato "
                                f"letto. [correlation-id {cid}]")
            try:
                return r.json(parse_float=Decimal), cid
            except ValueError:
                raise ToolError(f"RISPOSTA NON VALIDA dal backend: non è JSON. Nessun dato è stato letto. "
                                f"[correlation-id {cid}]") from None
        raise _errore_temporaneo("non risponde", cid)   # non si arriva qui, ma mai un None silenzioso


backend = Backend()


def _scadenza_jwt(token: str) -> float:
    """Legge exp dal payload del JWT, senza verificarlo: serve solo a sapere quando rinnovare."""
    try:
        payload = token.split(".")[1]
        dati = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        return float(dati["exp"])
    except (IndexError, KeyError, ValueError, TypeError):
        return time.time() + 50 * 60   # formato inatteso: si rinnova prima dell'ora del backend


def _conto(account_id: int, strumento: str) -> tuple[dict | None, str]:
    dati, cid = backend.get(f"/api/accounts/{account_id}", strumento)
    if dati is None:
        return None, cid
    mancanti = [k for k in ("id", "balance", "currency", "status") if k not in (dati or {})]
    if mancanti:
        raise ToolError(f"RISPOSTA INCOMPLETA dal backend per il conto {account_id}: mancano {mancanti}. "
                        f"Non usare questo dato. [correlation-id {cid}]")
    return dati, cid


def _euro(v) -> str:
    return f"{Decimal(str(v)).quantize(Decimal('0.01'))}"


def _ora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# --------------------------------------------------------------------------- tool 1: saldo

class Saldo(BaseModel):
    account_id: int
    balance: str = Field(description="Saldo contabile, decimale a 2 cifre, es. '1000.00'")
    currency: str = Field(description="Codice ISO 4217, es. EUR")
    status: str = Field(description="ACTIVE | BLOCKED | CLOSED")
    letto_alle: str = Field(description="Istante della lettura (UTC): il saldo vale a quell'istante")
    correlation_id: str = Field(description="Id della richiesta nei log del backend")


@mcp.tool(annotations=SOLA_LETTURA)
def get_account_balance(
    account_id: Annotated[int, Field(gt=0, description="Id numerico del conto, es. 1")],
) -> Saldo:
    """Legge dal backend LipariBank il saldo VERO di un conto, adesso.

    Usalo quando:
    - una review afferma qualcosa su un saldo (copre l'importo? va in negativo?)
      e puoi verificarlo invece di dedurlo dal codice;
    - devi sapere se un conto è ACTIVE prima di giudicare un'operazione;
    - vuoi il "prima" da confrontare con una simulazione o con lo storico.

    NON usarlo per:
    - sapere cosa succederebbe con un bonifico: usa simulate_transfer_what_if;
    - elencare i movimenti: usa list_recent_movements;
    - dati del titolare (nome, IBAN, codice fiscale): non li espone, per scelta.

    Args:
        account_id: id numerico del conto, intero maggiore di 0.

    Returns:
        account_id (int); balance (str, decimale a 2 cifre); currency (str, ISO 4217);
        status (str: ACTIVE | BLOCKED | CLOSED); letto_alle (str, ISO 8601 UTC);
        correlation_id (str). Se il conto non esiste è un errore, non un saldo a zero.
    """
    c, cid = _conto(account_id, "get_account_balance")
    if c is None:
        raise ToolError(f"Il conto {account_id} non esiste. [correlation-id {cid}]")
    return Saldo(account_id=c["id"], balance=_euro(c["balance"]), currency=c["currency"],
                 status=c["status"], letto_alle=_ora(), correlation_id=cid)


# --------------------------------------------------------------------------- tool 2: movimenti

class MovimentoDto(BaseModel):
    id: int
    type: str = Field(description="DEPOSIT | WITHDRAW | TRANSFER_OUT | TRANSFER_IN")
    amount: str = Field(description="Importo, decimale a 2 cifre")
    counterparty_account_id: int | None
    executed_at: str | None


class Movimenti(BaseModel):
    account_id: int
    movimenti: list[MovimentoDto] = Field(description="Dal più recente")
    restituiti: int
    totale_disponibili: int
    limite_applicato: int = Field(description=f"Il limite effettivamente applicato (massimo {MAX_MOVIMENTI})")
    troncato: bool = Field(description="True se il conto ha più movimenti di quelli restituiti")
    nota: str | None = None
    correlation_id: str


@mcp.tool(annotations=SOLA_LETTURA)
def list_recent_movements(
    account_id: Annotated[int, Field(gt=0, description="Id numerico del conto, es. 1")],
    limit: Annotated[int, Field(ge=1, description=f"Quanti movimenti, dal più recente. Massimo {MAX_MOVIMENTI}: "
                                                  f"oltre viene ridotto a {MAX_MOVIMENTI}")] = DEFAULT_MOVIMENTI,
) -> Movimenti:
    """Legge dal backend LipariBank i movimenti più recenti di un conto.

    Usalo quando:
    - devi verificare che un bonifico abbia registrato i due movimenti (TRANSFER_OUT/IN);
    - vuoi controllare che il saldo sia coerente con lo storico recente;
    - una review parla di movimenti duplicati, mancanti o di controparti.

    NON usarlo per:
    - il saldo attuale: usa get_account_balance;
    - un'analisi completa dello storico o il cumulato AML: vedi al massimo i
      50 più recenti, e una lista troncata non dice niente sui movimenti esclusi.

    Args:
        account_id: id numerico del conto, intero maggiore di 0.
        limit: quanti movimenti, da 1 a 50; un valore più alto viene ridotto a 50.

    Returns:
        account_id (int); movimenti (lista, dal più recente, ciascuno con id, type,
        amount, counterparty_account_id, executed_at; la descrizione libera è esclusa);
        restituiti (int); totale_disponibili (int); limite_applicato (int);
        troncato (bool); nota (str, se troncato); correlation_id (str).
        Se il conto non esiste è un errore, non una lista vuota.
    """
    applicato = min(limit, MAX_MOVIMENTI)
    # Il backend risponde [] anche per un conto inesistente: senza questo controllo
    # "conto che non esiste" e "conto senza movimenti" sarebbero la stessa risposta.
    c, cid = _conto(account_id, "list_recent_movements")
    if c is None:
        raise ToolError(f"Il conto {account_id} non esiste: non ha senso parlare dei suoi movimenti. "
                        f"[correlation-id {cid}]")
    dati, cid = backend.get("/api/movements", "list_recent_movements", params={"accountId": account_id})
    if not isinstance(dati, list):
        raise ToolError(f"RISPOSTA NON VALIDA dal backend: attesa una lista di movimenti. Nessun dato usabile. "
                        f"[correlation-id {cid}]")
    try:
        movimenti = [MovimentoDto(id=m["id"], type=m["type"], amount=_euro(m["amount"]),
                                  counterparty_account_id=m.get("counterpartyAccountId"),
                                  executed_at=m.get("executedAt")) for m in dati[:applicato]]
    except (KeyError, TypeError, ArithmeticError):
        raise ToolError(f"RISPOSTA INCOMPLETA dal backend: un movimento non ha i campi attesi. Non usare questi "
                        f"dati. [correlation-id {cid}]") from None
    troncato = len(dati) > applicato
    return Movimenti(
        account_id=account_id, movimenti=movimenti, restituiti=len(movimenti), totale_disponibili=len(dati),
        limite_applicato=applicato, troncato=troncato, correlation_id=cid,
        nota=(f"Mostrati i {applicato} più recenti su {len(dati)}: sui movimenti esclusi non si può concludere "
              f"niente." if troncato else None))



# --------------------------------------------------------------------------- tool 3: simulazione

class RichiestaBonifico(BaseModel):
    """Un bonifico da simulare. I vincoli qui sono quelli che il modello vede nello schema."""

    from_account_id: int = Field(gt=0, description="Conto da addebitare, id numerico")
    to_account_id: int = Field(gt=0, description="Conto da accreditare, id numerico, diverso dall'origine")
    amount: Decimal = Field(gt=0, max_digits=17, decimal_places=2,
                            description="Importo positivo, al massimo 2 decimali, es. 100.00")

    @model_validator(mode="after")
    def conti_diversi(self) -> "RichiestaBonifico":
        if self.from_account_id == self.to_account_id:
            raise ValueError("from_account_id e to_account_id devono essere conti diversi (regola R2)")
        return self


class SaldiConto(BaseModel):
    account_id: int
    saldo_prima: str
    saldo_dopo: str = Field(description="Uguale a saldo_prima se il bonifico verrebbe rifiutato")
    status: str
    currency: str


class Simulazione(BaseModel):
    esito: Literal["ACCETTATO", "RIFIUTATO"]
    regola_violata: str | None = Field(description="R1..R4 di policy://finbank/regole-bonifico, se rifiutato")
    motivo: str
    importo: str
    origine: SaldiConto | None
    destinazione: SaldiConto | None
    movimenti_che_verrebbero_registrati: list[str]
    avvisi: list[str] = Field(description="Controlli che il backend oggi non fa (N1..N5): non bloccano, ma contano")
    fonti: list[str] = Field(description="Le resource da cui vengono regole e soglie: citale, non ricordarle")
    nessuna_scrittura: bool = Field(description="Sempre true: la simulazione non scrive niente")
    correlation_ids: list[str]


def _soglie_aml() -> tuple[Decimal, Decimal] | None:
    """Le soglie si leggono dalla stessa resource che il reviewer cita, non da costanti nel codice."""
    try:
        testo = POLICY_AML.read_text(encoding="utf-8")
    except OSError:
        return None
    testo = " ".join(testo.split())          # il markdown va a capo dove vuole
    seg = re.search(r"superiore a ([\d.]+) EUR genera una segnalazione", testo)
    reg = re.search(r"superiore a ([\d.]+) EUR viene registrato", testo)
    if not (seg and reg):
        return None
    return Decimal(seg.group(1).replace(".", "")), Decimal(reg.group(1).replace(".", ""))


@mcp.tool(annotations=SOLA_LETTURA)
def simulate_transfer_what_if(richiesta: RichiestaBonifico) -> Simulazione:
    """SIMULA un bonifico fra due conti del LipariBank: cosa succederebbe, senza eseguirlo.

    Applica le regole che il backend in esecuzione applica davvero (R1-R4 di
    policy://finbank/regole-bonifico) ai saldi letti adesso, e restituisce i saldi
    prima e dopo. Non sposta denaro, non crea movimenti, non scrive niente: verso il
    backend partono solo letture. Non esiste un tool che esegua bonifici.

    Usalo quando:
    - una review deve dire se un bonifico andrebbe a buon fine con i saldi reali;
    - vuoi confrontare cosa farebbe il backend oggi con cosa farebbe il codice in review;
    - devi sapere quali controlli il backend NON fa (avvisi N1-N5).

    NON usarlo per:
    - eseguire un bonifico o "verificare che funzioni davvero": la simulazione È la verifica;
    - leggere un saldo e basta: usa get_account_balance;
    - sapere cosa farà il codice di una PR non ancora rilasciata: la simulazione applica le
      regole del backend in esecuzione; il confronto con la PR lo fai tu.

    Args:
        richiesta.from_account_id: conto da addebitare, intero > 0.
        richiesta.to_account_id: conto da accreditare, intero > 0, diverso dall'origine.
        richiesta.amount: importo positivo, al massimo 2 decimali.

    Returns:
        esito (ACCETTATO | RIFIUTATO); regola_violata (R1..R4 o null); motivo (str);
        importo (str); origine e destinazione (account_id, saldo_prima, saldo_dopo, status,
        currency; null se il conto non esiste); movimenti_che_verrebbero_registrati (lista);
        avvisi (lista); fonti (URI delle resource); nessuna_scrittura (sempre true);
        correlation_ids (lista).
    """
    r = richiesta
    imp = r.amount.quantize(Decimal("0.01"))
    src, cid1 = _conto(r.from_account_id, "simulate_transfer_what_if")
    dst, cid2 = _conto(r.to_account_id, "simulate_transfer_what_if")
    fonti = ["policy://finbank/regole-bonifico"]

    def saldi(c: dict | None, delta: Decimal) -> SaldiConto | None:
        if c is None:
            return None
        prima = Decimal(str(c["balance"]))
        return SaldiConto(account_id=c["id"], saldo_prima=_euro(prima), saldo_dopo=_euro(prima + delta),
                          status=c["status"], currency=c["currency"])

    regola, motivo = None, "il backend accetterebbe il bonifico"
    if src is None:
        regola, motivo = "R3", f"il conto di origine {r.from_account_id} non esiste (\"source account not found\")"
    elif dst is None:
        regola, motivo = "R3", f"il conto di destinazione {r.to_account_id} non esiste (\"target account not found\")"
    elif Decimal(str(src["balance"])) < imp:
        regola, motivo = "R4", (f"fondi insufficienti: saldo {_euro(src['balance'])} < importo {imp} "
                                f"(\"insufficient funds\")")
    accettato = regola is None

    avvisi = []
    if src and dst:
        for c in (src, dst):
            if c["status"] != "ACTIVE":
                avvisi.append(f"N1: il conto {c['id']} è {c['status']}, ma il backend non lo controlla e lo muoverebbe")
        if src["currency"] != dst["currency"]:
            avvisi.append(f"N2: valute diverse ({src['currency']} → {dst['currency']}), ma il backend non converte "
                          f"né rifiuta")
    soglie = _soglie_aml()
    if soglie is None:
        avvisi.append("N4: soglie AML non lette da policy://aml/importi: confrontale tu con l'importo")
    else:
        segnalazione, registro = soglie
        if imp > segnalazione:
            avvisi.append(f"N4: {imp} supera la soglia di segnalazione ({segnalazione} EUR, policy://aml/importi "
                          f"punto 1), ma il backend non segnala")
        elif imp > registro:
            avvisi.append(f"N4: {imp} supera la soglia di registrazione ({registro} EUR, policy://aml/importi "
                          f"punto 1), ma il backend non registra nel registro AML")
    fonti.append("policy://aml/importi")
    avvisi.append("N5: il backend non è idempotente: una richiesta ripetuta produrrebbe un secondo bonifico")

    log.info("SIMULAZIONE %s→%s importo=%s esito=%s regola=%s cid=%s,%s", r.from_account_id, r.to_account_id,
             imp, "ACCETTATO" if accettato else "RIFIUTATO", regola, cid1, cid2)
    return Simulazione(
        esito="ACCETTATO" if accettato else "RIFIUTATO", regola_violata=regola, motivo=motivo, importo=str(imp),
        origine=saldi(src, -imp if accettato else Decimal(0)),
        destinazione=saldi(dst, imp if accettato else Decimal(0)),
        movimenti_che_verrebbero_registrati=(
            [f"TRANSFER_OUT {imp} sul conto {r.from_account_id}, controparte {r.to_account_id}",
             f"TRANSFER_IN {imp} sul conto {r.to_account_id}, controparte {r.from_account_id}"] if accettato else []),
        avvisi=avvisi, fonti=fonti, nessuna_scrittura=True, correlation_ids=[cid1, cid2])


# --------------------------------------------------------------------------- resource

def _leggi_markdown(path: Path, uri: str) -> str:
    try:
        testo = path.read_text(encoding="utf-8")
    except OSError as exc:
        # Una policy mancante è un errore, mai un testo vuoto: il reviewer citerebbe il nulla.
        raise ToolError(f"La resource {uri} non è leggibile ({path.name}: {exc.strerror}).") from None
    m = re.match(r"^---\s*\n.*?\n---\s*\n", testo, re.S)          # via il frontmatter della skill
    return testo[m.end():] if m else testo


@mcp.resource("policy://aml/importi", name="policy-aml-importi", mime_type="text/markdown",
              description="Policy antiriciclaggio del LipariBank sugli importi: soglie, PEP, campi AML, "
                          "frazionamento. È la stessa fonte della skill policy-aml-importi: una sola copia.")
def policy_aml_importi() -> str:
    return _leggi_markdown(POLICY_AML, "policy://aml/importi")


@mcp.resource("policy://finbank/regole-bonifico", name="regole-bonifico", mime_type="text/markdown",
              description="Le regole che il backend applica a un bonifico (R1-R4), i suoi effetti (E1-E2) e i "
                          "controlli che oggi non fa (N1-N5), con il riferimento al codice.")
def regole_bonifico() -> str:
    return _leggi_markdown(REGOLE_BONIFICO, "policy://finbank/regole-bonifico")


# --------------------------------------------------------------------------- prompt

@mcp.prompt()
def review_cambiamento_movimenti(oggetto: str) -> str:
    """La richiesta di review per un cambiamento che tocca i movimenti, nella forma che chiede la compliance:
    stato reale dei conti e regole citate dalla fonte."""
    return (
        f"Fai la review di {oggetto} con il perimetro di reviewer-movimenti.\n"
        "1. Prima di affermare qualcosa su un saldo, leggilo con get_account_balance.\n"
        "2. Se il cambiamento tocca un bonifico, simula con simulate_transfer_what_if almeno un caso che "
        "dovrebbe passare e uno che dovrebbe essere rifiutato, e confronta l'esito con quello che farebbe "
        "il codice in review.\n"
        "3. Se serve lo storico, usa list_recent_movements e tieni conto di troncato.\n"
        "4. Cita le regole leggendole da policy://finbank/regole-bonifico e le soglie da policy://aml/importi "
        "(codice della regola e URI), non a memoria.\n"
        "5. Se un tool restituisce un errore, scrivi che il dato non è verificato e perché: non dedurlo dal codice.\n"
        "Rispondi nel formato della skill formato-rilievi."
    )


if __name__ == "__main__":
    mcp.run()   # stdio: nessuna porta aperta, nessun host da scegliere
