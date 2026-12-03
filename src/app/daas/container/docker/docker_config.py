"""Translation of the container settings into docker run options.

Pure functions: no docker SDK and no global state. The one thing they need from
the outside, the folder for relative host paths, is a parameter.
"""

from dataclasses import dataclass
from typing import Callable, Optional


@dataclass
class ContainerConfigDocker:
    """A service container of container.toml"""

    image: str
    name: str
    privileged: bool
    bind_ports: list[str]
    volumes: list[str]
    cpus: int
    memory: int


def parse_service_containers(service_containers: list) -> list[ContainerConfigDocker]:
    """The [service_containers] list of container.toml as configs"""
    result = []
    for service in service_containers:
        if isinstance(service, list):
            if len(service) == 5:
                opts = service[2]
                priv = False
                ports = []
                volumes = []
                for opt in opts:
                    if opt.startswith("--privileged"):
                        priv = True
                    if opt.startswith("-p"):
                        ports.append(opt)
                    elif opt.startswith("-v"):
                        volumes.append(opt)

                result.append(
                    ContainerConfigDocker(
                        image=service[0],
                        name=service[1],
                        privileged=priv,
                        bind_ports=ports,
                        volumes=volumes,
                        cpus=service[3],
                        memory=service[4],
                    )
                )
    return result


def map_ports(ports: list[str]) -> dict:
    """['-p host:hostport:containerport'] -> {containerport: (host, hostport)}"""
    mapped_ports = {}
    for opt in ports:
        arr = opt.split(" ")
        if len(arr) == 2:
            portargs = arr[1].split(":")
            if len(portargs) == 3:
                host, hostport, cntport = portargs
                mapped_ports[cntport] = (host, hostport)
    return mapped_ports


def map_volumes(volumes: list[str], data_root: Callable[[], str]) -> dict:
    """['-v hostpath:containerpath:mode'] -> docker volumes.

    A relative hostpath lies below data_root(), which is only asked for then.
    """
    mapped_volumes = {}
    for opt in volumes:
        arr = opt.split(" ")
        if len(arr) == 2:
            volargs = arr[1].split(":")
            if len(volargs) == 3:
                hostpath = volargs[0]
                if hostpath.startswith("/") is False:
                    hostpath = f"{data_root()}/{hostpath}"
                mapped_volumes[hostpath] = {"bind": volargs[1], "mode": volargs[2]}
    return mapped_volumes


def create_run_config(
    image: str,
    name: str,
    cpus: int,
    memory_b: int,
    data_root: Callable[[], str],
    privileged: bool = False,
    ports: Optional[list[str]] = None,
    volumes: Optional[list[str]] = None,
    env: Optional[dict[str, str]] = None,
) -> dict:
    """The keyword arguments of containers.run"""
    return {
        "environment": dict(env) if env else {},
        "name": name,
        "image": image,
        "detach": True,
        "remove": True,
        "privileged": privileged,
        "ports": map_ports(ports if ports is not None else []),
        "volumes": map_volumes(volumes if volumes is not None else [], data_root),
        "devices": ["/dev/rtc:/dev/rtc"],
        "cpuset_cpus": "0-7",
        "cpu_quota": cpus * 100000,
        "cpu_period": 1 * 100000,
        "mem_limit": f"{memory_b /1024**2}m",
    }
