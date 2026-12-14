from uuid import UUID
from typing import Annotated

from fastapi import APIRouter, Query, Response

from internal.controller.dto import (
    CreateEventRequest, ErrorResponse, EventResponse, VenueRequest, VenueResponse,
)
from internal.service.events import EventService
from internal.service.venues import VenueService
from internal.controller.auth import CurrentActor, AdminActor


def create_api_router(venues: VenueService, events: EventService) -> APIRouter:
    router = APIRouter(prefix="/api/v1", responses={
        code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409, 500)
    })

    @router.post("/venues", response_model=VenueResponse, status_code=201, tags=["Venues"],
                 responses={201: {"headers": {"Location": {"schema": {"type": "string"}}}}})
    def create_venue(body: VenueRequest, response: Response, actor: AdminActor):
        venue = venues.create(body.name, body.address)
        response.headers["Location"] = f"/api/v1/venues/{venue.id}"
        return VenueResponse.model_validate(venue)

    @router.get("/venues", response_model=list[VenueResponse], tags=["Venues"])
    def list_venues(actor: CurrentActor, limit: Annotated[int, Query(ge=1, le=100)] = 20,
                    offset: Annotated[int, Query(ge=0)] = 0):
        return [VenueResponse.model_validate(item) for item in venues.list(limit, offset)]

    @router.get("/venues/{venue_id}", response_model=VenueResponse, tags=["Venues"])
    def get_venue(venue_id: UUID, actor: CurrentActor):
        return VenueResponse.model_validate(venues.get(venue_id))

    @router.put("/venues/{venue_id}", response_model=VenueResponse, tags=["Venues"])
    def update_venue(venue_id: UUID, body: VenueRequest, actor: AdminActor):
        return VenueResponse.model_validate(venues.update(venue_id, body.name, body.address))

    @router.delete("/venues/{venue_id}", status_code=204, tags=["Venues"])
    def delete_venue(venue_id: UUID, actor: AdminActor):
        venues.delete(venue_id)
        return Response(status_code=204)

    @router.post("/events", response_model=EventResponse, status_code=201, tags=["Events"],
                 responses={201: {"headers": {"Location": {"schema": {"type": "string"}}}}})
    def create_event(body: CreateEventRequest, response: Response, actor: CurrentActor):
        event = events.create(**body.model_dump(), actor=actor)
        response.headers["Location"] = f"/api/v1/events/{event.id}"
        return EventResponse.model_validate(event)

    @router.get("/events/{event_id}", response_model=EventResponse, tags=["Events"])
    def get_event(event_id: UUID, actor: CurrentActor):
        return EventResponse.model_validate(events.get(event_id, actor=actor))

    @router.post("/events/{event_id}/cancel", response_model=EventResponse, tags=["Events"])
    def cancel_event(event_id: UUID, actor: CurrentActor):
        return EventResponse.model_validate(events.cancel(event_id, actor=actor))

    return router
