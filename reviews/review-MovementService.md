```json
{
  "reviewer": "reviewer-movimenti",
  "oggetto": "src/main/java/com/lipari/bank/movement/MovementService.java",
  "rilievi": [
    {
      "id": "MOV-3",
      "gravita": "CRITICAL",
      "file": "src/main/java/com/lipari/bank/movement/MovementService.java",
      "riga": 38,
      "problema": "I saldi sono letti con findById (righe 29-32), ricalcolati in memoria e salvati senza protezione: Account non ha @Version, AccountRepository non ha lock né update condizionato. @Transactional da solo non impedisce l'aggiornamento perso, salvo un livello di isolamento più restrittivo, che qui non è dichiarato sul metodo.",
      "conseguenza": "Con saldo 1000, due bonifici concorrenti da 800 superano entrambi il controllo di riga 34 e salvano entrambi saldo 200: escono 1600, ne viene addebitato 800 e i movimenti non quadrano con il saldo. Lo stesso vale per due accrediti concorrenti sullo stesso conto di destinazione, dove uno va perso.",
      "correzione_proposta": "Leggere i due conti con un metodo del repository annotato @Lock(PESSIMISTIC_WRITE), acquisendo i lock in ordine di id crescente per evitare deadlock fra A->B e B->A, e fare il controllo fondi dopo il lock. In alternativa aggiungere @Version ad Account, con la relativa colonna via Liquibase, e ritentare l'intera transazione in caso di conflitto.",
      "applicata": false
    },
    {
      "id": "MOV-2",
      "gravita": "CRITICAL",
      "file": "src/main/java/com/lipari/bank/movement/MovementService.java",
      "riga": 24,
      "problema": "Il trasferimento non ha una chiave idempotente: TransferRequest non la porta e né Movement né lo schema hanno un vincolo di unicità che riconosca la richiesta ripetuta.",
      "conseguenza": "Se il client va in timeout dopo il commit e ritenta, o l'utente invia due volte, il conto di origine viene addebitato due volte e nello storico compaiono due coppie di movimenti indistinguibili da due bonifici voluti.",
      "correzione_proposta": "Ricevere una idempotencyKey con la richiesta e persisterla nella stessa transazione, con vincolo di unicità (per esempio in una tabella dei trasferimenti, per utente e chiave). Se la chiave esiste già, restituire l'esito originale senza toccare i saldi.",
      "applicata": false
    },
    {
      "id": "MOV-4",
      "gravita": "HIGH",
      "file": "src/main/java/com/lipari/bank/movement/MovementService.java",
      "riga": 34,
      "problema": "Prima della scrittura si controllano solo la diversità dei conti e la capienza: lo status di from e to non viene mai letto.",
      "conseguenza": "Un conto chiuso o bloccato può essere addebitato o accreditato, e il saldo di un conto che doveva restare fermo cambia.",
      "correzione_proposta": "Dopo la lettura con lock, rifiutare il trasferimento se from.getStatus() o to.getStatus() è diverso da \"ACTIVE\", prima di modificare i saldi.",
      "applicata": false
    },
    {
      "id": "MOV-6",
      "gravita": "HIGH",
      "file": "src/main/java/com/lipari/bank/movement/MovementService.java",
      "riga": 43,
      "problema": "I due movimenti (righe 43-59) non registrano correlationId né userId, e i campi mancano anche in Movement e nella tabella movement. Il correlationId è disponibile in MDC tramite CorrelationIdFilter ma non viene persistito.",
      "conseguenza": "Dallo storico non si risale a chi ha disposto il trasferimento né a quale richiesta lo ha generato, e le righe TRANSFER_OUT e TRANSFER_IN non sono collegate in modo univoco: in caso di contestazione o di doppio addebito non si ricostruisce l'accaduto.",
      "correzione_proposta": "Aggiungere le colonne correlationId e userId a movement e a Movement, e valorizzarle su entrambe le righe con il correlationId della richiesta e l'identità autenticata. Poiché il correlationId può arrivare dall'header del client e ripetersi, aggiungere anche un identificativo del trasferimento generato dal server e comune alle due righe.",
      "applicata": false
    }
  ],
  "fuori_perimetro": [
    {
      "file": "src/main/java/com/lipari/bank/movement/MovementService.java",
      "riga": 29,
      "reviewer_competente": "nessuno dei tre reviewer (sicurezza, da assegnare)",
      "nota": "Non si vede alcuna verifica che fromAccountId appartenga all'utente autenticato, né qui né in MovementController. Da controllare con priorità."
    },
    {
      "file": "src/main/java/com/lipari/bank/movement/MovementService.java",
      "riga": 39,
      "reviewer_competente": "reviewer-compliance-importi",
      "nota": "Valuta dei due conti non confrontata, scala dell'importo non vincolata, nessun limite operativo o controllo AML nel metodo."
    },
    {
      "file": "src/main/java/com/lipari/bank/movement/MovementController.java",
      "riga": 26,
      "reviewer_competente": "reviewer-contratto-api",
      "nota": "listByAccount restituisce direttamente l'entity Movement per un accountId arbitrario."
    }
  ]
}
```
