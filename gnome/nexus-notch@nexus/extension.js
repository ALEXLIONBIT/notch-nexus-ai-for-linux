// NEXUS nella barra di GNOME: una pillola a sinistra con il volto LED, il fumetto mentre lavora e il menu dei comandi.
// Parla con il backend come l'interfaccia Qt (TCP locale, un JSON per riga). A schermo intero sparisce con la barra.
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

import {Control} from './control.js';
import {Guide} from './guide.js';
import {COLS, ROWS, DEFAULT_LOOK, dots} from './face.js';

const PORT = Number(GLib.getenv('NEXUS_PORT') ?? 8765);
const ITALIAN = GLib.get_language_names()[0].startsWith('it');
const tr = (it, en) => ITALIAN ? it : en;
const RED = [1.0, 0.35, 0.43], AMBER = [1.0, 0.78, 0.38], GREY = [0.36, 0.39, 0.44];
const REPLY_SECONDS = 6;

function label(style, wrap = true) {
    const l = new St.Label({style_class: style, x_expand: true});
    if (wrap) {
        l.clutter_text.line_wrap = true;
        l.clutter_text.line_wrap_mode = Pango.WrapMode.WORD_CHAR;
        l.clutter_text.ellipsize = Pango.EllipsizeMode.NONE;
    }
    return l;
}

function button(text, action, extra = '') {
    const b = new St.Button({label: text, style_class: `nexus-button ${extra}`, can_focus: true});
    b.connect('clicked', action);
    return b;
}

/** Stato, quello che hai detto, la risposta e la conferma: lo stesso blocco nel fumetto e nel menu. */
class Card {
    constructor(style, confirm, agentAnswer) {
        this._agentAnswer = agentAnswer;
        this.actor = new St.BoxLayout({style_class: style, orientation: Clutter.Orientation.VERTICAL});
        this._title = label('nexus-title');
        this._you = label('nexus-you');
        this._reply = label('');
        this._question = label('nexus-title');
        this._answers = new St.BoxLayout({style_class: 'nexus-buttons'});
        this._answers.add_child(button(tr('Sì, procedi', 'Yes, go on'), () => confirm(true), 'nexus-yes'));
        this._answers.add_child(button('No', () => confirm(false)));
        // i permessi chiesti dagli agenti di programmazione (i comandi pericolosi si confermano solo col tasto)
        this._agents = new St.BoxLayout({style_class: 'nexus-agents', orientation: Clutter.Orientation.VERTICAL});
        for (const child of [this._title, this._you, this._reply, this._question, this._answers, this._agents])
            this.actor.add_child(child);
    }

    update(s) {
        this._title.text = s.title;
        this._you.text = s.transcript ? tr('Tu: ', 'You: ') + s.transcript : '';
        this._you.visible = !!s.transcript;
        const reply = s.say || s.reply;
        this._reply.text = reply.length > 600 ? `${reply.slice(0, 600)}…` : reply;
        this._reply.visible = !!reply;
        this._question.text = s.confirmText;
        this._question.visible = this._answers.visible = !!s.confirmText;
        this._agents.destroy_all_children();
        for (const a of s.agents.filter(x => x.pending)) {
            const {id: perm, title, danger, always} = a.pending;
            const ask = label('nexus-title');
            ask.text = `${danger ? '⚠ ' : ''}${a.label} · ${a.folder}: ${title}`;
            const row = new St.BoxLayout({style_class: 'nexus-buttons'});
            const answer = choice => () => this._agentAnswer(a.id, perm, choice);
            row.add_child(button(tr('Sì', 'Yes'), answer('yes'), 'nexus-yes'));
            if (always && !danger)
                row.add_child(button(tr('Sempre', 'Always'), answer('always')));
            row.add_child(button('No', answer('no')));
            this._agents.add_child(ask);
            this._agents.add_child(row);
        }
        this._agents.visible = this._agents.get_n_children() > 0;
    }
}

/** Il collegamento con il backend: si riconnette da solo. */
class Link {
    constructor(onMessage, onState) {
        this._onMessage = onMessage;
        this._onState = onState;
        this._cancel = new Gio.Cancellable();
        this._connection = null;
        this._retry = 0;
        this._connect();
    }

    _connect() {
        new Gio.SocketClient().connect_to_host_async('127.0.0.1', PORT, this._cancel, (client, result) => {
            try {
                this._connection = client.connect_to_host_finish(result);
            } catch {
                this._later();
                return;
            }
            this._onState(true);
            this._read(new Gio.DataInputStream({base_stream: this._connection.get_input_stream()}));
        });
    }

    _read(stream) {
        stream.read_line_async(GLib.PRIORITY_DEFAULT, this._cancel, (source, result) => {
            let line = null;
            try {
                [line] = source.read_line_finish_utf8(result);
            } catch {
                line = null;
            }
            if (this._cancel.is_cancelled())
                return;
            if (line === null) {
                this._drop();
                return;
            }
            try {
                this._onMessage(JSON.parse(line));
            } catch (e) {
                console.warn(`NEXUS: ${e.message}`);
            }
            this._read(stream);
        });
    }

    send(type, data = {}) {
        try {
            this._connection?.get_output_stream().write_all(
                new TextEncoder().encode(`${JSON.stringify({type, ...data})}\n`), null);
        } catch {
            this._drop();
        }
    }

    _drop() {
        if (!this._connection)
            return;
        this._connection.close(null);
        this._connection = null;
        this._onState(false);
        this._later();
    }

    _later() {
        if (this._cancel.is_cancelled() || this._retry)
            return;
        this._retry = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 2, () => {
            this._retry = 0;
            this._connect();
            return GLib.SOURCE_REMOVE;
        });
    }

    destroy() {
        this._cancel.cancel();
        if (this._retry)
            GLib.source_remove(this._retry);
        this._retry = 0;
        this._connection?.close(null);
        this._connection = null;
    }
}

export default class NexusNotch extends Extension {
    enable() {
        this._s = {connected: false, st: 'loading', detail: '', transcript: '', reply: '', say: '', confirmId: '', confirmText: '', agents: []};
        this._control = new Control(this.path);
        this._guide = new Guide();
        this._hold = 0;
        this._sayClear = 0;
        this._look = DEFAULT_LOOK;
        this._level = this._t = this._anim = 0;

        this._button = new PanelMenu.Button(0.0, 'NEXUS', false);
        const pill = new St.BoxLayout({style_class: 'nexus-pill', y_expand: true});
        this._face = new St.DrawingArea({y_align: Clutter.ActorAlign.CENTER});
        this._face.set_size(54 * this._scale(), 24 * this._scale());
        this._face.connect('repaint', area => this._drawFace(area));
        this._status = new St.Label({style_class: 'nexus-status', y_align: Clutter.ActorAlign.CENTER});
        this._status.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        this._status.style = 'max-width: 16em;';
        this._dot = new St.Widget({style_class: 'nexus-dot', y_align: Clutter.ActorAlign.CENTER});
        for (const child of [this._face, this._status, this._dot])
            pill.add_child(child);
        this._button.add_child(pill);
        this._buildMenu();
        Main.panel.addToStatusArea(this.uuid, this._button, 1, 'left'); // subito dopo "Attività"

        // il fumetto non prende la tastiera: NEXUS intanto può scrivere e cliccare nelle tue finestre
        this._bubble = new Card('nexus-bubble', ok => this._confirm(ok), (...a) => this._agentAnswer(...a));
        this._bubble.actor.reactive = true;
        this._holder = new St.Widget({layout_manager: new Clutter.BinLayout()});
        this._holder.add_child(this._bubble.actor);
        Main.layoutManager.addTopChrome(this._holder, {trackFullscreen: true});
        this._bubble.actor.hide();

        this._link = new Link(m => this._message(m), up => {
            this._s.connected = up;
            if (!up) {
                this._guide.clear();          // disegni e note restano anche se NEXUS si riavvia
                this._guide.control(false);
            }
            if (!up)
                Object.assign(this._s, {st: 'loading', say: '', reply: '', transcript: '', confirmText: '', agents: []});
            this._update();
        });
        this._update();
    }

    disable() {
        this._control.destroy();
        this._control = null;
        this._link.destroy();
        this._guide.destroy();
        this._guide = null;
        for (const id of [this._hold, this._sayClear, this._anim]) {
            if (id)
                GLib.source_remove(id);
        }
        this._hold = this._sayClear = this._anim = 0;
        Main.layoutManager.removeChrome(this._holder);
        this._holder.destroy();
        this._button.destroy();
        this._link = this._holder = this._bubble = this._card = this._button = null;
        this._face = this._status = this._dot = this._entry = this._stop = null;
    }

    _scale() {
        return St.ThemeContext.get_for_stage(global.stage).scale_factor;
    }

    _buildMenu() {
        const item = new PopupMenu.PopupBaseMenuItem({activate: false, hover: false, can_focus: false});
        const box = new St.BoxLayout({style_class: 'nexus-panel', orientation: Clutter.Orientation.VERTICAL});
        this._card = new Card('nexus-panel', ok => this._confirm(ok), (...a) => this._agentAnswer(...a));
        this._entry = new St.Entry({hint_text: tr('Scrivi a NEXUS…', 'Write to NEXUS…'), can_focus: true, x_expand: true});
        this._entry.clutter_text.connect('activate', () => {
            const text = this._entry.text.trim();
            if (!text)
                return;
            this._link.send('text', {text, files: []});
            this._entry.text = '';
            this._button.menu.close();
        });
        const row = new St.BoxLayout({style_class: 'nexus-buttons'});
        const act = (type, data) => () => {
            this._button.menu.close();
            this._link.send(type, data);
        };
        this._stop = button(tr('Ferma', 'Stop'), act('stop'));
        row.add_child(button(tr('Parla', 'Talk'), act('listen')));
        row.add_child(this._stop);
        row.add_child(button(tr('Chat', 'Chat'), act('ui', {open: 'chat'})));
        row.add_child(button(tr('Schermo intero', 'Full screen'), act('ui', {open: 'face'})));
        for (const child of [this._card.actor, this._entry, row])
            box.add_child(child);
        item.add_child(box);
        this._button.menu.addMenuItem(item);
        this._button.menu.connect('open-state-changed', () => this._update());
    }

    _confirm(ok) {
        this._link.send('confirm', {id: this._s.confirmId, ok});
        this._s.confirmText = '';
        this._update();
    }

    _agentAnswer(id, perm, choice) {
        this._link.send('agent_answer', {id, perm, choice});
    }

    _after(seconds, action) {
        return GLib.timeout_add(GLib.PRIORITY_DEFAULT, seconds * 1000, () => {
            action();
            return GLib.SOURCE_REMOVE;
        });
    }

    _message(m) {
        const s = this._s;
        switch (m.type) {
        case 'highlight':
            this._guide.show(m.items ?? []);
            return;
        case 'draw':
            this._guide.draw(m.items ?? [], !!m.clear);
            return;
        case 'control':
            this._guide.control(!!m.on, !!m.stop_keys);
            return;
        case 'look':
            this._look = {...DEFAULT_LOOK, ...m.look};
            break;
        case 'level':
            this._level = m.v ?? 0;
            return;
        case 'state':
            s.st = m.state;
            s.detail = m.detail ?? '';
            break;
        case 'transcript':
            s.transcript = m.text ?? '';
            break;
        case 'reply':
            s.reply = m.text ?? '';
            if (this._hold)
                GLib.source_remove(this._hold);
            this._hold = this._after(REPLY_SECONDS, () => {
                this._hold = 0;
                this._update();
            });
            break;
        case 'say':
            if (this._sayClear)
                GLib.source_remove(this._sayClear);
            this._sayClear = 0;
            s.say = m.text ?? '';
            if (s.say && m.last) {
                this._sayClear = this._after((m.dur ?? 0) + 2.5, () => {
                    this._sayClear = 0;
                    s.say = '';
                    this._update();
                });
            }
            break;
        case 'confirm':
            s.confirmId = m.id ?? '';
            s.confirmText = m.text ?? '';
            break;
        case 'agents':
            s.agents = m.list ?? [];
            break;
        case 'session':
            if (m.start)
                s.transcript = s.reply = '';
            break;
        default:
            return;
        }
        this._update();
    }

    _color() {
        const {connected, st} = this._s;
        if (!connected)
            return GREY;
        if (st === 'listening' || st === 'error')
            return RED;
        return st === 'thinking' || st === 'acting' ? AMBER
            : [1, 3, 5].map(i => parseInt(this._look.accent.slice(i, i + 2), 16) / 255);
    }

    _title() {
        const {st, detail} = this._s;
        const names = {
            listening: tr('Ti ascolto', 'Listening'), thinking: tr('Ci penso', 'Thinking'), speaking: tr('Sto parlando', 'Speaking'),
            acting: detail || tr('Lo faccio', 'On it'), loading: detail || tr('Mi sto accendendo', 'Waking up'),
            error: detail || tr('Qualcosa è andato storto', 'Something went wrong'),
        };
        return names[st] ?? (detail || tr('Pronto', 'Ready'));
    }

    _busy() {
        const s = this._s;
        return s.connected && (!['idle', 'loading'].includes(s.st) || !!s.confirmText || !!s.say || s.agents.some(a => a.pending));
    }

    _update() {
        const s = this._s, busy = this._busy();
        this._button.container.visible = s.connected; // NEXUS spento: niente pillola nella barra
        if (!s.connected)
            this._button.menu.close();
        const view = {...s, title: this._title()};
        this._card.update(view);
        this._bubble.update(view);
        this._stop.visible = busy;
        this._status.text = view.title;
        this._status.visible = busy;
        const [r, g, b] = this._color().map(c => Math.round(c * 255));
        this._dot.style = `background-color: rgb(${r}, ${g}, ${b});`;
        this._face.queue_repaint();
        this._animate(busy);

        const show = !this._button.menu.isOpen && (busy || (!!s.reply && !!this._hold));
        this._bubble.actor.visible = show;
        if (show) {
            const monitor = Main.layoutManager.primaryMonitor;
            const [x] = this._button.get_transformed_position();
            this._holder.set_position(Math.max(monitor.x + 8, Math.round(x)), monitor.y + Main.panel.height + 6);
        }
    }

    /** Il volto si muove solo mentre NEXUS lavora: a riposo la barra non viene ridisegnata. */
    _animate(busy) {
        if (busy && !this._anim) {
            this._anim = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 100, () => {
                this._t += 0.1;
                this._face.queue_repaint();
                return GLib.SOURCE_CONTINUE;
            });
        } else if (!busy && this._anim) {
            GLib.source_remove(this._anim);
            this._anim = 0;
        }
    }

    /** La faccina di Personalizza: stessi occhi, bocca e colori della finestra di NEXUS. */
    _drawFace(area) {
        const cr = area.get_context();
        const [width, height] = area.get_surface_size();
        const cell = Math.min(width / COLS, height / ROWS);
        const {st, connected} = this._s, look = this._look;
        const rgb = hex => [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16) / 255);
        for (const [x, y, b, c] of dots(look, connected ? st : 'loading', this._t, this._level)) {
            const hex = c >= 2 ? look.palette[c - 2] ?? look.led : c === -1 ? look.accent : look.led;
            cr.setSourceRGBA(...rgb(hex), b);
            const px = (x + 0.5) * cell, py = (y + 0.5) * cell, radius = cell * 0.5;
            if (look.dotShape === 'quadrati')
                cr.rectangle(px - radius, py - radius, radius * 2, radius * 2);
            else
                cr.arc(px, py, radius * 1.1, 0, 2 * Math.PI);
            cr.fill();
        }
        cr.$dispose();
    }
}
