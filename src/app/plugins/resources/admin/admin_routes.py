"""VM Blueprints"""

from quart import Blueprint
from app.daas.common.enums import BackendName, LayerName
from app.plugins.core.db.db_layer import DBObject
from app.plugins.core.task.task_layer import ServiceObject
from app.plugins.resources.admin.admin_tasks import AdminTask
from app.qweb.processing.processor import ApiProcessorAction, ProcessorType
from app.qweb.blueprints.blueprint_handler import BlueprintHandler
from app.qweb.blueprints.blueprint_info import (
    AuthenticationMode,
    ConcurrencyMode,
    BlueprintInfo,
    api_route,
)
from app.qweb.service.service_context import LayerObject

perf_args = ["counter", "timestamp"]
backends = [BackendName.ADMIN.value, BackendName.DB.value]

infos = [
    api_route(
        endpoint_id=140000,
        name="get_admin_monitor_info",
        description="Returns monitor info",
        url="/admin/get_monitor_info",
        admin_only=True,
        processor_task=AdminTask.ADMIN_MONITORING.value,
        request_args_optional=["id_owner"],
        backends=backends,
    ),
    api_route(
        endpoint_id=140001,
        name="get_admin_monitor_info_tasks",
        description="Returns monitor info tasks",
        url="/admin/get_monitor_info_tasks",
        admin_only=True,
        processor_task=AdminTask.ADMIN_MONITORING_TASKS.value,
        request_args_optional=["id_owner"],
        backends=backends,
    ),
    api_route(
        endpoint_id=140002,
        name="get_admin_monitor_info_apps",
        description="Returns app infos",
        url="/admin/get_monitor_info_apps",
        admin_only=True,
        processor_task=AdminTask.ADMIN_MONITORING_APPS.value,
        request_args_optional=["id_owner"],
        backends=backends,
    ),
    api_route(
        endpoint_id=140003,
        name="get_admin_monitor_info_files",
        description="Returns file infos",
        url="/admin/get_monitor_info_files",
        admin_only=True,
        processor_task=AdminTask.ADMIN_MONITORING_FILES.value,
        request_args_optional=["id_owner"],
        backends=backends,
    ),
    api_route(
        endpoint_id=140004,
        name="get_admin_monitor_info_websockets",
        description="Returns websocket infos",
        url="/admin/get_monitor_info_websockets",
        admin_only=True,
        processor_task=AdminTask.ADMIN_MONITORING_SOCKETS.value,
        request_args_optional=["id_owner"],
        backends=backends,
    ),
    api_route(
        endpoint_id=140005,
        name="get_admin_monitor_info_host",
        description="Returns host infos",
        url="/admin/get_monitor_info_host",
        admin_only=True,
        processor_task=AdminTask.ADMIN_MONITORING_HOST.value,
        request_args_optional=["id_owner"],
        backends=backends,
    ),
    api_route(
        endpoint_id=140006,
        name="get_admin_monitor_info_objects",
        description="Returns object infos",
        url="/admin/get_monitor_info_objects",
        admin_only=True,
        processor_task=AdminTask.ADMIN_MONITORING_OBJECTS.value,
        request_args_optional=["id_owner"],
        backends=backends,
    ),
    api_route(
        endpoint_id=140007,
        name="get_admin_monitor_info_utilization",
        description="Returns resource utilization infos",
        url="/admin/get_monitor_info_utilization",
        admin_only=True,
        processor_task=AdminTask.ADMIN_MONITORING_UTILIZATION.value,
        request_args_optional=["id_owner"],
        backends=backends,
    ),
    api_route(
        endpoint_id=140008,
        name="get_admin_monitor_info_limits",
        description="Returns resource limit infos",
        url="/admin/get_monitor_info_limits",
        admin_only=True,
        processor_task=AdminTask.ADMIN_MONITORING_LIMITS.value,
        request_args_optional=["id_owner"],
        backends=backends,
    ),
    api_route(
        endpoint_id=140008,
        name="admin_assign_object_to_user",
        description="Assigns object to user",
        url="/admin/assign_obj_to_user",
        admin_only=True,
        processor_task=AdminTask.ADMIN_ASSIGN_OBJ_TO_USER.value,
        request_args_mandatory=["id", "owner"],
        backends=backends,
        objects=[LayerObject("entity", DBObject.OBJ.value, LayerName.DB.value)],
    ),
    api_route(
        endpoint_id=140008,
        name="admin_assign_app",
        description="Assigns app",
        url="/admin/assign_app",
        admin_only=True,
        processor_task=AdminTask.ADMIN_ASSIGN_APP.value,
        request_args_mandatory=["appid", "owner"],
        backends=backends,
        objects=[LayerObject("entity", DBObject.APP.value, LayerName.DB.value)],
    ),
    api_route(
        endpoint_id=140009,
        name="admin_task_list",
        description="Lists tasks for user, object or instance",
        url="/admin/tasklist",
        admin_only=True,
        processor_task=AdminTask.ADMIN_TASK_LIST.value,
        request_args_mandatory=["id_owner", "id_object", "id_instance", "state"],
        backends=backends,
        objects=[
            LayerObject("entity", ServiceObject.TASKLIST.value, LayerName.TASK.value)
        ],
    ),
    api_route(
        endpoint_id=140010,
        name="admin_task_stop",
        description="Stops task by user, object or instance",
        url="/admin/taskstop",
        admin_only=True,
        processor_task=AdminTask.ADMIN_TASK_STOP.value,
        request_args_mandatory=["id_owner", "id_task", "id_object", "id_instance"],
        backends=backends,
        objects=[LayerObject("entity", ServiceObject.TASK.value, LayerName.TASK.value)],
    ),
    api_route(
        endpoint_id=140011,
        name="admin_delete_user_data",
        description="Deletes everything a user owns before their account is deleted",
        url="/admin/delete_user_data",
        admin_only=True,
        processor_task=AdminTask.ADMIN_DELETE_USER_DATA.value,
        request_args_mandatory=["id_owner"],
        backends=backends,
    ),
]


handler = BlueprintHandler(
    blueprints=Blueprint("routes_admin", __name__),
    infos=infos,
)
