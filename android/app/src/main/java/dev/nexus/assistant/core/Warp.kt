package dev.nexus.assistant.core

import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import java.util.concurrent.TimeUnit

/**
 * WARP dal telefono (Configura → WARP). Il PC con NEXUS accende Cloudflare WARP per il suo exit node Tailscale e
 * l'app Tailscale del telefono usa quel PC come uscita. Tutto il traffico del telefono va cifrato fino al PC
 * (Tailscale) e da lì cifrato fino a Cloudflare (WARP): i siti vedono un indirizzo di Cloudflare.
 * La VPN di sistema la fa l'app Tailscale ufficiale: NEXUS le dice quale PC usare (com.tailscale.ipn.USE_EXIT_NODE).
 */
object Warp {
    private val http = OkHttpClient.Builder().proxySelector(Ts.selector).connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(300, TimeUnit.SECONDS).build()            // la prima accensione sul PC può metterci un paio di minuti
    private val plain = OkHttpClient.Builder().connectTimeout(10, TimeUnit.SECONDS).readTimeout(15, TimeUnit.SECONDS).build()
    private val JSON = "application/json".toMediaType()
    const val TS_PKG = "com.tailscale.ipn"

    var text by mutableStateOf("")
    var working by mutableStateOf(false)

    /** I PC con NEXUS: i cervelli Ollama che non sono questo telefono (il gateway del PC risponde lì). */
    fun pcs(): List<Provider> = Prefs.providers
        .filter { it.kind == "ollama" && it.baseUrl.isNotBlank() && !it.baseUrl.trimEnd('/').endsWith("/v1") && !LocalOllama.isLocal(it) }
        .distinctBy { it.baseUrl.trimEnd('/') }

    fun pc(): Provider? = pcs().let { l -> l.firstOrNull { it.id == Prefs.warpPc } ?: l.firstOrNull() }

    fun tailscaleApp(ctx: Context): Boolean = runCatching { ctx.packageManager.getPackageInfo(TS_PKG, 0); true }.getOrDefault(false)

    fun installTailscale(ctx: Context) {
        val uri = Uri.parse("market://details?id=$TS_PKG")
        runCatching { ctx.startActivity(Intent(Intent.ACTION_VIEW, uri).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }.onFailure {
            ctx.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("https://play.google.com/store/apps/details?id=$TS_PKG"))
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        }
    }

    private fun req(p: Provider, path: String) = Request.Builder().url(p.baseUrl.trimEnd('/') + path)
        .header("User-Agent", "nexus-android").apply { if (p.apiKey.isNotBlank()) header("Authorization", "Bearer ${p.apiKey}") }

    /** Lo stato di WARP sul PC (null se il PC non risponde o ha un NEXUS vecchio). */
    suspend fun pcStatus(p: Provider): JSONObject? = withContext(Dispatchers.IO) {
        runCatching { http.newCall(req(p, "/nexus/status").build()).execute().use { JSONObject(it.body!!.string()).optJSONObject("warp") } }.getOrNull()
    }

    private fun setPc(p: Provider, on: Boolean): JSONObject =
        http.newCall(req(p, "/nexus/warp").post(JSONObject().put("on", on).toString().toRequestBody(JSON)).build()).execute().use { r ->
            if (r.code == 404) error(tr("Il NEXUS del PC è vecchio: aggiornalo (Personalizza → Aggiornamenti)"))
            val o = runCatching { JSONObject(r.body!!.string()) }.getOrDefault(JSONObject())
            if (!o.optBoolean("ok")) error(o.optString("error").ifBlank { "HTTP ${r.code}" })
            o
        }

    /** Cosa vede internet dal telefono (con la VPN di sistema): warp = on | plus | off, ip, loc. */
    fun trace(): Map<String, String> = plain.newCall(Request.Builder().url("https://www.cloudflare.com/cdn-cgi/trace").build()).execute().use { r ->
        r.body!!.string().lines().mapNotNull { l -> l.split("=", limit = 2).takeIf { it.size == 2 }?.let { it[0] to it[1] } }.toMap()
    }

    private fun where(t: Map<String, String>) = listOfNotNull(t["ip"], t["loc"]).joinToString(", ")

    /** Accende la VPN dell'app Tailscale (la sveglia anche se è chiusa). */
    private fun connectVpn(ctx: Context) {
        runCatching {
            ctx.startActivity(Intent("com.tailscale.ipn.CONNECT_VPN").setClassName(TS_PKG, "com.tailscale.ipn.AutomationActivity")
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        }.onFailure { ctx.sendBroadcast(Intent("com.tailscale.ipn.CONNECT_VPN").setClassName(TS_PKG, "com.tailscale.ipn.IPNReceiver")) }
    }

    /** Dice all'app Tailscale da quale PC uscire ("" = da nessuno). La rete di casa del telefono resta raggiungibile. */
    private fun exitNode(ctx: Context, name: String) = ctx.sendBroadcast(
        Intent("com.tailscale.ipn.USE_EXIT_NODE").setClassName(TS_PKG, "com.tailscale.ipn.IPNReceiver")
            .putExtra("exitNode", name).putExtra("allowLanAccess", true))

    /** "Accendi": WARP sul PC scelto e il telefono esce da lì. */
    suspend fun on(ctx: Context) {
        if (working) return
        val p = pc() ?: run { text = tr("Nessun PC con NEXUS: aggiungilo in Cervello (Ollama sul PC)"); return }
        working = true
        try {
            text = tr("Accendo WARP su {}…", p.name.ifBlank { "PC" })
            val st = withContext(Dispatchers.IO) { setPc(p, true) }
            val name = st.optString("name")
            if (name.isBlank()) error(tr("Il PC non ha detto il suo nome in Tailscale"))
            if (!st.optBoolean("exit")) {
                text = tr("WARP è acceso su {}, ma nella console di Tailscale va ancora approvato come exit node (Machines → {} → Edit route settings → Use as exit node).", name, name)
                return
            }
            if (!tailscaleApp(ctx)) {
                text = tr("WARP è acceso su {}. Per farci passare tutto il telefono installa l'app Tailscale (la VPN la fa lei) e premi di nuovo Accendi.", name)
                return
            }
            text = tr("Dico all'app Tailscale di uscire da {}…", name)
            connectVpn(ctx)
            delay(4000)                                   // l'app Tailscale deve prima collegarsi
            repeat(2) { round ->
                exitNode(ctx, name)
                repeat(4) {
                    delay(3000)
                    val t = runCatching { withContext(Dispatchers.IO) { trace() } }.getOrNull()
                    if (t?.get("warp") in listOf("on", "plus")) {
                        text = tr("Fatto: il telefono esce da {} attraverso Cloudflare WARP ({}).", name, where(t!!))
                        return
                    }
                }
                if (round == 0) text = tr("Riprovo…")
            }
            text = tr("WARP è acceso su {}, ma il telefono non esce ancora da lì: apri l'app Tailscale e scegli {} come exit node.", name, name)
        } catch (e: Exception) {
            text = tr("Non riesco: {}", e.message ?: e.toString())
        } finally { working = false }
    }

    /** "Spegni": il telefono smette di uscire dal PC; con alsoPc spegne WARP anche sul PC (per tutti). */
    suspend fun off(ctx: Context, alsoPc: Boolean) {
        if (working) return
        working = true
        try {
            if (tailscaleApp(ctx)) exitNode(ctx, "")
            if (alsoPc) pc()?.let { p -> withContext(Dispatchers.IO) { setPc(p, false) } }
            text = if (alsoPc) tr("WARP spento sul PC e il telefono non esce più da lì.") else tr("Il telefono non esce più dal PC (WARP sul PC resta acceso per gli altri).")
        } catch (e: Exception) {
            text = tr("Non riesco: {}", e.message ?: e.toString())
        } finally { working = false }
    }

    /** "Controlla": da dove esce adesso il telefono. */
    suspend fun check() {
        val t = runCatching { withContext(Dispatchers.IO) { trace() } }.getOrElse { text = tr("Non riesco: {}", it.message ?: ""); return }
        text = if (t["warp"] in listOf("on", "plus")) tr("Il telefono esce da Cloudflare WARP ({}).", where(t))
               else tr("Il telefono esce senza WARP ({}).", where(t))
    }
}
