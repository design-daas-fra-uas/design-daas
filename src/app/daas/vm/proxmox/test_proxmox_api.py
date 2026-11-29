"""ApiProxmox against a fake Proxmox server: exact requests, results and error handling."""

import json
import unittest
from unittest import mock

from aiohttp import web

from app.daas.adapter.adapter_http import HttpAdapterConfig
from app.daas.ports.hypervisor import Hypervisor, HypervisorResponse
from app.daas.vm.proxmox.ProxmoxApi import ApiProxmox, ProxmoxApiConfig
from app.daas.vm.proxmox.ProxmoxHostSetup import ProxmoxHostSetup
from app.daas.vm.proxmox.ProxmoxRestRequest import ProxmoxRestConfig

NODE = "pve"
DONE = {"status": "stopped", "exitstatus": "OK"}


class FakeProxmox:
    """Records every request; answers like Proxmox: operations return a task id, tasks are done at once."""

    def __init__(self):
        self.requests: list[dict] = []
        self.status_override: dict[str, int] = {}
        self.tickets = 0

    async def handle(self, request: web.Request) -> web.Response:
        body = await request.text()
        path = request.path.removeprefix("/api2/json/")
        if path == "access/ticket":
            self.tickets += 1
            return web.json_response(
                {"data": {"ticket": "TICKET", "CSRFPreventionToken": "CSRF"}}
            )
        self.requests.append(
            {
                "method": request.method,
                "path": path,
                "query": dict(request.query),
                "body": json.loads(body) if body else None,
                "csrf": request.headers.get("CSRFPreventionToken"),
                "cookie": request.headers.get("Cookie"),
            }
        )
        for prefix, status in self.status_override.items():
            if path.startswith(prefix):
                return web.json_response({"data": None}, status=status)
        if "/tasks/" in path:
            return web.json_response({"data": DONE})
        if request.method == "GET":
            return web.json_response({"data": [{"vmid": 5}]})
        if path.endswith("/monitor"):
            return web.json_response({"data": ""})
        return web.json_response({"data": "UPID:pve:0001"})


class ProxmoxTestCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.fake = FakeProxmox()
        app = web.Application()
        app.router.add_route("*", "/{tail:.*}", self.fake.handle)
        self.runner = web.AppRunner(app)
        await self.runner.setup()
        site = web.TCPSite(self.runner, "127.0.0.1", 0)
        await site.start()
        port = self.runner.addresses[0][1]
        self.api = ApiProxmox(
            ProxmoxApiConfig(
                node=NODE,
                hostIp="192.168.123.11",
                prefixip="192.168.223",
                main_folder="/home",
                storage_iso="daas-iso",
                storage_img="daas-img",
                storage_ceph="daas-ceph",
                bridge_name_daas="vmbr0",
                bridge_cidr_daas="x",
                bridge_gw_daas="",
                bridge_adapter_daas="",
                bridge_name_inst="vmbr1",
                bridge_cidr_inst="x",
                bridge_name_ceph="vmbr8",
                bridge_cidr_ceph="x",
                bridge_name_cluster="vmbr9",
                bridge_cidr_cluster="x",
                prefixmac="de:ad:be:ef:00",
            ),
            ProxmoxRestConfig(
                "daas@pve",
                "pw",
                f"http://127.0.0.1:{port}/api2/json",
                "access/ticket",
                3600,
            ),
            HttpAdapterConfig(False, False, False, False),
        )
        for obj in (self.api, self.api.rest, self.api.rest.rest, self.api.config_store):
            obj._log_info = obj._log_error = obj._log_debug = lambda *a, **k: None

    async def asyncTearDown(self):
        await self.runner.cleanup()

    def last(self) -> dict:
        return self.fake.requests[-1]


class VmOperationsTest(ProxmoxTestCase):
    async def test_start_and_stop_post_to_the_status_endpoints_and_wait_for_the_task(
        self,
    ):
        for call, action in (
            (self.api.start_vm, "start"),
            (self.api.stop_vm, "stop"),
        ):
            response, data = await call(NODE, 5)
            self.assertEqual(response.status, 200)
            self.assertEqual(data, DONE)
            request = [
                r for r in self.fake.requests if r["path"].endswith(f"status/{action}")
            ][0]
            self.assertEqual(request["method"], "POST")
            self.assertEqual(request["path"], f"nodes/pve/qemu/5/status/{action}")
        self.assertTrue(any("/tasks/" in r["path"] for r in self.fake.requests))

    async def test_requests_carry_the_session_and_one_ticket_is_reused(self):
        await self.api.list_vms(NODE)
        await self.api.list_vms(NODE)
        self.assertEqual(self.fake.tickets, 1)
        self.assertEqual(self.last()["csrf"], "CSRF")
        self.assertEqual(self.last()["cookie"], "PVEAuthCookie=TICKET")

    async def test_list(self):
        response, data = await self.api.list_vms(NODE)
        self.assertEqual(response.status, 200)
        self.assertEqual(data, {"data": [{"vmid": 5}]})
        self.assertEqual(
            (self.last()["method"], self.last()["path"]), ("GET", "nodes/pve/qemu/")
        )

    async def test_clone(self):
        await self.api.clone_vm(NODE, 5, 9)
        request = [r for r in self.fake.requests if r["path"].endswith("/clone")][0]
        self.assertEqual(request["path"], "nodes/pve/qemu/5/clone")
        self.assertEqual(request["body"], {"newid": 9, "name": "vm-9"})
        await self.api.clone_vm(NODE, 5, 10, snapname="snap1")
        request = [r for r in self.fake.requests if r["path"].endswith("/clone")][-1]
        self.assertEqual(
            request["body"], {"newid": 10, "name": "vm-10", "snapname": "snap1"}
        )

    async def test_delete(self):
        await self.api.delete_vm(NODE, 5)
        request = [r for r in self.fake.requests if r["method"] == "DELETE"][0]
        self.assertEqual(request["path"], "nodes/pve/qemu/5")

    async def test_config_snapshots_and_template(self):
        await self.api.get_vm_config(NODE, 5)
        self.assertEqual(
            (self.last()["method"], self.last()["path"]),
            ("GET", "nodes/pve/qemu/5/config"),
        )
        await self.api.list_snapshots(NODE, 5)
        self.assertEqual(self.last()["path"], "nodes/pve/qemu/5/snapshot")
        await self.api.create_snapshot(NODE, 5, "s1", "first")
        create = [
            r
            for r in self.fake.requests
            if r["method"] == "POST" and r["path"].endswith("/snapshot")
        ][0]
        self.assertEqual(
            create["body"], {"snapname": "s1", "description": "first", "vmstate": 1}
        )
        await self.api.rollback_snapshot(NODE, 5, "s1")
        rollback = [r for r in self.fake.requests if r["path"].endswith("/rollback")][0]
        self.assertEqual(rollback["path"], "nodes/pve/qemu/5/snapshot/s1/rollback")
        self.assertEqual(rollback["body"], {"snapname": "s1"})
        await self.api.convert_to_template(NODE, 5, "virtio0")
        template = [r for r in self.fake.requests if r["path"].endswith("/template")][0]
        self.assertEqual(template["body"], {"disk": "virtio0"})

    async def test_start_vnc_sets_the_password_then_removes_the_expiry(self):
        response, _ = await self.api.start_vnc(NODE, 5, "secret")
        self.assertEqual(response.status, 200)
        commands = [
            r["query"]["command"]
            for r in self.fake.requests
            if r["path"].endswith("/monitor")
        ]
        self.assertEqual(
            commands,
            ["set_password vnc secret -d vnc2", "expire_password vnc never -d vnc2"],
        )

    async def test_create_sends_the_config_and_sets_args_with_qm(self):
        calls = []

        class Proc:
            returncode = 0

            async def communicate(self):
                return b"", b""

        async def fake_exec(*argv, **kwargs):
            calls.append(argv)
            return Proc()

        with mock.patch("asyncio.create_subprocess_exec", fake_exec):
            response, _ = await self.api.create_vm(
                NODE, 101, "vm", "l26", 2, 2048, 10, False, "debian.iso", "de"
            )
        self.assertEqual(response.status, 200)
        body = [
            r
            for r in self.fake.requests
            if r["method"] == "POST" and r["path"] == "nodes/pve/qemu/"
        ][0]["body"]
        self.assertNotIn("args", body)
        self.assertEqual(body["net0"], "virtio=de:ad:be:ef:00:65,bridge=vmbr1")
        self.assertEqual((body["vmid"], body["cores"], body["memory"]), (101, 2, 2048))
        self.assertEqual(
            calls,
            [("qm", "set", "101", "--args", "-k de -vnc 0.0.0.0:101,password=on")],
        )

    async def test_create_reports_failure_when_qm_set_fails(self):
        class Proc:
            returncode = 1

            async def communicate(self):
                return b"", b"denied"

        async def fake_exec(*argv, **kwargs):
            return Proc()

        with mock.patch("asyncio.create_subprocess_exec", fake_exec):
            response, data = await self.api.create_vm(
                NODE, 101, "vm", "l26", 2, 2048, 10, False, "debian.iso", "de"
            )
        self.assertEqual((response, data), (None, {}))


class PortTest(ProxmoxTestCase):
    async def test_api_proxmox_is_a_hypervisor(self):
        self.assertIsInstance(self.api, Hypervisor)

    async def test_answers_use_the_port_type_not_an_http_library_type(self):
        response, _ = await self.api.list_vms(NODE)
        self.assertIsInstance(response, HypervisorResponse)
        self.assertEqual(response, HypervisorResponse(200, "OK"))
        response, _ = await self.api.start_vm(NODE, 5)
        self.assertIsInstance(response, HypervisorResponse)


class HostSetupTest(ProxmoxTestCase):
    def setup_component(self) -> ProxmoxHostSetup:
        setup = ProxmoxHostSetup(self.api.rest, self.api.config_prox)
        setup._log_info = setup._log_error = setup._log_debug = lambda *a, **k: None
        return setup

    async def test_nothing_is_created_when_storages_and_bridges_exist(self):
        self.assertEqual(await self.setup_component().configure_services(), 0)
        posts = [r for r in self.fake.requests if r["method"] in ("POST", "PUT")]
        self.assertEqual(posts, [])
        checked = [r["path"] for r in self.fake.requests]
        self.assertEqual(
            checked,
            [
                "nodes/pve/storage/daas-iso/status",
                "nodes/pve/storage/daas-img/status",
                "nodes/pve/network/vmbr0",
                "nodes/pve/network/vmbr1",
                "nodes/pve/network/vmbr8",
                "nodes/pve/network/vmbr9",
            ],
        )

    async def test_a_missing_storage_is_created(self):
        self.fake.status_override["nodes/pve/storage/daas-iso/status"] = 500
        self.assertEqual(await self.setup_component().configure_storage_iso(), 0)
        create = [r for r in self.fake.requests if r["method"] == "POST"][0]
        self.assertEqual(create["path"], "storage")
        self.assertEqual(
            create["body"],
            {
                "storage": "daas-iso",
                "type": "dir",
                "path": "/home/daas-iso",
                "content": "iso",
            },
        )

    async def test_a_missing_bridge_is_created_and_applied(self):
        self.fake.status_override["nodes/pve/network/vmbr1"] = 500
        self.assertEqual(await self.setup_component().configure_network(), 0)
        post = [r for r in self.fake.requests if r["method"] == "POST"][0]
        self.assertEqual(post["path"], "nodes/pve/network")
        self.assertEqual(
            post["body"],
            {
                "iface": "vmbr1",
                "type": "bridge",
                "cidr": "x",
                "bridge_ports": "",
                "autostart": True,
            },
        )
        put = [r for r in self.fake.requests if r["method"] == "PUT"][0]
        self.assertEqual(put["path"], "nodes/pve/network")


class ErrorsTest(ProxmoxTestCase):
    async def test_http_errors_are_returned_with_their_status(self):
        self.fake.status_override["nodes/pve/qemu/5/config"] = 500
        response, _ = await self.api.get_vm_config(NODE, 5)
        self.assertEqual(response.status, 500)

    async def test_connection_test(self):
        self.assertTrue(await self.api.connection_test())


if __name__ == "__main__":
    unittest.main()


class ProxmoxConfigDefaultsTest(unittest.TestCase):
    def test_addresses_follow_host_number(self):
        cfg = ProxmoxApiConfig(host_number=21)
        self.assertEqual(cfg.hostIp, "192.168.123.21")
        self.assertEqual(cfg.bridge_cidr_inst, "192.168.223.21/24")
        self.assertEqual(cfg.bridge_cidr_ceph, "192.168.100.21/24")
        self.assertEqual(cfg.bridge_cidr_cluster, "192.168.200.21/24")

    def test_explicit_address_wins(self):
        cfg = ProxmoxApiConfig(hostIp="10.0.0.5", bridge_cidr_daas="10.0.0.5/16")
        self.assertEqual(cfg.hostIp, "10.0.0.5")
        self.assertEqual(cfg.bridge_cidr_daas, "10.0.0.5/16")
        self.assertEqual(cfg.bridge_cidr_inst, "192.168.223.11/24")

    def test_old_vm_toml_still_loads(self):
        cfg = ProxmoxApiConfig(
            node="pve1", hostIp="192.168.123.11", prefixip="192.168.223"
        )
        self.assertEqual(cfg.node, "pve1")
