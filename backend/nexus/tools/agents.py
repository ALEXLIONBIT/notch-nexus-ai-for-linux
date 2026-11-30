"""Tool del cervello per comandare gli agenti di programmazione (Claude Code, Codex, Gemini, opencode): vedi agents.py."""
from . import tool

AGENT = {"type": "string", "description": "claude, codex, gemini o opencode"}
REF = {"type": "string", "description": "id del lavoro (es. c1) o nome dell'agente; vuoto = quello che aspetta una risposta"}


def _mgr(ctx):
    m = getattr(ctx.n, "agents", None)
    if m is None:
        raise RuntimeError("gli agenti non sono pronti")
    return m


@tool("agent_start",
      "Fa lavorare un agente di programmazione (Claude Code, Codex, Gemini CLI, opencode) in background in un progetto: "
      "usalo quando l'utente dice 'di' a Claude di…', 'fai fare a Codex…'. Puoi avviarne più di uno (una chiamata per "
      "agente). Ritorna subito: l'agente lavora da solo e NEXUS avvisa quando chiede un permesso, fa una domanda o finisce.",
      {"agent": AGENT,
       "folder": {"type": "string", "description": "progetto: nome della cartella (es. 'nexus', 'dama gpu') o percorso"},
       "task": {"type": "string", "description": "cosa deve fare, scritto per bene e completo (l'agente non sente la conversazione)"}},
      ["agent", "folder", "task"])
def agent_start(ctx, agent, folder, task):
    ctx.step("🤖", f"Avvio {agent} su {folder}")
    job = _mgr(ctx).start(agent, folder, task, "pc", progress=lambda t: ctx.step("📦", t))
    return f"Avviato {job.label} nel progetto {job.folder} (lavoro {job.id}). Lavora in background: ti avviso io."


@tool("agent_send",
      "Scrive a un agente già avviato: risposta a una sua domanda o nuove istruzioni ('di' a Claude di usare Python 3.12').",
      {"agent": REF, "text": {"type": "string", "description": "il messaggio per l'agente"}}, ["text"])
def agent_send(ctx, text, agent=""):
    job = _mgr(ctx).send(agent, text, "pc")
    return f"Mandato a {job.label} ({job.id}, {job.folder})."


@tool("agent_answer",
      "Risponde alla richiesta di permesso di un agente ('sì', 'sempre', 'no'). Solo quando l'utente l'ha detto chiaramente.",
      {"agent": REF, "answer": {"type": "string", "enum": ["yes", "always", "no"]}}, ["answer"])
def agent_answer(ctx, answer, agent=""):
    try:
        job = _mgr(ctx).answer(agent, answer, source="voice")
    except PermissionError as e:
        return str(e)
    return f"Risposto '{answer}' a {job.label} ({job.id})."


@tool("agent_status", "Come stanno gli agenti al lavoro: cosa fanno, cosa chiedono, cosa hanno risposto.",
      {"agent": {"type": "string", "description": "id o nome per i dettagli di uno solo (vuoto = tutti)"}})
def agent_status(ctx, agent=""):
    m = _mgr(ctx)
    if agent:
        job = m.get(agent)
        if not job:
            return "Non c'è nessun agente con quel nome."
        p = job.public(full=True)
        steps = [e["text"] for e in p["log"] if e["t"] == "tool"][-6:]
        out = f"{job.label} ({job.id}) in {job.folder}: {job.status}. Compito: {p['task']}"
        if p["pending"]:
            out += f"\nAspetta il permesso per: {p['pending']['title']}"
        if steps:
            out += "\nUltimi passi: " + "; ".join(steps)
        if p["last"]:
            out += "\nUltimo messaggio: " + p["last"][-1500:]
        if p["error"]:
            out += "\nErrore: " + p["error"]
        return out
    return m.summary() or "Nessun agente al lavoro."


@tool("agent_stop", "Ferma un agente ('ferma Claude'), o tutti con agent='tutti'.", {"agent": REF})
def agent_stop(ctx, agent=""):
    m = _mgr(ctx)
    if agent.strip().lower() in ("tutti", "all", "*"):
        m.stop_all()
        return "Fermati tutti gli agenti."
    job = m.stop(agent)
    return f"Fermato {job.label} ({job.id})."
