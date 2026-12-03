import unittest
from types import SimpleNamespace

from app.plugins.core.auth.auth_tasks import whoami


class WhoamiTest(unittest.IsolatedAsyncioTestCase):
    async def test_it_answers_with_the_logged_in_user(self):
        args = SimpleNamespace(user=SimpleNamespace(id_user=7, role="admin"))
        result = await whoami(args)
        self.assertEqual(result.response_code, 200)
        self.assertEqual(result.response_data, {"user_id": 7, "role": "admin"})
