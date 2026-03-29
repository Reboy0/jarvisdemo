"""Voice + text control loop for Jarvis."""

from __future__ import annotations

import json
import queue
import threading
from pathlib import Path

import pyttsx3
import speech_recognition as sr

from jarvis.commands import execute_parsed_command, parse_command

BASE_DIR = Path(__file__).parent
CONFIG_PATH = BASE_DIR / "config.json"


def load_config() -> dict:
    defaults = {
        "assistant_name": "jarvis",
        "language": "uk-UA",
        "safe_mode": True,
        "ai_parser": {
            "enabled": True,
            "provider": "groq",
            "api_key_env": "GROQ_API_KEY",
            "model": "llama-3.1-8b-instant",
            "timeout_sec": 7,
        },
        "apps": {},
    }
    if CONFIG_PATH.exists():
        # PowerShell often writes UTF-8 with BOM; utf-8-sig handles both.
        loaded = json.loads(CONFIG_PATH.read_text(encoding="utf-8-sig"))
        merged = {**defaults, **loaded}
        if isinstance(defaults["ai_parser"], dict):
            merged["ai_parser"] = {
                **defaults["ai_parser"],
                **loaded.get("ai_parser", {}),
            }
        return merged
    return defaults


class Speaker:
    def __init__(self, voice_id: str | None = None, rate: int = 190) -> None:
        self.engine = pyttsx3.init()
        self.engine.setProperty("rate", rate)
        if voice_id:
            self.engine.setProperty("voice", voice_id)
        self.q: queue.Queue[str] = queue.Queue()
        self._thread = threading.Thread(target=self._worker, daemon=True)
        self._thread.start()

    def _worker(self) -> None:
        while True:
            msg = self.q.get()
            self.engine.say(msg)
            self.engine.runAndWait()

    def say(self, text: str) -> None:
        print(f"Jarvis: {text}")
        self.q.put(text)


def _all_voices() -> list:
    engine = pyttsx3.init()
    return list(engine.getProperty("voices") or [])


def _pick_jarvis_like_voice() -> str | None:
    voices = _all_voices()
    preferred_tokens = ["david", "mark", "guy", "male", "en-us", "english"]
    for token in preferred_tokens:
        for v in voices:
            raw = f"{v.id} {v.name}".lower()
            if token in raw:
                return v.id
    return voices[0].id if voices else None


def choose_voice_profile() -> tuple[str | None, int]:
    voices = _all_voices()
    print("\nВибір голосу:")
    print("1) Default system")
    print("2) Jarvis-like (глибший/повільніший)")
    print("3) Обрати конкретний голос із системи")
    choice = input("Оберіть [1/2/3] (default 2): ").strip() or "2"

    if choice == "1":
        return None, 190
    if choice == "3":
        if not voices:
            return None, 190
        print("\nДоступні голоси:")
        for i, v in enumerate(voices, start=1):
            print(f"{i}) {v.name} [{v.id}]")
        idx_raw = input("Номер голосу (default 1): ").strip() or "1"
        try:
            idx = max(1, min(len(voices), int(idx_raw)))
        except ValueError:
            idx = 1
        return voices[idx - 1].id, 185
    return _pick_jarvis_like_voice(), 170


class Listener:
    def __init__(self, language: str) -> None:
        self.recognizer = sr.Recognizer()
        self.language = language

    def listen_once(self) -> str:
        with sr.Microphone() as src:
            self.recognizer.adjust_for_ambient_noise(src, duration=0.35)
            print("Слухаю...")
            try:
                audio = self.recognizer.listen(src, timeout=8, phrase_time_limit=8)
            except sr.WaitTimeoutError:
                # No speech detected in timeout window; keep loop alive.
                return ""

        try:
            return self.recognizer.recognize_google(audio, language=self.language)
        except sr.UnknownValueError:
            return ""
        except sr.RequestError as exc:
            return f"__speech_error__:{exc}"


def run_voice_mode(config: dict) -> None:
    voice_id, rate = choose_voice_profile()
    speaker = Speaker(voice_id=voice_id, rate=rate)
    listener = Listener(config.get("language", "uk-UA"))

    speaker.say("Готовий. Скажіть команду або стоп.")

    while True:
        heard = listener.listen_once().strip()
        if not heard:
            continue
        if heard.startswith("__speech_error__"):
            speaker.say("Проблема зі speech API. Можна перейти в текстовий режим.")
            continue

        parsed = parse_command(heard, config)
        print(f"You: {heard}")
        print(f"Parsed: {parsed.get('intent')} -> {parsed.get('argument', '')}")
        result = execute_parsed_command(parsed, config)

        if result.message == "STOP_SIGNAL":
            speaker.say("Зупиняюсь.")
            break

        speaker.say(result.message)


def run_text_mode(config: dict) -> None:
    voice_id, rate = choose_voice_profile()
    speaker = Speaker(voice_id=voice_id, rate=rate)
    print("Текстовий режим. Введи 'допомога' або 'стоп'.")
    while True:
        user = input("You> ").strip()
        if not user:
            continue
        parsed = parse_command(user, config)
        print(f"Parsed: {parsed.get('intent')} -> {parsed.get('argument', '')}")
        result = execute_parsed_command(parsed, config)
        if result.message == "STOP_SIGNAL":
            speaker.say("Зупиняюсь.")
            break
        speaker.say(result.message)


if __name__ == "__main__":
    cfg = load_config()
    mode = input("Режим [voice/text] (default voice): ").strip().lower() or "voice"
    if mode == "text":
        run_text_mode(cfg)
    else:
        run_voice_mode(cfg)
