from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from internal.controller.dto import (
    RefreshRequest, AuthResponse, ErrorResponse, LoginRequest, RegisterRequest, UserResponse,
)
from internal.domain.errors import ForbiddenError, UnauthorizedError
from internal.repository.database import audit_context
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


async def audited_actor(request: Request, actor: Annotated[Actor, Depends(get_current_actor)]):
    if actor.role == "admin" and request.method in {"POST", "PUT", "DELETE", "PATCH"}:
        token = audit_context.set((str(actor.user_id), getattr(request.state, "request_id", None) or str(uuid4())))
        try:
            yield actor
        finally:
            audit_context.reset(token)
    else:
        yield actor


def require_admin(actor: Annotated[Actor, Depends(audited_actor)]) -> Actor:
    if actor.role != "admin":
        raise ForbiddenError("administrator role required")
    return actor


CurrentActor = Annotated[Actor, Depends(audited_actor)]
AdminActor = Annotated[Actor, Depends(require_admin)]


def create_auth_router(service: AuthService) -> APIRouter:
    router = APIRouter(prefix="/api/v1/auth", tags=["Auth"], responses={
        status: {"model": ErrorResponse} for status in (400, 401, 409, 500)
    })

    from internal.controller.limits import RateLimit
    entry = [Depends(RateLimit(10))]

    @router.post("/register", dependencies=entry, response_model=UserResponse, status_code=201)
    def register(body: RegisterRequest):
        user = service.register(str(body.email), body.password.get_secret_value(), body.full_name)
        return UserResponse.model_validate(user)

    @router.post("/login", dependencies=entry, response_model=AuthResponse)
    def login(body: LoginRequest, response: Response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"
        token, refresh = service.login(str(body.email), body.password.get_secret_value())
        return AuthResponse(access_token=token, refresh_token=refresh, expires_in=service.tokens.ttl)

    @router.post("/refresh", response_model=AuthResponse)
    def refresh_session(body: RefreshRequest, response: Response):
        response.headers["Cache-Control"] = "no-store"
        token, refresh = service.refresh(body.refresh_token.get_secret_value())
        return AuthResponse(access_token=token, refresh_token=refresh, expires_in=service.tokens.ttl)

    @router.post("/logout", status_code=204)
    def logout(body: RefreshRequest):
        service.logout(body.refresh_token.get_secret_value())
        return Response(status_code=204)

    @router.get("/me", response_model=UserResponse)
    def me(actor: CurrentActor, response: Response):
        response.headers["Cache-Control"] = "no-store"
        return UserResponse.model_validate(service.profile(actor))

    return router
