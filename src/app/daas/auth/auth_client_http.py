"""Adapter of the AuthClient port: HTTP to the Java auth service.

Questions about a user are asked with the token of that user. Everything else
(permissions, the endpoint list) is asked with the token of the backend's own
service login, which is fetched when needed and renewed shortly before it ends.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Callable, Optional

from app.daas.adapter.adapter_http import HttpAdapter, HttpAdapterConfig
from app.daas.ports.auth_client import (
    AuthSession,
    EndpointSyncResult,
    PermissionDecision,
)
from app.qweb.common.config import QwebRemoteAuthenticatorConfig
from app.kernel.logging import LogTarget, Loggable

# The own token is renewed this long before it expires
TOKEN_RENEW_MARGIN_SECONDS = 60


@dataclass
class AuthToken:
    """The token of the backend's own service login"""

    refresh_token: str = ""
    access_token: str = ""
    time_valid: int = 0
    created_at: datetime = datetime.now()
    valid_until: datetime = datetime.now()


class HttpAuthClient(Loggable):
    """The AuthClient port over HTTP"""

    def __init__(
        self,
        cfg: QwebRemoteAuthenticatorConfig,
        cfg_http: HttpAdapterConfig,
        verbose: bool = False,
        clock: Callable[[], datetime] = datetime.now,
    ):
        Loggable.__init__(self, LogTarget.AUTH)
        self.cfg = cfg
        self.adapter = HttpAdapter(cfg_http)
        self.token: Optional[AuthToken] = None
        self._verbose = verbose
        self._now = clock

    # ----------------------------------------------------------------- port

    async def session(self, bearer: str) -> Optional[AuthSession]:
        """The user of a login token"""
        # An empty bearer would fall back to the backend's own admin token
        if not bearer:
            return None
        url = f"{self.cfg.url}/oauth2/user/session"
        response, data = await self._request_api("get", url, access_token=bearer)
        if response is None or response.status != 200:
            self._log_http_error(url, response)
            return None
        if isinstance(data, dict) and "user_id" in data and "name" in data:
            return AuthSession(data["user_id"], data["name"], data.get("role") or "")
        return None

    async def permission(
        self, endpoint: str, user_id: int
    ) -> Optional[PermissionDecision]:
        """May the user call the endpoint?"""
        url = f"{self.cfg.url}/permissions/{endpoint}/{user_id}"
        response, data = await self._request_api("get", url)
        if response is None or response.status != 200:
            self._log_http_error(url, response)
            return None
        user = data.get("user") if isinstance(data, dict) else None
        user = user if isinstance(user, dict) else {}
        return PermissionDecision(
            result=data.get("result", "") if isinstance(data, dict) else "",
            user_id=user.get("id"),
            user_name=user.get("name", ""),
        )

    async def sync_endpoints(
        self, endpoints: list[dict]
    ) -> Optional[EndpointSyncResult]:
        """Send the list of endpoints"""
        url = f"{self.cfg.url}/endpoints/sync"
        response, data = await self._request_api(
            "put", url, data={"endpoints": endpoints}
        )
        if response is None or response.status != 200:
            self._log_http_error(url, response)
            return None
        data = data if isinstance(data, dict) else {}
        return EndpointSyncResult(
            data.get("added"), data.get("updated"), data.get("deleted")
        )

    async def is_admin(self, user_id: int) -> bool:
        """Is the user an admin? Asked with the own login: only admins have /admin/<id>"""
        url = f"{self.cfg.url}/admin/{user_id}"
        response, _ = await self._request_api("get", url)
        if response is not None and response.status == 200:
            return True
        if response is None or response.status != 404:
            self._log_http_error(url, response)
        return False

    # ------------------------------------------------------------- requests

    async def _request_api(
        self, method: str, url: str, *, access_token: str = "", data=None
    ):
        if data is None:
            data = {}
        chosen = await self._choose_bearer_token(access_token)
        header = {
            "Authorization": f"Bearer {chosen}",
            "accept": "application/json",
        }
        if len(data) > 0:
            header["Content-Type"] = "application/json"
        response, result = await self.adapter.request(
            method, url, header=header, data=data
        )
        # Own token rejected although not expired (e.g. the auth service was
        # restarted and signs with a new key): get a new one and retry once
        if access_token == "" and response is not None and response.status == 401:
            self._log_verbose("Own token rejected, requesting a new one")
            self.token = None
            header["Authorization"] = (
                f"Bearer {await self._choose_bearer_token(access_token)}"
            )
            response, result = await self.adapter.request(
                method, url, header=header, data=data
            )
        return response, result

    async def _choose_bearer_token(self, access_token: str) -> str:
        if access_token == "":
            # Checks the expiry of the own token and fetches a new one if needed
            await self._ensure_token()
            if self.token is not None:
                return self.token.access_token
            return ""
        return access_token

    async def _ensure_token(self) -> bool:
        """Makes sure the own token is there and not about to expire"""
        if self.token is not None:
            self._drop_expired_token()
        if self.token is None:
            response, data = await self._request_token()
            if response is None or response.status != 200:
                self._log_error("Error on token request")
                return False
            self._create_token(data)
        if self.token is None:
            self._log_error("Error token is None")
            return False
        return True

    async def _request_token(self):
        url = f"{self.cfg.url}/oauth2/user/token"
        return await self.adapter.request(
            method="post",
            url=url,
            header={"accept": "application/json"},
            cookies={},
            params={},
            data={
                "username": self.cfg.username,
                "password": self.cfg.password,
                "client_id": self.cfg.clientid,
                "grant_type": "password",
                "scope": self.cfg.scope,
            },
        )

    def _drop_expired_token(self):
        if self.token is not None:
            # Renew a little early, so a token does not expire on its way
            margin = timedelta(seconds=TOKEN_RENEW_MARGIN_SECONDS)
            if not self._now() + margin < self.token.valid_until:
                fmt = self.token.valid_until.strftime("%Y-%m-%d %H:%M:%S")
                self._log_verbose(f"Token expired at: {fmt}")
                self.token = None

    def _create_token(self, data: dict):
        if "token_type" in data and "expires_in" in data:
            if "refresh_token" in data and "access_token" in data:
                now = self._now()
                self.token = AuthToken(
                    created_at=now,
                    valid_until=now + timedelta(seconds=data["expires_in"]),
                    time_valid=data["expires_in"],
                    refresh_token=data["refresh_token"],
                    access_token=data["access_token"],
                )
                fmt = self.token.valid_until.strftime("%Y-%m-%d %H:%M:%S")
                self._log_verbose(f"New token expires at: {fmt}")

    def _log_http_error(self, url: str, response) -> None:
        status = "no response" if response is None else response.status
        self._log_error(f"Auth service error on {url}: {status}")

    def _log_verbose(self, msg: str) -> None:
        if self._verbose:
            self._log_info(msg)
