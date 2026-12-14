from datetime import datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from internal.controller.auth import AdminActor, CurrentActor
from internal.controller.dto import ErrorResponse, EventResponse
from internal.controller.pages import decode_cursor, page


class SeatRow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    row_label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10)]
    count: int = Field(ge=1, le=200, strict=True)


class Seat(BaseModel):
    id: UUID
    row_label: str
    seat_number: int


class Purchase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    seat_id: UUID


class Ticket(BaseModel):
    id: UUID
    event_id: UUID
    seat_id: UUID
    price_paid: Decimal
    status: str
    created_at: datetime


class MyTicket(Ticket):
    title: str
    starts_at: datetime
    venue: str
    row_label: str
    seat_number: int


class AuditRecord(BaseModel):
    id: int
    created_at: datetime
    actor_id: UUID
    request_id: UUID
    action: str
    resource: str
    resource_id: UUID
    before_data: dict | None
    after_data: dict | None


Limit = Annotated[int, Query(ge=1, le=100)]
admin = {"x-required-role": "admin"}


def sales_router(service):
    router = APIRouter(prefix="/api/v1", tags=["Tickets"], responses={
        code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409, 500)
    })

    @router.post("/venues/{venue_id}/seats", status_code=201, openapi_extra=admin)
    def add_row(venue_id: UUID, body: SeatRow, actor: AdminActor) -> list[Seat]:
        return service.add_row(actor, venue_id, body.row_label, body.count)

    @router.post("/events/{event_id}/publish")
    def publish(event_id: UUID, actor: CurrentActor) -> EventResponse:
        return service.publish(actor, event_id)

    @router.get("/catalog")
    def catalog(actor: CurrentActor, response: Response, limit: Limit = 20,
                cursor: str | None = None) -> list[EventResponse]:
        rows = service.catalog(limit, decode_cursor(cursor))
        return page(response, [EventResponse(**row) for row in rows], limit)

    @router.get("/events/{event_id}/seats")
    def available(event_id: UUID, actor: CurrentActor) -> list[Seat]:
        return service.available(event_id)

    @router.post("/events/{event_id}/tickets", status_code=201)
    def purchase(event_id: UUID, body: Purchase, actor: CurrentActor) -> Ticket:
        return service.buy(actor, event_id, body.seat_id)

    @router.get("/tickets")
    def tickets(actor: CurrentActor, response: Response, limit: Limit = 20,
                cursor: str | None = None) -> list[MyTicket]:
        rows = service.tickets(actor, limit, decode_cursor(cursor))
        return page(response, [MyTicket(**row) for row in rows], limit)

    @router.get("/admin/audit", openapi_extra=admin, tags=["Admin"])
    def audit(actor: AdminActor, limit: Limit = 20,
              before: Annotated[int, Query(gt=0, le=2**63-1)] = 2**63-1) -> list[AuditRecord]:
        return service.audit(actor, limit, before)

    return router
