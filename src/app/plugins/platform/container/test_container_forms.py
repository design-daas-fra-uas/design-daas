"""The Environment field of Container start and the Kill field of Container stop are honoured"""

import unittest
from types import SimpleNamespace
from unittest import mock

from app.daas.objects.object_container import ContainerObject
from app.daas.services import Services, set_services
from app.plugins.platform.container import container_tasks


def request(entity, **fields):
    context = SimpleNamespace(request_args=dict(fields))
    return SimpleNamespace(
        ctx=entity,
        user=SimpleNamespace(id_user=5),
        req=SimpleNamespace(request_context=context),
    )


class ContainerFormsTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.entity = mock.MagicMock(spec=ContainerObject)
        self.entity.id = "contx11"
        inst = SimpleNamespace(id="i1")
        self.entity.start = mock.AsyncMock(return_value=inst)
        self.entity.environment_start = mock.AsyncMock(return_value=inst)
        self.env = SimpleNamespace(name="demo")

        async def by_name(obj_id, name):
            return self.env if (obj_id, name) == ("contx11", "demo") else None

        async def database():
            return SimpleNamespace(get_environment_by_name=by_name)

        set_services(Services(database=database))
        self.addCleanup(set_services, None)
        for target, value in (
            ("get_request_object", lambda ctx, name, kind: ctx),
            ("create_response_url_start", mock.AsyncMock(return_value="started")),
            ("create_response_url_stop", mock.AsyncMock(return_value="stopped")),
        ):
            patch = mock.patch.object(container_tasks, target, value)
            patch.start()
            self.addCleanup(patch.stop)

    async def start(self, **fields):
        return await container_tasks.container_start.__wrapped__(
            request(self.entity, **fields)
        )

    async def test_without_an_environment_the_base_desktop_starts(self):
        self.assertEqual(await self.start(id_env=""), "started")
        self.entity.start.assert_awaited_once()
        self.entity.environment_start.assert_not_awaited()

    async def test_a_named_environment_is_started(self):
        self.assertEqual(await self.start(id_env=" demo "), "started")
        self.assertIs(self.entity.environment_start.await_args.args[0], self.env)
        self.entity.start.assert_not_awaited()

    async def test_an_unknown_environment_starts_nothing(self):
        result = await self.start(id_env="nope")
        self.assertEqual(result.response_code, 400)
        self.assertIn("no environment 'nope'", result.sys_log)
        self.entity.start.assert_not_awaited()

    async def test_kill_decides_how_a_desktop_is_stopped(self):
        for fields, kill in (
            ({"kill": "on"}, True),
            ({"kill": ""}, False),
            ({}, False),
        ):
            app = mock.MagicMock(spec=ContainerObject)
            app.stop = mock.AsyncMock(return_value=True)
            instance = SimpleNamespace(app=app)
            await container_tasks.container_stop.__wrapped__(
                request(instance, **fields)
            )
            app.stop.assert_awaited_once_with(instance, kill)

    async def test_the_log_is_the_one_of_the_instance(self):
        asked = []

        async def logs(name):
            asked.append(name)
            return 0, "hello", ""

        set_services(Services(containers=SimpleNamespace(container_logs=logs)))
        app = mock.MagicMock(spec=ContainerObject)
        instance = SimpleNamespace(app=app, container="daas.contx11.demo")

        result = await container_tasks.container_logs.__wrapped__(request(instance))

        self.assertEqual((asked, result.sys_log), (["daas.contx11.demo"], "hello"))
