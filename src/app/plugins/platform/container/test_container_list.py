"""The container list names the instance of a desktop, so it can be stopped from the list"""

import unittest
from dataclasses import dataclass
from types import SimpleNamespace

from app.daas.services import Services, set_services
from app.plugins.platform.container.container_tasks import container_list


@dataclass
class Info:
    name: str


class Containers:
    async def list_containers(self, include_stats=False):
        return [Info("daas.contx11"), Info("daas.contx11.demo"), Info("daas-auth")]


class Database:
    async def all_instances(self):
        app = SimpleNamespace(id="contx11")
        return [
            SimpleNamespace(
                id="i1",
                container="daas.contx11",
                app=app,
                env=None,
                id_owner=1,
                created_at="2026-12-05 10:00:00",
            ),
            SimpleNamespace(
                id="i2",
                container="daas.contx11.demo",
                app=app,
                env=SimpleNamespace(name="demo"),
                id_owner=7,
                created_at="2026-12-05 11:00:00",
            ),
            SimpleNamespace(
                id="vm",
                container="",
                app=app,
                env=None,
                id_owner=1,
                created_at="2026-12-05 10:00:00",
            ),
        ]


class ContainerListTest(unittest.IsolatedAsyncioTestCase):
    async def test_only_desktops_have_an_instance(self):
        async def database():
            return Database()

        set_services(Services(containers=Containers(), database=database))
        self.addCleanup(set_services, None)
        context = SimpleNamespace(request_args={})
        args = SimpleNamespace(req=SimpleNamespace(request_context=context))

        result = await container_list.__wrapped__(args)

        found = {e["name"]: e.get("instance") for e in result.response_data}
        self.assertEqual(
            found["daas.contx11"],
            {
                "id": "i1",
                "id_object": "contx11",
                "environment": "",
                "id_owner": 1,
                "started": "2026-12-05 10:00:00",
            },
        )
        self.assertEqual(found["daas.contx11.demo"]["environment"], "demo")
        self.assertIsNone(found["daas-auth"])
