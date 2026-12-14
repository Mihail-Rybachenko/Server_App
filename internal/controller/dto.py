from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, field_serializer


class VenueRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    address: str


class VenueResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    name: str
    address: str
    created_at: datetime


class CreateEventRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    venue_id: UUID
    organizer_id: UUID
    title: str
    starts_at: datetime
    price: Decimal
    description: str | None = None


class EventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    venue_id: UUID
    organizer_id: UUID
    title: str
    description: str | None
    starts_at: datetime
    price: Decimal
    status: Literal["draft", "published", "cancelled", "finished"]
    created_at: datetime

    @field_serializer("price", return_type=float)
    def serialize_price(self, value: Decimal) -> float:
        # Money is calculated with Decimal; the existing API contract uses a JSON number.
        return float(value)


class ErrorResponse(BaseModel):
    code: str
    message: str
    timestamp: datetime
