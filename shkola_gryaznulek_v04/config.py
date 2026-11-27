# -*- coding: utf-8 -*-
"""Настройки. Всё читается из переменных окружения."""
import os

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()

# Провайдеры нейронки (цепочка: пробуем по порядку)
GIGA_AUTH_KEY = os.getenv("GIGA_AUTH_KEY", "").strip()
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "").strip()
LLM_PROVIDER_CHAIN = [
    p.strip().lower()
    for p in os.getenv("LLM_PROVIDER_CHAIN", "gigachat,pollinations,openrouter").split(",")
    if p.strip()
]
LLM_TIMEOUT = int(os.getenv("LLM_TIMEOUT", "40"))

# Модель GigaChat для физлиц
GIGA_MODEL = os.getenv("GIGA_MODEL", "GigaChat")
GIGA_SCOPE = os.getenv("GIGA_SCOPE", "GIGACHAT_API_PERS")

# Модель OpenRouter (бесплатная)
OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "meta-llama/llama-3.3-70b-instruct:free")
