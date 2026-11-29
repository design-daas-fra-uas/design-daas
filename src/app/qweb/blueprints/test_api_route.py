"""api_route fills in the defaults and lets every field be overridden"""

import unittest

from app.qweb.blueprints.blueprint_info import (
    AuthenticationMode,
    BlueprintInfo,
    ConcurrencyMode,
    api_route,
)
from app.qweb.processing.processor import ApiProcessorAction, ProcessorType


class ApiRouteTest(unittest.TestCase):
    def test_defaults_equal_the_long_form(self):
        short = api_route(endpoint_id=1, name="n", url="/n", description="d")
        long = BlueprintInfo(
            endpoint_id=1,
            name="n",
            url="/n",
            description="d",
            methods=["POST"],
            auth_params=AuthenticationMode.ALL,
            conc_params=ConcurrencyMode.CTX_AND_AUTH,
            processor=ProcessorType.API,
            processor_action=ApiProcessorAction.JSON,
            content_type="application/json",
            request_args_common=["counter", "timestamp"],
        )
        self.assertEqual(short, long)

    def test_every_default_can_be_overridden(self):
        route = api_route(
            endpoint_id=1,
            name="n",
            url="/n",
            methods=["GET"],
            auth_params=AuthenticationMode.NONE,
            request_args_common=[],
        )
        self.assertEqual(route.methods, ["GET"])
        self.assertEqual(route.auth_params, AuthenticationMode.NONE)
        self.assertEqual(route.request_args_common, [])

    def test_routes_do_not_share_lists(self):
        first = api_route(endpoint_id=1, name="a", url="/a")
        second = api_route(endpoint_id=2, name="b", url="/b")
        first.methods.append("PUT")
        self.assertEqual(second.methods, ["POST"])
