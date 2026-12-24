import os

os.environ["DATABASE_URL"] = (
    "postgresql+asyncpg://test:test@localhost:5433/price_tracker_test"
)
os.environ["PROXIES"] = "[]"


from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


def _read(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


@pytest.fixture
def page_with_datalayer() -> str:
    return _read("page_with_datalayer.html")


@pytest.fixture
def page_without_datalayer() -> str:
    return _read("page_without_datalayer.html")


@pytest.fixture
def page_with_captcha() -> str:
    return _read("page_with_captcha.html")
