"""In-memory fakes for the characterization tests of the object lifecycle."""

import unittest
from types import SimpleNamespace
from typing import Optional
from unittest import mock

from app.daas.db.db_samples import SampleRegistry, SampleRegistryConfig
from app.daas.objects import base_object
from app.daas.objects.base_object import DaasBaseObject
from app.daas.ports.hypervisor import HypervisorResponse
from app.daas.services import Services, set_services
from app.kernel.results import CommandResult


class FakeDatabase:
    """The database facade as the objects use it: dicts, the same lookups as the real queries."""

    def __init__(self):
        self.objects: dict = {}
        self.instances: dict = {}
        self.environments: dict = {}
        self.connections: dict = {}
        self.files: dict = {}
        self.calls: list[tuple] = []
        self.next_vmid = 200

    def _log(self, name, *args):
        self.calls.append((name, *args))

    # objects
    async def get_daas_object(self, id):
        return self.objects.get(id)

    async def create_daas_object(self, obj):
        self._log("create_daas_object", obj.id)
        self.objects[obj.id] = obj
        return True

    async def update_daas_object(self, obj):
        self._log(
            "update_daas_object", obj.id, obj.object_mode, obj.object_mode_extended
        )
        self.objects[obj.id] = obj
        return True

    async def delete_daas_object(self, obj):
        self._log("delete_daas_object", obj.id)
        self.objects.pop(obj.id, None)
        return True

    async def suggest_vmid(self):
        self.next_vmid += 1
        return self.next_vmid

    # instances: by object id the first instance of the object, by environment id the first of the environment
    async def create_instance(self, inst):
        self._log("create_instance", inst.id, inst.id_app, inst.host, inst.container)
        self.instances[inst.id] = inst
        return True

    async def update_instance(self, inst):
        self._log("update_instance", inst.id)
        self.instances[inst.id] = inst
        return True

    async def delete_instance(self, inst):
        self._log("delete_instance", inst.id)
        self.instances.pop(inst.id, None)
        return True

    async def get_instance_by_id(self, id):
        return self.instances.get(id)

    async def get_instance_by_objid(self, id):
        return next((i for i in self.instances.values() if i.id_app == id), None)

    async def get_instance_by_envid(self, id):
        return next((i for i in self.instances.values() if i.id_env == id), None)

    # environments
    async def create_environment(self, env):
        self._log("create_environment", env.id, env.name)
        self.environments[env.id] = env
        return True

    async def update_environment(self, env):
        self._log("update_environment", env.id, env.state)
        self.environments[env.id] = env
        return True

    async def delete_environment(self, env):
        self._log("delete_environment", env.id)
        self.environments.pop(env.id, None)
        return True

    async def get_environment(self, id):
        return self.environments.get(id)

    async def get_environment_by_name(self, id_object, name):
        return next(
            (
                e
                for e in self.environments.values()
                if e.id_object == id_object and e.name == name
            ),
            None,
        )

    async def get_environments_by_object(self, id_object):
        return [e for e in self.environments.values() if e.id_object == id_object]

    # connections and files
    async def get_guacamole_connection(self, id):
        return self.connections.get(id)

    async def create_guacamole_connection(self, con):
        self.connections[con.id] = con
        return True

    async def delete_connection(self, con):
        self.connections.pop(getattr(con, "id", con), None)
        return True

    async def get_file(self, id):
        return self.files.get(id)

    async def update_application(self, app):
        return True


class FakeContainers:
    """A ContainerRuntime that records what it was asked to do."""

    def __init__(self):
        self.calls: list[tuple] = []
        self.start_code = 0
        self.delete_image_result = CommandResult(0, "", "")
        self.ip = "172.17.0.9"

    async def start_container(
        self,
        image,
        name,
        cpus,
        memory_b,
        privileged=False,
        ports=None,
        volumes=None,
        env=None,
    ):
        self.last_env = env
        self.calls.append(
            ("start_container", image, name, cpus, memory_b, privileged, ports, volumes)
        )
        return CommandResult(self.start_code, name if self.start_code == 0 else "", "")

    async def stop_container(self, name, force):
        self.calls.append(("stop_container", name, force))
        return CommandResult(0, name, "")

    async def build_image(self, dockerfile, tag):
        self.calls.append(("build_image", dockerfile, tag))
        return CommandResult(0, "built", "")

    async def delete_image(self, tag=""):
        self.calls.append(("delete_image", tag))
        return self.delete_image_result

    async def inspect_image(self, tag):
        self.calls.append(("inspect_image", tag))
        return {"Id": tag}

    async def container_ip(self, name):
        self.calls.append(("container_ip", name))
        return self.ip

    def service_container_names(self):
        return []

    async def list_images(self, detailed=False):
        return []

    async def list_containers(self, include_stats=False):
        return []

    async def container_logs(self, name):
        return CommandResult(0, "", "")

    async def container_state(self, name):
        return None

    async def daemon_info(self):
        return {}


class FakeHypervisor:
    """A Hypervisor that records what it was asked to do."""

    node = "pve"
    host_ip = "10.0.0.1"
    iso_folder = "/home/daas-iso"
    image_folder = "/home/daas-img"
    connected = True

    async def start(self):
        return True

    async def stop(self):
        return True

    def __init__(self):
        self.calls: list[tuple] = []
        self.start_status = 200
        self.delete_reply = (HypervisorResponse(200), {"exitstatus": "OK"})
        self.vms: list[dict] = []
        self.snapshot_reply = (HypervisorResponse(200), {"exitstatus": "OK"})

    def vm_address(self, vmid):
        return f"192.168.223.{vmid}"

    async def start_vm(self, vmnode, vmid):
        self.calls.append(("start_vm", vmnode, vmid))
        return HypervisorResponse(self.start_status), {}

    async def stop_vm(self, vmnode, vmid):
        self.calls.append(("stop_vm", vmnode, vmid))
        return HypervisorResponse(200), {}

    async def create_snapshot(self, vmnode, vmid, snapname, desc):
        self.calls.append(("create_snapshot", vmnode, vmid, snapname, desc))
        return self.snapshot_reply

    async def delete_vm(self, vmnode, vmid):
        self.calls.append(("delete_vm", vmnode, vmid))
        return self.delete_reply

    async def list_vms(self, vmnode):
        self.calls.append(("list_vms", vmnode))
        return HypervisorResponse(200), {"data": self.vms}


class FakeBroker:
    """An InstanceBroker that records what it was asked to do."""

    def __init__(self):
        self.calls: list[tuple] = []
        self.fail = False
        self.machines = False

    def login_file(self, name):
        return f"DAAS_BROKER_USER=user-of-{name}\n"

    async def prepare(self, name):
        self.calls.append(("prepare", name))
        if self.fail:
            raise RuntimeError("broker down")
        return {"DAAS_BROKER_USER": f"user-of-{name}"}

    def bind(self, address, name):
        self.calls.append(("bind", address, name))

    async def release(self, name, address=""):
        self.calls.append(("release", name, address))


class FakeLimits:
    def __init__(self):
        self.allow = True
        self.asked: list = []

    async def verify_demand(self, userid, info):
        self.asked.append((userid, info))
        return self.allow


class ObjectWorldTestCase(unittest.IsolatedAsyncioTestCase):
    """Installs the fakes as the services of the domain for one test and removes them afterwards."""

    def setUp(self):
        self.db = FakeDatabase()
        self.containers = FakeContainers()
        self.hypervisor = FakeHypervisor()
        self.limits = FakeLimits()
        # a test class that wants broker logins sets `broker_factory = FakeBroker`
        self.broker = getattr(self, "broker_factory", lambda: None)()
        self.info = SimpleNamespace(
            config=SimpleNamespace(excluded_object_properties=["os_password"])
        )

        async def database():
            return self.db

        set_services(
            Services(
                database=database,
                containers=self.containers,
                hypervisor=self.hypervisor,
                limits=self.limits,
                info=self.info,
                broker=self.broker,
            )
        )
        self.system_tasks: list[tuple] = []

        async def run_system_task(tasktype, id_owner, id_object, id_instance):
            self.system_tasks.append((tasktype, id_owner, id_object, id_instance))
            return None

        async def no_object_tasks(self_):
            return None

        patches = [
            mock.patch.object(base_object, "run_system_task", run_system_task),
            mock.patch.object(DaasBaseObject, "_kill_object_tasks", no_object_tasks),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(set_services, None)

    # object builders (the demo objects of the sample registry)
    def sample_registry(self) -> SampleRegistry:
        return SampleRegistry(
            SampleRegistryConfig(
                shared_owner=0, default_owner=0, default_resolution="max"
            )
        )

    def container(self, name: str = "contx11"):
        obj = next(
            o for o in self.sample_registry().create_demo_containers() if o.id == name
        )
        self.db.objects[obj.id] = obj
        return obj

    def machine(self, index: int = 0):
        obj = self.sample_registry().create_demo_machines()[index]
        self.db.objects[obj.id] = obj
        return obj

    @staticmethod
    def silence(*objs: Optional[object]):
        for obj in objs:
            if obj is not None and hasattr(obj, "_log_info"):
                obj._log_info = obj._log_error = obj._log_warn = obj._log_debug = (
                    lambda *a, **k: None
                )
