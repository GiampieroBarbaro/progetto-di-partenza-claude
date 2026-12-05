---
name: formato-rilievi
description: >
  Formato unico d'uscita dei reviewer del LipariBank (reviewer-*). Serve ogni
  volta che un reviewer produce i rilievi di una review di codice, perché le
  uscite dei reviewer si leggano di seguito e si aggreghino da codice. Non serve
  per scrivere, correggere o spiegare codice.
---

# Formato dei rilievi — LipariBank

Ogni reviewer `reviewer-*` chiude la review con **un solo blocco ```json** e
niente altro: nessun saluto, nessun riepilogo, nessun complimento prima o dopo.
Il tono è quello di un collega pari: dice il problema e la conseguenza, senza
aggettivi.

## Schema

```json
{
  "reviewer": "reviewer-movimenti",
  "oggetto": "src/main/java/com/lipari/bank/esempio/EsempioService.java",
  "rilievi": [
    {
      "id": "MOV-3",
      "difetto": "saldo-senza-lock",
      "gravita": "HIGH",
      "file": "src/main/java/com/lipari/bank/esempio/EsempioService.java",
      "riga": 42,
      "problema": "Il saldo viene letto, ricalcolato e salvato senza lock.",
      "conseguenza": "Due addebiti concorrenti sullo stesso conto ne contabilizzano uno solo.",
      "correzione_proposta": "Aggiungere @Version su Account e gestire OptimisticLockException con un nuovo tentativo.",
      "applicata": false
    }
  ],
  "fuori_perimetro": [
    {
      "file": "src/main/java/com/lipari/bank/esempio/EsempioService.java",
      "riga": 57,
      "reviewer_competente": "reviewer-compliance-importi",
      "nota": "Arrotondamento della commissione senza RoundingMode esplicito."
    }
  ]
}
```

## Regole

1. **Campi obbligatori di ogni rilievo**: `id` (il codice del punto di checklist,
   es. `MOV-3`, `IMP-2`, `API-1`, `SEC-1`), `difetto`, `gravita`, `file`, `riga`,
   `problema`, `conseguenza`, `correzione_proposta`, `applicata`.
2. **`applicata` è sempre `false`.** La correzione si propone, non si applica:
   nessun reviewer modifica file.
3. **`riga`** è il numero di riga nel file così com'è ora. Se il problema è
   un'assenza (manca un controllo), indica la riga del metodo in cui dovrebbe stare.
4. **`gravita`**, una fra:
   - `CRITICAL` — perdita o creazione di denaro, violazione normativa, dato
     esposto a chi non deve vederlo;
   - `HIGH` — succede in condizioni normali di carico o di uso;
   - `MEDIUM` — succede in un caso limite plausibile;
   - `LOW` — rischio futuro, nessun effetto oggi.
5. **Al massimo 5 rilievi**, ordinati per gravità. I `LOW` compaiono solo se non
   ci sono rilievi più gravi. Meglio cinque rilievi letti che quaranta ignorati.
6. **Nessun rilievo inventato.** Se il codice è corretto, `rilievi` è `[]`. Un
   rilievo senza riga e senza conseguenza concreta non si scrive.
7. **`fuori_perimetro`** raccoglie, senza analizzarli, i punti che appartengono a
   un altro reviewer, con il suo nome in `reviewer_competente`: uno fra
   `reviewer-movimenti`, `reviewer-compliance-importi`, `reviewer-contratto-api`,
   `reviewer-sicurezza`. Se non è di nessuno dei quattro, scrivi `nessuno`.
   Massimo 3 voci. Se non ce ne sono, `[]`.
8. **`difetto`** nomina il difetto, non la tua lente, con uno slug in kebab-case:
   due reviewer che vedono lo stesso difetto devono scrivere lo stesso slug.
   Serve perché `file` e `riga` non bastano: per la regola 3 tutte le assenze
   di un metodo stanno sulla stessa riga. Usa uno di questi se calza, altrimenti
   creane uno nello stesso stile:
   `saldo-senza-lock`, `transazione-non-atomica`, `idempotenza-mancante`,
   `stato-conto-non-verificato`, `storico-modificabile`, `tracciabilita-mancante`,
   `importo-in-virgola-mobile`, `arrotondamento-implicito`, `valuta-non-verificata`,
   `limite-operativo-mancante`, `soglia-aml-errata`, `frazionamento-non-controllato`,
   `modifica-incompatibile`, `status-code-errato`, `errore-non-uniforme`,
   `entity-esposta`, `importo-serializzato-male`, `input-non-validato`,
   `proprietario-non-verificato`, `endpoint-non-protetto`, `token-debole`,
   `segreto-in-chiaro`, `dato-sensibile-nei-log`, `query-non-parametrizzata`.
9. Solo i campi dello schema, in quest'ordine. I valori sono testo in italiano;
   i nomi di codice restano come sono nel codice.
