"""Baseclass for ObjectInstance"""

from dataclasses import dataclass, replace
from datetime import datetime
from typing import Optional
import asyncio
from quart.utils import run_sync
from app.daas.adapter.adapter_ssh import SshAdapter
from app.daas.common.enums import BackendName
from app.daas.common.model import GuacamoleConnection, Instance
from app.daas.messaging.instance_channel import AgentInstanceChannel, HubQueue
from app.plugins.platform.messaging.messaging_backend import MessagingBackend
from app.qweb.common.qweb_tools import get_backend
from app.qweb.logging.logging import LogTarget, Loggable
from app.daas.common.results import CommandResult
from app.daas.services import get_services


@dataclass(kw_only=True)
class InstanceObjectBase(Instance):
    """Baseclass for ObjectInstance"""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        Loggable.__init__(self, LogTarget.INST)

    async def create_adapter_local(self) -> SshAdapter:
        """Create Adapter for a specific instance"""
        hub = await get_backend(BackendName.MESSAGING, MessagingBackend)
        return SshAdapter(hub.cfg_ssh)

    async def create_adapter(self, adr: str) -> SshAdapter:
        """Create Adapter for a specific instance"""
        hub = await get_backend(BackendName.MESSAGING, MessagingBackend)
        cfg = replace(hub.cfg_ssh, sshhost=adr)
        return SshAdapter(cfg)

    async def needs_pstools(self):
        result = False
        if self.app.os_type in ("win10", "win11"):
            result = True
        return result

    async def get_backend(self) -> MessagingBackend:
        return await get_backend(BackendName.MESSAGING, MessagingBackend)

    async def get_connection_info(self) -> dict:
        con = await self._get_connection()
        return {
            "object": self.app.id,
            "name": self.app.id_user,
            "env": self.env,
            "instance": self.id,
            "viewer_url": con.viewer_url if con is not None else "",
        }

    async def check_online_state(self) -> bool:
        qmsg = await self.get_backend()
        method = qmsg.cfg_main.test_method_online_state
        if method == "queue":
            online = (await self._channel()).is_online(self.host)
            if online:
                self._log_info(f"Instance is ONLINE: {self.id}", 0)
            else:
                self._log_info(f"Instance is OFFLINE: {self.id} {self.host}", 1)
            return online
        elif method == "icmp":
            code, _, _ = await self._run_test_icmp(self.host, 1)
            return code == 0
        else:
            self._log_error(f"Unknown test method: {method}", 1)
        return False

    async def _channel(self) -> AgentInstanceChannel:
        """The channel to instances: ssh, plus the message queue when it is enabled"""
        hub = await get_backend(BackendName.MESSAGING, MessagingBackend)
        cfg = hub.cfg_ssh
        return AgentInstanceChannel(
            lambda adr: SshAdapter(replace(cfg, sshhost=adr)),
            HubQueue(hub.component),
            hub.cfg_main.enable_message_queue,
            cfg.logresult,
        )

    async def _invoke_instance(
        self,
        adr: str,
        invocation_type: str,
        args: str,
        pstools: bool,
    ) -> CommandResult:
        channel = await self._channel()
        return await channel.invoke(adr, invocation_type, args, pstools)

    async def _invoke_raw_ssh(
        self,
        adr: str,
        cmd: str,
        args: str,
    ) -> CommandResult:
        return await self._invoke_ssh_cmd(adr, cmd, args.split(" "))

    async def _invoke_ssh_cmd(
        self, adr: str, cmd: str, args: list[str]
    ) -> CommandResult:
        """Invoke a command line via ssh"""
        return await (await self._channel()).run(adr, cmd, args)

    async def _invoke_scp_upload(self, adr: str, src: str, dst: str) -> CommandResult:
        """Copy a file into the instance via scp"""
        return await (await self._channel()).upload(adr, src, dst)

    async def _invoke_local_cmd(self, cmd: str, args: list[str]) -> CommandResult:
        """Invoke a command line locally via ssh"""
        cmd = f"{cmd} " + " ".join(args)
        adapter = await self.create_adapter_local()
        ts_start = datetime.now().timestamp()
        code, str_out, str_err = await run_sync(adapter.ssh_call)(cmd)
        ts_stop = datetime.now().timestamp()
        ts_diff = ts_stop - ts_start
        await self.__log_request(cmd, args, code, str_out, str_err, ts_diff)
        return CommandResult(code, str_out, str_err)

    async def _run_test_icmp(self, adr: str, timeout: int = 0) -> CommandResult:
        args = ["-c1", "-W1", f"{adr}"]
        code = 1
        std_out = ""
        std_err = ""
        while timeout > 0:
            timeout -= 1
            code, std_out, std_err = await self._invoke_local_cmd("ping", args)
            checked = await self._check_ping_response(code, std_out)
            if checked is True:
                break
            else:
                code = 1
            await asyncio.sleep(0)
        return CommandResult(code, std_out, std_err)

    async def _run_test_ssh(self, adr: str, timeout: int = 0) -> CommandResult:
        code = 1
        std_out = ""
        std_err = ""
        while timeout > 0:
            timeout -= 1
            code, std_out, std_err = await self._invoke_raw_ssh(adr, "cmd", "cd")
            if code == 0:
                break
            await asyncio.sleep(0)
        return CommandResult(code, std_out, std_err)

    async def _check_ping_response(self, code: int, stdout: str) -> bool:
        """Checks ping response for success"""
        result = False
        if code == 0:
            if stdout != "" and stdout.find("100% packet loss") == -1:
                self._log_info("Instance is ONLINE", 0)
                result = True
            else:
                self._log_info("Instance is OFFLINE", 1)
        return result

    async def _get_connection(self) -> Optional[GuacamoleConnection]:

        dbase = await get_services().database()
        if self.id_con is not None:
            return await dbase.get_guacamole_connection(self.id_con)
        return None

    async def _get_contype_from_object_mode(self) -> str:
        # Only the DaasBaseObject classes (machines and containers) know is_machine
        if callable(getattr(self.app, "is_machine", None)):
            if self.app.is_machine():
                if self.app.object_mode == "run-app":
                    return self.app.viewer_contype
                return "sysvnc"
            else:
                if self.app.object_mode == "run-app":
                    return self.app.viewer_contype
                return "instvnc"
        return ""

    async def __log_request(
        self, cmd: str, args: list, code: int, str_out: str, str_err: str, diff_s: float
    ):
        hub = await get_backend(BackendName.MESSAGING, MessagingBackend)
        header = "INST-S:"
        if hub.cfg_main.enable_message_queue:
            header = "INST-R:"
        msg = f"{header} {code:3} -> {diff_s*1000:7.1f}ms CMD={cmd},ARGS={args}"
        if hub.cfg_ssh.logresult:
            if str_out.endswith("\n"):
                str_out = str_out[:-1]
            if str_err.endswith("\n"):
                str_err = str_err[:-1]
            msg = msg + f" RESULT: {str_out}{str_err}"
        self._log_info(msg)
