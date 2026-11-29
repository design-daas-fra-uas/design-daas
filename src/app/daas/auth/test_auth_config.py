"""auth.toml: what is read, what is defaulted, what is ignored"""

import unittest

from app.qweb.common.config import QwebAuthenticatorConfig, auth_config_from_section


class AuthConfigTest(unittest.TestCase):
    def test_an_empty_section_gives_the_defaults(self):
        cfg = auth_config_from_section({})
        self.assertEqual(cfg, QwebAuthenticatorConfig())
        self.assertTrue(cfg.enable_verify_tls)
        self.assertFalse(cfg.enable_logging)
        self.assertEqual(cfg.remote.url, "http://127.0.0.1:8080")

    def test_a_value_in_the_file_wins(self):
        cfg = auth_config_from_section(
            {"enable_logging": True, "remote": {"url": "https://auth.example"}}
        )
        self.assertTrue(cfg.enable_logging)
        self.assertEqual(cfg.remote.url, "https://auth.example")
        self.assertEqual(cfg.remote.scope, "admin")

    def test_keys_of_an_older_installer_are_ignored(self):
        cfg = auth_config_from_section(
            {
                "authenticator_type": "remote",
                "enable_auth_endpoint": True,
                "enable_auth_user": True,
                "enable_log_requests": False,
                "local": {"default_userid": 5, "default_username": "x"},
                "remote": {"url": "http://127.0.0.1:8080", "password": "pw"},
            }
        )
        self.assertEqual(cfg.remote.password, "pw")

    def test_a_key_that_never_existed_is_still_an_error(self):
        with self.assertRaises(TypeError):
            auth_config_from_section({"enable_typo": True})


if __name__ == "__main__":
    unittest.main()
