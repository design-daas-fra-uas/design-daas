"""A wrapper that lets an AuthClient reuse its permission answers for a while."""

import time
from typing import Callable, Optional

from app.daas.ports.auth_client import (
    AuthClient,
    AuthSession,
    EndpointSyncResult,
    PermissionDecision,
)

# How long an allow/deny answer is reused. Saves one HTTP call per request; a
# changed rule takes effect after at most this long.
PERMISSION_CACHE_SECONDS = 30


class CachingAuthClient:
    """Reuses allow/deny answers for ttl_s seconds. Error answers are never
    cached, so a service that is down is asked again on the next request."""

    def __init__(
        self,
        inner: AuthClient,
        ttl_s: float = PERMISSION_CACHE_SECONDS,
        monotonic: Callable[[], float] = time.monotonic,
    ):
        self._inner = inner
        self._ttl = ttl_s
        self._monotonic = monotonic
        # (endpoint, user id) -> (expires at, decision)
        self._cache: dict[tuple[str, int], tuple[float, PermissionDecision]] = {}
        # user id -> (expires at, is an admin)
        self._admins: dict[int, tuple[float, bool]] = {}

    async def session(self, bearer: str) -> Optional[AuthSession]:
        return await self._inner.session(bearer)

    async def sync_endpoints(
        self, endpoints: list[dict]
    ) -> Optional[EndpointSyncResult]:
        return await self._inner.sync_endpoints(endpoints)

    async def is_admin(self, user_id: int) -> bool:
        now = self._monotonic()
        cached = self._admins.get(user_id)
        if cached is not None and cached[0] > now:
            return cached[1]
        answer = await self._inner.is_admin(user_id)
        # "No" can also mean "the service did not answer": only a yes is kept for long
        self._admins[user_id] = (now + (self._ttl if answer else 5), answer)
        return answer

    async def permission(
        self, endpoint: str, user_id: int
    ) -> Optional[PermissionDecision]:
        key = (endpoint, user_id)
        now = self._monotonic()
        cached = self._cache.get(key)
        if cached is not None and cached[0] > now:
            return cached[1]
        decision = await self._inner.permission(endpoint, user_id)
        if decision is not None and decision.cacheable:
            self._cache[key] = (now + self._ttl, decision)
        else:
            self._cache.pop(key, None)
        return decision
