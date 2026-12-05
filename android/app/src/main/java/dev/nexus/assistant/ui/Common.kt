package dev.nexus.assistant.ui

import dev.nexus.assistant.core.tr

import android.content.Intent
import android.graphics.BitmapFactory
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.core.content.FileProvider
import java.io.File
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.Send
import androidx.compose.material.icons.filled.Mic
import androidx.compose.material.icons.filled.Stop
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.material3.TextField
import androidx.compose.material3.TextFieldDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.nexus.assistant.core.Core

/** Sottotitoli karaoke: le parole si accendono mentre NEXUS le dice. */
@Composable
fun Subtitle(lit: Color, dim: Color, style: TextStyle, modifier: Modifier = Modifier) {
    val s = Core.sayText
    val cut = (s.length * Core.sayProgress.coerceIn(0f, 1f)).toInt()
    val end = if (Core.sayProgress <= 0.001f) 0 else s.indexOf(' ', cut).let { if (it < 0) s.length else it }
    Text(buildAnnotatedString {
        withStyle(SpanStyle(color = lit)) { append(s.substring(0, end.coerceIn(0, s.length))) }
        withStyle(SpanStyle(color = dim)) { append(s.substring(end.coerceIn(0, s.length))) }
    }, style = style, modifier = modifier)
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun Chips(options: List<String>, labels: List<String> = options, current: String, onPick: (String) -> Unit) {
    val th = Look.theme
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        options.forEachIndexed { i, o ->
            val on = o == current
            Text(labels.getOrElse(i) { o }, color = if (on) (if (th.dark) Color(0xFF16181C) else Color.White) else th.ink,
                fontSize = 14.sp, fontWeight = FontWeight.SemiBold,
                modifier = Modifier.clip(RoundedCornerShape(50)).background(if (on) th.ink else chipColor())
                    .clickable { onPick(o) }.padding(horizontal = 14.dp, vertical = 9.dp))
        }
    }
}

fun chipColor() = if (Look.theme.dark) Color(0xFF2A2F36) else Color(0xFFEEF1F4)

/** Barra in basso: microfono/stop + scrivi un comando. */
@Composable
fun AskBar(modifier: Modifier = Modifier) {
    // il microfono senza permesso: lo chiede e poi ascolta
    val micPerm = androidx.activity.compose.rememberLauncherForActivityResult(
        androidx.activity.result.contract.ActivityResultContracts.RequestPermission()) { ok ->
        if (ok) Core.listen() else Core.detail = tr("Microfono negato: Impostazioni → App → NEXUS → Autorizzazioni → Microfono")
    }
    androidx.compose.runtime.LaunchedEffect(Core.micAsk) { if (Core.micAsk > 0) micPerm.launch(android.Manifest.permission.RECORD_AUDIO) }
    val th = Look.theme
    var text by remember { mutableStateOf("") }
    val busy = Core.state != "idle" && Core.state != "error"
    Row(modifier.fillMaxWidth().clip(RoundedCornerShape(30.dp)).background(if (th.dark) Color(0xFF22262C) else Color.White)
        .padding(6.dp), verticalAlignment = Alignment.CenterVertically) {
        Icon(if (busy) Icons.Filled.Stop else Icons.Filled.Mic, contentDescription = if (busy) tr("Ferma") else tr("Parla"),
            tint = Color.White, modifier = Modifier.size(48.dp).clip(CircleShape)
                .background(if (busy) Color(0xFFD9364B) else if (th.dark) Color(0xFF3A404A) else Color(0xFF1F242B))
                .clickable { if (busy) Core.stopAll() else Core.listen() }.padding(12.dp))
        TextField(text, { text = it }, placeholder = { Text(tr("Chiedi qualcosa…"), color = th.inkSoft) },
            singleLine = true, modifier = Modifier.weight(1f).height(54.dp),
            colors = TextFieldDefaults.colors(focusedContainerColor = Color.Transparent, unfocusedContainerColor = Color.Transparent,
                focusedIndicatorColor = Color.Transparent, unfocusedIndicatorColor = Color.Transparent,
                focusedTextColor = th.ink, unfocusedTextColor = th.ink, cursorColor = Look.led),
            keyboardOptions = KeyboardOptions(imeAction = ImeAction.Send),
            keyboardActions = KeyboardActions(onSend = { if (text.isNotBlank()) { Core.ask(text.trim()); text = "" } }))
        if (text.isNotBlank()) Icon(Icons.AutoMirrored.Filled.Send, tr("Invia"), tint = Color(0xFF0B1015),
            modifier = Modifier.size(44.dp).clip(CircleShape).background(Look.led).clickable { Core.ask(text.trim()); text = "" }.padding(11.dp))
    }
}

@Composable
fun StatusLine(modifier: Modifier = Modifier) {
    Row(modifier, verticalAlignment = Alignment.CenterVertically) {
        androidx.compose.foundation.layout.Box(Modifier.size(9.dp).clip(CircleShape).background(Look.stateColor))
        Text("  " + Look.statusText, color = Look.theme.inkSoft, fontSize = 15.sp, fontWeight = FontWeight.Medium)
    }
}


/** Immagine creata da NEXUS: tocca per aprirla. */
@Composable
fun GeneratedImage(path: String, modifier: Modifier = Modifier) {
    val ctx = LocalContext.current
    val bmp = remember(path) { BitmapFactory.decodeFile(path)?.asImageBitmap() }
    if (bmp != null) Image(bmp, tr("Immagine creata"), modifier.clip(RoundedCornerShape(18.dp)).clickable {
        val uri = FileProvider.getUriForFile(ctx, ctx.packageName + ".files", File(path))
        ctx.startActivity(Intent(Intent.ACTION_VIEW).setDataAndType(uri, "image/png")
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK))
    }, contentScale = ContentScale.Fit)
}


/** Video creato da NEXUS: anteprima (un fotogramma) con ▶, tocca per guardarlo. */
@Composable
fun GeneratedVideo(path: String, modifier: Modifier = Modifier) {
    val ctx = LocalContext.current
    val bmp = remember(path) {
        runCatching {
            val r = android.media.MediaMetadataRetriever()
            try { r.setDataSource(path); r.getFrameAtTime(1_000_000)?.asImageBitmap() } finally { r.release() }
        }.getOrNull()
    }
    if (!File(path).isFile) return
    androidx.compose.foundation.layout.Box(modifier.clip(RoundedCornerShape(18.dp)).background(Color(0xFF11161C))
        .clickable { runCatching { dev.nexus.assistant.core.Videos.open(ctx, path) } }, contentAlignment = Alignment.Center) {
        if (bmp != null) Image(bmp, tr("Video creato"), Modifier.fillMaxWidth(), contentScale = ContentScale.Fit)
        else androidx.compose.foundation.layout.Spacer(Modifier.fillMaxWidth().size(160.dp))
        Text("▶", color = Color.White, fontSize = 30.sp, modifier = Modifier.clip(CircleShape).background(Color(0x99000000))
            .padding(horizontal = 18.dp, vertical = 8.dp))
    }
}


/** Conferma (modalità manuale): Sì / No. */
@Composable
fun ConfirmBar(modifier: Modifier = Modifier) {
    if (Core.confirmText.isEmpty()) return
    Row(modifier.fillMaxWidth().clip(RoundedCornerShape(18.dp)).background(Color(0xFFFFC861)).padding(12.dp),
        verticalAlignment = Alignment.CenterVertically) {
        Text(Core.confirmText, color = Color(0xFF1A1306), fontWeight = FontWeight.Bold, fontSize = 14.sp, modifier = Modifier.weight(1f))
        Text(tr("Sì"), color = Color.White, fontWeight = FontWeight.Bold, modifier = Modifier.padding(start = 8.dp)
            .clip(RoundedCornerShape(50)).background(Color(0xFF1F242B)).clickable { Core.answerConfirm(true) }.padding(horizontal = 16.dp, vertical = 8.dp))
        Text(tr("No"), color = Color(0xFF1A1306), fontWeight = FontWeight.Bold, modifier = Modifier.padding(start = 6.dp)
            .clip(RoundedCornerShape(50)).clickable { Core.answerConfirm(false) }.padding(horizontal = 12.dp, vertical = 8.dp))
    }
}

/** Interruttore Automode / Manuale. */
@Composable
fun ModeChip(modifier: Modifier = Modifier) {
    val auto = dev.nexus.assistant.core.Prefs.autoMode
    Text(if (auto) tr("⚡ Auto") else tr("Manuale"), fontSize = 13.sp, fontWeight = FontWeight.Bold,
        color = if (auto) Color(0xFF1A1306) else Look.theme.ink,
        modifier = modifier.clip(RoundedCornerShape(50)).background(if (auto) Color(0xFFFFC861) else chipColor())
            .clickable { dev.nexus.assistant.core.Prefs.autoMode = !auto; dev.nexus.assistant.core.Prefs.save() }
            .padding(horizontal = 14.dp, vertical = 7.dp))
}
