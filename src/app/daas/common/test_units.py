import unittest

from app.daas.common.units import (
    GIB,
    MIB,
    kib_to_bytes,
    mib_to_bytes,
    vm_memory_mib,
)


class UnitsTest(unittest.TestCase):
    def test_the_conversions(self):
        self.assertEqual(
            kib_to_bytes(4 * 1024**2), 4 * GIB
        )  # what the frontend sends for 4 GiB
        self.assertEqual(mib_to_bytes(4096), 4 * GIB)
        self.assertEqual(mib_to_bytes("4096"), 4 * GIB)  # the API gives strings

    def test_proxmox_gets_mebibytes_from_the_stored_bytes(self):
        self.assertEqual(vm_memory_mib(4 * GIB), 4096)
        self.assertEqual(vm_memory_mib(512 * MIB), 512)

    def test_a_machine_stored_before_the_sizes_were_bytes_still_gets_its_megabytes(
        self,
    ):
        self.assertEqual(vm_memory_mib(4096), 4096)
        self.assertEqual(vm_memory_mib(1), 1)
