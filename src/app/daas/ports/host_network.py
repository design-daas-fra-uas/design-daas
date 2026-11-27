"""Port: network setup of the host that runs the instances."""

from typing import Protocol, runtime_checkable

from app.daas.common.results import CommandResult


@runtime_checkable
class HostNetwork(Protocol):
    """Gives instances an address and lets their traffic through the host."""

    async def assign_address(self, vmid: int, adr: str) -> CommandResult:
        """Reserve the address for the VM (dhcp) so it boots with it"""

    async def allow_forwarding(self, adr: str) -> CommandResult:
        """Let the address send and receive traffic through the host (firewall, nat)"""
