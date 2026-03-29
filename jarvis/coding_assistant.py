"""Local coding assistant helpers (rule-based)."""

from __future__ import annotations

import re
from pathlib import Path

COMMON_HINTS = [
    (re.compile(r"NameError: name '(.+)' is not defined"), "Перевір імпорт або опечатку в імені змінної/функції."),
    (re.compile(r"ModuleNotFoundError: No module named '(.+)'"), "Встанови пакет через pip або перевір віртуальне оточення."),
    (re.compile(r"TypeError: unsupported operand"), "Перевір типи операндів; можливо, треба int()/float() або інша операція."),
    (re.compile(r"SyntaxError:"), "Є синтаксична помилка: перевір дужки, двокрапки, лапки, відступи."),
    (re.compile(r"IndentationError:"), "Невірні відступи. Уніфікуй пробіли/табуляцію (краще 4 пробіли)."),
    (re.compile(r"AttributeError: '(.+)' object has no attribute '(.+)'"), "Метод/поле не існує для цього типу. Перевір API об'єкта."),
    (re.compile(r"ReferenceError:"), "JS: змінну використано до оголошення або не в тій області видимості."),
    (re.compile(r"Cannot read properties of undefined"), "JS: об'єкт undefined/null. Додай перевірку перед доступом."),
]


def _line_number_from_traceback(text: str) -> int | None:
    match = re.search(r"line (\d+)", text)
    if not match:
        return None
    return int(match.group(1))


def analyze_text(text: str) -> list[str]:
    hints: list[str] = []
    cleaned = text.strip()
    if not cleaned:
        return ["Немає тексту для аналізу."]

    for pattern, hint in COMMON_HINTS:
        if pattern.search(cleaned):
            hints.append(hint)

    if "Traceback (most recent call last):" in cleaned:
        line = _line_number_from_traceback(cleaned)
        if line is not None:
            hints.append(f"Подивись на рядок {line} у файлі зі стеку викликів.")

    if "TODO" in cleaned:
        hints.append("Знайдено TODO: розбий задачу на кроки та закрий найкритичніший пункт першим.")

    if not hints:
        hints.append("Явну типову помилку не впізнав. Скинь traceback повністю або файл для точнішого аналізу.")

    return hints


def analyze_file(path: str) -> list[str]:
    p = Path(path)
    if not p.exists():
        return [f"Файл не знайдено: {path}"]

    try:
        data = p.read_text(encoding="utf-8", errors="ignore")
    except OSError as exc:
        return [f"Не вдалося прочитати файл: {exc}"]

    hints = analyze_text(data)

    if p.suffix.lower() == ".py" and "if __name__ == '__main__':" not in data:
        hints.append("Для запускного скрипта можна додати блок if __name__ == '__main__':")

    return hints
