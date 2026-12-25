"""GNOME su Wayland: screenshot e finestre passano dall'estensione «NEXUS notch» (gnome/nexus-notch@nexus).

La chiamata D-Bus parte da questo processo, con la libgio di sistema (ctypes): l'estensione risponde solo al
backend di NEXUS, quindi non si può delegare a gdbus o a un altro programma.
"""
import ctypes
import ctypes.util
import json
import os
import threading

NAME, PATH = "dev.nexus.Shell", "/dev/nexus/Shell"
_lock = threading.Lock()
_libs = None


def is_gnome():
    return "GNOME" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper()


def _gio():
    global _libs
    with _lock:
        if _libs is None:
            gio = ctypes.CDLL(ctypes.util.find_library("gio-2.0") or "libgio-2.0.so.0")
            glib = ctypes.CDLL(ctypes.util.find_library("glib-2.0") or "libglib-2.0.so.0")
            p, s, i = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int
            gio.g_bus_get_sync.restype, gio.g_bus_get_sync.argtypes = p, [i, p, p]
            gio.g_dbus_connection_call_sync.restype = p
            gio.g_dbus_connection_call_sync.argtypes = [p, s, s, s, s, p, p, i, i, p, p]
            glib.g_variant_parse.restype, glib.g_variant_parse.argtypes = p, [p, s, p, p, p]
            glib.g_variant_print.restype, glib.g_variant_print.argtypes = p, [p, i]
            glib.g_variant_get_child_value.restype, glib.g_variant_get_child_value.argtypes = p, [p, ctypes.c_size_t]
            glib.g_variant_get_string.restype, glib.g_variant_get_string.argtypes = s, [p, p]
            glib.g_variant_get_boolean.restype, glib.g_variant_get_boolean.argtypes = i, [p]
            glib.g_variant_get_int32.restype, glib.g_variant_get_int32.argtypes = ctypes.c_int32, [p]
            glib.g_variant_get_type_string.restype, glib.g_variant_get_type_string.argtypes = s, [p]
            glib.g_variant_n_children.restype, glib.g_variant_n_children.argtypes = ctypes.c_size_t, [p]
            glib.g_variant_unref.argtypes = [p]
            glib.g_free.argtypes = [p]
            glib.g_error_free.argtypes = [p]
            _libs = gio, glib
    return _libs


class _GError(ctypes.Structure):
    _fields_ = [("domain", ctypes.c_uint32), ("code", ctypes.c_int), ("message", ctypes.c_char_p)]


def _call(method, args="", dest=NAME, path=PATH, interface=NAME, timeout_ms=15000):
    """args: i parametri nel formato testo di GVariant, es. "(uint32 3, 'close')". Ritorna la lista dei risultati."""
    gio, glib = _gio()
    err = ctypes.POINTER(_GError)()

    def fail():
        msg = err.contents.message.decode(errors="replace") if err else "errore D-Bus"
        if err:
            glib.g_error_free(err)
        raise RuntimeError(msg)

    bus = gio.g_bus_get_sync(2, None, ctypes.byref(err))           # 2 = bus di sessione (una connessione per processo)
    if not bus:
        fail()
    params = None
    if args:
        params = glib.g_variant_parse(None, args.encode(), None, None, ctypes.byref(err))
        if not params:
            fail()
    res = gio.g_dbus_connection_call_sync(bus, dest.encode(), path.encode(), interface.encode(), method.encode(),
                                          params, None, 0, timeout_ms, None, ctypes.byref(err))
    if params:
        glib.g_variant_unref(params)
    if not res:
        fail()
    out = []
    for n in range(glib.g_variant_n_children(res)):
        v = glib.g_variant_get_child_value(res, n)
        kind = glib.g_variant_get_type_string(v)
        if kind == b"s":
            out.append(glib.g_variant_get_string(v, None).decode())
        elif kind == b"b":
            out.append(bool(glib.g_variant_get_boolean(v)))
        elif kind == b"i":
            out.append(glib.g_variant_get_int32(v))
        glib.g_variant_unref(v)
    glib.g_variant_unref(res)
    return out


def available():
    """L'estensione è caricata in questa sessione di GNOME?"""
    if not is_gnome():
        return False
    try:
        return _call("NameHasOwner", f"('{NAME}',)", dest="org.freedesktop.DBus", path="/org/freedesktop/DBus",
                     interface="org.freedesktop.DBus", timeout_ms=2000)[0]
    except (RuntimeError, OSError):
        return False


def can_draw():
    """L'estensione IN FUNZIONE sa disegnare? Quella caricata prima di un aggiornamento no, finché non si rientra."""
    try:
        return _call("Version", timeout_ms=2000)[0] >= 2
    except (RuntimeError, OSError):
        return False


def screenshot():
    return _call("Screenshot")[0]


def windows():
    """[{id, title, app, min, active, max, full}] dalla più in basso alla più in alto."""
    return json.loads(_call("ListWindows")[0])


def place(window_id, fx, fy, fw, fh):
    return _call("PlaceWindow", f"(uint32 {int(window_id)}, {float(fx)!r}, {float(fy)!r}, {float(fw)!r}, {float(fh)!r})")[0]


def action(window_id, name):
    return _call("WindowAction", f"(uint32 {int(window_id)}, '{name}')")[0]


def pointer():
    return tuple(_call("Pointer"))
