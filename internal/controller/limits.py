from collections import OrderedDict, deque
from math import ceil
from threading import Lock
from time import monotonic

from fastapi import HTTPException, Request


class RateLimit:
    """Sliding one-minute windows, bounded memory per application process."""

    def __init__(self, limit, clock=monotonic):
        self.limit = limit
        self.clock = clock
        self.clients = OrderedDict()
        self.lock = Lock()

    def __call__(self, request: Request):
        key = request.client.host if request.client else "unknown"
        with self.lock:
            now = self.clock()
            hits = self.clients.setdefault(key, deque())
            self.clients.move_to_end(key)
            if len(self.clients) > 4096:
                self.clients.popitem(last=False)
            while hits and hits[0] <= now - 60:
                hits.popleft()
            if len(hits) >= self.limit:
                raise HTTPException(429, headers={"Retry-After": str(ceil(60 + hits[0] - now))})
            hits.append(now)
