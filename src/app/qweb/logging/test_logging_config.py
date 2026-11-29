"""logging.toml: the shipped file, the defaults and the keys of the older file"""

import tomllib
import unittest
from pathlib import Path

from app.qweb.logging.logging import (
    ALL_TARGETS,
    LoggerConfig,
    QwebLogManager,
    logger_config_from_section,
)

CONFIG = Path(__file__).resolve().parents[3] / "config" / "logging.toml"


class LoggingConfigTest(unittest.TestCase):
    def test_the_shipped_file_loads_and_logs_everything_to_files(self):
        with open(CONFIG, "rb") as file:
            cfg = logger_config_from_section(tomllib.load(file)["log"])
        self.assertEqual(cfg.log_level, "INFO")
        self.assertIsNone(cfg.log_targets)
        self.assertEqual(QwebLogManager(cfg)._create_target_list(), ALL_TARGETS)

    def test_an_empty_section_is_enough(self):
        cfg = logger_config_from_section({})
        self.assertEqual(cfg, LoggerConfig())
        self.assertTrue(cfg.log_web_client)
        self.assertFalse(cfg.log_web_tunnel)

    def test_a_list_of_names_limits_the_files(self):
        cfg = logger_config_from_section({"log_targets": ["auth", "db"]})
        self.assertEqual(QwebLogManager(cfg)._create_target_list(), ["auth", "db"])

    def test_an_unknown_name_is_an_error(self):
        cfg = logger_config_from_section({"log_targets": ["nope"]})
        with self.assertRaises(ValueError):
            QwebLogManager(cfg)._create_target_list()

    def test_the_switches_of_the_older_file_become_the_list(self):
        cfg = logger_config_from_section(
            {"log_auth": True, "log_db": False, "log_vm": True, "log_level": "DEBUG"}
        )
        self.assertEqual(cfg.log_targets, ["auth", "vm"])
        self.assertEqual(cfg.log_level, "DEBUG")

    def test_a_key_that_never_existed_is_an_error(self):
        with self.assertRaises(TypeError):
            logger_config_from_section({"log_typo": True})


if __name__ == "__main__":
    unittest.main()
