# Event Ticketing API

HTTP-сервер на FastAPI в Docker-контейнере. Образ включает Python 3.11 и зависимости приложения. Локальная установка Python не требуется.

[Готовое приложение](https://github.com/Mihail-Rybachenko/Server_App/tree/lab10) · [Архитектура](ARCHITECTURE.md) · [Спецификация API](openapi.yaml)

## Запуск в Docker

Запустите Docker в режиме Linux-контейнеров. В корне проекта соберите образ и запустите сервер.

```powershell
docker build -t event-ticketing-api:lab4 .
docker run --rm -d --name event-ticketing-api -p 127.0.0.1:8080:8000 event-ticketing-api:lab4
```

Откройте [Swagger UI](http://127.0.0.1:8080/docs) или [проверку состояния](http://127.0.0.1:8080/api/v1/health). Ожидается `200 OK` и `status: pass`. Порт внутри контейнера — `8000`. Для изменения внешнего порта замените `8080` в команде запуска.

```powershell
docker logs event-ticketing-api
docker stop event-ticketing-api
```
