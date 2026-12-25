// I segni sullo schermo (cerchi, riquadri, frecce, note) e la cornice di "sto usando il PC".
// Niente di tutto questo si può cliccare: i clic passano alle finestre sotto.
import GLib from 'gi://GLib';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const SECONDS = 8;
const ACCENT = [1.0, 0.78, 0.38];
const ITALIAN = GLib.get_language_names()[0].startsWith('it');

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

export class Guide {
    constructor() {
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
        this.clear();
        this.control(false);
    }
}
