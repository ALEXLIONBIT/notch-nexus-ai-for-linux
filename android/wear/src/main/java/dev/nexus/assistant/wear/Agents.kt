package dev.nexus.assistant.wear

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.DoneAll
import androidx.compose.material.icons.filled.Stop
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.wear.compose.foundation.lazy.ScalingLazyColumn
import androidx.wear.compose.foundation.lazy.items
import androidx.wear.compose.foundation.lazy.rememberScalingLazyListState
import androidx.wear.compose.material.Button
import androidx.wear.compose.material.ButtonDefaults
import androidx.wear.compose.material.Icon
import androidx.wear.compose.material.ListHeader
import androidx.wear.compose.material.PositionIndicator
import androidx.wear.compose.material.Scaffold
import androidx.wear.compose.material.Text
import androidx.wear.compose.material.TimeText
import dev.nexus.llama.AgentsApi
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import java.util.concurrent.TimeUnit

/**
 * Agenti di programmazione sul PC (Claude Code, Codex, Gemini, opencode) dall'orologio: a voce con i tool agent_*
 * e da questa schermata (richieste di permesso con ✓ / ✗). Con il telefono vicino arrivano anche le sue notifiche.
 */
object Agents {
    var jobs by mutableStateOf(listOf<AgentsApi.Job>())
    var pc by mutableStateOf("")
    var error by mutableStateOf("")
    private var key = ""
    private val http = OkHttpClient.Builder().connectTimeout(6, TimeUnit.SECONDS).readTimeout(30, TimeUnit.SECONDS).build()

    fun client(): AgentsApi.Client? = if (pc.isBlank()) null else AgentsApi.Client(pc, key, http, "watch")

    private fun candidates(): List<Pair<String, String>> {
        val out = Prefs.providers.filter { it.baseUrl.isNotBlank() && it.kind == "ollama" && !it.baseUrl.contains("127.0.0.1") && !it.baseUrl.contains("localhost") }
            .map { it.baseUrl.trim().trimEnd('/').removeSuffix("/v1") to it.apiKey }.toMutableList()
        if (Prefs.imageUrl.isNotBlank()) out += Prefs.imageUrl.trim().trimEnd('/').removeSuffix("/v1") to ""
        return out.distinctBy { it.first }
    }

    suspend fun refresh(): Boolean = withContext(Dispatchers.IO) {
        val c = client()
        if (c != null) {
            val r = runCatching { c.list() }
            if (r.isSuccess) { jobs = r.getOrThrow().jobs; error = ""; return@withContext true }
        }
        for ((base, k) in candidates()) {
            val r = runCatching { AgentsApi.Client(base, k, http, "watch").list() }
            if (r.isSuccess) { pc = base; key = k; jobs = r.getOrThrow().jobs; error = ""; return@withContext true }
        }
        pc = ""; error = tr("Non trovo NEXUS sul PC")
        false
    }

    suspend fun tool(name: String, a: org.json.JSONObject): String = withContext(Dispatchers.IO) {
        if (pc.isBlank()) refresh()
        AgentsApi.runTool(client(), name, a) ?: "Tool sconosciuto: $name"
    }

    suspend fun act(f: (AgentsApi.Client) -> AgentsApi.Job): String? = withContext(Dispatchers.IO) {
        if (pc.isBlank() && !refresh()) return@withContext error
        try { f(client()!!); refresh(); null } catch (e: Exception) { e.message ?: "errore" }
    }
}

@Composable
fun AgentsScreen() {
    val st = rememberScalingLazyListState()
    val scope = rememberCoroutineScope()
    var err by remember { mutableStateOf("") }
    LaunchedEffect(Unit) { while (true) { Agents.refresh(); delay(4000) } }
    Scaffold(timeText = { TimeText() }, positionIndicator = { PositionIndicator(st) }) {
        ScalingLazyColumn(state = st, modifier = Modifier.fillMaxWidth(), horizontalAlignment = Alignment.CenterHorizontally) {
            item { ListHeader { Text(tr("Agenti sul PC")) } }
            if (Agents.pc.isBlank()) item {
                Text(Agents.error.ifBlank { tr("Cerco il PC…") }, color = Color(0xFFB0B8C0), fontSize = 12.sp, textAlign = TextAlign.Center)
            } else if (Agents.jobs.isEmpty()) item {
                Text(tr("Nessun agente. Di' “di' a Claude di …”"), color = Color(0xFFB0B8C0), fontSize = 12.sp, textAlign = TextAlign.Center)
            }
            items(Agents.jobs.take(8)) { j ->
                Column(Modifier.fillMaxWidth().padding(vertical = 4.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                    Text("${j.label} · ${j.folder}", color = Color.White, fontWeight = FontWeight.Bold, fontSize = 13.sp, maxLines = 1)
                    val p = j.pending
                    if (p != null) {
                        Text((if (p.danger) "⚠ " else "") + p.title, color = if (p.danger) Color(0xFFFF9A7A) else Color(0xFFFFC861),
                            fontFamily = FontFamily.Monospace, fontSize = 11.sp, maxLines = 4, textAlign = TextAlign.Center)
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(top = 4.dp)) {
                            Button({ scope.launch { err = Agents.act { it.answer(j.id, p.id, "no") } ?: "" } },
                                colors = ButtonDefaults.secondaryButtonColors()) { Icon(Icons.Filled.Close, tr("No")) }
                            if (p.always && !p.danger) Button({ scope.launch { err = Agents.act { it.answer(j.id, p.id, "always") } ?: "" } },
                                colors = ButtonDefaults.secondaryButtonColors()) { Icon(Icons.Filled.DoneAll, tr("Sempre")) }
                            Button({ scope.launch { err = Agents.act { it.answer(j.id, p.id, "yes") } ?: "" } },
                                colors = ButtonDefaults.buttonColors(backgroundColor = Look.led)) { Icon(Icons.Filled.Check, tr("Sì"), tint = Color.Black) }
                        }
                    } else {
                        val what = when (j.status) {
                            "starting", "idle", "working" -> tr("lavora…")
                            "question" -> tr("chiede: {}", j.last)
                            "done" -> tr("ha finito: {}", j.last)
                            "error" -> tr("errore: {}", j.error)
                            "stopped" -> tr("fermato")
                            else -> j.status
                        }
                        Text(what, color = if (j.status == "question") Color(0xFFFFC861) else Color(0xFFB0B8C0), fontSize = 11.sp,
                            maxLines = 4, textAlign = TextAlign.Center)
                        if (j.active || j.status == "question") Button({ scope.launch { err = Agents.act { it.stop(j.id) } ?: "" } },
                            Modifier.padding(top = 4.dp), colors = ButtonDefaults.secondaryButtonColors()) { Icon(Icons.Filled.Stop, tr("Ferma")) }
                    }
                }
            }
            if (err.isNotBlank()) item { Text(err, color = Color(0xFFFF7A7A), fontSize = 11.sp, textAlign = TextAlign.Center) }
            item { Text(tr("Per rispondere o dare un lavoro: parla a NEXUS"), color = Color(0xFF808890), fontSize = 10.sp, textAlign = TextAlign.Center) }
        }
    }
}
