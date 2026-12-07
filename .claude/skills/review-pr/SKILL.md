---
name: review-pr
description: >
  Lancia la Code Review Suite del LipariBank (i quattro reviewer in parallelo,
  con tetti e costo) su una PR o su un percorso, e riassume il report.
  Si invoca a mano: /review-pr <range git o percorso>, per esempio
  /review-pr main...feature/commissione-bonifico. Non partire da sola: una run
  costa token e denaro, la decide l'utente.
allowed-tools: Bash(python code_review_suite.py:*), Bash(python3 code_review_suite.py:*), Read
---

# /review-pr

Argomento: `$ARGUMENTS` — un range git (contiene `...` o `..`) oppure un file o una cartella.

1. Se l'argomento è un range git, lancia dalla radice del repository:
   `python code_review_suite.py --diff $ARGUMENTS`
   altrimenti: `python code_review_suite.py $ARGUMENTS`
   (su macOS e Linux può servire `python3`). Non cambiare i tetti di default:
   se l'utente li vuole diversi, te lo dice.
2. L'ultima riga del log indica il report: leggi il file `.md` in `reviews/`.
3. Rispondi in non più di dieci righe:
   - esito del cancello (PASS, FAIL, INCOMPLETO, ERRORE) e exit code;
   - riepilogo per gravità, rilievi grezzi → unici, discordanti;
   - durata, token, spesa;
   - i rilievi CRITICAL e HIGH, uno per riga, con file:riga;
   - le sezioni fallite e i fuori perimetro non coperti, se ci sono;
   - il percorso del report.
4. Non correggere niente e non rilanciare la suite per conto tuo: se la run è
   INCOMPLETO o ERRORE, riporta il motivo e lascia decidere l'utente.
