"""The app does not know which hypervisor runs the virtual machines."""

import re
import unittest
from pathlib import Path

from app.daas.ports.hypervisor import Hypervisor
from app.daas.vm import UnknownHypervisor, create_hypervisor

APP = Path(__file__).resolve().parents[2]
IMPORT = re.compile(r"^\s*(from|import)\s+app\.daas\.vm\.(\w+)", re.M)


class BoundaryTest(unittest.TestCase):
    def test_no_code_outside_a_hypervisor_package_imports_one(self):
        offenders = []
        for path in APP.rglob("*.py"):
            relative = path.relative_to(APP).as_posix()
            if relative.startswith("daas/vm/") and relative.count("/") > 2:
                continue  # inside a hypervisor package
            for match in IMPORT.finditer(path.read_text(encoding="utf-8")):
                offenders.append(f"{relative}: {match.group(0).strip()}")
        self.assertEqual(offenders, [])

    def test_the_proxmox_adapter_is_a_hypervisor_and_a_default_config_is_enough(self):
        hypervisor = create_hypervisor("proxmox", {})
        self.assertIsInstance(hypervisor, Hypervisor)
        self.assertEqual(hypervisor.node, "pve")
        self.assertEqual(hypervisor.iso_folder, "/home/daas-iso")
        self.assertEqual(hypervisor.image_folder, "/home/daas-img")
        self.assertFalse(hypervisor.connected)

    def test_the_sections_of_vm_toml_reach_the_adapter(self):
        hypervisor = create_hypervisor(
            "proxmox", {"vm_api": {"node": "pve2", "host_number": 21}}
        )
        self.assertEqual(hypervisor.node, "pve2")
        self.assertEqual(hypervisor.host_ip, "192.168.123.21")

    def test_an_unknown_hypervisor_is_reported_by_name(self):
        with self.assertRaises(UnknownHypervisor) as caught:
            create_hypervisor("libvirt", {})
        self.assertIn("libvirt", str(caught.exception))
        for bad in ("", "../x", "a.b"):
            with self.assertRaises(UnknownHypervisor):
                create_hypervisor(bad, {})
