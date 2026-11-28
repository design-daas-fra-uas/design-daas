"""Port: the channel to a running instance (container or VM) and its agent."""

from typing import Protocol, runtime_checkable

from app.daas.common.results import CommandResult


@runtime_checkable
class InstanceChannel(Protocol):
    """Sends requests to the agent inside an instance and runs commands in it.

    Today the adapter talks ssh/scp and RabbitMQ request/response; a later one
    can use a stream the agent opens to the backend. Callers only see this.
    """

    async def invoke(
        self, adr: str, invocation_type: str, args: str, pstools: bool
    ) -> CommandResult:
        """Ask the agent of the instance at adr to run a request (cmd, app, ...)"""

    async def run(self, adr: str, cmd: str, args: list[str]) -> CommandResult:
        """Run a command line in the instance"""

    async def upload(self, adr: str, src: str, dst: str) -> CommandResult:
        """Copy a file from the host into the instance"""

    def is_online(self, adr: str) -> bool:
        """True while the agent of the instance reports in (heartbeat)"""
