"""Collaudo di finbank-mcp da fuori: il server gira come processo figlio su stdio, come lo
avvia Claude Code, e il test gli parla solo con il protocollo MCP (mcp_stdio.py).
Il backend è un LipariBank finto che gira davvero via HTTP (fake_liparibank.py).

    python -m pytest -q finbank-mcp/tests

Funziona con fastmcp e httpx veri; dove non sono installabili usa i sostituti di tests/support.
"""

import json
import sys
from pathlib import Path

import pytest

QUI = Path(__file__).resolve().parent
sys.path.insert(0, str(QUI))

import fake_liparibank  # noqa: E402
from mcp_stdio import McpStdio  # noqa: E402

CREDENZIALI = {"FINBANK_USERNAME": "alice", "FINBANK_PASSWORD": "alice123", "FINBANK_TIMEOUT_S": "1"}


@pytest.fixture
def banca():
    b = fake_liparibank.FakeLipariBank()
    b.url = b.avvia()
    yield b
    b.ferma()


@pytest.fixture
def server(banca):
    with McpStdio(FINBANK_BACKEND_URL=banca.url, **CREDENZIALI) as s:
        yield s


def login(banca):
    return sum(r["percorso"] == "/api/auth/login" for r in banca.richieste)


def letture_conti(banca):
    return [r for r in banca.richieste if r["percorso"].startswith("/api/accounts")]


# ----------------------------------------------------------------------------- quello che vede il modello

def test_espone_tre_tool_due_resource_un_prompt_tutti_in_sola_lettura():
    with McpStdio() as s:
        tools, risorse = s.tools(), s.risorse()
        prompts = s.richiesta("prompts/list")["prompts"]
    assert set(tools) == {"get_account_balance", "list_recent_movements", "simulate_transfer_what_if"}
    assert set(risorse) == {"policy://aml/importi", "policy://finbank/regole-bonifico"}
    assert [p["name"] for p in prompts] == ["review_cambiamento_movimenti"]
    for nome, t in tools.items():
        assert t["annotations"]["readOnlyHint"] is True and t["annotations"]["destructiveHint"] is False, nome
        assert "Usalo quando" in t["description"] and "NON usarlo per" in t["description"], nome
        assert t.get("outputSchema"), nome
        assert not any(p.get("additionalProperties") is True for p in t["inputSchema"]["properties"].values()), nome
        assert not any(w in nome for w in ("execute", "create", "delete", "update")), nome


def test_i_vincoli_sono_nello_schema():
    with McpStdio() as s:
        t = s.tools()
    assert t["get_account_balance"]["inputSchema"]["properties"]["account_id"]["exclusiveMinimum"] == 0
    assert "Massimo 50" in t["list_recent_movements"]["inputSchema"]["properties"]["limit"]["description"]
    assert "50 più recenti" in t["list_recent_movements"]["description"]     # il numero vero, non un segnaposto
    schema = json.dumps(t["simulate_transfer_what_if"]["inputSchema"], ensure_ascii=False)
    assert "exclusiveMinimum" in schema and "diverso dall'origine" in schema


def test_stdout_e_solo_protocollo_e_il_log_va_su_stderr(server, banca):
    server.chiama("get_account_balance", {"account_id": 1})   # McpStdio fallisce se stdout contiene non-JSON
    assert "GET /api/accounts/1 tool=get_account_balance status=200" in server.stderr()


# ----------------------------------------------------------------------------- saldo

def test_saldo_vero_con_i_soli_campi_che_servono(server):
    err, out = server.chiama("get_account_balance", {"account_id": 1})
    assert not err
    assert (out["account_id"], out["balance"], out["currency"], out["status"]) == (1, "1000.00", "EUR", "ACTIVE")
    assert not {"iban", "customerId", "createdAt"} & set(out)
    assert out["correlation_id"].startswith("finbank-mcp-")


def test_conto_inesistente_e_un_errore_non_uno_zero(server):
    err, msg = server.chiama("get_account_balance", {"account_id": 99})
    assert err and "Il conto 99 non esiste" in msg


@pytest.mark.parametrize("args", [{"account_id": -1}, {"account_id": 0}, {"id": 1}, {"params": {"account_id": 1}}, {}])
def test_argomenti_sbagliati_rifiutati_prima_del_backend(server, banca, args):
    err, msg = server.chiama("get_account_balance", args)
    assert err and "account_id" in msg
    assert letture_conti(banca) == []


# ----------------------------------------------------------------------------- movimenti

def test_movimenti_tetto_lato_server_e_dichiarato(server):
    err, out = server.chiama("list_recent_movements", {"account_id": 1, "limit": 500})
    assert not err
    assert (out["restituiti"], out["limite_applicato"], out["totale_disponibili"], out["troncato"]) == (50, 50, 60, True)
    assert "sui movimenti esclusi non si può concludere" in out["nota"]
    assert all("description" not in m for m in out["movimenti"])      # testo libero con dati personali: fuori


def test_movimenti_default_e_lista_corta(server):
    _, out = server.chiama("list_recent_movements", {"account_id": 1})
    assert out["restituiti"] == 10 and out["troncato"] is True
    _, out = server.chiama("list_recent_movements", {"account_id": 2, "limit": 5})
    assert out["restituiti"] == 1 and out["troncato"] is False and out.get("nota") is None
    assert out["movimenti"][0]["amount"] == "25.50"


def test_movimenti_di_un_conto_inesistente_non_sono_una_lista_vuota(server):
    # il backend risponde [] anche per un conto che non esiste
    err, msg = server.chiama("list_recent_movements", {"account_id": 99})
    assert err and "non esiste" in msg


def test_limit_zero_e_un_errore(server):
    err, msg = server.chiama("list_recent_movements", {"account_id": 1, "limit": 0})
    assert err and "limit" in msg


# ----------------------------------------------------------------------------- simulazione

def test_simulazione_accettata_saldi_prima_dopo_e_niente_cambia(server, banca):
    err, out = server.chiama("simulate_transfer_what_if",
                             {"richiesta": {"from_account_id": 1, "to_account_id": 2, "amount": "100.00"}})
    assert not err
    assert out["esito"] == "ACCETTATO" and out["regola_violata"] is None
    assert (out["origine"]["saldo_prima"], out["origine"]["saldo_dopo"]) == ("1000.00", "900.00")
    assert (out["destinazione"]["saldo_prima"], out["destinazione"]["saldo_dopo"]) == ("500.00", "600.00")
    assert len(out["movimenti_che_verrebbero_registrati"]) == 2 and out["nessuna_scrittura"] is True
    assert {"policy://finbank/regole-bonifico", "policy://aml/importi"} <= set(out["fonti"])
    # nel sistema non è cambiato niente: nessuna richiesta diversa da GET, saldi identici
    assert [r for r in banca.richieste if r["metodo"] != "GET" and r["percorso"] != "/api/auth/login"] == []
    assert banca.scritture == 0 and banca.conti[1]["balance"] == 1000 and banca.conti[2]["balance"] == 500
    assert server.chiama("get_account_balance", {"account_id": 1})[1]["balance"] == "1000.00"


def test_simulazione_rifiutata_fondi_insufficienti(server):
    _, out = server.chiama("simulate_transfer_what_if",
                           {"richiesta": {"from_account_id": 2, "to_account_id": 1, "amount": "5000"}})
    assert out["esito"] == "RIFIUTATO" and out["regola_violata"] == "R4" and "insufficient funds" in out["motivo"]
    assert out["origine"]["saldo_dopo"] == out["origine"]["saldo_prima"] == "500.00"
    assert out["movimenti_che_verrebbero_registrati"] == []


def test_simulazione_conto_inesistente_e_rifiutata_r3(server):
    _, out = server.chiama("simulate_transfer_what_if",
                           {"richiesta": {"from_account_id": 1, "to_account_id": 99, "amount": "1"}})
    assert out["esito"] == "RIFIUTATO" and out["regola_violata"] == "R3" and out["destinazione"] is None


def test_simulazione_avvisi_che_il_backend_non_controlla(server):
    _, out = server.chiama("simulate_transfer_what_if",
                           {"richiesta": {"from_account_id": 3, "to_account_id": 4, "amount": "12000"}})
    assert out["esito"] == "ACCETTATO"                                  # il backend lo farebbe davvero
    testo = " | ".join(out["avvisi"])
    assert "N1: il conto 3 è BLOCKED" in testo and "N2: valute diverse" in testo
    assert "N4: 12000.00 supera la soglia di segnalazione (10000 EUR" in testo   # soglia letta dalla resource


@pytest.mark.parametrize("richiesta, atteso", [
    ({"from_account_id": 1, "to_account_id": 2, "amount": "-100"}, "greater than 0"),
    ({"from_account_id": 1, "to_account_id": 2, "amount": "0"}, "greater than 0"),
    ({"from_account_id": 1, "to_account_id": 2, "amount": "10.555"}, "decimal places"),
    ({"from_account_id": 1, "to_account_id": 1, "amount": "10"}, "conti diversi (regola R2)"),
    ({"from_account_id": 1, "amount": "10"}, "to_account_id"),
])
def test_simulazione_argomenti_impossibili_errore_leggibile(server, banca, richiesta, atteso):
    err, msg = server.chiama("simulate_transfer_what_if", {"richiesta": richiesta})
    assert err and atteso in msg
    assert letture_conti(banca) == []


# ----------------------------------------------------------------------------- backend che non collabora

def test_backend_spento_errore_temporaneo_esplicito():
    with McpStdio(FINBANK_BACKEND_URL=fake_liparibank.porta_chiusa(), **CREDENZIALI) as s:
        err, msg = s.chiama("get_account_balance", {"account_id": 1})
    assert err and "ERRORE TEMPORANEO" in msg and "NON significa che il dato non esista o valga zero" in msg


def test_backend_lento_riprova_una_volta_poi_errore(server, banca):
    server.chiama("get_account_balance", {"account_id": 1})          # login e token
    banca.modo, prima = "lento", len(banca.richieste)
    err, msg = server.chiama("list_recent_movements", {"account_id": 1})
    assert err and "non ha risposto entro 1 s" in msg and "il server ha già riprovato" in msg
    assert len([r for r in banca.richieste[prima:] if r["percorso"].startswith("/api/accounts")]) == 2


def test_backend_in_errore_500(server, banca):
    server.chiama("get_account_balance", {"account_id": 1})
    banca.modo = "errore500"
    err, msg = server.chiama("get_account_balance", {"account_id": 1})
    assert err and "è in errore (HTTP 500)" in msg


def test_risposta_non_json_o_incompleta(server, banca):
    server.chiama("get_account_balance", {"account_id": 1})
    banca.modo = "json_rotto"
    err, msg = server.chiama("get_account_balance", {"account_id": 1})
    assert err and "RISPOSTA NON VALIDA" in msg
    banca.modo = "campi_mancanti"
    err, msg = server.chiama("get_account_balance", {"account_id": 1})
    assert err and "RISPOSTA INCOMPLETA" in msg and "balance" in msg


# ----------------------------------------------------------------------------- credenziali e identità

def test_login_una_volta_poi_token_in_memoria(server, banca):
    for _ in range(3):
        server.chiama("get_account_balance", {"account_id": 1})
    assert login(banca) == 1
    assert {r["utente"] for r in letture_conti(banca)} == {"alice"}     # l'identità con cui il backend vede il server


def test_ogni_richiesta_porta_un_correlation_id(server, banca):
    _, out = server.chiama("get_account_balance", {"account_id": 1})
    letture = [r for r in banca.richieste if r["percorso"] == "/api/accounts/1"]
    assert letture[-1]["cid"] == out["correlation_id"]
    assert out["correlation_id"] in server.stderr()                     # lo stesso id nel log del server


def test_token_scaduto_si_rinnova_da_solo(server, banca):
    banca.ttl_s = 30                     # meno dell'anticipo di rinnovo: ogni chiamata rifà il login
    server.chiama("get_account_balance", {"account_id": 1})
    err, _ = server.chiama("get_account_balance", {"account_id": 1})
    assert not err and login(banca) == 2


def test_token_revocato_403_nuovo_login_una_volta(server, banca, monkeypatch):
    server.chiama("get_account_balance", {"account_id": 1})
    monkeypatch.setattr(fake_liparibank, "SEGRETO", b"chiave-ruotata")  # il backend non accetta più il token
    err, out = server.chiama("get_account_balance", {"account_id": 1})
    assert not err and out["balance"] == "1000.00" and login(banca) == 2


@pytest.mark.parametrize("utente, password, atteso", [
    (None, None, "CONFIGURAZIONE"),
    ("alice", "sbagliata", "CREDENZIALI RIFIUTATE"),
    ("mallory", "x", "LOGIN FALLITO: il backend ha risposto HTTP 500"),
])
def test_credenziali_mancanti_o_rifiutate(banca, utente, password, atteso):
    with McpStdio(FINBANK_BACKEND_URL=banca.url, FINBANK_USERNAME=utente, FINBANK_PASSWORD=password) as s:
        err, msg = s.chiama("get_account_balance", {"account_id": 1})
        log = s.stderr()
    assert err and atteso in msg and "Non riprovare" in msg
    assert "alice123" not in log and "sbagliata" not in log


def test_nessuna_password_ne_token_nei_log(server):
    server.chiama("get_account_balance", {"account_id": 1})
    log = server.stderr()
    assert "alice123" not in log and "Bearer" not in log and "eyJ" not in log


# ----------------------------------------------------------------------------- resource e prompt

def test_resource_leggibili_dalla_fonte_unica(server):
    aml = server.leggi_risorsa("policy://aml/importi")
    regole = server.leggi_risorsa("policy://finbank/regole-bonifico")
    assert aml.startswith("# Policy AML") and "10.000 EUR" in aml
    assert not aml.startswith("---")                                     # niente frontmatter della skill
    assert "R4 Fondi sufficienti" in regole


def test_prompt(server):
    p = server.prompt("review_cambiamento_movimenti", {"oggetto": "il diff della PR 12"})
    testo = p["messages"][0]["content"]["text"]
    assert "il diff della PR 12" in testo and "simulate_transfer_what_if" in testo and "policy://aml/importi" in testo
