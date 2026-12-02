#!/usr/bin/env python3
"""Presidio PreToolUse dei reviewer del LipariBank.

Regola: un subagent il cui nome inizia con `reviewer-` non scrive nessun file e
esegue solo i comandi git di sola lettura autorizzati, da Bash o da PowerShell
(lo strumento shell di Claude Code su Windows). Tutto il resto della
sessione (sessione principale, altri subagent) passa senza vincoli.

Exit 0 = consentito. Exit 2 = bloccato: Claude Code annulla la chiamata e
rimanda il messaggio su stderr al modello. Exit 1 NON blocca, quindi qui non
si usa mai.

Fail-closed: se l'input non si legge, si blocca (exit 2).
"""
import datetime
import json
import os
import pathlib
import re
import shlex
import sys

PREFISSO_REVIEWER = "reviewer-"
STRUMENTI_DI_SCRITTURA = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
GIT_CONSENTITI = {"diff", "log", "show", "blame"}
# Opzioni git che scrivono su file o eseguono programmi esterni.
OPZIONI_VIETATE = ("--output", "--ext-diff", "--textconv")
METACARATTERI = re.compile(r"[;&|`$<>\n\\]")


def traccia(riga: str) -> None:
    """Scrive nel log di routing; un errore di log non cambia mai la decisione."""
    try:
        base = pathlib.Path(os.environ.get("CLAUDE_PROJECT_DIR", "."))
        cartella = base / ".claude" / "logs"
        cartella.mkdir(parents=True, exist_ok=True)
        ora = datetime.datetime.now().isoformat(timespec="seconds")
        with (cartella / "routing.log").open("a", encoding="utf-8") as f:
            f.write(f"{ora} {riga}\n")
    except Exception:
        pass


def blocca(motivo: str, agente: str, strumento: str) -> None:
    traccia(f"BLOCCATO agent={agente} tool={strumento} motivo={motivo}")
    print(
        f"Bloccato dal presidio dei reviewer: {motivo}. "
        "I reviewer non modificano il codice: proponi la correzione nel campo "
        "correzione_proposta e lascia applicata=false.",
        file=sys.stderr,
    )
    sys.exit(2)


def bash_consentito(comando: str) -> tuple[bool, str]:
    if METACARATTERI.search(comando):
        return False, "il comando contiene operatori di shell (;, &, |, $, >, <, backtick)"
    try:
        parti = shlex.split(comando)
    except ValueError:
        return False, "il comando non si interpreta in modo univoco"
    if len(parti) < 2 or parti[0] != "git" or parti[1] not in GIT_CONSENTITI:
        return False, f"comando non autorizzato: consentiti solo git {', '.join(sorted(GIT_CONSENTITI))}"
    for p in parti[2:]:
        if p.startswith(OPZIONI_VIETATE):
            return False, f"opzione git non autorizzata: {p}"
    return True, ""


def main() -> None:
    try:
        evento = json.load(sys.stdin)
    except Exception:
        print("Presidio dei reviewer: input dell'hook non leggibile, chiamata bloccata.", file=sys.stderr)
        sys.exit(2)

    agente = evento.get("agent_type") or ""
    strumento = evento.get("tool_name") or ""

    if not agente.startswith(PREFISSO_REVIEWER):
        sys.exit(0)

    if strumento in STRUMENTI_DI_SCRITTURA:
        blocca(f"{agente} ha tentato {strumento}", agente, strumento)

    if strumento in ("Bash", "PowerShell"):
        comando = (evento.get("tool_input") or {}).get("command", "")
        ok, motivo = bash_consentito(comando)
        if not ok:
            blocca(motivo, agente, strumento)
        traccia(f"CONSENTITO agent={agente} tool={strumento} cmd={comando[:120]!r}")

    sys.exit(0)


if __name__ == "__main__":
    main()
