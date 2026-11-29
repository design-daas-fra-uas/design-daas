"""The shared Loggable works without the web runtime."""

import logging
import unittest

from app.kernel.logging import LogTarget, Loggable, set_error_traces


class Capture(logging.Handler):
    def __init__(self):
        super().__init__()
        self.messages = []

    def emit(self, record):
        self.messages.append(record.getMessage())


class LoggableTest(unittest.TestCase):
    def setUp(self):
        self.capture = Capture()
        self.logged = Loggable(LogTarget.ANY)
        self.logged.logger.addHandler(self.capture)
        self.logged.logger.setLevel(logging.DEBUG)

    def tearDown(self):
        self.logged.logger.removeHandler(self.capture)
        set_error_traces(False)

    def test_codes_prefix_the_message(self):
        self.logged._log_info("hello", 2)
        self.logged._log_info("plain")
        self.logged._log_info("ok", True)
        self.assertEqual(self.capture.messages, ["  2 -> hello", "plain", "  0 -> ok"])

    def test_an_error_with_an_exception_needs_no_runtime(self):
        try:
            raise ValueError("boom")
        except ValueError as exc:
            self.logged._log_error("failed", 3, exc)
        self.assertEqual(self.capture.messages, ["  3 -> failed ValueError! boom"])

    def test_the_traceback_follows_the_setting(self):
        set_error_traces(True)
        try:
            raise ValueError("boom")
        except ValueError as exc:
            self.logged._log_error("failed", exception=exc)
        self.assertIn("Traceback", self.capture.messages[0])
        self.assertIn("ValueError: boom", self.capture.messages[0])


if __name__ == "__main__":
    unittest.main()
