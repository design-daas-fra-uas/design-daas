"""AgentInstanceChannel: exact ssh commands, rpc requests, messages, and no blocking."""

import asyncio
import time
import unittest

from app.kernel.results import CommandResult
from app.daas.messaging.instance_channel import AgentInstanceChannel
from app.daas.messaging.qmsg.common.qmsg_model import RpcResponse
from app.daas.ports.instance_channel import InstanceChannel

ADR = "192.168.223.9"
WIN_SESSIONS = "USERNAME SESSIONNAME ID STATE IDLE TIME LOGON TIME root console 3 Active none 1/1/2026"


class FakeSsh:
    def __init__(self, replies=None, delay=0.0):
        self.replies, self.delay, self.calls = replies or {}, delay, []

    def ssh_call(self, cmd):
        if self.delay:
            time.sleep(self.delay)
        self.calls.append(("ssh", cmd))
        return self.replies.get(cmd, CommandResult(0, "out\n", ""))

    def scp_upload_call(self, src, dst):
        self.calls.append(("scp", src, dst))
        return CommandResult(0, "", "")


class FakeQueue:
    ip_address = "172.17.0.1"

    def __init__(self, online=True, answer=None, delay=0.0):
        self.online, self.answer, self.delay, self.requests = online, answer, delay, []

    def is_online(self, adr):
        return self.online

    def call_rpc(self, adr, req):
        if self.delay:
            time.sleep(self.delay)
        self.requests.append((adr, req))
        if self.answer is None:
            return None
        return RpcResponse(1.0, req, "agent", adr, self.answer)


def make_channel(ssh=None, queue=None, use_queue=False, log_results=False):
    ssh = ssh or FakeSsh()
    channel = AgentInstanceChannel(lambda adr: ssh, queue, use_queue, log_results)
    channel.logged = []
    channel._log_info = lambda msg, *a: channel.logged.append(msg)
    channel._log_error = lambda *a, **k: None
    return channel, ssh


class SshPathTest(unittest.IsolatedAsyncioTestCase):
    async def test_linux_request_runs_the_agent_with_python3(self):
        channel, ssh = make_channel()
        result = await channel.invoke(ADR, "cmd", "/usr/bin/xterm -e foo", False)
        self.assertEqual(tuple(result), (0, "out\n", ""))
        self.assertEqual(
            ssh.calls,
            [
                (
                    "ssh",
                    "python3 /root/daas/env/CommandProxy.py cmd /usr/bin/xterm -e foo",
                )
            ],
        )

    async def test_windows_request_finds_the_session_and_uses_psexec(self):
        ssh = FakeSsh({"query user ": CommandResult(0, WIN_SESSIONS, "")})
        channel, ssh = make_channel(ssh)
        sessions = " ".join(["a"] * 8 + ["7"] + ["b"] * 4)
        ssh.replies["query user "] = CommandResult(0, sessions, "")
        await channel.invoke(ADR, "app", "calc.exe", True)
        self.assertEqual(ssh.calls[0], ("ssh", "query user "))
        self.assertEqual(
            ssh.calls[1],
            (
                "ssh",
                "C:/Users/root/daas/env/pstools/psexec.exe -nobanner -accepteula"
                " -i 7 -u root -p root pythonw C:/Users/root/daas/env/CommandProxy.py app calc.exe",
            ),
        )

    async def test_windows_session_defaults_to_1(self):
        channel, ssh = make_channel()
        await channel.invoke(ADR, "app", "calc.exe", True)
        self.assertIn(" -i 1 -u root", ssh.calls[1][1])

    async def test_invalid_addresses_are_refused(self):
        channel, ssh = make_channel()
        for bad in ("", "unassigned"):
            with self.assertRaises(ValueError):
                await channel.run(bad, "ls", [])
        self.assertEqual(ssh.calls, [])

    async def test_run_joins_command_and_arguments(self):
        channel, ssh = make_channel()
        await channel.run(ADR, "cmd", ["cd"])
        self.assertEqual(ssh.calls, [("ssh", "cmd cd")])

    async def test_upload_uses_scp(self):
        channel, ssh = make_channel()
        result = await channel.upload(ADR, "/a", "/b")
        self.assertEqual(result.code, 0)
        self.assertEqual(ssh.calls, [("scp", "/a", "/b")])

    async def test_request_log_header_and_result(self):
        channel, _ = make_channel(log_results=True)
        await channel.run(ADR, "ls", ["-l"])
        self.assertTrue(channel.logged[0].startswith("INST-S:   0 ->"))
        self.assertTrue(channel.logged[0].endswith("CMD=ls,ARGS=['-l'] RESULT: out"))


class QueuePathTest(unittest.IsolatedAsyncioTestCase):
    ANSWER = {"code": 0, "std_out": "done", "std_err": ""}

    async def test_linux_request_goes_through_the_queue(self):
        queue = FakeQueue(answer=self.ANSWER)
        channel, ssh = make_channel(queue=queue, use_queue=True)
        result = await channel.invoke(ADR, "cmd", "/usr/bin/foo a b", False)
        self.assertEqual(tuple(result), (0, "done", ""))
        self.assertEqual(ssh.calls, [])
        adr, req = queue.requests[0]
        self.assertEqual(adr, ADR)
        self.assertEqual(
            (
                req.sender_name,
                req.sender_ip,
                req.request_type,
                req.request_cmd,
                req.request_args,
            ),
            ("backend", "172.17.0.1", "cmd", "/usr/bin/foo", ["a", "b"]),
        )

    async def test_offline_agent_gives_no_heartbeat(self):
        queue = FakeQueue(online=False, answer=self.ANSWER)
        channel, _ = make_channel(queue=queue, use_queue=True)
        result = await channel.invoke(ADR, "cmd", "x", False)
        self.assertEqual(tuple(result), (-1, "", "No heartbeat"))
        self.assertEqual(queue.requests, [])

    async def test_failed_request(self):
        channel, _ = make_channel(queue=FakeQueue(answer=None), use_queue=True)
        result = await channel.invoke(ADR, "cmd", "x", False)
        self.assertEqual(tuple(result), (-1, "", "msg request failed"))

    async def test_windows_request_is_logged_and_sent_even_when_offline_check_is_skipped(
        self,
    ):
        queue = FakeQueue(online=False, answer=self.ANSWER)
        channel, _ = make_channel(queue=queue, use_queue=True)
        result = await channel.invoke(ADR, "app", "calc.exe", True)
        self.assertEqual(tuple(result), (0, "done", ""))
        self.assertEqual(len(queue.requests), 1)
        self.assertTrue(channel.logged[0].startswith("INST-R:"))

    async def test_empty_arguments(self):
        queue = FakeQueue(answer=self.ANSWER)
        channel, _ = make_channel(queue=queue, use_queue=True)
        await channel.invoke(ADR, "action", "", False)
        self.assertEqual(
            (queue.requests[0][1].request_cmd, queue.requests[0][1].request_args),
            ("", []),
        )

    async def test_is_online_follows_the_queue(self):
        channel, _ = make_channel(queue=FakeQueue(online=True))
        self.assertTrue(channel.is_online(ADR))
        channel, _ = make_channel(queue=FakeQueue(online=False))
        self.assertFalse(channel.is_online(ADR))
        channel, _ = make_channel(queue=None)
        self.assertFalse(channel.is_online(ADR))


class EventLoopTest(unittest.IsolatedAsyncioTestCase):
    async def stall(self, make_coro):
        longest, running = 0.0, True

        async def ticker():
            nonlocal longest
            last = time.monotonic()
            while running:
                await asyncio.sleep(0.005)
                now = time.monotonic()
                longest, last = max(longest, now - last), now

        task = asyncio.create_task(ticker())
        await asyncio.sleep(0.02)
        try:
            await make_coro()
        finally:
            running = False
            await task
        return longest

    async def test_slow_ssh_does_not_block_the_loop(self):
        channel, _ = make_channel(FakeSsh(delay=0.1))
        stall = await self.stall(lambda: channel.invoke(ADR, "cmd", "x", False))
        self.assertLess(stall, 0.05, f"blocked for {stall:.2f} s")

    async def test_slow_rpc_does_not_block_the_loop(self):
        queue = FakeQueue(answer={"code": 0, "std_out": "", "std_err": ""}, delay=0.1)
        channel, _ = make_channel(queue=queue, use_queue=True)
        stall = await self.stall(lambda: channel.invoke(ADR, "cmd", "x", False))
        self.assertLess(stall, 0.05, f"blocked for {stall:.2f} s")


class PortTest(unittest.TestCase):
    def test_the_adapter_implements_the_port(self):
        channel, _ = make_channel()
        self.assertIsInstance(channel, InstanceChannel)


if __name__ == "__main__":
    unittest.main()


class QueueRoutingTest(unittest.TestCase):
    """A request for an address goes to the queue the broker login of that instance reads."""

    def test_a_bound_address_is_routed_to_its_queue_and_others_to_their_own_name(self):
        from app.daas.messaging.qmsg.hub_backend import QHubBackend, QHubConfigBackend

        hub = QHubBackend(QHubConfigBackend())
        calls = []

        class Sender:
            def call(self, target, msg, queue_name=""):
                calls.append((target, queue_name))

        hub.heartbeat_receiver.is_online = lambda adr: True
        hub._thread_senders.sender = Sender()
        hub.bind_queue("172.17.0.9", "q.secret")
        hub.call_rpc("172.17.0.9", None)
        hub.call_rpc("192.168.223.50", None)
        hub.unbind_queue("172.17.0.9")
        hub.call_rpc("172.17.0.9", None)
        self.assertEqual(
            calls,
            [("172.17.0.9", "q.secret"), ("192.168.223.50", ""), ("172.17.0.9", "")],
        )


class BackendCredentialsTest(unittest.TestCase):
    """The backend signs in with its own account once it has one."""

    def test_the_hub_hands_the_account_to_every_connection_it_makes(self):
        from app.daas.messaging.qmsg.hub_backend import QHubBackend, QHubConfigBackend
        from app.daas.messaging.qmsg.sender.qmsg_rpc_sender import _parameters

        hub = QHubBackend(QHubConfigBackend())
        self.assertEqual(_parameters(hub.cfg_sender).credentials.username, "guest")
        self.assertEqual(
            hub.heartbeat_receiver._parameters().credentials.username, "guest"
        )
        hub.set_credentials("daas-backend", "secret")
        for params in (
            _parameters(hub.cfg_sender),
            hub.heartbeat_receiver._parameters(),
        ):
            self.assertEqual(params.credentials.username, "daas-backend")
            self.assertEqual(params.credentials.password, "secret")
