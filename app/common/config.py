import json
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")  # <корень проекта>/.env


def _get_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    return int(raw) if raw is not None and raw.strip() != "" else default


def _get_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    return float(raw) if raw is not None and raw.strip() != "" else default


def _get_proxies(name: str = "PROXIES") -> list[dict[str, str]]:
    raw = os.getenv(name, "").strip()
    if not raw:
        return []
    parsed = json.loads(raw)
    if not isinstance(parsed, list):
        raise ValueError(f"{name} в .env должен быть JSON-списком объектов")
    return parsed


MAX_PROXY_ATTEMPTS = _get_int("MAX_PROXY_ATTEMPTS", 3)        # сколько разных прокси перебрать (если прокси настроены)
RETRIES_PER_PROXY = _get_int("RETRIES_PER_PROXY", 3)         # сколько раз пробовать на одном прокси (или без прокси)
RETRY_DELAY_SECONDS = _get_float("RETRY_DELAY_SECONDS", 2.0) # пауза между повторами; умножается на номер попытки (2 с, 4 с...)
MAX_CONCURRENT_REQUESTS = _get_int("MAX_CONCURRENT_REQUESTS", 3)
PROXY_COOLDOWN_SECONDS = _get_int("PROXY_COOLDOWN_SECONDS", 300)  # сколько прокси отдыхает после ошибки

PROXIES: list[dict[str, str]] = _get_proxies("PROXIES")

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
ADMIN_API_KEY = os.getenv("ADMIN_API_KEY", "")
DATABASE_URL = os.getenv("DATABASE_URL", "")