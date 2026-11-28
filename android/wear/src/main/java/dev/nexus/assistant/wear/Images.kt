package dev.nexus.assistant.wear

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import com.google.android.gms.wearable.Wearable
import dev.nexus.llama.ImageApi
import kotlinx.coroutines.tasks.await
import kotlinx.coroutines.withTimeoutOrNull
import okhttp3.OkHttpClient
import org.json.JSONObject
import java.io.File
import java.util.concurrent.TimeUnit

/**
 * Immagini sull'orologio: le crea il telefono (con le impostazioni di NEXUS sul telefono), le salva nella sua Galleria
 * e ne manda qui una versione piccola. Senza telefono vicino le chiede da sé allo stesso servizio (via Wi-Fi/LTE).
 */
object Images {
    private const val PATH = "/nexus/image"
    private val http = OkHttpClient.Builder().proxySelector(Ts.selector).connectTimeout(15, TimeUnit.SECONDS).readTimeout(420, TimeUnit.SECONDS).build()

    /** Ritorna (immagine, salvata sul telefono?). */
    suspend fun generate(ctx: Context, prompt: String, shape: String): Pair<Bitmap, Boolean> {
        val req = JSONObject().put("prompt", prompt).put("shape", shape).toString().toByteArray()
        val nodes = runCatching { Wearable.getNodeClient(ctx).connectedNodes.await() }.getOrDefault(emptyList())
        for (n in nodes) {
            val r = withTimeoutOrNull(450_000) {
                runCatching { Wearable.getMessageClient(ctx).sendRequest(n.id, PATH, req).await() }.getOrNull()
            } ?: continue
            if (r.size >= 3 && String(r, 0, 3, Charsets.ISO_8859_1) == "err") error(String(r, 3, r.size - 3))
            if (r.size > 2 && r[0] == 'o'.code.toByte() && r[1] == 'k'.code.toByte()) return (BitmapFactory.decodeByteArray(r, 2, r.size - 2) ?: error("immagine non leggibile")) to true
        }
        return direct(ctx, prompt, shape) to false
    }

    private fun direct(ctx: Context, prompt: String, shape: String): Bitmap {
        val o = JSONObject(Prefs.image)
        val mode = o.optString("mode", "auto")
        val model = o.optString("model")
        val (url, key, m) = when (mode) {
            "custom" -> Triple(o.optString("url"), o.optString("key"), model)
            "brain" -> Prefs.providers.firstOrNull { it.id == o.optString("brain") }?.let { Triple(it.baseUrl, it.apiKey, model) }
                ?: error("il cervello scelto per le immagini non c'è")
            else -> Prefs.providers.firstOrNull { it.kind == "ollama" && !it.baseUrl.trimEnd('/').endsWith("/v1") && "127.0.0.1" !in it.baseUrl }
                ?.let { Triple(it.baseUrl, it.apiKey, "z-image-turbo") }
                ?: Prefs.providers.firstOrNull { it.kind == "openai" && ImageApi.unsupported(it.baseUrl) == null }?.let { Triple(it.baseUrl, it.apiKey, "") }
                ?: error("telefono lontano e nessun servizio per le immagini: sceglilo nell'app NEXUS del telefono")
        }
        val (w, h) = when (shape) { "verticale" -> 768 to 1024; "orizzontale" -> 1024 to 768; else -> 1024 to 1024 }
        val data = ImageApi.generate(http, url, key, m, prompt, w, h)
        val opts = BitmapFactory.Options().apply { inSampleSize = 2 }          // l'orologio non ha bisogno di 1024 pixel
        val b = BitmapFactory.decodeByteArray(data, 0, data.size, opts) ?: error("immagine non leggibile")
        File(ctx.filesDir, "images/nexus-${System.currentTimeMillis()}.jpg").apply { parentFile?.mkdirs() }
            .outputStream().use { b.compress(Bitmap.CompressFormat.JPEG, 85, it) }
        return b
    }
}
