package dev.nexus.assistant.core

import android.content.Context
import android.util.Log
import dev.nexus.llama.LocalLlm
import org.json.JSONArray
import org.json.JSONObject
import java.io.BufferedInputStream
import java.io.ByteArrayOutputStream
import java.io.InputStream
import java.io.OutputStream
import java.net.BindException
import java.net.HttpURLConnection
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.ServerSocket
import java.net.Socket
import java.net.URL
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone
import java.util.UUID
import kotlin.concurrent.thread

/**
 * "Ollama sul telefono" senza Termux: NEXUS risponde su 127.0.0.1:11434 con le stesse API di Ollama
 * (/api/tags, /api/chat, /api/generate, /api/pull, /api/delete, /api/show, /v1/chat/completions…)
 * e fa girare i modelli con il suo llama.cpp. Parte da solo quando sul telefono c'è un modello
 * (o un cervello che punta a 127.0.0.1:11434). Se la porta è già di un altro Ollama (Termux) lascia fare a lui.
 */
object LocalOllama {
    const val PORT = 11434
    private const val TAG = "NexusOllama"

    @Volatile var running = false; private set
    /** Versione di un altro Ollama già in ascolto sul telefono (Termux), se c'è. */
    @Volatile var foreign: String? = null; private set
    private var server: ServerSocket? = null
    private lateinit var app: Context

    /** È un indirizzo di questo telefono sulla porta di Ollama? */
    fun isLocal(baseUrl: String): Boolean = runCatching {
        val u = URL(baseUrl.trim().trimEnd('/'))
        u.host in setOf("127.0.0.1", "localhost", "::1", "[::1]") && u.port == PORT
    }.getOrDefault(false)

    fun isLocal(p: Provider) = p.kind == "ollama" && isLocal(p.baseUrl)

    /** Serve? Quando c'è un modello sul telefono o un cervello che punta qui. */
    fun wanted(ctx: Context) = LocalLlm.installed(ctx).isNotEmpty() || Prefs.providers.any { isLocal(it) }

    /** Lo accende se serve (in sottofondo: non blocca chi chiama). */
    fun autoStart(ctx: Context) {
        app = ctx.applicationContext
        if (running) return
        thread(name = "nexus-ollama-start", isDaemon = true) { if (wanted(app)) ensure(app) }
    }

    /** Lo accende adesso. Vero se risponde NEXUS; falso se la porta è di un altro Ollama o non si può aprire. */
    @Synchronized
    fun ensure(ctx: Context): Boolean {
        app = ctx.applicationContext
        if (running) return true
        val s = try {
            ServerSocket().apply { reuseAddress = true; bind(InetSocketAddress(InetAddress.getByName("127.0.0.1"), PORT), 32) }
        } catch (e: BindException) {
            foreign = otherVersion()
            Log.i(TAG, "porta $PORT già in uso (${foreign ?: "?"})")
            return false
        } catch (e: Exception) {
            Log.w(TAG, "non parte: ${e.message}")
            return false
        }
        foreign = null
        server = s
        running = true
        thread(name = "nexus-ollama", isDaemon = true) {
            try {
                while (!s.isClosed) {
                    val c = s.accept()
                    thread(name = "nexus-ollama-req", isDaemon = true) { runCatching { handle(c) }.onFailure { Log.w(TAG, "richiesta: ${it.message}") } }
                }
            } catch (_: Exception) {
            } finally { running = false }
        }
        Log.i(TAG, "Ollama di NEXUS in ascolto su 127.0.0.1:$PORT")
        return true
    }

    private fun otherVersion(): String? = runCatching {
        val c = URL("http://127.0.0.1:$PORT/api/version").openConnection() as HttpURLConnection
        c.connectTimeout = 1500; c.readTimeout = 1500
        c.inputStream.use { JSONObject(it.readBytes().decodeToString()) }.let { if (it.optBoolean("nexus")) null else it.optString("version") }
    }.getOrNull()

    /** Il file .gguf che corrisponde a un nome in stile Ollama ("qwen3:1.7b", "qwen3", "Qwen3-1.7B-Q4_K_M"…), o null. */
    fun resolve(ctx: Context, name: String): String? {
        val n = name.trim()
        if (n.isEmpty()) return null
        val files = LocalLlm.installed(ctx).map { it.name }
        return files.firstOrNull { it == n || it == "$n.gguf" }
            ?: files.firstOrNull { LocalLlm.label(it) == n }
            ?: files.firstOrNull { LocalLlm.label(it) == "$n:latest" }
            ?: files.firstOrNull { LocalLlm.label(it) == n.removeSuffix(":latest") }
            ?: if (n.startsWith("hf.co/") || n.startsWith("huggingface.co/")) {
                val q = n.substringAfter(':', "")
                val stem = n.substringAfterLast('/').substringBefore(':').removeSuffix("-GGUF").lowercase()
                files.firstOrNull { q.isNotBlank() && LocalLlm.quantOf(it).equals(q, true) && it.lowercase().startsWith(stem) }
            } else null
    }

    /** Scarica un modello per nome: da ollama.com, oppure da Hugging Face se inizia con hf.co/. Ritorna il file. */
    fun pull(ctx: Context, name: String, progress: (Int, Int) -> Unit, cancelled: () -> Boolean = { false }): String {
        val file = if (name.startsWith("hf.co/") || name.startsWith("huggingface.co/")) LocalLlm.pullHf(ctx, name, progress, cancelled)
            else LocalLlm.pullOllama(ctx, name, progress, cancelled)
        DeviceBrain.refresh(ctx)
        try { LocalLlm.load(ctx, file) } catch (e: Throwable) {
            throw IllegalStateException("scaricato, ma non parte con il motore del telefono (${e.message?.take(80)}). " +
                "Prova un altro modello o la versione GGUF da Hugging Face.")
        }
        autoStart(ctx)
        return file
    }

    // ------------------------------------------------------------------ HTTP
    private class Req(val method: String, val path: String, val body: JSONObject)

    private fun readLine(inp: InputStream): String? {
        val b = ByteArrayOutputStream()
        while (true) {
            val c = inp.read()
            if (c < 0) return if (b.size() == 0) null else b.toString("ISO-8859-1")
            if (c == '\n'.code) return b.toString("ISO-8859-1").trimEnd('\r')
            b.write(c)
            if (b.size() > 16384) error("riga troppo lunga")
        }
    }

    private fun read(s: Socket): Req? {
        s.soTimeout = 30_000
        val inp = BufferedInputStream(s.getInputStream())
        val first = readLine(inp) ?: return null
        val parts = first.split(' ')
        var len = 0
        while (true) {
            val h = readLine(inp) ?: break
            if (h.isEmpty()) break
            if (h.substringBefore(':').trim().equals("content-length", true)) len = h.substringAfter(':').trim().toIntOrNull() ?: 0
        }
        val buf = ByteArray(len)
        var got = 0
        while (got < len) { val n = inp.read(buf, got, len - got); if (n < 0) break; got += n }
        s.soTimeout = 0
        val txt = buf.decodeToString(0, got)
        val body = if (txt.isBlank()) JSONObject() else runCatching { JSONObject(txt) }.getOrDefault(JSONObject())
        return Req(parts.getOrElse(0) { "GET" }.uppercase(), parts.getOrElse(1) { "/" }.substringBefore('?'), body)
    }

    private fun head(out: OutputStream, code: Int, type: String, len: Int? = null) {
        val status = mapOf(200 to "OK", 400 to "Bad Request", 404 to "Not Found", 500 to "Internal Server Error")[code] ?: "OK"
        val h = StringBuilder("HTTP/1.1 $code $status\r\nContent-Type: $type\r\nConnection: close\r\nAccess-Control-Allow-Origin: *\r\n")
        if (len != null) h.append("Content-Length: $len\r\n")
        out.write(h.append("\r\n").toString().toByteArray())
    }

    private fun send(out: OutputStream, code: Int, body: Any, type: String = "application/json; charset=utf-8") {
        val b = body.toString().toByteArray()
        head(out, code, type, b.size); out.write(b); out.flush()
    }

    private fun err(out: OutputStream, code: Int, msg: String) = send(out, code, JSONObject().put("error", msg))

    /** Risposta a righe JSON (come lo streaming di Ollama) o eventi SSE (OpenAI). line() è falso se il client ha chiuso. */
    private class Lines(val out: OutputStream, val sse: Boolean = false) {
        private var started = false
        fun line(o: Any): Boolean = try {
            if (!started) { head(out, 200, if (sse) "text/event-stream" else "application/x-ndjson"); started = true }
            out.write(((if (sse) "data: " else "") + o.toString() + if (sse) "\n\n" else "\n").toByteArray()); out.flush(); true
        } catch (_: Exception) { false }
    }

    private fun now(): String = SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss.SSS'Z'", Locale.US).apply { timeZone = TimeZone.getTimeZone("UTC") }.format(Date())

    private fun handle(s: Socket): Unit = s.use {
        val r = read(s) ?: return
        val out = s.getOutputStream()
        try {
            when (r.path) {
                "/", "" -> send(out, 200, "Ollama is running", "text/plain; charset=utf-8")
                "/api/version" -> send(out, 200, JSONObject().put("version", appVersion()).put("nexus", true))
                "/api/tags" -> send(out, 200, JSONObject().put("models", JSONArray().apply { models().forEach { put(it) } }))
                "/api/ps" -> send(out, 200, JSONObject().put("models", JSONArray().apply {
                    LocalLlm.loaded?.let { f -> models().firstOrNull { it.optString("file") == f }?.let { put(it) } }
                }))
                "/api/show" -> show(out, r.body)
                "/api/chat" -> chat(out, r.body)
                "/api/generate" -> generate(out, r.body)
                "/api/pull" -> pullReq(out, r.body)
                "/api/delete" -> {
                    val f = resolve(app, name(r.body)) ?: return err(out, 404, "model '${name(r.body)}' not found")
                    LocalLlm.delete(app, f); DeviceBrain.refresh(app); send(out, 200, "", "text/plain")
                }
                "/v1/models" -> send(out, 200, JSONObject().put("object", "list").put("data", JSONArray().apply {
                    models().forEach { put(JSONObject().put("id", it.getString("name")).put("object", "model").put("owned_by", "nexus")) }
                }))
                "/v1/chat/completions" -> openai(out, r.body)
                else -> err(out, 404, "${r.path} non c'è nell'Ollama di NEXUS")
            }
        } catch (e: Throwable) {
            Log.w(TAG, "${r.path}: ${e.message}")
            runCatching { err(out, 500, e.message ?: e.toString()) }
        }
    }

    private fun appVersion() = runCatching { app.packageManager.getPackageInfo(app.packageName, 0).versionName }.getOrNull() ?: "0"

    private fun name(b: JSONObject) = b.optString("model").ifBlank { b.optString("name") }

    private fun models(): List<JSONObject> = LocalLlm.installed(app).map { f ->
        val q = LocalLlm.quantOf(f.name)
        JSONObject().put("name", LocalLlm.label(f.name)).put("model", LocalLlm.label(f.name)).put("file", f.name)
            .put("modified_at", SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ssXXX", Locale.US).format(Date(f.lastModified())))
            .put("size", f.length())
            .put("digest", LocalLlm.ollamaDigest(app, f.name).removePrefix("sha256:").ifBlank { "nexus-" + f.name.hashCode().toUInt() })
            .put("details", JSONObject().put("format", "gguf").put("family", "").put("parameter_size", "")
                .put("quantization_level", if (q == f.name.removeSuffix(".gguf")) "" else q))
    }

    private fun show(out: OutputStream, b: JSONObject) {
        val f = resolve(app, name(b)) ?: return err(out, 404, "model '${name(b)}' not found")
        val m = models().first { it.optString("file") == f }
        send(out, 200, JSONObject().put("modelfile", "FROM $f").put("parameters", "").put("template", "{{ .Prompt }}")
            .put("details", m.getJSONObject("details")).put("model_info", JSONObject())
            .put("capabilities", JSONArray().put("completion").put("tools")).put("modified_at", m.optString("modified_at")))
    }

    // ------------------------------------------------------------------ chat
    /** Messaggi di Ollama → formato OpenAI (quello del motore): argomenti come testo, id per i risultati degli strumenti. */
    private fun toOpenAi(msgs: JSONArray): JSONArray {
        val out = JSONArray()
        val pending = ArrayDeque<Pair<String, String>>()          // (id, nome) delle chiamate in attesa di risultato
        for (i in 0 until msgs.length()) {
            val m = msgs.getJSONObject(i)
            val role = m.optString("role", "user")
            val o = JSONObject().put("role", role).put("content", m.opt("content")?.takeIf { it != JSONObject.NULL }?.toString() ?: "")
            val calls = m.optJSONArray("tool_calls")
            if (role == "assistant" && calls != null && calls.length() > 0) {
                o.put("tool_calls", JSONArray().apply {
                    for (k in 0 until calls.length()) {
                        val c = calls.getJSONObject(k)
                        val f = c.optJSONObject("function") ?: continue
                        val id = c.optString("id").ifBlank { "call_${i}_$k" }
                        val args = f.opt("arguments").let { if (it is JSONObject) it.toString() else it?.toString() ?: "{}" }
                        pending.addLast(id to f.optString("name"))
                        put(JSONObject().put("id", id).put("type", "function")
                            .put("function", JSONObject().put("name", f.optString("name")).put("arguments", args)))
                    }
                })
            }
            if (role == "tool") {
                val nm = m.optString("tool_name").ifBlank { m.optString("name") }
                val hit = pending.firstOrNull { it.second == nm } ?: pending.firstOrNull()
                if (hit != null) pending.remove(hit)
                o.put("tool_call_id", m.optString("tool_call_id").ifBlank { hit?.first ?: "call_0" })
            }
            out.put(o)
        }
        return out
    }

    /** Risposta del motore (OpenAI) → tool_calls di Ollama (argomenti come oggetto). */
    private fun ollamaCalls(msg: JSONObject): JSONArray? {
        val a = msg.optJSONArray("tool_calls") ?: return null
        if (a.length() == 0) return null
        return JSONArray().apply {
            for (i in 0 until a.length()) {
                val f = a.getJSONObject(i).getJSONObject("function")
                val args = runCatching { JSONObject(f.optString("arguments", "{}").ifBlank { "{}" }) }.getOrDefault(JSONObject())
                put(JSONObject().put("function", JSONObject().put("name", f.getString("name")).put("arguments", args)))
            }
        }
    }

    private fun maxTokens(b: JSONObject): Int =
        b.optJSONObject("options")?.optInt("num_predict", 0)?.takeIf { it > 0 } ?: b.optInt("max_tokens", 0).takeIf { it > 0 } ?: 1024

    /** Esegue la chat; i pezzi arrivano mentre li scrive solo senza strumenti (le chiamate si riconoscono alla fine). */
    private fun run(file: String, msgs: JSONArray, tools: JSONArray, maxTok: Int, onPiece: ((String) -> Boolean)?): JSONObject {
        val t0 = System.nanoTime()
        val msg = LocalLlm.chat(app, file, msgs, tools, maxTok, if (tools.length() == 0) onPiece else null)
        msg.put("_ns", System.nanoTime() - t0)
        return msg
    }

    private fun chat(out: OutputStream, b: JSONObject) {
        val nm = name(b)
        val f = resolve(app, nm) ?: return err(out, 404, "model '$nm' not found, try pulling it first")
        val msgs = b.optJSONArray("messages") ?: JSONArray()
        if (msgs.length() == 0) {                                    // "carica il modello" (come fa ollama run)
            LocalLlm.load(app, f)
            return send(out, 200, JSONObject().put("model", nm).put("created_at", now())
                .put("message", JSONObject().put("role", "assistant").put("content", "")).put("done_reason", "load").put("done", true))
        }
        val tools = b.optJSONArray("tools") ?: JSONArray()
        val stream = b.optBoolean("stream", true)
        val lines = Lines(out)
        var streamed = false
        val msg = run(f, toOpenAi(msgs), tools, maxTokens(b), if (!stream) null else { piece ->
            streamed = true
            lines.line(JSONObject().put("model", nm).put("created_at", now())
                .put("message", JSONObject().put("role", "assistant").put("content", piece)).put("done", false))
        })
        val text = if (msg.isNull("content")) "" else msg.optString("content", "")
        val reply = JSONObject().put("role", "assistant").put("content", if (streamed) "" else text)
        ollamaCalls(msg)?.let { reply.put("tool_calls", it) }
        val done = JSONObject().put("model", nm).put("created_at", now()).put("message", reply).put("done_reason", "stop")
            .put("done", true).put("total_duration", msg.optLong("_ns"))
        if (stream) lines.line(done) else send(out, 200, done)
    }

    private fun generate(out: OutputStream, b: JSONObject) {
        val nm = name(b)
        val f = resolve(app, nm) ?: return err(out, 404, "model '$nm' not found, try pulling it first")
        val prompt = b.optString("prompt")
        if (prompt.isBlank()) {
            LocalLlm.load(app, f)
            return send(out, 200, JSONObject().put("model", nm).put("created_at", now()).put("response", "").put("done", true).put("done_reason", "load"))
        }
        val msgs = JSONArray()
        if (b.optString("system").isNotBlank()) msgs.put(JSONObject().put("role", "system").put("content", b.optString("system")))
        msgs.put(JSONObject().put("role", "user").put("content", prompt))
        val stream = b.optBoolean("stream", true)
        val lines = Lines(out)
        var streamed = false
        val msg = run(f, msgs, JSONArray(), maxTokens(b), if (!stream) null else { piece ->
            streamed = true
            lines.line(JSONObject().put("model", nm).put("created_at", now()).put("response", piece).put("done", false))
        })
        val done = JSONObject().put("model", nm).put("created_at", now()).put("response", if (streamed) "" else msg.optString("content", ""))
            .put("done", true).put("done_reason", "stop").put("total_duration", msg.optLong("_ns"))
        if (stream) lines.line(done) else send(out, 200, done)
    }

    private fun openai(out: OutputStream, b: JSONObject) {
        val nm = b.optString("model")
        val f = resolve(app, nm) ?: LocalLlm.loaded ?: return err(out, 404, "model '$nm' not found")
        val msgs = b.optJSONArray("messages") ?: JSONArray()
        // il formato è già quello del motore; le immagini non le vede: tengo solo il testo
        for (i in 0 until msgs.length()) {
            val m = msgs.getJSONObject(i)
            val c = m.opt("content")
            if (c is JSONArray) m.put("content", (0 until c.length()).mapNotNull { c.optJSONObject(it)?.optString("text")?.takeIf { t -> t.isNotBlank() } }.joinToString("\n"))
        }
        val msg = run(f, msgs, b.optJSONArray("tools") ?: JSONArray(), maxTokens(b), null)
        msg.remove("_ns")
        val calls = msg.optJSONArray("tool_calls")?.takeIf { it.length() > 0 }
        val reason = if (calls != null) "tool_calls" else "stop"
        val id = "chatcmpl-" + UUID.randomUUID().toString().take(12)
        val created = System.currentTimeMillis() / 1000
        if (b.optBoolean("stream")) {
            val sse = Lines(out, sse = true)
            val delta = JSONObject().put("role", "assistant").put("content", if (msg.isNull("content")) "" else msg.optString("content"))
            if (calls != null) delta.put("tool_calls", JSONArray().apply { for (i in 0 until calls.length()) put(calls.getJSONObject(i).put("index", i)) })
            sse.line(JSONObject().put("id", id).put("object", "chat.completion.chunk").put("created", created).put("model", nm)
                .put("choices", JSONArray().put(JSONObject().put("index", 0).put("delta", delta).put("finish_reason", JSONObject.NULL))))
            sse.line(JSONObject().put("id", id).put("object", "chat.completion.chunk").put("created", created).put("model", nm)
                .put("choices", JSONArray().put(JSONObject().put("index", 0).put("delta", JSONObject()).put("finish_reason", reason))))
            sse.line("[DONE]")
        } else send(out, 200, JSONObject().put("id", id).put("object", "chat.completion").put("created", created).put("model", nm)
            .put("choices", JSONArray().put(JSONObject().put("index", 0).put("message", msg.put("role", "assistant")).put("finish_reason", reason)))
            .put("usage", JSONObject().put("prompt_tokens", 0).put("completion_tokens", 0).put("total_tokens", 0)))
    }

    private fun pullReq(out: OutputStream, b: JSONObject) {
        val nm = name(b)
        if (nm.isBlank()) return err(out, 400, "manca il nome del modello")
        val stream = b.optBoolean("stream", true)
        val lines = Lines(out)
        if (stream) lines.line(JSONObject().put("status", "pulling manifest"))
        try {
            pull(app, nm, { mb, tot ->
                if (stream) lines.line(JSONObject().put("status", "pulling $nm").put("digest", nm)
                    .put("total", tot.toLong() * 1024 * 1024).put("completed", mb.toLong() * 1024 * 1024))
            })
        } catch (e: Throwable) {
            if (stream) lines.line(JSONObject().put("error", e.message ?: e.toString())) else err(out, 500, e.message ?: e.toString())
            return
        }
        if (stream) lines.line(JSONObject().put("status", "success")) else send(out, 200, JSONObject().put("status", "success"))
    }
}
