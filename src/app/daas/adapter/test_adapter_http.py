import ssl
import unittest
from unittest import mock

from aiohttp import web

from app.daas.adapter.adapter_http import HttpAdapter, HttpAdapterConfig


class HttpAdapterTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client_ports = []

        async def handle(request):
            self.client_ports.append(request.transport.get_extra_info("peername")[1])
            return web.json_response({"ok": True})

        app = web.Application()
        app.router.add_route("*", "/{tail:.*}", handle)
        self.runner = web.AppRunner(app)
        await self.runner.setup()
        await web.TCPSite(self.runner, "127.0.0.1", 0).start()
        self.url = f"http://127.0.0.1:{self.runner.addresses[0][1]}/x"

    async def asyncTearDown(self):
        await self.runner.cleanup()

    def adapter(self, verify_tls=True):
        adapter = HttpAdapter(HttpAdapterConfig(verify_tls, False, False, False))
        self.addAsyncCleanup(adapter.close)
        return adapter

    async def test_requests_reuse_one_connection(self):
        adapter = self.adapter()
        for _ in range(5):
            response, data = await adapter.request("get", self.url)
            self.assertEqual((response.status, data), (200, {"ok": True}))
        self.assertEqual(len(set(self.client_ports)), 1)

    async def test_the_tls_context_is_built_once_not_for_every_request(self):
        adapter = self.adapter()
        with mock.patch(
            "ssl.create_default_context", wraps=ssl.create_default_context
        ) as made:
            for _ in range(5):
                await adapter.request("get", self.url)
        self.assertEqual(made.call_count, 1)

    async def test_without_verification_no_context_is_built(self):
        adapter = self.adapter(verify_tls=False)
        with mock.patch("ssl.create_default_context") as made:
            await adapter.request("get", self.url)
        made.assert_not_called()

    async def test_the_pool_is_closed_and_made_again_when_needed(self):
        adapter = self.adapter()
        await adapter.request("get", self.url)
        await adapter.close()
        response, _ = await adapter.request("get", self.url)
        self.assertEqual(response.status, 200)
