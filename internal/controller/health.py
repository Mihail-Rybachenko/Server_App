from dataclasses import asdict
from typing import Literal

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field

from internal.service.health import HealthService


class HealthResponse(BaseModel):
    status: Literal["UP", "DOWN"]
    db: Literal["UP", "DOWN"]
    app: str
    version: str
    environment: str
    uptime: float = Field(ge=0, description="Время работы приложения в секундах")


def create_health_router(service: HealthService) -> APIRouter:
    router = APIRouter(prefix="/api/v1", tags=["Health"])

    @router.get(
        "/health",
        response_model=HealthResponse,
        responses={503: {"model": HealthResponse}},
        summary="Проверка работоспособности сервиса",
    )
    def health(response: Response) -> HealthResponse:
        health_status = service.get_status()
        if health_status.db == "DOWN":
            response.status_code = 503
        return HealthResponse(**asdict(health_status))

    return router
