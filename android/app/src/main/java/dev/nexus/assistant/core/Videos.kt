package dev.nexus.assistant.core

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.os.Environment
import android.provider.MediaStore
import androidx.compose.runtime.mutableStateMapOf
import androidx.core.content.FileProvider
import dev.nexus.llama.VideoApi
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.concurrent.TimeUnit

/**
 * Video: li crea il servizio scelto in Configura → Video (di solito il PC con LTX dietro la API key).
 * Un video lungo ci mette minuti (40 s ≈ 10-20 minuti): parte in sottofondo, si segue con una notifica e quando è pronto
 * finisce nella Galleria (Movies/NEXUS) e in chat. I lavori in corso sono salvati: se l'app si chiude, riaprendola riprende.
 */
object Videos {
    private val http = OkHttpClient.Builder().proxySelector(Ts.selector).connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(600, TimeUnit.SECONDS).build()
    private const val CHANNEL = "videos"
    private const val CHANNEL_DONE = "videos_done"

    data class Target(val url: String, val key: String, val model: String, val who: String)

    /** Video in preparazione: id → "40 s · 35% · Clip 3 di 8" (si vede in Configura → Video). */
    val running = mutableStateMapOf<String, String>()

    /** Il cervello che passa dalla API key del PC (porta 11436): da lì vengono anche i video. */
    fun nexusBrain(): Provider? = Images.keyBrains().firstOrNull { Regex("https?://[^/]+:11436(/|$)").containsMatchIn(it.baseUrl.trim()) }

    /** Indirizzo dei video sul PC, ricavato dal cervello della API key ("" se non c'è). */
    fun nexusUrl(): String = nexusBrain()?.baseUrl?.trim()?.let { Regex("(https?://[^/]+:11436)").find(it)?.value?.plus("/v1") } ?: ""

    /** Chiave di "Altro provider": quella del cervello scelto oppure quella scritta a mano. */
    fun customKey(): String = Images.keyBrains().firstOrNull { it.id == Prefs.vidKeyBrain }?.apiKey ?: Prefs.vidKey

    fun target(): Target = when (Prefs.vidMode) {
        "brain" -> Prefs.providers.firstOrNull { it.id == Prefs.vidBrain }?.let { Target(it.baseUrl, it.apiKey, Prefs.vidModel, it.name) }
            ?: error(tr("Il cervello scelto per i video non c'è più: sceglilo in Configura → Video"))
        else -> {
            // indirizzo vuoto: se un cervello passa già dalla API key del PC, i video li fa lui (niente da configurare)
            val auto = Prefs.vidUrl.isBlank()
            val url = if (auto) nexusUrl() else Prefs.vidUrl
            if (url.isBlank()) error(tr("Nessuno fa i video: scegli il servizio in Configura → Video (es. il tuo PC con la API key)"))
            Target(url, if (auto) nexusBrain()?.apiKey.orEmpty() else customKey(), Prefs.vidModel,
                url.removePrefix("https://").removePrefix("http://").substringBefore('/'))
        }
    }

    fun describe(): String = runCatching { target() }.fold(
        { t -> "${t.model.ifBlank { VideoApi.defaultModel(t.url) }} · ${t.who}" }, { e -> e.message ?: "" })

    /** Dimensioni (multipli di 64, come vuole LTX) dalla risoluzione scelta e dalla forma. */
    fun dims(shape: String): Pair<Int, Int> {
        val (w, h) = if (Prefs.vidRes == "448") 768 to 448 else 1024 to 576
        return when (shape) { "verticale" -> h to w; "quadrata" -> h to h; else -> w to h }
    }

    /** Minuti stimati sul PC con LTX (per dirlo all'utente). */
    fun minutes(seconds: Double): Int = maxOf(1, Math.round(seconds * (if (Prefs.vidUpscale == "none") 25 else 35) / 60).toInt())

    private fun fmt(s: Double) = if (s % 1.0 == 0.0) s.toInt().toString() else "%.1f".format(s)

    /** Avvia il video sul servizio e lo segue in sottofondo. Ritorna l'id del lavoro. */
    suspend fun start(ctx: Context, prompt: String, seconds: Double, shape: String, startImage: String?, parts: List<String>,
                      title: String, narration: String, endImage: String? = null, sourceVideo: String? = null,
                      strength: Double? = null, keepAudio: Boolean = true): String {
        val t = target()
        val (w, h) = dims(shape)
        // foto grandi o HEIC/WebP: un JPEG da 2048 px basta (il server la adatta comunque alla risoluzione del video)
        fun bytes(p: String?): ByteArray? = p?.takeIf { it.isNotBlank() }?.let { path ->
            val f = File(path).takeIf { it.isFile } ?: error(tr("Non trovo l'immagine da animare"))
            if (f.extension.lowercase() in setOf("jpg", "jpeg", "png") && f.length() < 8L shl 20) f.readBytes() else Media.jpeg(f, 2048)
        }
        val img = withContext(Dispatchers.IO) { bytes(startImage) }
        val end = withContext(Dispatchers.IO) { bytes(endImage) }
        if (end != null && VideoApi.isOpenAi(t.url)) error(tr("Sora non sa finire su un'immagine scelta: usa il tuo PC con LTX in Configura → Video"))
        // video da modificare con l'AI: va al PC così com'è (LTX lo rimpicciolisce da solo); senza secondi lo usa tutto, max 60 s
        val src = sourceVideo?.takeIf { it.isNotBlank() }?.let { File(it).takeIf { f -> f.isFile } ?: error(tr("Non trovo il video da modificare")) }
        if (src != null && VideoApi.isOpenAi(t.url)) error(tr("Sora non sa modificare un video: usa il tuo PC con LTX in Configura → Video"))
        if (src != null && src.length() > 700L shl 20) error(tr("Il video è troppo grande da mandare: taglialo prima (edit_media) o scegline un pezzo"))
        val secs = if (src != null && seconds <= 0) withContext(Dispatchers.IO) {
            runCatching { android.media.MediaMetadataRetriever().run {
                setDataSource(src.absolutePath)
                (extractMetadata(android.media.MediaMetadataRetriever.METADATA_KEY_DURATION)?.toDoubleOrNull() ?: 60000.0).also { release() }
            } }.getOrDefault(60000.0) / 1000.0
        }.coerceIn(1.0, 60.0) else seconds
        val extra = mutableMapOf<String, Any?>("upscale" to Prefs.vidUpscale, "upscaler" to Prefs.vidUpscaler, "transition" to Prefs.vidTransition,
            "fade" to Prefs.vidFade, "format" to Prefs.vidFormat, "title" to title, "narration" to narration)
        if (src != null) extra += mapOf("strength" to (strength ?: 0.87).coerceIn(0.3, 0.95), "src_audio" to if (keepAudio) "keep" else "new",
            "transition" to "cut")
        val job = withContext(Dispatchers.IO) {
            VideoApi.create(http, t.url, t.key, t.model, prompt, if (src != null && seconds <= 0) 0.0 else seconds, w, h, img, parts, extra, end, src)
        }
        val list = pending().apply { put(JSONObject().put("id", job.id).put("url", t.url).put("key", t.key).put("secs", secs)) }
        Prefs.vidPending = list.toString(); Prefs.save()
        follow(ctx.applicationContext, job.id, t.url, t.key, secs)
        return job.id
    }

    private fun pending(): JSONArray = runCatching { JSONArray(Prefs.vidPending) }.getOrDefault(JSONArray())

    private fun dropPending(id: String) {
        val old = pending()
        val keep = JSONArray()
        for (i in 0 until old.length()) old.optJSONObject(i)?.takeIf { it.optString("id") != id }?.let { keep.put(it) }
        Prefs.vidPending = keep.toString(); Prefs.save()
    }

    /** All'avvio dell'app: riprende i video che erano in preparazione. */
    fun resume(ctx: Context) {
        val list = pending()
        for (i in 0 until list.length()) {
            val j = list.optJSONObject(i) ?: continue
            follow(ctx.applicationContext, j.optString("id"), j.optString("url"), j.optString("key"), j.optDouble("secs", 5.0))
        }
    }

    private fun follow(app: Context, id: String, url: String, key: String, secs: Double) {
        if (id.isBlank() || id in running) return
        running[id] = tr("{} s · in coda", fmt(secs))
        channels(app)
        Core.scope.launch(Dispatchers.IO) {
            var keep = false
            try {
                var errors = 0
                while (true) {
                    val j = try { VideoApi.status(http, url, key, id).also { errors = 0 } }
                        catch (e: VideoApi.HttpError) {
                            if (e.code == 404) error(tr("Il server non ha più questo video"))
                            errors++; if (errors > 120) throw e; null       // es. chiave cambiata: dopo ~30 minuti smetto
                        }
                        catch (e: CancellationException) { throw e }
                        catch (e: Exception) { errors++; if (errors > 120) throw e; null }       // rete che va e viene: riprovo
                    if (j != null) {
                        if (j.status == "completed") break
                        if (j.status in listOf("failed", "cancelled", "expired")) error(j.error.ifBlank { j.status })
                        val txt = tr("{} s · {}% · {}", fmt(secs), j.progress, j.step)
                        withContext(Dispatchers.Main) { running[id] = txt }
                        progress(app, id, j.progress, txt)
                    }
                    delay(if (j == null) 15_000 else 5_000)
                }
                val f = File(app.filesDir, "videos/nexus-${System.currentTimeMillis()}.mp4").apply { parentFile?.mkdirs() }
                VideoApi.download(http, url, key, id, f)
                toGallery(app, f)
                withContext(Dispatchers.Main) { Core.addVideo(f.absolutePath, tr("Video pronto ({} s)", fmt(secs))) }
                done(app, id, tr("Video pronto ({} s)", fmt(secs)), f)
            } catch (e: CancellationException) {
                keep = true; throw e                      // l'app si chiude: il lavoro resta da riprendere
            } catch (e: Exception) {
                withContext(Dispatchers.Main) { Core.addVideo(null, tr("Il video non è riuscito: {}", e.message)) }
                done(app, id, tr("Il video non è riuscito: {}", e.message), null)
            } finally {
                if (!keep) dropPending(id)
                withContext(Dispatchers.Main + kotlinx.coroutines.NonCancellable) { running.remove(id) }
            }
        }
    }

    /** Copia nella Galleria (Movies/NEXUS). */
    private fun toGallery(ctx: Context, f: File) {
        runCatching {
            val values = ContentValues().apply {
                put(MediaStore.Video.Media.DISPLAY_NAME, f.name); put(MediaStore.Video.Media.MIME_TYPE, "video/mp4")
                put(MediaStore.Video.Media.RELATIVE_PATH, Environment.DIRECTORY_MOVIES + "/NEXUS")
            }
            ctx.contentResolver.insert(MediaStore.Video.Media.EXTERNAL_CONTENT_URI, values)?.let { uri ->
                ctx.contentResolver.openOutputStream(uri)?.use { out -> f.inputStream().use { it.copyTo(out) } }
            }
        }
    }

    /** Apre il video con il lettore del telefono. */
    fun open(ctx: Context, path: String) {
        val uri = FileProvider.getUriForFile(ctx, ctx.packageName + ".files", File(path))
        ctx.startActivity(Intent(Intent.ACTION_VIEW).setDataAndType(uri, "video/mp4")
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK))
    }

    private fun channels(ctx: Context) {
        val nm = ctx.getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(NotificationChannel(CHANNEL, tr("Video in preparazione"), NotificationManager.IMPORTANCE_LOW))
        nm.createNotificationChannel(NotificationChannel(CHANNEL_DONE, tr("Video pronti"), NotificationManager.IMPORTANCE_DEFAULT))
    }

    private fun progress(ctx: Context, id: String, pct: Int, text: String) = runCatching {
        ctx.getSystemService(NotificationManager::class.java).notify(id.hashCode(),
            Notification.Builder(ctx, CHANNEL).setSmallIcon(android.R.drawable.ic_media_play).setContentTitle(tr("Creo il video"))
                .setContentText(text).setProgress(100, pct, pct == 0).setOngoing(true).setOnlyAlertOnce(true).build())
    }

    private fun done(ctx: Context, id: String, text: String, f: File?) = runCatching {
        val nm = ctx.getSystemService(NotificationManager::class.java)
        nm.cancel(id.hashCode())
        val b = Notification.Builder(ctx, CHANNEL_DONE).setSmallIcon(android.R.drawable.ic_media_play).setContentTitle("NEXUS")
            .setContentText(text).setAutoCancel(true)
        if (f != null) {
            val uri = FileProvider.getUriForFile(ctx, ctx.packageName + ".files", f)
            val open = Intent(Intent.ACTION_VIEW).setDataAndType(uri, "video/mp4").addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            b.setContentIntent(PendingIntent.getActivity(ctx, id.hashCode(), open, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE))
        }
        nm.notify(id.hashCode() + 1, b.build())
    }

    /** "Trova modelli": quelli del servizio che sembrano fare video. */
    suspend fun models(url: String, key: String): List<String> = withContext(Dispatchers.IO) { VideoApi.models(http, url, key) }
}
