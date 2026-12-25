"""Registro dei tool che il cervello può usare."""
import traceback
from dataclasses import dataclass

REGISTRY = {}


@dataclass
class ToolResult:
    text: str
    image: str | None = None   # percorso di un'immagine da mostrare al modello


def tool(name, description, params=None, required=()):
    def deco(fn):
        REGISTRY[name] = (fn, {
            "type": "function",
            "function": {
                "name": name,
                "description": description,
                "parameters": {"type": "object", "properties": params or {},
                               "required": list(required)},
            },
        })
        return fn
    return deco


class Tools:
    def __init__(self, ctx):
        self.ctx = ctx
        from . import apps, desktop, screen, inputs, shell, system, windows, cast, install, image, video, extra, camera, aimodels, agents, media, uia, guide, events  # noqa: F401  (registrano i tool)

    @property
    def schemas(self):
        return [s for _, s in REGISTRY.values()]

    def call(self, name, args, ctx=None):
        """ctx: quello del compito che chiama (passi nel notch, conferme); se manca quello generale."""
        if name not in REGISTRY:
            return ToolResult(f"Tool sconosciuto: {name}")
        fn, _ = REGISTRY[name]
        ctx = ctx or self.ctx
        refused = self._guard(name, args or {}, ctx)
        if refused:
            return ToolResult(refused)
        try:
            res = fn(ctx, **(args or {}))
            return res if isinstance(res, ToolResult) else ToolResult(str(res))
        except TypeError as e:
            return ToolResult(f"Argomenti sbagliati per {name}: {e}")
        except Exception as e:
            traceback.print_exc()
            return ToolResult(f"Errore in {name}: {e}")

    @staticmethod
    def _guard(name, args, ctx):
        """Inviare, cancellare, pagare, pubblicare: prima si chiede (anche in Automode). "" = si può fare."""
        if not ctx.cfg.get("confirm_sensitive", True):
            return ""
        from .. import guard
        try:
            question = guard.question(name, args)
        except Exception:
            traceback.print_exc()                       # nel dubbio si chiede
            question = f"Non riesco a controllare questa azione ({name}). La eseguo?"
        if question and not ctx.confirm(question, always=True):
            return ("NON eseguito: l'utente non ha confermato. Non riprovare in un altro modo: digli che ti "
                    "sei fermato.")
        return ""
