"""Authenticates requests with the auth service"""

import asyncio
from typing import Optional

from app.daas.adapter.adapter_http import HttpAdapterConfig
from app.daas.auth.auth_client_cache import PERMISSION_CACHE_SECONDS, CachingAuthClient
from app.daas.auth.auth_client_http import HttpAuthClient
from app.daas.auth.auth_daas import DaasAuthenticatorBase
from app.daas.ports.auth_client import AuthClient
from app.qweb.auth.auth_qweb import QwebUser
from app.qweb.blueprints.blueprint_info import AuthenticationMode, BlueprintInfo
from app.qweb.common.config import QwebAuthenticatorConfig
from app.qweb.common.qweb_tools import get_database
from app.qweb.processing.processor import ProcessorRequest

# Wait between two tries to send the route list (the auth service may start
# after DaaS)
ENDPOINT_SYNC_RETRY_SECONDS = 60


class DaasRemoteAuthenticator(DaasAuthenticatorBase):
    """Decides who a request comes from and what it may do, based on the
    answers of an AuthClient (the auth service)."""

    config: QwebAuthenticatorConfig

    def __init__(
        self,
        cfg_auth: QwebAuthenticatorConfig,
        cfg_http: HttpAdapterConfig,
        client: Optional[AuthClient] = None,
    ):
        self.cfg_http = cfg_http
        self.client: AuthClient = client or CachingAuthClient(
            HttpAuthClient(cfg_auth.remote, cfg_http, verbose=cfg_auth.enable_logging),
            PERMISSION_CACHE_SECONDS,
        )
        self.endpoint_sync_task: Optional[asyncio.Task] = None
        DaasAuthenticatorBase.__init__(self, cfg_auth)

    async def initialize(self) -> bool:
        """Initialize component"""
        return True

    async def verify_user(self, req: ProcessorRequest, info: BlueprintInfo) -> QwebUser:
        """Verifies only user"""

        result = QwebUser()
        if self.cfg_auth.enable_auth_token:
            if (
                info.auth_params == AuthenticationMode.TOKEN
                or info.auth_params == AuthenticationMode.ALL
            ):
                result = await self.get_user_by_viewer_token(req)
                if result.authenticated:
                    return result

        if self.config.enable_auth_user:
            session = await self.client.session(req.bearer)
            if session is not None:
                result = QwebUser(
                    id_user=session.user_id,
                    name=session.name,
                    authenticated=True,
                    role=session.role,
                )
                self._log_request(
                    f"200 ->   HTTP Remote Auth success for user '{result.id_user}'"
                )
                return result
        self._log_error("HTTP Remote Auth error", 1)
        return result

    async def verify_endpoint(
        self, req: ProcessorRequest, info: BlueprintInfo
    ) -> QwebUser:
        """Verifies endpoint"""
        result = QwebUser()
        user = await self.verify_user(req, info)
        # Endpoint permissions disabled: a verified user is enough
        if not self.config.enable_auth_endpoint:
            return user
        if user.authenticated:
            # Admins are always allowed (the auth backend answers the same),
            # so the call is skipped for them
            if user.role == "admin":
                return user
            decision = await self.client.permission(info.name, user.id_user)
            if decision is not None and decision.user_id is not None:
                if decision.allowed:
                    result = QwebUser(
                        id_user=decision.user_id,
                        name=decision.user_name,
                        authenticated=True,
                        role=user.role,
                    )
                    self._log_request(
                        f"200 ->   HTTP Remote Auth success for endpoint '{info.name}'"
                    )
                    return result
            self._log_error(f"HTTP Remote Auth denied endpoint '{info.name}'", 1)
        return result

    async def verify_permission(self, name: str, user: QwebUser) -> bool:
        """Asks the auth backend for one more permission of a verified user"""
        # Same rules as verify_endpoint: off, or an admin, means allowed
        if not self.config.enable_auth_endpoint or user.role == "admin":
            return True
        decision = await self.client.permission(name, user.id_user)
        if decision is not None and decision.allowed:
            self._log_request(f"200 ->   HTTP Remote Auth success for '{name}'")
            return True
        self._log_error(f"HTTP Remote Auth denied permission '{name}'", 1)
        return False

    def start_endpoint_sync(self, infos: list[BlueprintInfo]) -> None:
        """
        Sends the route list to the auth service in the background, so the
        endpoints rules can target always match the code. Tried again until it
        works, so DaaS also starts while the auth service is down.
        """
        self.endpoint_sync_task = asyncio.create_task(self.__sync_endpoints(infos))

    async def __sync_endpoints(self, infos: list[BlueprintInfo]) -> None:
        names: dict[str, str] = {}
        for info in infos:
            for name, description in info.permission_names():
                names[name] = description
        endpoints = [
            {"functionName": name, "description": description}
            for name, description in sorted(names.items())
        ]
        while True:
            try:
                result = await self.client.sync_endpoints(endpoints)
            except Exception as exe:  # pylint: disable=broad-exception-caught
                self._log_error(f"Endpoint sync failed: {exe}")
                result = None
            if result is not None:
                self._log_info(
                    f"Endpoints synced ({len(endpoints)}): added {result.added}, "
                    f"updated {result.updated}, deleted {result.deleted}"
                )
                return
            await asyncio.sleep(ENDPOINT_SYNC_RETRY_SECONDS)

    async def get_user_by_viewer_token(self, req: ProcessorRequest) -> QwebUser:
        """Verify viewer token"""
        from app.daas.db.database import Database

        dbase = await get_database(Database)
        result = await self.return_default_user(False)
        if self.cfg_auth.enable_auth_token:
            reqargs = req.request_context.request_args
            token = reqargs.get("token", "")
            if token != "":
                con = await dbase.get_guacamole_connection_by_token(token)
                if con is not None:
                    inst = await dbase.get_instance_by_conid(con.id)
                    if inst is not None:
                        result = QwebUser(inst.id_owner, "viewer", True)
                        self._log_request(
                            f"200 ->   Viewer token accepted for user '{result.id_user}'"
                        )
        return result

    def _log_request(self, msg: str) -> None:
        if self.cfg_auth.enable_logging:
            self._log_info(msg)
