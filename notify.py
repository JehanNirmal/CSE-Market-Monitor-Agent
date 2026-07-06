"""Telegram sender.

Severity emojis: 🔴 price/volume anomaly, 📰 news, 📋 filing, 📊 daily brief.
"""

import logging
import os

import requests

log = logging.getLogger("notify")

EMOJI = {
    "volume": "🔴",
    "move": "🔴",
    "aspi": "🔴",
    "breakeven": "🔴",
    "news": "📰",
    "filing": "📋",
    "brief": "📊",
}

DELAY_NOTE = "⏱ CSE data may be delayed 10-15 min — check your broker app."


def send(chat_id: str, text: str) -> bool:
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token or not chat_id:
        log.error("TELEGRAM_BOT_TOKEN or chat_id missing; alert not sent")
        return False
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": text},
            timeout=15,
        )
        r.raise_for_status()
        return True
    except Exception as e:
        log.error("Telegram send failed: %s", e)
        return False


def format_alert(kind: str, symbol: str | None, fact: str, claude_read: str = "") -> str:
    parts = [f"{EMOJI.get(kind, '🔔')} {symbol or 'MARKET'} — {fact}"]
    if claude_read:
        parts.append(claude_read)
    parts.append(DELAY_NOTE)
    return "\n\n".join(parts)
