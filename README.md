# Price Tracker (Allegro)

Парсер отслеживает цены на товары Allegro: открывает страницы товаров в Chromium (через
`patchright`), достаёт цену из `dataLayer` и сохраняет её в Postgres.

> ВНИМАНИЕ! ВСЁ ЗАВАЙБКОЖЕНО В ХЛАМ! МОЖЕТ БЫТЬ ПЕРЕДОЗИРОВКА ИИ КОДОМ!

## Как это работает

Один запуск `app/common/main.py`:

1. Читает из Postgres все товары (`id`, `url`) через `storage.get_all_urls_for_update()`.
2. Обрабатывает их параллельно (до `MAX_CONCURRENT_REQUESTS`, у каждого свой Chromium):
   - открывает страницу и получает HTML (`browse.get_allegro_datalayer_html`);
   - проверяет наличие капчи;
   - достаёт цену из `dataLayer` (`browse.get_price`);
   - при `PlaywrightError`/`CaptchaError` повторяет попытку; при капче с включёнными прокси
     сразу переходит к следующему прокси. `ProxyPool` раздаёт прокси по кругу, после
     исчерпания попыток на слоте выдерживается `PROXY_COOLDOWN_SECONDS`.
3. Собирает успешные результаты в `Prices` и одной транзакцией обновляет `last_price` и
   `updated_at` через `storage.update_prices()`.
4. Если цену получить не удалось, у товара остаётся старая цена.

Redis и HTTP API в проекте нет: единственное хранилище — Postgres.

## Структура проекта

```
parser/
├── .github/workflows/ci.yml   CI: gitleaks, линтеры и тесты
├── alembic/
│   ├── env.py                 настройка Alembic (URL из .env)
│   └── versions/              миграции
├── app/common/
│   ├── base.py                async engine и фабрика сессий SQLAlchemy
│   ├── browse.py              Chromium (patchright), капча, dataLayer, цена
│   ├── config.py              настройки из .env (pydantic-settings)
│   ├── logger.py              setup_logger(): консоль и logs/app.log
│   ├── main.py                точка входа парсера (один прогон)
│   ├── models.py              модель Item (SQLAlchemy)
│   ├── proxy_pool.py          пул прокси
│   ├── schemas.py             Pydantic-схемы и нормализация ссылок
│   ├── script.py              process_url(): повторы, капча, смена прокси
│   └── storage.py             запросы к Postgres (сессия передаётся снаружи)
├── deploy/logrotate.conf      внешнее вращение logs/app.log
├── tests/
│   ├── fixtures/              сохранённые HTML-страницы Allegro
│   ├── unit/                  тесты без внешних сервисов
│   ├── integration/           тесты с реальным Postgres
│   └── conftest.py            общие фикстуры и тестовое окружение
├── docker-compose.yaml        Postgres и применение миграций
├── docker-compose.test.yaml   тестовый Postgres
├── Dockerfile                 образ приложения на uv
├── pyproject.toml             зависимости и конфиги uv, Alembic, pytest, mypy, vulture
├── uv.lock
├── .env.example
├── .gitleaks.toml             правила gitleaks
├── .pre-commit-config.yaml    локальный хук gitleaks
└── README.md
```

## Запуск

Нужны Python 3.14+, [uv](https://docs.astral.sh/uv/) и Docker (для Postgres). Парсер
запускается на хосте, Postgres — в контейнере.

### 1. Подготовка

```bash
uv sync
uv run patchright install chromium
cp .env.example .env          # Windows: скопируйте .env.example в .env вручную
```

Замените `change-me` в `.env` на свои значения пароля Postgres и проверьте `DATABASE_URL`
(он должен соответствовать `POSTGRES_*`).

### 2. Postgres и миграции

```bash
docker compose up -d --build
```

Поднимается `postgres` (порт `127.0.0.1:${POSTGRES_PORT:-5432}`) и одноразовый сервис
`migrate`, который выполняет `alembic upgrade head` и завершается. `migrate` подключается
к базе по адресу `postgres:5432` и использует пароль из `.env`.

### 3. Добавьте товары

Отдельного API или CLI для управления товарами нет. Товары можно добавить напрямую в
Postgres:

```bash
docker compose exec postgres psql -U tracker -d price_tracker_db \
  -c "INSERT INTO items (name, url) VALUES ('Мой товар', 'https://allegro.pl/oferta/...');"
```

Ссылка должна вести на `allegro.pl`. При чтении схема нормализует её (оставляет только
`https://allegro.pl/<путь>` без query и fragment), но лучше сразу хранить нормализованный
URL. Для работы из кода в `app/common/storage.py` есть `add_item`, `get_item`,
`get_items`, `update_item`, `delete_item` и `get_all_prices`.

### 4. Запустите парсер

```bash
uv run python -m app.common.main
```

Один запуск делает один полный прогон и завершается. В лог пишется
`Обновлено N из M`.

### 5. Посмотрите цены

```bash
docker compose exec postgres psql -U tracker -d price_tracker_db \
  -c "SELECT id, name, url, last_price, updated_at FROM items ORDER BY id;"
```

## Настройки

Все переменные лежат в `.env` в корне проекта (пример — `.env.example`) и читаются через
`pydantic-settings` в `app/common/config.py`.

| Переменная | Что значит |
|---|---|
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `POSTGRES_PORT` | параметры Postgres для Docker и сборки URL |
| `DATABASE_URL` | подключение парсера с хоста: `postgresql+asyncpg://...` |
| `MAX_PROXY_ATTEMPTS` | сколько разных прокси перебрать для одного товара (если прокси настроены) |
| `RETRIES_PER_PROXY` | сколько раз пробовать на одном прокси (или без прокси) |
| `RETRY_DELAY_SECONDS` | пауза между повторами, умножается на номер попытки (2 с, 4 с…) |
| `MAX_CONCURRENT_REQUESTS` | сколько товаров обрабатывается одновременно |
| `PROXY_COOLDOWN_SECONDS` | на сколько прокси «отдыхает» после неудачи (в пределах одного прогона) |
| `PROXIES` | JSON-список прокси `{"server": "...", "username": "...", "password": "..."}`; `[]` = без прокси |

Без прокси будет максимум 3 попытки на товар; с прокси — до 3 × 3 = 9 запусков браузера.
Капча без прокси повторяется как обычная ошибка, с прокси сразу переключает на следующий.

## Логи и миграции

- `setup_logger()` вызывается в начале `main()` и настраивает вывод в консоль и
  `logs/app.log`.
- Вращение лога в приложении не делается: используется внешний `deploy/logrotate.conf`
  (`copytruncate`, ротация по размеру).
- Alembic настраивается секцией `[tool.alembic]` в `pyproject.toml`, отдельный
  `alembic.ini` не нужен. `alembic/env.py` берёт `DATABASE_URL` из окружения/`.env` или
  собирает URL из `POSTGRES_*`.
- При запуске на хосте: `uv run alembic upgrade head`, `uv run alembic revision --autogenerate -m "..."`.

## Запуск по расписанию

Парсер одноразовый, встроенного планировщика нет. Его можно запускать по расписанию
системным cron/Планировщиком заданий, например раз в 15 минут:

```bash
cd /path/to/parser && uv run python -m app.common.main
```

## Тесты

```bash
uv run pytest -m "not integration"          # юнит-тесты, сервисы не нужны

docker compose -f docker-compose.test.yaml up -d --wait
uv run pytest -m integration                # интеграционные тесты
uv run pytest                               # все тесты
docker compose -f docker-compose.test.yaml down
```

Тестовый Postgres поднимается на порту `5433` (БД `price_tracker_test`), хранит данные в
памяти и не связан с рабочим. Если приложение подключено не к тестовой БД, тесты
останавливаются. Схема создаётся настоящими миграциями Alembic, перед каждым тестом
таблицы очищаются.

- **unit:** разбор `dataLayer` и цены, обнаружение капчи, повторы и переключение прокси в
  `process_url`.
- **integration:** запросы `storage`, обновление цен, полный прогон `main()` с подменённым
  браузером (HTML из `tests/fixtures`).

## Линтеры

```bash
uv run ruff check app tests alembic
uv run black --check app tests alembic
uv run mypy app tests
uv run vulture app tests --min-confidence 80
gitleaks git . --config .gitleaks.toml --no-banner --redact --verbose
```

Те же проверки и тесты запускаются в GitHub Actions (`.github/workflows/ci.yml`) на каждый
push и pull request в порядке от быстрых к долгим: gitleaks по истории git, ruff, black,
mypy, vulture, unit-тесты, затем интеграционные тесты с тестовым Postgres из
`docker-compose.test.yaml`.
