# Istruzioni di progetto per Claude Code

## Deleghe ai reviewer: le policy le porta la sessione principale

Le resource MCP sono controllate dall'applicazione, non dal modello. In questo
progetto, dentro i subagent lo strumento che legge le resource
(`ReadMcpResourceTool`) non risulta disponibile anche se è nell'allowlist:
verificato il 7/12/2026, nessuna chiamata nei log dei reviewer, mentre dalla
sessione principale la lettura riesce. Quindi, **prima di delegare una review**:

- a `reviewer-compliance-importi`: leggi `policy://aml/importi` dal server
  `finbank-mcp` con `ReadMcpResourceTool` e incolla il testo **intero** nel
  prompt della delega, preceduto dalla riga
  `Testo di policy://aml/importi, letto ora dal server finbank-mcp:`;
- a `reviewer-movimenti`: lo stesso con `policy://finbank/regole-bonifico`.

Non riassumere e non riscrivere il testo: il reviewer deve citare la fonte, non
una parafrasi. Se la lettura fallisce, scrivilo nel prompt della delega: il
reviewer segnerà le soglie e le regole come non verificate.

Nella Code Review Suite (`code_review_suite.py`) ogni reviewer gira come agente
principale con il server collegato, quindi dovrebbe poter leggere la resource da
sé: non è ancora verificato con una run reale.
