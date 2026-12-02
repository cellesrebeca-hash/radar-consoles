"""Envio de mensagens pelo Telegram Bot API (gratuito)."""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request

from . import config

API = "https://api.telegram.org/bot{token}/{method}"


class TelegramError(Exception):
    pass


def configured() -> bool:
    return bool(config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID)


def _call(method: str, params: dict | None = None) -> dict:
    if not config.TELEGRAM_BOT_TOKEN:
        raise TelegramError("TELEGRAM_BOT_TOKEN não configurado")
    url = API.format(token=config.TELEGRAM_BOT_TOKEN, method=method)
    data = urllib.parse.urlencode(params or {}).encode() if params else None
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=30) as r:
            body = json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            desc = json.loads(e.read()).get("description", "")
        except Exception:
            desc = ""
        raise TelegramError(f"HTTP {e.code}: {desc}") from None
    except urllib.error.URLError as e:
        raise TelegramError(f"falha de rede: {e.reason}") from None
    if not body.get("ok"):
        raise TelegramError(body.get("description", "erro desconhecido"))
    return body["result"]


def send(text: str) -> None:
    if not config.TELEGRAM_CHAT_ID:
        raise TelegramError("TELEGRAM_CHAT_ID não configurado")
    # Telegram limita a 4096 caracteres por mensagem
    for i in range(0, len(text), 4000):
        _call("sendMessage", {"chat_id": config.TELEGRAM_CHAT_ID, "text": text[i:i + 4000],
                              "parse_mode": "HTML", "disable_web_page_preview": "true"})


def bot_info() -> dict:
    return _call("getMe")


def find_chat_ids() -> list[tuple[str, str]]:
    """Lista chats que mandaram mensagem ao bot (para descobrir o seu TELEGRAM_CHAT_ID)."""
    updates = _call("getUpdates")
    found = {}
    for u in updates:
        msg = u.get("message") or u.get("channel_post") or {}
        chat = msg.get("chat") or {}
        if "id" in chat:
            name = chat.get("title") or " ".join(filter(None, [chat.get("first_name"), chat.get("last_name")]))
            found[str(chat["id"])] = name or chat.get("username") or "?"
    return list(found.items())
