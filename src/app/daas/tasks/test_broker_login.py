import os
import unittest
from types import SimpleNamespace

from app.daas.services import Services, set_services
from app.daas.tasks.broker_login import (
    GIVE_UP_SECONDS,
    LOGIN_FILE_LINUX,
    LOGIN_FILE_WINDOWS,
    BrokerLoginDelivery,
)
from app.daas.testing.fakes import FakeBroker
from app.kernel.results import CommandResult


class FakeChannel:
    def __init__(self, failures=0):
        self.failures = failures
        self.uploads = []
        self.content = []

    async def upload(self, adr, src, dst):
        with open(src, encoding="ascii") as stream:
            self.content.append(stream.read())
        self.uploads.append((adr, dst, oct(os.stat(src).st_mode & 0o777)))
        if self.failures > 0:
            self.failures -= 1
            return CommandResult(255, "", "connection refused")
        return CommandResult(0, "", "")


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    async def sleep(self, seconds):
        self.now += seconds


class DeliveryTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.broker = FakeBroker()
        self.broker.machines = True
        self.channel = FakeChannel()
        self.instance_gone = False

        async def database():
            async def get_instance_by_id(_id):
                return None if self.instance_gone else object()

            return SimpleNamespace(get_instance_by_id=get_instance_by_id)

        set_services(
            Services(
                database=database,
                broker=self.broker,
                instances=SimpleNamespace(channel=lambda: self.channel),
            )
        )
        self.addCleanup(set_services, None)
        self.clock = Clock()
        self.delivery = BrokerLoginDelivery(self.clock.sleep, self.clock)
        self.delivery._log_info = self.delivery._log_error = lambda *a, **k: None
        self.inst = SimpleNamespace(id="i1", host="192.168.223.110")

    def machine(self, os_type="debian12"):
        return SimpleNamespace(id_proxmox=110, os_type=os_type)

    async def test_the_login_file_is_written_where_the_linux_agent_reads_it(self):
        self.assertTrue(await self.delivery.deliver(self.machine(), self.inst))
        adr, dst, mode = self.channel.uploads[0]
        self.assertEqual((adr, dst), ("192.168.223.110", LOGIN_FILE_LINUX))
        self.assertEqual(self.channel.content, ["DAAS_BROKER_USER=user-of-vm.110\n"])
        # readable by its owner only: it holds the password
        self.assertEqual(mode, "0o600")

    async def test_windows_machines_get_it_in_the_windows_folder(self):
        for os_type in ("win10", "win11"):
            await self.delivery.deliver(self.machine(os_type), self.inst)
        self.assertEqual({u[1] for u in self.channel.uploads}, {LOGIN_FILE_WINDOWS})

    async def test_it_tries_again_until_the_machine_answers(self):
        self.channel.failures = 3
        self.assertTrue(await self.delivery.deliver(self.machine(), self.inst))
        self.assertEqual(len(self.channel.uploads), 4)

    async def test_it_gives_up_when_the_machine_never_answers(self):
        self.channel.failures = 10**6
        self.assertFalse(await self.delivery.deliver(self.machine(), self.inst))
        self.assertGreaterEqual(self.clock.now, GIVE_UP_SECONDS)

    async def test_it_stops_when_the_instance_is_gone(self):
        self.instance_gone = True
        self.assertFalse(await self.delivery.deliver(self.machine(), self.inst))
        self.assertEqual(self.channel.uploads, [])

    async def test_the_local_copy_is_removed_afterwards(self):
        await self.delivery.deliver(self.machine(), self.inst)
        self.assertFalse(
            [
                f
                for f in os.listdir("/tmp")
                if f.startswith("daas-broker-") and f.endswith(".env")
            ]
        )

    async def test_nothing_is_done_when_machines_have_no_logins(self):
        self.broker.machines = False
        self.assertTrue(await self.delivery.deliver(self.machine(), self.inst))
        self.assertEqual(self.channel.uploads, [])

    async def test_nothing_is_done_without_a_broker(self):
        self.broker = None
        set_services(Services(instances=SimpleNamespace(channel=lambda: self.channel)))
        self.assertTrue(await self.delivery.deliver(self.machine(), self.inst))
        self.assertEqual(self.channel.uploads, [])
