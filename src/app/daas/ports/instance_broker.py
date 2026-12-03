"""Port: the broker logins of the container instances.

Each container instance gets a login that can read only its own queue. The domain asks for it
before it starts a container and gives it back when the container is stopped.
"""

from typing import Protocol, runtime_checkable


@runtime_checkable
class InstanceBroker(Protocol):
    """Logins on the message broker, one per container instance"""

    @property
    def machines(self) -> bool:
        """Virtual machines get a login too (their agents are new enough)"""

    def login_file(self, name: str) -> str:
        """The text of the login file that gives the login of `name` to an agent that cannot
        be given environment variables (a virtual machine)"""

    async def prepare(self, name: str) -> dict[str, str]:
        """Makes the login of the container `name`; returns the environment that gives it
        to the agent in the container. Raises when the broker cannot be reached."""

    def bind(self, address: str, name: str) -> None:
        """The container `name` runs at `address`"""

    async def release(self, name: str, address: str = "") -> None:
        """The container is gone: remove its login"""
