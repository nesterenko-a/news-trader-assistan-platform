# 07. Модель данных

**Статус:** утверждено v1.35 (проверка уникальных индексов)
**Система:** NewsTrader Assistant

Описание сущностей системы и их взаимосвязей. Модель представлена концептуально, без привязки к конкретной СУБД (см. [06-architecture.md](./06-architecture.md)).

## 1. Сводная диаграмма сущностей

```
                    ┌────────────┐          ┌─────────────┐
                    │  User      │ 1      n │ WatchlistItem│
                    │────────────│─────────│─────────────│
                    │ id, role,  │          │ user_id,    │
                    │ settings   │          │ security_id │
                    └────────────┘          └─────────────┘
                          │ 1                      │ n
                          │ n                      │ 1
                    ┌─────▼─────────┐         ┌────▼────────────┐
                    │  PortfolioEntry│         │   Security      │
                    │───────────────│         │─────────────────│
                    │ user_id,      │         │ id, ticker,     │
                    │ security_id,  │────────▶│ name, market,   │
                    │ qty, avg_price│         │ sector          │
                    └───────────────┘         └────┬────────────┘
                                                   │
                     ┌─────────────┐               │
                     │   Article   │               │
                     │─────────────│               │
                     │ id, title,  │──1 n──────────│  (упоминания
                     │ text, url,  │               │   в новостях)
                     │ source_id,  │               │
                     │ published_at│               │
                     └──────┬──────┘               │
                            │ n                    │ n
                            │                      │ 1
                     ┌──────▼────────┐  1 n   ┌────▼────────────┐
                     │ Entity        │────────│   Entity        │
                     │ (сущность)    │<───────│   (сущность)    │
                     │ id, type,     │  n     │                 │
                     │ name, aliases │        └─────────────────┘
                     └──────┬────────┘            ▲
                            │                    │ ребро Influence
                            │ n                  │
                     ┌──────▼─────────┐          │
                     │ ArticleEntity │          │
                     │ (связь статьи │──────────┘
                     │  с сущностью) │
                     │ sentiment,    │
                     │ impact,       │
                     │ topic         │
                     └────────────────┘

                     ┌────────────────┐   n   ┌─────────────────┐
                     │ Quote/TS (ряд) │──────▶│ Security        │
                     │ timestamp,     │       │ (цены/индикаторы)│
                     │ open, high,    │       └─────────────────┘
                     │ low, close, vol│
                     └────────────────┘

                     ┌────────────────┐        ┌─────────────────┐
                     │ MacroEvent     │        │ Strategy        │
                     │ (календарь)    │        │─────────────────│
                     │ type, time,    │        │ security_id,    │
                     │ expected_impact│        │ verdict,        │
                     └────────────────┘        │ horizon,        │
                                              │ confidence,     │
                     ┌────────────────┐        │ generated_at,   │
                     │ EvidenceItem   │        │ model_version   │
                     │ (обоснование)  │        └────────┬────────┘
                     │ strategy_id,   │                 │ n
                     │ article_id,    │                 │ 1
                     │ graph_path,    │        ┌────────▼────────┐
                     │ indicator_ref, │        │ UserFeedback    │
                     │ quote, url     │        │ strategy_id,    │
                     └────────────────┘        │ rating, comment │
                                              └─────────────────┘
```

## 2. Основные сущности

### 2.1. Security (ценная бумага)

| Поле | Тип | Описание |
|---|---|---|
| id | PK | Идентификатор |
| ticker | string | Биржевой код (AFLT, SBER, AAPL) |
| name | string | Полное название |
| market | string | Биржа/рынок (MOEX, NASDAQ и т.д.) |
| security_type | enum | stock / bond / etf / commodity / crypto / futures |
| sector | string | Отрасль (у фьючерсов может быть пустой — наследуется от базовой акции, см. ниже) |
| currency | string | Валюта торгов |
| aliases | string[] | Альтернативные названия для сопоставления с текстами |
| assetcode | string \| null | Код базового актива (для фьючерсов — тикер акции/индекса/валюты, из ISS `ASSETCODE`); по нему строится связь «фьючерс → акция» |
| lastdeldate | date \| null | Дата экспирации (последний день торговли) фьючерса, из ISS `LASTTRADEDATE` |

Связь «акция ↔ фьючерс»: фьючерс связан с акцией, если `assetcode` фьючерса равен `ticker` акции (например, фьючерс SBER-6.26 → assetcode `SBER` → акция SBER). Фьючерсы на индексы/валюты/сырьё (assetcode ≠ тикеру акции) с акциями не связываются. Заполняется при синке OI (`scripts/update_oi.py`, см. [13-operations.md](./13-operations.md)).

### 2.2. Article (новость/статья)

| Поле | Тип | Описание |
|---|---|---|
| id | PK | Идентификатор |
| title | string | Заголовок |
| text | text | Полный текст (нормализованный) |
| url | string | Ссылка на источник |
| source_id | FK | Источник (см. Source) |
| source_reputation | float | Скоринг источника на момент публикации |
| published_at | datetime | Время публикации |
| language | string | Язык |
| cluster_id | FK | Кластер дубликатов (для дедупликации) |
| analysis_version | string | Версия моделей анализа |
| created_at | datetime | Время загрузки в систему |

### 2.3. Source (источник)

| Поле | Тип | Описание |
|---|---|---|
| id | PK | Идентификатор |
| name | string | Название |
| kind | enum | agency / rss / site / website / telegram / webhook / official; `website` — страница-список новостей сайта компании (парсинг списка → карточки, см. [20-news-sources-manager.md](./20-news-sources-manager.md)) |
| reputation_score | float | Оценка достоверности 0..1 |
| is_active | bool | Включён ли сбор |
| config | json | Параметры подключения (для RSS и website — `{"url": ...}`) |
| category | string | Категория из фиксированного списка |
| last_checked_at | datetime | Время последней проверки |
| last_status | string | `ok` / `error` |
| last_error | string | Текст ошибки проверки |
| use_llm | bool | Включает LLM-разбор ленты при неудаче парсинга |
| use_browser | bool | Включает обход антибота (Playwright) при неудаче парсинга |

### 2.3.1. UserSource (подписка пользователя на источник)

| Поле | Тип | Описание |
|---|---|---|
| id | PK | Идентификатор |
| user_id | FK | Пользователь |
| source_id | FK | Источник |
| created_at | datetime | Время подписки |

Уникально: пара (user_id, source_id). Личные источники пользователя (сайты компаний и RSS), управляются со страницы «Источники» (см. [20-news-sources-manager.md](./20-news-sources-manager.md)).

### 2.4. Entity (сущность) и Influence (связь влияния)

**Entity** — узел knowledge graph:

| Поле | Тип | Описание |
|---|---|---|
| id | PK | Идентификатор |
| type | enum | company / sector / commodity / currency / index / macro_indicator / region / person / event |
| name | string | Основное имя |
| aliases | string[] | Синонимы и сокращения (для извлечения из текста) |
| meta | json | Дополнительно (напр., для macro_indicator — единица измерения) |

**Influence** — ребро графа «A влияет на B»:

| Поле | Тип | Описание |
|---|---|---|
| id | PK | Идентификатор |
| from_entity_id | FK | Сущность-причина |
| to_entity_id | FK | Сущность-следствие |
| direction | enum | positive / negative (знак влияния) |
| strength | enum | weak / medium / strong |
| kind | enum | direct / indirect |
| confidence | float | Уверенность в связи 0..1 |
| rationale | text | Объяснение: почему связь существует (курируется или из источника) |
| source_ref | string | Ссылка на обоснование (статья, аналитический отчёт) |
| created_by | enum | curator / auto_suggested |
| is_approved | bool | Подтверждена ли куратором |

### 2.4.1. GraphCandidate и GraphCandidateEvidence (кандидат связи)

Автоматически извлечённая связь не становится частью рабочего графа до решения куратора. `GraphCandidate` хранит пару известных сущностей, предполагаемые знак/силу/характер связи, агрегированную уверенность, статус (`needs_evidence` / `pending` / `approved` / `rejected`) и аудит решения. После принятия поле `approved_influence_id` ссылается на созданный обычный `Influence`.

`GraphCandidateEvidence` связывает кандидата со статьёй, содержит цитату, объяснение, уверенность и предложенную силу отдельного извлечения. Одна статья не дублируется для одного кандидата. Активный кандидат уникален для пары, направления и характера связи; повторные статьи добавляются как evidence. Итоговая сила выбирается по большинству доказательств, а при равенстве — в пользу более осторожного значения. Кандидаты и их доказательства не используются движком стратегий, пока не создано утверждённое ребро.

### 2.5. ArticleEntity (упоминание сущности в статье)

| Поле | Тип | Описание |
|---|---|---|
| id | PK | Идентификатор |
| article_id | FK | Статья |
| entity_id | FK | Сущность |
| sentiment | enum | positive / negative / neutral |
| topic | enum | тематика упоминания |
| impact | float | Значимость упоминания для сущности (0..1) |
| snippet | text | Фрагмент текста с упоминанием (для цитаты) |
| entity_role | enum | primary / secondary (главная сущность статьи или фоновая) |

### 2.6. MarketCandle (дневные свечи)

Исторические дневные свечи из MOEX ISS (таблица `market_candles`). Бэкфилл ~1 года + ежедневное обновление.

| Поле | Тип | Описание |
|---|---|---|
| id | PK | Идентификатор |
| security_id | FK | Бумага |
| trading_date | date | Торговая дата |
| open / high / low / close | float | Цены свечи |
| volume | bigint | Объём торгов |

### 2.6.1. MarketOpenPosition (открытые позиции фьючерсов)

Дневные открытые позиции срочного рынка MOEX (таблица `market_open_positions`; источник — ISS `iss/history/engines/futures/markets/forts/securities/{SECID}.json`). Наполняется скриптом `scripts/update_oi.py` (см. [13-operations.md](./13-operations.md)); используется индикатором OI ([19-market-indicators.md](./19-market-indicators.md) §8.12).

| Поле | Тип | Описание |
|---|---|---|
| id | PK | Идентификатор |
| security_id | FK | Фьючерсный контракт (SECID, например W4V6) |
| trading_date | date | Торговая дата |
| open_position | bigint | Открытые позиции, контрактов |
| open_position_value | float | Открытые позиции, руб. (опционально) |
| source | varchar(20) | Источник (iss) |

Уникальность: пара (security_id, trading_date).

### 2.6.2. MarketOpenPositionClientGroup (позиции групп клиентов)

Таблица `market_open_positions_client_groups` хранит агрегированные по базовому активу позиции физлиц и юрлиц на торговую дату. Уникальность: `(security_id, trading_date, client_group)`.

| Поле | Тип | Описание |
|---|---|---|
| security_id | FK | Фьючерс, через который загружены данные базового актива |
| trading_date | date | Торговая дата |
| client_group | varchar | `physical` или `juridical` |
| long_pos / short_pos / net_pos | bigint | Число контрактов в лонге, шорте и их разность |
| participants_long / participants_short | integer, NULL | Число лиц в лонге и шорте из блока участников MOEX; NULL означает, что значение неизвестно, 0 — подтверждённый ноль |
| participants | integer | Прежнее поле числа лиц в лонге, оставлено для совместимости |
| summary | bigint | Сумма позиций базового актива по данным MOEX |

Миграция `034_oi_client_group_participants.xml` переносит только положительные прежние значения `participants` в `participants_long`; старые нули и все старые `participants_short` остаются NULL до повторной синхронизации.

### 2.7. Indicator

| Поле | Тип | Описание |
|---|---|---|
| security_id | FK | Бумага |
| timestamp | datetime | Время расчёта |
| type | enum | rsi / macd / ma_20 / ma_50 / volatility / support / resistance |
| value | float | Значение |
| params | json | Параметры индикатора |

### 2.8. MacroEvent (макрокалендарь)

| Поле | Тип | Описание |
|---|---|---|
| id | PK | Идентификатор |
| type | enum | central_bank_meeting / cpi / pmi / gdp / employment / earnings_season / other |
| event_time | datetime | Время события |
| region | string | Регион (US, RU, EU, ...) |
| expected_impact | enum | low / medium / high |
| description | string | Краткое описание |
| affected_entities | FK[] | Связь с сущностями графа |

### 2.9. Strategy (выданная стратегия)

| Поле | Тип | Описание |
|---|---|---|
| id | PK | Идентификатор |
| security_id | FK | Бумага |
| user_id | FK | Пользователь (nullable — общая аналитика) |
| verdict | enum | BUY / SELL / HOLD / INSUFFICIENT_DATA |
| horizon | enum | short / medium / long |
| confidence | enum | low / medium / high |
| entry_price / tp / sl | float | Справочные уровни |
| generated_at | datetime | Время генерации |
| model_version | string | Версия моделей и весов |
| rationale_summary | text | Краткая выжимка обоснования |

### 2.10. EvidenceItem (обоснование)

| Поле | Тип | Описание |
|---|---|---|
| id | PK | Идентификатор |
| strategy_id | FK | Стратегия |
| kind | enum | news_fact / graph_path / indicator / macro_event / research / counterargument |
| article_id | FK | Ссылка на статью (если применимо) |
| graph_path | json | Цепочка влияния: список рёбер |
| indicator_ref | json | Ссылка на индикатор |
| quote | text | Цитата из источника |
| url | string | Ссылка на источник |
| weight | float | Вклад элемента в вердикт |

Элементы `research` создаются движком для цепочек влияния, ребро которых ссылается на научную/аналитическую работу (`Influence.source_ref`); вес 0, по уникальной ссылке — одна запись (FR-05-08, см. [09-strategy-engine.md](./09-strategy-engine.md) §3).

### 2.11. UserFeedback (обратная связь)

| Поле | Тип | Описание |
|---|---|---|
| id | PK | Идентификатор |
| strategy_id | FK | Стратегия |
| user_id | FK | Пользователь, поставивший оценку |
| rating | enum | worked / partial / neutral / failed («сработало / частично / нейтрально / не сработало») |
| comment | text | Комментарий пользователя |
| created_at | datetime | Время оценки |

Уникально: пара (strategy_id, user_id) — одна оценка на пользователя на стратегию (повторная оценка обновляет запись). Оценки накапливают статистику качества (FR-06-04).

### 2.12. User (пользователь)

| Поле | Тип | Описание |
|---|---|---|
| id | PK | Идентификатор |
| username | string | Уникальное имя пользователя |
| password_hash | string | Хэш пароля (PBKDF2-SHA256) |
| role | enum | user / admin (администраторы — из `ADMIN_USERNAMES`, см. 11-security-compliance.md) |
| telegram_chat_id | int | Привязанный Telegram-чат (после подтверждения кода из бота), null — не привязан |
| created_at | datetime | Время регистрации |

### 2.12.2. ScriptRun (запуск скрипта администратором)

| Поле | Тип | Описание |
|---|---|---|
| id | PK | Идентификатор |
| script_name | string | Ключ скрипта из whitelist (daily_pipeline, collect_news и др.) |
| params | json | Параметры запуска |
| user_id | FK | Администратор, запустивший скрипт |
| status | enum | running / success / failed / stopped |
| exit_code | int | Код выхода процесса |
| output | text | Вывод скрипта (stdout+stderr) |
| started_at / finished_at | datetime | Время запуска и завершения |
| stopped_by | FK, null | Администратор, остановивший живой процесс |
| stopped_at | datetime, null | Время штатной или принудительной остановки |

Записи создаются при запуске скриптов из веб-интерфейса `/admin` (журнал действий администратора). Остановка не откатывает уже сохранённый скриптом результат: журнал получает `stopped`, ненулевой код выхода и отметку в `output`.

### 2.12.2.1. FuturesTemplate (шаблон инструментов)
Именованный список инструментов (SECID фьючерсов или тикеров акций): фьючерсы — для наблюдения за OI и синхронизации свечей в фазе 2 Ежедневного конвейера; оба типа шаблонов доступны для пакетного теханализа Top-5 (см. [14-web-interface.md](./14-web-interface.md), архивное ТЗ [archive/25-top5-trades.md](./archive/25-top5-trades.md)). Создаётся на странице «Шаблоны инструментов» админки.

| Поле | Тип | Описание |
|---|---|---|
| id | PK | Идентификатор |
| name | string | Уникальное имя шаблона |
| tickers | text | CSV список SECID фьючерсов или тикеров акций |
| kind | string | `futures` (по умолчанию) или `stock`; шаблон однороден, миграция 027 |
| created_at | datetime | Время создания |

### 2.12.2.2. UserPipelinePref (настройка Ежедневного конвейера пользователя)
Персональная настройка администратора для конвейера (по образцу `alert_settings`). Сейчас хранит последний выбранный шаблон фьючерсов фазы 2.

| Поле | Тип | Описание |
|---|---|---|
| user_id | PK, FK → users | Пользователь |
| last_futures_template_id | FK → futures_templates | Шаблон фьючерсов, выбранный по умолчанию (null — не выбран) |

Записывается через `POST /admin/pipeline/set-template`; применяется при запуске Ежедневного конвейера с фазами 1–2 (в запуск подставляется `--tickers` из шаблона).

### 2.12.3. PaperAccount (виртуальный счёт)

| Поле | Тип | Описание |
|---|---|---|
| id | PK | Идентификатор |
| user_id | FK | Пользователь (уникально) |
| initial_capital | float | Стартовый виртуальный капитал |
| currency | string | Валюта (RUB) |
| created_at | datetime | Время создания |

Один виртуальный счёт на пользователя; создаётся автоматически при первом обращении к paper trading (или явно через API).

### 2.12.4. PaperPosition (виртуальная позиция)

| Поле | Тип | Описание |
|---|---|---|
| id | PK | Идентификатор |
| account_id | FK | Виртуальный счёт |
| security_id | FK | Бумага |
| quantity | float | Количество |
| entry_price | float | Цена входа (close на дату сигнала) |
| entry_strategy_id | FK | Вердикт, открывший позицию |
| opened_at | datetime | Время открытия |
| status | enum | open / closed |
| closed_at | datetime | Время закрытия (null пока открыта) |
| exit_price | float | Цена выхода (null пока открыта) |
| realized_pnl | float | Реализованный P&L (для закрытых) |

Позиция закрывается по вердикту SELL или вручную пользователем.

### 2.12.5. PaperTrade (сделка виртуального портфеля)

| Поле | Тип | Описание |
|---|---|---|
| id | PK | Идентификатор |
| account_id | FK | Виртуальный счёт |
| security_id | FK | Бумага |
| side | enum | open / close |
| quantity | float | Количество |
| price | float | Цена сделки |
| strategy_id | FK | Вердикт-сигнал (если сделка по вердикту) |
| ts | datetime | Время сделки |

История сделок привязывается к вердиктам — позволяет сопоставлять результаты paper trading с обратной связью и бэктестом.

### 2.12.6. FactorWeight (версия весов факторов)

| Поле | Тип | Описание |
|---|---|---|
| id | PK | Идентификатор |
| version | string | Номер версии (w1, w2, …), уникален |
| factors | json | Значения факторов: news, graph, counter_penalty |
| description | text | Описание изменений |
| created_at | datetime | Время создания |

Версии весов создаются калибровкой по обратной связи (`scripts/calibrate_weights.py`, см. [09-strategy-engine.md](./09-strategy-engine.md) §6.1). Стратегии ссылаются на версию через `model_version` (`mvp-0.1-w2`) — историчность и A/B-сравнение.

### 2.12.7. SystemNotice (системное уведомление «Внимание»)

| Поле | Тип | Описание |
|---|---|---|
| id | PK | Идентификатор |
| level | enum | info / warning / critical («информационное» / «некритично» / «критично») |
| text | text | Текст сообщения об ошибке в работе программы |
| source | string | Источник (например `script_run` — сбой скрипта) |
| is_active | bool | Активно ли уведомление (показывается ли) |
| created_at | datetime | Время создания |

Уведомления показываются в веб-интерфейсе значком «Внимание» (см. [14-web-interface.md](./14-web-interface.md)). Создаются автоматически при сбое запущенных из админки скриптов и при прерывании запусков перезапуском сервиса.

### 2.12.1. TelegramLinkCode (код привязки Telegram)

| Поле | Тип | Описание |
|---|---|---|
| id | PK | Идентификатор |
| code | string | Уникальный одноразовый код (6 символов) |
| chat_id | int | Telegram-чат, запросивший код |
| created_at | datetime | Время создания |
| expires_at | datetime | Время истечения (15 минут) |

Код создаётся командой бота `/link`, вводится пользователем в веб-интерфейсе (страница алертов) или через API и удаляется после привязки.

### 2.13. Session (сессия авторизации)

| Поле | Тип | Описание |
|---|---|---|
| id | PK | Идентификатор |
| user_id | FK | Пользователь |
| token | string | Уникальный токен (Bearer / cookie `nt_token`) |
| created_at | datetime | Время создания |
| expires_at | datetime | Время истечения (30 дней) |

### 2.14. WatchlistItem (элемент watchlist)

| Поле | Тип | Описание |
|---|---|---|
| id | PK | Идентификатор |
| user_id | FK | Пользователь |
| security_id | FK | Бумага |
| created_at | datetime | Время добавления |

Уникально: пара (user_id, security_id).

### 2.14.1. UserProfile (профиль пользователя)

Одна необязательная приватная запись на пользователя. Профиль отделён от учётной записи `User`, чтобы личные данные не попадали в рабочие сущности и ответы аналитики.

| Поле | Тип | Описание |
|---|---|---|
| user_id | PK, FK | Пользователь-владелец |
| full_name | string, nullable | ФИО |
| display_name | string, nullable | Отображаемое имя |
| avatar_path | string, nullable | Внутренний путь к обработанному аватару WebP |
| created_at, updated_at | datetime | Время создания и изменения |

Адрес в модели пока отсутствует: его хранение начнётся только после утверждения шифрования. Аватары хранятся вне git в `uploads/avatars/` под случайными именами.

### 2.14.2. UserFavorite (избранная бумага)

| Поле | Тип | Описание |
|---|---|---|
| id | PK | Идентификатор |
| user_id | FK | Пользователь |
| security_id | FK | Бумага |
| created_at | datetime | Время добавления |

Уникально: пара (user_id, security_id), миграция 030. «Избранное» — личная пометка звездой, не равна watchlist (см. [14-web-interface.md](./14-web-interface.md), архивное ТЗ [archive/26-favorites.md](./archive/26-favorites.md)).

### 2.15. PortfolioPosition (позиция портфеля)

| Поле | Тип | Описание |
|---|---|---|
| id | PK | Идентификатор |
| user_id | FK | Пользователь |
| security_id | FK | Бумага |
| quantity | float | Количество |
| avg_price | float | Средняя цена входа |
| opened_at | datetime | Время открытия позиции |

Уникально: пара (user_id, security_id).

### 2.16. Alert (алерт по значимой новости)

| Поле | Тип | Описание |
|---|---|---|
| id | PK | Идентификатор |
| user_id | FK | Пользователь |
| security_id | FK | Бумага |
| article_id | FK | Статья |
| headline | string | Заголовок новости |
| url | string | Ссылка на статью |
| impact | float | Значимость упоминания (0..1) |
| is_ambiguous | bool | Пометка «требует ручной проверки» (нейтральная тональность) |
| is_read | bool | Прочитан ли |
| created_at | datetime | Время создания |

Уникально: пара (user_id, article_id, security_id).

### 2.17. AlertSettings (настройки алертов)

| Поле | Тип | Описание |
|---|---|---|
| user_id | PK/FK | Пользователь |
| min_impact | float | Порог значимости (по умолчанию 0.7) |
| channels | string[] | Каналы доставки: app / telegram |

### 2.18. MacroEvent (событие макрокалендаря)

| Поле | Тип | Описание |
|---|---|---|
| id | PK | Идентификатор |
| event_type | enum | central_bank_meeting / cpi / pmi / gdp / employment / earnings_season / other |
| title | string | Название события |
| event_time | datetime | Время события |
| region | string | Регион (RU / US / EU / global) |
| expected_impact | enum | low / medium / high |
| market_wide | bool | Влияет ли на весь рынок |
| description | text | Краткое описание |

Связь с бумагами — таблица `macro_event_securities` (event_id, security_id): события, затрагивающие конкретных эмитентов.

### 2.19. TechAnalysis (разбор «Теханализ в LLM»)

Запись отправки набора данных по бумаге во внешний LLM (см. [13-operations.md](./13-operations.md) §3.1, архивное ТЗ [archive/23-tech-analysis-llm.md](./archive/23-tech-analysis-llm.md)).

| Поле | Тип | Описание |
|---|---|---|
| id | PK | Идентификатор |
| user_id | FK, null | Пользователь, запустивший разбор |
| ticker | string | Тикер бумаги |
| is_future | bool | Фьючерс (true) или акция |
| status | enum | queued / running / success / failed |
| stage | enum | queued / refreshing_data / forming_request / awaiting_llm / done |
| request_md | text | Сформированный запрос (markdown) |
| response_md | text, null | Ответ LLM |
| verdict / entry / tp / sl | text, null | Карточка-результат из Сценария A ответа (buy / sell / wait) |
| scenario_json | text, null | JSON сценариев A/B/C; необязательный объект `confirmation_plans` с валидированными условиями подтверждения для каждого сценария. Старые записи без него остаются корректными |
| await_confirmation | bool | Ожидает подтверждения пользователя |
| batch_id | FK → tech_analysis_batches, null | Батч Top-5, частью которого является разбор |
| model / provider | string, null | Модель и провайдер LLM |
| price_at_analysis | string, null | Цена бумаги на момент анализа |
| error | text, null | Текст ошибки |
| created_at / finished_at | datetime | Время запуска и завершения |

### 2.20. TechAnalysisBatch (батч теханализа Top-5)

Ярлык пакетного запуска «Теханализ по группе инструментов шаблона» (архивное ТЗ [archive/25-top5-trades.md](./archive/25-top5-trades.md)): связывает одиночные разборы (`batch_id`) по одному на акцию или фьючерс шаблона. Для большого шаблона создаётся несколько последовательных групп.

| Поле | Тип | Описание |
|---|---|---|
| id | PK | Идентификатор |
| user_id | FK, null | Пользователь |
| template_id | FK → futures_templates, null | Шаблон акций или фьючерсов |
| status | enum | queued / running / success / partial / failed |
| created_at / finished_at | datetime | Время запуска и завершения |

### 2.21. RealtimeConfig (настройки реального времени)

Singleton-строка настроек реалтайм-актуализации (демон realtime_updater + live-котировки, см. [13-operations.md](./13-operations.md) §3.2, архивное ТЗ [archive/24-market-realtime.md](./archive/24-market-realtime.md)). Создаётся при сидинге или сервисом при первом чтении; демон перечитывает каждую итерацию.

| Поле | Тип | Описание |
|---|---|---|
| id | PK | Идентификатор (одна строка) |
| enabled | bool | Включена ли реалтайм-актуализация |
| interval_quotes_sec | int | Интервал опроса котировок (по умолчанию 60) |
| interval_candles_sec | int | Интервал свечей (по умолчанию 300) |
| interval_oi_sec | int | Интервал OI (по умолчанию 900) |
| futures_template_id | FK → futures_templates, null | Шаблон фьючерсов для реалтайм-наблюдения; миграция 026 |
| updated_at | datetime | Время изменения |

### 2.22. RealTimeQuote (live-котировка)

| Поле | Тип | Описание |
|---|---|---|
| security_id | PK, FK | Бумага (одна запись на бумагу, upsert) |
| last / open / high / low | float, null | LAST и OHLC дня из MOEX ISS |
| volume | int | Объём дня |
| updated_at | datetime | Время обновления |

При отсутствии данных MOEX (LAST=None) предыдущее значение last не перезаписывается.

## 3. Ключевые связи

| Связь | Смысл |
|---|---|
| Article → ArticleEntity → Entity | Статья упоминает сущности с тональностью и значимостью |
| Entity → Influence → Entity | Сущность влияет на другую сущность (знак, сила, обоснование) |
| Security → Entity | Бумага отображается на сущность графа (напр., компания/отрасль) |
| Futures → Security (акция) | Фьючерс связан с базовой акцией по `assetcode == ticker` (для фьючерсов на акции) |
| Strategy → EvidenceItem | Каждый элемент обоснования привязан к стратегии |
| Strategy → UserFeedback | Вердикты оцениваются пользователями |
| User → WatchlistItem → Security | Пользователь отслеживает бумаги |
| User → UserFavorite → Security | Избранные бумаги пользователя (звезда) |
| User → UserSource → Source | Личные источники пользователя |
| TechAnalysisBatch → TechAnalysis | Батч Top-5 объединяет разборы инструментов шаблона |
| RealTimeQuote → Security | Live-котировка бумаги (1:1) |
| User → PortfolioPosition → Security | Позиции пользователя по бумагам |
| User → Alert → Security/Article | Алерты по значимым новостям отслеживаемых бумаг |
| User → Session | Сессии авторизации пользователя |
| PaperAccount → PaperPosition → Security | Виртуальный портфель: позиции по бумагам, привязанные к вердиктам |
| PaperPosition → Strategy | Вердикт, открывший позицию (привязка результатов к вердиктам) |
| MacroEvent → Security | Макрособытие затрагивает бумаги (прямо или рыночно) |
| Security → TimeSeries/Indicator | Рыночные данные по бумаге |
| MacroEvent → Entity | Макрособытие затрагивает сущности |

## 4. Правила целостности

- Связь Influence уникальна для пары (from_entity_id, to_entity_id, created_by).
- ArticleEntity не дублируется для пары (article_id, entity_id).
- MarketCandle уникальна для пары (security_id, trading_date).
- WatchlistItem уникальна для пары (user_id, security_id).
- UserFavorite уникальна для пары (user_id, security_id).
- UserSource уникальна для пары (user_id, source_id).
- RealTimeQuote — одна запись на security_id (PK).
- PortfolioPosition уникальна для пары (user_id, security_id).
- Alert уникальна для тройки (user_id, article_id, security_id).
- MacroEvent ↔ Security не дублируются (составной PK event_id, security_id).
- Session.token уникален.
- Дедупликация: Article с одинаковым cluster_id считается перепечаткой; каноническим считается первый загруженный.
- Изменение модели анализа создаёт новую версию; старые вердикты не перезаписываются (историчность).

### Контроль уникальности в тестах

ORM повторяет составные ограничения свечей, списка наблюдения, портфеля и алертов. Для GraphCandidate уникальность по исходной и целевой сущности, направлению и типу связи действует только для `needs_evidence` и `pending`. История отклонённых кандидатов сохраняется. Миграция 039 проверяет имена индексов и восстанавливает отсутствующие. [Миграция 041](../liquibase/changelogs/041_verify_unique_keys.xml) проверяет принадлежность таблице, готовность, валидность, уникальность, порядок ключевых столбцов и условие отбора строк для всех пяти индексов. При конфликте данных создание ограничения прерывается без удаления строк.

### Обязательные столбцы

Миграция [040](../liquibase/changelogs/040_required_columns.xml) закрепляет в PostgreSQL обязательность полей, для которых SQLAlchemy уже задаёт `nullable=False`. Она не меняет значения, типы или умолчания. Например, у свечи обязательны бумага и объём, а цена закрытия может отсутствовать. Для открытых позиций прежнее поле `participants` обязательно, раздельные счётчики `participants_long` и `participants_short` сохраняют возможность неизвестного значения. [Проверка схемы](./13-operations.md#проверка-обязательных-столбцов).

## 5. Хранение

| Данные | Рекомендуемый тип хранилища | Причина |
|---|---|---|
| Article, Source, User | документное/реляционное | гибкая схема текстов + целостность пользователей |
| Entity, Influence | графовое | обходы цепочек влияния |
| MarketCandle, Indicator | временные ряды / таблицы | дневные свечи, агрегации, бэктест |
| Strategy, Evidence, Feedback | реляционное | связность и отчёты |
| Частые ответы | кэш | производительность |

## Подключение брокера Т-Инвестиции

`broker_connections` хранит независимую привязку `(user_id, provider, environment)`, зашифрованный токен (`token_ciphertext`, `token_nonce`, `token_key_id`), выбранный счёт, статус и время обновления. Environment ограничен production/sandbox. `broker_accounts` и `broker_portfolio_snapshots` принадлежат конкретному подключению, `broker_connection_events` хранит аудит без секретов. Ручной `portfolio_positions` не меняется. Миграция `038_broker_cards.xml` заменяет прежнюю уникальность пользователя/провайдера на уникальность с контуром, сохраняя существующие записи и снимки.

`broker_badge_styles` хранит оформление независимо от наличия подключения: id, user_id (FK users), provider, environment, color (#RRGGBB), image_data (nullable bytea, нормализованный WebP). Уникальность — `(user_id, provider, environment)`, ограничение environment — production/sandbox. Отключение брокера не удаляет оформление; сброс очищает фон и возвращает стандартный цвет. Таблица добавлена той же миграцией 038. Изображение выдаётся приватным маршрутом владельца, в JSON-ответах API его байтов нет.

## Наблюдение за сценариями Top-5

Миграция `035_top5_scenarios.xml` добавляет:

| Таблица | Назначение и ограничения |
|---|---|
| `scenario_snapshots` | Неизменный снимок A/B/C: analysis_id, ключ сценария, ticker конкретного контракта, is_future, время публикации/истечения, модель/провайдер, версия правил, исходный JSON, нормализованный план, eligible и причина исключения. Уникальность analysis_id + scenario_key. analysis_id хранится без FK, чтобы удаление исходного анализа не уничтожало историю. |
| `scenario_watches` | Личный доступ пользователя к снимку; уникальность user_id + snapshot_id. Переиспользование анализа добавляет доступ без копии снимка. |
| `scenario_evaluations` | Одна строка на снимок: состояние, полнота, время проверки и курсор свечей, подтверждение, цены/время входа и выхода, R, пояснение и контекст календаря. |
| `scenario_events` | События с рыночным временем, временем регистрации и данными; уникальность snapshot_id + kind. |
| `scenario_candles` | Неизменный кэш часовых OHLCV MOEX; уникальность ticker + is_future + begin_at, время начала/окончания, источник, fetched_at. |
| `scenario_subscriptions` | Личная подписка на снимок, каналы, типы событий, active, время создания и нижняя граница event_id; уникальность user_id + snapshot_id. |
| `scenario_deliveries` | Очередь по подписке, событию и каналу с уникальностью этой тройки; статус, попытки, следующая попытка, время отправки и класс ошибки. |

`tech_analyses.outcome_source_id` указывает на исходный расчёт при повторном использовании. Время хранится в UTC, в вебе показывается по Москве. Изменение оценки блокирует её строку в PostgreSQL через FOR UPDATE SKIP LOCKED; кэш свечей записывается с ON CONFLICT DO NOTHING. Правила переходов — [09-strategy-engine.md](./09-strategy-engine.md#наблюдение-за-сценариями-top-5).

В `scenario_evaluations.market_context.calendar` и `scenario_events.data.calendar` для Т-Инвестиций сохраняются provider, environment, exchange, fetched_at, sha256 и raw (снимок ответа TradingSchedules без секретов). Эти поля используют существующий JSON, отдельной миграции не требуют. В API доступны безопасные признаки происхождения — см. [10](./10-api-specification.md).

## Действия песочницы

Миграция `037_broker_sandbox_actions.xml` добавляет `broker_sandbox_actions`: UUID id, user_id, nullable connection_id (ON DELETE SET NULL), версия подключения, operation_key, kind (create/pay_in/close), SHA-256 нормализованного запроса, payload JSON без токена, status (pending/success/failed/unknown), result JSON, безопасный error_code, started_at/finished_at. Уникальность `(user_id, operation_key)` обеспечивает повторное получение результата; индексы по user_id и connection_id. Payload содержит только параметры операции: имя или accountId/сумму, без заголовков и секретов.

Pending фиксируется до внешнего вызова. Блокировка строки подключения и статус sandbox_busy сериализуют действия; версия подключения увеличивается при резервировании. Запоздавший ответ не освобождает блокировку другой версии. Подключение, смена токена, отключение и обновление портфеля проверяют занятость. BrokerConnectionEvent получает sandbox_create/sandbox_pay_in/sandbox_close с результатом и безопасным кодом. При отключении журнал сохраняется с connection_id=null. Регламент зависшего pending — [13](./13-operations.md#управление-счетами-песочницы).

После успеха список BrokerAccount синхронизируется. Пополнение инвалидирует снимок счёта, закрытие удаляет локальный счёт и снимок; если он был выбран, очищаются selected_account_id и last_refreshed_at. Создание не меняет текущий выбор. Ошибка чтения списка после успешного RPC отмечается sync_failed без повторного внешнего действия.
