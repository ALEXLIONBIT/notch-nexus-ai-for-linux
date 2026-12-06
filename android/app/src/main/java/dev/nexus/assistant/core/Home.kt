package dev.nexus.assistant.core

/**
 * I tuoi PC visti dal telefono: gli indirizzi di casa o in Tailscale dei cervelli (di qualsiasi tipo: Ollama, NEXUS,
 * anche la API key del PC che è "compatibile OpenAI" e finisce con /v1) e dei server di immagini e video.
 * NEXUS (o il proxy della chiave) risponde all'indirizzo senza /v1: lì ci sono /nexus/warp, /nexus/agents, /nexus/media.
 * Lo usano WARP, Agenti e Montaggi, così trovano tutti gli stessi PC.
 */
object Home {
    /** Un PC possibile: id (del cervello o "url:…"), nome, indirizzo senza /v1, chiave. */
    data class Pc(val id: String, val name: String, val url: String, val key: String)

    /** Indirizzi di casa: rete Tailscale, rete locale o nome senza dominio (non i servizi cloud come OpenAI). */
    fun isHome(url: String): Boolean {
        val h = runCatching { java.net.URI(url.trim()).host }.getOrNull()?.lowercase() ?: return false
        if (h == "127.0.0.1" || h == "localhost") return false
        if (Ts.isTailnet(h) || !h.contains('.') || h.endsWith(".local") || h.endsWith(".lan") || h.endsWith(".home")) return true
        val p = h.split(".").mapNotNull { it.toIntOrNull() }
        return p.size == 4 && (p[0] == 10 || (p[0] == 172 && p[1] in 16..31) || (p[0] == 192 && p[1] == 168))
    }

    fun base(u: String) = u.trim().trimEnd('/').removeSuffix("/v1")

    /** Dove potrebbe esserci un tuo PC, senza doppioni. */
    fun candidates(): List<Pc> {
        val out = Prefs.providers.filter { it.baseUrl.isNotBlank() && !LocalOllama.isLocal(it) && isHome(it.baseUrl) }
            .map { Pc(it.id, it.name.ifBlank { it.baseUrl }, base(it.baseUrl), it.apiKey) }.toMutableList()
        if (Prefs.vidUrl.isNotBlank() && isHome(Prefs.vidUrl))
            out += Pc("url:" + base(Prefs.vidUrl), base(Prefs.vidUrl), base(Prefs.vidUrl), Prefs.vidKey.ifBlank { Images.brainFor(Prefs.vidUrl)?.apiKey ?: "" })
        if (Prefs.imageUrl.isNotBlank() && isHome(Prefs.imageUrl))
            out += Pc("url:" + base(Prefs.imageUrl), base(Prefs.imageUrl), base(Prefs.imageUrl), Images.brainFor(Prefs.imageUrl)?.apiKey ?: "")
        return out.distinctBy { it.url }
    }
}
