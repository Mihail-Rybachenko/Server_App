from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AwareDatetime, BaseModel, ConfigDict, EmailStr, Field, SecretStr, StringConstraints,
    ValidationInfo, field_serializer, field_validator,
)
from pydantic_core import PydanticCustomError


VenueName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]
Address = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
EventTitle = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class VenueRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: VenueName
    address: Address


class VenueResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    name: str
    address: str
    created_at: datetime


class CreateEventRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    venue_id: UUID
    title: EventTitle
    starts_at: AwareDatetime
    ends_at: AwareDatetime | None = None
    price: Decimal = Field(
        ge=0, lt=100000000, max_digits=10, decimal_places=2, allow_inf_nan=False,
        json_schema_extra={"minimum": 0, "exclusiveMaximum": 100000000, "multipleOf": 0.01},
    )
    description: str | None = None

    @field_validator("price", mode="before", json_schema_input_type=float)
    @classmethod
    def numeric_price(cls, value):
        if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
            raise PydanticCustomError("body_type_error", "must be a JSON number")
        return value

    @field_validator("starts_at", "ends_at", mode="before")
    @classmethod
    def datetime_text(cls, value):
        if value is not None and not isinstance(value, (str, datetime)):
            raise PydanticCustomError("body_type_error", "must be an ISO 8601 date-time string")
        return value

    @field_validator("ends_at")
    @classmethod
    def valid_period(cls, value: datetime | None, info: ValidationInfo):
        start = info.data.get("starts_at")
        if value is not None and start is not None and value <= start:
            raise PydanticCustomError("invalid_period", "must be later than starts_at")
        return value


class EventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    venue_id: UUID
    organizer_id: UUID
    title: str
    description: str | None
    starts_at: datetime
    ends_at: datetime | None = None
    price: Decimal
    status: Literal["draft", "published", "cancelled", "finished"]
    created_at: datetime

    @field_serializer("price", return_type=float)
    def serialize_price(self, value: Decimal) -> float:
        # Money is calculated with Decimal; the existing API contract uses a JSON number.
        return float(value)


class FieldIssue(BaseModel):
    field: str
    issue: str


class ErrorBody(BaseModel):
    code: str
    message: str
    details: list[FieldIssue] = Field(default_factory=list)
    requestId: UUID
    timestamp: datetime


class Error(BaseModel):
    error: ErrorBody


ErrorResponse = Error


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr = Field(max_length=255)
    password: SecretStr = Field(min_length=8, max_length=128)
    full_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]

    @field_validator("password")
    @classmethod
    def not_blank(cls, value: SecretStr):
        if not value.get_secret_value().strip():
            raise PydanticCustomError("blank_password", "password must not be blank")
        return value


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr = Field(max_length=255)
    password: SecretStr = Field(min_length=1, max_length=128)


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    email: str
    full_name: str
    role: Literal["user", "organizer", "admin"]
    created_at: datetime


class RefreshRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    refresh_token: SecretStr = Field(min_length=1, max_length=128)


class AuthResponse(BaseModel):
    refresh_token: str | None = None
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
