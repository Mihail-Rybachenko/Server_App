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
