"""Adapter of the InstanceChannel port: ssh/scp, or RabbitMQ request/response.

`invoke` goes through the message queue when it is enabled, else through ssh.
`run` and `upload` always use ssh/scp. Blocking calls (ssh, the rpc wait) run on
worker threads, so the event loop of the desktop streams is never blocked.
"""

from datetime import datetime
from typing import Callable, Optional, Protocol

from quart.utils import run_sync

from app.daas.adapter.adapter_ssh import SshAdapter
from app.daas.common.results import CommandResult
from app.daas.messaging.qmsg.common.qmsg_model import RpcRequest, RpcResponse
from app.qweb.logging.logging import LogTarget, Loggable

AGENT_COMMAND_PROXY_LINUX = "/root/daas/env/CommandProxy.py"
AGENT_COMMAND_PROXY_WINDOWS = "C:/Users/root/daas/env/CommandProxy.py"


class RpcQueue(Protocol):
    """What the channel needs from the message queue"""

    ip_address: str

    def is_online(self, adr: str) -> bool:
        """The agent at adr sent a heartbeat recently"""

    def call_rpc(self, adr: str, req: RpcRequest) -> Optional[RpcResponse]:
        """Send a request to the agent and wait for the answer (blocking)"""


class HubQueue:
    """The RpcQueue of the QHubBackend"""

    def __init__(self, hub):
        self._hub = hub
        self.ip_address = hub.ip_address

    def is_online(self, adr: str) -> bool:
        return self._hub.heartbeat_receiver.is_online(adr)

    def call_rpc(self, adr: str, req: RpcRequest) -> Optional[RpcResponse]:
        return self._hub.call_rpc(adr, req)


def pstools_command(session: int, user: str, password: str) -> str:
    """psexec command line that starts a program in a Windows desktop session"""
    return (
        "C:/Users/root/daas/env/pstools/psexec.exe"
        " -nobanner -accepteula"
        f" -i {session} -u {user} -p {password}"
    )


class AgentInstanceChannel(Loggable):
    """Reaches the agent of an instance over ssh or the message queue"""

    def __init__(
        self,
        ssh_for: Callable[[str], SshAdapter],
        queue: Optional[RpcQueue],
        use_queue: bool,
        log_results: bool,
    ):
        Loggable.__init__(self, LogTarget.INST)
        self._ssh_for = ssh_for
        self._queue = queue
        self._use_queue = use_queue
        self._log_results = log_results

    # ----------------------------------------------------------------- port

    async def invoke(
        self, adr: str, invocation_type: str, args: str, pstools: bool
    ) -> CommandResult:
        """Ask the agent to run a request, through the queue or else through ssh"""
        if not self._use_queue:
            return await self._invoke_ssh(adr, invocation_type, args, pstools)
        return await self._invoke_queue(adr, invocation_type, args, pstools)

    async def run(self, adr: str, cmd: str, args: list[str]) -> CommandResult:
        """Run a command line in the instance via ssh"""
        if adr in ("", "unassigned"):
            self._log_error(f"Error! ip not valid: {adr}")
            raise ValueError(f"The supplied ip was not valid : {adr}")

        joined_cmd = f"{cmd} " + " ".join(args)
        adapter = self._ssh_for(adr)
        ts_start = datetime.now().timestamp()
        code, str_out, str_err = await run_sync(adapter.ssh_call)(joined_cmd)
        ts_diff = datetime.now().timestamp() - ts_start
        self._log_request(cmd, args, code, str_out, str_err, ts_diff)
        return CommandResult(code, str_out, str_err)

    async def upload(self, adr: str, src: str, dst: str) -> CommandResult:
        """Copy a file into the instance via scp"""
        adapter = self._ssh_for(adr)
        code, str_out, str_err = await run_sync(adapter.scp_upload_call)(src, dst)
        return CommandResult(code, str_out, str_err)

    def is_online(self, adr: str) -> bool:
        """The agent reports in (heartbeat of the message queue)"""
        return self._queue is not None and self._queue.is_online(adr)

    # ------------------------------------------------------------- internals

    async def _invoke_ssh(
        self, adr: str, invocation_type: str, args: str, pstools: bool
    ) -> CommandResult:
        session = 1
        if pstools:
            code, user_sessions, _ = await self.run(adr, "query user", [])
            if code == 0:
                arr = user_sessions.split()
                if len(arr) == 13:
                    session = int(arr[8])
            cmd = pstools_command(session, "root", "root")
            client_args = ["pythonw", AGENT_COMMAND_PROXY_WINDOWS, invocation_type]
        else:
            cmd = "python3"
            client_args = [AGENT_COMMAND_PROXY_LINUX, invocation_type]
        client_args.extend(args.split())
        code, str_out, str_err = await self.run(adr, cmd, client_args)
        return CommandResult(code, str_out, str_err)

    async def _invoke_queue(
        self, adr: str, invocation_type: str, args: str, pstools: bool
    ) -> CommandResult:
        cmd, *client_args = args.split(" ") if args else [""]
        if not pstools and not self.is_online(adr):
            return CommandResult(-1, "", "No heartbeat")

        req = RpcRequest(
            datetime.now().timestamp(),
            "backend",
            self._queue.ip_address,
            invocation_type,
            cmd,
            client_args,
        )
        ts_start = datetime.now().timestamp()
        response = await run_sync(self._queue.call_rpc)(adr, req)
        if response is None:
            return CommandResult(-1, "", "msg request failed")
        result = response.processor_result
        code, str_out, str_err = result["code"], result["std_out"], result["std_err"]
        if pstools:
            ts_diff = datetime.now().timestamp() - ts_start
            self._log_request(cmd, client_args, code, str_out, str_err, ts_diff)
        return CommandResult(code, str_out, str_err)

    def _log_request(
        self, cmd: str, args: list, code: int, str_out: str, str_err: str, diff_s: float
    ):
        header = "INST-R:" if self._use_queue else "INST-S:"
        msg = f"{header} {code:3} -> {diff_s*1000:7.1f}ms CMD={cmd},ARGS={args}"
        if self._log_results:
            if str_out.endswith("\n"):
                str_out = str_out[:-1]
            if str_err.endswith("\n"):
                str_err = str_err[:-1]
            msg = msg + f" RESULT: {str_out}{str_err}"
        self._log_info(msg)
