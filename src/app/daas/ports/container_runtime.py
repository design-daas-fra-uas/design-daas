"""Port: the container runtime that runs the desktop and service containers."""

from dataclasses import dataclass
from typing import Optional, Protocol, runtime_checkable

from app.kernel.results import CommandResult


@dataclass
class ImageInfo:
    """An image of the runtime"""

    name: str
    attrs: dict
    tag: str | list


@dataclass
class UnusedImage:
    """An image without a tag that no container uses"""

    id: str
    size: int  # bytes no other image shares
    created: str


@dataclass
class PruneResult:
    """What a cleanup of unused images removed"""

    removed: int
    freed: int


@dataclass
class ContainerInfo:
    """A running container, optionally with its resource statistics"""

    name: str
    id_container: str
    status: str
    info_image: ImageInfo
    stats_raw: dict
    stats_cpu: dict
    stats_mem: dict
    stats_disk: dict
    stats_net: dict


@dataclass
class ContainerState:
    """The state of one container"""

    status: str
    image: str


@runtime_checkable
class ContainerRuntime(Protocol):
    """Builds images and runs containers. All methods are async and never block
    the event loop; an adapter hides its blocking SDK inside itself."""

    def service_container_names(self) -> list[str]:
        """Names of the service containers the runtime starts itself (guacd, ...)"""

    async def build_image(self, dockerfile: str, tag: str) -> CommandResult:
        """Build an image from a Dockerfile; stdout carries the build log"""

    async def list_images(self, detailed: bool = False) -> list[ImageInfo]:
        """All images"""

    async def unused_images(self) -> list[UnusedImage]:
        """The images a cleanup would remove: without a tag and not used by a container"""
        ...

    async def prune_unused_images(self) -> PruneResult:
        """Removes the images without a tag that no container uses; tagged ones stay"""
        ...

    async def delete_image(self, tag: str = "") -> CommandResult:
        """Delete an image"""

    async def inspect_image(self, tag: str) -> dict:
        """The attributes of an image, empty when it does not exist"""

    async def start_container(
        self,
        image: str,
        name: str,
        cpus: int,
        memory_b: int,
        privileged: bool = False,
        ports=None,
        volumes=None,
        env=None,
    ) -> CommandResult:
        """Start a container; one with the same name is replaced. `env` are environment
        variables of the container (name -> value)."""

    async def stop_container(self, name: str, force: bool) -> CommandResult:
        """Stop (force: kill) a running container and wait until it is gone"""

    async def list_containers(self, include_stats: bool = False) -> list[ContainerInfo]:
        """The running containers"""

    async def container_logs(self, name: str) -> CommandResult:
        """The logs of a container in stdout"""

    async def container_state(self, name: str) -> Optional[ContainerState]:
        """State of a container, None when it does not exist"""

    async def container_ip(self, name: str) -> str:
        """The address of a container"""

    async def daemon_info(self) -> str | dict:
        """Information about the runtime itself"""
