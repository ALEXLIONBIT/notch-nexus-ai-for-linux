package dev.nexus.assistant.core

import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.ImageDecoder
import android.media.MediaMetadataRetriever
import android.net.Uri
import android.os.Environment
import android.provider.MediaStore
import android.provider.OpenableColumns
import android.util.Base64
import android.webkit.MimeTypeMap
import androidx.compose.runtime.mutableStateListOf
import androidx.core.content.FileProvider
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.asRequestBody
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.File
import java.util.concurrent.TimeUnit

/**
 * Foto, video e canzoni nella chat del telefono, e i montaggi e le modifiche fatti da un tuo PC (media.py, /nexus/media…).
 *  - Allegati: scelti con il + della barra, copiati in filesDir/media/attesa; quando mandi la domanda diventano a1, a2…
 *    nella cartella della chat (filesDir/media/<chat>) e il cervello li trova elencati nel messaggio.
 *  - Risultati: r1, r2… nella stessa cartella (e nella Galleria), così si possono modificare ancora ("ora in bianco e nero").
 *  - Il lavoro lo fa un tuo PC (NEXUS o il proxy della API key): il telefono carica i file, chiede, aspetta e scarica.
 */
object Media {
    private val http = OkHttpClient.Builder().proxySelector(Ts.selector).connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(120, TimeUnit.SECONDS).writeTimeout(15, TimeUnit.MINUTES).build()
    private val quick = OkHttpClient.Builder().proxySelector(Ts.selector).connectTimeout(5, TimeUnit.SECONDS)
        .readTimeout(10, TimeUnit.SECONDS).build()
    private val JSON_T = "application/json".toMediaType()

    /** Un file della chat: id (a1, r2…), percorso, tipo (video, image, audio), nome originale, descrizione breve. */
    data class Item(val id: String, val path: String, val kind: String, val name: String, val info: String)

    /** Allegati scelti e non ancora mandati (si vedono sopra la barra). */
    val pending = mutableStateListOf<Item>()

    private val VIDEO = setOf("mp4", "mov", "mkv", "webm", "3gp", "m4v", "avi")
    private val AUDIO = setOf("mp3", "m4a", "aac", "wav", "flac", "ogg", "opus", "amr")
    private val IMAGE = setOf("jpg", "jpeg", "png", "webp", "gif", "bmp", "heic", "heif")

    fun kindOf(name: String): String = when (name.substringAfterLast('.', "").lowercase()) {
        in VIDEO -> "video"; in AUDIO -> "audio"; in IMAGE -> "image"; else -> "file"
    }

    private fun root(ctx: Context) = File(ctx.filesDir, "media")
    private fun chatDir(ctx: Context, chat: String) = File(root(ctx), chat.ifBlank { "senza-chat" }).apply { mkdirs() }

    /** Cancellando una chat se ne vanno anche i suoi file. */
    fun forget(ctx: Context, chat: String) { if (chat.isNotBlank()) File(root(ctx), chat).deleteRecursively() }

    fun size(n: Long): String = when {
        n >= 1L shl 30 -> "%.1f GB".format(n / 1073741824.0)
        n >= 1L shl 20 -> "${n shr 20} MB"
        else -> "${maxOf(1, n shr 10)} KB"
    }

    private fun dur(ms: Long): String { val s = (ms + 500) / 1000; return "%d:%02d".format(s / 60, s % 60) }

    /** "video verticale 0:12 1080x1920, 24 MB" (per il cervello e per i chip degli allegati). */
    fun describe(f: File, kind: String = kindOf(f.name)): String = runCatching {
        when (kind) {
            "image" -> {
                val o = BitmapFactory.Options().apply { inJustDecodeBounds = true }
                BitmapFactory.decodeFile(f.path, o)
                if (f.extension.lowercase() == "gif") "GIF ${o.outWidth}x${o.outHeight}" else "foto ${o.outWidth}x${o.outHeight}"
            }
            "video", "audio" -> {
                val r = MediaMetadataRetriever()
                try {
                    r.setDataSource(f.path)
                    val ms = r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)?.toLongOrNull() ?: 0L
                    if (r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_HAS_VIDEO) != "yes") "audio ${dur(ms)}"
                    else {
                        var w = r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_WIDTH)?.toIntOrNull() ?: 0
                        var h = r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_HEIGHT)?.toIntOrNull() ?: 0
                        val rot = r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_ROTATION)?.toIntOrNull() ?: 0
                        if (rot == 90 || rot == 270) { val t = w; w = h; h = t }
                        val shape = if (h > w) "verticale" else if (w > h) "orizzontale" else "quadrato"
                        "video $shape ${dur(ms)} ${w}x$h" +
                            (if (r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_HAS_AUDIO) != "yes") " senza audio" else "")
                    }
                } finally { r.release() }
            }
            else -> "file"
        }
    }.getOrDefault(kind) + ", " + size(f.length())

    /** HEIC/HEIF (le foto degli iPhone e di molti Android) → JPEG, che tutti i programmi capiscono. */
    private fun toJpeg(f: File): File {
        val bmp = ImageDecoder.decodeBitmap(ImageDecoder.createSource(f)) { d, _, _ -> d.allocator = ImageDecoder.ALLOCATOR_SOFTWARE }
        val out = File(f.parentFile, f.nameWithoutExtension + ".jpg")
        out.outputStream().use { bmp.compress(Bitmap.CompressFormat.JPEG, 92, it) }
        f.delete()
        return out
    }

    /** Copia i file scelti (foto, video, canzoni) tra gli allegati. Ritorna un errore da mostrare o null. */
    suspend fun add(ctx: Context, uris: List<Uri>): String? = withContext(Dispatchers.IO) {
        val dir = File(root(ctx), "attesa").apply { mkdirs() }
        // niente in attesa: i file rimasti lì (app chiusa prima di mandarli) non servono più
        val keep = withContext(Dispatchers.Main) { pending.map { it.path }.toSet() }
        dir.listFiles()?.filter { it.absolutePath !in keep }?.forEach { it.delete() }
        var err: String? = null
        for (u in uris.take(12)) {
            try {
                val cr = ctx.contentResolver
                var name = cr.query(u, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)
                    ?.use { c -> if (c.moveToFirst()) c.getString(0) else null } ?: "file"
                val mime = cr.getType(u).orEmpty()
                if (!name.contains('.')) name += "." + (MimeTypeMap.getSingleton().getExtensionFromMimeType(mime) ?: "bin")
                name = name.replace(Regex("[^\\w.\\- ]"), "_").takeLast(60)
                var f = File(dir, "${System.nanoTime()}_$name")
                (cr.openInputStream(u) ?: error(tr("file non leggibile"))).use { inp -> f.outputStream().use { inp.copyTo(it) } }
                val ext = f.extension.lowercase()
                if (ext == "heic" || ext == "heif") { f = toJpeg(f); name = name.substringBeforeLast('.') + ".jpg" }
                val kind = when {
                    mime.startsWith("video") -> "video"; mime.startsWith("audio") -> "audio"
                    mime.startsWith("image") -> "image"; else -> kindOf(f.name)
                }
                // il selettore foto di Android dà come nome solo un numero (1000000024.mp4): meglio "video1.mp4", "foto2.jpg"
                if (name.substringBeforeLast('.').all { it.isDigit() }) {
                    val word = when (kind) { "video" -> "video"; "image" -> "foto"; "audio" -> "audio"; else -> "file" }
                    val n = withContext(Dispatchers.Main) { pending.count { it.kind == kind } } + 1
                    name = "$word$n." + name.substringAfterLast('.')
                    f = File(dir, "${System.nanoTime()}_$name").also { f.renameTo(it) }
                }
                val item = Item("", f.absolutePath, kind, name, describe(f, kind))
                withContext(Dispatchers.Main) { pending.add(item) }
            } catch (e: CancellationException) { throw e } catch (e: Exception) {
                err = tr("Non riesco ad allegare un file: {}", e.message)
            }
        }
        err
    }

    fun drop(item: Item) { pending.remove(item); File(item.path).delete() }

    private fun next(dir: File, p: String): String {
        val n = dir.listFiles()?.mapNotNull { Regex("^$p(\\d+)_").find(it.name)?.groupValues?.get(1)?.toIntOrNull() }?.maxOrNull() ?: 0
        return "$p${n + 1}"
    }

    fun idOf(f: File) = f.name.substringBefore('_')

    /** Mandando la domanda: gli allegati in attesa diventano a1, a2… della chat. */
    fun take(ctx: Context, chat: String): List<Item> {
        if (pending.isEmpty()) return emptyList()
        val dir = chatDir(ctx, chat)
        val out = pending.toList().mapNotNull { it ->
            val src = File(it.path)
            if (!src.isFile) return@mapNotNull null
            val id = next(dir, "a")
            val base = it.name.substringBeforeLast('.').replace(Regex("[^\\w\\-]"), "_").take(40)
            val dst = File(dir, "${id}_$base.${src.extension}")
            if (!src.renameTo(dst)) { src.copyTo(dst, true); src.delete() }
            it.copy(id = id, path = dst.absolutePath)
        }
        pending.clear()
        return out
    }

    /** Il file per un riferimento del cervello: a1 / r2 (della chat), un percorso o il nome originale. */
    fun resolve(ctx: Context, ref: String): File? {
        val r = ref.trim().trim('"', '\'').removePrefix("file://")
        if (r.isBlank()) return null
        if (r.startsWith("/")) return File(r).takeIf { it.isFile }
        val files = chatDir(ctx, Core.chatId).listFiles()?.filter { it.isFile && !it.name.endsWith(".part") } ?: return null
        val low = r.lowercase()
        return files.firstOrNull { it.name.startsWith(low + "_") }
            ?: files.firstOrNull { it.name.substringAfter('_').equals(r, true) || it.name.substringAfter('_').substringBeforeLast('.').equals(r, true) }
            ?: files.firstOrNull { it.name.contains(r, true) }
    }

    /** Dove salvare un risultato nuovo (r1, r2…). */
    fun resultFile(ctx: Context, name: String): File { val dir = chatDir(ctx, Core.chatId); return File(dir, "${next(dir, "r")}_$name") }

    /** Salva i byte di un risultato (es. una foto modificata con l'AI) nella chat e nella Galleria. */
    fun saveResult(ctx: Context, data: ByteArray, name: String): File =
        resultFile(ctx, name).apply { writeBytes(data) }.also { toGallery(ctx, it) }

    fun mime(f: File): String = MimeTypeMap.getSingleton().getMimeTypeFromExtension(f.extension.lowercase())
        ?: when (kindOf(f.name)) { "video" -> "video/mp4"; "audio" -> "audio/mpeg"; else -> "image/jpeg" }

    /** Copia nella Galleria: video in Movies/NEXUS, foto e GIF in Pictures/NEXUS, audio in Music/NEXUS. */
    fun toGallery(ctx: Context, f: File) {
        runCatching {
            val type = mime(f)
            val (coll, dir) = when {
                type.startsWith("video") -> MediaStore.Video.Media.EXTERNAL_CONTENT_URI to Environment.DIRECTORY_MOVIES
                type.startsWith("audio") -> MediaStore.Audio.Media.EXTERNAL_CONTENT_URI to Environment.DIRECTORY_MUSIC
                else -> MediaStore.Images.Media.EXTERNAL_CONTENT_URI to Environment.DIRECTORY_PICTURES
            }
            val v = ContentValues().apply {
                put(MediaStore.MediaColumns.DISPLAY_NAME, "nexus-${System.currentTimeMillis()}.${f.extension}")
                put(MediaStore.MediaColumns.MIME_TYPE, type)
                put(MediaStore.MediaColumns.RELATIVE_PATH, "$dir/NEXUS")
            }
            ctx.contentResolver.insert(coll, v)?.let { uri ->
                ctx.contentResolver.openOutputStream(uri)?.use { out -> f.inputStream().use { it.copyTo(out) } }
            }
        }
    }

    /** Apre il file con l'app giusta del telefono (galleria, lettore video, musica). */
    fun open(ctx: Context, path: String) {
        val f = File(path)
        val uri = FileProvider.getUriForFile(ctx, ctx.packageName + ".files", f)
        ctx.startActivity(Intent(Intent.ACTION_VIEW).setDataAndType(uri, mime(f))
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK))
    }

    /** Una foto (o un fotogramma di un video) come JPEG piccolo: per farla vedere al cervello o mandarla a un servizio. */
    fun jpeg(f: File, side: Int = 1024, atMs: Long = 1000): ByteArray {
        val bmp: Bitmap = if (kindOf(f.name) == "video") {
            val r = MediaMetadataRetriever()
            try { r.setDataSource(f.path); r.getFrameAtTime(atMs * 1000, MediaMetadataRetriever.OPTION_CLOSEST_SYNC) } finally { r.release() }
                ?: error(tr("non riesco a leggere il video"))
        } else {
            val o = BitmapFactory.Options().apply { inJustDecodeBounds = true }
            BitmapFactory.decodeFile(f.path, o)
            var k = 1
            while (maxOf(o.outWidth, o.outHeight) / (k * 2) >= side) k *= 2
            BitmapFactory.decodeFile(f.path, BitmapFactory.Options().apply { inSampleSize = k }) ?: error(tr("foto non leggibile"))
        }
        val s = side.toFloat() / maxOf(bmp.width, bmp.height)
        val small = if (s < 1f) Bitmap.createScaledBitmap(bmp, (bmp.width * s).toInt(), (bmp.height * s).toInt(), true) else bmp
        return ByteArrayOutputStream().also { small.compress(Bitmap.CompressFormat.JPEG, 88, it) }.toByteArray()
    }

    fun b64(data: ByteArray): String = Base64.encodeToString(data, Base64.NO_WRAP)

    // ------------------------------------------------------------------ il PC che lavora
    data class Server(val url: String, val key: String, val name: String)
    @Volatile private var server: Server? = null

    private fun req(s: Server, path: String) = Request.Builder().url(s.url + path).header("User-Agent", "nexus-android")
        .apply { if (s.key.isNotBlank()) header("Authorization", "Bearer ${s.key}") }

    private fun works(s: Server): Boolean = runCatching {
        quick.newCall(req(s, "/nexus/media").build()).execute().use { r ->
            r.isSuccessful && JSONObject(r.body!!.string()).optBoolean("ffmpeg")
        }
    }.getOrDefault(false)

    /** Il PC che fa i montaggi: prima quello dei video (di solito ha la scheda video), poi gli altri tuoi PC. */
    suspend fun findServer(): Server = withContext(Dispatchers.IO) {
        server?.let { if (works(it)) return@withContext it }
        val list = mutableListOf<Server>()
        runCatching { Videos.target() }.getOrNull()?.takeIf { Home.isHome(it.url) }?.let { t -> list += Server(Home.base(t.url), t.key, t.who) }
        Home.candidates().forEach { list += Server(it.url, it.key, it.name) }
        for (s in list.distinctBy { it.url }) if (works(s)) { server = s; return@withContext s }
        error(tr("Non trovo un tuo PC per i montaggi: serve il PC acceso con NEXUS 0.16 o più (o il proxy della API key) raggiungibile con Tailscale"))
    }

    private fun call(r: Request): JSONObject = http.newCall(r).execute().use { res ->
        val t = res.body?.string().orEmpty()
        val o = runCatching { JSONObject(t) }.getOrNull()
        if (!res.isSuccessful || o == null || !o.optBoolean("ok", true)) error(o?.optString("error")?.ifBlank { null } ?: "HTTP ${res.code}")
        o
    }

    /** Manda i file al PC, chiede il lavoro (montage o edit), aspetta e scarica il risultato (r1, r2…). */
    suspend fun run(ctx: Context, kind: String, files: List<File>, music: File?, opts: JSONObject, onStep: (String) -> Unit): File =
        withContext(Dispatchers.IO) {
            val s = findServer()
            fun up(f: File): String {
                val shown = f.name.substringAfter('_')
                onStep(tr("Mando {} al PC ({})", shown, size(f.length())))
                val r = req(s, "/nexus/media/upload?name=" + java.net.URLEncoder.encode(shown, "UTF-8"))
                    .post(f.asRequestBody("application/octet-stream".toMediaType())).build()
                return call(r).getString("file")
            }
            val toks = files.map { up(it) }
            val mt = music?.let { up(it) }
            val body = JSONObject().put("kind", kind).put("files", JSONArray(toks)).put("opts", opts)
            if (mt != null) body.put("music", mt)
            var job = call(req(s, "/nexus/media").post(body.toString().toRequestBody(JSON_T)).build()).getJSONObject("job")
            val id = job.getString("id")
            var last = ""
            var errors = 0
            val end = System.currentTimeMillis() + 30 * 60_000
            while (true) {
                delay(1500)
                val j = try { call(req(s, "/nexus/media/$id").build()).getJSONObject("job").also { errors = 0 } }
                    catch (e: CancellationException) { throw e } catch (e: Exception) { if (++errors > 20) throw e; null }
                if (j != null) {
                    job = j
                    if (j.optString("status") == "done") break
                    if (j.optString("status") == "error") error(j.optString("error").ifBlank { tr("errore") })
                    val txt = "${j.optString("step")} (${j.optInt("progress")}%)"
                    if (txt != last) { onStep(txt); last = txt }
                }
                if (System.currentTimeMillis() > end) error(tr("il PC ci mette troppo"))
            }
            onStep(tr("Scarico il risultato"))
            val ext = job.optString("name").substringAfterLast('.', "mp4")
            val dest = resultFile(ctx, (if (kind == "montage") "montaggio." else "modifica.") + ext)
            http.newCall(req(s, "/nexus/media/$id/content").build()).execute().use { r ->
                if (!r.isSuccessful) error("HTTP ${r.code}")
                val tmp = File(dest.path + ".part")
                tmp.outputStream().use { out -> r.body!!.byteStream().copyTo(out) }
                if (!tmp.renameTo(dest)) error(tr("non riesco a salvare il risultato"))
            }
            runCatching { http.newCall(req(s, "/nexus/media/$id").delete().build()).execute().close() }
            toGallery(ctx, dest)
            dest
        }

    /** Tool del cervello make_montage ed edit_media: (testo per il cervello, file risultato o null). */
    suspend fun tool(ctx: Context, name: String, a: JSONObject, onStep: (String) -> Unit): Pair<String, File?> {
        fun list(k: String): List<String> = a.optJSONArray(k)?.let { arr -> (0 until arr.length()).map { arr.optString(it) } }
            ?: a.optString(k).takeIf { it.isNotBlank() }?.split(',')?.map { it.trim() } ?: emptyList()
        val refs = list("files").filter { it.isNotBlank() }
        if (refs.isEmpty()) return "Mancano i file: chiedi all'utente di allegare video o foto con il + accanto al campo di testo." to null
        val files = refs.map { r -> resolve(ctx, r) ?: return "Non trovo il file '$r': usa gli id degli allegati (a1, a2…) o dei risultati (r1…)." to null }
        val music = a.optString("music").takeIf { it.isNotBlank() }?.let { r -> resolve(ctx, r) ?: return "Non trovo la canzone '$r'." to null }
        val opts = JSONObject()
        a.keys().forEach { k -> if (k != "files" && k != "music") opts.put(k, a.get(k)) }
        val kind = if (name == "make_montage") "montage" else "edit"
        onStep(if (kind == "montage") tr("Preparo il montaggio") else tr("Modifico"))
        return try {
            val f = run(ctx, kind, files, music, opts, onStep)
            "Fatto: ${idOf(f)} (${describe(f)}), già nella chat e nella Galleria (cartella NEXUS). " +
                "Per altre modifiche usa edit_media con files [\"${idOf(f)}\"]." to f
        } catch (e: CancellationException) { throw e } catch (e: Exception) {
            "Non è riuscito: ${e.message}" to null
        }
    }
}
