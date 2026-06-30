#!/usr/bin/env python3
"""
MCP-сервер «Gemini как инструмент» для Claude Code.

Делает Gemini нативным инструментом Claude (паттерн «оркестратор → исполнитель»):
Claude делегирует объёмную/черновую работу, не тратя свой контекст на сырьё.

Инструменты:
  - ask_gemini(prompt, model)        — быстрый прямой вызов Gemini API (без веб-поиска)
  - gemini_web_search(query, model)  — ответ Gemini с веб-поиском (через Gemini CLI)

Ключ берётся из окружения GEMINI_API_KEY (проброшен из .env через docker-compose).
Запуск (см. .mcp.json): /opt/venv/bin/python /workspace/tools/shared/gemini_mcp.py
"""
import os
import subprocess

from mcp.server.fastmcp import FastMCP

ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/openai/"
DEFAULT_MODEL = os.environ.get("GRAPHIFY_GEMINI_MODEL", "gemini-3.5-flash")

mcp = FastMCP("gemini")


def _client():
    from openai import OpenAI
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY не задан в окружении (см. .env).")
    return OpenAI(api_key=key, base_url=ENDPOINT)


def _ask(prompt: str, model: str) -> str:
    resp = _client().chat.completions.create(
        model=model,
        temperature=0,
        messages=[{"role": "user", "content": prompt}],
    )
    return (resp.choices[0].message.content or "").strip()


@mcp.tool()
def ask_gemini(prompt: str, model: str = DEFAULT_MODEL) -> str:
    """Делегировать задачу Gemini (прямой вызов API, без веб-поиска).

    Подходит для: суммаризации/выжимки из больших текстов, массового извлечения
    полей, классификации, переформатирования, чернового перевода и нормализации
    орфографии. Верни Gemini весь нужный материал прямо в prompt.

    model по умолчанию gemini-3.5-flash; при лимитах укажи gemini-3.1-flash-lite.
    pro-модели на free-tier недоступны.
    """
    try:
        return _ask(prompt, model)
    except Exception as e:  # noqa: BLE001 — ошибку нужно вернуть агенту как текст
        return f"[gemini error] {e}"


@mcp.tool()
def gemini_web_search(query: str, model: str = DEFAULT_MODEL) -> str:
    """Ответ Gemini с веб-поиском (актуальная информация из интернета).

    Использует Gemini CLI с встроенным поиском. Медленнее ask_gemini — применяй,
    когда нужны свежие/внешние данные, а не обработка переданного текста.
    """
    env = dict(os.environ, GEMINI_CLI_TRUST_WORKSPACE="true")
    try:
        proc = subprocess.run(
            ["gemini", "-m", model, "-y", "-p", query, "-o", "text"],
            capture_output=True, text=True, timeout=180, env=env, cwd="/workspace",
        )
        out = (proc.stdout or "").strip()
        return out or f"[gemini-cli error] {(proc.stderr or '').strip()[:500]}"
    except subprocess.TimeoutExpired:
        return "[gemini-cli error] таймаут веб-поиска (180с)"
    except Exception as e:  # noqa: BLE001
        return f"[gemini-cli error] {e}"


if __name__ == "__main__":
    mcp.run()
