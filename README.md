# Monitor prezzi della spesa — guida per chi parte da zero

## Cosa fa

Ogni mattina, da solo e **anche con il computer spento**:

1. legge dal tuo **foglio Google** l'elenco dei prodotti (es. Coca-Cola, Nutella, carta
   igienica Regina) e dei supermercati (es. Esselunga, Carrefour, Il Gigante);
2. **cerca da solo** su internet il volantino più aggiornato di ogni supermercato e lo legge
   con l'**OCR**, la tecnica che riconosce le scritte nelle immagini;
3. cerca gli stessi prodotti anche sul **sito della spesa online** del supermercato,
   quando esiste;
4. riempie nel foglio una **tabella**: in alto i supermercati, a sinistra i prodotti, in ogni
   casella il prezzo **al chilo, al litro, al rotolo o al pezzo**:
   - 🟩 **verde** = prezzo preso dal **volantino**
   - 🟧 **arancione** = prezzo preso dal **sito** del supermercato
   - **—** = non trovato
   - **?** dopo il prezzo = lettura incerta, da controllare.

Dal telefono, con l'app **Fogli Google**, aggiungi o togli prodotti e supermercati e guardi i prezzi.

### Come funziona, in breve

```
 TELEFONO                          INTERNET (gratis, sempre acceso)
 ┌─────────────────────┐           ┌────────────────────────────────────┐
 │ Foglio Google        │ ──legge──▶│ GitHub: ogni mattina fa partire il │
 │  • Prodotti          │           │ programma, che:                    │
 │  • Supermercati      │           │  • trova e legge i volantini (OCR) │
 │  • Prezzi  ◀─────────┼──scrive───│  • guarda i siti della spesa       │
 └─────────────────────┘           └────────────────────────────────────┘
```

- **Foglio Google**: il "quaderno" dove scrivi cosa cercare e dove leggi i prezzi.
- **GitHub**: un servizio gratuito dove il programma resta salvato e viene avviato
  automaticamente ogni giorno su un computer di GitHub, non sul tuo.
- **Account di servizio Google**: un "utente robot" che dai il permesso di scrivere nel tuo
  foglio. Serve perché il programma, che gira su GitHub, possa entrare nel foglio.

## Cosa ti serve

- Un **account Google**, cioè un indirizzo Gmail: probabilmente ce l'hai già.
- Un **account GitHub**: lo creiamo al Passo 6, è gratis.
- Il **computer**, solo **oggi**, per circa **45 minuti** di configurazione dal browser
  (Chrome o Edge). Dopo basta il telefono.

> **Python, Tesseract e Poppler che hai installato prima non servono più**: il programma gira
> su GitHub, che ha già tutto. Puoi lasciarli o disinstallarli, non cambia niente.

---

# PARTE 1 — Il foglio Google

## Passo 1 — Crea il foglio

1. Sul computer apri **https://sheets.google.com** ed entra con il tuo account Google.
2. Clicca **Foglio di lavoro vuoto** (il riquadro con il **+** colorato).
3. In alto a sinistra clicca su **"Foglio di lavoro senza titolo"** e scrivi `Prezzi spesa`.
4. Guarda l'**indirizzo** della pagina nella barra in alto. È fatto così:
   `https://docs.google.com/spreadsheets/d/`**`1AbCdEf...lunga-sequenza...XyZ`**`/edit#gid=0`
   La parte tra **`/d/`** e **`/edit`** è il **codice del foglio**. Copiala (selezionala con il
   mouse e premi **Ctrl + C**) e incollala in un file del Blocco note: ti servirà al Passo 9.

Non devi scrivere niente nel foglio: le schede **Prodotti**, **Supermercati**, **Prezzi** e
**Dettagli** le crea il programma la prima volta che parte, con qualche esempio già dentro.

---

# PARTE 2 — Il "robot" che può scrivere nel foglio

Questa è la parte più lunga, ma si fa una volta sola. Usiamo **Google Cloud**, il pannello di
Google per i programmatori. Per quello che facciamo noi è **gratis** e non chiede la carta di credito.

## Passo 2 — Crea un progetto

1. Apri **https://console.cloud.google.com** con lo stesso account Google.
2. La prima volta accetta i **Termini di servizio** (spunta e **Accetta e continua**).
3. In alto a sinistra, accanto al logo "Google Cloud", c'è un pulsante con scritto
   **"Seleziona un progetto"**: cliccalo → **Nuovo progetto**.
4. **Nome progetto:** `prezzi-spesa` → **Crea**.
5. Aspetta qualche secondo, poi clicca **Seleziona progetto** nella notifica, oppure sceglilo
   dal pulsante in alto. Controlla che in alto ci sia scritto **prezzi-spesa**.

## Passo 3 — Accendi le API di Fogli e Drive

Le "API" sono le porte da cui un programma può entrare nei servizi Google.

1. Nella barra di ricerca in alto nella pagina scrivi `Google Sheets API` e clicca il risultato
   con lo stesso nome.
2. Clicca il pulsante blu **Abilita**.
3. Torna alla barra di ricerca, scrivi `Google Drive API`, clicca il risultato → **Abilita**.

## Passo 4 — Crea il robot e scarica la sua chiave

1. Nella barra di ricerca scrivi `Account di servizio` e clicca **Account di servizio
   (IAM e amministrazione)**.
2. Clicca **+ Crea account di servizio** in alto.
3. **Nome account di servizio:** `robot-prezzi` → **Crea e continua**.
4. Le schermate "Autorizzazioni" e "Accesso entità" sono facoltative: clicca **Continua** e
   poi **Fine**, senza scegliere niente.
5. Nell'elenco compare una riga con un indirizzo tipo
   **`robot-prezzi@prezzi-spesa-123456.iam.gserviceaccount.com`**. **Copia questo indirizzo**
   nel Blocco note: è l'"email" del robot e ti serve al Passo 5.
6. Clicca proprio su quell'indirizzo → in alto apri la scheda **Chiavi** →
   **Aggiungi chiave** → **Crea nuova chiave** → scegli **JSON** → **Crea**.
7. Il browser scarica un file che finisce con **`.json`**, di solito nella cartella **Download**.
   Questa è la **chiave del robot**: chi la possiede può scrivere nel tuo foglio. **Non mandarla
   a nessuno e non pubblicarla.**

## Passo 5 — Fai entrare il robot nel foglio

1. Torna al foglio **Prezzi spesa** e clicca il pulsante **Condividi** in alto a destra.
2. Nella casella "Aggiungi persone…" incolla l'**email del robot** del Passo 4.
3. A destra controlla che il ruolo sia **Editor**.
4. **Togli la spunta** da "Invia notifica" (il robot non legge la posta) e clicca **Condividi**.
   Se Google chiede conferma perché l'indirizzo è "esterno", conferma.

---

# PARTE 3 — Mettere il programma su GitHub

## Passo 6 — Crea l'account GitHub

1. Apri **https://github.com** → **Sign up**.
2. Inserisci email e password, scegli un nome utente e segui le istruzioni, compreso il codice
   che ti arriva per email.
3. Se GitHub propone piani a pagamento, scegli quello **Free**.

## Passo 7 — Crea lo spazio per il programma (si chiama "repository")

1. Una volta dentro, clicca il **+** in alto a destra → **New repository**.
2. **Repository name:** `spesa-monitor`
3. Scegli **Public**. Spiegazione: con "Public" GitHub fa girare il programma **gratis senza
   limiti**. Chiunque potrebbe vedere il codice, ma **non** il tuo foglio né la chiave del robot,
   che restano segreti (Passo 9). Va bene anche **Private**, ma in quel caso GitHub dà un numero
   limitato di minuti gratuiti al mese.
4. Metti la spunta su **Add a README file**.
5. Clicca **Create repository**.

## Passo 8 — Carica i file del programma

1. Sul computer trova **`spesa-monitor.zip`** (cartella **Download**) → clic destro →
   **Estrai tutto…** → **Estrai**. Si apre una cartella **spesa-monitor**.
2. Entra nella cartella finché vedi i file: `main.py`, `config.py`… e una cartella chiamata
   **`.github`**.
3. Nella pagina GitHub del repository clicca **Add file** → **Upload files**.
4. Nella cartella sul computer seleziona **tutto** (**Ctrl + A**), compresa la cartella
   `.github`, e **trascinalo** nel riquadro della pagina GitHub.
5. Aspetta che l'elenco dei file si riempia, poi clicca il pulsante verde **Commit changes**
   in basso.
6. **Controllo:** nella pagina del repository devono comparire la cartella **`.github`**, la
   cartella **`tests`** e i file `.py`. Se la cartella `.github` manca, guarda "Problemi frequenti".

## Passo 9 — Dai al programma i due "segreti"

Qui diamo a GitHub la chiave del robot e il codice del foglio, in una cassaforte che nessuno
può leggere, neanche tu dopo averli salvati.

1. Nella pagina del repository clicca **Settings** (l'ingranaggio in alto a destra, sulla riga
   delle schede).
2. Nel menu a sinistra: **Secrets and variables** → **Actions**.
3. Clicca **New repository secret**.
   - **Name:** `GOOGLE_CREDENTIALS`
   - **Secret:** apri il file `.json` del Passo 4 con il **Blocco note** (clic destro →
     **Apri con** → **Blocco note**), premi **Ctrl + A** e **Ctrl + C**, poi incolla qui con
     **Ctrl + V**. Deve iniziare con `{` e finire con `}`.
   - **Add secret**.
4. Di nuovo **New repository secret**:
   - **Name:** `SHEET_ID`
   - **Secret:** il **codice del foglio** del Passo 1.
   - **Add secret**.

I nomi devono essere scritti **esattamente così**, in maiuscolo e con il trattino basso.

## Passo 10 — Primo avvio

1. Nella pagina del repository clicca la scheda **Actions**.
2. A sinistra clicca **Aggiorna prezzi**.
3. A destra c'è un riquadro con il pulsante **Run workflow**: cliccalo e poi clicca il pulsante
   verde **Run workflow** che compare.
4. Dopo qualche secondo compare una riga con un cerchio giallo che gira: il programma è al lavoro.
   **La prima volta può metterci 15–40 minuti**, perché legge tutti i volantini. Le volte dopo è
   più veloce, perché si ricorda le pagine già lette.
5. Alla fine:
   - ✅ **spunta verde**: apri il foglio Google. Troverai le schede nuove e la tabella **Prezzi**
     riempita con gli esempi (Coca-Cola, Nutella, carta igienica Regina su Esselunga, Carrefour,
     Il Gigante);
   - ❌ **X rossa**: guarda "Problemi frequenti".

Da adesso il programma parte **da solo ogni mattina verso le 5:30**. Puoi spegnere il computer.

---

# PARTE 4 — Usarlo dal telefono

## Passo 11 — Installa Fogli Google

Installa **Fogli Google** dal Play Store (Android) o dall'App Store (iPhone) ed entra con lo stesso
account Google. Apri **Prezzi spesa**. In basso trovi le schede: **Prodotti**, **Supermercati**,
**Prezzi**, **Dettagli**. La scheda **Foglio1** che c'era all'inizio puoi ignorarla o eliminarla.

## Passo 12 — Aggiungi o togli prodotti

Scheda **Prodotti**: una riga per prodotto.

| Colonna | Cosa scrivere | Esempio |
|---|---|---|
| **A — Prodotto** | il nome, come lo diresti tu (obbligatorio) | `Carta igienica Regina` |
| **B — Altri nomi** | altri modi in cui compare, separati da `;` | `Regina di Cuori; Regina Rotoloni` |
| **C — Escludi parole** | parole che indicano un prodotto che **non** vuoi, separate da `;` | per la Nutella: `biscuits; b-ready` |
| **D — Confronta per** | `kg`, `litro`, `rotolo` oppure `pezzo` | `rotolo` |

- La colonna **A** è l'unica obbligatoria. Il programma riconosce il prodotto anche se le parole
  sono in un altro ordine o se l'OCR sbaglia qualche lettera.
- La colonna **C** serve a evitare confusioni: per esempio, con `zero; light; lattina` sulla
  Coca-Cola ti mostra solo la Coca-Cola normale in bottiglia.
- Se la colonna **D** è vuota, il programma prova a capirlo da solo (la carta igienica va a
  rotolo, le bibite a litro, i pannolini a pezzo…).
- Per **togliere** un prodotto: tieni premuto sul numero della riga a sinistra → **Elimina riga**.

## Passo 13 — Aggiungi o togli supermercati

Scheda **Supermercati**: una riga per catena. Basta la colonna **A** con il nome, per esempio
`Esselunga`, `Carrefour`, `Il Gigante`, `Tigros`, `Iper`, `Lidl`. Il programma cerca da solo il
volantino più aggiornato per la zona di Vimercate.

Le colonne **B** (pagina del volantino) e **C** (sito della spesa online) servono **solo** se
per un supermercato la tabella resta sempre vuota: vedi "Problemi frequenti".

## Leggere la tabella

Scheda **Prezzi**. Le modifiche che fai a prodotti e supermercati compaiono **dal giorno
dopo**, oppure subito se fai ripartire il programma a mano: dal telefono apri
**github.com** nel browser → il tuo repository → **Actions** → **Aggiorna prezzi** →
**Run workflow**.

Per sapere **da dove arriva** un prezzo (nome esatto del prodotto trovato, formato, prezzo
della confezione, scadenza dell'offerta), guarda la scheda **Dettagli**.

---

# Problemi frequenti

**Come leggo cosa è andato storto quando c'è la X rossa?**
**Actions** → clicca sulla riga con la X rossa → clicca **aggiorna** → si apre l'elenco dei
passaggi; quello con la X rossa contiene il messaggio di errore. Puoi mandarmi una foto di
quella schermata.

**Nell'errore c'è "SpreadsheetNotFound", "PERMISSION_DENIED" o "403"**
Il robot non può entrare nel foglio. Rifai il **Passo 5** (condividi con l'email del robot come
**Editor**) e controlla che il segreto `SHEET_ID` contenga solo il codice del foglio, senza
`https://` e senza `/edit`.

**Nell'errore c'è "API has not been used" oppure "is disabled"**
Rifai il **Passo 3**, controllando che in alto in Google Cloud sia selezionato il progetto
**prezzi-spesa**.

**Nell'errore c'è "JSONDecodeError" o "KeyError: 'GOOGLE_CREDENTIALS'"**
Il segreto `GOOGLE_CREDENTIALS` è mancante o incompleto. Rifai il **Passo 9**: si può
sostituire cliccando la matita accanto al segreto.

**Nella scheda Actions non compare "Aggiorna prezzi"**
Non è stata caricata la cartella `.github`. In GitHub clicca **Add file** → **Create new file**,
come nome scrivi `.github/workflows/aggiorna-prezzi.yml`: gli `/` creano le cartelle da soli.
Nel riquadro grande incolla il contenuto del file con lo stesso nome che trovi nella cartella
estratta (aprilo con il Blocco note) → **Commit changes**.

**Per un supermercato la colonna è sempre "—"**
Il programma non è riuscito a trovare il volantino o a usare il sito. Puoi aiutarlo:
- **colonna B** della scheda Supermercati: incolla l'indirizzo della pagina dove si vedono i
  volantini di quella catena, per esempio la pagina della catena su PromoQui o sul sito ufficiale;
- **colonna C**: l'indirizzo del sito della spesa online di quella catena.
Alcuni siti bloccano i programmi automatici: per quelli la casella può restare vuota.

**Un prezzo è strano o ha il "?"**
Guarda la scheda **Dettagli** per vedere che testo ha letto. Puoi anche vedere i **ritagli** del
volantino: **Actions** → apri l'ultimo avvio → in fondo alla pagina, sotto **Artifacts**,
scarica **volantini-e-ritagli**. Se ha preso il prodotto sbagliato, aggiungi la parola giusta
nella colonna **C — Escludi parole**.

**Ho ricevuto un'email da GitHub dopo 60 giorni**
Se nel repository non cambia niente per 60 giorni, GitHub mette in pausa gli avvii automatici e
ti avvisa per email. Basta aprire **Actions** e cliccare **Enable workflow**.

---

# Da sapere

- **Non è infallibile.** L'OCR può sbagliare e i siti cambiano spesso aspetto. Prima di una spesa
  importante controlla il volantino o il sito.
- Il prezzo del **sito della spesa online** può essere un po' diverso da quello in negozio:
  per questo è arancione.
- Il programma consulta ogni sito **una volta al giorno**, per uso personale. Non aumentare la
  frequenza.
- **Orario di aggiornamento:** si cambia nel file `.github/workflows/aggiorna-prezzi.yml`, alla
  riga `cron: "23 4 * * *"`. Il secondo numero è l'ora, in ora inglese: `4` = le 5 italiane in
  inverno.
