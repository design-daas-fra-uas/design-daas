"""One-time tickets for the viewer page.

The viewer page holds the token of a desktop connection. A logged-in user asks for it with their
login token (`GET /viewer/template/<id>`) and gets the address of a page that is served for one
ticket only. The browser loads that address in an iframe, which cannot send the login token, so the
ticket takes its place: random, valid for a minute, and used up by the first request.
"""

import secrets
import time
from typing import Callable, Optional

TICKET_LIFETIME_SECONDS = 60.0
# Tickets that were never used are dropped; this bounds the memory when someone asks for many
MAX_PENDING_TICKETS = 1000


class ViewerTickets:
    """Tickets for the instances' viewer pages (kept in memory: they live for a minute)"""

    def __init__(
        self,
        lifetime: float = TICKET_LIFETIME_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ):
        self._lifetime = lifetime
        self._clock = clock
        # ticket -> (id of the instance, time it expires)
        self._pending: dict[str, tuple[str, float]] = {}

    def issue(self, id_instance: str) -> str:
        """A new ticket for the viewer page of the instance"""
        now = self._clock()
        self._drop_expired(now)
        if len(self._pending) >= MAX_PENDING_TICKETS:
            # the oldest ticket goes (dicts keep the order of insertion)
            self._pending.pop(next(iter(self._pending)))
        ticket = secrets.token_urlsafe(32)
        self._pending[ticket] = (id_instance, now + self._lifetime)
        return ticket

    def redeem(self, ticket: str) -> Optional[str]:
        """The instance of the ticket, or None if it is unknown, used or too old. A ticket
        works once."""
        entry = self._pending.pop(ticket, None)
        if entry is None:
            return None
        id_instance, expires_at = entry
        if self._clock() >= expires_at:
            return None
        return id_instance

    def _drop_expired(self, now: float) -> None:
        for ticket in [t for t, (_, end) in self._pending.items() if end <= now]:
            del self._pending[ticket]
