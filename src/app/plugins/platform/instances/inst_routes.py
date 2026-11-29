"""Phases Blueprints"""

from app.daas.common.enums import BackendName, LayerName
from app.plugins.core.db.db_layer import DBObject
from app.plugins.platform.instances.inst_tasks import InstanceTask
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
backends = [
    BackendName.FILE.value,
    BackendName.INSTANCES.value,
    BackendName.DB.value,
]

infos = [
    api_route(
        endpoint_id=110000,
        name="vminvoke_app",
        description="Invokes (non-blocking) app command",
        url="/inst/vminvoke_app",
        processor_task=InstanceTask.INST_VMINVOKE_APP.value,
        request_args_mandatory=["id", "id_env", "cmd", "args"],
        backends=backends,
        objects=[LayerObject("entity", DBObject.INSTBYOBJ.value, LayerName.DB.value)],
    ),
    api_route(
        endpoint_id=110001,
        name="vminvoke_cmd",
        description="Invokes (blocking) command",
        url="/inst/vminvoke_cmd",
        processor_task=InstanceTask.INST_VMINVOKE_CMD.value,
        request_args_mandatory=["id", "id_env", "cmd", "args"],
        backends=backends,
        objects=[LayerObject("entity", DBObject.INSTBYOBJ.value, LayerName.DB.value)],
    ),
    api_route(
        endpoint_id=110002,
        name="vminvoke_ssh",
        description="Invokes (blocking) command",
        url="/inst/vminvoke_ssh",
        processor_task=InstanceTask.INST_VMINVOKE_SSH.value,
        request_args_mandatory=["id", "id_env", "cmd", "args"],
        backends=backends,
        objects=[LayerObject("entity", DBObject.INSTBYOBJ.value, LayerName.DB.value)],
    ),
    api_route(
        endpoint_id=110003,
        name="vminvoke_action",
        description="Invokes (blocking) action command",
        url="/inst/vminvoke_action",
        processor_task=InstanceTask.INST_VMINVOKE_ACTION.value,
        request_args_mandatory=["id", "id_env", "cmd", "args"],
        backends=backends,
        objects=[LayerObject("entity", DBObject.INSTBYOBJ.value, LayerName.DB.value)],
    ),
    api_route(
        endpoint_id=110004,
        name="vminvoke_resolution",
        description="Invokes (blocking) resolution command",
        url="/inst/vminvoke_resolution",
        processor_task=InstanceTask.INST_VMINVOKE_RESOLUTION.value,
        request_args_mandatory=["id", "id_env", "cmd", "args"],
        backends=backends,
        objects=[LayerObject("entity", DBObject.INSTBYOBJ.value, LayerName.DB.value)],
    ),
    api_route(
        endpoint_id=110005,
        name="vminvoke_ospackage",
        description="Invokes (blocking) action command",
        url="/inst/vminvoke_ospackage",
        processor_task=InstanceTask.INST_VMINVOKE_OSPACKAGE.value,
        request_args_mandatory=["id", "id_env", "cmd", "args"],
        backends=backends,
        objects=[LayerObject("entity", DBObject.INSTBYOBJ.value, LayerName.DB.value)],
    ),
    api_route(
        endpoint_id=110006,
        name="vminvoke_upload",
        description="Invokes (blocking) action command",
        url="/inst/vminvoke_upload",
        processor_task=InstanceTask.INST_VMINVOKE_UPLOAD.value,
        request_args_mandatory=["id", "id_env"],
        request_args_optional=["execute"],
        request_args_file=["file"],
        backends=backends,
        objects=[LayerObject("entity", DBObject.INSTBYOBJ.value, LayerName.DB.value)],
    ),
    api_route(
        endpoint_id=110008,
        name="vminvoke_list",
        description="Invokes (blocking) action command",
        url="/inst/list",
        processor_task=InstanceTask.INST_VMINVOKE_LIST.value,
        backends=backends,
        objects=[LayerObject("entity", DBObject.INSTLIST.value, LayerName.DB.value)],
    ),
    api_route(
        endpoint_id=110009,
        name="vminvoke_test_icmp",
        description="Invokes (blocking) icmp test command ()ping)",
        url="/inst/connection_test_icmp",
        processor_task=InstanceTask.INST_VMINVOKE_TEST_ICMP.value,
        request_args_mandatory=["id", "id_env"],
        backends=backends,
        objects=[LayerObject("entity", DBObject.INSTBYOBJ.value, LayerName.DB.value)],
    ),
    api_route(
        endpoint_id=110010,
        name="vminvoke_test_ssh",
        description="Invokes (blocking) ssh test command",
        url="/inst/connection_test_ssh",
        processor_task=InstanceTask.INST_VMINVOKE_TEST_SSH.value,
        request_args_mandatory=["id", "id_env"],
        backends=backends,
        objects=[LayerObject("entity", DBObject.INSTBYOBJ.value, LayerName.DB.value)],
    ),
]


handler = BlueprintHandler(
    blueprints=Blueprint("routes_instances", __name__),
    infos=infos,
)
