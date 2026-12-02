---
name: policy-aml-importi
description: >
  Policy antiriciclaggio (AML) del LipariBank applicata agli importi: soglie di
  registrazione e segnalazione, screening PEP, campi AML obbligatori sul
  movimento, frazionamento. La carica reviewer-compliance-importi quando un
  cambiamento tocca un importo soggetto a soglia. Non serve per scrivere o
  correggere codice, né per review che non toccano importi.
allowed-tools: Read, Grep, Glob
---

# Policy AML sugli importi — LipariBank

> Valori di riferimento forniti dal collega senior. La fonte di verità è la
> policy della funzione Compliance: se un valore qui differisce da quella,
> vale quella, e il rilievo va segnalato come da verificare.

Si verificano solo sul codice che tratta un importo. Ogni punto dice cosa deve
esserci nel codice, non cosa succede a runtime.

1. **Soglie operative.** Un movimento di importo superiore a 10.000 EUR genera una
   segnalazione; superiore a 5.000 EUR viene registrato nel registro AML. Il
   confronto avviene sull'importo in EUR dopo la conversione, con `compareTo`.
2. **Screening PEP.** Se il cliente ha `isPep = true`, un movimento superiore a
   1.000 EUR genera un alert. Il flag si legge dal dato del cliente al momento
   dell'operazione, non da una copia in cache.
3. **Campi AML del movimento.** Oltre ai campi di tracciabilità (di competenza
   del reviewer-movimenti), il movimento soggetto a soglia registra `ipAddress`
   ed `executedAt` (istante del server, non del client).
4. **Frazionamento.** Le soglie dei punti 1 e 2 si verificano anche sul cumulato
   del cliente nella finestra prevista dalla policy: un controllo che guarda solo
   la singola operazione è un rilievo. Il codice deve passare il movimento al
   servizio di monitoraggio delle operazioni sospette; i pattern (giri circolari,
   conti dormienti, incoerenza geografica) li valuta quel servizio, non la review.

Fuori da questa skill: lo screening watchlist alla creazione del cliente
(anagrafica, non importi) e la sicurezza applicativa (password, JWT).
