# 10. Спецификация API

**Статус:** утверждено v1.61 (окно расчёта базиса)
**Система:** NewsTrader Assistant

## MCP-диагностика

### Аналитический вопрос

Для `invest_get_forecast` сервер помещает в `calculations` расчёт потенциала по консенсусу (`consensus`) и отдельным прогнозам (`targets`, где `row` — номер записи в выборке с единицы). При наличии сопоставимых цен результат содержит десятичные строки `difference`, `potential_pct` и валюту `currency`. Если расчёт недоступен, соответствующая запись содержит причину в `unavailable`. `recommendation_counts` содержит подсчёт по типам рекомендаций среди отдельных прогнозов, переданных модели.

Для инструмента `portfolio` поле `calculations[].allocation` содержит доли отдельных позиций. При наличии сопоставимых итогов по классам сервер добавляет `allocation_by_asset_class`: записи с `asset_class`, стоимостью `value` в валюте портфеля и процентом `share_pct`. Оценка фьючерсов, если её передал брокер, доступна отдельно в `futures_value` с полями `value` и `currency`. Денежные значения и проценты передаются десятичными строками.

`POST /v1/brokers/t-invest/mcp/ask`: environment (`production`/`sandbox`), необязательный account_id, provider, model, check_token проверки LLM и question (1–4000 символов, не только пробелы). Требует входа, Origin при cookie-сессии и действующее подтверждение LLM именно для этой пары и владельца. Если account_id не передан, используется выбранный счёт подключения; без счёта доступны только рыночные вопросы. Чужой/закрытый счёт отклоняется до обращения к LLM. Счёт в аргументах модели не принимается: accountId подставляет сервер.

Перед каждым запуском обнаруживаются фактические инструменты и сравниваются с проверенным [манифестом](../app/brokers/mcp_manifest.json). Неизвестные и изменённые схемы недоступны. Ответ: status (`ok`, `partial`, `needs_clarification`), answer, environment, account_id, provider, model, generated_at, evidence (источник MCP, фактический инструмент, инструмент рынка, data_time либо null, fetched_at, при наличии ссылки/даты публикаций), calculations и warnings. Источники, вычисления и предупреждения формирует сервер; время получения не выдаётся за время исходных данных. Ответ имеет Cache-Control: no-store.

Лимиты: 6 раундов LLM, 12 инструментальных вызовов, 120 секунд на запуск, 24000 символов контекста данных. Выдача ограничивается 100 записями, новости/прогнозы — 20; при превышении контекста уменьшается до явно отмеченной выборки. История свечей — до 30 дневных записей за последние 30 календарных дней; расчёты исключают неполные и будущие дни, завершённость берётся из isComplete источника. При недостатке завершённых сессий медиана объёма не рассчитывается; дата последней использованной свечи явно указана. Период и лимиты свечей, глубина стакана (1–20), лимит новостей и виды рыночных значений проверяются/фиксируются сервером. В одном процессе не допускается параллельный запуск того же владельца/контура. Автоматических повторов и замены провайдера нет.

Ошибки: 401/403 — сессия/Origin; 404 — собственное подключение или счёт отсутствуют; 409 — истёкшая проверка LLM/смена подключения; 422 — параметры, недопущенные инструменты либо изменённые схемы; 429 — лимит; 502 — внешний отказ/неподдержанный формат; 504 — таймаут. Частичный результат при лимите/внешнем отказе возможен только после получения данных. Смена версии подключения отбрасывает ответ целиком. Истории диалога в БД нет. Точность аналитиков не ранжируется: проверенная история прогнозов и результатов отсутствует.

Для экспорта передать `include_schemas: true` в JSON `POST /v1/brokers/t-invest/mcp/check`. По умолчанию false; принимает только JSON boolean. При true ответ дополнительно содержит `catalog_format=newstrader-mcp-review-v1`, `schema_policy`, а каждый инструмент — `input_schema` и `omitted_keywords`. Это проекция структуры JSON Schema: сохраняются поддерживаемые ограничения, локальные `$ref` и определения; описания, примеры, defaults, внешние ссылки и неизвестные ключи исключаются с указанием их имён. Полный `schema_sha256` относится к исходной схеме, не к проекции, и не пересчитывается по экспортированному `input_schema`. Экспорт не подтверждает семантику и не допускает инструмент автоматически. Предел вложенности проекции — 30 уровней, размер каталога — 4 МиБ; превышение даёт 502, без молчаливого усечения. Те же проверки владельца, контура, Origin и версии подключения обязательны; токены, заголовки, MCP session id и ответы инструментов не входят в файл.

### Выбор и проверка LLM

`GET /v1/brokers/t-invest/mcp/models?provider=deepseek` (либо `chatgpt`) требует входа. Возвращает provider, configured, default_model, models и warning. Список объединяет модель из настроек и доступный каталог провайдера; при недоступности каталога остаётся только настроенная модель с предупреждением. Отсутствие ключа обозначается configured=false. Членство в каталоге не подтверждает tool-calling.

`POST /v1/brokers/t-invest/mcp/check-llm`, JSON `{"provider":"deepseek","model":"идентификатор-из-каталога"}`, требует входа и Origin при cookie-сессии. Проверяет модель по серверному списку, выполняет два тестовых LLM-вызова без брокерских данных: вызов единственной локальной функции без аргументов и точное воспроизведение её случайного результата. Нет автоматической замены модели/провайдера. Возвращает provider, model, tool_calling=true, expires_at (Unix seconds), check_token. Подтверждение подписано сервером, привязано к владельцу, паре и конфигурации LLM, действует 15 минут и аннулируется при перезапуске процесса. Для будущего аналитического запуска нужна повторная серверная проверка подтверждения; сейчас `/ask` ещё не реализован.

Оба успешных ответа имеют Cache-Control: no-store. Ключи не выдаются клиенту. Ошибки проверки: 422 — модель/провайдер не разрешены; 503 — ключ не настроен; 429 — лимит провайдера; 502 — модель/формат/цикл инструментов не поддержан либо внешний отказ; 504 — таймаут. Бюджет проверки — 10 секунд на каталог и до 65 секунд на цикл, предел ответа — 1 МиБ, до 512 выходных токенов на каждый тестовый LLM-вызов.

`POST /v1/brokers/t-invest/mcp/check`, JSON `{"environment":"sandbox"}` (либо `production`), требует аутентификацию и Origin при cookie-сессии. Использует только подключение вошедшего владельца. Выполняет initialize, уведомление initialized и пагинированный tools/list, без вызовов аналитических инструментов или LLM. Возвращает `available`, `environment`, `checked_at`, `tools` (name, schema_sha256, approved), `capabilities` (name, status, reason). Успешный ответ имеет `Cache-Control: no-store`; токены и идентификаторы MCP-сессии не возвращаются. Пока допуск инструментов отсутствует, возможности имеют статус unavailable с причиной «адаптеры не подключены»; available подтверждает только доступность MCP.

Ошибки: 401 — нет пользовательской сессии; 403 — Origin; 404 — нет собственного подключения; 409 — подключение изменилось либо MCP-сессия повторно истекла; 422 — неверный контур; 429 — лимит MCP; 502 — авторизация брокера, TLS, HTTP/JSON-RPC/формат; 504 — таймаут. Сырые внешние ошибки не отражаются. Следующие API аналитики пока только в [спецификации](./40-t-invest-mcp.md).

Программный интерфейс системы. Фактический машиночитаемый контракт — [openapi/openapi.json](../openapi/openapi.json): он генерируется из API-маршрутов FastAPI, версионируется вместе с кодом и проверяется автоматически. Этот документ описывает назначение и правила API; изменения реализации и OpenAPI должны соответствовать ему.

## 1. Общие принципы

- **Базовый URL:** `https://api.newstrader.example/v1`
- **Аутентификация:** API-ключ в заголовке `Authorization: Bearer <key>`.
- **Формат данных:** JSON (все даты — ISO 8601 UTC).
- **Ошибки:** стандартный формат `{ "error": { "code": "...", "message": "...", "details": {...} } }`.
- **Rate limiting:** ограничение частоты запросов; превышение → `429 Too Many Requests` с заголовками `X-RateLimit-*`.
- **Версионирование:** основная версия в URL (`/v1`); обратно совместимые изменения — без смены версии, ломающие — новая версия.

## 2. Коды ошибок

| HTTP | Код | Описание |
|---|---|---|
| 400 | `invalid_request` | Некорректный запрос/параметры |
| 401 | `unauthorized` | Нет или неверный ключ |
| 403 | `forbidden` | Доступ запрещён |
| 404 | `not_found` | Ресурс не найден |
| 409 | `conflict` | Конфликт состояния (дубликат и т.п.) |
| 422 | `insufficient_data` | Недостаточно данных для вердикта |
| 429 | `rate_limited` | Превышен лимит запросов |
| 500 | `internal_error` | Внутренняя ошибка |

## 3. Эндпоинты

### 3.1. Аналитика

#### `POST /securities/{ticker}/strategy`
Запрос стратегии по бумаге.

**Параметры запроса (JSON body):**
| Поле | Тип | Обязательно | Описание |
|---|---|---|---|
| horizon | enum | нет | Ограничение горизонта: short / medium / long |
| lookback_days | integer | нет | Глубина анализа новостей (по умолчанию 7) |
| include_sources | bool | нет | Возвращать ли источники (по умолчанию true) |

**Ответ `200`:**
```json
{
  "security": { "ticker": "AFLT", "name": "Аэрофлот", "market": "MOEX" },
  "strategy": {
    "verdict": "BUY",
    "horizon": "medium",
    "confidence": 0.62,
    "levels": { "entry": 1230.0, "take_profit": 1420.0, "stop_loss": 1140.0 },
    "generated_at": "2026-07-31T10:00:00Z",
    "model_version": "weights-v3.2"
  },
  "evidence": [
    {
      "kind": "news_fact",
      "quote": "Цена нефти выросла на 8% за неделю",
      "url": "https://example.com/oil-news",
      "weight": 0.4
    },
    {
      "kind": "graph_path",
      "path": [
        { "entity": "нефть", "direction": "+", "strength": "strong" },
        { "entity": "нефтегазовый сектор", "direction": "+", "strength": "strong" }
      ],
      "weight": 0.3
    },
    {
      "kind": "indicator",
      "type": "rsi",
      "value": 68.0,
      "weight": -0.1
    },
    {
      "kind": "research",
      "quote": "Цепочка влияния: нефть → нефтегазовый сектор",
      "url": "https://example.com/oil-gaz-research",
      "weight": 0.0
    }
  ],
  "research": [
    "https://example.com/oil-gaz-research"
  ],
  "counterarguments": [
    { "entity": "Авиакомпания", "text": "Авиакомпания: ослабляет (-0.15)", "weight": -0.15 },
    { "entity": "индикаторы", "text": "RSI=72 — зона перекупленности, сигнал ослаблен", "weight": 0.0 }
  ],
  "risks": [
    "отраслевой/корпоративный: Авиакомпания: ослабляет (-0.15)",
    "рыночный: RSI=72 — зона перекупленности, сигнал ослаблен"
  ],
  "disclaimer": "Материал носит информационный характер..."
}
```

**Ответ `422 insufficient_data`** — при нехватке данных для вердикта.

#### `GET /securities/{ticker}/news`
Лента новостей по бумаге.

**Query-параметры:** `from`, `to`, `min_impact`, `sentiment`, `source_id`, `limit` (≤100), `offset`.

**Ответ `200`:** массив статей с метаданными анализа (сущности, тональность, значимость, ссылки).

#### `GET /securities/{ticker}/indicators`
Текущие индикаторы по бумаге.

**Ответ `200`:**
```json
{
  "ticker": "AFLT",
  "as_of": "2026-07-31T10:00:00Z",
  "quotes": { "price": 1230.0, "volume": 1200000, "day_high": 1250.0, "day_low": 1220.0 },
  "indicators": [
    { "type": "rsi", "value": 68.0 },
    { "type": "ma_20", "value": 1185.0 },
    { "type": "ma_50", "value": 1140.0 },
    { "type": "support", "value": 1140.0 },
    { "type": "resistance", "value": 1260.0 }
  ]
}
```

### 3.2. Поиск и справочники

#### `GET /securities/search?q=...`
Поиск бумаг по тикеру или названию. Возвращает кандидатов для уточнения запроса (UC-01, шаг 3b).

#### `GET /securities`
Список поддерживаемых бумаг с фильтрами: `market`, `sector`, `type`, `page`.

#### `GET /macro/calendar`
Макроэкономический календарь. Query: `from`, `to`, `region`, `type`.

#### `GET /graph/entity/{entity_id}`
Карточка сущности графа: связи, сила, обоснование рёбер.

### 3.3. Авторизация и пользовательские данные

Аутентификация — токен сессии в заголовке `Authorization: Bearer <token>` (или cookie `nt_token` для веб-интерфейса). Токен выдаётся при регистрации/входе.

#### Аутентификация
- `POST /auth/register` — `{ "username": "...", "password": "..." }` → `{ "token", "username" }` (201).
- `POST /auth/login` — `{ "username": "...", "password": "..." }` → `{ "token", "username" }`.
- `POST /auth/logout` — завершает сессию (токен из заголовка/cookie).
- `GET /auth/me` — `{ "id", "username", "role" }` (требует авторизации).

#### Watchlist
- `GET /watchlist` — список с последним вердиктом по каждой бумаге.
- `POST /watchlist` — добавить `{ "ticker": "AFLT" }` (201; 409 если уже есть).
- `DELETE /watchlist/{ticker}` — удалить.

#### Портфель
- `GET /portfolio` — позиции с переоценкой по текущим ценам MOEX: `quantity`, `avg_price`, `current_price`, `market_value`, `cost_basis`, `pnl`, `pnl_percent`, `verdict`.
- `POST /portfolio` — добавить `{ "ticker": "AFLT", "quantity": 100, "avg_price": 1100.0 }` (201; 409 если уже есть).
- `PATCH /portfolio/{ticker}` — изменить `{ "quantity"?: ..., "avg_price"?: ... }`.
- `DELETE /portfolio/{ticker}` — закрыть позицию.

Для GET и PATCH портфеля приложение запрашивает один снимок TQBR на запрос API, если есть позиции. Срок ожидания котировок ограничен пятью секундами. При сетевой ошибке, недоступности биржи или отсутствии цены для бумаги поля `current_price`, `market_value`, `pnl` и `pnl_percent` для позиций без цены равны `null`. Себестоимость сохраняется. Успешный PATCH возвращает обновлённую позицию и при недоступной котировке.

#### История стратегий
- `GET /strategies/history?limit=N` — последние сохранённые стратегии (тикер, вердикт, горизонт, уверенность, дата, версия модели, `my_rating` — оценка текущего пользователя).

#### Обратная связь
- `POST /strategies/{strategy_id}/feedback` — `{ "rating": "worked", "comment": "..." }` — оценка «сработало / частично / нейтрально / не сработало» (rating: worked / partial / neutral / failed; повторный вызов обновляет оценку; 400 — недопустимый rating, 404 — стратегия не найдена).
- `GET /strategies/feedback/stats` — статистика оценок пользователя `{ "worked", "partial", "failed", "total", "worked_percent" }`.
- `GET /strategies/{strategy_id}` — детали стратегии с обоснованием (планируется).

### 3.4. Алерты

Алерты формируются из новостей высокой значимости по бумагам из watchlist (см. FR-07). Генерация выполняется в `daily_pipeline` и скриптом `scripts/process_alerts.py`.

- `GET /alerts?unread_only=true` — список алертов пользователя (тикер, заголовок, ссылка, значимость, пометка «требует проверки», прочитан ли).
- `PATCH /alerts/{alert_id}/read` — отметить прочитанным.
- `POST /alerts/read-all` — отметить все прочитанными.
- `GET /alerts/settings` — настройки `{ "min_impact": 0.7, "channels": ["app"] }`.
- `PUT /alerts/settings` — изменить `{ "min_impact"?, "channels"? }` (каналы: app / telegram).
- `POST /alerts/telegram/link` — привязать Telegram-чат по коду из бота `{ "code": "..." }` → `{ "status": "ok", "chat_id" }` (400, если код недействителен или истёк).
- `DELETE /alerts/telegram/link` — отвязать Telegram-чат.

Доставка в интерфейсе — мгновенная (список на странице); при выборе канала `telegram` новые алерты отправляются в привязанный Telegram-чат (команда бота `/link`, см. [15-telegram-bot.md](./15-telegram-bot.md)).

### 3.5. Макрокалендарь

Макроэкономический календарь: заседания ЦБ, CPI/PMI/ВВП, сезоны отчётностей. Наполнение — `scripts/seed_macro.py`.

- `GET /macro/calendar?from=&to=&region=` — список событий с тикерами затронутых бумаг (для рыночных событий `market_wide: true`).
- `GET /macro/securities/{ticker}` — события, затрагивающие конкретную бумагу (рыночные + прямые привязки).

### 3.6. Виртуальный портфель (paper trading)

Имитация торговли по вердиктам на виртуальный капитал (см. UC-07, FR-08-03…08-06). Счёт создаётся автоматически при первом обращении.

- `GET /paper` — счёт и портфель: капитал, открытые позиции с переоценкой и P&L, метрики (доходность, % прибыльных сделок, средний результат, максимальная просадка), сравнение с бенчмарком (IMOEX или «купил всё и держишь»).
- `GET /paper/trades?limit=N` — история виртуальных сделок с привязкой к вердиктам (тикер, сторона, цена, дата, вердикт).
- `DELETE /paper/{ticker}` — вручную закрыть позицию по бумаге.
- `POST /paper/reset` — сбросить портфель: закрыть все позиции, вернуть стартовый капитал.

Позиции открываются/закрываются автоматически в ежедневном конвейере по вердиктам (BUY → покупка, SELL → закрытие) с равными весами и входом по цене закрытия дня сигнала.

### 3.7. Администрирование

- `GET /admin/sources` — список источников и скоринг.
- `POST /admin/sources` — добавить источник.
- `PUT /admin/sources/{source_id}` — изменить (вкл/выкл, скоринг).
- `GET /admin/statistics/ingestion` — статистика сбора.
- `GET /admin/statistics/quality` — метрики качества вердиктов.

#### Кандидаты связей knowledge graph (администратор)

Кандидаты создаются из проанализированных новостей и не влияют на стратегии до принятия. Все маршруты требуют роль `admin`.

- `GET /v1/admin/graph/candidates` — очередь (`status`, `entity`, `direction`, `min_confidence`, `page`, `per_page`); ответ содержит кандидатов и их evidence.
- `GET /v1/admin/graph/candidates/{id}` — кандидат и статьи-доказательства.
- `POST /v1/admin/graph/candidates/{id}/approve` — принять; допускает корректировку `direction`, `strength`, `kind`, `confidence`, `rationale`, `source_ref`, `comment`; создаёт `Influence`.
- `POST /v1/admin/graph/candidates/{id}/reject` — отклонить с необязательным `{comment}`.
- `POST /v1/admin/graph/candidates/{id}/need-evidence` — отметить как ожидающий дополнительных независимых доказательств.

`409` возвращается, если кандидат уже обработан или утверждённое ребро этой пары уже существует.
При повторных evidence агрегированная `strength` определяется большинством предложений; равенство разрешается в пользу более осторожного значения.

### 3.8. Индикаторы (биржа)

- `GET /v1/indicators` — список доступных индикаторов (имя, описание, параметры по умолчанию, сложность).
- `GET /v1/indicators/futures[?q=...]` — все фьючерсы срочного рынка MOEX (поля: `secid`, `shortname`, `secname`, `assetcode`, `lastdeldate`, `prevopenposition`, `lotvolume`, `initialmargin`, `minstep`, `stepprice`, `prevsettleprice`, **`sector`** — отрасль: сектор базового актива из справочника для фьючерсов на акции, иначе категория (Индексы/Валюты/Товары/Проценты/Крипто/Прочее)); `q` — фильтр по коду/названию/базовому активу. Ответ кэшируется на 1 час (источник — ISS `engines/futures/markets/forts/securities.json`).
- `GET /v1/indicators/{name}?ticker=...` — расчёт индикатора. Параметры: `ticker` (обязательный; для OI — код фьючерса SECID, например W4V6), `from`/`to` (диапазон дат), `limit` (ограничение числа свечей), параметры индикатора (для OI: `oi_change_threshold_pct`, `price_change_threshold_pct`; для Volume Profile: `period` — число дней (по умолчанию 60), `bins` — число ценовых баров, `value_area_pct` — % объёма Value Area, `hvn_factor`/`lvn_factor` — пороги узлов высокого/низкого объёма; для EMA: `fast`/`slow` (по умолчанию 12/26); для MACD: `fast`/`slow`/`signal` (по умолчанию 12/26/9); для базиса `window` — 1–500 (по умолчанию 5), для поддержки и сопротивления `window` — окно поиска экстремумов 10–500 (по умолчанию 20), `fractal_k` (по умолчанию 2), `min_touches` (по умолчанию 2), `cluster_tolerance_atr` (по умолчанию 0.25); для Боллинджера: `period` (по умолчанию 20), `k` — множитель σ (по умолчанию 2); для ATR: `period` (по умолчанию 14); для ADX: `period` (по умолчанию 14)). Для OI дополнительно `client_groups=1` — в `meta.client_groups` возвращаются ряды открытых позиций **по группам клиентов** (физ/юр): по датам `physical`/`juridical` (long/short/net/participants), `summary`, `physical_share_pct` (доля физиков %), `net_spread` (спред нетто «юр − физ») — см. [19-market-indicators.md](./19-market-indicators.md) §8.14.

Для `client_groups=1` объекты `physical`/`juridical` дополнительно содержат `participants_long` и `participants_short` (`integer | null`). NULL означает, что источник не подтвердил число лиц; достоверный ноль передаётся числом 0. Прежнее поле `participants` сохранено. Если группа за дату отсутствует, её значение равно `null`; `net_spread` равен `null`, когда отсутствует хотя бы одна группа, а `physical_share_pct` — когда отсутствуют физлица или общий объём равен нулю.

Пример — OI для фьючерса W4V6:

```json
GET /v1/indicators/oi?ticker=W4V6&from=2026-07-20&to=2026-08-05
{
  "indicator": "oi",
  "params": {"oi_change_threshold_pct": 1.0, "price_change_threshold_pct": 0.0},
  "values": [
    {"date": "2026-07-21", "kind": "oi", "value": 3270.0},
    {"date": "2026-07-21", "kind": "oi_change_pct", "value": 1.0511}
  ],
  "signals": [
    {"date": "2026-07-21", "kind": "strong_bull", "severity": "strong", "note": "Цена растёт, OI растёт — набор длинных позиций"}
  ],
  "meta": {"candles": 12, "from": "2026-07-20", "to": "2026-08-05", "note": "OI доступен только для фьючерсов (срочный рынок MOEX)"}
}
```

Коды ошибок: `404` — неизвестный индикатор; `400` — бумага не найдена или нет данных OI (требуется предварительно выполнить `scripts/update_oi.py --ticker <SECID>`); `422` — невалидные параметры.

Сигналы OI (поле `kind`): `strong_bull` / `strong_bear` (цена и OI движутся в одну сторону — сильные), `bearish_setup` / `bullish_setup` (цена без изменений, OI растёт/падает — подготовка к движению), `long_liquidation` / `short_covering` (цена и OI движутся в разные стороны — закрытие позиций). Трактовки (`note`) содержат стрелки направления: ↑ — рост, ↓ — падение, → — без изменений.

Индикатор **Volume Profile** (`GET /v1/indicators/volume_profile?ticker=AFLT&period=60`): `meta` содержит `nodes` — список узлов профиля (`price`, `volume`, `is_poc`, `in_value_area`, `is_hvn`, `is_lvn`), а также `poc`, `vah`, `val`, `from`/`to`, `candles`; `signals` — `poc`, `value_area`, `hvn`, `lvn` (см. [19-market-indicators.md](./19-market-indicators.md) §8.13).
Индикатор **Поддержка/сопротивление** (`GET /v1/indicators/support_resistance?ticker=AFLT`): `meta` содержит `levels` — список уровней (`price`, `kind`: `support`/`resistance`, `strength`: `medium`/`strong`, `touches` — число касаний), `pivot` (P/R1/R2/S1/S2), `atr`, `last_close`, `from`/`to`, `candles`; `signals` — `breakout_up`/`breakout_down` (пробой уровня) и `bounce_up`/`bounce_down` (отскок от уровня) (см. [19-market-indicators.md](./19-market-indicators.md) §8.11).
Индикатор **Полосы Боллинджера** (`GET /v1/indicators/bollinger?ticker=AFLT&period=20&k=2`): `values` — `middle`/`upper`/`lower`/`percent_b` по датам; `meta` содержит `latest_middle`/`latest_upper`/`latest_lower`, `last_close`, `percent_b`, `zone` (`upper`/`middle`/`lower`), `from`/`to`, `candles`; `signals` — `touch_upper`/`touch_lower`, `revert_in`, `squeeze` (см. [19-market-indicators.md](./19-market-indicators.md) §8.3).
Индикатор **ATR** (`GET /v1/indicators/atr?ticker=AFLT&period=14`): `values` — `atr` по датам (со сглаживанием Уайлдера); `meta` содержит `latest_atr`, `atr_pct` (ATR в % от цены), `last_close`, `from`/`to`, `candles`; сигналов не даёт (см. [19-market-indicators.md](./19-market-indicators.md) §8.8).
Индикатор **ADX/DI** (`GET /v1/indicators/adx?ticker=AFLT&period=14`): `values` — `plus_di`/`minus_di`/`adx` по датам; `meta` содержит `latest_adx`, `latest_plus_di`/`latest_minus_di`, `trend` (`up`/`down`), `state` (`trend`/`range`), `from`/`to`, `candles`; `signals` — `trend` (ADX≥25), `range` (ADX<20), `bullish`/`bearish` (см. [19-market-indicators.md](./19-market-indicators.md) §8.10).

### 3.9. Источники новостей (RSS, сайты компаний)

Управление персональным списком источников новостей пользователя — RSS-лент (`kind: "rss"`) и сайтов компаний (`kind: "website"`, URL страницы-списка новостей в `config.url`) — см. [20-news-sources-manager.md](./20-news-sources-manager.md) и [archive/22-company-sites-source.md](./archive/22-company-sites-source.md). Все эндпоинты требуют авторизации (Bearer или cookie `nt_token`).

- `GET /v1/sources[?kind=rss|website][&category=...]` — список источников пользователя (из `user_sources`): `id`, `name`, `kind`, `url`, `category`, `reputation`, `is_active`, `last_status` (`ok`/`error`), `last_error`, `last_checked_at`, `use_llm`, `use_browser`.
- `POST /v1/sources` — добавить источник в список пользователя (`{name, url, kind: "rss"|"website", category, reputation}`); запись создаётся в каталоге `sources` при необходимости, выполняется проверка работоспособности (для `rss` — `check_feed`, для `website` — `check_website`: HTTP 200 + непустое тело, при `use_llm` — извлечение записей LLM). Ошибки: `400` — невалидный URL/категория/SSRF, `401`.
- `PUT /v1/sources/{id}` — обновить метаданные источника (`{name?, url?, category?, reputation?, is_active?, use_llm?, use_browser?}`).
- `DELETE /v1/sources/{id}` — убрать источник из списка пользователя (из каталога не удаляется).
- `POST /v1/sources/check` — проверить источники (`{ids: [...]}`, пусто = все источники пользователя любого kind): обновляет `last_status`/`last_error`/`last_checked_at`, возвращает обновлённые записи.
- `POST /v1/sources/search` — LLM-поиск новых лент **только для `kind: "rss"`** (`{query, kind: "rss"}`; `kind: "website"` → `400`): DeepSeek генерирует до 8 кандидатов (название, URL, категория), каждый проверяется HTTP-запросом; возвращает `[{name, url, category, ok, error}]` (не добавляет в список).
- `POST /v1/sources/restore-defaults` — вернуть стандартные **ленты** (`DEFAULT_FEEDS`) в список пользователя; ответ `{added: N}`. Стандартные сайты (`DEFAULT_SITES`, пока пусто) восстанавливаются отдельно — веб-роут `POST /news/site/restore`.

### 3.10. Теханализ в LLM (ChatGPT)

Все эндпоинты требуют аутентификации (Bearer-токен или cookie `nt_token`).

- `POST /v1/tech-analysis/start?ticker=...` — запуск теханализа: актуализация данных → формирование запроса → отправка в ChatGPT. Создаёт запись `running`; `409` если активный анализ по тикеру уже идёт; `400/404` при недоступности (нет `CHATGPT_API_KEY`, бумага не найдена).
- `GET /v1/tech-analysis?ticker=...&page=1` — список анализов по тикеру (карточки, ≤4 на страницу): `{items, total, page, per_page, pages}`.
- `GET /v1/tech-analysis/{id}/status` — статус/этап: `{id, ticker, status, stage, request_ready, response, error}`.
- `POST /v1/tech-analysis/{id}/retry` — повтор отправки с тем же `request_md` (для `failed`-записи).
- `GET /v1/tech-analysis/{id}/request.md` — скачать сформированный запрос в Markdown (`text/markdown`, `Content-Disposition: attachment`).
- `GET /v1/tech-analysis/{id}/response.md` — скачать ответ LLM в Markdown.

Веб-страницы:
- `GET /securities/{ticker}` — на карточке акций/фьючерсов кнопка «Теханализ в LLM» + панель этапов + блок карточек результатов (≤4/стр. + пагинация `?ta_page=N`).
- `GET /tech_analysis/{id}` — полный ответ (карточки сценариев A/B/C в шапке, свечная схема условий главы 10 при наличии структурированного плана, оглавление, рендер Markdown, кнопки «Скачать запрос/ответ (MD)», «Повторить»). Формат API `/status` и скачиваемого `/response.md` не изменился; план остаётся внутренней частью `scenario_json` (см. [07-data-model.md](./07-data-model.md) §2.19).

### 3.11. Top-5: лучшая сделка из шаблона инструментов (Теханализ группы)

Все эндпоинты требуют аутентификации (Bearer-токен или cookie `nt_token`). Работают с «Шаблонами инструментов» `kind=stock` и `kind=futures` (первоначальный дизайн — [archive/25-top5-trades.md](./archive/25-top5-trades.md)).

- `GET /v1/top5?template_id=&limit=` — рейтинг Top-5 лучших сделок по инструментам шаблона: `{template, total, qualified, as_of, items:[{ticker, name, strategy, dir, entry, stop, targets, rr, probability, expected_r, score, price, as_of, liquidity_rub_day, has_confirmation_plan, scenarios:{a,b,c}, final_assessment:{key_level, main_risk, recommendation}, analysis_id}]}`. По умолчанию `limit=5`; `qualified` — число по фиксированным порогам R/R ≥ 1,5, риск ≤ 4%, уверенность ≥ 40%, без WAIT. `liquidity_rub_day` — средний дневной оборот (₽) за 10–20 валидных свечей последних 45 дней или `null`; `has_confirmation_plan` — валидный план входа для выбранного сценария, не факт исполнения. `price` — текущая цена; `as_of` — дата прогноза; `scenarios` — A/B/C; `final_assessment` — поля «Итоговой оценки». Настраиваемый фильтр веб-страницы работает в браузере над полным набором кандидатов и не меняет контракт этого запроса.
- `POST /v1/top5/run?template_id=&provider=&force=` — создаёт последовательные группы по `TOP5_BATCH_SIZE` акций и возвращает `{batch_id, batch_ids, template_id, status, force}`. Для 30 акций при стандартном размере 10 создаются три батча, каждый с десятью записями анализа. Свежие успешные результаты копируются в новый батч при `force=false`; `409` при уже активных группах, `404` при неверном шаблоне.
- `GET /v1/top5/{batch_id}/status` — прогресс группы: `{batch_id, status, total, done, success, running, failed, queued, stage, items:[{id,ticker,status,stage,verdict,error}]}`. Статусы групп: `queued/running/success/partial/failed`; `404` для неизвестной группы.
- `POST /v1/top5/{batch_id}/items/{analysis_id}/retry` — полный повтор ошибочного анализа в той же записи; `404`, если запись не принадлежит группе, `409`, если статус не `failed` или повтор нельзя запустить. Прогресс этой строки читается через `/status` без перезагрузки страницы.
- `GET /v1/top5/{batch_id}` — детали: анализы по инструментам шаблона (ticker, status, analysis_id, verdict).

Конфигурация `.env`: `TOP5_FRESH_HOURS` (актуальность анализа для переиспользования, по умолчанию 6), `TOP5_BATCH_SIZE` (размер последовательной группы, по умолчанию 10; заполнение — [13-operations.md](./13-operations.md)). Старый `TOP5_MAX_INSTRUMENTS` игнорируется.

Веб-страницы:
- `GET /top5` — выбор шаблона акций или фьючерсов, кнопка «Теханализ в LLM», таблица Top-5 с раскрытием сценариев A/B/C.
- `GET /admin/futures-templates` — «Шаблоны инструментов» (kind stock/futures; для акций — список из `/v1/indicators/stocks`).

### 3.12. Реальное время (live-котировки, SSE)

Актуальность рыночных данных (акции watchlist+mvp, фьючерсы выбранного шаблона) поддерживает демон `realtime_updater` (см. [13-operations.md](./13-operations.md)); веб-интерфейс транслирует live-котировки из БД по **SSE**. Настройки — в админ-панели, блок «Реальное время».

- `GET /v1/realtime/stream?tickers=AFLT,SBER` — **SSE-стрим** live-котировок. Требует аутентификации (Bearer/cookie `nt_token`). Периодически (каждые ~5 с) читает `RealTimeQuote` по переданным тикерам и шлёт события:

  ```
  event: quote
  data: {"ticker":"AFLT","last":123.0,"open":...,"high":...,"low":...,"volume":...,"ts":"ISO-UTC"}
  ```

  Если по тикеру нет записи — событие не шлётся. Комментарий `: keep-alive` для поддержания соединения; при отключении клиента стрим завершается. Эндпоинт агностичен к демону: читает `RealTimeQuote` из БД.

  Для **фьючерсов** с данными OI дополнительно шлётся `event: oi` (последний `open_position`, изменение к предыдущему дню, группы клиентов физ/юр), читающий `market_open_positions`:

  ```
  event: oi
  data: {"ticker":"W4V6","date":"2026-08-28","open_position":3270,"change_pct":1.05,"groups":{"physical":{"long":...,"short":...,"net":...},"juridical":{...}}}
  ```

- Админ-настройки (роут страницы, только роль `admin`):
  - `POST /admin/realtime/save` — сохранить настройки: `realtime_enabled` (on/off), `interval_quotes_sec`, `interval_candles_sec`, `interval_oi_sec` (положительные), `futures_template_id` (пусто/невалид → шаблон не выбран); 303-редирект на `/admin`.
  - `POST /admin/realtime/toggle` — включить или выключить realtime. При включении создаёт запуск `realtime_updater`; при выключении отключает конфигурацию и завершает живой процесс. Принимает безопасный локальный `return_to`.
  - `POST /admin/scripts/{run_id}/stop` — остановить конкретный живой запуск; возвращает 409, если процесс уже завершён или не принадлежит текущему приложению. Для realtime дополнительно выключает конфигурацию.
  - `GET /admin` — контекст страницы содержит `realtime` (+ `realtime_run` — статус последнего запуска демона из `script_runs`).

### 3.13. Системные уведомления «Внимание»

| Метод | Путь | Доступ | Назначение |
|---|---|---|---|
| `GET` | `/api/notices` | все | Список активных уведомлений и состояние значка; для авторизованного пользователя `can_dismiss=true` |
| `POST` | `/api/notices/{id}/dismiss` | авторизованный | Снять одно уведомление с активного списка; ответ `{ "dismissed": 1 }` |
| `POST` | `/api/notices/dismiss-all` | авторизованный | Снять все активные уведомления; ответ `{ "dismissed": N }` |

Снятие меняет `is_active` на `false`, не удаляя диагностическую запись. Если монитор обнаружит новую или сохраняющуюся проблему, он создаст актуальное уведомление повторно.

### 3.14. Избранное (звезда)

Личные «Избранные» бумаги пользователя (акции и фьючерсы); не равно watchlist — см. [14-web-interface.md](./14-web-interface.md), архивное ТЗ [archive/26-favorites.md](./archive/26-favorites.md). Все эндпоинты требуют аутентификации (Bearer или cookie `nt_token`).

- `GET /v1/favorites` — список избранных: `{items: [{ticker, name, security_type, sector, market, created_at}]}` (сортировка по дате добавления, новые сверху).
- `PUT /v1/favorites/{ticker}` — добавить в избранное (идемпотентно); ответ `{ticker, is_favorite: true}`. Ошибки: `401` — не авторизован, `404` — бумага не найдена, `400` — тип бумаги не поддерживается (только stock/futures).
- `DELETE /v1/favorites/{ticker}` — убрать из избранного; ответ `{ticker, is_favorite: false}` (те же ошибки).

## 4. Webhook для алертов (исходящие)

Администратор/пользователь может настроить URL, на который система отправляет уведомления:

```
POST {callback_url}
{
  "event": "alert",
  "ticker": "AFLT",
  "impact": 0.82,
  "headline": "…",
  "url": "…",
  "expected_effect": "+"
}
```

## 5. Политика кэширования

- Стратегии кэшируются: повторный запрос по той же бумаге без новых значимых новостей возвращает закэшированный ответ с меткой `cached: true`.
- Принудительный пересчёт — query-параметр `?force=true` (rate-limited).

## Т-Инвестиции: портфель только для чтения

Авторизованные маршруты `/v1/brokers/t-invest`: `GET /` — статус и счета без токена; `POST /connect` — проверить и сохранить токен (`token`, writeOnly) и контур (`environment`: production/sandbox, по умолчанию production). Для production требуется readonly, для sandbox принимается тестовый токен и допускается отсутствие счетов. Статус подключения содержит environment; каждый элемент accounts дополнительно содержит balance (денежные позиции amount/currency из последнего снимка, null до загрузки) и balance_fetched_at (время снимка либо null). Пустой balance означает отсутствие денежных позиций в загруженном снимке. Чтение статуса не запрашивает брокера; обновление выполняется для выбранного счёта.

`POST /select-account` (`account_id`, необязательный `environment`) — выбрать счёт и обновить снимок; `POST /refresh` — обновить выбранный счёт; `GET /portfolio` — последний снимок; `DELETE /` — отключить и удалить данные. При cookie-аутентификации изменяющие запросы требуют заголовок Origin того же сайта. Формат полей и ошибок — в версионируемом [OpenAPI-контракте](../openapi/openapi.json). В ответах нет токена.

Контуры независимы: POST connect создаёт или заменяет только указанный контур и возвращает его статус. GET статуса/portfolio, POST refresh и DELETE принимают необязательный query environment=production/sandbox, select-account — поле environment. Для совместимости при отсутствии параметра выбирается production, если он подключён, иначе sandbox. DELETE удаляет только выбранное подключение; никакие запросы sandbox не обслуживаются рабочим токеном. Новый query-параметр не требует изменений прежних клиентов. Оформление карточек относится к [веб-интерфейсу](./14-web-interface.md#отдельная-страница-настроек-брокеров).

## Исходы и подписки Top-5

Все маршруты требуют текущего пользователя; выборки ограничены `scenario_watches` этого пользователя, включая администратора. Неизвестный или чужой снимок возвращает 404. Операции с cookie-сессией дополнительно проверяют Origin; Bearer-запросы используют авторизацию API.

| Метод и путь | Назначение |
|---|---|
| `GET /v1/top5/outcomes` | История; фильтры ticker, state, model, since/until (datetime публикации), hide_finished; offset >= 0, limit 1–200 (по умолчанию 50). Ответ items, total, offset, limit. |
| `GET /v1/top5/outcomes/summary` | Агрегаты тех же фильтров, кроме пагинации и hide_finished: состояния, причины исключений, завершённые, entered, entry_rate, target_rate, result_count, mean_r, версия правил. |
| `GET /v1/top5/outcomes/items/{snapshot_id}` | Исходный JSON, машинный план и история событий с временем рынка и регистрации. Сегмент items предотвращает неоднозначность с маршрутом статуса батча. |
| `POST /v1/top5/outcomes/items/{snapshot_id}/subscription` | Включить/обновить подписку: JSON channels (web/telegram), kinds (zone, confirmed, open, target, stop, cancelled, expired_pending, expired_open). По умолчанию web и все поддерживаемые события. |
| `DELETE /v1/top5/outcomes/items/{snapshot_id}/subscription` | Выключить подписку. |

Элемент истории содержит id, analysis_id, ticker, scenario, model, published_at, expires_at, plan, eligible/reason, rules_version, state/label, entry_price, exit_price, result_r, detail, subscribed, subscription_channels, subscription_kinds и freshness. В freshness: возраст, срок, завершённость, время проверки, задержка наблюдений, полнота, market_session (open/closed/unknown), market_data_fresh, пояснение и последняя свеча. Для недоступной статистики возвращается null. POST/DELETE возвращают active, channels, kinds; неподдерживаемый сценарий или непривязанный Telegram — 409.

`GET /v1/top5` дополнен необязательным observation у кандидата: id снимка, состояние, подпись и freshness. Отсутствие наблюдения — null. Правила интерпретации и метрик — [09-strategy-engine.md](./09-strategy-engine.md#наблюдение-за-сценариями-top-5).

В `freshness` исходов Top-5 доступны `calendar_provider` (t_invest/moex либо null) и `calendar_environment` (production/sandbox либо null). Происхождение относится к последней успешной проверке; при неизвестном расписании оно может отсутствовать. Снимок расписания доступен через метаданные событий только пользователям с доступом к сценарию. Правила выбора источника — [09](./09-strategy-engine.md#наблюдение-за-сценариями-top-5).

## Внешний REST-контракт песочницы Т-Инвестиций

Сохранён самостоятельный [OpenAPI YAML песочницы](./openapi/t-invest-sandbox.openapi.yaml). Он описывает внешний API брокера и не является контрактом NewsTrader `/v1`. Состав методов, схемы и параметры принадлежат этому YAML; приложение реализует только часть методов чтения.

Основа — [официальный OpenAPI T-Invest API](https://github.com/RussianInvestments/investAPI/blob/3eaf23a25f598fe483c913184acdbd9132bc68d2/src/docs/swagger-ui/openapi.yaml), сверенный с [документацией песочницы](https://developer.tbank.ru/invest/intro/developer/sandbox/) и [сравнением контуров](https://developer.tbank.ru/invest/intro/developer/sandbox/url_difference). Это локальный профиль официального контракта, а не вручную восстановленные структуры ответов. Дата получения, commit, SHA-256 исходника и перечень преобразований находятся в `x-news-trader-source`; версия API сохранена из `info.version` источника.

В профиле задан только сервер sandbox и Bearer-авторизация без токенов и рабочих учётных данных. Включены SandboxService и общие REST-сервисы инструментов, котировок, счетов, операций, заявок, стоп-заявок и сигналов, присутствующие в исходном контракте. Это декларация контракта провайдера, а не подтверждение живым запросом каждого метода.

Исключены GetBrokerReport и GetDividendsForeignIssuer как недоступные в песочнице согласно сравнению контуров, а также методы StreamService: потоковые gRPC/WebSocket-интерфейсы не входят в этот REST-профиль. Для включённых операций сохранены исходные запросы, ответы, ошибки и схемы. Удалены только недостижимые схемы и неиспользуемые теги; добавлены описания групп. Локальные `$ref` делают файл самостоятельным: загрузка других YAML не требуется.

Импортируйте YAML в Swagger Editor, Postman или другой клиент OpenAPI. Для запросов нужен собственный Sandbox token; токен вводится в клиенте и не записывается в файл. Операции открытия/закрытия тестового счёта, пополнения и заявок описаны как возможности внешнего брокера, их сохранение в документации не добавляет эти действия в интерфейс NewsTrader.

Лицензия источника — [Apache License 2.0](./openapi/t-invest.LICENSE), атрибуция и описание адаптации — [NOTICE](./openapi/t-invest.NOTICE). Порядок проверки и обновления снимка — [13-operations.md](./13-operations.md#обновление-внешних-openapi-т-инвестиций).

## Внешний REST-контракт рабочего контура Т-Инвестиций

Отдельно сохранён [OpenAPI YAML рабочего контура](./openapi/t-invest-production.openapi.yaml). Используется только production-сервер брокера; SandboxService вынесен в [профиль песочницы](./openapi/t-invest-sandbox.openapi.yaml), потоковые сервисы не входят в область REST-профиля. Это ограничение состава локального профиля, а не утверждение, что SandboxService технически недоступен на production-хосте.

Включены общие REST-сервисы, в том числе торговые поручения, стоп-заявки, GetBrokerReport и GetDividendsForeignIssuer. Последние два метода исключены из sandbox-профиля, но сохранены здесь. YAML описывает внешний контракт; возможности приложения NewsTrader и требование readonly для рабочего подключения не меняются. Сборка файла не выполняет торговых запросов.

Источник, commit, дата получения, SHA-256 и точный перечень исключений записаны в `x-news-trader-source`. Все включённые операции и используемые схемы сохранены из официального контракта; Bearer-авторизация не содержит токенов. [Лицензия](./openapi/t-invest.LICENSE) и [NOTICE](./openapi/t-invest.NOTICE) общие для обоих профилей. Проверка и обновление — [13-operations.md](./13-operations.md#обновление-внешних-openapi-т-инвестиций).

## Управление счетами песочницы

Маршруты `/v1/brokers/t-invest/sandbox` требуют входа; доступно только собственное сохранённое подключение sandbox. Контракт полей — [OpenAPI приложения](../openapi/openapi.json), внешний контракт брокера остаётся отдельным YAML.

#### Контракт рыночных заявок Sandbox

`POST /orders` принимает `transport` со значением `rest` по умолчанию или `mcp`. Для MCP передаются `connection_version` и `last_price` из `GET /order-details`. Последний также возвращает доступный рублёвый остаток `available_rub`. При изменении версии подключения или отклонении цены более чем на 1% сервер требует новый предпросмотр. Ответ содержит `transport` и `can_check`. Неизвестный статус заявки MCP без биржевого ID хранится локально. Повтор запроса с тем же ключом не отправляет заявку снова.

`POST /v1/brokers/t-invest/mcp/ask` может вернуть черновик Sandbox в `order_draft` с полями `instrument_uid`, `ticker`, `name`, `side`, `lots`. Черновик заполняет форму, из которой пользователь отправляет заявку.

Все пути ниже относительно `/v1/brokers/t-invest/sandbox/accounts/{account_id}`. Требуется авторизованный пользователь. Счёт проверяется по актуальным счетам его Sandbox-подключения, включая статус открытия и доступ на торговлю. Ответы с данными счёта возвращаются с `Cache-Control: no-store`. Для отправки применяются существующие проверки источника запроса.

| Метод и путь | Контракт |
|---|---|
| `GET /instruments` | Каталог доступных к покупке рублёвых акций из Sandbox `Shares`: `instrument_uid`, `ticker`, `name`, `class_code`, `is_favorite`. Браузер загружает каталог для выбранного счёта и фильтрует его локально. |
| `GET /instruments/{instrument_uid}/order-details` | Актуальные размер лота, последняя цена в рублях или `null`, доступные акции и полные лоты или `null` при ошибке чтения позиции. |
| `POST /orders` | Тело: `operation_key` (UUID), `instrument_uid`, `side` (`buy` / `sell`), `lots` (положительное целое число). |
| `GET /orders/{operation_key}` | Статус ранее отправленной заявки на этом счёте; для незавершённой заявки запрашивает брокера без выставления новой. |

Ответ заявки содержит ключ операции, статус, запрошенные и исполненные лоты (исполненные могут быть неизвестны), и безопасное сообщение при отказе или неопределённости. Чужой или недоступный счёт и неизвестная для этого счёта заявка дают 404; конфликт ключа или занятое подключение — 409; невалидные параметры, неподходящий инструмент и превышение доступного количества — 422. Ошибка предварительного чтения отображается как недоступность данных; заявка при этом не отправляется.

#### Проверки и отправка

- Идентификатор заявки привязан к UID инструмента, а не к отображаемому тикеру. Выдача поиска и серверная проверка перед отправкой допускают только акции в рублях, доступные для торговли через API, с положительным размером лота и разрешённым направлением. Для проверки используются актуальные метаданные инструмента из Sandbox.
- Перед продажей читается `GetSandboxPositions`. Доступные акции берутся из незаблокированного `securities[].balance` соответствующего UID, с нижней границей 0; `blocked` повторно не вычитается. При явной биржевой блокировке или отсутствии позиции доступно 0. Доступные лоты — целая часть от деления доступных акций на размер лота. При ошибке получения или разбора позиции продажа не отправляется.
- При выборе REST сервер отправляет `PostSandboxOrder` с `ORDER_TYPE_MARKET`, направлением, количеством в лотах, UID и ID счёта. `orderId` равен `operation_key`, поле цены не передаётся, `confirmMarginTrade=false`. Достаточность денег и возможность исполнения определяет брокер; оценка суммы не служит проверкой средств. Используется адрес Sandbox и токен только этого подключения.
- Используется существующая таблица `broker_sandbox_actions`: действие `stock_order`, исходные параметры и хеш запроса, состояние отправки, нормализованный результат брокера. Миграция не требуется. Проверка и резервирование выполняются под блокировкой подключения; запись заявки фиксируется до вызова брокера. Повтор с тем же ключом и теми же параметрами возвращает имеющуюся запись, другой набор параметров с этим ключом отклоняется. Токены и сырые ответы в журнал действий не записываются.

#### Статус и обновление портфеля

Форма различает статусы «Отправляется», «Принята», «Частично исполнена», «Исполнена», «Отклонена», «Отменена» и «Статус неизвестен». HTTP-успех сам по себе не означает исполнения: статус и фактическое число исполненных лотов берутся из ответа брокера. Тайм-аут, ошибка транспорта или неполный ответ дают неизвестный статус; новая заявка автоматически не отправляется.

Для заявки REST в статусе «Принята», «Частично исполнена» или «Статус неизвестен» доступно «Проверить статус». Если получен биржевой ID, используется он; иначе `GetSandboxOrderState` вызывается с исходным UUID и `ORDER_ID_TYPE_REQUEST`. Если брокер не находит заявку по ключу, неизвестный результат сохраняется. Брокер хранит статусы песочницы семь дней; после окончания окна приложение показывает последний известный результат без повторной отправки. Браузер сохраняет ссылку на незавершённую заявку для того же счёта при перезагрузке страницы; сервер повторно проверяет владельца при чтении.

При подтверждении нового исполненного количества обновляются снимок портфеля и рублёвый остаток из брокера. При закрытии позиции строка исчезает после успешного обновления. Если обновить портфель не удалось, исполнение остаётся подтверждённым, а пользователю предлагается обновить портфель. Обновление не инициирует новую сделку.

| Метод | Путь относительно префикса | Назначение |
|---|---|---|
| GET | `/accounts` | Прочитать актуальные счета, рублёвые остатки и последние действия |
| POST | `/accounts` | Создать тестовый счёт: operation_key (UUID), name (необязательное, до 100 символов) |
| POST | `/accounts/{account_id}/pay-in` | Пополнить RUB: operation_key, amount (строка положительного десятичного числа до 2 знаков; запятая допускается) |
| POST | `/accounts/{account_id}/close` | Закрыть тестовый счёт: operation_key, confirmed=true (строго boolean) |

Все ответы имеют Cache-Control: no-store; при cookie-аутентификации POST требует Origin этого же сайта. В GET возвращаются accounts (id, name, masked_id, status, rub_balance либо null), actions и error при недоступном списке. Ошибка получения остатка не заменяется нулём. GET не изменяет историю или счета.

POST возвращает id действия, kind, status (pending/success/failed/unknown), message, result и error_code. Неопределённый/отклонённый результат может возвращаться с HTTP 200 как зарегистрированный результат действия: проверять status обязательно. Повтор operation_key с тем же запросом возвращает запись без нового RPC; другой payload с тем же ключом — 409. Сумма переводится в MoneyValue через Decimal, без float. Возвращаемый result содержит только accountId/balance, секретов нет.

Ошибки до выполнения: 401 без входа, 403 для Origin, 404 для недоступного счёта, 409 для неподходящего контура/конкурентного действия/конфликта ключа, 422 для неверных полей. Ошибка доступа к ключу/читающему API может дать 502/503. Таймаут изменяющего RPC не повторяется и сохраняется как unknown; подробный регламент — [13](./13-operations.md#управление-счетами-песочницы).
