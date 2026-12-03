"""Broker logins of the container instances: the login, the admin calls, the lifecycle."""

import asyncio
import os
import re
import stat
import tempfile
import unittest

from aiohttp import web

from app.daas.messaging.broker_admin import BrokerAdmin, BrokerAdminError, BrokerConfig
from app.daas.messaging.instance_broker import InstanceBroker, load_broker_key
from app.daas.messaging.qmsg.common.qmsg_login import (
    ENV_PASSWORD,
    ENV_QUEUE,
    ENV_USER,
    HEARTBEAT_EXCHANGE,
    REPLIES_EXCHANGE,
    USER_PREFIX,
    derive_login,
    login_from_env,
)

KEY = bytes(range(32))


class LoginTest(unittest.TestCase):
    def test_the_login_depends_on_the_key_and_the_container(self):
        a = derive_login(KEY, "daas.app1")
        self.assertEqual(a, derive_login(KEY, "daas.app1"))
        self.assertNotEqual(a.user, derive_login(KEY, "daas.app2").user)
        self.assertNotEqual(a.queue, derive_login(KEY, "daas.app2").queue)
        self.assertNotEqual(a.password, derive_login(bytes(32), "daas.app1").password)

    def test_the_queue_cannot_be_guessed_from_the_address_or_the_user(self):
        login = derive_login(KEY, "daas.app1")
        self.assertTrue(login.user.startswith(USER_PREFIX))
        self.assertGreaterEqual(len(login.queue), 32)
        self.assertNotIn(login.user[len(USER_PREFIX) :], login.queue)

    def test_the_login_can_read_only_its_own_queue_and_publish_only_replies_and_heartbeats(
        self,
    ):
        login = derive_login(KEY, "daas.app1")
        perm = login.permissions()
        self.assertEqual(perm["configure"], "^$")
        self.assertTrue(re.fullmatch(perm["read"], login.queue))
        other = derive_login(KEY, "daas.app2").queue
        self.assertIsNone(re.fullmatch(perm["read"], other))
        # a prefix of the name or a name that merely contains it is not enough
        self.assertIsNone(re.fullmatch(perm["read"], login.queue + "x"))
        self.assertIsNone(re.fullmatch(perm["read"], "x" + login.queue))
        for exchange in (REPLIES_EXCHANGE, HEARTBEAT_EXCHANGE):
            self.assertTrue(re.fullmatch(perm["write"], exchange))
        # not the default exchange: it reaches every queue by name
        for exchange in ("", "amq.default", "amq.direct", "replies2"):
            self.assertIsNone(re.fullmatch(perm["write"], exchange))

    def test_the_agent_reads_the_login_from_its_environment(self):
        login = derive_login(KEY, "daas.app1")
        self.assertEqual(login_from_env(login.env()), login)

    def test_no_or_half_a_login_means_the_default_login(self):
        self.assertIsNone(login_from_env({}))
        self.assertIsNone(login_from_env({ENV_USER: "u", ENV_PASSWORD: "p"}))
        self.assertIsNone(login_from_env({ENV_USER: "u", ENV_QUEUE: "q"}))


class KeyFileTest(unittest.TestCase):
    def test_the_key_is_made_once_and_kept_private(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "secrets", "broker.key")
            key = load_broker_key(path)
            self.assertEqual(len(key), 32)
            self.assertEqual(load_broker_key(path), key)
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
            self.assertEqual(
                stat.S_IMODE(os.stat(os.path.dirname(path)).st_mode), 0o700
            )


class FakeManagement:
    """The part of the management API of RabbitMQ that the backend uses"""

    def __init__(self):
        self.users: dict[str, dict] = {"guest": {}}
        self.permissions: dict[str, dict] = {}
        self.queues: dict[str, dict] = {}
        self.exchanges: dict[str, dict] = {}
        self.calls: list[tuple] = []
        self.fail = False

    async def handle(self, request: web.Request) -> web.Response:
        self.calls.append((request.method, request.raw_path))
        if self.fail:
            return web.Response(status=500, text="boom")
        parts = request.path.split("/")
        kind, name = parts[2], parts[-1]
        body = await request.json() if request.can_read_body else None
        if request.method == "GET" and kind == "users":
            return web.json_response([{"name": n} for n in self.users])
        table = {
            "users": self.users,
            "permissions": self.permissions,
            "queues": self.queues,
            "exchanges": self.exchanges,
        }[kind]
        if request.method == "PUT":
            created = name not in table
            table[name] = body
            return web.Response(status=201 if created else 204)
        if request.method == "DELETE":
            if kind == "users":
                self.permissions.pop(name, None)
            return web.Response(
                status=204 if table.pop(name, None) is not None else 404
            )
        return web.Response(status=405)


class ManagementCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.fake = FakeManagement()
        app = web.Application()
        app.router.add_route("*", "/{tail:.*}", self.fake.handle)
        self.runner = web.AppRunner(app)
        await self.runner.setup()
        site = web.TCPSite(self.runner, "127.0.0.1", 0)
        await site.start()
        port = self.runner.addresses[0][1]
        self.admin = BrokerAdmin(BrokerConfig(api_url=f"http://127.0.0.1:{port}"))

    async def asyncTearDown(self):
        await self.runner.cleanup()


class BrokerAdminTest(ManagementCase):
    async def test_ensure_makes_the_user_its_permissions_and_its_queue(self):
        login = derive_login(KEY, "daas.app1")
        await self.admin.ensure(login)
        self.assertEqual(self.fake.users[login.user]["password"], login.password)
        # no tags: no right to use the management api
        self.assertEqual(self.fake.users[login.user]["tags"], "")
        self.assertEqual(self.fake.permissions[login.user], login.permissions())
        queue = self.fake.queues[login.queue]
        self.assertFalse(queue["durable"])
        self.assertIn("x-expires", queue["arguments"])

    async def test_ensure_can_be_repeated(self):
        login = derive_login(KEY, "daas.app1")
        await self.admin.ensure(login)
        await self.admin.ensure(login)
        self.assertEqual(len(self.fake.users), 2)

    async def test_remove_takes_login_and_queue_away_and_accepts_what_is_gone(self):
        login = derive_login(KEY, "daas.app1")
        await self.admin.ensure(login)
        await self.admin.remove(login)
        await self.admin.remove(login)
        self.assertNotIn(login.user, self.fake.users)
        self.assertNotIn(login.queue, self.fake.queues)

    async def test_only_the_logins_of_instances_are_listed(self):
        login = derive_login(KEY, "daas.app1")
        await self.admin.ensure(login)
        self.assertEqual(await self.admin.instance_users(), {login.user})

    async def test_an_error_of_the_broker_is_raised(self):
        self.fake.fail = True
        with self.assertRaises(BrokerAdminError):
            await self.admin.ensure(derive_login(KEY, "daas.app1"))

    async def test_a_broker_that_cannot_be_reached_is_an_error_too(self):
        admin = BrokerAdmin(
            BrokerConfig(api_url="http://127.0.0.1:1", timeout_seconds=2)
        )
        with self.assertRaises(BrokerAdminError):
            await admin.ensure(derive_login(KEY, "daas.app1"))


class InstanceBrokerTest(ManagementCase):
    def setUp(self):
        self.bound: dict[str, str] = {}

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.broker = InstanceBroker(
            self.admin,
            lambda: self.key_file,
            self.bound.__setitem__,
            lambda adr: self.bound.pop(adr, None),
        )
        self.folder = tempfile.TemporaryDirectory()
        self.key_file = os.path.join(self.folder.name, "broker.key")

    async def asyncTearDown(self):
        self.folder.cleanup()
        await super().asyncTearDown()

    async def test_prepare_gives_the_agent_its_login(self):
        env = await self.broker.prepare("daas.app1")
        login = self.broker.login_for("daas.app1")
        self.assertEqual(env[ENV_USER], login.user)
        self.assertIn(login.user, self.fake.users)
        self.assertIn(login.queue, self.fake.queues)

    async def test_requests_for_an_address_go_to_its_queue(self):
        await self.broker.prepare("daas.app1")
        self.broker.bind("172.17.0.9", "daas.app1")
        self.assertEqual(
            self.bound["172.17.0.9"], self.broker.login_for("daas.app1").queue
        )

    async def test_two_containers_get_two_logins_and_queues(self):
        await self.broker.prepare("daas.app1")
        await self.broker.prepare("daas.app2")
        self.assertEqual(len(self.fake.queues), 2)
        self.assertEqual(len(self.fake.users), 3)

    async def test_release_removes_login_queue_and_the_address(self):
        await self.broker.prepare("daas.app1")
        self.broker.bind("172.17.0.9", "daas.app1")
        await self.broker.release("daas.app1")
        self.assertEqual(self.fake.queues, {})
        self.assertEqual(list(self.fake.users), ["guest"])
        self.assertEqual(self.bound, {})

    async def test_release_with_a_broker_that_fails_does_not_raise(self):
        await self.broker.prepare("daas.app1")
        self.fake.fail = True
        await self.broker.release("daas.app1", "172.17.0.9")

    async def test_prepare_fails_when_the_broker_does(self):
        self.fake.fail = True
        with self.assertRaises(BrokerAdminError):
            await self.broker.prepare("daas.app1")

    async def test_reconcile_declares_the_exchanges_the_instances_publish_to(self):
        await self.broker.reconcile([])
        self.assertEqual(self.fake.exchanges["replies"]["type"], "direct")
        self.assertEqual(self.fake.exchanges["heartbeat"]["type"], "topic")

    async def test_reconcile_makes_the_logins_the_broker_forgot(self):
        await self.broker.reconcile([("daas.app1", "172.17.0.9")])
        login = self.broker.login_for("daas.app1")
        self.assertIn(login.user, self.fake.users)
        self.assertEqual(self.bound["172.17.0.9"], login.queue)

    async def test_reconcile_removes_the_logins_of_gone_instances_only(self):
        await self.broker.prepare("daas.gone")
        await self.broker.release("daas.gone")
        stale = derive_login(KEY, "daas.stale")
        await self.admin.ensure(stale)
        await self.broker.reconcile([("daas.app1", "172.17.0.9")])
        self.assertNotIn(stale.user, self.fake.users)
        self.assertIn(self.broker.login_for("daas.app1").user, self.fake.users)

    async def test_reconcile_keeps_the_login_of_a_container_that_is_just_starting(self):
        await self.broker.prepare("daas.starting")
        await self.broker.reconcile([])
        self.assertIn(self.broker.login_for("daas.starting").user, self.fake.users)

    async def test_run_survives_a_round_that_fails_and_keeps_going(self):
        rounds = []

        async def running():
            rounds.append(1)
            if len(rounds) == 1:
                raise RuntimeError("database not ready")
            return []

        task = asyncio.create_task(self.broker.run(running, 0))
        await asyncio.sleep(0.05)
        task.cancel()
        self.assertGreaterEqual(len(rounds), 2)
