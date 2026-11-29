"""The layering rules (tools/layers.py): no new violation may appear."""

import importlib.util
import json
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]  # .../design-daas
SPEC = importlib.util.spec_from_file_location("layers", REPO / "tools" / "layers.py")
layers = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(layers)


class LayerContractTest(unittest.TestCase):
    def test_no_import_breaks_the_layer_rules_beyond_the_baseline(self):
        known = set(json.loads((REPO / "tools" / "layers-baseline.json").read_text()))
        current = layers.keys(layers.violations(REPO / "src"))
        new = [k for k in current if k not in known]
        self.assertEqual(
            new,
            [],
            "new layer violations (fix the import or, if deliberate, run tools/layers.py --update)",
        )

    def test_the_kernel_and_the_ports_have_no_violation_at_all(self):
        broken = [
            v for v in layers.violations(REPO / "src") if v[2] in ("kernel", "ports")
        ]
        self.assertEqual(broken, [])

    def test_a_violation_is_detected(self):
        self.assertEqual(layers.layer_of("app/daas/ports/hypervisor"), "ports")
        self.assertEqual(layers.layer_of("app/daas/services"), "core")
        self.assertEqual(layers.layer_of("app/qweb/logging/logging"), "framework")
        self.assertNotIn("framework", layers.ALLOWED["core"])
        self.assertNotIn("core", layers.ALLOWED["framework"])


if __name__ == "__main__":
    unittest.main()
