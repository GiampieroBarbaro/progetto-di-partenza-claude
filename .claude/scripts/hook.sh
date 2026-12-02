#!/usr/bin/env bash
# Lancia uno script Python degli hook con l'interprete che c'è davvero:
# python3 (Linux, macOS), python o py (Windows, dove python3 è spesso solo
# l'alias che apre il Microsoft Store). Lo stdin passa intatto allo script.
#
# Uso: bash .claude/scripts/hook.sh <script.py>
# Se non trova Python 3.9+ esce con 2: per la guardia vuol dire bloccare
# (fail-closed); per il log, settings.json aggiunge "|| true".
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

for py in python3 python py; do
  if "$py" -c "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)" </dev/null >/dev/null 2>&1; then
    exec "$py" "$DIR/$1"
  fi
done

echo "Hook LipariBank: nessun Python 3.9+ trovato (provati python3, python, py)." >&2
exit 2
