package dev.nexus.assistant.core

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.RemoteInput
import android.app.Service
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.core.content.ContextCompat
import dev.nexus.llama.AgentsApi
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import java.util.concurrent.TimeUnit

/**
 * Agenti di programmazione sul PC (Claude Code, Codex, Gemini, opencode) visti dal telefono.
 * Trova il PC con NEXUS tra i cervelli (come "Controlla aggiornamenti"), segue gli eventi con un'attesa lunga
 * e quando un agente chiede un permesso o fa una domanda manda una notifica con i tasti
 * (le notifiche del telefono arrivano anche sull'orologio collegato, tasti compresi).
 */
object Agents {
    var jobs by mutableStateOf(listOf<AgentsApi.Job>())
    var ready by mutableStateOf(mapOf<String, Boolean>())
    var pc by mutableStateOf("")              // indirizzo del PC con NEXUS ("" = non trovato)
    var error by mutableStateOf("")
    var searching by mutableStateOf(false)
    var projects by mutableStateOf(listOf<Pair<String, String>>())

    private var key = ""
    private var seq = 0L
    private lateinit var app: Context
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var watcher: Job? = null
    private var lastActive = 0L
    private val http = OkHttpClient.Builder().connectTimeout(6, TimeUnit.SECONDS).readTimeout(30, TimeUnit.SECONDS).build()

    const val CHANNEL = "agents"
    const val CHANNEL_BG = "agents_bg"
    const val EXTRA_TAB = "open_agents"

    fun init(ctx: Context) { if (!::app.isInitialized) app = ctx.applicationContext }

    fun client(): AgentsApi.Client? = if (pc.isBlank()) null else AgentsApi.Client(pc, key, http, "phone")

    /** I PC possibili: quelli di casa o in Tailscale (vedi Home, anche il PC con la API key), i cervelli Ollama
     *  non locali e il servizio immagini "NEXUS sul PC". */
    private fun candidates(): List<Pair<String, String>> {
        val out = Home.candidates().map { it.url to it.key }.toMutableList()
        out += Prefs.providers.filter { it.baseUrl.isNotBlank() && !LocalOllama.isLocal(it) && it.kind == "ollama" }
            .map { Home.base(it.baseUrl) to it.apiKey }
        if (Prefs.imageUrl.isNotBlank()) out += Home.base(Prefs.imageUrl) to (Images.brainFor(Prefs.imageUrl)?.apiKey ?: "")
        return out.distinctBy { it.first }
    }

    /** Cerca il PC con NEXUS (gateway /nexus/agents). */
    suspend fun findPc(): Boolean = withContext(Dispatchers.IO) {
        searching = true
        try {
            if (pc.isNotBlank() && runCatching { client()!!.list() }.isSuccess) return@withContext true
            var why = ""
            for ((base, k) in candidates()) {
                val snap = runCatching { AgentsApi.Client(base, k, http, "phone").list() }
                if (snap.isSuccess) {
                    pc = base; key = k; error = ""
                    apply(snap.getOrThrow())
                    return@withContext true
                }
                val e = snap.exceptionOrNull()
                if (e is AgentsApi.HttpError && e.code == 403) why = e.message ?: ""
            }
            pc = ""
            error = why.ifBlank { tr("Non trovo un tuo PC con gli agenti: serve il PC acceso con NEXUS (o il proxy della API key) e un cervello che punta a lui in Tailscale.") }
            false
        } finally { searching = false }
    }

    private fun apply(s: AgentsApi.Snapshot) {
        jobs = s.jobs
        if (s.agents.isNotEmpty()) ready = s.agents
        if (s.jobs.any { it.active || it.pending != null }) lastActive = System.currentTimeMillis()
    }

    suspend fun refresh(ctx: Context) = withContext(Dispatchers.IO) {
        init(ctx)
        if (pc.isBlank() && !findPc()) return@withContext
        runCatching { client()!!.list() }.onSuccess { apply(it); seq = maxOf(seq, it.seq); error = "" }
            .onFailure { error = it.message ?: ""; pc = "" }
        if (jobs.any { it.active || it.waitsForYou }) AgentService.start(app)
    }

    suspend fun loadProjects() = withContext(Dispatchers.IO) { client()?.let { c -> runCatching { projects = c.projects() } } }

    /** Esegue un'azione sul PC; ritorna un messaggio d'errore o null. */
    suspend fun act(ctx: Context, f: (AgentsApi.Client) -> AgentsApi.Job): String? = withContext(Dispatchers.IO) {
        init(ctx)
        if (pc.isBlank() && !findPc()) return@withContext error
        try {
            val j = f(client()!!)
            jobs = listOf(j) + jobs.filter { it.id != j.id }
            AgentService.start(app)
            null
        } catch (e: Exception) { e.message ?: "errore" }
    }

    /** Tool del cervello del telefono (agent_*). */
    suspend fun tool(ctx: Context, name: String, a: org.json.JSONObject): String = withContext(Dispatchers.IO) {
        init(ctx)
        if (pc.isBlank()) findPc()
        val r = AgentsApi.runTool(client(), name, a) ?: "Tool sconosciuto: $name"
        if (name == "agent_start" || name == "agent_send") AgentService.start(app)
        r
    }

    // ------------------------------------------------------------------ attesa lunga + notifiche
    fun watch(ctx: Context) {
        init(ctx)
        if (watcher?.isActive == true) return
        lastActive = System.currentTimeMillis()
        watcher = scope.launch {
            var fails = 0
            while (isActive) {
                if (pc.isBlank() && !findPc()) { delay(20_000); if (++fails > 15) break; continue }
                try {
                    val s = client()!!.waitEvents(seq, 25)
                    fails = 0
                    if (s.seq < seq) seq = 0                          // NEXUS sul PC è ripartito
                    else {
                        if (seq > 0) s.events.forEach { notify(it, s.jobs) }   // al primo giro niente notifiche vecchie
                        seq = s.seq
                    }
                    apply(s)
                } catch (e: Exception) {
                    if (++fails > 3) pc = ""
                    delay(5_000L * minOf(fails, 6))
                }
                // niente da seguire da 10 minuti: il servizio si spegne (si riaccende aprendo l'app o avviando un agente)
                if (System.currentTimeMillis() - lastActive > 10 * 60_000 && jobs.none { it.active || it.waitsForYou }) break
            }
            AgentService.stop(app)
        }
    }

    private fun nm() = app.getSystemService(NotificationManager::class.java)

    fun channels(ctx: Context) {
        val nm = ctx.getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(NotificationChannel(CHANNEL, tr("Agenti: permessi e domande"), NotificationManager.IMPORTANCE_HIGH))
        nm.createNotificationChannel(NotificationChannel(CHANNEL_BG, tr("Agenti al lavoro"), NotificationManager.IMPORTANCE_MIN))
    }

    private fun openApp(): PendingIntent = PendingIntent.getActivity(app, 0,
        Intent(app, dev.nexus.assistant.ui.MainActivity::class.java).putExtra(EXTRA_TAB, true)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP),
        PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)

    private fun action(job: String, perm: String, choice: String, label: String, req: Int): Notification.Action {
        val i = Intent(app, AgentActionReceiver::class.java).setAction("dev.nexus.AGENT_$choice")
            .putExtra("job", job).putExtra("perm", perm).putExtra("choice", choice)
        val pi = PendingIntent.getBroadcast(app, req, i, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        return Notification.Action.Builder(null, label, pi).build()
    }

    private fun replyAction(job: String, label: String, who: String, req: Int): Notification.Action {
        val i = Intent(app, AgentActionReceiver::class.java).setAction("dev.nexus.AGENT_reply").putExtra("job", job)
        val pi = PendingIntent.getBroadcast(app, req, i, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_MUTABLE)
        return Notification.Action.Builder(null, label, pi)
            .addRemoteInput(RemoteInput.Builder("text").setLabel(tr("Scrivi a {}", who)).build()).build()
    }

    private fun nid(job: String) = 4000 + (job.hashCode() and 0xfff)

    private fun notify(e: AgentsApi.Event, all: List<AgentsApi.Job>) {
        if (!::app.isInitialized) return
        val head = "🤖 ${e.label} · ${e.folder}"
        val id = nid(e.job)
        val b = Notification.Builder(app, CHANNEL).setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentTitle(head).setContentIntent(openApp()).setAutoCancel(true).setCategory(Notification.CATEGORY_MESSAGE)
        val nm = nm()
        when (e.type) {
            "permission" -> {
                val title = e.data.optString("title")
                val danger = e.data.optBoolean("danger")
                val perm = e.data.optString("id")
                b.setContentText((if (danger) "⚠ " else "") + tr("chiede: {}", title))
                    .setStyle(Notification.BigTextStyle().bigText((if (danger) tr("⚠ Comando delicato") + "\n" else "") + title))
                    .addAction(action(e.job, perm, "yes", tr("Sì"), id * 4))
                if (e.data.optBoolean("always") && !danger) b.addAction(action(e.job, perm, "always", tr("Sempre"), id * 4 + 1))
                b.addAction(action(e.job, perm, "no", tr("No"), id * 4 + 2))
                nm.notify(id, b.build())
            }
            "turn_end" -> {
                if (e.data.optBoolean("queued")) return
                val text = e.data.optString("text").ifBlank { tr("fatto") }
                val question = e.data.optString("status") == "question"
                b.setContentText(if (question) tr("chiede: {}", text) else tr("ha finito: {}", text))
                    .setStyle(Notification.BigTextStyle().bigText(text))
                    .addAction(replyAction(e.job, if (question) tr("Rispondi") else tr("Scrivi"), e.label, id * 4 + 3))
                nm.notify(id, b.build())
            }
            "error" -> nm.notify(id, b.setContentText(tr("errore: {}", e.data.optString("text"))).build())
            "answered", "stopped", "working" -> if (all.firstOrNull { it.id == e.job }?.pending == null) nm.cancel(id)
        }
    }

    fun cancel(job: String) { if (::app.isInitialized) nm().cancel(nid(job)) }
}

/** Tasti delle notifiche (Sì / Sempre / No / Rispondi), anche dall'orologio. */
class AgentActionReceiver : BroadcastReceiver() {
    override fun onReceive(ctx: Context, intent: Intent) {
        val job = intent.getStringExtra("job") ?: return
        val pending = goAsync()
        Agents.init(ctx)
        Agents.cancel(job)
        CoroutineScope(Dispatchers.IO).launch {
            try {
                val err = if (intent.action == "dev.nexus.AGENT_reply") {
                    val text = RemoteInput.getResultsFromIntent(intent)?.getCharSequence("text")?.toString().orEmpty()
                    if (text.isBlank()) null else Agents.act(ctx) { it.send(job, text) }
                } else {
                    Agents.act(ctx) { it.answer(job, intent.getStringExtra("perm"), intent.getStringExtra("choice") ?: "no") }
                }
                if (err != null) {
                    ctx.getSystemService(NotificationManager::class.java).notify(3999,
                        Notification.Builder(ctx, Agents.CHANNEL).setSmallIcon(android.R.drawable.ic_dialog_alert)
                            .setContentTitle("NEXUS").setContentText(err).setAutoCancel(true).build())
                }
            } finally { pending.finish() }
        }
    }
}

/** Tiene viva l'attesa lunga mentre ci sono agenti al lavoro (si spegne da solo 10 minuti dopo). */
class AgentService : Service() {
    companion object {
        fun start(ctx: Context) {
            Agents.channels(ctx)
            runCatching { ContextCompat.startForegroundService(ctx, Intent(ctx, AgentService::class.java)) }
                .onFailure { Agents.watch(ctx) }        // in background Android può non lasciarlo partire: almeno l'attesa
        }
        fun stop(ctx: Context) { runCatching { ctx.stopService(Intent(ctx, AgentService::class.java)) } }
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        Agents.init(this)
        Agents.channels(this)
        val n = Notification.Builder(this, Agents.CHANNEL_BG).setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentTitle(tr("NEXUS segue i tuoi agenti sul PC")).setOngoing(true).build()
        try {
            if (Build.VERSION.SDK_INT >= 34) startForeground(8, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_REMOTE_MESSAGING)
            else startForeground(8, n)
        } catch (e: Exception) {
            stopSelf()
        }
        Agents.watch(this)
        return START_NOT_STICKY
    }
}
