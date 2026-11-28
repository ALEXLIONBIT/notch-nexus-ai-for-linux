package dev.nexus.assistant.core

import android.content.Context
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import dev.nexus.llama.HfFile
import dev.nexus.llama.LocalLlm
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** Modelli AI che girano su questo dispositivo: stato per la UI, download e scelta come cervello. */
object DeviceBrain {
    const val ID = "device"
    var status by mutableStateOf("")
    var pct by mutableStateOf(-1)
    var busy by mutableStateOf(false)
    var results by mutableStateOf(listOf<HfFile>())
    var quants by mutableStateOf(mapOf<String, List<HfFile>>())    // repo → tutte le sue quantizzazioni
    var quantsLoading by mutableStateOf("")

    /** Apre (o chiude) l'elenco delle quantizzazioni di un repo di Hugging Face. */
    suspend fun toggleQuants(repo: String) = withContext(Dispatchers.IO) {
        if (repo in quants) { quants = quants - repo; return@withContext }
        quantsLoading = repo
        try { quants = quants + (repo to LocalLlm.quants(repo)) }
        catch (e: Exception) { status = tr("Errore: {}", e.message) }
        finally { quantsLoading = "" }
    }
    var installed by mutableStateOf(listOf<String>())
    @Volatile private var stop = false

    fun refresh(ctx: Context) { installed = LocalLlm.installed(ctx).map { it.name } }

    fun pretty(file: String) = LocalLlm.ollamaName(file) ?: file.removeSuffix(".gguf").replace('_', ' ')

    /** Diventa il cervello attivo (provider "Sul telefono"). */
    fun use(file: String) {
        val p = Provider(id = ID, name = tr("Sul telefono"), preset = "device", kind = "device", baseUrl = "", model = file)
        Prefs.providers = Prefs.providers.filter { it.id != ID } + p
        Prefs.activeProvider = ID
        
        Prefs.save()
        Core.warmup()
    }

    fun inUse(file: String) = Prefs.activeProvider == ID && Prefs.providers.any { it.id == ID && it.model == file }

    suspend fun search(q: String) = withContext(Dispatchers.IO) {
        busy = true; status = tr("Cerco…")
        try {
            results = LocalLlm.search(q)
            status = if (results.isEmpty()) tr("Niente trovato") else ""
        } catch (e: Exception) { status = tr("Errore: {}", e.message) } finally { busy = false }
    }

    /** Scarica un modello di Ollama per nome (es. "qwen3:1.7b", "gemma3:1b") e lo fa girare sul telefono. */
    suspend fun pullOllama(ctx: Context, name: String, thenUse: Boolean = true) = withContext(Dispatchers.IO) {
        if (busy || name.isBlank()) return@withContext
        busy = true; stop = false; pct = 0
        try {
            status = tr("Cerco {} su ollama.com…", name)
            val file = LocalOllama.pull(ctx, name.trim(), { mb, tot ->
                pct = if (tot > 0) mb * 100 / tot else -1
                status = tr("Scarico {}… {} / {} MB", name.trim(), mb, tot)
            }, { stop })
            if (thenUse) use(file)
            status = tr("Pronto: {}", pretty(file))
        } catch (e: Throwable) {
            status = tr("Errore: {}", e.message)
        } finally { busy = false; pct = -1; refresh(ctx) }
    }

    suspend fun download(ctx: Context, repo: String, file: String, thenUse: Boolean = true) = withContext(Dispatchers.IO) {
        if (busy) return@withContext
        busy = true; stop = false; pct = 0
        val name = file.substringAfterLast('/')
        try {
            LocalLlm.download(ctx, repo, file, { mb, tot ->
                pct = if (tot > 0) mb * 100 / tot else -1
                status = tr("Scarico {}… {} / {} MB", pretty(name), mb, tot)
            }, { stop })
            refresh(ctx)
            status = tr("Provo il modello…")
            LocalLlm.load(ctx, name)          // controlla subito che parta su questo dispositivo
            if (thenUse) use(name)
            LocalOllama.autoStart(ctx)
            status = tr("Pronto: {}", pretty(name))
        } catch (e: Throwable) {
            status = tr("Errore: {}", e.message)
        } finally { busy = false; pct = -1 }
    }

    fun cancel() { stop = true; LocalLlm.cancel() }

    fun delete(ctx: Context, file: String) {
        LocalLlm.delete(ctx, file)
        if (inUse(file)) { Prefs.providers = Prefs.providers.filter { it.id != ID }; Prefs.activeProvider = Prefs.providers.firstOrNull()?.id ?: ""; Prefs.save() }
        refresh(ctx)
    }
}
