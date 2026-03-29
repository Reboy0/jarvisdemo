"""AI routing layer (Groq) for command extraction."""

from __future__ import annotations

import json
import os
from typing import Any

import requests


def _json_fallback(raw_text: str) -> dict[str, Any]:
    return {
        "intent": "unknown",
        "argument": raw_text,
        "say": "Не зміг розпізнати команду через AI.",
    }


def parse_command_with_groq(text: str, config: dict[str, Any]) -> dict[str, Any] | None:
    ai_cfg = config.get("ai_parser", {})
    if not ai_cfg.get("enabled", False):
        return None

    api_key_env = ai_cfg.get("api_key_env", "GROQ_API_KEY")
    api_key = os.getenv(api_key_env, "")
    if not api_key:
        return None

    model = ai_cfg.get("model", "llama-3.1-8b-instant")
    timeout_sec = float(ai_cfg.get("timeout_sec", 7))
    endpoint = "https://api.groq.com/openai/v1/chat/completions"

    prompt = f"""
Ти парсер голосових команд для Windows-асистента.
Поверни ЛИШЕ JSON без markdown:
{{
  "intent": "open|search|calc|type_text|hotkey|analyze_clipboard|analyze_file|help|stop|unknown",
  "argument": "string",
  "say": "коротка відповідь користувачу українською"
}}

Правила:
- якщо команда нечітка, intent=unknown
- для hotkey argument формат: ctrl+shift+s
- для analyze_file argument = шлях до файла
- для stop intent=stop
- не додавай зайвих полів

Текст користувача: {text}
"""

    body = {
        "model": model,
        "temperature": 0,
        "messages": [{"role": "user", "content": prompt}],
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    try:
        resp = requests.post(endpoint, json=body, headers=headers, timeout=timeout_sec)
        if resp.status_code != 200:
            return None
        data = resp.json()
        content = data["choices"][0]["message"]["content"].strip()
        parsed = json.loads(content)
        if not isinstance(parsed, dict):
            return None
        if "intent" not in parsed:
            return None
        parsed.setdefault("argument", "")
        parsed.setdefault("say", "")
        return parsed
    except Exception:
        return None


__all__ = ["parse_command_with_groq", "_json_fallback"]
