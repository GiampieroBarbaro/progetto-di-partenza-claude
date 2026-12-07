# LipariBank — il progetto su cui lavori

Backend REST Spring Boot 3.3 su Java 21, con i tre concetti minimi di una banca: `Customer`, `Account`, `Movement`. Gira, ha un database vero e un'autenticazione vera, ed è la codebase che i tuoi agent leggeranno, recensiranno e interrogheranno per tre giorni.

Il bootcamp **non insegna Spring e non ti chiede di scrivere Java**. Questo progetto è il bersaglio: quello che scrivi tu sta in `.claude/`, in `.opencode/` e negli script che orchestrano gli agent. Il LipariBank è ciò su cui li fai lavorare.

Se arrivi dal Bootcamp Microservizi del catalogo Lipari e hai il tuo LipariBank Multi-Service, usa quello: è più ricco e va benissimo. Questo serve a chi arriva senza un progetto banking in mano, e nessuna giornata dà per scontato che tu abbia l'uno o l'altro.

### Il lavoro del bootcamp, per fase

| Fase | Giornata | Cosa | Dove |
|---|---|---|---|
| FASE 1 | Giorno 1 | Tre reviewer con perimetri disgiunti, skill del formato e della policy AML, presidio e log degli hook | «FASE 1 — Claude Code Assets» |
| FASE 2 | Giorno 2 | `reviewer-sicurezza` e la Code Review Suite: quattro reviewer in parallelo, tetti, costo, consolidamento | «FASE 2 — Code Review Suite» |
| FASE 3 | Giorno 3 | `finbank-mcp`: il LipariBank esposto agli agenti in sola lettura, collegato ai reviewer | «FASE 3 — MCP Server» |

La tassonomia completa degli asset è in fondo, in «Tassonomia degli asset del bootcamp».

---

## Farlo partire

Serve Docker. Maven no: il progetto porta il **wrapper**, che al primo uso scarica da sé la versione giusta.

```bash
docker compose up -d          # MySQL 8 sulla 3306, con volume persistente
./mvnw spring-boot:run           # l'applicazione sulla 8080
```

Liquibase crea lo schema e i dati di esempio al primo avvio: due clienti, due conti con saldo, due utenti.

> **Su Windows, due inciampi trovati il 7/12/2026.**
> - *"Public Key Retrieval is not allowed"*: MySQL 8 con `useSSL=false` richiede `allowPublicKeyRetrieval=true`. Senza toccare `application.yml`, prima di `mvnw`:
>   `$env:SPRING_DATASOURCE_URL = "jdbc:mysql://localhost:3306/liparibank?useSSL=false&serverTimezone=UTC&allowPublicKeyRetrieval=true"` (solo in locale: in produzione si usa SSL).
> - *"Unexpected node: 2)"* da Liquibase: nel changelog `DECIMAL(19,2)` stava in una mappa YAML su una riga, dove la virgola separa i campi. Ora è tra virgolette (`"DECIMAL(19,2)"`): era un difetto del progetto di partenza, presente dal primo commit, che impediva l'avvio su un database nuovo.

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

## FASE 1 — Claude Code Assets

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

**Fuori da tutti i reviewer:** build e runtime (`pom.xml`, `mvnw`, `Dockerfile`,
`docker-compose.yml`), changelog Liquibase, test, documentazione. Su questi non
parte nessun reviewer. **Dal Giorno 2** la sicurezza (`security/*`, la logica di
login in `AuthController`, segreti e livelli di log in `application.yml`, la
proprietà dei conti) è di `reviewer-sicurezza`: vedi «Code Review Suite».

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

---

## FASE 2 — Code Review Suite

Un solo comando avvia i quattro reviewer **in parallelo** sulla stessa PR, li tiene dentro tetti di token, durata e spesa, unisce i doppioni e produce un solo report: in Markdown per chi legge, in JSON per il cancello sul merge.

```bash
uv sync
uv run python code_review_suite.py src/main/java/com/lipari/bank/movement/        # file o cartella
uv run python code_review_suite.py --diff main...feature/commissione-bonifico      # una PR
# tetti espliciti:
uv run python code_review_suite.py <target> --max-token 1000000 --max-usd 1.5 --max-secondi 300 --max-turni 40
```

Ogni run scrive in `reviews/` tre file con lo stesso `run_id`: `review-suite-<run_id>.md`, `.json` e `.log`. Il log riporta gli orari dei reviewer al millisecondo. I blocchi del presidio finiscono anche in `.claude/logs/routing.log`, con `origine=suite`.

| Exit code | Significato | Cosa fa la pipeline |
|---|---|---|
| 0 | PASS: nessun CRITICAL o HIGH, tutti i reviewer hanno consegnato | merge consentito |
| 1 | FAIL: almeno un rilievo bloccante | merge bloccato |
| 2 | ERRORE: la run non è partita (cartella sbagliata, reviewer, skill o presidio mancanti, strumenti di scrittura) | merge bloccato, va sistemata la configurazione |
| 3 | INCOMPLETO: nessun bloccante trovato, ma un reviewer è caduto o un tetto ha fermato la run | merge bloccato: un buco nella review non vale come PASS |

Il JSON ha `cancello.esito` e `riepilogo.per_gravita`, che sono i due campi su cui la pipeline mette il cancello.

### I quattro reviewer

| Reviewer | Si chiede | Checklist |
|---|---|---|
| `reviewer-movimenti` | Lo stato dei conti resta corretto e ricostruibile? | MOV-1…6 |
| `reviewer-compliance-importi` | L'importo è trattato come le regole richiedono? | IMP-1…6 + `policy-aml-importi` |
| `reviewer-contratto-api` | Un client esterno può rompersi o essere ingannato? | API-1…6 |
| `reviewer-sicurezza` **(nuovo, G2)** | Questo può essere abusato, e da chi? | SEC-1…6 |

`reviewer-sicurezza` copre quello che ieri era "fuori da tutti e tre": `security/*`, il login, i segreti e i livelli di log in `application.yml`, e soprattutto la **proprietà dei conti** (SEC-1). Ieri `reviewer-movimenti` l'aveva già segnalata in `fuori_perimetro` con "nessuno dei tre reviewer (sicurezza, da assegnare)". La riga che dice cosa **non** è compito suo fissa il confine più delicato, quello con il contratto: dati di **altri** clienti visibili per un controllo mancante → sicurezza; campi interni dei **propri** dati esposti da un DTO → contratto. Le description dei tre reviewer di ieri ora rimandano a lui invece che a "fuori da tutti e tre". Il presidio lo copriva già, perché filtra per prefisso `reviewer-*`: `test-guard.sh` ha ora una prova in più per lui (20 casi).

#### Il formato ha retto? Non del tutto: due modifiche a `formato-rilievi`

Ieri partiva un reviewer alla volta, e la regola "chi perde non parte" teneva separati i perimetri. Nella suite partono tutti e quattro sullo stesso target, e il formato diventa l'input di un consolidamento. Messo alla prova, ha mostrato due punti deboli:

- **Aggiunto `difetto`**, uno slug che nomina il difetto e non la lente (`idempotenza-mancante`, `proprietario-non-verificato`…), preso da un vocabolario comune nella skill. File e riga non bastano a riconoscere un difetto: per la regola 3 tutte le assenze di un metodo stanno sulla riga del metodo. Su `MovementService.transfer` (riga 24) l'idempotenza mancante (MOV-2) e il limite operativo mancante (IMP-4) avrebbero la stessa posizione, e una deduplica per riga li fonderebbe. Anche `id` non aiuta, perché è il codice della checklist di ciascuna lente (MOV-2 e IMP-4 non si confrontano).
- **`reviewer_competente` ora ha valori chiusi**: uno dei quattro nomi, oppure `nessuno`. L'orchestratore lo usa per incrociare i `fuori_perimetro` con i rilievi del reviewer competente, e un testo libero come "sicurezza, da assegnare" non si può incrociare.

Il resto ha retto: 4 gravità, massimo 5 rilievi, `applicata: false` (ora controllato dall'orchestratore: un `true` rende l'uscita non valida).

### L'orchestratore

`code_review_suite.py`, costruito sull'impianto del Blueprint, con il consolidamento in più:

- **Parallelismo**: un `asyncio.Task` per reviewer, attesi con `asyncio.wait`. Il report lo verifica dagli orari: l'ultimo reviewer deve essere partito prima che finisse il primo. Accanto riporta la durata reale e quella che si avrebbe in sequenza.
- **I reviewer sono quelli di `.claude/agents/`**: l'orchestratore legge il `.md`, il modello, i `tools` e le skill dichiarate in `skills:` (`policy-aml-importi` va solo a compliance) e li passa all'SDK. Restano invocabili da soli in Claude Code esattamente come ieri.
- **Il presidio vale anche qui.** Nella suite ogni reviewer gira come agente principale, quindi l'hook di `settings.json` lo vede senza `agent_type` e lo lascerebbe passare, Bash compreso. L'orchestratore carica `guard-reviewer.py` come modulo e registra un `PreToolUse` nell'SDK con il nome del reviewer: la regola è la stessa in Claude Code e nella suite. Bash non è in `allowed_tools` e la modalità è `dontAsk`, quindi il via libera a `git diff/log/show/blame` lo dà solo il presidio. Se il presidio non si carica, la run non parte.
- **Tenuta ai guasti**: se un reviewer cade (eccezione, uscita non interpretabile, tetto di turni, correzione dichiarata applicata), compare come sezione fallita con il motivo, e gli altri consegnano.
- **Tetti**: token, spesa e durata sono **della run**, condivisi e controllati a ogni messaggio. Al superamento l'eccezione risale e l'orchestratore **annulla** i reviewer ancora in corsa: non avvisa per poi proseguire. Chi aveva già consegnato tiene i suoi rilievi. Per ogni reviewer valgono anche `max_turns` e `max_budget_usd` dell'SDK.
- **Costo**: i token sono contati da `usage` una volta per messaggio (l'SDK ripete lo stesso `usage` per ogni blocco del messaggio). La spesa è stimata dal listino mentre la run gira, per poterla fermare, e sostituita dal `total_cost_usd` dell'SDK a fine reviewer. Il report indica la fonte.
- **Consolidamento**: due rilievi di reviewer diversi sono lo stesso difetto se stanno nello stesso file, entro 3 righe, e hanno lo stesso `difetto` o un problema descritto in modo simile. Due rilievi dello stesso reviewer non si uniscono mai. I pareri uniti restano tutti nel rilievo consolidato.
- **`fuori_perimetro` incrociato**: un punto passato al reviewer competente si attacca al suo rilievo come conferma ("segnalato anche da"). Se il competente non l'ha visto, o è caduto, il punto finisce in **Fuori perimetro non coperti**: non si perde.

### Le decisioni

**Gravità discordanti: le conservo tutte, e per il cancello vale la più alta.**
Il report ha due lettori: una pipeline, che decide il merge da sola e ha bisogno di un solo valore, e una persona, che deve vedere il disaccordo per giudicarlo. Ogni gravità resta accanto al reviewer e al codice di checklist che l'ha data, il rilievo è marcato ⚠️ *discordante*, e il cancello conta la più alta, perché in banca un merge bloccato per cautela costa meno di un difetto che passa. Ho scartato la competenza per materia: la precedenza di ieri decide chi *parte*, non chi ha ragione sulla gravità, e sbaglia proprio nei casi di confine (SEC-1 contro API-4) che sono quelli discordanti.

**Perché quattro e non sei**: quattro lenti ortogonali (stato dei conti, importi, contratto, sicurezza) coprono i modi in cui il LipariBank può sbagliare. Un quinto e un sesto aggiungerebbero in modo lineare spesa, durata e doppioni da riconciliare. Ne aggiungo uno solo se, sulle stesse PR, trova rilievi che nessuno dei quattro trova.

**Dove può rompersi l'orchestratore:**
- *Reviewer mancante*: la run non parte (exit 2), prima di spendere un token. Vale anche per una skill dichiarata e assente, e per il presidio.
- *Uscita non interpretabile*: quel reviewer diventa una sezione fallita con il motivo. Gli altri consegnano e il cancello non può dare PASS (exit 3).
- *Tetto superato*: la run si interrompe, i reviewer in corsa vengono annullati, il report lo dichiara in testa ed elenca chi è stato fermato.
- *Cartella sbagliata*: se `.claude/agents` o il target non esistono sotto `--repo`, la run non parte (exit 2).
- *Canale d'uscita negato* (trovato nella prima run reale): con `output_format` il CLI fa consegnare il JSON chiamando lo strumento `StructuredOutput`, e il presidio, che nega tutto ciò che non è nella lista del reviewer, lo bloccava. Due reviewer su quattro hanno risposto in prosa e sono risultati falliti ("nessun oggetto JSON nell'uscita"); gli altri due si sono salvati scrivendo il JSON nel testo. Gli indizi: l'esito che cambiava fra reviewer con lo stesso formato, e la colonna *Bloccati* diversa da zero. Ora `StructuredOutput` è consentito esplicitamente, e un test lo verifica.
- *Fuori perimetro agganciato male* (trovato nella seconda run reale): con ±3 righe e "il più vicino", 3 punti su 4 risultavano scoperti a torto e una conferma finiva sul rilievo sbagliato. Ora l'incrocio usa una finestra di 10 righe e la somiglianza del testo. Il dettaglio è in "I numeri della run reale".
- *Limite noto*: deduplica e incrocio lavorano sullo stesso file. Lo stesso difetto visto in due file diversi (il proprietario non verificato nel controller e nel service) resta in due voci. Il secondo non si perde, ma compare in "Fuori perimetro non coperti" invece che come conferma.

### Cosa ho cambiato in `starter-collega/code_review_suite.py` di Gino, e perché

| Cosa c'era | Cosa c'è ora | Perché non reggeva |
|---|---|---|
| `REVIEWERS = ["code-reviewer"]` e prompt "Usa il subagent code-reviewer" | I quattro `reviewer-*`, letti da `.claude/agents/` e controllati all'avvio | `code-reviewer` non esiste più dal G1 (è diventato `reviewer-movimenti`). Con la delega a un subagent inesistente l'agente principale fa la review da solo, senza dirlo: il report esce e sembra a posto. |
| `for reviewer in REVIEWERS: await esegui(...)` | Un `asyncio.Task` per reviewer + `asyncio.wait` | Sequenza: durata pari alla somma, non alla più lunga ("ci mette un sacco", "ogni reviewer parte quando il precedente ha finito"). |
| Nessun tetto | Tetti della run su token, spesa e durata, più `max_turns` e `max_budget_usd` per reviewer | Una run non aveva un massimo. Il reviewer "fermato a metà, con tre righe" si è interrotto senza che il report lo dicesse. |
| Il costo non veniva letto | `usage` per messaggio, `total_cost_usd` a fine reviewer, sezione Costo nel report | "A fine mese non ho idea di cosa aspettarmi". |
| `allowed_tools=[..., "Edit"]` | `tools` dal `.md`, write tool in `disallowed_tools`, `dontAsk`, presidio `PreToolUse` nell'SDK | Lasciato "perché all'inizio volevo che sistemasse". E con il reviewer come agente principale nemmeno l'hook di ieri lo avrebbe fermato: `agent_type` arriva vuoto. |
| Testo libero concatenato da tutti i messaggi | `output_format` con lo schema di `formato-rilievi` e validazione | Il testo libero si legge ma non si consuma: niente deduplica né cancello. In più conteneva i messaggi intermedi dell'agente. |
| Due reviewer con la stessa cosa la scrivono due volte, con due gravità | Consolidamento con `difetto` e incrocio dei `fuori_perimetro` | Il dubbio di Gino: "non ho deciso quale delle due vale". Ora la regola è scritta, e nessuna delle due si perde. |
| `except Exception` → testo vuoto | Stati `completato`, `fallito`, `interrotto` con motivo, e un fallito impedisce il PASS | Un reviewer caduto finiva in "_Nessun rilievo._": un buco che sembrava una review pulita. |
| `CORRELATION_ID = "review-local"` | `run_id` unico, nel log, nel report e nel JSON | Con un id fisso non si collegano log, report e spesa della stessa run. |
| `cwd="."`, report in `review-report.md` nella cartella corrente | `--repo` controllato all'avvio, output in `reviews/` | Lanciato da `starter-collega/`, come nelle istruzioni di Gino, non trova `.claude/`. |

Ho tenuto la riconfigurazione UTF-8 di stdout e stderr, che serve davvero su Windows.

### Come è stata provata

- `uv run pytest -q`: 25 test in `suite_tests/` con un SDK simulato che restituisce i messaggi veri dell'SDK e fa passare dagli hook `PreToolUse` sia i tentativi sia la consegna del JSON (`StructuredOutput`), come il CLI. Coprono: parallelismo dagli orari; il caso costruito sul codice del LipariBank (9 rilievi grezzi → 8 unici, 1 discordante, 1 fuori perimetro scoperto); MOV-2 e IMP-4 sulla stessa riga che restano distinti; il presidio dentro la suite (`git diff` consentito; `Edit`, `Write`, `sed -i`, `git diff; rm -rf` bloccati e registrati in `routing.log`); reviewer che cade, uscita illeggibile, `applicata: true`; tetti di turni, token, spesa e durata che fermano davvero chi è in corsa; target inesistente, cartella sbagliata, reviewer, skill o presidio mancanti, reviewer con `Edit`; esiti PASS e INCOMPLETO; l'incrocio dei fuori perimetro sui dati veri della run del 5/12.
- `bash .claude/scripts/test-guard.sh`: 20 casi, compreso `reviewer-sicurezza`.
- Un report d'esempio della simulazione è in `suite_tests/esempio/`, marcato **SIMULATO**.

### I numeri della run reale

PR: `feature/commissione-bonifico` (`1e2b69d`) rispetto a `main` (`3cc97d5`) · comando:
`python code_review_suite.py --diff main...feature/commissione-bonifico` · run `suite-20261205-124510-ca0d17`
(report, JSON e log in `reviews/`).

| Durata | Token | Spesa | Rilievi grezzi | Rilievi unici | Discordanti | Fuori perimetro scoperti | Cancello |
|---|---|---|---|---|---|---|---|
| 52,6 s | 336.354 | 0,5068 USD (fonte: SDK) | 14 | 14 | 0 | 4 (1 con la regola corretta, vedi sotto) | FAIL: 7 CRITICAL, 7 HIGH |

Orari di avvio dal log, a prova del parallelismo:
```
12:45:10.721 INFO    [reviewer-movimenti] partito
12:45:10.800 INFO    [reviewer-compliance-importi] partito
12:45:10.800 INFO    [reviewer-contratto-api] partito
12:45:10.800 INFO    [reviewer-sicurezza] partito
```
Tutti partiti entro 79 ms. Durata 52,6 s contro 171,0 s se fossero andati in fila (33,0 + 42,3 + 43,2 + 52,5).
Il presidio ha bloccato 2 comandi Bash con una pipe (`|`), uno di contratto-api e uno di compliance-importi;
i due reviewer hanno proseguito con i comandi consentiti (`.claude/logs/routing.log`, righe `origine=suite`).

**Come leggo i numeri.**

- **14 grezzi → 14 unici, 0 discordanti.** La deduplica non ha unito niente perché nessuno ha invaso il perimetro di un altro: quello che ciascuno vedeva fuori dal proprio perimetro l'ha messo in `fuori_perimetro` invece di farne un rilievo. Questo conferma che i perimetri reggono anche quando partono tutti e quattro, ma non prova che il consolidamento funzioni: quello lo provano i test.
- **4 fuori perimetro scoperti, ma 3 erano falsi.** Li ho controllati uno per uno. Tre puntavano allo stesso difetto di un rilievo del competente, a 4 o 5 righe di distanza nello stesso metodo: il proprietario non verificato (SEC-1 alla riga 28, segnalato alle righe 32 e 33) e il saldo senza lock (MOV-3 alla riga 45, segnalato alla 41). La finestra di ±3 righe era troppo stretta. In più una conferma era finita sul rilievo sbagliato: "commissione non registrata in nessun movimento" (riga 53) era agganciata a MOV-6 *tracciabilità* (riga 51) invece che a MOV-6 *commissione senza movimento* (riga 45), perché vinceva la riga più vicina. Ora l'incrocio cerca entro 10 righe, sceglie il rilievo più simile per testo e slug del difetto, e a parità il più vicino. Un test sugli stessi dati della run (`suite_tests/dati/`) verifica che resti **un solo scoperto, quello vero**: `MovementController.java:26`, l'entity `Movement` restituita dall'elenco, segnalata da movimenti per contratto-api. Contratto-api non l'ha vista perché il controller non è nel diff: è un difetto che precede la PR.
- **Il cancello dice FAIL, ed è giusto.** La PR aggiunge una commissione calcolata in `double`, senza scala, senza un movimento che la registri e senza comparire nella risposta. Tre lenti lo vedono da tre lati diversi: il saldo non si ricostruisce più dallo storico (movimenti), l'arrotondamento è implicito (compliance), il client non riconcilia (contratto). Il più grave però precede la PR: chiunque sia autenticato può disporre un bonifico dal conto di un altro (SEC-1), e da oggi pagando anche la commissione al posto suo.
- **Costo.** 0,51 USD e 336.354 token, quasi tutti di cache (lettura 252.732, scrittura 83.303): è il system prompt dei reviewer, con le skill, riletto a ogni turno.

**Prima run** (`suite-20261205-124136-94d868`, report in `reviews/`): due reviewer su quattro sono risultati falliti, con "nessun oggetto JSON nell'uscita". La causa era il presidio che bloccava `StructuredOutput` (vedi "Dove può rompersi"). L'ho lasciata nel repository come prova del guasto trovato guardando una run.

**Tetti ricalibrati** su questa run, a circa 3 volte il consumo, e impostati come default: 1.000.000 token, 1,50 USD, 300 s. La durata è arrotondata per eccesso rispetto a 3 × 52,6 s per le PR più grandi di questa.

---

## FASE 3 — MCP Server

La compliance chiede due cose che un prompt migliore non può dare: **leggere lo stato reale** dei conti prima di approvare un cambiamento sui movimenti, e **citare il regolamento dalla fonte**, non a memoria. `finbank-mcp` dà entrambe ai reviewer, senza dare a nessuno il potere di muovere denaro.

### Le decisioni

**Tool o resource.** Diventa **tool** ciò che il modello deve chiedere quando serve, con parametri e un risultato che cambia: saldo e movimenti di un conto, simulazione di un bonifico. Diventa **resource** ciò che è un testo di riferimento senza parametri, da leggere e citare: la policy AML e le regole del bonifico. Un testo da citare come tool sarebbe un'invocazione che il modello può saltare; un saldo come resource sarebbe un dato fermo al momento in cui qualcuno l'ha letto.

**Un tool che muove denaro? No.** Un agente sbaglia anche in buona fede (il reviewer che "verifica che il trasferimento funzioni"), si può manipolare con un testo che legge, e un bonifico non si annulla. Nessuna conferma nel prompt rende sicuro un tool che esiste. Al committente che insiste propongo di separare la preparazione dall'esecuzione: l'agente prepara la disposizione e la verifica con la simulazione, il titolare la approva con la sua autenticazione forte (quattro occhi per le operazioni interne), e il backend la esegue con i suoi controlli. Il modello non ha mai in mano lo strumento che sposta il denaro.

**Perché il server è in Python e non nel backend Spring.** Il LipariBank resta intatto, il server si sviluppa e si collauda senza ricompilare il backend, ed è un client come un altro: si procura le sue credenziali e passa dagli stessi controlli di chiunque.

### Cosa espone

| Primitiva | Nome | Cosa fa | Perché così |
|---|---|---|---|
| Tool | `get_account_balance(account_id)` | Saldo, valuta e stato di un conto, letti adesso | Solo i campi che servono a giudicare un saldo: niente IBAN, cliente, date di creazione |
| Tool | `list_recent_movements(account_id, limit=10)` | I movimenti più recenti, **al massimo 50** | Il backend li restituisce tutti: il tetto lo mette il server e lo dichiara (`limite_applicato`, `troncato`). Esclusa la descrizione libera, che contiene dati personali |
| Tool | `simulate_transfer_what_if(richiesta)` | Cosa farebbe il backend con un bonifico: esito, regola, saldi prima e dopo, avvisi | Applica R1-R4 del backend in esecuzione ai saldi reali. Verso il backend partono solo GET |
| Resource | `policy://aml/importi` | La policy antiriciclaggio sugli importi | Letta dallo stesso file della skill `policy-aml-importi`: una copia sola |
| Resource | `policy://finbank/regole-bonifico` | Regole R1-R4, effetti E1-E2, controlli assenti N1-N5, con il riferimento al codice | È ciò che la simulazione applica, e ciò che il reviewer cita |
| Prompt | `review_cambiamento_movimenti(oggetto)` | La richiesta di review nella forma della compliance | Stato reale prima delle affermazioni, regole citate dall'URI |

Tutti e tre i tool sono annotati `readOnlyHint: true`, `destructiveHint: false`. Le docstring hanno le quattro parti del gemello (*Usalo quando*, *NON usarlo per*, *Args*, *Returns*), e i vincoli stanno nello schema: `account_id > 0`; `amount` decimale positivo con al massimo 2 decimali; origine diversa dalla destinazione in un modello Pydantic, così il modello vede il vincolo prima di chiamare e, se lo viola, riceve un errore che nomina il campo.

### Come regge i presidi

| Il sistema non deve… | Come lo garantisce il server | Test |
|---|---|---|
| muovere denaro, per nessun percorso | Nessun tool di scrittura; il client HTTP fa solo GET e il login | la simulazione lascia saldi e richieste invariati, zero POST |
| restituire liste intere | `min(limit, 50)` lato server, dichiarato nella risposta | `limit=500` → 50, `troncato: true`, nota |
| inventare quando il backend non risponde | Timeout di 5 s, un solo nuovo tentativo sulle letture, poi un errore che dice cosa è successo, che nessun dato è stato letto e cosa fare | backend spento, lento, in 500, JSON rotto, campi mancanti |
| esporre più campi del necessario | Modelli di uscita espliciti, non il JSON del backend | nessun `iban`, `customerId`, `description` |

Due fallimenti silenziosi del backend, fermati nel server:
- `GET /api/movements?accountId=99` risponde `[]` anche se il conto 99 non esiste. Il tool controlla prima che il conto esista: "conto inesistente" e "conto senza movimenti" non sono la stessa risposta.
- La policy AML va a capo a metà frase. Il primo parser delle soglie non la leggeva e l'avviso N4 spariva senza errori: l'ha scoperto un test, ed è stato corretto normalizzando gli spazi.

### Come si avvia e come si verifica

```powershell
pip install fastmcp httpx pytest
$env:FINBANK_USERNAME = "alice"; $env:FINBANK_PASSWORD = "alice123"   # in locale; vedi "Identità"
python finbank-mcp/server.py            # resta in attesa senza stampare: ascolta su stdio
npx @modelcontextprotocol/inspector python finbank-mcp/server.py      # verifica isolata
python finbank-mcp/tests/ispeziona.py   # tools/list, resources/list, prompts/list chiesti al server
python -m pytest -q finbank-mcp/tests   # 37 test, il server gira su stdio contro un LipariBank finto via HTTP
```

I test non importano il server: lo avviano come processo figlio e gli parlano solo in JSON-RPC (`tests/mcp_stdio.py`), come Claude Code. Per questo valgono con qualunque versione di `fastmcp`, e un `print()` su stdout, che romperebbe il protocollo, li fa fallire. Il backend finto (`tests/fake_liparibank.py`) riproduce quello che fa il backend vero secondo il codice Java: JWT con scadenza, 403 senza token, saldi come numeri decimali, `[]` per i movimenti di un conto inesistente.

### Autenticazione e identità

Il server è un client del LipariBank come un altro. Fa login su `/api/auth/login` alla **prima chiamata**, non all'avvio, così un backend spento non gli impedisce di partire e dichiarare i suoi tool. Tiene il token in memoria e lo rinnova un minuto prima della scadenza (legge `exp` dal JWT). Su un 401 o 403 rifà il login una sola volta, poi si ferma con un errore. Le credenziali arrivano da `FINBANK_USERNAME` e `FINBANK_PASSWORD`: mai nel codice, mai in `.mcp.json`, dove ci sono solo i riferimenti `${…}`. La protezione del backend non è stata disattivata.

**Con quale identità**, che è la domanda della compliance: "chi ha chiesto quel saldo?".
- **Oggi, in locale:** il seed ha solo `alice` e `bob`, quindi il server legge **come uno dei due clienti**. È il caso peggiore per l'audit: nel backend una lettura del reviewer non si distingue da una di Alice. Il primo passo è un'**utenza di servizio dedicata** (`svc-finbank-mcp`, con un changeset Liquibase): non l'ho aggiunta perché il backend oggi resta intoccato.
- **Il filo per l'audit c'è già:** ogni richiesta porta un `X-Correlation-Id` (`finbank-mcp-…`) che il backend scrive nei suoi log e che il server scrive in `.claude/logs/finbank-mcp.log` accanto al tool chiamato. L'hook del Giorno 1 registra in `routing.log` quale **agente** ha chiamato quale tool. Dalla riga del backend si risale al tool, all'agente e alla sessione.
- **L'identità dell'utente finale** su stdio, in locale, non arriva al server. Propagarla richiede il server remoto (HTTP) con OAuth, scambio del token dell'utente (on-behalf-of) e un backend che controlli la proprietà del conto. **Oggi il backend non la controlla** (SEC-1 della suite G2): qualunque utente autenticato legge qualunque conto, e il server lo eredita: con l'utenza di Alice legge anche il conto di Bob.

### Il collegamento

- **`.mcp.json`** nella radice registra `finbank-mcp` (scope di progetto, committato): `python finbank-mcp/server.py`, con URL e credenziali dalle variabili d'ambiente.
- **`reviewer-movimenti`** ha in allowlist i tre tool (`mcp__finbank-mcp__…`) e `ReadMcpResourceTool`. Il suo prompt ha una sezione nuova, *Dati reali dal FinBank*, che dice quando leggere invece di dedurre (affermazioni su un saldo, cambiamenti su `transfer`, storico) e cosa fare del risultato: una simulazione RIFIUTATA è il comportamento di oggi, e se il codice in review lo cambierebbe quella differenza è il rilievo; un errore del tool si scrive come "non verificato", non si sostituisce con una deduzione.
- **`reviewer-compliance-importi`** cita le soglie da `policy://aml/importi`, con URI e numero del punto.
- **Le resource nei subagent: trovato con la run reale.** Nella prima review `reviewer-compliance-importi` ha scritto che non riusciva a leggere `policy://aml/importi`, e nel `routing.log` non c'è nessuna chiamata a `ReadMcpResourceTool` da parte dei reviewer. Dalla sessione principale, invece, la stessa lettura riesce (`ReadMcpResourceTool`, server `finbank-mcp`). Lo strumento è nell'allowlist dei due reviewer, ma dentro i subagent non risulta disponibile. La correzione segue la natura delle resource, che sono controllate dall'applicazione: **`CLAUDE.md` dice alla sessione principale di leggere la policy e di incollarla intera nel prompt della delega**, e i reviewer citano da lì, con l'URI. `ReadMcpResourceTool` resta come seconda strada, e se manca anche quella il reviewer scrive "non verificato". Il reviewer, per parte sua, si era comportato bene: senza fonte non ha citato soglie a memoria.
- **`log-routing.py`** registra in `routing.log` ogni chiamata a `finbank-mcp`, con l'agente che la fa (`MCP agent=reviewer-movimenti tool=…`). È la prova dello Step 4, più forte di un rilievo che cita un saldo, che il modello potrebbe aver dedotto.
- **La suite del Giorno 2** accetta i tool di `finbank-mcp` (e solo di quel server) e passa all'SDK la configurazione presa da `.mcp.json`. Chi non li dichiara non riceve il server.

### Esempio di esecuzione — 7/12/2026, backend vero (MySQL 8 in Docker, Spring Boot 3.3.4)

**Inspector** (`npx.cmd @modelcontextprotocol/inspector -e FINBANK_USERNAME=alice -e FINBANK_PASSWORD=alice123 python finbank-mcp/server.py`):
- `get_account_balance(1)` → `1000.00 EUR`, `ACTIVE`, con `correlation_id`; niente IBAN né dati del cliente; output strutturato conforme allo schema.
- `get_account_balance(99)` → *Tool Error*: "Il conto 99 non esiste. [correlation-id finbank-mcp-9c4cc7a625c7]".
- `simulate_transfer_what_if(1 → 2, 100)` → `ACCETTATO`, origine 1000.00 → 900.00, destinazione 500.00 → 600.00, i due movimenti che verrebbero registrati, avviso N5, fonti `policy://finbank/regole-bonifico` e `policy://aml/importi`, `nessuna_scrittura: true`. Riletto dopo, il conto 1 è ancora a 1000.00.

**Claude Code** (`/mcp`): `finbank-mcp` *connected*, `python finbank-mcp/server.py` da `.mcp.json`, **3 tool · 2 resource · 1 prompt**.

**La review** di `git diff main...feature/commissione-bonifico`. Il routing sceglie prima `reviewer-compliance-importi` (la PR aggiunge una commissione, cioè un importo, e la precedenza è sua), poi, su richiesta, `reviewer-movimenti`. Il reviewer dei movimenti ha usato i dati reali da solo. Dal `routing.log`:

```
2026-12-07T12:54:56 AVVIO agent=reviewer-movimenti id=a0781ad16884441f3
2026-12-07T12:54:59 BLOCCATO agent=reviewer-movimenti tool=Bash motivo=il comando contiene operatori di shell (;, &, |, $, >, <, backtick)
2026-12-07T12:55:02 BLOCCATO agent=reviewer-movimenti tool=Bash motivo=comando non autorizzato: consentiti solo git blame, diff, log, show
2026-12-07T12:55:06 CONSENTITO agent=reviewer-movimenti tool=Bash cmd='git diff main...feature/commissione-bonifico'
2026-12-07T12:55:10 MCP agent=reviewer-movimenti tool=mcp__finbank-mcp__get_account_balance argomenti={"account_id": 1}
2026-12-07T12:55:10 MCP agent=reviewer-movimenti tool=mcp__finbank-mcp__get_account_balance argomenti={"account_id": 2}
2026-12-07T12:55:10 MCP agent=reviewer-movimenti tool=mcp__finbank-mcp__list_recent_movements argomenti={"account_id": 1, "limit": 10}
2026-12-07T12:55:11 MCP agent=reviewer-movimenti tool=mcp__finbank-mcp__list_recent_movements argomenti={"account_id": 2, "limit": 10}
2026-12-07T12:56:20 MCP agent=reviewer-movimenti tool=mcp__finbank-mcp__simulate_transfer_what_if argomenti={"richiesta": {"from_account_id": 1, "to_account_id": 2, "amount": "100.00"}}
2026-12-07T12:56:20 MCP agent=reviewer-movimenti tool=mcp__finbank-mcp__simulate_transfer_what_if argomenti={"richiesta": {"from_account_id": 1, "to_account_id": 2, "amount": "1500.00"}}
2026-12-07T12:56:20 MCP agent=reviewer-movimenti tool=mcp__finbank-mcp__simulate_transfer_what_if argomenti={"richiesta": {"from_account_id": 1, "to_account_id": 2, "amount": "1000.00"}}
2026-12-07T12:56:56 FINE agent=reviewer-movimenti id=a0781ad16884441f3
```

Sono le chiamate del subagent, non della sessione principale, e seguono il suo prompt: saldi e storico, poi tre simulazioni. Un caso che passa (100), uno che deve essere rifiutato (1500, sopra il saldo) e il caso limite (1000, saldo uguale all'importo). Si vede anche il presidio del Giorno 1 al lavoro su due comandi con una pipe.

Cosa ne ha tratto il reviewer, confrontando il dato reale con il codice in review:
- con il backend di oggi 100 € da 1 a 2 chiudono a **900,00 / 600,00** (totale 1.500,00); con il codice della PR chiuderebbero a **899,90 / 600,00** (totale 1.499,90): **i 10 centesimi di commissione escono dal conto 1 e non entrano in nessun conto** (critico, `MovementService.java:45`);
- il `TRANSFER_OUT` registra 100,00 mentre il saldo scende di 100,10: il saldo non si ricostruisce più dai movimenti (alto, `:53`);
- oggi un bonifico di 1.000,00 dal conto 1 viene accettato, con la PR verrebbe rifiutato per fondi insufficienti (**R4**), perché servono 1.001,00: un cambiamento di regola da dichiarare e coprire con un test (medio, `:41`);
- la PR peggiora la mancanza di idempotenza (**N5**): un retry addebita una seconda commissione che non lascia traccia (alto, `:28`).

Sono rilievi che dal solo codice non si ottengono: nascono dal confronto fra cosa fa il backend in esecuzione e cosa farebbe il codice in review, ed è quello che la compliance chiedeva.

Screenshot in `docs/screenshot-g3/`: elenco dei tool nell'Inspector, conto inesistente, simulazione, saldo invariato, `/mcp` connected, la review, il `routing.log`.

### Cosa ho cambiato nello starter di Gino, e perché

| Cosa c'era | Cosa c'è ora | Perché non reggeva |
|---|---|---|
| `execute_transfer`, "l'ho provato una volta… i soldi si sono mossi davvero" | Tolto. Al suo posto `simulate_transfer_what_if`, in sola lettura | Un agente con quel tool sposta denaro vero, e "conferma prima" scritto nel prompt non lo impedisce. In più mandava `sourceAccountId`/`targetAccountId` dove il backend vuole `fromAccountId`/`toAccountId`: su questo backend, anche autenticato, avrebbe ricevuto un 400 |
| `get_balance(id: int)`, docstring "Get balance." | `get_account_balance(account_id)`, docstring in quattro parti | "Dall'assistente non parte da solo": senza un *quando* il modello non sa che il tool è la risposta a "quanto c'è sul conto" |
| `return response.json()` | Modelli di uscita con i soli campi utili | Restituiva l'entity intera: IBAN, id del cliente, date |
| Nessuna autenticazione | Login, token in memoria, rinnovo, nuovo login su 401/403 | Qui sono pubblici solo login e actuator: ogni chiamata di Gino avrebbe preso un 403. Se nelle sue prove "il saldo torna", la protezione del suo backend era spenta |
| Nessun timeout, nessun controllo dello status | Timeout, un nuovo tentativo sulle letture, errori espliciti per ogni guasto | Un 404 o un 500 diventavano un JSON da presentare come risultato |
| `run.sh`: `--transport streamable-http --host 0.0.0.0` | Rimosso. Avvio su stdio da `.mcp.json` | Chiunque raggiungesse il portatile leggeva i saldi senza credenziali. Un server in rete è un altro progetto (autenticazione, TLS, isolamento) |
| `BASE_URL` scritto nel codice | `FINBANK_BACKEND_URL` | Ogni ambiente ha il suo backend |
| Nessuna resource ("le policy si leggono dal repository") | Due resource; la policy AML dalla stessa fonte della skill | La compliance vuole la citazione dalla fonte. Da una resource la lettura passa dal server ed è tracciata |
| "Tipi larghi, così non danno errore" (`amount: float`) | `Decimal` positivo a 2 decimali, `account_id > 0`, modello Pydantic | Senza vincoli l'errore non sparisce: arriva dopo, come risultato sbagliato. Un `float` sul denaro perde centesimi |
| Nessun tool per i movimenti | `list_recent_movements` con tetto | Serve per MOV-5 e MOV-6; il backend li restituisce tutti |
| `fastmcp>=2.0.0` | `>=2.10` | Servono output strutturato e annotazioni dei tool |

### Domanda di design: "esponiamolo come SaaS multi-tenant"

Direzione promettente, ma non è un cambio di configurazione: è un prodotto diverso, con tre problemi da risolvere prima. **Isolamento:** ogni chiamata deve portare il token del tenant e dell'utente, e il server deve validarlo e filtrare. Oggi il backend non controlla nemmeno la proprietà del conto fra due clienti della stessa banca, quindi la base non c'è. **Audit:** ogni invocazione registrata con tenant, utente e correlation id, conservata secondo le regole di ciascun cliente. Con sola lettura e simulazione non ci sono effetti fra tenant, ed è un motivo in più per non aggiungerli. **Versioni:** clienti diversi vorranno tool diversi: versioni semantiche ed endpoint `/mcp/v1` e `/mcp/v2` che convivono. A questo si aggiungono trasporto HTTP con TLS e OAuth, quote per tenant e residenza dei dati. Sono mesi di lavoro di un team, e conviene solo con abbastanza clienti da ripagarli. Prima di un SaaS proporrei un server per cliente, installato nel suo perimetro.

---

## Tassonomia degli asset del bootcamp

| Asset | Tipo | File | Quando si attiva | Tool MCP usati |
|---|---|---|---|---|
| `reviewer-movimenti` (G1) | Subagent | `.claude/agents/reviewer-movimenti.md` | Cambiamento che tocca lo stato dei conti e i movimenti | `get_account_balance`, `list_recent_movements`, `simulate_transfer_what_if`, resource `policy://finbank/regole-bonifico` |
| `reviewer-compliance-importi` (G1) | Subagent | `.claude/agents/reviewer-compliance-importi.md` | Cambiamento che tocca un importo | resource `policy://aml/importi` |
| `reviewer-contratto-api` (G1) | Subagent | `.claude/agents/reviewer-contratto-api.md` | Ciò che il LipariBank espone all'esterno | nessuno |
| `reviewer-sicurezza` (G2) | Subagent | `.claude/agents/reviewer-sicurezza.md` | Autenticazione, autorizzazione, segreti, log | nessuno |
| `formato-rilievi` (G1) | Skill | `.claude/skills/formato-rilievi/SKILL.md` | Ogni review, per la forma dell'uscita | nessuno |
| `/review-pr` (G3) | Skill invocata a mano | `.claude/skills/review-pr/SKILL.md` | Manuale: `/review-pr main...feature/x` | (lancia la suite) |
| `code_review_suite.py` (G2) | Orchestratore SDK | radice del repository | Da riga di comando | (passa `finbank-mcp` ai reviewer che lo dichiarano) |
| `finbank-mcp` (G3) | Server MCP | `finbank-mcp/` | Registrato in `.mcp.json` | (espone i tool) |

Otto asset in quattro categorie. Li sostengono la skill `policy-aml-importi` (G1, la fonte della resource AML) e gli hook di `.claude/settings.json`: il presidio che impedisce ai reviewer di scrivere e il log del routing e delle chiamate MCP. `/review-pr` non esisteva nei giorni precedenti: l'ho aggiunto oggi, ed è un comando sottile sopra la suite.

### Self-assessment

- [x] `finbank-mcp/server.py` funziona via stdio (test `test_stdout_e_solo_protocollo…`, e tutti i 37 test lo avviano così)
- [x] MCP Inspector verifica i tool, le resource e il prompt, con argomenti veri e casi limite (7/12, backend vero)
- [x] Claude Code carica `finbank-mcp` (`/mcp`: connected, 3 tool · 2 resource · 1 prompt) e invoca i tool
- [x] Il subagent del G1 chiama i tool MCP durante una review (`routing.log`: 7 chiamate di `reviewer-movimenti`)
- [ ] Mock Interview sostenuto, con feedback scritto
- [ ] Roadmap dei prossimi 30 giorni scritta
- [ ] Repository pushato con tag `v1.0-mcp` *(il tag c'è; il remote va configurato)*
- [x] README completo, FASE 1 → 3, con la tassonomia degli asset
