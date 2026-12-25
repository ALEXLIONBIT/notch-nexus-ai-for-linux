// Quello che su Wayland può fare solo GNOME Shell: lo screenshot e le finestre. Lo usa il backend di NEXUS
// (nexus/gnome.py) via D-Bus. Risponde solo a lui: senza questo controllo ogni programma potrebbe fotografare
// lo schermo di nascosto.
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const NAME = 'dev.nexus.Shell';
const PATH = '/dev/nexus/Shell';
const XML = `<node><interface name="${NAME}">
  <method name="Version"><arg type="i" direction="out"/></method>
  <method name="Screenshot"><arg type="s" direction="out"/></method>
  <method name="ListWindows"><arg type="s" direction="out"/></method>
  <method name="PlaceWindow"><arg type="u" direction="in"/><arg type="d" direction="in"/><arg type="d" direction="in"/>
    <arg type="d" direction="in"/><arg type="d" direction="in"/><arg type="b" direction="out"/></method>
  <method name="WindowAction"><arg type="u" direction="in"/><arg type="s" direction="in"/><arg type="b" direction="out"/></method>
  <method name="Pointer"><arg type="i" direction="out"/><arg type="i" direction="out"/></method>
</interface></node>`;

const windows = () => global.get_window_actors().map(a => a.meta_window).filter(w =>
    [Meta.WindowType.NORMAL, Meta.WindowType.DIALOG].includes(w.get_window_type()) && !w.is_skip_taskbar() &&
    w.get_wm_class() !== 'nexus-ui');

const activeWorkspace = () => global.workspace_manager.get_active_workspace();

/** La finestra viene nello spazio di lavoro dove sei (invece di portare te dov'è lei). */
const bring = w => {
    if (!w.located_on_workspace(activeWorkspace()))
        w.change_workspace(activeWorkspace());
};

const maximized = w => w.is_maximized ? w.is_maximized() : w.get_maximized() !== 0;

// da GNOME 49 maximize() e unmaximize() non vogliono più argomenti
const maximize = (w, on) => w[on ? 'maximize' : 'unmaximize'](...(w.is_maximized ? [] : [Meta.MaximizeFlags.BOTH]));

export class Control {
    /** extensionPath è il collegamento in ~/.local/share: da lì si arriva alla cartella di NEXUS. */
    constructor(extensionPath) {
        let real = extensionPath;
        if (GLib.file_test(real, GLib.FileTest.IS_SYMLINK))
            real = GLib.file_read_link(real);
        this._backend = GLib.build_filenamev([GLib.path_get_dirname(GLib.path_get_dirname(real)), 'backend']);
        this._object = Gio.DBusExportedObject.wrapJSObject(XML, this);
        this._object.export(Gio.DBus.session, PATH);
        this._name = Gio.bus_own_name_on_connection(Gio.DBus.session, NAME, Gio.BusNameOwnerFlags.NONE, null, null);
    }

    destroy() {
        Gio.bus_unown_name(this._name);
        this._object.unexport();
    }

    /** Il chiamante è «python -m nexus.main» partito dalla cartella backend? */
    _fromNexus(sender) {
        try {
            const [pid] = Gio.DBus.session.call_sync('org.freedesktop.DBus', '/org/freedesktop/DBus',
                'org.freedesktop.DBus', 'GetConnectionUnixProcessID', new GLib.Variant('(s)', [sender]),
                new GLib.VariantType('(u)'), Gio.DBusCallFlags.NONE, 1000, null).deepUnpack();
            const [, bytes] = GLib.file_get_contents(`/proc/${pid}/cmdline`);
            const args = new TextDecoder().decode(bytes).split('\0');
            const i = args.indexOf('nexus.main');
            return i > 0 && args[i - 1] === '-m' && GLib.file_read_link(`/proc/${pid}/cwd`) === this._backend;
        } catch (e) {
            console.warn(`NEXUS: ${e.message}`);
            return false;
        }
    }

    _reply(invocation, work) {
        if (!this._fromNexus(invocation.get_sender())) {
            invocation.return_dbus_error(`${NAME}.Denied`, 'Solo NEXUS può usare questo servizio');
            return;
        }
        Promise.resolve().then(work).then(value => invocation.return_value(value)).catch(e => {
            console.warn(`NEXUS: ${e.message}\n${e.stack}`);
            invocation.return_dbus_error(`${NAME}.Failed`, e.message);
        });
    }

    // cambia quando l'estensione impara cose nuove: GNOME ricarica il codice solo dopo un nuovo accesso, e NEXUS
    // deve poter dire che quella in funzione è ancora la vecchia (2 = disegni, scritte e note)
    VersionAsync(_params, invocation) {
        this._reply(invocation, () => new GLib.Variant('(i)', [2]));
    }

    ScreenshotAsync(_params, invocation) {
        this._reply(invocation, async () => {
            const path = GLib.build_filenamev([GLib.get_user_runtime_dir(), 'nexus-screen.png']);
            const stream = Gio.File.new_for_path(path).replace(null, false, Gio.FileCreateFlags.PRIVATE, null);
            try {
                await new Promise((resolve, reject) => {
                    const shot = new Shell.Screenshot();
                    shot.screenshot(false, stream, (source, result) => {
                        try {
                            resolve(source.screenshot_finish(result));
                        } catch (e) {
                            reject(e);
                        }
                    });
                });
            } finally {
                stream.close(null);
            }
            return new GLib.Variant('(s)', [path]);
        });
    }

    ListWindowsAsync(_params, invocation) {
        this._reply(invocation, () => new GLib.Variant('(s)', [JSON.stringify(windows().map(w => {
            // dove sta la finestra: serve a tradurre la posizione di un elemento in un punto dello schermo
            const rect = w.get_frame_rect();
            return {
                app_id: Shell.WindowTracker.get_default().get_window_app(w)?.get_id() ?? '',
                ws: w.is_on_all_workspaces() ? 0 : w.get_workspace().index() + 1,
                here: w.located_on_workspace(activeWorkspace()), cur: activeWorkspace().index() + 1,
                id: w.get_stable_sequence(), title: w.get_title() ?? '', app: w.get_wm_class() ?? '',
                min: w.minimized, active: w === global.display.focus_window, max: maximized(w), full: w.is_fullscreen(),
                x: rect.x, y: rect.y, w: rect.width, h: rect.height, sw: global.stage.width, sh: global.stage.height,
            };
        }))]));
    }

    _find(id) {
        return windows().find(w => w.get_stable_sequence() === id);
    }

    _normalize(w) {
        w.unminimize();
        if (w.is_fullscreen())
            w.unmake_fullscreen();
        if (maximized(w))
            maximize(w, false);
    }

    PlaceWindowAsync([id, fx, fy, fw, fh], invocation) {
        this._reply(invocation, () => {
            const w = this._find(id);
            if (w) {
                this._normalize(w);
                bring(w);
                Main.activateWindow(w);
                const a = w.get_work_area_current_monitor();
                w.move_resize_frame(true, Math.round(a.x + a.width * fx), Math.round(a.y + a.height * fy),
                    Math.round(a.width * fw), Math.round(a.height * fh));
            }
            return new GLib.Variant('(b)', [!!w]);
        });
    }

    WindowActionAsync([id, action], invocation) {
        this._reply(invocation, () => {
            const w = this._find(id);
            if (!w)
                return new GLib.Variant('(b)', [false]);
            // "workspace:3" = mandala nello spazio 3 (lo crea se non c'è), senza seguirla
            const space = /^workspace:([1-9])$/.exec(action);
            if (space) {
                w.change_workspace_by_index(Number(space[1]) - 1, true);
                return new GLib.Variant('(b)', [true]);
            }
            const show = () => {
                bring(w);
                Main.activateWindow(w);
            };
            const actions = {
                activate: show,
                maximize: () => {
                    show();
                    maximize(w, true);
                },
                minimize: () => w.minimize(),
                restore: () => {
                    this._normalize(w);
                    show();
                },
                fullscreen: () => {
                    const full = w.is_fullscreen();
                    show();
                    if (full)
                        w.unmake_fullscreen();
                    else
                        w.make_fullscreen();
                },
                close: () => w.delete(global.get_current_time()),
            };
            actions[action]?.();
            return new GLib.Variant('(b)', [action in actions]);
        });
    }

    PointerAsync(_params, invocation) {
        this._reply(invocation, () => new GLib.Variant('(ii)', global.get_pointer().slice(0, 2)));
    }
}
