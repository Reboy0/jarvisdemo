"""Command parsing and Windows actions."""

from __future__ import annotations

import ast
import os
import subprocess
import webbrowser
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pyautogui
import pyperclip

from .coding_assistant import analyze_file, analyze_text
from .ai_router import parse_command_with_groq


@dataclass
class CommandResult:
    ok: bool
    message: str


BLOCKED_TOKENS = {"format", "del /f", "shutdown", "reg delete", "rmdir /s"}
INTENTS = {
    "open",
    "search",
    "calc",
    "type_text",
    "hotkey",
    "analyze_clipboard",
    "analyze_file",
    "help",
    "stop",
    "unknown",
    "system_action",
}

NORMALIZE_REPLACEMENTS = {
    "видкрий": "відкрий",
    "вiдкрий": "відкрий",
    "виткрий": "відкрий",
    "від крий": "відкрий",
    "пашук": "пошук",
    "пошу к": "пошук",
    "зна йди": "знайди",
    "парахуй": "порахуй",
    "рахуй": "порахуй",
    "на друкуй": "надрукуй",
    "надрукуйте": "надрукуй",
    "надрукуй текст": "надрукуй",
    "гарячаклавіша": "гаряча клавіша",
    "гаряча клавиша": "гаряча клавіша",
    "аналіз буфира": "аналіз буфера",
    "аналіз буфєра": "аналіз буфера",
    "стопи": "стоп",
    "будь ласка": "",
}


def safe_eval_math(expr: str) -> float:
    node = ast.parse(expr, mode="eval")

    def _eval(n: ast.AST) -> float:
        if isinstance(n, ast.Expression):
            return _eval(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return float(n.value)
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            v = _eval(n.operand)
            return -v if isinstance(n.op, ast.USub) else v
        if isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow, ast.Mod)):
            a = _eval(n.left)
            b = _eval(n.right)
            if isinstance(n.op, ast.Add):
                return a + b
            if isinstance(n.op, ast.Sub):
                return a - b
            if isinstance(n.op, ast.Mult):
                return a * b
            if isinstance(n.op, ast.Div):
                return a / b
            if isinstance(n.op, ast.Pow):
                return a ** b
            return a % b
        raise ValueError("Небезпечний або непідтримуваний вираз")

    return _eval(node)


def _open_path_or_app(target: str, apps: dict[str, str]) -> CommandResult:
    key = target.strip().lower()
    cmd = apps.get(key, target)

    try:
        if Path(cmd).exists() or cmd.endswith(".exe"):
            subprocess.Popen(cmd, shell=True)
        else:
            subprocess.Popen(cmd, shell=True)
        return CommandResult(True, f"Відкрив: {target}")
    except Exception as exc:
        return CommandResult(False, f"Не вдалося відкрити {target}: {exc}")


def _web_search(query: str) -> CommandResult:
    if not query.strip():
        return CommandResult(False, "Порожній запит")
    url = f"https://www.google.com/search?q={query.strip().replace(' ', '+')}"
    webbrowser.open(url)
    return CommandResult(True, f"Шукаю: {query}")


def _type_text(text: str) -> CommandResult:
    if not text:
        return CommandResult(False, "Немає тексту для введення")
    pyautogui.write(text, interval=0.01)
    return CommandResult(True, "Надрукував текст")


def _hotkey(keys: str) -> CommandResult:
    parts = [k.strip() for k in keys.split("+") if k.strip()]
    if not parts:
        return CommandResult(False, "Невірні клавіші")
    pyautogui.hotkey(*parts)
    return CommandResult(True, f"Виконав hotkey: {'+'.join(parts)}")


def _guard_dangerous(text: str, safe_mode: bool) -> bool:
    if not safe_mode:
        return False
    lowered = text.lower()
    return any(token in lowered for token in BLOCKED_TOKENS)


def _system_action(action: str) -> CommandResult:
    a = action.strip().lower()
    try:
        if a in {"згорни всі вікна", "згорни все"}:
            pyautogui.hotkey("win", "d")
            return CommandResult(True, "Згорнув усі вікна")
        if a in {"закрий активне вікно", "закрий вікно"}:
            pyautogui.hotkey("alt", "f4")
            return CommandResult(True, "Закрив активне вікно")
        if a in {"переключи вікно", "наступне вікно"}:
            pyautogui.hotkey("alt", "tab")
            return CommandResult(True, "Перемкнув вікно")
        if a in {"скріншот", "зроби скріншот"}:
            pyautogui.hotkey("win", "shift", "s")
            return CommandResult(True, "Відкрив інструмент скріншоту")
        if a in {"mute", "вимкни звук"}:
            pyautogui.press("volumemute")
            return CommandResult(True, "Перемкнув mute")
        if a in {"гучність плюс"}:
            pyautogui.press("volumeup")
            return CommandResult(True, "Гучність збільшено")
        if a in {"гучність мінус"}:
            pyautogui.press("volumedown")
            return CommandResult(True, "Гучність зменшено")
        if a in {"відкрий налаштування"}:
            os.system("start ms-settings:")
            return CommandResult(True, "Відкрив налаштування")
        if a in {"відкрий диспетчер задач"}:
            os.system("start taskmgr")
            return CommandResult(True, "Відкрив диспетчер задач")
        if a in {"відкрий провідник"}:
            os.system("start explorer")
            return CommandResult(True, "Відкрив провідник")
        if a in {"відкрий cmd"}:
            os.system("start cmd")
            return CommandResult(True, "Відкрив cmd")
        if a in {"відкрий powershell"}:
            os.system("start powershell")
            return CommandResult(True, "Відкрив PowerShell")
    except Exception as exc:
        return CommandResult(False, f"Помилка системної дії: {exc}")
    return CommandResult(False, "Системна дія не підтримується")


def normalize_transcript(text: str) -> str:
    q = " ".join(text.strip().split())
    ql = q.lower()
    for bad, good in NORMALIZE_REPLACEMENTS.items():
        ql = ql.replace(bad, good)
    return ql


def _local_parse(text: str) -> dict[str, str]:
    q = normalize_transcript(text)
    if q in {
        "згорни всі вікна",
        "згорни все",
        "закрий активне вікно",
        "закрий вікно",
        "переключи вікно",
        "наступне вікно",
        "скріншот",
        "зроби скріншот",
        "mute",
        "вимкни звук",
        "гучність плюс",
        "гучність мінус",
        "відкрий налаштування",
        "відкрий диспетчер задач",
        "відкрий провідник",
        "відкрий cmd",
        "відкрий powershell",
    }:
        return {"intent": "system_action", "argument": q, "say": "Виконую системну дію"}
    if q.startswith("відкрий "):
        return {"intent": "open", "argument": q[7:], "say": f"Відкриваю {q[7:]}"}
    if q.startswith("знайди ") or q.startswith("пошук "):
        arg = q.split(" ", 1)[1] if " " in q else ""
        return {"intent": "search", "argument": arg, "say": f"Шукаю {arg}"}
    if q.startswith("порахуй "):
        return {"intent": "calc", "argument": q[8:], "say": "Рахую"}
    if q.startswith("надрукуй "):
        return {"intent": "type_text", "argument": q[9:], "say": "Друкую текст"}
    if q.startswith("надрукуйте "):
        return {"intent": "type_text", "argument": q[10:], "say": "Друкую текст"}
    if q.startswith("гаряча клавіша "):
        return {"intent": "hotkey", "argument": q[14:], "say": "Виконую гарячу клавішу"}
    if q == "аналіз буфера":
        return {"intent": "analyze_clipboard", "argument": "", "say": "Аналізую буфер"}
    if q.startswith("аналіз файлу "):
        return {"intent": "analyze_file", "argument": text[12:].strip(), "say": "Аналізую файл"}
    if q in {"допомога", "help"}:
        return {"intent": "help", "argument": "", "say": "Показую допомогу"}
    if q == "стоп":
        return {"intent": "stop", "argument": "", "say": "Зупиняюсь"}
    return {"intent": "unknown", "argument": text, "say": "Не зрозумів команду"}


def parse_command(text: str, config: dict[str, Any]) -> dict[str, str]:
    parsed = parse_command_with_groq(text, config)
    if parsed and parsed.get("intent") in INTENTS:
        return {
            "intent": str(parsed.get("intent", "unknown")),
            "argument": str(parsed.get("argument", "")),
            "say": str(parsed.get("say", "")),
        }
    return _local_parse(text)


def execute_parsed_command(cmd: dict[str, str], config: dict[str, Any]) -> CommandResult:
    intent = cmd.get("intent", "unknown")
    arg = cmd.get("argument", "")
    ql = f"{intent} {arg}".lower()
    apps = config.get("apps", {})
    safe_mode = bool(config.get("safe_mode", True))

    if _guard_dangerous(ql, safe_mode):
        return CommandResult(False, "Команда заблокована safe-mode")

    if intent == "open":
        return _open_path_or_app(arg, apps)
    if intent == "search":
        return _web_search(arg)
    if intent == "calc":
        expr = arg.strip().replace(",", ".")
        try:
            val = safe_eval_math(expr)
            return CommandResult(True, f"Результат: {val}")
        except Exception as exc:
            return CommandResult(False, f"Не зміг порахувати: {exc}")
    if intent == "type_text":
        return _type_text(arg)
    if intent == "hotkey":
        return _hotkey(arg)
    if intent == "analyze_clipboard":
        text_data = pyperclip.paste()
        hints = analyze_text(text_data)
        return CommandResult(True, "\n".join(hints))
    if intent == "analyze_file":
        hints = analyze_file(arg)
        return CommandResult(True, "\n".join(hints))
    if intent == "help":
        return CommandResult(
            True,
            """Команди:
- відкрий <програма>
- знайди <запит>
- порахуй <вираз>
- надрукуй <текст>
- гаряча клавіша ctrl+shift+s
- скріншот / згорни всі вікна / закрий активне вікно
- відкрий налаштування / відкрий диспетчер задач
- аналіз буфера
- аналіз файлу C:\\шлях\\file.py
- стоп""",
        )
    if intent == "system_action":
        return _system_action(arg)
    if intent == "stop":
        return CommandResult(True, "STOP_SIGNAL")
    return CommandResult(False, "Не зрозумів команду. Скажи 'допомога'.")


def execute_command(text: str, config: dict[str, Any]) -> CommandResult:
    parsed = parse_command(text, config)
    return execute_parsed_command(parsed, config)
