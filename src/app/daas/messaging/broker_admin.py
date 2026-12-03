"""The management API of the RabbitMQ broker: logins and queues of the instances.

The backend uses it to give every container instance a login of its own (see
qmsg/common/qmsg_login.py) and to take it away again when the instance stops.
"""

from dataclasses import dataclass
from typing import Any, Optional
from urllib.parse import quote

import aiohttp

from app.daas.messaging.qmsg.common.qmsg_login import (
    HEARTBEAT_EXCHANGE,
    QUEUE_UNUSED_MS,
    REPLIES_EXCHANGE,
    USER_PREFIX,
    BrokerLogin,
)

VHOST = quote("/", safe="")


@dataclass
class BrokerConfig:
    """Instance logins on the RabbitMQ broker (messaging.toml, section [broker])"""

    # One login per container instance, limited to its own queue. Off: every agent uses
    # the default login of the broker, as the images before this change do.
    per_instance_logins: bool = True
    # Virtual machines get a login too: the backend writes it into the machine over ssh after
    # it boots, and the agent in the machine reads it. Switch it on when every VM image has the
    # agent of this version (an older agent would not read the queue of its login).
    vm_logins: bool = False
    # Take the broker's default login `guest` away: the backend then signs in with an account of
    # its own. Switch it on when no agent uses `guest` any more (every VM image has the new agent).
    remove_guest: bool = False
    # The management API of the broker container (published on the host only)
    api_url: str = "http://127.0.0.1:15672"
    # The default account of the broker; it also serves the backend's own connection
    api_user: str = "guest"
    api_password: str = "guest"
    # Seconds between two checks that every running instance still has its login
    # (the broker keeps no data: a restart of the broker container forgets them)
    reconcile_seconds: int = 30
    timeout_seconds: int = 10


class BrokerAdminError(RuntimeError):
    """The broker did not do what the backend asked"""


class BrokerAdmin:
    """Creates and removes the logins and queues of instances"""

    def __init__(self, cfg: BrokerConfig):
        self.cfg = cfg
        # (user, password) pairs to try, in order; the first that works is used again
        self._accounts = [(cfg.api_user, cfg.api_password)]
        self._active = 0

    def use_backend_account(self, login: BrokerLogin) -> None:
        """Sign in as the backend's own account; the default account stays as the way in that
        makes the account when a restarted broker has forgotten it"""
        self._accounts = [
            (login.user, login.password),
            (self.cfg.api_user, self.cfg.api_password),
        ]
        self._active = 0

    async def ensure_backend_account(self, login: BrokerLogin) -> None:
        """The account of the backend exists: administrator, may do everything"""
        await self._request(
            "PUT",
            f"/api/users/{quote(login.user)}",
            {"password": login.password, "tags": "administrator"},
        )
        await self._request(
            "PUT",
            f"/api/permissions/{VHOST}/{quote(login.user)}",
            {"configure": ".*", "write": ".*", "read": ".*"},
        )

    async def remove_guest(self) -> None:
        """Removes the broker's default login. Only done signed in as the backend's account, so
        the backend does not cut off the branch it sits on."""
        if len(self._accounts) < 2 or self._accounts[0][0] == self.cfg.api_user:
            return
        await self._request(
            "DELETE", f"/api/users/{quote(self.cfg.api_user)}", ok=(204, 404), only=0
        )

    async def ensure(self, login: BrokerLogin) -> None:
        """The login exists with its permissions, and so does its queue (safe to repeat)"""
        await self._request(
            "PUT",
            f"/api/users/{quote(login.user)}",
            {"password": login.password, "tags": ""},
        )
        await self._request(
            "PUT", f"/api/permissions/{VHOST}/{quote(login.user)}", login.permissions()
        )
        # The queue is made here, not by the agent: the agent may not declare anything
        await self._request(
            "PUT",
            f"/api/queues/{VHOST}/{quote(login.queue)}",
            {
                "durable": False,
                "auto_delete": False,
                "arguments": {"x-expires": QUEUE_UNUSED_MS},
            },
        )

    async def declare_exchanges(self) -> None:
        """The exchanges that instance logins publish to exist. An instance may not declare them,
        and a restarted broker has none until the backend connects and declares them."""
        for name, kind in ((REPLIES_EXCHANGE, "direct"), (HEARTBEAT_EXCHANGE, "topic")):
            await self._request(
                "PUT",
                f"/api/exchanges/{VHOST}/{quote(name)}",
                {"type": kind, "durable": False, "auto_delete": False},
            )

    async def remove(self, login: BrokerLogin) -> None:
        """Removes the login and its queue; what is already gone is fine"""
        await self._request("DELETE", f"/api/users/{quote(login.user)}", ok=(204, 404))
        await self._request(
            "DELETE", f"/api/queues/{VHOST}/{quote(login.queue)}", ok=(204, 404)
        )

    async def remove_user(self, user: str) -> None:
        """Removes a login without knowing its queue (its queue ends by itself, see x-expires)"""
        await self._request("DELETE", f"/api/users/{quote(user)}", ok=(204, 404))

    async def instance_users(self) -> set[str]:
        """The logins of instances that the broker has"""
        users = await self._request("GET", "/api/users", ok=(200,))
        return {u["name"] for u in users if u["name"].startswith(USER_PREFIX)}

    async def _request(
        self,
        method: str,
        path: str,
        body: Optional[dict] = None,
        ok: tuple = (201, 204),
        only: Optional[int] = None,
    ) -> Any:
        """One call; with several accounts a refused sign-in (401) tries the next one"""
        order = [only] if only is not None else range(len(self._accounts))
        last = None
        for index in sorted(order, key=lambda i: i != self._active):
            user, password = self._accounts[index]
            try:
                result = await self._call(method, path, body, ok, user, password)
            except BrokerAdminError as exe:
                last = exe
                if "answered 401" in str(exe):
                    continue
                raise
            self._active = index
            return result
        raise last or BrokerAdminError(f"{method} {path}: no account")

    async def _call(
        self,
        method: str,
        path: str,
        body: Optional[dict],
        ok: tuple,
        user: str,
        password: str,
    ) -> Any:
        headers = {"Authorization": aiohttp.encode_basic_auth(user, password)}
        timeout = aiohttp.ClientTimeout(total=self.cfg.timeout_seconds)
        try:
            async with aiohttp.ClientSession(
                headers=headers, timeout=timeout
            ) as session:
                async with session.request(
                    method, self.cfg.api_url + path, json=body
                ) as response:
                    if response.status not in ok:
                        text = (await response.text())[:200]
                        raise BrokerAdminError(
                            f"{method} {path} answered {response.status}: {text}"
                        )
                    if response.content_type == "application/json":
                        return await response.json()
                    return None
        except (aiohttp.ClientError, TimeoutError) as exe:
            raise BrokerAdminError(f"{method} {path} failed: {exe}") from exe
