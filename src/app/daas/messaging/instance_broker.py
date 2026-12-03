"""Gives each container instance its own login on the RabbitMQ broker.

An instance can then read only its own queue, whose name nobody else knows, and cannot send
commands to another instance. The login and the queue name are derived from a secret key of
the backend and the name of the container, so nothing has to be stored: after a restart the
backend derives them again (see `reconcile`).
"""

import asyncio
import os
import secrets
from typing import Callable, Iterable, Optional

from app.daas.messaging.broker_admin import BrokerAdmin
from app.daas.messaging.qmsg.common.qmsg_login import (
    BrokerLogin,
    derive_backend_login,
    derive_login,
    login_file_text,
)
from app.kernel.logging import LogTarget, Loggable


def load_broker_key(path: str) -> bytes:
    """The secret key of the backend; made at the first start (readable by its owner only)"""
    try:
        with open(path, "r", encoding="ascii") as stream:
            return bytes.fromhex(stream.read().strip())
    except FileNotFoundError:
        pass
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    key = secrets.token_bytes(32)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        # another start made it a moment ago
        return load_broker_key(path)
    with os.fdopen(fd, "w", encoding="ascii") as stream:
        stream.write(key.hex() + "\n")
    return key


class InstanceBroker(Loggable):
    """The logins of the container instances (the `InstanceBroker` port)"""

    def __init__(
        self,
        admin: BrokerAdmin,
        key_file: Callable[[], str],
        bind_queue: Callable[[str, str], None],
        unbind_queue: Callable[[str], None],
        machines: bool = False,
        remove_guest: bool = False,
    ):
        Loggable.__init__(self, LogTarget.QMSG)
        self._admin = admin
        self._key_file = key_file
        self._bind_queue = bind_queue
        self._unbind_queue = unbind_queue
        self._machines = machines
        self._remove_guest = remove_guest
        self._key: Optional[bytes] = None
        # name of the container -> its address, for the instances this process knows of
        self._addresses: dict[str, str] = {}
        # containers that are starting: their login exists before their database row does
        self._starting: set[str] = set()

    @property
    def machines(self) -> bool:
        """Virtual machines get a login too"""
        return self._machines

    def use_backend_account(self) -> tuple[str, str]:
        """With `remove_guest` the backend signs in with an account of its own: returns its
        user and password (None before: the broker's default login). The management calls
        switch to it too."""
        if not self._remove_guest:
            return "", ""
        if self._key is None:
            self._key = load_broker_key(self._key_file())
        login = derive_backend_login(self._key)
        self._admin.use_backend_account(login)
        return login.user, login.password

    def login_file(self, name: str) -> str:
        """The login file for an agent that cannot be given environment variables"""
        return login_file_text(self.login_for(name))

    def login_for(self, name: str) -> BrokerLogin:
        """The login of the container `name`"""
        if self._key is None:
            self._key = load_broker_key(self._key_file())
        return derive_login(self._key, name)

    async def prepare(self, name: str) -> dict[str, str]:
        """Makes the login and the queue of the container; returns the environment that
        gives them to the agent. Raises BrokerAdminError when the broker does not answer.
        """
        login = self.login_for(name)
        self._starting.add(name)
        try:
            await self._admin.ensure(login)
        except Exception:
            self._starting.discard(name)
            raise
        return login.env()

    def bind(self, address: str, name: str) -> None:
        """The container `name` runs at `address`: requests for the address go to its queue"""
        self._addresses[name] = address
        self._bind_queue(address, self.login_for(name).queue)
        self._starting.discard(name)

    async def release(self, name: str, address: str = "") -> None:
        """The container is gone: its login and queue go too"""
        address = address or self._addresses.get(name, "")
        self._addresses.pop(name, None)
        self._starting.discard(name)
        if address:
            self._unbind_queue(address)
        try:
            await self._admin.remove(self.login_for(name))
        except Exception as exe:  # pylint: disable=broad-exception-caught
            # An unused queue ends by itself; the login is removed by the next reconcile
            self._log_error(f"Removing the broker login of {name} failed: {exe}")

    async def reconcile(self, running: Iterable[tuple[str, str]]) -> None:
        """Brings the broker in line with the running instances (name, address): logins that
        the broker forgot (it keeps no data) are made again, logins of gone instances go.
        """
        if self._remove_guest:
            # A restarted broker has forgotten the account (it has `guest` again): make it
            # again, then take `guest` away
            self.use_backend_account()
            await self._admin.ensure_backend_account(derive_backend_login(self._key))
            await self._admin.remove_guest()
        await self._admin.declare_exchanges()
        wanted = {}
        for name, address in running:
            login = self.login_for(name)
            wanted[login.user] = name
            await self._admin.ensure(login)
            if self._addresses.get(name) != address:
                self.bind(address, name)
        keep = wanted.keys() | {self.login_for(n).user for n in self._starting}
        for user in await self._admin.instance_users():
            if user not in keep:
                self._log_info(f"Removing the login of a gone instance: {user}")
                await self._admin.remove_user(user)

    async def run(self, running: Callable, seconds: int) -> None:
        """Calls reconcile every `seconds` seconds with the result of `running()`, until
        cancelled; the failure of one round (broker not up yet) is only logged"""
        while True:
            try:
                await self.reconcile(await running())
            except asyncio.CancelledError:
                raise
                failed = False
            except Exception as exe:  # pylint: disable=broad-exception-caught
                self._log_error(f"Checking the broker logins failed: {exe}")
                failed = True
            # The broker is not up yet right after a start: look again soon
            await asyncio.sleep(min(seconds, 5) if failed else seconds)
