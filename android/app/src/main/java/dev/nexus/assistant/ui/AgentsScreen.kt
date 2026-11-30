package dev.nexus.assistant.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.nexus.assistant.core.Agents
import dev.nexus.assistant.core.tr
import dev.nexus.llama.AgentsApi
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

private fun statusText(j: AgentsApi.Job) = when {
    j.pending != null -> tr("chiede il permesso")
    j.status == "starting" -> tr("si avvia…")
    j.status == "working" || j.status == "idle" -> tr("lavora…")
    j.status == "question" -> tr("ti ha fatto una domanda")
    j.status == "done" -> tr("ha finito")
    j.status == "error" -> tr("errore")
    j.status == "stopped" -> tr("fermato")
    else -> j.status
}

/** Richiesta di permesso: il comando e i tasti Sì / Sempre / No. */
@Composable
fun PermissionRow(j: AgentsApi.Job, onError: (String) -> Unit) {
    val p = j.pending ?: return
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    fun answer(c: String) {
        scope.launch { Agents.act(ctx) { it.answer(j.id, p.id, c) }?.let(onError); Agents.cancel(j.id) }
    }
    Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(if (p.danger) Color(0xFFFFB4A0) else Color(0xFFFFC861)).padding(10.dp)) {
        Text((if (p.danger) "⚠ " + tr("Comando delicato") + "\n" else "") + p.title, color = Color(0xFF1A1306),
            fontFamily = FontFamily.Monospace, fontSize = 13.sp, maxLines = 5)
        Row(Modifier.padding(top = 8.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(tr("Sì"), color = Color.White, fontWeight = FontWeight.Bold, modifier = Modifier.clip(RoundedCornerShape(50))
                .background(Color(0xFF1F242B)).clickable { answer("yes") }.padding(horizontal = 18.dp, vertical = 8.dp))
            if (p.always && !p.danger) Text(tr("Sempre"), color = Color(0xFF1A1306), fontWeight = FontWeight.Bold,
                modifier = Modifier.clip(RoundedCornerShape(50)).background(Color(0x33000000)).clickable { answer("always") }
                    .padding(horizontal = 14.dp, vertical = 8.dp))
            Text(tr("No"), color = Color(0xFF1A1306), fontWeight = FontWeight.Bold, modifier = Modifier.clip(RoundedCornerShape(50))
                .clickable { answer("no") }.padding(horizontal = 14.dp, vertical = 8.dp))
        }
    }
}

/** Nella schermata NEXUS: le richieste degli agenti che aspettano te. */
@Composable
fun AgentsAskBar(onOpen: () -> Unit) {
    val waiting = Agents.jobs.filter { it.pending != null }
    if (waiting.isEmpty()) return
    var err by remember { mutableStateOf("") }
    Column(Modifier.fillMaxWidth().padding(bottom = 8.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        waiting.take(2).forEach { j ->
            Text("🤖 ${j.label} · ${j.folder}", color = Look.theme.inkSoft, fontSize = 12.sp, fontWeight = FontWeight.SemiBold,
                modifier = Modifier.clickable { onOpen() })
            PermissionRow(j) { err = it }
        }
        if (err.isNotBlank()) Text(err, color = Color(0xFFD9364B), fontSize = 12.sp)
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun AgentsScreen() {
    val th = Look.theme
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    var agent by remember { mutableStateOf("claude") }
    var folder by remember { mutableStateOf("") }
    var task by remember { mutableStateOf("") }
    var msg by remember { mutableStateOf("") }
    var open by remember { mutableStateOf("") }          // lavoro con i passi aperti
    var log by remember { mutableStateOf(listOf<AgentsApi.Entry>()) }
    LaunchedEffect(Unit) {
        Agents.refresh(ctx); Agents.loadProjects()
        while (true) { delay(4000); Agents.refresh(ctx) }   // mentre la scheda è aperta si aggiorna da sola
    }
    LaunchedEffect(open, Agents.jobs) {
        val c = Agents.client()
        if (open.isNotBlank() && c != null)
            runCatching { withContext(Dispatchers.IO) { c.detail(open).second } }.onSuccess { log = it }
    }
    val field = OutlinedTextFieldDefaults.colors(focusedTextColor = th.ink, unfocusedTextColor = th.ink, focusedBorderColor = Look.led,
        unfocusedBorderColor = th.inkSoft.copy(alpha = .4f), focusedLabelColor = Look.led, unfocusedLabelColor = th.inkSoft, cursorColor = Look.led)

    LazyColumn(Modifier.fillMaxSize().padding(horizontal = 16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        item {
            SectionTitle(tr("Agenti sul PC"))
            Text(tr("Claude Code, Codex, Gemini e opencode lavorano sul PC nei tuoi progetti. Puoi anche dirlo a voce: “di' a Claude di …”."),
                color = th.inkSoft, fontSize = 13.sp)
            Spacer(Modifier.height(6.dp))
            when {
                Agents.searching && Agents.pc.isBlank() -> Text(tr("Cerco il PC…"), color = th.inkSoft, fontSize = 13.sp)
                Agents.pc.isBlank() -> Column {
                    Text(Agents.error, color = Color(0xFFD9364B), fontSize = 13.sp)
                    SoftButton(tr("Riprova"), Modifier.padding(top = 6.dp)) { scope.launch { Agents.findPc(); Agents.refresh(ctx); Agents.loadProjects() } }
                }
                else -> Text("✓ " + tr("Collegato a {}", Agents.pc.substringAfter("://")), color = Look.led, fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
            }
        }
        // ---------- nuovo lavoro
        if (Agents.pc.isNotBlank()) item {
            Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(18.dp)).background(chipColor()).padding(12.dp)) {
                Text(tr("Nuovo lavoro"), color = th.ink, fontWeight = FontWeight.Bold)
                Spacer(Modifier.height(6.dp))
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    AgentsApi.NAMES.forEach { (k, label) ->
                        val ok = Agents.ready[k] != false
                        Text(label, color = if (agent == k) Color(0xFF0B1015) else if (ok) th.ink else th.inkSoft, fontWeight = FontWeight.SemiBold,
                            modifier = Modifier.clip(RoundedCornerShape(50)).background(if (agent == k) Look.led else Color(0x14000000))
                                .clickable(enabled = ok) { agent = k }.padding(horizontal = 14.dp, vertical = 8.dp))
                    }
                }
                Spacer(Modifier.height(6.dp))
                OutlinedTextField(folder, { folder = it }, label = { Text(tr("Progetto (nome della cartella)")) }, singleLine = true,
                    modifier = Modifier.fillMaxWidth(), colors = field)
                if (Agents.projects.isNotEmpty()) FlowRow(Modifier.padding(top = 6.dp), horizontalArrangement = Arrangement.spacedBy(6.dp),
                    verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Agents.projects.filter { folder.isBlank() || folder.startsWith("/") || it.first.contains(folder, true) }.take(8).forEach { (name, path) ->
                        Text(name, color = th.ink, fontSize = 12.sp, modifier = Modifier.clip(RoundedCornerShape(50))
                            .background(if (folder == path) Look.led.copy(alpha = .4f) else Color(0x14000000))
                            .clickable { folder = path }.padding(horizontal = 10.dp, vertical = 6.dp))
                    }
                }
                OutlinedTextField(task, { task = it }, label = { Text(tr("Cosa deve fare")) },
                    modifier = Modifier.fillMaxWidth().heightIn(min = 90.dp).padding(top = 6.dp), colors = field)
                Row(Modifier.padding(top = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                    PrimaryButton(tr("Avvia")) {
                        if (folder.isBlank() || task.isBlank()) msg = tr("Scrivi il progetto e cosa deve fare")
                        else scope.launch {
                            msg = tr("Avvio…")
                            msg = Agents.act(ctx) { it.start(agent, folder, task) } ?: ""
                            if (msg.isBlank()) task = ""
                        }
                    }
                    if (msg.isNotBlank()) Text(msg, color = th.inkSoft, fontSize = 12.sp, modifier = Modifier.padding(start = 10.dp))
                }
            }
        }
        // ---------- lavori
        items(Agents.jobs, key = { it.id }) { j ->
            var reply by remember(j.id) { mutableStateOf("") }
            var err by remember(j.id) { mutableStateOf("") }
            Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(18.dp)).background(chipColor()).padding(12.dp),
                verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("🤖 ${j.label} · ${j.folder}", color = th.ink, fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f), maxLines = 1)
                    Text(statusText(j), color = if (j.waitsForYou) Color(0xFFE0A030) else if (j.status == "error") Color(0xFFD9364B) else th.inkSoft,
                        fontSize = 12.sp, fontWeight = FontWeight.SemiBold)
                }
                Text(j.title, color = th.inkSoft, fontSize = 12.sp, maxLines = 2)
                PermissionRow(j) { err = it }
                if (j.last.isNotBlank() && j.pending == null) Text(j.last, color = th.ink, fontSize = 14.sp,
                    maxLines = if (open == j.id) 40 else 6)
                if (j.error.isNotBlank()) Text(j.error, color = Color(0xFFD9364B), fontSize = 12.sp)
                if (open == j.id) Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp)).background(Color(0x14000000)).padding(8.dp)) {
                    log.takeLast(30).forEach { e ->
                        val icon = when (e.t) { "tool" -> if (e.status == "failed") "✗" else "▸"; "you" -> "🗣"; "agent" -> "🤖"; "perm" -> "🔑"; else -> "·" }
                        Text("$icon ${e.text}", color = th.inkSoft, fontSize = 11.sp, fontFamily = if (e.t == "tool") FontFamily.Monospace else null,
                            maxLines = if (e.t == "agent") 4 else 2)
                    }
                }
                if (j.status != "stopped") OutlinedTextField(reply, { reply = it },
                    label = { Text(if (j.status == "question") tr("Rispondi a {}", j.label) else tr("Scrivi a {}", j.label)) },
                    modifier = Modifier.fillMaxWidth(), colors = field)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                    if (reply.isNotBlank()) PrimaryButton(tr("Manda")) {
                        val t = reply.trim(); reply = ""
                        scope.launch { err = Agents.act(ctx) { it.send(j.id, t) } ?: "" }
                    }
                    SoftButton(if (open == j.id) tr("Nascondi passi") else tr("Passi")) { open = if (open == j.id) "" else j.id }
                    if (j.active || j.status == "question") SoftButton(tr("Ferma")) { scope.launch { err = Agents.act(ctx) { it.stop(j.id) } ?: "" } }
                    Spacer(Modifier.width(4.dp))
                    Text(j.id, color = th.inkSoft, fontSize = 11.sp)
                }
                if (err.isNotBlank()) Text(err, color = Color(0xFFD9364B), fontSize = 12.sp)
            }
        }
        item { Spacer(Modifier.height(24.dp)) }
    }
}
