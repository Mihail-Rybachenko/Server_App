from uuid import UUID

from internal.domain.errors import InvalidInputError
from internal.domain.models import Venue
from internal.repository.interfaces import VenueRepository


class VenueService:
    def __init__(self, venues: VenueRepository):
        self._venues = venues

    def _values(self, name: str, address: str) -> tuple[str, str]:
        name, address = name.strip(), address.strip()
        if not name or len(name) > 150 or not address or len(address) > 255:
            raise InvalidInputError("Название и адрес обязательны; максимум 150 и 255 символов")
        return name, address

    def create(self, name: str, address: str) -> Venue:
        name, address = self._values(name, address)
        return self._venues.create(Venue(name=name, address=address))

    def get(self, venue_id: UUID) -> Venue:
        return self._venues.get_by_id(venue_id)

    def list(self, limit: int = 20, offset: int = 0, *, after=None) -> list[Venue]:
        return self._venues.list(min(max(limit, 1), 100), max(offset, 0), **({"after": after} if after else {}))

    def update(self, venue_id: UUID, name: str, address: str) -> Venue:
        name, address = self._values(name, address)
        return self._venues.update(Venue(id=venue_id, name=name, address=address))

    def delete(self, venue_id: UUID) -> None:
        self._venues.delete(venue_id)
