# Event Ticketing API

Минимальный HTTP-сервер на FastAPI для проверки конфигурации и доступности приложения. Для запуска достаточно Python 3.11 или новее.

[Готовое приложение](https://github.com/Mihail-Rybachenko/Server_App/tree/lab10) · [Архитектура](ARCHITECTURE.md) · [Спецификация API](openapi.yaml)

## Запуск в PowerShell

В корне проекта выполните команды ниже. Настройки из окружения имеют приоритет над `.env`.

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
.\.venv\Scripts\python.exe cmd/app/main.py
```

Откройте [Swagger UI](http://127.0.0.1:8000/docs) или [проверку состояния](http://127.0.0.1:8000/api/v1/health). Сервер возвращает `200 OK`, название, версию, окружение и время работы в секундах. Порт задаёт `HTTP_PORT` в `.env`. Остановка — `Ctrl+C`.
