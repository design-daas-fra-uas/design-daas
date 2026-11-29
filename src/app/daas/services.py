"""The services the domain uses, as ports.

The domain asks for a *port* (`get_services().hypervisor`), not for a concrete
adapter looked up by name. One place builds the services from the registered
backends (`build_services`, called when the backend starts); tests replace them
with `set_services(Services(hypervisor=fake))`.

This is still an ambient lookup, not yet constructor injection: the object
classes will receive their services explicitly when they are redesigned (step
P7). Until then every access goes through this one typed seam.
"""

from typing import TYPE_CHECKING, Any, Awaitable, Callable, Optional, Type, TypeVar

from app.daas.common.enums import BackendName
from app.daas.ports.container_runtime import ContainerRuntime
from app.daas.ports.host_network import HostNetwork
from app.daas.ports.hypervisor import Hypervisor
from app.qweb.service.runtime_access import current_runtime

if TYPE_CHECKING:
    from app.daas.db.database import Database
    from app.daas.resources.info.sysinfo import Systeminfo
    from app.daas.resources.limits.ressource_limits import RessourceLimits

T = TypeVar("T")


class ServiceUnavailable(LookupError):
    """A service was used that is not configured, or is not what the port needs"""


class Services:
    """The ports of the domain. A port that is not configured raises
    ServiceUnavailable when it is used, so a lean install without a hypervisor
    fails only where a hypervisor is really needed."""

    def __init__(
        self,
        *,
        hypervisor: Optional[Hypervisor] = None,
        containers: Optional[ContainerRuntime] = None,
        host_network: Optional[HostNetwork] = None,
        database: Optional[Callable[[], Awaitable[Any]]] = None,
        limits: Optional["RessourceLimits"] = None,
        info: Optional["Systeminfo"] = None,
    ):
        self._hypervisor = hypervisor
        self._containers = containers
        self._host_network = host_network
        self._database = database
        self._limits = limits
        self._info = info

    @property
    def hypervisor(self) -> Hypervisor:
        """Runs the virtual machines"""
        return self._need("hypervisor", self._hypervisor)

    @property
    def containers(self) -> ContainerRuntime:
        """Runs the containers"""
        return self._need("containers", self._containers)

    @property
    def host_network(self) -> HostNetwork:
        """Gives instances their address and network access"""
        return self._need("host_network", self._host_network)

    @property
    def limits(self) -> "RessourceLimits":
        """The resource limits of the users"""
        return self._need("limits", self._limits)

    @property
    def info(self) -> "Systeminfo":
        """System and object information"""
        return self._need("info", self._info)

    async def database(self) -> "Database":
        """The connected database facade. Every caller gets its own, like the
        old get_database(Database) gave; they all share one connection manager.
        Tests give a factory: Services(database=fake_factory)."""
        if self._database is not None:
            return await self._database()
        return await _connected_database()

    @staticmethod
    def _need(name: str, service: Optional[T]) -> T:
        if service is None:
            raise ServiceUnavailable(f"The service '{name}' is not available")
        return service


def _component(backends: Any, name: BackendName, port: Type[T]) -> Optional[T]:
    backend = backends.get(name.value)
    component = getattr(backend, "component", None)
    return component if isinstance(component, port) else None


def build_services(backends: Any) -> Services:
    """The composition root: the adapters of the registered backends as services"""
    # The internal services are concrete classes; they are imported here, in the
    # composition root, so the code that uses them does not have to
    from app.daas.resources.info.sysinfo import Systeminfo
    from app.daas.resources.limits.ressource_limits import RessourceLimits

    return Services(
        hypervisor=_component(backends, BackendName.VM, Hypervisor),
        containers=_component(backends, BackendName.CONTAINER, ContainerRuntime),
        host_network=_component(backends, BackendName.NODE, HostNetwork),
        limits=_component(backends, BackendName.LIMITS, RessourceLimits),
        info=_component(backends, BackendName.INFO, Systeminfo),
    )


async def _connected_database() -> "Database":
    """The one place that knows the Database class: it imports it here, so the
    domain code does not (database and objects import each other)."""
    from app.daas.db.database import Database

    dbase = Database()
    await dbase.connect()
    return dbase


def _runtime_backends() -> Any:

    return current_runtime().backends


_current: Optional[Services] = None


def set_services(services: Optional[Services]) -> None:
    """Sets the services (at start, and in tests); None forgets them"""
    global _current
    _current = services


def get_services() -> Services:
    """The services of the running backend (built from its backends on first use)"""
    global _current
    if _current is None:
        _current = build_services(_runtime_backends())
    return _current
