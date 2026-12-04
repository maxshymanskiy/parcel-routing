# Parcel Routing

Сервіс для планування доставки пакунків із малих інтернет-магазинів через кількох перевізників. Каркас містить API на FastAPI, асинхронний рушій SQLAlchemy з драйвером psycopg і локальну інфраструктуру PostgreSQL/PostGIS. Код API розміщено в `src/parcel_routing/`, тести — у `tests/`.

Схема БД і міграції, демомагазин, віджет, кабінет і симулятор перевізників з’являться в наступних PR.

## Запуск у WSL

Потрібні Python 3.12 і `uv`. З кореня репозиторію виконайте:

```bash
uv sync --locked
uv run uvicorn parcel_routing.main:app --reload
```

`uv sync --locked` створить локальне середовище `.venv`, якщо його ще немає. З іншого термінала перевірте відповідь API:

```bash
curl --fail http://127.0.0.1:8000/health
```

`GET /health` повертає HTTP 200 і `{"status":"ok"}` без підключення до БД.

## Запуск у Docker Compose

Потрібні Docker і плагін Docker Compose. Зупиніть локальний Uvicorn, якщо він займає порт 8000.

```bash
docker compose up --build -d
curl --fail http://127.0.0.1:8000/health
```

Compose запускає сервіси `api` і `db`. З хоста PostgreSQL/PostGIS доступний через `127.0.0.1:55432`. Якщо запускаєте API без контейнера, можете скопіювати `.env.example` у `.env` в корені репозиторію. Для підключення цього API до контейнера з БД використовуйте наведений у файлі `DATABASE_URL`. Типові параметри підключення призначені для одноразового локального середовища розробки.

Зупиніть контейнери командою `docker compose down`.

## Перевірки

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest
```
