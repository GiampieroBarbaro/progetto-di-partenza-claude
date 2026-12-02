```json
{
  "reviewer": "reviewer-compliance-importi",
  "oggetto": "src/main/java/com/lipari/bank/movement/MovementService.java (feature/commissione-bonifico, commit 1e2b69d)",
  "rilievi": [
    {
      "id": "IMP-2",
      "gravita": "CRITICAL",
      "file": "src/main/java/com/lipari/bank/movement/MovementService.java",
      "riga": 38,
      "problema": "Introdotto dalla PR: la commissione non ha scala né RoundingMode. `fee` e `total` possono avere più di 2 decimali e vengono sottratti dal saldo, che è DECIMAL(19,2). L'arrotondamento resta implicito, fatto dal database sul saldo residuo. Inoltre `TransferRequest.amount` non ha `@Digits`, quindi entrano anche importi con più di 2 decimali.",
      "conseguenza": "La commissione addebitata non coincide con lo 0,1% arrotondato secondo una regola decisa dalla banca. Con un bonifico di 5,00 su un saldo di 1000,00 il residuo calcolato è 994,995: con arrotondamento half-up viene salvato 995,00 e la commissione va persa. `TransferResponse` restituisce inoltre il saldo non arrotondato, diverso da quello salvato.",
      "correzione_proposta": "Calcolare la commissione in un solo punto con `req.getAmount().multiply(FEE_RATE).setScale(2, RoundingMode.HALF_EVEN)`, usando il modo di arrotondamento ed eventuale commissione minima confermati da Compliance o Prodotto. Calcolare `total` dal valore già arrotondato. Aggiungere `@Digits(integer = 17, fraction = 2)` su `TransferRequest.amount`.",
      "applicata": false
    },
    {
      "id": "IMP-5",
      "gravita": "CRITICAL",
      "file": "src/main/java/com/lipari/bank/movement/MovementService.java",
      "riga": 28,
      "problema": "Preesistente, non introdotto dalla PR: `transfer` non applica la registrazione AML sopra 5.000 EUR, la segnalazione sopra 10.000 EUR né l'alert PEP sopra 1.000 EUR. Il movimento non registra `ipAddress`, il flag `isPep` non compare nel codice sorgente e il movimento non viene passato a un servizio di monitoraggio, quindi manca anche il controllo sul cumulato (IMP-6).",
      "conseguenza": "I bonifici sopra soglia, quelli di clienti PEP e le operazioni frazionate vengono eseguiti senza registrazione, segnalazione o alert: violazione normativa.",
      "correzione_proposta": "Prima del completamento, confrontare con `compareTo(...) > 0` l'importo convertito in EUR con le soglie 5.000, 10.000 e, per i PEP, 1.000. Leggere `isPep` dal dato cliente al momento dell'operazione. Registrare `ipAddress` ed `executedAt` del server e passare il movimento al servizio di monitoraggio, che valuta anche il cumulato nella finestra di policy. Compliance deve confermare soglie, finestra e se la commissione concorre all'importo.",
      "applicata": false
    },
    {
      "id": "IMP-4",
      "gravita": "HIGH",
      "file": "src/main/java/com/lipari/bank/movement/MovementService.java",
      "riga": 28,
      "problema": "Preesistente: non ci sono limiti per operazione né giornalieri. L'unico controllo è la capienza del saldo contro `total`.",
      "conseguenza": "Un solo bonifico, o una serie nello stesso giorno, può trasferire l'intero saldo senza alcun tetto operativo.",
      "correzione_proposta": "Dentro la transazione di `transfer`, prima di modificare i saldi, verificare il limite per operazione e il cumulato giornaliero in uscita del cliente. I valori devono venire dalla policy, che deve anche stabilire se la commissione rientra nel limite.",
      "applicata": false
    },
    {
      "id": "IMP-1",
      "gravita": "MEDIUM",
      "file": "src/main/java/com/lipari/bank/movement/MovementService.java",
      "riga": 38,
      "problema": "Introdotto dalla PR: `FEE_RATE` è un `double` (riga 21) e la commissione si calcola con `req.getAmount().doubleValue() * FEE_RATE`. `BigDecimal.valueOf` applicato al risultato non recupera la precisione persa.",
      "conseguenza": "Il risultato può portare residui binari o perdere cifre sugli importi grandi. Nei casi vicini al mezzo centesimo l'arrotondamento può cadere dal lato sbagliato.",
      "correzione_proposta": "Dichiarare `private static final BigDecimal FEE_RATE = new BigDecimal(\"0.001\");` e usare `req.getAmount().multiply(FEE_RATE)`, seguito dall'arrotondamento indicato in IMP-2.",
      "applicata": false
    },
    {
      "id": "IMP-3",
      "gravita": "MEDIUM",
      "file": "src/main/java/com/lipari/bank/movement/MovementService.java",
      "riga": 46,
      "problema": "Preesistente: `Account` ha il campo `currency`, ma `transfer` non confronta le valute dei due conti. `TransferRequest` e `Movement` non portano la valuta. La PR addebita anche la commissione senza indicarne la valuta.",
      "conseguenza": "Con conti in valute diverse, la stessa cifra viene addebitata in una valuta e accreditata nell'altra, creando o distruggendo valore.",
      "correzione_proposta": "Rifiutare il bonifico se `from.getCurrency()` e `to.getCurrency()` differiscono, finché non esiste una conversione esplicita e tracciata. Aggiungere la valuta a richiesta e movimento.",
      "applicata": false
    }
  ],
  "fuori_perimetro": [
    {
      "file": "src/main/java/com/lipari/bank/movement/MovementService.java",
      "riga": 45,
      "reviewer_competente": "reviewer-movimenti",
      "nota": "Il saldo di origine scende di `total`, ma `TRANSFER_OUT` registra solo `amount`: la commissione non ha un movimento né un conto di contropartita."
    },
    {
      "file": "src/main/java/com/lipari/bank/movement/MovementService.java",
      "riga": 33,
      "reviewer_competente": "reviewer-movimenti",
      "nota": "Lettura e aggiornamento dei saldi senza lock o versione visibili."
    }
  ]
}
```
