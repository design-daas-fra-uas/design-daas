"""The standard endpoint groups of tools/permission_groups.py name real routes of regular users"""

import importlib
import importlib.util
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]


def groups() -> dict:
    spec = importlib.util.spec_from_file_location(
        "permission_groups", REPO / "tools" / "permission_groups.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.GROUPS


def route_permissions() -> dict[str, bool]:
    """Every permission name of the app, with True when its route is for admins only"""
    importlib.import_module("main")
    names = {}
    app = REPO / "src" / "app"
    for path in app.rglob("*routes*.py"):
        if path.name.startswith("test") or "testing" in path.parts:
            continue
        module = ".".join(path.relative_to(REPO / "src").with_suffix("").parts)
        handler = getattr(importlib.import_module(module), "handler", None)
        infos = getattr(handler, "infos", [])
        for info in infos.values() if isinstance(infos, dict) else infos:
            if hasattr(info, "permission_names"):
                for name, _ in info.permission_names():
                    names[name] = info.admin_only
    return names


class PermissionGroupsTest(unittest.TestCase):
    def test_every_endpoint_exists_and_is_not_for_admins_only(self):
        known = route_permissions()
        for group, (_, names) in groups().items():
            for name in names:
                self.assertIn(name, known, group)
                self.assertFalse(known[name], f"{group}: {name}")

    def test_the_container_group_cannot_create_virtual_machines(self):
        _, names = groups()["Manage containers"]
        self.assertIn("baseimage_create_container", names)
        self.assertNotIn("baseimage_create_vm", names)
        self.assertNotIn("vmcreate", names)


if __name__ == "__main__":
    unittest.main()
