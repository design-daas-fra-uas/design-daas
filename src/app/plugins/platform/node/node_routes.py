"""Default Blueprints"""

from quart import Blueprint
from app.daas.common.enums import BackendName, LayerName
from app.plugins.core.db.db_layer import DBObject
from app.plugins.platform.node.node_tasks import NodeTask
from app.qweb.blueprints.blueprint_handler import BlueprintHandler
from app.qweb.blueprints.blueprint_info import (
    AuthenticationMode,
    ConcurrencyMode,
    BlueprintInfo,
    api_route,
)
from app.qweb.processing.processor import ApiProcessorAction, ProcessorType
from app.qweb.service.service_context import LayerObject

default_args = ["id", "id_env"]
perf_args = ["counter", "timestamp"]
backends = [BackendName.NODE.value, BackendName.DB.value]
infos = [
    api_route(
        endpoint_id=50000,
        name="node_vmconfigure_dhcp",
        description="Configures dhcp for specified instance",
        url="/node/vmconfigure_dhcp",
        conc_params=ConcurrencyMode.AUTH_AND_PROC,
        processor_task=NodeTask.NODE_CONFIGURE_DHCP.value,
        content_type="text/html",
        request_args_mandatory=default_args,
        backends=backends,
        objects=[LayerObject("entity", DBObject.INSTBYID.value, LayerName.DB.value)],
    ),
    api_route(
        endpoint_id=50001,
        name="node_vmconfigure_iptables",
        description="Configures iptables for specified instance",
        url="/node/vmconfigure_iptables",
        conc_params=ConcurrencyMode.AUTH_AND_PROC,
        processor_task=NodeTask.NODE_CONFIGURE_IPTABLES.value,
        content_type="text/html",
        request_args_mandatory=default_args,
        backends=backends,
        objects=[LayerObject("entity", DBObject.INSTBYID.value, LayerName.DB.value)],
    ),
]


handler = BlueprintHandler(
    blueprints=Blueprint("routes_node", __name__),
    infos=infos,
)
