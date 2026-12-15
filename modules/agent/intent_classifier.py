import re
from typing import Dict, Any

ACTION_VERBS_REGEX = re.compile(
    r"\b(erstelle|erstell|bau|baue|programmiere|programmieren|fixe|fixen|schreib|schreibe|füge|fuege|anlegen|anlege|erweitere|erweitern)\b",
    re.IGNORECASE,
)

ACTION_NOUNS_REGEX = re.compile(
    r"\b(modul|module|datei|file|skript|script|funktion|function|feature|bugfix|patch|klasse|class)\b",
    re.IGNORECASE,
)

FILE_PATH_REGEX = re.compile(r"\b[\w\-\/]+\.(py|js|html|css|json|md|sh|cmd|bat)\b", re.IGNORECASE)


def classify_user_intent(prompt: str) -> Dict[str, Any]:
    """
    Klassifiziert die Nutzer-Absicht in unter 1ms:
    - kind="chat": Normale Frage / Konversation
    - kind="action": Aktions-Auftrag (Code-Erstellung / Modulbau / Bugfix)
    """
    text = (prompt or "").strip()
    if not text:
        return {"kind": "chat", "confidence": 1.0, "reason": "empty_prompt"}

    # Prüfe auf Aktions-Verben und Objekt-Nomen
    has_action_verb = bool(ACTION_VERBS_REGEX.search(text))
    has_action_noun = bool(ACTION_NOUNS_REGEX.search(text))
    has_file_path = bool(FILE_PATH_REGEX.search(text))

    # Starke Indikatoren für aktive Code- / Modul-Erstellung
    if has_action_verb and (has_action_noun or has_file_path or "modul" in text.lower()):
        return {
            "kind": "action",
            "confidence": 0.95,
            "reason": "action_verb_and_target_detected",
            "action_type": "create_module_or_file" if "modul" in text.lower() else "code_task",
        }

    if text.lower().startswith(("erstelle ", "bau ", "programmiere ", "fixe ", "schreibe ")):
        return {
            "kind": "action",
            "confidence": 0.90,
            "reason": "imperative_action_prefix",
            "action_type": "code_task",
        }

    # Standardmäßig normaler Chat
    return {"kind": "chat", "confidence": 0.85, "reason": "conversational_query"}
