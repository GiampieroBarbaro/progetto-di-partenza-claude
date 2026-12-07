#!/usr/bin/env bash
# Prova il presidio nei due sensi, senza aprire Claude Code:
# deve bloccare (exit 2) quello che deve, e lasciar passare (exit 0) il resto.
# Uso, dalla radice del repository:  bash .claude/scripts/test-guard.sh
set -u
HOOK="$(dirname "$0")/hook.sh"   # stesso percorso che usa settings.json
export CLAUDE_PROJECT_DIR="$(mktemp -d)"   # il log di prova non sporca il repo
fallite=0

prova() {  # $1 = exit atteso, $2 = descrizione, $3 = JSON dell'evento
  printf '%s' "$3" | bash "$HOOK" guard-reviewer.py 2>/dev/null
  local got=$?
  if [ "$got" = "$1" ]; then echo "ok    [$got] $2"; else echo "FALLITA [atteso $1, ottenuto $got] $2"; fallite=$((fallite+1)); fi
}

F='"file_path":"src/main/java/com/lipari/bank/movement/MovementService.java"'

echo "--- deve BLOCCARE (2)"
prova 2 "reviewer-movimenti prova Edit"              "{\"agent_type\":\"reviewer-movimenti\",\"tool_name\":\"Edit\",\"tool_input\":{$F}}"
prova 2 "reviewer-contratto-api prova Write"         "{\"agent_type\":\"reviewer-contratto-api\",\"tool_name\":\"Write\",\"tool_input\":{$F}}"
prova 2 "reviewer-compliance-importi prova MultiEdit" "{\"agent_type\":\"reviewer-compliance-importi\",\"tool_name\":\"MultiEdit\",\"tool_input\":{$F}}"
prova 2 "reviewer-sicurezza (G2) prova Edit"        "{\"agent_type\":\"reviewer-sicurezza\",\"tool_name\":\"Edit\",\"tool_input\":{$F}}"
prova 2 "reviewer usa sed -i via Bash"               '{"agent_type":"reviewer-movimenti","tool_name":"Bash","tool_input":{"command":"sed -i s/a/b/ src/X.java"}}'
prova 2 "reviewer usa redirect via Bash"             '{"agent_type":"reviewer-movimenti","tool_name":"Bash","tool_input":{"command":"git show HEAD:a.java > src/a.java"}}'
prova 2 "reviewer concatena comandi"                 '{"agent_type":"reviewer-movimenti","tool_name":"Bash","tool_input":{"command":"git diff; rm -rf src"}}'
prova 2 "reviewer git diff --output"                 '{"agent_type":"reviewer-movimenti","tool_name":"Bash","tool_input":{"command":"git diff --output=src/a.java"}}'
prova 2 "reviewer git commit"                        '{"agent_type":"reviewer-movimenti","tool_name":"Bash","tool_input":{"command":"git commit -am fix"}}'
prova 2 "reviewer mvn test"                          '{"agent_type":"reviewer-compliance-importi","tool_name":"Bash","tool_input":{"command":"mvn test"}}'
prova 2 "reviewer usa PowerShell per scrivere"       '{"agent_type":"reviewer-movimenti","tool_name":"PowerShell","tool_input":{"command":"Set-Content src/X.java x"}}'
prova 2 "input illeggibile (fail-closed)"            'non json'

echo "--- deve LASCIAR PASSARE (0)"
prova 0 "reviewer legge un file"                     "{\"agent_type\":\"reviewer-movimenti\",\"tool_name\":\"Read\",\"tool_input\":{$F}}"
prova 0 "reviewer simula un bonifico (G3, MCP)"     '{"agent_type":"reviewer-movimenti","tool_name":"mcp__finbank-mcp__simulate_transfer_what_if","tool_input":{"richiesta":{"from_account_id":1,"to_account_id":2,"amount":"100"}}}'
prova 0 "reviewer git diff main...HEAD"              '{"agent_type":"reviewer-movimenti","tool_name":"Bash","tool_input":{"command":"git diff main...HEAD -- src/"}}'
prova 0 "reviewer git diff da PowerShell"           '{"agent_type":"reviewer-movimenti","tool_name":"PowerShell","tool_input":{"command":"git diff main...HEAD"}}'
prova 0 "reviewer git log -n 5"                      '{"agent_type":"reviewer-contratto-api","tool_name":"Bash","tool_input":{"command":"git log -n 5 --oneline"}}'
prova 0 "sessione principale scrive la review .md"   '{"tool_name":"Write","tool_input":{"file_path":"reviews/review-MovementService.md"}}'
prova 0 "sessione principale modifica il codice"     "{\"tool_name\":\"Edit\",\"tool_input\":{$F}}"
prova 0 "sessione principale lancia mvn test"        '{"tool_name":"Bash","tool_input":{"command":"mvn test"}}'
prova 0 "altro subagent (Explore) usa Bash"          '{"agent_type":"Explore","tool_name":"Bash","tool_input":{"command":"ls"}}'

echo "--- log di prova:"; cat "$CLAUDE_PROJECT_DIR/.claude/logs/routing.log"
rm -rf "$CLAUDE_PROJECT_DIR"
[ "$fallite" = 0 ] && echo "TUTTE LE PROVE PASSATE" || { echo "$fallite PROVE FALLITE"; exit 1; }
