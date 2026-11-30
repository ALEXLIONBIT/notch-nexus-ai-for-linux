# NEXUS capo degli agenti (Claude Code, Codex, Gemini, opencode)

## Perché
Oggi NEXUS risponde e usa i suoi strumenti. L'idea di ale: dire a NEXUS "di' a Claude di fare X nel progetto Y
e a Codex di fare Z", e NEXUS fa partire quelle CLI in background, senza aprire un terminale. Quando un agente
chiede un permesso o fa una domanda, NEXUS la gira ad ale (a voce, sul notch, sul telefono, sull'orologio)
e rimanda la risposta. Così si parla con l'AI più in fretta e NEXUS fa fare cose vere.

## Obiettivi
- Avviare, seguire, fermare più agenti insieme, su progetti diversi, da PC, telefono e orologio.
- Permessi e domande degli agenti arrivano ad ale dove si trova; risponde a voce o con un tasto.
- Alla fine NEXUS dice in breve cosa ha fatto l'agente.

## Non obiettivi
- Non è un terminale remoto: niente schermo della CLI, solo messaggi, passi e richieste.
- Gli agenti girano solo sul PC (telefono e orologio li comandano via Tailscale).

## Anti-obiettivi
- Un "sì" capito male non deve mai far partire un comando distruttivo: i comandi pericolosi
  (rm -r, git push/reset --hard, sudo, dd, mkfs, curl|sh…) si approvano solo col tasto.
- Niente ad estranei: le porte restano quelle del gateway (127.0.0.1 + tailscale serve, solo i tuoi dispositivi).

## Approcci considerati
- **A. ACP (Agent Client Protocol) — scelto da ale.** Un solo client JSON-RPC su stdio. Gemini (`gemini --acp`)
  e opencode (`opencode acp`) lo parlano già; Claude e Codex con gli adattatori ufficiali
  `@agentclientprotocol/claude-agent-acp` e `@agentclientprotocol/codex-acp` (npm).
- B. Protocollo proprio di ogni CLI (claude -p stream-json, codex app-server): più completo ma 3 codici da tenere.
- C. Terminale nascosto (tmux) letto a schermo: fragile.

Prove fatte il 2026-11-30 (tutte e 4 rispondono): Claude in modalità "default" manda
`session/request_permission` per Write (kind edit) e Bash (kind execute); Gemini idem; Codex e opencode
decidono da soli dentro la cartella del progetto (sandbox loro). AskUserQuestion di Claude non passa
dall'adattatore: le domande arrivano come testo a fine turno → NEXUS le gira e manda la risposta come nuovo messaggio.

## Come è fatto (scelte di Claude, ale ha detto "scegli tu")
- **PC, `backend/nexus/agents.py`**: gestore dei lavori. Ogni lavoro = un processo ACP + una sessione, con
  id corto (c1, x2, g3, o4), cartella, stato (avvio, lavora, aspetta permesso, domanda, finito, errore, fermato),
  registro dei passi e ultimo messaggio. Più lavori insieme (max 6).
- **Regola permessi** (impostazione `agents_policy`):
  - `ask`: chiede tutto tranne letture/ricerche;
  - `edits` (predefinita): approva da solo letture e modifiche ai file dentro la cartella del progetto,
    chiede comandi, cancellazioni e file fuori dal progetto;
  - `all`: approva tutto tranne i comandi pericolosi.
  Claude e Gemini partono in modalità "default" così ogni permesso passa da NEXUS.
- **Voce e notch (PC)**: richiesta → notch con tasti Sì / Sempre / No e NEXUS la legge ("Claude chiede di eseguire
  npm test in nexus. Sì o no?"); comandi pericolosi solo col tasto. Fine turno → NEXUS dice in breve il risultato;
  se finisce con una domanda la legge e ascolta la risposta.
- **Cervello**: strumenti `agent_start`, `agent_send`, `agent_answer`, `agent_status`, `agent_stop`
  (stessi nomi su PC, telefono, orologio). La cartella si può dire per nome ("nexus", "dama gpu"): si cerca tra le
  cartelle con git nella home.
- **Gateway** (`/nexus/agents…`): lista, dettaglio, avvia, scrivi, rispondi, ferma, attesa lunga per gli eventi,
  progetti. Telefono e orologio trovano il PC come per gli aggiornamenti (provider Ollama col gateway NEXUS).
- **Telefono**: schermata "Agenti" (lavori, richieste con tasti, messaggio all'agente, nuovo agente),
  notifiche con tasti Consenti/No (arrivano anche sull'orologio collegato), strumenti nel cervello.
- **Orologio**: strumenti nel cervello (a voce) e schermata con le richieste in attesa e i tasti.

## Lasciato a chi costruisce
Testi, icone, quanto registro tenere, intervalli dell'attesa lunga.
