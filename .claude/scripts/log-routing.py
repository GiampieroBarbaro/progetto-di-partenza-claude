#!/usr/bin/env python3
"""Run trace del routing: quale subagent parte, su quale richiesta, e quando finisce.

Sostituisce log-tool.py di Gino. Registra solo la delega ai subagent
(PreToolUse su Task/Agent), il loro inizio e fine (SubagentStart/SubagentStop) e,
dal Giorno 3, le chiamate al server finbank-mcp (tool mcp__finbank-mcp__* e
letture di resource) con l'agente che le fa: è la prova che un reviewer ha letto
un dato reale invece di dedurlo. Non registra ogni lettura di file. Scrive in .claude/logs/routing.log dentro il progetto
(ignorato da git) e tronca i testi: nel log non finiscono contenuti di file.

Non blocca mai la sessione: qualunque errore finisce in exit 0.
"""
import datetime
import json
import os
import pathlib
import sys


def corto(testo, n=160):
    testo = " ".join(str(testo or "").split())
    return testo if len(testo) <= n else testo[: n - 1] + "…"


def main() -> None:
    evento = json.load(sys.stdin)
    nome_evento = evento.get("hook_event_name", "")

    strumento = evento.get("tool_name", "")
    if nome_evento == "PreToolUse" and (strumento.startswith("mcp__finbank-mcp__")
                                        or strumento in ("ReadMcpResourceTool", "ListMcpResourcesTool")):
        inp = evento.get("tool_input") or {}
        chi = evento.get("agent_type") or "sessione-principale"
        riga = f"MCP agent={chi} tool={strumento} argomenti={corto(json.dumps(inp, ensure_ascii=False))}"
    elif nome_evento == "PreToolUse":
        inp = evento.get("tool_input") or {}
        riga = (f"DELEGA subagent={inp.get('subagent_type', '?')} "
                f"descrizione={corto(inp.get('description'), 80)!r} "
                f"prompt={corto(inp.get('prompt'))!r}")
    elif nome_evento in ("SubagentStart", "SubagentStop"):
        fase = "AVVIO" if nome_evento == "SubagentStart" else "FINE"
        riga = f"{fase} agent={evento.get('agent_type', '?')} id={evento.get('agent_id', '?')}"
    else:
        return

    base = pathlib.Path(os.environ.get("CLAUDE_PROJECT_DIR", "."))
    cartella = base / ".claude" / "logs"
    cartella.mkdir(parents=True, exist_ok=True)
    ora = datetime.datetime.now().isoformat(timespec="seconds")
    with (cartella / "routing.log").open("a", encoding="utf-8") as f:
        f.write(f"{ora} {riga}\n")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
