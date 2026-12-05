package dev.nexus.assistant.core

import android.content.Context
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.google.android.gms.tasks.Task
import com.google.android.gms.tasks.Tasks
import com.google.android.gms.wearable.MessageEvent
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.util.concurrent.TimeUnit
import com.google.android.gms.wearable.PutDataMapRequest
import com.google.android.gms.wearable.Wearable
import com.google.android.gms.wearable.WearableListenerService
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.tasks.await
import org.json.JSONArray
import org.json.JSONObject

/** Manda all'orologio (NEXUS per Wear OS) cervelli, aspetto e voce, tramite il Data Layer di Wear OS. */
object WatchSync {
    const val PATH = "/nexus/config"
    const val REQUEST = "/nexus/request"
    const val IMAGE = "/nexus/image"          // l'orologio chiede un'immagine al telefono
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var pending: Job? = null
    var status by mutableStateOf("")

    fun configJson(): String {
        // i modelli sul telefono restano sul telefono: l'orologio ha i suoi
        val list = Prefs.providers.filter { it.kind != "device" }
        val a = JSONArray(); list.forEach { a.put(it.toJson()) }
        val active = Prefs.activeProvider.takeIf { id -> list.any { it.id == id } } ?: list.firstOrNull()?.id ?: ""
        return JSONObject().put("providers", a).put("activeProvider", active).put("userName", Prefs.userName).put("agentName", Prefs.agentName).put("personality", Prefs.personality)
            .put("theme", Prefs.theme).put("led", Prefs.led).put("accent", Prefs.accent).put("shellCustom", Prefs.shellCustom)
            .put("bgCustom", Prefs.bgCustom).put("eyeStyle", Prefs.eyeStyle).put("mouthStyle", Prefs.mouthStyle)
            .put("dotShape", Prefs.dotShape).put("glow", Prefs.glow.toDouble()).put("customEye", Prefs.customEye)
            .put("customMouth", Prefs.customMouth).put("palette", Prefs.palette.joinToString(",") { (it.toLong() and 0xFFFFFFFFL).toString() })
            .put("speechRate", Prefs.speechRate.toDouble()).put("speechPitch", Prefs.speechPitch.toDouble())
            .put("autoMode", Prefs.autoMode)
            .put("image", JSONObject().put("mode", Prefs.imgMode).put("brain", Prefs.imgBrain).put("service", Prefs.imgService)
                .put("url", Prefs.imageUrl).put("key", Images.customKey()).put("model", Prefs.imgModel)).toString()
    }

    /** Dopo ogni salvataggio delle impostazioni (raggruppa i salvataggi ravvicinati). */
    fun schedule(ctx: Context) {
        val app = ctx.applicationContext
        pending?.cancel()
        pending = scope.launch { delay(1500); send(app, quiet = true) }
    }

    suspend fun send(ctx: Context, quiet: Boolean = false) {
        try {
            val nodes = Wearable.getNodeClient(ctx).connectedNodes.await()
            val req = PutDataMapRequest.create(PATH).apply {
                dataMap.putString("json", configJson())
                dataMap.putLong("t", System.currentTimeMillis())
            }.asPutDataRequest().setUrgent()
            Wearable.getDataClient(ctx).putDataItem(req).await()
            status = if (nodes.isEmpty()) tr("Nessun orologio collegato adesso: le impostazioni arriveranno quando si collega.")
                     else "Inviato a ${nodes.joinToString { it.displayName }}"
        } catch (e: Exception) {
            if (!quiet) status = tr("Non riesco: {} (serve un orologio Wear OS abbinato)", e.message?.take(80))
        }
    }
}

/** L'orologio chiede le impostazioni, oppure chiede al telefono di fare una richiesta al cervello per lui
 *  (quando l'orologio da solo non lo raggiunge, es. PC di casa via Tailscale). */
class PhoneWearService : WearableListenerService() {
    override fun onMessageReceived(e: MessageEvent) {
        if (e.path == WatchSync.REQUEST) CoroutineScope(Dispatchers.IO).launch { WatchSync.send(applicationContext, quiet = true) }
    }

    override fun onRequest(nodeId: String, path: String, request: ByteArray): Task<ByteArray>? {
        if (path == WatchSync.IMAGE) return Tasks.call(relayPool) {
            // l'orologio chiede un'immagine: la crea il telefono (con le sue impostazioni), la salva in Galleria
            // e gli rimanda una versione piccola. Risposta: "ok" + JPEG, oppure "err" + messaggio.
            try {
                val r = JSONObject(request.decodeToString())
                val data = kotlinx.coroutines.runBlocking { Images.bytes(r.optString("prompt"), r.optString("shape", "quadrata")) }
                Images.save(applicationContext, data)
                "ok".toByteArray() + Images.thumb(data)
            } catch (ex: Throwable) { ("err" + (ex.message ?: ex.toString()).take(300)).toByteArray() }
        }
        if (path != "/nexus/http") return null
        return Tasks.call(relayPool) {
            val out = JSONObject()
            try {
                val r = JSONObject(java.util.zip.GZIPInputStream(request.inputStream()).use { it.readBytes().decodeToString() })
                val b = Request.Builder().url(r.getString("url"))
                r.optString("key").takeIf { it.isNotBlank() }?.let { b.header("Authorization", "Bearer $it") }
                if (r.optString("method") == "POST") b.post(r.optString("body").toRequestBody("application/json".toMediaType()))
                relayHttp.newCall(b.build()).execute().use { resp -> out.put("code", resp.code).put("body", resp.body?.string().orEmpty()) }
            } catch (ex: Exception) { out.put("code", 0).put("error", ex.message ?: ex.toString()) }
            java.io.ByteArrayOutputStream().also { bo -> java.util.zip.GZIPOutputStream(bo).use { it.write(out.toString().toByteArray()) } }.toByteArray()
        }
    }

    companion object {
        private val relayPool = java.util.concurrent.Executors.newCachedThreadPool()
        private val relayHttp = OkHttpClient.Builder().connectTimeout(15, TimeUnit.SECONDS).readTimeout(180, TimeUnit.SECONDS).build()
    }
}
