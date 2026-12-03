"""The composition root: builds the services of the domain from the registered backends.

It is the one place that knows the concrete classes (adapters, stores, the
framework runtime); everything else asks `get_services()` for a port.
"""

from typing import Any, Optional, Type, TypeVar

from app.daas.common.enums import BackendName
from app.daas.ports.container_runtime import ContainerRuntime
from app.daas.ports.host_network import HostNetwork
from app.daas.ports.hypervisor import Hypervisor
from app.daas.services import Services, Settings, set_services_factory
from app.qweb.service.runtime_access import current_runtime
from app.daas.db.db_manager import DatabaseManager
from app.daas.messaging.instance_access import InstanceAccess
from app.daas.proxy.proxy_extensions import ProxyExtensions
from app.daas.proxy.proxy_registry import ProxyRegistry
from app.daas.resources.info.sysinfo import Systeminfo
from app.daas.resources.limits.ressource_limits import RessourceLimits
from app.daas.storage.cephstore import Cephstore
from app.daas.storage.filestore import Filestore
from app.qweb.service.service_context import ServiceComponent
from app.qweb.service.service_tasks import QwebTaskManager

T = TypeVar("T")


def _component(backends: Any, name: BackendName, port: Type[T]) -> Optional[T]:
    backend = backends.get(name.value)
    component = getattr(backend, "component", None)
    return component if isinstance(component, port) else None


def build_services(backends: Any, runtime: Any = None) -> Services:
    """The composition root: the adapters of the registered backends as services"""
    messaging = backends.get(BackendName.MESSAGING.value)
    proxy = backends.get(BackendName.PROXY.value)
    vm = backends.get(BackendName.VM.value)
    task_manager = None
    settings = None
    if runtime is not None:
        task_manager = runtime.services.components.get(ServiceComponent.TASK)
        cfg_qweb = runtime.cfg_qweb
        settings = Settings(
            log=runtime.cfg_log,
            data_root=f"{cfg_qweb.sys.root_path}/{cfg_qweb.sys.data_path}",
            config_folder=cfg_qweb.quart.config_folder,
            read_config=runtime.get_config,
            viewer=getattr(proxy, "cfg_proxy", None),
            vm_config=getattr(getattr(vm, "component", None), "config_prox", None),
        )
    return Services(
        hypervisor=_component(backends, BackendName.VM, Hypervisor),
        containers=_component(backends, BackendName.CONTAINER, ContainerRuntime),
        host_network=_component(backends, BackendName.NODE, HostNetwork),
        limits=_component(backends, BackendName.LIMITS, RessourceLimits),
        info=_component(backends, BackendName.INFO, Systeminfo),
        files=_component(backends, BackendName.FILE, Filestore),
        ceph=_component(backends, BackendName.CEPH, Cephstore),
        proxy=_component(backends, BackendName.PROXY, ProxyRegistry),
        extensions=_component(backends, BackendName.EXTENSIONS, ProxyExtensions),
        db_manager=_component(backends, BackendName.DB, DatabaseManager),
        tasks=task_manager if isinstance(task_manager, QwebTaskManager) else None,
        instances=InstanceAccess(messaging) if messaging is not None else None,
        settings=settings,
        auth=getattr(_component(backends, BackendName.AUTH, object), "client", None),
        broker=getattr(messaging, "broker", None),
    )


def install_services_factory() -> None:
    """Called once at start: the services are built from the backends on first use"""
    runtime = current_runtime()
    set_services_factory(lambda: build_services(runtime.backends, runtime))
