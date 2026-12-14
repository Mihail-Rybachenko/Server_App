from dataclasses import asdict
from typing import Literal

from fastapi import APIRouter, Response, status
from pydantic import BaseModel, Field

from internal.service.health import HealthService


class HealthResponse(BaseModel):
    status: Literal["pass", "unavailable"]
    db: Literal["up", "down"]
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
        if health_status.db == "down":
            response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return HealthResponse(**asdict(health_status))

    return router
