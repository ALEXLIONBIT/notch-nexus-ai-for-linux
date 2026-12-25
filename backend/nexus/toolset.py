"""Modalità leggera per i modelli piccoli su questo PC: a ogni richiesta si passano solo gli strumenti che servono.

Con tutti i tool (più quelli del browser) la richiesta supera i 10.000 token: su una scheda da 6 GB il modello
finisce a metà in RAM e va a pochi token al secondo, e un modello piccolo si confonde nella scelta.
Gli strumenti di base ci sono sempre; gli altri entrano quando la frase (o le ultime dette) li nomina."""
import re

CORE = {"run_shell", "open_app", "open_url", "web_search", "ui_elements", "ui_press", "ui_write", "show_on_screen",
        "press_keys", "type_text", "scroll", "set_volume", "media_control", "set_brightness", "place_window",
        "window_action", "list_windows", "system_info", "open_file", "open_folder", "reminder"}

# (parole nella frase, strumenti da aggiungere). Italiano e inglese, radici delle parole.
GROUPS = [
    (r"ascolt|parlato|conversazion", {"set_listening"}),
    (r"calendari|calendar\b|\bevento\b|appuntament|riunion", {"calendar_event"}),
    (r"timer|promemoria|ricorda|sveglia|avvisami|manca|remind", {"list_reminders", "cancel_reminder"}),
    (r"scherm|clicc|click|vedi|vedere|guarda|leggi|legg|foto dello|screenshot|mouse|trascin|screen|drag|icona",
     {"look_screen", "click", "click_text", "read_screen_text", "drag", "move_mouse"}),
    (r"file|cartell|documento|cestin|elimin|cancell|copia|sposta|rinomin|salva|scaricat|folder|delete|trova",
     {"find_files", "list_files", "read_text_file", "write_file", "copy_move", "move_to_trash"}),
    (r"immagin|foto|disegn|logo|sfondo|image|picture|photo", {"generate_image", "edit_image"}),
    (r"montagg|\bmonta|\bgif\b|(crea|genera|fai un|fammi un|modifica|taglia|converti|accelera|rallenta|estrai)\w*\b.{0,30}"
     r"(video|filmato|clip|audio)", {"generate_video", "make_montage", "edit_media"}),
    (r"agent|claude|codex|cursor", {"agent_start", "agent_send", "agent_status", "agent_stop", "agent_answer"}),
    (r"webcam|telecamera|fotocamera|camera|in mano", {"look_camera"}),
    (r"\btv\b|televis|condividi|trasmetti|cast", {"list_tvs", "cast_screen", "stop_cast"}),
    (r"install|scaric|download|steam|gioco|giochi|gioca|programma|app\b|game",
     {"check_app", "install_app", "steam_game"}),
    (r"finestr|affianc|divid|window|ordina il desktop|riordin|desktop", {"list_windows", "split_screen",
                                                                          "organize_desktop", "undo_organize"}),
    (r"spegni|riavvi|sospend|blocca il|logout|shut|restart", {"power"}),
    (r"wi-?fi|bluetooth|aereo|rete", {"toggle_radio"}),
    (r"appunti|incolla|copiat|clipboard", {"clipboard"}),
    (r"process|chiudi|killa|ram|memoria|lento|consuma", {"processes", "close_program"}),
    (r"pagina|articolo|sito|notizi|che dice|riassum", {"read_webpage"}),
    (r"modello|modelli|cervello|model\b|modalit|automode", {"ai_models", "set_mode"}),
    (r"sullo schermo|disegn|post.?it|\bnot[ae]\b|evidenzi|cerchi[ao]|freccia|segni|scritt[ae]|cancella i",
     {"draw_on_screen", "draw_picture", "write_on_screen", "note_on_screen", "clear_drawings"}),
    (r"cos'? ?[èe]\b|che cos|che roba|sotto il mouse|sto indicando|sto puntando|indico", {"look_screen"}),
]
# i tool del browser sono tanti (~4.000 token): solo quando si lavora DENTRO una pagina
BROWSER = re.compile(r"browser|pagina|\bsito\b|compila|modulo web|\blink\b|accedi|carrello|iscrivi|form\b", re.I)


def pick(schemas, text):
    """Gli schemi dei tool per questa richiesta. `text`: la frase, più le ultime dette sullo stesso desktop."""
    names = set(CORE)
    for words, group in GROUPS:
        if re.search(words, text, re.I):
            names |= group
    browser = bool(BROWSER.search(text))
    return [s for s in schemas
            if s["function"]["name"] in names or (browser and s["function"]["name"].startswith("browser_"))]


def trim_prompt(system, kept, every):
    """Toglie dalle istruzioni i punti elenco che parlano solo di strumenti non passati (il modello li chiamerebbe)."""
    def useful(block):
        said = {n for n in every if re.search(rf"\b{n}\b", block)}
        return not said or bool(said & kept)
    blocks = re.split(r"\n(?=- |\S)", system)
    return "\n".join(b for b in blocks if not b.startswith("- ") or useful(b))
