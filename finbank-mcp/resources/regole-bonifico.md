# Regole del bonifico applicate dal backend LipariBank

> Fonte: il codice in esecuzione sul ramo `main`, cioè `MovementService.transfer`
> e `TransferRequest`. Non è un documento normativo: descrive cosa il sistema fa
> oggi. La policy antiriciclaggio è in `policy://aml/importi`.
> `simulate_transfer_what_if` applica queste regole, con questi codici.

## Regole che il backend applica (un bonifico che ne viola una viene rifiutato)

- **R1 Importo positivo.** L'importo deve essere almeno 0,01.
  `TransferRequest.amount`, `@DecimalMin("0.01")`. Altrimenti: HTTP 400.
- **R2 Conti diversi.** Origine e destinazione devono essere conti diversi.
  `MovementService.java:26`, "fromAccountId and toAccountId must differ".
- **R3 Conti esistenti.** Entrambi i conti devono esistere.
  `MovementService.java:30` e `:32`, "source account not found" / "target account not found".
- **R4 Fondi sufficienti.** Il saldo del conto di origine deve essere maggiore o uguale
  all'importo, confrontato con `compareTo`. `MovementService.java:35`, "insufficient funds".

## Effetti di un bonifico accettato

- **E1** Il saldo di origine diminuisce dell'importo, quello di destinazione aumenta
  dello stesso importo (`MovementService.java:38-39`), nella stessa transazione
  (`@Transactional`, riga 23).
- **E2** Vengono registrati due movimenti: `TRANSFER_OUT` sul conto di origine e
  `TRANSFER_IN` su quello di destinazione, ciascuno con la controparte
  (`MovementService.java:45` e `:54`).

## Controlli che il backend NON fa oggi (la simulazione li segnala come avvisi)

- **N1 Stato del conto.** Un conto non `ACTIVE` (bloccato, chiuso) non viene rifiutato.
- **N2 Valuta.** Due conti in valute diverse non vengono rifiutati e l'importo non viene convertito.
- **N3 Limiti operativi.** Nessun limite per operazione o giornaliero.
- **N4 Soglie AML.** Il backend non registra né segnala i movimenti sopra soglia:
  vedi `policy://aml/importi`, punto 1.
- **N5 Idempotenza.** Una richiesta ripetuta produce un secondo bonifico.
