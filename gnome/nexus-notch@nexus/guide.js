// I segni che indicano dove cliccare, i disegni, le scritte, le note e la cornice di "sto usando il PC".
// I clic passano alle finestre sotto: si possono cliccare solo le note (la × le chiude).
import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const SECONDS = 8;
const ACCENT = [1.0, 0.78, 0.38];
const ITALIAN = GLib.get_language_names()[0].startsWith('it');
const COLORS = {
    giallo: [1.0, 0.82, 0.25], rosso: [1.0, 0.3, 0.3], verde: [0.3, 0.85, 0.45], blu: [0.25, 0.55, 1.0],
    bianco: [1.0, 1.0, 1.0], nero: [0.05, 0.05, 0.05], rosa: [1.0, 0.45, 0.75],
};

// non reattivo: Clutter non lo "vede" sotto il mouse, quindi i clic arrivano alle finestre
function addOverlay(actor) {
    actor.reactive = false;
    Main.layoutManager.addTopChrome(actor);
}

function removeOverlay(actor) {
    Main.layoutManager.removeChrome(actor);
    actor.destroy();
}

/** Dove sta un segno, in pixel dello schermo. */
function place(item, width, height) {
    const x = item.x / 1000 * width, y = item.y / 1000 * height;
    const w = item.w ? item.w / 1000 * width + 14 : 72, h = item.h ? item.h / 1000 * height + 14 : 72;
    return {x, y, w, h};
}

function draw(area, items) {
    const cr = area.get_context();
    const [width, height] = area.get_surface_size();
    for (const item of items) {
        const {x, y, w, h} = place(item, width, height);
        // un bordo scuro sotto e il colore sopra: si vede su sfondi chiari e scuri
        for (const [line, color] of [[9, [0, 0, 0, 0.55]], [5, [...ACCENT, 1]]]) {
            cr.setLineWidth(line);
            cr.setSourceRGBA(...color);
            if (item.shape === 'riquadro') {
                cr.rectangle(x - w / 2, y - h / 2, w, h);
            } else if (item.shape === 'freccia') {
                const dx = x > width / 2 ? -1 : 1, dy = y > height / 2 ? -1 : 1;
                const tx = x + dx * 16, ty = y + dy * 16;
                cr.moveTo(x + dx * 120, y + dy * 90);
                cr.lineTo(tx, ty);
                const angle = Math.atan2(ty - (y + dy * 90), tx - (x + dx * 120));
                for (const side of [-0.45, 0.45]) {
                    cr.moveTo(tx, ty);
                    cr.lineTo(tx - 24 * Math.cos(angle + side), ty - 24 * Math.sin(angle + side));
                }
            } else {
                cr.save();
                cr.translate(x, y);
                cr.scale(Math.max(w, 72) / 2, Math.max(h, 56) / 2);
                cr.arc(0, 0, 1, 0, 2 * Math.PI);
                cr.restore();
            }
            cr.stroke();
        }
    }
    cr.$dispose();
}

// i disegni: tratti in millesimi dello schermo; con "center", in millesimi dell'altezza attorno al centro
function sketch(area, paths) {
    const cr = area.get_context();
    const [width, height] = area.get_surface_size();
    cr.setLineCap(1);   // tondo
    cr.setLineJoin(1);
    for (const path of paths) {
        const point = path.center
            ? ([u, v]) => [(path.center[0] * width + u * height) / 1000, (path.center[1] / 1000 + v / 1000) * height]
            : ([x, y]) => [x / 1000 * width, y / 1000 * height];
        const color = COLORS[path.color] ?? COLORS.giallo;
        const edge = path.color === 'nero' ? [1, 1, 1, 0.6] : [0, 0, 0, 0.55];
        for (const [line, rgba] of [[10, edge], [6, [...color, 1]]]) {
            cr.setLineWidth(line);
            cr.setSourceRGBA(...rgba);
            for (const stroke of path.strokes) {
                const points = stroke.map(point);
                points.forEach(([x, y], i) => i ? cr.lineTo(x, y) : cr.moveTo(x, y));
                if (path.arrow && points.length > 1) {
                    const [[ax, ay], [bx, by]] = points.slice(-2);
                    const angle = Math.atan2(by - ay, bx - ax);
                    for (const side of [-0.45, 0.45]) {
                        cr.moveTo(bx, by);
                        cr.lineTo(bx - 28 * Math.cos(angle + side), by - 28 * Math.sin(angle + side));
                    }
                }
                cr.stroke();
            }
        }
    }
    cr.$dispose();
}

export class Guide {
    constructor() {
        this._paths = [];       // disegni, scritte e note restano finché non si tolgono
        this._canvas = null;
        this._texts = [];
        this._notes = [];
        this._marks = [];
        this._frame = [];
        this._timeout = 0;
    }

    show(items) {
        this.clear();
        if (!items.length)
            return;
        const width = global.stage.width, height = global.stage.height;
        const area = new St.DrawingArea();
        area.set_size(width, height);
        area.connect('repaint', a => draw(a, items));
        addOverlay(area);
        area.queue_repaint();
        this._marks.push(area);
        for (const item of items) {
            if (!item.label)
                continue;
            const label = new St.Label({style_class: 'nexus-note', text: item.label});
            addOverlay(label);
            const {x, y, h} = place(item, width, height);
            const [, natural] = label.get_preferred_width(-1);
            const top = item.shape === 'freccia' ? y + (y > height / 2 ? -128 : 98) : y + Math.max(h, 56) / 2 + 12;
            label.set_position(Math.round(Math.max(8, Math.min(width - natural - 8, x - natural / 2))),
                Math.round(Math.max(8, Math.min(height - 48, top))));
            this._marks.push(label);
        }
        this._timeout = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, SECONDS, () => {
            this._timeout = 0;
            this.clear();
            return GLib.SOURCE_REMOVE;
        });
    }

    /** Aggiunge disegni, scritte e note; con wipe toglie tutto quello che c'era. */
    draw(items, wipe) {
        if (wipe)
            this.wipe();
        const width = global.stage.width, height = global.stage.height;
        for (const item of items) {
            if (item.kind === 'path') {
                this._paths.push(item);
                if (this._paths.length > 200)
                    this._paths.shift();
                if (!this._canvas) {
                    this._canvas = new St.DrawingArea();
                    this._canvas.set_size(width, height);
                    this._canvas.connect('repaint', a => sketch(a, this._paths));
                    addOverlay(this._canvas);
                }
                this._canvas.queue_repaint();
            } else if (item.kind === 'text') {
                this._write(item, width, height);
            } else if (item.kind === 'note') {
                this._note(item, width, height);
            }
        }
    }

    _write(item, width, height) {
        const [r, g, b] = (COLORS[item.color] ?? COLORS.giallo).map(v => Math.round(v * 255));
        const shadow = item.color === 'nero' ? 'white' : 'black';
        const label = new St.Label({
            text: item.text,
            style: `font-size: 34px; font-weight: bold; color: rgb(${r},${g},${b}); text-shadow: 0 2px 6px ${shadow};`,
        });
        label.clutter_text.line_wrap = true;
        label.clutter_text.ellipsize = Pango.EllipsizeMode.NONE;
        addOverlay(label);
        this._texts.push(label);
        const [, natural] = label.get_preferred_width(-1);
        const w = Math.min(natural, width * 0.8);
        label.width = w;
        const [, tall] = label.get_preferred_height(w);
        label.set_position(Math.round(Math.max(8, Math.min(width - w - 8, item.x / 1000 * width - w / 2))),
            Math.round(Math.max(40, Math.min(height - tall - 8, item.y / 1000 * height - tall / 2))));
    }

    _note(item, width, height) {
        // in verticale: solo così l'altezza tiene conto del testo andato a capo
        const note = new St.BoxLayout({style_class: 'nexus-sticky', reactive: true, orientation: Clutter.Orientation.VERTICAL});
        const close = new St.Button({style_class: 'nexus-sticky-close', label: '×', can_focus: true,
            x_align: Clutter.ActorAlign.END});
        close.connect('clicked', () => {
            this._notes = this._notes.filter(n => n !== note);
            removeOverlay(note);
        });
        const text = new St.Label({text: item.text});
        text.clutter_text.line_wrap = true;
        text.clutter_text.line_wrap_mode = Pango.WrapMode.WORD_CHAR;
        text.clutter_text.ellipsize = Pango.EllipsizeMode.NONE;
        note.add_child(close);
        note.add_child(text);
        Main.layoutManager.addTopChrome(note);
        const wide = 260 * St.ThemeContext.get_for_stage(global.stage).scale_factor;
        note.width = wide;
        const [, tall] = note.get_preferred_height(wide);
        let x = width - wide - 24, y = 56;
        if (item.x !== undefined) {
            x = item.x / 1000 * width - wide / 2;
            y = item.y / 1000 * height - tall / 2;
        } else {
            // in colonna sul bordo destro, sotto le note che ci sono già
            for (const other of this._notes)
                y = Math.max(y, other.y + other.get_preferred_height(wide)[1] + 12);
        }
        note.set_position(Math.round(Math.max(8, Math.min(width - wide - 8, x))),
            Math.round(Math.max(40, Math.min(height - tall - 8, y))));
        this._notes.push(note);
    }

    /** Toglie disegni, scritte e note. */
    wipe() {
        this._paths = [];
        if (this._canvas)
            removeOverlay(this._canvas);
        this._canvas = null;
        this._texts.splice(0).forEach(removeOverlay);
        this._notes.splice(0).forEach(removeOverlay);
    }

    clear() {
        if (this._timeout)
            GLib.source_remove(this._timeout);
        this._timeout = 0;
        this._marks.splice(0).forEach(removeOverlay);
    }

    /** La cornice e la scritta mentre NEXUS usa mouse, tastiera e finestre. */
    control(on, stopKeys) {
        this._frame.splice(0).forEach(removeOverlay);
        if (!on)
            return;
        const monitor = Main.layoutManager.primaryMonitor;
        const border = new St.Widget({style_class: 'nexus-frame'});
        border.set_position(monitor.x, monitor.y);
        border.set_size(monitor.width, monitor.height);
        addOverlay(border);
        let text = ITALIAN ? 'NEXUS sta usando il PC' : 'NEXUS is using your computer';
        if (stopKeys)
            text += ITALIAN ? ' · muovi il mouse per la pausa, Esc due volte per fermarlo'
                : ' · move the mouse to pause, press Esc twice to stop';
        const hint = new St.Label({style_class: 'nexus-note', text});
        addOverlay(hint);
        const [, natural] = hint.get_preferred_width(-1);
        hint.set_position(Math.round(monitor.x + (monitor.width - natural) / 2),
            monitor.y + monitor.height - 56);
        this._frame.push(border, hint);
    }

    destroy() {
        this.wipe();
        this.clear();
        this.control(false);
    }
}
