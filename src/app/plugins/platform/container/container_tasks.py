"""Container Tasks"""

from dataclasses import asdict
from enum import Enum
from app.daas.objects.object_instance import InstanceObject
from app.qweb.common.common import TaskArgs
from app.kernel.results import QwebResult
from app.daas.objects.object_container import (
    ContainerObject,
    get_empty_container_object,
)
from app.daas.common.ctx import (
    create_response_url_start,
    create_response_url_stop,
    get_request_object,
    get_request_object_optional,
    logged_task,
)
from app.kernel.results import bad_request, ok
from app.daas.objects.base_object import LIMIT_REACHED
from app.daas.services import get_services


class ContainerTask(Enum):
    """Node processor tasktype"""

    CONT_DAEMON_INFO = "CONT_DAEMON_INFO"
    CONT_IMAGE_INSPECT = "CONT_IMAGE_INSPECT"
    CONT_IMAGE_BUILD = "CONT_IMAGE_BUILD"
    CONT_IMAGE_DELETE = "CONT_IMAGE_DELETE"
    CONT_IMAGE_LIST = "CONT_IMAGE_LIST"
    CONT_START = "CONT_START"
    CONT_STOP = "CONT_STOP"
    CONT_LIST = "CONT_LIST"
    CONT_LOG = "CONT_LOG"
    CONT_IMAGE_CREATE = "CONT_IMAGE_CREATE"
    CONT_IMAGE_CREATE_ROOT = "CONT_IMAGE_CREATE_ROOT"
    CONT_IMAGE_CLONE = "CONT_IMAGE_CLONE"
    CONT_IMAGE_UNUSED = "CONT_IMAGE_UNUSED"
    CONT_IMAGE_PRUNE = "CONT_IMAGE_PRUNE"


@logged_task
async def image_create(args: TaskArgs) -> QwebResult:
    """Creates new container object"""
    entity = get_request_object_optional(args.ctx, "entity", ContainerObject)
    reqargs = args.req.request_context.request_args.copy()
    reqargs["id_owner"] = args.user.id_user
    if entity is None:
        entity = await get_empty_container_object(args.user.id_user, **reqargs)
        return await entity.baseimage_create(reqargs)
    return bad_request("object already exists")


@logged_task
async def image_create_root(args: TaskArgs) -> QwebResult:
    """Creates new container object"""
    entity = get_request_object_optional(args.ctx, "entity", ContainerObject)
    reqargs = args.req.request_context.request_args.copy()
    reqargs["id_owner"] = args.user.id_user
    if entity is None:
        entity = await get_empty_container_object(args.user.id_user, **reqargs)
        return await entity.baseimage_create(reqargs)
    return bad_request("object already exists")


@logged_task
async def image_clone(args: TaskArgs) -> QwebResult:
    """Clones into new container object"""
    old = get_request_object(args.ctx, "old", ContainerObject)
    entity = get_request_object_optional(args.ctx, "new", ContainerObject)
    reqargs = args.req.request_context.request_args.copy()
    reqargs["id_owner"] = args.user.id_user
    if entity is None:
        if old is not None:
            reqargs["cores"] = old.hw_cpus
            reqargs["memsize"] = old.hw_memory
            reqargs["disksize"] = old.hw_disksize
            entity = await get_empty_container_object(args.user.id_user, **reqargs)
            return await entity.baseimage_clone(reqargs["id"], reqargs)
        return bad_request("No object to clone from")
    return bad_request("object already exists")


@logged_task
async def image_build(args: TaskArgs) -> QwebResult:
    """Builds specified docker image"""
    entity = get_request_object(args.ctx, "entity", ContainerObject)
    return await entity.image_build()


@logged_task
async def image_delete(args: TaskArgs) -> QwebResult:
    """Deletes specified docker image"""
    entity = get_request_object(args.ctx, "entity", ContainerObject)
    return await entity.image_delete()


@logged_task
async def image_list(args: TaskArgs) -> QwebResult:
    """Lists docker image"""
    # TODO: Add detailed sorting for users and daas objects
    api = get_services().containers
    reqargs = args.req.request_context.request_args.copy()
    detailed = reqargs.get("detailed", "") != ""
    infolist = await api.list_images(detailed)
    dictlist = [asdict(x) for x in infolist]
    return ok(dictlist)


@logged_task
async def container_start(args: TaskArgs) -> QwebResult:
    """Starts a container object: its base image, or the environment named in id_env"""
    entity = get_request_object(args.ctx, "entity", ContainerObject)
    reqargs = args.req.request_context.request_args.copy()
    userid = args.user.id_user
    reqargs["id_owner"] = userid
    connect = reqargs.get("connect", "") != ""
    name = str(reqargs.get("id_env", "")).strip()
    if name:
        dbase = await get_services().database()
        env = await dbase.get_environment_by_name(entity.id, name)
        if env is None:
            return bad_request(f"{entity.id} has no environment '{name}'")
        inst = await entity.environment_start(
            env, userid, connect, "run-debug", reqargs
        )
    else:
        inst = await entity.start(userid, connect, "run-debug")
    if inst is not None:
        return await create_response_url_start(connect, inst.id)
    if not await entity.verify_demand(userid):
        return bad_request(LIMIT_REACHED)
    return bad_request("No instance")


@logged_task
async def container_stop(args: TaskArgs) -> QwebResult:
    """Stops the desktop of an instance; with `kill` its process is killed at once"""
    entity = get_request_object(args.ctx, "entity", InstanceObject)
    if isinstance(entity.app, ContainerObject):
        kill = args.req.request_context.request_args.get("kill", "") != ""
        stopped = await entity.app.stop(entity, kill)
        return await create_response_url_stop(stopped)
    return bad_request("Invalid instance type")


@logged_task
async def container_list(args: TaskArgs) -> QwebResult:
    """Lists containers; one that runs a desktop also names its instance"""
    # TODO: Add detailed sorting for users and daas objects
    api = get_services().containers
    reqargs = args.req.request_context.request_args.copy()
    detailed = reqargs.get("detailed", "") != ""
    infolist = await api.list_containers(detailed)
    dbase = await get_services().database()
    desktops = {i.container: i for i in await dbase.all_instances() if i.container}
    dictlist = [asdict(x) for x in infolist]
    for entry in dictlist:
        inst = desktops.get(entry["name"])
        if inst is not None:
            entry["instance"] = {
                "id": inst.id,
                "id_object": inst.app.id,
                "environment": inst.env.name if inst.env is not None else "",
                "id_owner": inst.id_owner,
                "started": str(inst.created_at),
            }
    return ok(dictlist)


@logged_task
async def container_logs(args: TaskArgs) -> QwebResult:
    """The log of the container of an instance (a base desktop or an environment)"""
    entity = get_request_object(args.ctx, "entity", InstanceObject)
    if not isinstance(entity.app, ContainerObject):
        return bad_request("Invalid instance type")
    api = get_services().containers
    code, info, err = await api.container_logs(entity.container)
    if code == 0:
        return QwebResult(200, {}, 0, info)
    return QwebResult(400, {}, code, f"{info}{err}")


@logged_task
async def image_inspect(args: TaskArgs) -> QwebResult:
    """Retrieves info from specified docker image"""
    entity = get_request_object(args.ctx, "entity", ContainerObject)
    return await entity.status_container()


@logged_task
async def daemon_info(args: TaskArgs) -> QwebResult:
    """Retrieves info from utilized docker daemon"""
    api = get_services().containers
    data = await api.daemon_info()
    return ok(data)


@logged_task
async def image_unused(args: TaskArgs) -> QwebResult:
    """The images a cleanup would remove"""
    images = await get_services().containers.unused_images()
    return ok([asdict(x) for x in images])


@logged_task
async def image_prune(args: TaskArgs) -> QwebResult:
    """Removes the unused images"""
    return ok(asdict(await get_services().containers.prune_unused_images()))
