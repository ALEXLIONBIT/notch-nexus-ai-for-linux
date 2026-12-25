import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Effects

// Pannello "Personalizza": tema, colori, forma, occhi, bocca, editor di disegno, voce.
Rectangle {
    id: panel
    required property var store
    readonly property var s: store
    readonly property var cfg: s.config
    radius: 26
    color: s.dark ? "#1f2328" : "#ffffff"
    layer.enabled: true
    layer.effect: MultiEffect { shadowEnabled: true; shadowColor: "#000000"; shadowOpacity: 0.35; shadowBlur: 1; blurMax: 48; shadowVerticalOffset: 12; shadowHorizontalOffset: 0 }

    function sendCfg(k, v) { var o = {}; o[k] = v; s.send("config", { config: o }) }
    readonly property color chip: s.dark ? "#2a2f36" : "#eef1f4"
    readonly property color chipOn: s.dark ? "#444b55" : "#ffffff"

    // quale colore si sta modificando: "led" | "accent" | "shell" | "bg"
    property string editing: ""
    property bool providerOpen: false
    // WARP: dove accenderlo ("local" = questo PC, altrimenti l'id di un altro PC) e se far passare anche il PC
    property string warpTarget: "local"
    property bool warpSelfWant: !!s.warp.self
    readonly property bool warpLocal: warpTarget === "local"
    readonly property var wt: warpLocal ? s.warp : ((s.warpPeers.items || []).find(p => p.id === warpTarget) || ({}))
    readonly property bool warpBusy: warpLocal ? !!s.warp.working : s.warpPeers.working === warpTarget
    readonly property string warpError: warpLocal ? (s.warp.error || "") : (s.warpPeers.error || "")

    component Heading: Text {
        color: panel.s.inkSoft
        font { family: panel.s.sansFamily; pixelSize: 13; weight: Font.DemiBold }
        Layout.topMargin: 8
    }
    component Section: Text {
        color: panel.s.ink
        font { family: panel.s.sansFamily; pixelSize: 18; weight: Font.ExtraBold }
        Layout.topMargin: 18
    }
    component Chips: Flow {
        id: chips
        property var options: []
        property var labels: options
        property string current: ""
        signal picked(string v)
        Layout.preferredWidth: col.width; Layout.maximumWidth: col.width
        spacing: 8
        Repeater {
            model: chips.options
            Rectangle {
                width: lbl.implicitWidth + 28; height: 36; radius: 18
                color: chips.current === modelData ? panel.s.ink : panel.chip
                Behavior on color { ColorAnimation { duration: 120 } }
                Text {
                    id: lbl; anchors.centerIn: parent; text: chips.labels[index] || ""
                    color: chips.current === modelData ? (panel.s.dark ? "#16181c" : "#ffffff") : panel.s.ink
                    font { family: panel.s.sansFamily; pixelSize: 13; weight: Font.DemiBold }
                }
                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: chips.picked(modelData) }
            }
        }
    }
    component ColorRow: RowLayout {
        id: cr
        property string label
        property string hint: ""
        property color value
        property bool custom: true
        property string key
        Layout.fillWidth: true
        spacing: 12
        Rectangle {
            width: 40; height: 40; radius: 20
            color: cr.value
            border.color: panel.s.inkSoft; border.width: 1
            Rectangle { visible: !cr.custom; anchors.centerIn: parent; width: 12; height: 12; radius: 6; color: "transparent"; border.color: panel.s.ink; border.width: 2 }
        }
        ColumnLayout {
            spacing: 0; Layout.fillWidth: true; Layout.preferredWidth: 1
            Text { text: cr.label; color: panel.s.ink; font { family: panel.s.sansFamily; pixelSize: 14; weight: Font.Bold } }
            Text { text: cr.custom ? cr.value.toString().toUpperCase() : cr.hint; color: panel.s.inkSoft; font { family: panel.s.sansFamily; pixelSize: 12 }
                   Layout.fillWidth: true; wrapMode: Text.Wrap }
        }
        IconButton { text: tr.t("Cambia"); size: 32; tint: panel.s.ink; fill: panel.chip
            onClicked: { panel.editing = cr.key; picker.title = cr.label; picker.allowReset = cr.key !== "led"; picker.load(cr.value) } }
    }
    component Dial: ColumnLayout {
        id: dial
        property string label
        property real from: 0
        property real to: 1
        property real value: 0
        property string shown: ""
        signal moved(real v)
        signal committed(real v)
        Layout.fillWidth: true
        spacing: 4
        RowLayout {
            Layout.fillWidth: true
            Heading { text: dial.label; Layout.fillWidth: true; Layout.topMargin: 0 }
            Text { text: dial.shown; color: panel.s.ink; font { family: panel.s.sansFamily; pixelSize: 13; weight: Font.Bold } }
        }
        Slider {
            id: sl
            Layout.fillWidth: true
            from: dial.from; to: dial.to; value: dial.value
            onMoved: { dial.value = value; dial.moved(value) }
            onPressedChanged: if (!pressed) dial.committed(value)
            background: Rectangle {
                x: sl.leftPadding; y: sl.topPadding + sl.availableHeight / 2 - 3
                width: sl.availableWidth; height: 6; radius: 3; color: panel.chip
                Rectangle { width: sl.visualPosition * parent.width; height: 6; radius: 3; color: panel.s.ink }
            }
            handle: Rectangle {
                x: sl.leftPadding + sl.visualPosition * (sl.availableWidth - width)
                y: sl.topPadding + sl.availableHeight / 2 - height / 2
                width: 22; height: 22; radius: 11; color: panel.chipOn
                border.color: panel.s.ink; border.width: 2
            }
        }
    }

    Flickable {
        id: flick
        anchors.fill: parent; anchors.margins: 26
        contentHeight: col.implicitHeight + 20
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
        ColumnLayout {
            id: col
            width: flick.width - 6
            spacing: 10

            Text { text: tr.t("Personalizza"); color: panel.s.ink; font { family: panel.s.sansFamily; pixelSize: 26; weight: Font.ExtraBold } }

            // anteprima dal vivo del robot intero
            Rectangle {
                Layout.preferredWidth: col.width; Layout.preferredHeight: 200
                radius: 22; color: panel.s.bg; clip: true
                border.color: panel.s.dark ? "#2f343c" : "#e3e7eb"
                Helmet {
                    store: panel.s; animated: false
                    width: parent.width * (shape.aspect > 0.7 ? 0.46 : 0.58)
                    anchors.centerIn: parent
                    anchors.verticalCenterOffset: panel.s.antenna !== "nessuna" || panel.s.th.deco !== "" ? 14 : 0
                }
            }

            // ---------- tema ----------
            Section { text: tr.t("Tema") }
            GridLayout {
                Layout.fillWidth: true
                columns: 3; rowSpacing: 10; columnSpacing: 10
                Repeater {
                    model: ["perla", "grafite", "oled", "natale", "halloween", "plasma"]
                    Rectangle {
                        id: themeCard
                        readonly property string key: modelData
                        readonly property var t: panel.s.themes[modelData]
                        Layout.preferredWidth: (col.width - 20) / 3; Layout.preferredHeight: 84
                        radius: 16; color: t.bg
                        border.width: panel.s.theme === modelData ? 3 : 1
                        border.color: panel.s.theme === modelData ? panel.s.ink : (panel.s.dark ? "#3a3f48" : "#d8dde2")
                        Rectangle {     // mini casco
                            width: parent.width * 0.56; height: width * 0.48; radius: height * 0.44
                            anchors.horizontalCenter: parent.horizontalCenter; y: 12
                            color: t.shellMid; border.color: t.shellLine; border.width: t.shellLine === "#00000000" ? 0 : 1
                            Rectangle {
                                anchors.fill: parent; anchors.margins: 4; radius: height * 0.42; color: t.glass
                                Row { anchors.centerIn: parent; spacing: 7
                                    Repeater { model: 2; Rectangle { width: 7; height: 7; radius: themeCard.key === "halloween" ? 1 : 3.5; color: themeCard.t.led } } }
                            }
                        }
                        Text {
                            anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 9 }
                            text: t.name; color: t.ink
                            font { family: panel.s.sansFamily; pixelSize: 12; weight: Font.Bold }
                        }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: panel.s.applyTheme(modelData) }
                    }
                }
            }

            // ---------- colori ----------
            Section { text: tr.t("Colori") }
            ColorRow { label: tr.t("Principale"); key: "led"; value: panel.s.led }
            Flow {
                Layout.preferredWidth: col.width; Layout.maximumWidth: col.width; spacing: 8
                Repeater {
                    model: ["#9be7ff", "#f4f7fa", "#8cf5c8", "#ff9fd8", "#ffc861", "#b9a6ff", "#ff5a6e", "#3daee9", "#7dff6b", "#ff8a3d"]
                    Rectangle {
                        width: 28; height: 28; radius: 14; color: modelData
                        border.width: Qt.colorEqual(panel.s.led, modelData) ? 3 : 0; border.color: panel.s.ink
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: panel.s.led = modelData }
                    }
                }
            }
            ColorRow { label: tr.t("Secondario"); key: "accent"; hint: tr.t("Come il principale (bocca, antenne, orecchie)")
                       value: panel.s.accentColor; custom: panel.s.accent.a > 0 }
            ColorRow { label: tr.t("Guscio"); key: "shell"; hint: tr.t("Quello del tema"); value: panel.s.shellMid; custom: panel.s.hasShell }
            ColorRow { label: tr.t("Sfondo"); key: "bg"; hint: tr.t("Quello del tema"); value: panel.s.bg; custom: panel.s.hasBg }

            // ---------- faccia ----------
            Section { text: tr.t("Faccia") }
            IconButton {
                Layout.fillWidth: true
                text: tr.t("Disegna il tuo robot"); size: 46
                tint: "#0b1015"; fill: panel.s.led
                onClicked: panel.s.editorOpen = true
            }
            Heading { text: tr.t("Occhi") }
            Chips {
                options: ["tondi", "quadrati", "linee", "triangoli", "cuori", "disegnati"]
                labels: [tr.t("Tondi"), tr.t("Quadrati"), tr.t("Linee"), tr.t("Triangoli"), tr.t("Cuori"), tr.t("Disegnati da te")]
                current: panel.s.eyeStyle; onPicked: v => panel.s.eyeStyle = v
            }
            Heading { text: tr.t("Bocca") }
            Chips {
                options: ["sorriso", "linea", "o", "zigzag", "disegnata"]
                labels: [tr.t("Sorriso"), tr.t("Linea"), tr.t("Tonda"), tr.t("Zig zag"), tr.t("Disegnata da te")]
                current: panel.s.mouthStyle; onPicked: v => panel.s.mouthStyle = v
            }
            Heading { text: tr.t("LED") }
            Chips { options: ["tondi", "quadrati"]; labels: [tr.t("Tondi"), tr.t("Quadrati (pixel)")]; current: panel.s.dotShape; onPicked: v => panel.s.dotShape = v }
            Dial { label: tr.t("Bagliore"); from: 0; to: 1; value: panel.s.glowAmount; shown: Math.round(value * 100) + "%"
                   onMoved: v => panel.s.glowAmount = v }

            // ---------- corpo ----------
            Section { text: tr.t("Corpo") }
            Heading { text: tr.t("Forma del casco") }
            Chips { options: ["capsula", "tondo", "tv", "cubo"]; labels: [tr.t("Capsula"), tr.t("Tondo"), tr.t("TV"), tr.t("Cubo")]
                    current: panel.s.helmetShape; onPicked: v => panel.s.helmetShape = v }
            Heading { text: tr.t("Antenna") }
            Chips { options: ["nessuna", "una", "due"]; labels: [tr.t("Nessuna"), tr.t("Una"), tr.t("Due")]
                    current: panel.s.antenna; onPicked: v => panel.s.antenna = v }
            Heading { text: tr.t("Orecchie") }
            Chips { options: ["si", "no"]; labels: [tr.t("Sì"), tr.t("No")]; current: panel.s.ears ? "si" : "no"; onPicked: v => panel.s.ears = (v === "si") }

            // ---------- browser ----------
            Section { text: tr.t("Browser") }
            Heading { text: tr.t("Dove apre siti e ricerche"); Layout.topMargin: 0 }
            Chips {
                options: [""].concat(panel.s.browsers.map(b => b.id))
                labels: [tr.t("Predefinito di sistema")].concat(panel.s.browsers.map(b => b.name))
                current: panel.cfg.browser || ""
                onPicked: v => panel.sendCfg("browser", v)
            }
            Heading { text: tr.t("Usare il browser al posto tuo (Playwright)") }
            Chips {
                options: ["on", "off"]; labels: [tr.t("Attivo"), tr.t("Spento")]
                current: (panel.cfg.browser_mcp ?? true) ? "on" : "off"
                onPicked: v => panel.s.send("browser_mcp", { on: v === "on" })
            }
            Text {
                Layout.preferredWidth: col.width; wrapMode: Text.Wrap
                text: (panel.s.browserMcp.text || tr.t("Apre i siti, legge le pagine, clicca e compila i moduli nel browser predefinito (Chrome, Firefox, Edge, Brave…)."))
                      + (panel.s.browserMcp.state === "ready" ? "" : tr.t("\nServe Node.js. Login e pagamenti li fai tu nella finestra."))
                color: panel.s.browserMcp.state === "error" ? "#ff5a6e" : panel.s.inkSoft
                font { family: panel.s.sansFamily; pixelSize: 11 }
            }

            // ---------- voce ----------
            Section { text: tr.t("Voce") }
            Chips {
                visible: tr.speech === "it"          // voci italiane; nelle altre lingue NEXUS sceglie da solo
                options: ["it_IT-paola-medium", "it_IT-riccardo-x_low"]; labels: ["Paola", "Riccardo"]
                current: panel.cfg.voice || ""; onPicked: v => panel.sendCfg("voice", v)
            }
            Text {
                visible: tr.speech !== "it"
                Layout.preferredWidth: col.width; wrapMode: Text.Wrap
                color: panel.s.inkSoft; font { family: panel.s.sansFamily; pixelSize: 12 }
                text: tr.t("NEXUS parla nella lingua del sistema con una voce adatta, scaricata da sola la prima volta.")
            }
            Dial { label: tr.t("Effetto robot"); from: 0; to: 1; value: panel.cfg.robot_strength ?? 0.45
                   shown: Math.round(value * 100) + "%"; onCommitted: v => panel.sendCfg("robot_strength", v) }
            Dial { label: tr.t("Velocità"); from: 0.7; to: 1.6; value: panel.cfg.voice_speed ?? 1.0
                   shown: value.toFixed(2) + "×"; onCommitted: v => panel.sendCfg("voice_speed", v) }

            // ---------- modalità ----------
            Section { text: tr.t("Modalità") }
            Chips {
                options: ["manuale", "auto"]; labels: [tr.t("Manuale: chiede conferma"), tr.t("⚡ Auto: fa tutto da solo")]
                current: panel.cfg.auto_mode ? "auto" : "manuale"
                onPicked: v => panel.sendCfg("auto_mode", v === "auto")
            }
            Text {
                Layout.preferredWidth: col.width; wrapMode: Text.Wrap
                text: tr.t("Puoi anche dire “mettiti in automode” o “torna in manuale”. In Auto i comandi distruttivi (formattare dischi, cancellare il sistema) restano comunque bloccati.")
                color: panel.s.inkSoft; font { family: panel.s.sansFamily; pixelSize: 11 }
            }

            // ---------- agenti di programmazione ----------
            Section { text: tr.t("Agenti") }
            Text {
                Layout.preferredWidth: col.width; wrapMode: Text.Wrap
                text: tr.t("Di' “di' a Claude di …” o “fai fare a Codex …”: Claude Code, Codex, Gemini e opencode lavorano in background nei tuoi progetti e NEXUS ti gira i loro permessi e le loro domande, anche su telefono e orologio.")
                color: panel.s.inkSoft; font { family: panel.s.sansFamily; pixelSize: 11 }
            }
            Heading { text: tr.t("Permessi") }
            Chips {
                options: ["ask", "edits", "all"]
                labels: [tr.t("Chiedi tutto"), tr.t("Modifiche nel progetto da sole"), tr.t("Tutto da solo")]
                current: panel.cfg.agents_policy || "edits"
                onPicked: v => panel.sendCfg("agents_policy", v)
            }
            Text {
                Layout.preferredWidth: col.width; wrapMode: Text.Wrap
                text: tr.t("Letture e ricerche passano sempre. I comandi pericolosi (rm -r, git push, sudo…) li chiede sempre e si confermano solo col tasto.")
                color: panel.s.inkSoft; font { family: panel.s.sansFamily; pixelSize: 11 }
            }
            Chips {
                options: ["on", "off"]; labels: [tr.t("Leggi a voce richieste e risultati"), tr.t("Solo sullo schermo")]
                current: panel.cfg.agents_voice === false ? "off" : "on"
                onPicked: v => panel.sendCfg("agents_voice", v === "on")
            }
            Chips {
                options: ["on", "off"]; labels: [tr.t("Anche da telefono e orologio"), tr.t("Solo da questo PC")]
                current: panel.cfg.agents_remote === false ? "off" : "on"
                onPicked: v => panel.sendCfg("agents_remote", v === "on")
            }

            // ---------- ascolto ----------
            Section { text: tr.t("Ascolto") }
            Heading { text: tr.t("Come si chiama") }
            TextField {
                id: agentName
                Layout.preferredWidth: col.width
                text: panel.cfg.agent_name || tr.t("Nexus")
                placeholderText: tr.t("Il nome del tuo assistente (es. Marco, Jarvis, Robo)")
                color: panel.s.ink; placeholderTextColor: panel.s.inkSoft
                font { family: panel.s.sansFamily; pixelSize: 13 }
                leftPadding: 14; maximumLength: 30
                background: Rectangle { implicitHeight: 38; radius: 19; color: panel.chip }
                onEditingFinished: if (text.trim() && text.trim() !== panel.cfg.agent_name) panel.sendCfg("agent_name", text.trim())
            }
            Heading { text: tr.t("Personalità") }
            Text {
                Layout.preferredWidth: col.width; wrapMode: Text.Wrap
                text: tr.t("Come deve parlare e comportarsi. Scrivi quello che vuoi oppure parti da un esempio.")
                color: panel.s.inkSoft; font { family: panel.s.sansFamily; pixelSize: 11 }
            }
            Flow {
                Layout.preferredWidth: col.width; spacing: 6
                Repeater {
                    model: [
                        { l: "Simpatico", t: "Sei simpatico e solare, fai qualche battuta leggera ma vai dritto al punto." },
                        { l: "Formale", t: "Sei formale ed educato: dai del Lei, frasi precise e misurate, niente battute." },
                        { l: "Ironico", t: "Sei ironico e un po' sarcastico, con humor asciutto, ma sempre gentile e utile." },
                        { l: "Coach", t: "Sei un coach motivante: incoraggi, dai energia e spingi a fare le cose subito." },
                        { l: "Pirata", t: "Parli come un vecchio pirata di mare (\"arrr\", \"ciurma\", \"capitano\"), ma le informazioni restano giuste." },
                        { l: "Essenziale", t: "Rispondi con il minimo di parole possibile, solo l'essenziale." }
                    ]
                    IconButton { text: modelData.l; size: 28; tint: panel.s.ink; fill: panel.chip
                        onClicked: { persona.text = modelData.t; panel.sendCfg("personality", modelData.t) } }
                }
            }
            ScrollView {
                Layout.preferredWidth: col.width; Layout.preferredHeight: 92
                TextArea {
                    id: persona
                    text: panel.cfg.personality || ""
                    placeholderText: tr.t("Es. Sei un robot gentile e spiritoso, mi chiami capo e mi dai consigli pratici.")
                    wrapMode: TextArea.Wrap
                    color: panel.s.ink; placeholderTextColor: panel.s.inkSoft
                    font { family: panel.s.sansFamily; pixelSize: 13 }
                    background: Rectangle { radius: 14; color: panel.chip }
                    padding: 10
                }
            }
            IconButton {
                visible: persona.text !== (panel.cfg.personality || "")
                text: tr.t("Salva la personalità"); size: 32; tint: "#0b1015"; fill: panel.s.led
                onClicked: panel.sendCfg("personality", persona.text.trim())
            }
            Heading { text: tr.t("Parola per svegliarlo") }
            Chips {
                options: ["name", "hey_jarvis", "alexa", "hey_mycroft"]
                labels: [tr.t("Ehi ") + (panel.cfg.agent_name || tr.t("Nexus")), tr.t("Hey Jarvis"), tr.t("Alexa"), tr.t("Hey Mycroft")]
                current: panel.cfg.wake_word || ""; onPicked: v => panel.sendCfg("wake_word", v)
            }
            Text {
                visible: panel.cfg.wake_word === "name"
                Layout.preferredWidth: col.width; wrapMode: Text.Wrap
                text: tr.t("Chiamalo col saluto davanti: “Ehi ") + (panel.cfg.agent_name || tr.t("Nexus")) + tr.t("” o “Hey ") + (panel.cfg.agent_name || tr.t("Nexus"))
                      + tr.t("”, anche di fila: “Ehi ") + (panel.cfg.agent_name || tr.t("Nexus")) + tr.t(", che tempo fa?”. Il nome da solo, o “il ")
                      + (panel.cfg.agent_name || tr.t("Nexus")) + tr.t("” in un discorso, non lo svegliano.")
                color: panel.s.inkSoft; font { family: panel.s.sansFamily; pixelSize: 11 }
            }
            // la tua voce: NEXUS riconosce il suono, non il testo (capisce anche la pronuncia italiana)
            Rectangle {
                visible: panel.cfg.wake_word === "name"
                Layout.preferredWidth: col.width; implicitHeight: voiceCol.implicitHeight + 24
                radius: 16; color: panel.chip
                Component.onCompleted: panel.s.send("wake_voice_status")
                ColumnLayout {
                    id: voiceCol
                    anchors { left: parent.left; right: parent.right; top: parent.top; margins: 12 }
                    spacing: 6
                    Text { text: tr.t("La tua voce ") + (panel.s.wakeVoice.ready ? "✓" : "(consigliato)"); color: panel.s.ink
                           font { family: panel.s.sansFamily; pixelSize: 13; weight: Font.Bold } }
                    Text {
                        Layout.fillWidth: true; wrapMode: Text.Wrap
                        text: panel.s.wakeVoice.text !== "" ? panel.s.wakeVoice.text
                            : panel.s.wakeVoice.ready ? tr.t("Ti riconosco dal suono della tua voce: funziona anche con la pronuncia italiana.")
                            : tr.t("Registra “Ehi ") + (panel.cfg.agent_name || tr.t("Nexus")) + tr.t("” 3 volte con la tua voce: lo riconosco dal suono, molto meglio che dal testo. Resta solo su questo PC.")
                        color: panel.s.wakeVoice.step > 0 ? panel.s.led : panel.s.inkSoft
                        font { family: panel.s.sansFamily; pixelSize: 11; weight: panel.s.wakeVoice.step > 0 ? Font.Bold : Font.Normal }
                    }
                    RowLayout {
                        spacing: 8
                        IconButton { text: panel.s.wakeVoice.ready ? tr.t("Registra di nuovo") : tr.t("Registra"); size: 32; tint: "#0b1015"; fill: panel.s.led
                            enabled: panel.s.wakeVoice.step === 0; onClicked: panel.s.send("wake_record") }
                        IconButton { visible: panel.s.wakeVoice.ready; text: tr.t("Cancella"); size: 32; tint: panel.s.ink; fill: panel.chipOn
                            onClicked: panel.s.send("wake_clear") }
                    }
                    Chips {
                        visible: panel.s.wakeVoice.ready
                        options: ["normal", "high"]; labels: [tr.t("Sensibilità normale"), tr.t("Alta (se a volte non mi sente)")]
                        current: panel.cfg.wake_sensitivity || "normal"; onPicked: v => panel.sendCfg("wake_sensitivity", v)
                    }
                }
            }
            Chips {
                options: ["on", "continuous", "off"]
                labels: [tr.t("Parola di attivazione"), tr.t("Parlato continuo"), tr.t("Solo col pulsante")]
                current: !(panel.cfg.wake_enabled ?? true) ? "off" : panel.cfg.continuous ? "continuous" : "on"
                onPicked: v => { panel.sendCfg("wake_enabled", v !== "off"); panel.sendCfg("continuous", v === "continuous") }
            }
            Text {
                visible: (panel.cfg.wake_enabled ?? true) && (panel.cfg.continuous ?? false)
                Layout.fillWidth: true; wrapMode: Text.Wrap
                text: tr.t("Parli senza chiamarlo. Sente tutto: con la TV o altre persone può fare cose che non hai chiesto.")
                color: panel.s.inkSoft; font { family: panel.s.sansFamily; pixelSize: 11 }
            }
            // ---------- cervello ----------
            Section { text: tr.t("Cervello") }
            Text {
                Layout.preferredWidth: col.width; wrapMode: Text.Wrap
                text: tr.t("Dove gira l'intelligenza. Puoi usare questo PC, un PC più potente in casa o via Tailscale, oppure un servizio online con chiave API.")
                color: panel.s.inkSoft; font { family: panel.s.sansFamily; pixelSize: 12 }
            }
            Repeater {
                model: panel.cfg.providers || []
                Rectangle {
                    readonly property bool active: panel.cfg.provider === modelData.id
                    Layout.preferredWidth: col.width; Layout.preferredHeight: 62
                    radius: 16
                    color: active ? (panel.s.dark ? "#2f353e" : "#f2f6f9") : "transparent"
                    border.width: active ? 2 : 1
                    border.color: active ? panel.s.ink : (panel.s.dark ? "#33383f" : "#e3e7eb")
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                        onClicked: panel.sendCfg("provider", modelData.id) }
                    RowLayout {
                        anchors.fill: parent; anchors.leftMargin: 14; anchors.rightMargin: 8; spacing: 10
                        Rectangle { width: 14; height: 14; radius: 7; color: "transparent"; border.width: 2; border.color: panel.s.ink
                            Rectangle { visible: parent.parent.parent.active; anchors.centerIn: parent; width: 6; height: 6; radius: 3; color: panel.s.ink } }
                        ColumnLayout {
                            spacing: 1; Layout.fillWidth: true; Layout.preferredWidth: 1
                            Text { text: modelData.name; color: panel.s.ink; elide: Text.ElideRight; Layout.fillWidth: true
                                   font { family: panel.s.sansFamily; pixelSize: 14; weight: Font.Bold } }
                            Text { text: (modelData.model || "—") + "  ·  " + modelData.base_url.replace(/^https?:\/\//, "")
                                   color: panel.s.inkSoft; elide: Text.ElideRight; Layout.fillWidth: true
                                   font { family: panel.s.sansFamily; pixelSize: 11 } }
                        }
                        IconButton { text: tr.t("Modifica"); size: 30; tint: panel.s.ink; fill: panel.chip
                            onClicked: { editor.open(modelData); panel.providerOpen = true } }
                        IconButton { glyph: "close"; size: 30; tint: panel.s.inkSoft; tip: tr.t("Elimina")
                            visible: (panel.cfg.providers || []).length > 1
                            onClicked: panel.s.send("provider_delete", { id: modelData.id }) }
                    }
                }
            }
            IconButton {
                Layout.preferredWidth: col.width
                text: tr.t("+ Aggiungi provider"); size: 40; tint: panel.s.ink; fill: panel.chip
                onClicked: { editor.open(null); panel.providerOpen = true }
            }

            // ---------- modelli ----------
            Section { text: tr.t("Modelli") }
            Text {
                Layout.preferredWidth: col.width; wrapMode: Text.Wrap
                color: panel.s.models.error ? "#ff5a6e" : panel.s.inkSoft
                font { family: panel.s.sansFamily; pixelSize: 12 }
                Component.onCompleted: panel.s.send("models_installed")
                text: panel.s.models.error ? tr.t("Errore: ") + panel.s.models.error
                    : tr.t("Cerca, scarica e cambia il cervello su ") + (panel.s.models.target || tr.t("Ollama"))
                      + (panel.s.vramGb > 0 ? tr.t(" · scheda video ") + panel.s.vramGb + tr.t(" GB") : "")
            }
            Repeater {
                model: panel.s.models.installed || []
                RowLayout {
                    readonly property bool inUse: modelData.name === panel.s.models.current
                    Layout.preferredWidth: col.width; spacing: 8
                    Text { text: (parent.inUse ? "● " : "") + modelData.name; color: panel.s.ink; elide: Text.ElideRight
                           Layout.fillWidth: true; font { family: panel.s.sansFamily; pixelSize: 13; weight: parent.inUse ? Font.Bold : Font.Normal } }
                    Text { text: modelData.size_gb + tr.t(" GB"); color: panel.s.inkSoft; font { family: panel.s.sansFamily; pixelSize: 11 } }
                    IconButton { visible: !parent.inUse; text: tr.t("Usa"); size: 28; tint: panel.s.ink; fill: panel.chip
                        onClicked: panel.s.send("model_use", { name: modelData.name }) }
                    IconButton { visible: !parent.inUse; glyph: "close"; size: 28; tint: panel.s.inkSoft; tip: tr.t("Elimina")
                        onClicked: panel.s.send("model_delete", { name: modelData.name }) }
                }
            }
            Chips {
                options: ["ollama", "hf"]
                labels: [tr.t("ollama.com"), tr.t("Hugging Face (GGUF)")]
                current: panel.s.modelSource
                onPicked: v => {
                    panel.s.modelSource = v; panel.s.modelResults = []
                    if (modelQuery.text.trim()) { panel.s.modelSearching = true
                        panel.s.send("models_search", { query: modelQuery.text.trim(), source: v }) }
                }
            }
            TextField {
                id: modelQuery
                Layout.preferredWidth: col.width
                placeholderText: tr.t("Cerca un modello (qwen, gemma, llama, mistral…)")
                color: panel.s.ink; placeholderTextColor: panel.s.inkSoft
                font { family: panel.s.sansFamily; pixelSize: 13 }
                leftPadding: 14
                background: Rectangle { implicitHeight: 38; radius: 19; color: panel.chip }
                onAccepted: { panel.s.modelSearching = true; panel.s.send("models_search", { query: text.trim(), source: panel.s.modelSource }) }
            }
            Text {
                visible: panel.s.modelSearching || (panel.s.modelProgress.text !== "" && !panel.s.modelProgress.done) || panel.s.modelProgress.error !== ""
                Layout.preferredWidth: col.width; wrapMode: Text.Wrap
                color: panel.s.modelProgress.error ? "#ff5a6e" : panel.s.ink
                font { family: panel.s.sansFamily; pixelSize: 12 }
                text: panel.s.modelProgress.error ? tr.t("Non installato: ") + panel.s.modelProgress.error
                    : panel.s.modelSearching ? tr.t("Cerco…") : panel.s.modelProgress.text
            }
            Rectangle {
                visible: !panel.s.modelProgress.done && panel.s.modelProgress.pct >= 0
                Layout.preferredWidth: col.width; height: 6; radius: 3; color: panel.chip
                Rectangle { width: parent.width * Math.max(0, panel.s.modelProgress.pct) / 100; height: parent.height; radius: 3; color: panel.s.led }
            }
            Repeater {
                model: panel.s.modelResults
                ColumnLayout {
                    Layout.preferredWidth: col.width; spacing: 4
                    Text { text: modelData.name + (modelData.caps.length ? "   " + modelData.caps.join(" · ") : "")
                           color: panel.s.ink; font { family: panel.s.sansFamily; pixelSize: 13; weight: Font.Bold } }
                    Text { text: modelData.desc; color: panel.s.inkSoft; wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight
                           Layout.preferredWidth: col.width; font { family: panel.s.sansFamily; pixelSize: 11 } }
                    Flow {
                        visible: !modelData.hf
                        Layout.preferredWidth: col.width; spacing: 6
                        Repeater {
                            model: modelData.sizes.length ? modelData.sizes : [{ tag: "latest", gb: null, fit: "" }]
                            IconButton {
                                readonly property string full: parent.parent.modelName + ":" + modelData.tag
                                text: modelData.tag + (modelData.gb ? " · " + modelData.gb + tr.t(" GB") : "")
                                tip: modelData.fit === "gpu" ? tr.t("Entra nella scheda video: veloce")
                                   : modelData.fit === "cpu" ? tr.t("Non entra nella scheda video: va, ma lento")
                                   : modelData.fit === "big" ? tr.t("Troppo grande per questo PC") : tr.t("Scarica e usa")
                                size: 28; tint: modelData.fit === "gpu" ? "#0b1015" : panel.s.ink
                                fill: modelData.fit === "gpu" ? panel.s.led : modelData.fit === "big" ? (panel.s.dark ? "#4a2a30" : "#f6dde1") : panel.chip
                                enabled: panel.s.modelProgress.done
                                onClicked: panel.s.send("model_pull", { name: full, use: true })
                            }
                        }
                    }
                    readonly property string modelName: modelData.name
                    // tutte le quantizzazioni (q4_K_M, q8_0, bf16… o i GGUF di Hugging Face)
                    readonly property var quants: panel.s.modelTags[modelData.name]
                    IconButton {
                        text: (parent.quants && !parent.quants.loading ? "▾ " : "▸ ") + tr.t("Quantizzazioni")
                        tip: tr.t("Tutte le versioni del modello: più bit = più preciso ma più grande")
                        size: 28; tint: panel.s.ink; fill: panel.chip
                        onClicked: {
                            const m = Object.assign({}, panel.s.modelTags)
                            if (m[modelData.name]) { delete m[modelData.name]; panel.s.modelTags = m; return }
                            m[modelData.name] = { items: [], error: "", loading: true }
                            panel.s.modelTags = m
                            panel.s.send("model_tags", { name: modelData.name, hf: !!modelData.hf })
                        }
                    }
                    Text {
                        visible: !!parent.quants && (parent.quants.loading || parent.quants.error !== "" || parent.quants.items.length === 0)
                        text: !parent.quants ? "" : parent.quants.loading ? tr.t("Cerco…")
                            : parent.quants.error ? tr.t("Errore: ") + parent.quants.error : tr.t("Nessuna quantizzazione trovata")
                        color: parent.quants && parent.quants.error ? "#ff5a6e" : panel.s.inkSoft
                        font { family: panel.s.sansFamily; pixelSize: 11 }
                    }
                    Flow {
                        visible: !!parent.quants && parent.quants.items.length > 0
                        Layout.preferredWidth: col.width; spacing: 6
                        Repeater {
                            model: parent.parent.quants ? parent.parent.quants.items : []
                            IconButton {
                                readonly property string full: modelData.tag.indexOf("hf.co/") === 0 ? modelData.tag
                                                               : parent.parent.modelName + ":" + modelData.tag
                                text: (modelData.size ? modelData.size + " · " : "") + modelData.quant
                                      + (modelData.gb ? " · " + modelData.gb + tr.t(" GB") : "")
                                tip: modelData.fit === "gpu" ? tr.t("Entra nella scheda video: veloce")
                                   : modelData.fit === "cpu" ? tr.t("Non entra nella scheda video: va, ma lento")
                                   : modelData.fit === "big" ? tr.t("Troppo grande per questo PC") : tr.t("Scarica e usa")
                                size: 26; tint: modelData.fit === "gpu" ? "#0b1015" : panel.s.ink
                                fill: modelData.fit === "gpu" ? panel.s.led : modelData.fit === "big" ? (panel.s.dark ? "#4a2a30" : "#f6dde1") : panel.chip
                                enabled: panel.s.modelProgress.done
                                onClicked: panel.s.send("model_pull", { name: full, use: true })
                            }
                        }
                    }
                }
            }

            // ---------- tailscale ----------
            Section { text: tr.t("Tailscale") }
            Text {
                Layout.preferredWidth: col.width; wrapMode: Text.Wrap
                color: panel.s.tailscale.error ? "#ff5a6e" : panel.s.inkSoft
                font { family: panel.s.sansFamily; pixelSize: 12 }
                Component.onCompleted: panel.s.send("tailscale_status")
                text: panel.s.tailscale.error ? tr.t("Errore: ") + panel.s.tailscale.error
                    : panel.s.tailscale.text ? panel.s.tailscale.text
                    : !panel.s.tailscale.installed ? tr.t("Tailscale non è installato: collega telefono, orologio e altri PC al tuo NEXUS anche fuori casa.")
                    : panel.s.tailscale.state === "Running" ? tr.t("Collegato come ") + panel.s.tailscale.name + " (" + panel.s.tailscale.ip + ")"
                    : tr.t("Tailscale è installato ma non collegato.")
            }
            RowLayout {
                spacing: 8
                IconButton { visible: panel.s.tailscale.state !== "Running"; enabled: !panel.s.tailscale.working
                    text: panel.s.tailscale.working ? tr.t("Mi collego…") : tr.t("Collega Tailscale"); size: 34; tint: "#0b1015"; fill: panel.s.led
                    onClicked: panel.s.send("tailscale_connect") }
                IconButton { text: tr.t("Aggiorna stato"); size: 34; tint: panel.s.ink; fill: panel.chip; onClicked: panel.s.send("tailscale_status") }
            }

            // WARP: chi usa il PC scelto come exit node Tailscale esce cifrato da Cloudflare (solo con Tailscale collegato).
            // Dove: questo PC o un altro PC della rete con NEXUS; volendo anche tutto il traffico di quel PC.
            Heading { visible: panel.s.tailscale.state === "Running"; text: tr.t("WARP: VPN cifrata da Cloudflare") }
            Chips {
                visible: panel.s.tailscale.state === "Running"
                options: ["local"].concat((panel.s.warpPeers.items || []).map(p => p.id))
                labels: [tr.t("Questo PC")].concat((panel.s.warpPeers.items || []).map(p => p.name))
                current: panel.warpTarget
                onPicked: v => { panel.warpTarget = v; panel.warpSelfWant = !!panel.wt.self }
                Component.onCompleted: { panel.s.send("warp_status"); panel.s.send("warp_peers") }
            }
            Text {
                visible: panel.s.tailscale.state === "Running"
                Layout.preferredWidth: col.width; wrapMode: Text.Wrap
                color: panel.warpError ? "#ff5a6e" : panel.s.inkSoft
                font { family: panel.s.sansFamily; pixelSize: 12 }
                text: panel.warpError ? tr.t("Errore: ") + panel.warpError
                    : panel.warpBusy ? (panel.warpLocal && panel.s.warp.text ? panel.s.warp.text : tr.t("Un momento…"))
                    : !panel.wt.on ? (panel.warpLocal && panel.s.warp.text ? panel.s.warp.text + "\n" : "")
                        + (panel.warpLocal ? tr.t("Spento. Accendilo e telefono, portatile e gli altri dispositivi che usano questo PC come exit node Tailscale escono su internet cifrati attraverso Cloudflare WARP: i siti vedono un indirizzo di Cloudflare, non quello di casa. La prima volta installa WARP e chiede la password.")
                           : tr.t("Spento su quel PC. Accendilo e chi usa quel PC come exit node Tailscale esce su internet cifrato attraverso Cloudflare WARP.")
                             + (panel.wt.ready ? "" : "\n" + tr.t("La prima volta WARP si accende su quel PC (Personalizza → Tailscale): chiede la password.")))
                    : !panel.wt.connected ? tr.t("Acceso, ma WARP non è ancora collegato a Cloudflare: chi esce da quel PC resta senza internet finché non si collega.")
                    : (panel.warpLocal ? tr.t("Acceso: chi usa questo PC come exit node esce da Cloudflare") : tr.t("Acceso: chi usa quel PC come exit node esce da Cloudflare"))
                        + (panel.wt.ip ? " (" + panel.wt.ip + (panel.wt.loc ? ", " + panel.wt.loc : "") + ")" : "") + "."
                        + (panel.wt.self && panel.wt.os !== "windows" ? "\n" + tr.t("Anche il traffico del PC passa da WARP.") : "")
                        + (panel.wt.exit ? "" : "\n" + (panel.warpLocal ? tr.t("Manca un passo: nella console di Tailscale (Machines → questo PC → Edit route settings) attiva «Use as exit node».")
                                                                        : tr.t("Manca un passo: nella console di Tailscale (Machines → quel PC → Edit route settings) attiva «Use as exit node».")))
                        + (panel.wt.os === "windows" ? "\n" + tr.t("Su Windows WARP cifra anche il PC stesso.") : "")
                        + (panel.warpLocal ? "\n" + tr.t("Sul telefono: Configura → WARP (o nell'app Tailscale scegli questo PC come exit node).") : "")
            }
            Chips {
                visible: panel.s.tailscale.state === "Running" && panel.wt.os !== "windows"
                options: ["no", "si"]
                labels: [tr.t("Solo chi esce dal PC"), tr.t("Anche il traffico del PC")]
                current: (panel.wt.on ? !!panel.wt.self : panel.warpSelfWant) ? "si" : "no"
                onPicked: v => {
                    panel.warpSelfWant = (v === "si")
                    if (panel.wt.on && !!panel.wt.self !== panel.warpSelfWant)
                        panel.s.send("warp_set", { on: true, self: panel.warpSelfWant, target: panel.warpTarget })
                }
            }
            RowLayout {
                visible: panel.s.tailscale.state === "Running"
                spacing: 8
                IconButton { enabled: !panel.warpBusy
                    text: panel.warpBusy ? tr.t("Un momento…") : panel.wt.on ? tr.t("Spegni WARP") : tr.t("Accendi WARP")
                    size: 34; tint: panel.wt.on ? panel.s.ink : "#0b1015"; fill: panel.wt.on ? panel.chip : panel.s.led
                    onClicked: panel.s.send("warp_set", { on: !panel.wt.on, self: panel.warpSelfWant, target: panel.warpTarget }) }
                IconButton { text: panel.s.warpPeers.searching ? tr.t("Cerco…") : tr.t("Cerca altri PC"); size: 34; tint: panel.s.ink; fill: panel.chip
                    enabled: !panel.s.warpPeers.searching
                    onClicked: { panel.s.send("warp_status"); panel.s.send("warp_peers") } }
            }

            // ---------- aggiornamenti ----------
            Section { text: tr.t("Aggiornamenti") }
            Text {
                Layout.preferredWidth: col.width; wrapMode: Text.Wrap
                color: panel.s.update.error ? "#ff5a6e" : panel.s.inkSoft
                font { family: panel.s.sansFamily; pixelSize: 12 }
                text: panel.s.update.restarting ? tr.t("Riavvio NEXUS…")
                    : panel.s.update.working ? tr.t("Scarico l'aggiornamento…")
                    : panel.s.update.error ? tr.t("Non riesco a controllare: ") + panel.s.update.error
                    : (panel.s.update.current ? tr.t("Versione: ") + panel.s.update.current : tr.t("Controllo…"))
                      + (panel.s.update.behind > 0 ? "\n" + panel.s.update.behind + tr.t(" novità disponibili:\n") + panel.s.update.news.join("\n")
                                                   : (panel.s.update.current ? tr.t("\nÈ l'ultima versione.") : ""))
            }
            RowLayout {
                spacing: 8
                IconButton { text: tr.t("Controlla"); size: 34; tint: panel.s.ink; fill: panel.chip; onClicked: panel.s.send("update_check") }
                IconButton { text: tr.t("Riavvia"); size: 34; tint: panel.s.ink; fill: panel.chip; tip: tr.t("Chiude e riapre tutto NEXUS")
                    onClicked: panel.s.send("restart") }
                IconButton { visible: panel.s.update.behind > 0; text: tr.t("Aggiorna ora"); size: 34; tint: "#0b1015"; fill: panel.s.led
                    onClicked: panel.s.send("update_apply") }
            }

            // quello che sta attorno a NEXUS: Ollama, modelli, programmi del sistema
            Text {
                Layout.preferredWidth: col.width; Layout.topMargin: 6; wrapMode: Text.Wrap
                color: panel.s.ink; font { family: panel.s.sansFamily; pixelSize: 13; weight: Font.DemiBold }
                text: tr.t("Attorno a NEXUS") + (panel.s.deps.checking ? tr.t(" · controllo…") : "")
            }
            Repeater {
                model: panel.s.deps.items
                delegate: Rectangle {
                    required property var modelData
                    Layout.preferredWidth: col.width
                    implicitHeight: depRow.implicitHeight + 16
                    radius: 10; color: panel.chip
                    RowLayout {
                        id: depRow
                        anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: 10 }
                        spacing: 8
                        Rectangle {           // pallino: verde a posto, giallo da aggiornare, grigio informazione, rosso errore
                            width: 8; height: 8; radius: 4; Layout.alignment: Qt.AlignTop; Layout.topMargin: 5
                            color: modelData.state === "update" ? "#ffc857" : modelData.state === "error" ? "#ff5a6e"
                                 : modelData.state === "ok" ? panel.s.led : panel.s.inkSoft
                        }
                        ColumnLayout {
                            Layout.fillWidth: true; spacing: 2
                            Text {
                                Layout.fillWidth: true; wrapMode: Text.Wrap; color: panel.s.ink
                                font { family: panel.s.sansFamily; pixelSize: 12; weight: Font.DemiBold }
                                text: modelData.name
                                    + (modelData.current ? " · " + modelData.current : "")
                                    + (modelData.state === "update" && modelData.latest ? " → " + modelData.latest
                                       : modelData.state === "ok" ? tr.t(" · aggiornato") : "")
                            }
                            Text {
                                visible: text !== ""; Layout.fillWidth: true; wrapMode: Text.Wrap
                                color: modelData.state === "error" ? "#ff5a6e" : panel.s.inkSoft
                                font { family: panel.s.sansFamily; pixelSize: 11 }
                                text: panel.s.deps.working === modelData.id && panel.s.deps.text ? panel.s.deps.text : (modelData.note || "")
                            }
                        }
                        IconButton {
                            visible: !!modelData.action
                            enabled: !panel.s.deps.working && !panel.s.deps.checking
                            text: panel.s.deps.working === modelData.id ? "…" : modelData.action === "system" && panel.s.platform !== "windows" ? tr.t("Apri terminale") : tr.t("Aggiorna")
                            tip: modelData.action === "system" && panel.s.platform !== "windows" ? tr.t("Apre un terminale con l'aggiornamento del sistema: la password la scrivi tu") : ""
                            size: 30; tint: modelData.state === "update" ? "#0b1015" : panel.s.ink
                            fill: modelData.state === "update" ? panel.s.led : panel.chipOn
                            onClicked: panel.s.send("deps_apply", { id: modelData.id })
                        }
                    }
                }
            }
            Text {
                visible: text !== ""; Layout.preferredWidth: col.width; wrapMode: Text.Wrap
                color: panel.s.deps.error ? "#ff5a6e" : panel.s.inkSoft
                font { family: panel.s.sansFamily; pixelSize: 12 }
                text: panel.s.deps.error ? tr.t("Non riesco a controllare: ") + panel.s.deps.error
                    : (!panel.s.deps.working && panel.s.deps.text) ? panel.s.deps.text
                    : (!panel.s.deps.items.length && !panel.s.deps.checking ? tr.t("Premi Controlla per vedere anche Ollama, i modelli e i programmi del sistema.") : "")
            }

            // ---------- trascrizione ----------
            // ---------- immagini ----------
            Section { text: tr.t("Immagini") }
            Text {
                Layout.preferredWidth: col.width; wrapMode: Text.Wrap
                text: tr.t("Chi crea le immagini quando chiedi “fammi un'immagine di…”. Vale anche per il telefono e l'orologio che usano questo PC.")
                color: panel.s.inkSoft; font { family: panel.s.sansFamily; pixelSize: 12 }
            }
            Chips {
                options: ["local", "brain", "custom"]
                labels: [tr.t("Su questo PC (Z-Image)"), tr.t("Da un cervello"), tr.t("Altro provider")]
                current: panel.cfg.image_mode || "local"
                onPicked: v => { panel.s.imageModels = []; panel.s.imageModelsMsg = ""; panel.sendCfg("image_mode", v) }
            }
            Text {
                visible: (panel.cfg.image_mode || "local") === "local"
                Layout.preferredWidth: col.width; wrapMode: Text.Wrap
                text: tr.t("Z-Image-Turbo gira sulla scheda video del PC: gratis e privato, circa un minuto per immagine.")
                color: panel.s.inkSoft; font { family: panel.s.sansFamily; pixelSize: 12 }
            }
            Chips {
                visible: panel.cfg.image_mode === "brain"
                options: (panel.cfg.providers || []).filter(p => p.kind !== "ollama").map(p => p.id)
                labels: (panel.cfg.providers || []).filter(p => p.kind !== "ollama").map(p => p.name)
                current: panel.cfg.image_provider || ""
                onPicked: v => { panel.s.imageModels = []; panel.s.send("config", { config: { image_provider: v, image_model: "" } }) }
            }
            Text {
                visible: panel.cfg.image_mode === "brain" && !(panel.cfg.providers || []).some(p => p.kind !== "ollama")
                Layout.preferredWidth: col.width; wrapMode: Text.Wrap
                text: tr.t("Nessun cervello online: aggiungine uno in Cervello (es. OpenAI, Google Gemini, OpenRouter) oppure scegli “Altro provider”.")
                color: panel.s.inkSoft; font { family: panel.s.sansFamily; pixelSize: 12 }
            }
            Chips {
                visible: panel.cfg.image_mode === "custom"
                readonly property var svc: ({
                    openai: ["https://api.openai.com/v1", "gpt-image-1"],
                    gemini: ["https://generativelanguage.googleapis.com/v1beta", "gemini-2.5-flash-image"],
                    openrouter: ["https://openrouter.ai/api/v1", "google/gemini-2.5-flash-image"],
                    xai: ["https://api.x.ai/v1", "grok-imagine-image-2.0"],
                    together: ["https://api.together.xyz/v1", "black-forest-labs/FLUX.1-schnell"],
                    custom: ["", ""] })
                options: ["openai", "gemini", "openrouter", "xai", "together", "custom"]
                labels: ["OpenAI", tr.t("Google (Nano Banana)"), "OpenRouter", tr.t("xAI (Grok)"), tr.t("Together (FLUX)"), tr.t("Altro server")]
                current: panel.cfg.image_service || "openai"
                onPicked: v => { panel.s.imageModels = []
                    panel.s.send("config", { config: { image_service: v, image_url: svc[v][0], image_model: svc[v][1] } }) }
            }
            TextField {
                visible: panel.cfg.image_mode === "custom"
                Layout.preferredWidth: col.width; text: panel.cfg.image_url || ""
                placeholderText: tr.t("Indirizzo (es. http://192.168.1.10:7860/v1)")
                color: panel.s.ink; placeholderTextColor: panel.s.inkSoft
                font { family: panel.s.sansFamily; pixelSize: 13 }
                leftPadding: 14
                background: Rectangle { implicitHeight: 38; radius: 19; color: panel.chip }
                onEditingFinished: if (text !== (panel.cfg.image_url || "")) panel.sendCfg("image_url", text.trim())
            }
            TextField {
                visible: panel.cfg.image_mode === "custom"
                Layout.preferredWidth: col.width; echoMode: TextInput.Password
                placeholderText: panel.cfg.image_key_hint ? tr.t("Chiave API salvata ({}): scrivi per cambiarla").replace("{}", panel.cfg.image_key_hint)
                                                         : tr.t("Chiave API (se il servizio la chiede)")
                color: panel.s.ink; placeholderTextColor: panel.s.inkSoft
                font { family: panel.s.sansFamily; pixelSize: 13 }
                leftPadding: 14
                background: Rectangle { implicitHeight: 38; radius: 19; color: panel.chip }
                onEditingFinished: if (text.trim()) { panel.sendCfg("image_key", text.trim()); text = "" }
            }
            RowLayout {
                visible: panel.cfg.image_mode === "brain" || panel.cfg.image_mode === "custom"
                Layout.preferredWidth: col.width; spacing: 8
                TextField {
                    id: imageModel
                    Layout.fillWidth: true; text: panel.cfg.image_model || ""
                    placeholderText: tr.t("Modello (vuoto = quello consigliato)")
                    color: panel.s.ink; placeholderTextColor: panel.s.inkSoft
                    font { family: panel.s.sansFamily; pixelSize: 13 }
                    leftPadding: 14
                    background: Rectangle { implicitHeight: 38; radius: 19; color: panel.chip }
                    onEditingFinished: if (text !== (panel.cfg.image_model || "")) panel.sendCfg("image_model", text.trim())
                }
                IconButton { text: tr.t("Trova modelli"); size: 36; tint: panel.s.ink; fill: panel.chip
                    onClicked: { panel.s.imageModelsMsg = tr.t("Cerco…")
                        panel.s.send("image_models", panel.cfg.image_mode === "brain" ? { id: panel.cfg.image_provider } : { url: panel.cfg.image_url }) } }
            }
            Chips {
                visible: (panel.cfg.image_mode === "brain" || panel.cfg.image_mode === "custom") && panel.s.imageModels.length > 0
                options: panel.s.imageModels.slice(0, 24)
                current: panel.cfg.image_model || ""
                onPicked: v => panel.sendCfg("image_model", v)
            }
            Text {
                visible: panel.s.imageModelsMsg !== "" && (panel.cfg.image_mode === "brain" || panel.cfg.image_mode === "custom")
                Layout.preferredWidth: col.width; wrapMode: Text.Wrap; text: panel.s.imageModelsMsg
                color: panel.s.inkSoft; font { family: panel.s.sansFamily; pixelSize: 12 }
            }

            Heading { text: tr.t("Risoluzione") }
            Chips {
                options: ["1024", "1536", "2048"]
                labels: [tr.t("Normale (1024)"), tr.t("Alta (1536)"), tr.t("Massima (2048)")]
                current: String(panel.cfg.image_res || 1024)
                onPicked: v => panel.sendCfg("image_res", parseInt(v))
            }
            Text {
                visible: (panel.cfg.image_mode || "local") === "local"
                Layout.preferredWidth: col.width; wrapMode: Text.Wrap
                text: tr.t("Su questo PC Z-Image arriva al massimo a 1280 pixel.")
                color: panel.s.inkSoft; font { family: panel.s.sansFamily; pixelSize: 11 }
            }
            Heading { visible: (panel.cfg.image_mode || "local") !== "local"; text: tr.t("Upscaler") }
            Chips {
                visible: (panel.cfg.image_mode || "local") !== "local"
                options: ["none", "1080p", "1440p", "4k"]
                labels: [tr.t("Nessuno"), tr.t("Full HD (1080p)"), tr.t("2K (1440p)"), "4K"]
                current: panel.cfg.image_upscale || "none"
                onPicked: v => panel.sendCfg("image_upscale", v)
            }
            Text {
                visible: (panel.cfg.image_mode || "local") !== "local"
                Layout.preferredWidth: col.width; wrapMode: Text.Wrap
                text: tr.t("L'upscaler AI lo fa un server NEXUS (es. il tuo PC con la API key): gli altri servizi lo ignorano.")
                color: panel.s.inkSoft; font { family: panel.s.sansFamily; pixelSize: 11 }
            }

            // ---------- video ----------
            Section { text: tr.t("Video") }
            Text {
                Layout.preferredWidth: col.width; wrapMode: Text.Wrap
                text: tr.t("Chi crea i video quando chiedi “fammi un video di…”. I video lunghi (anche 40-60 secondi) si fanno da soli unendo più parti: ognuna parte dall'ultimo fotogramma della precedente.")
                color: panel.s.inkSoft; font { family: panel.s.sansFamily; pixelSize: 12 }
            }
            Chips {
                options: ["custom", "brain"]
                labels: [tr.t("Altro provider"), tr.t("Da un cervello")]
                current: panel.cfg.video_mode || "custom"
                onPicked: v => { panel.s.videoModels = []; panel.s.videoModelsMsg = ""; panel.sendCfg("video_mode", v) }
            }
            Chips {
                visible: panel.cfg.video_mode === "brain"
                options: (panel.cfg.providers || []).map(p => p.id)
                labels: (panel.cfg.providers || []).map(p => p.name)
                current: panel.cfg.video_provider || ""
                onPicked: v => { panel.s.videoModels = []; panel.s.send("config", { config: { video_provider: v, video_model: "" } }) }
            }
            Chips {
                visible: (panel.cfg.video_mode || "custom") === "custom"
                readonly property var svc: ({
                    nexus: ["", "ltx-2.5-uncensored"],
                    openai: ["https://api.openai.com/v1", "sora-2"],
                    custom: ["", ""] })
                options: ["nexus", "openai", "custom"]
                labels: [tr.t("Server NEXUS (LTX)"), tr.t("OpenAI (Sora)"), tr.t("Altro server")]
                current: panel.cfg.video_service || "nexus"
                onPicked: v => { panel.s.videoModels = []
                    panel.s.send("config", { config: { video_service: v, video_url: svc[v][0], video_model: svc[v][1] } }) }
            }
            TextField {
                visible: (panel.cfg.video_mode || "custom") === "custom"
                Layout.preferredWidth: col.width; text: panel.cfg.video_url || ""
                placeholderText: tr.t("Indirizzo (es. http://100.x.y.z:11436/v1)")
                color: panel.s.ink; placeholderTextColor: panel.s.inkSoft
                font { family: panel.s.sansFamily; pixelSize: 13 }
                leftPadding: 14
                background: Rectangle { implicitHeight: 38; radius: 19; color: panel.chip }
                onEditingFinished: if (text !== (panel.cfg.video_url || "")) panel.sendCfg("video_url", text.trim())
            }
            TextField {
                visible: (panel.cfg.video_mode || "custom") === "custom"
                Layout.preferredWidth: col.width; echoMode: TextInput.Password
                placeholderText: panel.cfg.video_key_hint ? tr.t("Chiave API salvata ({}): scrivi per cambiarla").replace("{}", panel.cfg.video_key_hint)
                                                         : tr.t("Chiave API (se il servizio la chiede)")
                color: panel.s.ink; placeholderTextColor: panel.s.inkSoft
                font { family: panel.s.sansFamily; pixelSize: 13 }
                leftPadding: 14
                background: Rectangle { implicitHeight: 38; radius: 19; color: panel.chip }
                onEditingFinished: if (text.trim()) { panel.sendCfg("video_key", text.trim()); text = "" }
            }
            RowLayout {
                Layout.preferredWidth: col.width; spacing: 8
                TextField {
                    Layout.fillWidth: true; text: panel.cfg.video_model || ""
                    placeholderText: tr.t("Modello (vuoto = quello consigliato)")
                    color: panel.s.ink; placeholderTextColor: panel.s.inkSoft
                    font { family: panel.s.sansFamily; pixelSize: 13 }
                    leftPadding: 14
                    background: Rectangle { implicitHeight: 38; radius: 19; color: panel.chip }
                    onEditingFinished: if (text !== (panel.cfg.video_model || "")) panel.sendCfg("video_model", text.trim())
                }
                IconButton { text: tr.t("Trova modelli"); size: 36; tint: panel.s.ink; fill: panel.chip
                    onClicked: { panel.s.videoModelsMsg = tr.t("Cerco…")
                        panel.s.send("video_models", panel.cfg.video_mode === "brain" ? { id: panel.cfg.video_provider } : { url: panel.cfg.video_url }) } }
            }
            Chips {
                visible: panel.s.videoModels.length > 0
                options: panel.s.videoModels.slice(0, 24)
                current: panel.cfg.video_model || ""
                onPicked: v => panel.sendCfg("video_model", v)
            }
            Text {
                visible: panel.s.videoModelsMsg !== ""
                Layout.preferredWidth: col.width; wrapMode: Text.Wrap; text: panel.s.videoModelsMsg
                color: panel.s.inkSoft; font { family: panel.s.sansFamily; pixelSize: 12 }
            }
            Heading { text: tr.t("Risoluzione") }
            Chips {
                options: ["576", "448"]
                labels: [tr.t("Normale (1024×576)"), tr.t("Veloce (768×448)")]
                current: String(panel.cfg.video_res || "576")
                onPicked: v => panel.sendCfg("video_res", v)
            }
            Heading { text: tr.t("Upscaler") }
            Chips {
                options: ["none", "1080p", "1440p"]
                labels: [tr.t("Nessuno"), tr.t("Full HD (1080p)"), tr.t("2K (1440p)")]
                current: panel.cfg.video_upscale || "none"
                onPicked: v => panel.sendCfg("video_upscale", v)
            }
            Chips {
                visible: (panel.cfg.video_upscale || "none") !== "none"
                options: ["realesrgan", "seedvr2"]
                labels: [tr.t("Veloce (Real-ESRGAN)"), tr.t("Più dettagli (SeedVR2, molto più lento)")]
                current: panel.cfg.video_upscaler || "realesrgan"
                onPicked: v => panel.sendCfg("video_upscaler", v)
            }
            Heading { text: tr.t("Montaggio") }
            Chips {
                options: ["cut", "fade"]
                labels: [tr.t("Parti attaccate"), tr.t("Dissolvenza fra le parti")]
                current: panel.cfg.video_transition || "cut"
                onPicked: v => panel.sendCfg("video_transition", v)
            }
            Chips {
                options: ["off", "on"]
                labels: [tr.t("Senza sfumature"), tr.t("Sfuma dal nero all'inizio e alla fine")]
                current: panel.cfg.video_fade ? "on" : "off"
                onPicked: v => panel.sendCfg("video_fade", v === "on")
            }
            Chips {
                options: ["mp4", "whatsapp"]
                labels: [tr.t("Qualità piena"), tr.t("Leggero per WhatsApp (720p)")]
                current: panel.cfg.video_format || "mp4"
                onPicked: v => panel.sendCfg("video_format", v)
            }
            Text {
                Layout.preferredWidth: col.width; wrapMode: Text.Wrap
                text: tr.t("Durata, titolo, voce narrante e foto da animare chiedili a parole: «fammi un video di 40 secondi di una volpe nella neve, con il titolo Inverno».")
                color: panel.s.inkSoft; font { family: panel.s.sansFamily; pixelSize: 11 }
            }

            Section { text: tr.t("Trascrizione") }
            Chips {
                options: ["large", "turbo", "small", "remote"]
                labels: [tr.t("Massima (più lenta)"), tr.t("Precisa"), tr.t("Leggera"), tr.t("Online (API)")]
                current: panel.cfg.stt_mode === "remote" ? "remote"
                       : panel.cfg.stt_model === "small" ? "small" : panel.cfg.stt_model === "large-v3" ? "large" : "turbo"
                onPicked: v => {
                    if (v === "remote") panel.s.send("config", { config: { stt_mode: "remote" } })
                    else panel.s.send("config", { config: { stt_mode: "local",
                        stt_model: v === "small" ? "small" : v === "large" ? "large-v3" : "large-v3-turbo" } })
                }
            }
            Text {
                visible: panel.cfg.stt_mode === "remote"
                Layout.preferredWidth: col.width; wrapMode: Text.Wrap
                text: tr.t("Usa il provider scelto qui sotto (OpenAI o Groq). Per Groq il modello è whisper-large-v3-turbo.")
                color: panel.s.inkSoft; font { family: panel.s.sansFamily; pixelSize: 12 }
            }
            Chips {
                visible: panel.cfg.stt_mode === "remote"
                options: (panel.cfg.providers || []).filter(p => p.kind !== "ollama").map(p => p.id)
                labels: (panel.cfg.providers || []).filter(p => p.kind !== "ollama").map(p => p.name)
                current: panel.cfg.stt_provider || ""
                onPicked: v => panel.sendCfg("stt_provider", v)
            }
            TextField {
                visible: panel.cfg.stt_mode === "remote"
                Layout.preferredWidth: col.width; text: panel.cfg.stt_remote_model || "whisper-1"
                color: panel.s.ink; font { family: panel.s.sansFamily; pixelSize: 13 }
                leftPadding: 14
                background: Rectangle { implicitHeight: 38; radius: 19; color: panel.chip }
                onEditingFinished: if (text.trim()) panel.sendCfg("stt_remote_model", text.trim())
            }

            // ---------- esci ----------
            IconButton {
                Layout.preferredWidth: col.width; Layout.topMargin: 24
                text: tr.t("Esci da NEXUS"); size: 42; tint: "white"; fill: "#d9364b"
                onClicked: nexus.quit()
            }
            Text {
                Layout.preferredWidth: col.width; wrapMode: Text.Wrap; Layout.bottomMargin: 10
                text: tr.t("Chiude il notch. Il backend resta acceso: per riaprire lancia “nexus” o riavvia il PC.")
                color: panel.s.inkSoft; font { family: panel.s.sansFamily; pixelSize: 11 }
            }
        }
    }

    // velo + modulo provider
    Rectangle {
        anchors.fill: parent; radius: panel.radius
        color: Qt.rgba(0, 0, 0, 0.35); visible: panel.providerOpen
        MouseArea { anchors.fill: parent; onClicked: panel.providerOpen = false }
    }
    ProviderEditor {
        id: editor
        store: panel.s
        visible: panel.providerOpen
        anchors.horizontalCenter: parent.horizontalCenter
        y: 40
        width: parent.width - 28
        onClosed: panel.providerOpen = false
        Timer { running: panel.s.providerEditorRequest; interval: 2500
            onTriggered: { editor.open(null); editor.pickPreset("groq"); panel.providerOpen = true } }
    }

    ColorPicker {
        id: picker
        store: panel.s
        visible: panel.editing !== ""
        anchors.horizontalCenter: parent.horizontalCenter
        y: 90
        width: parent.width - 40
        onPicked: c => {
            if (panel.editing === "led") panel.s.led = c
            else if (panel.editing === "accent") panel.s.accent = c
            else if (panel.editing === "shell") panel.s.shellCustom = c
            else if (panel.editing === "bg") panel.s.bgCustom = c
        }
        onReset: {
            if (panel.editing === "accent") panel.s.accent = "#00000000"
            else if (panel.editing === "shell") panel.s.shellCustom = "#00000000"
            else if (panel.editing === "bg") panel.s.bgCustom = "#00000000"
            panel.editing = ""
        }
        onClosed: panel.editing = ""
    }
}
