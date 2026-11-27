"""NodeController: exact host commands, and the event loop must not be blocked."""

import asyncio
import time
import unittest

from app.daas.adapter.adapter_ssh import SshAdapterConfig
from app.daas.common.results import CommandResult
from app.daas.node.nodecontrol import NodeController, NodeControllerConfig
from app.daas.ports.host_network import HostNetwork

ADDRESS = "192.168.223.5"
SSH_DELAY_S = 0.1


class FakeSsh:
    """Stands in for SshAdapter: records the commands, blocks like a real ssh call."""

    def __init__(self, delay: float = 0.0):
        self.delay = delay
        self.commands: list[str] = []

    def ssh_call(self, args: str) -> CommandResult:
        if self.delay:
            time.sleep(self.delay)
        self.commands.append(args)
        return CommandResult(0, "", "")


def make_controller(fake: FakeSsh) -> NodeController:
    ctrl = NodeController(
        NodeControllerConfig(prefixmac="de:ad:be:ef:00", dnsmasqhosts="/tmp/hosts"),
        SshAdapterConfig("root", "localhost", 22, 1, "no", "yes", False, False),
    )
    ctrl.adapter = fake
    # no real log files in a unit test
    ctrl._log_info = ctrl._log_error = lambda *args, **kwargs: None
    return ctrl


async def max_loop_stall(coro) -> float:
    """Longest time the event loop could not run while the coroutine ran."""
    longest = 0.0
    running = True

    async def ticker():
        nonlocal longest
        last = time.monotonic()
        while running:
            await asyncio.sleep(0.005)
            now = time.monotonic()
            longest = max(longest, now - last)
            last = now

    task = asyncio.create_task(ticker())
    await asyncio.sleep(0.02)
    try:
        await coro
    finally:
        running = False
        await task
    return longest


class NodeControllerCommandsTest(unittest.IsolatedAsyncioTestCase):
    """The commands sent to the host must stay exactly the same."""

    async def test_dhcp_commands(self):
        fake = FakeSsh()
        result = await make_controller(fake).assign_address(7, ADDRESS)
        self.assertEqual(result[0], 0)
        self.assertEqual(
            fake.commands,
            [
                "[[ -f /tmp/hosts ]] && sed /de:ad:be:ef:00:7/d -i /tmp/hosts",
                f"echo dhcp-host=de:ad:be:ef:00:7,id:*,daas-7,{ADDRESS},1m"
                " | tee -a /tmp/hosts > /dev/null",
                "systemctl restart dnsmasq.service",
            ],
        )

    async def test_iptables_commands(self):
        fake = FakeSsh()
        result = await make_controller(fake).allow_forwarding(ADDRESS)
        self.assertEqual(result[0], 0)
        self.assertEqual(
            fake.commands,
            [
                f"iptables -D FORWARD -d {ADDRESS}"
                " -m state --state ESTABLISHED,RELATED -j ACCEPT",
                f"iptables -D FORWARD -s {ADDRESS} -j ACCEPT",
                f"iptables -D POSTROUTING -t nat -s {ADDRESS} -j MASQUERADE",
                f"iptables -A FORWARD -d {ADDRESS}"
                " -m state --state ESTABLISHED,RELATED -j ACCEPT",
                f"iptables -A FORWARD -s {ADDRESS} -j ACCEPT",
                f"iptables -A POSTROUTING -t nat -s {ADDRESS} -j MASQUERADE",
            ],
        )

    async def test_failed_command_is_reported(self):
        class Failing(FakeSsh):
            def ssh_call(self, args):
                return CommandResult(2, "", "no")

        result = await make_controller(Failing()).allow_forwarding(ADDRESS)
        self.assertNotEqual(result[0], 0)


class HostNetworkPortTest(unittest.TestCase):
    """NodeController is the ssh adapter of the HostNetwork port."""

    def test_node_controller_implements_the_port(self):
        self.assertIsInstance(make_controller(FakeSsh()), HostNetwork)


class NodeControllerEventLoopTest(unittest.IsolatedAsyncioTestCase):
    """A slow ssh call must not stall the loop that serves the desktop streams."""

    async def test_dhcp_does_not_block_the_loop(self):
        ctrl = make_controller(FakeSsh(SSH_DELAY_S))
        stall = await max_loop_stall(ctrl.assign_address(7, ADDRESS))
        self.assertLess(stall, SSH_DELAY_S / 2, f"loop blocked for {stall:.2f} s")

    async def test_iptables_does_not_block_the_loop(self):
        ctrl = make_controller(FakeSsh(SSH_DELAY_S))
        stall = await max_loop_stall(ctrl.allow_forwarding(ADDRESS))
        self.assertLess(stall, SSH_DELAY_S / 2, f"loop blocked for {stall:.2f} s")


if __name__ == "__main__":
    unittest.main()
