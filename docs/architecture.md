# GemScout — архитектура

GemScout — обратный маркетплейс драгоценных камней. Покупатель публикует **заявку** на камень, который хочет купить. Продавцы отвечают на неё **офферами**, а дальше покупатель и продавец договариваются в чате. Поверх этого работают модерация, чат поддержки с AI-ассистентом и AI-консультант на RAG.

Документ описывает целевую архитектуру. Что уже сделано, отмечено в разделе [План разработки](#план-разработки).

## Содержание

1. [Сервисы](#сервисы)
2. [Взаимодействие сервисов](#взаимодействие-сервисов)
3. [Аутентификация и роли](#аутентификация-и-роли)
4. [События и брокер](#события-и-брокер)
5. [AI-консультант (RAG)](#ai-консультант-rag)
6. [Структура БД](#структура-бд)
7. [Устройство сервиса изнутри](#устройство-сервиса-изнутри)
8. [Структура репозитория](#структура-репозитория)
9. [Деплой и CI/CD](#деплой-и-cicd)
10. [План разработки](#план-разработки)

---

## Сервисы

```mermaid
flowchart TB
    client["Web-клиент"]
    gateway["API Gateway<br/>Traefik"]

    subgraph app["Сервисы"]
        users["users<br/>регистрация, 2FA, JWT, роли"]
        gems["gems<br/>справочники, заявки, офферы"]
        chat["chat<br/>WebSocket, поддержка"]
        ai["ai-consultant<br/>RAG"]
        notifications["notifications<br/>SMS, уведомления"]
    end

    subgraph infra["Инфраструктура"]
        postgres[("PostgreSQL<br/>своя БД у каждого сервиса")]
        redis[("Redis")]
        rabbit[["RabbitMQ"]]
        minio[("MinIO / S3")]
        qdrant[("Qdrant")]
    end

    llm["LLM API"]
    sms["SMS-провайдер"]

    client -->|"HTTPS, WSS"| gateway
    gateway --> users
    gateway --> gems
    gateway --> chat

    users --> postgres
    users --> redis
    gems --> postgres
    gems --> minio
    chat --> postgres
    chat --> redis
    chat -->|"HTTP: вопрос пользователя"| ai
    ai --> qdrant
    ai -->|"HTTP: поиск камней"| gems
    ai --> llm
    notifications --> sms

    users -.->|события| rabbit
    gems -.->|события| rabbit
    chat -.->|события| rabbit
    rabbit -.-> ai
    rabbit -.-> notifications
    rabbit -.-> chat
```

| Сервис | Отвечает за | Хранилища |
|---|---|---|
| **users** | регистрация по телефону, вход по SMS-коду, 2FA (SMS или TOTP / Google Authenticator), выпуск JWT, роли, модерация регистраций, блокировки, жалобы | PostgreSQL `users`, Redis (одноразовые коды, лимиты попыток) |
| **gems** | справочники (виды камней, цвета, облагораживание, формы), заявки покупателей, офферы продавцов, фото и сертификаты, статические страницы, статистика для админки, планировщик (истечение заявок) | PostgreSQL `gems`, MinIO (фото, сертификаты, иконки форм) |
| **chat** | чаты покупатель↔продавец и чат поддержки на WebSocket, переключение поддержки между AI-ассистентом и живым оператором | PostgreSQL `chat`, Redis (pub/sub между инстансами, онлайн-статус) |
| **ai-consultant** | векторизация базы знаний (характеристики камней, сертификаты, правила ухода, справочники, активные заявки), разбор сложных вопросов, поиск, сборка контекста для LLM, ответ | Qdrant, PostgreSQL `ai` (документы базы знаний и статус индексации) |
| **notifications** | доставка уведомлений: SMS-коды, «новый оффер», «регистрация одобрена» | без своей БД на первом этапе |

### Почему так разделено

- **Граница сервиса проходит по своим данным.** Каждый сервис владеет своей базой, и никто не ходит в чужую БД напрямую. Связь между сервисами идёт только через API и события.
- **ai-consultant отделён по заданию**, и у него свой профиль нагрузки: векторизация и запросы к LLM медленные и не должны тормозить основной API.
- **chat отделён из-за WebSocket.** Долгоживущие соединения масштабируются иначе, чем обычный REST: нужен Redis pub/sub, чтобы сообщение, пришедшее на один инстанс, дошло до получателя, подключённого к другому.
- **users отделён, потому что это безопасность.** Секреты TOTP, хэши refresh-токенов и коды из SMS живут только здесь.
- **notifications отделён**, чтобы бизнес-сервисы не знали, как и через какого провайдера отправляется SMS. Они публикуют событие, а доставка — забота отдельного сервиса.

Один экземпляр PostgreSQL с отдельной базой на каждый сервис — компромисс для одного сервера. При росте нагрузки базы разносятся на разные инстансы без изменений в коде.

---

## Взаимодействие сервисов

| Способ | Когда | Примеры |
|---|---|---|
| **HTTP через gateway** | клиент → сервис | все публичные ручки |
| **WebSocket через gateway** | клиент ↔ chat | сообщения в реальном времени |
| **HTTP между сервисами** | нужен ответ прямо сейчас | chat спрашивает ai-consultant; ai-consultant ищет камни в gems |
| **События через RabbitMQ** | «что-то произошло», ответ не нужен | оффер создан → уведомление; справочник изменён → переиндексация |

Правило: если вызывающему не нужен ответ, это событие, а не HTTP-вызов. Так сбой notifications не роняет создание оффера.

### Основной сценарий: заявка → оффер → чат

```mermaid
sequenceDiagram
    actor Buyer as Покупатель
    actor Seller as Продавец
    participant G as gems
    participant R as RabbitMQ
    participant N as notifications
    participant C as chat

    Buyer->>G: POST /requests
    G-->>Buyer: 201 заявка active
    G->>R: request.created

    Seller->>G: GET /requests/feed?gem_type_id=...&weight_min=...
    G-->>Seller: подходящие заявки
    Seller->>G: POST /requests/{id}/offers
    G-->>Seller: 201 оффер sent
    G->>R: offer.created
    R->>N: offer.created
    N-->>Buyer: SMS / уведомление «новый оффер»
    R->>C: offer.created
    C->>C: создать диалог покупатель↔продавец

    Buyer->>C: WS: сообщение продавцу
    C-->>Seller: WS: сообщение
```

---

## Аутентификация и роли

```mermaid
sequenceDiagram
    actor U as Пользователь
    participant Users as users
    participant Redis
    participant N as notifications

    U->>Users: POST /auth/login {phone}
    Users->>Redis: код, TTL 5 мин, счётчик попыток
    Users->>N: событие auth.code_requested
    N-->>U: SMS с кодом
    U->>Users: POST /auth/verify {phone, code}
    alt включён TOTP
        Users-->>U: 200 {challenge: totp}
        U->>Users: POST /auth/2fa {code из Google Authenticator}
    end
    Users-->>U: access JWT (15 мин) + refresh (30 дней)
```

- **Access-токен** — JWT, подписанный RS256. В нём `sub` (id пользователя), `role` и `status`. Остальные сервисы проверяют подпись публичным ключом сами (ключи отдаются по JWKS), не обращаясь к users на каждый запрос.
- **Refresh-токен** хранится в БД users только в виде хэша. Обновление выдаёт новую пару и отзывает старую (ротация), выход отзывает текущую сессию.
- **Модерация регистрации.** Новый пользователь получает статус `pending` и может войти, но не может публиковать заявки и офферы, пока модератор его не одобрит.

### Контракт access-токена

`users` выпускает, остальные сервисы проверяют. Алгоритм **RS256**: подпись приватным ключом `users`, проверка публичным.

| Поле | Значение | Пример |
|---|---|---|
| `sub` | id пользователя (UUID строкой) | `"7f3a…"` |
| `role` | `user` \| `moderator` \| `admin` | `"admin"` |
| `status` | `pending` \| `active` \| `rejected` \| `blocked` | `"active"` |
| `type` | всегда `access`; refresh- и challenge-токены сюда не подходят | `"access"` |
| `iss` | кто выпустил | `"gemscout-users"` |
| `aud` | для кого | `"gemscout"` |
| `iat`, `exp` | время выпуска и истечения (unix time) | `exp` = `iat` + 15 мин |

Токен без любого из полей `sub`, `role`, `status`, `type`, `iss`, `aud`, `exp`, с неизвестной ролью или статусом, с чужой подписью, чужими `iss`/`aud` или истёкший отклоняется с **401**. Допуск на рассинхрон часов — 10 секунд.

Публичный ключ сервис читает из файла `JWT_PUBLIC_KEY_PATH` **при старте**, в `lifespan`. Если переменная не задана, файла нет или в нём не RSA-ключ, сервис не запускается (fail fast). В docker-compose ключ подключается как secret `/run/secrets/jwt_public_key`. Для разработки пару ключей создаёт `scripts/generate_dev_jwt_keys.py` в папку `secrets/` (она в `.gitignore`).

Проверка в сервисах (сейчас в `gems`, позже переедет в `libs/common`):

| Зависимость | Пропускает | Иначе |
|---|---|---|
| `CurrentUser` | любой валидный токен | 401 |
| `ActiveUser` | `status = active` | 403 |
| `AdminUser` | `status = active` и `role = admin` | 403 |

| Роль | Может |
|---|---|
| `user` | создавать заявки и офферы, писать в чаты, обращаться в поддержку |
| `moderator` | одобрять и отклонять регистрации, блокировать пользователей и заявки, разбирать жалобы, отвечать в поддержке как оператор |
| `admin` | всё, что модератор, плюс справочники, статические страницы, назначение ролей, статистика |

Покупатель и продавец — не роли. Это один и тот же `user`: в своей заявке он покупатель, в оффере на чужую — продавец.

---

## События и брокер

RabbitMQ, один topic exchange `gemscout.events`. Каждый потребитель держит свою очередь и подписывается на нужные ключи. Сообщение содержит `event_id` (для идемпотентной обработки), `occurred_at` и данные.

| Событие | Кто публикует | Кто слушает | Зачем |
|---|---|---|---|
| `user.registered` | users | notifications | уведомить модераторов |
| `user.approved`, `user.rejected` | users | notifications | SMS пользователю |
| `user.blocked` | users | gems, chat | скрыть заявки и офферы, закрыть диалоги |
| `auth.code_requested` | users | notifications | отправить SMS-код |
| `request.created`, `request.closed`, `request.expired` | gems | ai-consultant, notifications | обновить индекс, уведомить |
| `offer.created`, `offer.accepted` | gems | chat, notifications | создать диалог, уведомить |
| `dictionary.changed` | gems | ai-consultant | переиндексировать справочники |
| `chat.message.created` | chat | notifications | уведомить офлайн-получателя |
| `support.operator_requested` | chat | notifications | позвать оператора |

**Надёжность публикации — transactional outbox.** Сервис пишет событие в таблицу `outbox` в той же транзакции, что и бизнес-данные, а отдельный процесс отправляет его в RabbitMQ. Если брокер недоступен, событие не теряется и не уходит без сохранённых данных.

**Планировщик** (в gems, отдельный процесс-воркер):
- раз в 5 минут переводит заявки с истёкшим `expires_at` в `expired` и публикует `request.expired`;
- отправляет накопившиеся события из outbox.

---

## AI-консультант (RAG)

### Индексация (асинхронно)

```mermaid
flowchart LR
    events[["RabbitMQ<br/>dictionary.changed<br/>request.created ..."]] --> worker["ai-consultant<br/>индексатор"]
    admin["Админ загружает статьи,<br/>сертификаты"] --> s3[("MinIO")]
    s3 --> worker
    worker -->|"забрать актуальные данные"| gems["gems API"]
    worker --> chunk["разбиение на фрагменты"]
    chunk --> embed["эмбеддинги"]
    embed --> qdrant[("Qdrant")]
```

Коллекции в Qdrant:

| Коллекция | Что лежит | Payload для фильтров |
|---|---|---|
| `gem_knowledge` | свойства видов камней, правила ухода, геммологические статьи | `gem_type`, `mohs_hardness`, `topic` |
| `certificates` | описания лабораторий и типов сертификатов | `lab` |
| `gem_requests` | описания активных заявок | `gem_type`, `shape`, `price_from`, `price_to`, `status` |

### Ответ на вопрос

Пример: «Какой камень с твёрдостью выше 8 по Моосу подойдёт для повседневного кольца в бюджете до $2000?»

```mermaid
sequenceDiagram
    actor U as Пользователь
    participant C as chat
    participant A as ai-consultant
    participant L as LLM
    participant Q as Qdrant
    participant G as gems

    U->>C: WS: вопрос
    C->>A: POST /ask {question, history}
    A->>L: разбор запроса → структурированные фильтры
    L-->>A: {mohs_hardness_gt: 8, budget_max: 2000, use: "daily ring"}
    par структурный поиск
        A->>G: GET /gem-types?min_hardness=8
        G-->>A: сапфир, рубин, шпинель...
    and семантический поиск
        A->>Q: vector search + фильтр по payload
        Q-->>A: статьи об износостойкости, уходе
    end
    A->>A: ранжирование, сборка контекста
    A->>L: системный промпт + контекст + вопрос
    L-->>A: ответ со ссылками на источники
    A-->>C: ответ (стриминг)
    C-->>U: WS: ответ ассистента
```

Почему два вида поиска: числа и диапазоны (твёрдость, цена, вес) надёжно ищутся SQL-запросом в gems, а смысловые вопросы («что подойдёт для повседневной носки») — векторным поиском. LLM получает и то, и другое и не выдумывает характеристики, которых нет в контексте.

### Переключение AI ↔ оператор в поддержке

У диалога поддержки есть поле `handler`: `ai` или `operator`. По умолчанию отвечает AI. Пользователь может нажать «позвать оператора», а AI может сам передать диалог, если не уверен в ответе. Тогда `handler` становится `operator` и публикуется `support.operator_requested`. Оператор может вернуть диалог AI.

---

## Структура БД

Связи между базами разных сервисов не оформляются внешними ключами: `buyer_id` в gems — это просто UUID пользователя из users. Целостность поддерживается событиями (например, `user.blocked`).

Во всех таблицах первичный ключ — `uuid`. У изменяемых сущностей есть `created_at` и `updated_at`, их проставляет база.

### users

```mermaid
erDiagram
    users ||--o{ refresh_sessions : "сессии"
    users ||--o{ complaints : "жалобы на пользователя"
    users ||--o{ complaints : "подал жалобу"

    users {
        uuid id PK
        string phone UK
        string full_name
        string company_name
        string city
        string role "user | moderator | admin"
        string status "pending | active | rejected | blocked"
        string two_factor_method "sms | totp"
        string totp_secret_encrypted "nullable"
        boolean requires_prepayment
        text admin_note "nullable"
        timestamptz created_at
        timestamptz updated_at
    }

    refresh_sessions {
        uuid id PK
        uuid user_id FK
        string token_hash UK
        string user_agent
        timestamptz expires_at
        timestamptz revoked_at "nullable"
        timestamptz created_at
    }

    complaints {
        uuid id PK
        uuid author_id FK
        uuid target_user_id FK
        text reason
        string status "open | resolved | rejected"
        timestamptz created_at
    }
```

SMS-коды и счётчики попыток живут в Redis с TTL, а не в таблице.

### gems

```mermaid
erDiagram
    gem_types ||--o{ gem_colors : ""
    gem_types ||--o{ gem_treatments : ""
    gem_types ||--o{ gem_requests : ""
    shapes ||--o{ gem_requests : ""
    gem_colors ||--o{ gem_requests : ""
    gem_treatments ||--o{ gem_requests : ""
    gem_requests ||--o{ offers : ""
    offers ||--o{ offer_files : ""

    gem_types {
        uuid id PK
        string name UK
        numeric mohs_hardness "1..10, nullable"
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }

    gem_colors {
        uuid id PK
        uuid gem_type_id FK
        string name "UK вместе с gem_type_id"
    }

    gem_treatments {
        uuid id PK
        uuid gem_type_id FK
        string name "UK вместе с gem_type_id"
    }

    shapes {
        uuid id PK
        string name UK
        string icon_url "nullable"
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }

    gem_requests {
        uuid id PK
        uuid buyer_id "пользователь из users"
        uuid gem_type_id FK
        uuid shape_id FK "nullable"
        uuid color_id FK "nullable"
        uuid treatment_id FK "nullable"
        string origin "nullable"
        string quantity_type "single | pair | layout | parcel"
        numeric weight_from
        numeric weight_to
        numeric length_from "мм, nullable"
        numeric length_to
        numeric width_from
        numeric width_to
        numeric depth_from
        numeric depth_to
        string clarity "nullable"
        boolean certificate_required
        string price_type "per_carat | total"
        numeric price_from
        numeric price_to
        string city
        boolean hide_profile
        string status "active | closed | expired | blocked"
        timestamptz expires_at
        timestamptz created_at
        timestamptz updated_at
    }

    offers {
        uuid id PK
        uuid request_id FK
        uuid seller_id "пользователь из users"
        numeric weight
        numeric length
        numeric width
        numeric depth
        string price_type "per_carat | total"
        numeric price
        string certificate_lab "nullable"
        string certificate_number "nullable"
        text comment "nullable"
        string status "sent | accepted | rejected | withdrawn"
        timestamptz created_at
        timestamptz updated_at
    }

    offer_files {
        uuid id PK
        uuid offer_id FK
        string kind "photo | certificate"
        string storage_key "ключ объекта в S3"
        string content_type
        int size_bytes
        timestamptz created_at
    }

    static_pages {
        uuid id PK
        string slug UK
        string title
        text content
        boolean is_published
        timestamptz updated_at
    }

    outbox {
        uuid id PK
        string event_type
        jsonb payload
        timestamptz created_at
        timestamptz published_at "nullable"
    }
```

Ключевые ограничения и индексы:

- `offers`: уникальная пара `(request_id, seller_id)`, один продавец — один оффер на заявку.
- `gem_requests`: `CHECK (weight_from <= weight_to)` и аналогично для размеров и цены.
- `gem_requests`: составной индекс `(status, gem_type_id, expires_at)` под ленту продавца «активные заявки по виду камня».

#### Ручки заявок

| Метод | URL | Кто | Правило |
|---|---|---|---|
| POST | `/api/v1/requests` | активный пользователь | `buyer_id` из токена, `expires_at = now + duration_days` |
| GET | `/api/v1/requests/my` | активный пользователь | свои заявки любого статуса, фильтр `status`, пагинация |
| GET | `/api/v1/requests/feed` | активный пользователь | лента продавца, см. ниже |
| GET | `/api/v1/requests/{id}` | активный пользователь | владелец видит всегда, остальные только `active`, иначе 404 |
| PATCH | `/api/v1/requests/{id}` | владелец | только открытая заявка (409), диапазоны проверяются с учётом сохранённых значений (422) |
| POST | `/api/v1/requests/{id}/close` | владелец | только открытая заявка (409) |

Если `hide_profile = true`, всем, кроме владельца, `buyer_id` отдаётся как `null`.

#### Лента продавца

Продавец описывает свой камень, лента показывает заявки, в которые он подходит:

- только `status = 'active'` и `expires_at > now()`: шедулер мог ещё не перевести заявку в `expired`;
- без своих заявок;
- точные фильтры: вид, форма, цвет, облагораживание, тип количества, нужен ли сертификат, город без учёта регистра;
- диапазоны веса и цены: заявка подходит, если её диапазон **пересекается** с диапазоном продавца. `NULL` в заявке означает «граница не важна»:

```sql
(weight_from IS NULL OR weight_from <= :weight_max)
AND (weight_to IS NULL OR weight_to >= :weight_min)
```

- цена фильтруется только вместе с `price_type`: цену за карат и за камень сравнивать нельзя;
- сортировки `newest`, `expiring_soon`, `budget_desc` (заявки без бюджета в конце); второй ключ `id`, чтобы страницы не пересекались. `budget_desc` требует `price_type`, иначе 422: бюджет за карат и за камень на одной шкале сравнивать нельзя;
- ответ: `{"items": [...], "total", "limit", "offset"}`, `limit` не больше 100.
- Внешние ключи на справочники — `RESTRICT`: используемый вид камня нельзя удалить, его выключают через `is_active = false`.
- `outbox`: частичный индекс по `created_at WHERE published_at IS NULL`.

### chat

```mermaid
erDiagram
    conversations ||--o{ messages : ""
    messages ||--o{ message_attachments : ""

    conversations {
        uuid id PK
        string kind "deal | support"
        uuid request_id "для deal, из gems"
        uuid offer_id "для deal, из gems"
        uuid buyer_id "для deal"
        uuid seller_id "для deal"
        uuid user_id "для support"
        string handler "ai | operator, для support"
        uuid operator_id "nullable"
        string status "open | closed"
        timestamptz last_message_at
        timestamptz created_at
    }

    messages {
        uuid id PK
        uuid conversation_id FK
        string sender_type "user | operator | ai | system"
        uuid sender_id "nullable для ai и system"
        text body
        timestamptz read_at "nullable"
        timestamptz created_at
    }

    message_attachments {
        uuid id PK
        uuid message_id FK
        string storage_key
        string content_type
    }
```

Тикеты поддержки из админки — это диалоги с `kind = support`. Индекс `(conversation_id, created_at)` нужен для подгрузки истории страницами.

### ai-consultant

```mermaid
erDiagram
    knowledge_documents {
        uuid id PK
        string title
        string source_type "article | certificate | care_guide | dictionary"
        string storage_key "nullable, файл в S3"
        string content_hash
        string index_status "pending | indexed | failed"
        timestamptz indexed_at "nullable"
        timestamptz created_at
    }
```

`content_hash` позволяет не переиндексировать документ, если он не изменился. Сами векторы и фрагменты хранятся в Qdrant с `document_id` в payload.

---

## Устройство сервиса изнутри

Все Python-сервисы устроены одинаково:

```mermaid
flowchart LR
    router["api/<br/>роутеры: HTTP, коды ответов"] --> service["services/<br/>бизнес-правила, транзакции"]
    service --> repository["repositories/<br/>запросы к БД"]
    repository --> model["models/<br/>SQLAlchemy"]
    router -.-> schema["schemas/<br/>Pydantic: вход и выход"]
    deps["api/deps.py<br/>сборка зависимостей"] -.-> router
```

- **Роутер** знает только HTTP: принимает схему, вызывает сервис, превращает результат в схему ответа.
- **Сервис** проверяет бизнес-правила, делает `commit`, бросает доменные ошибки (`NotFoundError`, `ConflictError`, `ForbiddenError`, `UnprocessableEntityError`). Про HTTP ничего не знает.
- **Репозиторий** содержит только запросы.
- **`api/errors.py`** превращает доменные ошибки в HTTP-коды: 401, 403, 404, 409, 422.
- **`api/deps.py`** собирает цепочку `сессия → репозиторий → сервис` через `Depends`. Внутри запроса сессия одна на всех.

Стек: Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 (async) + asyncpg, Alembic, pytest. Качество: ruff, mypy strict, bandit, radon/xenon, pre-commit.

---

## Структура репозитория

```
docs/
  architecture.md
services/
  gems/                 FastAPI-сервис, свои pyproject, миграции, тесты, Dockerfile
  users/
  chat/
  ai_consultant/
  notifications/
libs/
  common/               общий код: проверка JWT, схема событий, клиент RabbitMQ
deploy/
  traefik/
docker-compose.yml      локальный запуск всего проекта
.github/workflows/      CI/CD
```

---

## Деплой и CI/CD

```mermaid
flowchart LR
    pr["Pull request в main"] --> ci["GitHub Actions<br/>lint, mypy, tests<br/>только изменённых сервисов"]
    ci --> merge["merge в main"]
    merge --> build["сборка Docker-образов"]
    build --> registry[("GHCR")]
    registry --> deploy["SSH на сервер:<br/>docker compose pull && up -d"]
    deploy --> server["Выделенный сервер<br/>Traefik + Let's Encrypt"]
```

- CI запускает проверки только для сервисов, файлы которых изменились (`paths` в workflow).
- Тесты идут против PostgreSQL, поднятого как service container в GitHub Actions.
- Миграции применяются при старте контейнера (`alembic upgrade head`).
- Секреты (пароли БД, ключи JWT, токены SMS и LLM) лежат в GitHub Secrets и в `.env` на сервере, в репозиторий не попадают.

---

## План разработки

Статусы: ✅ сделано · 🔄 в работе · ⬜ не начато

### Этап 0. Каркас ✅
- ✅ Poetry, ruff, mypy, bandit, radon/xenon, pre-commit
- ✅ docker-compose с PostgreSQL, Dockerfile
- ✅ конфиг, async-сессия SQLAlchemy, Alembic, `/health`
- ✅ monorepo: сервис `services/gems`

### Этап 1. gems: справочники ✅
- ✅ модели и миграция: виды камней, цвета, облагораживание, формы
- ✅ Pydantic-схемы с валидацией
- ✅ репозитории, сервисы, CRUD-ручки, обработка 404 и 409
- ✅ тесты на отдельной тестовой БД с откатом транзакции

### Этап 2. gems: заявки и офферы 🔄
- ✅ проверка JWT в gems (`CurrentUser`, `ActiveUser`, `AdminUser`), справочники только для `admin`
- ✅ модели и миграция `gem_requests`, `offers`, `offer_files` (CHECK на диапазоны, составные ключи «цвет и обработка принадлежат камню»)
- ✅ схемы `gem_requests`: `duration_days` вместо `expires_at`, проверка диапазонов, `Page[T]` для пагинации
- ✅ создание, редактирование, закрытие заявки, «мои заявки»; проверка справочников и владельца
- ✅ лента заявок для продавцов: фильтры, пересечение диапазонов веса и цены, сортировка, пагинация
- ✅ схемы `offers`
- ⬜ создание оффера с проверками: не на свою заявку, не на закрытую или истёкшую, один оффер от продавца
- ⬜ «мои офферы» продавца, офферы на мою заявку для покупателя
- ⬜ принятие и отклонение оффера (`SELECT ... FOR UPDATE`), отзыв оффера продавцом
- ⬜ в ленте: счётчик офферов и флаг «я уже откликнулся»
- ✅ тесты на правила заявок и на фильтры ленты; ⬜ тесты офферов

### Этап 3. users: аутентификация и роли
- ⬜ сервис `services/users`, модели, миграции
- ⬜ регистрация по телефону, вход по SMS-коду (Redis, TTL, лимит попыток)
- ⬜ TOTP: подключение (секрет и QR-код), подтверждение, вход со вторым фактором
- ⬜ JWT RS256, refresh с ротацией, выход, JWKS
- ⬜ роли и проверка прав в `libs/common`, подключение к gems вместо `X-User-Id`
- ⬜ модерация регистраций, блокировки, жалобы, заметки админа

### Этап 4. Брокер, планировщик, уведомления
- ⬜ RabbitMQ в docker-compose, общий клиент и схема событий в `libs/common`
- ⬜ transactional outbox в gems и users
- ⬜ планировщик: истечение заявок, отправка outbox
- ⬜ сервис notifications: SMS-провайдер (в разработке — заглушка в лог)

### Этап 5. Файлы (S3)
- ⬜ MinIO в docker-compose
- ⬜ загрузка фото и сертификатов к офферам через presigned URL
- ⬜ иконки форм в админке

### Этап 6. Чат
- ⬜ сервис `services/chat`, модели, миграции
- ⬜ WebSocket с аутентификацией по JWT, Redis pub/sub между инстансами
- ⬜ диалог покупатель↔продавец по событию `offer.created`
- ⬜ история сообщений с пагинацией, отметки о прочтении
- ⬜ чат поддержки: переключение AI ↔ оператор, рабочее место оператора

### Этап 7. AI-консультант
- ⬜ сервис `services/ai_consultant`, Qdrant в docker-compose
- ⬜ индексатор: события и документы → фрагменты → эмбеддинги → Qdrant
- ⬜ разбор запроса в структурированные фильтры через LLM
- ⬜ гибридный поиск: gems API + Qdrant, сборка контекста
- ⬜ ответ LLM со ссылками на источники, стриминг в chat
- ⬜ набор эталонных вопросов для проверки качества ответов

### Этап 8. Админка и статистика
- ⬜ статические страницы
- ⬜ статистика: заявки, офферы, конверсия по видам камней (сложные SQL-запросы с агрегатами и оконными функциями)

### Этап 9. CI/CD и деплой
- ⬜ GitHub Actions: проверки по изменённым сервисам
- ⬜ сборка и публикация образов в GHCR
- ⬜ продакшен-compose с Traefik и HTTPS, деплой на сервер по SSH
