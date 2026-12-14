from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from internal.controller.dto import (
    AuthResponse, ErrorResponse, LoginRequest, RegisterRequest, UserResponse,
)
from internal.domain.errors import ForbiddenError, UnauthorizedError
from internal.domain.models import Actor
from internal.service.auth import AuthService


bearer = HTTPBearer(auto_error=False, scheme_name="bearerAuth", bearerFormat="JWT")


def get_current_actor(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> Actor:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise UnauthorizedError("authentication required")
    actor = request.app.state.auth_service.authenticate(credentials.credentials)
    request.state.actor = actor
    return actor


def require_admin(actor: Annotated[Actor, Depends(get_current_actor)]) -> Actor:
    if actor.role != "admin":
        raise ForbiddenError("administrator role required")
    return actor


CurrentActor = Annotated[Actor, Depends(get_current_actor)]
AdminActor = Annotated[Actor, Depends(require_admin)]


def create_auth_router(service: AuthService) -> APIRouter:
    router = APIRouter(prefix="/api/v1/auth", tags=["Auth"], responses={
        status: {"model": ErrorResponse} for status in (400, 401, 409, 500)
    })

    @router.post("/register", response_model=UserResponse, status_code=201)
    def register(body: RegisterRequest):
        user = service.register(str(body.email), body.password.get_secret_value(), body.full_name)
        return UserResponse.model_validate(user)

    @router.post("/login", response_model=AuthResponse)
    def login(body: LoginRequest, response: Response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"
        token = service.login(str(body.email), body.password.get_secret_value())
        return AuthResponse(access_token=token, token_type="bearer", expires_in=service.tokens.ttl)

    return router
