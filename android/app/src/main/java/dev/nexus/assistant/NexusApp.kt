package dev.nexus.assistant

import dev.nexus.assistant.core.L

import android.app.Application
import dev.nexus.assistant.core.Core
import dev.nexus.assistant.core.Prefs

class NexusApp : Application() {
    override fun onCreate() {
        super.onCreate()
        L.init(this)                        // scritte nella lingua del sistema
        Prefs.init(this)
        dev.nexus.assistant.core.Llm.appContext = this
        Core.init(this)
        Core.warmup()
        dev.nexus.assistant.core.Videos.resume(this)          // video che erano in preparazione sul server: li riprende
        dev.nexus.assistant.core.LocalOllama.autoStart(this)   // "Ollama sul telefono": parte se c'è un modello locale
        if (Prefs.tailscale) dev.nexus.assistant.core.Ts.start(this, "nexus-telefono")
    }
}
