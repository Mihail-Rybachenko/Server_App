# Event Ticketing API

REST API для управления площадками и мероприятиями. Вход по электронной почте и паролю выдаёт JWT. Права на операции зависят от роли и владельца мероприятия.

[Готовое приложение](https://github.com/Mihail-Rybachenko/Server_App/tree/lab10) · [Архитектура](ARCHITECTURE.md) · [Спецификация API](openapi.yaml)

## Запуск

Понадобятся Docker с Compose v2 и PowerShell. Все команды выполняются из корня проекта. Скрипт создаёт `.env` со случайными паролем PostgreSQL и ключом JWT. Существующий файл он сохраняет. Если вы переходите с версии без авторизации, добавьте в `.env` случайный `JWT_SECRET` длиной от 32 символов.

```powershell
.\scripts\init-env.ps1
docker compose up --build -d
docker compose ps -a
```

[Swagger UI](http://127.0.0.1:8080/docs) · [Состояние сервиса](http://127.0.0.1:8080/api/v1/health)

Порт приложения задаёт `HTTP_PORT` (по умолчанию `8080`). Для подключения к PostgreSQL с компьютера используйте `127.0.0.1` и `DB_HOST_PORT` (по умолчанию `5433`). Внутри Compose приложение подключается к `db:5432`. При смене ветки используйте отдельный проект Compose и том, если версии схемы различаются.

## Первый запуск и права доступа

В Swagger зарегистрируйтесь через `POST /api/v1/auth/register`, затем вызовите `POST /api/v1/auth/login`. Вставьте значение `access_token` в **Authorize**. Пользователь может просматривать площадки, создавать и отменять собственные мероприятия. Сервер определяет владельца по JWT.

Чтобы назначить первого администратора, зарегистрируйте свой аккаунт и замените `admin@example.com` в команде на его адрес. Команда использует `DB_USER` и `DB_NAME` из шаблона.

```powershell
docker compose exec db psql -U event_app -d event_ticketing -c "UPDATE users SET role='admin' WHERE email='admin@example.com' RETURNING id, role;"
```

После смены роли войдите заново. Только администратор может создавать, редактировать и удалять площадки.

## Диагностика и остановка

Контейнер `migrate` завершается с кодом `0` после применения миграций. При доступной базе `GET /api/v1/health` отвечает `200`, при потере соединения — `503`.

Для поиска ошибки в журнале используйте идентификатор из заголовка `X-Request-ID`. Он совпадает с `requestId` в теле ошибки.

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
