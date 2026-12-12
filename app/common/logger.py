import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_DIR = Path(__file__).resolve().parents[2] / "logs"   # <корень проекта>/logs
LOG_DIR.mkdir(exist_ok=True)

_formatter = logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")

logger = logging.getLogger("parser")
logger.setLevel(logging.INFO)
logger.propagate = False

if not logger.handlers:                    # чтобы при повторном импорте не дублировались строки
    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(_formatter)

    file = RotatingFileHandler(
        LOG_DIR / "app.log", maxBytes=5_000_000, backupCount=3, encoding="utf-8"
    )
    file.setFormatter(_formatter)

    logger.addHandler(console)
    logger.addHandler(file)