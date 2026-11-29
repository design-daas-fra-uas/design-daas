"""Task Routes"""

from quart import Blueprint
from app.daas.common.enums import BackendName, LayerName
from app.plugins.core.task.task_layer import ServiceObject
from app.plugins.core.task.task_tasks import TaskTask
from app.qweb.blueprints.blueprint_handler import BlueprintHandler
from app.qweb.blueprints.blueprint_info import (
    AuthenticationMode,
    ConcurrencyMode,
    BlueprintInfo,
    api_route,
)
from app.qweb.processing.processor import (
    ApiProcessorAction,
    ProcessorType,
)
from app.qweb.service.service_context import LayerObject

perf_args = ["counter", "timestamp"]
backends = [BackendName.DB.value]
infos = [
    api_route(
        endpoint_id=100000,
        name="task_get",
        description="Returns specified task",
        url="/tasks/get",
        processor_task=TaskTask.TASK_GET.value,
        request_args_mandatory=["id_task"],
        backends=backends,
        objects=[LayerObject("entity", ServiceObject.TASK.value, LayerName.TASK.value)],
    ),
    api_route(
        endpoint_id=100001,
        name="task_stop",
        description="Stops specified task",
        url="/tasks/stop",
        processor_task=TaskTask.TASK_STOP.value,
        request_args_optional=["id_task", "id_object", "id_instance"],
        backends=backends,
        objects=[
            LayerObject("entity", ServiceObject.TASKFILTER.value, LayerName.TASK.value)
        ],
    ),
    api_route(
        endpoint_id=100002,
        name="task_list",
        description="Returns specified tasklist",
        url="/tasks/list",
        processor_task=TaskTask.TASK_LIST.value,
        request_args_mandatory=["state"],
        request_args_optional=["id_object", "id_instance"],
        backends=backends,
        objects=[
            LayerObject("entity", ServiceObject.TASKLIST.value, LayerName.TASK.value)
        ],
    ),
    api_route(
        endpoint_id=100003,
        name="task_status",
        description="Returns status for all tasks",
        url="/tasks/status",
        processor_task=TaskTask.TASK_STATUS.value,
        backends=backends,
        objects=[
            LayerObject("entity", ServiceObject.TASKSTATUS.value, LayerName.TASK.value)
        ],
    ),
]


handler = BlueprintHandler(
    blueprints=Blueprint("routes_task", __name__),
    infos=infos,
)
