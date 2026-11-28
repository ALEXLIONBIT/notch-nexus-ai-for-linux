package dev.nexus.assistant.wear

import android.app.Application

class WearApp : Application() {
    override fun onCreate() {
        super.onCreate()
        L.init(this)                        // scritte nella lingua del sistema
        Prefs.init(this)
        Llm.appContext = this
        Core.init(this)
        Core.warmup()
        if (Prefs.tailscale) Ts.start(this, "nexus-orologio")
    }
}
