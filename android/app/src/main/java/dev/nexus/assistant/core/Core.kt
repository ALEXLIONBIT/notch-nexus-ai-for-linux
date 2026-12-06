package dev.nexus.assistant.core

import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.speech.RecognitionListener
import android.speech.RecognitionService
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import kotlinx.coroutines.CoroutineScope
import android.util.Log
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** Una riga della chat. files = allegati dell'utente o risultati di NEXUS (foto, video, audio) da mostrare sotto il testo. */
data class ChatLine(val fromUser: Boolean, val text: String, val image: String? = null, val video: String? = null,
                    val files: List<String> = emptyList())

/** Stato condiviso + cervello + voce. Vive per tutta l'app (anche se la finestra assistente si chiude). */
object Core {
    lateinit var app: Context
    val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)

    // stato per la UI
    var state by mutableStateOf("idle")          // idle | listening | thinking | acting | speaking | error
    var detail by mutableStateOf("")
    var transcript by mutableStateOf("")
    var reply by mutableStateOf("")
    var sayText by mutableStateOf("")
    var sayProgress by mutableStateOf(0f)
    var level by mutableStateOf(0f)
    var happy by mutableStateOf(false)
    val steps = mutableStateListOf<String>()
    val chat = mutableStateListOf<ChatLine>()
    var hideRequest by mutableIntStateOf(0)
    var lastImage by mutableStateOf<String?>(null)
    private var lastVideo: String? = null                 // video fatto in questo giro (montaggio, modifica)
    private val lastFiles = mutableListOf<String>()       // altri risultati (audio…)
    var confirmText by mutableStateOf("")
    private var confirmWait: kotlinx.coroutines.CompletableDeferred<Boolean>? = null

    /** Chiede conferma (in automode risponde sì da sola). */
    suspend fun confirm(question: String): Boolean {
        if (Prefs.autoMode) { steps.add(tr("Automode: procedo")); return true }
        val d = kotlinx.coroutines.CompletableDeferred<Boolean>()
        confirmWait = d; confirmText = question
        val ok = kotlinx.coroutines.withTimeoutOrNull(45_000) { d.await() } ?: false
        confirmText = ""; confirmWait = null
        return ok
    }
    fun answerConfirm(ok: Boolean) { confirmWait?.complete(ok) }

    private var lastPartialAt = 0L

    private var tts: TextToSpeech? = null
    private var ttsReady = false
    private var recognizer: SpeechRecognizer? = null
    private var job: Job? = null
    private var history = mutableListOf<Msg>()
    private var lastTurn = 0L

    // ------------------------------------------------------------ chat salvate
    var chatId by mutableStateOf("")
    var chatTitle by mutableStateOf("")
    private var chatCreated = 0L

    /** Prima di ogni domanda: dopo 5 minuti di pausa comincia una chat nuova (la vecchia resta salvata). */
    private fun beginTurn() {
        val now = System.currentTimeMillis()
        if (chatId.isEmpty() || now - lastTurn > 5 * 60_000) {
            chatId = Chats.newId(); chatTitle = ""; chatCreated = now
            chat.clear(); history.clear(); lastTurn = now
        }
    }

    private fun persist() {
        val c = SavedChat(chatId, chatTitle, chatCreated, chat.toList(), history.toList())
        scope.launch(Dispatchers.IO) { runCatching { Chats.save(app, c) } }
    }

    /** Un video finito in sottofondo (o fallito): compare nella chat attuale, anche se nel frattempo si è parlato d'altro. */
    fun addVideo(path: String?, text: String) {
        if (chatId.isEmpty()) { chatId = Chats.newId(); chatCreated = System.currentTimeMillis() }
        chat.add(ChatLine(false, text, video = path))
        persist()
    }

    /** Riapre una chat salvata: si vede la conversazione e il cervello ricorda il discorso. */
    fun openChat(id: String) {
        val c = Chats.load(app, id) ?: return
        job?.cancel()
        chatId = c.id; chatTitle = c.title; chatCreated = c.created
        chat.clear(); chat.addAll(c.lines)
        history = c.history.toMutableList()
        lastTurn = System.currentTimeMillis()
        transcript = ""; reply = ""
    }

    /** Se il cervello è un modello sul dispositivo, lo prepara in background. */
    fun warmup() {
        val p = Prefs.active() ?: return
        if (p.kind != "device" && !LocalOllama.isLocal(p)) return
        scope.launch { Llm.warmup(p, systemPrompt(), Tools(app, onStep = {}, hideUi = {}, onImage = {}, confirm = { false }).schemas) }
    }

    fun newChat() {
        job?.cancel()
        chatId = ""; chatTitle = ""; chat.clear(); history.clear(); transcript = ""; reply = ""
    }
    @Volatile private var cancelled = false

    fun init(ctx: Context) {
        app = ctx.applicationContext
        tts = TextToSpeech(app) { st ->
            ttsReady = st == TextToSpeech.SUCCESS
            tts?.language = L.locale
        }
        tts?.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
            override fun onStart(id: String?) { scope.launch { state = "speaking" } }
            override fun onRangeStart(id: String?, start: Int, end: Int, frame: Int) {
                scope.launch { if (sayText.isNotEmpty()) sayProgress = end.toFloat() / sayText.length; level = 0.55f + Math.random().toFloat() * 0.45f }
            }
            override fun onDone(id: String?) { scope.launch { afterSpeech() } }
            @Deprecated("Deprecated in Java") override fun onError(id: String?) { scope.launch { afterSpeech() } }
        })
        // la "bocca" si chiude piano tra una parola e l'altra
        scope.launch { while (isActive) { delay(50); if (level > 0f) level = (level - 0.08f).coerceAtLeast(0f) } }
    }

    // ------------------------------------------------------------ ascolto
    /**
     * Riconoscitori vocali da provare, dal più affidabile: app Google, Riconoscimento di Google (tts), gli altri del telefono
     * (es. Samsung), quello predefinito di sistema e per ultimo Android System Intelligence (spesso non va con le app).
     * null = quello predefinito di sistema.
     */
    private fun recognizerCandidates(): List<ComponentName?> {
        val list = app.packageManager.queryIntentServices(Intent(RecognitionService.SERVICE_INTERFACE), 0)
            .map { ComponentName(it.serviceInfo.packageName, it.serviceInfo.name) }
            .filter { it.packageName != app.packageName }
        val rank = listOf("com.google.android.googlequicksearchbox", "com.google.android.tts")
        val first = rank.mapNotNull { r -> list.firstOrNull { it.packageName == r } }
        val last = list.filter { it.packageName == "com.google.android.as" }
        val middle = list.filter { it !in first && it !in last }
        return first + middle + listOf<ComponentName?>(null) + last
    }

    /** Quante volte l'interfaccia deve chiedere il permesso del microfono (la UI osserva il numero). */
    var micAsk by mutableStateOf(0)
    private var listenTry = 0
    private var listenId = 0

    private fun hasMic() = androidx.core.content.ContextCompat.checkSelfPermission(app, android.Manifest.permission.RECORD_AUDIO) ==
        android.content.pm.PackageManager.PERMISSION_GRANTED

    /**
     * Ascolta una domanda. Prima il riconoscimento vocale del telefono (Google); se non c'è o non va,
     * Whisper dentro NEXUS (sul telefono, ~57 MB scaricati la prima volta). Deve essere chiamato dal thread principale.
     */
    fun listen() {
        stopSpeaking()
        if (!hasMic()) { state = "idle"; detail = tr("Serve il permesso del microfono"); micAsk++; return }
        listenTry = 0
        val id = ++listenId
        // "listening" subito: l'ascolto sempre attivo (WakeService) vede NEXUS occupato e libera il microfono
        state = "listening"; detail = tr("Un attimo…"); transcript = ""
        scope.launch {
            if (WakeService.running) delay(400)
            if (id != listenId || state != "listening") return@launch
            if (recognizerCandidates().size == 1 && !SpeechRecognizer.isRecognitionAvailable(app)) listenWhisper()
            else listenGoogle(withLanguage = true)
        }
    }

    private fun errorText(err: Int) = when (err) {
        SpeechRecognizer.ERROR_NETWORK, SpeechRecognizer.ERROR_NETWORK_TIMEOUT -> tr("niente internet")
        SpeechRecognizer.ERROR_AUDIO -> tr("il microfono è occupato da un'altra app")
        SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS -> tr("manca il permesso del microfono")
        SpeechRecognizer.ERROR_RECOGNIZER_BUSY -> tr("il riconoscimento vocale è occupato")
        12, 13 -> tr("lingua non disponibile")
        else -> tr("errore {}", err)
    }

    private fun listenGoogle(withLanguage: Boolean) {
        recognizer?.destroy()
        val all = recognizerCandidates()
        val comp = all.getOrNull(listenTry)
        recognizer = if (comp != null) SpeechRecognizer.createSpeechRecognizer(app, comp) else SpeechRecognizer.createSpeechRecognizer(app)
        val id = listenId
        recognizer?.setRecognitionListener(object : RecognitionListener {
            override fun onReadyForSpeech(p: Bundle?) { state = "listening"; detail = tr("Ti ascolto"); transcript = "" }
            override fun onBeginningOfSpeech() {}
            override fun onRmsChanged(rms: Float) { level = ((rms + 2f) / 12f).coerceIn(0f, 1f) }
            override fun onBufferReceived(b: ByteArray?) {}
            override fun onEndOfSpeech() { level = 0f; state = "thinking"; detail = tr("Ho capito") }
            override fun onError(err: Int) {
                level = 0f
                if (id != listenId || (state != "listening" && state != "thinking")) return
                Log.w("NexusMic", "riconoscimento vocale ${comp?.packageName ?: "predefinito"}: errore $err")
                when {
                    err == SpeechRecognizer.ERROR_NO_MATCH || err == SpeechRecognizer.ERROR_SPEECH_TIMEOUT ->
                        { state = "idle"; detail = tr("Non ho sentito niente") }
                    err == SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS && !hasMic() -> { state = "idle"; detail = tr("Serve il permesso del microfono"); micAsk++ }
                    (err == 12 || err == 13) && withLanguage -> listenGoogle(withLanguage = false)     // lingua non scaricata: quella del telefono
                    listenTry + 1 < all.size -> { listenTry++; scope.launch { delay(300); if (id == listenId) listenGoogle(withLanguage = true) } }   // il prossimo riconoscitore
                    else -> { detail = tr("Il riconoscimento del telefono non va ({}): provo con Whisper", errorText(err)); listenWhisper() }
                }
            }
            override fun onPartialResults(b: Bundle?) {
                b?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull()?.let {
                    if (it.isNotBlank() && it != transcript) { transcript = it; lastPartialAt = System.currentTimeMillis() }
                }
            }
            override fun onResults(b: Bundle?) {
                val text = b?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull().orEmpty()
                if (text.isBlank()) { state = "idle"; detail = tr("Non ho sentito niente"); return }
                ask(text)
            }
            override fun onEvent(t: Int, b: Bundle?) {}
        })
        val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
            .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            .putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
            .putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS, 700L)
            .putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_POSSIBLY_COMPLETE_SILENCE_LENGTH_MILLIS, 600L)
        if (withLanguage) intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE, L.tag)
        lastPartialAt = System.currentTimeMillis()
        recognizer?.startListening(intent)
        // sicurezza: Google a volte continua ad ascoltare il rumore; chiudiamo noi, ma solo quando ha già capito qualche parola
        // e poi più niente per 2 s. onBeginningOfSpeech arriva anche senza voce (basta il rumore del tocco): chiudere da lì
        // fermava Google prima che parlassi e dava sempre "Non ho sentito niente"
        val myRec = recognizer
        scope.launch {
            val t0 = System.currentTimeMillis()
            while (state == "listening" && recognizer === myRec) {
                delay(200)
                val now = System.currentTimeMillis()
                if ((transcript.isNotBlank() && now - lastPartialAt > 2000) || now - t0 > 15_000) { myRec?.stopListening(); break }
            }
        }
    }

    /** Ascolto con Whisper dentro NEXUS: registra finché smetti di parlare, poi trascrive sul telefono. */
    private fun listenWhisper() {
        recognizer?.destroy(); recognizer = null
        val id = listenId
        state = "listening"
        scope.launch(Dispatchers.IO) {
            try {
                if (!dev.nexus.whisper.WhisperNative.ready(app)) {
                    detail = tr("Scarico il riconoscimento vocale…")
                    dev.nexus.whisper.WhisperNative.download(app) { mb, tot -> detail = tr("Scarico il riconoscimento vocale… {} / {} MB", mb, tot) }
                }
                dev.nexus.whisper.WhisperNative.ensure(app)
                if (id != listenId || state != "listening") return@launch
                detail = tr("Ti ascolto")
                val pcm = recordUntilSilence(id)
                if (pcm == null) { if (id == listenId && state == "listening") { state = "idle"; detail = tr("Non ho sentito niente") }; return@launch }
                state = "thinking"; detail = tr("Ho capito")
                val cores = Runtime.getRuntime().availableProcessors()
                val text = dev.nexus.whisper.WhisperNative.transcribe(pcm, L.speech, "", (cores - 2).coerceIn(2, 6)).trim()
                    .removeSurrounding("[", "]").trim()
                withContext(Dispatchers.Main) {
                    if (id != listenId) return@withContext
                    if (text.isBlank() || text.length < 2) { state = "idle"; detail = tr("Non ho sentito niente") } else ask(text)
                }
            } catch (e: Throwable) {
                Log.w("NexusMic", "whisper: ${e.message}")
                if (id == listenId) { state = "idle"; detail = tr("Microfono non disponibile: {}", e.message?.take(80)) }
            }
        }
    }

    /** Registra a 16 kHz: parte quando senti la voce, si ferma dopo 0,9 s di silenzio (massimo 15 s). Null se nessuno parla. */
    private fun recordUntilSilence(id: Int): FloatArray? {
        val rate = 16000
        val min = android.media.AudioRecord.getMinBufferSize(rate, android.media.AudioFormat.CHANNEL_IN_MONO, android.media.AudioFormat.ENCODING_PCM_16BIT)
        @Suppress("MissingPermission")
        val rec = android.media.AudioRecord(android.media.MediaRecorder.AudioSource.VOICE_RECOGNITION, rate,
            android.media.AudioFormat.CHANNEL_IN_MONO, android.media.AudioFormat.ENCODING_PCM_16BIT, maxOf(min, 3200 * 4))
        if (rec.state != android.media.AudioRecord.STATE_INITIALIZED) { rec.release(); error(tr("il microfono è occupato da un'altra app")) }
        val out = ArrayList<Short>(rate * 15)
        val buf = ShortArray(1600)                    // 0,1 s
        var noise = 300.0; var spoke = false; var quiet = 0; var chunks = 0
        val pre = ArrayDeque<ShortArray>()            // l'ultimo 0,3 s prima della voce: non si perde l'inizio della parola
        try {
            rec.startRecording()
            while (id == listenId && state == "listening" && chunks < 150) {
                val n = rec.read(buf, 0, buf.size)
                if (n <= 0) continue
                chunks++
                var sum = 0.0; for (i in 0 until n) sum += buf[i] * buf[i].toDouble()
                val rms = kotlin.math.sqrt(sum / n)
                level = (rms / 3000.0).toFloat().coerceIn(0f, 1f)
                val voice = rms > maxOf(noise * 2.5, 350.0)
                if (!spoke && !voice) noise = 0.95 * noise + 0.05 * rms
                if (voice && !spoke) { pre.forEach { c -> c.forEach { out.add(it) } }; pre.clear() }
                if (voice) { spoke = true; quiet = 0 } else if (spoke) quiet++
                if (spoke) for (i in 0 until n) out.add(buf[i])
                else { pre.addLast(buf.copyOf(n)); while (pre.size > 3) pre.removeFirst() }
                if (spoke && quiet >= 9) break
                if (!spoke && chunks >= 60) break     // 6 secondi senza voce
            }
        } finally { runCatching { rec.stop() }; rec.release(); level = 0f }
        if (!spoke || out.size < rate / 3) return null
        return FloatArray(out.size) { out[it] / 32768f }
    }

    fun stopAll() {
        cancelled = true; listenId++
        job?.cancel(); recognizer?.cancel(); stopSpeaking()
        state = "idle"; detail = tr("Fermato"); level = 0f; sayText = ""
    }

    private fun stopSpeaking() { tts?.stop(); sayText = "" }

    // ------------------------------------------------------------ voce
    private fun speak(text: String) {
        val clean = text.replace(Regex("[*_#`>|]"), "").replace(Regex("https?://\\S+"), "un link").trim()
        if (clean.isEmpty() || !ttsReady) { afterSpeech(); return }
        tts?.setPitch(Prefs.speechPitch); tts?.setSpeechRate(Prefs.speechRate)
        sayText = clean; sayProgress = 0f
        tts?.speak(clean, TextToSpeech.QUEUE_FLUSH, null, "nexus-" + System.currentTimeMillis())
    }

    private fun afterSpeech() {
        level = 0f; sayProgress = 1f
        val again = Prefs.autoListen && reply.trimEnd().endsWith("?") && !cancelled
        if (state == "speaking") state = "idle"
        detail = ""
        scope.launch { delay(1800); if (state == "idle") sayText = "" }
        if (again) scope.launch { delay(300); listen() }
    }

    // ------------------------------------------------------------ cervello
    private fun systemPrompt(): String {
        val now = SimpleDateFormat("EEEE d MMMM yyyy, HH:mm", L.locale).format(Date())
        val who = if (Prefs.userName.isNotBlank()) "di ${Prefs.userName}" else "dell'utente"
        return """Ti chiami ${Prefs.agentName.ifBlank { "Nexus" }}: sei un assistente robot futuristico che vive nel telefono Android $who.
Parli SEMPRE in ${L.name}. Le risposte vengono lette a voce: massimo 2 frasi brevi, niente elenchi, niente markdown, niente emoji.
Usa i tool per agire DAVVERO sul telefono invece di spiegare come fare. Non rispondere mai "non posso": trova un modo.
- App: open_app. Siti: open_url, web_search, youtube. Sveglie e timer: set_alarm, set_timer.
- Telefono: do_not_disturb, ringer, phone_brightness, auto_rotate, quick_setting (Wi-Fi, Bluetooth, aereo, hotspot…), flashlight, set_volume.
- Fotocamera: look_camera quando l'utente dice "guarda", "cosa vedi?", "telecamera frontale/posteriore".
- Terminale: run_shell esegue comandi della shell Android (getprop, ls, ping, date, settings get…).
- Modalità: set_mode('auto') per non chiedere conferme, set_mode('manuale') per chiederle.
- Immagini: generate_image con un prompt dettagliato IN INGLESE (soggetto, stile, luce, inquadratura).
- Video: generate_video con un prompt IN INGLESE che finisce con "Sound: ..." e i secondi chiesti (anche 40-60 s): si crea in sottofondo.
  Da una foto della chat: start_image = da dove parte, end_image = dove finisce.
  Un video della chat da TRASFORMARE con l'AI ("fallo in stile cartone", "mettici la neve"): generate_video con video = il suo id.
- Allegati: l'utente può mandarti foto, video e canzoni (nel messaggio trovi i loro id: a1, a2…). make_montage li monta a ritmo
  di musica ("montalo"), edit_media taglia, velocizza, cambia formato, colori, scritte, musica, fa GIF o estrae l'audio,
  edit_image cambia una foto con l'AI, look_file guarda una foto. I risultati hanno id r1, r2… e si possono modificare ancora.
- Messaggi e chiamate: send_sms, whatsapp, dial (prepari tu, l'utente preme invia/chiama).
- Dentro le app: read_screen per sapere cosa c'è, poi tap_text o tap, type_text, scroll, system_button. Controlla con read_screen dopo.
NON chiudere con domande di cortesia. Fai una domanda solo se ti manca un'informazione indispensabile.
Non dire mai di aver fatto qualcosa se non hai chiamato il tool.${if (Prefs.personality.isNotBlank()) "\nPERSONALITÀ scelta dall'utente (segui questo stile, ma resta utile, onesto, breve e usa sempre i tool quando servono):\n" + Prefs.personality.take(1200) + "\n" else " "}Data e ora: $now.${if (L.speech != "it") "\nIMPORTANT: always talk to the user in ${L.name}, never in Italian." else ""}"""
    }

    private val courtesy = Regex("(posso aiutarti|posso fare|serve altro|hai bisogno|desideri|preferisci|vuoi (che|altro|sapere|fare|provare)|cosa vuoi|altro\\?)", RegexOption.IGNORE_CASE)
    private fun dropCourtesy(r: String): String {
        val parts = r.trim().split(Regex("(?<=[.!?])\\s+")).toMutableList()
        while (parts.size > 1 && parts.last().endsWith("?") && courtesy.containsMatchIn(parts.last())) parts.removeAt(parts.size - 1)
        return parts.joinToString(" ")
    }

    fun ask(text0: String) {
        job?.cancel(); cancelled = false
        beginTurn()
        // allegati scelti con il +: diventano a1, a2… di questa chat e il cervello li trova elencati nel messaggio
        val items = Media.take(app, chatId)
        val text = text0.ifBlank { if (items.isNotEmpty()) tr("Ecco i file.") else text0 }
        if (chatTitle.isBlank()) chatTitle = Chats.title(text)
        if (items.isEmpty()) quickCommand(text)?.let { r -> chat.add(ChatLine(true, text)); chat.add(ChatLine(false, r)); reply = r; transcript = text; persist(); speak(r); return }
        transcript = text; reply = ""; steps.clear(); happy = false; lastImage = null; lastVideo = null; lastFiles.clear()
        chat.add(ChatLine(true, text, files = items.map { it.path }))
        val forBrain = if (items.isEmpty()) text else text + "\n[Allegati: " +
            items.joinToString("; ") { "${it.id} = ${it.info}, \"${it.name}\"" } + ". Nei tool usa questi id; per guardare una foto usa look_file.]"
        state = "thinking"; detail = tr("Ci penso")
        job = scope.launch {
            val r = try { runAgent(forBrain) } catch (e: kotlinx.coroutines.CancellationException) { return@launch }
                    catch (e: Exception) { state = "error"; tr("Non riesco a parlare con il cervello: {}", e.message?.take(120)) }
            reply = r
            chat.add(ChatLine(false, r, lastImage, lastVideo, lastFiles.toList()))
            persist()
            happy = state != "error"
            scope.launch { delay(2500); happy = false }
            speak(r)
        }
    }

    /** Comandi istantanei: automode / manuale. */
    private fun quickCommand(text: String): String? {
        val t = text.lowercase()
        when {
            Regex("auto ?mode|modalit[aà] auto|automatic").containsMatchIn(t) -> Prefs.autoMode = true
            Regex("manual").containsMatchIn(t) && t.length < 60 -> Prefs.autoMode = false
            else -> return null
        }
        Prefs.save()
        return if (Prefs.autoMode) tr("Automode attivo: faccio tutto senza chiederti conferma.") else tr("Modalità manuale: ti chiederò conferma prima delle cose importanti.")
    }

    private suspend fun runAgent(text: String): String {
        var p = Prefs.active() ?: return tr("Prima aggiungi un cervello: apri NEXUS, scheda Cervello.")
        lastTurn = System.currentTimeMillis()
        val tools = Tools(app, onStep = { s -> scope.launch { steps.add(s); state = "acting"; detail = s } },
            hideUi = { scope.launch { hideRequest++ } }, onImage = { path -> lastImage = path }, confirm = { q -> confirm(q) },
            onMedia = { path -> if (Media.kindOf(path) == "video") lastVideo = path else lastFiles.add(path) })
        val msgs = mutableListOf(Msg("system", systemPrompt())).apply { addAll(history); add(Msg("user", text)) }
        val seen = HashMap<String, Int>()
        var reply = ""
        var finished = false
        for (step in 0 until 10) {
            // tiene solo l'ultima immagine (le altre occupano troppo)
            val lastImg = msgs.indexOfLast { it.imageB64 != null }
            for (i in msgs.indices) if (i != lastImg && msgs[i].imageB64 != null) msgs[i] = msgs[i].copy(imageB64 = null, content = "(screenshot precedente)")
            val (content, calls) = try {
                withContext(Dispatchers.IO) { Llm.chat(p, msgs, tools.schemas) }
            } catch (e: kotlinx.coroutines.CancellationException) { throw e } catch (e: Exception) {
                // il cervello non risponde: propone il prossimo (prima il PC, poi il modello sul telefono)
                val cur = p
                val fb = Prefs.providers.filter { it.id != cur.id }.sortedBy {
                    when { it.kind == "ollama" && !it.baseUrl.contains("127.0.0.1") && !it.baseUrl.trimEnd('/').endsWith("/v1") -> 0
                           it.baseUrl.contains("127.0.0.1") -> 1; else -> 2 } }.firstOrNull() ?: throw e
                if (!confirm(tr("Il cervello {} non risponde. Passo a {}?", cur.name, fb.name))) throw e
                Prefs.activeProvider = fb.id; Prefs.save(); p = fb
                steps.add(tr("Uso {}", fb.name))
                withContext(Dispatchers.IO) { Llm.chat(p, msgs, tools.schemas) }
            }
            msgs.add(Msg("assistant", content, toolCalls = calls))
            if (calls.isEmpty()) { reply = dropCourtesy(content).ifBlank { tr("Fatto.") }; finished = true; break }
            for (c in calls) {
                val key = c.name + c.args.toString()
                seen[key] = (seen[key] ?: 0) + 1
                if (seen[key]!! > 1 && c.name !in setOf("read_screen", "look_screen", "scroll", "system_button")) {
                    msgs.add(Msg("tool", "Hai GIÀ fatto questa azione. Non ripeterla: rispondi o prova un'altra strada.", toolCallId = c.id, name = c.name))
                    continue
                }
                val res = tools.call(c.name, c.args)
                msgs.add(Msg("tool", res.text, toolCallId = c.id, name = c.name))
                if (res.imageB64 != null) msgs.add(Msg("user", if (c.name == "look_screen") "Ecco lo screenshot attuale." else "Ecco l'immagine.", imageB64 = res.imageB64))
            }
        }
        if (!finished) {
            msgs.add(Msg("system", "Basta azioni. In una frase di' cosa hai fatto e cosa manca."))
            reply = runCatching { dropCourtesy(withContext(Dispatchers.IO) { Llm.chat(p, msgs, org.json.JSONArray()) }.first) }.getOrDefault(tr("Ho fatto il possibile, ma non ho finito."))
        }
        history = msgs.drop(1).map { it.copy(imageB64 = null, content = if (it.role == "tool") it.content.take(400) else it.content) }
            .takeLast(12).toMutableList()
        while (history.isNotEmpty() && history.first().role != "user") history.removeAt(0)
        if (state != "error") state = "idle"
        return reply
    }
}
