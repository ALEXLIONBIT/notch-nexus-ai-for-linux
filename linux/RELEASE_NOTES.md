**Novità 0.18.0** — **Disegna e scrive sullo schermo** (GNOME): "disegna un cuore rosso sullo schermo", "scrivi torno subito sullo schermo", "metti una nota: chiamare Marco". Restano finché dici "pulisci lo schermo", le note hanno la × e i clic passano alle finestre sotto. **"Cos'è questo?"** (GNOME): indichi col mouse e chiedi. **App in primo piano** (GNOME): le app che apri a voce ora compaiono davanti alle altre.

**Novità 0.17.0** — **Comanda il PC**: legge pulsanti e campi delle app e li preme, senza foto dello schermo quando può; ti indica dove cliccare con cerchi e frecce; muovi il mouse per la pausa, **Esc due volte** per fermarlo; prima di inviare, pubblicare, comprare o cancellare chiede conferma, anche in Automode. **GNOME**: il notch sta nella barra in alto, e NEXUS vede lo schermo, sposta le finestre e usa gli spazi di lavoro (dopo l'installazione attiva l'estensione «NEXUS notch», poi esci e rientra). **Comandi istantanei** senza aspettare il modello, correzioni al volo, **parlato continuo** (facoltativo), timer e promemoria che restano dopo un riavvio, modello locale più veloce.

**Novità 0.16.0** — **Montaggi a ritmo di musica**: manda in chat (Ctrl+V o trascina) i tuoi video e foto e una canzone e di' "montalo": NEXUS trova i battiti, sceglie i pezzi migliori del girato e li taglia a tempo, con dissolvenze, colori, effetti sui colpi forti, titolo e audio normalizzato. **Modifica foto e video** a parole: taglia, velocizza o rallenta, ruota, metti in verticale per TikTok o WhatsApp, colori, scritte, musica sotto, togli l'audio, estrai l'audio, GIF o una foto da un video (tutto con ffmpeg, incluso). **Foto con l'AI**: "togli lo sfondo", "fallo di sera" con lo stesso servizio delle immagini (sul PC Z-Image parte dalla tua foto). **Video da un'immagine di partenza e una di arrivo**: con LTX il video inizia dalla prima e finisce esattamente sulla seconda. **Video modificati con LTX**: "fallo in stile cartone", "mettici la neve", "trasformalo in un film anni '80": LTX ridisegna il tuo video seguendone movimento e inquadrature (anche lunghi, a pezzi da 5 s), con l'audio originale. Il PC fa da studio anche per il telefono: montaggi, modifiche e foto AI arrivano dal telefono e tornano finite, e gli agenti si comandano anche attraverso il PC con la API key.

**Novità 0.15.1** — In Personalizza → *Tailscale* → *WARP* → *Cerca altri PC* ora compaiono anche i PC collegati come cervello compatibile OpenAI (per esempio con la API key del PC su `:11436/v1`), non solo quelli Ollama.

**Novità 0.15.0** — **WARP dove vuoi**: in Personalizza → *Tailscale* → *WARP* scegli dove accenderlo: su questo PC o su un altro PC della tua rete con NEXUS (*Cerca altri PC* trova i cervelli in rete e i PC Tailscale). Con *Anche il traffico del PC* passa da WARP anche tutto quello che esce dal PC, non solo chi lo usa come exit node; Tailscale, la rete di casa e le connessioni dirette restano fuori. WARP ora resta spento anche dopo il riavvio se l'avevi spento, e i pacchetti vengono ridotti alla misura del tunnel così i siti non si bloccano a metà. Corretto: NEXUS chiedeva la password a ogni accensione perché non vedeva il permesso già installato.

**Novità 0.14.0** — **WARP per l'exit node Tailscale** (spento finché non lo accendi): Personalizza → *Tailscale* → *Accendi WARP*. Telefono, portatile e ogni dispositivo della tua rete Tailscale che usa questo PC come exit node esce su internet cifrato attraverso Cloudflare WARP: i siti vedono un indirizzo di Cloudflare, non quello di casa. La prima volta installa Cloudflare WARP e chiede la password una volta sola. WARP gira in una stanza di rete separata, così il PC e Tailscale non vengono toccati, e se WARP cade chi usa l'exit node resta senza internet invece di uscire scoperto. Si accende e spegne anche dal telefono (Configura → *WARP*), che dice da solo all'app Tailscale di uscire dal PC.

**Novità 0.13.0** — **Video con audio e video lunghi**: dici "fammi un video di 40 secondi di…" e un server video lo crea in sottofondo (di solito il tuo PC con LTX-2.5 dietro la API key, oppure OpenAI Sora); quando è pronto si apre e compare in chat. I video lunghi (fino a 60 s) si fanno a pezzi da 5 s ripartendo dall'ultimo fotogramma, così bastano 12 GB di VRAM, poi si uniscono con audio normalizzato. Nuova sezione Personalizza → *Video*: servizio, chiave, modello, risoluzione, upscaler (Real-ESRGAN o SeedVR2), stacco netto o dissolvenza tra le parti, fade e formato WhatsApp; si può anche chiedere un titolo, una voce narrante o di animare un'immagine. In Personalizza → *Immagini* ora scegli anche la **risoluzione** (1024, 1536, 2048) e l'**upscaler** AI (1080p, 1440p, 4K) per i server NEXUS.

**Novità 0.12.0** — **Capo degli agenti di programmazione**: dici "di' a Claude di sistemare i test in nexus" o "fai scrivere a Codex il README" e NEXUS fa lavorare in background Claude Code, Codex, Gemini CLI o opencode nel progetto giusto (lo trova dal nome), senza aprire nessun terminale. Puoi tenerne al lavoro più di uno insieme. Quando un agente chiede un permesso NEXUS te lo dice a voce ("Sì, sempre o no?") e lo mostra nel notch con i tasti; se fa una domanda te la legge e gli manda la tua risposta; alla fine ti dice cosa ha fatto. Personalizza → *Agenti* decide cosa passa da solo (di base: letture e modifiche dentro il progetto); i comandi pericolosi (rm -r, git push, sudo…) si confermano solo col tasto. Telefono e orologio possono comandare gli stessi agenti attraverso questo PC.

**Novità 0.11.0** — **Immagini a scelta**: Personalizza → *Immagini* decide chi le crea: *Su questo PC* (Z-Image-Turbo, gratis e privato), *Da un cervello* (uno dei provider già messi in Cervello, con il modello che vuoi) oppure *Altro provider* con indirizzo, chiave e modello (pronti: OpenAI, Google Nano Banana, OpenRouter, xAI Grok, Together FLUX, o qualsiasi server compatibile OpenAI). *Trova modelli* elenca quelli del servizio che fanno immagini. Vale anche per il telefono e l'orologio che usano questo PC.

**Novità 0.10.0** — **Modelli quantizzati**: in Personalizza → Modelli ogni risultato ha *Quantizzazioni*: tutte le versioni del modello (q4_K_M, q8_0, bf16…) con la dimensione e il colore che dice se entra nella scheda video; un clic e si scarica. Nuova fonte di ricerca **Hugging Face (GGUF)**: tutti i GGUF di un repo (IQ2, Q3, Q4, Q5, Q6, Q8, F16, UD-…) scaricati da Ollama con `hf.co/repo:QUANT` (e se Ollama non li regge parte llama.cpp).

**Novità 0.9.0** — **Nella lingua del tuo sistema**: NEXUS parla, ascolta e risponde nella lingua del sistema operativo (italiano, inglese, spagnolo, francese, tedesco o portoghese, con una voce adatta scaricata da sola) e le scritte dell'app sono in italiano o in inglese. Per forzare una lingua: `"language": "en"` in config.json ("auto" = quella del sistema). Quando un modello gira su llama.cpp NEXUS non lo dice più: nel notch resta solo *Ci penso*.

**Novità 0.8.0** — **llama.cpp per i modelli che Ollama non regge**: se Ollama non riesce a far partire un modello (architettura troppo nuova come Inkling 2, errore "wrong shape", memoria della scheda video finita), NEXUS lo fa girare da solo con llama.cpp usando gli stessi file già scaricati da Ollama, e se lo ricorda per le volte dopo. llama.cpp si scarica da solo la prima volta (build ufficiale: CUDA se c'è, altrimenti Vulkan) e compare in *Attorno a NEXUS* con il tasto per aggiornarlo. Funziona anche quando la domanda arriva dal telefono. La parte di domanda già letta (istruzioni e strumenti) resta in memoria e su disco: con i modelli grandi la prima domanda è lenta, le altre molto più veloci. llama-server si spegne da solo dopo 10 minuti fermo e libera la scheda video.

**Novità 0.7.0** — *Controlla aggiornamenti* guarda anche quello che sta attorno a NEXUS (Personalizza → Aggiornamenti → *Attorno a NEXUS*): la versione di **Ollama** (e se la nuova è già arrivata nei pacchetti del sistema), i **modelli** scaricati che su ollama.com hanno una versione nuova (si aggiornano con un tasto) e i **programmi del sistema** che NEXUS usa (screenshot, OCR, Tailscale, Qt…). Su Linux il tasto apre un terminale con l'aggiornamento del sistema (la password la scrivi tu), su Windows aggiorna Ollama e gli altri programmi con winget. Se un modello chiede un Ollama più nuovo, NEXUS te lo dice e ti porta lì.

**Novità 0.6.0** — Più compiti insieme: mentre NEXUS lavora puoi dire di nuovo "Ehi Nexus, …" e ti risponde subito, con l'altro compito che continua in background (schermo, mouse e browser li usa uno alla volta). Un compito per desktop virtuale (KDE, Mint e gli altri X11): le finestre restano sul desktop dove l'hai chiesto. "Ehi Nexus basta" (o "stop", "zitto") lo zittisce anche mentre parla e ferma il compito; nel notch c'è l'elenco dei compiti con la ✕. Ctrl+V nella chat incolla immagini e file, Ctrl+C e il pulsante copia copiano le risposte. Risolto "non ho lo strumento screenshot": se NEXUS partiva prima della sessione grafica non vedeva lo schermo.

**Novità 0.5.3** — Il notch non sparisce più dopo aver chiuso il coperchio, la sospensione o il cambio di monitor: quando lo schermo torna, NEXUS lo ricrea da solo.

**Novità 0.5.2** — Con Playwright attivo, *apri un sito* e *cerca* passano dal browser pilotato (prima aprivano il browser normale e Playwright restava inutilizzato): NEXUS legge la pagina e può continuare a cliccare e scrivere. Node.js viene trovato anche se installato con nvm.

**Novità 0.5.1** — Al primo avvio NEXUS scarica il riconoscimento vocale (Whisper, 1,6 GB): prima sembrava bloccato, ora nel notch compare l'avanzamento ("Scarico il riconoscimento vocale… 42% · 700 di 1600 MB"). I prossimi avvii sono immediati.

**Novità 0.5.0**
- **Personalità**: Personalizza → Ascolto → *Personalità*: scrivi come deve parlare (o tocca un esempio: Simpatico, Formale, Ironico, Coach, Pirata, Essenziale)
- **Usa il browser al posto tuo** (Playwright): apre i siti, legge le pagine, clicca e compila i moduli nel tuo browser predefinito (Chrome, Edge, Brave, Chromium… o Firefox). Serve Node.js. Login e pagamenti li fai tu
- **Ehi <nome> sistemato**: il saluto è obbligatorio ("robot" da solo o "il robot è rotto" non lo svegliano più) e capisce anche la pronuncia italiana "ehirobot". Nuovo: **La tua voce** → registra "Ehi <nome>" 3 volte e ti riconosce dal suono
- Trascrizione **Massima** (large-v3) per chi vuole meno parole sbagliate

**Novità 0.4.2** — Il primo avvio comincia dai **permessi**: mouse e tastiera (un clic su *Concedi* e la password, funziona subito senza uscire dalla sessione), microfono e lettura dello schermo, ognuno con il suo stato.

**Novità 0.4.1** — *Ehi <nome>* non si attiva più da solo con rumori, silenzio o discorsi normali; aggiungendo un cervello con chiave API l'elenco dei modelli disponibili compare da solo (scrivi per cercare) e *Prova* ti suggerisce il nome giusto; in Aggiornamenti c'è il pulsante **Riavvia**.

**Novità 0.4.0** — **Dagli il nome che vuoi**: Personalizza → Ascolto → *Come si chiama* (es. Marco) e scegli *Ehi Marco* come parola per svegliarlo. Puoi anche dire tutto di fila: “Marco, che tempo fa domani?”. Si presenta col suo nome. La prima volta scarica un piccolo modello (75 MB).

**Novità 0.3.0**
- **Chat**: pulsante 💬 nel notch → finestra con tutte le conversazioni salvate: cerca, riapri (NEXUS ricorda il discorso), nuova chat, elimina; scrivi o parla da lì
- **Modelli**: Personalizza → Modelli → cerca nel catalogo di Ollama, scarica con la barra di avanzamento, usa o elimina. Le taglie in azzurro entrano nella scheda video. Anche a voce: "installa qwen3 da 4b e usalo"

**NEXUS per Linux in un solo file (AppImage)**: lo stesso robot dell'installazione classica, senza script né Python da installare.

**Come si usa:** scarica `NEXUS-*-x86_64.AppImage`, rendilo eseguibile e aprilo:
```
chmod +x NEXUS-*-x86_64.AppImage
./NEXUS-*-x86_64.AppImage
```
Al primo avvio NEXUS si aggiunge al menu delle app e all'avvio automatico, e ti chiede dove deve ragionare:
- **Su questo PC**: installa Ollama (ti chiede la password) e scarica il cervello giusto per la tua scheda video
- **Con un provider**: il tuo PC di casa via Tailscale, OpenAI, Claude, Gemini, Groq…

**Mouse e tastiera virtuali**: li concedi al primo avvio; in alternativa, da terminale:
```
./NEXUS-*-x86_64.AppImage --permessi
```
poi esci e rientra.

Funziona su Ubuntu 22.04+, Linux Mint 21+, Debian 12+, Fedora, Arch/CachyOS (KDE, GNOME, Cinnamon…).
Per leggere lo schermo serve `tesseract` (pacchetto `tesseract-ocr`). Si aggiorna da solo: Personalizza → Aggiornamenti.

Log in caso di problemi: `~/.local/share/nexus/nexus.log`
