# Piano di implementazione

Monitoraggio automatizzato della letteratura locale di farmacovigilanza
con AI agentica

Prototipo locale su Docker – ambiente DEV

Versione 1.3 – 4 dicembre 2026

*Riferimenti: Analisi Funzionale; Diagramma Architetturale v2; design
Figma "PV Letteratura locale – UI", pagina "v3 · Literature Monitoring"
(fonte unica per l'interfaccia).*

## Modifiche rispetto alla versione 1.2

| **Sezione** | **Modifica** |
|-------------|--------------|
| 10 | T08 realizzato senza la fonte pilota; aggiunto il ticket T08b (adapter della prima fonte pilota) con scadenza |
| 12 | Nuovo punto aperto: fonte pilota |

## Modifiche rispetto alla versione 1.1

| **Sezione** | **Modifica** |
|-------------|--------------|
| 7.1 | Nuova tabella `journals`: la rivista è un'entità propria; `articles` la referenzia. Un record è sempre un possibile caso avverso; un articolo può contenerne più di uno |
| 7.2 | Gli eventi di audit referenziano il caso e l'articolo; catalogo chiuso delle azioni (ADR 0003) |

## Modifiche rispetto alla versione 1.0

| **Sezione** | **Modifica** |
|-------------|--------------|
| 2, 9 | Nome dell'app "Literature Monitoring", interfaccia in inglese, nessun riferimento al paese nell'interfaccia |
| 6 | Lo screening applica criteri di esclusione configurabili (ancora da definire), non i criteri minimi ICSR |
| 6.2 (nuova) | Un thread LangGraph per articolo, così una pausa su un caso non blocca gli altri |
| 6.3 (nuova) | La ricerca parte a orario (Celery beat) o su richiesta dal backend |
| 7.1 | Il caso ha un **tipo** e uno **stato** separati; nuovi campi priorità e serietà; nuove tabelle `case_reports` e `run_exports` |
| 7.2 | Due ruoli di database: proprietario per le migrazioni, applicativo senza UPDATE/DELETE sull'audit trail |
| 7.4 | Percorsi per i report Word dei casi e per gli export delle esecuzioni |
| 8.2 | Spiegazione testuale generata dall'LLM per ogni possibile duplicato; numerazione corretta |
| 9.1 | Lista adverse events in tre viste (rivista, articolo, evento); dettaglio senza visualizzatore PDF; rifiuto con motivazione obbligatoria; report Word del caso all'approvazione; log con export Word e JSON per esecuzione |
| 10 | Ticket T17, T18, T23, T24, T26 aggiornati di conseguenza |
| 12 | Nuovi punti aperti: nome e regione del modello LLM, criteri di esclusione e di priorità |

# 1. Scopo e perimetro

Questo documento definisce i passi per realizzare in locale il prototipo
della web app che automatizza il monitoraggio della letteratura
scientifica locale di farmacovigilanza, secondo un modello
human-in-the-loop: l'agente AI cerca, recupera, legge, filtra, deduplica
ed estrae i dati; l'operatore conferma i possibili duplicati e approva
o rifiuta i casi.

**Nel perimetro:** prototipo locale containerizzato (un container per
app service), un solo ambiente (DEV), 3–5 fonti pilota ad accesso libero
(articoli PDF e HTML, nessun feed RSS o API), finestra temporale
iniziale di 12 mesi, filiale locale (Italia).

**Fuori perimetro:** ambiente PRD, firma elettronica, migrazione su
Azure, decisioni di design del frontend (il design è già definito in
Figma), definizione dei contenuti della scheda caso (rinviata),
formato di invio a Global.

# 2. Decisioni prese

| **Area**                | **Decisione**                                                                                                                                                        |
|-------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Obiettivo del prototipo | Fase di prototipazione locale                                                                                                                                        |
| Ambienti                | Solo DEV (il blocco PRD del diagramma non viene realizzato)                                                                                                          |
| Postazioni              | Più sviluppatori, su Windows e macOS; ogni sviluppatore esegue lo stack completo in locale                                                                           |
| Sviluppo                | Principalmente con Claude Code; monorepo su GitHub con CLAUDE.md                                                                                                     |
| Frontend / Backend      | React / Python + FastAPI. Il frontend segue il Figma, senza decisioni di design in questo piano                                                                      |
| Interfaccia             | Nome "Literature Monitoring", testi in inglese, nessun riferimento al paese                                                                                          |
| LLM ed embeddings       | Modello della famiglia GPT-6 Luna e text-embedding-3-large via API (Azure OpenAI), risorsa condivisa del team; nome esatto del deployment e regione da confermare (vedi 12) |
| Orchestrazione          | LangGraph                                                                                                                                                            |
| Esecuzione job          | Container worker dedicato + Redis come coda                                                                                                                          |
| Database                | PostgreSQL (relazionale) + Qdrant (vettoriale), separati                                                                                                             |
| Blob storage            | Bind mount diretto su cartella locale del PC                                                                                                                         |
| OCR                     | Docling (consigliato); Tesseract come piano B                                                                                                                        |
| Scraper                 | Crawl4AI (browser headless) con un adapter per ciascuna fonte                                                                                                        |
| Ricerca                 | Navigazione dei sommari dei nuovi numeri → pre-filtro per parole chiave → screening LLM con criteri di esclusione                                                    |
| Avvio della ricerca     | A orario (frequenza configurabile, default settimanale) oppure su richiesta del Super Admin                                                                          |
| Parametri di ricerca    | Anagrafica prodotti (principio attivo, nomi commerciali, sinonimi) gestita dal Super Admin                                                                           |
| Deduplica               | Due livelli (articolo e caso) con similarità pesata e spiegazione dell'LLM; ogni corrispondenza diventa "possibile duplicato" per l'operatore; pesi e soglie fissi (non modificabili da UI) |
| Confronto duplicati     | Contro tutti i casi: in entrata e già approvati                                                                                                                      |
| Priorità e serietà      | Due campi distinti: la serietà descrive la gravità del caso (proposta dall'LLM, confermata dall'operatore); la priorità ordina solo il lavoro (regole da definire, basate principalmente sulla serietà) |
| Esito della revisione   | Approvazione semplice (senza firma) che genera il report Word del caso; rifiuto con motivazione obbligatoria                                                         |
| Autenticazione          | Demo: passphrase con scelta del ruolo (user / super admin)                                                                                                           |
| Notifiche               | In-app (icona a campanella)                                                                                                                                          |
| Assistenza              | Ticket inviati via email – priorità bassa                                                                                                                            |
| Log                     | Audit trail completo guidato dall'utente che compie l'azione; ogni esecuzione della ricerca è una riga con export Word (report strutturato) e JSON (dettaglio grezzo di ogni passaggio); export Word del log per intervallo di date |
| Firma elettronica       | Esclusa                                                                                                                                                              |
| Rilasci                 | Incrementali: R1, R2, R3                                                                                                                                             |

# 3. Architettura locale

L'architettura riprende il Diagramma Architetturale v2, limitato
all'ambiente DEV, con tre aggiunte emerse dalle decisioni: il container
worker, Redis e Qdrant. Il Gen AI Layer resta esterno (API).

| **Container**  | **Immagine / base**                                          | **Ruolo**                                                                            |
|----------------|--------------------------------------------------------------|--------------------------------------------------------------------------------------|
| frontend       | Build React servita da container Node (dev)                  | Web app secondo il design Figma                                                      |
| backend        | python:3.12-slim + FastAPI                                   | API REST, autenticazione, logica di dominio, audit trail, report ed export Word/JSON |
| worker         | Stessa immagine del backend (comando diverso)                | Esecuzione del grafo LangGraph, job schedulati e su richiesta (Celery + beat)        |
| scraper        | Immagine Crawl4AI (unclecode/crawl4ai) o python + Playwright | Navigazione dei siti, scaricamento articoli PDF/HTML nello storage                   |
| ocr            | quay.io/docling-project/docling-serve (variante CPU)         | Estrazione testo da PDF nativi e scansionati, con riferimenti di pagina e posizione  |
| postgres       | postgres:17                                                  | Dati relazionali: fonti, prodotti, articoli, casi, duplicati, notifiche, audit trail, checkpoint LangGraph |
| qdrant         | qdrant/qdrant                                                | Embeddings di articoli e casi, ricerca dei candidati duplicati                       |
| redis          | redis:7-alpine                                               | Coda dei job e broker Celery                                                         |
| mailpit (opz.) | axllent/mailpit                                              | Cattura locale delle email dei ticket (R3, bassa priorità)                           |

**Gen AI Layer (esterno):** modello GPT-6 Luna per screening, estrazione
e spiegazione dei duplicati; text-embedding-3-large per gli embeddings.
Chiamati solo da backend e worker tramite un livello di astrazione
(LLMProvider / EmbeddingProvider). Nome del deployment, endpoint e
versione API stanno in `.env`.

**Storage:** una cartella locale montata in bind mount su backend,
worker e scraper (es. ./storage sul PC dello sviluppatore, percorso
definito in .env).

## 3.1 Flusso tra i componenti

1.  La ricerca parte a orario (Celery beat) o su richiesta (il backend
    accoda il job). Il worker chiede allo scraper i sommari dei nuovi
    numeri delle fonti attive.

2.  Lo scraper scarica gli articoli nello storage e restituisce i
    metadati (titolo, autori, rivista, anno, volume, pagine, DOI, URL,
    data).

3.  Il worker invia i PDF al container OCR (Docling) e salva il testo
    estratto, con i riferimenti di posizione, nello storage; per gli
    HTML usa il contenuto estratto dallo scraper.

4.  Il grafo LangGraph esegue pre-filtro, screening, estrazione e
    deduplica usando LLM, embeddings, PostgreSQL e Qdrant.

5.  Il backend espone i risultati al frontend; l'operatore conferma i
    duplicati, approva o rifiuta i casi; ogni passaggio è registrato
    nell'audit trail.

## 3.2 Vincoli multi-piattaforma

- Tutte le immagini devono essere multi-architettura (amd64 e arm64) per
  funzionare sia sui PC Windows (Docker Desktop + WSL2) sia sui Mac
  Apple Silicon: va verificato in R1 (ticket T03), in particolare per
  Docling e Crawl4AI.

- Limiti di memoria per container nel docker-compose; Docling è il
  servizio più pesante. Se una postazione non regge Docling, si passa al
  piano B (PyMuPDF + Tesseract) dietro la stessa interfaccia del client
  OCR.

- Fine riga, percorsi e permessi: .gitattributes per gli EOL, percorsi
  relativi nel compose, nessun percorso assoluto nel codice.

# 4. Componenti open source consigliati

## 4.1 OCR – Docling

**Scelta:** Docling, eseguito come servizio REST con docling-serve
(variante CPU).

- Gestisce sia PDF nativi (estrazione diretta del testo, senza OCR) sia
  pagine scansionate (OCR integrato), con supporto per l'italiano.

- Restituisce per ogni blocco di testo pagina e posizione: è ciò che
  serve per collegare ogni dato estratto al passaggio dell'articolo da
  cui deriva.

- Esporta in Markdown/JSON, formato adatto all'input dell'LLM; le
  tabelle verranno comunque ricostruite dall'LLM come deciso.

**Piano B:** PyMuPDF per i PDF nativi + Tesseract/OCRmyPDF
(jbarlow83/ocrmypdf) per le scansioni. Più leggero, ma senza struttura
del documento: i riferimenti alla posizione vanno ricostruiti a mano.

## 4.2 Scraper – Crawl4AI

**Scelta:** Crawl4AI, basato su Playwright (browser headless), quindi
adatto anche a siti con contenuti caricati via JavaScript; converte le
pagine in Markdown pulito e gestisce il download dei file.

Il container scraper è un piccolo servizio Python che usa Crawl4AI e
contiene un adapter per ciascuna fonte (URL dell'archivio, selettori del
sommario, regole per trovare PDF e HTML dell'articolo). Le fonti e i
link sono anagrafati nel Setting.

**Alternativa:** Scrapy + scrapy-playwright, preferibile solo se il
numero di fonti cresce molto e servono pipeline di crawling più
articolate.

## 4.3 Database vettoriale – Qdrant

Immagine unica multi-architettura, leggera, con client Python maturo. Il
filtro sui metadati (principio attivo, sesso, fascia d'età, stato)
permette di restringere i candidati prima del calcolo della similarità,
base della deduplica pesata.

## 4.4 Database SQL – PostgreSQL

PostgreSQL 17 con migrazioni gestite da Alembic e accesso tramite
SQLAlchemy. Ospita anche le tabelle del checkpointer di LangGraph.
L'audit trail è una tabella append-only protetta a livello di database
(vedi 7.2).

# 5. Struttura del monorepo e lavoro con Claude Code

| **Cartella**   | **Contenuto**                                                                                                           |
|----------------|-------------------------------------------------------------------------------------------------------------------------|
| /frontend      | App React (struttura e componenti derivati dal Figma), client API generato dallo schema OpenAPI                         |
| /backend       | FastAPI: moduli auth, settings, cases, duplicates, reports, notifications, logs, support; modelli SQLAlchemy; migrazioni Alembic |
| /backend/agent | Grafo LangGraph, nodi, prompt versionati, provider LLM/embeddings (usato dal worker)                                    |
| /scraper       | Servizio scraper con un adapter per fonte                                                                               |
| /infra         | docker-compose.yml, .env.example, script di seed e reset                                                                |
| /docs          | Architettura, decisioni (ADR), export delle schermate Figma (`docs/design/`), guide rapide per la sezione Help          |
| /tests         | Test end-to-end e golden set di articoli annotati                                                                       |

**CLAUDE.md alla radice**, con: panoramica dell'architettura, comandi
(avvio stack, test, migrazioni, seed), convenzioni di codice, regola
esplicita di non prendere decisioni di design del frontend e di seguire
il Figma, regole sull'audit trail (ogni azione dell'agente e
dell'operatore deve generare un evento), regole sui segreti (.env mai
committato).

**Metodo di lavoro:** ogni ticket della sezione 10 è dimensionato per
una sessione di Claude Code, con dipendenze esplicite. I contratti tra
servizi (schema OpenAPI del backend e modelli Pydantic condivisi)
vengono definiti per primi, così frontend e backend procedono in
parallelo. Ogni ticket si chiude con una pull request, test verdi su
GitHub Actions e revisione di un altro sviluppatore.

# 6. Pipeline agentica (LangGraph)

Il processo è un grafo a stati con due punti di pausa human-in-the-loop.
Lo stato di ogni esecuzione viene salvato con un checkpointer
persistente su PostgreSQL (langgraph-checkpoint-postgres): le pause
possono durare giorni e devono sopravvivere al riavvio dei container.
Redis resta la coda dei job.

| **\#** | **Nodo**          | **Cosa fa**                                                                                                                       | **Output**                                                                    |
|--------|-------------------|-----------------------------------------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------|
| 1      | discover          | Chiede allo scraper i sommari dei nuovi numeri delle fonti attive, entro la finestra temporale                                    | Elenco articoli candidati                                                     |
| 2      | fetch             | Scarica PDF/HTML nello storage, calcola hash SHA-256, registra la data di scoperta (day zero)                                     | Articolo registrato in DB                                                     |
| 3      | extract_text      | PDF → Docling; HTML → Markdown dello scraper                                                                                      | Testo con riferimenti di posizione                                            |
| 4      | article_dedup     | Confronto su DOI, hash del file, titolo normalizzato e similarità degli embeddings                                                 | Eventuale possibile duplicato di articolo                                     |
| 5      | keyword_prefilter | Ricerca di principi attivi, nomi commerciali, sinonimi                                                                            | Scarto degli articoli non pertinenti (tracciato)                              |
| 6      | llm_screening     | L'LLM valuta se l'articolo descrive uno o più possibili eventi avversi per i prodotti monitorati e applica i criteri di esclusione configurati, con motivazione | Esito screening + motivazione                                                 |
| 7      | case_extraction   | Estrazione dei campi della scheda (schema configurabile), della serietà proposta e del riferimento al passaggio dell'articolo per ogni campo | Uno o più casi precompilati, con priorità calcolata                           |
| 8      | case_dedup        | Embedding del caso, candidati da Qdrant, punteggio pesato, spiegazione dell'LLM                                                   | Eventuali possibili duplicati di caso                                         |
| 9      | review_duplicates | Pausa: l'operatore conferma o scarta il possibile duplicato, con giustificazione                                                  | Decisione registrata                                                          |
| 10     | review_approval   | Pausa: l'operatore verifica e corregge la bozza, poi approva o rifiuta con motivazione                                            | Caso approvato con report Word, oppure escluso                                |

**Criteri di esclusione:** non sono ancora definiti e non coincidono
necessariamente con i criteri minimi ICSR. Vanno gestiti come
configurazione versionata (con il prompt dello screening), con un set
segnaposto marcato `TODO(info-mancante)`.

## 6.1 Principi di implementazione

- Ogni nodo scrive un evento nell'audit trail con modello usato,
  versione del prompt, hash di input e output, durata ed esito; ogni
  evento dell'agente è legato all'id dell'esecuzione (`search_run_id`).

- I prompt sono file versionati in /backend/agent/prompts; la versione è
  salvata con ogni output dell'AI.

- Output dell'LLM sempre strutturati (JSON validato con Pydantic); in
  caso di risposta non valida, nuovo tentativo e poi errore esplicito
  visibile in Dashboard.

- Lo screening privilegia la sensibilità: in farmacovigilanza un caso
  perso costa più di un falso positivo; i casi dubbi vanno
  all'operatore.

- Il pre-filtro per parole chiave riduce le chiamate all'LLM e quindi i
  costi API.

## 6.2 Thread e pause

- Un'esecuzione della ricerca (`search_run`) produce un **thread
  LangGraph per ogni articolo** (`thread_id` = id dell'articolo). Le
  pause human-in-the-loop di un articolo non bloccano gli altri né le
  esecuzioni successive.

- Le decisioni dell'operatore arrivano dal backend, che riprende il
  thread corrispondente (ripresa da `interrupt`).

## 6.3 Avvio della ricerca

- **A orario:** Celery beat, con frequenza letta da `app_settings`.

- **Su richiesta:** il Super Admin avvia una ricerca da Setting; il
  backend crea la `search_run`, accoda il job e risponde subito. Lo
  stato dell'esecuzione è letto dal database.

- Non possono girare due ricerche contemporanee sulla stessa fonte.

# 7. Modello dati

## 7.1 PostgreSQL – tabelle principali

| **Tabella**          | **Contenuto**                                                                                        |
|----------------------|------------------------------------------------------------------------------------------------------|
| sources              | Anagrafica siti e link delle fonti, tipo e accesso, adapter associato, stato attivo/inattivo, esito dell'ultimo controllo |
| products             | Principi attivi, nomi commerciali, sinonimi da monitorare                                            |
| journals             | Riviste: nome univoco (senza distinguere maiuscole e spazi); permettono il raggruppamento per rivista. Distinte dalle fonti: un sito può ospitare più riviste |
| search_runs          | Esecuzioni della ricerca: avvio (orario o manuale, da chi), inizio, fine, fonti, conteggi, esito     |
| run_exports          | Export di un'esecuzione: report Word strutturato e JSON grezzo, percorso nello storage               |
| articles             | Metadati (titolo, autori, riferimento alla rivista, anno, volume, pagine, DOI, URL, data di pubblicazione), data di scoperta (day zero), hash, percorso nello storage, stato |
| screening_results    | Esito dello screening e motivazione per articolo                                                     |
| case_schema          | Definizione configurabile dei campi della scheda (in attesa dei contenuti definitivi)                |
| cases                | Casi (eventi) legati a un articolo; **tipo**, **stato**, serietà, priorità, day zero (vedi sotto)    |
| case_fields          | Per ogni campo: valore AI, valore corretto dall'operatore, riferimento al passaggio dell'articolo (pagina e posizione) |
| case_reports         | Report Word generato all'approvazione: percorso, data, autore, giustificazione, numero di download   |
| duplicate_candidates | Coppie di casi o articoli, punteggio complessivo e dettaglio per parametro, spiegazione dell'LLM, versione della configurazione, decisione e giustificazione dell'operatore |
| notifications        | Notifiche in-app per ruolo, lette/non lette                                                          |
| audit_events         | Audit trail append-only di agente e operatori                                                        |
| app_settings         | Parametri globali: frequenza ricerca, finestra temporale, parametri dei modelli AI, versione dei criteri |
| support_tickets      | Ticket di assistenza e coda durevole SMTP DEV (T27, migrazione 0018)                                                            |

**Tipo e stato del caso (allineati al Figma):**

| **Campo** | **Valori** | **Note** |
|-----------|-----------|----------|
| tipo | `possible_adverse_case`, `possible_duplicate` | Ogni caso da revisionare è sempre di uno dei due tipi |
| stato | `to_be_reviewed` | Appena creato dall'agente |
| | `in_progress` | L'operatore ha aperto l'approvazione e salvato una bozza |
| | `approved` | Decisione registrata; il report Word è generato in un job durevole e ha uno stato separato |
| | `excluded_rejected` | Rifiutato con motivazione; visibile solo nel log |
| | `excluded_duplicate` | Duplicato confermato; visibile nel log e nella lista duplicati (proposta da confermare) |

Se l'operatore scarta un possibile duplicato ("Not a duplicate"), il
caso diventa di tipo `possible_adverse_case` e resta `to_be_reviewed`.

**Serietà e priorità:** la serietà (`fatal_life_threatening` /
`other_serious` / `not_serious`, con il criterio) è decisa dall'LLM dall'evento
avverso (mai vuota) e confermata dall'operatore nell'approvazione. La priorità
(`high` / `medium` / `low`) serve solo a ordinare le liste di lavoro, non è
salvata ed è ricalcolata a ogni lettura con una somma pesata di età del
caso (giorni dal day zero, massimo 15) e serietà, solo per i casi aperti;
pesi e soglie sono in un file di configurazione del codice (decisione del
richiedente, DEV, soggetta a modifiche; ADR 0027).

## 7.2 Audit trail

- Tabella append-only: due ruoli di database. Il ruolo proprietario
  esegue le migrazioni Alembic; il ruolo applicativo, usato da backend e
  worker, non ha permessi di UPDATE e DELETE su `audit_events`. Un
  trigger blocca comunque le modifiche.

- Ogni evento che riguarda un caso referenzia il caso e il suo articolo;
  ogni evento che riguarda un articolo referenzia l'articolo.

- Ogni evento registra: timestamp, attore (agente, utente con ruolo o
  sistema), azione, entità coinvolta, valore precedente e nuovo,
  motivazione se presente, `search_run_id` per gli eventi dell'agente.

- Copre i quattro ambiti dell'analisi funzionale: attività dell'agente,
  esiti dello screening, modifiche degli operatori, decisioni finali
  (approvazioni, rifiuti, decisioni sui duplicati, download dei report).

## 7.3 Qdrant – collezioni

- **articles:** embedding di titolo + abstract, payload con id articolo,
  fonte, data.

- **cases:** embedding della sintesi del caso, payload con id caso,
  principio attivo, evento, sesso, età, stato (in entrata o approvato).

## 7.4 Struttura dello storage

storage/raw/\<fonte\>/\<anno\>/\<id_articolo\>.(pdf\|html) – originali
scaricati

storage/extracted/\<id_articolo\>.json – testo estratto con riferimenti
di posizione

storage/reports/\<id_caso\>.docx – report Word dei casi approvati

storage/exports/runs/\<id_esecuzione\>.(docx\|json) – export delle
esecuzioni della ricerca

storage/exports/logs/ – export Word del log per intervallo di date

# 8. Deduplica

## 8.1 Livello articolo

Corrispondenza su DOI, hash SHA-256 del file o titolo normalizzato
(minuscole, senza punteggiatura e spazi multipli), più similarità degli
embeddings di titolo e abstract per le versioni leggermente diverse
dello stesso articolo. Ogni corrispondenza diventa un possibile
duplicato da confermare.

L'implementazione T21 confronta anche articoli della stessa ricerca e
fonti differenti. Registra una coppia canonica con evidenze
deterministiche e completa il confronto semantico in modo differito
quando i vettori sono disponibili. Le soglie dei tre modi di
composizione del testo sono configurate e versionate nel backend. La
taratura operativa resta aperta. Le evidenze forniscono la spiegazione
della corrispondenza articolo. L'interpretazione del requisito generale
del §2, che riserva la spiegazione LLM ai casi del §8.2, è da confermare
con il team funzionale se manca l'approvazione formale. Vedere ADR 0020.

## 8.2 Livello caso

1.  Ogni nuovo caso viene confrontato con tutti i casi: quelli in
    entrata e quelli già approvati.

2.  Qdrant restituisce i candidati più simili, filtrati per principio
    attivo.

3.  Per ogni candidato si calcola un punteggio pesato sui parametri
    (esempio: stesso principio attivo, stesso evento, stessa età o età
    entro una tolleranza, stesso sesso, data di insorgenza vicina,
    similarità semantica della sintesi).

4.  Sopra la soglia la coppia diventa "possibile duplicato", con il
    dettaglio del punteggio per parametro mostrato all'operatore.

5.  L'LLM produce una breve spiegazione testuale del confronto, salvata
    con la versione del prompt. La spiegazione aiuta l'operatore ma non
    decide: la soglia resta quella del punteggio pesato.

**Pesi e soglia:** fissi, definiti in un file di configurazione del
codice e non modificabili da interfaccia. I valori iniziali saranno
tarati sul golden set di test quando i campi della scheda saranno
definiti; ogni esito registra la versione della configurazione usata.

**Tolleranza ai dati mancanti:** se un parametro manca in uno dei due
casi (es. età non riportata), il suo peso viene escluso dal calcolo
invece di contare come differenza.

## 8.3 Revisione duplicati nel prototipo T23

La conferma o lo scarto della coppia richiedono giustificazione. Per una
conferma clinica l'operatore sceglie esplicitamente il caso eleggibile
da escludere. Il caso passa a `excluded_duplicate` e lascia le liste
operative mantenendo campi, documenti ed evidenze. Un caso approvato è
protetto. Lo scarto chiude la coppia e libera il caso clinicamente
eleggibile quando sono risolti gli altri impedimenti pertinenti.
La conferma articolo riguarda la coppia di pubblicazioni.

La responsabilità operativa provvisoria si basa sul run di creazione
del caso attestato dall'audit. Tra due casi aperti di ricerche
sequenziali attende quello del run di creazione più recente. Due
casi aperti della stessa ricerca o con provenienza ambigua attendono
entrambi. In una coppia con un caso approvato attende solo il caso
aperto. L'origine del confronto identifica la provenienza T22.

La pausa del singolo thread comprende i candidati pertinenti già
registrati al cutoff. I candidati tardivi entrano nella coda operativa
anche dopo la chiusura del run. Le decisioni storiche e le nuove evidenze
rimangono consultabili separatamente. Le scelte sono provvisorie, da
ratificare con il team (ADR 0022).

# 9. Backend, frontend e funzionalità

## 9.1 Mappa delle sezioni

I nomi delle sezioni sono quelli dell'interfaccia (in inglese).

| **Sezione**                    | **Ruoli**                                | **Implementazione backend**                                                                            |
|--------------------------------|------------------------------------------|--------------------------------------------------------------------------------------------------------|
| Sign in                        | User, Super admin                        | Demo: passphrase unica + scelta del ruolo; sessione JWT in cookie httpOnly                             |
| Dashboard                      | Entrambi                                 | Riepilogo: casi per stato, duplicati da verificare, ultime esecuzioni ed errori, coda di lavoro ordinata per priorità |
| Notifications                  | Entrambi                                 | Notifiche in-app su nuovi casi, possibili duplicati ed errori delle fonti; il frontend le legge periodicamente |
| Adverse events                 | Entrambi                                 | Tre viste: per rivista (aggregato), per articolo (aggregato), per evento (elenco dei casi). Filtri per tipo, stato, priorità, serietà, rivista, day zero; ricerca; ordinamento per colonna; paginazione |
| Adverse event · detail         | Entrambi                                 | Dettagli dell'articolo (titolo, autori, rivista, anno, volume, pagine, DOI, link di citazione), passaggi rilevanti citati con riferimento di pagina, dati del caso, motivazione dello screening, link alla fonte. Nessun visualizzatore PDF |
| Reject                         | Entrambi                                 | Rifiuto con motivazione obbligatoria (validata dal backend); stato `excluded_rejected`; evento di audit |
| Approve · draft report         | Entrambi                                 | Bozza della scheda con tutti i campi modificabili (inclusi quelli dell'articolo; dose e frequenza separate); salvataggio come bozza (`in_progress`); conferma con giustificazione |
| Approved · Word report         | Entrambi                                 | Alla conferma registra lo snapshot e il job durevole Word (python-docx). Quando il file è disponibile, download auditato dal dettaglio e dalla lista; T26 riusa lo stesso accesso dal log. ADR 0023 |
| Duplicates                     | Entrambi                                 | Elenco con punteggio, dettaglio per parametro e spiegazione dell'LLM; confronto affiancato; conferma o scarto con giustificazione; ripresa del grafo |
| Activity log                   | Entrambi                                 | Consultazione dell'audit trail per utente; ogni esecuzione della ricerca è una riga con export Word e JSON; export Word del log per intervallo di date |
| Settings                       | Super admin (user: solo proprio account) | Account; criteri del modello (versioni, prodotti monitorati, frequenza); fonti con link di accesso; avvio manuale della ricerca |
| Help                           | Entrambi                                 | Cinque guide rapide statiche secondo export 14. Ricevuta di acquisizione e invio durevole via SMTP a Mailpit DEV, disabilitato di default. ADR 0026. |

## 9.2 Frontend

- Layout, componenti, navigazione e stile seguono esclusivamente il
  design Figma: questo piano non prende decisioni di design.

- Indicazioni solo tecniche: client API generato dallo schema OpenAPI
  del backend, così i tipi restano allineati; visibilità delle sezioni
  in base al ruolo restituito dal backend.

- Ogni campo estratto mostra il passaggio dell'articolo da cui deriva;
  il riferimento (pagina e posizione) arriva dal backend, la resa visiva
  segue il Figma.

# 10. Piano dei rilasci e ticket

Ogni ticket è pensato per una sessione di Claude Code. I ticket senza
dipendenze reciproche possono essere assegnati a sviluppatori diversi in
parallelo.

## R1 – Fondamenta e acquisizione

| **ID** | **Ticket**                                                                                     | **Dipende da** |
|--------|------------------------------------------------------------------------------------------------|----------------|
| T01    | Monorepo GitHub, CLAUDE.md, convenzioni, linting, GitHub Actions, smoke test per servizio      | –              |
| T02    | docker-compose: postgres, qdrant, redis, ocr, storage in bind mount, .env.example, healthcheck | T01            |
| T03    | Verifica immagini multi-architettura e limiti di memoria su Windows e macOS                    | T02            |
| T04    | Scheletro backend FastAPI, SQLAlchemy, Alembic, ruoli di database, prime migrazioni            | T02            |
| T05    | Servizio audit trail append-only (tabella, permessi, trigger, API interna)                     | T04            |
| T06    | Login demo con passphrase e scelta del ruolo                                                   | T04            |
| T07    | Worker Celery + beat, job di prova, avvio su richiesta dal backend                             | T04            |
| T08    | Servizio scraper con Crawl4AI e adapter della prima fonte pilota                               | T02            |
| T09    | Client OCR verso Docling, salvataggio del testo estratto nello storage                         | T07, T08       |
| T10    | Scheletro frontend React dal Figma, login e navigazione                                        | T06            |
| T11    | Settings: fonti, link e prodotti (API + UI)                                                    | T06, T10       |

**T08b – Adapter della prima fonte pilota (aperto).** T08 ha consegnato container, interfaccia degli adapter
e un adapter generico per Open Journal Systems, senza la fonte pilota. T08b va chiuso **prima di iniziare
T12 e T14**: la pipeline va costruita e provata su una fonte reale concordata. Servono l'URL dell'archivio,
la verifica delle condizioni d'uso e la lingua degli articoli (`TODO(info-mancante)`).

## R2 – Pipeline agentica e consultazione

| **ID** | **Ticket**                                                                                    | **Dipende da** |
|--------|-----------------------------------------------------------------------------------------------|----------------|
| T12    | Adapter delle fonti pilota restanti (2–5)                                                     | T08            |
| T13    | Provider LLM/embeddings astratti, registro dei prompt versionati                              | T04            |
| T14    | Grafo LangGraph: discover → fetch → extract_text → keyword_prefilter, checkpointer PostgreSQL, un thread per articolo | T07, T09, T13  |
| T15    | Nodo llm_screening con criteri di esclusione configurabili e motivazione                      | T14            |
| T16    | Schema scheda configurabile e nodo case_extraction con riferimenti alla fonte, serietà proposta e priorità | T15            |
| T17    | Adverse events nelle tre viste (rivista, articolo, evento) con filtri, ricerca e ordinamento (API + UI) | T10, T16       |
| T18    | Dettaglio caso: dati dell'articolo, passaggi citati, collegamento campo → passaggio, link alla fonte | T17            |
| T19    | Dashboard con banner informativi e coda di lavoro                                             | T17            |

## R3 – Deduplica, revisione e tracciabilità

| **ID** | **Ticket**                                                   | **Dipende da** |
|--------|--------------------------------------------------------------|----------------|
| T20    | Indicizzazione embeddings di articoli e casi in Qdrant       | T16            |
| T21    | Deduplica livello articolo                                   | T09, T20       |
| T22    | Deduplica livello caso con punteggio pesato e spiegazione dell'LLM | T20            |
| T23    | Lista duplicati, confronto, conferma/scarto con giustificazione, ripresa del grafo | T21, T22       |
| T24    | Bozza e approvazione della scheda, report Word del caso, rifiuto con motivazione obbligatoria | T18            |
| T25    | Notifiche in-app                                             | T23, T24       |
| T26    | Activity log: consultazione, export Word e JSON per esecuzione, export Word per intervallo di date | T05            |

Per T26, l'ADR 0025 definisce la proiezione autorizzata, la cattura versionata e la semantica
UTC degli intervalli per il prototipo DEV. Visibilità, conservazione e limiti restano soggetti
a ratifica PV.
| T27    | Help: guide rapide e ticket via email (bassa priorità)       | T10            |
| T28    | Test end-to-end sul golden set e taratura di pesi e soglie   | T22, T24       |

T25 DEV decisions are provisional pending PV-team ratification. ADR 0024 defines
the role inbox, silent baseline, durable work and observed eligibility semantics.

# 11. Qualità e test

- **Golden set:** raccolta di articoli delle fonti pilota annotati
  manualmente dagli operatori (pertinente sì/no, casi presenti, valori
  dei campi, duplicati noti). È la base per misurare il sistema e tarare
  la deduplica.

- **Metriche:** sensibilità e precisione dello screening (obiettivo
  prioritario: sensibilità), accuratezza dei campi estratti, precisione
  e sensibilità della deduplica, tempo e costo API per articolo.

- **Test automatici:** unit test con pytest su nodi e servizi (LLM
  simulato), test dei contratti API, test end-to-end della pipeline su
  un piccolo set di articoli.

- **Regressione dei prompt:** ogni modifica a un prompt viene rieseguita
  sul golden set prima del merge.

# 12. Rischi e punti aperti

| **Tema**                   | **Descrizione**                                                               | **Azione**                                                                         |
|----------------------------|-------------------------------------------------------------------------------|------------------------------------------------------------------------------------|
| Contenuto della scheda     | Campi da definire                                                             | Schema configurabile; pesi della deduplica tarati quando i campi saranno definiti  |
| Criteri di esclusione      | Non definiti; non coincidono per forza con i criteri ICSR                     | Configurazione versionata con segnaposto; da definire con il team PV               |
| Regole di priorità         | Da definire, basate principalmente sulla serietà                              | File di configurazione con regole segnaposto                                       |
| Modello LLM                | Nome esatto del deployment e regioni disponibili da confermare                | Verificare in Azure prima di T13; nome del deployment solo in `.env`              |
| Profondità dell'archivio   | Anno X da confermare                                                          | Parametro configurabile; 12 mesi per il prototipo                                  |
| Identità dell'operatore    | Con passphrase condivisa l'audit trail registra solo il ruolo, non la persona | Accettabile per la demo; da rivedere prima di qualsiasi uso reale                  |
| Dati personali verso l'LLM | Gli articoli possono contenere dati di pazienti                               | Verificare l'accordo sul trattamento dati e che il deployment Azure OpenAI sia in una regione o Data Zone UE |
| Risorse delle postazioni   | Docling è pesante in RAM                                                      | Verifica in T03; piano B con Tesseract dietro la stessa interfaccia                |
| Fonte pilota non indicata  | Manca la prima fonte reale: blocca la chiusura di T08 e diventa critica da T12/T14; senza, restano non verificati struttura del sito, condizioni d'uso, lingua e qualità del testo | Fornire URL e condizioni d'uso prima di T12 e T14 (T08b)                           |
| Stabilità delle fonti      | I siti possono cambiare struttura                                             | Un adapter per fonte, errori visibili in Dashboard e nelle notifiche               |
| Costi API                  | Volume di chiamate all'LLM                                                    | Pre-filtro per parole chiave, limite di spesa sulla risorsa condivisa              |
| Duplicato confermato       | Il prototipo T23 usa `excluded_duplicate` con selezione manuale               | Ratificare con il team (ADR 0022)                                                  |
| Invio a Global             | Formato di consegna non definito                                              | Da chiarire dopo il prototipo; per ora il report Word del caso                     |
