"""The result helpers must build exactly what the old QwebResult(...) calls built."""

import unittest
from dataclasses import asdict

from app.daas.common.results import (
    CommandResult,
    bad_request,
    failed,
    forbidden,
    not_found,
    ok,
    server_error,
)
from app.qweb.processing.processor import QwebResult


class ResultHelperTest(unittest.TestCase):
    """Each helper equals the constructor call it replaces (same JSON)."""

    def same(self, new: QwebResult, old: QwebResult) -> None:
        self.assertEqual(asdict(new), asdict(old))

    def test_ok_without_data(self):
        self.same(ok(), QwebResult(200, {}))

    def test_ok_with_data(self):
        self.same(ok({"a": 1}), QwebResult(200, {"a": 1}))
        self.same(ok([1, 2]), QwebResult(200, [1, 2]))
        self.same(ok("text"), QwebResult(200, "text"))

    def test_ok_keeps_none_like_the_constructor(self):
        self.same(ok(None), QwebResult(200, None))

    def test_ok_keeps_empty_but_given_data(self):
        self.same(ok([]), QwebResult(200, []))
        self.same(ok(""), QwebResult(200, ""))

    def test_ok_with_viewer_url_and_instance(self):
        self.same(ok(response_url="-"), QwebResult(200, {}, response_url="-"))
        self.same(ok(id_instance="i1"), QwebResult(200, {}, id_instance="i1"))
        self.same(
            ok(response_url="u", id_instance="i"),
            QwebResult(200, {}, response_url="u", id_instance="i"),
        )

    def test_ok_equals_the_old_200_with_zero_exit_and_empty_log(self):
        self.same(ok({"x": 1}), QwebResult(200, {"x": 1}, 0, ""))

    def test_errors(self):
        self.same(bad_request("m"), QwebResult(400, {}, 1, "m"))
        self.same(bad_request("m", 2), QwebResult(400, {}, 2, "m"))
        self.same(forbidden("m", 3), QwebResult(403, {}, 3, "m"))
        self.same(not_found("m", 4), QwebResult(404, {}, 4, "m"))
        self.same(server_error("m"), QwebResult(500, {}, 1, "m"))
        self.same(failed(418, "m", 7), QwebResult(418, {}, 7, "m"))

    def test_data_is_not_shared_between_results(self):
        first, second = ok(), ok()
        first.response_data["leak"] = True
        self.assertEqual(second.response_data, {})


class CommandResultTest(unittest.TestCase):
    """CommandResult is a tuple with names, so old unpacking code keeps working."""

    def test_unpacks_like_the_old_tuple(self):
        code, out, err = CommandResult(0, "o", "e")
        self.assertEqual((code, out, err), (0, "o", "e"))

    def test_equals_a_plain_tuple_and_indexes(self):
        result = CommandResult(1, "", "boom")
        self.assertEqual(result, (1, "", "boom"))
        self.assertEqual(result[2], "boom")
        self.assertEqual(result.stderr, "boom")

    def test_succeeded(self):
        self.assertTrue(CommandResult(0, "", "").succeeded)
        self.assertFalse(CommandResult(-1, "", "x").succeeded)


if __name__ == "__main__":
    unittest.main()
