"""Host controller"""

from dataclasses import dataclass

from quart.utils import run_sync

from app.daas.adapter.adapter_ssh import SshAdapter, SshAdapterConfig
from app.kernel.results import CommandResult
from app.kernel.logging import LogTarget, Loggable


@dataclass
class NodeControllerConfig:
    """Config for node requests (prefixmac comes from vm.toml [vm_api])"""

    prefixmac: str
    # Fixed DHCP entries per VM: one line added for every VM the backend starts
    dnsmasqhosts: str = "/etc/dnsmasq.d/pve-hosts.conf"


class NodeController(Loggable):
    """Api to control a particular node (the HostNetwork port, over ssh).

    Every ssh call goes through _ssh(), which runs it on a worker thread, so a
    slow host never blocks the event loop of the desktop streams.
    """

    def __init__(self, cfg_net: NodeControllerConfig, cfg_ssh: SshAdapterConfig):
        Loggable.__init__(self, LogTarget.NODE)
        self.config = cfg_net
        self.config_ssh = cfg_ssh
        self.adapter = SshAdapter(cfg_ssh)
        self.connected = False

    def __str__(self):
        return "Config: " + str(self.config)

    def __repr__(self):
        return f"{self.__class__.__qualname__}" f"(prefixmac={self.config.prefixmac})"

    def connect(self):
        """Connects the component"""
        self.connected = True
        return self.connected

    def disconnect(self) -> bool:
        """Disconnects the component"""
        self.connected = False
        return True

    async def _ssh(self, cmd: str) -> CommandResult:
        """Runs one command on the host without blocking the event loop"""
        return await run_sync(self.adapter.ssh_call)(cmd)

    async def assign_address(self, vmid: int, adr: str) -> CommandResult:
        """Configures dhcp for the vmid (dnsmasq)"""
        await self.__delete_dhcphost(vmid)
        result, out, err = await self.__add_dhcphost(vmid, adr)
        if result == 0:
            result, out, err = await self.__restart_dnsmasq()
        self.__log_result(f"dhcp for vm {vmid} -> {adr}", result, err)
        return CommandResult(result, out, err)

    async def allow_forwarding(self, adr: str) -> CommandResult:
        """Configures the iptables host forwarding for adr"""
        await self.__del_hostforward(adr)
        result, out, err = await self.__add_hostforward(adr)
        self.__log_result(f"iptables for {adr}", result, err)
        return CommandResult(result, out, err)

    def __log_result(self, what: str, result: int, err: str) -> None:
        if result == 0:
            self._log_info(f"Configured {what}")
        else:
            self._log_error(f"Configuring {what} failed ({result}): {err}")

    async def __restart_dnsmasq(self) -> CommandResult:
        """Restarts the dnsmasq service"""
        self._log_info("Restart dnsmasq")
        cmd = "systemctl restart dnsmasq.service"
        return await self._ssh(cmd)

    async def __del_hostforward(self, adr: str) -> CommandResult:
        """Deletes the desired host in the iptables rules"""
        # Deletes old rule
        in_rule = (
            f"iptables -D FORWARD -d {adr} "
            "-m state --state ESTABLISHED,RELATED -j ACCEPT"
        )
        out_rule = f"iptables -D FORWARD -s {adr} -j ACCEPT"
        masq_rule = f"iptables -D POSTROUTING -t nat -s {adr} -j MASQUERADE"
        in_code, in_out, in_err = await self._ssh(in_rule)
        out_code, out_out, out_err = await self._ssh(out_rule)
        masq_code, masq_out, masq_err = await self._ssh(masq_rule)
        return CommandResult(
            in_code + out_code + masq_code,
            f"{in_out}{out_out}{masq_out}",
            f"{in_err}{out_err}{masq_err}",
        )

    async def __add_hostforward(self, adr: str) -> CommandResult:
        """Adds the desired host in the iptables rules"""
        # Deletes old rule
        in_rule = (
            f"iptables -A FORWARD -d {adr} "
            "-m state --state ESTABLISHED,RELATED -j ACCEPT"
        )
        out_rule = f"iptables -A FORWARD -s {adr} -j ACCEPT"
        masq_rule = f"iptables -A POSTROUTING -t nat -s {adr} -j MASQUERADE"
        in_code, in_out, in_err = await self._ssh(in_rule)
        out_code, out_out, out_err = await self._ssh(out_rule)
        masq_code, masq_out, masq_err = await self._ssh(masq_rule)
        return CommandResult(
            in_code + out_code + masq_code,
            f"{in_out}{out_out}{masq_out}",
            f"{in_err}{out_err}{masq_err}",
        )

    async def __delete_dhcphost(self, vmid: int) -> CommandResult:
        """Deletes the desired dns host in the dnsmasq config"""
        file = f"{self.config.dnsmasqhosts}"
        sed = f"sed /{self.config.prefixmac}:{vmid:x}/d -i"
        cmd = f"[[ -f {file} ]] && {sed} {file}"
        return await self._ssh(cmd)

    async def __add_dhcphost(self, vmid: int, adr: str) -> CommandResult:
        """Adds the desired dns host in the dnsmasq config"""
        file = f"{self.config.dnsmasqhosts}"
        line = (
            # id:* = match by mac only; clones send the client-id of their template
            f"dhcp-host={self.config.prefixmac}:{vmid:x},id:*"
            f",daas-{vmid},{adr},1m"
        )
        cmd = f"echo {line} | tee -a {file} > /dev/null"
        return await self._ssh(cmd)
