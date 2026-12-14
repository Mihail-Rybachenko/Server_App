from collections.abc import Callable
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from internal.domain.errors import ConflictError, ForbiddenError, InvalidInputError
from internal.domain.models import Actor, Event
from internal.repository.interfaces import EventRepository, UserRepository, VenueRepository


class EventService:
    def __init__(self, events: EventRepository, venues: VenueRepository,
                 users: UserRepository, clock: Callable[[], datetime]):
        self._events, self._venues, self._users = events, venues, users
        self._clock = clock

    def create(self, venue_id: UUID, title: str,
               starts_at: datetime, price: Decimal, description: str | None = None,
               ends_at: datetime | None = None, *, actor: Actor) -> Event:
        title = title.strip()
        if not title or len(title) > 200:
            raise InvalidInputError("Название обязательно и не длиннее 200 символов")
        if starts_at.tzinfo is None or starts_at.utcoffset() is None:
            raise InvalidInputError("Укажите дату с часовым поясом")
        if starts_at <= self._clock():
            raise InvalidInputError("Мероприятие должно начинаться в будущем")
        if ends_at is not None:
            if ends_at.tzinfo is None or ends_at.utcoffset() is None or ends_at <= starts_at:
                raise InvalidInputError("Окончание с часовым поясом должно быть позже начала")
        if not price.is_finite() or price < 0 or price >= Decimal("100000000"):
            raise InvalidInputError("Цена должна быть от 0 до 99999999.99")
        if price != price.quantize(Decimal("0.01")):
            raise InvalidInputError("Цена должна содержать не более двух знаков после запятой")
        self._venues.get_by_id(venue_id)
        self._users.get_by_id(actor.user_id)
        return self._events.create(Event(
            venue_id=venue_id, organizer_id=actor.user_id, title=title,
            starts_at=starts_at, ends_at=ends_at, price=price, description=description, status="draft",
        ))

    def get(self, event_id: UUID, *, actor: Actor) -> Event:
        event = self._events.get_by_id(event_id)
        if actor.role != "admin" and event.organizer_id != actor.user_id:
            raise ForbiddenError("access denied to another user's event")
        return event

    def list(self, limit: int, offset: int, *, actor: Actor, after=None) -> list[Event]:
        return self._events.list(
            limit, offset, organizer_id=None if actor.role == "admin" else actor.user_id,
            **({"after": after} if after else {}),
        )

    def cancel(self, event_id: UUID, *, actor: Actor) -> Event:
        event = self.get(event_id, actor=actor)
        now = self._clock()
        if event.status not in ("draft", "published"):
            raise ConflictError("Можно отменить только draft или published мероприятие")
        if event.starts_at <= now:
            raise ConflictError("Начавшееся мероприятие нельзя отменить")
        return self._events.cancel(event_id, event.status, now)

    def delete(self, event_id: UUID, *, actor: Actor) -> None:
        event = self.get(event_id, actor=actor)
        if event.status not in ("draft", "cancelled"):
            raise ConflictError("Удалить можно только черновик или отменённое мероприятие")
        if event.starts_at <= self._clock():
            raise ConflictError("Начавшееся мероприятие нельзя удалить")
        # FK restrictions preserve any ticket history.
        self._events.delete(event_id)
