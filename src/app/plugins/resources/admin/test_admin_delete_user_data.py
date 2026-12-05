import unittest
from types import SimpleNamespace

from app.daas.services import Services, set_services
from app.plugins.resources.admin.admin_tasks import admin_delete_user_data


def request(caller: int, owner: str):
    context = SimpleNamespace(request_args={"id_owner": owner})
    return SimpleNamespace(
        user=SimpleNamespace(id_user=caller),
        req=SimpleNamespace(request_context=context),
    )


class DeleteOwnDataTest(unittest.IsolatedAsyncioTestCase):
    async def test_an_admin_cannot_delete_their_own_data(self):
        # no services at all: touching anything of the user would fail the test
        set_services(Services())
        self.addCleanup(set_services, None)

        result = await admin_delete_user_data.__wrapped__(request(1, "1"))

        self.assertEqual(result.response_code, 400)
        self.assertIn("own account", result.sys_log)
