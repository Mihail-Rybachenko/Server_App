# Event Ticketing API

Слой доступа к данным сервиса мероприятий. Репозитории работают с пользователями, площадками и событиями в PostgreSQL. Их операции проверяются интеграционными тестами. По HTTP доступна проверка состояния.

[Готовое приложение](https://github.com/Mihail-Rybachenko/Server_App/tree/lab10) · [Архитектура](ARCHITECTURE.md) · [Спецификация API](openapi.yaml)

## Запуск

Понадобятся Docker с Compose v2 и PowerShell. Все команды выполняются из корня проекта. При первом запуске создайте файл настроек.

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

В `.env` замените `DB_PASSWORD` на случайный пароль из латинских букв и цифр до создания базы. Храните файл только локально.

```powershell
docker compose up --build -d
docker compose ps -a
```

[Swagger UI](http://127.0.0.1:8080/docs) · [Состояние сервиса](http://127.0.0.1:8080/api/v1/health)

Порт приложения задаёт `HTTP_PORT` (по умолчанию `8080`). Для подключения к PostgreSQL с компьютера используйте `127.0.0.1` и `DB_HOST_PORT` (по умолчанию `5433`). Внутри Compose приложение подключается к `db:5432`. При смене ветки используйте отдельный проект Compose и том, если версии схемы различаются.

## Диагностика и остановка

Контейнер `migrate` завершается с кодом `0` после применения миграций. При доступной базе `GET /api/v1/health` отвечает `200`, при потере соединения — `503`.

```powershell
docker compose logs --tail 30 app
docker compose down
```

Обычная остановка сохраняет данные в томе `pgdata`.

## Тесты

Нужны Python 3.11 или новее, Docker и заполненный `.env`. Скрипт создаёт отдельную базу, применяет миграции и запускает pytest. Данные в тестовой базе очищаются. Для `DB_TEST_NAME` используйте отдельное имя с окончанием `_test`.

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\scripts\run-tests.ps1
```
