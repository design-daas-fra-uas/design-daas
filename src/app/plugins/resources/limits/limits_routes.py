"""VM Blueprints"""

from app.daas.common.enums import BackendName, LayerName
from app.plugins.resources.limits.limits_layer import LimitObject
from app.plugins.resources.limits.limits_tasks import LimitTask
from app.qweb.blueprints.blueprint_info import (
    AuthenticationMode,
    ConcurrencyMode,
    BlueprintInfo,
    api_route,
)
from app.qweb.processing.processor import ApiProcessorAction, ProcessorType
from quart import Blueprint
from app.qweb.blueprints.blueprint_handler import BlueprintHandler
from app.qweb.service.service_context import LayerObject

perf_args = ["counter", "timestamp"]
backends = [BackendName.LIMITS.value, BackendName.DB.value]

infos = [
    api_route(
        endpoint_id=130000,
        name="limits_get",
        description="Returns specified limit",
        url="/limits/get_limit",
        processor_task=LimitTask.LIMIT_GET.value,
        request_args_mandatory=["id_owner"],
        backends=backends,
        objects=[
            LayerObject("entity", LimitObject.BYOWNER.value, LayerName.LIMIT.value)
        ],
    ),
    api_route(
        endpoint_id=130001,
        name="limits_put",
        description="Stores specified limit",
        url="/limits/put_limit",
        admin_only=True,
        processor_task=LimitTask.LIMIT_PUT.value,
        request_args_mandatory=[
            "id_owner",
            "vm_max",
            "container_max",
            "obj_max",
            "cpu_max",
            "mem_max",
            "dsk_max",
        ],
        backends=backends,
        objects=[
            LayerObject("entity", LimitObject.BYOWNER.value, LayerName.LIMIT.value)
        ],
    ),
    api_route(
        endpoint_id=130002,
        name="limits_remove",
        description="Removes specified limit",
        url="/limits/remove_limit",
        admin_only=True,
        processor_task=LimitTask.LIMIT_REMOVE.value,
        request_args_mandatory=["id_owner"],
        backends=backends,
        objects=[
            LayerObject("entity", LimitObject.BYOWNER.value, LayerName.LIMIT.value)
        ],
    ),
    api_route(
        endpoint_id=130003,
        name="limits_list",
        description="Lists specified limit",
        url="/limits/list_limits",
        admin_only=True,
        processor_task=LimitTask.LIMIT_LIST.value,
        backends=backends,
        objects=[LayerObject("entity", LimitObject.LIST.value, LayerName.LIMIT.value)],
    ),
]


handler = BlueprintHandler(
    blueprints=Blueprint("routes_limits", __name__),
    infos=infos,
)
