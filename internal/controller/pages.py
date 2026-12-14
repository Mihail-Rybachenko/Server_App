from datetime import datetime
from uuid import UUID

from internal.domain.errors import InvalidInputError


def decode_cursor(value, offset=0):
    if value is None:
        return None
    if offset:
        raise InvalidInputError("cursor and offset cannot be combined")
    try:
        stamp, identifier = value.split("|")
        time = datetime.fromisoformat(stamp)
        if time.tzinfo is None:
            raise ValueError
        return time, UUID(identifier)
    except ValueError:
        raise InvalidInputError("invalid cursor") from None


def page(response, items, limit):
    if len(items) == limit:
        last = items[-1]
        response.headers["X-Next-Cursor"] = f"{last.created_at.isoformat()}|{last.id}"
    return items
