package dev.nexus.assistant.core

import android.content.Context
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.google.android.gms.wearable.Wearable
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.tasks.await
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.security.MessageDigest
import java.util.concurrent.TimeUnit

/** Una cosa attorno all'app che può avere un aggiornamento: Ollama, i modelli, NEXUS sul PC, l'orologio. */
data class DepItem(
    val id: String,
    val name: String,
    val current: String = "",
    val latest: String = "",
    val state: String = "ok",          // ok | update | info | error
    val note: String = "",
    val action: String? = null,        // pc_models | direct_models | watch | local_pull | local_start
    val base: String = "",
    val key: String = "",
    val models: List<String> = emptyList(),
    val button: String = "",           // testo del tasto (vuoto = "Aggiorna")
)

/** "Controlla aggiornamenti" guarda anche quello che sta attorno al telefono:
 *  - il PC con NEXUS (gateway /nexus/status): versione di NEXUS, Ollama, modelli e programmi del PC;
 *  - un Ollama senza NEXUS: versione e modelli con una versione nuova su ollama.com;
 *  - l'orologio con NEXUS per Wear OS: versione installata e ultima uscita;
 *  - "Ollama sul telefono" (dentro NEXUS): acceso o no, modelli da installare o da aggiornare. */
object Deps {
    private const val OLLAMA_RELEASE = "https://api.github.com/repos/ollama/ollama/releases/latest"
    private const val RELEASES = "https://api.github.com/repos/ALEXLIONBIT/notch-nexus-ai-for-linux/releases?per_page=40"
    private const val REGISTRY = "https://registry.ollama.ai/v2"
    const val WATCH_VERSION = "/nexus/version"
    const val WATCH_UPDATE = "/nexus/update"

    var items by mutableStateOf(listOf<DepItem>())
    var checking by mutableStateOf(false)
    var working by mutableStateOf("")         // id della voce che si sta aggiornando
    var progress by mutableStateOf("")

    private val http = OkHttpClient.Builder().connectTimeout(8, TimeUnit.SECONDS).readTimeout(30, TimeUnit.SECONDS).build()
    private val longHttp = http.newBuilder().readTimeout(0, TimeUnit.SECONDS).build()

    private fun req(url: String, key: String = "") = Request.Builder().url(url).header("User-Agent", "nexus-android")
        .apply { if (key.isNotBlank()) header("Authorization", "Bearer $key") }

    private fun get(url: String, key: String = ""): String = http.newCall(req(url, key).build()).execute().use { r ->
        val t = r.body?.string().orEmpty()
        if (!r.isSuccessful) throw java.io.IOException("HTTP ${r.code}")
        t
    }

    private fun ver(v: String) = Regex("\\d+").findAll(v).take(4).map { it.value.toInt() }.toList()
    private fun newer(a: String, b: String): Boolean {
        val x = ver(a); val y = ver(b)
        for (i in 0 until maxOf(x.size, y.size)) { val d = x.getOrElse(i) { 0 } - y.getOrElse(i) { 0 }; if (d != 0) return d > 0 }
        return false
    }

    private fun sha256(b: ByteArray) = MessageDigest.getInstance("SHA-256").digest(b).joinToString("") { "%02x".format(it) }

    /** Digest del modello su ollama.com; null se non viene da lì (creato in casa, hf.co…). */
    private fun registryDigest(name: String): String? {
        val base = name.substringBefore(":"); val tag = name.substringAfter(":", "latest")
        if (base.startsWith("hf.co/") || base.startsWith("huggingface.co/") || base.count { it == '/' } > 1) return null
        val ns = base.substringBeforeLast("/", "library"); val model = base.substringAfterLast("/")
        http.newCall(req("$REGISTRY/$ns/$model/manifests/$tag")
            .header("Accept", "application/vnd.docker.distribution.manifest.v2+json").build()).execute().use { r ->
            if (r.code == 404) return null
            if (!r.isSuccessful) throw java.io.IOException("HTTP ${r.code}")
            return sha256(r.body!!.bytes())
        }
    }

    private fun ollamaProviders() = Prefs.providers
        .filter { it.kind == "ollama" && !it.baseUrl.trimEnd('/').endsWith("/v1") && it.baseUrl.isNotBlank() }
        .distinctBy { it.baseUrl.trimEnd('/') }

    suspend fun check(ctx: Context) = withContext(Dispatchers.IO) {
        if (checking || working.isNotEmpty()) return@withContext
        checking = true
        try {
            val latestOllama = runCatching { JSONObject(get(OLLAMA_RELEASE)).getString("tag_name").removePrefix("v") }.getOrDefault("")
            val out = mutableListOf<DepItem>()
            out += phone(ctx, latestOllama)
            for (p in ollamaProviders()) {
                if (LocalOllama.isLocal(p)) continue           // l'Ollama del telefono l'ha già guardato phone()
                val base = p.baseUrl.trimEnd('/')
                val pc = runCatching { JSONObject(get("$base/nexus/status", p.apiKey)) }.getOrNull()
                out += if (pc != null) fromPc(p, base, pc) else direct(p, base, latestOllama)
            }
            out += watch(ctx)
            items = out
        } finally { checking = false }
    }

    /** Il PC ha NEXUS: il controllo lo fa lui (anche i programmi del sistema), qui lo mostro. */
    private fun fromPc(p: Provider, base: String, pc: JSONObject): List<DepItem> {
        val out = mutableListOf<DepItem>()
        val who = p.name.ifBlank { "PC" }
        val nx = pc.optJSONObject("nexus") ?: JSONObject()
        val behind = nx.optInt("behind")
        out += DepItem("pc-nexus-$base", tr("NEXUS su {}", who), nx.optString("version").ifBlank { nx.optString("current") },
            if (behind > 0) tr("nuova versione") else "", if (behind > 0) "update" else "ok",
            if (behind > 0) tr("Si aggiorna dal PC: Personalizza → Aggiornamenti") else "")
        val deps = pc.optJSONObject("deps") ?: JSONObject()
        val arr = deps.optJSONArray("items") ?: JSONArray()
        if (arr.length() == 0 && deps.optBoolean("checking"))
            out += DepItem("pc-wait-$base", tr("{}: controllo in corso…", who), state = "info", note = tr("Riprova tra poco"))
        for (i in 0 until arr.length()) {
            val d = arr.getJSONObject(i)
            val id = d.optString("id")
            val state = d.optString("state", "info")
            val remote = id == "models" && d.optString("action").let { it.isNotBlank() && it != "null" }
            var note = d.optString("note")
            if (deps.optString("working") == id && deps.optString("text").isNotBlank()) note = deps.optString("text")
            if (state == "update" && !remote) note = (if (note.isBlank()) "" else "$note · ") + tr("si aggiorna dal PC")
            val ms = d.optJSONArray("models")?.let { a -> (0 until a.length()).map { a.getString(it) } } ?: emptyList()
            out += DepItem("pc-$id-$base", "${d.optString("name")} ($who)", d.optString("current"), d.optString("latest"),
                state, note, if (remote) "pc_models" else null, base, p.apiKey, ms)
        }
        return out
    }

    /** Un Ollama senza NEXUS davanti: lo controllo da qui. */
    private suspend fun direct(p: Provider, base: String, latestOllama: String): List<DepItem> = coroutineScope {
        val who = p.name.ifBlank { "Ollama" }
        val out = mutableListOf<DepItem>()
        val v = runCatching { JSONObject(get("$base/api/version", p.apiKey)).optString("version") }.getOrNull()
        if (v == null) {
            out += DepItem("ollama-$base", tr("Ollama ({})", who), state = "error", note = tr("Non risponde: il PC è acceso e collegato?"))
            return@coroutineScope out
        }
        out += if (latestOllama.isNotBlank() && newer(latestOllama, v))
            DepItem("ollama-$base", tr("Ollama ({})", who), v, latestOllama, "update", tr("Si aggiorna sul PC dove gira Ollama"))
        else DepItem("ollama-$base", tr("Ollama ({})", who), v)
        val tags = runCatching { JSONObject(get("$base/api/tags", p.apiKey)).getJSONArray("models") }.getOrNull()
        if (tags != null) {
            val list = (0 until tags.length()).map { tags.getJSONObject(it) }
            val old = list.map { m ->
                async(Dispatchers.IO) {
                    val d = runCatching { registryDigest(m.getString("name")) }.getOrNull()
                    if (d != null && d != m.optString("digest")) m.getString("name").removeSuffix(":latest") else null
                }
            }.awaitAll().filterNotNull()
            out += if (old.isEmpty()) DepItem("models-$base", tr("Modelli ({})", who), tr("{} installati", list.size))
            else DepItem("models-$base", tr("Modelli ({})", who), tr("{} installati", list.size), tr("{} da aggiornare", old.size), "update",
                old.take(8).joinToString(", ") + if (old.size > 8) "…" else "", "direct_models", base, p.apiKey, old)
        }
        out
    }

    /**
     * "Ollama sul telefono": NEXUS stesso fa da Ollama (127.0.0.1:11434) con il suo llama.cpp.
     * Parte da solo quando c'è un modello; qui si installano i modelli che mancano e si aggiornano quelli di ollama.com.
     * Se sul telefono c'è già un Ollama di Termux, si controlla quello.
     */
    private suspend fun phone(ctx: Context, latestOllama: String): List<DepItem> = coroutineScope {
        val out = mutableListOf<DepItem>()
        val local = Prefs.providers.filter { LocalOllama.isLocal(it) }
        val files = dev.nexus.llama.LocalLlm.installed(ctx).map { it.name }
        if (files.isEmpty() && local.isEmpty()) return@coroutineScope out
        if (LocalOllama.wanted(ctx)) LocalOllama.ensure(ctx)
        val termux = LocalOllama.foreign
        if (termux != null) {                                   // un Ollama vero (Termux) occupa la porta: lo controllo come gli altri
            local.firstOrNull()?.let { out += direct(it.copy(name = tr("sul telefono")), it.baseUrl.trimEnd('/'), latestOllama) }
            return@coroutineScope out
        }
        val name = tr("Ollama sul telefono")
        out += if (LocalOllama.running)
            DepItem("phone-ollama", name, tr("dentro NEXUS"), note = tr("Acceso su 127.0.0.1:{} con {} modelli. Non serve Termux.", LocalOllama.PORT, files.size))
        else if (files.isEmpty())
            DepItem("phone-ollama", name, tr("dentro NEXUS"), state = "info", note = tr("Si accende da solo appena c'è un modello sul telefono"))
        else DepItem("phone-ollama", name, tr("spento"), state = "error", note = tr("Non riesco ad aprire la porta {}", LocalOllama.PORT),
            action = "local_start", button = tr("Avvia"))
        // modelli che un cervello vuole ma che sul telefono non ci sono ancora
        val missing = local.map { it.model.trim() }.filter { it.isNotBlank() && LocalOllama.resolve(ctx, it) == null }.distinct()
        for (m in missing) {
            val size = runCatching { if (m.startsWith("hf.co/")) 0 else dev.nexus.llama.LocalLlm.ollamaBlob(m).sizeMb }.getOrNull()
            out += if (size == null) DepItem("phone-missing-$m", tr("Modello {} (telefono)", m), tr("non installato"), state = "error",
                note = tr("Non lo trovo su ollama.com: controlla il nome (es. qwen3:1.7b, gemma3:1b)"))
            else DepItem("phone-missing-$m", tr("Modello {} (telefono)", m), tr("non installato"), state = "update",
                note = (if (size > 0) tr("{} MB · ", size) else "") +
                    (if (size > 0 && !dev.nexus.llama.LocalLlm.fits(ctx, size)) tr("forse troppo grande per questo telefono · ") else "") +
                    tr("lo scarico e lo faccio girare qui"),
                action = "local_pull", models = listOf(m), button = tr("Installa"))
        }
        // modelli presi da ollama.com con una versione nuova
        val fromOllama = files.filter { dev.nexus.llama.LocalLlm.ollamaName(it) != null && dev.nexus.llama.LocalLlm.ollamaDigest(ctx, it).isNotBlank() }
        val old = fromOllama.map { f ->
            async(Dispatchers.IO) {
                val n = dev.nexus.llama.LocalLlm.ollamaName(f)!!
                val d = runCatching { dev.nexus.llama.LocalLlm.ollamaBlob(n).manifest }.getOrNull()
                if (d != null && d != dev.nexus.llama.LocalLlm.ollamaDigest(ctx, f)) n else null
            }
        }.awaitAll().filterNotNull()
        if (files.isNotEmpty())
            out += if (old.isEmpty()) DepItem("phone-models", tr("Modelli sul telefono"), tr("{} installati", files.size))
            else DepItem("phone-models", tr("Modelli sul telefono"), tr("{} installati", files.size), tr("{} da aggiornare", old.size), "update",
                old.joinToString(", "), "local_pull", models = old)
        out
    }

    /** L'orologio: chiede la versione installata e la confronta con l'ultima release wear-v. */
    private suspend fun watch(ctx: Context): List<DepItem> {
        val nodes = runCatching { Wearable.getNodeClient(ctx).connectedNodes.await() }.getOrDefault(emptyList())
        if (nodes.isEmpty()) return emptyList()
        val latest = runCatching {
            val a = JSONArray(get(RELEASES))
            (0 until a.length()).map { a.getJSONObject(it) }
                .filter { it.optString("tag_name").startsWith("wear-v") && !it.optBoolean("draft") }
                .map { it.getString("tag_name").removePrefix("wear-v") }
                .reduceOrNull { x, y -> if (newer(y, x)) y else x }.orEmpty()
        }.getOrDefault("")
        return nodes.map { n ->
            val v = withTimeoutOrNull(8000) {
                runCatching { Wearable.getMessageClient(ctx).sendRequest(n.id, WATCH_VERSION, ByteArray(0)).await().decodeToString() }.getOrNull()
            }
            val name = tr("App dell'orologio ({})", n.displayName)
            when {
                v == null -> DepItem("watch-${n.id}", name, state = "info",
                    note = tr("Non so che versione ha: sull'orologio apri NEXUS → Aggiornamenti"), action = "watch", base = n.id)
                latest.isNotBlank() && newer(latest, v) -> DepItem("watch-${n.id}", name, v, latest, "update",
                    tr("La scarica l'orologio: conferma lì l'installazione"), "watch", n.id)
                else -> DepItem("watch-${n.id}", name, v)
            }
        }
    }

    suspend fun apply(ctx: Context, item: DepItem) = withContext(Dispatchers.IO) {
        if (working.isNotEmpty()) return@withContext
        working = item.id; progress = ""
        try {
            when (item.action) {
                "pc_models" -> {
                    http.newCall(req("${item.base}/nexus/deps_apply", item.key)
                        .post("""{"id":"models"}""".toRequestBody("application/json".toMediaType())).build()).execute()
                        .use { if (!it.isSuccessful) error("il PC risponde HTTP ${it.code}") }
                    progress = tr("Il PC sta scaricando i modelli…")
                    delay(2000)
                    while (true) {                       // il lavoro lo fa il PC: qui seguo l'avanzamento
                        val d = runCatching { JSONObject(get("${item.base}/nexus/status", item.key)).getJSONObject("deps") }.getOrNull()
                        if (d != null) {
                            if (d.optString("working").isEmpty()) {
                                progress = d.optString("error").ifBlank { d.optString("text").ifBlank { tr("Fatto") } }
                                break
                            }
                            if (d.optString("text").isNotBlank()) progress = d.optString("text")
                        }
                        delay(3000)
                    }
                }
                "direct_models" -> {
                    for ((i, m) in item.models.withIndex()) {
                        progress = "[${i + 1}/${item.models.size}] $m…"
                        longHttp.newCall(req("${item.base}/api/pull", item.key)
                            .post(JSONObject().put("model", m).put("stream", true).toString().toRequestBody("application/json".toMediaType()))
                            .build()).execute().use { r ->
                            if (!r.isSuccessful) error("HTTP ${r.code}")
                            val src = r.body!!.source()
                            while (!src.exhausted()) {
                                val line = src.readUtf8Line() ?: break
                                val ev = runCatching { JSONObject(line) }.getOrNull() ?: continue
                                if (ev.has("error")) error(ev.getString("error"))
                                val tot = ev.optLong("total"); val done = ev.optLong("completed")
                                progress = "[${i + 1}/${item.models.size}] $m " + if (tot > 0) "${done * 100 / tot}%" else ev.optString("status")
                            }
                        }
                    }
                    progress = tr("Modelli aggiornati")
                }
                "local_pull" -> {
                    for ((i, m) in item.models.withIndex()) {
                        val pre = if (item.models.size > 1) "[${i + 1}/${item.models.size}] " else ""
                        progress = pre + tr("Cerco {}…", m)
                        val file = LocalOllama.pull(ctx, m, { mb, tot -> progress = pre + tr("Scarico {}… {} / {} MB", m, mb, tot) })
                        // se è il modello del cervello attivo, lo preparo subito
                        if (Prefs.providers.any { it.id == Prefs.activeProvider && LocalOllama.isLocal(it) && LocalOllama.resolve(ctx, it.model) == file }) Core.warmup()
                    }
                    progress = tr("Fatto: gira sul telefono")
                }
                "local_start" -> {
                    progress = if (LocalOllama.ensure(ctx)) tr("Acceso") else tr("Non riuscito: la porta {} è occupata", LocalOllama.PORT)
                }
                "watch" -> {
                    // apre NEXUS sull'orologio con nexus-wear://update: in primo piano può chiedere la conferma
                    val nodes = Wearable.getNodeClient(ctx).connectedNodes.await().filter { item.base.isBlank() || it.id == item.base }
                    val helper = androidx.wear.remote.interactions.RemoteActivityHelper(ctx)
                    for (n in nodes) {
                        val opened = runCatching {
                            helper.startRemoteActivity(android.content.Intent(android.content.Intent.ACTION_VIEW)
                                .addCategory(android.content.Intent.CATEGORY_BROWSABLE)
                                .setData(android.net.Uri.parse("nexus-wear://update")), n.id).get(20, TimeUnit.SECONDS)
                        }.isSuccess
                        if (!opened) Wearable.getMessageClient(ctx).sendMessage(n.id, WATCH_UPDATE, ByteArray(0)).await()
                    }
                    progress = tr("Guarda l'orologio: scarica l'aggiornamento e ti chiede di confermare")
                }
            }
        } catch (e: Exception) {
            progress = tr("Non riuscito: {}", e.message?.take(100))
        } finally { working = "" }
        if (item.action != "watch") { val msg = progress; check(ctx); progress = msg }
    }
}
