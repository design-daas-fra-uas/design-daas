"""The sizes of an object are bytes, whatever unit the API of its kind uses."""

import unittest
from unittest import mock

from app.daas.common.units import GIB
from app.daas.objects import object_machine
from app.daas.testing.fakes import ObjectWorldTestCase
from app.plugins.platform.phases.phases_tasks import (
    DEFAULT_CNT_DISKSIZE,
    DEFAULT_CNT_MEMORY,
    DEFAULT_VM_MEMORY,
)


class ContainerUnitsTest(ObjectWorldTestCase):
    async def test_the_container_api_gives_kib(self):
        obj = self.container()
        # the frontend sends GiB times 1024 squared
        await obj._phase_new_consume_args(
            {
                "name": "n",
                "id_owner": 1,
                "cores": "2",
                "memsize": str(4 * 1024**2),
                "disksize": str(8 * 1024**2),
            }
        )
        self.assertEqual((obj.hw_memory, obj.hw_disksize), (4 * GIB, 8 * GIB))

    def test_a_container_made_from_an_app_has_2_gib_of_memory_and_12_gib_of_disk(self):
        self.assertEqual(DEFAULT_CNT_MEMORY * 1024, 2 * GIB)
        self.assertEqual(DEFAULT_CNT_DISKSIZE * 1024, 12 * GIB)

    async def test_the_cap_given_to_docker_is_the_size_of_the_object(self):
        obj = self.container()
        obj.hw_memory = 2 * GIB
        await obj._start_workload()
        start = [c for c in self.containers.calls if c[0] == "start_container"][0]
        self.assertEqual(start[4], 2 * GIB)


class MachineUnitsTest(ObjectWorldTestCase):
    def test_a_machine_made_from_an_app_has_4_gib_of_memory(self):
        self.assertEqual(DEFAULT_VM_MEMORY * 1024**2, 4 * GIB)

    async def test_the_machine_api_gives_mib_and_the_object_stores_bytes(self):
        obj = self.machine()
        obj.id = "x"

        async def vmid():
            return 150

        obj._suggested_vmid_by_db = vmid
        obj.id_proxmox = 150

        async def template(os_type):
            return "template-root"

        with mock.patch.object(object_machine, "choose_template_root", template):
            consumed = await obj._phase_new_consume_args(
                {
                    "id": "x",
                    "name": "n",
                    "cores": "2",
                    "memsize": "4096",
                    "disksize": "64",
                    "os_type": "l26",
                }
            )
        self.assertTrue(consumed)
        self.assertEqual(obj.hw_memory, 4 * GIB)


if __name__ == "__main__":
    unittest.main()
