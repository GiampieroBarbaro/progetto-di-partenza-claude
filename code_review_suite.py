"""Code Review Suite del LipariBank.

Lancia i quattro reviewer (`reviewer-*` in .claude/agents/) in parallelo sullo stesso
target, li tiene dentro tetti di token, durata e spesa, unisce i doppioni, riconcilia
le gravità discordanti e scrive in reviews/ un report Markdown (per le persone),
uno JSON (per il cancello sul merge) e il log della run con gli orari.

    uv run python code_review_suite.py src/main/java/com/lipari/bank/movement/
    uv run python code_review_suite.py --diff main...feature/commissione-bonifico

Exit code (per la pipeline):
    0  PASS        nessun rilievo bloccante, tutti i reviewer hanno consegnato
    1  FAIL        almeno un rilievo bloccante (CRITICAL o HIGH)
    2  ERRORE      la run non è partita (cartella sbagliata, reviewer o skill mancanti,
                   strumenti di scrittura, presidio non caricabile)
    3  INCOMPLETO  nessun bloccante trovato, ma un reviewer è caduto o un tetto ha fermato la run
"""

from __future__ import annotations

import argparse
import asyncio
import importlib.util
import json
import logging
import os
import re
import sys
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

import yaml
from claude_agent_sdk import (AssistantMessage, ClaudeAgentOptions, HookMatcher,
                              ResultMessage, query)

try:  # console Windows in cp1252: il print finale non deve far fallire una run già fatta
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except (AttributeError, ValueError):
    pass

# --------------------------------------------------------------------------- configurazione

REVIEWERS = [
    "reviewer-movimenti",
    "reviewer-compliance-importi",
    "reviewer-contratto-api",
    "reviewer-sicurezza",
]
GUARDIA = Path(".claude/scripts/guard-reviewer.py")   # lo stesso presidio degli hook di Claude Code

GRAVITA = ["CRITICAL", "HIGH", "MEDIUM", "LOW"]        # dalla più grave, come in formato-rilievi
RANGO = {g: i for i, g in enumerate(GRAVITA)}
BLOCCANTI = {"CRITICAL", "HIGH"}

# Bash è ammesso solo perché il presidio lo riduce a git diff/log/show/blame.
# Dal G3: la lettura delle resource MCP e i tool di finbank-mcp, che è in sola lettura per costruzione
# (nessun tool scrive: lo verificano i test in finbank-mcp/tests).
TOOL_CONSENTITI = {"Read", "Grep", "Glob", "Bash", "ReadMcpResourceTool", "ListMcpResourcesTool"}
SERVER_MCP_SOLA_LETTURA = "finbank-mcp"
PREFISSO_MCP = f"mcp__{SERVER_MCP_SOLA_LETTURA}__"
# Con output_format il CLI fa consegnare il JSON chiamando questo strumento: non legge
# né scrive file, e senza di lui l'agente ripiega sulla prosa e l'uscita non si interpreta.
TOOL_USCITA = "StructuredOutput"
TOOL_VIETATI = ["Edit", "Write", "MultiEdit", "NotebookEdit", "PowerShell", "Task", "Agent",
                "WebFetch", "WebSearch"]

# Tetti di default, calibrati sulla run reale del 5/12 (PR commissione-bonifico: 336.354 token,
# 0,51 USD, 52,6 s) a ~3x. La durata è arrotondata a 300 s per le PR più grandi di quella.
DEFAULT_MAX_TOKEN = 1_000_000
DEFAULT_MAX_SECONDI = 300
DEFAULT_MAX_USD = 1.5
DEFAULT_MAX_TURNI = 40
MAX_RILIEVI = 5          # formato-rilievi, regola 5
MAX_FUORI_PERIMETRO = 3  # formato-rilievi, regola 7

# Listino stimato in USD per milione di token: input, output, scrittura cache, lettura cache.
# Serve solo a fermare la run mentre gira; a fine reviewer vale il total_cost_usd dell'SDK.
# Da verificare sul listino in vigore.
LISTINO = {
    "haiku": (1.0, 5.0, 1.25, 0.10),
    "sonnet": (3.0, 15.0, 3.75, 0.30),
    "opus": (5.0, 25.0, 6.25, 0.50),
}

SCHEMA_USCITA = {
    "type": "object",
    "required": ["reviewer", "oggetto", "rilievi", "fuori_perimetro"],
    "properties": {
        "reviewer": {"type": "string"},
        "oggetto": {"type": "string"},
        "rilievi": {
            "type": "array",
            "maxItems": MAX_RILIEVI,
            "items": {
                "type": "object",
                "required": ["id", "difetto", "gravita", "file", "riga", "problema", "conseguenza",
                             "correzione_proposta", "applicata"],
                "properties": {
                    "id": {"type": "string"},
                    "difetto": {"type": "string"},
                    "gravita": {"type": "string", "enum": GRAVITA},
                    "file": {"type": "string"},
                    "riga": {"type": "integer"},
                    "problema": {"type": "string"},
                    "conseguenza": {"type": "string"},
                    "correzione_proposta": {"type": "string"},
                    "applicata": {"type": "boolean", "const": False},
                },
            },
        },
        "fuori_perimetro": {
            "type": "array",
            "maxItems": MAX_FUORI_PERIMETRO,
            "items": {
                "type": "object",
                "required": ["file", "riga", "reviewer_competente", "nota"],
                "properties": {
                    "file": {"type": "string"},
                    "riga": {"type": "integer"},
                    "reviewer_competente": {"type": "string"},
                    "nota": {"type": "string"},
                },
            },
        },
    },
}

log = logging.getLogger("suite")


# --------------------------------------------------------------------------- modello dati

class ErroreAvvio(Exception):
    """La run non può partire: va sistemata la configurazione, non rilanciata."""


class UscitaNonInterpretabile(Exception):
    """Il reviewer ha risposto, ma non nel formato concordato."""


class TettoSuperato(Exception):
    """Un tetto della run è stato superato: la run va interrotta, non solo segnalata."""


@dataclass
class Reviewer:
    nome: str
    prompt: str
    tools: list[str]
    model: str | None


@dataclass
class Rilievo:
    reviewer: str
    id: str
    difetto: str
    gravita: str
    file: str
    riga: int
    problema: str
    conseguenza: str
    correzione_proposta: str


@dataclass
class FuoriPerimetro:
    segnalato_da: str
    file: str
    riga: int
    reviewer_competente: str
    nota: str


@dataclass
class Esito:
    reviewer: str
    stato: str = "in corsa"          # completato | fallito | interrotto
    motivo: str | None = None
    rilievi: list[Rilievo] = field(default_factory=list)
    fuori_perimetro: list[FuoriPerimetro] = field(default_factory=list)
    inizio: float | None = None      # secondi dall'avvio della run
    fine: float | None = None
    turni: int | None = None
    token: int = 0
    usd: float = 0.0
    usd_da_sdk: bool = False
    bloccati: int = 0                # chiamate fermate dal presidio


@dataclass
class Consolidato:
    file: str
    riga: int
    gravita_cancello: str            # la più alta fra quelle date: è quella che conta il cancello
    discordante: bool
    pareri: list[Rilievo]            # tutti i rilievi originali uniti qui, nessuno scartato
    segnalato_anche_da: list[FuoriPerimetro] = field(default_factory=list)


# --------------------------------------------------------------------------- budget

class Budget:
    """Tetti della run intera, condivisi dai quattro reviewer e controllati a ogni messaggio."""

    def __init__(self, max_token: int, max_usd: float, max_secondi: float, t0: float):
        self.max_token, self.max_usd, self.max_secondi, self.t0 = max_token, max_usd, max_secondi, t0
        self.token = 0
        self.usd = 0.0
        self.input = self.output = self.cache_write = self.cache_read = 0
        self.superato: str | None = None

    def addebita(self, esito: Esito, usage: dict, model: str | None) -> None:
        i = int(usage.get("input_tokens") or 0)
        o = int(usage.get("output_tokens") or 0)
        cw = int(usage.get("cache_creation_input_tokens") or 0)
        cr = int(usage.get("cache_read_input_tokens") or 0)
        p_in, p_out, p_cw, p_cr = prezzi(model)
        usd = (i * p_in + o * p_out + cw * p_cw + cr * p_cr) / 1_000_000
        tok = i + o + cw + cr
        self.input += i; self.output += o; self.cache_write += cw; self.cache_read += cr
        self.token += tok; self.usd += usd
        esito.token += tok; esito.usd += usd
        self.verifica()

    def correggi_usd(self, esito: Esito, usd_reale: float) -> None:
        """A fine reviewer l'SDK dà il costo vero: sostituisce la stima."""
        self.usd += usd_reale - esito.usd
        esito.usd, esito.usd_da_sdk = usd_reale, True
        try:
            self.verifica()
        except TettoSuperato:
            pass  # il lavoro di questo reviewer è già pagato: si tiene; si fermano gli altri (vedi esegui)

    def verifica(self) -> None:
        if self.superato:
            raise TettoSuperato(self.superato)
        trascorsi = time.monotonic() - self.t0
        if self.token > self.max_token:
            self.superato = f"tetto token superato: {self.token:,} > {self.max_token:,}"
        elif self.usd > self.max_usd:
            self.superato = f"tetto spesa superato: {self.usd:.2f} USD > {self.max_usd:.2f} USD"
        elif trascorsi > self.max_secondi:
            self.superato = f"tetto durata superato: {trascorsi:.0f}s > {self.max_secondi:.0f}s"
        if self.superato:
            raise TettoSuperato(self.superato)


def prezzi(model: str | None) -> tuple[float, float, float, float]:
    m = (model or "sonnet").lower()
    for famiglia, p in LISTINO.items():
        if famiglia in m:
            return p
    return LISTINO["sonnet"]


# --------------------------------------------------------------------------- avvio

def leggi_markdown(path: Path) -> tuple[dict, str]:
    testo = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", testo, re.S)
    if not m:
        raise ErroreAvvio(f"{path}: frontmatter mancante")
    try:
        meta = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError as exc:
        raise ErroreAvvio(f"{path}: frontmatter non valido ({exc})") from None
    return meta, m.group(2).strip()


def come_lista(v) -> list[str]:
    if v is None:
        return []
    if isinstance(v, str):
        return [x.strip() for x in v.split(",") if x.strip()]
    return [str(x).strip() for x in v]


def carica_guardia(repo: Path):
    """Il presidio di ieri, caricato come modulo: una sola regola per Claude Code e per la suite."""
    path = repo / GUARDIA
    if not path.is_file():
        raise ErroreAvvio(f"presidio mancante: {path}. Senza presidio nessun reviewer parte con Bash.")
    try:
        spec = importlib.util.spec_from_file_location("guard_reviewer", path)
        modulo = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(modulo)
        modulo.STRUMENTI_DI_SCRITTURA, modulo.bash_consentito, modulo.traccia  # noqa: B018
    except Exception as exc:
        raise ErroreAvvio(f"presidio non caricabile ({path}): {exc}") from None
    return modulo


def carica_reviewer(repo: Path, nomi: list[str]) -> list[Reviewer]:
    """Ferma la run prima di spendere un token se la cartella o i reviewer non vanno."""
    cartella = repo / ".claude" / "agents"
    if not cartella.is_dir():
        raise ErroreAvvio(f"{cartella} non esiste: la suite va lanciata dalla radice del repository "
                          f"(o con --repo), non da una sottocartella")
    reviewers = []
    for nome in nomi:
        f = cartella / f"{nome}.md"
        if not f.is_file():
            raise ErroreAvvio(f"reviewer mancante: {f}")
        meta, corpo = leggi_markdown(f)
        tools = come_lista(meta.get("tools"))
        extra = {t for t in tools if t not in TOOL_CONSENTITI and not t.startswith(PREFISSO_MCP)}
        if extra or not tools:
            raise ErroreAvvio(f"{nome}: strumenti non ammessi per un reviewer: {sorted(extra) or 'nessuno dichiarato'}. "
                              f"Un reviewer non modifica quello che recensisce.")
        skills = come_lista(meta.get("skills"))
        if "formato-rilievi" not in skills:
            raise ErroreAvvio(f"{nome} non carica la skill formato-rilievi: la sua uscita non si potrebbe aggregare")
        testi = []
        for s in skills:
            sp = repo / ".claude" / "skills" / s / "SKILL.md"
            if not sp.is_file():
                raise ErroreAvvio(f"{nome}: skill mancante {sp}")
            testi.append(leggi_markdown(sp)[1])
        reviewers.append(Reviewer(nome=nome, prompt="\n\n".join([corpo, *testi]), tools=tools,
                                  model=meta.get("model")))
    return reviewers


def usa_mcp(rev: Reviewer) -> bool:
    """Gli serve il server: ne chiama i tool o ne legge le resource (le policy)."""
    return any(t.startswith(PREFISSO_MCP) or t in ("ReadMcpResourceTool", "ListMcpResourcesTool") for t in rev.tools)


def carica_mcp(repo: Path, reviewers: list[Reviewer]) -> dict:
    """La configurazione di finbank-mcp, presa da .mcp.json come la prende Claude Code (con le
    variabili ${VAR} e ${VAR:-default}). Serve solo se un reviewer dichiara i suoi tool."""
    if not any(usa_mcp(r) for r in reviewers):
        return {}
    path = repo / ".mcp.json"
    try:
        config = json.loads(path.read_text(encoding="utf-8"))["mcpServers"][SERVER_MCP_SOLA_LETTURA]
    except (OSError, ValueError, KeyError):
        raise ErroreAvvio(f"un reviewer usa i tool di {SERVER_MCP_SOLA_LETTURA}, ma {path} non lo dichiara") from None

    def espandi(v):
        if isinstance(v, str):
            return re.sub(r"\$\{([A-Za-z0-9_]+)(?::-([^}]*))?\}", lambda m: os.environ.get(m[1], m[2] or ""), v)
        if isinstance(v, list):
            return [espandi(x) for x in v]
        if isinstance(v, dict):
            return {k: espandi(x) for k, x in v.items()}
        return v

    return {SERVER_MCP_SOLA_LETTURA: espandi(config)}


def presidio(nome: str, tools: list[str], guardia):
    """PreToolUse dell'SDK. Qui il reviewer gira come agente principale, quindi l'hook di
    settings.json lo vede senza agent_type e lo lascerebbe passare: la stessa regola va
    applicata da qui, con il nome del reviewer. Fail-closed: un errore nel presidio blocca."""

    def nega(strumento: str, motivo: str) -> dict:
        guardia.traccia(f"BLOCCATO agent={nome} tool={strumento} motivo={motivo} origine=suite")
        return {"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "deny",
            "permissionDecisionReason": (f"Bloccato dal presidio dei reviewer: {motivo}. I reviewer non "
                                         f"modificano il codice: proponi la correzione nel campo "
                                         f"correzione_proposta e lascia applicata=false.")}}

    async def hook(evento, tool_use_id, contesto):
        strumento = (evento or {}).get("tool_name") or "?"
        try:
            if strumento == TOOL_USCITA:
                return {}
            if strumento in guardia.STRUMENTI_DI_SCRITTURA or strumento not in tools:
                return nega(strumento, f"{nome} ha tentato {strumento}")
            if strumento in ("Bash", "PowerShell"):
                comando = ((evento or {}).get("tool_input") or {}).get("command", "")
                ok, motivo = guardia.bash_consentito(comando)
                if not ok:
                    return nega(strumento, motivo)
                guardia.traccia(f"CONSENTITO agent={nome} tool={strumento} cmd={comando[:120]!r} origine=suite")
                # Bash non è in allowed_tools e la modalità è dontAsk: senza questo "allow"
                # anche il git diff legittimo verrebbe negato. Il via libera lo dà solo il presidio.
                return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow",
                                               "permissionDecisionReason": "git di sola lettura, consentito dal presidio"}}
            return {}
        except Exception as exc:
            return nega(strumento, f"errore del presidio ({exc})")

    return hook


# --------------------------------------------------------------------------- uscita dei reviewer

def interpreta(uscita, nome: str) -> tuple[list[Rilievo], list[FuoriPerimetro]]:
    """Valida l'uscita del reviewer. Tutto quello che non torna diventa UscitaNonInterpretabile."""
    obj = uscita
    if isinstance(obj, str):
        m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", obj, re.S) or re.search(r"(\{.*\})", obj, re.S)
        if not m:
            raise UscitaNonInterpretabile("nessun oggetto JSON nell'uscita")
        try:
            obj = json.loads(m.group(1))
        except json.JSONDecodeError as exc:
            raise UscitaNonInterpretabile(f"JSON non valido: {exc.msg} (car. {exc.pos})") from None
    if not isinstance(obj, dict) or not isinstance(obj.get("rilievi"), list):
        raise UscitaNonInterpretabile("manca la lista 'rilievi'")

    def riga_di(r: dict, n: int) -> int:
        try:
            v = int(r.get("riga"))
        except (TypeError, ValueError):
            raise UscitaNonInterpretabile(f"voce {n}: riga '{r.get('riga')}' non è un numero") from None
        if v < 1:
            raise UscitaNonInterpretabile(f"voce {n}: riga {v} non valida")
        return v

    rilievi = []
    for n, r in enumerate(obj["rilievi"], 1):
        if not isinstance(r, dict):
            raise UscitaNonInterpretabile(f"rilievo {n}: non è un oggetto")
        mancanti = [k for k in ("id", "gravita", "file", "problema") if not r.get(k)]
        if mancanti:
            raise UscitaNonInterpretabile(f"rilievo {n}: mancano {mancanti}")
        g = str(r["gravita"]).upper()
        if g not in RANGO:
            raise UscitaNonInterpretabile(f"rilievo {n}: gravità '{r['gravita']}' fuori scala")
        if r.get("applicata") is not False:
            raise UscitaNonInterpretabile(f"rilievo {n}: 'applicata' non è false: un reviewer non applica correzioni")
        rilievi.append(Rilievo(
            reviewer=nome, id=str(r["id"]), difetto=str(r.get("difetto") or "non-indicato").lower(),
            gravita=g, file=normalizza_path(str(r["file"])), riga=riga_di(r, n),
            problema=str(r["problema"]).strip(), conseguenza=str(r.get("conseguenza") or "").strip(),
            correzione_proposta=str(r.get("correzione_proposta") or "").strip()))

    fuori = []
    for n, f in enumerate(obj.get("fuori_perimetro") or [], 1):
        if not isinstance(f, dict) or not f.get("file"):
            raise UscitaNonInterpretabile(f"fuori_perimetro {n}: voce non valida")
        fuori.append(FuoriPerimetro(
            segnalato_da=nome, file=normalizza_path(str(f["file"])), riga=riga_di(f, n),
            reviewer_competente=str(f.get("reviewer_competente") or "nessuno").strip(),
            nota=str(f.get("nota") or "").strip()))
    return rilievi, fuori


def normalizza_path(p: str) -> str:
    p = p.replace("\\", "/").strip()
    while p.startswith("./"):
        p = p[2:]
    i = p.find("src/")  # percorsi assoluti: si tiene dalla radice dei sorgenti in poi
    return p[i:] if p.startswith("/") and i >= 0 else p.lstrip("/")


# --------------------------------------------------------------------------- esecuzione

def costruisci_prompt(rev: Reviewer, target: str, diff: str | None) -> str:
    oggetto = (f"la PR descritta dal diff `git diff {diff}` (leggilo con quel comando; il resto dei "
               f"file con Read, Grep e Glob)" if diff else f"`{target}`")
    return (f"Fai la review di {oggetto}, solo per il tuo perimetro. Usa reviewer = \"{rev.nome}\". "
            f"Rispondi solo con l'oggetto JSON della skill formato-rilievi.")


async def esegui(rev: Reviewer, target: str, diff: str | None, repo: Path, budget: Budget,
                 esito: Esito, max_turni: int, t0: float, guardia, mcp_servers: dict | None = None) -> Esito:
    """Un reviewer. Cade da solo (esito fallito) tranne quando sfora un tetto della run:
    in quel caso l'eccezione risale e l'orchestratore ferma anche gli altri."""
    esito.inizio = time.monotonic() - t0
    log.info("[%s] partito", rev.nome)
    visti: set[str] = set()
    risultato: ResultMessage | None = None
    try:
        async for msg in query(
            prompt=costruisci_prompt(rev, target, diff),
            options=ClaudeAgentOptions(
                cwd=str(repo),
                system_prompt=rev.prompt,
                tools=[t for t in rev.tools if not t.startswith("mcp__")],   # strumenti integrati che esistono per lui
                # Bash passa sempre dal presidio; StructuredOutput è il canale dell'uscita;
                # i tool MCP del suo .md sono approvati qui (gli altri del server non lo sono)
                allowed_tools=[t for t in rev.tools if t != "Bash"] + [TOOL_USCITA],
                mcp_servers=(mcp_servers or {}) if usa_mcp(rev) else {},
                disallowed_tools=TOOL_VIETATI,
                permission_mode="dontAsk",       # quello che non è consentito è negato, senza chiedere
                hooks={"PreToolUse": [HookMatcher(matcher=None, hooks=[presidio(rev.nome, rev.tools, guardia)])]},
                setting_sources=["project"],     # settings.json del progetto: modello e hook di ieri
                model=rev.model,
                max_turns=max_turni,
                max_budget_usd=budget.max_usd,   # rete di sicurezza per singolo reviewer
                output_format={"type": "json_schema", "schema": SCHEMA_USCITA},
            ),
        ):
            if isinstance(msg, AssistantMessage) and msg.usage:
                chiave = msg.message_id or str(id(msg))
                if chiave not in visti:          # più blocchi dello stesso messaggio: si paga una volta
                    visti.add(chiave)
                    budget.addebita(esito, msg.usage, rev.model)
            elif isinstance(msg, ResultMessage):
                risultato = msg
        if risultato is None:
            raise UscitaNonInterpretabile("il reviewer ha chiuso senza risultato finale")
        esito.turni = risultato.num_turns
        esito.bloccati = len(risultato.permission_denials or [])
        if risultato.total_cost_usd is not None:
            budget.correggi_usd(esito, risultato.total_cost_usd)
        if risultato.is_error or risultato.subtype != "success":
            motivi = {"error_max_turns": f"fermato al tetto di {max_turni} turni",
                      "error_max_budget_usd": "fermato dal tetto di spesa dell'SDK",
                      "error_max_structured_output_retries": "uscita non conforme allo schema"}
            raise RuntimeError(motivi.get(risultato.subtype, f"errore dell'agente: {risultato.subtype}"))
        uscita = risultato.structured_output if risultato.structured_output is not None else (risultato.result or "")
        esito.rilievi, esito.fuori_perimetro = interpreta(uscita, rev.nome)
        esito.stato = "completato"
    except TettoSuperato as exc:
        esito.stato, esito.motivo = "interrotto", str(exc)
        raise
    except asyncio.CancelledError:
        esito.stato = "interrotto"
        raise
    except UscitaNonInterpretabile as exc:
        esito.stato, esito.motivo = "fallito", f"uscita non interpretabile: {exc}"
    except Exception as exc:  # il reviewer cade da solo: gli altri consegnano
        esito.stato, esito.motivo = "fallito", f"{type(exc).__name__}: {exc}"
    finally:
        esito.fine = time.monotonic() - t0
        log.info("[%s] %s in %.1fs | turni %s | token %s | %.4f USD%s", rev.nome, esito.stato,
                 esito.fine - esito.inizio, esito.turni, f"{esito.token:,}", esito.usd,
                 f" | {esito.motivo}" if esito.motivo else "")
    if esito.stato == "completato" and budget.superato:
        raise TettoSuperato(budget.superato)  # consegna lui, ma la run si ferma qui
    return esito


async def esegui_tutti(reviewers: list[Reviewer], target: str, diff: str | None, repo: Path,
                       budget: Budget, max_turni: int, t0: float, guardia,
                       mcp_servers: dict | None = None) -> list[Esito]:
    esiti = {r.nome: Esito(reviewer=r.nome) for r in reviewers}
    tasks = [asyncio.create_task(esegui(r, target, diff, repo, budget, esiti[r.nome], max_turni, t0, guardia,
                                        mcp_servers), name=r.nome) for r in reviewers]
    # Si torna appena un tetto salta (FIRST_EXCEPTION) o alla scadenza della durata.
    _, in_corsa = await asyncio.wait(tasks, timeout=budget.max_secondi,
                                     return_when=asyncio.FIRST_EXCEPTION)
    if in_corsa:
        if not budget.superato:
            budget.superato = f"tetto durata superato: {budget.max_secondi:.0f}s"
        log.warning("STOP: %s, interrompo %d reviewer ancora in corsa", budget.superato, len(in_corsa))
        for t in in_corsa:
            t.cancel()
        await asyncio.gather(*in_corsa, return_exceptions=True)
    for t in tasks:
        e = esiti[t.get_name()]
        if e.stato in ("interrotto", "in corsa"):
            e.stato = "interrotto"
            e.motivo = e.motivo or f"fermato dall'orchestratore: {budget.superato}"
    return [esiti[r.nome] for r in reviewers]


# --------------------------------------------------------------------------- consolidamento

def _parole(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-zà-ù0-9]+", s.lower()) if len(w) > 3}


def simili(a: str, b: str, soglia: float = 0.3) -> bool:
    pa, pb = _parole(a), _parole(b)
    return bool(pa and pb) and len(pa & pb) / len(pa | pb) >= soglia


def stesso_difetto(a: Rilievo, b: Rilievo) -> bool:
    """Stesso file, righe vicine, reviewer diversi, e la stessa cosa: stesso slug di difetto
    o testo del problema simile. Lo stesso reviewer non si deduplica: se ha scritto due
    rilievi, sono due difetti. La riga da sola non basta: le assenze di un metodo stanno
    tutte sulla riga del metodo (formato-rilievi, regola 3)."""
    if a.reviewer == b.reviewer or a.file != b.file or abs(a.riga - b.riga) > 3:
        return False
    if a.difetto == b.difetto and a.difetto != "non-indicato":
        return True
    return simili(a.problema, b.problema)


def consolida(rilievi: list[Rilievo]) -> list[Consolidato]:
    padre = list(range(len(rilievi)))

    def radice(i: int) -> int:
        while padre[i] != i:
            padre[i] = padre[padre[i]]
            i = padre[i]
        return i

    for i in range(len(rilievi)):
        for j in range(i + 1, len(rilievi)):
            if stesso_difetto(rilievi[i], rilievi[j]):
                padre[radice(j)] = radice(i)

    gruppi: dict[int, list[Rilievo]] = {}
    for i, r in enumerate(rilievi):
        gruppi.setdefault(radice(i), []).append(r)

    out = []
    for pareri in gruppi.values():
        # due rilievi dello stesso reviewer uniti per transitività: si tiene il più grave dei suoi
        pareri.sort(key=lambda r: (RANGO[r.gravita], r.reviewer))
        out.append(Consolidato(
            file=pareri[0].file, riga=min(r.riga for r in pareri),
            gravita_cancello=pareri[0].gravita,
            discordante=len({r.gravita for r in pareri}) > 1,
            pareri=pareri))
    out.sort(key=lambda c: (RANGO[c.gravita_cancello], c.file, c.riga))
    return out


FINESTRA_FUORI_PERIMETRO = 10   # righe: chi passa un punto a un altro lo indica in modo approssimato


def incrocia_fuori_perimetro(consolidati: list[Consolidato], fuori: list[FuoriPerimetro],
                             esiti: list[Esito]) -> list[dict]:
    """Un punto messo in fuori_perimetro da un reviewer è lo stesso difetto di un rilievo del
    reviewer competente nello stesso file, se è vicino e ne parla: si attacca lì come conferma.
    Prima run reale: con ±3 righe e "il più vicino" 3 punti su 4 risultavano scoperti a torto
    (i reviewer citano righe diverse dello stesso metodo) e uno finiva sul rilievo sbagliato.
    Ora si sceglie il rilievo più simile (nota contro problema + slug del difetto), a parità
    il più vicino; oltre 3 righe serve almeno una parola in comune.
    Se il competente non l'ha visto, o è caduto, il punto resta nel report: non si perde."""
    stato = {e.reviewer: e.stato for e in esiti}
    scoperti = []
    for fp in fuori:
        migliore, chiave_migliore = None, None
        for c in consolidati:
            if c.file != fp.file:
                continue
            for p in c.pareri:
                distanza = abs(p.riga - fp.riga)
                if p.reviewer != fp.reviewer_competente or distanza > FINESTRA_FUORI_PERIMETRO:
                    continue
                pa = _parole(fp.nota)
                pb = _parole(f"{p.problema} {p.difetto.replace('-', ' ')}")
                somiglianza = len(pa & pb) / len(pa | pb) if pa and pb else 0.0
                if distanza > 3 and somiglianza == 0:
                    continue
                chiave = (somiglianza, -distanza)
                if chiave_migliore is None or chiave > chiave_migliore:
                    migliore, chiave_migliore = c, chiave
        if migliore is not None:
            migliore.segnalato_anche_da.append(fp)
            continue
        if fp.reviewer_competente not in stato:
            perche = "nessun reviewer della suite ne è competente"
        elif stato[fp.reviewer_competente] != "completato":
            perche = f"{fp.reviewer_competente} non ha consegnato ({stato[fp.reviewer_competente]})"
        else:
            perche = f"{fp.reviewer_competente} non ha un rilievo su quel punto"
        scoperti.append({**asdict(fp), "perche": perche})
    return scoperti


# --------------------------------------------------------------------------- report

def verifica_parallelo(esiti: list[Esito]) -> tuple[bool, str]:
    partiti = [e for e in esiti if e.inizio is not None and e.fine is not None]
    if len(partiti) < 2:
        return False, "meno di due reviewer partiti: parallelismo non verificabile"
    ultimo_avvio = max(e.inizio for e in partiti)
    prima_fine = min(e.fine for e in partiti)
    scarto = ultimo_avvio - min(e.inizio for e in partiti)
    ok = ultimo_avvio < prima_fine
    somma = sum(e.fine - e.inizio for e in partiti)
    durata = max(e.fine for e in partiti) - min(e.inizio for e in partiti)
    testo = (f"tutti partiti entro {scarto * 1000:.0f} ms; l'ultimo è partito prima che finisse il primo. "
             f"Durata {durata:.1f}s contro {somma:.1f}s se fossero andati in fila."
             if ok else "i reviewer NON si sono sovrapposti: l'esecuzione è stata in sequenza")
    return ok, testo


def esito_cancello(consolidati: list[Consolidato], esiti: list[Esito]) -> str:
    if any(c.gravita_cancello in BLOCCANTI for c in consolidati):
        return "FAIL"
    if any(e.stato != "completato" for e in esiti):
        return "INCOMPLETO"
    return "PASS"


def costruisci_dati(oggetto: str, run_id: str, avvio: datetime, esiti: list[Esito],
                    consolidati: list[Consolidato], scoperti: list[dict], budget: Budget,
                    durata: float) -> dict:
    grezzi = sum(len(e.rilievi) for e in esiti)
    par_ok, par_testo = verifica_parallelo(esiti)
    return {
        "run_id": run_id,
        "oggetto": oggetto,
        "avvio": avvio.isoformat(timespec="seconds"),
        "cancello": {"esito": esito_cancello(consolidati, esiti), "blocca_su": sorted(BLOCCANTI, key=RANGO.get),
                     "regola_gravita": "conservate tutte; il cancello usa la più alta"},
        "riepilogo": {"per_gravita": {g: sum(1 for c in consolidati if c.gravita_cancello == g) for g in GRAVITA},
                      "rilievi_grezzi": grezzi, "rilievi_unici": len(consolidati),
                      "discordanti": sum(1 for c in consolidati if c.discordante),
                      "fuori_perimetro_scoperti": len(scoperti)},
        "costo": {"durata_s": round(durata, 1), "token_totali": budget.token, "token_input": budget.input,
                  "token_output": budget.output, "token_cache_write": budget.cache_write,
                  "token_cache_read": budget.cache_read, "usd": round(budget.usd, 4),
                  "usd_fonte": "SDK" if all(e.usd_da_sdk for e in esiti if e.token) else "stima da listino"},
        "tetti": {"token": budget.max_token, "usd": budget.max_usd, "secondi": budget.max_secondi,
                  "superato": budget.superato},
        "parallelismo": {"verificato": par_ok, "dettaglio": par_testo},
        "reviewer": [{"nome": e.reviewer, "stato": e.stato, "motivo": e.motivo,
                      "inizio_s": _r(e.inizio), "fine_s": _r(e.fine), "turni": e.turni, "token": e.token,
                      "usd": round(e.usd, 4), "rilievi": len(e.rilievi), "bloccati_dal_presidio": e.bloccati}
                     for e in esiti],
        "rilievi": [{"file": c.file, "riga": c.riga, "gravita": c.gravita_cancello, "discordante": c.discordante,
                     "pareri": [asdict(p) for p in c.pareri],
                     "segnalato_anche_da": [asdict(f) for f in c.segnalato_anche_da]} for c in consolidati],
        "fuori_perimetro_scoperti": scoperti,
    }


def _r(x: float | None) -> float | None:
    return None if x is None else round(x, 2)


def rendi_markdown(d: dict) -> str:
    c, r, cost = d["cancello"], d["riepilogo"], d["costo"]
    righe = [f"# Code review di {d['oggetto']}", "",
             f"Run `{d['run_id']}` · avvio {d['avvio']} · **cancello: {c['esito']}** "
             f"(blocca su {', '.join(c['blocca_su'])})", ""]
    if d["tetti"]["superato"]:
        righe += [f"> **Run interrotta**: {d['tetti']['superato']}. I reviewer ancora in corsa sono stati fermati; "
                  f"il report contiene solo quello che è stato consegnato prima.", ""]
    righe += ["## Riepilogo per gravità", "", "| Gravità | Rilievi unici |", "|---|---|"]
    righe += [f"| {g} | {n} |" for g, n in r["per_gravita"].items()]
    righe += ["", f"Rilievi grezzi **{r['rilievi_grezzi']}** → unici **{r['rilievi_unici']}** dopo la deduplica; "
                  f"**{r['discordanti']}** con gravità discordante; **{r['fuori_perimetro_scoperti']}** punti "
                  f"fuori perimetro non coperti dal reviewer competente. Regola: {c['regola_gravita']}.", ""]

    righe += ["## Costo", "",
              f"- Durata: **{cost['durata_s']} s** (tetto {d['tetti']['secondi']:.0f} s)",
              f"- Token: **{cost['token_totali']:,}** (tetto {d['tetti']['token']:,}) — input {cost['token_input']:,}, "
              f"output {cost['token_output']:,}, cache scritta {cost['token_cache_write']:,}, "
              f"cache letta {cost['token_cache_read']:,}",
              f"- Spesa: **{cost['usd']:.4f} USD** (tetto {d['tetti']['usd']:.2f} USD; fonte: {cost['usd_fonte']})", "",
              "| Reviewer | Esito | Avvio (s) | Fine (s) | Turni | Token | USD | Rilievi | Bloccati |",
              "|---|---|---|---|---|---|---|---|---|"]
    for e in d["reviewer"]:
        righe.append(f"| {e['nome']} | {e['stato']} | {e['inizio_s']} | {e['fine_s']} | {e['turni'] or '–'} | "
                     f"{e['token']:,} | {e['usd']:.4f} | {e['rilievi']} | {e['bloccati_dal_presidio']} |")
    p = d["parallelismo"]
    righe += ["", f"Parallelismo: **{'verificato' if p['verificato'] else 'NON verificato'}** — {p['dettaglio']}", ""]

    righe += ["## Rilievi", ""]
    if not d["rilievi"]:
        righe += ["_Nessun rilievo dai reviewer che hanno consegnato._", ""]
    for n, f in enumerate(d["rilievi"], 1):
        primo = f["pareri"][0]
        righe += [f"### {n}. [{f['gravita']}] `{f['file']}:{f['riga']}` — {primo['problema']}", ""]
        if f["discordante"]:
            gravita = ", ".join(f"{x['reviewer']} ({x['id']}) → {x['gravita']}" for x in f["pareri"])
            righe += [f"> ⚠️ **Gravità discordante**: {gravita}. Il cancello conta {f['gravita']}.", ""]
        if len(f["pareri"]) > 1:
            righe += [f"Trovato da {len(f['pareri'])} reviewer, unito in un solo rilievo:", ""]
        for x in f["pareri"]:
            righe += [f"- **{x['reviewer']}** — {x['id']}, {x['gravita']}, riga {x['riga']}, `{x['difetto']}`",
                      f"  - Problema: {x['problema']}",
                      f"  - Conseguenza: {x['conseguenza']}",
                      f"  - Correzione proposta (non applicata): {x['correzione_proposta']}"]
        for s in f["segnalato_anche_da"]:
            righe.append(f"- Segnalato anche da **{s['segnalato_da']}** come fuori perimetro (riga {s['riga']}): {s['nota']}")
        righe.append("")

    righe += ["## Fuori perimetro non coperti", "",
              "Punti che un reviewer ha passato a un altro, senza un rilievo corrispondente del competente.", ""]
    righe += [f"- `{s['file']}:{s['riga']}` — da **{s['segnalato_da']}** per **{s['reviewer_competente']}**: "
              f"{s['nota']} _({s['perche']})_" for s in d["fuori_perimetro_scoperti"]] or ["_Nessuno._"]
    righe.append("")

    falliti = [e for e in d["reviewer"] if e["stato"] != "completato"]
    righe += ["## Sezioni fallite", ""]
    righe += [f"- **{e['nome']}** — {e['stato']}: {e['motivo']}" for e in falliti] or ["_Nessuna._"]
    righe.append("")
    return "\n".join(righe)


# --------------------------------------------------------------------------- main

def configura_log(path: Path) -> None:
    fmt = logging.Formatter("%(asctime)s.%(msecs)03d %(levelname)-7s %(message)s", "%H:%M:%S")
    log.handlers.clear()
    log.setLevel(logging.INFO)
    path.parent.mkdir(parents=True, exist_ok=True)
    for h in (logging.StreamHandler(sys.stderr), logging.FileHandler(path, mode="a", encoding="utf-8")):
        h.setFormatter(fmt)
        log.addHandler(h)


async def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Code Review Suite del LipariBank")
    ap.add_argument("target", nargs="?", default=None,
                    help="file o cartella da rivedere, relativo alla radice del repository")
    ap.add_argument("--diff", help="range git da rivedere come PR, es. main...feature/commissione-bonifico")
    ap.add_argument("--repo", default=".", help="radice del repository (default: cartella corrente)")
    ap.add_argument("--reviewers", default=",".join(REVIEWERS))
    ap.add_argument("--max-token", type=int, default=DEFAULT_MAX_TOKEN)
    ap.add_argument("--max-usd", type=float, default=DEFAULT_MAX_USD)
    ap.add_argument("--max-secondi", type=float, default=DEFAULT_MAX_SECONDI)
    ap.add_argument("--max-turni", type=int, default=DEFAULT_MAX_TURNI)
    ap.add_argument("--out-dir", default="reviews", help="dove scrivere report e log (default: reviews/)")
    a = ap.parse_args(argv)
    if not a.target and not a.diff:
        ap.error("indica un target o un --diff")

    repo = Path(a.repo).resolve()
    run_id = f"suite-{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:6]}"
    out_dir = Path(a.out_dir) if Path(a.out_dir).is_absolute() else repo / a.out_dir
    base = out_dir / f"review-{run_id}"
    configura_log(base.with_suffix(".log"))
    os.environ["CLAUDE_PROJECT_DIR"] = str(repo)   # il presidio scrive in .claude/logs/routing.log del progetto
    oggetto = f"`git diff {a.diff}`" if a.diff else f"`{a.target}`"
    try:
        if a.target and not (repo / a.target).exists():
            raise ErroreAvvio(f"il target '{a.target}' non esiste sotto {repo}: cartella sbagliata?")
        guardia = carica_guardia(repo)
        reviewers = carica_reviewer(repo, [n.strip() for n in a.reviewers.split(",") if n.strip()])
        mcp_servers = carica_mcp(repo, reviewers)
    except ErroreAvvio as exc:
        log.error("run non avviata: %s", exc)
        return 2

    log.info("run %s su %s | %d reviewer | tetti: %s token, %.2f USD, %.0fs, %d turni",
             run_id, oggetto, len(reviewers), f"{a.max_token:,}", a.max_usd, a.max_secondi, a.max_turni)
    avvio = datetime.now().astimezone()
    t0 = time.monotonic()
    budget = Budget(a.max_token, a.max_usd, a.max_secondi, t0)
    esiti = await esegui_tutti(reviewers, a.target or ".", a.diff, repo, budget, a.max_turni, t0, guardia,
                               mcp_servers)
    durata = time.monotonic() - t0

    tutti = [r for e in esiti for r in e.rilievi]
    consolidati = consolida(tutti)
    scoperti = incrocia_fuori_perimetro(consolidati, [f for e in esiti for f in e.fuori_perimetro], esiti)
    log.info("consolidamento: %d rilievi grezzi -> %d unici, %d discordanti, %d fuori perimetro scoperti",
             len(tutti), len(consolidati), sum(c.discordante for c in consolidati), len(scoperti))

    dati = costruisci_dati(oggetto, run_id, avvio, esiti, consolidati, scoperti, budget, durata)
    base.with_suffix(".md").write_text(rendi_markdown(dati), encoding="utf-8")
    base.with_suffix(".json").write_text(json.dumps(dati, indent=2, ensure_ascii=False), encoding="utf-8")
    esito = dati["cancello"]["esito"]
    log.info("fine run %s: cancello %s | %.1fs | %s token | %.4f USD | report: %s.md / .json",
             run_id, esito, durata, f"{budget.token:,}", budget.usd, base)
    return {"PASS": 0, "FAIL": 1, "INCOMPLETO": 3}[esito]


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
