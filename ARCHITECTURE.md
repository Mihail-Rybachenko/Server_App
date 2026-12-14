# Архитектура Event Ticketing API

Точка входа [cmd/app/main.py](cmd/app/main.py) загружает конфигурацию, создаёт сервисы и подключает маршруты FastAPI. [Контракт OpenAPI](openapi.yaml) описывает операции этой версии.

```mermaid
flowchart LR
    Client[Клиент] -->|HTTP| API[FastAPI]
    API --> Service[Сервисы]
    Service --> Repo[Репозитории]
    Repo -->|psycopg| DB[(PostgreSQL 16)]
    Migrate[golang-migrate] -->|SQL| DB
```

## Запуск и данные

Docker Compose запускает PostgreSQL и ждёт успешной проверки `pg_isready`. Затем `migrate` применяет [SQL-миграции](migrations/). После их успешного завершения стартует `app`. Схема версионируется в `schema_migrations`, данные хранятся в томе `pgdata`.

[Пул соединений](internal/repository/database.py) ограничивает число подключений параметром `DB_MAX_CONNS`. Маршрут проверки состояния выполняет `SELECT 1` через пул.

## Разделение ответственности

- [Контроллеры](internal/controller/) принимают запросы и формируют HTTP-ответы.
- [Сервисы](internal/service/) выполняют операции приложения. [Предметная модель](internal/domain/) содержит сущности и ошибки.
- [Репозитории](internal/repository/postgres/) выполняют SQL с параметрами. Интерфейсы основных сущностей определены в [interfaces.py](internal/repository/interfaces.py).

[DTO](internal/controller/dto.py) проверяют формат полей. Сервис проверяет бизнес-правила, а PostgreSQL обеспечивает целостность связей. [Обработчик ошибок](internal/controller/errors.py) возвращает клиенту код, сообщение и идентификатор запроса без стека вызовов.

## Доступ

Пароли хранятся в виде хешей Argon2id. Сервер проверяет подпись и срок действия JWT, затем сверяет роль с записью пользователя. Идентификатор владельца берётся из проверенного токена. Администратор управляет площадками и имеет доступ к чужим мероприятиям.

Сайт и Swagger хранят токены в памяти вкладки. При обмене refresh-токена сервер заменяет его хеш в `sessions`. Выход отзывает текущий сеанс. Срок сеанса ограничен семью днями. Ограничения на IP действуют в пределах одного процесса — 180 запросов за минуту, из них до 10 на вход и регистрацию суммарно.

## Покупка билета

1. [Сервис продажи](internal/service/sales.py) открывает транзакцию. [Репозиторий](internal/repository/postgres/sales.py) читает событие с блокировкой `FOR SHARE`.
2. Продажа доступна для опубликованного события до его начала. Место должно принадлежать площадке события. Цена копируется из записи события.
3. Частичный уникальный индекс запрещает второй активный билет на ту же пару `(event_id, seat_id)`. При конфликте API отвечает `409`.
4. При отмене события триггер переводит его билеты в состояние `cancelled`. Записи сохраняются для истории.

## Диагностика

Журнал HTTP-запросов содержит метод, шаблон пути, статус, длительность и идентификаторы запроса и пользователя. Для действий администратора над площадками, местами, событиями и билетами триггеры записывают предыдущее и новое состояние в `admin_audit` в той же транзакции. Поле `request_id` связывает изменение с журналом запросов.

## Модель данных

Площадка содержит места и принимает мероприятия. Каждое мероприятие связано с организатором. Билет фиксирует покупателя, событие, место и цену на момент покупки.

[Исходник ER-диаграммы](docs/diagrams/erd.mmd)

```mermaid
erDiagram
    USERS ||--o{ EVENTS : "организует"
    USERS ||--o{ TICKETS : "покупает"
    VENUES ||--o{ SEATS : "содержит"
    VENUES ||--o{ EVENTS : "принимает"
    EVENTS ||--o{ TICKETS : "продаёт"
    SEATS ||--o{ TICKETS : "занимается"

    USERS ||--o{ SESSIONS : "открывает"
    SESSIONS {
        uuid id PK
        uuid user_id FK
        string role
        bytea digest UK
        timestamp expires_at
    }
    ADMIN_AUDIT {
        bigint id PK
        timestamp created_at
        uuid actor_id
        uuid request_id
        string action
        string resource
        uuid resource_id
        jsonb before_data
        jsonb after_data
    }
    USERS {
        uuid id PK
        string email UK
        string password_hash
        string full_name
        string role "user, organizer, admin"
        timestamp created_at
    }

    VENUES {
        uuid id PK
        string name UK
        string address
        timestamp created_at
    }

    SEATS {
        uuid id PK
        uuid venue_id FK
        string row_label
        int seat_number
    }

    EVENTS {
        uuid id PK
        uuid venue_id FK
        uuid organizer_id FK
        string title
        string description
        timestamp starts_at
        timestamp ends_at
        decimal price
        string status "draft, published, cancelled, finished"
        timestamp created_at
    }

    TICKETS {
        uuid id PK
        uuid event_id FK
        uuid seat_id FK
        uuid user_id FK
        decimal price_paid
        string status "reserved, paid, cancelled"
        timestamp created_at
    }
```
