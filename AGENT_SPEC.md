# PROJECT SPECIFICATION: OZON PROFIT GUARD BOT

## 1. PROJECT OVERVIEW & GOAL
**Product:** Telegram-бот для финансового контроля и мониторинга маржинальности селлеров на маркетплейсе Ozon.
**Core Value:** Предотвращение «слива» бюджета и торговли в минус. Бот ежедневно сводит реальную выручку, все удержания Ozon (комиссии, логистику, эквайринг, возвраты, рекламу), налоги и себестоимость товара (COGS), присылая утренний дайджест и мгновенные алерты при падении маржи.
**Architecture Style:** Модульный монолит со строгой типизацией и чистой архитектурой (отделение расчетного ядра от БД и транспорта).

---

## 2. TECH STACK & STRICT ENGINEERING RULES
* **Language:** Python 3.12+
* **Package Manager:** `uv` (`pyproject.toml` + `uv.lock`).
* **Bot Framework:** `aiogram 3.x` (FSM для диалогов, Routers, Middlewares).
* **Web Server:** `FastAPI` + `uvicorn` (прием вебхуков от ЮKassa и `/health`).
* **Database:** PostgreSQL 16 (`SQLAlchemy 2.0` async + `asyncpg` + `alembic`).
* **Scheduler:** `APScheduler` (`AsyncIOScheduler`).
* **HTTP Client:** `httpx.AsyncClient` + `tenacity` (retry при 429/5xx).
* **Excel:** `openpyxl` (выносить в `asyncio.to_thread()`).
* **Security:** `cryptography.fernet.Fernet` для шифрования Ozon API-ключей.

**Engineering Rules for AI Agent:**
1. **Strict Typing (Kotlin-style):** Везде использовать аннотации типов Python 3.12+ (`str | None`, `list[int]`, `Decimal`). Запрещен `Any` без явного обоснования. Код обязан проходить `mypy --strict` без ошибок.
2. **Code Formatting & Linting:** Код обязан проходить `ruff check .` и `ruff format --check .`.
3. **Financial Precision:** Все денежные суммы, цены, налоги и проценты считать **исключительно через `decimal.Decimal`**, запрещено использовать `float`.
4. **Pure Domain Core:** Модуль `services/margin_engine.py` не должен импортировать SQLAlchemy, aiogram или FastAPI. Только Pydantic-модели / dataclasses и `Decimal`.
5. **Async Safety:** Никаких блокирующих вызовов внутри `async def`. Генерацию/парсинг Excel оборачивать в `asyncio.to_thread()`.
6. **Idempotency:** Повторная синхронизация за ту же дату перезаписывает данные через `UPSERT` (`ON CONFLICT DO UPDATE`), не создавая дублей.

---

## 3. DIRECTORY STRUCTURE
```text
project_root/
├── pyproject.toml
├── docker-compose.yml
├── Dockerfile
├── .env.example
├── alembic/
├── src/
│   ├── config.py             # Pydantic BaseSettings
│   ├── main.py               # Запуск FastAPI + Aiogram Polling/Webhook + APScheduler
│   ├── core/
│   │   ├── security.py       # Fernet encrypt/decrypt
│   │   ├── logging.py        # structlog конфигурация
│   │   └── exceptions.py     # Доменные исключения
│   ├── db/
│   │   ├── session.py        # AsyncEngine & async_sessionmaker
│   │   └── models.py         # SQLAlchemy 2.0 Declarative моделей
│   ├── integrations/
│   │   ├── ozon/
│   │   │   ├── client.py     # Ozon Seller API клиент
│   │   │   ├── schemas.py    # Pydantic схемы ответов Ozon
│   │   │   └── mapper.py     # Агрегация транзакций по SKU и дате
│   │   └── yookassa/
│   │       └── client.py     # Создание платежей и проверка статуса/вебхука
│   ├── services/
│   │   ├── margin_engine.py  # ЯДРО: расчет юнит-экономики (чистый Python + Decimal)
│   │   ├── excel_service.py  # Генерация и парсинг .xlsx шаблона COGS
│   │   ├── sync_service.py   # Оркестрация выгрузки из Ozon -> расчет -> сохранение в БД
│   │   ├── alert_engine.py   # Проверка порогов маржи и антиспам-фильтр
│   │   ├── digest_service.py # Формирование текстов утреннего дайджеста и алертов
│   │   └── demo_service.py   # Генерация синтетического отчета и алертов для /demo
│   ├── bot/
│   │   ├── states.py         # FSM состояния (онбординг, добавление магазина, налог)
│   │   ├── handlers/         # start, onboarding, accounts, excel, billing, demo
│   │   ├── keyboards/        # Inline-клавиатуры
│   │   └── middlewares/      # DbSessionMiddleware, SubscriptionCheckMiddleware
│   └── api/
│       └── webhooks.py       # POST /webhooks/yookassa, GET /health
└── tests/
    ├── test_margin_engine.py
    └── test_excel_service.py
```

---

## 4. DATABASE SCHEMA
1. **`users`**:
   - `id`: `int` (PK)
   - `telegram_id`: `int` (`BigInteger`, Unique, Index)
   - `username`: `str | None`
   - `timezone`: `str` (default=`"Europe/Moscow"`) — для отправки утреннего дайджеста
   - `active_account_id`: `int | None` (FK -> `ozon_accounts.id`, `ondelete="SET NULL"`, `use_alter=True`) — текущий выбранный магазин в UI бота
   - `trial_until`: `datetime` (UTC) — при регистрации ставится `now() + 7 days`
   - `subscription_until`: `datetime | None` (UTC)
   - `created_at`: `datetime` (UTC)

2. **`ozon_accounts`**:
   - `id`: `int` (PK)
   - `user_id`: `int` (FK -> `users.id`, `ondelete="CASCADE"`)
   - `name`: `str` (например, «ИП Иванов» или «Основной магазин»)
   - `client_id`: `str`
   - `encrypted_api_key`: `str`
   - `tax_rate`: `Decimal` (`Numeric(5, 2)`, default=`Decimal("6.00")`)
   - `is_valid`: `bool` (default=`True`) — сбрасывается в `False`, если Ozon вернул `401/403`
   - `last_sync_at`: `datetime | None` (UTC)
   - `created_at`: `datetime` (UTC)

3. **`products`**:
   - `id`: `int` (PK)
   - `account_id`: `int` (FK -> `ozon_accounts.id`, `ondelete="CASCADE"`)
   - `ozon_product_id`: `int` (`BigInteger`)
   - `sku`: `int` (`BigInteger`, Index)
   - `offer_id`: `str` (артикул продавца)
   - `name`: `str`
   - `current_price`: `Decimal` (`Numeric(12, 2)`)
   - `cost_price`: `Decimal | None` (`Numeric(12, 2)`, Nullable) — себестоимость (COGS)
   - `custom_tax_rate`: `Decimal | None` (`Numeric(5, 2)`, Nullable)
   - `min_margin_threshold`: `Decimal` (`Numeric(5, 2)`, default=`Decimal("10.00")`)
   - *Unique constraint:* `(account_id, sku)`

4. **`daily_sku_metrics`**:
   - `id`: `int` (PK)
   - `account_id`: `int` (FK -> `ozon_accounts.id`, `ondelete="CASCADE"`)
   - `product_id`: `int` (FK -> `products.id`, `ondelete="CASCADE"`)
   - `date`: `date` (Index)
   - `units_sold`: `int` (default=0)
   - `units_returned`: `int` (default=0)
   - `gross_revenue`: `Decimal` (`Numeric(12, 2)`)
   - `ozon_commission`: `Decimal` (`Numeric(12, 2)`)
   - `logistics_cost`: `Decimal` (`Numeric(12, 2)`)
   - `acquiring_and_other`: `Decimal` (`Numeric(12, 2)`)
   - `ad_spend`: `Decimal` (`Numeric(12, 2)`)
   - `total_cogs`: `Decimal` (`Numeric(12, 2)`)
   - `tax_amount`: `Decimal` (`Numeric(12, 2)`)
   - `net_profit`: `Decimal` (`Numeric(12, 2)`)
   - `margin_percent`: `Decimal` (`Numeric(6, 2)`)
   - `missing_cogs`: `bool` (default=`False`)
   - *Unique constraint:* `(account_id, product_id, date)`

5. **`sent_alerts`**:
   - `id`: `int` (PK)
   - `account_id`: `int` (FK -> `ozon_accounts.id`, `ondelete="CASCADE"`)
   - `product_id`: `int` (FK -> `products.id`, `ondelete="CASCADE"`)
   - `alert_type`: `str` (`"NEGATIVE_MARGIN"` | `"MARGIN_DROP"`)
   - `sent_at`: `datetime` (UTC, Index)

6. **`payments`**:
   - `id`: `int` (PK)
   - `user_id`: `int` (FK -> `users.id`)
   - `yookassa_payment_id`: `str` (Unique, Index)
   - `amount`: `Decimal` (`Numeric(10, 2)`)
   - `plan_days`: `int` (30 или 365)
   - `status`: `str` (`"pending"` | `"succeeded"` | `"canceled"`)
   - `created_at`: `datetime` (UTC)

---

## 5. BUSINESS LOGIC & MATH (`margin_engine.py`)

### 5.1. Формулы расчета на уровне SKU за день
* **Чистая выручка до удержаний (`Gross Revenue`):** Сумма продаж за вычетом суммы возвратов товара.
* **Удержания Ozon (`Total Ozon Fees`):** `Комиссия + Логистика (включая обратную при возвратах) + Эквайринг + Прочие удержания + Реклама`. *(Примечание: в API Ozon удержания часто приходят с отрицательным знаком — приводить к модулю или строго соблюдать единый знак в расчетах).*
* **Налог (`Tax`):** Считается от базы начисления Ozon (`Gross Revenue * (tax_rate / 100)`).
* **Себестоимость (`Total COGS`):** `cost_price * (units_sold - units_returned)`. Если `cost_price IS NULL`, товар помечается флагом `missing_cogs = True`, а в отчете выводится предупреждение, что прибыль рассчитана без учета закупки.
* **Чистая прибыль (`Net Profit`):**
  `Net Profit = Gross Revenue - Total Ozon Fees - Tax - Total COGS`
* **Маржинальность (`Margin %`):**
  `Margin % = (Net Profit / Gross Revenue) * 100`, если `Gross Revenue > 0`, иначе `0`.

### 5.2. Скользящее окно пересчета (Rolling Window)
Маркетплейс Ozon доначисляет логистику и проводит возвраты с задержкой 1–4 дня. При каждом ночном запуске воркер обязан перезаписывать метрики не только за `yesterday`, но за **последние 5 дней (`today - 5 days` .. `today - 1 day`)**.

---

## 6. DETAILED FUNCTIONAL SPECIFICATIONS

### 6.1. Онбординг (`/start`)
1. При первом `/start` создается запись в `users` с `trial_until = now() + 7 days`.
2. Бот отправляет приветствие с кратким описанием пользы и двумя Inline-кнопками:
   - `🚀 Подключить магазин Ozon`
   - `👀 Посмотреть демо (без ключа)`
3. **Сценарий подключения (FSM `OnboardingState`):**
   - **Шаг 1 (Название):** Бот просит ввести название магазина (например, «Мой Ozon») или нажать кнопку «Пропустить» (ставится «Магазин #1»).
   - **Шаг 2 (`Client-ID`):** Инструкция, где взять `Client-ID` в ЛК Ozon (Настройки -> API-ключи), ожидание ввода.
   - **Шаг 3 (`Api-Key`):** Напоминание создать ключ с ролью «Финансы и аналитика» (только чтение). После ввода бот **сразу удаляет сообщение пользователя с ключом из чата** для безопасности.
   - **Шаг 4 (Валидация и первичная загрузка):** Бот делает тестовый запрос к Ozon API. Если ошибка `401/403` — просит проверить права ключа и ввести заново. Если ОК — сохраняет зашифрованный ключ, запускает первичную выгрузку товаров и данных за последние 5 дней.
   - **Шаг 5 (Налог и себестоимость):** Бот предлагает выбрать ставку налога кнопками (`УСН 6%`, `УСН 1% (льготный)`, `УСН 15%`, `Ввести свой %`) и сразу отправляет сгенерированный `.xlsx` файл для заполнения себестоимости (с кнопкой «Заполню позже»).

### 6.2. Excel-шаблон себестоимости (`excel_service.py`)
* **Генерация (`.xlsx`):**
  - Лист называется `COGS`. Первая строка — заголовки (выделены жирным).
  - Колонки:
    1. `SKU` (int, идентификатор Ozon — ключ для сопоставления при импорте)
    2. `Артикул продавца` (`offer_id`, str)
    3. `Название товара` (`name`, str)
    4. `Текущая цена, ₽` (`current_price`, Decimal, только для справки)
    5. `Себестоимость, ₽` (`cost_price`, Decimal — **редактируемая колонка**)
    6. `Порог маржи, %` (`min_margin_threshold`, Decimal, по умолчанию `10.0`)
* **Парсинг и валидация при загрузке пользователем:**
  - Пользователь просто отправляет отредактированный `.xlsx` файл в чат бота (в любой момент без специальных команд).
  - **Правила валидации:**
    - Если ячейка `Себестоимость, ₽` пустая — **не затирать** существующее значение в БД (поддержка частичного обновления).
    - Допускаются числа с точкой или запятой (`"450,50"` -> `Decimal("450.50")`). Отрицательные числа отклоняются с указанием номера строки.
    - Неизвестные `SKU` (не принадлежащие активному аккаунту) игнорируются со счетчиком в итоговом отчете.
  - **Ответ бота:** *«✅ Обновлено товаров: 42. Пропущено пустых строк: 15. Ошибок формата: 0. Пересчитываю прибыль за последние 5 дней...»* (и запускает пересчет метрик).

### 6.3. Мультимагазинность (`ozon_accounts`)
* Один пользователь (`user_id`) может подключить до **5 аккаунтов Ozon** в рамках одной подписки.
* В главном меню есть кнопка `🏪 Магазины`, позволяющая:
  - Переключить активный магазин (`users.active_account_id`) — команды «Отчет за вчера», «Скачать Excel», «Налог» работают для выбранного `active_account_id`.
  - Добавить новый магазин (тот же FSM онбординга).
  - Удалить магазин.
* **Фоновая синхронизация и алерты:** Работают **по всем валидным магазинам (`is_valid=True`)** всех пользователей с активным триалом/подпиской. В каждом утреннем дайджесте и алерте в первой строке обязательно указывается название магазина (например, `🏪 Магазин: ИП Иванов`).

### 6.4. Утренний дайджест (`digest_service.py`)
* **Время отправки:** Ежедневно в **09:00 по локальному времени пользователя** (`users.timezone`, по умолчанию `Europe/Moscow`). Ночной сбор данных из Ozon выполняется в **05:00 МСК** (пересчитывается скользящее окно `today - 5 days` .. `today - 1 day`).
* **Формат сообщения (отправляется отдельно по каждому подключенному магазину, если были продажи/операции за вчера):**
```text
📊 Сводка за вчера (07.12.2026)
🏪 Магазин: ИП Иванов

💰 Выручка: 148 500 ₽ (64 шт.)
📦 Удержания Ozon: -61 200 ₽ (41.2%)
  • Комиссия: -26 730 ₽
  • Логистика и последняя миля: -21 400 ₽
  • Реклама и продвижение: -9 500 ₽
  • Эквайринг и прочее: -3 570 ₽
🏭 Себестоимость (COGS): -44 800 ₽
🧾 Налог (6%): -8 910 ₽
────────────────────
✅ Чистая прибыль: +33 590 ₽ (Маржа: 22.6%)

🏆 Топ-3 по прибыли:
1. Термос стальной 1л — +12 400 ₽ (28%)
2. Набор контейнеров — +8 150 ₽ (24%)
3. Кружка дорожная — +5 200 ₽ (19%)

⚠️ Внимание: у 4 проданных товаров не указана себестоимость (прибыль по ним завышена). Пришлите файл /excel.
```

### 6.5. Тревожные алерты (`alert_engine.py`)
Отправляются сразу после завершения ночной синхронизации (в 09:00 вместе с дайджестом или отдельным сообщением, чтобы не будить ночью):
1. **`NEGATIVE_MARGIN` (Убыток):** `net_profit < 0` при `units_sold > 0` и `missing_cogs == False`.
2. **`MARGIN_DROP` (Падение рентабельности):** `margin_percent < product.min_margin_threshold` И падение составляет более `10.0` п.п. относительно средней маржи этого SKU за предыдущие 7 дней.

* **Антиспам:** Запись в `sent_alerts` блокирует повторную отправку того же `alert_type` по тому же `product_id` на **72 часа**.
* **Формат алерта:**
```text
🚨 УБЫТОЧНАЯ ПРОДАЖА
🏪 Магазин: ИП Иванов
📦 Товар: Чехол силиконовый (Арт: CH-012)

Продано за вчера: 8 шт. на сумму 4 800 ₽
Чистый убыток: -640 ₽ (-80 ₽/шт., маржа -13.3%)
Вероятная причина: обратная логистика (возвраты: 3 шт.) и рост расходов на рекламу.
```

### 6.6. Демо-режим (`/demo`)
* **Что показывает:** Использует полностью синтетический (вшитый в `demo_service.py`) датасет виртуального магазина «Demo Store» (5 товаров: 3 высокомаржинальных, 1 с просадкой маржи из-за рекламы, 1 ушедший в минус из-за возвратов).
* **Сценарий работы:**
  1. При нажатии `/demo` бот мгновенно присылает реалистичный **Утренний дайджест** + **1 пример тревожного алерта** с пометкой `[ДЕМО-РЕЖИМ]`.
  2. Под сообщением прикрепляются кнопки: `📥 Скачать пример Excel-файла` (отдает валидный демо-`.xlsx`, чтобы пользователь увидел, как устроена таблица) и `🚀 Подключить свой Ozon`.
* **Лимиты и сроки:** Демо-режим **бесплатный, бессрочный и не требует ввода API-ключей или регистрации магазина**. Никак не расходует 7-дневный триал.

### 6.7. Биллинг и подписка (ЮKassa)
* **Тарифы:**
  - **Триал:** 7 дней бесплатно при регистрации (полный функционал, до 5 магазинов).
  - **Базовый (1 месяц):** `1 490 ₽` (`30 дней`).
  - **Годовой (12 месяцев):** `11 900 ₽` (`365 дней`, экономия 33%).
* **Процесс оплаты:**
  1. Пользователь нажимает `/subscription` (или кнопку «Продлить подписку»).
  2. Выбирает тариф -> `yookassa/client.py` создает платеж через API ЮKassa (`capture=True`, передается чек 54-ФЗ / самозанятого и `metadata={"user_id": ..., "plan_days": ...}`), сохраняет запись в таблицу `payments` со статусом `pending` и выдает пользователю ссылку `confirmation_url`.
  3. ЮKassa присылает POST-запрос на `/webhooks/yookassa`.
  4. Эндпоинт проверяет IP/статус платежа через API ЮKassa (защита от поддельных вебхуков), идемпотентно обновляет `payments.status = "succeeded"` и продлевает `users.subscription_until`:
     - Если текущая подписка/триал еще активны (`> now()`), дни прибавляются к текущей дате окончания.
     - Если уже истекли (`<= now()`), дни прибавляются к `now()`.
  5. Бот отправляет пользователю уведомление: *«✅ Оплата получена! Подписка активна до ДД.ММ.ГГГГ»*.
* **Что происходит при истечении триала/подписки:**
  - Фоновая синхронизация данных и отправка утренних дайджестов/алертов **приостанавливаются** (экономия ресурсов API и сервера).
  - За 24 часа до окончания и в момент истечения бот присылает одно уведомление с кнопкой продления.
  - В меню бота остаются доступны разделы `/demo`, `/subscription`, просмотр последнего сохраненного отчета и удаление аккаунтов.

---

## 7. ROADMAP (PHASED EXECUTION)
Выполнять строго последовательно. После каждой фазы запускать `ruff check .`, `mypy --strict` и `pytest`:

* **Phase 1 (Foundation):** `pyproject.toml`, `docker-compose.yml` (App + Postgres 16), `config.py`, модели SQLAlchemy + первая миграция Alembic, `core/security.py` (Fernet), базовый бот (`/start`, `/demo` с `demo_service.py`).
* **Phase 2 (Onboarding & Multi-account & Excel):** FSM подключения магазина, удаление сообщения с ключом, валидация ключа в Ozon, переключение магазинов, `excel_service.py` (генерация и парсинг COGS) + unit-тесты Excel.
* **Phase 3 (Ozon Finance & Margin Engine):** `integrations/ozon/client.py` и `mapper.py` (агрегация финансовых операций по SKU за дату), чистый `margin_engine.py` на `Decimal` + полное покрытие `test_margin_engine.py`.
* **Phase 4 (Scheduler, Digest & Alerts):** `sync_service.py` (скользящее окно 5 дней, `UPSERT`), `APScheduler` (сбор в 05:00 МСК, рассылка в 09:00 по timezone пользователя), `digest_service.py`, `alert_engine.py` с антиспамом 72ч.
* **Phase 5 (Billing YooKassa):** `integrations/yookassa/client.py`, `api/webhooks.py` с верификацией платежа, `/subscription`, мидлварь и уведомления об истечении триала.
