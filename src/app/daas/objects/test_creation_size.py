"""The limit check of a new object sees its sizes in bytes, whatever unit the API sends"""

from app.daas.common.units import GIB
from app.daas.objects.base_object import LIMIT_REACHED
from app.daas.objects.object_container import get_empty_container_object
from app.daas.objects.object_machine import get_empty_machine_object
from app.daas.testing.fakes import ObjectWorldTestCase

KIB_PER_GIB = 1024**2


class CreationSizeTest(ObjectWorldTestCase):
    async def refused(self, factory, args):
        self.limits.allow = False
        obj = await factory(5, **args)
        result = await obj.baseimage_create({**args, "id_owner": 5})
        self.assertEqual(result.response_code, 400)
        self.assertIn(LIMIT_REACHED, result.sys_log)
        return self.limits.asked[0][1]

    async def test_a_container_is_sent_in_kib(self):
        args = {"id": "new", "cores": "1", "memsize": str(4 * KIB_PER_GIB)}
        args["disksize"] = str(12 * KIB_PER_GIB)
        asked = await self.refused(get_empty_container_object, args)
        self.assertEqual((asked.mem_max, asked.dsk_max), (4 * GIB, 12 * GIB))

    async def test_a_machine_is_sent_in_mib_and_gib(self):
        args = {"id": "new", "cores": "4", "memsize": "4096", "disksize": "64"}
        asked = await self.refused(get_empty_machine_object, args)
        self.assertEqual((asked.mem_max, asked.dsk_max), (4 * GIB, 64 * GIB))

    async def test_a_machine_disk_may_already_be_bytes(self):
        args = {"id": "new", "cores": "4", "memsize": "4096"}
        args["disksize"] = str(32 * GIB)
        asked = await self.refused(get_empty_machine_object, args)
        self.assertEqual(asked.dsk_max, 32 * GIB)
