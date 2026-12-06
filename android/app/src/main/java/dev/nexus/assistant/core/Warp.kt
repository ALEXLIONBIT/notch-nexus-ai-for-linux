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
 * WARP dal telefono (Configura → WARP). Scegli da dove esce il telefono:
 *  - da un tuo PC: il PC con NEXUS accende Cloudflare WARP per il suo exit node Tailscale e l'app Tailscale del
 *    telefono usa quel PC come uscita (cifrato fino al PC da Tailscale, poi fino a Cloudflare da WARP).
 *    Volendo anche tutto il traffico di quel PC passa da WARP ("self").
 *  - solo dal telefono: WARP lo fa l'app ufficiale 1.1.1.1 di Cloudflare (NEXUS la apre, tu premi il tasto).
 * La VPN di sistema la fa l'app Tailscale ufficiale: NEXUS le dice quale PC usare (com.tailscale.ipn.USE_EXIT_NODE).
 */
object Warp {
    private val http = OkHttpClient.Builder().proxySelector(Ts.selector).connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(300, TimeUnit.SECONDS).build()            // la prima accensione sul PC può metterci un paio di minuti
    private val quick = OkHttpClient.Builder().proxySelector(Ts.selector).connectTimeout(6, TimeUnit.SECONDS)
        .readTimeout(20, TimeUnit.SECONDS).build()
    private val plain = OkHttpClient.Builder().connectTimeout(10, TimeUnit.SECONDS).readTimeout(15, TimeUnit.SECONDS).build()
    private val JSON = "application/json".toMediaType()
    const val TS_PKG = "com.tailscale.ipn"
    const val ONE_PKG = "com.cloudflare.onedotonedotonedotone"      // l'app 1.1.1.1 di Cloudflare (WARP sul telefono)
    const val PHONE = "phone"                                       // "Solo questo telefono"

    /** Un PC dove accendere WARP: un cervello del telefono (con la sua chiave) o un PC trovato in rete dai tuoi PC. */
    data class Pc(val id: String, val name: String, val url: String, val key: String)

    var text by mutableStateOf("")
    var working by mutableStateOf(false)
    var searching by mutableStateOf(false)
    var found by mutableStateOf<List<Pc>>(emptyList())      // i PC che hanno risposto (con il loro nome in Tailscale)

    /** Indirizzi di casa: rete Tailscale, rete locale o nome senza dominio (non i servizi cloud come OpenAI). */
    private fun homeHost(url: String): Boolean {
        val h = runCatching { java.net.URI(url.trim()).host }.getOrNull()?.lowercase() ?: return false
        if (h == "127.0.0.1" || h == "localhost") return false
        if (Ts.isTailnet(h) || !h.contains('.') || h.endsWith(".local") || h.endsWith(".lan") || h.endsWith(".home")) return true
        val p = h.split(".").mapNotNull { it.toIntOrNull() }
        return p.size == 4 && (p[0] == 10 || (p[0] == 172 && p[1] in 16..31) || (p[0] == 192 && p[1] == 168))
    }

    private fun base(u: String) = u.trim().trimEnd('/').removeSuffix("/v1")

    /** Dove potrebbe esserci un tuo PC: i cervelli a casa o in Tailscale (Ollama o compatibili OpenAI, anche con la API key
     *  del PC) e i server di immagini e video. NEXUS (o il proxy della chiave) risponde all'indirizzo senza /v1. */
    private fun candidates(): List<Pc> {
        val out = Prefs.providers.filter { it.baseUrl.isNotBlank() && !LocalOllama.isLocal(it) && homeHost(it.baseUrl) }
            .map { Pc(it.id, it.name.ifBlank { it.baseUrl }, base(it.baseUrl), it.apiKey) }.toMutableList()
        if (Prefs.vidUrl.isNotBlank() && homeHost(Prefs.vidUrl))
            out += Pc("url:" + base(Prefs.vidUrl), base(Prefs.vidUrl), base(Prefs.vidUrl), Prefs.vidKey.ifBlank { Images.brainFor(Prefs.vidUrl)?.apiKey ?: "" })
        if (Prefs.imageUrl.isNotBlank() && homeHost(Prefs.imageUrl))
            out += Pc("url:" + base(Prefs.imageUrl), base(Prefs.imageUrl), base(Prefs.imageUrl), Images.brainFor(Prefs.imageUrl)?.apiKey ?: "")
        return out.distinctBy { it.url }
    }

    fun pcs(): List<Pc> = found

    /** Cosa hai scelto: l'id di un PC oppure PHONE (di base il primo PC, se c'è). */
    fun target(): String = Prefs.warpPc.takeIf { it == PHONE || pcs().any { p -> p.id == it } } ?: (pcs().firstOrNull()?.id ?: PHONE)

    fun pc(): Pc? = pcs().firstOrNull { it.id == target() }

    private fun installed(ctx: Context, pkg: String) = runCatching { ctx.packageManager.getPackageInfo(pkg, 0); true }.getOrDefault(false)
    fun tailscaleApp(ctx: Context): Boolean = installed(ctx, TS_PKG)
    fun oneApp(ctx: Context): Boolean = installed(ctx, ONE_PKG)

    private fun market(ctx: Context, pkg: String) {
        runCatching { ctx.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("market://details?id=$pkg")).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }.onFailure {
            ctx.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("https://play.google.com/store/apps/details?id=$pkg"))
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        }
    }

    fun installTailscale(ctx: Context) = market(ctx, TS_PKG)

    private fun req(p: Pc, path: String) = Request.Builder().url(p.url + path)
        .header("User-Agent", "nexus-android").apply { if (p.key.isNotBlank()) header("Authorization", "Bearer ${p.key}") }

    /** Lo stato di WARP sul PC (null se il PC non risponde o ha un NEXUS vecchio). */
    suspend fun pcStatus(p: Pc): JSONObject? = withContext(Dispatchers.IO) {
        runCatching {
            quick.newCall(req(p, "/nexus/warp").build()).execute().use { r ->
                if (r.isSuccessful) JSONObject(r.body!!.string()).takeIf { it.has("on") } else null
            }
        }.getOrNull() ?: runCatching {     // NEXUS del PC più vecchio: lo stato era solo dentro /nexus/status
            quick.newCall(req(p, "/nexus/status").build()).execute().use { JSONObject(it.body!!.string()).optJSONObject("warp") }
        }.getOrNull()
    }

    /** Cerca i tuoi PC: i candidati che rispondono a WARP (col nome che hanno in Tailscale), più gli altri PC con NEXUS
     *  che quei PC vedono nella rete Tailscale. */
    suspend fun search() = withContext(Dispatchers.IO) {
        searching = true
        try {
            val out = mutableListOf<Pc>()
            for (c in candidates()) {
                val st = pcStatus(c) ?: continue
                val name = st.optString("name").ifBlank { c.name }
                if (out.none { it.name == name }) out += c.copy(name = name)
            }
            for (p in out.toList()) {
                val items = runCatching {
                    quick.newCall(req(p, "/nexus/warp/peers").build()).execute().use { r ->
                        if (r.isSuccessful) JSONObject(r.body!!.string()).optJSONArray("items") else null
                    }
                }.getOrNull() ?: continue
                for (i in 0 until items.length()) {
                    val o = items.getJSONObject(i)
                    val name = o.optString("name"); val url = o.optString("url").trimEnd('/')
                    if (name.isBlank() || url.isBlank() || out.any { it.name == name }) continue
                    out += Pc("net:$url", name, url, "")
                }
            }
            found = out
        } finally { searching = false }
    }

    private fun setPc(p: Pc, on: Boolean, self: Boolean? = null): JSONObject {
        val body = JSONObject().put("on", on).apply { if (self != null) put("self", self) }
        return http.newCall(req(p, "/nexus/warp").post(body.toString().toRequestBody(JSON)).build()).execute().use { r ->
            if (r.code == 404) error(tr("Il NEXUS del PC è vecchio: aggiornalo (Personalizza → Aggiornamenti)"))
            val o = runCatching { JSONObject(r.body!!.string()) }.getOrDefault(JSONObject())
            if (!o.optBoolean("ok")) error(o.optString("error").ifBlank { "HTTP ${r.code}" })
            o
        }
    }

    /** Cosa vede internet dal telefono (con la VPN di sistema): warp = on | plus | off, ip, loc. */
    fun trace(): Map<String, String> = plain.newCall(Request.Builder().url("https://www.cloudflare.com/cdn-cgi/trace").build()).execute().use { r ->
        r.body!!.string().lines().mapNotNull { l -> l.split("=", limit = 2).takeIf { it.size == 2 }?.let { it[0] to it[1] } }.toMap()
    }

    private fun where(t: Map<String, String>) = listOfNotNull(t["ip"], t["loc"]).joinToString(", ")
    private fun isWarp(t: Map<String, String>?) = t?.get("warp") in listOf("on", "plus")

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

    /** "Accendi" con un PC scelto: WARP sul PC (self = anche il traffico del PC) e il telefono esce da lì. */
    suspend fun on(ctx: Context, self: Boolean? = null) {
        if (working) return
        val p = pc() ?: return phoneOn(ctx)
        working = true
        try {
            text = tr("Accendo WARP su {}…", p.name)
            val st = withContext(Dispatchers.IO) { setPc(p, true, self) }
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
                    if (isWarp(t)) {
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

    /** "Anche il traffico del PC": lo cambia subito se WARP è già acceso su quel PC. */
    suspend fun setSelf(p: Pc, self: Boolean) {
        if (working) return
        working = true
        try {
            text = tr("Cambio cosa passa da WARP su {}…", p.name)
            withContext(Dispatchers.IO) { setPc(p, true, self) }
            text = if (self) tr("Su {} anche il traffico del PC passa da WARP.", p.name) else tr("Su {} da WARP passa solo chi esce dal PC.", p.name)
        } catch (e: Exception) {
            text = tr("Non riesco: {}", e.message ?: e.toString())
        } finally { working = false }
    }

    /** Apre l'app 1.1.1.1 (o la fa installare) e aspetta che il telefono esca da WARP (o smetta). */
    private suspend fun openOne(ctx: Context, wantOn: Boolean) {
        val launch = ctx.packageManager.getLaunchIntentForPackage(ONE_PKG)
        if (launch == null) {
            text = tr("Installa l'app 1.1.1.1 di Cloudflare: poi premi di nuovo Accendi.")
            market(ctx, ONE_PKG)
            return
        }
        text = if (wantOn) tr("Nell'app 1.1.1.1 premi il tasto grande per accendere WARP: NEXUS controlla da solo quando è acceso.")
               else tr("Nell'app 1.1.1.1 premi il tasto grande per spegnere WARP.")
        ctx.startActivity(launch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        repeat(40) {                                     // 2 minuti per premere il tasto
            delay(3000)
            val t = runCatching { withContext(Dispatchers.IO) { trace() } }.getOrNull() ?: return@repeat
            if (isWarp(t) == wantOn) {
                text = if (wantOn) tr("Fatto: il telefono esce da Cloudflare WARP ({}).", where(t)) else tr("WARP spento: il telefono esce senza WARP ({}).", where(t))
                return
            }
        }
    }

    /** "Accendi" con "Solo questo telefono": WARP lo fa l'app 1.1.1.1 (Android tiene una sola VPN alla volta). */
    suspend fun phoneOn(ctx: Context) {
        if (working) return
        working = true
        try { openOne(ctx, true) } catch (e: Exception) { text = tr("Non riesco: {}", e.message ?: e.toString()) } finally { working = false }
    }

    suspend fun phoneOff(ctx: Context) {
        if (working) return
        working = true
        try { openOne(ctx, false) } catch (e: Exception) { text = tr("Non riesco: {}", e.message ?: e.toString()) } finally { working = false }
    }

    /** "Spegni": il telefono smette di uscire dal PC; con alsoPc spegne WARP anche sul PC (per tutti). */
    suspend fun off(ctx: Context, alsoPc: Boolean) {
        if (working) return
        val p = pc() ?: return phoneOff(ctx)
        working = true
        try {
            if (tailscaleApp(ctx)) exitNode(ctx, "")
            if (alsoPc) withContext(Dispatchers.IO) { setPc(p, false) }
            text = if (alsoPc) tr("WARP spento sul PC e il telefono non esce più da lì.") else tr("Il telefono non esce più dal PC (WARP sul PC resta acceso per gli altri).")
        } catch (e: Exception) {
            text = tr("Non riesco: {}", e.message ?: e.toString())
        } finally { working = false }
    }

    /** "Controlla": da dove esce adesso il telefono. */
    suspend fun check() {
        val t = runCatching { withContext(Dispatchers.IO) { trace() } }.getOrElse { text = tr("Non riesco: {}", it.message ?: ""); return }
        text = if (isWarp(t)) tr("Il telefono esce da Cloudflare WARP ({}).", where(t))
               else tr("Il telefono esce senza WARP ({}).", where(t))
    }
}
