# Архитектура Event Ticketing API

Точка входа [cmd/app/main.py](cmd/app/main.py) загружает конфигурацию, создаёт сервисы и подключает маршруты FastAPI. [Контракт OpenAPI](openapi.yaml) описывает операции этой версии.

```mermaid
flowchart LR
    Client[HTTP-клиент] --> Controller[FastAPI] --> Service[HealthService]
    Settings[Настройки окружения] --> Service
```

`GET /api/v1/health` сообщает имя, версию, окружение и время работы процесса. Сервис использует монотонный таймер. База данных для этого запроса не требуется.

[Проектная модель данных](docs/diagrams/erd.mmd) описывает будущие связи между пользователями, событиями, площадками, местами и билетами.
