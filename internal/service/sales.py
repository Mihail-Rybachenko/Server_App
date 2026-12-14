from internal.domain.errors import ConflictError, ForbiddenError


class SalesService:
    def __init__(self, sales, events):
        self.sales = sales
        self.events = events

    def add_row(self, actor, venue_id, label, count):
        if actor.role != "admin":
            raise ForbiddenError("administrator role required")
        with self.sales.transaction() as tx:
            return tx.add_row(venue_id, label, count)

    def publish(self, actor, event_id):
        self.events.get(event_id, actor=actor)
        with self.sales.transaction() as tx:
            return tx.publish(event_id)

    def buy(self, actor, event_id, seat_id):
        with self.sales.transaction() as tx:
            event = tx.lock_event(event_id)
            if event["status"] != "published" or not event["future"]:
                raise ConflictError("Продажа билетов закрыта")
            # The partial unique index resolves simultaneous purchases.
            return tx.sell(event_id, event["venue_id"], seat_id, actor.user_id, event["price"])

    def catalog(self, limit, after):
        with self.sales.transaction() as tx:
            return tx.catalog(limit, after)

    def available(self, event_id):
        with self.sales.transaction() as tx:
            return tx.available(event_id)

    def tickets(self, actor, limit, after):
        with self.sales.transaction() as tx:
            return tx.tickets(actor.user_id, limit, after)

    def audit(self, actor, limit, before):
        if actor.role != "admin":
            raise ForbiddenError("administrator role required")
        with self.sales.transaction() as tx:
            return tx.audit(limit, before)
