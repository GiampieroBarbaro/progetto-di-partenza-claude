"""Un client MCP minimo, JSON-RPC su stdio, scritto a mano: avvia il server come lo avvia
Claude Code (processo figlio) e gli parla solo con il protocollo. Non dipende né da fastmcp
né dalla versione dell'SDK MCP installata: funziona con qualunque implementazione del server."""
import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
from importlib.util import find_spec
from pathlib import Path

QUI = Path(__file__).resolve().parent
SERVER = QUI.parent / "server.py"
PROTOCOLLO = "2025-06-18"


def ambiente(**extra) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("FINBANK_")}
    # fastmcp e httpx veri se ci sono; altrimenti i sostituti di tests/support (solo in questo repository)
    if find_spec("fastmcp") is None or find_spec("httpx") is None:
        env["PYTHONPATH"] = os.pathsep.join(p for p in (str(QUI / "support"), env.get("PYTHONPATH")) if p)
    env.update({k: str(v) for k, v in extra.items() if v is not None})
    return env


class ErroreProtocollo(Exception):
    pass


class McpStdio:
    def __init__(self, **env):
        self._stderr = tempfile.TemporaryFile(mode="w+", encoding="utf-8")
        self.p = subprocess.Popen([sys.executable, str(SERVER)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=self._stderr, env=ambiente(**env), cwd=tempfile.gettempdir(),
                                  text=True, encoding="utf-8", bufsize=1)
        self._righe: queue.Queue = queue.Queue()
        threading.Thread(target=self._leggi, daemon=True).start()
        self._id = 0
        self.inizializza = self.richiesta("initialize", {"protocolVersion": PROTOCOLLO, "capabilities": {},
                                                         "clientInfo": {"name": "collaudo", "version": "1"}})
        self._invia({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def _leggi(self):
        for riga in self.p.stdout:
            self._righe.put(riga)
        self._righe.put(None)

    def _invia(self, msg):
        self.p.stdin.write(json.dumps(msg) + "\n")
        self.p.stdin.flush()

    def richiesta(self, metodo, params=None, timeout=20):
        self._id += 1
        self._invia({"jsonrpc": "2.0", "id": self._id, "method": metodo, "params": params or {}})
        while True:
            riga = self._righe.get(timeout=timeout)
            if riga is None:
                raise ErroreProtocollo(f"il server si è chiuso. stderr:\n{self.stderr()}")
            try:
                msg = json.loads(riga)
            except json.JSONDecodeError:
                # su stdio stdout è solo protocollo: una riga che non è JSON è un difetto del server
                raise ErroreProtocollo(f"il server ha scritto su stdout qualcosa che non è JSON-RPC: {riga!r}")
            if msg.get("id") == self._id:
                if "error" in msg:
                    raise ErroreProtocollo(msg["error"])
                return msg["result"]

    # --------------------------------------------------------------- comodità
    def tools(self):
        return {t["name"]: t for t in self.richiesta("tools/list")["tools"]}

    def chiama(self, nome, argomenti):
        """(is_error, dati strutturati se ok / testo dell'errore se no)"""
        r = self.richiesta("tools/call", {"name": nome, "arguments": argomenti})
        testo = " ".join(c.get("text", "") for c in r.get("content", []))
        if r.get("isError"):
            return True, testo
        return False, r.get("structuredContent") or json.loads(testo)

    def risorse(self):
        return {r["uri"]: r for r in self.richiesta("resources/list")["resources"]}

    def leggi_risorsa(self, uri):
        return self.richiesta("resources/read", {"uri": uri})["contents"][0]["text"]

    def prompt(self, nome, argomenti):
        return self.richiesta("prompts/get", {"name": nome, "arguments": argomenti})

    def stderr(self):
        self._stderr.flush()
        self._stderr.seek(0)
        return self._stderr.read()

    def chiudi(self):
        try:
            self.p.stdin.close()
            self.p.wait(timeout=5)
        except Exception:
            self.p.kill()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.chiudi()
