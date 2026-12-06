"""Canale tra backend e UI: TCP locale, un messaggio JSON per riga."""
import json
import socket
import threading


class Bus:
    def __init__(self, host, port, on_command, on_connect=None):
        self.on_command = on_command
        self.on_connect = on_connect
        self.clients = []
        self.lock = threading.Lock()
        self.srv = socket.create_server((host, port))

    def start(self):
        threading.Thread(target=self._accept, daemon=True, name="bus-accept").start()

    def _accept(self):
        while True:
            conn, _ = self.srv.accept()
            with self.lock:
                self.clients.append(conn)
            threading.Thread(target=self._read, args=(conn,), daemon=True).start()
            if self.on_connect:
                self.on_connect()

    def _read(self, conn):
        try:
            for line in conn.makefile("r", encoding="utf-8"):
                line = line.strip()
                if not line:
                    continue
                try:
                    self.on_command(json.loads(line))
                except Exception as e:
                    print("comando non valido:", e, line[:200])
        except OSError:
            pass
        finally:
            with self.lock:
                if conn in self.clients:
                    self.clients.remove(conn)

    def emit(self, type_, **data):
        data = _translate(type_, data)
        msg = (json.dumps({"type": type_, **data}, ensure_ascii=False) + "\n").encode()
        with self.lock:
            for c in list(self.clients):
                try:
                    c.sendall(msg)
                except OSError:
                    self.clients.remove(c)


# testi che il backend manda all'interfaccia: tradotti nella lingua delle scritte (mai i messaggi della chat)
_TR = {"step": ("text",), "state": ("detail",), "log": ("text",), "wake_voice": ("text",), "perms": ("text",),
       "setup_status": ("text", "error"), "provider_result": ("text",), "image_models": ("error",), "video_models": ("error",), "confirm": ("text",),
       "model_progress": ("text", "error"), "reply": ("text",), "tailscale": ("text", "detail"), "warp": ("text", "error"), "warp_peers": ("error",),
       "browser_mcp": ("text",), "update_status": ("error",), "models": ("error",), "deps_status": ("text", "error")}


def _translate(type_, data):
    if type_ not in _TR and type_ != "tasks":
        return data
    from . import i18n
    if i18n.ui_lang(i18n._cfg) == "it":
        return data
    data = dict(data)
    for k in _TR.get(type_, ()):
        if isinstance(data.get(k), str):
            data[k] = i18n.t(data[k])
    if type_ == "deps_status":
        data["items"] = [dict(i, name=i18n.t(i.get("name", "")),
                              note="\n".join(i18n.t(x) for x in (i.get("note") or "").split("\n")),
                              current=i18n.t(i.get("current", "")), latest=i18n.t(i.get("latest", "")))
                         for i in data.get("items", [])]
    if type_ == "tasks":
        data["list"] = [dict(x, step=i18n.t(x.get("step", "")), waiting=i18n.t(x.get("waiting", "")))
                        for x in data.get("list", [])]
    return data

