"""docker_config: the translation of container.toml settings into docker options."""

import inspect
import unittest

from app.daas.container.docker import docker_config as cfg
from app.daas.container.docker.DockerRequest import DockerRequest
from app.daas.ports.container_runtime import ContainerRuntime


class ParseServicesTest(unittest.TestCase):
    def test_parses_the_service_entries_like_container_toml(self):
        services = [
            [
                "daas-0-guacd",
                "daas-0-guacd",
                ["-p 127.0.0.1:4822:4822"],
                2,
                2 * 1024**3,
            ],
            [
                "daas-0-postgres",
                "daas-0-postgres",
                [
                    "-p 127.0.0.1:5432:5432",
                    "-v db/postgres:/var/lib/postgresql:rw",
                    "--privileged",
                ],
                2,
                2 * 1024**3,
            ],
            ["too", "short"],
            "not a list",
        ]
        result = cfg.parse_service_containers(services)
        self.assertEqual([r.name for r in result], ["daas-0-guacd", "daas-0-postgres"])
        self.assertFalse(result[0].privileged)
        self.assertTrue(result[1].privileged)
        self.assertEqual(result[1].bind_ports, ["-p 127.0.0.1:5432:5432"])
        self.assertEqual(result[1].volumes, ["-v db/postgres:/var/lib/postgresql:rw"])
        self.assertEqual((result[1].cpus, result[1].memory), (2, 2 * 1024**3))


class MappingTest(unittest.TestCase):
    def test_ports(self):
        self.assertEqual(
            cfg.map_ports(["-p 127.0.0.1:4822:4822", "-p 172.17.0.1:5672:5671"]),
            {"4822": ("127.0.0.1", "4822"), "5671": ("172.17.0.1", "5672")},
        )

    def test_ports_ignore_malformed_options(self):
        self.assertEqual(cfg.map_ports(["-p 4822", "-p a:b", "garbage"]), {})

    def test_absolute_volume_does_not_ask_for_the_data_root(self):
        def no_root():
            raise AssertionError("data root must not be needed")

        self.assertEqual(
            cfg.map_volumes(["-v /srv/x:/data:rw"], no_root),
            {"/srv/x": {"bind": "/data", "mode": "rw"}},
        )

    def test_relative_volume_lies_below_the_data_root(self):
        self.assertEqual(
            cfg.map_volumes(["-v db/postgres:/var/lib:ro"], lambda: "/daas/src/data"),
            {"/daas/src/data/db/postgres": {"bind": "/var/lib", "mode": "ro"}},
        )

    def test_run_config_defaults(self):
        config = cfg.create_run_config("img", "c", 3, 1024**3, lambda: "/d")
        self.assertEqual(config["cpu_quota"], 300000)
        self.assertEqual(config["mem_limit"], "1024.0m")
        self.assertEqual((config["ports"], config["volumes"]), ({}, {}))
        self.assertFalse(config["privileged"])


class PortTest(unittest.TestCase):
    def test_docker_request_is_a_container_runtime(self):
        names = [
            n
            for n, f in vars(ContainerRuntime).items()
            if inspect.iscoroutinefunction(f)
        ]
        self.assertGreaterEqual(len(names), 11)
        for name in names:
            method = getattr(DockerRequest, name, None)
            self.assertTrue(inspect.iscoroutinefunction(method), name)


if __name__ == "__main__":
    unittest.main()
