package dev.nexus.assistant.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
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
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.Send
import androidx.compose.material3.Icon
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextField
import androidx.compose.material3.TextFieldDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontStyle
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

/** Una sessione aperta: il lavoro sul PC (id) oppure una nuova che parte col primo messaggio (agente + progetto). */
private data class Session(val id: String, val agent: String, val folder: String)

/**
 * Scheda Agenti: in alto "Nuova sessione" (agente + progetto → Avvia apre la chat), sotto le sessioni sul PC.
 * Toccando una sessione si apre come una chat: i messaggi tuoi e dell'agente a fumetti, i passi che fa, i permessi
 * con Sì / Sempre / No e il campo per scrivergli.
 */
@Composable
fun AgentsScreen() {
    val ctx = LocalContext.current
    var open by remember { mutableStateOf<Session?>(null) }
    LaunchedEffect(Unit) {
        Agents.refresh(ctx); Agents.loadProjects()
        while (true) { delay(4000); Agents.refresh(ctx) }   // mentre la scheda è aperta si aggiorna da sola
    }
    val s = open
    if (s != null) { BackHandler { open = null }; AgentChat(s, onBack = { open = null }, onStarted = { id -> open = s.copy(id = id) }) }
    else SessionList { open = it }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun SessionList(onOpen: (Session) -> Unit) {
    val th = Look.theme
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    var agent by rememberSaveable { mutableStateOf("claude") }
    var folder by rememberSaveable { mutableStateOf("") }
    var msg by remember { mutableStateOf("") }
    val field = OutlinedTextFieldDefaults.colors(focusedTextColor = th.ink, unfocusedTextColor = th.ink, focusedBorderColor = Look.led,
        unfocusedBorderColor = th.inkSoft.copy(alpha = .4f), focusedLabelColor = Look.led, unfocusedLabelColor = th.inkSoft, cursorColor = Look.led)

    LazyColumn(Modifier.fillMaxSize().padding(horizontal = 16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        item {
            SectionTitle(tr("Agenti sul PC"))
            Text(tr("Claude Code, Codex, Gemini e opencode lavorano sul PC nei tuoi progetti: apri una sessione e scrivigli come in chat. Puoi anche dirlo a voce: “di' a Claude di …”."),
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
        // ---------- nuova sessione
        if (Agents.pc.isNotBlank()) item {
            Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(18.dp)).background(chipColor()).padding(12.dp)) {
                Text(tr("Nuova sessione"), color = th.ink, fontWeight = FontWeight.Bold)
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
                    Agents.projects.filter { folder.isBlank() || folder.startsWith("/") || it.first.contains(folder, true) }.take(10).forEach { (name, path) ->
                        Text(name, color = th.ink, fontSize = 12.sp, modifier = Modifier.clip(RoundedCornerShape(50))
                            .background(if (folder == path) Look.led.copy(alpha = .4f) else Color(0x14000000))
                            .clickable { folder = path }.padding(horizontal = 10.dp, vertical = 6.dp))
                    }
                }
                Row(Modifier.padding(top = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                    PrimaryButton(tr("Avvia")) {
                        if (folder.isBlank()) msg = tr("Scegli il progetto")
                        else { msg = ""; onOpen(Session("", agent, folder.trim())) }
                    }
                    if (msg.isNotBlank()) Text(msg, color = th.inkSoft, fontSize = 12.sp, modifier = Modifier.padding(start = 10.dp))
                }
            }
        }
        // ---------- sessioni sul PC
        if (Agents.jobs.isNotEmpty()) item { Text(tr("Sessioni"), color = th.ink, fontWeight = FontWeight.Bold, fontSize = 16.sp) }
        items(Agents.jobs, key = { it.id }) { j ->
            Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(18.dp)).background(chipColor())
                .clickable { onOpen(Session(j.id, j.agent, j.folder)) }.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("🤖 ${j.label} · ${j.folder}", color = th.ink, fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f), maxLines = 1)
                    Text(statusText(j), color = if (j.waitsForYou) Color(0xFFE0A030) else if (j.status == "error") Color(0xFFD9364B) else th.inkSoft,
                        fontSize = 12.sp, fontWeight = FontWeight.SemiBold)
                }
                Text((j.last.ifBlank { j.title }).replace('\n', ' '), color = th.inkSoft, fontSize = 13.sp, maxLines = 2)
            }
        }
        item { Spacer(Modifier.height(24.dp)) }
    }
}

/** La sessione come chat. Se è nuova (id vuoto) il primo messaggio la fa partire sul PC. */
@Composable
private fun AgentChat(s: Session, onBack: () -> Unit, onStarted: (String) -> Unit) {
    val th = Look.theme
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    var log by remember(s.id) { mutableStateOf(listOf<AgentsApi.Entry>()) }
    var job by remember(s.id) { mutableStateOf(Agents.jobs.firstOrNull { it.id == s.id }) }
    var text by rememberSaveable(s.id) { mutableStateOf("") }
    var err by remember(s.id) { mutableStateOf("") }
    var sending by remember { mutableStateOf(false) }
    val label = AgentsApi.NAMES.firstOrNull { it.first == s.agent }?.second ?: s.agent
    val folderName = s.folder.trimEnd('/').substringAfterLast('/')
    // mentre la chat è aperta: i messaggi e i passi nuovi ogni secondo e mezzo
    LaunchedEffect(s.id) {
        if (s.id.isBlank()) return@LaunchedEffect
        while (true) {
            Agents.client()?.let { c ->
                runCatching { withContext(Dispatchers.IO) { c.detail(s.id) } }.onSuccess { (j, l) -> job = j; log = l; err = "" }
                    .onFailure { err = it.message ?: "" }
            }
            delay(1500)
        }
    }
    val st = rememberLazyListState()
    LaunchedEffect(log.size, job?.pending) { if (log.isNotEmpty()) st.animateScrollToItem(log.size) }

    fun send() {
        val t = text.trim()
        if (t.isEmpty() || sending) return
        text = ""; sending = true
        scope.launch {
            if (s.id.isBlank()) {
                var started: AgentsApi.Job? = null
                err = Agents.act(ctx) { c -> c.start(s.agent, s.folder, t).also { started = it } } ?: ""
                started?.let { onStarted(it.id) } ?: run { text = t }
            } else {
                err = Agents.act(ctx) { it.send(s.id, t) } ?: ""
                if (err.isBlank()) log = log + AgentsApi.Entry("you", t, "")
            }
            sending = false
        }
    }

    Column(Modifier.fillMaxSize().padding(horizontal = 12.dp)) {
        // ---------- in alto: indietro, chi e dove, stato, ferma
        Row(Modifier.fillMaxWidth().padding(vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            Icon(Icons.AutoMirrored.Filled.ArrowBack, tr("Indietro"), tint = th.ink,
                modifier = Modifier.size(40.dp).clip(CircleShape).clickable { onBack() }.padding(8.dp))
            Column(Modifier.weight(1f).padding(start = 4.dp)) {
                Text("🤖 ${job?.label ?: label} · ${job?.folder ?: folderName}", color = th.ink, fontWeight = FontWeight.Bold, maxLines = 1)
                Text(job?.let { statusText(it) + " · " + it.id } ?: tr("nuova sessione: scrivi cosa deve fare"),
                    color = if (job?.waitsForYou == true) Color(0xFFE0A030) else th.inkSoft, fontSize = 12.sp)
            }
            job?.takeIf { it.active || it.status == "question" }?.let { j ->
                SoftButton(tr("Ferma")) { scope.launch { err = Agents.act(ctx) { it.stop(j.id) } ?: "" } }
            }
        }
        // ---------- i messaggi
        LazyColumn(Modifier.weight(1f).fillMaxWidth(), state = st, verticalArrangement = Arrangement.spacedBy(6.dp)) {
            if (log.isEmpty()) item {
                Text(if (s.id.isBlank()) tr("Scrivi a {} cosa deve fare nel progetto {}: parte appena mandi il messaggio.", label, folderName)
                    else tr("Carico la sessione…"), color = th.inkSoft, fontSize = 13.sp, modifier = Modifier.padding(vertical = 12.dp))
            }
            items(log) { e -> Bubble(e) }
            item {
                val j = job
                if (j != null && (j.status == "working" || j.status == "starting") && j.pending == null)
                    Text(tr("{} lavora…", j.label), color = th.inkSoft, fontSize = 12.sp, fontStyle = FontStyle.Italic,
                        modifier = Modifier.padding(vertical = 4.dp))
            }
        }
        job?.let { PermissionRow(it) { m -> err = m } }
        if (err.isNotBlank()) Text(err, color = Color(0xFFD9364B), fontSize = 12.sp, modifier = Modifier.padding(top = 4.dp))
        // ---------- scrivi
        if (job?.status != "stopped") Row(Modifier.fillMaxWidth().padding(vertical = 8.dp).clip(RoundedCornerShape(26.dp))
            .background(if (th.dark) Color(0xFF22262C) else Color.White).padding(4.dp), verticalAlignment = Alignment.CenterVertically) {
            TextField(text, { text = it }, placeholder = {
                Text(if (job?.status == "question") tr("Rispondi a {}", job?.label ?: label) else tr("Scrivi a {}", job?.label ?: label), color = th.inkSoft)
            }, modifier = Modifier.weight(1f).heightIn(min = 52.dp, max = 160.dp),
                colors = TextFieldDefaults.colors(focusedContainerColor = Color.Transparent, unfocusedContainerColor = Color.Transparent,
                    focusedIndicatorColor = Color.Transparent, unfocusedIndicatorColor = Color.Transparent,
                    focusedTextColor = th.ink, unfocusedTextColor = th.ink, cursorColor = Look.led))
            if (text.isNotBlank()) Icon(Icons.AutoMirrored.Filled.Send, tr("Manda"), tint = Color(0xFF0B1015),
                modifier = Modifier.size(44.dp).clip(CircleShape).background(if (sending) Look.led.copy(alpha = .5f) else Look.led)
                    .clickable { send() }.padding(11.dp))
        } else Text(tr("Sessione fermata."), color = th.inkSoft, fontSize = 13.sp, modifier = Modifier.padding(vertical = 12.dp))
    }
}

/** Una voce della sessione: i tuoi messaggi a destra, quelli dell'agente a sinistra, i passi in piccolo. */
@Composable
private fun Bubble(e: AgentsApi.Entry) {
    val th = Look.theme
    when (e.t) {
        "you" -> Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.CenterEnd) {
            Text(e.text, color = Color(0xFF0B1015), fontSize = 15.sp, modifier = Modifier.widthIn(max = 320.dp)
                .clip(RoundedCornerShape(18.dp)).background(Look.led).padding(horizontal = 14.dp, vertical = 10.dp))
        }
        "agent" -> SelectionContainer {
            Text(e.text, color = th.ink, fontSize = 15.sp, modifier = Modifier.widthIn(max = 340.dp)
                .clip(RoundedCornerShape(18.dp)).background(chipColor()).padding(horizontal = 14.dp, vertical = 10.dp))
        }
        "tool" -> if (e.text.isNotBlank()) Text((if (e.status == "failed") "✗ " else "▸ ") + e.text,
            color = if (e.status == "failed") Color(0xFFD9364B) else th.inkSoft, fontSize = 12.sp, fontFamily = FontFamily.Monospace,
            maxLines = 2, modifier = Modifier.padding(start = 6.dp))
        "perm" -> Text("🔑 " + e.text, color = th.inkSoft, fontSize = 12.sp, maxLines = 2, modifier = Modifier.padding(start = 6.dp))
        else -> if (e.text.isNotBlank()) Text(e.text, color = th.inkSoft, fontSize = 12.sp, fontStyle = FontStyle.Italic,
            maxLines = 3, modifier = Modifier.padding(start = 6.dp))
    }
}
