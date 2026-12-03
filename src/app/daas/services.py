"""The services the domain uses, as ports.

The domain asks for a *port* (`get_services().hypervisor`), not for a concrete
adapter looked up by name. One place builds the services from the registered
backends (`build_services`, called when the backend starts); tests replace them
with `set_services(Services(hypervisor=fake))`.

This is still an ambient lookup, not yet constructor injection: the object
classes will receive their services explicitly when they are redesigned (step
P7). Until then every access goes through this one typed seam.
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Optional, TypeVar

from app.daas.ports.auth_client import AuthClient
from app.daas.ports.instance_broker import InstanceBroker
from app.daas.ports.container_runtime import ContainerRuntime
from app.daas.ports.host_network import HostNetwork
from app.daas.ports.hypervisor import Hypervisor

if TYPE_CHECKING:
    from app.daas.db.database import Database
    from app.daas.db.db_manager import DatabaseManager
    from app.daas.messaging.instance_access import InstanceAccess
    from app.daas.proxy.proxy_extensions import ProxyExtensions
    from app.daas.proxy.proxy_registry import ProxyRegistry
    from app.daas.storage.cephstore import Cephstore
    from app.daas.storage.filestore import Filestore
    from app.qweb.service.service_tasks import QwebTaskManager
    from app.daas.resources.info.sysinfo import Systeminfo
    from app.daas.resources.limits.ressource_limits import RessourceLimits

T = TypeVar("T")


@dataclass
class Settings:
    """Values of the configuration that the domain needs to read"""

    log: Any  # LoggerConfig: which parts write logs
    data_root: str  # folder that relative host paths of volumes start at
    config_folder: str
    read_config: Callable[[str], dict]  # content of a config file by name
    viewer: Any = None  # ViewerConfig of the proxy
    vm_config: Any = None  # ProxmoxApiConfig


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
        files: Optional["Filestore"] = None,
        ceph: Optional["Cephstore"] = None,
        proxy: Optional["ProxyRegistry"] = None,
        extensions: Optional["ProxyExtensions"] = None,
        tasks: Optional["QwebTaskManager"] = None,
        instances: Optional["InstanceAccess"] = None,
        db_manager: Optional["DatabaseManager"] = None,
        settings: Optional[Settings] = None,
        auth: Optional[AuthClient] = None,
        broker: Optional[InstanceBroker] = None,
    ):
        self._hypervisor = hypervisor
        self._containers = containers
        self._host_network = host_network
        self._database = database
        self._limits = limits
        self._info = info
        self._files = files
        self._ceph = ceph
        self._proxy = proxy
        self._extensions = extensions
        self._tasks = tasks
        self._instances = instances
        self._db_manager = db_manager
        self._settings = settings
        self._auth = auth
        self._broker = broker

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

    @property
    def files(self) -> "Filestore":
        """The local file store (installers, docker folders)"""
        return self._need("files", self._files)

    @property
    def ceph(self) -> "Cephstore":
        """The CephFS store"""
        return self._need("ceph", self._ceph)

    @property
    def proxy(self) -> "ProxyRegistry":
        """The registry of viewer connections"""
        return self._need("proxy", self._proxy)

    @property
    def extensions(self) -> "ProxyExtensions":
        """Printing and microphone for instances"""
        return self._need("extensions", self._extensions)

    @property
    def tasks(self) -> "QwebTaskManager":
        """The manager of running tasks"""
        return self._need("tasks", self._tasks)

    @property
    def instances(self) -> "InstanceAccess":
        """How to reach the instances (ssh, message queue)"""
        return self._need("instances", self._instances)

    @property
    def db_manager(self) -> "DatabaseManager":
        """The shared database connection manager"""
        return self._need("db_manager", self._db_manager)

    @property
    def auth(self) -> AuthClient:
        """Asks the auth service about users (is this user an admin?)"""
        return self._need("auth", self._auth)

    @property
    def broker(self) -> Optional[InstanceBroker]:
        """The broker logins of the container instances; None when they are switched off
        (every agent then uses the default login of the broker)"""
        return self._broker

    @property
    def settings(self) -> Settings:
        """Configuration values"""
        return self._need("settings", self._settings)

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


async def _connected_database() -> "Database":
    """The one place that knows the Database class: it imports it here, so the
    domain code does not (database and objects import each other)."""
    from app.daas.db.database import Database

    dbase = Database()
    await dbase.connect()
    return dbase


_current: Optional[Services] = None
_factory: Optional[Callable[[], Services]] = None


def set_services_factory(factory: Optional[Callable[[], Services]]) -> None:
    """The composition root registers how to build the services; get_services
    calls it on first use when nothing was set explicitly"""
    global _factory
    _factory = factory


def set_services(services: Optional[Services]) -> None:
    """Sets the services (at start, and in tests); None forgets them"""
    global _current
    _current = services


def get_services() -> Services:
    """The services of the running backend (built from its backends on first use)"""
    global _current
    if _current is None:
        if _factory is None:
            raise ServiceUnavailable("The services were not set up")
        _current = _factory()
    return _current
