# Event Ticketing API

Сервис для организации мероприятий и продажи билетов с выбором места. Администратор настраивает площадку, организатор публикует событие, а покупатель получает билет в личном кабинете. Оплата моделируется без списания денег.

**[Приложение и инструкция по запуску](https://github.com/Mihail-Rybachenko/Server_App/tree/lab10)** · [Архитектура приложения](https://github.com/Mihail-Rybachenko/Server_App/blob/lab10/ARCHITECTURE.md) · [Актуальная спецификация API](https://github.com/Mihail-Rybachenko/Server_App/blob/lab10/openapi.yaml)

## Быстрый запуск

Понадобятся Git, Docker с Compose v2 и PowerShell. Чтобы получить готовое приложение, клонируйте ветку `lab10`.

```powershell
git clone --branch lab10 https://github.com/Mihail-Rybachenko/Server_App.git
cd Server_App
.\scripts\init-env.ps1
docker compose up --build -d
```

Откройте [сайт](http://127.0.0.1:8080/) или [Swagger UI](http://127.0.0.1:8080/docs). Для остановки выполните `docker compose down`.

## Исходный проект

Ветка `main` содержит [проектирование системы](ARCHITECTURE.md), [диаграммы](docs/diagrams/) и [первоначальный контракт API](openapi.yaml). Реализация на Python, FastAPI и PostgreSQL развивается в отдельных ветках.

| Версия | Возможности |
|---|---|
| [lab3](https://github.com/Mihail-Rybachenko/Server_App/tree/lab3) · [lab4](https://github.com/Mihail-Rybachenko/Server_App/tree/lab4) | HTTP-сервер и Docker-образ |
| [lab5](https://github.com/Mihail-Rybachenko/Server_App/tree/lab5) · [lab6](https://github.com/Mihail-Rybachenko/Server_App/tree/lab6) | PostgreSQL, миграции и репозитории |
| [lab7](https://github.com/Mihail-Rybachenko/Server_App/tree/lab7) · [lab8](https://github.com/Mihail-Rybachenko/Server_App/tree/lab8) | API мероприятий, проверка данных и обработка ошибок |
| [lab9](https://github.com/Mihail-Rybachenko/Server_App/tree/lab9) | Регистрация, JWT и права доступа |
| [lab10](https://github.com/Mihail-Rybachenko/Server_App/tree/lab10) | Сайт, афиша, билеты, панель администратора и аудит |
