"""DaasRemoteAuthenticator against a fake auth service: exact requests and decisions.

Only the public behaviour is used (verify_user, verify_endpoint, verify_permission,
start_endpoint_sync), so the tests hold for any internal structure.
"""

import unittest
from unittest import mock

from aiohttp import web

from app.daas.adapter.adapter_http import HttpAdapterConfig
from app.daas.auth import auth_daas_remote as module
from app.daas.auth.auth_daas_remote import DaasRemoteAuthenticator
from app.qweb.auth.auth_qweb import QwebUser
from app.qweb.blueprints.blueprint_info import (
    AuthenticationMode,
    BlueprintInfo,
    ConcurrencyMode,
)
from app.qweb.common.config import (
    QwebAuthenticatorConfig,
    QwebLocalAuthenticatorConfig,
    QwebRemoteAuthenticatorConfig,
)
from app.qweb.processing.processor import (
    ApiProcessorAction,
    ProcessorRequest,
    ProcessorRequestContext,
    ProcessorType,
)

USERS = {"tok-ann": (7, "ann", "user"), "tok-root": (1, "root", "admin")}


class FakeAuthService:
    """The parts of the Java auth service the backend talks to."""

    def __init__(self):
        self.requests: list[dict] = []
        self.token_requests = 0
        self.permissions: dict[tuple[str, int], dict | int] = {}
        self.reject_own_token_times = 0
        self.sync_answers: list[int] = []

    async def handle(self, request: web.Request) -> web.Response:
        path = request.path
        entry = {
            "method": request.method,
            "path": path,
            "auth": request.headers.get("Authorization"),
            "content_type": request.headers.get("Content-Type"),
            "accept": request.headers.get("Accept"),
        }
        if path == "/oauth2/user/token":
            self.token_requests += 1
            entry["form"] = dict(await request.post())
            self.requests.append(entry)
            return web.json_response(
                {
                    "token_type": "Bearer",
                    "expires_in": 3600,
                    "access_token": f"OWN{self.token_requests}",
                    "refresh_token": "r",
                }
            )
        entry["json"] = await request.json() if request.can_read_body else None
        self.requests.append(entry)
        bearer = (entry["auth"] or "").removeprefix("Bearer ")
        if bearer.startswith("OWN") and self.reject_own_token_times > 0:
            self.reject_own_token_times -= 1
            return web.json_response({}, status=401)
        if path == "/oauth2/user/session":
            user = USERS.get(bearer)
            if user is None:
                return web.json_response({}, status=401)
            return web.json_response(
                {"user_id": user[0], "name": user[1], "role": user[2]}
            )
        if path.startswith("/permissions/"):
            _, _, endpoint, userid = path.split("/")
            answer = self.permissions.get(
                (endpoint, int(userid)),
                {"result": "deny", "user": {"id": int(userid), "name": "x"}},
            )
            if isinstance(answer, int):
                return web.json_response({}, status=answer)
            return web.json_response(answer)
        if path == "/endpoints/sync":
            status = self.sync_answers.pop(0) if self.sync_answers else 200
            if status != 200:
                return web.json_response({}, status=status)
            return web.json_response({"added": 2, "updated": 1, "deleted": 0})
        return web.json_response({}, status=404)

    def of(self, path_prefix: str) -> list[dict]:
        return [r for r in self.requests if r["path"].startswith(path_prefix)]


def allow(user_id=7, name="ann"):
    return {"result": "allow", "user": {"id": user_id, "name": name}}


def request_with(bearer: str, args=None) -> ProcessorRequest:
    return ProcessorRequest(
        url="/x",
        path="x",
        bearer=bearer,
        token="",
        proctype=ProcessorType.API,
        apitask="T",
        action=ApiProcessorAction.JSON,
        content_type="application/json",
        static_args={},
        request_context=ProcessorRequestContext(None, None, args or {}),
    )


def route(name="vm_start", mode=AuthenticationMode.ALL, **kw) -> BlueprintInfo:
    return BlueprintInfo(
        endpoint_id=1,
        name=name,
        url=f"/{name}",
        methods=["POST"],
        auth_params=mode,
        conc_params=ConcurrencyMode.NONE,
        processor_action=ApiProcessorAction.JSON,
        processor=ProcessorType.API,
        description=f"does {name}",
        **kw,
    )


def silence(obj, depth=0):
    """No real log files in a unit test: mute every logger reachable from obj"""
    if depth > 3 or obj is None or isinstance(obj, (str, int, float, bool, dict, list)):
        return
    if hasattr(obj, "_log_info"):
        obj._log_info = obj._log_error = obj._log_warn = obj._log_debug = (
            lambda *a, **k: None
        )
    for value in list(getattr(obj, "__dict__", {}).values()):
        silence(value, depth + 1)


class AuthTestCase(unittest.IsolatedAsyncioTestCase):
    endpoint_checks = True

    async def asyncSetUp(self):
        self.service = FakeAuthService()
        app = web.Application()
        app.router.add_route("*", "/{tail:.*}", self.service.handle)
        self.runner = web.AppRunner(app)
        await self.runner.setup()
        await web.TCPSite(self.runner, "127.0.0.1", 0).start()
        port = self.runner.addresses[0][1]
        cfg = QwebAuthenticatorConfig(
            authenticator_type="remote",
            enable_auth_user=True,
            enable_auth_token=True,
            enable_auth_endpoint=self.endpoint_checks,
            enable_entity_verification=True,
            enable_verify_tls=False,
            enable_logging=False,
            enable_log_entity_verification=False,
            enable_log_requests=False,
            enable_log_results=False,
            local=QwebLocalAuthenticatorConfig(5, "default_user"),
            remote=QwebRemoteAuthenticatorConfig(
                f"http://127.0.0.1:{port}", "test-client", "admin", "svc@x", "pw"
            ),
        )
        self.auth = DaasRemoteAuthenticator(
            cfg, HttpAdapterConfig(False, False, False, False)
        )
        silence(self.auth)

        async def no_viewer_token(req):
            # the database is not part of this test: no viewer token was given
            return await self.auth.return_default_user(False)

        self.auth.get_user_by_viewer_token = no_viewer_token

    async def asyncTearDown(self):
        await self.runner.cleanup()


class VerifyUserTest(AuthTestCase):
    async def test_a_valid_session_gives_the_user_with_role(self):
        user = await self.auth.verify_user(request_with("tok-ann"), route())
        self.assertEqual(user, QwebUser(7, "ann", True, "user"))
        request = self.service.of("/oauth2/user/session")[0]
        self.assertEqual(
            (request["method"], request["auth"]), ("GET", "Bearer tok-ann")
        )
        self.assertEqual(request["accept"], "application/json")

    async def test_the_users_token_is_checked_directly_without_the_own_login(self):
        await self.auth.verify_user(request_with("tok-ann"), route())
        self.assertEqual(self.service.token_requests, 0)

    async def test_an_unknown_token_is_not_authenticated(self):
        user = await self.auth.verify_user(request_with("nope"), route())
        self.assertFalse(user.authenticated)

    async def test_an_empty_bearer_asks_nobody(self):
        user = await self.auth.verify_user(request_with(""), route())
        self.assertFalse(user.authenticated)
        self.assertEqual(self.service.requests, [])

    async def test_a_viewer_token_wins_over_the_session(self):
        viewer = QwebUser(9, "viewer", True)

        async def fake_viewer(req):
            return viewer

        self.auth.get_user_by_viewer_token = fake_viewer
        user = await self.auth.verify_user(request_with("tok-ann"), route())
        self.assertEqual(user, viewer)
        self.assertEqual(self.service.requests, [])

    async def test_a_viewer_token_is_ignored_for_user_only_routes(self):
        async def fake_viewer(req):
            return QwebUser(9, "viewer", True)

        self.auth.get_user_by_viewer_token = fake_viewer
        user = await self.auth.verify_user(
            request_with("tok-ann"), route(mode=AuthenticationMode.USER)
        )
        self.assertEqual(user.id_user, 7)


class VerifyEndpointTest(AuthTestCase):
    async def test_an_allowed_endpoint_returns_the_user_of_the_answer(self):
        self.service.permissions[("vm_start", 7)] = allow(7, "ann")
        user = await self.auth.verify_endpoint(request_with("tok-ann"), route())
        self.assertEqual(user, QwebUser(7, "ann", True, "user"))

    async def test_the_permission_is_asked_with_the_own_service_login(self):
        self.service.permissions[("vm_start", 7)] = allow()
        await self.auth.verify_endpoint(request_with("tok-ann"), route())
        form = self.service.of("/oauth2/user/token")[0]["form"]
        self.assertEqual(
            form,
            {
                "username": "svc@x",
                "password": "pw",
                "client_id": "test-client",
                "grant_type": "password",
                "scope": "admin",
            },
        )
        permission = self.service.of("/permissions/")[0]
        self.assertEqual(
            (permission["method"], permission["path"]),
            ("GET", "/permissions/vm_start/7"),
        )
        self.assertEqual(permission["auth"], "Bearer OWN1")

    async def test_a_denied_endpoint_is_not_authenticated(self):
        user = await self.auth.verify_endpoint(request_with("tok-ann"), route())
        self.assertEqual(user, QwebUser())

    async def test_an_unknown_session_never_reaches_the_permission_check(self):
        user = await self.auth.verify_endpoint(request_with("nope"), route())
        self.assertFalse(user.authenticated)
        self.assertEqual(self.service.of("/permissions/"), [])

    async def test_admins_are_let_through_without_asking(self):
        user = await self.auth.verify_endpoint(request_with("tok-root"), route())
        self.assertEqual(user, QwebUser(1, "root", True, "admin"))
        self.assertEqual(self.service.of("/permissions/"), [])

    async def test_answers_are_reused_for_the_same_user_and_endpoint(self):
        self.service.permissions[("vm_start", 7)] = allow()
        for _ in range(3):
            await self.auth.verify_endpoint(request_with("tok-ann"), route())
        self.assertEqual(len(self.service.of("/permissions/")), 1)

    async def test_denials_are_reused_too(self):
        for _ in range(2):
            await self.auth.verify_endpoint(request_with("tok-ann"), route())
        self.assertEqual(len(self.service.of("/permissions/")), 1)

    async def test_other_endpoints_are_asked_separately_with_one_service_login(self):
        self.service.permissions[("vm_start", 7)] = allow()
        self.service.permissions[("vm_stop", 7)] = allow()
        await self.auth.verify_endpoint(request_with("tok-ann"), route("vm_start"))
        await self.auth.verify_endpoint(request_with("tok-ann"), route("vm_stop"))
        self.assertEqual(len(self.service.of("/permissions/")), 2)
        self.assertEqual(self.service.token_requests, 1)

    async def test_errors_are_not_cached(self):
        self.service.permissions[("vm_start", 7)] = 500
        user = await self.auth.verify_endpoint(request_with("tok-ann"), route())
        self.assertFalse(user.authenticated)
        self.service.permissions[("vm_start", 7)] = allow()
        user = await self.auth.verify_endpoint(request_with("tok-ann"), route())
        self.assertTrue(user.authenticated)
        self.assertEqual(len(self.service.of("/permissions/")), 2)

    async def test_a_rejected_service_token_is_renewed_once_and_the_call_repeated(self):
        self.service.permissions[("vm_start", 7)] = allow()
        self.service.reject_own_token_times = 1
        user = await self.auth.verify_endpoint(request_with("tok-ann"), route())
        self.assertTrue(user.authenticated)
        self.assertEqual(self.service.token_requests, 2)
        auths = [r["auth"] for r in self.service.of("/permissions/")]
        self.assertEqual(auths, ["Bearer OWN1", "Bearer OWN2"])


class EndpointChecksOffTest(AuthTestCase):
    endpoint_checks = False

    async def test_a_verified_user_is_enough(self):
        user = await self.auth.verify_endpoint(request_with("tok-ann"), route())
        self.assertEqual(user, QwebUser(7, "ann", True, "user"))
        self.assertEqual(self.service.of("/permissions/"), [])


class VerifyPermissionTest(AuthTestCase):
    async def test_allow_deny_and_admin(self):
        self.service.permissions[("vm_start_vm", 7)] = allow()
        ann = QwebUser(7, "ann", True, "user")
        self.assertTrue(await self.auth.verify_permission("vm_start_vm", ann))
        self.assertFalse(await self.auth.verify_permission("vm_stop_vm", ann))
        admin = QwebUser(1, "root", True, "admin")
        self.assertTrue(await self.auth.verify_permission("anything", admin))
        self.assertEqual(len(self.service.of("/permissions/")), 2)

    async def test_everything_is_allowed_when_endpoint_checks_are_off(self):
        self.auth.config.enable_auth_endpoint = False
        self.assertTrue(
            await self.auth.verify_permission("x", QwebUser(7, "ann", True, "user"))
        )
        self.assertEqual(self.service.requests, [])


class EndpointSyncTest(AuthTestCase):
    async def test_the_route_names_are_sent_sorted_with_their_descriptions(self):
        routes = [
            route("vm_stop"),
            (
                route("vm_start", permission_type=lambda *a: "vm")
                if False
                else route("vm_start")
            ),
            route("public", mode=AuthenticationMode.NONE),
        ]
        self.auth.start_endpoint_sync(routes)
        await self.auth.endpoint_sync_task
        request = self.service.of("/endpoints/sync")[0]
        self.assertEqual(
            (request["method"], request["content_type"]), ("PUT", "application/json")
        )
        self.assertEqual(
            request["json"],
            {
                "endpoints": [
                    {"functionName": "vm_start", "description": "does vm_start"},
                    {"functionName": "vm_stop", "description": "does vm_stop"},
                ]
            },
        )
        self.assertEqual(request["auth"], "Bearer OWN1")

    async def test_a_failed_sync_is_tried_again(self):
        self.service.sync_answers = [500, 200]
        with mock.patch.object(module, "ENDPOINT_SYNC_RETRY_SECONDS", 0.01):
            self.auth.start_endpoint_sync([route()])
            await self.auth.endpoint_sync_task
        self.assertEqual(len(self.service.of("/endpoints/sync")), 2)


if __name__ == "__main__":
    unittest.main()
