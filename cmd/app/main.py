from pathlib import Path
import sys
from contextlib import asynccontextmanager
from datetime import UTC, datetime

# Позволяет запускать файл напрямую: python cmd/app/main.py.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import uvicorn
from fastapi import FastAPI, Depends
from internal.controller.sales import sales_router
from internal.service.sales import SalesService
from internal.repository.postgres.sales import SalesRepository
from internal.controller.limits import RateLimit
from internal.repository.postgres.sessions import Sessions
from internal.controller.dto import ErrorResponse

from internal.config.settings import Settings
from internal.controller.health import create_health_router
from internal.controller.api import create_api_router
from internal.controller.errors import install_error_handlers
from internal.controller.middleware import configure_request_logging
from internal.controller.auth import create_auth_router
from internal.controller.docs import install_docs_ui
from internal.controller.site import install_site
from internal.repository.database import DatabasePool
from internal.repository.interfaces import RepositoryRegistry
from internal.repository.postgres.event_repository import PostgresEventRepository
from internal.repository.postgres.user_repository import PostgresUserRepository
from internal.repository.postgres.venue_repository import PostgresVenueRepository
from internal.service.health import HealthService
from internal.service.events import EventService
from internal.service.venues import VenueService
from internal.service.auth import AuthService, TokenManager


def create_app(settings: Settings | None = None) -> FastAPI:
    """Composition root: load configuration and connect the layers."""
    settings = settings if settings is not None else Settings()
    database = DatabasePool(settings.database_dsn, settings.db_max_conns)
    repositories = RepositoryRegistry(
        users=PostgresUserRepository(database),
        venues=PostgresVenueRepository(database),
        events=PostgresEventRepository(database),
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        configure_request_logging()
        database.connect()
        try:
            yield
        finally:
            database.close()

    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="Защищённый API управления площадками и мероприятиями. JWT, PostgreSQL и диагностика.",
        servers=[{"url": "/", "description": "Текущий сервер"}],
        docs_url=None,
        lifespan=lifespan,
        dependencies=[Depends(RateLimit(180))],
        responses={429: {"model": ErrorResponse}},
    )
    application.state.settings = settings
    application.state.repositories = repositories
    auth_service = AuthService(
        repositories.users,
        TokenManager(settings.jwt_secret.get_secret_value(), settings.jwt_ttl),
        sessions=Sessions(database),
    )
    application.state.auth_service = auth_service
    application.include_router(create_auth_router(auth_service))
    venue_service = VenueService(repositories.venues)
    event_service = EventService(
        repositories.events, repositories.venues, repositories.users,
        clock=lambda: datetime.now(UTC),
    )
    install_error_handlers(application)
    application.include_router(create_api_router(venue_service, event_service))
    application.include_router(sales_router(SalesService(SalesRepository(database), event_service)))
    health_service = HealthService(
        app_name=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        database=database,
    )
    application.include_router(create_health_router(health_service))
    install_docs_ui(application)
    install_site(application)
    return application


if __name__ == "__main__":
    app = create_app()
    server_settings = app.state.settings
    uvicorn.run(app, host=server_settings.http_host, port=server_settings.http_port,
                access_log=False)
