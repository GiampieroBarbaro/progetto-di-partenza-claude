```json
{
  "reviewer": "reviewer-contratto-api",
  "oggetto": "src/main/java/com/lipari/bank/movement/MovementController.java",
  "rilievi": [
    {
      "id": "API-4",
      "gravita": "CRITICAL",
      "file": "src/main/java/com/lipari/bank/movement/MovementController.java",
      "riga": 26,
      "problema": "GET /api/movements accetta un accountId qualsiasi senza verificare che il conto appartenga all'utente autenticato. SecurityConfig richiede solo l'autenticazione.",
      "conseguenza": "Un cliente autenticato, cambiando accountId, legge importi, causali e controparti dei movimenti di altri clienti.",
      "correzione_proposta": "Ricavare il customer dall'utente autenticato e verificare che account.customerId coincida prima di leggere i movimenti. Per un conto altrui o inesistente restituire la stessa risposta 404 in ProblemDetail.",
      "applicata": false
    },
    {
      "id": "API-4",
      "gravita": "CRITICAL",
      "file": "src/main/java/com/lipari/bank/movement/MovementController.java",
      "riga": 20,
      "problema": "La risposta di POST /api/movements/transfer (TransferResponse) include toBalance, il saldo del conto di destinazione, che può appartenere a un altro cliente.",
      "conseguenza": "Chi dispone un bonifico, anche di 0.01, viene a sapere il saldo del beneficiario.",
      "correzione_proposta": "Non esporre più il saldo di destinazione quando il conto non è dell'ordinante. La rimozione di toBalance rompe il contratto (API-1): pubblicare la nuova risposta senza il campo sotto /v2 e dismettere in tempi brevi la versione attuale, valorizzando intanto toBalance a null per i conti altrui dopo aver avvisato i client.",
      "applicata": false
    },
    {
      "id": "API-4",
      "gravita": "HIGH",
      "file": "src/main/java/com/lipari/bank/movement/MovementController.java",
      "riga": 26,
      "problema": "listByAccount restituisce direttamente l'entity JPA Movement, compresi id e counterpartyAccountId interni. Gli importi escono come numeri JSON senza valuta.",
      "conseguenza": "Il client riceve identificativi interni di conti altrui e deve presumere la valuta. Una rinomina o un campo aggiunto nell'entity cambia il contratto senza che nessuno lo decida, e rompe le integrazioni che leggono quei campi.",
      "correzione_proposta": "Introdurre un MovementResponse esplicito con importo a scala fissa, currency ed executedAt in ISO-8601 UTC. Dato che togliere o cambiare i campi attuali rompe i client, esporre il nuovo DTO sotto /v2.",
      "applicata": false
    },
    {
      "id": "API-3",
      "gravita": "HIGH",
      "file": "src/main/java/com/lipari/bank/movement/MovementController.java",
      "riga": 20,
      "problema": "Gli errori non sono ProblemDetail e non hanno un codice stabile. In GlobalExceptionHandler il gestore di RuntimeException trasforma in 500 un JSON malformato, un accountId non numerico o una description oltre i 255 caratteri (TransferRequest non ha @Size). Gli errori di @Valid non hanno un gestore e passano dalla pagina /error, che è protetta: probabile risposta 401/403 invece di 400 (non verificato a runtime).",
      "conseguenza": "Il client non distingue un proprio input errato da un guasto nostro: ritenta richieste che non possono riuscire, oppure rifà il login per un campo mancante. Per distinguere i casi deve interpretare il testo di message.",
      "correzione_proposta": "Usare ProblemDetail con una proprietà code stabile. Gestire con 400 MethodArgumentNotValidException, HttpMessageNotReadableException, MethodArgumentTypeMismatchException e MissingServletRequestParameterException. Aggiungere @Size(max = 255) su description e @Digits(integer = 17, fraction = 2) su amount.",
      "applicata": false
    },
    {
      "id": "API-2",
      "gravita": "HIGH",
      "file": "src/main/java/com/lipari/bank/movement/MovementController.java",
      "riga": 20,
      "problema": "POST /transfer non ha una chiave di idempotenza né un 409 per la richiesta duplicata. La creazione risponde 200 invece di 201.",
      "conseguenza": "Un client che ritenta dopo un timeout esegue un secondo bonifico e non ha modo di sapere se il primo è andato a buon fine.",
      "correzione_proposta": "Accettare un header Idempotency-Key, facoltativo in /api per non rompere i client e obbligatorio in /v2. Restituire l'esito originale per la stessa chiave e 409 se la chiave è riusata con un body diverso o la richiesta è ancora in corso. Passare a 201 solo in /v2, perché i client possono controllare il 200.",
      "applicata": false
    }
  ],
  "fuori_perimetro": [
    {
      "file": "src/main/java/com/lipari/bank/movement/MovementService.java",
      "riga": 29,
      "reviewer_competente": "reviewer-movimenti",
      "nota": "Non si verifica che fromAccountId appartenga all'utente autenticato: si possono addebitare conti di altri clienti. Da trattare con priorità critica."
    },
    {
      "file": "src/main/java/com/lipari/bank/movement/MovementService.java",
      "riga": 34,
      "reviewer_competente": "reviewer-movimenti",
      "nota": "Controllo e aggiornamento del saldo senza lock visibile in Account."
    },
    {
      "file": "src/main/java/com/lipari/bank/movement/MovementService.java",
      "riga": 39,
      "reviewer_competente": "reviewer-compliance-importi",
      "nota": "Trasferimento senza controllo della valuta dei due conti e con importi a più di due decimali ammessi."
    }
  ]
}
```
