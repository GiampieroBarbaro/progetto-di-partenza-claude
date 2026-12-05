# Code review di `src/main/java`

Run `suite-20261205-122426-6b34b8` · avvio 2026-12-05T12:24:26+01:00 · **cancello: FAIL** (blocca su CRITICAL, HIGH)

## Riepilogo per gravità

| Gravità | Rilievi unici |
|---|---|
| CRITICAL | 5 |
| HIGH | 2 |
| MEDIUM | 1 |
| LOW | 0 |

Rilievi grezzi **9** → unici **8** dopo la deduplica; **1** con gravità discordante; **1** punti fuori perimetro non coperti dal reviewer competente. Regola: conservate tutte; il cancello usa la più alta.

## Costo

- Durata: **1.4 s** (tetto 900 s)
- Token: **258,000** (tetto 2,000,000) — input 240,000, output 18,000, cache scritta 0, cache letta 0
- Spesa: **0.9900 USD** (tetto 6.00 USD; fonte: SDK)

| Reviewer | Esito | Avvio (s) | Fine (s) | Turni | Token | USD | Rilievi | Bloccati |
|---|---|---|---|---|---|---|---|---|
| reviewer-movimenti | completato | 0.0 | 0.9 | 6 | 51,600 | 0.1980 | 2 | 0 |
| reviewer-compliance-importi | completato | 0.0 | 1.05 | 7 | 60,200 | 0.2310 | 2 | 0 |
| reviewer-contratto-api | completato | 0.0 | 1.2 | 8 | 68,800 | 0.2640 | 2 | 0 |
| reviewer-sicurezza | completato | 0.0 | 1.36 | 9 | 77,400 | 0.2970 | 3 | 0 |

Parallelismo: **verificato** — tutti partiti entro 0 ms; l'ultimo è partito prima che finisse il primo. Durata 1.4s contro 4.5s se fossero andati in fila.

## Rilievi

### 1. [CRITICAL] `src/main/java/com/lipari/bank/movement/MovementController.java:26` — accountId preso dalla richiesta senza verificare che sia dell'utente autenticato

> ⚠️ **Gravità discordante**: reviewer-sicurezza (SEC-1) → CRITICAL, reviewer-contratto-api (API-4) → HIGH. Il cancello conta CRITICAL.

Trovato da 2 reviewer, unito in un solo rilievo:

- **reviewer-sicurezza** — SEC-1, CRITICAL, riga 26, `proprietario-non-verificato`
  - Problema: accountId preso dalla richiesta senza verificare che sia dell'utente autenticato
  - Conseguenza: conseguenza
  - Correzione proposta (non applicata): correzione
- **reviewer-contratto-api** — API-4, HIGH, riga 26, `proprietario-non-verificato`
  - Problema: La lista restituisce i movimenti di qualunque accountId, anche di altri clienti
  - Conseguenza: conseguenza
  - Correzione proposta (non applicata): correzione

### 2. [CRITICAL] `src/main/java/com/lipari/bank/movement/MovementService.java:24` — Il trasferimento non ha una chiave idempotente

- **reviewer-movimenti** — MOV-2, CRITICAL, riga 24, `idempotenza-mancante`
  - Problema: Il trasferimento non ha una chiave idempotente
  - Conseguenza: conseguenza
  - Correzione proposta (non applicata): correzione

### 3. [CRITICAL] `src/main/java/com/lipari/bank/movement/MovementService.java:38` — Saldo letto, ricalcolato e salvato senza lock

- **reviewer-movimenti** — MOV-3, CRITICAL, riga 38, `saldo-senza-lock`
  - Problema: Saldo letto, ricalcolato e salvato senza lock
  - Conseguenza: conseguenza
  - Correzione proposta (non applicata): correzione
- Segnalato anche da **reviewer-compliance-importi** come fuori perimetro (riga 38): Aggiornamento del saldo senza protezione

### 4. [CRITICAL] `src/main/java/com/lipari/bank/security/JwtService.java:13` — Chiave di firma JWT scritta nel codice

- **reviewer-sicurezza** — SEC-3, CRITICAL, riga 13, `segreto-in-chiaro`
  - Problema: Chiave di firma JWT scritta nel codice
  - Conseguenza: conseguenza
  - Correzione proposta (non applicata): correzione

### 5. [CRITICAL] `src/main/resources/application.yml:7` — Password del database in chiaro

- **reviewer-sicurezza** — SEC-4, CRITICAL, riga 7, `segreto-in-chiaro`
  - Problema: Password del database in chiaro
  - Conseguenza: conseguenza
  - Correzione proposta (non applicata): correzione

### 6. [HIGH] `src/main/java/com/lipari/bank/movement/MovementService.java:24` — Nessun limite per operazione o giornaliero

- **reviewer-compliance-importi** — IMP-4, HIGH, riga 24, `limite-operativo-mancante`
  - Problema: Nessun limite per operazione o giornaliero
  - Conseguenza: conseguenza
  - Correzione proposta (non applicata): correzione

### 7. [HIGH] `src/main/java/com/lipari/bank/movement/MovementService.java:39` — Importo sommato fra conti senza controllo della valuta

- **reviewer-compliance-importi** — IMP-3, HIGH, riga 39, `valuta-non-verificata`
  - Problema: Importo sommato fra conti senza controllo della valuta
  - Conseguenza: conseguenza
  - Correzione proposta (non applicata): correzione
- Segnalato anche da **reviewer-movimenti** come fuori perimetro (riga 39): Valuta dei due conti non confrontata

### 8. [MEDIUM] `src/main/java/com/lipari/bank/movement/MovementController.java:21` — Il bonifico risponde 200 invece di 201

- **reviewer-contratto-api** — API-2, MEDIUM, riga 21, `status-code-errato`
  - Problema: Il bonifico risponde 200 invece di 201
  - Conseguenza: conseguenza
  - Correzione proposta (non applicata): correzione

## Fuori perimetro non coperti

Punti che un reviewer ha passato a un altro, senza un rilievo corrispondente del competente.

- `src/main/java/com/lipari/bank/movement/MovementService.java:29` — da **reviewer-movimenti** per **reviewer-sicurezza**: Nessuna verifica che fromAccountId sia dell'utente _(reviewer-sicurezza non ha un rilievo su quel punto)_

## Sezioni fallite

_Nessuna._
