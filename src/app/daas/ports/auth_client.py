"""Port: the service that knows the users and what they may do."""

from dataclasses import dataclass
from typing import Optional, Protocol, runtime_checkable


@dataclass(frozen=True)
class AuthSession:
    """The user behind a login token"""

    user_id: int
    name: str
    role: str = ""


@dataclass(frozen=True)
class PermissionDecision:
    """The answer to "may this user call this endpoint?" """

    result: str = ""
    user_id: Optional[int] = None
    user_name: str = ""

    @property
    def allowed(self) -> bool:
        """The service said allow"""
        return self.result == "allow"

    @property
    def cacheable(self) -> bool:
        """A real allow or deny (not an error answer), safe to reuse for a while"""
        return self.result in ("allow", "deny")


@dataclass(frozen=True)
class EndpointSyncResult:
    """How the service changed its list of endpoints"""

    added: Optional[int] = None
    updated: Optional[int] = None
    deleted: Optional[int] = None


@runtime_checkable
class AuthClient(Protocol):
    """Asks the auth service about logins and permissions.

    Today the adapter speaks HTTP to the Java auth service. A later one can
    check signed tokens locally (OIDC, Keycloak) without a call per request.
    """

    async def session(self, bearer: str) -> Optional[AuthSession]:
        """The user of a login token, None if the token is empty or not valid"""

    async def permission(
        self, endpoint: str, user_id: int
    ) -> Optional[PermissionDecision]:
        """May the user call the endpoint? None if the service gave no answer"""

    async def sync_endpoints(
        self, endpoints: list[dict]
    ) -> Optional[EndpointSyncResult]:
        """Tell the service which endpoints exist; None if it did not accept them"""

    async def is_admin(self, user_id: int) -> bool:
        """Is the user an admin? False when the service says no or gives no answer"""
