# NEXUS: Notch AI for Linux (e Windows, Android, Wear OS)

Un assistente robot **sempre acceso** che vive dentro il tuo PC Linux. Lo svegli con la voce, ti risponde parlando e
**agisce davvero**: apre app e siti, riordina il desktop, guarda lo schermo, usa mouse e tastiera.
Tutto **in locale**, senza abbonamenti e senza limiti.

In alto c'è un **notch come quello del Mac** che mostra cosa sta facendo, con i sottotitoli in diretta.
Con un clic diventa un **casco robot a schermo intero** con il volto a LED, completamente personalizzabile.

![Personalizza](docs/screenshots/personalizza.jpg)

| Natale | Halloween | KDE Plasma |
|---|---|---|
| ![Natale](docs/screenshots/tema-natale.jpg) | ![Halloween](docs/screenshots/tema-halloween.jpg) | ![KDE Plasma](docs/screenshots/tema-plasma.jpg) |

## Cosa sa fare

- **Parola di attivazione** ("Hey Jarvis", "Alexa"…) con openWakeWord, oppure pulsante o scorciatoia (`nexus-ctl listen`)
- **Capisce l'italiano** con Whisper large-v3-turbo: volume normalizzato, parole suggerite (nomi delle app, TV),
  pre-ascolto per non perdere le prime parole; capisce da solo quando hai finito di parlare (Silero VAD)
- **Cervello locale**: Qwen 3.5 con visione e tool, tramite Ollama (4B entra tutto in una GPU da 6 GB)
- **Vede lo schermo**: screenshot e OCR con le posizioni dei testi, così sa dove cliccare
- **Mouse e tastiera su Wayland**: dispositivi virtuali uinput con coordinate assolute, precisi a ogni scala
- **App e giochi**: controlla se un programma c'è, lo installa da Flathub (senza password), installa o avvia
  giochi **Steam** per nome ("installami Portal 2", "avvia Counter-Strike 2")
- **Azioni**: apre app, siti e cartelle, cerca sul web, riordina il desktop (con conferma e annulla), comandi da
  terminale (sempre con conferma), volume, batteria
- **Usa le app per nome dei pulsanti** (Linux): legge pulsanti, campi e menu con l'accessibilità (AT-SPI) e li preme
  o ci scrive senza foto dello schermo, molto più veloce e preciso; screenshot e OCR restano per le app che non li espongono
- **Comandi istantanei**: "apri Firefox", "scorri giù", "nuova scheda", "volume al 40" partono subito, senza il modello
- **Correzioni al volo**: mentre lavora sullo schermo di' "Ehi Nexus, no, l'altro" e la correzione entra nel compito in corso
- **Comandi tu**: se muovi il mouse si mette in pausa, **Esc due volte** lo ferma (legge mouse e tastiera solo mentre
  usa il PC, senza salvare niente). Su GNOME una cornice dice quando sta usando il computer
- **Ti chiede prima** di inviare, pubblicare, comprare o cancellare, **anche in Automode** (riconosce le scritte dei
  pulsanti: riduce gli errori, non li esclude)
- **Spazi di lavoro** (GNOME): sa dove sta ogni finestra; "apri il browser" lo porta da te, "sposta la calcolatrice qui"
- **Scarica app a voce**: "mi scarichi VLC" da Flathub (solo l'app con quel nome); per i siti come ChatGPT aggiunge un'app web
- **Parlato continuo** (facoltativo, Personalizza o "parlato continuo"): parli senza parola di attivazione. Sente
  tutto, quindi con TV o altre persone può fare cose non chieste
- **Timer e promemoria**: "timer di 5 minuti", "ricordami tra un'ora di chiamare", "quanto manca?"; restano anche dopo un riavvio
- **Ti indica dove cliccare** (GNOME): "dove attivo il tema scuro?" → cerchi, frecce e note sullo schermo
- **Disegna e scrive sullo schermo** (GNOME): "disegna un cuore rosso sullo schermo", "scrivi torno subito sullo
  schermo", "metti una nota: chiamare Marco". Restano finché dici "pulisci lo schermo" (le note hanno la ×) e i clic
  passano alle finestre sotto. Ha figure pronte (pupazzo di neve, albero di Natale, casa, gatto, cane, bicicletta…); il
  resto lo disegna il modello, e con un modello piccolo viene più approssimativo
- **"Cos'è questo?"** (GNOME): indica col mouse e chiedi; guarda da vicino la zona attorno al puntatore
- **Google Calendar**: "crea un evento fra un'ora chiamato Marco" apre l'evento già compilato nel browser e lo salva
  (subito, senza il modello; serve essere entrati con Google nel browser)
- **App in primo piano** (GNOME): "apri la calcolatrice" o "metti Calendar sullo schermo" la mostrano davanti alle altre
- **Finestre**: "metti Firefox a destra e LibreOffice Writer a sinistra", massimizza, riduci, chiudi
  (tramite script KWin; le app non aperte vengono aperte da sole)
- **Schermo sulla TV**: "condividi lo schermo sulla TV Cucina". Trova le TV in rete (Miracast, Chromecast) e usa
  GNOME Network Displays (Flatpak `org.gnome.NetworkDisplays`)
- **Immagini**: "fammi un'immagine di…" → **Z-Image-Turbo** in locale (stable-diffusion.cpp, circa 40-60 s su
  RTX 3060 6 GB). Un "vigile della GPU" scarica il cervello prima di disegnare, così non si superano i 6 GB
  Oppure, da Personalizza → *Immagini*: uno dei cervelli già messi (OpenAI, Gemini, OpenRouter…) con il modello che vuoi,
  o un altro provider con indirizzo, chiave e modello (OpenAI, Google Nano Banana, OpenRouter, xAI, Together FLUX,
  qualsiasi server compatibile OpenAI). Lo stesso su telefono (Configura → Immagini) e orologio: l'orologio chiede
  l'immagine al telefono, che la salva in Galleria, e la mostra sullo schermo. Si sceglie anche la **risoluzione**
  (1024, 1536 o 2048) e l'**upscaler** AI (1080p, 1440p, 4K con Real-ESRGAN, fatto dal server NEXUS)
- **Video con audio**: "fammi un video di 40 secondi di una barca in tempesta" → un server video (di solito il tuo PC
  con **LTX-2.5** dietro la API key, oppure OpenAI Sora) lo crea in sottofondo. I video lunghi (fino a 60 s) si fanno a
  pezzi da 5 s ripartendo ogni volta dall'**ultimo fotogramma**, così bastano 12 GB di VRAM; poi si uniscono con audio
  normalizzato. Personalizza → *Video* (telefono: Configura → *Video*) sceglie risoluzione, upscaler (Real-ESRGAN o
  SeedVR2), stacco netto o dissolvenza tra le parti, fade, formato WhatsApp. Si può animare l'ultima immagine creata e
  chiedere titolo e voce narrante. Quando è pronto arriva in chat (e sul telefono una notifica e la Galleria)
- **Montaggi e modifiche**: manda in chat video, foto e una canzone e di' "montalo" → NEXUS trova i battiti della musica,
  sceglie i pezzi migliori e li taglia **a ritmo**, con dissolvenze, colori, effetti sui colpi forti, titolo e audio
  normalizzato (ffmpeg, incluso nell'app). A parole modifica anche foto e video: taglia, velocizza, ruota, verticale per
  TikTok o WhatsApp, colori, scritte, musica sotto, togli o estrai l'audio, GIF, una foto da un video. **Foto con l'AI**:
  "togli lo sfondo", "fallo di sera". **Video da un'immagine di partenza e una di arrivo** (LTX finisce esattamente
  sulla seconda). **Video modificati con l'AI**: "fallo in stile cartone", "mettici la neve" → LTX ridisegna
  il tuo video seguendone movimento e inquadrature, con l'audio originale. Dal telefono: tasto **+** in chat per
  allegare, il lavoro lo fa il tuo PC e il risultato torna in chat
- **WARP per l'exit node Tailscale** (spento finché non lo accendi): Personalizza → *Tailscale* → *Accendi WARP*.
  Telefono, portatile e ogni dispositivo della tua rete Tailscale che usa questo PC come **exit node** esce su internet
  cifrato attraverso **Cloudflare WARP**: i siti vedono un indirizzo di Cloudflare, non quello di casa. Su Linux WARP
  gira in una stanza di rete separata, così il PC e Tailscale non vengono toccati; se WARP cade, chi usa l'exit node
  resta senza internet invece di uscire scoperto. La prima volta installa WARP e chiede la password, poi si accende e
  spegne anche dal telefono (Configura → *WARP*), che dice da solo all'app Tailscale di usare il PC come uscita.
  **Scegli dove**: questo PC o un altro PC della rete con NEXUS (*Cerca altri PC*); con *Anche il traffico del PC*
  passa da WARP anche tutto quello che esce dal PC (Tailscale resta comunque fuori)
- **Capo degli agenti di programmazione**: "Ehi Nexus, di' a Claude di sistemare i test in nexus e a Codex di scrivere il
  README di dama gpu" → **Claude Code, Codex, Gemini CLI e opencode** lavorano in background nei tuoi progetti, senza aprire
  un terminale (protocollo ACP; per Claude e Codex NEXUS installa da solo gli adattatori `claude-agent-acp` e `codex-acp`
  con npm). Quando un agente chiede un permesso NEXUS te lo legge ("Claude vuole eseguire npm test. Sì, sempre o no?") e
  lo mostra nel notch con i tasti; le sue domande te le gira e ti dice quando ha finito. Lo stesso da telefono (scheda
  *Agenti* e notifiche con Sì/No, che arrivano anche sull'orologio) e dall'orologio (a voce o dalla sua schermata).
  Regola dei permessi in Personalizza → *Agenti*: chiedi tutto, modifiche nel progetto da sole (predefinita), tutto da solo.
  I comandi pericolosi (rm -r, git push, sudo…) li chiede sempre e si confermano solo col tasto, mai a voce
- **Aggiornamenti**: Personalizza → Aggiornamenti → "Aggiorna ora" (git pull + riavvio). Anche l'app Android
  si aggiorna da sola dalle release
- **Modelli quantizzati**: Personalizza → Modelli → *Quantizzazioni* mostra tutte le versioni (q4_K_M, q8_0, bf16…) di
  ollama.com, oppure i GGUF di Hugging Face (`hf.co/repo:QUANT`); anche sul telefono e sull'orologio per i modelli sul dispositivo
- **Lingua del sistema**: PC, telefono e orologio parlano, ascoltano e rispondono nella lingua del sistema operativo
  (it, en, es, fr, de, pt, con la voce adatta); le scritte sono in italiano o in inglese (dizionario in `ui/qml/i18n/en.json`,
  lo stesso per PC, telefono e orologio). Per forzarla: `"language": "en"` in config.json
- **llama.cpp per i modelli che Ollama non regge** (es. Inkling 2): se Ollama non carica un modello, NEXUS lo fa girare
  con llama.cpp (scaricato da solo, build ufficiale CUDA/Vulkan) usando gli stessi file di Ollama, anche per il telefono.
  In config: `llamacpp_models` (modelli che vanno lì) e `llamacpp_bin` (un tuo llama-server)
- **Aggiornamenti attorno a NEXUS** ("Controlla"): versione di Ollama (anche se la nuova è già nei pacchetti del
  sistema), modelli scaricati che su ollama.com hanno una versione nuova (si aggiornano con un tasto) e programmi del
  sistema usati da NEXUS (screenshot, OCR, Tailscale, Qt…: su Linux apre un terminale con `pacman -Syu` / `apt upgrade`
  / `dnf upgrade`, su Windows usa winget). Dal telefono vedi anche NEXUS e Ollama del PC (puoi far aggiornare i
  modelli del PC) e l'app dell'orologio, che si apre da sola per aggiornarsi
- **Terminale e tool diretti**: comandi bash (la cartella resta tra un comando e l'altro), file, appunti, musica,
  luminosità, promemoria, pagine web, Wi-Fi/Bluetooth, processi, blocco/spegnimento. L'agente li preferisce allo schermo
- **Automode / Manuale**: "Hey Jarvis, mettiti in automode" → niente più conferme (anche dal notch o dalle impostazioni);
  i comandi distruttivi restano sempre bloccati
- **Webcam**: "guarda la telecamera, cosa vedi?" → foto e descrizione (schiarisce da sola le stanze buie)
- **Cervello di riserva**: se il cervello scelto non risponde, NEXUS chiede se passare a quello locale (in automode lo fa da solo)
- **Non si chiude per sbaglio**: Alt+F4 viene ignorato, si esce solo da Personalizza → Esci da NEXUS
- **Voce robotica** in italiano (Piper e un filtro robot regolabile) e sottotitoli karaoke sincronizzati
- **Stop vero**: ferma subito voce, ascolto e ragionamento. Anche a voce: **"Ehi Nexus basta"** (o "stop", "zitto")
  lo zittisce subito mentre parla e ferma il compito del desktop dove sei; "basta tutto" li ferma tutti
- **Più compiti insieme**: mentre lavora puoi dire di nuovo "Ehi Nexus, …" e ti risponde subito, mentre l'altro
  compito continua in background. Schermo, mouse e browser li usa un compito alla volta (l'altro aspetta il suo turno).
  Il notch mostra l'elenco dei compiti con una ✕ per fermarne uno
- **Un compito per desktop virtuale** (KDE Plasma, Cinnamon/Mint e gli altri X11): chiedi qualcosa sul desktop 1,
  passa al 2 e chiedi altro. Le finestre che apre un compito restano sul suo desktop; se gli servono schermo e mouse
  aspetta che torni lì. Ogni desktop ha la sua memoria della conversazione
- **Incolla e copia nella chat**: Ctrl+V nel notch o nella finestra Chat allega immagini (screenshot, "copia
  immagine") e file copiati dal file manager; puoi anche trascinarli. Le risposte si selezionano e si copiano
  (Ctrl+C o il pulsante copia)

## App Android (telefono e tablet)

In `android/` c'è NEXUS per Android: **tieni premuto il tasto laterale** (al posto di Gemini) e si apre il robot.
- Apre app, siti, YouTube, sveglie, timer, chiamate e SMS, WhatsApp, navigatore, torcia, volume, impostazioni
- Con l'accessibilità legge lo schermo, tocca pulsanti, scrive, scorre e usa i tasti di sistema
- Controlli del telefono: Non disturbare, suoneria, luminosità, rotazione, qualsiasi interruttore delle impostazioni rapide
- Fotocamera frontale/posteriore ("cosa vedi?"), terminale, automode, cervello di riserva se quello scelto non risponde
- Stessi provider del PC (il tuo PC via Tailscale, OpenAI, Claude, Gemini, Groq…, o **Ollama sul telefono** dentro NEXUS)
- Stesso aspetto: temi, colori, forme ed editor di disegno a LED; layout apposta per i tablet
- Immagini e **video lunghi con audio** dal tuo PC (API key) o da altri servizi, con risoluzione e upscaler a scelta
- **Allegati in chat** (tasto **+**): foto, video e canzoni da montare a ritmo, modificare, animare (immagine di partenza
  e di arrivo) o ridisegnare con l'AI (foto e video, anche con LTX); il lavoro lo fa il tuo PC e il risultato torna
  in chat e in Galleria
- **Agenti come chat**: scheda *Agenti* → scegli Claude Code, Codex, Gemini o opencode e il progetto → *Avvia* e gli scrivi
  come in una chat, con i permessi Sì/Sempre/No; funziona col PC con NEXUS o con il PC della API key
- **WARP**: Configura → *WARP*, scegli dove e *Accendi*: tutto il telefono esce da un tuo PC cifrato da Cloudflare WARP
  (serve l'app Tailscale), oppure *Solo questo telefono* con l'app 1.1.1.1 di Cloudflare

Scarica l'APK dalle [Release](https://github.com/ALEXLIONBIT/notch-nexus-ai-for-linux/releases). Poi in **Configura**:
microfono, cervello, assistente digitale (Impostazioni → App → App predefinite → Assistente digitale → NEXUS)
e accessibilità. Su Samsung: Funzioni avanzate → Tasto laterale → Tieni premuto → Assistente digitale.

Compilare da soli: `cd android && ./gradlew assembleDebug` (serve Android SDK, JDK 17).

## Windows 10/11

NEXUS gira anche su **Windows**: stesso notch, stesso casco a LED, stessa voce. Scarica `NEXUS-Setup-*.exe`
dalle [Release](https://github.com/ALEXLIONBIT/notch-nexus-ai-for-linux/releases) (cerca "NEXUS per Windows") e aprilo:
non servono permessi da amministratore. Al primo avvio scegli dove ragiona il robot: **su questo PC** (installa da solo
Ollama e il modello giusto per la tua scheda video) oppure **con un provider** (il tuo PC via Tailscale, OpenAI, Claude…).

| Funzione | Linux | Windows |
|---|---|---|
| Mouse e tastiera | uinput (evdev) | SendInput (testo in Unicode, accenti ok) |
| Finestre | script KWin | GNOME: estensione «NEXUS notch»; altri: `wmctrl` |
| App | file `.desktop`, Flathub | menu Start + app dello Store, **winget** |
| Terminale | bash | **PowerShell** |
| Leggere lo schermo | Spectacle + Tesseract | screenshot + **OCR integrato in Windows** |
| Schermo sulla TV | GNOME Network Displays | Miracast (Win+K) |
| Aggiornamenti | git pull | scarica la nuova release e si reinstalla da solo |

Log: `%LOCALAPPDATA%\NEXUS\nexus.log` · Impostazioni: `%APPDATA%\NEXUS\config.json`.
La build è automatica (GitHub Actions su un Windows vero): `windows/build.py` crea l'app con PyInstaller, la prova
con `NEXUS.exe --selftest` (app, finestre, mouse, OCR, PowerShell, voce, Whisper, cervello, interfaccia) e la
impacchetta con Inno Setup. Si pubblica con un tag `windows-vX.Y.Z`.

## Wear OS (orologio)

In `android/wear/` c'è **NEXUS per Wear OS** (Wear OS 3+: Galaxy Watch 4 e successivi, Pixel Watch…): il robot sul
polso, con la faccia a LED adattata allo schermo tondo. Tocca la faccia (o il microfono) e parla.
- Va su internet da solo (Wi-Fi/LTE dell'orologio o tramite il telefono) e parla direttamente con il tuo cervello
- **Ricerche sul web** con risposte brevi, **meteo**, timer e promemoria, sveglie, app dell'orologio,
  battito cardiaco, volume, musica, torcia, navigatore; apre i link sul telefono
- Cervelli, aspetto e voce arrivano **dall'app NEXUS del telefono** da soli (Cervello → "Invia all'orologio")
- Si può mettere sul tasto dell'orologio come assistente; chat scorrevole con la corona, tastiera per scrivere

Installazione: scarica `nexus-wear-*.apk` dalle Release e installalo sull'orologio con ADB
(`adb pair` / `adb connect` dal debug wireless dell'orologio, poi `adb install nexus-wear-*.apk`).
L'app del telefono e quella dell'orologio devono essere firmate con la stessa chiave.

## Chat e modelli

- **Chat salvate** (desktop, telefono, orologio): ogni conversazione resta salvata. Dal pulsante 💬 del notch (o dalla scheda
  Chat del telefono, o da "Chat salvate" sull'orologio) le rivedi, le cerchi, le riapri e continui da dove eri rimasto.
- **Modelli** sul PC: Personalizza → Modelli cerca nel catalogo di Ollama, scarica e cambia cervello con un clic
  (o a voce: "installa gemma3 da 4b e usalo").
- **Modelli sul telefono e sull'orologio**: Cervello → Modelli sul telefono / sull'orologio. Girano sul dispositivo con
  llama.cpp, anche senza internet: consigliati da Gemma 3 270M e Qwen 2.5 0.5B (orologio) fino a Qwen 3 4B (telefono),
  oppure qualsiasi GGUF cercato su Hugging Face.
- **Ollama sul telefono, senza Termux** (app 0.12.0): NEXUS stesso fa da Ollama su `127.0.0.1:11434` (API `/api/tags`,
  `/api/chat`, `/api/generate`, `/api/pull`, `/v1/chat/completions`…) e fa girare i modelli con il suo llama.cpp.
  Si accende da solo quando sul telefono c'è un modello. I modelli di ollama.com si scaricano per nome
  (`qwen3:1.7b`, `gemma3:1b`…) da Modelli sul telefono → *Da ollama.com*, oppure con il cervello "Ollama sul telefono":
  in Impostazioni → Aggiornamenti compare *Installa* per il modello che manca e *Aggiorna* quando su ollama.com ne esce
  una versione nuova. Se c'è già un Ollama di Termux sulla porta, NEXUS usa quello.

## Provider: dove gira il cervello

Non serve per forza un PC potente. Da **Personalizza → Cervello** aggiungi uno o più provider e scegli quale usare:

| Provider | Quando usarlo |
|---|---|
| **Ollama su questo PC** | tutto offline, se hai una GPU |
| **Ollama su un altro PC** (in casa o via **Tailscale**, es. `http://100.x.y.z:11434`) | laptop leggero e PC fisso potente. Sull'altro PC avvia Ollama con `OLLAMA_HOST=0.0.0.0` |
| **OpenAI, Anthropic, Google Gemini, Groq, OpenRouter** | con chiave API, per qualsiasi PC |
| **LM Studio, vLLM, llama.cpp** o qualsiasi server compatibile OpenAI | server tuo in rete |

Voce, finestre, mouse e TV girano sempre sul tuo PC; solo il "ragionamento" va al provider.

**Telefono e tablet sul tuo PC**: NEXUS apre una porta locale (`127.0.0.1:8766`) che inoltra il cervello e crea
immagini. Rendila raggiungibile solo dai tuoi dispositivi con `sudo tailscale serve --bg --tcp 11434 tcp://localhost:8766`
e nell'app metti `http://IP-TAILSCALE-DEL-PC:11434` sia come cervello sia come server immagini.
Anche la **trascrizione** può essere precisa (Whisper turbo), leggera (Whisper small) oppure online (OpenAI/Groq).
Le chiavi API restano solo in `config.json` sul tuo PC, che non va mai su GitHub.

## Personalizzazione

- **Temi**: Perla, Grafite, OLED, Natale (neve e cappello), Halloween (zucca e pipistrelli), KDE Plasma
- **Colori liberi**: principale, secondario, guscio, sfondo
- **Faccia**: occhi tondi, quadrati, linee, triangoli, cuori; bocche diverse; LED tondi o a pixel; bagliore
- **Corpo**: casco a capsula, tondo, TV o cubo; antenne; orecchie
- **Disegna il tuo robot**: editor a LED con 9 colori. I tuoi occhi e la tua bocca continuano a sbattere le
  palpebre e a parlare

![Editor](docs/screenshots/editor.jpg)

## Requisiti

- Linux: **KDE Plasma** (Wayland o X11) oppure **Linux Mint / Ubuntu / Debian** (Cinnamon, MATE, XFCE su X11)
- Per il cervello locale: GPU NVIDIA consigliata (testato su RTX 3060 6 GB). Su PC leggeri usa un **provider**
  (altro PC in rete o Tailscale, oppure API online)
- Microfono e casse

| Funzione | KDE Plasma | Linux Mint / altri desktop |
|---|---|---|
| Notch | layer-shell in alto al centro, nascosto dalle finestre a schermo intero | GNOME: estensione nella barra a sinistra, nascosta a schermo intero; altri: finestra senza bordi in alto |
| Finestre | script KWin | `wmctrl` |
| Screenshot | Spectacle | GNOME: estensione «NEXUS notch»; altri: gnome-screenshot / X11 |
| Scrivere testo | wl-clipboard | xclip |

> Testato su CachyOS + KDE Plasma. Il supporto per Linux Mint è nuovo: se qualcosa non va, apri una issue.

## Installazione

### In un file: AppImage (il modo più semplice)

Scarica `NEXUS-*-x86_64.AppImage` dalle [release](https://github.com/ALEXLIONBIT/notch-nexus-ai-for-linux/releases)
(quelle `linux-v*`) e aprilo:

```bash
chmod +x NEXUS-*-x86_64.AppImage && ./NEXUS-*-x86_64.AppImage
./NEXUS-*-x86_64.AppImage --permessi    # una volta sola: mouse e tastiera virtuali, poi esci e rientra
```

Al primo avvio si mette nel menu delle app e nell'avvio automatico e chiede dove gira il cervello (Ollama su questo
PC oppure un provider). Si aggiorna da solo. Funziona su Ubuntu 22.04+, Mint, Debian, Fedora, Arch/CachyOS.
Nell'AppImage il notch è una finestra normale: il layer-shell di KDE c'è solo con l'installazione qui sotto.

### Dal codice (script)

```bash
git clone https://github.com/ALEXLIONBIT/notch-nexus-ai-for-linux.git ~/nexus
cd ~/nexus && ./scripts/install.sh
```

Lo script riconosce da solo **pacman** (Arch, CachyOS) o **apt** (Ubuntu, Linux Mint, Debian) e installa tutto:
pacchetti, Python, voci, Whisper, Ollama con il modello, permessi per mouse e tastiera e avvio automatico.
Dopo, esci e rientra una volta, perché serve il gruppo `input` per mouse e tastiera.

**PC poco potente?** Usa `NEXUS_NO_OLLAMA=1 ./scripts/install.sh`, poi da Personalizza → Cervello aggiungi un
provider (un altro PC con Ollama in casa o via Tailscale, oppure OpenAI, Groq…) e scegli la trascrizione
"leggera" oppure "online".

Le impostazioni personali vanno in `config.json`, creato al primo salvataggio dalla UI. Per esempio
`"user_name": "Mario"` fa sì che il robot ti chiami per nome, e `"model": "qwen3.5:9b"` cambia cervello.

> ⚠️ Con GPU da 6 GB carica **un solo modello** per volta: più modelli CUDA insieme possono bloccare il driver NVIDIA.

## Come è fatto

```
mic → wake word → Whisper → Qwen (Ollama, tool calling) → azioni (app, file, schermo, mouse/tastiera)
                                    ↓
                         Piper (voce robot) + eventi → UI (notch + casco, PySide6/QML + layer-shell)
```

- `backend/nexus/`: voce, cervello, tool (Python 3.11)
- `ui/`: notch e casco robot (QML), temi ed editor
- Backend e UI comunicano con JSON su `127.0.0.1:8765`

## English

NEXUS is an always-on, voice-driven AI assistant for Linux (KDE Plasma / Wayland). It shows a macOS-style
notch with live subtitles and a fully customizable LED-face robot helmet. Everything runs locally: openWakeWord,
faster-whisper, Qwen 3.5 via Ollama (vision and tool calling) and Piper TTS. It can open apps, read the screen with
OCR, and control the mouse and keyboard through uinput. The UI is in Italian for now.

## Licenze

- Codice: MIT (vedi `LICENSE`)
- Font Doto e Manrope: SIL Open Font License 1.1 (`ui/fonts/OFL-*.txt`)
- Modelli scaricati a parte con le loro licenze: Qwen (Apache 2.0), Whisper (MIT), Piper voices, openWakeWord
