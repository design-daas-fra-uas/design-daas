"""qweb.toml: defaults, the public URL and who may call the backend from a browser"""

import tempfile
import unittest
from pathlib import Path

from app.qweb.common.config import (
    ConfigReader,
    QwebConfig,
    SANDBOX_ORIGIN,
    cors_origins,
    default_cors_origins,
    split_public_url,
)


def read(text: str) -> QwebConfig:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "qweb.toml"
        path.write_text(text)
        return ConfigReader(qwebfile=str(path)).cfg_qweb


class PublicUrlTest(unittest.TestCase):
    def test_protocol_host_and_port_are_split_with_default_ports(self):
        self.assertEqual(
            split_public_url("https://a.example"), ("https", "a.example", 443)
        )
        self.assertEqual(
            split_public_url("http://a.example"), ("http", "a.example", 80)
        )
        self.assertEqual(
            split_public_url("https://a.example:8443"), ("https", "a.example", 8443)
        )

    def test_the_templates_get_the_public_url(self):
        cfg = read('[sys]\npublic_url = "https://fra.example:9443"\n')
        self.assertEqual(
            (cfg.proc.hostproto, cfg.proc.hostip, cfg.proc.hostport),
            ("https", "fra.example", 9443),
        )

    def test_the_older_template_args_still_give_the_public_url(self):
        cfg = read(
            '[template_args]\nhostproto = "https"\nhostip = "old.example"\nhostport = 443\n'
        )
        self.assertEqual(cfg.sys.public_url, "https://old.example:443")
        self.assertEqual(cfg.proc.hostip, "old.example")


class DefaultsTest(unittest.TestCase):
    def test_an_empty_file_is_a_working_config(self):
        cfg = read("")
        self.assertEqual((cfg.run.host, cfg.run.port), ("127.0.0.1", 5000))
        self.assertTrue(cfg.ssl.enabled)
        self.assertTrue(cfg.ssl.certfile.endswith("keys/cert.pem"))
        self.assertFalse(cfg.handler.enable_debugging)
        self.assertEqual(cfg.handler.recursion_limit, 10000)

    def test_the_defaults_without_a_file_are_the_same(self):
        self.assertEqual(ConfigReader().cfg_qweb.run, read("").run)


class CorsTest(unittest.TestCase):
    def test_by_default_any_page_of_the_public_host_may_call(self):
        cfg = read('[sys]\npublic_url = "https://fra.example"\n')
        pattern = cfg.cors.allow_origin[0]
        self.assertTrue(pattern.match("https://fra.example:8443"))
        self.assertTrue(pattern.match("https://fra.example"))
        self.assertFalse(pattern.match("https://evil.example"))
        self.assertFalse(pattern.match("http://fra.example:8443"))
        self.assertFalse(pattern.match("https://fra.example.evil.com"))

    def test_an_explicit_list_is_used_as_it_is(self):
        cfg = read('[cors]\nallow_origin = ["https://front.example"]\n')
        self.assertEqual(cfg.cors.allow_origin, ["https://front.example"])

    def test_the_helper_matches_the_same_way(self):
        self.assertTrue(
            default_cors_origins("https://h.example")[0].match("https://h.example:1")
        )


if __name__ == "__main__":
    unittest.main()


class CorsOriginsTest(unittest.TestCase):
    def test_the_sandboxed_viewer_page_may_call_with_the_default_origins(self):
        origins = cors_origins(None, "https://h.example")
        self.assertTrue(origins[0].match("https://h.example:8443"))
        self.assertEqual(origins[-1], SANDBOX_ORIGIN)

    def test_configured_origins_keep_the_viewer_page_too(self):
        self.assertEqual(
            cors_origins(["https://front.example"], "https://h.example"),
            ["https://front.example", "null"],
        )
