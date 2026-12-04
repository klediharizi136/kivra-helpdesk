"""Telegram-Benachrichtigungen (optional). Aktiv, wenn PATCHDESK_TELEGRAM_TOKEN gesetzt ist.
Jede Person trägt ihre eigene Chat-ID im Profil ein; Teams können eine Gruppen-Chat-ID haben."""
import json
import threading
import urllib.request

from flask import current_app


def enabled():
    return bool(current_app.config.get("TELEGRAM_TOKEN"))


def send(chat_id, text):
    """Sendet im Hintergrund (Fehler werden ignoriert). Im Testmodus wird nur gesammelt."""
    if not chat_id or not enabled():
        return False
    text = text[:3900]
    if current_app.config.get("TESTING"):
        current_app.config.setdefault("TELEGRAM_OUTBOX", []).append((str(chat_id), text))
        return True
    token = current_app.config["TELEGRAM_TOKEN"]
    threading.Thread(target=_post, args=(token, str(chat_id), text), daemon=True).start()
    return True


def send_sync(chat_id, text):
    """Für den Testknopf im Profil: gibt (ok, Fehlertext) zurück."""
    if not enabled():
        return False, "not configured"
    if current_app.config.get("TESTING"):
        current_app.config.setdefault("TELEGRAM_OUTBOX", []).append((str(chat_id), text))
        return True, ""
    return _post(current_app.config["TELEGRAM_TOKEN"], str(chat_id), text)


def _post(token, chat_id, text):
    try:
        req = urllib.request.Request(
            "https://api.telegram.org/bot%s/sendMessage" % token,
            data=json.dumps({"chat_id": chat_id, "text": text,
                             "disable_web_page_preview": True}).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status == 200, ""
    except Exception as exc:  # Netzwerk, ungültiger Token, falsche Chat-ID ...
        return False, type(exc).__name__
