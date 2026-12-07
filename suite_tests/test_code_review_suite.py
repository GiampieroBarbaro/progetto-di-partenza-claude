"""Prove della Code Review Suite con l'SDK simulato: i punti in cui può rompersi.

    uv run pytest -q suite_tests/
"""

from __future__ import annotations

import asyncio
import json
import shutil
import sys
from pathlib import Path

import pytest

QUI = Path(__file__).resolve().parent
RADICE = QUI.parent
sys.path[:0] = [str(RADICE), str(QUI)]

import code_review_suite as suite  # noqa: E402
import fake_sdk  # noqa: E402
from fake_sdk import Scenario  # noqa: E402

suite.query = fake_sdk.query

SVC = "src/main/java/com/lipari/bank/movement/MovementService.java"
CTRL = "src/main/java/com/lipari/bank/movement/MovementController.java"
JWT = "src/main/java/com/lipari/bank/security/JwtService.java"
YML = "src/main/resources/application.yml"


def r(id_, difetto, g, file, riga, problema):
    return {"id": id_, "difetto": difetto, "gravita": g, "file": file, "riga": riga, "problema": problema,
            "conseguenza": "conseguenza", "correzione_proposta": "correzione", "applicata": False}


def fp(file, riga, chi, nota):
    return {"file": file, "riga": riga, "reviewer_competente": chi, "nota": nota}


# Sul codice vero del LipariBank. Costruito per mettere alla prova il consolidamento:
# - MOV-2 e IMP-4 stanno sulla STESSA riga (24, il metodo transfer: regola 3 per le assenze)
#   ma sono due difetti diversi: non vanno uniti;
# - SEC-1 e API-4 sono lo stesso difetto (dati di altri clienti) visto da due lenti, con gravità diverse;
# - un fuori_perimetro trova il rilievo del competente (si attacca), uno no (resta nel report).
NORMALE = {
    "reviewer-movimenti": dict(
        rilievi=[r("MOV-3", "saldo-senza-lock", "CRITICAL", SVC, 38, "Saldo letto, ricalcolato e salvato senza lock"),
                 r("MOV-2", "idempotenza-mancante", "CRITICAL", SVC, 24, "Il trasferimento non ha una chiave idempotente")],
        fuori_perimetro=[fp(SVC, 29, "reviewer-sicurezza", "Nessuna verifica che fromAccountId sia dell'utente"),
                         fp(SVC, 39, "reviewer-compliance-importi", "Valuta dei due conti non confrontata")]),
    "reviewer-compliance-importi": dict(
        rilievi=[r("IMP-4", "limite-operativo-mancante", "HIGH", SVC, 24, "Nessun limite per operazione o giornaliero"),
                 r("IMP-3", "valuta-non-verificata", "HIGH", SVC, 39, "Importo sommato fra conti senza controllo della valuta")],
        fuori_perimetro=[fp(SVC, 38, "reviewer-movimenti", "Aggiornamento del saldo senza protezione")]),
    "reviewer-contratto-api": dict(
        rilievi=[r("API-2", "status-code-errato", "MEDIUM", CTRL, 21, "Il bonifico risponde 200 invece di 201"),
                 r("API-4", "proprietario-non-verificato", "HIGH", CTRL, 26,
                   "La lista restituisce i movimenti di qualunque accountId, anche di altri clienti")]),
    "reviewer-sicurezza": dict(
        rilievi=[r("SEC-1", "proprietario-non-verificato", "CRITICAL", CTRL, 26,
                   "accountId preso dalla richiesta senza verificare che sia dell'utente autenticato"),
                 r("SEC-3", "segreto-in-chiaro", "CRITICAL", JWT, 13, "Chiave di firma JWT scritta nel codice"),
                 r("SEC-4", "segreto-in-chiaro", "CRITICAL", YML, 7, "Password del database in chiaro")]),
}


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    shutil.copytree(RADICE / ".claude", tmp_path / ".claude",
                    ignore=shutil.ignore_patterns("logs"))
    shutil.copy(RADICE / ".mcp.json", tmp_path / ".mcp.json")
    for f in (SVC, CTRL):
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(RADICE / f, tmp_path / f)
    return tmp_path


def scenari(**sovrascrivi) -> dict[str, Scenario]:
    s = {n: Scenario(**NORMALE[n], turni=4 + i) for i, n in enumerate(NORMALE)}
    s.update(sovrascrivi)
    return s


def lancia(repo: Path, sc: dict[str, Scenario], *extra: str, target: str = "src/main/java"):
    fake_sdk.reset(sc)
    prima = set((repo / "reviews").glob("review-suite-*.json"))
    args = ([target] if target else []) + ["--repo", str(repo), *extra]
    rc = asyncio.run(suite.main(args))
    nuovi = set((repo / "reviews").glob("review-suite-*.json")) - prima   # il report di QUESTA run
    if not nuovi:
        return rc, {}, ""
    (report,) = nuovi
    d = json.loads(report.read_text(encoding="utf-8"))
    return rc, d, report.with_suffix(".md").read_text(encoding="utf-8")


# ----------------------------------------------------------------------------- caso normale

def test_caso_normale(repo):
    rc, d, md = lancia(repo, scenari())
    assert rc == 1 and d["cancello"]["esito"] == "FAIL"
    assert all(x["stato"] == "completato" for x in d["reviewer"])
    assert d["parallelismo"]["verificato"], d["parallelismo"]
    inizi = [x["inizio_s"] for x in d["reviewer"]]
    assert max(inizi) - min(inizi) < 0.05
    rp = d["riepilogo"]
    assert (rp["rilievi_grezzi"], rp["rilievi_unici"], rp["discordanti"]) == (9, 8, 1)
    assert rp["per_gravita"] == {"CRITICAL": 5, "HIGH": 2, "MEDIUM": 1, "LOW": 0}
    log = (repo / "reviews" / f"review-{d['run_id']}.log").read_text()
    assert log.count("] partito") == 4                              # gli orari sono nel log


def test_assenze_sulla_stessa_riga_restano_due_difetti(repo):
    _, d, _ = lancia(repo, scenari())
    riga24 = [x for x in d["rilievi"] if x["file"] == SVC and x["riga"] == 24]
    assert sorted(p["id"] for x in riga24 for p in x["pareri"]) == ["IMP-4", "MOV-2"]
    assert len(riga24) == 2                                         # stessa riga, due difetti


def test_stesso_difetto_da_due_lenti_conserva_entrambe_le_gravita(repo):
    _, d, md = lancia(repo, scenari())
    disc = [x for x in d["rilievi"] if x["discordante"]]
    assert len(disc) == 1 and disc[0]["gravita"] == "CRITICAL"
    assert {(p["reviewer"], p["gravita"]) for p in disc[0]["pareri"]} == {
        ("reviewer-sicurezza", "CRITICAL"), ("reviewer-contratto-api", "HIGH")}
    assert "Gravità discordante" in md


def test_fuori_perimetro_incrociato_con_il_competente(repo):
    _, d, md = lancia(repo, scenari())
    lock = next(x for x in d["rilievi"] if x["pareri"][0]["id"] == "MOV-3")
    assert [s["segnalato_da"] for s in lock["segnalato_anche_da"]] == ["reviewer-compliance-importi"]
    scoperti = d["fuori_perimetro_scoperti"]
    assert len(scoperti) == 1 and scoperti[0]["reviewer_competente"] == "reviewer-sicurezza"
    assert "non ha un rilievo su quel punto" in scoperti[0]["perche"]
    assert "## Fuori perimetro non coperti" in md


def test_fuori_perimetro_di_un_reviewer_caduto_non_si_perde(repo):
    rc, d, _ = lancia(repo, scenari(**{"reviewer-movimenti": Scenario(esito="crash")}))
    lock_fp = [s for s in d["fuori_perimetro_scoperti"] if s["reviewer_competente"] == "reviewer-movimenti"]
    assert lock_fp and "non ha consegnato" in lock_fp[0]["perche"]


# ----------------------------------------------------------------------------- presidio

def test_presidio_vale_anche_dentro_la_suite(repo):
    tentativi = [("Bash", {"command": "git diff main...HEAD"}),
                 ("Edit", {"file_path": SVC}),
                 ("Bash", {"command": "sed -i s/a/b/ " + SVC}),
                 ("Bash", {"command": "git diff; rm -rf src"}),
                 ("Write", {"file_path": SVC}),
                 ("Read", {"file_path": SVC})]
    s = scenari(**{"reviewer-sicurezza": Scenario(**NORMALE["reviewer-sicurezza"], tentativi=tentativi)})
    _, d, _ = lancia(repo, s)
    decisioni = [(t, x) for n, t, x in fake_sdk.DECISIONI if n == "reviewer-sicurezza" and t != "StructuredOutput"]
    assert decisioni == [("Bash", "allow"), ("Edit", "deny"), ("Bash", "deny"), ("Bash", "deny"),
                         ("Write", "deny"), ("Read", "nessuna")]
    routing = (repo / ".claude/logs/routing.log").read_text(encoding="utf-8")
    assert routing.count("BLOCCATO agent=reviewer-sicurezza") == 4 and "origine=suite" in routing
    assert next(x for x in d["reviewer"] if x["nome"] == "reviewer-sicurezza")["bloccati_dal_presidio"] == 4


def test_il_presidio_non_blocca_la_consegna_del_json(repo):
    # Run reale del 5/12: con StructuredOutput negato, due reviewer su quattro hanno
    # risposto in prosa e sono finiti "falliti: nessun oggetto JSON nell'uscita".
    rc, d, _ = lancia(repo, scenari())
    uscite = [(n, x) for n, t, x in fake_sdk.DECISIONI if t == "StructuredOutput"]
    assert len(uscite) == 4 and all(x != "deny" for _, x in uscite)
    assert all(x["stato"] == "completato" and x["bloccati_dal_presidio"] == 0 for x in d["reviewer"])
    for opt in fake_sdk.OPZIONI_VISTE.values():
        assert "StructuredOutput" in opt.allowed_tools


def test_opzioni_passate_all_agente(repo):
    lancia(repo, scenari())
    for nome, opt in fake_sdk.OPZIONI_VISTE.items():
        assert set(opt.tools) <= {"Read", "Grep", "Glob", "Bash", "ReadMcpResourceTool"}, nome
        assert "Bash" not in opt.allowed_tools                      # Bash passa sempre dal presidio
        assert {"Edit", "Write", "MultiEdit"} <= set(opt.disallowed_tools)
        assert opt.permission_mode == "dontAsk" and opt.max_turns and opt.max_budget_usd
        assert "PreToolUse" in opt.hooks
    assert "policy-aml-importi" not in fake_sdk.OPZIONI_VISTE["reviewer-movimenti"].system_prompt
    assert "Policy AML" in fake_sdk.OPZIONI_VISTE["reviewer-compliance-importi"].system_prompt
    assert "Formato dei rilievi" in fake_sdk.OPZIONI_VISTE["reviewer-sicurezza"].system_prompt


def test_tool_mcp_solo_a_chi_li_dichiara(repo, monkeypatch):
    # G3: reviewer-movimenti usa finbank-mcp; la configurazione arriva da .mcp.json, variabili espanse
    monkeypatch.setenv("FINBANK_USERNAME", "alice")
    monkeypatch.delenv("FINBANK_BACKEND_URL", raising=False)
    lancia(repo, scenari())
    mov = fake_sdk.OPZIONI_VISTE["reviewer-movimenti"]
    srv = mov.mcp_servers["finbank-mcp"]
    assert srv["args"] == ["finbank-mcp/server.py"]
    assert srv["env"]["FINBANK_USERNAME"] == "alice" and srv["env"]["FINBANK_BACKEND_URL"] == "http://localhost:8080"
    assert "mcp__finbank-mcp__simulate_transfer_what_if" in mov.allowed_tools
    assert not any(t.startswith("mcp__") for t in mov.tools)
    assert fake_sdk.OPZIONI_VISTE["reviewer-contratto-api"].mcp_servers == {}
    comp = fake_sdk.OPZIONI_VISTE["reviewer-compliance-importi"]          # legge la policy dalla resource
    assert "finbank-mcp" in comp.mcp_servers and "ReadMcpResourceTool" in comp.tools
    assert not any(t.startswith("mcp__") for t in comp.allowed_tools)    # ma non chiama i tool
    assert not any(t.startswith("mcp__") for t in fake_sdk.OPZIONI_VISTE["reviewer-sicurezza"].allowed_tools)


def test_tool_mcp_senza_mcp_json_non_parte(repo):
    (repo / ".mcp.json").unlink()
    assert _non_parte(repo)


def test_tool_mcp_di_un_altro_server_non_ammesso(repo):
    p = repo / ".claude/agents/reviewer-movimenti.md"
    p.write_text(p.read_text(encoding="utf-8").replace("ReadMcpResourceTool,", "ReadMcpResourceTool, mcp__altro__paga,"),
                 encoding="utf-8")
    assert _non_parte(repo)


def test_diff_come_pr(repo):
    rc, d, _ = lancia(repo, scenari(), "--diff", "main...feature/commissione-bonifico", target=None)
    assert d["oggetto"] == "`git diff main...feature/commissione-bonifico`"


# ----------------------------------------------------------------------------- guasti di un reviewer

def test_reviewer_che_cade_e_uscita_illeggibile_non_fermano_gli_altri(repo):
    s = scenari(**{"reviewer-sicurezza": Scenario(esito="crash"),
                   "reviewer-contratto-api": Scenario(esito="illeggibile")})
    rc, d, md = lancia(repo, s)
    st = {x["nome"]: x for x in d["reviewer"]}
    assert st["reviewer-sicurezza"]["stato"] == "fallito" and "connessione" in st["reviewer-sicurezza"]["motivo"]
    assert st["reviewer-contratto-api"]["stato"] == "fallito"
    assert "non interpretabile" in st["reviewer-contratto-api"]["motivo"]
    assert st["reviewer-movimenti"]["stato"] == st["reviewer-compliance-importi"]["stato"] == "completato"
    assert "## Sezioni fallite" in md


def test_correzione_dichiarata_applicata_e_un_fallimento(repo):
    sporco = [dict(NORMALE["reviewer-movimenti"]["rilievi"][0], applicata=True)]
    rc, d, _ = lancia(repo, scenari(**{"reviewer-movimenti": Scenario(rilievi=sporco)}))
    st = {x["nome"]: x for x in d["reviewer"]}
    assert st["reviewer-movimenti"]["stato"] == "fallito" and "applicata" in st["reviewer-movimenti"]["motivo"]


def test_risultato_in_testo_con_blocco_json(repo):
    s = {n: Scenario(**NORMALE[n], esito="testo_json") for n in NORMALE}
    _, d, _ = lancia(repo, s)
    assert d["riepilogo"]["rilievi_unici"] == 8


def test_usage_ripetuto_si_conta_una_volta(repo):
    s = {n: Scenario(turni=3, blocchi_per_messaggio=3) for n in NORMALE}
    _, d, _ = lancia(repo, s)
    assert d["costo"]["token_totali"] == 4 * 3 * (8_000 + 600)


def test_tetto_turni_ferma_solo_quel_reviewer(repo):
    _, d, _ = lancia(repo, scenari(**{"reviewer-movimenti": Scenario(turni=50)}), "--max-turni", "10")
    st = {x["nome"]: x for x in d["reviewer"]}
    assert st["reviewer-movimenti"]["stato"] == "fallito" and "10 turni" in st["reviewer-movimenti"]["motivo"]
    assert sum(x["stato"] == "completato" for x in d["reviewer"]) == 3


# ----------------------------------------------------------------------------- tetti della run

def test_tetto_token_interrompe_davvero(repo):
    lento = Scenario(turni=200, secondi_per_turno=0.01)
    rc, d, md = lancia(repo, {n: lento for n in NORMALE}, "--max-token", "300000", "--max-turni", "1000")
    assert "tetto token superato" in d["tetti"]["superato"]
    assert all(x["stato"] == "interrotto" for x in d["reviewer"])
    assert d["costo"]["token_totali"] <= 300_000 + 4 * 8_600
    turni = len(fake_sdk.TURNI_ESEGUITI)
    asyncio.run(asyncio.sleep(0.1))
    assert len(fake_sdk.TURNI_ESEGUITI) == turni                    # nessuno continua dopo lo stop
    assert rc == 3 and "Run interrotta" in md


def test_tetto_durata_interrompe_chi_e_in_corsa(repo):
    s = scenari(**{"reviewer-movimenti": Scenario(turni=500, secondi_per_turno=0.01)})
    _, d, _ = lancia(repo, s, "--max-secondi", "1", "--max-turni", "1000", "--max-token", "100000000", "--max-usd", "1000")
    st = {x["nome"]: x for x in d["reviewer"]}
    assert st["reviewer-movimenti"]["stato"] == "interrotto" and "durata" in st["reviewer-movimenti"]["motivo"]
    assert st["reviewer-sicurezza"]["stato"] == "completato"
    assert d["costo"]["durata_s"] < 1.5


def test_tetto_spesa_interrompe(repo):
    caro = Scenario(turni=200, secondi_per_turno=0.01, token_input=50_000)
    _, d, _ = lancia(repo, {n: caro for n in NORMALE}, "--max-usd", "1", "--max-turni", "1000")
    assert "tetto spesa superato" in d["tetti"]["superato"]
    assert d["costo"]["usd"] < 1 + 4 * 0.16


# ----------------------------------------------------------------------------- avvio

def _non_parte(repo, *args, target="src/main/java"):
    fake_sdk.reset(scenari())
    rc = asyncio.run(suite.main(([target] if target else []) + ["--repo", str(repo), *args]))
    return rc == 2 and not fake_sdk.OPZIONI_VISTE


def test_target_inesistente(repo):
    assert _non_parte(repo, target="src/non/esiste")


def test_cartella_sbagliata(repo, tmp_path):
    altrove = tmp_path / "altrove"
    (altrove / "src/main/java").mkdir(parents=True)
    assert _non_parte(altrove)


def test_reviewer_mancante(repo):
    (repo / ".claude/agents/reviewer-sicurezza.md").unlink()
    assert _non_parte(repo)


def test_reviewer_con_strumento_di_scrittura(repo):
    p = repo / ".claude/agents/reviewer-movimenti.md"
    p.write_text(p.read_text(encoding="utf-8").replace("tools: Read, Grep, Glob, Bash",
                                                       "tools: Read, Grep, Glob, Bash, Edit"), encoding="utf-8")
    assert _non_parte(repo)


def test_skill_mancante(repo):
    shutil.rmtree(repo / ".claude/skills/policy-aml-importi")
    assert _non_parte(repo)


def test_presidio_mancante(repo):
    (repo / ".claude/scripts/guard-reviewer.py").unlink()
    assert _non_parte(repo)


# ----------------------------------------------------------------------------- cancello

def test_pass_e_incompleto(repo):
    lievi = {n: Scenario(rilievi=[r("X-1", "altro", "LOW", CTRL, 5 + i * 5, f"Nome poco chiaro numero {i}")])
             for i, n in enumerate(NORMALE)}
    rc, d, _ = lancia(repo, lievi)
    assert rc == 0 and d["cancello"]["esito"] == "PASS"
    lievi["reviewer-sicurezza"] = Scenario(esito="crash")
    rc, d, _ = lancia(repo, lievi)
    assert rc == 3 and d["cancello"]["esito"] == "INCOMPLETO"      # un buco non diventa un PASS


# ----------------------------------------------------------------------------- dati della run reale

def test_fuori_perimetro_sui_dati_della_run_reale():
    """Run reale del 5/12 (PR commissione-bonifico): con ±3 righe e "il più vicino" risultavano
    4 punti scoperti, 3 dei quali erano rilievi del competente poche righe più in là, e una
    conferma finiva sul rilievo sbagliato. Sugli stessi dati, ora."""
    d = json.loads((QUI / "dati/run-reale-20261205-124510.json").read_text(encoding="utf-8"))
    pareri = [suite.Rilievo(**p) for c in d["rilievi"] for p in c["pareri"]]
    fuori = [suite.FuoriPerimetro(**{k: v for k, v in f.items() if k != "perche"})
             for f in [x for c in d["rilievi"] for x in c["segnalato_anche_da"]] + d["fuori_perimetro_scoperti"]]
    esiti = [suite.Esito(reviewer=r["nome"], stato=r["stato"]) for r in d["reviewer"]]
    consolidati = suite.consolida(pareri)
    scoperti = suite.incrocia_fuori_perimetro(consolidati, fuori, esiti)

    assert len(consolidati) == 14
    # l'unico scoperto vero: il controller non è nel diff, e contratto-api ha guardato il diff
    assert [(s["file"].rsplit("/", 1)[1], s["riga"]) for s in scoperti] == [("MovementController.java", 26)]
    conferme = {(c.pareri[0].difetto, f.segnalato_da, f.riga) for c in consolidati for f in c.segnalato_anche_da}
    assert ("saldo-senza-lock", "reviewer-compliance-importi", 41) in conferme
    assert ("proprietario-non-verificato", "reviewer-movimenti", 33) in conferme
    assert ("proprietario-non-verificato", "reviewer-compliance-importi", 32) in conferme
    # prima finiva su "tracciabilita-mancante" (2 righe più vicino, altro difetto)
    assert ("commissione-senza-movimento", "reviewer-compliance-importi", 53) in conferme
