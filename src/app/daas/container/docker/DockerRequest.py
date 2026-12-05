"""
Docker adapter of the ContainerRuntime port.

The docker SDK is blocking: a build takes minutes, a stop seconds. Every SDK call
therefore runs in a worker thread (`_blocking`), never on the event loop that
serves the desktop streams. Operations on the same container name or image tag
are serialized by a lock, so two requests cannot race on one container.
"""

import asyncio
import os
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Callable, Optional

import docker
import docker.errors
from quart.utils import run_sync

from app.kernel.results import CommandResult
from app.daas.container.docker import docker_config, docker_mapping
from app.daas.container.docker.docker_config import ContainerConfigDocker
from app.daas.ports.container_runtime import (
    ContainerInfo,
    ContainerState,
    ImageInfo,
    PruneResult,
    UnusedImage,
)
from app.kernel.logging import LogTarget, Loggable
from app.daas.services import get_services

NO_DOCKER = CommandResult(1, "", "No docker env")


def _own_size(usage: Optional[dict]) -> int:
    """The bytes of an image that no other image shares (`docker system df`), 0 when unknown"""
    if usage is None or usage.get("SharedSize", -1) < 0:
        return 0
    return max(0, usage.get("Size", 0) - usage["SharedSize"])


@dataclass
class DockerServicesConfig:
    """The service containers of container.toml"""

    service_containers: list[list]


@dataclass
class DockerRequestConfig:
    """A configuration for the DockerRequest component"""

    # Wait after starting the service containers (ms, 0 = no wait)
    wait_services_ms: int = 0


class DockerRequest(Loggable):
    """The ContainerRuntime port on top of the docker SDK"""

    def __init__(
        self,
        cfg: DockerRequestConfig,
        cfg_services: DockerServicesConfig,
    ):
        Loggable.__init__(self, LogTarget.CONTAINER)
        self.config = cfg
        self.config_services = cfg_services
        self.docker = self.__connect()
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    def __repr__(self):
        return (
            f"{self.__class__.__qualname__}"
            f"(wait_services_ms={self.config.wait_services_ms})"
        )

    def __connect(self):
        return docker.from_env()

    async def _blocking(self, func: Callable, *args):
        """Runs a blocking function in a worker thread"""
        return await run_sync(func)(*args)

    # ------------------------------------------------------------ lifecycle

    async def connect(self):
        """Connects the component and starts the service containers"""
        self.docker = self.__connect()
        if self.docker is not None:
            for svc in self._read_service_config():
                await self._start_service(svc)
            if self.config.wait_services_ms > 0:
                self._log_info(
                    f"Waiting {self.config.wait_services_ms}ms for started services"
                )
                await asyncio.sleep(self.config.wait_services_ms / 1000)
            self.connected = True
        return self.connected

    async def disconnect(self) -> bool:
        """Disconnects the component and stops the service containers"""
        if self.docker is not None:
            services = self._read_service_config()
            self._log_info(f"Stopping {len(services)} services:")
            for svc in services:
                self._log_info(f"Stopping {svc.name}")
                await self._stop_service(svc)
        self.docker = None
        self.connected = False
        return True

    def service_container_names(self) -> list[str]:
        """Names of the service containers of container.toml (guacd, ...)"""
        return [cfg.name for cfg in self._read_service_config()]

    def _read_service_config(self) -> list[ContainerConfigDocker]:
        return docker_config.parse_service_containers(
            self.config_services.service_containers
        )

    def _data_root(self) -> str:
        """Folder of relative host paths of volumes"""
        return get_services().settings.data_root

    async def _start_service(self, cfg: ContainerConfigDocker) -> CommandResult:
        """Starts a service container based on its image"""
        if self.docker is None:
            return NO_DOCKER
        self._log_info(f"Running service: {cfg.name}")
        result = await self.start_container(
            cfg.image,
            cfg.name,
            cfg.cpus,
            cfg.memory,
            cfg.privileged,
            cfg.bind_ports,
            cfg.volumes,
        )
        if result.code == 0:
            self._log_info(f"Started service {cfg.name} from {cfg.image}")
            return result
        return CommandResult(1, "", "Service was not created!")

    async def _stop_service(self, cfg: ContainerConfigDocker) -> CommandResult:
        """Stops a service container"""
        if self.docker is None:
            return NO_DOCKER
        try:
            await self.stop_container(cfg.name, True)
            self._log_info(f"Stopped service {cfg.name} from {cfg.image}")
            return CommandResult(0, "", "")
        except Exception as exe:  # pylint: disable=broad-exception-caught
            self._log_error(f"Stopping service {cfg.name} failed:", 1, exe)
        return CommandResult(1, "", "Service was not stopped!")

    # --------------------------------------------------------------- images

    async def build_image(self, dockerfile: str, tag: str) -> CommandResult:
        """Build image"""
        if self.docker is None:
            return NO_DOCKER
        if not os.path.exists(dockerfile):
            return CommandResult(2, "", f"File is not present: '{dockerfile}'")
        async with self._locks[f"image:{tag}"]:
            return await self._blocking(self._build_image_sync, dockerfile, tag)

    def _build_image_sync(self, dockerfile: str, tag: str) -> CommandResult:
        path = os.path.dirname(dockerfile)
        try:
            image, build_log = self.docker.images.build(
                path=path.lower(),
                dockerfile=dockerfile,
                tag=tag,
                rm=True,
                forcerm=True,
            )
            if image is None:
                return CommandResult(2, "", "Image was not created")
            str_out = docker_mapping.read_build_log(build_log)
        except docker.errors.BuildError as exe:
            self._log_error("Exception on image build:", 3, exe)
            log = docker_mapping.read_build_log(iter(exe.build_log))
            return CommandResult(3, log, f"\nBuild failed: {exe.msg}")
        except Exception as exe:  # pylint: disable=broad-exception-caught
            self._log_error("Exception on image build:", 3, exe)
            return CommandResult(3, "", f"Error on build: {exe}")
        return CommandResult(0, str_out, "")

    async def list_images(self, detailed: bool = False) -> list[ImageInfo]:
        """Lists all images"""
        if self.docker is None:
            return []
        return await self._blocking(self._list_images_sync)

    def _list_images_sync(self) -> list[ImageInfo]:
        result: list[ImageInfo] = []
        for image in self.docker.images.list():
            result.extend(docker_mapping.image_infos(image))
        return result

    async def unused_images(self) -> list[UnusedImage]:
        """The images a cleanup would remove: without a tag and not used by a container"""
        if self.docker is None:
            return []
        return await self._blocking(self._unused_images_sync)

    def _unused_images_sync(self) -> list[UnusedImage]:
        usage = {e["Id"]: e for e in self.docker.df().get("Images") or []}
        return [
            UnusedImage(i.id, _own_size(usage.get(i.id)), i.attrs.get("Created", ""))
            for i in self._dangling()
        ]

    def _dangling(self) -> list:
        """The images without a tag that no container uses"""
        used = {c.attrs.get("Image") for c in self.docker.containers.list(all=True)}
        images = self.docker.images.list(filters={"dangling": True})
        return [i for i in images if i.id not in used]

    async def prune_unused_images(self) -> PruneResult:
        """Removes the images without a tag that no container uses; tagged ones stay"""
        if self.docker is None:
            return PruneResult(0, 0)
        async with self._locks["image-prune"]:
            return await self._blocking(self._prune_sync)

    def _prune_sync(self) -> PruneResult:
        before = {i.id for i in self._dangling()}
        answer = self.docker.images.prune(filters={"dangling": True})
        deleted = {e.get("Deleted") for e in answer.get("ImagesDeleted") or []}
        # Docker also lists the hidden layers it removed: count the images only
        return PruneResult(len(before & deleted), answer.get("SpaceReclaimed", 0))

    async def delete_image(self, tag: str = "") -> CommandResult:
        """Deletes an image"""
        if self.docker is None:
            return CommandResult(1, "", "Unknown error")
        async with self._locks[f"image:{tag}"]:
            return await self._blocking(self._delete_image_sync, tag)

    def _delete_image_sync(self, tag: str) -> CommandResult:
        try:
            self.docker.images.remove(image=tag, force=True)
            return CommandResult(0, "", "")
        except docker.errors.ImageNotFound:
            return CommandResult(1, "", "Image not found")
        except docker.errors.APIError as exe:
            return CommandResult(1, "", str(exe))

    async def inspect_image(self, tag: str) -> dict:
        """Attributes of an image, empty when it does not exist"""
        if self.docker is None:
            return {}
        return await self._blocking(self._inspect_image_sync, tag)

    def _inspect_image_sync(self, tag: str) -> dict:
        try:
            return self.docker.images.get(tag).attrs
        except docker.errors.ImageNotFound:
            return {}

    # ----------------------------------------------------------- containers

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
        """Starts a new container; a container of the same name is replaced"""
        if self.docker is None:
            return NO_DOCKER
        run_config = docker_config.create_run_config(
            image,
            name,
            cpus,
            memory_b,
            self._data_root,
            privileged,
            ports,
            volumes,
            env,
        )
        async with self._locks[f"container:{name}"]:
            return await self._blocking(self._start_container_sync, run_config)

    def _start_container_sync(self, run_config: dict) -> CommandResult:
        name, image = run_config["name"], run_config["image"]
        try:
            self._stop_container_sync(name, True)
            self._remove_stale_container(name)
            container = self.docker.containers.run(**run_config)
            if container is not None:
                self._log_info(
                    f"Started container {container.name} from {container.image}"
                )
                return CommandResult(0, container.name, "")
        except Exception as exe:  # pylint: disable=broad-exception-caught
            self._log_error(f"Starting container {name} from {image} failed:", 1, exe)
        return CommandResult(1, "", "Container was not created!")

    def _remove_stale_container(self, name: str):
        """
        Removes a non-running container (created/exited) that would block
        `containers.run` with a name conflict
        """
        for cont in self.docker.containers.list(all=True, filters={"name": name}):
            if cont.name == name and cont.status != "running":
                cont.remove(force=True)
                self._log_info(f"Removed stale container {cont.short_id} ({name})")

    async def stop_container(self, name: str, force: bool) -> CommandResult:
        """Stops (force: kills) the running container and waits until it is gone"""
        if self.docker is None:
            return NO_DOCKER
        async with self._locks[f"container:{name}"]:
            return await self._blocking(self._stop_container_sync, name, force)

    def _stop_container_sync(self, name: str, force: bool) -> CommandResult:
        for cont in self.docker.containers.list():
            if name == cont.name:
                container = self.docker.containers.get(container_id=cont.name)
                try:
                    if container is not None:
                        if force:
                            container.kill()
                            self._log_info(f"Killed {container.short_id}")
                        else:
                            container.stop()
                            self._log_info(f"Stopped {container.short_id}")
                        while self._get_container_sync(name) is not None:
                            time.sleep(0.1)
                        return CommandResult(0, name, "")
                except Exception as exe:  # pylint: disable=broad-exception-caught
                    self._log_error(f"Stopping container {name} failed:", 2, exe)
        return CommandResult(2, "", "No container")

    def _get_container_sync(self, name: str):
        try:
            return self.docker.containers.get(name)
        except docker.errors.NotFound:
            return None

    async def list_containers(self, include_stats: bool = False) -> list[ContainerInfo]:
        """The running containers"""
        if self.docker is None:
            return []
        contlist = await self._blocking(self.docker.containers.list)
        if not include_stats or not contlist:
            return [docker_mapping.container_info(cont) for cont in contlist]
        # Docker blocks ~2s per stats call (it samples CPU twice), so ask for all
        # containers at once, each in its own thread: the list takes as long as
        # one call and the event loop stays free meanwhile.
        loop = asyncio.get_running_loop()
        with ThreadPoolExecutor(max_workers=len(contlist)) as pool:
            result = await asyncio.gather(
                *(
                    loop.run_in_executor(
                        pool, docker_mapping.container_info, cont, True
                    )
                    for cont in contlist
                )
            )
        return list(result)

    async def container_logs(self, name: str) -> CommandResult:
        """Container logs"""
        if self.docker is None:
            return CommandResult(1, "", f"No container with specified name: {name}")
        result = await self._blocking(self._container_logs_sync, name)
        if result.code != 0:
            self._log_error(result.stderr)
        return result

    def _container_logs_sync(self, name: str) -> CommandResult:
        container = self._get_container_sync(name)
        if container is not None:
            # logs() returns bytes: decode them, or the text arrives as a b'...' literal.
            return CommandResult(
                0, container.logs().decode("utf-8", errors="replace"), ""
            )
        return CommandResult(1, "", f"No container with specified name: {name}")

    async def container_state(self, name: str) -> Optional[ContainerState]:
        """State of a container, None when it does not exist"""
        if self.docker is None:
            return None
        return await self._blocking(self._container_state_sync, name)

    def _container_state_sync(self, name: str) -> Optional[ContainerState]:
        container = self._get_container_sync(name)
        if container is None:
            return None
        tags = container.image.tags
        return ContainerState(container.status, tags[0] if tags else "?")

    async def container_ip(self, name: str) -> str:
        """
        Obtain an IP address for the given container.

        Can fail e.g. if the container doesn't exist
        or has no IP addresses.
        Doesn't guarantee that the IP address will be routable.
        """
        if self.docker is None:
            return ""
        return await self._blocking(self._container_ip_sync, name)

    def _container_ip_sync(self, name: str) -> str:
        inspect = self.docker.api.inspect_container(name)
        addresses = [
            net["IPAddress"] for net in inspect["NetworkSettings"]["Networks"].values()
        ]

        assert addresses, f"container {name} must have at least one IP address"

        # if there are multiple IPs, log them all and return the first
        if len(addresses) > 1:
            self._log_info(f"container {name} has multiple IPs: {addresses}")
        return addresses[0]

    async def daemon_info(self) -> str | dict:
        """info() output of the docker daemon"""
        if self.docker is not None:
            return await self._blocking(self.docker.info)
        return "No docker env"
