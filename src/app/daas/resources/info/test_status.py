"""SystemStatusTool run against a fake container runtime: domain code tested with a fake port."""

import unittest

from app.daas.ports.container_runtime import ContainerState
from app.daas.resources.info.status import DOWN, UP, SystemStatusTool
from app.daas.services import Services, set_services


class FakeRuntime:
    def __init__(self, states):
        self.states = states

    def service_container_names(self):
        return ["daas-0-guacd", "daas-0-postgres"]

    async def container_state(self, name):
        return self.states.get(name)


class ContainerStatusTest(unittest.IsolatedAsyncioTestCase):
    def tearDown(self):
        set_services(None)

    async def status(self, states):
        set_services(Services(containers=FakeRuntime(states)))
        tool = SystemStatusTool("config")
        tool._log_warn = tool._log_info = tool._log_error = lambda *a, **k: None
        return await tool._container_status()

    async def test_running_containers_are_up_with_their_image(self):
        result = await self.status(
            {
                "daas-0-guacd": ContainerState("running", "guacd:1.6"),
                "daas-0-postgres": ContainerState("running", "pg:18"),
                "daas-frontend": ContainerState("running", "fe:2"),
            }
        )
        self.assertEqual([c.state for c in result], [UP, UP, UP])
        self.assertEqual(result[0].detail, "running, guacd:1.6")

    async def test_a_missing_container_is_down(self):
        result = await self.status({"daas-0-guacd": ContainerState("running", "g")})
        down = {c.name: c.detail for c in result if c.state == DOWN}
        self.assertEqual(down["daas-0-postgres"], "not found")
        self.assertEqual(down["daas-frontend"], "not found")

    async def test_a_stopped_container_is_down_with_its_state(self):
        result = await self.status({"daas-0-guacd": ContainerState("exited", "g")})
        self.assertEqual((result[0].state, result[0].detail), (DOWN, "exited, g"))


if __name__ == "__main__":
    unittest.main()
