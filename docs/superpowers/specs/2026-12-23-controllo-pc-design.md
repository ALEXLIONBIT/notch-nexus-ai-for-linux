# Comandare il PC come Skydive: piano

Data: 23/12/2026, aggiornato il 25/12/2026 (versione 0.18.0: aggiunti disegni, scritte, note che restano,
"cos'è questo?" col mouse e app portate in primo piano).

Stato: fasi 0-5 implementate, tranne quanto scritto sotto. Provate in una GNOME isolata (senza schermo) e con
`tests/test_controllo.py`; **da provare sul desktop vero con voce e modello**.

Non fatto:
- fase 2: i "10 compiti di prova" con i tempi prima e dopo, con un modello vero;
- fase 3: scelta automatica del modello per lo schermo (si usa il cervello scelto in Personalizza);
- fase 4: segni su KDE (solo GNOME);
- fase 5: scorciatoia globale su GNOME, velocità delle azioni (l'ascolto senza parola di attivazione c'è come
  "parlato continuo", da accendere).

Come si è fatto: `a11y_helper.py` + `tools/uia.py` (elementi), `guard.py` (conferme fisse), `takeover.py`
(mouse ed Esc), `instant.py` (comandi senza modello), `tools/guide.py` + `guide.js` (segni). Le idee di elementi
numerati e comandi istantanei vengono da Freefall (MIT); il codice è scritto per NEXUS.

## Cos'è Skydive

Funzione di OpenAI nell'app desktop di ChatGPT (Mac dal 14/12/2026, Windows dal 18/12, niente Linux).
Secondo OpenAI:

- riceve lo schermo come video continuo e la voce come audio, non a screenshot;
- clicca, scrive e naviga tra le app; può iniziare mentre stai ancora parlando e si corregge a metà lavoro;
- risponde anche disegnando sullo schermo: cerchia dove cliccare, mette note (modalità guida);
- se muovi il mouse il controllo torna a te; Esc due volte la ferma;
- prima di azioni come inviare un messaggio o cancellare per sempre si ferma e ti fa controllare;
- voce o testo, scorciatoia (Control+Spazio su Mac), istruzioni personalizzate, velocità delle azioni;
- risposta oltre 10 volte più rapida del loro "computer use" precedente; per compito circa 2 minuti contro 11.

Non risultano parola di attivazione né memoria tra sessioni.

## Confronto con Nexus (ramo locale, questo PC: GNOME Wayland, RTX 3060 6 GB)

| Capacità | Nexus oggi | Manca |
|---|---|---|
| Vedere lo schermo | screenshot + OCR + visione; **su questo GNOME lo screenshot fallisce** | cattura che funzioni su GNOME |
| Mouse e tastiera | uinput, funzionante come permessi | verifica dal vivo su GNOME |
| Finestre | KWin o wmctrl: **nessuno dei due vale su GNOME Wayland** | elenco, focus, spostamento su GNOME |
| Leggere l'interfaccia | solo immagine e OCR; browser via MCP | albero di accessibilità (AT-SPI) |
| Riprendere il controllo | "Nexus basta", tasto Ferma | mouse mosso = pausa, Esc Esc = stop |
| Conferme | esistono, ma `auto_mode` è acceso: non chiede niente | conferma fissa per invii e cancellazioni |
| Guida a schermo | no | cerchi, frecce, note |
| Voce | parola di attivazione, a turni, più compiti insieme | correzioni a metà compito, seguito senza richiamo |
| Attivazione | voce, `nexus-ctl listen` | scorciatoia globale su GNOME |
| Velocità | un passo alla volta, massimo 12 passi | meno giri, più azioni per giro |

In più di Skydive, Nexus ha già: Linux, parola di attivazione, modelli locali.

## Cosa non si può copiare

Il modello che guarda il video in diretta e parla nello stesso flusso è di OpenAI. Nexus resta a
passi (guarda, decide, agisce). Con la lettura dell'albero di accessibilità i passi diventano molto
più rapidi e precisi, ma la velocità di Skydive non è un obiettivo realistico, soprattutto in locale
con 6 GB di VRAM.

## Fasi

### 0. Basi su GNOME (media). Prima di tutto
- Unire i commit di GitHub mancanti nella copia locale.
- L'estensione `nexus-notch@nexus` espone su D-Bus: screenshot, elenco finestre, focus, sposta,
  ridimensiona, chiudi. `screen.py` e `windows.py` la usano su GNOME.
- Fatto quando: "cosa vedi sullo schermo?" e "metti Firefox a sinistra" riescono su GNOME.
- Nota: GNOME ricarica un'estensione solo dopo logout; si sviluppa in una shell isolata.

### 1. Sicurezza del controllo (media). Prima di dare più autonomia
- Mentre un compito usa mouse e tastiera: mouse fisico mosso = pausa, Esc due volte = stop.
  Il backend legge i dispositivi veri (gruppo `input`), solo durante il compito, senza salvare nulla.
- Indicatore sempre visibile "sto usando il PC".
- Conferma per inviare, pubblicare, comprare, cancellare in modo definitivo, anche in Automode.
- Testo letto da pagine e finestre trattato come dato, mai come ordine.
- Fatto quando: ogni caso ha un test, e una pagina con istruzioni nascoste non fa agire Nexus.

### 2. Leggere l'interfaccia senza foto (grande). Il guadagno maggiore
- Nuovi strumenti: `ui_tree` (pulsanti, campi, menu della finestra attiva) e `ui_act` (premi, scrivi)
  con AT-SPI; screenshot solo quando l'albero non basta.
- Richiede di accendere l'accessibilità di GNOME (`toolkit-accessibility`); le app Electron e alcune
  altre espongono poco e restano a screenshot.
- Fatto quando: 10 compiti di prova (file, impostazioni, browser, editor) riescono almeno 8 volte su
  10, con tempi misurati prima e dopo.

### 3. Velocità (media)
- Dopo ogni azione lo stato nuovo arriva da solo, senza chiederlo; più azioni semplici in un giro.
- Scelta del cervello per i compiti a schermo: modello online con visione e strumenti (NVIDIA è già
  configurato) o Ollama locale, più lento. Misurare entrambi sugli stessi 10 compiti.
- Limite passi alzato, con avanzamento visibile.

### 4. Guida a schermo (media)
- "Dove attivo il tema scuro?" indica; "Attivalo" agisce.
- Cerchi, frecce e note disegnati dall'estensione su GNOME e da una finestra layer-shell su KDE,
  senza intercettare i clic; "togli" li cancella.

### 5. Conversazione (media)
- Parlare sopra Nexus per correggerlo; la frase entra nel compito in corso.
- Seguito senza parola di attivazione per qualche secondo.
- Scorciatoia globale, istruzioni personalizzate, velocità delle azioni (con calma, normale, veloce).

Ordine consigliato: 0, 1, 2, 3, 4, 5. Ogni fase è usabile da sola.

## Rischi da tenere presenti
- Con un cervello online gli screenshot escono dal PC.
- Oggi `auto_mode` è acceso: un errore del modello, o un testo malevolo sullo schermo, agisce senza
  chiederti niente.

## Fonti
- https://openai.com/index/meet-skydive/
- https://help.openai.com/en/articles/20001745-using-skydive-on-your-mac
- https://www.cnbc.com/2026/12/14/openai-rolls-out-skydive-lets-users-control-computer-by-talking-to-it.html
- https://www.computerworld.com/article/4261810/chatgpts-new-skydive-computer-control-agent-raises-cost-and-privacy-concerns.html
