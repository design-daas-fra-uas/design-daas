"""The shipped config files and the defaults that replaced the files that are gone"""

import tomllib
import unittest
from pathlib import Path

from app.daas.common.config import DatabaseConfig
from app.daas.container.docker.DockerRequest import (
    DockerRequestConfig,
    DockerServicesConfig,
)
from app.daas.db.db_samples import SampleRegistryConfig
from app.daas.proxy.proxy_extensions import ProxyExtensionsConfig
from app.daas.resources.info.config import (
    EXCLUDED_OBJECT_PROPERTIES,
    SysteminfoConfig,
)
from app.daas.storage.local.fs_config import FilestoreConfig
from app.qweb.common.config import auth_config_from_section, config_from_section

CONFIG = Path(__file__).resolve().parents[3] / "config"


def shipped(name: str) -> dict:
    with open(CONFIG / name, "rb") as file:
        return tomllib.load(file)


class ShippedFilesTest(unittest.TestCase):
    def test_db_toml_builds_the_database_config(self):
        cfg = DatabaseConfig(**shipped("db.toml")["db"])
        self.assertEqual((cfg.db_type, cfg.db_port), ("postgres", 5432))
        self.assertTrue(cfg.include_samples)

    def test_container_toml_has_the_service_containers(self):
        section = shipped("container.toml")
        services = DockerServicesConfig(**section["service_containers"])
        names = [entry[1] for entry in services.service_containers]
        self.assertIn("daas-0-extensions", names)

    def test_auth_toml_builds_the_auth_config(self):
        cfg = auth_config_from_section(shipped("auth.toml")["auth"])
        self.assertEqual(cfg.remote.url, "http://127.0.0.1:8080")

    def test_the_files_that_are_gone_stay_gone(self):
        for name in ("extensions.toml", "files.toml", "info.toml"):
            self.assertFalse((CONFIG / name).exists(), name)


class DefaultsTest(unittest.TestCase):
    def test_an_empty_db_section_is_a_working_postgres_config(self):
        cfg = DatabaseConfig()
        self.assertEqual(
            (cfg.db_host, cfg.db_user, cfg.db_name),
            ("127.0.0.1", "postgres", "mergedb"),
        )
        self.assertFalse(cfg.include_samples)

    def test_samples_belong_to_the_shared_owner_zero(self):
        cfg = SampleRegistryConfig()
        self.assertEqual((cfg.shared_owner, cfg.default_owner), (0, 0))

    def test_old_container_request_keys_are_ignored_but_typos_are_not(self):
        retired = ("host", "logrequest")
        cfg = config_from_section(
            DockerRequestConfig,
            {"host": "192.168.123.11", "logrequest": True, "wait_services_ms": 5},
            retired,
        )
        self.assertEqual(cfg.wait_services_ms, 5)
        with self.assertRaises(TypeError):
            config_from_section(DockerRequestConfig, {"wait": 1}, retired)

    def test_extensions_defaults_match_the_extensions_container(self):
        cfg = ProxyExtensionsConfig()
        self.assertEqual(
            (cfg.service_port_cups, cfg.service_port_printer, cfg.service_port_audio),
            (631, 8010, 8080),
        )
        self.assertEqual(cfg.service_container, "daas-0-extensions")

    def test_the_folders_are_under_the_data_folder(self):
        cfg = FilestoreConfig.under("data")
        self.assertEqual(cfg.folder_upload, "data/upload")
        self.assertEqual(cfg.folder_endpoint_info, "data/endpoint_info")
        self.assertEqual(cfg.instance_status_outfile_name, "cmdout.txt")

    def test_credentials_are_always_hidden_from_api_answers(self):
        cfg = SysteminfoConfig()
        for name in ("os_password", "vnc_password", "id_proxmox"):
            self.assertIn(name, cfg.excluded_object_properties)
        self.assertEqual(
            list(EXCLUDED_OBJECT_PROPERTIES), cfg.excluded_object_properties
        )
        self.assertEqual(cfg.system_object_owner, 0)

    def test_the_default_images_are_the_desktop_images(self):
        self.assertEqual(
            SysteminfoConfig().known_daas_images, ["x11vnc", "wine", "daas-frontend"]
        )


if __name__ == "__main__":
    unittest.main()
