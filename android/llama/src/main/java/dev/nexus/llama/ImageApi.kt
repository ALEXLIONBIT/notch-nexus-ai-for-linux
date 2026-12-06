package dev.nexus.llama

import android.util.Base64
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject

/**
 * Immagini da un servizio (sta qui perché lo usano sia il telefono sia l'orologio). Stesse regole del PC (imageapi.py):
 *  - Google (generativelanguage.googleapis.com): API di Gemini, generateContent con risposta IMAGE
 *  - OpenRouter: chat/completions con modalities ["image", "text"]
 *  - tutti gli altri (OpenAI, xAI, Together, NEXUS sul PC, LocalAI…): /v1/images/generations
 */
object ImageApi {
    /** Servizio pronto: chiave, nome, indirizzo, modello consigliato. */
    data class Service(val key: String, val label: String, val url: String, val model: String)

    val SERVICES = listOf(
        Service("nexus", "NEXUS sul PC (Z-Image)", "http://100.x.y.z:11434", "z-image-turbo"),
        Service("openai", "OpenAI", "https://api.openai.com/v1", "gpt-image-1"),
        Service("gemini", "Google (Nano Banana)", "https://generativelanguage.googleapis.com/v1beta", "gemini-2.5-flash-image"),
        Service("openrouter", "OpenRouter", "https://openrouter.ai/api/v1", "google/gemini-2.5-flash-image"),
        Service("xai", "xAI (Grok)", "https://api.x.ai/v1", "grok-imagine-image-2.0"),
        Service("together", "Together (FLUX)", "https://api.together.xyz/v1", "black-forest-labs/FLUX.1-schnell"),
        Service("custom", "Altro server", "", ""),
    )
    private val NO_IMAGES = mapOf("api.anthropic.com" to "Claude", "api.groq.com" to "Groq")
    private val IMAGE_WORDS = Regex("(?i)image|imagen|dall-?e|flux|stable|sdxl|diffusion|z-image|kolors|recraft|ideogram|seedream|qwen-image")
    private val JSON = "application/json".toMediaType()

    fun defaultModel(url: String): String {
        val u = url.lowercase()
        return SERVICES.firstOrNull { it.key != "nexus" && it.url.isNotBlank() && it.url.split('/')[2] in u }?.model ?: "z-image-turbo"
    }

    /** Messaggio se il servizio non sa fare immagini, altrimenti null. */
    fun unsupported(url: String): String? =
        NO_IMAGES.entries.firstOrNull { it.key in url }?.let { "${it.value} non crea immagini: scegli un altro provider per le immagini" }

    private fun hasPath(url: String) = Regex("https?://[^/]+/.+").containsMatchIn(url)

    class HttpError(val code: Int, val text: String) : Exception("HTTP $code: $text")

    private fun post(http: OkHttpClient, url: String, body: JSONObject, headers: Map<String, String>): JSONObject {
        val req = Request.Builder().url(url).post(body.toString().toRequestBody(JSON))
        headers.forEach { (k, v) -> req.header(k, v) }
        http.newCall(req.build()).execute().use { r ->
            val t = r.body?.string().orEmpty()
            if (!r.isSuccessful) throw HttpError(r.code, t.take(300))
            return JSONObject(t)
        }
    }

    private fun fromUrl(http: OkHttpClient, u: String): ByteArray =
        if (u.startsWith("data:")) Base64.decode(u.substringAfter(','), Base64.DEFAULT)
        else http.newCall(Request.Builder().url(u).build()).execute().use { it.body!!.bytes() }

    private fun size(model: String, w: Int, h: Int): String {
        val m = model.lowercase()
        if (w == h) return "1024x1024"
        val tall = h > w
        return when {
            m.startsWith("gpt-image") -> if (tall) "1024x1536" else "1536x1024"
            m.startsWith("dall-e-3") -> if (tall) "1024x1792" else "1792x1024"
            else -> "${w}x$h"
        }
    }

    /** I byte dell'immagine (PNG, JPEG o WebP). */
    fun generate(http: OkHttpClient, url0: String, key: String, model0: String, prompt: String, w: Int = 1024, h: Int = 1024,
                 upscale: String? = null): ByteArray {
        val url = url0.trim().trimEnd('/')
        if (url.isBlank()) error("manca l'indirizzo del servizio immagini")
        unsupported(url)?.let { error(it) }
        val model = model0.trim().ifBlank { defaultModel(url) }
        val auth = if (key.isNotBlank()) mapOf("Authorization" to "Bearer $key") else emptyMap()

        if ("generativelanguage.googleapis.com" in url) {
            var base = url.removeSuffix("/openai")
            if (!Regex("/v1(beta)?$").containsMatchIn(base)) base += "/v1beta"
            val aspect = if (w == h) "1:1" else if (h > w) "3:4" else "4:3"
            val r = post(http, "$base/models/${model.removePrefix("models/")}:generateContent", JSONObject()
                .put("contents", JSONArray().put(JSONObject().put("parts", JSONArray().put(JSONObject().put("text", prompt)))))
                .put("generationConfig", JSONObject().put("responseModalities", JSONArray().put("IMAGE").put("TEXT"))
                    .put("imageConfig", JSONObject().put("aspectRatio", aspect))),
                if (key.isNotBlank()) mapOf("x-goog-api-key" to key) else emptyMap())
            val cands = r.optJSONArray("candidates") ?: JSONArray()
            for (i in 0 until cands.length()) {
                val parts = cands.getJSONObject(i).optJSONObject("content")?.optJSONArray("parts") ?: continue
                for (k in 0 until parts.length()) {
                    val d = parts.getJSONObject(k).let { it.optJSONObject("inlineData") ?: it.optJSONObject("inline_data") } ?: continue
                    if (d.optString("data").isNotBlank()) return Base64.decode(d.getString("data"), Base64.DEFAULT)
                }
            }
            error("Gemini non ha mandato un'immagine: ${r.toString().take(200)}")
        }

        if ("openrouter.ai" in url) {
            val r = post(http, "$url/chat/completions", JSONObject().put("model", model).put("modalities", JSONArray().put("image").put("text"))
                .put("messages", JSONArray().put(JSONObject().put("role", "user").put("content", prompt))), auth)
            val msg = r.optJSONArray("choices")?.optJSONObject(0)?.optJSONObject("message") ?: JSONObject()
            val imgs = msg.optJSONArray("images") ?: JSONArray()
            for (i in 0 until imgs.length()) {
                val u = imgs.getJSONObject(i).optJSONObject("image_url")?.optString("url").orEmpty()
                if (u.isNotBlank()) return fromUrl(http, u)
            }
            error("OpenRouter non ha mandato un'immagine (il modello sa farle?): ${msg.optString("content").take(150)}")
        }

        val path = url + if (hasPath(url)) "/images/generations" else "/v1/images/generations"
        val body = JSONObject().put("model", model).put("prompt", prompt).put("n", 1).put("size", size(model, w, h))
        if (!model.lowercase().startsWith("gpt-image")) body.put("response_format", "b64_json")
        // upscaler AI: lo fa un server NEXUS (il PC con la API key); gli altri non lo conoscono
        if (!upscale.isNullOrBlank() && upscale != "none" && "api.openai.com" !in url) body.put("upscale", upscale)
        val r = try { post(http, path, body, auth) } catch (e: HttpError) {
            if (e.code != 400 && e.code != 422) throw e
            body.remove("size"); body.remove("response_format"); body.remove("upscale")   // alcuni servizi non li accettano: riprovo senza
            post(http, path, body, auth)
        }
        val d = r.optJSONArray("data")?.optJSONObject(0) ?: JSONObject()
        if (d.optString("b64_json").isNotBlank()) return Base64.decode(d.getString("b64_json"), Base64.DEFAULT)
        if (d.optString("url").isNotBlank()) return fromUrl(http, d.getString("url"))
        error("il servizio non ha mandato un'immagine: ${r.toString().take(200)}")
    }

    /** Modifica una foto (byte) con un prompt e ritorna i byte della nuova (stesse regole del PC, imageapi.edit):
     *  Gemini e OpenRouter ricevono la foto nella domanda, gli altri /v1/images/edits (OpenAI, xAI, il PC con Z-Image…). */
    fun edit(http: OkHttpClient, url0: String, key: String, model0: String, prompt: String, image: ByteArray,
             strength: Double? = null): ByteArray {
        val url = url0.trim().trimEnd('/')
        if (url.isBlank()) error("manca l'indirizzo del servizio immagini")
        unsupported(url)?.let { error(it) }
        val model = model0.trim().ifBlank { defaultModel(url) }
        val auth = if (key.isNotBlank()) mapOf("Authorization" to "Bearer $key") else emptyMap()
        val type = mime(image)
        val b64 = Base64.encodeToString(image, Base64.NO_WRAP)
        if ("generativelanguage.googleapis.com" in url) {
            var base = url.removeSuffix("/openai")
            if (!Regex("/v1(beta)?$").containsMatchIn(base)) base += "/v1beta"
            val r = post(http, "$base/models/${model.removePrefix("models/")}:generateContent", JSONObject()
                .put("contents", JSONArray().put(JSONObject().put("parts", JSONArray()
                    .put(JSONObject().put("inline_data", JSONObject().put("mime_type", type).put("data", b64)))
                    .put(JSONObject().put("text", prompt)))))
                .put("generationConfig", JSONObject().put("responseModalities", JSONArray().put("IMAGE").put("TEXT"))),
                if (key.isNotBlank()) mapOf("x-goog-api-key" to key) else emptyMap())
            val cands = r.optJSONArray("candidates") ?: JSONArray()
            for (i in 0 until cands.length()) {
                val parts = cands.getJSONObject(i).optJSONObject("content")?.optJSONArray("parts") ?: continue
                for (k in 0 until parts.length()) {
                    val d = parts.getJSONObject(k).let { it.optJSONObject("inlineData") ?: it.optJSONObject("inline_data") } ?: continue
                    if (d.optString("data").isNotBlank()) return Base64.decode(d.getString("data"), Base64.DEFAULT)
                }
            }
            error("Gemini non ha mandato un'immagine: ${r.toString().take(200)}")
        }
        if ("openrouter.ai" in url) {
            val content = JSONArray().put(JSONObject().put("type", "image_url").put("image_url", JSONObject().put("url", "data:$type;base64,$b64")))
                .put(JSONObject().put("type", "text").put("text", prompt))
            val r = post(http, "$url/chat/completions", JSONObject().put("model", model).put("modalities", JSONArray().put("image").put("text"))
                .put("messages", JSONArray().put(JSONObject().put("role", "user").put("content", content))), auth)
            val msg = r.optJSONArray("choices")?.optJSONObject(0)?.optJSONObject("message") ?: JSONObject()
            val imgs = msg.optJSONArray("images") ?: JSONArray()
            for (i in 0 until imgs.length()) {
                val u = imgs.getJSONObject(i).optJSONObject("image_url")?.optString("url").orEmpty()
                if (u.isNotBlank()) return fromUrl(http, u)
            }
            error("OpenRouter non ha mandato un'immagine (il modello sa modificarle?): ${msg.optString("content").take(150)}")
        }
        val ext = when (type) { "image/jpeg" -> "jpg"; "image/webp" -> "webp"; else -> "png" }
        val form = okhttp3.MultipartBody.Builder().setType(okhttp3.MultipartBody.FORM)
            .addFormDataPart("model", model).addFormDataPart("prompt", prompt).addFormDataPart("n", "1")
            .addFormDataPart("image", "foto.$ext", image.toRequestBody(type.toMediaType()))
        if (!model.lowercase().startsWith("gpt-image")) form.addFormDataPart("response_format", "b64_json")
        if (strength != null && "api.openai.com" !in url) form.addFormDataPart("strength", strength.toString())
        val req = Request.Builder().url(url + if (hasPath(url)) "/images/edits" else "/v1/images/edits").post(form.build())
        auth.forEach { (k, v) -> req.header(k, v) }
        val r = http.newCall(req.build()).execute().use { resp ->
            val t = resp.body?.string().orEmpty()
            if (!resp.isSuccessful) throw HttpError(resp.code, t.take(300))
            JSONObject(t)
        }
        val d = r.optJSONArray("data")?.optJSONObject(0) ?: JSONObject()
        if (d.optString("b64_json").isNotBlank()) return Base64.decode(d.getString("b64_json"), Base64.DEFAULT)
        if (d.optString("url").isNotBlank()) return fromUrl(http, d.getString("url"))
        error("il servizio non ha mandato un'immagine: ${r.toString().take(200)}")
    }

    /** Modelli del servizio che sembrano fare immagini. */
    fun models(http: OkHttpClient, url0: String, key: String): List<String> {
        val url = url0.trim().trimEnd('/')
        unsupported(url)?.let { error(it) }
        val names = if ("generativelanguage.googleapis.com" in url) {
            val req = Request.Builder().url(url.removeSuffix("/openai") + "/models?pageSize=200").header("x-goog-api-key", key).build()
            http.newCall(req).execute().use { r ->
                if (!r.isSuccessful) error("HTTP ${r.code}")
                val a = JSONObject(r.body!!.string()).optJSONArray("models") ?: JSONArray()
                (0 until a.length()).map { a.getJSONObject(it).optString("name").removePrefix("models/") }
            }
        } else {
            val req = Request.Builder().url(url + if (hasPath(url)) "/models" else "/v1/models")
            if (key.isNotBlank()) req.header("Authorization", "Bearer $key")
            http.newCall(req.build()).execute().use { r ->
                if (!r.isSuccessful) error("HTTP ${r.code}")
                val a = JSONObject(r.body!!.string()).optJSONArray("data") ?: JSONArray()
                (0 until a.length()).map { a.getJSONObject(it).optString("id") }
            }
        }
        return names.filter { IMAGE_WORDS.containsMatchIn(it) }.distinct().sorted()
    }

    fun mime(b: ByteArray) = when {
        b.size > 3 && b[0] == 0xFF.toByte() && b[1] == 0xD8.toByte() -> "image/jpeg"
        b.size > 12 && String(b, 8, 4, Charsets.ISO_8859_1) == "WEBP" -> "image/webp"
        else -> "image/png"
    }
}
