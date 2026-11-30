package dev.nexus.llama

import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject

/**
 * Agenti di programmazione sul PC (Claude Code, Codex, Gemini, opencode) comandati da telefono e orologio
 * attraverso il gateway di NEXUS (/nexus/agents…, vedi backend/nexus/gateway.py). Sta qui perché lo usano tutti e due.
 */
object AgentsApi {
    data class Pending(val id: String, val title: String, val kind: String, val detail: String, val danger: Boolean, val always: Boolean)

    data class Job(
        val id: String, val agent: String, val label: String, val folder: String, val title: String, val task: String,
        val status: String, val last: String, val error: String, val updated: Long, val pending: Pending?,
    ) {
        val active get() = status in setOf("starting", "idle", "working", "permission")
        val waitsForYou get() = pending != null || status == "question"
    }

    data class Entry(val t: String, val text: String, val status: String)
    data class Event(val seq: Long, val job: String, val type: String, val label: String, val folder: String, val data: JSONObject)
    data class Snapshot(val seq: Long, val jobs: List<Job>, val events: List<Event> = emptyList(), val agents: Map<String, Boolean> = emptyMap())

    val NAMES = listOf("claude" to "Claude", "codex" to "Codex", "gemini" to "Gemini", "opencode" to "opencode")
    private val JSON = "application/json".toMediaType()

    class HttpError(val code: Int, msg: String) : Exception(msg)

    fun job(o: JSONObject) = Job(
        o.optString("id"), o.optString("agent"), o.optString("label"), o.optString("folder"), o.optString("title"),
        o.optString("task"), o.optString("status"), o.optString("last"), o.optString("error"), o.optLong("updated"),
        o.optJSONObject("pending")?.let {
            Pending(it.optString("id"), it.optString("title"), it.optString("kind"), it.optString("detail"),
                it.optBoolean("danger"), it.optBoolean("always"))
        })

    private fun jobs(a: JSONArray?) = (0 until (a?.length() ?: 0)).map { job(a!!.getJSONObject(it)) }

    class Client(base0: String, private val key: String, private val http: OkHttpClient, private val from: String) {
        val base = base0.trim().trimEnd('/')

        private fun req(path: String) = Request.Builder().url(base + path).header("User-Agent", "nexus-$from")
            .apply { if (key.isNotBlank()) header("Authorization", "Bearer $key") }

        private fun call(r: Request, client: OkHttpClient = http): JSONObject = client.newCall(r).execute().use { res ->
            val t = res.body?.string().orEmpty()
            val o = runCatching { JSONObject(t) }.getOrNull()
            if (!res.isSuccessful || o == null || !o.optBoolean("ok", true))
                throw HttpError(res.code, o?.optString("error")?.ifBlank { null } ?: "HTTP ${res.code}")
            o
        }

        private fun get(path: String, client: OkHttpClient = http) = call(req(path).build(), client)
        private fun post(path: String, body: JSONObject) = call(req(path).post(body.put("from", from).toString().toRequestBody(JSON)).build())

        fun list(): Snapshot {
            val o = get("/nexus/agents")
            val av = o.optJSONObject("agents") ?: JSONObject()
            return Snapshot(o.optLong("seq"), jobs(o.optJSONArray("jobs")),
                agents = av.keys().asSequence().associateWith { av.optJSONObject(it)?.optBoolean("ready") == true })
        }

        /** Attesa lunga: torna appena succede qualcosa dopo `since` (o dopo `timeout` secondi). */
        fun waitEvents(since: Long, timeout: Int = 25): Snapshot {
            val long = http.newBuilder().readTimeout((timeout + 15).toLong(), java.util.concurrent.TimeUnit.SECONDS).build()
            val o = get("/nexus/agents/wait?since=$since&timeout=$timeout", long)
            val ev = o.optJSONArray("events") ?: JSONArray()
            return Snapshot(o.optLong("seq"), jobs(o.optJSONArray("jobs")), (0 until ev.length()).map {
                val e = ev.getJSONObject(it)
                Event(e.optLong("seq"), e.optString("job"), e.optString("type"), e.optString("label"), e.optString("folder"), e)
            })
        }

        fun detail(id: String): Pair<Job, List<Entry>> {
            val j = get("/nexus/agents/job?id=" + java.net.URLEncoder.encode(id, "UTF-8")).getJSONObject("job")
            val log = j.optJSONArray("log") ?: JSONArray()
            return job(j).copy(last = j.optString("last")) to (0 until log.length()).map {
                val e = log.getJSONObject(it); Entry(e.optString("t"), e.optString("text"), e.optString("status"))
            }
        }

        fun projects(): List<Pair<String, String>> {
            val a = get("/nexus/agents/projects").optJSONArray("projects") ?: JSONArray()
            return (0 until a.length()).map { a.getJSONObject(it).let { p -> p.optString("name") to p.optString("path") } }
        }

        fun start(agent: String, folder: String, task: String) =
            job(post("/nexus/agents/start", JSONObject().put("agent", agent).put("folder", folder).put("task", task)).getJSONObject("job"))

        fun send(id: String, text: String) = job(post("/nexus/agents/send", JSONObject().put("id", id).put("text", text)).getJSONObject("job"))

        /** choice: yes | always | no. voice = risposta detta a voce (i comandi pericolosi a voce non passano). */
        fun answer(id: String, perm: String?, choice: String, voice: Boolean = false) =
            job(post("/nexus/agents/answer", JSONObject().put("id", id).put("perm", perm ?: "").put("choice", choice).put("voice", voice))
                .getJSONObject("job"))

        fun stop(id: String) = job(post("/nexus/agents/stop", JSONObject().put("id", id)).getJSONObject("job"))
    }

    /** Riassunto per il cervello (una riga per lavoro). */
    fun summary(jobs: List<Job>): String = jobs.take(8).joinToString("\n") { j ->
        val what = when {
            j.pending != null -> "aspetta il permesso per: ${j.pending.title}"
            j.status == "question" -> "ti ha fatto una domanda: ${j.last.take(300)}"
            j.status == "done" -> "ha finito: ${j.last.take(300)}"
            j.status == "error" -> "errore: ${j.error}"
            j.status == "stopped" -> "fermato"
            else -> "lavora"
        }
        "- ${j.id} ${j.label} in ${j.folder} (${j.title.take(60)}): $what"
    }.ifBlank { "Nessun agente al lavoro." }

    /** Schemi dei tool per il cervello di telefono e orologio (stessi nomi del PC). */
    fun toolSchemas(): List<JSONObject> {
        fun fn(name: String, desc: String, props: JSONObject, req: List<String>) =
            JSONObject().put("type", "function").put("function", JSONObject().put("name", name).put("description", desc)
                .put("parameters", JSONObject().put("type", "object").put("properties", props).put("required", JSONArray(req))))
        fun s(d: String) = JSONObject().put("type", "string").put("description", d)
        val ref = s("id del lavoro (es. c1) o nome dell'agente; vuoto = quello che aspetta una risposta")
        return listOf(
            fn("agent_start", "Fa lavorare sul PC un agente di programmazione (Claude Code, Codex, Gemini CLI, opencode) in un progetto: " +
                "usalo per 'di' a Claude di…', 'fai fare a Codex…'. Ritorna subito, l'agente lavora in background e ti avvisa.",
                JSONObject().put("agent", s("claude, codex, gemini o opencode")).put("folder", s("progetto: nome della cartella o percorso sul PC"))
                    .put("task", s("cosa deve fare, scritto per bene e completo")), listOf("agent", "folder", "task")),
            fn("agent_send", "Scrive a un agente già avviato (risposta a una sua domanda o nuove istruzioni).",
                JSONObject().put("agent", ref).put("text", s("il messaggio")), listOf("text")),
            fn("agent_answer", "Risponde alla richiesta di permesso di un agente: yes, always o no (solo se l'utente l'ha detto chiaramente).",
                JSONObject().put("agent", ref).put("answer", JSONObject().put("type", "string").put("enum", JSONArray(listOf("yes", "always", "no")))),
                listOf("answer")),
            fn("agent_status", "Come stanno gli agenti al lavoro sul PC: cosa fanno, cosa chiedono, cosa hanno risposto.",
                JSONObject().put("agent", s("id o nome per uno solo (vuoto = tutti)")), emptyList()),
            fn("agent_stop", "Ferma un agente.", JSONObject().put("agent", ref), emptyList()),
        )
    }

    private fun find(jobs: List<Job>, ref: String): Job? {
        val r = ref.trim().lowercase()
        if (r.isEmpty()) return jobs.firstOrNull { it.pending != null } ?: jobs.firstOrNull { it.status == "question" } ?: jobs.firstOrNull()
        jobs.firstOrNull { it.id == r }?.let { return it }
        val key = NAMES.firstOrNull { r.contains(it.first) || (it.first == "claude" && (r.contains("cloud") || r.contains("clod"))) }?.first
        val cand = jobs.filter { (key != null && it.agent == key) || it.folder.lowercase().contains(r) }
        return cand.firstOrNull { it.pending != null } ?: cand.firstOrNull { it.active || it.status == "question" } ?: cand.firstOrNull()
    }

    /** Esegue un tool agent_* (cervello di telefono o orologio). Null se il nome non è di questi tool. */
    fun runTool(c: Client?, name: String, a: JSONObject): String? {
        if (!name.startsWith("agent_")) return null
        if (c == null) return "Non trovo NEXUS sul PC: serve il PC acceso con NEXUS e Tailscale (cervello 'NEXUS sul PC' o 'Ollama su un PC')."
        return try {
            when (name) {
                "agent_start" -> c.start(a.optString("agent"), a.optString("folder"), a.optString("task"))
                    .let { "Avviato ${it.label} nel progetto ${it.folder} (lavoro ${it.id}). Lavora sul PC: ti avviso io." }
                "agent_status" -> {
                    val jobs = c.list().jobs
                    val ref = a.optString("agent")
                    if (ref.isBlank()) summary(jobs) else find(jobs, ref)?.let { j ->
                        val (d, log) = c.detail(j.id)
                        val steps = log.filter { it.t == "tool" }.takeLast(6).joinToString("; ") { it.text }
                        "${d.label} (${d.id}) in ${d.folder}: ${d.status}. Compito: ${d.task}" +
                            (d.pending?.let { "\nAspetta il permesso per: ${it.title}" } ?: "") +
                            (if (steps.isNotBlank()) "\nUltimi passi: $steps" else "") +
                            (if (d.last.isNotBlank()) "\nUltimo messaggio: ${d.last.takeLast(1500)}" else "")
                    } ?: "Non c'è nessun agente con quel nome."
                }
                else -> {
                    val j = find(c.list().jobs, a.optString("agent")) ?: return "Non c'è nessun agente con quel nome."
                    when (name) {
                        "agent_send" -> c.send(j.id, a.optString("text")).let { "Mandato a ${it.label} (${it.id})." }
                        "agent_answer" -> c.answer(j.id, j.pending?.id, a.optString("answer", "no"), voice = true)
                            .let { "Risposto '${a.optString("answer")}' a ${it.label} (${it.id})." }
                        "agent_stop" -> c.stop(j.id).let { "Fermato ${it.label} (${it.id})." }
                        else -> "Tool sconosciuto: $name"
                    }
                }
            }
        } catch (e: Exception) {
            e.message ?: "errore"
        }
    }
}
