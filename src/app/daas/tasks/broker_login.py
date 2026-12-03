"""Gives a virtual machine its login on the message broker.

A container gets its login as environment variables when it starts. A virtual machine has no such
thing: the agent in it reads the login from a file next to its code, which the backend writes over
ssh as soon as the machine answers. The agent connects with the broker's default login until the
file is there and switches by itself when it appears.
"""

import asyncio
import os
import tempfile
import time
from typing import Awaitable, Callable

from app.daas.common.model import DaasObject
from app.daas.objects.object_instance import InstanceObject
from app.daas.services import get_services
from app.kernel.logging import LogTarget, Loggable

LOGIN_FILE_LINUX = "/root/daas/broker.env"
LOGIN_FILE_WINDOWS = "C:/Users/root/daas/broker.env"
WINDOWS = ("win10", "win11")
# The machine boots (a first install from an ISO takes ~20 minutes); try again until it answers
RETRY_SECONDS = 5
GIVE_UP_SECONDS = 30 * 60


class BrokerLoginDelivery(Loggable):
    """Writes the broker login into a running virtual machine"""

    def __init__(
        self,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        clock: Callable[[], float] = time.monotonic,
    ):
        Loggable.__init__(self, LogTarget.TASK)
        self._sleep = sleep
        self._clock = clock

    @staticmethod
    def target_file(obj: DaasObject) -> str:
        """Where the agent of the machine looks for its login"""
        return LOGIN_FILE_WINDOWS if obj.os_type in WINDOWS else LOGIN_FILE_LINUX

    async def deliver(self, obj: DaasObject, inst: InstanceObject) -> bool:
        """True when the login is in the machine, or the machines need none"""
        broker = get_services().broker
        if broker is None or not broker.machines:
            return True
        dbase = await get_services().database()
        channel = get_services().instances.channel()
        text = broker.login_file(f"vm.{obj.id_proxmox}")
        started = self._clock()
        # A file only the owner reads: it holds the password
        fd, local = tempfile.mkstemp(prefix="daas-broker-", suffix=".env")
        try:
            with os.fdopen(fd, "w", encoding="ascii") as stream:
                stream.write(text)
            while self._clock() - started < GIVE_UP_SECONDS:
                if await dbase.get_instance_by_id(inst.id) is None:
                    self._log_info(
                        f"Instance {inst.id} is gone, no broker login to deliver"
                    )
                    return False
                result = await channel.upload(inst.host, local, self.target_file(obj))
                if result.code == 0:
                    self._log_info(f"Broker login delivered to {inst.host}")
                    return True
                await self._sleep(RETRY_SECONDS)
        except Exception as exe:  # pylint: disable=broad-exception-caught
            self._log_error(f"Delivering the broker login to {inst.host} failed: {exe}")
            return False
        finally:
            os.unlink(local)
        self._log_error(
            f"{inst.host} did not take its broker login in {GIVE_UP_SECONDS // 60} minutes; "
            "its agent keeps the default login"
        )
        return False
