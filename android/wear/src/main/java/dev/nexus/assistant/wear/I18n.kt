package dev.nexus.assistant.wear

import android.content.Context
import org.json.JSONObject
import java.util.Locale

/** Lingua dell'app: quella del sistema. L'assistente parla, ascolta e risponde in it/en/es/fr/de/pt;
 *  le scritte sono in italiano o in inglese (per tutte le altre lingue: inglese).
 *  Il dizionario (testo italiano → inglese) è lo stesso del PC: ui/qml/i18n/en.json, incluso come asset. */
object L {
    private val SPEECH = mapOf(
        "it" to ("italiano" to "it-IT"), "en" to ("English" to "en-US"), "es" to ("español" to "es-ES"),
        "fr" to ("français" to "fr-FR"), "de" to ("Deutsch" to "de-DE"), "pt" to ("português" to "pt-BR"),
    )
    /** lingua in cui parla e ascolta (it, en, es, fr, de, pt) */
    val speech: String get() = Locale.getDefault().language.let { if (it in SPEECH) it else "en" }
    /** lingua delle scritte: it o en */
    val ui: String get() = if (speech == "it") "it" else "en"
    /** nome della lingua da dire al modello */
    val name: String get() = SPEECH.getValue(speech).first
    /** tag BCP-47 per riconoscimento vocale, voce e date (es. it-IT) */
    val tag: String get() = SPEECH.getValue(speech).second
    val locale: Locale get() = Locale.forLanguageTag(tag)

    @Volatile private var dict: Map<String, String> = emptyMap()
    @Volatile private var patterns: List<Pair<Regex, String>> = emptyList()

    fun init(ctx: Context) {
        if (ui == "it" || dict.isNotEmpty()) return
        runCatching {
            val o = JSONObject(ctx.assets.open("en.json").bufferedReader().use { it.readText() })
            val m = HashMap<String, String>()
            for (k in o.keys()) m[k] = o.getString(k)
            dict = m
            patterns = m.filterKeys { "{}" in it }.map { (k, v) ->
                Regex("^" + k.split("{}").joinToString("(.+?)") { Regex.escape(it) } + "$", RegexOption.DOT_MATCHES_ALL) to v
            }
        }
    }

    fun t(s: String, depth: Int = 0): String {
        if (ui == "it" || s.isEmpty() || depth > 3) return s
        dict[s]?.let { return it }
        for ((rx, dst) in patterns) {
            val m = rx.matchEntire(s) ?: continue
            var out = dst
            for (g in m.groupValues.drop(1)) out = out.replaceFirst("{}", t(g, depth + 1))
            return out
        }
        return s
    }
}

/** Scritta nella lingua dell'app; i {} si riempiono con args nell'ordine. */
fun tr(s: String, vararg args: Any?): String {
    var out = L.t(s)
    for (a in args) out = out.replaceFirst("{}", a?.toString() ?: "")
    return out
}
