"""Quello che vede il modello, chiesto al server e non letto dal codice: tools/list,
resources/list e prompts/list via stdio, come la prima schermata dell'Inspector.

    python finbank-mcp/tests/ispeziona.py
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mcp_stdio import McpStdio  # noqa: E402

with McpStdio() as s:
    print(f"server: {s.inizializza['serverInfo']['name']} · protocollo {s.inizializza['protocolVersion']}\n")
    for nome, t in s.tools().items():
        print(f"TOOL {nome}   annotations={t.get('annotations')}")
        print("  inputSchema: " + json.dumps(t["inputSchema"], ensure_ascii=False))
        print("  description:\n    " + t["description"].strip().replace("\n", "\n    ") + "\n")
    for uri, r in s.risorse().items():
        print(f"RESOURCE {uri}  ({r.get('mimeType')})  {r.get('description', '')}")
    for p in s.richiesta("prompts/list")["prompts"]:
        print(f"PROMPT {p['name']}  argomenti={[a['name'] for a in p.get('arguments', [])]}")
