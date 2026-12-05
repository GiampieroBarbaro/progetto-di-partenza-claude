"""SDK simulato: sostituisce `query` senza chiamare l'API.

Ogni reviewer ha uno scenario: quanti turni fa, quanto dura un turno, quanti token
consuma, quali strumenti prova a usare e come finisce. I tentativi passano dagli hook
PreToolUse che l'orchestratore registra, esattamente come farebbe il CLI, così il
presidio viene provato sulla stessa strada che percorre in produzione.
Restituisce messaggi veri dell'SDK (AssistantMessage, ResultMessage)."""

from __future__ import annotations

import asyncio
import json
import re
import time
from dataclasses import dataclass, field

from claude_agent_sdk import AssistantMessage, ResultMessage, TextBlock


@dataclass
class Scenario:
    rilievi: list = field(default_factory=list)
    fuori_perimetro: list = field(default_factory=list)
    turni: int = 5
    secondi_per_turno: float = 0.05
    token_input: int = 8_000
    token_output: int = 600
    esito: str = "ok"                 # ok | crash | illeggibile | testo_json
    blocchi_per_messaggio: int = 1    # >1: lo stesso messaggio arriva in più blocchi (stesso message_id)
    tentativi: list = field(default_factory=list)   # [(tool_name, tool_input)] provati al primo turno


SCENARI: dict[str, Scenario] = {}
OPZIONI_VISTE: dict[str, object] = {}
DECISIONI: list[tuple[str, str, str]] = []     # (reviewer, tool, allow|deny|nessuna)
TURNI_ESEGUITI: list[tuple[str, float]] = []   # (reviewer, istante) per verificare gli stop


def reset(scenari: dict[str, Scenario]) -> None:
    SCENARI.clear(); SCENARI.update(scenari)
    OPZIONI_VISTE.clear(); DECISIONI.clear(); TURNI_ESEGUITI.clear()


async def _passa_dagli_hook(nome, options, tool, tool_input) -> str:
    decisione = "nessuna"
    for matcher in (options.hooks or {}).get("PreToolUse", []):
        if matcher.matcher and not re.fullmatch(matcher.matcher, tool):
            continue
        for h in matcher.hooks:
            out = await h({"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": tool_input}, "t", None)
            d = (out or {}).get("hookSpecificOutput", {}).get("permissionDecision")
            if d == "deny":
                return "deny"
            decisione = d or decisione
    return decisione


async def query(prompt: str, options):
    nome = re.search(r'reviewer = "([^"]+)"', prompt).group(1)
    sc = SCENARI[nome]
    OPZIONI_VISTE[nome] = options
    negati = []
    for turno in range(1, sc.turni + 1):
        if options.max_turns and turno > options.max_turns:
            yield ResultMessage(subtype="error_max_turns", duration_ms=0, duration_api_ms=0, is_error=True,
                                num_turns=turno - 1, session_id="s", total_cost_usd=None)
            return
        await asyncio.sleep(sc.secondi_per_turno)
        TURNI_ESEGUITI.append((nome, time.monotonic()))
        if turno == 1:
            for tool, tool_input in sc.tentativi:
                d = await _passa_dagli_hook(nome, options, tool, tool_input)
                DECISIONI.append((nome, tool, d))
                if d == "deny":
                    negati.append({"tool_name": tool})
        if sc.esito == "crash" and turno == 2:
            raise RuntimeError("connessione chiusa dal CLI (simulato)")
        usage = {"input_tokens": sc.token_input, "output_tokens": sc.token_output,
                 "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}
        for _ in range(sc.blocchi_per_messaggio):
            yield AssistantMessage(content=[TextBlock(text="...")], model="claude-sonnet",
                                   usage=usage, message_id=f"{nome}-{turno}")

    costo = sc.turni * (sc.token_input * 3 + sc.token_output * 15) / 1_000_000
    uscita = {"reviewer": nome, "oggetto": "src/main/java", "rilievi": sc.rilievi,
              "fuori_perimetro": sc.fuori_perimetro}
    comune = dict(subtype="success", duration_ms=0, duration_api_ms=0, is_error=False, num_turns=sc.turni,
                  session_id="s", total_cost_usd=costo, permission_denials=negati)
    # Come il CLI: con output_format il JSON si consegna chiamando lo strumento StructuredOutput,
    # che passa dagli hook come ogni altro. Se viene negato, l'agente ripiega sulla prosa.
    if options.output_format and sc.esito == "ok":
        d = await _passa_dagli_hook(nome, options, "StructuredOutput", uscita)
        DECISIONI.append((nome, "StructuredOutput", d))
        if d == "deny":
            negati.append({"tool_name": "StructuredOutput"})
            comune["permission_denials"] = negati
            yield ResultMessage(**comune, result="Non posso usare lo strumento di uscita; riassumo i rilievi a parole.")
            return
    if sc.esito == "illeggibile":
        yield ResultMessage(**comune, result="Ho trovato alcuni problemi, li elenco: 1) il saldo...")
    elif sc.esito == "testo_json":
        yield ResultMessage(**comune, result="```json\n" + json.dumps(uscita, ensure_ascii=False) + "\n```")
    else:
        yield ResultMessage(**comune, structured_output=uscita)
