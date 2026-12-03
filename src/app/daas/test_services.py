"""Services: the typed seam between the domain and its adapters."""

import unittest
from types import SimpleNamespace
from unittest import mock

from app.daas import services as module
from app.daas.container.docker.DockerRequest import DockerRequest
from app.daas.node.nodecontrol import NodeController
from app.daas.ports.container_runtime import ContainerRuntime
from app.daas.ports.host_network import HostNetwork
from app.daas.ports.hypervisor import Hypervisor
from app.daas.composition import build_services
from app.daas.services import (
    set_services_factory,
    ServiceUnavailable,
    Services,
    get_services,
    set_services,
)
from app.daas.vm import create_hypervisor


class FakeHypervisor:
    node = "pve"
    host_ip = "10.0.0.1"
    iso_folder = "/home/iso"
    image_folder = "/home/img"
    connected = True

    async def start(self):
        return True

    async def stop(self):
        return True

    def vm_address(self, vmid):
        return f"10.0.0.{vmid}"

    async def list_vms(self, vmnode): ...
    async def start_vm(self, vmnode, vmid): ...
    async def stop_vm(self, vmnode, vmid): ...
    async def suspend_vm(self, vmnode, vmid): ...
    async def resume_vm(self, vmnode, vmid): ...
    async def restart_vm(self, vmnode, vmid): ...
    async def vm_status(self, vmnode, vmid): ...
    async def create_vm(self, *a, **k): ...
    async def clone_vm(self, *a, **k): ...
    async def delete_vm(self, vmnode, vmid): ...
    async def get_vm_config(self, vmnode, vmid): ...
    async def configure_vm_for_install(self, *a, **k): ...
    async def configure_vm_as_baseimage(self, *a, **k): ...
    async def list_snapshots(self, vmnode, vmid): ...
    async def create_snapshot(self, *a, **k): ...
    async def rollback_snapshot(self, *a, **k): ...
    async def convert_to_template(self, *a, **k): ...
    async def start_vnc(self, *a, **k): ...


class FakeBackends:
    """Like runtime.backends: get(name) gives a backend with a component"""

    def __init__(self, **components):
        self.components = components

    def get(self, name):
        if name in self.components:
            return SimpleNamespace(component=self.components[name])
        return None


class ServicesTest(unittest.TestCase):
    def tearDown(self):
        set_services(None)

    def test_services_hand_out_what_they_were_given(self):
        hyp = FakeHypervisor()
        services = Services(hypervisor=hyp)
        self.assertIs(services.hypervisor, hyp)

    def test_the_internal_services_are_handed_out_too(self):
        limits, info = object(), object()
        services = Services(limits=limits, info=info)
        self.assertIs(services.limits, limits)
        self.assertIs(services.info, info)

    def test_a_missing_service_is_reported_by_name_when_it_is_used(self):
        services = Services()
        for name in ("hypervisor", "containers", "host_network", "limits", "info"):
            with self.assertRaises(ServiceUnavailable) as caught:
                getattr(services, name)
            self.assertIn(name, str(caught.exception))
        self.assertIsInstance(ServiceUnavailable("x"), LookupError)

    def test_build_picks_the_components_of_the_registered_backends(self):
        hyp = FakeHypervisor()
        services = build_services(FakeBackends(vm=hyp))
        self.assertIs(services.hypervisor, hyp)
        with self.assertRaises(ServiceUnavailable):
            services.containers

    def test_a_component_of_the_wrong_kind_is_not_taken(self):
        services = build_services(FakeBackends(vm=object()))
        with self.assertRaises(ServiceUnavailable):
            services.hypervisor

    def test_set_services_overrides_what_get_services_returns(self):
        fake = Services(hypervisor=FakeHypervisor())
        set_services(fake)
        self.assertIs(get_services(), fake)
        self.assertEqual(get_services().hypervisor.node, "pve")

    def test_without_a_runtime_and_without_set_the_error_is_clear(self):
        set_services(None)
        set_services_factory(None)
        with self.assertRaises(ServiceUnavailable):
            get_services()

    def test_without_set_the_registered_factory_builds_the_services(self):
        set_services(None)
        fake = Services(hypervisor=FakeHypervisor())
        set_services_factory(lambda: fake)
        self.addCleanup(set_services_factory, None)
        self.addCleanup(set_services, None)
        self.assertIs(get_services(), fake)

    def test_every_service_is_missing_until_given(self):
        services = Services()
        for name in (
            "files",
            "ceph",
            "proxy",
            "extensions",
            "tasks",
            "instances",
            "db_manager",
            "settings",
        ):
            with self.subTest(name):
                with self.assertRaises(ServiceUnavailable):
                    getattr(services, name)
        marker = object()
        self.assertIs(Services(files=marker).files, marker)


class DatabaseSeamTest(unittest.IsolatedAsyncioTestCase):
    def tearDown(self):
        set_services(None)

    async def test_the_database_comes_from_the_given_factory(self):
        calls = []

        async def factory():
            calls.append(1)
            return "db-facade"

        services = Services(database=factory)
        self.assertEqual(await services.database(), "db-facade")
        self.assertEqual(await services.database(), "db-facade")
        self.assertEqual(len(calls), 2)  # a fresh one per call, like get_database

    async def test_without_a_factory_the_connected_real_facade_is_used(self):
        async def fake_default():
            return "real-facade"

        with mock.patch.object(module, "_connected_database", fake_default):
            self.assertEqual(await Services().database(), "real-facade")

    async def test_domain_code_runs_against_a_fake_database(self):
        """create_response_url_start reads the instance and its connection from the database"""
        from app.daas.common.ctx import create_response_url_start

        class FakeDb:
            async def get_instance_by_id(self, id_instance):
                return SimpleNamespace(id=id_instance, id_con=5)

            async def get_guacamole_connection(self, con_id):
                return SimpleNamespace(viewer_url=f"https://viewer/{con_id}")

        async def factory():
            return FakeDb()

        set_services(Services(database=factory))
        result = await create_response_url_start(True, "inst-1")
        self.assertEqual(
            (result.response_code, result.response_url, result.id_instance),
            (200, "https://viewer/5", "inst-1"),
        )


class RealAdaptersTest(unittest.TestCase):
    """The real adapters are what the ports describe."""

    def test_the_adapter_classes_provide_every_member_of_their_port(self):
        for port, adapter, members in [
            (
                Hypervisor,
                type(create_hypervisor("proxmox", {})),
                ("node", "host_ip", "iso_folder", "start", "vm_address", "list_vms"),
            ),
            (
                ContainerRuntime,
                DockerRequest,
                ("service_container_names", "start_container"),
            ),
            (HostNetwork, NodeController, ("assign_address", "allow_forwarding")),
        ]:
            for member in members:
                self.assertTrue(
                    hasattr(adapter, member), f"{adapter.__name__}.{member}"
                )
                self.assertTrue(hasattr(port, member), f"{port.__name__}.{member}")


if __name__ == "__main__":
    unittest.main()
