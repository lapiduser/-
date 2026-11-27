# -*- coding: utf-8 -*-
"""Нейронный слой. Цепочка провайдеров: GigaChat -> Pollinations -> OpenRouter."""
import base64
import json
import time
import uuid
import logging

import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

import config

log = logging.getLogger("llm")

_last_errors = []  # [(время, провайдер, текст)]


def record_error(provider: str, text: str):
    _last_errors.append((time.strftime("%H:%M:%S"), provider, str(text)[:400]))
    del _last_errors[:-5]  # храним последние 5


def get_last_errors():
    return list(_last_errors)


# ---------------------------------------------------------------- GigaChat
_giga_token = None
_giga_token_exp = 0.0

GIGA_OAUTH_URL = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"
GIGA_API_URL = "https://api.giga.chat/api/chat/completions"


def _giga_get_token():
    """Получает (и кэширует) access-токен GigaChat из Authorization Key."""
    global _giga_token, _giga_token_exp
    if _giga_token and time.time() < _giga_token_exp - 60:
        return _giga_token
    if not config.GIGA_AUTH_KEY:
        raise RuntimeError("GIGA_AUTH_KEY не задан")
    resp = requests.post(
        GIGA_OAUTH_URL,
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
            "RqUID": str(uuid.uuid4()),
            "Authorization": f"Basic {config.GIGA_AUTH_KEY}",
        },
        data={"scope": config.GIGA_SCOPE},
        timeout=config.LLM_TIMEOUT,
        verify=False,
    )
    if resp.status_code == 401:
        raise RuntimeError("GigaChat: HTTP 401 — ключ неверный или скопирован с лишними пробелами")
    if resp.status_code == 403:
        raise RuntimeError("GigaChat: HTTP 403 — доступ к API не выдан, проверь проект в Studio")
    resp.raise_for_status()
    data = resp.json()
    _giga_token = data["access_token"]
    _giga_token_exp = time.time() + int(data.get("expires_at", 1800)) - 120
    return _giga_token


def _chat_via_gigachat(messages):
    token = _giga_get_token()
    resp = requests.post(
        GIGA_API_URL,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        json={
            "model": config.GIGA_MODEL,
            "messages": messages,
            "temperature": 0.8,
            "max_tokens": 300,
        },
        timeout=config.LLM_TIMEOUT,
        verify=False,
    )
    if resp.status_code == 429:
        raise RuntimeError("GigaChat: HTTP 429 — очередь занята (лимит одного потока), подожди минуту")
    resp.raise_for_status()
    data = resp.json()
    return data["choices"][0]["message"]["content"]


# ------------------------------------------------------------- Pollinations
def _chat_via_pollinations(messages):
    resp = requests.post(
        "https://text.pollinations.ai/openai",
        json={"model": "openai", "messages": messages, "max_tokens": 300},
        timeout=config.LLM_TIMEOUT,
    )
    if resp.status_code == 429:
        raise RuntimeError("Pollinations: слишком часто (1 запрос в 15 сек), чуть подожди")
    resp.raise_for_status()
    data = resp.json()
    return data["choices"][0]["message"]["content"]


# --------------------------------------------------------------- OpenRouter
def _chat_via_openrouter(messages):
    if not config.OPENROUTER_API_KEY:
        raise RuntimeError("OPENROUTER_API_KEY не задан (это запасной провайдер)")
    resp = requests.post(
        "https://openrouter.ai/api/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {config.OPENROUTER_API_KEY}",
            "Content-Type": "application/json",
        },
        json={
            "model": config.OPENROUTER_MODEL,
            "messages": messages,
            "max_tokens": 300,
        },
        timeout=config.LLM_TIMEOUT,
    )
    if resp.status_code == 402:
        raise RuntimeError("OpenRouter: нужны кредиты для этой модели (402)")
    if resp.status_code == 429:
        raise RuntimeError("OpenRouter: дневной лимит бесплатных запросов исчерпан (429)")
    resp.raise_for_status()
    data = resp.json()
    return data["choices"][0]["message"]["content"]


PROVIDERS = {
    "gigachat": _chat_via_gigachat,
    "pollinations": _chat_via_pollinations,
    "openrouter": _chat_via_openrouter,
}


def _run_chain(messages):
    """Идёт по цепочке провайдеров. Возвращает (текст, имя_провайдера)."""
    errors = []
    for name in config.LLM_PROVIDER_CHAIN:
        fn = PROVIDERS.get(name)
        if not fn:
            continue
        try:
            text = fn(messages)
            if text and text.strip():
                return text.strip(), name
            raise RuntimeError("пустой ответ")
        except Exception as e:
            record_error(name, e)
            errors.append(f"{name}: {e}")
            log.warning("Провайдер %s упал: %s", name, e)
    raise RuntimeError("Ни один провайдер не ответил. " + " | ".join(errors))


def _extract_json(text: str) -> dict:
    """Вытаскивает JSON из ответа модели (терпит markdown-обёртки)."""
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return {"reply": text.strip()[:500], "charm": 1, "note": ""}
    try:
        obj = json.loads(text[start : end + 1])
        if "reply" not in obj:
            raise ValueError
        return obj
    except Exception:
        return {"reply": text[start : end + 1][:500], "charm": 1, "note": ""}


def ask_character(system_prompt: str, history: list, user_text: str, mood: int) -> dict:
    """Вопрос персонажу. history — список [(роль, текст)]."""
    mood_hint = (
        "Твоё настроение сейчас высокое — ты расположена к собеседнику."
        if mood >= 60
        else "Твоё настроение среднее — ты немного охладела, отвечаешь суше."
        if mood >= 30
        else "Ты уже раздражена собеседником — отвечай коротко и холодно."
        if mood >= 1
        else "Ты обижена и закрылась — но этот ход обрабатывает код, этот промпт не для тебя."
    )
    messages = [{"role": "system", "content": system_prompt + " Настроение: " + mood_hint}]
    for role, text in history[-8:]:
        messages.append({"role": role, "content": text})
    messages.append({"role": "user", "content": user_text})
    raw, provider = _run_chain(messages)
    obj = _extract_json(raw)
    obj["_provider"] = provider
    try:
        obj["charm"] = max(0, min(3, int(obj.get("charm", 1))))
    except (TypeError, ValueError):
        obj["charm"] = 1
    return obj


def ask_review(character_name: str, history: list, charm_total: int) -> str:
    """Разбор от тренера в конце уровня."""
    dialogue = "\n".join(f"{role.upper()}: {text}" for role, text in history[-14:])
    prompt = (
        f"Ты — тренер по общению. Проходил уровень с персонажем {character_name}, "
        f"набрано очков обаяния: {charm_total}. Вот диалог:\n{dialogue}\n\n"
        "Дай короткий разбор (4-6 строк): что человек делал хорошо, где ошибался, "
        "один конкретный совет на будущее. Дружелюбно, на 'ты', без списков."
    )
    messages = [{"role": "user", "content": prompt}]
    raw, _ = _run_chain(messages)
    return raw[:800]
