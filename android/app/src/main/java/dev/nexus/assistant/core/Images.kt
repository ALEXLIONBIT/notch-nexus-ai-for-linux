package dev.nexus.assistant.core

import android.content.ContentValues
import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.os.Environment
import android.provider.MediaStore
import dev.nexus.llama.ImageApi
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import java.io.ByteArrayOutputStream
import java.io.File
import java.util.concurrent.TimeUnit

/**
 * Immagini: le crea il servizio scelto in Configura → Immagini.
 *  - Automatico: il PC con NEXUS (Z-Image-Turbo) se c'è un cervello Ollama sul PC, altrimenti un cervello online che le sa fare
 *  - Da un cervello: uno dei cervelli già messi (indirizzo e chiave sono i suoi), con il modello che vuoi
 *  - Altro provider: servizio, indirizzo, chiave e modello a scelta
 */
object Images {
    private val http = OkHttpClient.Builder().proxySelector(Ts.selector).connectTimeout(15, TimeUnit.SECONDS).readTimeout(420, TimeUnit.SECONDS).build()

    data class Target(val url: String, val key: String, val model: String, val who: String)

    private fun fromBrain(p: Provider, model: String): Target = when {
        p.kind == "device" -> error(tr("I modelli che girano sul telefono non sanno fare immagini: scegli un altro provider per le immagini"))
        p.kind == "ollama" && LocalOllama.isLocal(p) -> error(tr("L'Ollama del telefono non sa fare immagini: scegli un altro provider per le immagini"))
        p.kind == "ollama" -> Target(p.baseUrl, p.apiKey, model.ifBlank { "z-image-turbo" }, p.name)    // il PC con NEXUS
        else -> Target(p.baseUrl, p.apiKey, model, p.name)
    }

    /** Chi crea le immagini adesso. */
    fun target(): Target = when (Prefs.imgMode) {
        "brain" -> fromBrain(Prefs.providers.firstOrNull { it.id == Prefs.imgBrain }
            ?: error(tr("Il cervello scelto per le immagini non c'è più: sceglilo in Configura → Immagini")), Prefs.imgModel)
        "custom" -> Target(Prefs.imageUrl, customKey(), Prefs.imgModel, Prefs.imageUrl.removePrefix("https://").removePrefix("http://").substringBefore('/'))
        else -> {
            val pc = Prefs.providers.firstOrNull { it.kind == "ollama" && !it.baseUrl.trimEnd('/').endsWith("/v1") && !LocalOllama.isLocal(it) }
            val online = (listOfNotNull(Prefs.active()) + Prefs.providers)
                .firstOrNull { it.kind == "openai" && it.baseUrl.isNotBlank() && ImageApi.unsupported(it.baseUrl) == null }
            when {
                pc != null -> fromBrain(pc, "")
                online != null -> fromBrain(online, "")
                else -> error(tr("Nessuno sa fare immagini: scegli chi le crea in Configura → Immagini"))
            }
        }
    }

    private fun host(url: String) = url.trim().removePrefix("https://").removePrefix("http://").substringBefore('/').substringBefore(':').lowercase()

    /** Cervelli con una chiave API, da riusare in "Altro provider" senza riscriverla. */
    fun keyBrains(): List<Provider> = Prefs.providers.filter { it.apiKey.isNotBlank() }

    /** Il cervello che parla con lo stesso servizio (stesso indirizzo), se ha una chiave. */
    fun brainFor(url: String): Provider? = host(url).takeIf { it.isNotBlank() }?.let { h -> keyBrains().firstOrNull { host(it.baseUrl) == h } }

    /** Chiave di "Altro provider": quella del cervello scelto (sempre aggiornata) oppure quella scritta a mano. */
    fun customKey(): String = keyBrains().firstOrNull { it.id == Prefs.imgKeyBrain }?.apiKey ?: Prefs.imgKey

    /** Descrizione breve per le impostazioni: "gpt-image-1 · OpenAI". */
    fun describe(): String = runCatching { target() }.fold(
        { t -> "${t.model.ifBlank { ImageApi.defaultModel(t.url) }} · ${t.who}" },
        { e -> e.message ?: "" })

    /** Dimensioni dalla risoluzione scelta (lato lungo) e dalla forma. */
    private fun dims(shape: String): Pair<Int, Int> {
        val side = Prefs.imgRes.coerceIn(512, 2048)
        val short = side * 3 / 4 / 16 * 16
        return when (shape) { "verticale" -> short to side; "orizzontale" -> side to short; else -> side to side }
    }

    /** Crea l'immagine e ritorna i byte (senza salvarla). */
    suspend fun bytes(prompt: String, shape: String): ByteArray = withContext(Dispatchers.IO) {
        val t = target()
        val (w, h) = dims(shape)
        ImageApi.generate(http, t.url, t.key, t.model, prompt, w, h, Prefs.imgUpscale)
    }

    /** L'ultima immagine creata (per "animala": diventa il primo fotogramma di un video). */
    @Volatile var lastPath: String? = null

    /** Crea l'immagine, la salva nell'app e nella Galleria (Pictures/NEXUS) e ritorna il percorso. */
    suspend fun generate(ctx: Context, prompt: String, shape: String): String = withContext(Dispatchers.IO) {
        save(ctx, bytes(prompt, shape)).also { lastPath = it }
    }

    /** Modifica una foto con l'AI (stesso servizio delle immagini: Gemini, OpenAI, il PC con Z-Image…).
     *  Il risultato va nella chat (r1, r2…) e nella Galleria; ritorna il file. */
    suspend fun edit(ctx: Context, src: File, prompt: String, strength: Double?): File = withContext(Dispatchers.IO) {
        val t = target()
        val out = ImageApi.edit(http, t.url, t.key, t.model, prompt, Media.jpeg(src, 2048), strength)
        Media.saveResult(ctx, out, "foto." + ImageApi.mime(out).substringAfter('/').replace("jpeg", "jpg"))
            .also { lastPath = it.absolutePath }
    }

    fun save(ctx: Context, data: ByteArray): String {
        val mime = ImageApi.mime(data)
        val name = "nexus-${System.currentTimeMillis()}." + mime.substringAfter('/').replace("jpeg", "jpg")
        val local = File(ctx.filesDir, "images/$name").apply { parentFile?.mkdirs(); writeBytes(data) }
        val values = ContentValues().apply {
            put(MediaStore.Images.Media.DISPLAY_NAME, name); put(MediaStore.Images.Media.MIME_TYPE, mime)
            put(MediaStore.Images.Media.RELATIVE_PATH, Environment.DIRECTORY_PICTURES + "/NEXUS")
        }
        ctx.contentResolver.insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, values)?.let { uri ->
            ctx.contentResolver.openOutputStream(uri)?.use { it.write(data) }
        }
        return local.absolutePath
    }

    /** Versione piccola (JPEG) da mandare all'orologio: i messaggi verso l'orologio devono restare leggeri. */
    fun thumb(data: ByteArray, side: Int = 384): ByteArray {
        val b = BitmapFactory.decodeByteArray(data, 0, data.size) ?: error("immagine non leggibile")
        val k = side.toFloat() / maxOf(b.width, b.height)
        val s = if (k < 1f) Bitmap.createScaledBitmap(b, (b.width * k).toInt(), (b.height * k).toInt(), true) else b
        return ByteArrayOutputStream().also { s.compress(Bitmap.CompressFormat.JPEG, 80, it) }.toByteArray()
    }

    /** "Trova modelli": quelli del servizio che sembrano fare immagini. */
    suspend fun models(url: String, key: String): List<String> = withContext(Dispatchers.IO) { ImageApi.models(http, url, key) }
}
