package dev.nexus.llama

import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.asRequestBody
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

/**
 * Video da un servizio con l'API "videos" in stile OpenAI (stesse regole del PC, videoapi.py):
 *  - Server NEXUS (il PC con LTX-2.5 dietro la API key): video lunghi in catena, audio, titolo, dissolvenze,
 *    voce narrante, upscaler AI e formato WhatsApp (campi in più)
 *  - OpenAI (Sora): solo i campi standard (4, 8 o 12 secondi, 1280x720 o 720x1280)
 * Si crea il lavoro (POST /videos), si chiede lo stato (GET /videos/{id}) e alla fine si scarica (/content).
 */
object VideoApi {
    data class Service(val key: String, val label: String, val url: String, val model: String)

    val SERVICES = listOf(
        Service("nexus", "Server NEXUS (LTX)", "http://100.x.y.z:11436/v1", "ltx-2.5-uncensored"),
        Service("openai", "OpenAI (Sora)", "https://api.openai.com/v1", "sora-2"),
        Service("custom", "Altro server", "", ""),
    )
    private val VIDEO_WORDS = Regex("(?i)ltx|sora|veo|wan2|wan-|kling|video|hunyuan|mochi|seedance|hailuo|cogvideo")
    private val EXTRA = listOf("seed", "transition", "fade", "title", "speed", "audio", "narration", "voice", "subtitles",
        "upscale", "upscaler", "format", "strength", "src_audio")

    data class Job(val id: String, val status: String, val progress: Int, val step: String, val seconds: String,
                   val size: String, val error: String)

    class HttpError(val code: Int, val text: String) : Exception("HTTP $code: $text")

    fun isOpenAi(url: String) = "api.openai.com" in url
    fun defaultModel(url: String) = if (isOpenAi(url)) "sora-2" else "ltx-2.5-uncensored"

    private fun base(url0: String): String {
        val url = url0.trim().trimEnd('/')
        if (url.isBlank()) error("manca l'indirizzo del servizio video: sceglilo in Configura → Video")
        return if (Regex("https?://[^/]+/.+").containsMatchIn(url)) url else "$url/v1"
    }

    private fun call(http: OkHttpClient, req: Request.Builder, key: String): String {
        if (key.isNotBlank()) req.header("Authorization", "Bearer $key")
        http.newCall(req.header("User-Agent", "nexus-assistant").build()).execute().use { r ->
            val t = r.body?.string().orEmpty()
            if (!r.isSuccessful) throw HttpError(r.code, runCatching { JSONObject(t).getJSONObject("error").getString("message") }.getOrDefault(t).take(300))
            return t
        }
    }

    private fun job(j: JSONObject) = Job(j.optString("id"), j.optString("status"), j.optInt("progress"), j.optString("step"),
        j.optString("seconds"), j.optString("size"), j.optJSONObject("error")?.optString("message").orEmpty())

    /** Avvia il video. image = byte di un'immagine di partenza (primo fotogramma); extra = opzioni del server NEXUS;
     *  endImage = byte dell'ultimo fotogramma (lo capisce il server NEXUS con LTX, Sora no). */
    fun create(http: OkHttpClient, url: String, key: String, model0: String, prompt: String, seconds: Double, w: Int, h: Int,
               image: ByteArray? = null, parts: List<String> = emptyList(), extra: Map<String, Any?> = emptyMap(),
               endImage: ByteArray? = null, sourceVideo: File? = null): Job {
        val model = model0.trim().ifBlank { defaultModel(url) }
        val b = MultipartBody.Builder().setType(MultipartBody.FORM).addFormDataPart("model", model).addFormDataPart("prompt", prompt)
        if (isOpenAi(url)) {
            b.addFormDataPart("seconds", listOf(4, 8, 12).minBy { kotlin.math.abs(it - seconds) }.toString())
                .addFormDataPart("size", if (h > w) "720x1280" else "1280x720")
        } else {
            // video da ridisegnare senza durata (seconds = 0): il server usa tutto il video (max 60 s)
            if (seconds > 0) b.addFormDataPart("seconds", if (seconds % 1.0 == 0.0) seconds.toInt().toString() else seconds.toString())
            b.addFormDataPart("size", "${w}x$h")
            parts.filter { it.isNotBlank() }.forEach { b.addFormDataPart("parts", it) }
            EXTRA.forEach { k ->
                when (val v = extra[k]) {
                    null, false, "" -> {}
                    true -> b.addFormDataPart(k, "true")
                    else -> b.addFormDataPart(k, v.toString())
                }
            }
        }
        if (image != null) {
            val jpg = image.size > 3 && image[0] == 0xFF.toByte() && image[1] == 0xD8.toByte()
            b.addFormDataPart("input_reference", if (jpg) "start.jpg" else "start.png",
                image.toRequestBody((if (jpg) "image/jpeg" else "image/png").toMediaType()))
        }
        if (endImage != null && !isOpenAi(url)) {
            val jpg = endImage.size > 3 && endImage[0] == 0xFF.toByte() && endImage[1] == 0xD8.toByte()
            b.addFormDataPart("end_reference", if (jpg) "end.jpg" else "end.png",
                endImage.toRequestBody((if (jpg) "image/jpeg" else "image/png").toMediaType()))
        }
        if (sourceVideo != null && !isOpenAi(url))     // video-to-video: LTX ridisegna questo video seguendone il movimento
            b.addFormDataPart("video_reference", "source.mp4", sourceVideo.asRequestBody("video/mp4".toMediaType()))
        return job(JSONObject(call(http, Request.Builder().url(base(url) + "/videos").post(b.build()), key)))
    }

    fun status(http: OkHttpClient, url: String, key: String, id: String): Job =
        job(JSONObject(call(http, Request.Builder().url("${base(url)}/videos/$id"), key)))

    fun cancel(http: OkHttpClient, url: String, key: String, id: String) {
        runCatching { call(http, Request.Builder().url("${base(url)}/videos/$id").delete(), key) }
    }

    /** Scarica il video finito nel file dest. */
    fun download(http: OkHttpClient, url: String, key: String, id: String, dest: File): File {
        val req = Request.Builder().url("${base(url)}/videos/$id/content").header("User-Agent", "nexus-assistant")
        if (key.isNotBlank()) req.header("Authorization", "Bearer $key")
        http.newCall(req.build()).execute().use { r ->
            if (!r.isSuccessful) throw HttpError(r.code, r.body?.string().orEmpty().take(300))
            val tmp = File(dest.path + ".part")
            tmp.outputStream().use { out -> r.body!!.byteStream().copyTo(out) }
            if (!tmp.renameTo(dest)) error("non riesco a salvare il video")
        }
        return dest
    }

    /** Modelli del servizio che sembrano fare video. */
    fun models(http: OkHttpClient, url: String, key: String): List<String> {
        val a = JSONObject(call(http, Request.Builder().url(base(url) + "/models"), key)).optJSONArray("data") ?: JSONArray()
        return (0 until a.length()).map { a.getJSONObject(it).optString("id") }.filter { VIDEO_WORDS.containsMatchIn(it) }.distinct().sorted()
    }
}
