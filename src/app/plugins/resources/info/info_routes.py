"""VM Blueprints"""

from app.daas.common.enums import BackendName
from app.plugins.resources.info.info_tasks import InfoTask
from app.qweb.blueprints.blueprint_info import (
    AuthenticationMode,
    ConcurrencyMode,
    BlueprintInfo,
    api_route,
)
from app.qweb.processing.processor import ApiProcessorAction, ProcessorType
from quart import Blueprint
from app.qweb.blueprints.blueprint_handler import BlueprintHandler

perf_args = ["counter", "timestamp"]
backends = [BackendName.INFO.value, BackendName.DB.value]

infos = [
    api_route(
        endpoint_id=120000,
        name="dashboard_info",
        description="Returns dashboardinfo state",
        url="/monitoring/dashboard_info",
        processor_task=InfoTask.INFO_DASHBOARD.value,
        backends=backends,
    ),
    api_route(
        endpoint_id=120001,
        name="get_monitor_info",
        description="Returns monitor info",
        url="/monitoring/get_monitor_info",
        processor_task=InfoTask.INFO_MONITORING.value,
        backends=backends,
    ),
    api_route(
        endpoint_id=120002,
        name="get_monitor_info_tasks",
        description="Returns monitor info tasks",
        url="/monitoring/get_monitor_info_tasks",
        processor_task=InfoTask.INFO_MONITORING_TASKS.value,
        backends=backends,
    ),
    api_route(
        endpoint_id=120003,
        name="get_monitor_info_apps",
        description="Returns app infos",
        url="/monitoring/get_monitor_info_apps",
        processor_task=InfoTask.INFO_MONITORING_APPS.value,
        backends=backends,
    ),
    api_route(
        endpoint_id=120004,
        name="get_monitor_info_files",
        description="Returns file infos",
        url="/monitoring/get_monitor_info_files",
        processor_task=InfoTask.INFO_MONITORING_FILES.value,
        backends=backends,
    ),
    api_route(
        endpoint_id=120005,
        name="get_monitor_info_websockets",
        description="Returns websocket infos",
        url="/monitoring/get_monitor_info_websockets",
        processor_task=InfoTask.INFO_MONITORING_SOCKETS.value,
        backends=backends,
    ),
    api_route(
        endpoint_id=120006,
        name="get_monitor_info_host",
        description="Returns host infos",
        url="/monitoring/get_monitor_info_host",
        processor_task=InfoTask.INFO_MONITORING_HOST.value,
        backends=backends,
    ),
    api_route(
        endpoint_id=120007,
        name="get_monitor_info_objects",
        description="Returns object infos",
        url="/monitoring/get_monitor_info_objects",
        processor_task=InfoTask.INFO_MONITORING_OBJECTS.value,
        backends=backends,
    ),
    api_route(
        endpoint_id=120008,
        name="get_monitor_info_utilization",
        description="Returns resource utilization infos",
        url="/monitoring/get_monitor_info_utilization",
        processor_task=InfoTask.INFO_MONITORING_UTILIZATION.value,
        backends=backends,
    ),
    api_route(
        endpoint_id=120009,
        name="get_monitor_info_limits",
        description="Returns resource limit infos",
        url="/monitoring/get_monitor_info_limits",
        processor_task=InfoTask.INFO_MONITORING_LIMITS.value,
        backends=backends,
    ),
    api_route(
        endpoint_id=120010,
        name="get_quota",
        description="Returns the caller's resource limits (own entry or the limits.toml fallback) next to what they currently use: VMs, containers, objects, CPUs, memory and disk",
        url="/monitoring/get_quota",
        processor_task=InfoTask.INFO_QUOTA.value,
        backends=backends,
    ),
    api_route(
        endpoint_id=120011,
        name="get_system_status",
        description="Returns the health of the stack, like `make status`: DaaS backend, auth service (actuator), service containers and frontend (admins only)",
        url="/monitoring/get_system_status",
        admin_only=True,
        processor_task=InfoTask.INFO_SYSTEM_STATUS.value,
        backends=backends,
    ),
]


handler = BlueprintHandler(
    blueprints=Blueprint("routes_info", __name__),
    infos=infos,
)
