import QtQuick
import QtQuick.Layouts

// Agenti di programmazione al lavoro (Claude Code, Codex, Gemini, opencode): a che punto sono e,
// quando chiedono un permesso, i tasti Sì / Sempre / No. I comandi pericolosi si confermano solo da qui.
Column {
    id: panel
    required property var s
    property int maxRows: 4
    property int fontSize: 12
    readonly property var rows: (s.agents || []).filter(a => a.pending || ["starting", "idle", "working", "question"].indexOf(a.status) >= 0
                                                              || (Date.now() / 1000 - a.updated) < 120).slice(0, maxRows)
    visible: rows.length > 0
    spacing: 4

    function statusText(a) {
        if (a.pending) return tr.t("chiede il permesso")
        switch (a.status) {
        case "starting": return tr.t("si avvia…")
        case "idle":
        case "working": return (panel.s.agentSteps[a.id] || tr.t("lavora…"))
        case "question": return tr.t("ti ha fatto una domanda")
        case "done": return tr.t("ha finito")
        case "error": return tr.t("errore") + (a.error ? ": " + a.error : "")
        case "stopped": return tr.t("fermato")
        }
        return a.status
    }

    Repeater {
        model: panel.rows
        Column {
            id: row
            required property var modelData
            readonly property var a: modelData
            width: panel.width
            spacing: 3
            RowLayout {
                width: parent.width
                spacing: 8
                Rectangle {
                    width: 26; height: 18; radius: 6
                    color: row.a.pending ? Qt.rgba(1, 0.75, 0.2, 0.3) : "#1c232c"
                    Text { anchors.centerIn: parent; text: row.a.id; color: "#dfe6ec"
                           font { family: panel.s.sansFamily; pixelSize: 10; weight: Font.Bold } }
                }
                Text {
                    text: "🤖 " + row.a.label + " · " + row.a.folder
                    color: "#c9d1da"; elide: Text.ElideRight; Layout.maximumWidth: 220
                    font { family: panel.s.sansFamily; pixelSize: panel.fontSize; weight: Font.DemiBold }
                }
                Text {
                    text: panel.statusText(row.a)
                    color: row.a.pending || row.a.status === "question" ? panel.s.thinkAmber
                         : row.a.status === "error" ? "#ff7a7a" : "#6e7984"
                    elide: Text.ElideRight; Layout.fillWidth: true
                    font { family: panel.s.sansFamily; pixelSize: panel.fontSize - 1 }
                }
                IconButton {
                    visible: ["starting", "idle", "working", "permission", "question"].indexOf(row.a.status) >= 0
                    glyph: "close"; size: 22; tint: "#e8edf2"; tip: tr.t("Ferma questo agente")
                    onClicked: panel.s.send("agent_stop", { id: row.a.id })
                }
            }
            // la richiesta di permesso
            RowLayout {
                visible: !!row.a.pending
                width: parent.width
                spacing: 6
                Text {
                    text: row.a.pending ? ((row.a.pending.danger ? "⚠ " : "") + row.a.pending.title) : ""
                    color: row.a.pending && row.a.pending.danger ? "#ff9a7a" : "#eef2f5"
                    wrapMode: Text.Wrap; maximumLineCount: 3; elide: Text.ElideRight; Layout.fillWidth: true
                    font { family: "monospace"; pixelSize: panel.fontSize }
                }
                IconButton { text: tr.t("Sì"); size: 28; tint: "#1a1306"; fill: panel.s.thinkAmber
                    onClicked: panel.s.send("agent_answer", { id: row.a.id, perm: row.a.pending.id, choice: "yes" }) }
                IconButton { visible: !!row.a.pending && row.a.pending.always && !row.a.pending.danger
                    text: tr.t("Sempre"); size: 28; tint: "#e8edf2"; fill: "#2b3440"
                    onClicked: panel.s.send("agent_answer", { id: row.a.id, perm: row.a.pending.id, choice: "always" }) }
                IconButton { text: tr.t("No"); size: 28; tint: "#e8edf2"; fill: "#232a33"
                    onClicked: panel.s.send("agent_answer", { id: row.a.id, perm: row.a.pending.id, choice: "no" }) }
            }
            // ultima risposta quando ha finito o fa una domanda (per rispondere: scrivi "a Claude: …" o parla)
            Text {
                visible: !row.a.pending && (row.a.status === "question" || row.a.status === "done") && row.a.last !== ""
                width: parent.width
                text: row.a.last
                color: "#9aa6b2"; wrapMode: Text.Wrap; maximumLineCount: 3; elide: Text.ElideRight
                font { family: panel.s.sansFamily; pixelSize: panel.fontSize - 1 }
            }
        }
    }
}
