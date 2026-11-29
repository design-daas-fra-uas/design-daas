"""Container Blueprints"""

from app.daas.common.enums import BackendName, LayerName
from app.plugins.core.db.db_layer import DBObject
from app.plugins.platform.container.container_tasks import ContainerTask
from app.qweb.processing.processor import ApiProcessorAction, ProcessorType
from quart import Blueprint
from app.qweb.blueprints.blueprint_handler import BlueprintHandler
from app.qweb.service.service_context import LayerObject
from app.qweb.blueprints.blueprint_info import (
    AuthenticationMode,
    ConcurrencyMode,
    BlueprintInfo,
    api_route,
)

default_args = ["id", "id_env"]
perf_args = ["counter", "timestamp"]
backends = [BackendName.CONTAINER.value, BackendName.DB.value]

infos = [
    api_route(
        endpoint_id=70000,
        name="docker_daemon_info",
        description="Returns info from utilized docker daemon",
        url="/container/daemon_info",
        processor_task=ContainerTask.CONT_DAEMON_INFO.value,
        backends=backends,
    ),
    api_route(
        endpoint_id=70001,
        name="docker_image_inspect",
        description="Returns info from specified docker image",
        url="/container/image_inspect",
        processor_task=ContainerTask.CONT_IMAGE_INSPECT.value,
        request_args_mandatory=["id"],
        backends=backends,
        objects=[LayerObject("entity", DBObject.OBJ.value, LayerName.DB.value)],
    ),
    api_route(
        endpoint_id=70002,
        name="docker_image_build",
        description="Builds specified docker image",
        url="/container/image_build",
        protect_system_objects=True,
        processor_task=ContainerTask.CONT_IMAGE_BUILD.value,
        request_args_mandatory=["id"],
        backends=backends,
        objects=[LayerObject("entity", DBObject.OBJ.value, LayerName.DB.value)],
    ),
    api_route(
        endpoint_id=70003,
        name="docker_image_delete",
        description="Deletes specified docker image",
        url="/container/image_delete",
        protect_system_objects=True,
        processor_task=ContainerTask.CONT_IMAGE_DELETE.value,
        request_args_mandatory=["id"],
        backends=backends,
        objects=[LayerObject("entity", DBObject.OBJ.value, LayerName.DB.value)],
    ),
    api_route(
        endpoint_id=70004,
        name="docker_image_list",
        description="Lists docker images",
        url="/container/image_list",
        processor_task=ContainerTask.CONT_IMAGE_LIST.value,
        request_args_optional=["onlyuser", "onlydaas", "detailed"],
        backends=backends,
    ),
    api_route(
        endpoint_id=70005,
        name="container_start",
        description="Starts container",
        url="/container/container_start",
        processor_task=ContainerTask.CONT_START.value,
        request_args_mandatory=["id"],
        request_args_optional=["connect"],
        backends=backends,
        objects=[LayerObject("entity", DBObject.OBJ.value, LayerName.DB.value)],
    ),
    api_route(
        endpoint_id=70006,
        name="container_stop",
        description="Stops container",
        url="/container/container_stop",
        processor_task=ContainerTask.CONT_STOP.value,
        request_args_mandatory=["id_instance"],
        backends=backends,
        objects=[LayerObject("entity", DBObject.INST.value, LayerName.DB.value)],
    ),
    api_route(
        endpoint_id=70007,
        name="docker_image_create",
        description="Creates specified container object by using uploaded dockerfile",
        url="/container/image_create",
        protect_system_objects=True,
        processor_task=ContainerTask.CONT_IMAGE_CREATE.value,
        request_args_mandatory=[
            "id",
            "name",
            "cores",
            "memsize",
            "disksize",
            "viewer_contype",
            "viewer_resolution",
        ],
        request_args_optional=[
            "ceph_public",
            "ceph_shared",
            "ceph_user",
            "viewer_resize",
            "viewer_scale",
        ],
        request_args_file=["dockerfile"],
        backends=backends,
        objects=[LayerObject("entity", DBObject.OBJ.value, LayerName.DB.value)],
    ),
    api_route(
        endpoint_id=70008,
        name="docker_image_create_root",
        description="Creates specified container object by using template file",
        url="/container/image_create_root",
        protect_system_objects=True,
        processor_task=ContainerTask.CONT_IMAGE_CREATE_ROOT.value,
        request_args_mandatory=[
            "id",
            "name",
            "cores",
            "memsize",
            "disksize",
            "rootimage",
            "viewer_contype",
            "viewer_resolution",
        ],
        request_args_optional=[
            "ceph_public",
            "ceph_shared",
            "ceph_user",
            "viewer_resize",
            "viewer_scale",
        ],
        backends=backends,
        objects=[LayerObject("entity", DBObject.OBJ.value, LayerName.DB.value)],
    ),
    api_route(
        endpoint_id=70009,
        name="docker_image_clone",
        description="Clones container image",
        url="/container/image_clone",
        processor_task=ContainerTask.CONT_IMAGE_CLONE.value,
        request_args_mandatory=["id", "newid", "name"],
        backends=backends,
        objects=[
            LayerObject("old", DBObject.OBJ.value, LayerName.DB.value),
            LayerObject("new", DBObject.NEWOBJ.value, LayerName.DB.value),
        ],
    ),
    api_route(
        endpoint_id=70010,
        name="container_list",
        description="Lists container",
        url="/container/container_list",
        processor_task=ContainerTask.CONT_LIST.value,
        request_args_optional=["onlyuser", "onlydaas", "detailed"],
        backends=backends,
    ),
    api_route(
        endpoint_id=70011,
        name="container_logs",
        description="Returns container logs",
        url="/container/container_logs",
        processor_task=ContainerTask.CONT_LOG.value,
        request_args_mandatory=["id"],
        backends=backends,
        objects=[LayerObject("entity", DBObject.OBJ.value, LayerName.DB.value)],
    ),
]


handler = BlueprintHandler(
    blueprints=Blueprint("routes_container", __name__),
    infos=infos,
)
