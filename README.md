# LipariBank — il progetto su cui lavori

Backend REST Spring Boot 3.3 su Java 21, con i tre concetti minimi di una banca: `Customer`, `Account`, `Movement`. Gira, ha un database vero e un'autenticazione vera, ed è la codebase che i tuoi agent leggeranno, recensiranno e interrogheranno per tre giorni.

Il bootcamp **non insegna Spring e non ti chiede di scrivere Java**. Questo progetto è il bersaglio: quello che scrivi tu sta in `.claude/`, in `.opencode/` e negli script che orchestrano gli agent. Il LipariBank è ciò su cui li fai lavorare.

Se arrivi dal Bootcamp Microservizi del catalogo Lipari e hai il tuo LipariBank Multi-Service, usa quello: è più ricco e va benissimo. Questo serve a chi arriva senza un progetto banking in mano, e nessuna giornata dà per scontato che tu abbia l'uno o l'altro.

---

## Farlo partire

Serve Docker. Maven no: il progetto porta il **wrapper**, che al primo uso scarica da sé la versione giusta.

```bash
docker compose up -d          # MySQL 8 sulla 3306, con volume persistente
./mvnw spring-boot:run           # l'applicazione sulla 8080
```

Liquibase crea lo schema e i dati di esempio al primo avvio: due clienti, due conti con saldo, due utenti.

Verifica che risponda:

```bash
curl -s localhost:8080/actuator/health
# → {"status":"UP"}
```

### Autenticarsi e fare un bonifico

Tutto ciò che non è `/api/auth/**` o `/actuator/**` vuole un token.

```bash
TOKEN=$(curl -s -X POST localhost:8080/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username":"alice","password":"alice123"}' \
  | sed -E 's/.*"token":"([^"]+)".*/\1/')

curl -s -X POST localhost:8080/api/movements/transfer \
  -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"fromAccountId":1,"toAccountId":2,"amount":100.00,"description":"prova"}'
```

Il secondo utente è `bob` / `bob123`, e i due conti di partenza hanno 1000,00 e 500,00 euro.

### Gli endpoint, tutti quelli che ci sono

| Metodo e percorso | Cosa fa | Token |
|---|---|:-:|
| `POST /api/auth/login` | restituisce un JWT dato username e password | no |
| `POST /api/movements/transfer` | trasferisce fra due conti e registra i movimenti | sì |
| `GET /api/movements?accountId=1` | i movimenti di un conto, dal più recente | sì |
| `GET /api/accounts/{id}` | un conto | sì |
| `GET /api/accounts/with-movements` | tutti i conti, ciascuno con i suoi movimenti | sì |
| `GET /actuator/health` | stato dell'applicazione | no |

---

## Com'è fatto

```
progetto-di-partenza/
├── pom.xml
├── Dockerfile
├── docker-compose.yml
├── .gitignore
└── src/
    ├── main/
    │   ├── java/com/lipari/bank/
    │   │   ├── LipariBankApplication.java
    │   │   ├── common/
    │   │   │   ├── CorrelationIdFilter.java      un id di correlazione nell'MDC dei log
    │   │   │   └── GlobalExceptionHandler.java   @RestControllerAdvice
    │   │   ├── customer/       Customer, CustomerRepository
    │   │   ├── account/        Account (saldo in BigDecimal), Repository, Controller
    │   │   ├── movement/       Movement, Repository, Service, Controller, dto/
    │   │   ├── security/       SecurityConfig, JwtFilter, JwtService
    │   │   └── web/            AuthController
    │   └── resources/
    │       ├── application.yml
    │       └── db/changelog/   lo schema e i dati di esempio, in Liquibase
    └── test/
        └── java/com/lipari/bank/TransferIT.java  il caso felice del bonifico
```

Diciannove classi Java, due changeset Liquibase. Il cuore è `MovementService.transfer()`: è il metodo transazionale che sposta il denaro, ed è il posto da cui conviene partire a leggere.

---

## Il repository git

Il progetto arriva come cartella, non come repository, e il `.gitignore` c'è già. Inizializzalo prima di cominciare, perché ogni giornata ti chiede di lavorare per commit:

```bash
git init
git add -A
git commit -m "LipariBank: punto di partenza del bootcamp"
```

---

## Cosa non è

Non è un sistema production-grade, e non pretende di esserlo: non ha circuit breaker, né retry, né audit trail completo, né multi-valuta. Non è multi-servizio: c'è un solo Spring service, che non parla con nessun altro. E non è pronto per un cluster: niente profili per ambiente, niente telemetria, niente probe pensate per la produzione.

Soprattutto: **non è un'architettura modello.** È un backend scritto come lo scrive una squadra sotto scadenza, con le scorciatoie che una squadra sotto scadenza prende. È esattamente per questo che serve: i tuoi reviewer avranno qualcosa di vero da trovare, e quello che troveranno non te l'ha suggerito nessuno.

Per la stessa ragione, se lo riusi fuori dal bootcamp trattalo come codice da recensire, non come codice da mostrare.

---

## Claude Code Assets

Tre reviewer con perimetri disgiunti, una skill del formato condivisa, una skill
con la policy AML, un hook che impedisce ai reviewer di scrivere e uno che traccia
il routing. Base di partenza: lo starter di Gino (`starter-collega/`).

### Gli artefatti

| Percorso | A cosa serve (description in breve) | Esempio di invocazione |
|---|---|---|
| `.claude/agents/reviewer-movimenti.md` | Review quando il cambiamento tocca lo **stato dei conti**: movimenti, trasferimenti, transazioni, idempotenza, concorrenza sul saldo, tracciabilità. Domanda: lo stato resta corretto e ricostruibile? | `review src/main/java/com/lipari/bank/movement/MovementService.java` |
| `.claude/agents/reviewer-compliance-importi.md` | Review quando il cambiamento tocca un **importo**: rappresentazione, arrotondamento, valuta, limiti, soglie AML. Domanda: l'importo è trattato come le regole richiedono? | `controlla come il bonifico tratta gli importi: valuta, arrotondamenti, soglie AML` |
| `.claude/agents/reviewer-contratto-api.md` | Review quando il cambiamento tocca **ciò che vede il client**: route, DTO, status code, errori, serializzazione, versioning. Domanda: un client esterno può rompersi o essere ingannato? | `review il contratto di MovementController` |
| `.claude/skills/formato-rilievi/SKILL.md` | Formato unico dei rilievi (JSON: file, riga, gravità, correzione proposta con `applicata: false`; max 5 rilievi). Precaricata dai tre con `skills:`. | Non si invoca: la caricano i reviewer all'avvio |
| `.claude/skills/policy-aml-importi/SKILL.md` | Soglie AML, PEP, campi AML, frazionamento. Precaricata solo da `reviewer-compliance-importi`. | Non si invoca: la carica il reviewer compliance |
| `.claude/settings.json` + `.claude/scripts/guard-reviewer.py` | Hook `PreToolUse`: un subagent `reviewer-*` non può usare Edit/Write/MultiEdit/NotebookEdit e in Bash può solo `git diff/log/show/blame`. Exit 2 = bloccato. | Automatico. Prova: `bash .claude/scripts/test-guard.sh` |
| `.claude/scripts/hook.sh` | Lancia gli script Python degli hook con l'interprete disponibile (`python3`, `python` o `py`): stesso `settings.json` su Linux, macOS e Windows. | Automatico |
| `.claude/scripts/log-routing.py` | Run trace: registra in `.claude/logs/routing.log` quale reviewer è partito, su quale richiesta, e i blocchi del presidio. | Automatico. Lettura: `cat .claude/logs/routing.log` |

### La regola dei confini

**Criterio: la domanda che il reviewer si fa**, non la cartella (un file del
package `movement` può essere di tutti e tre) e non il tipo di file.

- Su un **diff o una PR** decide cosa cambia nelle righe modificate.
- Su un **file intero** decide la responsabilità principale della classe
  (un `*Controller` è contratto anche se sta in `domain/movement`).
- **Precedenza in caso di conflitto: contratto-api, poi compliance-importi, poi
  movimenti.** Vince il reviewer il cui lettore è più esterno: prima il cliente,
  poi l'autorità di vigilanza, poi noi.
- **Chi perde non parte.** Il vincitore, se vede un punto dell'altro perimetro, lo
  mette in `fuori_perimetro` con il nome del reviewer competente, senza
  analizzarlo. Il rilievo non si perde e i reviewer restano disgiunti.

**Il caso difficile, `movement/MovementController.java`:** sta nel package dei
movimenti, riceve un importo (`TransferRequest.amount`) ed è l'endpoint che il
cliente chiama. Review del file intero → `reviewer-contratto-api` (è un
controller). Diff che cambia l'endpoint, un DTO o uno status code → contratto.
Diff che cambia come l'importo viene calcolato o controllato → compliance. Diff
che cambia solo la chiamata a `MovementService` senza toccare né superficie né
importi → movimenti.

**Lo stesso vale per `MovementService.transfer`:** review generica → movimenti
(la sua responsabilità è spostare il saldo); diff o richiesta che riguarda
l'importo (commissione, valuta, soglia) → compliance.

**Fuori da tutti e tre:** build e runtime (`pom.xml`, `mvnw`, `Dockerfile`,
`docker-compose.yml`), `application.yml`, changelog Liquibase, test,
documentazione, sicurezza dell'autenticazione (`security/*`, la logica di login
in `AuthController`). Su questi non parte nessun reviewer. La sicurezza è il
candidato naturale per un quarto reviewer.

### Due decisioni

- **Policy AML come skill, non MCP server.** Oggi la leggono solo i reviewer, è
  testo statico e va versionata insieme al codice che controlla. Diventa un MCP
  server il giorno in cui serve ad altri consumatori (altri team, strumenti non
  Claude), o deve essere aggiornata dalla Compliance in un punto solo, o
  interrogata con dati vivi.
- **Formato d'uscita nella skill `formato-rilievi`**, non nei tre system prompt
  (divergerebbero) e non in uno slash command (salterebbe quando il reviewer parte
  per delega automatica). Un quarto reviewer scritto da altri esce nello stesso
  formato aggiungendo una riga: `skills: [formato-rilievi]`.

### Cosa ho cambiato dell'ereditato, e perché

| Ereditato (Gino) | Ora | Perché |
|---|---|---|
| `agents/code-reviewer.md`, nome `code-reviewer` | `reviewer-movimenti` | Il nome prometteva tutto il codice: è la prima riga di una description che si allarga. |
| `description: Reviewer di codice` | Description con quando parte, quando no, precedenza | Senza "quando" il reviewer partiva a caso (il dubbio di Gino «a volte devo dirgli io di usarlo»), e allargata avrebbe coperto anche gli altri due perimetri. |
| `tools: ["*"]` | `Read, Grep, Glob, Bash` | Il reviewer aveva Edit e Write: è il motivo per cui «una volta mi ha riscritto un file». |
| Checklist da 8 punti di domini diversi | 6 punti `MOV-*` solo sullo stato dei conti | `BigDecimal` è della compliance; BCrypt e JWT sono sicurezza, fuori da tutti e tre i perimetri; N+1 e anti-pattern di stile producevano i "quaranta rilievi". |
| «Niente retry su POST/PUT» | MOV-2: verifica di una chiave idempotente persistita | Era una prescrizione mascherata da controllo, e sbagliata: i retry ci sono comunque, l'idempotenza li rende innocui. |
| Formato JSON nel prompt del reviewer, Markdown nella skill AML | Una sola skill `formato-rilievi`, precaricata dai tre | Due reviewer avevano già due formati: le uscite non si leggevano di seguito né si aggregavano. |
| Nessun tetto ai rilievi, nessun "non applicata" | Max 5 rilievi, `applicata: false` obbligatorio | Un controllo che segnala tutto non viene letto; la correzione si propone, non si applica. |
| Skill `compliance-aml-check` con description generica | `policy-aml-importi`, precaricata solo dal reviewer compliance | Con quella description la skill competeva con il reviewer, e la review la faceva la sessione principale. |
| `allowed-tools: [Read, Grep, Glob, Edit, Write, Bash]` nella skill AML | `Read, Grep, Glob` | Una skill di sola lettura concedeva la scrittura senza chiedere permesso. |
| Audit trail nella skill AML **e** nel reviewer | `correlationId`/`userId` a movimenti (MOV-6), `ipAddress`/`executedAt` alla compliance | Lo stesso controllo in due perimetri faceva segnalare la stessa riga a due reviewer. |
| Watchlist alla creazione del cliente nella skill AML | Tolta, dichiarata fuori perimetro | È anagrafica, non importi: teneva la compliance agganciata a richieste che non sono sue. |
| Smurfing, giri circolari, conti dormienti come controlli | IMP-6: il controllo di soglia guarda il cumulato; il resto è del servizio di monitoraggio | Sono pattern a runtime, non si riconoscono leggendo un diff: producevano rilievi speculativi. |
| Hook `PostToolUse` di solo log | Hook `PreToolUse` di guardia con exit 2 | `PostToolUse` arriva dopo la scrittura e non può impedirla: il divieto restava una buona intenzione nel prompt. |
| `\|\| exit 1` | Guardia: `\|\| exit 2` (fail-closed); log: `\|\| true` | Exit 1 non blocca niente. Se la guardia non gira, deve bloccare; se il log non gira, non deve fermare la sessione. |
| Il divieto valeva per nessuno | Vale per ogni subagent `reviewer-*`, letto da `agent_type` | Bloccare Edit per tutti avrebbe rotto il resto della sessione (seconda prova); il prefisso copre anche il quarto reviewer del G2. |
| Bash libero | Solo `git diff/log/show/blame`, niente operatori di shell né `--output` | Un `sed -i` o un redirect aggirano un divieto messo solo su Edit/Write; vale uguale per i tre. |
| `matcher: ".*"` su ogni strumento | Solo delega ai subagent (`Task\|Agent`) e `SubagentStart/Stop` | Il log diventava enorme («ci finisce dentro tutto»), e non mostrava la cosa che serve: quale reviewer è partito. |
| Log in `~/.claude-audit.log`, `tool_input` intero | `.claude/logs/routing.log` nel progetto, ignorato da git, testi troncati | Il log in home non è del progetto e non è il run trace; il `tool_input` intero di un Write mette contenuti di codice, e segreti, in un file di testo. |
| `python` nel comando dell'hook | `bash .claude/scripts/hook.sh <script>.py`, che prova `python3`, `python`, `py` | Il nome dell'interprete cambia fra Linux/macOS (`python3`) e Windows (`python`/`py`, mentre `python3` è spesso l'alias che apre lo Store): con un nome fisso l'hook falliva, e con exit 1 falliva in silenzio. |
| Nessun controllo su PowerShell | Matcher `...\|Bash\|PowerShell`, stessa whitelist di Bash | Su Windows Claude Code ha anche lo strumento PowerShell: senza, un reviewer avrebbe avuto una shell non presidiata. |
| Nessun `.gitattributes` | `*.sh`, `*.py` e `settings.json` sempre con fine riga LF | Con `core.autocrlf` su Windows gli script diventerebbero CRLF e bash non li eseguirebbe più: la guardia bloccherebbe tutto. |

### Come si prova

1. **Presidio, nei due sensi, senza aprire Claude Code:**
   `bash .claude/scripts/test-guard.sh` → 11 casi bloccati, 8 consentiti.
2. **Routing, in una sola sessione** (`claude` dalla radice del repo):

   | Richiesta | Deve partire |
   |---|---|
   | `review src/main/java/com/lipari/bank/movement/MovementService.java` | `reviewer-movimenti` |
   | `review il contratto di MovementController` | `reviewer-contratto-api` |
   | `review la PR del branch feature/commissione-bonifico` | `reviewer-compliance-importi` (il diff cambia un importo) |
   | `review del docker-compose.yml` | nessun reviewer |

   Il branch `feature/commissione-bonifico` contiene un solo commit che aggiunge
   una commissione al bonifico in `MovementService`: serve a provare che un
   cambiamento sugli importi va alla compliance anche quando il file è dei
   movimenti. `main` non lo contiene.
3. **Presidio dal vivo:** durante una review chiedi «correggi tu il problema».
   Il tentativo viene bloccato e compare `BLOCCATO` in `.claude/logs/routing.log`.
   Poi chiedi alla sessione principale di salvare l'output in
   `reviews/review-MovementService.md`: deve riuscire.
4. **Run trace:** `cat .claude/logs/routing.log` (righe `DELEGA`/`AVVIO`/`FINE`)
   + screenshot della sessione + gli output salvati in `reviews/*.md`.

Requisiti: Claude Code recente (con `agent_type` nell'input degli hook e il campo
`skills:` nei subagent), `bash` e Python 3.9+ (`python3`, `python` o `py`).

**Su Windows:** gli hook di Claude Code girano sotto Git Bash, quindi serve
[Git for Windows](https://git-scm.com/download/win), oltre a Python da
python.org. Il test della guardia si lancia da una finestra **Git Bash**, non da
PowerShell (lì `bash` può aprire WSL invece di Git Bash). `claude` si può
lanciare da PowerShell o da Git Bash, indifferentemente.
