"""AuthClient pieces: the HTTP adapter (token renewal), the cache wrapper, the port."""

import unittest
from datetime import datetime, timedelta

from aiohttp import web

from app.daas.adapter.adapter_http import HttpAdapterConfig
from app.daas.auth.auth_client_cache import CachingAuthClient
from app.daas.auth.auth_client_http import HttpAuthClient
from app.daas.auth.auth_daas_remote import DaasRemoteAuthenticator
from app.daas.auth.test_auth_remote import (
    AuthTestCase,
    request_with,
    route,
    silence,
)
from app.daas.ports.auth_client import (
    AuthClient,
    AuthSession,
    EndpointSyncResult,
    PermissionDecision,
)
from app.qweb.auth.auth_qweb import QwebUser
from app.qweb.common.config import QwebRemoteAuthenticatorConfig


class Clock:
    def __init__(self):
        self.now = datetime(2026, 1, 1, 12, 0, 0)

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += timedelta(seconds=seconds)


class ServiceLoginTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tokens = 0
        self.expires_in = 3600
        app = web.Application()

        async def token(request):
            self.tokens += 1
            return web.json_response(
                {
                    "token_type": "Bearer",
                    "expires_in": self.expires_in,
                    "access_token": f"OWN{self.tokens}",
                    "refresh_token": "r",
                }
            )

        async def permission(request):
            return web.json_response(
                {"result": "allow", "user": {"id": 7, "name": "ann"}}
            )

        app.router.add_post("/oauth2/user/token", token)
        app.router.add_get("/permissions/{e}/{u}", permission)
        self.runner = web.AppRunner(app)
        await self.runner.setup()
        await web.TCPSite(self.runner, "127.0.0.1", 0).start()
        port = self.runner.addresses[0][1]
        self.clock = Clock()
        self.client = HttpAuthClient(
            QwebRemoteAuthenticatorConfig(
                f"http://127.0.0.1:{port}", "c", "admin", "u", "p"
            ),
            HttpAdapterConfig(False, False, False, False),
            clock=self.clock,
        )
        silence(self.client)

    async def asyncTearDown(self):
        await self.runner.cleanup()

    async def test_the_service_login_is_reused_while_valid(self):
        for _ in range(3):
            await self.client.permission("vm_start", 7)
        self.assertEqual(self.tokens, 1)

    async def test_the_service_login_is_renewed_a_minute_before_it_ends(self):
        await self.client.permission("vm_start", 7)
        self.clock.advance(3600 - 61)
        await self.client.permission("vm_start", 7)
        self.assertEqual(self.tokens, 1)
        self.clock.advance(2)
        await self.client.permission("vm_start", 7)
        self.assertEqual(self.tokens, 2)

    async def test_answers_become_domain_values(self):
        decision = await self.client.permission("vm_start", 7)
        self.assertEqual(decision, PermissionDecision("allow", 7, "ann"))
        self.assertTrue(decision.allowed and decision.cacheable)


class FakeClient:
    """An AuthClient with canned answers and a call counter."""

    def __init__(self, decisions=None, session=None):
        self.decisions = decisions or {}
        self.sessions = session or {}
        self.admins = {1}
        self.calls = 0

    async def session(self, bearer):
        return self.sessions.get(bearer)

    async def permission(self, endpoint, user_id):
        self.calls += 1
        return self.decisions.get((endpoint, user_id))

    async def sync_endpoints(self, endpoints):
        return EndpointSyncResult(1, 0, 0)

    async def is_admin(self, user_id):
        self.admin_calls = getattr(self, "admin_calls", 0) + 1
        return user_id in self.admins


class CachingTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.now = 1000.0
        self.inner = FakeClient({("e", 1): PermissionDecision("allow", 1, "a")})
        self.cache = CachingAuthClient(self.inner, 30, lambda: self.now)

    async def test_an_answer_is_reused_until_it_expires(self):
        for _ in range(3):
            await self.cache.permission("e", 1)
        self.assertEqual(self.inner.calls, 1)
        self.now += 29.9
        await self.cache.permission("e", 1)
        self.assertEqual(self.inner.calls, 1)
        self.now += 0.2
        await self.cache.permission("e", 1)
        self.assertEqual(self.inner.calls, 2)

    async def test_no_answer_and_error_answers_are_not_kept(self):
        self.assertIsNone(await self.cache.permission("other", 1))
        self.inner.decisions[("other", 1)] = PermissionDecision("")
        await self.cache.permission("other", 1)
        await self.cache.permission("other", 1)
        self.assertEqual(self.inner.calls, 3)

    async def test_other_users_and_endpoints_have_their_own_entry(self):
        await self.cache.permission("e", 1)
        await self.cache.permission("e", 2)
        await self.cache.permission("f", 1)
        self.assertEqual(self.inner.calls, 3)

    async def test_session_and_sync_pass_straight_through(self):
        self.inner.sessions["t"] = AuthSession(1, "a", "user")
        self.assertEqual(await self.cache.session("t"), AuthSession(1, "a", "user"))
        self.assertEqual(
            await self.cache.sync_endpoints([]), EndpointSyncResult(1, 0, 0)
        )


class PortTest(unittest.TestCase):
    def test_the_adapters_implement_the_port(self):
        self.assertIsInstance(FakeClient(), AuthClient)
        self.assertIsInstance(CachingAuthClient(FakeClient()), AuthClient)


class AuthenticatorWithAFakeClientTest(AuthTestCase):
    """The decisions need no http at all: the client is injected."""

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.fake = FakeClient(
            {("vm_start", 7): PermissionDecision("allow", 7, "ann")},
            {
                "tok": AuthSession(7, "ann", "user"),
                "adm": AuthSession(1, "root", "admin"),
            },
        )
        self.auth = DaasRemoteAuthenticator(
            self.auth.config, self.auth.cfg_http, self.fake
        )
        silence(self.auth)

        async def no_viewer(req):
            return QwebUser()

        self.auth.get_user_by_viewer_token = no_viewer

    async def test_allowed(self):
        user = await self.auth.verify_endpoint(request_with("tok"), route())
        self.assertEqual(user, QwebUser(7, "ann", True, "user"))

    async def test_no_answer_from_the_service_denies(self):
        user = await self.auth.verify_endpoint(request_with("tok"), route("unknown"))
        self.assertEqual(user, QwebUser())

    async def test_an_answer_without_user_denies_the_endpoint_but_allows_the_typed_permission(
        self,
    ):
        self.fake.decisions[("x", 7)] = PermissionDecision("allow")
        self.assertFalse(
            (
                await self.auth.verify_endpoint(request_with("tok"), route("x"))
            ).authenticated
        )
        self.assertTrue(
            await self.auth.verify_permission("x", QwebUser(7, "ann", True, "user"))
        )

    async def test_admin_skips_the_permission_call(self):
        await self.auth.verify_endpoint(request_with("adm"), route())
        self.assertEqual(self.fake.calls, 0)


if __name__ == "__main__":
    unittest.main()


class IsAdminTest(unittest.IsolatedAsyncioTestCase):
    async def test_the_answer_is_reused_and_a_no_is_asked_again_soon(self):
        now = [1000.0]
        inner = FakeClient()
        cache = CachingAuthClient(inner, 30, lambda: now[0])
        self.assertTrue(await cache.is_admin(1))
        self.assertTrue(await cache.is_admin(1))
        self.assertFalse(await cache.is_admin(7))
        self.assertFalse(await cache.is_admin(7))
        self.assertEqual(inner.admin_calls, 2)
        now[0] += 6  # a no is kept for 5 s only (it may be an error)
        await cache.is_admin(7)
        await cache.is_admin(1)
        self.assertEqual(inner.admin_calls, 3)
