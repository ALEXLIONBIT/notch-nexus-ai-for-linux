import QtQuick
import QtCore

// Stato condiviso tra notch e casco + palette, alimentato dagli eventi del backend.
Item {
    id: store
    property string st: "loading"
    property string detail: "Mi sto accendendo"
    property string transcript: ""
    property string reply: ""
    property real level: 0
    property string image: ""
    property string confirmId: ""
    property string confirmText: ""
    property var config: ({})
    property var browsers: []            // [{id, name}] trovati dal backend
    property var presets: ({})           // tipi di provider (Ollama, OpenAI, Groq…)
    property var providerModels: []      // modelli caricati dal provider in modifica
    property var imageModels: []         // modelli di immagini trovati (Personalizza → Immagini)
    property string imageModelsMsg: ""
    property var videoModels: []         // modelli video trovati (Personalizza → Video)
    property string videoModelsMsg: ""
    property string providerMsg: ""
    property var update: ({ current: "", behind: 0, news: [], error: "" })
    // aggiornamenti di quello che sta attorno a NEXUS (Ollama, modelli, programmi del sistema)
    property var deps: ({ items: [], checking: false, working: "", text: "", pct: -1, error: "" })
    // Personalizza → Modelli (Ollama del cervello attivo)
    property var models: ({ target: "", url: "", current: "", installed: [], error: "" })
    property var modelResults: []
    property string modelSource: "ollama"     // dove cercare: ollama.com o Hugging Face (GGUF)
    property var modelTags: ({})              // nome → {items, error, loading}: le quantizzazioni di un modello
    // chat salvate
    property bool chatOpen: false
    property string chatId: ""
    property string chatTitle: ""
    property var chatMessages: []
    property var chatList: []
    property string chatQuery: ""
    property real vramGb: 0
    property bool modelSearching: false
    property var modelProgress: ({ name: "", text: "", pct: -1, done: true, error: "" })
    property bool providerOk: true
    property string platform: Qt.platform.os === "windows" ? "windows" : "linux"
    property string appVersion: ""
    property var setup: ({ text: "", pct: -1, done: false, error: "", working: false })
    property var perms: ({ uinput: true, mic: true, ocr: true, pkexec: true, text: "", ok: true })
    property bool permsSeen: false
    property var browserMcp: ({ state: "off", browser: "", text: "" })
    property var wakeVoice: ({ ready: false, step: 0, text: "" })   // la tua voce come parola di attivazione       // primo avvio su Linux: passo tr.t("Permessi") già visto
    property var agents: []             // agenti di programmazione: {id, label, folder, status, pending, last…}
    property var agentSteps: ({})        // id → ultimo passo dell'agente
    readonly property bool agentAsks: agents.some(a => !!a.pending)
    property var tasks: []              // compiti in corso (più di uno insieme): {id, text, desktop, step, waiting}
    property int curDesktop: 0
    property string toastText: ""
    property var tailscale: ({ installed: false, state: "", ip: "", name: "", text: "", error: "", working: false })
    // WARP per chi usa questo PC come exit node Tailscale (Personalizza → Tailscale)
    property var warp: ({ os: "", tailscale: false, name: "", exit: false, advertised: false, installed: false, ready: false,
                          on: false, connected: false, self: false, warp: "", ip: "", loc: "", text: "", error: "", working: false })
    // gli altri PC della rete dove si può accendere WARP (Personalizza → Tailscale → WARP → Dove)
    property var warpPeers: ({ items: [], searching: false, working: "", error: "" })
    property bool connected: nexus.connected
    onConnectedChanged: if (connected) { send("deps_get"); send("look", { look: look }) }
    // la faccina scelta, per chi la disegna fuori da qui (la pillola nella barra di GNOME)
    readonly property var look: ({ led: led.toString(), accent: accentColor.toString(), eyeStyle: eyeStyle,
        mouthStyle: mouthStyle, dotShape: dotShape, customEye: customEye, customMouth: customMouth, palette: ledPalette })
    onLookChanged: if (connected) send("look", { look: look })
    property bool fullscreen: false
    property bool settingsOpen: false
    property bool happy: false
    property alias steps: stepsModel

    // ---- sottotitoli in diretta ----
    property string sayText: ""
    property real sayDur: 0
    property double sayStart: 0
    property real sayProgress: 0
    readonly property bool saying: sayText !== "" && sayProgress < 1.05
    Timer {
        interval: 40; repeat: true; running: store.sayText !== ""
        onTriggered: store.sayProgress = store.sayDur > 0 ? (Date.now() - store.sayStart) / 1000 / store.sayDur : 1
    }
    Timer { id: sayClear; interval: 2500; onTriggered: store.sayText = "" }
    Timer { id: happyOff; interval: 2200; onTriggered: store.happy = false }

    // ---- personalizzazione (salvata in ~/.config/nexus/nexus-ui.conf) ----
    property alias theme: prefs.theme
    property alias led: prefs.led
    property alias eyeStyle: prefs.eyeStyle
    property alias mouthStyle: prefs.mouthStyle
    property alias dotShape: prefs.dotShape
    property alias helmetShape: prefs.helmetShape
    property alias antenna: prefs.antenna
    property alias ears: prefs.ears
    property alias glowAmount: prefs.glowAmount
    property alias customEye: prefs.customEye
    property alias customMouth: prefs.customMouth
    property alias accent: prefs.accent
    property alias shellCustom: prefs.shellCustom
    property alias bgCustom: prefs.bgCustom
    property alias paletteStr: prefs.palette
    // tavolozza per disegnare: indice 1 = colore principale, 2..8 = colori extra
    readonly property var ledPalette: paletteStr.split(",")
    function paletteColor(i) { return i <= 1 ? led : (ledPalette[i - 2] || led) }
    function setPaletteColor(i, c) {
        var p = ledPalette.slice(); p[i - 2] = c.toString(); paletteStr = p.join(",")
    }
    property bool editorOpen: false
    property bool setupWantsProvider: false
    property bool providerEditorRequest: false
    readonly property int eyeCols: 9
    readonly property int eyeRows: 9
    readonly property int mouthCols: 15
    readonly property int mouthRows: 5
    Settings {
        id: prefs
        category: "look"
        property string theme: "perla"         // perla | grafite | oled | natale | halloween | plasma
        property color led: "#9be7ff"
        property string eyeStyle: "tondi"      // tondi | quadrati | linee | triangoli | cuori | disegnati
        property string mouthStyle: "sorriso"  // sorriso | linea | zigzag | o | disegnata
        property string dotShape: "tondi"      // tondi | quadrati
        property string helmetShape: "capsula" // capsula | tondo | tv | cubo
        property string antenna: "nessuna"     // nessuna | una | due
        property bool ears: true
        property real glowAmount: 0.6
        property color accent: "#00000000"       // colore secondario (trasparente = come il principale)
        property color shellCustom: "#00000000"  // colore del guscio (trasparente = quello del tema)
        property color bgCustom: "#00000000"     // colore dello sfondo (trasparente = quello del tema)
        property string palette: "#ff5a6e,#ffc861,#8cf5c8,#ff9fd8,#b9a6ff,#ffffff,#3daee9"
        // occhio 9x9 e bocca 15x5 disegnati a mano: "1" acceso, "0" spento
        property string customEye: "000111000001111100011111110111111111111111111111111111011111110001111100000111000"
        property string customMouth: "000000000000000100000000000001010000000000010001110000011100000001111100000"
    }

    // ---- temi ----
    readonly property var themes: ({
        perla:     { name: tr.t("Perla"),     dark: false, bg: "#e9ecef", bgDeep: "#d3d9df", glow: "#fbfcfd",
                     shellTop: "#ffffff", shellMid: "#f6f7f8", shellBot: "#dfe3e8", shellLine: "#00000000",
                     shadow: "#8a96a3", shadowOp: 0.45, ink: "#1f242b", inkSoft: "#6b7581",
                     led: "#9be7ff", ledOff: "#141a22", glass: "#07090d", font: "Manrope", deco: "" },
        grafite:   { name: tr.t("Grafite"),   dark: true, bg: "#16181c", bgDeep: "#0d0f12", glow: "#22262d",
                     shellTop: "#3a3f48", shellMid: "#2a2e35", shellBot: "#202329", shellLine: "#00000000",
                     shadow: "#000000", shadowOp: 0.8, ink: "#eef1f4", inkSoft: "#8d96a1",
                     led: "#9be7ff", ledOff: "#141a22", glass: "#07090d", font: "Manrope", deco: "" },
        oled:      { name: tr.t("OLED"),      dark: true, bg: "#000000", bgDeep: "#000000", glow: "#000000",
                     shellTop: "#0a0a0a", shellMid: "#050505", shellBot: "#000000", shellLine: "#262626",
                     shadow: "#000000", shadowOp: 0.0, ink: "#ffffff", inkSoft: "#5c5c5c",
                     led: "#ffffff", ledOff: "#0a0a0a", glass: "#000000", font: "Manrope", deco: "" },
        natale:    { name: tr.t("Natale"),    dark: true, bg: "#0f2a1f", bgDeep: "#06150e", glow: "#1d4a35",
                     shellTop: "#ffffff", shellMid: "#f4f0e8", shellBot: "#d8cfbf", shellLine: "#00000000",
                     shadow: "#000000", shadowOp: 0.55, ink: "#fff6e6", inkSoft: "#9fbfae",
                     led: "#ffd27a", ledOff: "#1a1410", glass: "#0a0806", font: "Manrope", deco: "natale" },
        halloween: { name: tr.t("Halloween"), dark: true, bg: "#170c24", bgDeep: "#090510", glow: "#2e1846",
                     shellTop: "#ffab4a", shellMid: "#f07a1a", shellBot: "#a8470a", shellLine: "#00000000",
                     shadow: "#000000", shadowOp: 0.7, ink: "#ffe8d2", inkSoft: "#a08cb6",
                     led: "#ffb02e", ledOff: "#1c0f06", glass: "#0d0603", font: "Manrope", deco: "halloween" },
        plasma:    { name: tr.t("KDE Plasma"), dark: true, bg: "#1b1e20", bgDeep: "#141618", glow: "#2a2e32",
                     shellTop: "#4d5257", shellMid: "#31363b", shellBot: "#232629", shellLine: "#3daee9",
                     shadow: "#000000", shadowOp: 0.6, ink: "#fcfcfc", inkSoft: "#a1a9b1",
                     led: "#3daee9", ledOff: "#16191b", glass: "#0b0d0e", font: "Noto Sans", deco: "" }
    })
    readonly property var th: themes[theme] || themes.perla
    function applyTheme(name) {
        theme = name
        var t = themes[name]
        led = t.led
        if (name === "halloween") { eyeStyle = "triangoli"; mouthStyle = "zigzag" }
        else if (eyeStyle === "triangoli" && mouthStyle === "zigzag") { eyeStyle = "tondi"; mouthStyle = "sorriso" }
    }

    readonly property bool dark: th.dark
    readonly property bool hasShell: shellCustom.a > 0
    readonly property bool hasBg: bgCustom.a > 0
    readonly property color accentColor: accent.a > 0 ? accent : led
    readonly property color bg: hasBg ? bgCustom : th.bg
    readonly property color bgDeep: hasBg ? Qt.darker(bgCustom, 1.35) : th.bgDeep
    readonly property color bgGlow: hasBg ? Qt.lighter(bgCustom, 1.25) : th.glow
    readonly property color shellTop: hasShell ? Qt.lighter(shellCustom, 1.22) : th.shellTop
    readonly property color shellMid: hasShell ? shellCustom : th.shellMid
    readonly property color shellBot: hasShell ? Qt.darker(shellCustom, 1.35) : th.shellBot
    readonly property color shellColor: shellMid
    readonly property color shellEdge: shellTop
    readonly property color shellShadow: th.shadow
    readonly property color ink: th.ink
    readonly property color inkSoft: th.inkSoft
    readonly property color glass: th.glass
    readonly property color ledOff: th.ledOff
    readonly property color listenRed: "#ff5a6e"
    readonly property color thinkAmber: "#ffc861"
    readonly property color stateColor: st === "error" ? listenRed
                                      : st === "listening" ? listenRed
                                      : (st === "thinking" || st === "acting") ? thinkAmber : accentColor

    readonly property string statusText: !connected ? tr.t("Non trovo il cervello, riprovo…")
        : st === "listening" ? tr.t("Ti ascolto")
        : st === "thinking" ? (detail === "Trascrivo…" ? tr.t("Ho capito, un attimo") : tr.t("Ci penso"))
        : st === "acting" ? (detail || tr.t("Lo faccio"))
        : st === "speaking" ? tr.t("Sto parlando")
        : st === "loading" ? (detail || tr.t("Mi sto accendendo"))
        : st === "error" ? (detail || tr.t("Qualcosa è andato storto"))
        : (detail || tr.t("Pronto"))

    ListModel { id: stepsModel }

    function send(t, d) { nexus.send(t, d || {}) }
    // Ctrl+V nella chat: file o immagine negli appunti → allegati (lista vuota = solo testo, incolla normale)
    function pasteFiles() { return clip.pasteFiles() }
    function copy(t) { clip.copy(t); toast(tr.t("Copiato")) }
    function toast(t) { toastText = t; toastOff.interval = 1600; toastOff.restart() }
    Timer { id: toastOff; interval: 1600; onTriggered: store.toastText = "" }

    FontLoader { id: dotoFont; source: Qt.resolvedUrl("../fonts/Doto.ttf") }
    readonly property string dotFamily: dotoFont.status === FontLoader.Ready ? dotoFont.font.family : "monospace"
    readonly property string sansFamily: th.font     // Manrope (pesi statici caricati da app.py) o Noto Sans

    // "app.py --face" apre subito il casco a schermo intero
    Component.onCompleted: {
        var a = Qt.application.arguments
        if (a.indexOf("--face") >= 0) fullscreen = true
        if (a.indexOf("--settings") >= 0) settingsOpen = true
        if (a.indexOf("--editor") >= 0) editorOpen = true
        if (a.indexOf("--provider-editor") >= 0) { settingsOpen = true; providerEditorRequest = true }
    }

    Connections {
        target: nexus
        function onEvent(type, d) {
            switch (type) {
            case "state":
                store.st = d.state; store.detail = d.detail || ""
                break
            case "level": store.level = d.v; break
            case "ui":
                if (d.open === "chat") store.chatOpen = true
                else if (d.open === "face") store.fullscreen = true
                break
            case "transcript": store.transcript = d.text; break
            case "reply": store.reply = d.text; break
            case "say":
                sayClear.stop()
                if (!d.text) { store.sayText = ""; break }
                store.sayText = d.text; store.sayDur = d.dur
                store.sayStart = Date.now(); store.sayProgress = 0
                if (d.last) { sayClear.interval = d.dur * 1000 + 2500; sayClear.restart() }
                break
            case "step":
                stepsModel.append({ icon: d.icon, text: d.text })
                while (stepsModel.count > 5) stepsModel.remove(0)
                break
            case "image": store.image = "file:///" + d.path.replace(/\\/g, "/").replace(/^\/+/, "") + tr.t("?t=") + Date.now(); break
            case "agents": store.agents = d.list || []; break
            case "agent_step": { const m = Object.assign({}, store.agentSteps); m[d.id] = d.text; store.agentSteps = m; break }
            case "tasks": store.tasks = d.list || []; store.curDesktop = d.current || 0; break
            case "tailscale": store.tailscale = d; break
            case "warp": store.warp = d; break
            case "warp_peers": store.warpPeers = d; break
            case "perms": store.perms = d; break
            case "wake_voice": store.wakeVoice = d; break
            case "browser_mcp": store.browserMcp = d; break
            case "platform": store.platform = d.os; store.appVersion = d.version || ""; break
            case "setup_status":
                store.setup = { text: d.text, pct: d.pct, done: d.done, error: d.error, working: !d.done && !d.error }
                if (d.done && store.setupWantsProvider) { store.settingsOpen = true; store.providerEditorRequest = true; store.fullscreen = true }
                break
            case "confirm": store.confirmId = d.id || ""; store.confirmText = d.text || ""; break
            case "config": store.config = d.config; break
            case "browsers": store.browsers = d.list; break
            case "presets": store.presets = d.presets; break
            case "update_status": store.update = d; break
            case "deps_status": store.deps = d; break
            case "toast": store.toastText = d.text || ""; toastOff.interval = 4000; toastOff.restart(); break
            case "chat": store.chatId = d.id; store.chatTitle = d.title; store.chatMessages = d.messages; break
            case "chat_message":
                if (d.id !== store.chatId) { store.chatId = d.id; store.chatMessages = [] }
                store.chatTitle = d.title
                store.chatMessages = store.chatMessages.concat([{ role: d.role, text: d.text, time: Date.now() / 1000 }])
                if (store.chatOpen) store.send("chats_list", { query: store.chatQuery })
                break
            case "chats": store.chatList = d.list; break
            case "models": store.models = d; break
            case "models_search": store.modelResults = d.results; store.vramGb = d.vram_gb; store.modelSearching = false; break
            case "model_progress": store.modelProgress = d; break
            case "model_tags": {
                const m = Object.assign({}, store.modelTags)
                m[d.name] = { items: d.items || [], error: d.error || "", loading: false }
                store.modelTags = m
                break
            }
            case "image_models": store.imageModels = d.models; store.imageModelsMsg = d.error ? d.error : (d.models.length ? "" : tr.t("Nessun modello di immagini trovato: scrivi il nome a mano")); break
            case "video_models": store.videoModels = d.models; store.videoModelsMsg = d.error ? d.error : (d.models.length ? "" : tr.t("Nessun modello video trovato: scrivi il nome a mano")); break
            case "provider_models": store.providerModels = d.models; store.providerMsg = d.models.length + tr.t(" modelli trovati"); store.providerOk = true; break
            case "provider_result": store.providerMsg = d.text; store.providerOk = d.ok; break
            case "session":
                if (d.start) {
                    stepsModel.clear(); store.transcript = ""; store.reply = ""; store.image = ""
                    store.happy = false
                } else if (store.reply !== "" && store.st !== "error") {
                    store.happy = true; happyOff.restart()
                }
                break
            }
        }
    }
}
