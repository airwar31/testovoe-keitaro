# Keitaro Wrapper (Campaign Creator & Stream Offer Split Editor)

Веб-обёртка над Admin API трекера **Keitaro** на стеке **FastAPI + SQLAlchemy + Alembic + Vanilla JS/HTML/CSS**.

Реализованы две части задания:
1. **Создаватор кампаний (`/create`)** — создание кампании по имени, гео-коду страны (или списку стран через запятую) и офферу Keitaro (поиск с автокомплитом по ID/названию/гео) с привязкой домена, группы и источника трафика из API. Автоматически создаёт 2 потока:
   - **Flow 1 (`regular` / `redirect`)** — фильтр `country` (`accept`) на выбранное ГЕО → редирект на `https://google.com`.
   - **Flow 2 (`default` / `landings`)** — выбранный оффер со сплитом `100%`.
   - При ошибке создания одного из потоков неполная кампания автоматически откатывается в Keitaro.
2. **Редактор кампании (`/campaigns/{id}`)** — управление составом офферов и долями трафика (`Share`) внутри потоков с локальным черновиком в БД:
   - **`FETCH STREAMS FROM KT`** — синхронизация потоков и офферов из Keitaro (удалённые ранее офферы из локальной истории сохраняются внизу списка как `0% (removed)` с кнопкой **`BRING BACK`**).
   - **`ADD`** — выбор оффера с автокомплитом и автоматическим пересчётом долей.
   - **`REMOVE` / `BRING BACK`** — исключение оффера в `0% (removed)` и возврат обратно с перераспределением долей до `100%`.
   - **Pin (`📌`) и ручной ввод `Share`** — закрепление доли выбранных офферов (оставшийся процент `100 - sum(pinned)` делится поровну между незакреплёнными активными офферами, например при одном закреплённом на `25%` и двух незакреплённых распределяется как `38%` / `37%` / `25%`).
   - **`PUSH TO KT` / `CANCEL`** — панель несохранённых изменений с жёлтой подсветкой строк; отправка изменений в `PUT /admin_api/v1/streams/{id}` или откат локального черновика к последнему синхронизированному состоянию.
   - **`VIEW IN KT`** и **`SHOW ALL OFFERS`** — быстрый переход в админку Keitaro и просмотр/поиск по полному каталогу офферов.

---

## Архитектура и сценарии работы

```mermaid
flowchart TD
    UI["Frontend SPA (index.html + app.js)"] -->|"HTTP API"| API["FastAPI Routers (catalog.py, campaigns.py)"]

    subgraph Services["Сервисный слой"]
        CS["CatalogService (кэш справочников)"]
        CampS["CampaignService (создание и синхронизация)"]
        SM["share_math (пересчёт долей и пины)"]
    end

    API --> CS
    API --> CampS
    CampS --> SM

    CampS -->|"Campaign, Stream, StreamOffer"| DB[("SQLAlchemy DB (SQLite / PostgreSQL)")]
    CS -->|"GET domains, groups, traffic_sources, offers"| KT["KeitaroClient (httpx)"]
    CampS -->|"POST, GET, PUT, DELETE"| KT
    KT -->|"Admin API v1"| Keitaro["Keitaro Tracker / Emulator"]

    subgraph Creator["1. Создаватор кампаний"]
        C1["POST /api/campaigns (name, geo, offer_id)"] --> C2["POST /campaigns"]
        C2 --> C3["Flow 1: country accept -> https://google.com"]
        C2 --> C4["Flow 2: выбранный оффер 100%"]
    end

    subgraph Editor["2. Редактор потоков"]
        E1["ADD / REMOVE / BRING BACK / Pin / Share"] --> E2["Черновик в БД (local_state, local_share)"]
        E2 -->|"CANCEL"| E3["Откат к synced_state / synced_share"]
        E2 -->|"PUSH TO KT"| E4["PUT /streams/{id} (активные офферы)"]
        E5["FETCH STREAMS FROM KT"] -->|"GET /campaigns/{id}/streams"| E2
    end
```

---

## Структура проекта

```text
├── alembic/                 # Миграции Alembic (SQLite / PostgreSQL)
│   └── versions/
├── app/
│   ├── config.py            # Настройки из переменных окружения (.env)
│   ├── database.py          # SQLAlchemy 2.0 engine и SessionLocal
│   ├── models.py            # ORM-модели: Campaign, Stream, StreamOffer
│   ├── schemas.py           # Pydantic v2 схемы запросов/ответов
│   ├── keitaro_client.py    # HTTP-клиент Keitaro Admin API v1 (httpx)
│   ├── dependencies.py      # FastAPI DI провайдеры
│   ├── services/
│   │   ├── share_math.py    # Чистая математика долей, пинов и балансировки
│   │   ├── catalog_service.py  # Кэшированный каталог (domains, groups, sources, offers)
│   │   └── campaign_service.py # Логика создания, синхронизации, push/cancel
│   ├── routers/
│   │   ├── catalog.py       # /api/catalog/*
│   │   └── campaigns.py     # /api/campaigns/*
│   ├── static/              # CSS и JS клиентского SPA
│   ├── templates/           # index.html
│   └── main.py              # Точка входа FastAPI + SPA роутинг
├── tests/                   # Unit и интеграционные тесты (pytest)
├── .env.example
├── alembic.ini
├── Dockerfile
├── docker-compose.yml
└── requirements.txt
```

---

## Настройка окружения

Скопируйте `.env.example` в `.env` и укажите ваш API-ключ Keitaro:

```bash
cp .env.example .env
```

Содержимое `.env`:

```env
KEITARO_BASE_URL=https://keitaro-for-tests.etolegko.com
KEITARO_API_KEY=<ваш_ключ_из_админки_keitaro>
KEITARO_TIMEOUT_SECONDS=20

# Для быстрого локального запуска (SQLite):
DATABASE_URL=sqlite:///./keitaro_wrapper.db

# Или для PostgreSQL:
# DATABASE_URL=postgresql+psycopg2://postgres:postgres@localhost:5432/keitaro_wrapper

DEFAULT_CAMPAIGN_PREFIX=test_chernoklinov_
```

> Внимание: файл `.env` добавлен в `.gitignore` и не должен попадать в репозиторий.

---

## Локальный запуск (Python + SQLite / PostgreSQL)

### 1. Создание виртуального окружения и установка зависимостей

**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

**Linux / macOS:**
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Применение миграций БД (Alembic)

Перед первым запуском (и после любых обновлений схемы) выполните:

```bash
alembic upgrade head
```

Полезные команды Alembic:
- Проверить текущую ревизию: `alembic current`
- Откатить последнюю миграцию: `alembic downgrade -1`
- Создать новую миграцию после правки моделей: `alembic revision --autogenerate -m "описание"`

### 3. Запуск веб-сервера

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

После запуска интерфейс доступен по адресу:
- Приложение: http://127.0.0.1:8000/
- Swagger / OpenAPI: http://127.0.0.1:8000/docs

---

## Запуск через Docker Compose (PostgreSQL + FastAPI)

Если установлен Docker, можно поднять приложение вместе с PostgreSQL одной командой (миграции `alembic upgrade head` выполняются автоматически при старте контейнера):

```bash
cp .env.example .env
# впишите свой KEITARO_API_KEY в .env
docker compose up --build
```

Остановить контейнеры:
```bash
docker compose down
```

---

## Запуск тестов

Тесты не ходят в боевой API Keitaro (используют `MockTransport` и in-memory эмулятор + временную SQLite БД):

```bash
pytest -v
```
